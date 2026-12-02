"""Render figures for this project."""
from argparse import ArgumentParser
from io import BytesIO
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image


PROJECT = Path(__file__).resolve().parents[1]
DESTINATION = PROJECT / "ml_suite" / "static"
MODELS = PROJECT / "models"


def artifact(name):
    return json.loads((MODELS / f"{name}.json").read_text(encoding="utf-8"))


def figure(background):
    plt.rcParams.update({"font.family": "DejaVu Sans", "text.color": "#f4f7f4", "axes.labelcolor": "#d2dfdf",
                         "xtick.color": "#b8c8c9", "ytick.color": "#b8c8c9", "axes.edgecolor": "#4e646a"})
    return plt.figure(figsize=(12, 7.35), facecolor=background, dpi=110)


def title(fig, section, heading, detail, accent):
    fig.text(.065, .875, section, fontsize=13, color=accent, fontweight="bold")
    fig.text(.065, .762, heading, fontsize=33, fontweight="bold")
    fig.text(.065, .697, detail, fontsize=14, color="#c2d3d1")


def save(fig, name):
    buffer = BytesIO()
    fig.savefig(buffer, format="png", dpi=110, facecolor=fig.get_facecolor())
    buffer.seek(0)
    with Image.open(buffer) as bitmap:
        bitmap.convert("RGB").save(DESTINATION / f"{name}-cover.webp", quality=90)
    plt.close(fig)


def forecast_figure(kind):
    crop = kind == "crop"
    data = artifact(kind)
    examples = [item for item in data["examples"] if item["label"] == "Pakistan"] if crop else data["examples"]
    hue = "#95e1a6" if crop else "#ffd278"
    backdrop = "#0d2423" if crop else "#232339"
    fig = figure(backdrop)
    title(fig, "WORLD BANK  /  24 COUNTRIES" if crop else "UCI  /  HOUSEHOLD SENSOR DATA",
          "Cereal yield in Pakistan" if crop else "The next hour of appliance use",
          "Annual forecast and observations, 2019–2024" if crop else "Predicted and observed use across 48 holdout hours", hue)
    ax = fig.add_axes((.09, .17, .84, .44), facecolor=backdrop)
    positions = np.arange(len(examples))
    observed = [x["observed"] for x in examples]
    ax.fill_between(positions, [x["lower"] for x in examples], [x["upper"] for x in examples],
                    color=hue, alpha=.16, linewidth=0)
    ax.plot(positions, [x["prediction"] for x in examples], color=hue, lw=3, label="Model", marker="o" if crop else "")
    ax.plot(positions, observed, color="#eaf4f0", lw=1.8, linestyle="--", alpha=.85, label="Observed")
    ax.grid(axis="y", color="#bfc7c4", alpha=.19)
    ax.spines[["top", "right"]].set_visible(False)
    ax.set_xticks(positions if crop else [0, 12, 24, 36, 47],
                  [x["time"] for x in examples] if crop else ["Start", "+12h", "+24h", "+36h", "+47h"])
    ax.set_ylabel("kg / hectare" if crop else "Wh")
    ax.legend(loc="upper left", frameon=False, labelcolor="#eaf4f0", ncols=2)
    fig.text(.065, .065, f'Holdout MAE {data["metrics"]["mae"]:.0f} · Previous-value baseline {data["metrics"]["persistence_mae"]:.0f}',
             fontsize=15, color=hue)
    save(fig, kind)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.parse_args()
    forecast_figure('crop')
