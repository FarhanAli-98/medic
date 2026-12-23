"""Train, serialize and evaluate the crop forecasting model."""
import argparse
import json
import os
import tempfile
from pathlib import Path
from urllib.request import urlopen

import numpy as np
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler

MODELS = Path(__file__).resolve().parents[1] / "models"
COUNTRIES = "PAK IND BGD NPL LKA AUS USA GBR FRA DEU BRA MEX CAN ARG ZAF EGY KEN ETH CHN JPN THA VNM IDN PHL".split()
WORLD_BANK = (
    f"https://api.worldbank.org/v2/country/{';'.join(COUNTRIES)}/indicator/"
    "AG.YLD.CREL.KG?date=1980:2024&format=json&per_page=2000"
)
CROP_FEATURES = ["Last year (kg/ha)", "Two years ago (kg/ha)", "Three years ago (kg/ha)",
                 "Five-year mean (kg/ha)", "Five-year change (kg/ha)"]


def make_features(values):
    try:
        base = np.asarray(values, dtype=float)
    except (TypeError, ValueError):
        raise ValueError("Enter a number in every field.") from None
    if base.shape[-1] != len(CROP_FEATURES):
        raise ValueError("Enter a value for every field.")
    if not np.isfinite(base).all() or abs(base).max() > 100_000:
        raise ValueError("Enter finite values with a magnitude below 100,000.")
    if (base[..., :4] < 0).any():
        raise ValueError("Yield observations must be non-negative.")
    return np.concatenate((base, (base[..., 0] - base[..., 1])[..., None]), axis=-1)


def estimate(model, values):
    features = make_features(values)
    result = max(0, float(features @ np.asarray(model["coefficients"]) + model["intercept"]))
    low, high = model["residual_quantiles"]
    return {"prediction": result, "lower": max(0, result + low), "upper": max(0, result + high)}


def validate_model(model):
    """Reject a model artifact the app cannot serve, with a message naming the problem."""
    try:
        features, coefficients = model["features"], model["coefficients"]
        if len(features) != len(CROP_FEATURES) or len(coefficients) != len(CROP_FEATURES) + 1:
            raise ValueError("feature and coefficient counts do not match")
        values = [*coefficients, model["intercept"], *model["residual_quantiles"]]
        if len(model["residual_quantiles"]) != 2 or not np.isfinite(np.asarray(values, dtype=float)).all():
            raise ValueError("coefficients, intercept and interval must be finite numbers")
        if model["residual_quantiles"][0] > model["residual_quantiles"][1]:
            raise ValueError("interval bounds are reversed")
        for key in ("mae", "persistence_mae", "interval_coverage"):
            float(model["metrics"][key])
        if not model["examples"]:
            raise ValueError("no historical examples")
        for case in model["examples"]:
            if len(case["inputs"]) != len(CROP_FEATURES):
                raise ValueError(f"example {case['label']} {case['time']} has the wrong number of inputs")
    except (KeyError, TypeError) as exc:
        raise ValueError(f"Model artifact is missing or has a malformed field: {exc}") from None
    except ValueError as exc:
        raise ValueError(f"Model artifact is invalid: {exc}") from None
    return model


def parse_world_bank(document):
    """Return the data rows of a World Bank API response, or raise on an error or partial response."""
    if not isinstance(document, list) or len(document) != 2 or not isinstance(document[1], list):
        detail = document[0].get("message") if isinstance(document, list) and document and isinstance(document[0], dict) else None
        raise ValueError(f"Unexpected World Bank response: {detail or 'expected [metadata, rows]'}")
    meta, rows = document
    if int(meta.get("pages", 1)) > 1:
        raise ValueError("World Bank response spans several pages; raise per_page so one page holds every row.")
    return rows


def crop_data(path):
    if path:
        document = json.loads(Path(path).read_text(encoding="utf-8"))
    else:
        with urlopen(WORLD_BANK, timeout=30) as response:
            document = json.load(response)
    payload = parse_world_bank(document)
    groups = {}
    for row in payload:
        if row["value"] is None or row["countryiso3code"] not in COUNTRIES:
            continue
        name = row["country"]["value"]
        groups.setdefault(name, {})[int(row["date"])] = float(row["value"])
    samples = []
    for name, history in sorted(groups.items()):
        for year, value in sorted(history.items()):
            years = [year - step for step in range(1, 6)]
            if not all(item in history for item in years):
                continue
            recent = [history[item] for item in years]
            x = recent[:3] + [float(np.mean(recent)), recent[0] - recent[-1]]
            samples.append((year, name, value, x))
    return sorted(samples), sorted(groups)


def fit(input_path, output=MODELS):
    samples, labels = crop_data(input_path)
    raw = np.asarray([row[3] for row in samples])
    target = np.asarray([row[2] for row in samples])
    features = make_features(raw)
    time = np.asarray([row[0] for row in samples])
    train, validation, test = time < 2014, (time >= 2014) & (time < 2019), time >= 2019
    for key, mask in (("train", train), ("calibration", validation), ("test", test)):
        if not mask.any():
            raise ValueError(f"No complete five-year windows fall in the {key} period.")
    names = CROP_FEATURES
    scaler = StandardScaler().fit(features[train])
    estimator = Ridge(alpha=5.0)
    estimator.fit(scaler.transform(features[train]), target[train])
    coefficients = estimator.coef_ / scaler.scale_
    intercept = estimator.intercept_ - coefficients @ scaler.mean_
    all_predictions = np.maximum(0, features @ coefficients + intercept)
    residuals = target[validation] - all_predictions[validation]
    low, high = np.quantile(residuals, [.1, .9])
    error = np.abs(all_predictions[test] - target[test])
    tests = np.flatnonzero(test)
    split = {}
    for key, mask in (("train", train), ("calibration", validation), ("test", test)):
        positions = np.flatnonzero(mask)
        split[key] = {"rows": len(positions), "start": samples[positions[0]][0], "end": samples[positions[-1]][0]}
    model = {
        "kind": "crop", "features": names, "coefficients": coefficients.tolist(), "intercept": float(intercept),
        "residual_quantiles": [float(low), float(high)], "split": split,
        "metrics": {"mae": float(error.mean()), "rmse": float(np.sqrt((error**2).mean())),
                    "persistence_mae": float(np.abs(raw[test, 0] - target[test]).mean()),
                    "interval_coverage": float(((target[test] >= all_predictions[test]+low) &
                                                (target[test] <= all_predictions[test]+high)).mean())},
        "examples": [],
    }
    selected = [i for i in tests if samples[i][1] in ("Pakistan", "Brazil", "United States", "India")]
    for i in selected:
        when, name, observed, inputs = samples[i]
        model["examples"].append({"time": when, "label": name, "observed": observed, "inputs": inputs,
                                  **estimate(model, inputs)})
    validate_model(model)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    # Write to a temporary file first so a running server never reads a half-written model.
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=output, suffix=".tmp", delete=False) as file:
        file.write(json.dumps(model, indent=2, allow_nan=False) + "\n")
    os.replace(file.name, output / "crop.json")
    print("crop", labels[:4], model["metrics"], split)
    return model


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path)
    parser.add_argument("--output", type=Path, default=MODELS)
    args = parser.parse_args()
    try:
        fit(args.input, args.output)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"error: {exc}\n")
