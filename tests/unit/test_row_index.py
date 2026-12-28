"""Row identifiers are set aside before a key is measured.

A row index (R's `rownames`) or a record number follows the file's sort order,
which agrees with whatever key the file was sorted by, right or wrong. On the
raw Snmesp file it was counted as support and turned `warn / persistence_only`
into `pass / supported`. The rule reads the whole column, never the key or the
row order (validation/results/experiments/row_index/plan.md).
"""

import json

import numpy as np
import pandas as pd
import pytest

from paneldx import audit, discover_keys, validate_key
from paneldx.keys import ROW_INDEX_FILL, row_index_columns
from paneldx.report import to_html, to_json
from tests.regression.test_raw_file_false_positive import panel_with_identifier_columns
from tests.unit.test_entity_continuity import panel as persistence_panel


def frame_with(values) -> pd.DataFrame:
    values = pd.Series(values)
    rng = np.random.default_rng(0)
    return pd.DataFrame({"candidate": values, "other": rng.normal(size=len(values))})


def flagged(values) -> bool:
    return row_index_columns(frame_with(values)) == ["candidate"]


# --- the rule ------------------------------------------------------------------


def test_a_plain_row_index_is_a_row_identifier():
    assert flagged(np.arange(1, 501))


def test_row_order_does_not_matter():
    assert flagged(np.random.default_rng(1).permutation(np.arange(1, 501)))


def test_integral_floats_and_nullable_integers_count():
    assert flagged(np.arange(1, 501).astype(float))
    assert flagged(pd.array(np.arange(1, 501), dtype="Int64"))


@pytest.mark.parametrize(
    "transform", [lambda v: v * 10, lambda v: v * (1e7 / 7), lambda v: v - 3.5]
)
def test_any_step_and_unit_count(transform):
    """A row index in another unit is still one; the verdict must not depend on units."""
    assert flagged(transform(np.arange(1, 501).astype(float)))


def test_gaps_from_deleted_rows_are_tolerated_to_half():
    index = np.arange(1, 1001)
    rng = np.random.default_rng(2)
    kept = np.sort(rng.choice(index, size=700, replace=False))
    assert flagged(kept)

    sparse = np.sort(rng.choice(index, size=int(1000 * ROW_INDEX_FILL) - 100, replace=False))
    assert not flagged(sparse)


def test_missing_values_on_fewer_than_half_the_rows_are_ignored():
    values = np.arange(1, 501).astype(float)
    values[::3] = np.nan
    assert flagged(values)

    mostly_missing = np.arange(1, 501).astype(float)
    mostly_missing[np.arange(500) % 4 != 0] = np.nan
    assert not flagged(mostly_missing)


@pytest.mark.parametrize(
    "values",
    [
        np.r_[np.arange(1, 500), 7],  # one repeat
        np.random.default_rng(3).normal(100, 10, 500),  # a continuous measurement
        np.round(np.random.default_rng(4).normal(100, 10, 500), 1),  # one at a resolution
        np.arange(500) % 40,  # repeats, like an age across people
        np.array([True, False] * 250),
        np.array([1, 2]),
    ],
    ids=["repeat", "continuous", "rounded", "age_like", "boolean", "too_short"],
)
def test_other_columns_are_not_row_identifiers(values):
    assert not flagged(values)


def test_skipped_columns_are_never_returned():
    frame = pd.DataFrame({"a": np.arange(100), "b": np.arange(100) * 2.0})
    assert row_index_columns(frame) == ["a", "b"]
    assert row_index_columns(frame, skip=["a"]) == ["b"]


def test_a_record_number_assigned_over_time_is_a_row_identifier():
    """Numbered in arrival order across all entities: file position, not identity."""
    df = panel_with_identifier_columns(n=60, t=5).drop(columns="rownames")
    df = df.sort_values(["period", "spend"]).reset_index(drop=True)
    df["visit_no"] = np.arange(1000, 1000 + len(df))

    assert row_index_columns(df, skip=["uid", "period"]) == ["visit_no"]


