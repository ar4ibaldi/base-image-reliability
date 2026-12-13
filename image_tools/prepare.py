"""Build the analysis tables for H1–H4 from the processed data, following HYPOTHESES.md (Revisions 1 to 3).

=====================  ====================================================================
:func:`select_releases`  which upstream releases are in the study, and why the others are not
:func:`availability`     H1, H2: when each release was first observed in each variant
:func:`rebuild_rates`    H3: rebuilds of each release in a window common to all variants
:func:`staleness`        H4: exact-version tag and floating tag 90 days after the next release
=====================  ====================================================================

All functions take tables and return tables, so every rule can be tested with a few rows.
"""

from __future__ import annotations

from datetime import timedelta

import pandas as pd

from image_tools import study
from image_tools.dockerhub import compare

DAY = timedelta(days=1)
MARGIN = timedelta(hours=study.GAP_MARGIN_HOURS)
# Events after which a tag shows an image that is new for this tag. "baseline" is not one of them: its
# time is the start of the observation period, not the time of a change.
CHANGES = ["first_image", "rebuild", "runtime_update", "unknown_change"]


def _days(duration: pd.Series) -> pd.Series:
    return duration.dt.total_seconds() / 86400


def in_gap(times: pd.Series, gaps: pd.DataFrame) -> pd.Series:
    """Could the event have happened during an observation gap? A change during a gap is recorded just
    after its end, when the bot updates the tag files again, so a short margin after the end belongs to the gap."""
    return overlaps_gap(times, times, gaps)


def overlaps_gap(start: pd.Series, end: pd.Series, gaps: pd.DataFrame) -> pd.Series:
    """Does the period from ``start`` to ``end`` touch an observation gap (with the margin after it)?"""
    affected = pd.Series(False, index=start.index)
    for gap in gaps.itertuples():
        affected |= (end > gap.gap_start) & (start <= gap.gap_end + MARGIN)
    return affected


def listed_at(events: pd.DataFrame, repository: str, branch: str, time: pd.Timestamp) -> bool:
    """Was the floating tag of this branch listed at ``time`` in **all** variants of the repository?"""
    variants = [variant.name for variant in study.VARIANTS if variant.repository == repository]
    tags = events[events["kind"].eq("floating") & events["repository"].eq(repository)
                  & events["branch"].eq(branch) & (events["observed_at"] <= time)]
    last = tags.sort_values("observed_at").groupby("variant")["event"].last().reindex(variants)
    return bool((last.notna() & last.ne("unavailable")).all())


def select_releases(releases: pd.DataFrame, events: pd.DataFrame) -> pd.DataFrame:
    """Add the column ``selection``: ``included``, or the first rule that excludes the release."""
    first = pd.Timestamp(study.RELEASES_FROM)
    after_last = pd.Timestamp(study.RELEASES_BEFORE)

    def rule(release) -> str:
        if not first <= release.released_at < after_last:
            return "outside the period"
        if release.language == "Java" and release.branch not in study.JAVA_STUDY_BRANCHES:
            return "Java branch not studied"
        if release.version == f"{release.branch}.0":
            return "first release of a branch"
        if not listed_at(events, release.repository, release.branch, release.released_at):
            return "branch not listed in all variants"
        return "included"

    return releases.assign(selection=[rule(release) for release in releases.itertuples()])


def first_images(events: pd.DataFrame) -> pd.DataFrame:
    """First observation of each runtime version in each variant, from the exact-version tags.

    It looks for the version, not for the tag, because a Corretto tag such as ``21.0.12`` moves through
    several Corretto releases.
    """
    images = events[events["kind"].eq("exact") & events["version"].notna()].sort_values("observed_at")
    return (images.drop_duplicates(["repository", "variant", "version"])
            [["repository", "variant", "branch", "version", "tag", "observed_at", "event", "layers_pushed_at"]]
            .rename(columns={"observed_at": "first_observed_at", "event": "first_event"}))


