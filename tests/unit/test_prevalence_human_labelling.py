"""The blind human-labelling packet for prevalence half A (amendment A2)."""

from __future__ import annotations

import csv
import json

import numpy as np
import pandas as pd
import pytest

from scripts.prevalence import human_labelling as hl

QUEUE = hl.VERIFICATION / "queue.csv"
FROZEN = hl.RUN / "amendment_a1" / "amendment.json"


def need_unpublished_labels() -> None:
    """The queue and labels quote IDs, some of them people's names, so they are not published."""
    if not QUEUE.exists():
        pytest.skip("needs label files that are not published (verification/NOT_PUBLISHED.md)")


def key_positions() -> list[str]:
    need_unpublished_labels()
    with QUEUE.open() as handle:
        return [r["position"] for r in csv.DictReader(handle) if r["kind"] == "key"]


def full_key_map() -> dict[str, str]:
    return {f"K{n:03d}": p for n, p in enumerate(key_positions(), start=1)}


# --------------------------------------------------------------------------
# Time order
# --------------------------------------------------------------------------


def first_last(values: list, ident_rows: int | None = None):
    frame = pd.DataFrame({"id": ["a"] * len(values), "t": values})
    periods, note = hl.id_periods(frame, ["id"], "t", ["a"])
    return periods["a"]["first"], periods["a"]["last"], note


def test_us_dates_stored_as_text_are_ordered_in_time_not_alphabetically():
    first, last, note = first_last(["12/18/1979", "01/12/1995", "06/30/1988"])
    assert (first, last) == ("12/18/1979", "01/12/1995")
    assert "%m/%d/%Y" in note


def test_day_first_dates_are_read_day_first_when_a_day_exceeds_twelve():
    first, last, _ = first_last(["31-07-2012", "01-08-2011", "15-01-2012"])
    assert (first, last) == ("01-08-2011", "31-07-2012")


def test_ambiguous_month_day_is_flagged():
    _, _, note = first_last(["01/02/2015", "03/04/2016"])
    assert "either way round" in note


def test_mixed_years_quarters_and_month_names_share_one_scale():
    values = ["1988", "1988 - Apr", "1988 - Q4", "2026 - Jan", "2025 - Q3", "2025 - Sep"]
    first, last, note = first_last(values)
    assert (first, last) == ("1988", "2026 - Jan")
    assert "month" in note and "quarter" in note and "year" in note


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        (["2016/17", "2009/10", "2017/18"], ("2009/10", "2017/18")),  # one-year spans
        (["2001-03", "2017-19", "1999-01"], ("1999-01", "2017-19")),  # three-year, across 2000
        (["2002-11", "2002-04", "2003-01"], ("2002-04", "2003-01")),  # numbered months
    ],
)
def test_two_part_periods_are_spans_only_when_all_share_one_width(values, expected):
    first, last, _ = first_last(values)
    assert (first, last) == expected


def test_typed_periods_keep_their_order_and_unreadable_text_says_so():
    first, last, note = first_last([2005, 1999, 2010])
    assert (first, last) == ("1999", "2010") and "typed" in note
    _, _, note = first_last(["1", "2", "all"])
    assert "alphabetical" in note


# --------------------------------------------------------------------------
# Order and blocks
# --------------------------------------------------------------------------


def test_spread_order_is_a_reproducible_permutation_that_spreads_each_stratum():
    strata = {str(i): ("fail" if i < 60 else "pass" if i < 120 else "warn") for i in range(132)}
    positions = list(strata)
    order = hl.spread_order(strata, positions, seed=1)
    assert sorted(order) == sorted(positions)
    assert order == hl.spread_order(strata, positions, seed=1)
    assert order != hl.spread_order(strata, positions, seed=2)
    for start in range(0, 120, 20):
        block = [strata[p] for p in order[start : start + 20]]
        assert 7 <= block.count("fail") <= 11 and 7 <= block.count("pass") <= 11


def test_only_complete_blocks_count():
    key_map = {f"K{n:03d}": str(n) for n in range(1, 41)}
    returned = {r: {"label": "not broken"} for r in list(key_map)[:25]}
    done = hl.complete_blocks(returned, key_map)
    assert done == {f"K{n:03d}" for n in range(1, 21)}


# --------------------------------------------------------------------------
# Returned sheets, agreement, consensus
# --------------------------------------------------------------------------


def test_returned_csv_is_read_and_labels_are_checked(tmp_path):
    path = tmp_path / "returned.csv"
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["row_id", *hl.ANSWER_FIELDS])
        writer.writeheader()
        writer.writerow({"row_id": "K001", "label": " Broken ", "evidence": "x", "minutes": "12"})
        writer.writerow({"row_id": "L01", "label": "leak"})
    got = hl.read_returned(path)
    assert got["K001"]["label"] == "broken" and got["K001"]["minutes"] == "12"
    hl.check_labels(got, "1")
    got["K001"]["label"] = "leak"
    with pytest.raises(SystemExit, match="K001"):
        hl.check_labels(got, "1")


