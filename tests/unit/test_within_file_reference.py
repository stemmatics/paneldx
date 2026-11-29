"""Which panels may be compared against their own earlier periods.

The rule is decided before any verdict, from the panel's shape and whether the
fit completes, never from the answer. These tests hold each of its three
conditions to its stated reason.
"""

import numpy as np
import pandas as pd

from paneldx.evidence import (
    REFERENCE_MINIMUM_ENTITIES,
    REFERENCE_MINIMUM_PERIODS_PER_WINDOW,
    within_file_reference,
)


def persistent_panel(entities, periods, rho=0.9, seed=0, columns=3):
    """A panel whose columns stay with their entity from period to period."""
    rng = np.random.default_rng(seed)
    series = [rng.normal(0, 1, entities) for _ in range(columns)]
    frames = []
    for period in range(periods):
        block = {"uid": np.arange(entities), "period": period}
        for i, values in enumerate(series):
            series[i] = rho * values + np.sqrt(1 - rho**2) * rng.normal(0, 1, entities)
            block[f"x{i}"] = series[i]
        frames.append(pd.DataFrame(block))
    return pd.concat(frames, ignore_index=True)


def ask(df):
    columns = [c for c in df.columns if c.startswith("x")]
    return within_file_reference(df, df["uid"], df["period"], columns)


def test_a_panel_of_the_right_shape_is_usable():
    answer = ask(persistent_panel(60, 40))

    assert answer.usable, answer.reason
    assert answer.reason == ""
    assert abs(answer.rise) < 0.1, answer.rise


def test_too_few_entities_is_refused_and_says_so():
    """Below the floor one entity is more than a twentieth of the bootstrap."""
    answer = ask(persistent_panel(REFERENCE_MINIMUM_ENTITIES - 1, 40))

    assert not answer.usable
    assert "entities" in answer.reason
    assert np.isnan(answer.rise)


def test_the_entity_floor_is_a_floor_not_a_gap():
    """Exactly at the floor is allowed; one below is not."""
    assert ask(persistent_panel(REFERENCE_MINIMUM_ENTITIES, 40)).usable


def test_too_few_periods_to_split_in_two_is_refused():
    """Each half needs enough periods for one entity to have two steps."""
    just_short = 2 * REFERENCE_MINIMUM_PERIODS_PER_WINDOW - 1
    answer = ask(persistent_panel(60, just_short))

    assert not answer.usable
    assert "periods" in answer.reason


def test_a_panel_with_nothing_to_measure_is_refused_for_the_fit():
    """Pure noise gives the fit no persistent component on either half.

    The shape conditions both pass here, so this reaches the third condition
    and no other.
    """
    rng = np.random.default_rng(3)
    rows = 60 * 40
    df = pd.DataFrame(
        {
            "uid": np.tile(np.arange(60), 40),
            "period": np.repeat(np.arange(40), 60),
            "x0": rng.normal(0, 1, rows),
        }
    )

    answer = ask(df)

    assert not answer.usable
    assert answer.reason == "the fit did not complete on both halves"


def test_damage_confined_to_the_later_half_raises_the_rise():
    """The reference exists to see this, so a usable panel must show it."""
    df = persistent_panel(80, 40)
    late = df["period"] >= 20
    for ordinal, (_, index) in enumerate(df[late].groupby("period").groups.items()):
        block = df.loc[index, "uid"].to_numpy(copy=True)
        order = np.argsort(block)
        shift = 1 + ordinal % (len(block) - 1)
        df.loc[index[order], "uid"] = block[order][np.roll(np.arange(len(block)), shift)]
    answer = ask(df)

    assert answer.usable, answer.reason
    assert answer.rise > 0.3, answer.rise


# The period floor, and what it is really worth.
#
# No benchmark panel is short enough to trip it: crime at 7 periods and snmesp
# at 8 are the closest and both pass. So its only evidence is a panel cut down
# on purpose, and that evidence turns out to be narrower than it looks.


def truncated_to_five_periods():
    """A clean panel with one period fewer than the floor allows."""
    full = persistent_panel(200, 40, seed=0)
    return full[full["period"] < 5].reset_index(drop=True)


