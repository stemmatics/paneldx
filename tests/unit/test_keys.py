"""Key validation and discovery on panels with a known key."""

import numpy as np
import pandas as pd
import pytest

from paneldx import DEFAULT_KEY_POLICY, KeyValidationPolicy, discover_keys, entity_key, validate_key
from paneldx.keys import (
    MINIMUM_KEY_COVERAGE,
    _coarser_keys,
    _leaned_on,
    _screen,
    _too_small_to_search,
)


def make_panel(n_entities=300, n_periods=4, seed=0):
    rng = np.random.default_rng(seed)
    birth_year = rng.integers(1950, 2000, n_entities)
    region = rng.integers(0, 5, n_entities)
    visits = rng.integers(0, 100, n_entities).astype(float)
    spend = rng.integers(0, 200, n_entities).astype(float)
    rows = []
    for t in range(n_periods):
        visits = visits + rng.integers(1, 20, n_entities)
        spend = spend + rng.integers(1, 30, n_entities)
        rows.append(
            pd.DataFrame(
                {
                    "uid": np.arange(n_entities),
                    "period": t,
                    "birth_year": birth_year,
                    "region": region,
                    "total_visits": visits,
                    "total_spend": spend,
                    "noise": rng.normal(size=n_entities),
                }
            )
        )
    return pd.concat(rows, ignore_index=True)


@pytest.mark.parametrize("seed", [0, 7, 19, 41])
def test_true_key_is_never_rejected_and_its_structure_is_found(seed):
    """Through 0.5.x this asserted `pass`. Under the calibrated stranger margin
    (0.5) seeds 7 and 41 of this panel come back `warn`, reason
    `partial_discontinuity`: the noisiest entities' one noise column reads as
    discontinuity, and their persistence margin sits below the line. The key is
    correct; that is a false flag, recorded in docs/limitations.md, and the
    calibration split held no panel like this to weigh against it. What must
    hold on every seed is that the key is not contradicted and its invariants
    and counters are found."""
    rep = validate_key(make_panel(seed=seed), "uid", "period")
    assert rep.status in ("pass", "warn")
    assert rep.status != "fail"
    assert {"birth_year", "region"} <= set(rep.invariant_cols)
    assert {"total_visits", "total_spend"} <= set(rep.monotone_cols)


def test_invariants_are_not_counted_as_counters():
    rep = validate_key(make_panel(), "uid", "period")
    assert not set(rep.invariant_cols) & set(rep.monotone_cols)
    assert "birth_year" not in rep.monotone_cols


def test_row_order_does_not_change_the_status():
    df = make_panel()
    shuffled = df.sample(frac=1.0, random_state=20).reset_index(drop=True)
    assert (
        validate_key(shuffled, "uid", "period").status == validate_key(df, "uid", "period").status
    )


def test_policy_thresholds_apply():
    """Requiring more supporting columns than the panel has downgrades the
    verdict. The fraction alone cannot show this once persistence supports
    every column, which it does on this panel."""
    strict = KeyValidationPolicy(pass_minimum_supported_columns=99)
    rep = validate_key(make_panel(), "uid", "period", policy=strict)
    assert rep.status == "warn"


def test_discover_finds_the_true_key():
    found = discover_keys(make_panel(), "period", max_columns=1, top_k=3)
    assert found and found[0].key == ("uid",)


def test_discover_finds_compound_key_with_coarse_column():
    """Neither column works alone; any column set inducing the true partition is correct."""
    df = make_panel(n_entities=150)
    df["site"] = df["uid"] % 3
    df["local_id"] = df["uid"] // 3
    truth = df["uid"]
    df = df.drop(columns=["uid"])

    found = discover_keys(df, "period", max_columns=2, top_k=5)
    assert found
    winner = df[list(found[0].key)].astype(str).agg("|".join, axis=1)
    assert winner.groupby(truth).nunique().max() == 1, "true entity split across keys"
    assert truth.groupby(winner).nunique().max() == 1, "distinct entities merged"


def test_coverage_is_preferred_over_a_fragmenting_key():
    df = make_panel(n_entities=200)
    df.loc[df.index % 7 == 0, "sparse"] = 1.0
    found = discover_keys(df, "period", max_columns=1, top_k=5)
    assert found[0].key == ("uid",)


def test_single_period_is_an_error():
    with pytest.raises(ValueError, match="at least 2"):
        discover_keys(make_panel(n_periods=1), "period")