def test_compare_counts_agreement_and_the_decided_rows():
    first = {"K001": "broken", "K002": "not broken", "K003": "cannot tell", "L01": "leak"}
    second = {"K001": "broken", "K002": "broken", "K003": "not broken", "L01": "leak"}
    result = hl.compare(first, second, sorted(first))
    assert result["rows"] == 4
    assert result["table"]["yes / yes"] == 2
    assert result["table"]["no / yes"] == 1
    assert result["both_decided"]["rows"] == 3


def test_consensus_keeps_agreed_rows_and_defaults_an_unresolved_row_to_cannot_tell(tmp_path):
    first = {"K001": "broken", "K002": "not broken", "K003": "not broken"}
    second = {"K001": "broken", "K002": "broken", "K003": "broken"}
    path = tmp_path / "consensus.csv"
    path.write_text("row_id,consensus_label\nK002,Not broken\nK003,\n")
    agreed = hl._consensus(first, second, sorted(first), path)
    assert agreed == {"K001": "broken", "K002": "not broken", "K003": "cannot tell"}


# --------------------------------------------------------------------------
# The estimate path
# --------------------------------------------------------------------------


def test_the_ai_labels_through_this_path_give_the_frozen_estimate():
    key_map = full_key_map()
    got = hl.human_estimate(hl.ai_labels(key_map), key_map)
    frozen = json.loads(FROZEN.read_text())["populations"]["registered"]["estimates"]
    assert got["frozen_estimator"]["corrected"] == pytest.approx(
        frozen["frozen_estimator"]["corrected"]
    )
    assert got["finite_population_jeffreys"]["interval95"] == pytest.approx(
        frozen["finite_population_jeffreys"]["interval95"]
    )
    assert sum(got["labelled_per_stratum"].values()) == 173


