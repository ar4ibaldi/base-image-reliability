"""Tests for the rules in image_tools.prepare, with small examples that can be checked by hand."""

import pandas as pd
import pytest

from image_tools import prepare, releases



def _gap(start, end, outage):
    return pd.DataFrame({"gap_start": [pd.Timestamp(start, tz="UTC")], "gap_end": [pd.Timestamp(end, tz="UTC")],
                         "outage": [outage]})


NO_GAPS = _gap("2024-01-01", "2024-01-02", True).iloc[:0]
DEBIAN, ALPINE = ("debian", "-cli"), ("alpine", "-cli-alpine")


def _events(*rows):
    """Rows of (variant, tag without suffix, date, event, version, digest) for the php repository."""
    suffix = dict([DEBIAN, ALPINE])
    frame = pd.DataFrame([{
        "repository": "php", "variant": variant, "kind": "exact" if tag.count(".") == 2 else "floating",
        "branch": "8.3", "tag": tag + suffix[variant], "observed_at": date, "event": event,
        "status": "removed" if event == "unavailable" else "image", "version": version, "digest": digest,
        "layers_pushed_at": date,
    } for variant, tag, date, event, version, digest in rows])
    for column in ("observed_at", "layers_pushed_at"):
        frame[column] = pd.to_datetime(frame[column], utc=True, format="ISO8601")
    return frame


def _releases(**dates):
    """Release table from v1="2024-03-01", where v1 is PHP 8.3.1."""
    data = {f"8.3.{name[1:]}": {"date": pd.Timestamp(date).strftime("%d %b %Y"), "tags": [""]}
            for name, date in dates.items()}
    return releases.parse_php(data)


SUPPORT = pd.DataFrame({"repository": ["php"], "branch": ["8.3"],
                        "active_support_end": [pd.Timestamp("2025-12-31")]})
FLOATING = [(variant, "8.3", "2024-01-01", "baseline", "8.3.0", "z") for variant in ("debian", "alpine")]


def _included(table):
    return table.assign(selection="included")


# --- selection ------------------------------------------------------------------------------

def test_each_exclusion_rule_gives_its_reason():
    table = _releases(v0="2024-02-01", v1="2023-12-31", v2="2024-03-01", v3="2026-10-31", v4="2026-11-01")
    selected = prepare.select_releases(table, _events(*FLOATING)).set_index("version")["selection"]
    assert selected.to_dict() == {
        "8.3.0": "first release of a branch", "8.3.1": "outside the period", "8.3.2": "included",
        "8.3.3": "included", "8.3.4": "outside the period"}


def test_branch_must_be_listed_in_all_variants():
    removed_in_alpine = _events(*FLOATING, ("alpine", "8.3", "2024-02-15", "unavailable", None, None))
    selected = prepare.select_releases(_releases(v1="2024-02-01", v2="2024-03-01"), removed_in_alpine)
    assert selected["selection"].tolist() == ["included", "branch not listed in all variants"]


def test_java_branches_outside_the_study():
    table = releases.parse_temurin([{"release_name": "jdk-25.0.1+8", "timestamp": "2025-10-22T08:00:00Z"}])
    assert prepare.select_releases(table, _events(*FLOATING))["selection"].tolist() == ["Java branch not studied"]


# --- H1 and H2 ------------------------------------------------------------------------------

def _availability(table, *rows, gaps=NO_GAPS):
    result = prepare.availability(_included(table), _events(*rows), SUPPORT, gaps)
    return result.set_index(["version", "variant"])


def test_lag_and_censoring():
    result = _availability(_releases(v1="2024-03-01"),
                           ("debian", "8.3.1", "2024-03-02 12:00", "first_image", "8.3.1", "a"))
    debian, alpine = result.loc[("8.3.1", "debian")], result.loc[("8.3.1", "alpine")]
    assert (debian["status"], debian["lag_days"], debian["waiting_days_30"]) == ("observed", 1.5, 1.5)
    # no Alpine image until the snapshot: censored, and the capped waiting time is 30
    assert (alpine["status"], alpine["waiting_days_30"]) == ("censored", 30)
    assert pd.isna(alpine["lag_days"])
    assert alpine["waiting_days"] == alpine["follow_up_days"] > 1000


