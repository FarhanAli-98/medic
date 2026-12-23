# Predictive Modeling for Agriculture

I wanted a forecast that could be rerun with public data and checked against a simple question: would last year’s yield have been just as good? This project predicts annual national cereal yield in kilograms per hectare. The inputs are five years of historical yields, so the model can be evaluated without using the year it predicts.

[Project guide](docs/agriculture.md) · [Source code](ml_suite/) · [Model files](models/) · [Portfolio case study](https://farhanali-98.github.io/portfolio/?project=ml-crop#work)

## Run locally

Use Python 3.12 for the commands below. Run them from the folder containing `requirements.txt`.

```bash
python3.12 --version
python3.12 -m venv .venv
source .venv/bin/activate
python --version
python -m pip install -r requirements.txt
python -m ml_suite
```

If `python3.12` is unavailable on macOS, install it with `brew install python@3.12` and use `"$(brew --prefix python@3.12)/bin/python3.12"` to create the environment. On Windows, use `py -3.12 -m venv .venv` and activate it in PowerShell with `.venv\Scripts\Activate.ps1`.

If an existing `.venv` reports Python 3.9, deactivate it and move it aside before creating the Python 3.12 environment. A virtual environment uses the interpreter that created it. With Python 3.9, NumPy installation fails and the app may then report missing `dotenv` because dependency installation stopped.

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). The bundled model runs locally without an API key. Copy `.env.example` to `.env` only if you want to change the default configuration.

In VS Code, use **File → Open Folder** to open the project folder. Choose `.venv` with **Python: Select Interpreter**, then use **Run and Debug → Agriculture forecast**. On macOS, `open -a "Visual Studio Code" .` also opens the current directory if the `code` command is unavailable.

## Run in production

The development server above is for local use only. In production, set `APP_ENV=production` and a fixed `APP_SECRET_KEY`. Every worker must share the same key, or form submissions fail with "Form expired". The app refuses to start without one. Serve the app over HTTPS: production mode sets secure cookies and HSTS.

```sh
export APP_ENV=production
export APP_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')"
gunicorn --config gunicorn.conf.py ml_suite.wsgi:app
```

Or with Docker:

```sh
docker build -t crop-forecast .
docker run -p 8000:8000 -e APP_SECRET_KEY=... crop-forecast
```

Behind a reverse proxy or load balancer, set `APP_TRUSTED_PROXIES=1` so redirects and client addresses use the forwarded headers. `GET /healthz` returns `{"status": "ok"}` for load balancer and container health checks. Worker count is set with `WEB_CONCURRENCY` (default 2). All settings are listed in [.env.example](.env.example).

The app checks `models/crop.json` at startup and refuses to start if it is malformed. Retraining with `python -m ml_suite.forecast` writes the new model atomically. Restart the server to load it.

## Verify and reproduce

```sh
python -m unittest discover -s tests -v
```

The [project guide](docs/agriculture.md) explains the inputs, workflow, results and limits. Install `requirements-train.txt` for the optional figure generator and any training extras described in the guide.

This project originated in [Farhan Ali’s applied ML collection](https://github.com/FarhanAli-98/medic/tree/main/projects/applied-ml).