def test_a_five_period_panel_is_excluded_and_says_which_condition():
    """Five periods split into halves of two and three. The floor asks for
    three in each, so it is refused before either half is fitted."""
    answer = ask(truncated_to_five_periods())

    assert not answer.usable
    assert answer.reason == "fewer than 6 periods to split in two"


def test_the_shorter_half_can_score_nobody_which_is_where_the_floor_comes_from():
    """The floor is not a taste. Below it the fit has no one to fit.

    Five periods put two in the early half. Two periods is one step per entity,
    and an entity needs MINIMUM_STEPS to be scored, so every entity is dropped
    as too short and the half has nothing in it.
    """
    from paneldx.evidence import MINIMUM_STEPS, _entity_step_sizes, _order

    df = truncated_to_five_periods()
    early = df[df["period"] < 2]
    entity = early["uid"].to_numpy()
    period = early["period"].to_numpy()
    order = _order(pd.Series(entity), pd.Series(period))

    scores, _, too_short = _entity_step_sizes(
        early.iloc[order], entity[order], period[order], ["x0", "x1", "x2"]
    )

    assert MINIMUM_STEPS == 2, "the floor of 3 periods per window is derived from this"
    assert len(scores) == 0, "no entity can be scored on a single step"
    assert too_short == 200


def test_below_the_floor_the_method_declines_rather_than_answering_wrongly():
    """The honest limit of this test.

    A floor earns its place by stopping a wrong answer. This one does not: with
    the floor lowered out of the way, the short panel still cannot be judged,
    because the empty half makes the fit decline on its own. So the period floor
    never excludes a panel that the third condition would have kept anyway - it
    is a faster and more specific reason for the same refusal, not independent
    protection.

    It would become load-bearing if MINIMUM_STEPS were ever lowered to 1, which
    is why the two numbers are tied together in the test above rather than
    written down separately.
    """
    df = truncated_to_five_periods()
    columns = ["x0", "x1", "x2"]

    without_the_floor = within_file_reference(
        df, df["uid"], df["period"], columns, minimum_periods_per_window=1
    )

    assert not without_the_floor.usable
    assert without_the_floor.reason == "the fit did not complete on both halves"
    assert np.isnan(without_the_floor.rise), "no number is produced, wrong or otherwise"


# The verdict the reference drives, added with protocol 3.16.0.


def late_damaged(fraction, entities=200, periods=40, seed=0):
    """A panel that was right and went wrong: labels deranged in the later half."""
    df = persistent_panel(entities, periods, seed=seed)
    chosen = np.random.default_rng(seed).choice(
        entities, size=int(entities * fraction), replace=False
    )
    late = df["period"] >= periods // 2
    affected = late & df["uid"].isin(chosen)
    for ordinal, (_, index) in enumerate(df[affected].groupby("period").groups.items()):
        block = df.loc[index, "uid"].to_numpy(copy=True)
        if len(block) < 2:
            continue
        order = np.argsort(block)
        shift = 1 + ordinal % (len(block) - 1)
        df.loc[index[order], "uid"] = block[order][np.roll(np.arange(len(block)), shift)]
    return df


def test_a_clean_panel_stays_under_the_line():
    from paneldx.policy import DEFAULT_KEY_POLICY

    answer = ask(late_damaged(0.0))

    assert answer.usable
    assert answer.rise < DEFAULT_KEY_POLICY.contamination_rise_warn, answer.rise


def test_damage_arriving_late_clears_the_line():
    """The shape the rule exists for: a key that was correct and went wrong."""
    from paneldx.policy import DEFAULT_KEY_POLICY

    answer = ask(late_damaged(0.5))

    assert answer.usable
    assert answer.rise >= DEFAULT_KEY_POLICY.contamination_rise_warn, answer.rise


def test_the_rise_interval_is_wider_than_either_window_alone():
    """Two independent windows, so the half-widths add in quadrature."""
    answer = ask(late_damaged(0.5))

    assert answer.uncertainty >= answer.early_half_width
    assert answer.uncertainty >= answer.late_half_width
    assert answer.rise_low < answer.rise < answer.rise_high


