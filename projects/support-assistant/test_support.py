from html import escape
from http.client import parse_headers
import json
from io import BytesIO
import os
from pathlib import Path
import signal
import subprocess
import sys
from unittest import mock
from urllib.parse import urlencode
from urllib.request import urlopen
import unittest

from support import SupportAssistant


KNOWLEDGE_FILE = Path(__file__).resolve().with_name("knowledge.json")


class SupportAssistantTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.assistant = SupportAssistant.from_file(KNOWLEDGE_FILE)
        with KNOWLEDGE_FILE.open(encoding="utf-8") as file:
            cls.entries = {entry["id"]: entry for entry in json.load(file)}

    def assert_abstains(self, question):
        response = self.assistant.answer(question)
        self.assertIs(response.supported, False)
        self.assertFalse(response.sources)
        self.assertTrue(response.text.strip())

    def test_known_questions_quote_the_cited_passages(self):
        cases = [
            ("How can I get a receipt for my donation?", "donation-receipts"),
            ("My bank transfer is still pending. What should I check?", "bank-transfer-status"),
            ("I have a request reference. How do I track its status?", "request-tracking"),
            ("I noticed suspicious activity on my account. What should I do?", "account-safety"),
        ]
        for question, source_id in cases:
            with self.subTest(source=source_id):
                response = self.assistant.answer(question)
                self.assertIs(response.supported, True)
                self.assertTrue(response.sources)
                self.assertEqual(source_id, response.sources[0].id)
                self.assertEqual(self.entries[source_id]["passage"], response.text)
                for source in response.sources:
                    self.assertIn(source.id, self.entries)
                    entry = self.entries[source.id]
                    self.assertEqual(entry["title"], source.title)
                    self.assertEqual(entry["passage"], source.passage)

    def test_unknown_question_does_not_invent_sources(self):
        self.assert_abstains("How do I tune a carburetor on a 1974 motorcycle?")

    def test_ambiguous_questions_have_no_sources(self):
        for question in (
            "What's the status?",
            "Can you help with a transfer and a donation?",
            "I have a pending transfer and a missing receipt",
        ):
            with self.subTest(question=question):
                self.assert_abstains(question)

    def test_blank_question_has_no_sources(self):
        for question in ("", " \t\n "):
            with self.subTest(question=question):
                self.assert_abstains(question)

    def test_overlong_known_question_has_no_sources(self):
        prefix = "How can I get a receipt for my donation? "
        self.assert_abstains(prefix + "x" * (501 - len(prefix)))


class InMemoryRequest:
    def __init__(self, data):
        self.input = BytesIO(data)
        self.output = BytesIO()

    def makefile(self, mode, buffering):
        if mode != "rb":
            raise ValueError(f"Unexpected request stream mode {mode}")
        return self.input

    def sendall(self, data):
        self.output.write(data)


class SupportBrowserTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from app import make_handler

        class QuietHandler(make_handler(SupportAssistant.from_file(KNOWLEDGE_FILE))):
            def log_message(self, format, *args):
                pass

        cls.handler = QuietHandler

    def request(self, path="/", *, question=None):
        method = "GET" if question is None else "POST"
        headers = [f"{method} {path} HTTP/1.0", "Host: localhost"]
        body = b""
        if question is not None:
            body = urlencode({"question": question}).encode("ascii")
            headers.extend([
                "Content-Type: application/x-www-form-urlencoded",
                f"Content-Length: {len(body)}",
            ])
        stream = InMemoryRequest("\r\n".join(headers + ["", ""]).encode("ascii") + body)
        self.handler(stream, ("127.0.0.1", 12345), None)
        response_headers, response_body = stream.output.getvalue().split(b"\r\n\r\n", 1)
        return int(response_headers.split(b" ", 2)[1]), response_body.decode("utf-8")

    def test_browser_answer_links_to_the_local_article(self):
        question = "How can I get a receipt for my donation?"
        path = "/articles/donation-receipts"
        evidence = SupportAssistant.from_file(KNOWLEDGE_FILE).answer(question).sources[0]

        status, page = self.request(question=question)
        self.assertEqual(200, status)
        self.assertIn(f'href="{path}"', page)
        self.assertIn(escape(evidence.passage), page)

        status, article = self.request(path)
        self.assertEqual(200, status)
        self.assertIn(escape(evidence.title), article)
        self.assertIn(escape(evidence.passage), article)

    def test_every_starter_question_is_grounded(self):
        from app import STARTERS

        expected_sources = ("donation-receipts", "bank-transfer-status", "request-tracking", "account-safety")
        for question, source_id in zip(STARTERS, expected_sources, strict=True):
            with self.subTest(question=question):
                status, page = self.request(question=question)
                self.assertEqual(200, status)
                self.assertIn(f'href="/articles/{source_id}"', page)

    def test_unsupported_browser_answer_escapes_question(self):
        status, page = self.request(question="Can a <fictional-tag> tune a carburetor?")
        self.assertEqual(200, status)
        self.assertNotIn('href="/articles/', page)
        self.assertIn("&lt;fictional-tag&gt;", page)
        self.assertNotIn("<fictional-tag>", page)


