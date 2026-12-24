"""WSGI entry point for production servers: `gunicorn --config gunicorn.conf.py returns_review.wsgi:app`."""
import logging
import os

from .app import create_app

logging.basicConfig(level=os.getenv("APP_LOG_LEVEL", "INFO").upper(),
                    format="%(asctime)s %(levelname)s %(name)s %(message)s")
app = create_app()