def test_negative_lag_is_kept_but_the_waiting_time_is_zero():
    result = _availability(_releases(v1="2024-03-03"),
                           ("debian", "8.3.1", "2024-03-01", "first_image", "8.3.1", "a"))
    assert result.loc[("8.3.1", "debian"), ["lag_days", "waiting_days_30"]].tolist() == [-2, 0]


def test_image_from_the_baseline_is_missing_not_censored():
    result = _availability(_releases(v1="2024-01-02"),
                           ("debian", "8.3.1", "2024-01-01", "baseline", "8.3.1", "a"))
    row = result.loc[("8.3.1", "debian")]
    assert row["status"] == "missing"
    assert pd.isna(row["waiting_days_30"]) and pd.isna(row["quick"])


def test_quick_means_by_the_end_of_the_next_day():
    result = _availability(_releases(v1="2024-03-01", v2="2024-03-01"),
                           ("debian", "8.3.1", "2024-03-02 23:59:59", "first_image", "8.3.1", "a"),
                           ("debian", "8.3.2", "2024-03-03 00:00:00", "first_image", "8.3.2", "b"))
    quick = result["quick"]
    assert quick[("8.3.1", "debian")] and not quick[("8.3.2", "debian")] and not quick[("8.3.1", "alpine")]


def test_matched_blocks_are_complete():
    # B has an unknown value in one variant, C was never seen in Alpine (censored, capped at 30 days)
    table = pd.DataFrame({
        "repository": "php", "release_month": "2024-03", "version": list("AABBCC"),
        "variant": ["debian", "alpine"] * 3, "waiting_days_30": [1, 2, 1, None, 1, 30]})
    blocks = prepare.matched_blocks(table, "waiting_days_30")
    assert blocks.index.get_level_values("version").tolist() == ["A", "C"]
    assert blocks["alpine"].tolist() == [2, 30]


def test_variant_without_any_row_makes_a_release_incomplete():
    # Python has three variants. Without any Alpine row, no release is complete.
    table = pd.DataFrame({"repository": "python", "release_month": "2024-03", "version": ["A", "A"],
                          "variant": ["debian", "slim"], "waiting_days_30": [1, 2]})
    blocks = prepare.matched_blocks(table, "waiting_days_30")
    assert blocks.empty and {"debian", "slim", "alpine"} <= set(blocks.columns)


def test_matched_blocks_need_one_repository():
    table = pd.DataFrame({"repository": ["php", "python"], "release_month": "2024-03", "version": ["A", "B"],
                          "variant": ["debian", "slim"], "waiting_days_30": [1, 2]})
    with pytest.raises(ValueError, match="one repository"):
        prepare.matched_blocks(table, "waiting_days_30")


def test_active_support_is_evaluated_on_the_release_date():
    result = _availability(_releases(v1="2025-12-31", v2="2026-01-01"),
                           ("debian", "8.3.1", "2026-01-01", "first_image", "8.3.1", "a"))
    assert result.xs("debian", level="variant")["active_support"].tolist() == [True, False]


def test_change_recorded_at_the_end_of_a_gap_is_affected():
    times = pd.Series(pd.to_datetime(["2024-03-01", "2024-03-02", "2024-03-03 00:10", "2024-03-04"],
                                     utc=True, format="ISO8601"))
    # 00:10 on 3 March is ten minutes after the end: the bot was still catching up
    assert prepare.in_gap(times, _gap("2024-03-01", "2024-03-03", False)).tolist() == [False, True, True, False]


def test_image_that_appeared_during_an_outage_is_missing():
    row = ("debian", "8.3.1", "2024-04-10 00:01", "first_image", "8.3.1", "a")
    outage = _availability(_releases(v1="2024-03-12"), row, gaps=_gap("2024-03-10", "2024-04-10", True))
    short_gap = _availability(_releases(v1="2024-03-12"), row, gaps=_gap("2024-04-08", "2024-04-10", False))
    assert outage.loc[("8.3.1", "debian"), "status"] == "missing"
    assert pd.isna(outage.loc[("8.3.1", "debian"), "waiting_days_30"])
    assert short_gap.loc[("8.3.1", "debian"), ["status", "in_gap"]].tolist() == ["observed", True]


