"""The label-free rank-lock statistic on synthetic panels.

Each manufactured case below must give exactly 1.0, because the statistic's
claim is that a row numbering keeps every ID's rank *by construction*: on a
balanced panel, an unbalanced one, with ties, with missing values, after a
relabelling and on a subset of IDs. Each genuine case must not.
"""

import numpy as np
import pandas as pd
import pytest

from paneldx import validate_key
from paneldx.fingerprints import LABEL_ORDER, RANK_LOCK
from paneldx.rank_lock import (
    ASCENDING,
    DESCENDING,
    RANK_LOCK_MINIMUM_ENTITIES,
    rank_lock,
    rank_lock_fingerprint,
    rank_locks,
)
from paneldx.verify import DAMAGE_REASONS


def genuine(n=60, t=6, seed=0, unbalanced=False):
    """Correctly keyed: a slowly drifting counter, a noisy measure, an invariant."""
    rng = np.random.default_rng(seed)
    level = rng.lognormal(8, 1.0, n)
    frames = []
    for period in range(t):
        level = level * rng.lognormal(0, 0.25, n)
        frame = pd.DataFrame(
            {
                "uid": np.arange(n),
                "period": period,
                "size": level,
                "noise": rng.normal(0, 1, n),
                "founded": 1900 + np.arange(n),
            }
        )
        if unbalanced:
            frame = frame[rng.random(n) < 0.8]
        frames.append(frame)
    return pd.concat(frames, ignore_index=True)


def numbered(df, column="size", ascending=False, na_position="last"):
    """The defect: sort each period, number the rows, throw the entity away."""
    out = df.sort_values(
        ["period", column], ascending=[True, ascending], na_position=na_position
    ).reset_index(drop=True)
    out["row_id"] = out.groupby("period").cumcount()
    return out.drop(columns=["uid"])


def relabelled(df, key="row_id", seed=0):
    rng = np.random.default_rng(seed)
    ids = pd.unique(df[key])
    mapping = dict(
        zip(ids, [f"ID-{v:07x}" for v in rng.choice(2**28, len(ids), False)], strict=True)
    )
    return df.assign(**{key: df[key].map(mapping)})


def lock(df, key, column):
    return rank_lock(df, (key,), df["period"], column)


def test_a_row_numbering_locks_every_id():
    found = lock(numbered(genuine()), "row_id", "size")

    assert found.share == 1.0
    assert found.direction == DESCENDING
    assert found.n_entities == 60
    assert found.n_periods == 6


def test_an_ascending_numbering_locks_every_id_the_other_way():
    """Unbalanced, so only one direction can lock: on a balanced panel both do."""
    found = lock(numbered(genuine(unbalanced=True), ascending=True), "row_id", "size")

    assert found.share == 1.0
    assert found.direction == ASCENDING


def test_an_unbalanced_numbering_still_locks_every_id():
    """Period sizes differ, so ranks from the bottom move; ranks from the top do not."""
    df = numbered(genuine(unbalanced=True))
    assert df.groupby("period").size().nunique() > 1

    found = lock(df, "row_id", "size")

    assert found.share == 1.0
    assert found.direction == DESCENDING


def test_ties_in_the_sort_column_do_not_break_the_lock():
    """Tied rows are numbered in arbitrary order, so they are left out, not averaged."""
    df = genuine()
    df["size"] = df["size"].round(-3)
    assert df.duplicated(["period", "size"]).any()

    assert lock(numbered(df), "row_id", "size").share == 1.0


def test_missing_values_sorted_last_do_not_break_the_lock():
    df = genuine()
    df.loc[np.random.default_rng(1).random(len(df)) < 0.1, "size"] = np.nan

    assert lock(numbered(df), "row_id", "size").share == 1.0


def test_missing_values_sorted_first_lock_the_other_way_on_a_balanced_panel():
    """Blanks above shift the rank from the top; the rank from the bottom is n - i."""
    df = genuine()
    df.loc[np.random.default_rng(1).random(len(df)) < 0.1, "size"] = np.nan
    found = lock(numbered(df, na_position="first"), "row_id", "size")

    assert found.share == 1.0
    assert found.direction == ASCENDING


def test_missing_values_sorted_first_break_the_lock_on_an_unbalanced_panel():
    """Documented limitation: neither direction is then constant."""
    df = genuine(unbalanced=True)
    df.loc[np.random.default_rng(1).random(len(df)) < 0.1, "size"] = np.nan

    assert lock(numbered(df, na_position="first"), "row_id", "size").share < 1.0


def test_relabelling_does_not_change_the_statistic():
    df = numbered(genuine())
    before = lock(df, "row_id", "size")
    after = lock(relabelled(df), "row_id", "size")

    assert after == before


def test_a_subset_of_ids_keeps_the_lock():
    """validate_key samples entities on large panels; the identity must survive that."""
    df = numbered(genuine(n=200))
    kept = np.random.default_rng(3).choice(200, 70, replace=False)

    assert lock(df[df["row_id"].isin(kept)], "row_id", "size").share == 1.0


def test_a_correct_key_does_not_lock_a_drifting_measure():
    df = genuine()

    assert lock(df, "uid", "size").share < 0.5
    assert lock(df, "uid", "noise").share < 0.1


def test_a_column_tied_within_every_period_judges_no_one():
    df = genuine()
    df["macro"] = df["period"] * 1.5

    assert lock(df, "uid", "macro") is None


def test_ids_with_too_few_untied_periods_are_not_judged():
    df = numbered(genuine(t=2))

    assert lock(df, "row_id", "size") is None


