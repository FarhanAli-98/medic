"""Render portfolio artwork from the shipped model artifacts and a benchmark road scene."""
from argparse import ArgumentParser
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image, ImageDraw

from .fashion import rank
from .traffic import detect, overlap, sign_family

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


def fashion_figure():
    data = artifact("fashion")
    item = next((sku for sku, name in data["items"].items() if name == "Silver Disco Handbag"), data["popular"][0])
    picks = rank(data, [item], limit=3)
    hue = "#ffb79e"
    fig = figure("#2c1b25")
    title(fig, "UCI ONLINE RETAIL  /  MODEL OUTPUT", "A feed shaped by purchases",
          "One catalog choice, three recommendations learned from purchase history.", hue)
    fig.text(.066, .592, "Selected item", color=hue, fontsize=14)
    fig.text(.066, .535, data["items"][item], fontsize=20, fontweight="bold")
    for y, pick in zip((.36, .26, .16), picks, strict=True):
        fig.text(.071, y, pick["name"], fontsize=19)
        fig.add_artist(plt.Line2D([.065, .94], [y-.033, y-.033], color="#5d424f", linewidth=1))
    fig.text(.066, .07, f'{len(data["items"])} catalog items · {data["metrics"]["evaluated_users"]} holdout shoppers', fontsize=15, color=hue)
    save(fig, "fashion")


def face_figure():
    hue = "#c2b2ff"
    fig = figure("#1f1c39")
    title(fig, "LOCAL GALLERY  /  NO REMOTE API", "Recognize an enrolled face",
          "Detection and alignment feed a supervised gallery that can also reject a match.", hue)
    ax = fig.add_axes((.075, .13, .36, .48), facecolor="#1f1c39")
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    from matplotlib.patches import Ellipse, Rectangle

    ax.add_patch(Rectangle((.17, .07), .66, .84, edgecolor=hue, lw=1.4, linestyle="--", fill=False))
    ax.add_patch(Ellipse((.50, .5), .48, .70, edgecolor="#978bd0", facecolor="#332852", lw=1.4))
    for x, y in [(.38, .61), (.61, .61), (.50, .48), (.41, .36), (.59, .36)]:
        ax.scatter(x, y, s=85, color=hue)
    for y, label, detail in [
        (.51, "Locate & align", "YuNet and five facial landmarks"),
        (.36, "Encode", "SFace produces a 128-value vector"),
        (.21, "Compare", "Cosine score with an unknown option"),
    ]:
        fig.text(.50, y, label, fontsize=19, fontweight="bold")
        fig.text(.50, y-.048, detail, fontsize=14, color=hue)
    save(fig, "face")


def traffic_figure(archive):
    report = artifact("traffic")
    with ZipFile(archive) as handle:
        rows = {}
        for row in handle.read("FullIJCNN2013/gt.txt").decode("ascii").splitlines():
            name, *numbers = row.split(";")
            *corners, label = map(int, numbers)
            rows.setdefault(name, []).append((np.asarray(corners) / [1360, 800, 1360, 800], sign_family(label)))
        test_groups = set(np.random.default_rng(42).permutation(90)[:14])
        best = (-1, None, None)
        for name, truth in rows.items():
            if int(name.split(".")[0]) // 10 not in test_groups:
                continue
            with Image.open(BytesIO(handle.read(f"FullIJCNN2013/{name}"))) as source:
                scene = source.convert("RGB")
            hits = detect(scene, MODELS / "traffic.onnx", report["threshold"])
            matched = [hit for hit in hits if any(hit["class_id"] == label and overlap(hit["box"], b) >= .5
                                                  for b, label in truth)]
            quality = sum(hit["score"] for hit in matched) - .45 * (len(hits)-len(matched))
            if quality > best[0]:
                best = (quality, scene, hits)
        _, road, hits = best
    road.save(DESTINATION / "traffic-sample.webp", lossless=True)
    cover = road.copy()
    draw = ImageDraw.Draw(cover)
    for hit in hits:
        x, y, x2, y2 = (round(v * edge) for v, edge in zip(hit["box"], cover.size * 2, strict=True))
        draw.rectangle((x, y, x2, y2), outline="#59ebce", width=4)
        text = f'{hit["label"]} {hit["score"]:.0%}'
        draw.rectangle((x, max(0, y-25), x+150, y), fill="#0f2830")
        draw.text((x+5, max(0, y-23)), text, fill="#d6fff4", font_size=17)
    cover.save(DESTINATION / "traffic-cover.webp", quality=89)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--traffic-archive", type=Path)
    args = parser.parse_args()
    forecast_figure("crop")
    forecast_figure("energy")
    fashion_figure()
    face_figure()
    if args.traffic_archive:
        traffic_figure(args.traffic_archive)
