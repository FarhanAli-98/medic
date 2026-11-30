"""Render the pull request's figures using the projects' real evaluation code."""
from pathlib import Path
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle
import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT / name) for name in ("delivery-eta", "inventory-forecast", "nearby-offers")]

from backtest import evaluate as inventory_backtest
from eta import ETAIntervals, metrics, simulate as delivery_data
from evaluate import evaluate as offer_evaluation, simulate as offer_data
from forecast import generate, LagForecaster, reorder
from ranker import Ranker

BG = "#111821"
PANEL = "#1a2532"
INK = "#f3f6fa"
MUTED = "#b5c5d5"
GRID = "#354659"


def canvas(title, description, accent):
    plt.rcParams.update({
        "font.family": "DejaVu Sans",
        "font.size": 11,
        "text.color": INK,
        "axes.labelcolor": MUTED,
        "xtick.color": MUTED,
        "ytick.color": MUTED,
    })
    fig = plt.figure(figsize=(12, 6.8), dpi=130, facecolor=BG)
    fig.text(.055, .909, title, fontsize=26, weight="bold")
    fig.text(.055, .846, description, fontsize=12, color=MUTED)
    chart = fig.add_axes((.080, .17, .575, .58), facecolor=PANEL)
    facts = fig.add_axes((.708, .17, .237, .58), facecolor=PANEL)
    facts.set_xticks([])
    facts.set_yticks([])
    for border in facts.spines.values():
        border.set_color(GRID)
    fig.add_artist(plt.Line2D([.055, .945], [.794, .794], color=accent, alpha=.65))
    return fig, chart, facts


def axes(ax, xlabel, ylabel, grid="y"):
    ax.set(xlabel=xlabel, ylabel=ylabel)
    ax.spines[["right", "top"]].set_visible(False)
    ax.spines[["left", "bottom"]].set_color(GRID)
    ax.grid(axis=grid, color=GRID, alpha=.65)
    ax.set_axisbelow(True)


def facts_panel(panel, heading, facts, accent):
    panel.text(.09, .88, heading, fontsize=12, color=accent, weight="bold", transform=panel.transAxes)
    for i, (label, value) in enumerate(facts):
        top = .75 - i * .205
        panel.text(.09, top, value, fontsize=16, weight="bold", va="top", transform=panel.transAxes)
        panel.text(.09, top - .083, label, fontsize=9, color=MUTED, va="top", transform=panel.transAxes)


def save(fig, directory, note):
    fig.text(.055, .046, note, color=MUTED, fontsize=9.5)
    fig.savefig(ROOT / directory / "workflow.png", dpi=130, facecolor=BG)
    plt.close(fig)


def delivery_preview():
    accent = "#74e3c0"
    train, calibration, holdout = delivery_data()
    model = ETAIntervals().fit(train).calibrate(calibration)
    lower, median, upper = model.predict(holdout.x)
    measured = metrics(holdout.y, lower, median, upper)
    window = slice(0, 14)
    positions = np.arange(1, 15)
    fig, chart, facts = canvas("Delivery ETA and arrival uncertainty",
                               "A forecast and arrival window for each of 14 held-out deliveries.", accent)
    chart.fill_between(positions, lower[window], upper[window], color=accent, alpha=.20, label="Prediction interval")
    chart.plot(positions, median[window], color=accent, linewidth=2.2, label="Estimated ETA")
    chart.scatter(positions, holdout.y[window], color=INK, s=25, zorder=3, label="Simulated duration")
    chart.set_xticks([1, 4, 7, 10, 14])
    axes(chart, "Holdout delivery", "Minutes")
    chart.legend(loc="upper center", frameon=False, labelcolor=INK, ncols=3, fontsize=9)
    chart.margins(x=.04, y=.18)
    facts_panel(facts, "Across the holdout", [
        ("Evaluation deliveries", str(len(holdout.y))),
        ("Interval coverage", f'{measured["coverage"]:.1%}'),
        ("Median absolute error", f'{measured["median_absolute_error"]:.1f} min'),
    ], accent)
    save(fig, "delivery-eta", "Seeded delivery simulation. Model fitted and calibrated before evaluating the holdout.")


