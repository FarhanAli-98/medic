"""Gunicorn settings for production. Override any value with GUNICORN_CMD_ARGS."""
import os

bind = f'0.0.0.0:{os.getenv("APP_PORT", "8000")}'
workers = int(os.getenv("WEB_CONCURRENCY", "2"))
threads = int(os.getenv("GUNICORN_THREADS", "4"))
timeout = 30
graceful_timeout = 20
max_requests = 1000
max_requests_jitter = 100
accesslog = "-"
errorlog = "-"
loglevel = os.getenv("APP_LOG_LEVEL", "info").lower()