def _follow_up_days(released_at: pd.Series, outages: pd.DataFrame) -> pd.Series:
    """Days without an outage after a release, at most until the snapshot.

    An image could be published **and** replaced during an outage without being seen. So "never seen" is
    reliable only until the first outage.
    """
    end = pd.Series(pd.Timestamp(study.OBSERVATION_END), index=released_at.index)
    for outage in outages.itertuples():
        before_or_during = released_at <= outage.gap_end + MARGIN
        end = end.mask(before_or_during & (end > outage.gap_start), outage.gap_start)
    return _days(end - released_at).clip(lower=0)


def _release_variants(selected: pd.DataFrame) -> pd.DataFrame:
    """One row per included release and variant."""
    variants = pd.DataFrame([(v.repository, v.name) for v in study.VARIANTS],
                            columns=["repository", "variant"])
    included = selected[selected["selection"].eq("included")].drop(columns="selection")
    return included.merge(variants, on="repository", validate="many_to_many")


def availability(selected: pd.DataFrame, events: pd.DataFrame, support: pd.DataFrame,
                 gaps: pd.DataFrame) -> pd.DataFrame:
    """H1 and H2: lag of every included release in every variant.

    ``status`` is ``observed``, ``censored`` (no image during the follow-up) or ``missing`` (the time
    is unknown: the image was already there at the start, or it appeared during an outage of repo-info, or it
    was never seen and an outage began less than 30 days after the release). ``waiting_days_30`` is the
    waiting time capped at 30 days; it stays empty for missing values.
    """
    table = _release_variants(selected).merge(
        first_images(events).drop(columns="branch"), on=["repository", "variant", "version"],
        how="left", validate="one_to_one", indicator="match")
    outages = gaps[gaps["outage"]]
    table["follow_up_days"] = _follow_up_days(table["released_at"], outages)
    never_seen = table["match"].eq("left_only")
    table["status"] = "observed"
    table.loc[never_seen, "status"] = "censored"
    unknown = (table["first_event"].eq("baseline") | in_gap(table["first_observed_at"], outages)
               | (never_seen & (table["follow_up_days"] < study.H1_CAP_DAYS)))
    table.loc[unknown, "status"] = "missing"
    observed = table["status"].eq("observed")

    table["lag_days"] = _days(table["first_observed_at"] - table["released_at"]).where(observed)
    # Time until the image, or until the end of the follow-up for censored releases
    waiting = table["lag_days"].where(observed, table["follow_up_days"])
    table["waiting_days"] = waiting.clip(lower=0).where(table["status"].ne("missing"))
    table["waiting_days_30"] = table["waiting_days"].clip(upper=study.H1_CAP_DAYS)
    table["layer_to_observed_days"] = _days(table["first_observed_at"] - table["layers_pushed_at"])
    table["in_gap"] = in_gap(table["first_observed_at"], gaps)

    # H2: php.net gives only a date, so "quick" means by the end of the following day (UTC)
    quick_limit = table["released_at"].dt.normalize() + 2 * DAY
    table["quick"] = ((table["first_observed_at"] < quick_limit).astype("boolean")
                      .where(table["status"].ne("missing")))
    table = table.merge(support[["repository", "branch", "active_support_end"]],
                        on=["repository", "branch"], how="left", validate="many_to_one")
    support_end = table.pop("active_support_end").dt.tz_localize("UTC")
    table["active_support"] = ((table["released_at"].dt.normalize() <= support_end).astype("boolean")
                               .where(support_end.notna()))
    table["release_month"] = table["released_at"].dt.strftime("%Y-%m")
    return table.drop(columns=["match", "first_event", "layers_pushed_at"])


def matched_blocks(table: pd.DataFrame, value: str) -> pd.DataFrame:
    """One row per release, one column per variant, for the comparisons **within** a release (H1, H3).

    A release is dropped for all variants together if ``value`` is missing in any of them. Censored waiting
    times are kept, because their capped value is known. ``release_month`` is the block for the resampling.
    The columns are the variants defined in ``study.VARIANTS``, also if the table has no row for one of them.

    ``table`` must contain one repository only. PHP has no *slim* variant, so in a table with Python and PHP
    no release would be complete, and the result would be empty without any warning.
    """
    if table["repository"].nunique() != 1:
        raise ValueError(f"select one repository first, found: {sorted(table['repository'].unique())}")
    wide = table.pivot(index=["repository", "version", "release_month"], columns="variant", values=value)
    repository = table["repository"].iloc[0]
    variants = [variant.name for variant in study.VARIANTS if variant.repository == repository]
    return wide.reindex(columns=variants).dropna().reset_index("release_month")


