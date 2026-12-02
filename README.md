# Predictive Modeling for Agriculture

I wanted a forecast that could be rerun with public data and checked against a simple question: would last year’s yield have been just as good? This project predicts annual national cereal yield in kilograms per hectare. The inputs are five years of historical yields, so the model can be evaluated without using the year it predicts.

[Project guide](docs/agriculture.md) · [Source code](ml_suite/) · [Model files](models/) · [Portfolio case study](https://farhanali-98.github.io/portfolio/?project=ml-crop#work)

## Run locally

Use Python 3.11 or 3.12. From the repository root:

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
python -m ml_suite
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). On Windows PowerShell, use `.venv\Scripts\Activate.ps1` and `Copy-Item .env.example .env`. The bundled model runs locally without an API key. In VS Code, select the project’s virtual environment with **Python: Select Interpreter**, then use **Run and Debug → Agriculture forecast** to start the app.

## Verify and reproduce

```sh
python -m unittest discover -s tests -v
```

The [project guide](docs/agriculture.md) explains the inputs, workflow, results and limits. Install `requirements-train.txt` for the optional figure generator and any training extras described in the guide.

This project originated in [Farhan Ali’s applied ML collection](https://github.com/FarhanAli-98/medic/tree/main/projects/applied-ml).
