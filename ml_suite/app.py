"""Serve the cereal yield forecast with Flask."""
import hmac
import json
import logging
import os
import secrets
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, abort, redirect, render_template, request, session, url_for
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix

from .forecast import estimate, validate_model

ROOT = Path(__file__).resolve().parents[1]
PAGES = {'crop': ('Cereal yield forecasting', 'Estimate next year’s national cereal yield from five years of harvest history.')}
log = logging.getLogger(__name__)


def case_key(case):
    return f'{case["label"]} {case["time"]}'


def load_model(path):
    with Path(path).open(encoding="utf-8") as file:
        trained = json.load(file)
    validate_model(trained)
    return trained


def create_app(config=None):
    load_dotenv(ROOT / ".env")
    production = os.getenv("APP_ENV", "development").lower() == "production"
    app = Flask(__name__)
    app.config.from_mapping(
        PRODUCTION=production,
        SECRET_KEY=os.getenv("APP_SECRET_KEY") or None,
        MAX_CONTENT_LENGTH=16 * 1024,
        MAX_FORM_PARTS=25,
        MODELS=Path(os.getenv("APP_MODELS_DIR") or ROOT / "models"),
        SESSION_COOKIE_SAMESITE="Strict",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SECURE=production,
        SEND_FILE_MAX_AGE_DEFAULT=3600 if production else 0,
    )
    if config:
        app.config.update(config)
    if not app.config["SECRET_KEY"]:
        if app.config["PRODUCTION"]:
            raise RuntimeError("APP_SECRET_KEY must be set when APP_ENV=production.")
        app.config["SECRET_KEY"] = secrets.token_hex(32)
    proxies = int(os.getenv("APP_TRUSTED_PROXIES", "0"))
    if proxies:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=proxies, x_proto=proxies, x_host=proxies)

    # Load and check the model once, so a broken artifact stops startup instead of the first request.
    models = {"crop": load_model(Path(app.config["MODELS"]) / "crop.json")}

    @app.context_processor
    def navigation():
        if "csrf" not in session:
            session["csrf"] = secrets.token_urlsafe(32)
        return {"pages": PAGES, "csrf": session["csrf"], "page": None, "error": None}

    @app.before_request
    def guard_post():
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
        if request.method == "POST" or response.mimetype == "text/html":
            headers.setdefault("Cache-Control", "no-store")
        return response

    @app.errorhandler(HTTPException)
    def http_error(exc):
        return render_template("error.html", status=exc.code, title=exc.name, message=exc.description), exc.code

    @app.errorhandler(Exception)
    def server_error(_exc):
        log.exception("Unhandled error on %s %s", request.method, request.path)
        return render_template("error.html", status=500, title="Something went wrong",
                               message="The forecast could not be produced. Try again shortly."), 500

    @app.get("/healthz")
    def health():
        return {"status": "ok", "model": "crop", "test_mae": round(models["crop"]["metrics"]["mae"], 1)}

    @app.get("/")
    def index():
        return redirect(url_for("forecast", kind="crop"))

    @app.route("/forecast/<kind>", methods=["GET", "POST"])
    def forecast(kind):
        if kind not in models:
            abort(404)
        trained = models[kind]
        cases = {case_key(case): case for case in sorted(trained["examples"], key=lambda c: (c["label"], c["time"]))}
        example = cases.get(request.args.get("sample"), next(iter(cases.values())))
        values = [round(item, 2) for item in example["inputs"]]
        result, error = None, None
        if request.method == "POST":
            values = [request.form.get(f"value-{i}", "").strip() for i in range(len(trained["features"]))]
            try:
                result = estimate(trained, values)
            except ValueError as exc:
                error = str(exc)
        return render_template("forecast.html", page=kind, trained=trained, cases=cases, example=example,
                               values=values, result=result, error=error), (422 if error else 200)

    return app
