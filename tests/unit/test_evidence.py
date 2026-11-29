"""Persistence evidence: what a column says about a key, and how surely."""

import numpy as np
import pandas as pd
import pytest

from paneldx.evidence import (
    ALPHA,
    PERMUTATIONS,
    benjamini_hochberg,
    categorical_stability,
    column_evidence,
    numeric_persistence,
)
from paneldx.keys import _usable_columns, entity_key


def ar1_panel(n=300, t=6, rho=0.9, seed=0, n_columns=3):
    """A panel whose numeric columns persist within an entity at `rho`.

    Nothing here is invariant and nothing only rises, so through 0.5.x this
    panel offered no evidence at all.
    """
    rng = np.random.default_rng(seed)
    series = [rng.normal(0, 1, n) for _ in range(n_columns)]
    frames = []
    for period in range(t):
        columns = {"uid": np.arange(n), "period": period}
        for i, values in enumerate(series):
            series[i] = rho * values + np.sqrt(1 - rho**2) * rng.normal(0, 1, n)
            columns[f"x{i}"] = series[i]
        frames.append(pd.DataFrame(columns))
    return pd.concat(frames, ignore_index=True)


def evidence_for(df, key="uid", time="period", **kwargs):
    columns = _usable_columns(df, (key,), time)
    return column_evidence(df, entity_key(df, [key]), df[time], columns, **kwargs)


@pytest.mark.parametrize("rho", [0.9, 0.5])
def test_a_persistent_column_beats_the_shuffled_null(rho):
    supported = [item for item in evidence_for(ar1_panel(rho=rho)) if item.supports]

    assert len(supported) == 3
    assert all(item.observed > item.null_mean for item in supported)


def test_a_column_with_no_persistence_does_not_support_the_key():
    """rho = 0 is the case that must abstain. The rows are still correctly
    keyed, but the data carries nothing that says so."""
    evidence = evidence_for(ar1_panel(rho=0.0))

    assert not any(item.supports for item in evidence)
    assert all(abs(item.gap) < 0.1 for item in evidence)


def test_the_null_sits_near_zero_for_a_correctly_keyed_panel():
    """The null is what the measure would be with the linkage destroyed, so a
    null far from zero would mean the shuffle failed to destroy it."""
    for item in evidence_for(ar1_panel(rho=0.9)):
        assert abs(item.null_mean) < 0.05
        assert item.n_null == PERMUTATIONS


def test_a_near_identifier_categorical_column_is_skipped():
    df = ar1_panel(n=100, t=4)
    df["label"] = [f"L{i}" for i in range(len(df))]

    skipped = {item.column: item.skipped for item in evidence_for(df) if item.skipped}

    assert skipped == {"label": "mostly distinct values"}


def test_a_numeric_column_is_never_skipped_for_being_distinct():
    """A continuous measurement is distinct in nearly every row by nature.
    Judging numerics by that rule skipped every column and measured nothing."""
    evidence = {item.column: item for item in evidence_for(ar1_panel(rho=0.9))}

    assert not any(item.skipped for item in evidence.values())


def test_a_stable_categorical_column_supports_the_key():
    df = ar1_panel(n=200, t=5)
    df["region"] = (df["uid"] % 4).astype(str)

    region = next(item for item in evidence_for(df) if item.column == "region")

    assert region.measure == "stability"
    assert region.observed == 1.0
    assert region.supports


def test_gaps_are_not_treated_as_adjacent_periods():
    """A gap is missing time, not a small change."""
    values = np.array([1.0, 2.0, 3.0, 4.0])
    adjacent = np.array([True, False, True])

    assert np.isfinite(numeric_persistence(values, adjacent))
    assert np.isnan(numeric_persistence(values, np.array([False, False, False])))


def test_categorical_stability_counts_unchanged_steps():
    values = np.array(["a", "a", "b", "b"], dtype=object)

    assert categorical_stability(values, np.array([True, True, True])) == pytest.approx(2 / 3)
    assert np.isnan(categorical_stability(values, np.array([False, False, False])))


def test_the_permutation_p_can_never_be_zero():
    """With n shuffles the smallest attainable p is 1/(n+1). Reporting zero
    would claim more than a finite permutation set can support."""
    smallest = min(item.p_value for item in evidence_for(ar1_panel(rho=0.9)))

    assert smallest == pytest.approx(1 / (PERMUTATIONS + 1))
    assert smallest > 0


def test_the_permutation_floor_stays_below_alpha():
    """The 3.1.0 defect: at 20 shuffles and alpha 0.01 no column could ever be
    supported, however strongly it persisted."""
    assert 1 / (PERMUTATIONS + 1) <= ALPHA


def test_benjamini_hochberg_preserves_input_order():
    adjusted = benjamini_hochberg([0.04, 0.01, 0.30])

    assert adjusted[1] < adjusted[0] < adjusted[2]


def test_benjamini_hochberg_is_monotone_and_bounded():
    raw = [0.001, 0.02, 0.04, 0.5, 0.9]
    adjusted = benjamini_hochberg(raw)

    assert adjusted == sorted(adjusted)
    assert all(value <= 1.0 for value in adjusted)
    assert all(a >= r for a, r in zip(adjusted, raw, strict=True))


def test_benjamini_hochberg_ignores_columns_that_were_not_scored():
    adjusted = benjamini_hochberg([0.01, float("nan"), 0.02])

    assert np.isnan(adjusted[1])
    assert np.isfinite(adjusted[0]) and np.isfinite(adjusted[2])


def test_the_same_seed_gives_the_same_evidence():
    first = evidence_for(ar1_panel(rho=0.9), random_state=7)
    second = evidence_for(ar1_panel(rho=0.9), random_state=7)

    assert [item.p_value for item in first] == [item.p_value for item in second]