def test_release_that_was_never_seen_is_censored_only_if_the_first_30_days_were_covered():
    result = _availability(_releases(v1="2024-03-01", v2="2024-04-15", v3="2024-05-10", v4="2024-07-01"),
                           ("debian", "8.3.9", "2024-03-01", "first_image", "8.3.9", "a"),
                           gaps=_gap("2024-05-01", "2024-06-01", True)).xs("debian", level="variant")
    # 8.3.2 and 8.3.3 could have been published and replaced during the outage
    assert result["status"].to_dict() == {"8.3.1": "censored", "8.3.2": "missing", "8.3.3": "missing",
                                          "8.3.4": "censored"}
    assert result.loc["8.3.1", "waiting_days"] == 61        # known only until the outage began on 1 May
    assert result.loc["8.3.4", "waiting_days"] > 800        # released after the outage: until the snapshot
    assert result["waiting_days_30"].isna().tolist() == [False, True, True, False]


# --- H3 -------------------------------------------------------------------------------------

def test_rebuilds_are_counted_in_the_common_window():
    events = _events(
        ("debian", "8.3.1", "2024-03-01", "first_image", "8.3.1", "a"),
        ("debian", "8.3.1", "2024-03-02", "rebuild", "8.3.1", "b"),       # before Alpine was there
        ("debian", "8.3.1", "2024-03-10", "rebuild", "8.3.1", "c"),
        ("debian", "8.3.1", "2024-04-03", "rebuild", "8.3.1", "d"),       # after Alpine was superseded
        ("alpine", "8.3.1", "2024-03-03", "first_image", "8.3.1", "e"),
        ("alpine", "8.3.2", "2024-04-02", "first_image", "8.3.2", "f"),
        ("debian", "8.3.2", "2024-04-05", "first_image", "8.3.2", "g"),
    )
    table = _releases(v1="2024-03-01", v2="2024-04-01")
    result = prepare.rebuild_rates(_included(table), events, table, NO_GAPS).set_index(["version", "variant"])
    first = result.loc["8.3.1"]
    assert first["window_days"].tolist() == [30, 30]          # 3 March to 2 April, the same for both
    assert first.loc["debian", ["rebuilds", "rate_30_days"]].tolist() == [1, 1]
    assert first.loc["alpine", ["rebuilds", "rate_30_days"]].tolist() == [0, 0]
    # 8.3.2 is still the newest patch: its window ends at the snapshot
    assert (result.loc["8.3.2", "window_end"] == pd.Timestamp("2026-12-11 16:46:25", tz="UTC")).all()


def test_window_ends_when_a_tag_is_removed_and_short_windows_get_no_rate():
    events = _events(
        ("debian", "8.3.1", "2024-03-01", "first_image", "8.3.1", "a"),
        ("alpine", "8.3.1", "2024-03-01", "first_image", "8.3.1", "b"),
        ("alpine", "8.3.1", "2024-03-14", "unavailable", None, None),
    )
    table = _releases(v1="2024-03-01")
    result = prepare.rebuild_rates(_included(table), events, table, NO_GAPS)
    assert result["window_days"].tolist() == [13, 13]
    assert result["status"].eq("window shorter than 14 days").all() and result["rate_30_days"].isna().all()


def test_window_with_an_outage_gets_no_rate():
    events = _events(("debian", "8.3.1", "2024-03-01", "first_image", "8.3.1", "a"),
                     ("alpine", "8.3.1", "2024-03-01", "first_image", "8.3.1", "b"))
    table = _releases(v1="2024-03-01")
    result = prepare.rebuild_rates(_included(table), events, table, _gap("2025-07-13", "2025-08-14", True))
    assert result["status"].eq("outage in the window").all() and result["rate_30_days"].isna().all()


