"""Train, serialize and evaluate the two time-ordered regression workflows."""
import argparse
import json
from pathlib import Path
from urllib.request import urlopen

import numpy as np
import pandas as pd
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
ENERGY_FEATURES = ["Last hour (Wh)", "Two hours ago (Wh)", "Three hours ago (Wh)", "Same hour yesterday (Wh)",
                   "Same hour last week (Wh)", "Prior 6-hour mean (Wh)", "Latest outdoor temperature (°C)",
                   "Latest indoor temperature (°C)", "Hour of day (0–23)", "Day of week (Monday=0)"]


def make_features(values, kind):
    try:
        base = np.asarray(values, dtype=float)
    except (TypeError, ValueError):
        raise ValueError("Enter a number in every field.") from None
    if base.shape[-1] != len(CROP_FEATURES if kind == "crop" else ENERGY_FEATURES):
        raise ValueError("Enter a value for every field.")
    if not np.isfinite(base).all() or abs(base).max() > 100_000:
        raise ValueError("Enter finite values with a magnitude below 100,000.")
    if kind == "crop":
        if (base[..., :4] < 0).any():
            raise ValueError("Yield observations must be non-negative.")
        return np.concatenate((base, (base[..., 0] - base[..., 1])[..., None]), axis=-1)
    hour, day = base[..., -2], base[..., -1]
    if (base[..., :6] < 0).any() or (hour % 1 != 0).any() or (day % 1 != 0).any():
        raise ValueError("Use non-negative usage and a whole hour and weekday.")
    if ((hour < 0) | (hour > 23) | (day < 0) | (day > 6)).any():
        raise ValueError("Use hours 0–23 and weekdays 0–6.")
    return np.concatenate((base[..., :-2], np.stack((
        np.sin(hour * np.pi / 12), np.cos(hour * np.pi / 12),
        np.sin(day * 2 * np.pi / 7), np.cos(day * 2 * np.pi / 7),
        (day >= 5).astype(float),
    ), axis=-1)), axis=-1)


def estimate(model, values):
    features = make_features(values, model["kind"])
    result = max(0, float(features @ np.asarray(model["coefficients"]) + model["intercept"]))
    low, high = model["residual_quantiles"]
    return {"prediction": result, "lower": max(0, result + low), "upper": max(0, result + high)}


def validate_model(model):
    """Reject a forecast artifact the app cannot serve, with a message naming the problem."""
    try:
        names = {"crop": CROP_FEATURES, "energy": ENERGY_FEATURES}[model["kind"]]
        if len(model["features"]) != len(names):
            raise ValueError("the feature list does not match the model kind")
        weights = np.asarray([*model["coefficients"], model["intercept"]], dtype=float)
        bounds = np.asarray(model["residual_quantiles"], dtype=float)
        if bounds.shape != (2,) or not np.isfinite(np.concatenate((weights, bounds))).all():
            raise ValueError("coefficients, intercept and interval must be finite numbers")
        if bounds[0] > bounds[1]:
            raise ValueError("interval bounds are reversed")
        for key in ("mae", "persistence_mae", "interval_coverage"):
            float(model["metrics"][key])
        if not model["examples"]:
            raise ValueError("there are no historical examples")
        try:
            features = make_features([case["inputs"] for case in model["examples"]], model["kind"])
        except ValueError:
            raise ValueError("an example has inputs the model cannot use") from None
        if features.shape[-1] != len(weights) - 1:
            raise ValueError("the coefficient count does not match the features")
    except (KeyError, TypeError) as exc:
        raise ValueError(f"Model artifact is missing or has a malformed field: {exc}") from None
    except ValueError as exc:
        raise ValueError(f"Model artifact is invalid: {exc}") from None
    return model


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


def energy_data(path):
    if not path:
        raise ValueError("Pass the extracted UCI energydata_complete.csv file.")
    raw = pd.read_csv(path, parse_dates=["date"]).set_index("date").sort_index()
    hours = raw.resample("h").agg(appliances=("Appliances", "sum"), observations=("Appliances", "count"),
                                  inside=("T1", "mean"), outside=("T_out", "mean"))
    hours.loc[hours.observations != 6, ["appliances", "inside", "outside"]] = np.nan
    usage = hours.appliances
    frame = pd.DataFrame({
        "value": usage, "last": usage.shift(1), "two": usage.shift(2), "three": usage.shift(3),
        "yesterday": usage.shift(24), "last_week": usage.shift(168),
        "average": usage.shift(1).rolling(6).mean(), "outside": hours.outside.shift(1),
        "inside": hours.inside.shift(1), "hour": hours.index.hour, "day": hours.index.dayofweek,
    }).dropna()
    samples = [(when.isoformat(), "Appliances", float(row[0]), [float(item) for item in row[1:]])
               for when, row in zip(frame.index, frame.to_numpy(), strict=True)]
    return samples, ["Appliances"]


def fit(kind, input_path, output=MODELS):
    samples, labels = (crop_data if kind == "crop" else energy_data)(input_path)
    raw = np.asarray([row[3] for row in samples])
    target = np.asarray([row[2] for row in samples])
    features = make_features(raw, kind)
    if kind == "crop":
        time = np.asarray([row[0] for row in samples])
        train, validation, test = time < 2014, (time >= 2014) & (time < 2019), time >= 2019
        names = CROP_FEATURES
    else:
        index = np.arange(len(samples))
        train, validation, test = index < len(index)*.65, (index >= len(index)*.65) & (index < len(index)*.8), index >= len(index)*.8
        names = ENERGY_FEATURES
    scaler = StandardScaler().fit(features[train])
    estimator = Ridge(alpha=5.0 if kind == "crop" else 12.0)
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
        "kind": kind, "features": names, "coefficients": coefficients.tolist(), "intercept": float(intercept),
        "residual_quantiles": [float(low), float(high)], "split": split,
        "metrics": {"mae": float(error.mean()), "rmse": float(np.sqrt((error**2).mean())),
                    "persistence_mae": float(np.abs(raw[test, 0] - target[test]).mean()),
                    "interval_coverage": float(((target[test] >= all_predictions[test]+low) &
                                                (target[test] <= all_predictions[test]+high)).mean())},
        "examples": [],
    }
    selected = ([i for i in tests if samples[i][1] in ("Pakistan", "Brazil", "United States", "India")]
                if kind == "crop" else list(tests[-48:]))
    for i in selected:
        when, name, observed, inputs = samples[i]
        model["examples"].append({"time": when, "label": name, "observed": observed, "inputs": inputs,
                                  **estimate(model, inputs)})
    output.mkdir(parents=True, exist_ok=True)
    (output / f"{kind}.json").write_text(json.dumps(model, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(kind, labels[:4], model["metrics"], split)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("crop", "energy"))
    parser.add_argument("--input", type=Path)
    parser.add_argument("--output", type=Path, default=MODELS)
    args = parser.parse_args()
    fit(args.kind, args.input, args.output)
