"""The shape rule (F2) that experiment E1 evaluated, kept in validation.harness.e1_shape.

Not part of paneldx: E1 failed it (gate E1-e) and it was removed from
paneldx.lookup before release. These tests keep the experiment's rule as it ran.
"""

import math

import numpy as np
import pandas as pd
import pytest

from paneldx.lookup import (
    DUPLICATE_PERIOD,
    MISSING_PERIOD,
    VALUE,
    WINDOW_FROM_FIRST,
    Check,
    LookupRule,
)
from paneldx.lookup import answer_all as r3_answer_all
from paneldx.lookup import lookup as r3_lookup
from validation.harness.e1_shape import (
    GROWTH_MISMATCH,
    LEVEL,
    RATIO_BREAK,
    RATIO_ERRATIC,
    Shape,
    ShapeRule,
    answer_all,
    lookup,
    shape_test,
)

PERIODS = np.array([2000, 2001, 2002, 2003])
R3 = LookupRule((Check("emp", "emp", 0.05),))


def official(values, periods=PERIODS, column="emp"):
    return pd.DataFrame({column: values}, index=pd.Index(periods, name="period"))


def rows(values, periods=PERIODS):
    return pd.DataFrame({"year": periods, "emp": values})


def test_a_shape_rule_is_described_as_the_r3_rule_plus_its_shape():
    shaped = ShapeRule(R3.checks, shape=Shape())
    assert shaped.describe() == {**R3.describe(), "shape": shaped.describe()["shape"]}
    assert shaped.rule_hash() != R3.rule_hash()
    assert ShapeRule(R3.checks, shape=Shape(tau=0.03)).rule_hash() != shaped.rule_hash()
    assert ShapeRule(R3.checks, WINDOW_FROM_FIRST, "shape-1", Shape()).rule_hash() == (
        ShapeRule(R3.checks, window=WINDOW_FROM_FIRST, name="shape-1").rule_hash()
    )


def test_answer_all_leaves_an_r3_rule_to_the_package():
    df = pd.DataFrame({"id": ["a"] * 4 + ["b"] * 4, "year": list(PERIODS) * 2, "emp": 100.0})
    df.loc[2, "emp"] = 120.0
    off = pd.concat({"A": official([100.0] * 4), "B": official([100.0] * 4)}, names=["entity"])
    cw = {"a": "A", "b": "B"}
    assert answer_all(df, "id", "year", cw, off, R3) == r3_answer_all(df, "id", "year", cw, off, R3)


# --------------------------------------------------------------------------
# F2: the shape rule on synthetic series
# --------------------------------------------------------------------------

T = 30
SHAPE = Shape()


def smooth_official(seed=1):
    rng = np.random.default_rng(seed)
    t = np.arange(T)
    return 1e6 * np.exp(0.02 * t + rng.normal(0, 0.002, T).cumsum())


def clauses(x, o, shape=SHAPE):
    return [c for c, _ in shape_test(np.asarray(x), np.asarray(o), shape)[0]]


def test_a_constant_offset_is_one_entity_under_shape_and_not_under_r3():
    o = smooth_official()
    x = o * 1.06 * np.exp(np.random.default_rng(2).normal(0, 0.003, T))
    assert clauses(x, o) == []
    # R3 at 5% disputes the same ID in every period: the case F2 exists for.
    assert Check("v", "v", 0.05).disagrees(x, o).all()


def test_a_slow_drift_is_one_entity():
    o = smooth_official()
    assert clauses(o * np.exp(np.linspace(0.0, 0.10, T)), o) == []


def test_an_entity_switch_is_a_ratio_break():
    o = smooth_official()
    other = 1.6e6 * np.exp(0.035 * np.arange(T))
    x = o.copy()
    x[15:] = other[15:]
    assert RATIO_BREAK in clauses(x, o)


def test_rows_of_another_entity_scattered_in_time_are_not_one_entity():
    o = smooth_official()
    other = 1.6e6 * np.exp(0.035 * np.arange(T))
    x = o.copy()
    for t in (4, 9, 13, 20, 26):
        x[t] = other[t]
    fired = clauses(x, o)
    assert RATIO_BREAK in fired or RATIO_ERRATIC in fired