def test_release_without_an_image_in_one_variant_is_not_compared():
    events = _events(("debian", "8.3.1", "2024-03-01", "first_image", "8.3.1", "a"))
    table = _releases(v1="2024-03-01")
    result = prepare.rebuild_rates(_included(table), events, table, NO_GAPS)
    assert len(result) == 2                                   # both variants stay visible in the table
    assert result["status"].eq("not observed in all variants").all() and result["rate_30_days"].isna().all()


def test_version_that_was_skipped_is_superseded_by_the_next_observed_one():
    events = _events(("debian", "8.3.1", "2024-03-01", "first_image", "8.3.1", "a"),
                     ("debian", "8.3.3", "2024-05-01", "first_image", "8.3.3", "b"))
    table = _releases(v1="2024-03-01", v2="2024-04-01", v3="2024-05-01")
    times = prepare.superseded_times(events, table).set_index("version")["superseded_at"]
    assert times["8.3.1"] == pd.Timestamp("2024-05-01", tz="UTC")
    assert pd.isna(times["8.3.3"])


def test_rebuilds_that_change_the_operating_system_can_be_left_out():
    events = _events(("debian", "8.3.1", "2024-03-01", "first_image", "8.3.1", "a"),
                     ("debian", "8.3.1", "2024-03-10", "rebuild", "8.3.1", "b"),
                     ("debian", "8.3.1", "2024-03-20", "rebuild", "8.3.1", "c"),
                     ("alpine", "8.3.1", "2024-03-01", "first_image", "8.3.1", "d"),
                     ("debian", "8.3.1", "2024-03-31", "unavailable", None, None))
    events["os_version"] = ["bookworm", "bookworm", "trixie", "3.19", None]
    table = _releases(v1="2024-03-01")
    rates = prepare.rebuild_rates(_included(table), events, table, NO_GAPS)
    result = prepare.without_os_changes(rates, events).set_index("variant")
    assert rates.set_index("variant")["rebuilds"].to_dict() == {"debian": 2, "alpine": 0}
    assert result["rebuilds"].to_dict() == {"debian": 1, "alpine": 0}
    assert result.loc["debian", "rate_30_days"] == 1


# --- H4 -------------------------------------------------------------------------------------

PAIR = [
    ("debian", "8.3.1", "2024-03-01", "first_image", "8.3.1", "a"),
    ("debian", "8.3.1", "2024-03-21", "rebuild", "8.3.1", "b"),
    ("debian", "8.3.1", "2024-04-01", "unavailable", None, None),
    ("debian", "8.3.2", "2024-04-01", "first_image", "8.3.2", "c"),
    ("debian", "8.3", "2024-01-01", "baseline", "8.3.0", "z"),
    ("debian", "8.3", "2024-04-01", "runtime_update", "8.3.2", "c"),
    ("debian", "8.3", "2024-06-20", "rebuild", "8.3.2", "d"),
    ("debian", "8.3", "2024-07-10", "rebuild", "8.3.2", "e"),             # after the reference date
]


def _staleness(rows=PAIR, hub=("found", "b"), table=None, gaps=NO_GAPS, pushed_at=None):
    table = _releases(v1="2024-03-01", v2="2024-04-01") if table is None else table
    hub = pd.DataFrame({"repository": ["php"], "tag": ["8.3.1-cli"], "result": [hub[0]],
                        "hub_digest": [hub[1]], "hub_pushed_at": pd.to_datetime([pushed_at], utc=True)})
    result = prepare.staleness(_included(table), _events(*rows), table, hub, gaps)
    return result[result["variant"].eq("debian")].set_index("version")


def test_staleness_of_a_pair():
    pair = _staleness().loc["8.3.1"]
    assert pair["reference_at"] == pd.Timestamp("2024-06-30", tz="UTC")    # 1 April + 90 days
    assert pair["exact_stale_days"] == 101                                 # since 21 March
    assert pair["floating_stale_days"] == 10                               # since 20 June
    assert pair["difference_days"] == 91
    assert (pair["status"], pair["superseded_quarter"]) == ("included", "2024Q2")


