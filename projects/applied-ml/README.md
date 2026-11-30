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
