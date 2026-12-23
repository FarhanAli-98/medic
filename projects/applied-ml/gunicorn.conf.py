"""Gunicorn settings for production. Override any value with GUNICORN_CMD_ARGS."""
import os
from pathlib import Path

from dotenv import load_dotenv

# Read the same .env as `python -m ml_suite`. Variables already set in the environment win.
load_dotenv(Path(__file__).with_name(".env"))

bind = f'{os.getenv("APP_HOST", "127.0.0.1")}:{os.getenv("APP_PORT", "8000")}'
workers = int(os.getenv("WEB_CONCURRENCY", "2"))
threads = int(os.getenv("GUNICORN_THREADS", "4"))
timeout = 30
graceful_timeout = 20
max_requests = 1000
max_requests_jitter = 100
accesslog = "-"
errorlog = "-"
loglevel = os.getenv("APP_LOG_LEVEL", "info").lower()