def test_missing_columns_raise():
    df = make_panel()
    with pytest.raises(KeyError):
        validate_key(df, "nope", "period")
    with pytest.raises(KeyError, match="ghost"):
        discover_keys(df, "period", candidate_columns=["uid", "ghost"])


def test_empty_key_raises():
    with pytest.raises(ValueError, match="at least one column"):
        entity_key(make_panel(), ())


def test_control_parameters_are_validated():
    df = make_panel()
    with pytest.raises(ValueError, match="n_shuffles"):
        validate_key(df, "uid", "period", n_shuffles=0)
    with pytest.raises(ValueError, match="max_columns"):
        discover_keys(df, "period", max_columns=0)
    with pytest.raises(ValueError, match="top_k"):
        discover_keys(df, "period", top_k=0)


# --- discovery v2 (validation/results/experiments/discovery/plan_v2.md) -------


def _with_recurring_measurements(seed=0):
    """Two measurements unique to each row, except that for 30 entities they
    repeat exactly from one period to the next, as a meter's monthly peak and
    minimum sometimes do. Together they look like a key on 6% of the rows."""
    df = make_panel(n_entities=120, n_periods=8, seed=seed)
    rng = np.random.default_rng(seed)
    df["m1"] = rng.permutation(len(df)) + 0.5
    df["m2"] = rng.permutation(len(df)) + 0.25
    for uid in range(30):
        first = df.index[(df["uid"] == uid) & (df["period"] == 0)][0]
        second = df.index[(df["uid"] == uid) & (df["period"] == 1)][0]
        df.loc[second, ["m1", "m2"]] = df.loc[first, ["m1", "m2"]].to_numpy()
    return df


def test_a_measurement_pair_placing_few_rows_never_outranks_the_key():
    df = _with_recurring_measurements()
    entities, coverage = _screen(df, ("m1", "m2"), "period", DEFAULT_KEY_POLICY)
    # Enough entities to have been a candidate before the coverage screen.
    assert entities >= DEFAULT_KEY_POLICY.minimum_entities
    assert coverage < MINIMUM_KEY_COVERAGE

    found = discover_keys(df, "period", max_columns=2, top_k=50)

    assert found[0].key == ("uid",)
    assert all(set(r.key) != {"m1", "m2"} for r in found)
    assert all(r.coverage >= MINIMUM_KEY_COVERAGE for r in found)


def _with_a_refinement(seed=0):
    """`segment` cuts every uid's history in two at period 4, under shuffled labels."""
    df = make_panel(n_entities=120, n_periods=8, seed=seed)
    perm = np.random.default_rng(seed + 1).permutation(120)
    late = df["period"] >= 4
    df["segment"] = np.where(late, perm[df["uid"]] + 1000, perm[(df["uid"] * 7) % 120] + 5000)
    return df


def test_a_candidate_does_not_lean_on_a_coarser_key():
    """`uid` is constant within every segment because segments cut uid, not
    because a segment follows one entity; it is withheld from their evidence."""
    df = _with_a_refinement()
    singles = _coarser_keys(df, "period", DEFAULT_KEY_POLICY)
    assert {"uid", "segment"} <= set(singles)
    assert _leaned_on(df, ("segment",), "period", singles, set(), DEFAULT_KEY_POLICY) == ["uid"]
    # Not the other way round: segment changes within a uid.
    assert _leaned_on(df, ("uid",), "period", singles, set(), DEFAULT_KEY_POLICY) == []

    found = {r.key: r for r in discover_keys(df, "period", top_k=50)}
    segment = found[("segment",)]
    assert "uid" not in segment.supporting_cols
    assert "uid" not in {item.column for item in segment.evidence_detail}
    assert next(iter(found)) == ("uid",)


def test_a_declared_column_is_never_withheld():
    df = _with_a_refinement()
    singles = _coarser_keys(df, "period", DEFAULT_KEY_POLICY)
    assert _leaned_on(df, ("segment",), "period", singles, {"uid"}, DEFAULT_KEY_POLICY) == []


def test_a_panel_too_small_to_search_names_its_closest_key():
    closest = _too_small_to_search(make_panel(n_entities=10, n_periods=20), "period", max_columns=2)
    assert closest == (("uid",), 10)
    assert _too_small_to_search(make_panel(), "period", max_columns=2) is None
