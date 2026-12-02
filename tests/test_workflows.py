import unittest
from pathlib import Path
import json
from ml_suite.forecast import estimate

from ml_suite.app import create_app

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

    def test_forecasts_and_future_holdout(self):
        kind = 'crop'
        model = artifact(kind)
        sample = model["examples"][0]
        values = estimate(model, sample["inputs"])
        self.assertAlmostEqual(values["prediction"], sample["prediction"])
        self.assertLessEqual(values["lower"], values["prediction"])
        self.assertGreaterEqual(values["upper"], values["prediction"])
        self.assertLess(model["split"]["train"]["end"], model["split"]["test"]["start"])
        form = {f"value-{i}": x for i, x in enumerate(sample["inputs"])}
        response = self.client.post("/forecast/" + kind, data={**form, "csrf": self.token})
        self.assertIn(b"Estimated interval", response.data)
        response = self.client.post("/forecast/crop", data={"csrf": self.token, "value-0": "NaN"})
        self.assertIn(b"alert", response.data)
