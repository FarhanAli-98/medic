FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    APP_ENV=production APP_HOST=0.0.0.0 APP_PORT=8000 FACE_DB=/data/gallery.sqlite3
WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY gunicorn.conf.py .
COPY models models
COPY ml_suite ml_suite

# Run unprivileged. /data holds the face gallery and is the only path the app writes to.
RUN useradd --create-home --uid 10001 app && mkdir /data && chown app:app /data
USER app
VOLUME /data

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=20s --retries=3 \
  CMD python -c "import os, urllib.request as u; u.urlopen('http://127.0.0.1:%s/healthz' % os.environ['APP_PORT'], timeout=2)"
CMD ["gunicorn", "--config", "gunicorn.conf.py", "ml_suite.wsgi:app"]
