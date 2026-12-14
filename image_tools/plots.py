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


# --------------------------------------------------------------------------------------------
# Exploratory analysis and results
# --------------------------------------------------------------------------------------------

VARIANT_NAMES = {"debian": "Debian", "slim": "Debian slim", "alpine": "Alpine"}
# Other colours than the variants, because they mean something else
REPOSITORY_COLORS = {"python": "#6a4ce2", "php": "#ee7fac", "eclipse-temurin": "#f2a600",
                     "amazoncorretto": "#008a17"}


def _spread(count: int, width: float = 0.30) -> list[float]:
    """Evenly spread vertical offsets, so that points with similar values do not hide each other."""
    return [width * (((i * 0.618034) % 1) - 0.5) * 2 for i in range(count)]


def waiting_times(availability: pd.DataFrame) -> plt.Figure:
    """Waiting time of every Python and PHP release in every variant, with the median."""
    rows = [(repository, variant) for repository, variants in
            [("python", ["debian", "slim", "alpine"]), ("php", ["debian", "alpine"])] for variant in variants]
    fig, ax = plt.subplots(figsize=(8.5, 3.8))
    for position, (repository, variant) in enumerate(rows):
        values = availability.loc[availability["repository"].eq(repository) & availability["variant"].eq(variant)
                                  & availability["status"].eq("observed"), "waiting_days"]
        ax.scatter(values, [position + offset for offset in _spread(len(values))], s=22, alpha=0.6,
                   color=VARIANT_COLORS[variant], edgecolor="white", linewidth=0.5)
        ax.plot([values.median()] * 2, [position - 0.4, position + 0.4], color=TEXT, linewidth=2)
        ax.text(6.1, position, f"median {values.median():.1f}", va="center", fontsize=9, color=MUTED)
    ax.set_yticks(range(len(rows)), [f"{REPOSITORY_NAMES[r]}, {VARIANT_NAMES[v]}" for r, v in rows], color=TEXT)
    ax.invert_yaxis()
    ax.set_xlim(0, 7)
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("days from the upstream release to the first observed image")
    ax.set_title("Most images are available within one to two days, in every variant")
    return fig


def rebuilds_per_month(events: pd.DataFrame, outage: pd.Series) -> plt.Figure:
    """Heatmap: rebuilds per floating tag in every month. Months with the outage are left blank."""
    floating = events[events["kind"].eq("floating") & events["repository"].isin(["python", "php"])].copy()
    floating["month"] = floating["observed_at"].dt.tz_localize(None).dt.to_period("M")
    months = pd.period_range("2024-01", "2026-11", freq="M")
    rows = {}
    for (repository, variant), group in floating.groupby(["repository", "variant"], sort=False):
        start = group.groupby("tag")["month"].min()
        end = group[group["event"].eq("unavailable")].groupby("tag")["month"].max().reindex(start.index)
        listed = [((start <= month) & (end.isna() | (end >= month))).sum() for month in months]
        rebuilds = group[group["event"].eq("rebuild")].groupby("month").size().reindex(months, fill_value=0)
        rows[(repository, variant)] = rebuilds / listed
    table = pd.DataFrame(rows).T.sort_index(ascending=[False, True])
    order = [("python", "debian"), ("python", "slim"), ("python", "alpine"), ("php", "debian"), ("php", "alpine")]
    table = table.loc[order]
    blank = [month for month in months if outage["gap_start"].tz_localize(None).to_period("M") <= month
             <= outage["gap_end"].tz_localize(None).to_period("M")]
    table[blank] = float("nan")

    colors = plt.matplotlib.colors.LinearSegmentedColormap.from_list(
        "blue", ["#f4f9ff", "#84b9f3", "#257de0", "#0e3d7e"])
    colors.set_bad("#e4e4e4")
    fig, ax = plt.subplots(figsize=(9.2, 2.9))
    image = ax.pcolormesh(table.to_numpy(dtype=float), cmap=colors, vmin=0, edgecolor="white", linewidth=1.5)
    ax.set_yticks([i + 0.5 for i in range(len(order))],
                  [f"{REPOSITORY_NAMES[r]}, {VARIANT_NAMES[v]}" for r, v in order], color=TEXT)
    ticks = [i for i, month in enumerate(months) if month.month in (1, 7)]
    ax.set_xticks([i + 0.5 for i in ticks], [months[i].strftime("%b %Y") for i in ticks])
    ax.invert_yaxis()
    ax.grid(False)
    ax.spines["bottom"].set_visible(False)
    bar = fig.colorbar(image, ax=ax, pad=0.015)
    bar.outline.set_visible(False)
    bar.set_label("rebuilds per tag", color=MUTED)
    middle = months.get_indexer(blank).mean() + 0.5
    ax.text(middle, 2.5, "outage", ha="center", va="center", rotation=90, fontsize=9, color=MUTED)
    ax.set_title("Alpine images have more months with few or no rebuilds")
    return fig