def test_the_identifier_panel_sets_aside_only_its_row_index():
    """Not the account number (constant per entity) or the age (rises by one)."""
    df = panel_with_identifier_columns(n=60, t=5)
    assert row_index_columns(df, skip=["uid", "period"]) == ["rownames"]


# --- what validate_key does with it -------------------------------------------------


def verdict(report):
    return (
        report.status,
        report.reason,
        report.supporting_cols,
        report.n_usable_cols,
        report.evidence_frac,
    )


def with_row_index(df: pd.DataFrame, key: str, time: str) -> pd.DataFrame:
    """The file as R writes it: sorted by key and period, rows numbered."""
    out = df.sort_values([key, time]).reset_index(drop=True)
    out.insert(0, "rownames", np.arange(1, len(out) + 1))
    return out


def test_a_raw_file_is_measured_as_if_the_row_index_were_absent():
    df = with_row_index(persistence_panel(n=150, t=6, seed=2), "uid", "period")

    raw = validate_key(df, "uid", "period")
    without = validate_key(df.drop(columns="rownames"), "uid", "period")

    assert raw.row_index_columns == ["rownames"]
    assert "rownames" not in raw.supporting_cols
    assert verdict(raw) == verdict(without)


def test_a_shuffled_row_index_is_still_set_aside():
    df = with_row_index(persistence_panel(n=150, t=6, seed=2), "uid", "period")
    shuffled = df.sample(frac=1, random_state=5).reset_index(drop=True)

    report = validate_key(shuffled, "uid", "period")

    assert report.row_index_columns == ["rownames"]
    assert verdict(report) == verdict(validate_key(df.drop(columns="rownames"), "uid", "period"))


def test_an_age_rising_by_one_still_counts_as_evidence():
    """The reason identifier_like is not reused: an age is a measurement of the person."""
    df = panel_with_identifier_columns(n=200, t=6, seed=0)

    report = validate_key(df, "uid", "period")

    assert report.row_index_columns == ["rownames"]
    assert "age" in report.supporting_cols
    assert "age" in report.monotone_cols


def test_a_declared_column_is_never_set_aside():
    df = with_row_index(persistence_panel(n=150, t=6, seed=2), "uid", "period")

    report = validate_key(df, "uid", "period", monotone_cols=["rownames"])

    assert report.row_index_columns == []
    assert "rownames" in report.declared_monotone_cols


def test_a_skipped_check_still_names_what_was_set_aside():
    df = with_row_index(persistence_panel(n=10, t=3, seed=2), "uid", "period")

    report = validate_key(df, "uid", "period")

    assert not report.was_measured
    assert report.row_index_columns == ["rownames"]


def test_discovered_keys_carry_the_field():
    df = with_row_index(
        panel_with_identifier_columns(n=60, t=5).drop(columns="rownames"), "uid", "period"
    )

    reports = discover_keys(df, "period", max_columns=1)

    assert reports
    assert all(report.row_index_columns == ["rownames"] for report in reports)
    assert all("rownames" not in report.key for report in reports)


def test_the_reports_name_what_was_set_aside():
    df = with_row_index(persistence_panel(n=150, t=6, seed=2), "uid", "period")

    result = audit(df, "period", key="uid")

    assert json.loads(to_json(result))["keys"][0]["row_index_columns"] == ["rownames"]
    assert "set aside as row identifiers" in to_html(result)
    key_finding = next(f for f in result.findings if f.code.startswith("key_"))
    assert "rownames" in key_finding.detail
    assert "rownames" in str(result.key_reports[0])


def test_nothing_is_named_when_nothing_was_set_aside():
    df = persistence_panel(n=150, t=6, seed=2)

    result = audit(df, "period", key="uid")

    assert json.loads(to_json(result))["keys"][0]["row_index_columns"] == []
    assert "set aside as row identifiers" not in to_html(result)
