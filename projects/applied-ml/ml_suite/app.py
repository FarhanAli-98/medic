"""Run the five demonstrations with Flask."""
import base64
import hmac
import io
import json
import logging
import os
import secrets
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, abort, redirect, render_template, request, session, url_for
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix

from .face import FaceEncoder, Gallery
from .fashion import rank, validate_model as validate_fashion
from .forecast import estimate, validate_model as validate_forecast
from .photos import read_photo
from .traffic import detect, validate_report as validate_traffic

ROOT = Path(__file__).resolve().parents[1]
PAGES = {
    "crop": ("Cereal yield forecasting", "Estimate next year’s national cereal yield from five years of harvest history."),
    "energy": ("Appliance energy forecasting", "Estimate the household’s next hour of appliance use in watt-hours."),
    "traffic": ("Traffic sign detection", "Find and label German traffic sign families in a full road image."),
    "face": ("Opt-in facial recognition", "Train a small supervised gallery with photos from consenting participants."),
    "fashion": ("Personalized fashion recommendations", "Select a few products and explore suggestions learned from purchase history."),
}
# Only the photo pages accept uploads; every other form gets the small MAX_CONTENT_LENGTH.
UPLOAD_PAGES = {"traffic", "face"}
log = logging.getLogger(__name__)


def case_key(case):
    """Name a crop case by country and year, so every year of a country can be loaded."""
    return f'{case["label"]} {case["time"]}'


def read_json(path):
    with Path(path).open(encoding="utf-8") as file:
        return json.load(file)


def load_models(models, fashion_model):
    """Load and check every artifact once, so a broken file stops startup instead of a later request."""
    loaded = {kind: validate_forecast(read_json(models / f"{kind}.json")) for kind in ("crop", "energy")}
    loaded["traffic"] = validate_traffic(read_json(models / "traffic.json"))
    loaded["fashion"] = validate_fashion(read_json(fashion_model))
    for name in ("traffic.onnx", "yunet.onnx", "sface.onnx"):
        if not (models / name).is_file():
            raise FileNotFoundError(f"Model file {models / name} is missing.")
    return loaded


def create_app(config=None):
    load_dotenv(ROOT / ".env")
    production = os.getenv("APP_ENV", "development").lower() == "production"
    app = Flask(__name__)
    app.config.from_mapping(
        PRODUCTION=production,
        SECRET_KEY=os.getenv("APP_SECRET_KEY") or None,
        MAX_CONTENT_LENGTH=64 * 1024,
        MAX_UPLOAD_LENGTH=24 * 1024 * 1024,
        MAX_FORM_PARTS=25,
        MODELS=ROOT / "models",
        FASHION_MODEL=os.getenv("FASHION_MODEL") or ROOT / "models" / "fashion.json",
        FACE_DB=os.getenv("FACE_DB") or ROOT / ".data" / "gallery.sqlite3",
        SESSION_COOKIE_SAMESITE="Strict",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SECURE=production,
        SEND_FILE_MAX_AGE_DEFAULT=3600 if production else None,
    )
    if config:
        app.config.update(config)
    if not app.config["SECRET_KEY"]:
        if app.config["PRODUCTION"]:
            raise RuntimeError("APP_SECRET_KEY must be set when APP_ENV=production. Every worker needs the same key.")
        app.config["SECRET_KEY"] = secrets.token_hex(32)
    proxies = int(os.getenv("APP_TRUSTED_PROXIES", "0"))
    if proxies:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=proxies, x_proto=proxies, x_host=proxies)

    models = load_models(Path(app.config["MODELS"]), app.config["FASHION_MODEL"])

    @app.context_processor
    def navigation():
        if "csrf" not in session:
            session["csrf"] = secrets.token_urlsafe(32)
        return {"pages": PAGES, "csrf": session["csrf"], "page": None, "error": None}

    @app.before_request
    def guard_post():
        if request.endpoint in UPLOAD_PAGES:
            request.max_content_length = app.config["MAX_UPLOAD_LENGTH"]
        if request.method == "POST":
            token = request.form.get("csrf", "")
            expected = session.get("csrf", "")
            if not expected or not hmac.compare_digest(token.encode(), expected.encode()):
                abort(400, "Form expired. Reload the page and try again.")

    @app.after_request
    def security_headers(response):
        headers = response.headers
        headers["X-Content-Type-Options"] = "nosniff"
        headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; form-action 'self'; "
            "base-uri 'none'; object-src 'none'")
        headers["X-Frame-Options"] = "DENY"
        headers["Referrer-Policy"] = "same-origin"
        headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        headers["Cross-Origin-Opener-Policy"] = "same-origin"
        if app.config["PRODUCTION"]:
            headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        if request.endpoint == "face" or request.method == "POST" or response.mimetype == "text/html":
            headers["Cache-Control"] = "no-store"
        return response

    @app.errorhandler(HTTPException)
    def http_error(exc):
        return render_template("error.html", title=exc.name, message=exc.description), exc.code

    @app.errorhandler(Exception)
    def server_error(_exc):
        log.exception("Unhandled error on %s %s", request.method, request.path)
        return render_template("error.html", title="Something went wrong",
                               message="The request could not be completed. Try again shortly."), 500

    @app.get("/healthz")
    def health():
        return {"status": "ok"}

    @app.get("/")
    def index():
        return render_template("home.html", page=None)

    @app.route("/forecast/<kind>", methods=["GET", "POST"])
    def forecast(kind):
        if kind not in {"crop", "energy"}:
            abort(404)
        trained = models[kind]
        examples = trained["examples"]
        if kind == "crop":
            cases = {case_key(case): case for case in sorted(examples, key=lambda case: (case["label"], case["time"]))}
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
        return render_template("forecast.html", page=kind, trained=trained, cases=cases, example=example,
                               values=values, result=result, error=error), (422 if error else 200)

    @app.route("/traffic", methods=["GET", "POST"])
    def traffic():
        artifact = models["traffic"]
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
        return render_template("traffic.html", page="traffic", trained=artifact, hits=result, photo=photo,
                               error=error), (422 if error else 200)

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
        return render_template("face.html", page="face", people=gallery.people(), result=result,
                               error=error), (422 if error else 200)

    @app.route("/fashion", methods=["GET", "POST"])
    def fashion():
        trained = models["fashion"]
        chosen = request.form.getlist("items") if request.method == "POST" else []
        chosen = [item for item in dict.fromkeys(chosen) if item in trained["items"]][:12]
        filtered = request.args.get("q", "").casefold().strip()[:80]
        matches = [item for item in trained["popular"] if filtered in trained["items"][item].casefold()][:24]
        choices = list(dict.fromkeys(chosen + matches))
        suggestions = rank(trained, chosen, limit=12)
        return render_template("fashion.html", page="fashion", trained=trained, choices=choices, picked=chosen,
                               query=filtered, result=suggestions)

    return app