def superseded_times(events: pd.DataFrame, releases: pd.DataFrame) -> pd.DataFrame:
    """When each version was superseded: first observation of a **later** release of the same branch, in the
    same repository and variant. Empty if this has not happened."""
    key = ["repository", "variant", "branch"]
    images = first_images(events).merge(releases[["repository", "version", "released_at"]],
                                        on=["repository", "version"], validate="many_to_one")
    images = images.sort_values("released_at", ascending=False)
    # Going from the newest release back, remember the earliest observation of all later releases
    rows = []
    for _, branch in images.groupby(key):
        superseded_at, next_tag = pd.NaT, None
        for image in branch.itertuples():
            rows.append((image.repository, image.variant, image.version, image.tag, image.first_observed_at,
                         superseded_at, next_tag))
            if pd.isna(superseded_at) or image.first_observed_at < superseded_at:
                superseded_at, next_tag = image.first_observed_at, image.tag
    table = pd.DataFrame(rows, columns=["repository", "variant", "version", "tag", "first_observed_at",
                                        "superseded_at", "next_tag"])
    table["superseded_at"] = pd.to_datetime(table["superseded_at"], utc=True)  # also if all are empty
    return table


def rebuild_rates(selected: pd.DataFrame, events: pd.DataFrame, releases: pd.DataFrame,
                  gaps: pd.DataFrame) -> pd.DataFrame:
    """H3: observed rebuilds per 30 days while a release is the newest patch of its branch.

    The window is the same for all variants of a release. It starts when the last variant was first
    observed and ends when the first variant was superseded or removed, or at the snapshot. ``status`` is
    ``included``, or the reason why a release has no rate: an image was not observed in every variant, the window is too
    short, or it contains an outage (rebuilds could be unseen).
    """
    exact = events[events["kind"].eq("exact")]
    removed = (exact[exact["event"].eq("unavailable") & exact["status"].eq("removed")]
               .groupby(["repository", "variant", "tag"])["observed_at"].min().rename("removed_at"))
    table = (_release_variants(selected)
             .merge(superseded_times(events, releases), on=["repository", "variant", "version"],
                    how="left", validate="one_to_one")
             .merge(removed, on=["repository", "variant", "tag"], how="left", validate="many_to_one"))

    release = table.groupby(["repository", "version"])
    table["window_start"] = release["first_observed_at"].transform("max")
    ends = table[["superseded_at", "removed_at"]].min(axis=1)
    table["window_end"] = (ends.groupby([table["repository"], table["version"]]).transform("min")
                           .fillna(pd.Timestamp(study.OBSERVATION_END)))
    table["window_days"] = _days(table["window_end"] - table["window_start"])
    table["status"] = "included"
    incomplete = table["first_observed_at"].isna().groupby([table["repository"], table["version"]]).transform("any")
    table.loc[incomplete, ["window_start", "window_end"]] = pd.NaT
    table.loc[incomplete, "window_days"] = float("nan")
    table.loc[table["window_days"] < study.H3_MIN_DAYS, "status"] = "window shorter than 14 days"
    table.loc[overlaps_gap(table["window_start"], table["window_end"], gaps[gaps["outage"]]),
              "status"] = "outage in the window"
    table.loc[incomplete, "status"] = "not observed in all variants"

    rebuilds = table[["repository", "variant", "version", "window_start", "window_end"]].merge(
        exact.loc[exact["event"].eq("rebuild"), ["repository", "variant", "version", "observed_at"]],
        on=["repository", "variant", "version"], validate="one_to_many")
    inside = rebuilds[(rebuilds["observed_at"] > rebuilds["window_start"])
                      & (rebuilds["observed_at"] <= rebuilds["window_end"])]
    key = ["repository", "variant", "version"]
    counts = inside.groupby(key).agg(rebuilds=("observed_at", "size"))
    counts["rebuild_in_gap"] = in_gap(inside["observed_at"], gaps).groupby(
        [inside[column] for column in key]).any()
    table = table.merge(counts, on=key, how="left", validate="one_to_one")
    table["rebuilds"] = table["rebuilds"].fillna(0).astype(int)
    table["rate_30_days"] = (table["rebuilds"] / table["window_days"] * 30).where(table["status"].eq("included"))
    table["in_gap"] = (table.pop("rebuild_in_gap").astype("boolean").fillna(False).astype(bool)
                       | in_gap(table["window_start"], gaps) | in_gap(table["window_end"], gaps))
    table["release_month"] = table["released_at"].dt.strftime("%Y-%m")
    return table[["repository", "variant", "language", "branch", "version", "tag", "released_at",
                  "release_month", "window_start", "window_end", "window_days", "rebuilds", "rate_30_days",
                  "in_gap", "status"]]