def staleness_over_time(events: pd.DataFrame, exact_tag: str, floating_tag: str, superseded_at: pd.Timestamp,
                        reference_at: pd.Timestamp) -> plt.Figure:
    """Age of the image behind an exact-version tag and behind its floating tag, day by day."""
    start = events.loc[events["tag"].eq(exact_tag), "observed_at"].min()
    days = pd.date_range(start, reference_at + pd.Timedelta("7D"), freq="6h")
    fig, ax = plt.subplots(figsize=(8.5, 3.6))
    ages = {}
    for tag, color in [(floating_tag, BLUE), (exact_tag, "#f47230")]:
        changes = events[events["tag"].eq(tag) & events["repository"].eq("python")
                         & ~events["event"].isin(["unavailable"])]["observed_at"].sort_values()
        position = changes.searchsorted(days, side="right") - 1
        ages[tag] = pd.Series((days - pd.DatetimeIndex(changes.iloc[position])).total_seconds() / 86400, index=days)
    ax.plot(ages[exact_tag].index, ages[exact_tag], color="#f47230", linewidth=2)
    ax.plot(ages[floating_tag].index, ages[floating_tag], color=BLUE, linewidth=2)
    for tag in ages:
        ax.text(days[-1] + pd.Timedelta("1D"), ages[tag].iloc[-1], f"python:{tag}", va="center")
    for moment, label in [(superseded_at, "superseded"), (reference_at, "90 days later")]:
        ax.axvline(moment, color=MUTED, linewidth=1.5, dashes=(6, 4))
        ax.text(moment, ax.get_ylim()[1], f" {label}", color=MUTED, fontsize=9, va="top", ha="left"
                if label == "superseded" else "right")
    ax.set_xlim(days[0], days[-1])
    ax.set_ylim(0)
    ax.set_ylabel("age of the image in days")
    ax.xaxis.set_major_locator(mdates.MonthLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
    ax.set_title("After it is superseded, the exact-version tag only gets older")
    return fig


def availability_table(shares: pd.DataFrame) -> plt.Figure:
    """Table in colour: share of releases (0 to 1) with an image after some days. Rows are repositories,
    columns are days."""
    colors = plt.matplotlib.colors.LinearSegmentedColormap.from_list(
        "blue", ["#f4f9ff", "#84b9f3", "#257de0", "#0e3d7e"])
    fig, ax = plt.subplots(figsize=(8.5, 3.2))
    ax.pcolormesh(shares.to_numpy(dtype=float), cmap=colors, vmin=0, vmax=1, edgecolor="white", linewidth=2)
    for row, values in enumerate(shares.to_numpy(dtype=float)):
        for column, share in enumerate(values):
            ax.text(column + 0.5, row + 0.5, f"{share:.0%}", ha="center", va="center", fontsize=11,
                    color="white" if share > 0.55 else TEXT)
    ax.set_xticks([i + 0.5 for i in range(shares.shape[1])],
                  [f"{day} day{'s' if day > 1 else ''}" for day in shares.columns])
    ax.set_yticks([i + 0.5 for i in range(len(shares))], [REPOSITORY_NAMES[name] for name in shares.index], color=TEXT)
    ax.invert_yaxis()
    ax.xaxis.tick_top()
    ax.grid(False)
    ax.spines["bottom"].set_visible(False)
    ax.set_title("Share of releases with an observed image after …", pad=22)
    return fig


def survival_curves(curves: dict[str, pd.Series], cap: float) -> plt.Figure:
    """Kaplan–Meier curves. ``curves`` maps a repository to its curve (index: days)."""
    fig, ax = plt.subplots(figsize=(8.5, 3.8))
    for repository, curve in curves.items():
        curve = curve[curve.index <= cap]
        ax.step([*curve.index, cap], [*curve, curve.iloc[-1]], where="post", linewidth=2,
                color=REPOSITORY_COLORS[repository], label=REPOSITORY_NAMES[repository])
    ax.set_xlim(0, cap)
    ax.set_ylim(0, 1.02)
    ax.yaxis.set_major_formatter(plt.matplotlib.ticker.PercentFormatter(1))
    ax.set_xlabel("days since the upstream release")
    ax.set_ylabel("releases without an observed image")
    ax.legend(loc="upper right")
    ax.set_title("Python, PHP and Corretto images appear within days, Temurin images take longer")
    return fig


def lag_by_label(dates: pd.DataFrame, limit_days: float) -> plt.Figure:
    """H2: median lag of every PHP release date, for security and other releases."""
    fig, ax = plt.subplots(figsize=(8.5, 2.4))
    for position, (label, name) in enumerate([(True, "security releases"), (False, "other releases")]):
        values = dates.loc[dates["security"].eq(label), "lag_days"]
        ax.scatter(values, [position + offset for offset in _spread(len(values), 0.22)], s=45, color=BLUE,
                   alpha=0.75, edgecolor="white", linewidth=1)
    ax.axvline(limit_days, color=MUTED, linewidth=1.5, dashes=(6, 4))
    ax.text(limit_days, -0.62, "  end of the next day", color=MUTED, fontsize=9, va="center")
    ax.set_yticks([0, 1], ["security releases", "other releases"], color=TEXT)
    ax.set_ylim(1.5, -0.85)
    ax.set_xlim(0)
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("days from the release date (midnight UTC) to the first observed image")
    ax.set_title("PHP security releases are more often available by the end of the next day")
    return fig


def paired_differences(differences: dict[str, pd.Series], estimates: dict, threshold: float,
                       unit: str, title: str) -> plt.Figure:
    """Every release as a point, with the estimate and its interval, and the practical threshold."""
    fig, ax = plt.subplots(figsize=(8.5, 0.95 + 0.85 * len(differences)))
    ax.axvline(0, color=CONTEXT, linewidth=1.5)
    for sign in (-1, 1):
        ax.axvline(sign * threshold, color=MUTED, linewidth=1.5, dashes=(6, 4))
    for position, (name, values) in enumerate(differences.items()):
        ax.scatter(values, [position + 0.06 + offset for offset in _spread(len(values), 0.2)], s=22, color=CONTEXT,
                   alpha=0.8, edgecolor="white", linewidth=0.5)
        estimate = estimates[name]
        ax.plot([estimate.low, estimate.high], [position - 0.3] * 2, color=BLUE, linewidth=2.5)
        ax.scatter(estimate.value, position - 0.3, s=60, color=BLUE, edgecolor="white", linewidth=1.5, zorder=3)
    ax.set_yticks(range(len(differences)), list(differences), color=TEXT)
    ax.set_ylim(len(differences) - 0.55, -0.75)
    ax.text(threshold, -0.66, f" practically important: {threshold:g}", color=MUTED, fontsize=8.5, va="center")
    ax.grid(axis="y", visible=False)
    ax.set_xlabel(unit)
    ax.set_title(title)
    return fig


def staleness_differences(pairs: pd.DataFrame, threshold: float) -> plt.Figure:
    """H4: difference in staleness of every pair, with the median per language."""
    fig, ax = plt.subplots(figsize=(8.5, 2.6))
    for position, repository in enumerate(["python", "php"]):
        values = pairs.loc[pairs["repository"].eq(repository), "difference_days"]
        ax.scatter(values, [position + offset for offset in _spread(len(values), 0.26)], s=28, color=BLUE, alpha=0.6,
                   edgecolor="white", linewidth=0.5)
        ax.plot([values.median()] * 2, [position - 0.38, position + 0.38], color=TEXT, linewidth=2)
        ax.text(values.max() + 2, position, f"median {values.median():.0f}", va="center", fontsize=9, color=MUTED)
    ax.axvline(0, color=CONTEXT, linewidth=1.5)
    ax.axvline(threshold, color=MUTED, linewidth=1.5, dashes=(6, 4))
    ax.text(threshold, -0.62, f" practically important: {threshold:g} days", color=MUTED, fontsize=9, va="center")
    ax.set_yticks([0, 1], ["Python", "PHP"], color=TEXT)
    ax.set_ylim(1.5, -0.8)
    ax.set_xlim(-4, 130)
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("days by which the old exact-version tag is staler than the floating tag")
    ax.set_title("Every old tag is far staler than the floating tag, 90 days after it was superseded")
    return fig
