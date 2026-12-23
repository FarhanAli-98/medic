import base64
import sqlite3
import unittest
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image

from returns_review.app import create_app
from returns_review.config import Settings
from returns_review.images import normalize_photo
from returns_review.models import InspectionReport
from returns_review.store import ReviewStore
from returns_review.vision import OpenAIVision, VisionUnavailable


def sample_report():
    return InspectionReport.model_validate({
        "summary": "The visible corner is compressed.",
        "findings": [{
            "view": "front-right", "verdict": "possible_damage",
            "observation": "A crease at the lower corner.",
            "box": {"x": 0.61, "y": 0.58, "width": 0.12, "height": 0.2},
        }],
    })


def image_bytes():
    buffer = BytesIO()
    Image.new("RGB", (640, 480), "#d4bdac").save(buffer, "PNG")
    return buffer.getvalue()


class SimulatedVision:
    def __init__(self):
        self.calls = 0
        self.fail = False

    def inspect(self, photos):
        self.calls += 1
        if self.fail:
            raise VisionUnavailable("Test outage")
        assert [photo.view for photo in photos] == ["front-right"]
        return sample_report()


class ReviewWorkspaceTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.settings = Settings(Path(temporary.name) / "returns.sqlite3")
        self.store = ReviewStore(self.settings.database)

    def connect(self, provider=None):
        app = create_app(self.settings, vision=provider)
        app.testing = True
        self.client = app.test_client()
        self.client.get("/", follow_redirects=True)
        with self.client.session_transaction() as session:
            self.csrf = session["csrf"]

    def upload(self, data=None):
        return self.client.post("/returns", data={
            "csrf": self.csrf,
            "item": "Demo box",
            "front-right": (BytesIO(image_bytes() if data is None else data), "photo.png"),
        })

    def test_seed_and_manual_review_persist(self):
        self.connect()
        seeded = self.client.get("/returns/RT-1842")
        self.assertIn(b"Illustrative finding", seeded.data)
        self.assertIn(b"1 of 3 recommended views", seeded.data)
        photo = self.client.get("/returns/RT-1842/photos/front-right")
        self.assertEqual(photo.mimetype, "image/jpeg")
        self.assertEqual(photo.headers["Cache-Control"], "no-store")
        photo.close()

        upload = self.upload()
        self.assertEqual(upload.status_code, 303)
        path = upload.location
        self.assertIn(b"This case uses manual photo review.", self.client.get(path).data)
        self.client.post(path + "/review", data={"csrf": self.csrf,
                                                "outcome": "damage_confirmed", "note": "Saw a crease."})
        self.client.post(path + "/review", data={"csrf": self.csrf, "outcome": "inconclusive"})
        self.connect()
        reviewed = self.client.get(path).data
        self.assertIn(b"Damage confirmed", reviewed)
        self.assertIn(b"Saw a crease.", reviewed)
        self.assertEqual(len(self.store.list_cases()), 2)

    def test_reject_invalid_photo_and_missing_csrf(self):
        self.connect()
        bad = self.upload(b"<svg onload='anything'/>")
        self.assertEqual(bad.status_code, 400)
        self.assertIn(b"could not be opened as a photo", bad.data)
        no_token = self.client.post("/returns/RT-1842/review", data={"outcome": "damage_confirmed"})
        self.assertEqual(no_token.status_code, 400)
        self.assertEqual(len(self.store.list_cases()), 1)

    def test_analyze_retry_then_report_still_requires_review(self):
        vision = SimulatedVision()
        self.connect(vision)
        path = self.upload().location
        self.assertIn(b"This sends the photos to OpenAI.", self.client.get(path).data)
        vision.fail = True
        failure = self.client.post(path + "/analyze", data={"csrf": self.csrf}, follow_redirects=True)
        self.assertIn(b"Your photos are saved", failure.data)
        vision.fail = False
        result = self.client.post(path + "/analyze", data={"csrf": self.csrf}, follow_redirects=True)
        self.assertIn(b"AI suggestion", result.data)
        self.assertIn(b"A crease at the lower corner.", result.data)
        self.assertIn(b"Save review", result.data)
        self.client.post(path + "/analyze", data={"csrf": self.csrf})
        self.assertEqual(vision.calls, 2)

    def test_analysis_lease_and_late_provider_response(self):
        self.connect()
        case_id = self.upload().location.rsplit("/", 1)[1]
        self.assertTrue(self.store.claim_analysis(case_id, "first"))
        self.assertFalse(self.store.claim_analysis(case_id, "second"))
        self.assertTrue(self.store.record_review(case_id, "inconclusive", "Need another angle."))
        self.store.finish_analysis(case_id, "first", sample_report())
        case, _ = self.store.get_case(case_id)
        self.assertIsNone(case["report"])
        self.assertEqual(case["outcome"], "inconclusive")


