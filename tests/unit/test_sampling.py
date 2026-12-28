"""Cutting a panel to size, on whichever axis is too big.

The scale claim rests on one property: that the answer from a sample is the
answer from the whole panel. These are the tests of it.
"""

import time

import numpy as np
import pandas as pd
import pytest

from paneldx import KeyValidationPolicy, validate_key
from paneldx.sampling import MINIMUM_WINDOW, choose_periods, periods_affordable, take


def panel(entities, periods, rho=0.9, seed=0, columns=3):
    """A persistent panel of the requested shape."""
    rng = np.random.default_rng(seed)
    series = [rng.normal(0, 1, entities) for _ in range(columns)]
    uid = np.arange(entities)
    frames = []
    for period in range(periods):
        block = {"uid": uid, "period": period}
        for i, values in enumerate(series):
            series[i] = rho * values + np.sqrt(1 - rho**2) * rng.normal(0, 1, entities)
            block[f"x{i}"] = series[i]
        frames.append(pd.DataFrame(block))
    return pd.concat(frames, ignore_index=True)


def renumbered(df, sort_column="x0"):
    out = df.sort_values(["period", sort_column], ascending=[True, False]).reset_index(drop=True)
    out["row_id"] = out.groupby("period").cumcount()
    return out.drop(columns=["uid"])


def with_cap(cells, entities=5_000, minimum_periods=30):
    return KeyValidationPolicy(
        sample_cells=cells, sample_entities=entities, sample_minimum_periods=minimum_periods
    )


# 1. the property the scale claim rests on


@pytest.mark.parametrize("planted", [0.0, 0.3])
def test_sampling_does_not_change_the_answer(planted):
    """The same panel measured whole, at a fifth of the budget, and at a
    twentieth. Verdict, reason and estimate must agree."""
    df = panel(500, 200)
    if planted:
        rng = np.random.default_rng(1)
        chosen = rng.choice(np.arange(500), size=int(500 * planted), replace=False)
        for ordinal, (_, index) in enumerate(
            df[df["uid"].isin(chosen)].groupby("period").groups.items()
        ):
            block = df.loc[index, "uid"].to_numpy(copy=True)
            order = np.argsort(block)
            shift = 1 + ordinal % (len(block) - 1)
            df.loc[index[order], "uid"] = block[order][np.roll(np.arange(len(block)), shift)]

    whole = validate_key(df, "uid", "period", policy=with_cap(10_000_000))
    fifth = validate_key(df, "uid", "period", policy=with_cap(50_000))
    twentieth = validate_key(df, "uid", "period", policy=with_cap(10_000))

    assert not whole.sample.sampled
    assert fifth.sample.periods_sampled and twentieth.sample.periods_sampled
    assert whole.status == fifth.status == twentieth.status
    assert whole.reason == fifth.reason == twentieth.reason
    for cut in (fifth, twentieth):
        assert abs(cut.contamination.fraction - whole.contamination.fraction) <= 0.05, (
            whole.contamination.fraction,
            cut.contamination.fraction,
        )


# 2. all four corners


CORNERS = [
    # label, entities, periods, which axis the cut should touch
    ("few by few", 50, 20, "neither"),
    # 20,000 x 10 is exactly the 200,000-cell cap and nothing fires; the
    # corner has to be over the line to test the cut.
    ("many by few", 20_000, 20, "entities"),
    ("few by many", 100, 20_000, "periods"),
    ("many by many", 8_000, 300, "both"),
]
BUDGET_SECONDS = 90


@pytest.mark.parametrize(
    ("label", "entities", "periods", "cut"), CORNERS, ids=[c[0] for c in CORNERS]
)
def test_every_shape_finishes_and_is_judged_correctly(label, entities, periods, cut):
    """The two big corners are the ones an entity-only cap could not handle.

    Sizes are reduced from a real panel's - the deep corner stands for 370
    meters read every quarter hour for four years - but the shapes and which
    axis has to be cut are the same, and a test that allocated 40 million rows
    would not run at all.
    """
    df = panel(entities, periods, columns=2)

    # The budget is per check. Through 0.7.0 a renumbered key stopped at the
    # label-order fingerprint; from 0.7.1 it is measured like any other key,
    # so the pair costs about twice one check (0.7.1 follow-up review).
    started = time.perf_counter()
    correct = validate_key(df, "uid", "period")
    middle = time.perf_counter()
    rekeyed = validate_key(renumbered(df), "row_id", "period")
    ended = time.perf_counter()

    for which, seconds in (("correct", middle - started), ("renumbered", ended - middle)):
        assert seconds < BUDGET_SECONDS, f"{label}, {which} key: {seconds:.1f}s"
    assert correct.status != "fail", f"{label}: a correct key was rejected"
    assert rekeyed.reason == "positional_key_suspected", f"{label}: rekey missed"

    sample = correct.sample
    assert sample.entities_sampled == (cut in ("entities", "both"))
    assert sample.periods_sampled == (cut in ("periods", "both"))


# 3. blocks, not scattered periods


def test_kept_periods_are_runs_of_consecutive_periods():
    """Scattered periods would manufacture gaps, and a gap is exactly what
    persistence cannot see through."""
    ordered = np.arange(20_000)

    kept, windows = choose_periods(ordered, 540)

    assert len(kept) <= 540
    assert list(kept) == sorted(kept)
    for first, last in windows:
        run = kept[(kept >= first) & (kept <= last)]
        assert list(run) == list(range(int(first), int(last) + 1)), "a window has a hole in it"
        assert len(run) >= MINIMUM_WINDOW


