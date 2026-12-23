FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 APP_ENV=production APP_HOST=0.0.0.0 APP_PORT=8006
WORKDIR /app

COPY app.py support.py knowledge.json style.css ./

# Run unprivileged. The app keeps no state, so nothing in the container needs to be writable.
RUN useradd --create-home --uid 10001 app
USER app

EXPOSE 8006
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD python -c "import os, urllib.request as u; u.urlopen('http://127.0.0.1:%s/healthz' % os.environ['APP_PORT'], timeout=2)"
CMD ["python", "app.py"]
