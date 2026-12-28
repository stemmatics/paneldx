"""paneldx.lookup: the R1/R2/R3 rule with per-clause reasons."""

import dataclasses
import inspect

import numpy as np
import pandas as pd
import pytest

from paneldx import lookup as lookup_module
from paneldx.lookup import (
    CLAUSES,
    DUPLICATE_PERIOD,
    MISSING_PERIOD,
    UNRESOLVED,
    VALUE,
    WINDOW_FROM_FIRST,
    Check,
    Lookup,
    LookupRule,
    answer_all,
    lookup,
)

PERIODS = np.array([2000, 2001, 2002, 2003])
R3 = LookupRule((Check("emp", "emp", 0.05),))


def official(values, periods=PERIODS, column="emp"):
    return pd.DataFrame({column: values}, index=pd.Index(periods, name="period"))


def rows(values, periods=PERIODS):
    return pd.DataFrame({"year": periods, "emp": values})


# --------------------------------------------------------------------------
# R1 / R2 / R3
# --------------------------------------------------------------------------


def test_agreeing_rows_are_one_entity_with_no_reasons():
    res = lookup(rows([100.0, 104.9, 95.1, 100]), "year", official([100.0] * 4), R3, PERIODS)
    assert res == Lookup(False, "", 4)
    assert res.reasons == ()


def test_unresolved_when_there_is_no_record_or_no_shared_period():
    assert lookup(rows([1.0] * 4), "year", None, R3, PERIODS).clause == UNRESOLVED
    far = official([1.0] * 4, periods=np.array([1990, 1991, 1992, 1993]))
    res = lookup(rows([1.0] * 4), "year", far, R3, PERIODS)
    assert (res.not_one_entity, res.clause, res.compared_periods) == (True, UNRESOLVED, 0)
    assert "share no period" in res.reasons[0].detail


def test_every_clause_that_fires_is_listed_with_its_periods():
    r = pd.DataFrame({"year": [2000, 2001, 2001], "emp": [100.0, 150.0, 100.0]})
    res = lookup(r, "year", official([100.0] * 4), R3, PERIODS)
    # The answer names the first clause, as the harness rule did ...
    assert (res.clause, res.compared_periods) == (MISSING_PERIOD, 2)
    # ... and the reasons name every clause and where it fired.
    by_clause = {x.clause: x for x in res.reasons}
    assert by_clause[MISSING_PERIOD].periods == (2002, 2003)
    assert by_clause[DUPLICATE_PERIOD].periods == (2001,)
    assert by_clause[VALUE].periods == (2001,)
    assert by_clause[VALUE].check == "emp"


def test_value_reason_names_the_check_that_fired():
    rule = LookupRule((Check("emp", "emp", 0.05), Check("u", "u", 1.0, "absolute")))
    off = pd.DataFrame({"emp": [100.0] * 4, "u": [5.0] * 4}, index=pd.Index(PERIODS))
    r = pd.DataFrame({"year": PERIODS, "emp": [100.0] * 4, "u": [5.0, 5.0, 7.5, 5.0]})
    res = lookup(r, "year", off, rule, PERIODS)
    assert res.clause == VALUE
    assert [(x.check, x.periods) for x in res.reasons] == [("u", (2002,))]


def test_from_first_window_does_not_ask_for_periods_before_the_ids_first():
    late = rows([100.0, 100.0], periods=np.array([2002, 2003]))
    assert lookup(late, "year", official([100.0] * 4), R3, PERIODS).clause == MISSING_PERIOD
    rule = LookupRule(R3.checks, window=WINDOW_FROM_FIRST)
    assert not lookup(late, "year", official([100.0] * 4), rule, PERIODS).not_one_entity
    assert lookup(late.iloc[:0], "year", official([1.0] * 4), rule, PERIODS).clause == UNRESOLVED


def test_answer_all_uses_the_crosswalk_only():
    df = pd.DataFrame({"id": ["a"] * 4 + ["b"] * 4, "year": list(PERIODS) * 2, "emp": 100.0})
    off = pd.concat({"A": official([100.0] * 4)}, names=["entity"])
    out = answer_all(df, "id", "year", {"a": "A"}, off, R3)
    assert not out["a"].not_one_entity
    assert out["b"].clause == UNRESOLVED


def test_rules_are_validated_and_hashed_stably():
    with pytest.raises(ValueError):
        LookupRule(())
    with pytest.raises(ValueError):
        LookupRule(R3.checks, window="everywhere")
    with pytest.raises(ValueError):
        LookupRule((Check("a", "a", 0.1, "squared"),))
    same = LookupRule((Check("emp", "emp", 0.05),))
    assert same.rule_hash() == R3.rule_hash()
    assert LookupRule((Check("emp", "emp", 0.06),)).rule_hash() != R3.rule_hash()
    assert set(R3.describe()) == {"name", "window", "checks"}


def test_the_harness_rules_are_the_package_rule():
    from validation.harness import heldout2_sources, real_source_anchor

    assert real_source_anchor.Check is Check
    assert real_source_anchor.Lookup is Lookup
    off = official([100.0] * 4)
    r = rows([100.0, 110.0, 100.0, 100.0])
    ours = lookup(r, "year", off, R3, PERIODS)
    assert real_source_anchor.lookup(r, "year", off, R3.checks, PERIODS) == ours
    assert heldout2_sources.lookup_from_first(r, "year", off, R3.checks, PERIODS) == ours


def test_the_shape_rule_is_not_part_of_the_package():
    """E1 failed the shape rule (F2) and it was removed before release; its code is
    validation.harness.e1_shape, which no paneldx module imports."""
    for name in ("Shape", "shape_test", "LOG_2", "LOG_1_15", "SHAPE_CLAUSES"):
        assert not hasattr(lookup_module, name), name
    assert "shape" not in inspect.signature(LookupRule).parameters
    assert "shape" not in {f.name for f in dataclasses.fields(LookupRule)}
    assert "stats" not in {f.name for f in dataclasses.fields(Lookup)}
    assert CLAUSES == (UNRESOLVED, MISSING_PERIOD, DUPLICATE_PERIOD, VALUE)
    with pytest.raises(TypeError):
        LookupRule(R3.checks, shape=object())  # type: ignore[call-arg]
