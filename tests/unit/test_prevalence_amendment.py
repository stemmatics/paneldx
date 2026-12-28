"""Amendment A1 to prevalence half A: duplicates, primary-only counts, estimates."""

from __future__ import annotations

import json

import pytest

from scripts.prevalence import amendment_a1 as a1
from scripts.prevalence.verification import point


def entry(candidate_id: str, half: str, eligible: bool | None = None) -> dict:
    out = {"id": candidate_id, "half": half}
    if eligible is not None:
        out["eligible"] = eligible
    return out


@pytest.mark.parametrize(
    ("entries", "kind"),
    [
        ([entry("b1", "B"), entry("b2", "B")], "within_B"),
        ([entry("a", "A", True), entry("b", "B")], "A_analysed_with_B_copy"),
        ([entry("a", "A", False), entry("b", "B")], "A_ineligible_with_B_copy"),
        ([entry("a1", "A", True), entry("a2", "A", True)], "within_A_both_analysed"),
        ([entry("a1", "A", False), entry("a2", "A", True)], "within_A"),
    ],
)
def test_a_duplicate_group_is_classified_by_half_and_eligibility(entries, kind):
    assert a1.duplicate_kind(entries) == kind


def test_byte_identical_files_are_grouped_from_the_recorded_hash():
    candidates = [
        {"id": "x", "panel_file": "p.csv", "files": [{"name": "p.csv", "sha256": "h1"}]},
        {"id": "y", "panel_file": "p.csv", "files": [{"name": "p.csv", "sha256": "h1"}]},
        {"id": "z", "panel_file": "p.csv", "files": [{"name": "p.csv", "sha256": "h2"}]},
    ]
    split = {"x": "A", "y": "B", "z": "A"}
    records = {"x": {"eligible": True, "key": {"status": "fail"}}}

    groups = a1.byte_duplicates(candidates, split, records)

    assert len(groups) == 1
    assert groups[0]["kind"] == "A_analysed_with_B_copy"
    assert a1.b_copies_of_analysed_a(groups) == ["y"]


def test_each_analysed_duplicate_is_counted_once_keeping_the_first_id():
    groups = [{"entries": [entry("b_second", "A", True), entry("a_first", "A", True)]}]

    assert a1.counted_once(groups) == ["b_second"]


def test_the_pack_arm_error_counts_only_in_the_primary_only_population():
    errored = {"eligible": True, "error": "TypeError", "key": {"counted_as": "fail"}}

    assert a1.verdict_of(errored, primary_only=False) is None
    assert a1.verdict_of(errored, primary_only=True) == "fail"


def test_no_broken_label_with_rows_left_unjudged_keeps_a_positive_upper_end():
    # The frozen bootstrap gives [0, 0] here; 20 rows nobody could judge remain.
    sizes = {"warn": 60}
    labelled = {"warn": ["not broken"] * 40 + ["cannot tell"] * 20}

    result = a1.finite_population(sizes, labelled, draws=2_000)

    assert result["interval95"][0] == 0.0
    assert result["interval95"][1] > 0.0


def test_a_fully_judged_census_has_no_sampling_uncertainty():
    sizes = {"pass": 10}
    labelled = {"pass": ["broken"] * 2 + ["not broken"] * 8}

    result = a1.finite_population(sizes, labelled, draws=2_000)

    assert result["interval95"] == [0.2, 0.2]


def test_the_unclear_share_table_ends_at_the_registered_bounds():
    sizes = {"fail": 30, "pass": 20}
    labelled = {
        "fail": ["broken", "not broken", "not broken", "cannot tell"],
        "pass": ["not broken", "cannot tell", "cannot tell"],
    }
    weights = {v: n / 50 for v, n in sizes.items()}

    table = a1.unclear_broken_table(sizes, labelled)

    assert table[0]["prevalence"] == pytest.approx(point(weights, labelled, "not broken"))
    assert table[-1]["prevalence"] == pytest.approx(point(weights, labelled, "broken"))


def test_the_committed_amendment_reproduces_the_frozen_estimate():
    amendment = json.loads((a1.OUT / "amendment.json").read_text())
    frozen = json.loads((a1.RUN / "verification" / "estimate.json").read_text())

    registered = amendment["populations"]["registered"]
    assert registered["with_verdict"] == frozen["eligible_with_verdict"]
    estimate = registered["estimates"]["frozen_estimator"]
    assert estimate["corrected"] == frozen["corrected"]
    assert estimate["bootstrap95"] == frozen["corrected_interval95"]