def test_the_windows_span_the_whole_record():
    """A break halfway through must land inside a window, so the windows have
    to cover the record rather than cluster at one end."""
    ordered = np.arange(10_000)

    _, windows = choose_periods(ordered, 400)

    assert len(windows) > 1
    assert windows[0][0] < 500
    assert windows[-1][1] > 9_000


def test_a_panel_inside_the_budget_is_untouched():
    df = panel(40, 30)
    frame, entity, time_values, sample = take(
        df, df["uid"], df["period"], max_cells=200_000, max_entities=5_000, minimum_periods=30
    )

    assert frame is df and not sample.sampled
    assert sample.describe() == ""
    assert (sample.entities_available, sample.periods_available) == (40, 30)


def test_the_period_floor_beats_the_budget():
    """Twenty periods per entity cannot say whether one entity is steady, so
    the floor holds even when the budget says otherwise."""
    assert periods_affordable(entities=5_000, cells=10_000, minimum=30) == 30
    assert periods_affordable(entities=100, cells=10_000, minimum=30) == 100


def test_the_report_says_what_was_measured_and_which_windows():
    from paneldx import audit, to_html

    df = panel(60, 4_000, columns=2)
    result = audit(df, "period", key="uid")
    html = to_html(result)

    sample = result.key_reports[0].sample
    assert sample.periods_sampled and not sample.entities_sampled
    assert "measured on" in html
    assert "consecutive windows" in html
    assert "period windows" in html


# 4. windows must not be stitched together at their edges


def sampled_frame(df, cells):
    from paneldx import sampling
    from paneldx.keys import entity_key
    from paneldx.periods import period_positions

    positions = period_positions(df["period"])
    return sampling.take(
        df,
        entity_key(df, ["uid"]),
        positions,
        max_cells=cells,
        max_entities=5_000,
        minimum_periods=30,
    )


def test_no_counted_step_spans_a_window_boundary():
    """The last row of one window and the first of the next are not a step.

    They were: the rule asked only for the same entity in a different period,
    so a jump across the space between two windows counted as one move. On a
    panel cut to sixty periods in windows of three, a third of the counted
    steps were that.
    """
    from paneldx.evidence import _adjacent, _order

    df = panel(5, 300, columns=1)
    frame, entity, positions, sample = sampled_frame(df, cells=5 * 60)
    assert sample.periods_sampled and len(sample.windows) > 1

    order = _order(entity, positions)
    entity_sorted = entity.to_numpy()[order]
    period_sorted = positions.to_numpy()[order]
    adjacent = _adjacent(entity_sorted, period_sorted)

    steps = np.flatnonzero(adjacent)
    jumps = period_sorted[steps + 1] - period_sorted[steps]
    assert set(np.unique(jumps)) == {1}, "a counted step crossed a gap"

    # And the windows really are separated, so the test is not vacuous.
    boundaries = np.flatnonzero(np.diff(np.unique(period_sorted)) > 1)
    assert len(boundaries) == len(sample.windows) - 1


def test_persistence_from_a_sample_matches_the_whole_panel():
    """The number the evidence fraction is built on, at a tight budget.

    Fifty entities rather than five: with five the estimate's own spread is
    0.027, which is wider than the agreement being asserted.
    """
    from paneldx.evidence import column_evidence
    from paneldx.keys import _usable_columns, entity_key
    from paneldx.periods import period_positions

    df = panel(50, 300, rho=0.9, columns=1)
    columns = _usable_columns(df, ("uid",), "period")
    positions = period_positions(df["period"])

    whole = column_evidence(df, entity_key(df, ["uid"]), positions, columns, n_shuffles=5)[
        0
    ].observed
    frame, entity, kept, sample = sampled_frame(df, cells=50 * 60)
    sampled = column_evidence(frame, entity, kept, columns, n_shuffles=5)[0].observed

    assert sample.periods_sampled
    assert abs(sampled - whole) <= 0.02, (whole, sampled)


def test_a_hole_in_one_entity_is_not_a_step():
    """Not only windows: a panel with genuine holes had every hole counted.

    The rule claimed to exclude gaps and never checked for one, so an entity
    that skipped a period measured that absence as movement.

    The hole has to be in some entities and not others. A period missing from
    every entity is not on the panel's axis at all, and two observations either
    side of it really are consecutive.
    """
    from paneldx.evidence import _adjacent
    from paneldx.periods import period_positions

    df = panel(3, 10, columns=1)
    torn = df.drop(df[(df["uid"] == 0) & (df["period"] == 5)].index).reset_index(drop=True)
    positions = period_positions(torn["period"]).to_numpy()
    assert len(np.unique(positions)) == 10, "the period is still on the panel's axis"

    entity = torn["uid"].to_numpy()
    order = np.lexsort((positions, entity))
    adjacent = _adjacent(entity[order], positions[order])

    assert set(np.unique(np.diff(positions[order])[adjacent])) == {1}
    # The torn entity keeps nine periods, so eight pairs, one of which spans
    # its hole. The other two keep all ten, so nine steps each.
    assert adjacent.sum() == 7 + 9 + 9
