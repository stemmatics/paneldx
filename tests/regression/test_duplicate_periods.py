"""Repeated observations of one entity-period are not steps in time."""

import pandas as pd
import pytest

from paneldx import detect_counters, persistence_baseline, validate_key
from tests.factories import make_panel


def test_duplicate_entity_periods_invalidate_the_key():
    df = make_panel()
    dup = pd.concat([df, df.iloc[:20]], ignore_index=True)
    rep = validate_key(dup, "uid", "period")
    assert rep.status == "fail"
    # The reason code is the contract; the wording is free to change.
    assert rep.reason == "duplicate_entity_period"
    assert rep.blocked_by == "duplicate_entity_period"


def test_duplicate_rows_do_not_create_counter_steps():
    df = make_panel()
    dup = pd.concat([df, df.iloc[:40]], ignore_index=True)
    base = detect_counters(df, "uid", "period")
    rep = detect_counters(dup, "uid", "period")
    assert rep.counters == base.counters
    assert rep.autocorrelation == pytest.approx(base.autocorrelation)


def test_duplicate_periods_make_the_baseline_inconclusive():
    df = make_panel()
    dup = pd.concat([df, df.iloc[:40]], ignore_index=True)
    rep = persistence_baseline(dup, "uid", "period", "total_visits")
    assert rep.status == "inconclusive"
    assert rep.n_duplicate_cells == 40
    assert rep.n_pairs == 0


# Merge-shaped duplicates. Protocol 3.30.0.


def test_a_merge_under_the_rate_tolerance_still_fails_by_its_shape():
    """A merge doubles whole histories, so its duplicates concentrate.

    The 1% tolerance exists for scattered true duplicates, and a merge on a
    large panel slipped under it at 0.994%. Concentration is the shape a
    tolerance on the overall rate cannot see.
    """
    import numpy as np
    import pandas as pd

    from paneldx import validate_key

    rng = np.random.default_rng(0)
    n, t = 1000, 6
    frame = pd.DataFrame(
        {
            "uid": np.repeat(np.arange(n), t),
            "period": np.tile(np.arange(t), n),
            "x": rng.normal(size=n * t),
            "y": rng.normal(size=n * t),
        }
    )
    # Merge two entities into one: 6 duplicate cells in 6,000 = 0.1%, far
    # under the tolerance, but one entity duplicated in every period.
    merged = frame.copy()
    merged.loc[merged["uid"] == 1, "uid"] = 0
    merged.loc[merged["uid"] == 3, "uid"] = 2

    report = validate_key(merged, "uid", "period")

    assert report.duplicate_rate < 0.01, "the rate alone would have passed this"
    assert report.status == "fail"
    assert report.reason == "duplicate_entity_period"
    assert report.merged_entities == 2


def test_scattered_true_duplicates_are_still_tolerated():
    """The other half of the rule: a slip is not a merge."""
    import numpy as np
    import pandas as pd

    from paneldx import validate_key

    rng = np.random.default_rng(1)
    n, t = 400, 8
    frame = pd.DataFrame(
        {
            "uid": np.repeat(np.arange(n), t),
            "period": np.tile(np.arange(t), n),
            "x": rng.normal(size=n * t),
            "y": rng.normal(size=n * t),
        }
    )
    # A handful of single duplicated cells, each in a different entity.
    slips = frame.iloc[[5, 900, 1700, 2500]]
    scattered = pd.concat([frame, slips], ignore_index=True)

    report = validate_key(scattered, "uid", "period")

    assert report.status != "fail"
    assert report.merged_entities == 0
