# Applied ML projects

Five working machine-learning applications by Farhan Ali. Each project includes the input data or its source, a training or enrollment workflow, and a way to try the model. The five applications run from one local web server.

| Project | What to try | Code and evidence |
| --- | --- | --- |
| [Predictive modeling for agriculture](docs/agriculture.md) | Change the last five years of cereal yields and forecast the next national harvest | [Training and inference](ml_suite/forecast.py), [fitted model and holdout](models/crop.json) |
| [Energy consumption prediction](docs/energy.md) | Change recent usage and temperature inputs to estimate the next hour of appliance demand | [Training and inference](ml_suite/forecast.py), [fitted model and holdout](models/energy.json) |
| [Deep-learning traffic sign detection](docs/traffic.md) | Run a benchmark road scene or upload an image to find signs and draw boxes | [CNN and inference](ml_suite/traffic.py), [ONNX model](models/traffic.onnx), [holdout results](models/traffic.json) |
| [Facial recognition with supervised learning](docs/face.md) | Enroll a consenting participant with labeled photos, then compare a new photo or delete the profile | [Encoder and gallery](ml_suite/face.py), [YuNet](models/yunet.onnx), [SFace](models/sface.onnx) |
| [H&M personalized fashion recommendations](docs/fashion.md) | Select catalog items and get recommendations learned from past purchases | [Training and ranking](ml_suite/fashion.py), [public UCI model](models/fashion.json), local H&M data adapter |

## Run locally

Use Python 3.11 or 3.12. Clone the repository, then run these commands from `projects/applied-ml`.

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
python -m ml_suite
```

Visit [http://127.0.0.1:8000](http://127.0.0.1:8000). On Windows PowerShell, activate with `.venv\Scripts\Activate.ps1` and copy with `Copy-Item .env.example .env`. The included artifacts run without credentials or an external inference API.

The optional variables in [.env.example](.env.example) set the local port, signing secret, face-gallery location, and fashion model file. The face gallery and any locally trained H&M artifact are private workspace files. Use the run and training commands from this directory so relative paths resolve here.

## Run with Docker

```sh
docker build -t applied-ml .
docker run -p 8000:8000 -v applied-ml-data:/data \
  -e APP_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')" applied-ml
```

The image serves the app with gunicorn as an unprivileged user, in production mode, and keeps the face gallery in the `/data` volume. Production mode marks the session cookie `Secure`, so put the container behind HTTPS. To try the image over plain HTTP on your own machine, also pass `-e APP_ENV=development`.

## Production settings

`python -m ml_suite` is the development server. In production, run `gunicorn --config gunicorn.conf.py ml_suite.wsgi:app` (the Docker image does this) with these variables:

| Variable | Default | Purpose |
| --- | --- | --- |
| `APP_ENV` | `development`, `production` in the image | `production` requires `APP_SECRET_KEY` and sends secure cookies and HSTS |
| `APP_SECRET_KEY` | Generated per process in development | Signs sessions and form tokens. All workers must share it, so production refuses to start without one |
| `APP_HOST` | `127.0.0.1`, `0.0.0.0` in the image | Listen address |
| `APP_PORT` | `8000` | Listen port |
| `APP_TRUSTED_PROXIES` | `0` | Number of reverse proxies whose `X-Forwarded-*` headers are trusted |
| `FACE_DB` | `.data/gallery.sqlite3`, `/data/gallery.sqlite3` in the image | SQLite face gallery |
| `FASHION_MODEL` | `models/fashion.json` | Recommender artifact, such as a private H&M model |
| `WEB_CONCURRENCY` | `2` | Gunicorn worker processes |
| `GUNICORN_THREADS` | `4` | Threads per worker |
| `APP_LOG_LEVEL` | `INFO` | Log level |

`GET /healthz` returns `{"status": "ok"}` for container and load balancer checks. The app checks every model artifact at startup and refuses to start if one is missing or malformed. Form posts are limited to 64 KB, and the traffic and face pages accept uploads up to 24 MB. Errors show a short message and are logged with their traceback on the server.

The app has no sign-in. Anyone who can reach it can enroll, match, and delete face profiles, so put a public deployment behind an authenticating proxy or keep it to consenting test participants.

## Evaluation results

Forecasts are evaluated on later observations. The detector is evaluated on held-out road scenes. Each baseline uses the same holdout as its model.

| Workflow | Evaluation set | Outcome | Evidence |
| --- | --- | --- | --- |
| Cereal yield forecast | 144 country-years, 2019–2024 | Mean absolute error of 235 kg/ha versus 284 kg/ha for carrying forward the previous year's yield | [World Bank data and fitted model](docs/agriculture.md) |
| Hourly energy forecast | 624 UCI holdout hours | Mean absolute error of 181 Wh versus 188 Wh for repeating the last reading | [Meter dataset and fitted model](docs/energy.md) |
| Traffic sign detector | 140 German Traffic Sign Detection Benchmark scenes | 41.4% precision and 30.1% recall at a box overlap threshold of 0.5 | [Detector and test metrics](docs/traffic.md) |
| Local face gallery | Functional checks of enrollment, matching, rejection, and deletion | Verification covers app behavior. Recognition accuracy across a wider population remains unmeasured. | [Enrollment and matching method](docs/face.md) |
| Fashion recommender | 144 eligible shoppers in the UCI retail holdout | Recall@12 of 43.4% versus 46.8% for the popularity baseline | [Public data and H&M training adapter](docs/fashion.md) |

Each guide links to the individual result files or test procedure, where you can check the measurements and their limits.

## How it fits together

```mermaid
flowchart LR
    A[Source dataset] --> B[Training and held-out evaluation]
    B --> C[Versioned model artifact]
    D[Form, road photo, or product picks] --> E[Input validation]
    C --> F[Local inference]
    E --> F
    F --> G[Prediction, boxes, or ranked results]
    H[Consented enrollment photos] --> I[YuNet and SFace]
    I --> J[Local supervised gallery]
    J --> F
```

Training and media rendering are separate from serving. The application uses portable JSON for forecasts and the recommender, ONNX for the detector and face components, and SQLite for enrollment. Each project page links its dataset, explains the split or enrollment, and records what the evaluation can support.

## Reproduce the figures and run checks

Install the training extras only when you need to retrain the models or make figures. The traffic training guide adds PyTorch separately.

```sh
python -m pip install -r requirements-train.txt
python -m ml_suite.figures --traffic-archive /path/to/FullIJCNN2013.zip
python -m unittest discover -s tests -v
```
