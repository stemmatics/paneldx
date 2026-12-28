"""Recognising a key manufactured by sorting each period and numbering rows."""

import numpy as np
import pandas as pd

from paneldx import validate_key
from paneldx.fingerprints import orderable, rekey_fingerprint, within_period_rank_correlations
from paneldx.keys import _usable_columns


def drifting_panel(n=400, t=5, seed=0):
    """Entities whose measurements drift slowly, so ranks are nearly stable.

    This is the case persistence alone cannot judge: sorting on a slowly
    drifting column produces a positional key that inherits real persistence.
    """
    rng = np.random.default_rng(seed)
    level = rng.normal(100, 20, n)
    spend = rng.integers(1_000, 200_000, n).astype(float)
    frames = []
    for period in range(t):
        level = level + rng.normal(0, 1, n)
        spend = spend + rng.integers(50, 4_000, n)
        frames.append(
            pd.DataFrame(
                {
                    "uid": np.arange(n),
                    "period": period,
                    "level": level,
                    "total_spend": spend,
                    "noise": rng.normal(0, 1, n),
                }
            )
        )
    return pd.concat(frames, ignore_index=True)


def renumbered(df, sort_column="total_spend"):
    out = df.sort_values(["period", sort_column], ascending=[True, False]).reset_index(drop=True)
    out["row_id"] = out.groupby("period").cumcount()
    return out.drop(columns=["uid"])


def fingerprint_of(df, key, time="period"):
    return rekey_fingerprint(df, (key,), df[time], _usable_columns(df, (key,), time))


def test_a_row_numbering_is_recognised_and_the_sort_column_named():
    mark = fingerprint_of(renumbered(drifting_panel()), "row_id")

    assert mark is not None
    assert mark.column == "total_spend"
    assert mark.rank_correlation > 0.98


def test_a_genuine_key_on_the_same_panel_is_not_flagged():
    assert fingerprint_of(drifting_panel(), "uid") is None


def test_an_unbalanced_row_numbering_is_still_recognised():
    """The earlier version required the key's values to repeat every period,
    which an unbalanced panel never does. It missed `emplUK` for that reason."""
    df = renumbered(drifting_panel())
    trimmed = df.drop(df[(df["period"] == 2) & (df["row_id"] > 100)].index).reset_index(drop=True)

    assert fingerprint_of(trimmed, "row_id") is not None


def test_a_panel_with_several_very_stable_columns_is_still_recognised():
    """The earlier version required exactly one column persisting above a
    threshold. Real panels hold several: `produc` has eight."""
    df = drifting_panel()
    df["copy_of_spend"] = df["total_spend"] * 2
    df["also_stable"] = df["total_spend"] + 1_000

    assert fingerprint_of(renumbered(df), "row_id") is not None


def test_a_key_assigned_by_initial_size_is_not_flagged():
    """The false positive this check has to avoid.

    Identifiers are often handed out in order of size at a panel's start, so
    the key really does correlate with size. It is still a genuine key, and
    what separates it is drift: the agreement decays, where a row numbering is
    exact in every period. The weakest period decides for this reason.
    """
    rng = np.random.default_rng(1)
    n, t = 300, 6
    size = rng.lognormal(3, 1.0, n)
    ranked = np.argsort(np.argsort(-size))
    frames = []
    for period in range(t):
        size = size * rng.lognormal(0, 0.35, n)
        frames.append(
            pd.DataFrame(
                {"firm_id": ranked, "period": period, "size": size, "other": rng.normal(size=n)}
            )
        )
    df = pd.concat(frames, ignore_index=True)

    correlations = within_period_rank_correlations(df["firm_id"], df["size"], df["period"])
    assert max(correlations) > 0.7, "the key really does track size early on"
    assert fingerprint_of(df, "firm_id") is None


def test_a_correct_key_passes_where_the_renumbered_one_fails():
    """The pair that matters: the same rows, keyed two ways."""
    df = drifting_panel()

    assert validate_key(df, "uid", "period").status in ("pass", "warn")

    rekeyed = validate_key(renumbered(df), "row_id", "period")
    # A warning naming the numbering, not a rejection, from 0.7.1: a correct
    # key numbered once in the same order looks identical (test_rank_lock).
    assert rekeyed.status == "warn"
    assert rekeyed.reason == "positional_key_suspected"
    assert rekeyed.fingerprint.column == "total_spend"


def test_a_compound_key_is_not_tested():
    """A row numbering is one column of consecutive integers. Testing compound
    keys would invite a false positive on a genuine key that happens to track
    a measurement."""
    df = renumbered(drifting_panel())
    df["half"] = df["row_id"] % 2
    columns = _usable_columns(df, ("row_id", "half"), "period")

    assert rekey_fingerprint(df, ("row_id", "half"), df["period"], columns) is None


def test_a_key_of_mixed_types_cannot_be_ordered():
    """pandas refuses to rank it, and an order invented for it would be
    arbitrary. The benchmark builds such keys."""
    assert orderable(pd.Series([1, "b", 3], dtype=object)) is None
    assert orderable(pd.Series(["0001", "0002"])) is not None
    assert orderable(pd.Series([1, 2, 3])) is not None


def test_a_declared_invariant_names_the_rule_the_caller_stated():
    """Both are `fail`. The caller who declared a rule is told about that rule
    rather than about a mechanism they did not ask about."""
    report = validate_key(
        renumbered(drifting_panel()), "row_id", "period", invariant_cols=["level"]
    )

    assert report.status == "fail"
    assert report.reason == "declared_invariant_broken"