@pytest.mark.parametrize("hub, status", [
    (("found", "other"), "Docker Hub: tag changed later"),
    (("not_found", None), "Docker Hub: cannot be checked"),
    (("error", None), "Docker Hub: cannot be checked"),
])
def test_pair_without_a_confirmed_tag_is_not_used(hub, status):
    pair = _staleness(hub=hub).loc["8.3.1"]
    assert pair["status"] == status and pd.isna(pair["difference_days"])


def test_reasons_for_missing_pairs():
    assert _staleness().loc["8.3.2", "status"] == "not superseded"
    removed = [*PAIR, ("debian", "8.3", "2024-06-25", "unavailable", None, None)]
    assert _staleness(removed).loc["8.3.1", "status"] == "floating tag no longer listed"
    only_baseline = [row for row in PAIR if row[1] != "8.3" or row[3] == "baseline"]
    assert _staleness(only_baseline).loc["8.3.1", "status"] == "last change unknown"


def test_tag_that_is_still_listed_needs_no_docker_hub_check():
    still_listed = [row for row in PAIR if row[3] != "unavailable"]
    pair = _staleness(still_listed, hub=("error", None)).loc["8.3.1"]
    assert (pair["hub_check"], pair["status"]) == ("not needed", "included")


@pytest.mark.parametrize("start, end, status", [
    ("2024-03-20", "2024-03-31 23:59", "outage: time unknown"),   # the tag was superseded during the outage
    ("2024-06-21", "2024-06-29", "outage: time unknown"),         # the floating tag may have changed unseen
    ("2024-04-05", "2024-06-01", "included"),                     # both changes we need came later or before
])
def test_outage_makes_a_pair_unknown_only_if_it_matters(start, end, status):
    assert _staleness(gaps=_gap(start, end, True)).loc["8.3.1", "status"] == status


def test_listed_tag_needs_docker_hub_if_there_was_an_outage():
    # The exact-version tag is still listed, its last known change is 21 March, and the floating tag is fine.
    still_listed = [row for row in PAIR if row[3] != "unavailable"]
    outage = _gap("2024-05-01", "2024-06-01", True)
    unchecked = _staleness(still_listed, hub=("error", None), gaps=outage).loc["8.3.1"]
    checked = _staleness(still_listed, hub=("found", "b"), gaps=outage).loc["8.3.1"]
    assert (unchecked["hub_check"], unchecked["status"]) == ("error", "outage: time unknown")
    assert (checked["hub_check"], checked["status"]) == ("same", "included")


def test_docker_hub_must_show_the_image_of_the_reference_date():
    # The tag changed again after the reference date (30 June). Today's image "x" says nothing about June.
    rows = [row for row in PAIR if row[3] != "unavailable"]
    rows.append(("debian", "8.3.1", "2024-08-01", "rebuild", "8.3.1", "x"))
    pair = _staleness(rows, hub=("found", "x"), gaps=_gap("2024-05-01", "2024-06-01", True)).loc["8.3.1"]
    assert (pair["hub_check"], pair["status"]) == ("different", "outage: time unknown")


def test_release_without_any_image_stays_in_the_table():
    table = _releases(v1="2024-03-01", v2="2024-04-01", v3="2024-04-10")
    assert _staleness(table=table).loc["8.3.3", "status"] == "no image observed"


def test_same_image_that_was_pushed_again_later_is_flagged():
    # The last known change of the exact-version tag is 21 March.
    assert _staleness(pushed_at="2024-07-01").loc["8.3.1", "hub_pushed_later"]
    assert not _staleness(pushed_at="2024-03-20").loc["8.3.1", "hub_pushed_later"]


def test_tag_that_was_removed_and_restored_is_judged_on_the_reference_date():
    # Removed on 1 April, restored in August and removed again: not listed on 30 June, so Docker Hub is needed.
    rows = [*PAIR, ("debian", "8.3.1", "2024-08-01", "returned", "8.3.1", "b"),
            ("debian", "8.3.1", "2024-09-01", "unavailable", None, None)]
    pair = _staleness(rows, hub=("error", None)).loc["8.3.1"]
    assert (pair["hub_check"], pair["status"]) == ("error", "Docker Hub: cannot be checked")