def without_os_changes(rates: pd.DataFrame, events: pd.DataFrame) -> pd.DataFrame:
    """H3 as a check: the same table, but rebuilds that moved an image to another operating system version are
    not counted. Only known version changes can be recognised (since the end of 2024)."""
    key = ["repository", "variant", "version"]
    images = events[events["kind"].eq("exact") & events["digest"].notna()].sort_values("observed_at")
    previous = images.groupby(["repository", "tag"])["os_version"].shift()
    changes = images[images["event"].eq("rebuild") & images["os_version"].notna() & previous.notna()
                     & images["os_version"].ne(previous)]
    inside = rates[[*key, "window_start", "window_end"]].merge(changes[[*key, "observed_at"]], on=key)
    inside = inside[(inside["observed_at"] > inside["window_start"]) & (inside["observed_at"] <= inside["window_end"])]
    moved = inside.groupby(key).size().rename("os_changes")
    result = rates.merge(moved, on=key, how="left", validate="one_to_one")
    result["rebuilds"] -= result.pop("os_changes").fillna(0).astype(int)
    result["rate_30_days"] = (result["rebuilds"] / result["window_days"] * 30).where(result["rate_30_days"].notna())
    return result


def _last_change(events: pd.DataFrame, rows: pd.DataFrame, tag_column: str) -> pd.DataFrame:
    """Last image of a tag at or before ``reference_at``: the time of its change and its digest. The time is empty
    if this image is the baseline, because the time of its last change is unknown."""
    changes = events.loc[events["event"].isin([*CHANGES, "baseline"]),
                         ["repository", "tag", "observed_at", "event", "digest"]]
    merged = (rows[["repository", tag_column, "reference_at"]].reset_index()
              .merge(changes, left_on=["repository", tag_column], right_on=["repository", "tag"]))
    merged = merged[merged["observed_at"] <= merged["reference_at"]].sort_values("observed_at")
    last = merged.groupby("index").last()
    last["observed_at"] = last["observed_at"].where(last["event"].ne("baseline"))
    return last[["observed_at", "digest"]].reindex(rows.index)


