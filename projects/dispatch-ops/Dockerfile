FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    APP_ENV=production APP_HOST=0.0.0.0 APP_PORT=8001 DISPATCH_DB=/data/dispatch.sqlite3
WORKDIR /app

COPY app.py views.py style.css ./

# Run unprivileged. /data holds the SQLite database and is the only path the app writes to.
RUN useradd --create-home --uid 10001 app && mkdir /data && chown app:app /data
USER app
VOLUME /data

EXPOSE 8001
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD python -c "import os, urllib.request as u; u.urlopen('http://127.0.0.1:%s/healthz' % os.environ['APP_PORT'], timeout=2)"
CMD ["python", "app.py"]
