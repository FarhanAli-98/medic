# Dispatch Desk

Dispatch Desk is a local logistics portfolio demo. A dispatcher can add deliveries and assign drivers. The assigned driver can record pickup, report a failed attempt, or confirm a handoff with a recipient code. The queue, delivery totals, and activity history reflect each accepted action.

The implementation, businesses, drivers, addresses, and records are synthetic. The workflow is inspired by delivery status and driver confirmations Farhan has worked with professionally.

## Run locally

From this directory, use Python 3.10 or newer. The app uses only the Python standard library and SQLite.

```sh
python3 app.py
```

Open `http://127.0.0.1:8001/`. The application listens on loopback. Its first launch creates `dispatch.sqlite3` and adds five deliveries and three drivers. Restarting preserves changes. Use a different path for a fresh demo or select another local port.

```sh
python3 app.py --db ./fresh-demo.sqlite3 --port 8011
```

## Run with Docker

```sh
docker build -t dispatch-desk .
docker run -p 8001:8001 -v dispatch-data:/data \
  -e APP_SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_hex(32))')" dispatch-desk
```

The container runs as an unprivileged user and keeps the SQLite database in the `/data` volume. `docker stop` finishes open requests and exits cleanly.

## Production settings

Each option can also be set with an environment variable. Command-line options take precedence.

| Variable | Default | Purpose |
| --- | --- | --- |
| `APP_ENV` | `development`, `production` in the image | `production` requires `APP_SECRET_KEY` and sends HSTS |
| `APP_SECRET_KEY` | Random for each start | Derives the form token, so open forms keep working across restarts and replicas |
| `APP_HOST` | `127.0.0.1`, `0.0.0.0` in the image | Listen address, as `--host` |
| `APP_PORT` | `8001` | Listen port, as `--port` |
| `DISPATCH_DB` | `dispatch.sqlite3`, `/data/dispatch.sqlite3` in the image | SQLite database, as `--db` |
| `APP_LOG_LEVEL` | `INFO` | Level for error logs |

`GET /healthz` returns `{"status": "ok"}` for container and load balancer checks. Every response carries security headers, and an unexpected error returns a plain 500 page while the traceback goes to the server log. The demo still has no accounts, so anyone who can reach it can act as any driver. Put a public deployment behind an authenticating proxy.

## Try the workflow

1. Open **Cedar Community Kitchen**, which starts pending, and assign a driver.
2. Use **Mark collected**. The acting-driver menu lets you try another name and see the request rejected.
3. Try a wrong recipient code, then confirm with `2714`. The activity history records the accepted handoff.
4. Open **Westfield Print Co.** to see a failed attempt. Use **Return to queue** to clear its assignment so you can dispatch it again.
5. Use **New delivery** to add a synthetic stop with your own four-digit code.

The pre-collected **Juniper Repair Studio** can also be confirmed with `5831`. **Oak & Finch Books** starts assigned and uses `1908` after collection. **Morrow Flower Shop** starts delivered. **Westfield Print Co.** uses `9436` after it is reopened, assigned, and collected.

## Rules and persistence

| Action | Required status | Result |
| --- | --- | --- |
| Assign or change driver | Pending or assigned | Assigned to a valid driver |
| Mark collected | Assigned | Collected by the assigned driver |
| Confirm delivery | Collected | Delivered after the assigned driver enters the matching recipient code |
| Report a failed attempt | Assigned or collected | Failed with a reason from the assigned driver |
| Return to queue | Failed | Pending with the driver assignment cleared |

SQLite writes each status update and its activity entry in one transaction. Repeated or out-of-order actions are rejected. Stored confirmation codes use salted digests, and browser forms carry an anti-CSRF token. Driver selection simulates actors in a single local session. A live deployment would need authenticated accounts, rate limiting, and an out-of-band recipient code workflow.

## Verify

```sh
python3 -m unittest -v
```

Tests use temporary SQLite databases and exercise delivery rules, audit history, persistence, concurrent retries, and the browser form handlers in memory. They also start the server process to check its environment settings, health check, missing-secret refusal, and SIGTERM shutdown.
