# Visual Inspection for Returns

A runnable local workspace for reviewing return photos. Open the included parcel sample, add an item with up to three views, inspect the evidence, and record a human review in SQLite. An optional OpenAI adapter suggests visible findings and approximate evidence areas for uploaded photos.

![Design preview of the illustrative parcel case](../../docs/research/prototypes/visual-inspection.webp)

## Run locally

Use Python 3.11 or newer. From `projects/visual-inspection`:

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
python -m returns_review
```

Open [http://127.0.0.1:8002](http://127.0.0.1:8002). On Windows PowerShell, use `.venv\Scripts\Activate.ps1` and `Copy-Item .env.example .env`.

You can explore the seeded sample and review uploads manually with the default settings. For vision analysis, put your API key in `OPENAI_API_KEY` in your local `.env`, restart, and choose **Analyze photos** on an uploaded return. The sample shows a prewritten illustrative finding. Uploaded photos are sent to OpenAI when you select **Analyze photos**. Use photos you can share with the configured provider. The final decision is recorded by a reviewer.

| Variable | Default | Purpose |
| --- | --- | --- |
| `OPENAI_API_KEY` | Empty | Enables optional vision analysis |
| `OPENAI_MODEL` | `gpt-4.1-mini` | Vision-capable Responses API model with structured outputs |
| `APP_PORT` | `8002` | Port for the local server |
| `RETURNS_DB_PATH` | `.data/returns.sqlite3` | SQLite data file, relative to this project or an absolute path |
| `APP_SECRET_KEY` | Generated at startup | Set a private random value to retain form sessions across restarts |

Shell variables take precedence over `.env`. Keep your local `.env` private. The server listens on the loopback address and is designed for a local demo.

## Run with Docker

```sh
docker build -t returns-review .
docker run -p 8002:8002 -v returns-data:/data \
  -e APP_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')" returns-review
```

Add `-e OPENAI_API_KEY=...` to enable analysis. The image serves the app with gunicorn as an unprivileged user, in production mode, and keeps the SQLite database in the `/data` volume. Production mode marks the session cookie `Secure`, so put the container behind HTTPS. To try the image over plain HTTP on your own machine, also pass `-e APP_ENV=development`.

## Production settings

`python -m returns_review` is the development server. In production, run `gunicorn --config gunicorn.conf.py returns_review.wsgi:app` (the Docker image does this). These variables add to the table above:

| Variable | Default | Purpose |
| --- | --- | --- |
| `APP_ENV` | `development`, `production` in the image | `production` requires `APP_SECRET_KEY` and sends secure cookies and HSTS |
| `APP_SECRET_KEY` | Generated at startup in development | Required in production. All workers must share it, or forms fail with "Reload the workspace" |
| `APP_HOST` | `127.0.0.1`, `0.0.0.0` in the image | Listen address |
| `APP_TRUSTED_HOSTS` | `127.0.0.1,localhost,[::1]` | Comma-separated host names the app answers to. A leading dot allows subdomains, and `*` turns the check off |
| `APP_TRUSTED_PROXIES` | `0` | Number of reverse proxies whose `X-Forwarded-*` headers are trusted |
| `RETURNS_DB_PATH` | `.data/returns.sqlite3`, `/data/returns.sqlite3` in the image | SQLite data file |
| `WEB_CONCURRENCY` | `2` | Gunicorn worker processes |
| `GUNICORN_THREADS` | `4` | Threads per worker |
| `APP_LOG_LEVEL` | `INFO` | Log level |

Requests with any other `Host` header get a 400 response, so set `APP_TRUSTED_HOSTS` to the public name, for example `returns.example.com`. Include the name your health checker sends if it does not connect to `127.0.0.1`, or use `*` when a proxy already checks the host. `GET /healthz` returns `{"status": "ok"}`. Errors show a short message and are logged with their traceback on the server.

The workspace has no sign-in. Anyone who can reach it can add returns and record reviews, and with `OPENAI_API_KEY` set, send photos for analysis on your account. Put a public deployment behind an authenticating proxy.

## Architecture

| Module | Responsibility |
| --- | --- |
| [`app.py`](returns_review/app.py) | Form validation, upload, observation review, and server-rendered pages |
| [`images.py`](returns_review/images.py) | Validate and normalize images before storing or analyzing them |
| [`models.py`](returns_review/models.py) | Structured observations and normalized evidence locations |
| [`vision.py`](returns_review/vision.py) | OpenAI adapter with a bounded request and validated response |
| [`store.py`](returns_review/store.py) | Atomic SQLite writes for cases, photos, analysis, and review decisions |
| [`config.py`](returns_review/config.py) | Load project-local configuration |

Photos and return records commit together. Analysis is a separate action, so a provider failure leaves the photos available for manual review. An analysis lease prevents overlapping requests for the same return. Review results remain authoritative if an analysis finishes later.

## Verify locally

```sh
python -m unittest -v
```

The tests exercise sample loading, upload validation, review persistence, and the analysis path with a simulated provider. They also cover the health endpoint, security headers, error pages, the production secret requirement, and trusted host names.
