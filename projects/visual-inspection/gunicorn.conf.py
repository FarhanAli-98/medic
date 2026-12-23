"""Gunicorn settings for production. Override any value with GUNICORN_CMD_ARGS."""
import os
from pathlib import Path

from dotenv import load_dotenv

# Read the same .env as `python -m returns_review`. Variables already set in the environment win.
load_dotenv(Path(__file__).with_name(".env"))

bind = f'{os.getenv("APP_HOST") or "127.0.0.1"}:{os.getenv("APP_PORT") or "8002"}'
workers = int(os.getenv("WEB_CONCURRENCY", "2"))
threads = int(os.getenv("GUNICORN_THREADS", "4"))
# Photo analysis waits up to 35 seconds for the vision provider.
timeout = 60
graceful_timeout = 20
max_requests = 1000
max_requests_jitter = 100
accesslog = "-"
errorlog = "-"
loglevel = os.getenv("APP_LOG_LEVEL", "info").lower()
