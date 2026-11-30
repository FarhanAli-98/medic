"""Opt-in facial recognition with pre-trained embeddings and local supervised enrollment."""
import json
import sqlite3
from contextlib import closing
from pathlib import Path

import numpy as np


class FaceEncoder:
    def __init__(self, model_directory):
        import cv2

        self.cv2 = cv2
        self.detect = cv2.FaceDetectorYN.create(str(model_directory / "yunet.onnx"), "", (320, 320), .85)
        self.recognize = cv2.FaceRecognizerSF.create(str(model_directory / "sface.onnx"), "")

    def encode(self, image):
        pixels = self.cv2.cvtColor(np.asarray(image), self.cv2.COLOR_RGB2BGR)
        self.detect.setInputSize((pixels.shape[1], pixels.shape[0]))
        _, faces = self.detect.detect(pixels)
        if faces is None or len(faces) != 1:
            raise ValueError("Use a photo containing exactly one well-lit, front-facing face.")
        face = faces[0]
        if min(face[2:4]) < 40:
            raise ValueError("Move closer or use a larger face crop.")
        feature = self.recognize.feature(self.recognize.alignCrop(pixels, face))[0]
        return unit(feature), face[4:14].reshape(5, 2)


def unit(values):
    vector = np.asarray(values, dtype=float)
    length = np.linalg.norm(vector)
    if not np.isfinite(length) or length < 1e-7:
        raise ValueError("The face embedding was unusable.")
    return vector / length


class Gallery:
    def __init__(self, database):
        self.database = Path(database)
        self.database.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as connection, connection:
            connection.execute("PRAGMA secure_delete = ON")
            connection.execute("CREATE TABLE IF NOT EXISTS profiles "
                               "(label TEXT PRIMARY KEY COLLATE NOCASE, centroid TEXT NOT NULL, samples INTEGER NOT NULL)")
        self.database.chmod(0o600)

    def connect(self):
        return sqlite3.connect(self.database, timeout=3)

    def enroll(self, label, samples):
        label = label.strip()
        if not label or len(label) > 48 or any(ord(c) < 32 for c in label):
            raise ValueError("Enter a display name between 1 and 48 characters.")
        if not 2 <= len(samples) <= 6:
            raise ValueError("Enroll with two to six photos of the consenting participant.")
        matrix = np.stack([unit(sample) for sample in samples])
        if not np.all((matrix @ matrix.T)[np.triu_indices(len(matrix), 1)] >= .40):
            raise ValueError("The enrollment photos do not look consistent. Retake them in even light.")
        vector = unit(matrix.mean(axis=0)).tolist()
        with closing(self.connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            if connection.execute("SELECT COUNT(*) FROM profiles").fetchone()[0] >= 30:
                raise ValueError("The gallery has reached 30 profiles.")
            try:
                connection.execute("INSERT INTO profiles VALUES (?, ?, ?)",
                                   (label, json.dumps(vector), len(samples)))
            except sqlite3.IntegrityError as exc:
                raise ValueError("Choose a new name or delete the existing profile first.") from exc

    def people(self):
        with closing(self.connect()) as connection:
            return connection.execute("SELECT label, samples FROM profiles ORDER BY label").fetchall()

    def remove(self, label):
        with closing(self.connect()) as connection, connection:
            connection.execute("PRAGMA secure_delete = ON")
            connection.execute("DELETE FROM profiles WHERE label = ?", (label,))

    def match(self, query, threshold=.50, margin=.08):
        vector = unit(query)
        with closing(self.connect()) as connection:
            entries = connection.execute("SELECT label, centroid FROM profiles").fetchall()
        if not entries:
            return {"label": None, "score": None, "reason": "Enroll a consenting participant first."}
        scores = sorted(((float(vector @ np.asarray(json.loads(center))), label) for label, center in entries), reverse=True)
        score, label = scores[0]
        ambiguous = len(scores) > 1 and score - scores[1][0] < margin
        if score < threshold or ambiguous:
            return {"label": None, "score": score, "reason": "No confident match in this gallery."}
        return {"label": label, "score": score, "reason": "Matched an enrolled participant."}