def staleness(selected: pd.DataFrame, events: pd.DataFrame, releases: pd.DataFrame, hub: pd.DataFrame,
              gaps: pd.DataFrame) -> pd.DataFrame:
    """H4: days since the last image change, for the exact-version tag and the floating tag of its branch,
    90 days after the exact-version tag was superseded.

    ``status`` is ``included`` or the reason why there is no valid pair. ``difference_days`` is filled only
    for included pairs.
    """
    table = _release_variants(selected).merge(
        superseded_times(events, releases), on=["repository", "variant", "version"], how="left",
        validate="one_to_one")
    table["floating_tag"] = [study.floating_tag(row.repository, row.variant, row.branch)
                             for row in table.itertuples()]
    table["reference_at"] = table["superseded_at"] + study.H4_DAYS * DAY

    table[["exact_changed_at", "exact_digest"]] = _last_change(events, table, "tag")
    table["floating_changed_at"] = _last_change(events, table, "floating_tag")["observed_at"]
    table["exact_stale_days"] = _days(table["reference_at"] - table["exact_changed_at"])
    table["floating_stale_days"] = _days(table["reference_at"] - table["floating_changed_at"])

    removed = (events[events["status"].eq("removed")].groupby(["repository", "tag"])["observed_at"].max()
               .rename("removed_at"))
    for extra in (removed, hub.set_index(["repository", "tag"])):
        table = table.merge(extra, on=["repository", "tag"], how="left", validate="many_to_one")

    # Was the tag itself still listed on the reference date? (A tag without a reference date is not used anyway.)
    listed = pd.Series([pd.isna(row.reference_at)
                        or tag_listed_at(events, row.repository, row.tag, row.reference_at)
                        for row in table.itertuples()], index=table.index)

    # Docker Hub: does the tag still show the image it had on the reference date? This is not needed if
    # the tag was still listed on that date and repo-info had no outage since its last known change.
    outages = gaps[gaps["outage"]]
    exact_outage = overlaps_gap(table["exact_changed_at"], table["reference_at"], outages)
    table["hub_check"] = (compare(table["exact_digest"], table["result"], table["hub_digest"])
                          .mask(listed & ~exact_outage, "not needed"))
    # Same image, but pushed again after its last known change: no proof of a change, but worth a look
    table["hub_pushed_later"] = (table["hub_pushed_at"] > table["exact_changed_at"]) & table["hub_check"].eq("same")

    floating_listed = [pd.notna(row.reference_at)
                       and tag_listed_at(events, row.repository, row.floating_tag, row.reference_at)
                       for row in table.itertuples()]
    unknown_in_outage = (
        in_gap(table["superseded_at"], outages) | in_gap(table["exact_changed_at"], outages)
        # A tag could have changed unseen between its last known change and the reference date. For the
        # exact-version tag, Docker Hub makes this unlikely if it still shows the same image (a change and a
        # return to the old image would stay unseen). The floating tag has moved on since then.
        | (exact_outage & table["hub_check"].ne("same"))
        | overlaps_gap(table["floating_changed_at"], table["reference_at"], outages))
    table["status"] = "included"
    rules = [  # the first rule that applies gives the reason
        ("no image observed", table["tag"].isna()),
        ("not superseded", table["superseded_at"].isna()),
        ("same tag moved to the next release", table["next_tag"].eq(table["tag"])),
        ("less than 90 days before the snapshot", table["reference_at"] > pd.Timestamp(study.OBSERVATION_END)),
        ("floating tag no longer listed", ~pd.Series(floating_listed, index=table.index)),
        ("last change unknown", table[["exact_changed_at", "floating_changed_at"]].isna().any(axis=1)),
        ("outage: time unknown", unknown_in_outage),
        ("Docker Hub: tag changed later", table["hub_check"].eq("different")),
        ("Docker Hub: cannot be checked", ~table["hub_check"].isin(["same", "not needed"])),
    ]
    for reason, applies in reversed(rules):
        table.loc[applies, "status"] = reason

    table["difference_days"] = ((table["exact_stale_days"] - table["floating_stale_days"])
                                .where(table["status"].eq("included")))
    table["in_gap"] = (in_gap(table["superseded_at"], gaps) | in_gap(table["exact_changed_at"], gaps)
                       | in_gap(table["floating_changed_at"], gaps))
    quarter = table["superseded_at"].dt.tz_localize(None).dt.to_period("Q")
    table["superseded_quarter"] = quarter.astype("string")
    return table[["repository", "variant", "language", "branch", "version", "tag", "floating_tag",
                  "released_at", "superseded_at", "removed_at", "reference_at", "superseded_quarter",
                  "exact_changed_at", "floating_changed_at", "exact_stale_days", "floating_stale_days",
                  "difference_days", "hub_check", "hub_pushed_at",
                  "hub_pushed_later", "in_gap", "status"]]


def tag_listed_at(events: pd.DataFrame, repository: str, tag: str, time: pd.Timestamp) -> bool:
    """Did the tag have an image in repo-info at ``time``?"""
    past = events[events["repository"].eq(repository) & events["tag"].eq(tag)
                  & (events["observed_at"] <= time)]
    return not past.empty and past.sort_values("observed_at")["event"].iloc[-1] != "unavailable"
