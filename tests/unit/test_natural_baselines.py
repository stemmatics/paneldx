"""The exploratory file-only baselines run on the natural-experiment breaks (synthetic frames)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from paneldx.periods import period_axis
from scripts import natural_baselines as nb


def panel(n_ids: int = 30, years: range = range(1990, 2020), seed: int = 0) -> pd.DataFrame:
    """Smooth trending series with small noise; one row per ID and year."""
    rng = np.random.default_rng(seed)
    rows = []
    for i in range(n_ids):
        level = rng.uniform(100, 1000)
        for t, year in enumerate(years):
            rows.append(
                {
                    "id": f"{i:03d}",
                    "year": year,
                    "size": level * (1.02**t) * rng.lognormal(0, 0.01),
                    "count": level / 10 * (1.01**t) * rng.lognormal(0, 0.01),
                }
            )
    return pd.DataFrame(rows)


def halve(frame: pd.DataFrame, ident: str, from_year: int) -> pd.DataFrame:
    """A split: the ID's size columns halve from ``from_year`` on."""
    out = frame.copy()
    rows = (out["id"] == ident) & (out["year"] >= from_year)
    out.loc[rows, ["size", "count"]] /= 2
    return out


def registered(ident: str, last_before: int, first_after: int, group: str = "cases") -> dict:
    change = {"date": "", "last_before": last_before, "first_after": first_after}
    return {ident: {"id": f"case-{ident}", "group": group, "changes": [change]}}


def test_constraints_pass_a_clean_panel_and_fail_a_duplicate_row():
    frame = panel(3)
    assert nb.constraints(frame, "id", "year")["verdict"] == "pass"
    duplicated = pd.concat([frame, frame.head(1)])
    result = nb.constraints(duplicated, "id", "year")
    assert result == {
        "missing_key_or_period": 0,
        "duplicate_key_period_rows": 1,
        "verdict": "fail",
    }


def test_gap_names_the_periods_either_side_of_a_hole():
    frame = panel(3)
    frame = frame[~((frame["id"] == "001") & frame["year"].between(2000, 2002))]
    steps = nb.gap_steps(frame, "id", "year", period_axis(frame["year"]))
    assert steps[["id", "before", "after"]].values.tolist() == [["001", 1999, 2003]]


def test_jump_flags_a_halving_at_its_step_and_keeps_the_period_dtype():
    frame = halve(panel(), "007", 2005)
    steps = nb.jump_steps(frame, "id", "year", "median")
    top = steps.sort_values("score").iloc[-1]
    assert (top["id"], top["before"], top["after"]) == ("007", 2004, 2005)
    assert top["score"] >= nb.JUMP_CUT
    assert steps["before"].dtype == frame["year"].dtype


def test_jump_needs_enough_steps_to_score_an_id():
    frame = panel(2, years=range(2000, 2004))  # 3 steps each, fewer than MIN_STEPS
    assert nb.jump_steps(frame, "id", "year", "median").empty


def test_qlr_column_peaks_at_a_level_shift_and_skips_short_series():
    position = np.arange(40)
    y = 0.02 * position + np.where(position >= 25, -0.7, 0.0)
    y = y + np.random.default_rng(1).normal(0, 0.01, 40)
    f = nb.qlr_column(position, y)
    assert int(np.nanargmax(f)) == 25
    assert np.nanmax(f) > nb.QLR_CUT
    assert np.isnan(f[: int(np.ceil(nb.QLR_TRIM * 40))]).all()  # trimmed ends
    assert np.isnan(nb.qlr_column(np.arange(5), np.arange(5.0))).all()


def test_qlr_column_returns_nothing_for_a_straight_line():
    position = np.arange(30)
    assert np.isnan(nb.qlr_column(position, 3.0 + 0.1 * position)).all()


@pytest.mark.parametrize("method", ["jump", "qlr"])
def test_a_break_is_named_and_queued_in_its_window_and_not_outside_it(method):
    frame = halve(panel(), "007", 2005)
    axis = period_axis(frame["year"])
    steps = nb.method_steps(method, frame, "id", "year", axis)
    at = nb.score_panel(steps, method, registered("007", 2004, 2005), axis, 30)
    assert at["ids"]["007"]["named"] and at["ids"]["007"]["queued_at_change"]
    elsewhere = nb.score_panel(steps, method, registered("007", 2012, 2013), axis, 30)
    assert not elsewhere["ids"]["007"]["named"]
    assert not elsewhere["ids"]["007"]["queued_at_change"]


def test_placebo_share_counts_unregistered_ids_named_in_the_same_window():
    flagged = pd.DataFrame(
        {"id": ["a", "a", "b", "c"], "before": [2004, 2010, 2004, 2015],
         "after": [2005, 2011, 2005, 2016], "score": [9.0] * 4}
    )  # fmt: skip
    axis = np.arange(1990, 2020)
    change = [{"last_before": 2004, "first_after": 2005}]
    assert nb.placebo_share(flagged, change, axis, scored=10) == pytest.approx(0.2)
    assert nb.placebo_share(flagged.iloc[:0], change, axis, scored=10) == 0.0


def test_summary_counts_an_entry_once_and_adds_placebo_chance():
    registry = {
        "cases": [
            {"id": "c1", "truth": "split", "kind": "k", "ids": ["x"], "panel": "p"},
            {"id": "c2", "truth": "recode", "kind": "k", "ids": ["y", "z"], "panel": "p"},
        ],
        "controls": [{"id": "n1", "kind": "shock", "ids": ["w"], "panel": "p"}],
    }

    def score(entry, named, placebo):
        return {"entry": entry, "named": named, "queued_at_change": False,
                "placebo_share": placebo}  # fmt: skip

    ids = {
        "x": score("c1", True, 0.5),
        "y": score("c2", True, 0.1),
        "z": score("c2", True, 0.1),
        "w": score("n1", False, 0.25),
    }
    method = {"ids": ids, "other_flagged": 3, "scored_unregistered_ids": 10}
    panels = {
        "p": {"constraints": {"verdict": "pass"}, "methods": dict.fromkeys(nb.METHODS[1:], method)}
    }
    summary = nb.summarise(panels, registry)["jump"]
    assert summary["primary_named"] == ["c1"]
    assert summary["primary_named_by_chance"] == 0.5
    assert summary["secondary_named"] == ["c2"]
    assert summary["controls_named"] == []
    assert summary["controls_named_by_chance"] == 0.25
    assert summary["named_by_kind"] == {"shock": "0/1", "split": "1/1"}


def test_qlr_null_records_the_cut_s_rejection_rate_on_intact_series():
    null = nb.qlr_null(lengths=(30,), draws=400, seed=1)
    row = null["lengths"]["30"]
    assert 0.0 < row["share_above_cut"] < 0.3
    assert row["quantile_95"] > nb.QLR_CUT  # the trend makes the stationary-table cut too low
