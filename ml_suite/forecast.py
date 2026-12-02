"""Train, serialize and evaluate the crop forecasting model."""
import argparse
import json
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
    base = np.asarray(values, dtype=float)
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


def crop_data(path):
    if path:
        _, payload = json.loads(path.read_text(encoding="utf-8"))
    else:
        with urlopen(WORLD_BANK, timeout=30) as response:
            _, payload = json.load(response)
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
    output.mkdir(parents=True, exist_ok=True)
    (output / "crop.json").write_text(json.dumps(model, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print("crop", labels[:4], model["metrics"], split)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path)
    parser.add_argument("--output", type=Path, default=MODELS)
    args = parser.parse_args()
    fit(args.input, args.output)