def test_damage_present_from_the_first_period_produces_no_rise():
    """The accepted limit, asserted so it cannot be forgotten.

    Every period damaged equally means both windows read the same level, so the
    rise is nil however much damage is present. The estimate still sees it; the
    rise cannot.
    """
    from paneldx.evidence import estimate_contamination

    df = persistent_panel(200, 40)
    rng = np.random.default_rng(1)
    chosen = rng.choice(200, size=100, replace=False)
    affected = df["uid"].isin(chosen)
    for ordinal, (_, index) in enumerate(df[affected].groupby("period").groups.items()):
        block = df.loc[index, "uid"].to_numpy(copy=True)
        order = np.argsort(block)
        shift = 1 + ordinal % (len(block) - 1)
        df.loc[index[order], "uid"] = block[order][np.roll(np.arange(len(block)), shift)]

    columns = [c for c in df.columns if c.startswith("x")]
    answer = within_file_reference(df, df["uid"], df["period"], columns)
    estimate = estimate_contamination(df, df["uid"], df["period"], columns)

    assert answer.usable
    assert abs(answer.rise) < 0.05, answer.rise
    assert estimate.fraction > 0.3, "the estimate still sees the damage the rise cannot"


# Source 3: entities a person confirmed, as the level the rest is read against.


def test_confirmed_entities_see_damage_the_early_window_cannot():
    """The blind spot the third source exists to cover.

    Damage present in every period leaves both windows level, so the within-file
    rise is nil. Entities known to be genuinely the same are unaffected by that:
    they say what this panel looks like when it is right, in any period.
    """
    from paneldx.evidence import confirmed_reference

    df = persistent_panel(200, 40)
    rng = np.random.default_rng(1)
    damaged = set(rng.choice(200, size=100, replace=False).tolist())
    affected = df["uid"].isin(damaged)
    for ordinal, (_, index) in enumerate(df[affected].groupby("period").groups.items()):
        block = df.loc[index, "uid"].to_numpy(copy=True)
        order = np.argsort(block)
        shift = 1 + ordinal % (len(block) - 1)
        df.loc[index[order], "uid"] = block[order][np.roll(np.arange(len(block)), shift)]
    clean = [uid for uid in range(200) if uid not in damaged]

    columns = [c for c in df.columns if c.startswith("x")]
    from_window = within_file_reference(df, df["uid"], df["period"], columns)
    from_people = confirmed_reference(df, df["uid"], df["period"], columns, clean[:20])

    assert from_window.usable and abs(from_window.rise) < 0.05, from_window.rise
    assert from_people.usable, from_people.reason
    assert from_people.rise > 0.3, from_people.rise
    assert from_people.source == "confirmed_entities"


def test_too_few_confirmations_are_refused_rather_than_used():
    from paneldx.evidence import REFERENCE_MINIMUM_ENTITIES, confirmed_reference

    df = persistent_panel(200, 40)
    columns = [c for c in df.columns if c.startswith("x")]

    answer = confirmed_reference(df, df["uid"], df["period"], columns, list(range(5)))

    assert not answer.usable
    assert str(REFERENCE_MINIMUM_ENTITIES) in answer.reason


def test_twenty_offered_histories_with_too_few_steps_are_not_an_anchor():
    from paneldx.evidence import confirmed_reference

    frame = persistent_panel(40, 8)
    # Eight histories remain scorable; twelve supplied confirmations contain
    # just one transition. Twenty labels must not be reported as twenty scores.
    frame = frame[(frame.uid >= 20) | (frame.uid < 8) | (frame.period < 2)]
    columns = [c for c in frame.columns if c.startswith("x")]
    answer = confirmed_reference(frame, frame.uid, frame.period, columns, list(range(20)))
    assert not answer.usable
    assert "8 of 20" in answer.reason


def test_repeated_confirmations_do_not_inflate_the_anchor_budget():
    from paneldx.evidence import confirmed_reference

    frame = persistent_panel(40, 8)
    columns = [c for c in frame.columns if c.startswith("x")]
    answer = confirmed_reference(frame, frame.uid, frame.period, columns, [0] * 20)
    assert not answer.usable
    assert "(1)" in answer.reason
