import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ml_suite.app import create_app
from ml_suite.forecast import estimate, fit, parse_world_bank, validate_model

PROJECT = Path(__file__).resolve().parents[1]


def artifact(name):
    return json.loads((PROJECT / "models" / f"{name}.json").read_text(encoding="utf-8"))


class Workflows(unittest.TestCase):
    def setUp(self):
        self.app = create_app({"TESTING": True})
        self.client = self.app.test_client()
        self.assertEqual(self.client.get("/", follow_redirects=True).status_code, 200)
        with self.client.session_transaction() as session:
            self.token = session["csrf"]
        self.model = artifact("crop")
        self.sample = self.model["examples"][0]
        self.form = {f"value-{i}": x for i, x in enumerate(self.sample["inputs"])}

    def post(self, **fields):
        return self.client.post("/forecast/crop", data={**self.form, "csrf": self.token, **fields})

    def test_forecasts_and_future_holdout(self):
        values = estimate(self.model, self.sample["inputs"])
        self.assertAlmostEqual(values["prediction"], self.sample["prediction"])
        self.assertLessEqual(values["lower"], values["prediction"])
        self.assertGreaterEqual(values["upper"], values["prediction"])
        self.assertLess(self.model["split"]["train"]["end"], self.model["split"]["calibration"]["start"])
        self.assertLess(self.model["split"]["calibration"]["end"], self.model["split"]["test"]["start"])
        response = self.post()
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Estimated interval", response.data)

    def test_rejects_invalid_inputs(self):
        for bad, message in (("NaN", b"finite values"), ("abc", b"Enter a number in every field."),
                             ("", b"Enter a number in every field."), ("-5", b"non-negative"),
                             ("1e9", b"finite values")):
            response = self.post(**{"value-0": bad})
            self.assertEqual(response.status_code, 422, bad)
            self.assertIn(b'role="alert"', response.data)
            self.assertIn(message, response.data)
            self.assertNotIn(b"could not convert", response.data)

    def test_every_historical_case_can_be_loaded(self):
        page = self.client.get("/forecast/crop").get_data(as_text=True)
        self.assertEqual(page.count("<option"), len(self.model["examples"]))
        for case in self.model["examples"]:
            label = f'{case["label"]} {case["time"]}'
            page = self.client.get("/forecast/crop", query_string={"sample": label}).get_data(as_text=True)
            self.assertIn(f"<option selected>{label}</option>", page)
            self.assertIn(f'value="{round(case["inputs"][0], 2)}"', page)
        # An unknown sample falls back to the first case rather than failing.
        self.assertEqual(self.client.get("/forecast/crop?sample=Atlantis").status_code, 200)

    def test_csrf_is_required(self):
        self.assertEqual(self.client.post("/forecast/crop", data=self.form).status_code, 400)
        response = self.post(csrf="wrong")
        self.assertEqual(response.status_code, 400)
        self.assertIn(b"Form expired", response.data)

    def test_errors_headers_and_health(self):
        response = self.client.get("/forecast/energy")
        self.assertEqual(response.status_code, 404)
        self.assertIn(b"Back to the forecast", response.data)
        response = self.client.post("/forecast/crop", data={"csrf": self.token, "pad": "x" * 20_000})
        self.assertEqual(response.status_code, 413)
        response = self.client.get("/forecast/crop")
        for header in ("Content-Security-Policy", "X-Frame-Options", "X-Content-Type-Options", "Referrer-Policy"):
            self.assertIn(header, response.headers)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        health = self.client.get("/healthz")
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json["status"], "ok")

    def test_rejected_host_still_gets_a_styled_error_page(self):
        # A Host outside TRUSTED_HOSTS stops routing, so the error page cannot rely on url_for.
        app = create_app({"TESTING": True, "TRUSTED_HOSTS": ["localhost"]})
        response = app.test_client().get("/", headers={"Host": "attacker.example"})
        self.assertEqual(response.status_code, 400)
        self.assertIn(b"Back to the forecast", response.data)
        self.assertIn(b'href="/static/lab.css"', response.data)


class Configuration(unittest.TestCase):
    def test_production_requires_secret_key(self):
        with mock.patch.dict(os.environ, {"APP_ENV": "production", "APP_SECRET_KEY": ""}), \
                mock.patch("ml_suite.app.load_dotenv"):
            with self.assertRaises(RuntimeError):
                create_app()
        with mock.patch.dict(os.environ, {"APP_ENV": "production", "APP_SECRET_KEY": "k" * 64}), \
                mock.patch("ml_suite.app.load_dotenv"):
            app = create_app()
        self.assertTrue(app.config["SESSION_COOKIE_SECURE"])
        self.assertIn("Strict-Transport-Security", app.test_client().get("/healthz").headers)

    def test_broken_model_stops_startup(self):
        broken = artifact("crop")
        broken["coefficients"] = broken["coefficients"][:2]
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "crop.json").write_text(json.dumps(broken), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "coefficient"):
                create_app({"TESTING": True, "MODELS": folder})


class Training(unittest.TestCase):
    def world_bank(self):
        """A synthetic two-country response shaped like the World Bank API."""
        rows = []
        for code, name, base in (("PAK", "Pakistan", 2500), ("IND", "India", 2800)):
            for year in range(1980, 2025):
                value = base + 30 * (year - 1980) + (year % 3) * 40
                rows.append({"countryiso3code": code, "country": {"value": name}, "date": str(year), "value": value})
        rows.append({"countryiso3code": "PAK", "country": {"value": "Pakistan"}, "date": "1979", "value": None})
        return [{"page": 1, "pages": 1}, rows]

    def test_fit_from_saved_response(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder, "response.json")
            source.write_text(json.dumps(self.world_bank()), encoding="utf-8")
            with mock.patch("builtins.print"):
                model = fit(source, Path(folder, "out"))
            saved = json.loads(Path(folder, "out", "crop.json").read_text(encoding="utf-8"))
            self.assertEqual(saved, model)
            validate_model(saved)
            self.assertEqual(saved["split"]["test"], {"rows": 12, "start": 2019, "end": 2024})
            self.assertEqual({case["label"] for case in saved["examples"]}, {"Pakistan", "India"})
            self.assertEqual(list(Path(folder, "out").glob("*.tmp")), [])
            # The freshly trained model must be servable.
            app = create_app({"TESTING": True, "MODELS": Path(folder, "out")})
            self.assertEqual(app.test_client().get("/forecast/crop").status_code, 200)

    def test_rejects_error_and_paged_responses(self):
        with self.assertRaisesRegex(ValueError, "Invalid value"):
            parse_world_bank([{"message": "Invalid value"}])
        with self.assertRaisesRegex(ValueError, "several pages"):
            parse_world_bank([{"pages": 2}, []])


if __name__ == "__main__":
    unittest.main()