def test_rank_locks_skips_identifier_like_columns():
    """`founded` keeps every rank under the correct key; it is a fixed function of it."""
    df = genuine()
    columns = [lock.column for lock in rank_locks(df, ("uid",), df["period"], ["size", "founded"])]

    assert columns == ["size"]


def test_the_fingerprint_fires_on_a_relabelled_numbering():
    df = relabelled(numbered(genuine()))
    found = rank_lock_fingerprint(df, ("row_id",), df["period"], ["size", "noise", "founded"])

    assert found is not None
    assert found.column == "size"


def test_the_fingerprint_is_silent_on_a_correct_key():
    df = genuine()

    assert rank_lock_fingerprint(df, ("uid",), df["period"], ["size", "noise", "founded"]) is None


@pytest.mark.parametrize("n", [RANK_LOCK_MINIMUM_ENTITIES - 1, RANK_LOCK_MINIMUM_ENTITIES])
def test_the_fingerprint_needs_enough_ids(n):
    df = numbered(genuine(n=n))
    found = rank_lock_fingerprint(df, ("row_id",), df["period"], ["size"])

    assert (found is not None) == (n >= RANK_LOCK_MINIMUM_ENTITIES)


def test_the_fingerprint_ignores_compound_keys():
    df = numbered(genuine())
    df["half"] = 0

    assert rank_lock_fingerprint(df, ("row_id", "half"), df["period"], ["size"]) is None


# --- in validate_key --------------------------------------------------------------


def test_validate_key_flags_a_relabelled_numbering_by_its_ranks():
    """A rank lock alone is suspicion: flagged (a warning naming damage), not failed."""
    report = validate_key(relabelled(numbered(genuine())), "row_id", "period")

    assert report.status == "warn"
    assert report.reason == "positional_key_suspected"
    assert report.reason in DAMAGE_REASONS
    assert report.verification.outcome == "damage_suspected"
    assert report.fingerprint.evidence == RANK_LOCK
    assert report.fingerprint.column == "size"
    assert report.fingerprint.n_entities == 60
    assert "holds the same rank of 'size'" in report.verdict


def test_validate_key_still_names_the_label_order_first():
    report = validate_key(numbered(genuine()), "row_id", "period")

    assert report.reason == "positional_key_suspected"
    assert report.fingerprint.evidence == LABEL_ORDER
    assert "labels reproduce the order of 'size'" in report.verdict


def test_validate_key_does_not_fire_on_a_correct_key():
    report = validate_key(genuine(), "uid", "period")

    assert report.fingerprint is None
    assert report.reason != "positional_key_detected"


def stable_order(n=60, t=6, seed=0):
    """Correctly keyed, random labels, and one column whose entities never cross:
    each entity's size under a common, non-linear trend (a negative control)."""
    rng = np.random.default_rng(seed)
    labels = [f"F{c}" for c in rng.permutation(100_000)[:n]]
    sales, staff = rng.lognormal(3, 1, n), rng.integers(10, 1000, n)
    frames = [
        pd.DataFrame(
            {
                "firm": labels,
                "year": 2000 + period,
                "assets": (100 + 5 * np.arange(n)) * (1.0 + 0.1 * period**2),
                "sales": sales * rng.lognormal(0, 0.1, n),
                "staff": (staff * rng.lognormal(0, 0.05, n)).astype(int),
                "region": np.arange(n) % 5,
            }
        )
        for period in range(t)
    ]
    return pd.concat(frames, ignore_index=True)


@pytest.mark.parametrize("seed", range(5))
def test_a_correct_key_on_a_stable_order_column_is_never_failed(seed):
    """Review finding (0.7.0): this panel failed as positional_key_detected."""
    report = validate_key(stable_order(seed=seed), "firm", "year")

    assert report.fingerprint is not None and report.fingerprint.evidence == RANK_LOCK
    assert report.status == "warn"
    assert report.reason == "positional_key_suspected"
    assert report.rank_lock_before == "pass (supported)"
    assert "not a rejection" in report.verdict


def numbered_by_assets(df, permute=False, seed=0):
    """The same correct key, as integers 1..n given once in order of assets."""
    first = df[df["year"] == df["year"].min()].sort_values("assets")["firm"]
    ids = np.arange(1, len(first) + 1)
    if permute:
        ids = np.random.default_rng(seed).permutation(ids)
    return df.assign(firm=df["firm"].map(dict(zip(first, ids, strict=True))))


def test_a_correct_key_numbered_once_by_a_stable_column_is_not_failed():
    """Paired control from the 0.7.0 publication review, fixed in 0.7.1.

    Nothing is relinked: the panel is `stable_order`, a correct key. Through
    0.7.0, numbered in the order of a column its entities never cross, the
    label-order fingerprint failed it while the same IDs permuted read `warn`.
    Label order is not proof of changed identity: both now warn, each naming
    its own fingerprint.
    """
    ordered = validate_key(numbered_by_assets(stable_order()), "firm", "year")
    permuted = validate_key(numbered_by_assets(stable_order(), permute=True), "firm", "year")

    assert (ordered.status, ordered.reason) == ("warn", "positional_key_suspected")
    assert ordered.fingerprint.evidence == LABEL_ORDER
    assert (permuted.status, permuted.reason) == ("warn", "positional_key_suspected")
    assert permuted.fingerprint.evidence == RANK_LOCK


def test_the_locked_column_is_left_out_of_the_measurement():
    report = validate_key(stable_order(), "firm", "year")

    assert "assets" not in report.supporting_cols
