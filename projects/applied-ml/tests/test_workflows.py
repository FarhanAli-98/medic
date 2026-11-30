import io
import json
import os
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageEnhance
import numpy as np

from ml_suite.app import create_app
from ml_suite.face import Gallery
from ml_suite.fashion import load_hm, rank, train
from ml_suite.forecast import estimate

PROJECT = Path(__file__).resolve().parents[1]


def artifact(name):
    return json.loads((PROJECT / "models" / f"{name}.json").read_text(encoding="utf-8"))


class Workflows(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.app = create_app({"TESTING": True, "FACE_DB": self.root / "gallery.sqlite3"})
        self.client = self.app.test_client()
        self.assertEqual(self.client.get("/").status_code, 200)
        with self.client.session_transaction() as session:
            self.token = session["csrf"]

    def test_forecasts_and_future_holdout(self):
        for kind in ("crop", "energy"):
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

    def test_traffic_onnx_finds_signs_in_the_included_scene(self):
        response = self.client.post("/traffic", data={"csrf": self.token, "sample": "yes"})
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"data:image/jpeg;base64,", response.data)
        self.assertIn(b'class="entries"', response.data)
        response = self.client.post("/traffic", data={"csrf": self.token, "image": (io.BytesIO(b"bad"), "fake.jpg")})
        self.assertIn(b"selected image could not be read", response.data)

    def test_face_gallery_refuses_unknown_and_supports_delete(self):
        gallery = Gallery(self.root / "gallery.sqlite3")
        known = np.eye(128)[0]
        unknown = np.eye(128)[1]
        gallery.enroll("Local test class", [known, known])
        self.assertEqual(gallery.match(known)["label"], "Local test class")
        self.assertIsNone(gallery.match(unknown)["label"])
        with self.assertRaises(ValueError):
            gallery.enroll("Mixed examples", [known, unknown])
        self.assertEqual(self.client.post("/face", data={"action": "remove", "label": "Local test class"}).status_code, 400)
        result = self.client.post("/face", data={"csrf": self.token, "action": "remove", "label": "Local test class"})
        self.assertEqual(result.status_code, 303)
        self.assertEqual(gallery.people(), [])

    @unittest.skipUnless(os.getenv("FACE_SMOKE_PHOTO"), "Set FACE_SMOKE_PHOTO to a local test portrait to exercise ONNX models.")
    def test_face_photo_enrollment_and_inference(self):
        with Image.open(os.environ["FACE_SMOKE_PHOTO"]) as src:
            photo = src.convert("RGB")

        def upload(image):
            buf = io.BytesIO()
            image.save(buf, "JPEG")
            buf.seek(0)
            return buf, "portrait.jpg"

        response = self.client.post("/face", data={"csrf": self.token, "action": "enroll", "permission": "yes",
                                    "label": "Local portrait smoke",
                                    "portraits": [upload(photo), upload(ImageEnhance.Brightness(photo).enhance(.92))]})
        self.assertEqual(response.status_code, 303)
        response = self.client.post("/face", data={"csrf": self.token, "action": "match", "permission": "yes",
                                    "probe": upload(ImageEnhance.Contrast(photo).enhance(.95))})
        self.assertIn(b"Matched an enrolled participant", response.data)

    def test_fashion_model_responds_to_selection(self):
        model = artifact("fashion")
        selected = model["popular"][0]
        recommendations = rank(model, [selected])
        self.assertNotIn(selected, [x["id"] for x in recommendations])
        self.assertTrue(any(x["reason"] for x in recommendations))
        response = self.client.post("/fashion", data={"csrf": self.token, "items": selected})
        self.assertIn(b"Often associated with", response.data)

    def test_hm_csv_adapter_and_ranker_on_fixture(self):
        import pandas as pd

        (self.root / "articles.csv").write_text("article_id,prod_name,product_type_name\n0001,Shirt,Top\n0002,Pants,Trouser\n0003,Shoes,Footwear\n", encoding="utf-8")
        lines = ["customer_id,article_id,t_dat"]
        for person in range(10):
            lines.extend([f"p{person},0001,2020-09-01", f"p{person},0002,2020-09-02"])
        for person in range(7):
            lines.extend([f"q{person},0001,2020-09-01", f"q{person},0003,2020-09-03"])
        lines.append("q1,0002,2020-09-17")
        (self.root / "transactions_train.csv").write_text("\n".join(lines), encoding="utf-8")
        model = train(*load_hm(self.root, pd.Timestamp("2020-09-16"), 56))
        self.assertEqual(model["metrics"]["evaluated_users"], 1)
        self.assertEqual(rank(model, ["0001"])[0]["id"], "0002")