def inventory_preview():
    accent = "#ffd078"
    history = generate()
    forecast = LagForecaster().fit(history).predict()
    evaluation = inventory_backtest(history)
    quantity = reorder(forecast, on_hand=110, inbound=50, buffer=25)
    fig, chart, facts = canvas("Seven-day inventory forecast",
                               "Earlier demand feeds a recursive forecast and a replenishment calculation.", accent)
    observed_days = np.arange(-13, 1)
    forecast_days = np.arange(0, len(forecast) + 1)
    chart.axvspan(.5, len(forecast) + .5, color=accent, alpha=.09)
    chart.plot(observed_days, history[-14:], color="#a9b9d5", marker="o", markersize=3, label="Recorded in simulation")
    chart.plot(forecast_days, np.r_[history[-1], forecast], color=accent, marker="o", markersize=4, label="Forecast")
    chart.set_xticks([-13, -10, -7, -4, -1, 1, 4, 7])
    axes(chart, "Days from forecast origin", "Units per day")
    chart.legend(loc="upper left", frameon=False, labelcolor=INK, fontsize=9)
    chart.margins(x=.035, y=.20)
    facts_panel(facts, "Replenishment", [
        ("Forecast demand, next 7 days", f"{sum(forecast):.0f} units"),
        ("Suggested reorder", f"{quantity} units"),
        ("Holdout WAPE", f'{evaluation["gradient_boosting"]["wape"]:.1%}'),
    ], accent)
    save(fig, "inventory-forecast", "Generated daily demand. Reorder uses 110 on hand, 50 inbound, and a 25-unit buffer.")


def offers_preview():
    accent = "#c8b4ff"
    training, holdout = offer_data()
    user, records = next(session for session in holdout if session[0].preferences)
    by_distance = [(offer, dist) for offer, dist, _ in records]
    ranked = Ranker().fit(training).rank(user, by_distance)[:5]
    evaluation = offer_evaluation()["returning"]["learned"]
    fig, chart, panel = canvas("Ranking nearby offers",
                                "Filter active offers within 5 km, then rank by distance, discount, and preference.", accent)
    # A local tangent-plane approximation for display. Eligibility uses the project's Haversine retrieval.
    def local(offer):
        latitude_scale = 111.195
        longitude_scale = latitude_scale * np.cos(np.radians(user.lat))
        return (offer.lon - user.lon) * longitude_scale, (offer.lat - user.lat) * latitude_scale

    x, y = zip(*(local(offer) for offer, _ in by_distance), strict=True)
    chart.scatter(x, y, s=14, color="#7893a9", alpha=.67)
    chart.scatter([0], [0], marker="+", color=INK, s=100, zorder=3)
    chart.add_patch(Circle((0, 0), 5, linewidth=1.3, linestyle="--", edgecolor="#829bb9", fill=False))
    for i, (offer, _) in enumerate(ranked, 1):
        x, y = local(offer)
        chart.scatter([x], [y], s=192, color=accent, edgecolor=BG, linewidth=1, zorder=4)
        chart.text(x, y, str(i), color=BG, va="center", ha="center", fontsize=9, weight="bold", zorder=5)
    axes(chart, "East / west (km)", "North / south (km)", "both")
    chart.set(xlim=(-5.5, 5.5), ylim=(-5.5, 5.5), aspect="equal")
    panel.text(.09, .88, "Top ranked offers", color=accent, fontsize=12, weight="bold", transform=panel.transAxes)
    for i, (offer, distance) in enumerate(ranked, 1):
        row = .76 - (i - 1) * .105
        panel.text(.09, row, f"{i}. Offer {offer.id}", fontsize=10, transform=panel.transAxes)
        panel.text(.92, row, f"{distance:.1f} km", ha="right", color=MUTED, fontsize=10, transform=panel.transAxes)
    panel.text(.09, .18, f'{evaluation["ndcg_at_5"]:.3f} NDCG@5', fontsize=13, weight="bold", color=accent,
               transform=panel.transAxes)
    panel.text(.09, .098, "Returning-user holdout", fontsize=9, color=MUTED, transform=panel.transAxes)
    save(fig, "nearby-offers", "Simulated users and offers. Points are relative to the selected user.")


if __name__ == "__main__":
    delivery_preview()
    inventory_preview()
    offers_preview()