class ServerHardeningTest(unittest.TestCase):
    def handler(self, assistant=None, **options):
        from app import make_handler

        class QuietHandler(make_handler(assistant or SupportAssistant.from_file(KNOWLEDGE_FILE), **options)):
            def log_message(self, format, *args):
                pass

        return QuietHandler

    def exchange(self, handler, raw):
        stream = InMemoryRequest(raw)
        handler(stream, ("127.0.0.1", 12345), None)
        head, body = stream.output.getvalue().split(b"\r\n\r\n", 1)
        status_line, _, fields = head.partition(b"\r\n")
        return int(status_line.split(b" ", 2)[1]), parse_headers(BytesIO(fields + b"\r\n\r\n")), body

    def get(self, handler, path):
        return self.exchange(handler, f"GET {path} HTTP/1.0\r\nHost: localhost\r\n\r\n".encode("ascii"))

    def test_health_endpoint_and_security_headers(self):
        handler = self.handler()
        status, headers, body = self.get(handler, "/healthz")
        self.assertEqual(200, status)
        self.assertEqual({"status": "ok"}, json.loads(body))
        self.assertEqual("application/json", headers["Content-Type"])
        bad_post = b"POST / HTTP/1.0\r\nContent-Type: text/plain\r\nContent-Length: 2\r\n\r\nhi"
        for expected, (status, headers, _) in ((200, self.get(handler, "/")), (404, self.get(handler, "/nope")),
                                               (400, self.exchange(handler, bad_post))):
            with self.subTest(status=expected):
                self.assertEqual(expected, status)
                for header in ("Content-Security-Policy", "X-Frame-Options", "X-Content-Type-Options",
                               "Referrer-Policy", "Permissions-Policy", "Cross-Origin-Opener-Policy"):
                    self.assertEqual(1, len(headers.get_all(header, [])), header)
                self.assertNotIn("Strict-Transport-Security", headers)
                self.assertNotIn("Python", headers["Server"])
        self.assertIn("Strict-Transport-Security", self.get(self.handler(production=True), "/")[1])

    def test_unexpected_errors_return_500_without_details(self):
        assistant = SupportAssistant.from_file(KNOWLEDGE_FILE)
        handler = self.handler(assistant)
        body = urlencode({"question": "Where is my receipt?"}).encode("ascii")
        raw = (b"POST / HTTP/1.0\r\nContent-Type: application/x-www-form-urlencoded\r\n"
               b"Content-Length: " + str(len(body)).encode() + b"\r\n\r\n" + body)
        with mock.patch.object(assistant, "answer", side_effect=RuntimeError("index unavailable")), \
                self.assertLogs("support", "ERROR") as logs:
            status, headers, page = self.exchange(handler, raw)
        self.assertEqual(500, status)
        self.assertNotIn(b"index unavailable", page)
        self.assertNotIn(b"Traceback", page)
        self.assertIn("Content-Security-Policy", headers)
        self.assertIn("index unavailable", "\n".join(logs.output))


@unittest.skipIf(sys.platform == "win32", "uses POSIX signals")
class ServerProcessTest(unittest.TestCase):
    def test_environment_settings_health_check_and_sigterm(self):
        environment = {**os.environ, "APP_HOST": "127.0.0.1", "APP_PORT": "0", "APP_ENV": "production"}
        process = subprocess.Popen([sys.executable, "app.py"], cwd=KNOWLEDGE_FILE.parent, env=environment, text=True,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            line = process.stdout.readline()
            self.assertIn("available at http://127.0.0.1:", line)
            with urlopen(line.split()[-1] + "/healthz", timeout=5) as response:
                self.assertEqual({"status": "ok"}, json.load(response))
                self.assertIn("Strict-Transport-Security", response.headers)
            process.send_signal(signal.SIGTERM)
            self.assertEqual(0, process.wait(timeout=10))
        finally:
            if process.poll() is None:
                process.kill()
            process.communicate()


if __name__ == "__main__":
    unittest.main()
