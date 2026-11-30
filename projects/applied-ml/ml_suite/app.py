"""Run the five demonstrations on a loopback-only Flask server."""
import base64
import hmac
import io
import json
import os
import secrets
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, abort, redirect, render_template, request, session, url_for

from .face import FaceEncoder, Gallery
from .fashion import rank
from .forecast import estimate
from .photos import read_photo
from .traffic import detect

ROOT = Path(__file__).resolve().parents[1]
PAGES = {
    "crop": ("Cereal yield forecasting", "Estimate next year’s national cereal yield from five years of harvest history."),
    "energy": ("Appliance energy forecasting", "Estimate the household’s next hour of appliance use in watt-hours."),
    "traffic": ("Traffic sign detection", "Find and label German traffic sign families in a full road image."),
    "face": ("Opt-in facial recognition", "Train a small supervised gallery with photos from consenting participants."),
    "fashion": ("Personalized fashion recommendations", "Select a few products and explore suggestions learned from purchase history."),
}


def create_app(config=None):
    load_dotenv(ROOT / ".env")
    app = Flask(__name__)
    app.config.from_mapping(
        SECRET_KEY=os.getenv("APP_SECRET_KEY") or secrets.token_hex(32),
        MAX_CONTENT_LENGTH=24 * 1024 * 1024,
        MAX_FORM_PARTS=25,
        MODELS=ROOT / "models",
        FASHION_MODEL=os.getenv("FASHION_MODEL") or ROOT / "models" / "fashion.json",
        FACE_DB=os.getenv("FACE_DB") or ROOT / ".data" / "gallery.sqlite3",
        SESSION_COOKIE_SAMESITE="Strict",
    )
    if config:
        app.config.update(config)

    @lru_cache(maxsize=4)
    def read_model(path):
        with Path(path).open(encoding="utf-8") as file:
            return json.load(file)

    def model(name):
        location = app.config["FASHION_MODEL"] if name == "fashion" else Path(app.config["MODELS"]) / f"{name}.json"
        return read_model(location)

    @app.context_processor
    def navigation():
        if "csrf" not in session:
            session["csrf"] = secrets.token_urlsafe(32)
        return {"pages": PAGES, "csrf": session["csrf"]}

    @app.before_request
    def guard_post():
        if request.method == "POST":
            token = request.form.get("csrf", "")
            if not session.get("csrf") or not hmac.compare_digest(token.encode(), session["csrf"].encode()):
                abort(400, "Form expired. Reload the page and try again.")

    @app.after_request
    def private_responses(response):
        if request.endpoint == "face":
            response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; form-action 'self'")
        return response

    @app.get("/")
    def index():
        return render_template("home.html", page=None)

    @app.route("/forecast/<kind>", methods=["GET", "POST"])
    def forecast(kind):
        if kind not in {"crop", "energy"}:
            abort(404)
        trained = model(kind)
        examples = trained["examples"]
        if kind == "crop":
            cases = {case["label"]: case for case in examples}
        else:
            cases = {f'{case["time"][11:16]} on {case["time"][:10]}': case for case in examples[-8:]}
        example = cases.get(request.args.get("sample"), next(iter(cases.values())))
        values = [round(item, 2) for item in example["inputs"]]
        result, error = None, None
        if request.method == "POST":
            values = [request.form.get(f"value-{i}", "") for i in range(len(trained["features"]))]
            try:
                result = estimate(trained, values)
            except ValueError as exc:
                error = str(exc)
        return render_template("forecast.html", page=kind, trained=trained,
                               cases=cases, example=example, values=values, result=result, error=error)

    @app.route("/traffic", methods=["GET", "POST"])
    def traffic():
        artifact = model("traffic")
        result, photo, error = None, None, None
        if request.method == "POST":
            try:
                if request.form.get("sample") == "yes":
                    from PIL import Image

                    with Image.open(ROOT / "ml_suite" / "static" / "traffic-sample.webp") as chosen:
                        image = chosen.copy()
                else:
                    image = read_photo(request.files.get("image"))
                result = detect(image, Path(app.config["MODELS"]) / "traffic.onnx", artifact["threshold"])
                from PIL import ImageDraw

                brush = ImageDraw.Draw(image)
                for hit in result:
                    bbox = [round(v * edge) for v, edge in zip(hit["box"], image.size * 2, strict=True)]
                    brush.rectangle(bbox, outline="#43ebc4", width=max(image.width // 320, 2))
                    text = f'{hit["label"]} {hit["score"]:.0%}'
                    left, top = max(0, min(bbox[0], image.width - 120)), max(0, bbox[1] - 15)
                    brush.rectangle((left, top, left + 108, top + 14), fill="#142229")
                    brush.text((left + 2, top + 1), text, fill="#d4fff4")
                buffer = io.BytesIO()
                image.save(buffer, format="JPEG", quality=86)
                photo = base64.b64encode(buffer.getvalue()).decode()
            except ValueError as exc:
                error = str(exc)
        return render_template("traffic.html", page="traffic", trained=artifact, hits=result, photo=photo, error=error)

    @app.route("/face", methods=["GET", "POST"])
    def face():
        gallery = Gallery(app.config["FACE_DB"])
        result, error = None, None
        if request.method == "POST":
            action = request.form.get("action")
            try:
                if action == "remove":
                    gallery.remove(request.form.get("label", ""))
                    return redirect(url_for("face"), code=303)
                if action not in {"enroll", "match"}:
                    abort(400)
                if request.form.get("permission") != "yes":
                    raise ValueError("Confirm you have the participant’s permission.")
                encoder = FaceEncoder(Path(app.config["MODELS"]))
                if action == "enroll":
                    files = request.files.getlist("portraits")
                    if not 2 <= len(files) <= 6:
                        raise ValueError("Choose two to six photos.")
                    gallery.enroll(request.form.get("label", ""), [encoder.encode(read_photo(item))[0] for item in files])
                    return redirect(url_for("face"), code=303)
                vector, _ = encoder.encode(read_photo(request.files.get("probe")))
                result = gallery.match(vector)
            except ValueError as exc:
                error = str(exc)
        return render_template("face.html", page="face", people=gallery.people(), result=result, error=error)

    @app.route("/fashion", methods=["GET", "POST"])
    def fashion():
        trained = model("fashion")
        chosen = request.form.getlist("items") if request.method == "POST" else []
        chosen = [item for item in dict.fromkeys(chosen) if item in trained["items"]][:12]
        filtered = request.args.get("q", "").casefold().strip()[:80]
        matches = [item for item in trained["popular"] if filtered in trained["items"][item].casefold()][:24]
        choices = list(dict.fromkeys(chosen + matches))
        suggestions = rank(trained, chosen, limit=12)
        return render_template("fashion.html", page="fashion", trained=trained, choices=choices, picked=chosen,
                               query=filtered, result=suggestions)

    return app