def test_score_without_consensus_writes_the_disagreements(tmp_path):
    key_map = dict(list(full_key_map().items())[:20])
    packet = tmp_path / "packet"
    (packet / "coordinator").mkdir(parents=True)
    (packet / "coordinator" / "key.json").write_text(json.dumps(key_map))
    rng = np.random.default_rng(0)
    paths = {}
    for who in hl.LABELLERS:
        path = tmp_path / f"labeller_{who}.csv"
        with path.open("w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=["row_id", *hl.ANSWER_FIELDS])
            writer.writeheader()
            for row_id in key_map:
                label = hl.KEY_LABELS[int(rng.integers(3))]
                writer.writerow({"row_id": row_id, "label": label, "minutes": "10"})
        paths[who] = path
    result = hl.score(packet, paths, None, tmp_path / "out")
    assert result["rows_labelled_by_both_in_complete_blocks"] == 20
    with (tmp_path / "out" / "disagreements.csv").open() as handle:
        assert len(list(csv.DictReader(handle))) == result["disagreements_to_adjudicate"]
    assert result["minutes_per_row_median"] == {"1": 10.0, "2": 10.0}


def test_the_period_audit_tells_text_order_from_time_order():
    assert hl._ordering(pd.Series([2001, 2002])) == "typed"
    assert hl._ordering(pd.Series(["2001", "2002-04"])) == "text, alphabetical is time order"
    assert hl._ordering(pd.Series(["12/18/1979", "01/12/1995"])) == (
        "text, alphabetical differs from time order"
    )
    assert hl._ordering(pd.Series(["1", "all"])) == "text, no time order found"


# --------------------------------------------------------------------------
# What a return may be used for (A2 section 5), and the rates of section 4
# --------------------------------------------------------------------------


def packet_map() -> dict[str, str]:
    """K and L row IDs over every queue row, as the real coordinator key holds."""
    need_unpublished_labels()
    with QUEUE.open() as handle:
        rows = list(csv.DictReader(handle))
    keys = [r["position"] for r in rows if r["kind"] == "key"]
    leaks = [r["position"] for r in rows if r["kind"] != "key"]
    out = {f"K{n:03d}": p for n, p in enumerate(keys, start=1)}
    out.update({f"L{n:02d}": p for n, p in enumerate(leaks, start=1)})
    return out


def returned_as_ai(tmp_path, key_map, rows: list[str]) -> dict:
    """Both labellers return the AI labels on `rows`, and nothing else."""
    ai = hl.ai_labels(key_map)
    packet = tmp_path / "packet"
    (packet / "coordinator").mkdir(parents=True, exist_ok=True)
    (packet / "coordinator" / "key.json").write_text(json.dumps(key_map))
    paths = {}
    for who in hl.LABELLERS:
        path = tmp_path / f"labeller_{who}.csv"
        with path.open("w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=["row_id", *hl.ANSWER_FIELDS])
            writer.writeheader()
            for row_id in key_map:
                label = ai[row_id] if row_id in rows else ""
                writer.writerow({"row_id": row_id, "label": label, "minutes": "5"})
        paths[who] = path
    return {"packet": packet, "paths": paths}


@pytest.mark.parametrize(("blocks", "status"), [(0, "pilot"), (2, "pilot"), (3, "audit")])
def test_below_three_complete_blocks_is_a_pilot_with_agreement_only(tmp_path, blocks, status):
    key_map = packet_map()
    rows = [f"K{n:03d}" for n in range(1, 20 * blocks + 1)]
    got = returned_as_ai(tmp_path, key_map, rows)
    result = hl.score(got["packet"], got["paths"], None, tmp_path / "out")
    assert result["analysis"]["status"] == status
    assert result["analysis"]["complete_key_blocks_by_both"] == blocks
    assert result["analysis"]["key_rows_by_both"] == 20 * blocks
    rated = ("labeller_1", "labeller_2", "ai_same_rows")
    if status == "pilot":  # no prior-only estimate from zero or few labels
        assert not any(k in result for k in rated)
    else:
        assert all(result[k]["estimate"] is not None for k in rated)
        assert result["labeller_1"]["label_source"].startswith("human 1")


def test_the_short_last_block_does_not_count_towards_the_three(tmp_path):
    """Two 20-row blocks plus the complete 13-row last block (53 rows) is still a pilot."""
    key_map = packet_map()
    keys = sorted(r for r in key_map if r.startswith("K"))
    assert len(keys) % 20 == 13  # K161-K173
    rows = keys[:40] + keys[160:]
    got = returned_as_ai(tmp_path, key_map, rows)
    result = hl.score(got["packet"], got["paths"], None, tmp_path / "out")
    assert result["analysis"]["status"] == "pilot"
    assert result["analysis"]["complete_key_blocks_by_both"] == 2
    assert result["analysis"]["key_rows_by_both"] == 53  # still scored for agreement
    assert "labeller_1" not in result


def _write_return(path, ids, label="cannot tell"):
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["row_id", *hl.ANSWER_FIELDS])
        writer.writeheader()
        for row_id in ids:
            writer.writerow({"row_id": row_id, "label": label, "minutes": "1"})
    return path


@pytest.mark.parametrize("order", ["keys first", "leakage first"])
def test_a_labeller_returning_the_two_csvs_is_scored_on_both(tmp_path, order):
    key_map = packet_map()
    keys = [r for r in key_map if r.startswith("K")]
    leaks = [r for r in key_map if r.startswith("L")]
    files = [
        _write_return(tmp_path / "keys.csv", keys),
        _write_return(tmp_path / "leak.csv", leaks),
    ]
    if order == "leakage first":
        files.reverse()
    returned_as_ai(tmp_path, key_map, [])  # writes the packet key
    args = ["score", "--packet", str(tmp_path / "packet"), "--out", str(tmp_path / "out")]
    for who in hl.LABELLERS:
        for f in files:
            args += ["--labeller", f"{who}={f}"]
    assert hl.main(args) == 0
    result = json.loads((tmp_path / "out" / "human_labels_score.json").read_text())
    assert result["analysis"]["status"] == "full"
    assert result["rows_labelled_by_both_in_complete_blocks"] == len(key_map)


def test_a_row_in_two_files_or_outside_the_packet_stops_the_scoring(tmp_path):
    key_map = {f"K{n:03d}": str(n) for n in range(1, 21)}
    one = _write_return(tmp_path / "one.csv", ["K001", "K002"])
    two = _write_return(tmp_path / "two.csv", ["K002"])
    with pytest.raises(SystemExit, match="K002 are in two files"):
        hl.read_labeller([one, two], "1", key_map)
    stray = _write_return(tmp_path / "stray.csv", ["K999"])
    with pytest.raises(SystemExit, match="not in this packet"):
        hl.read_labeller(stray, "1", key_map)
    repeated = _write_return(tmp_path / "repeated.csv", ["K001", "K001"])
    with pytest.raises(SystemExit, match="more than once"):
        hl.read_returned(repeated)


def test_a_complete_return_reproduces_every_frozen_ai_rate(tmp_path):
    """Labels equal to the AI's must give the AI's PPV, miss rate and leakage counts."""
    key_map = packet_map()
    got = returned_as_ai(tmp_path, key_map, list(key_map))
    consensus = tmp_path / "consensus.csv"
    consensus.write_text("row_id,consensus_label\n")
    result = hl.score(got["packet"], got["paths"], consensus, tmp_path / "out")
    assert result["analysis"]["status"] == "full"
    frozen = json.loads((hl.VERIFICATION / "estimate.json").read_text())
    for name in ("ppv_fail", "miss_rate_pass"):
        assert result["consensus"][name]["broken"] == frozen[name]["broken"]
        assert result["consensus"][name]["judged"] == frozen[name]["judged"]
    leakage = json.loads((hl.VERIFICATION / "leakage_estimate.json").read_text())["strata"]
    for stratum, counts in leakage.items():
        for label in ("leak", "legitimate", "cannot tell"):
            assert result["consensus"]["leakage"][stratum][label] == counts[label]
    assert result["consensus"]["leakage"]["underpowered"] is True
