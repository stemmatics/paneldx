"""The half-A runner and the verification estimator, on synthetic data only."""

from __future__ import annotations

import hashlib
import importlib.util

import numpy as np
import pandas as pd
import pytest

from scripts.prevalence import run_half, verification

# Reading a panel goes through the prevalence collectors, which import pyarrow
# at module level: the study ran with it installed, but the base install (the
# lower-bounds CI job) has no extras.
needs_pyarrow = pytest.mark.skipif(
    importlib.util.find_spec("pyarrow") is None,
    reason="the prevalence readers need pyarrow (the parquet extra)",
)


def _candidate(tmp_path, frame: pd.DataFrame, **extra) -> dict:
    folder = tmp_path / "set"
    folder.mkdir(exist_ok=True)
    path = folder / "panel.csv"
    frame.to_csv(path, index=False)
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    return {
        "id": "synthetic",
        "panel_file": "panel.csv",
        "entity_column": "id",
        "time_column": "year",
        "files": [
            {
                "name": "panel.csv",
                "sha256": sha,
                "local_path": "tests/validation/data/prevalence/set/panel.csv",
            }
        ],  # fmt: skip
        "_leakage": None,
        **extra,
    }


def _panel(entities: int = 30, periods: int = 6) -> pd.DataFrame:
    rng = np.random.default_rng(0)
    rows = [(e, t, rng.normal(e, 1)) for e in range(entities) for t in range(periods)]
    return pd.DataFrame(rows, columns=["id", "year", "x"])


def test_only_half_a_may_run():
    with pytest.raises(SystemExit):
        run_half.half_candidates("B")


@needs_pyarrow
def test_eligibility_checks_run_in_plan_order(tmp_path):
    candidate = _candidate(tmp_path, _panel())
    assert run_half.eligibility(candidate, tmp_path)[0] is None

    changed = dict(candidate, files=[dict(candidate["files"][0], sha256="0" * 64)])
    assert run_half.eligibility(changed, tmp_path)[0] == "ineligible_changed_bytes"

    missing_column = dict(candidate, time_column="month")
    assert run_half.eligibility(missing_column, tmp_path)[0] == "columns_missing"

    one_row_each = _candidate(tmp_path, _panel(periods=1))
    assert run_half.eligibility(one_row_each, tmp_path)[0] == "not_longitudinal"


def test_shards_are_fixed_by_the_id():
    ids = [f"c{i}" for i in range(200)]
    shards = [run_half.shard_of(i, 4) for i in ids]
    assert shards == [run_half.shard_of(i, 4) for i in ids]
    assert set(shards) == {0, 1, 2, 3}


def test_a_reason_outside_the_frozen_table_counts_as_error():
    class Report:
        status, reason, verdict, measurement = "fail", "pack_rule_broken", "", ""
        n_entities = n_usable_cols = 0
        coverage = duplicate_rate = evidence_frac = discontinuous_share = 0.0
        row_index_columns = ()
        rank_lock_before = ""

        class verification:
            outcome = "contradicted"

    assert run_half.key_record(Report())["counted_as"] == "error"


def test_shape_counts_gaps(tmp_path):
    frame = _panel(entities=4, periods=4)
    frame = frame[~((frame["id"] == 0) & (frame["year"] == 1))]
    stats = run_half.shape(frame, ["id"], "year")
    assert stats["entities"] == 4 and not stats["balanced"]
    assert stats["share_entities_with_gaps"] == pytest.approx(0.25)


def test_two_phase_estimate_matches_the_hand_computation():
    weights = {"fail": 0.2, "warn": 0.2, "inconclusive": 0.4, "pass": 0.2}
    labelled = {
        "fail": ["broken"] * 8 + ["not broken"] * 2,
        "warn": ["broken"] * 5 + ["not broken"] * 5,
        "inconclusive": ["broken"] * 1 + ["not broken"] * 3 + ["cannot tell"],
        "pass": ["not broken"] * 10,
    }
    # 0.2*0.8 + 0.2*0.5 + 0.4*0.25 + 0.2*0 = 0.36
    assert verification.point(weights, labelled, None) == pytest.approx(0.36)
    # cannot tell as broken: inconclusive becomes 2/5
    assert verification.point(weights, labelled, "broken") == pytest.approx(0.42)
    low, high = verification.bootstrap(weights, labelled, reps=2000)
    assert low < 0.36 < high


def test_an_unsampled_stratum_leaves_no_point_estimate():
    weights = {"fail": 0.5, "inconclusive": 0.5}
    assert verification.point(weights, {"fail": ["broken"]}, None) is None


def test_wilson_bounds():
    low, high = verification.wilson(0, 60)
    assert low == 0.0 and high == pytest.approx(0.0602, abs=1e-3)


@needs_pyarrow
def test_lookup_ids_and_contributors_on_a_synthetic_panel(tmp_path):
    frame = _panel()
    frame["y"] = frame["x"] * 2
    frame["z"] = np.arange(len(frame), dtype=float)
    candidate = _candidate(tmp_path, frame, _leakage={"target": "y", "set_aside": []})
    ids = verification.lookup_ids(candidate, tmp_path)
    assert len(ids) == 5 and ids == verification.lookup_ids(candidate, tmp_path)
    unflagged = {"leakage": {"status": "pass", "top_contributors": []}}
    assert verification.contributors(candidate, unflagged, tmp_path)[0] == "x"
    flagged = {"leakage": {"status": "fail", "top_contributors": ["x"]}}
    assert verification.contributors(candidate, flagged, tmp_path) == ["x"]
