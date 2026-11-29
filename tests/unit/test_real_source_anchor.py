"""The real-source lookup rule on tiny frames: each clause fires when, and only when, it should."""

import numpy as np
import pandas as pd
import pytest

from paneldx.active_anchor import FAIL, design, estimate
from validation.harness.real_source_anchor import (
    ORIGIN,
    RULES,
    Check,
    answer_all,
    check_against_estimate,
    damaged_ids,
    fast_estimate,
    lookup,
    run_designs,
)

PERIODS = np.array([2000, 2001, 2002])
EMP = (Check("emp", "emp", 0.05),)


def official(values, periods=PERIODS):
    return pd.DataFrame({"emp": values}, index=pd.Index(periods, name="period"))


def rows(values, periods=PERIODS):
    return pd.DataFrame({"year": periods, "emp": values})


def test_agreeing_rows_are_one_entity():
    res = lookup(rows([100.0, 104.9, 95.1]), "year", official([100.0, 100.0, 100.0]), EMP, PERIODS)
    assert not res.not_one_entity
    assert res.compared_periods == 3


def test_one_period_beyond_tolerance_is_not_one_entity():
    res = lookup(rows([100.0, 105.1, 100.0]), "year", official([100.0, 100.0, 100.0]), EMP, PERIODS)
    assert res.not_one_entity
    assert res.clause == "value"


def test_unresolved_id_is_not_one_entity():
    assert lookup(rows([1.0, 1.0, 1.0]), "year", None, EMP, PERIODS).clause == "unresolved"


def test_missing_and_duplicate_periods():
    off = official([100.0, 100.0, 100.0])
    short = rows([100.0, 100.0], PERIODS[:2])
    assert lookup(short, "year", off, EMP, PERIODS).clause == "missing_period"
    doubled = rows([100.0, 100.0, 100.0, 100.0], np.array([2000, 2000, 2001, 2002]))
    assert lookup(doubled, "year", off, EMP, PERIODS).clause == "duplicate_period"


def test_periods_outside_the_official_record_are_not_compared():
    # The official series starts in 2001: the panel's wildly different 2000 is not judged,
    # and the panel lacking a period the official record has nothing for is not a gap.
    off = official([np.nan, 100.0, 100.0])
    assert not lookup(rows([5.0, 100.0, 100.0]), "year", off, EMP, PERIODS).not_one_entity
    assert not lookup(rows([100.0, 100.0], PERIODS[1:]), "year", off, EMP, PERIODS).not_one_entity


def test_missing_panel_values_are_not_disagreements():
    off = official([100.0, 100.0, 100.0])
    res = lookup(rows([100.0, np.nan, 100.0]), "year", off, EMP, PERIODS)
    assert not res.not_one_entity


def test_absolute_tolerance_and_second_check():
    checks = (Check("emp", "emp", 0.05), Check("unemp", "unemp", 1.0, "absolute"))
    off = pd.DataFrame(
        {"emp": [100.0] * 3, "unemp": [5.0, 5.0, 5.0]}, index=pd.Index(PERIODS, name="period")
    )
    ok = pd.DataFrame({"year": PERIODS, "emp": [100.0] * 3, "unemp": [5.9, 4.1, 5.0]})
    bad = ok.assign(unemp=[5.0, 6.2, 5.0])
    assert not lookup(ok, "year", off, checks, PERIODS).not_one_entity
    assert lookup(bad, "year", off, checks, PERIODS).clause == "value"


def test_answer_all_and_truth_on_a_swapped_period():
    panel = pd.DataFrame(
        {
            "id": ["A", "A", "A", "B", "B", "B"],
            "year": list(PERIODS) * 2,
            "emp": [100.0, 100.0, 100.0, 300.0, 300.0, 300.0],
        }
    )
    panel[ORIGIN] = panel["id"]
    sizes = panel.groupby(ORIGIN).size().to_dict()
    off = pd.concat(
        {"A": official([100.0] * 3), "B": official([300.0] * 3)}, names=["entity", "period"]
    )
    cw = {"A": "A", "B": "B"}
    clean = answer_all(panel.drop(columns=[ORIGIN]), "id", "year", cw, off, EMP)
    assert not any(a.not_one_entity for a in clean.values())
    assert not any(damaged_ids(panel, "id", sizes).values())

    swapped = panel.copy()
    swapped.loc[[2, 5], "id"] = ["B", "A"]  # labels swapped in the last period
    ans = answer_all(swapped.drop(columns=[ORIGIN]), "id", "year", cw, off, EMP)
    assert all(a.not_one_entity and a.clause == "value" for a in ans.values())
    assert all(damaged_ids(swapped, "id", sizes).values())


@pytest.mark.parametrize("source_error", [0.05, 0.01])
def test_fast_estimate_matches_estimate_under_both_rules(source_error):
    # 46 IDs, three disputed on a correct key, an AI pointing exactly at them: the case
    # where the two rules disagree. Every design is checked, not only the first few.
    ids = [f"s{i}" for i in range(46)]
    answers = {i: i in {"s3", "s17", "s30"} for i in ids}
    y = np.array([answers[i] for i in ids])
    for budget in (10, 20, 30):
        for seed in range(40):
            d = design(ids, y.astype(float), budget=budget, seed=seed)
            res = fast_estimate(d, y, source_error)
            assert check_against_estimate(d, answers, res, source_error) == len(RULES)


def test_fast_estimate_is_paneldx_verified_bound_without_a_second_division():
    ids = [f"s{i}" for i in range(48)]
    d = design(ids, None, budget=30, seed=1)
    res = fast_estimate(d, np.zeros(48, dtype=bool), 0.05)
    ref = estimate(d, {i: False for i in d.ask}, source_error=0.05)
    assert res.verified_upper == ref.verified_upper
    assert ref.verdict != FAIL


def test_aligned_ai_breaks_only_the_independent_rule():
    ids = [f"s{i}" for i in range(46)]
    answers = {i: i in {"s3", "s17", "s30"} for i in ids}
    scores = {i: float(answers[i]) for i in ids}
    r = run_designs(ids, answers, scores, "paneldx", 10, 200, seed_base=7_000_010)
    assert r["fail"]["independent"] / r["designs"] > 0.5
    assert r["fail"]["robust"] / r["designs"] <= 0.05