def test_one_revised_value_is_a_blip_and_two_are_not():
    o = smooth_official()
    x = o * 1.02
    x[10] *= 1.2
    assert clauses(x, o) == []
    x[20] *= 1.2
    assert clauses(x, o) == [RATIO_ERRATIC]


def test_a_two_period_swap_is_not_absorbed_as_a_blip():
    o = smooth_official()
    x = o * 1.02
    x[10:12] *= 1.3
    assert clauses(x, o) != []


def test_one_small_rebase_is_allowed_and_a_large_one_breaks():
    o = smooth_official()
    x = o.copy()
    x[12:] *= 1.08
    assert clauses(x, o) == []
    x = o.copy()
    x[12:] *= 1.5
    assert clauses(x, o) == [RATIO_BREAK]


def test_a_level_beyond_a_factor_of_two_is_not_one_entity():
    o = smooth_official()
    assert clauses(o * 3.0, o) == [LEVEL]
    assert clauses(o * 1.9, o) == []


def test_unrelated_noisy_series_are_erratic_and_do_not_move_together():
    rng = np.random.default_rng(5)
    o = 1e6 * np.exp(np.cumsum(rng.normal(0.01, 0.05, T)))
    x = 1e6 * np.exp(np.cumsum(rng.normal(0.01, 0.05, T)))
    fired = clauses(x, o)
    assert RATIO_ERRATIC in fired


def test_growth_mismatch_needs_an_official_series_that_moves():
    t = np.arange(T)
    cycle = 0.03 * np.sin(t)  # official growth varies: co-movement is testable
    o = 1e5 * np.exp(np.cumsum(0.01 + cycle))
    x = 1e5 * np.exp(np.cumsum(0.01 - cycle))  # same trend, opposite cycle
    loose = Shape(tau=1.0, kappa=100.0, jump_min=10.0)  # isolate the co-movement clause
    assert clauses(x, o, loose) == [GROWTH_MISMATCH]
    stats = shape_test(x, o, loose)[1]
    assert stats["growth_correlation"] < 0


def test_shape_rule_in_a_lookup_and_its_fallbacks():
    periods = np.arange(2000, 2000 + T)
    o = smooth_official()
    off = official(o, periods=periods)
    rule = ShapeRule((Check("emp", "emp", 0.05),), name="shape-1", shape=SHAPE)
    r = rows(o * 1.06, periods=periods)
    assert r3_lookup(r, "year", off, R3, periods).not_one_entity  # R3 disputes a 6% offset
    res = lookup(r, "year", off, rule, periods)
    assert not res.not_one_entity
    assert res.stats["emp"]["median_log_ratio"] == pytest.approx(math.log(1.06))
    # Too few periods: R3's tolerance, and the reason says so.
    short = lookup(r.iloc[:4], "year", off, rule, periods[:4])
    assert short.clause == VALUE
    assert "shape rule not applied" in short.reasons[0].detail
    # R2 is unchanged under the shape rule.
    gap = lookup(r.drop(index=5), "year", off, rule, periods)
    assert gap.clause == MISSING_PERIOD
    dup = pd.concat([r, r.iloc[[3]]])
    assert lookup(dup, "year", off, rule, periods).clause == DUPLICATE_PERIOD


def test_absolute_checks_keep_the_tolerance_under_the_shape_rule():
    periods = np.arange(2000, 2000 + T)
    off = pd.DataFrame({"u": np.full(T, 5.0)}, index=pd.Index(periods))
    rule = ShapeRule((Check("u", "u", 1.0, "absolute"),), shape=SHAPE)
    r = pd.DataFrame({"year": periods, "u": np.full(T, 5.5)})
    assert not lookup(r, "year", off, rule, periods).not_one_entity
    r.loc[3, "u"] = 9.0
    res = lookup(r, "year", off, rule, periods)
    assert res.clause == VALUE
    assert "an absolute check" in res.reasons[0].detail


def test_shape_parameters_are_checked():
    with pytest.raises(ValueError):
        Shape(tau=0)
    with pytest.raises(ValueError):
        Shape(min_periods=2)
