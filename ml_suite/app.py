"""Serve the project on a loopback-only Flask server."""
import hmac
import os
import secrets
import json
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, abort, redirect, render_template, request, session, url_for

from .forecast import estimate

ROOT = Path(__file__).resolve().parents[1]
PAGES = {'crop': ('Cereal yield forecasting', 'Estimate next year’s national cereal yield from five years of harvest history.')}


def create_app(config=None):
    load_dotenv(ROOT / ".env")
    app = Flask(__name__)
    app.config.from_mapping(
        SECRET_KEY=os.getenv("APP_SECRET_KEY") or secrets.token_hex(32),
        MAX_CONTENT_LENGTH=24 * 1024 * 1024,
        MAX_FORM_PARTS=25,
        MODELS=ROOT / "models",
        SESSION_COOKIE_SAMESITE="Strict",
    )
    if config:
        app.config.update(config)

    @lru_cache(maxsize=4)
    def read_model(path):
        with Path(path).open(encoding="utf-8") as file:
            return json.load(file)

    def model(name):
        return read_model(Path(app.config["MODELS"]) / f"{name}.json")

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
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; form-action 'self'")
        return response

    @app.get("/")
    def index():
        return redirect(url_for("forecast", kind="crop"))


    @app.route("/forecast/<kind>", methods=["GET", "POST"])
    def forecast(kind):
        if kind != "crop":
            abort(404)
        trained = model(kind)
        examples = trained["examples"]
        cases = {case["label"]: case for case in examples}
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

    return app