class VisionAdapterTests(unittest.TestCase):
    @patch("returns_review.vision.OpenAI")
    def test_payload_uses_responses_with_normalized_image(self, openai):
        call = openai.return_value.responses.parse
        call.return_value.output_parsed = sample_report()
        photo = normalize_photo("front-right", image_bytes())
        report = OpenAIVision("test-key", "gpt-4.1-mini").inspect([photo])
        self.assertEqual(report.findings[0].view, "front-right")
        kwargs = call.call_args.kwargs
        self.assertFalse(kwargs["store"])
        self.assertIs(kwargs["text_format"], InspectionReport)
        attachment = kwargs["input"][0]["content"][1]
        self.assertEqual(attachment["image_url"], "data:image/jpeg;base64," +
                         base64.b64encode(photo.jpeg).decode())
        call.return_value.output_parsed = None
        with self.assertRaises(VisionUnavailable):
            OpenAIVision("test-key", "gpt-4.1-mini").inspect([photo])


class ProductionSettingsTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.settings = Settings(Path(temporary.name) / "returns.sqlite3")

    def client(self, **changes):
        app = create_app(replace(self.settings, **changes))
        app.testing = True
        return app.test_client()

    def test_health_headers_and_error_pages(self):
        client = self.client()
        health = client.get("/healthz")
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json, {"status": "ok"})
        self.assertNotIn("Set-Cookie", health.headers)
        page = client.get("/returns/RT-1842")
        for header in ("Content-Security-Policy", "X-Frame-Options", "X-Content-Type-Options",
                       "Referrer-Policy", "Permissions-Policy", "Cross-Origin-Opener-Policy"):
            self.assertIn(header, page.headers)
        self.assertNotIn("Strict-Transport-Security", page.headers)
        missing = client.get("/returns/RT-UNKNOWN")
        self.assertEqual(missing.status_code, 404)
        self.assertIn(b"Back to the review queue", missing.data)
        expired = client.post("/returns/RT-1842/review", data={"outcome": "inconclusive"})
        self.assertEqual(expired.status_code, 400)
        self.assertIn(b"Reload the workspace", expired.data)

    def test_production_requires_secret_and_secures_cookies(self):
        with self.assertRaisesRegex(RuntimeError, "APP_SECRET_KEY"):
            create_app(replace(self.settings, production=True))
        client = self.client(production=True, secret_key="k" * 64)
        page = client.get("/returns/RT-1842")
        self.assertIn("Strict-Transport-Security", page.headers)
        self.assertIn("Secure", page.headers["Set-Cookie"])

    def test_trusted_hosts_come_from_the_environment(self):
        def settings(**environment):
            with patch.dict("os.environ", environment, clear=True), \
                    patch("returns_review.config.dotenv_values", return_value={}):
                return Settings.from_environment()

        self.assertEqual(settings().trusted_hosts, ("127.0.0.1", "localhost", "[::1]"))
        self.assertEqual(settings(APP_TRUSTED_HOSTS="returns.example.com, .app.github.dev").trusted_hosts,
                         ("returns.example.com", ".app.github.dev"))
        self.assertIsNone(settings(APP_TRUSTED_HOSTS="*").trusted_hosts)
        configured = settings(APP_ENV="production", APP_HOST="0.0.0.0", APP_PORT="9000")
        self.assertEqual((configured.production, configured.host, configured.port), (True, "0.0.0.0", 9000))

        client = self.client(trusted_hosts=("returns.example.com",))
        self.assertEqual(client.get("/", headers={"Host": "returns.example.com"}).status_code, 302)
        rejected = client.get("/", headers={"Host": "attacker.example"})
        self.assertEqual(rejected.status_code, 400)
        self.assertIn(b"Back to the review queue", rejected.data)
        self.assertEqual(self.client(trusted_hosts=None).get("/", headers={"Host": "attacker.example"}).status_code, 302)

    def test_unexpected_errors_are_logged_without_details(self):
        client = self.client()
        failure = sqlite3.OperationalError("database disk image is malformed")
        with patch.object(ReviewStore, "get_case", side_effect=failure), \
                self.assertLogs("returns_review.app", "ERROR") as logs:
            response = client.get("/returns/RT-1842")
        self.assertEqual(response.status_code, 500)
        self.assertNotIn(b"malformed", response.data)
        self.assertNotIn(b"Traceback", response.data)
        self.assertIn("malformed", "\n".join(logs.output))


if __name__ == "__main__":
    unittest.main()
