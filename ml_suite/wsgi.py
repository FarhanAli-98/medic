"""WSGI entry point for production servers, e.g. `gunicorn ml_suite.wsgi:app`."""
import logging
import os

from .app import create_app

logging.basicConfig(level=os.getenv("APP_LOG_LEVEL", "INFO"),
                    format="%(asctime)s %(levelname)s %(name)s %(message)s")
app = create_app()
