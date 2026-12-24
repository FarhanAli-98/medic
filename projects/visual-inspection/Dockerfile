FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    APP_ENV=production APP_HOST=0.0.0.0 APP_PORT=8002 RETURNS_DB_PATH=/data/returns.sqlite3
WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY gunicorn.conf.py .
COPY returns_review returns_review

# Run unprivileged. /data holds the SQLite database and is the only path the app writes to.
RUN useradd --create-home --uid 10001 app && mkdir /data && chown app:app /data
USER app
VOLUME /data

EXPOSE 8002
HEALTHCHECK --interval=30s --timeout=3s --start-period=15s --retries=3 \
  CMD python -c "import os, urllib.request as u; u.urlopen('http://127.0.0.1:%s/healthz' % os.environ['APP_PORT'], timeout=2)"
CMD ["gunicorn", "--config", "gunicorn.conf.py", "returns_review.wsgi:app"]
