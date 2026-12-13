"""Charts of the notebook. Each function draws one figure and returns it.

Colours have a fixed meaning in the whole notebook: one colour per image variant, blue for a single
series, and grey for context. The three variant colours were checked for colour-blind readers.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import pandas as pd

TEXT, MUTED, GRID, CONTEXT = "#191919", "#666666", "#e4e4e4", "#b9b9b9"
BLUE = "#257de0"
VARIANT_COLORS = {"debian": "#257de0", "slim": "#f47230", "alpine": "#00b894"}
REPOSITORY_NAMES = {"python": "Python", "php": "PHP", "eclipse-temurin": "Java (Temurin)",
                    "amazoncorretto": "Java (Corretto)"}
FIGURES = Path(__file__).resolve().parents[1] / "figures"


def set_style() -> None:
    """Quiet default style: no frame, light grid, text in dark grey."""
    plt.rcParams.update({
        "figure.dpi": 110, "savefig.dpi": 160, "savefig.bbox": "tight", "font.size": 10,
        "axes.spines.top": False, "axes.spines.right": False, "axes.spines.left": False,
        "axes.edgecolor": GRID, "axes.labelcolor": MUTED, "axes.titlecolor": TEXT,
        "axes.titlelocation": "left", "axes.titlesize": 11.5, "axes.titleweight": "bold", "axes.titlepad": 12,
        "axes.grid": True, "axes.axisbelow": True, "grid.color": GRID, "grid.linewidth": 0.8,
        "xtick.color": MUTED, "ytick.color": MUTED, "xtick.major.size": 0, "ytick.major.size": 0,
        "text.color": TEXT, "legend.frameon": False,
    })


def save(figure: plt.Figure, name: str) -> plt.Figure:
    """Save the figure in ``figures/`` as well, for the README."""
    FIGURES.mkdir(exist_ok=True)
    figure.savefig(FIGURES / f"{name}.png")
    return figure


def commits_and_images(observations: pd.DataFrame, events: pd.DataFrame, tag: str) -> plt.Figure:
    """Timeline of one tag: every commit to its file, and the real changes of its amd64 image."""
    images = events[events["event"].isin(["first_image", "rebuild"])]
    removed = observations.loc[observations["status"].eq("removed"), "observed_at"]
    fig, ax = plt.subplots(figsize=(8.5, 2.5))
    ax.scatter(observations["observed_at"], [1] * len(observations), marker="|", s=220, color=MUTED, linewidth=1)
    ax.hlines(0, images["observed_at"].min(), removed.max(), color=GRID, linewidth=2, zorder=1)
    ax.scatter(images["observed_at"], [0] * len(images), s=70, color=BLUE, edgecolor="white", linewidth=1.5,
               zorder=3)
    for number, image in enumerate(images.itertuples()):
        label = "first image" if number == 0 else f"rebuild {number}"
        ax.annotate(f"{label}\n{image.observed_at.day} {image.observed_at:%b}", (image.observed_at, 0), xytext=(0, -12),
                    textcoords="offset points", ha="center", va="top", fontsize=8.5, color=MUTED)
    ax.set_yticks([1, 0], [f"commits to the file ({len(observations)})",
                           f"different amd64 images ({len(images)})"], color=TEXT)
    ax.set_ylim(-0.95, 1.5)
    ax.grid(False)
    ax.xaxis.set_major_locator(mdates.MonthLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
    ax.set_title(f"{tag}: most commits do not change the linux/amd64 image")
    return fig


def observations_and_rebuilds(summary: pd.DataFrame) -> plt.Figure:
    """Observations and rebuilds per repository. ``summary`` is indexed by repository."""
    fig, ax = plt.subplots(figsize=(8.5, 3.2))
    positions = range(len(summary))
    for offset, column, color in [(-0.19, "observations", CONTEXT), (0.19, "rebuilds", BLUE)]:
        bars = ax.barh([p + offset for p in positions], summary[column], height=0.34, color=color, label=column)
        ax.bar_label(bars, fmt="{:,.0f}", padding=4, color=TEXT, fontsize=9)
    ax.set_yticks(list(positions), [REPOSITORY_NAMES[name] for name in summary.index], color=TEXT)
    ax.invert_yaxis()
    ax.grid(axis="y", visible=False)
    ax.xaxis.set_major_formatter("{x:,.0f}")
    ax.set_xlabel("number per repository, exact-version tags, 2024–2026")
    ax.legend(loc="lower right")
    ax.set_title("Counting commits would greatly overstate the number of rebuilds")
    return fig


def gap_lengths(gaps: pd.DataFrame, limit_hours: float) -> plt.Figure:
    """Length of every observation gap over time, with the limit for an outage."""
    days = (gaps["gap_end"] - gaps["gap_start"]).dt.total_seconds() / 86400
    fig, ax = plt.subplots(figsize=(8.5, 3.2))
    ax.axhline(limit_hours / 24, color=MUTED, linewidth=1.5, dashes=(6, 4))
    ax.text(gaps["gap_start"].min(), limit_hours / 24 + 0.8, f"limit for an outage: {limit_hours / 24:.0f} days",
            color=MUTED, fontsize=9)
    ax.scatter(gaps["gap_start"], days, s=40, color=BLUE, edgecolor="white", linewidth=1)
    longest = gaps.loc[days.idxmax()]
    ax.annotate(f"{longest.gap_start.day} {longest.gap_start:%B} – {longest.gap_end.day} "
                f"{longest.gap_end:%B %Y}: {days.max():.0f} days",
                (longest.gap_start, days.max()), xytext=(10, 0), textcoords="offset points", va="center")
    ax.set_ylim(0, days.max() * 1.12)
    ax.set_ylabel("length in days")
    ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=(1, 7)))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
    ax.set_title("One gap is different from all others")
    return fig
