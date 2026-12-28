"""Planted single-ID breaks and the negative controls a break detector must pass.

The same two properties as every corruption (the input untouched, the same seed
giving the same panel), plus what each procedure promises: a switch puts another
real entity's rows under the code and removes that entity from the panel; a
merge sums the extensive columns; a split keeps a share; each control touches
only what it says it touches.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from validation.harness import corruptions as C

KEY, TIME = ["uid"], "period"


def panel(n_entities: int = 30, n_periods: int = 12, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    region = rng.integers(0, 4, n_entities)
    size = rng.lognormal(5, 1, n_entities)
    frames = []
    for t in range(n_periods):
        size = size * rng.lognormal(0, 0.05, n_entities)
        frames.append(
            pd.DataFrame(
                {
                    "uid": np.arange(n_entities),
                    "period": t,
                    "region": region,
                    "sales": size * rng.lognormal(0, 0.05, n_entities),
                    "staff": size / 10 * rng.lognormal(0, 0.05, n_entities),
                    "margin": rng.normal(0.1, 0.02, n_entities),
                }
            )
        )
    return pd.concat(frames, ignore_index=True)


def run(name: str, level: float, seed: int = 0, **options) -> C.Corrupted:
    rng = C.rng_for("fixture", name, level, seed)
    return C.BREAK_PROCEDURES[name](panel(), KEY, TIME, level, rng, **options)


CASES = [
    ("single_id_break", 2, {"kind": "switch"}),
    ("single_id_break", 2, {"kind": "switch", "donor": "near"}),
    ("single_id_break", 2, {"kind": "merge"}),
    ("single_id_break", 2, {"kind": "split", "share": 0.25}),
    ("transient_shock", 2, {"length": 2}),
    ("column_rescale", 2, {"factor": 1000}),
    ("macro_shock", 0.5, {}),
    ("trend_change", 2, {"growth": 0.05}),
    ("gap_reentry", 2, {"length": 2}),
]


def test_break_procedures_stay_out_of_the_protocol_registry():
    # CORRUPTIONS must match the frozen protocol's corruption list.
    assert not set(C.BREAK_PROCEDURES) & set(C.CORRUPTIONS)
    assert set(C.BREAK_PROCEDURES) - C.NEGATIVE_CONTROLS == {"single_id_break"}


@pytest.mark.parametrize(("name", "level", "options"), CASES)
def test_the_input_is_never_modified(name, level, options):
    df = panel()
    before = df.copy()
    C.BREAK_PROCEDURES[name](df, KEY, TIME, level, C.rng_for("x", name, level, 0), **options)
    pd.testing.assert_frame_equal(df, before)


@pytest.mark.parametrize(("name", "level", "options"), CASES)
def test_the_same_seed_gives_the_same_panel(name, level, options):
    first, second = run(name, level, **options), run(name, level, **options)
    pd.testing.assert_frame_equal(first.df, second.df)
    assert first.events == second.events


@pytest.mark.parametrize(("name", "level", "options"), CASES)
def test_every_event_is_recorded_and_labelled(name, level, options):
    out = run(name, level, **options)
    assert out.events, "nothing was planted"
    assert all(e.is_break == (name == "single_id_break") for e in out.events)
    assert out.achieved_level == len(out.events)


def _history(df, uid):
    return df[df["uid"] == uid].sort_values("period").reset_index(drop=True)


def test_a_switch_puts_another_entity_under_the_code_and_removes_it():
    base = panel()
    out = C.single_id_break(base, KEY, TIME, 1, np.random.default_rng(3), kind="switch")
    (event,) = out.events
    (recipient,), (donor,) = event.entity, event.donor
    cut = event.period
    after = _history(out.df, recipient)
    donor_rows = _history(base, donor)
    expected = donor_rows[donor_rows["period"] >= cut]
    got = after[after["period"] >= cut]
    np.testing.assert_allclose(got["sales"].to_numpy(), expected["sales"].to_numpy())
    # Before the date the recipient is itself.
    own = _history(base, recipient)
    np.testing.assert_allclose(
        after[after["period"] < cut]["sales"].to_numpy(),
        own[own["period"] < cut]["sales"].to_numpy(),
    )
    # The donor is gone, so its rows are not also present under its own code.
    assert donor not in set(out.df["uid"])
    assert not out.df.duplicated(["uid", "period"]).any()


def test_a_break_leaves_three_rows_either_side():
    out = C.single_id_break(panel(), KEY, TIME, 5, np.random.default_rng(1), when="late")
    for event in out.events:
        history = _history(out.df, event.entity[0])
        assert (history["period"] < event.period).sum() >= C.MINIMUM_SIDE
        assert (history["period"] >= event.period).sum() >= C.MINIMUM_SIDE


def test_a_merge_sums_extensive_columns_and_averages_the_rest():
    base = panel()
    out = C.single_id_break(
        base, KEY, TIME, 1, np.random.default_rng(4), kind="merge", extensive=["sales"]
    )
    (event,) = out.events
    (recipient,), (donor,) = event.entity, event.donor
    period = event.period
    one = base[(base["uid"] == recipient) & (base["period"] == period)].iloc[0]
    two = base[(base["uid"] == donor) & (base["period"] == period)].iloc[0]
    merged = out.df[(out.df["uid"] == recipient) & (out.df["period"] == period)].iloc[0]
    assert merged["sales"] == pytest.approx(one["sales"] + two["sales"])
    assert merged["staff"] == pytest.approx((one["staff"] + two["staff"]) / 2)
    assert donor not in set(out.df["uid"])


def test_a_split_keeps_a_share_of_the_extensive_columns_only():
    base = panel()
    out = C.single_id_break(
        base,
        KEY,
        TIME,
        1,
        np.random.default_rng(5),
        kind="split",
        share=0.25,
        extensive=["sales", "staff"],
    )
    (event,) = out.events
    uid = event.entity[0]
    before, after = _history(base, uid), _history(out.df, uid)
    late = before["period"] >= event.period
    np.testing.assert_allclose(after.loc[late, "sales"], before.loc[late, "sales"] * 0.25)
    np.testing.assert_allclose(after.loc[late, "margin"], before.loc[late, "margin"])
    np.testing.assert_allclose(after.loc[~late, "sales"], before.loc[~late, "sales"])


def test_a_near_donor_is_closer_than_a_random_one_on_average():
    base = panel(60)
    gaps = {}
    for how in ("near", "random"):
        distances = []
        for seed in range(10):
            out = C.single_id_break(base, KEY, TIME, 1, np.random.default_rng(seed), donor=how)
            (event,) = out.events
            before = base[base["period"] == event.period - 1].set_index("uid")["sales"]
            distances.append(abs(np.log(before[event.entity[0]] / before[event.donor[0]])))
        gaps[how] = np.mean(distances)
    assert gaps["near"] < gaps["random"]


def test_a_transient_shock_recovers():
    base = panel()
    out = C.transient_shock(base, KEY, TIME, 1, np.random.default_rng(2), length=2)
    (event,) = out.events
    uid = event.entity[0]
    before, after = _history(base, uid), _history(out.df, uid)
    changed = ~np.isclose(before["sales"], after["sales"])
    assert changed.sum() == 2
    assert after.loc[changed, "period"].min() == event.period
    # Rows after the shock are untouched, and there are enough of them to see it end.
    assert (before["period"] > after.loc[changed, "period"].max()).sum() >= C.MINIMUM_SIDE


def test_a_rescale_changes_one_column_of_one_id_from_its_date():
    base = panel()
    out = C.column_rescale(base, KEY, TIME, 1, np.random.default_rng(2), factor=1000)
    (event,) = out.events
    (column,) = event.columns
    diff = ~np.isclose(base.sort_index()[column], out.df.sort_index()[column])
    rows = out.df.sort_index()[diff]
    assert set(rows["uid"]) == {event.entity[0]}
    assert rows["period"].min() == event.period
    others = [c for c in ("sales", "staff", "margin") if c != column]
    pd.testing.assert_frame_equal(base[others], out.df[others])


def test_a_macro_shock_moves_the_chosen_ids_together_at_one_date():
    base = panel()
    out = C.macro_shock(base, KEY, TIME, 1.0, np.random.default_rng(2))
    assert len(out.events) == base["uid"].nunique()
    assert len({e.period for e in out.events}) == 1
    cut = out.events[0].period
    ratio = out.df["sales"] / base["sales"]
    assert np.allclose(ratio[base["period"] >= cut], 1.5)
    assert np.allclose(ratio[base["period"] < cut], 1.0)


def test_a_trend_keeps_the_ratio_between_positive_columns():
    base = panel()
    out = C.trend_change(base, KEY, TIME, 1, np.random.default_rng(2), growth=0.1)
    (event,) = out.events
    uid = event.entity[0]
    before, after = _history(base, uid), _history(out.df, uid)
    np.testing.assert_allclose(after["sales"] / after["staff"], before["sales"] / before["staff"])
    growth = after["sales"] / before["sales"]
    late = growth[before["period"] >= event.period].to_numpy()
    # It accumulates: no single step carries it, unlike a break.
    assert np.allclose(late[1:] / late[:-1], late[0]) or np.allclose(late[1:] / late[:-1], 1 / 1.1)


def test_a_gap_removes_rows_and_the_same_entity_returns():
    base = panel()
    out = C.gap_reentry(base, KEY, TIME, 1, np.random.default_rng(2), length=4)
    (event,) = out.events
    uid = event.entity[0]
    assert len(base) - len(out.df) == 4
    after = _history(out.df, uid)
    returned = after[after["period"] >= event.period]
    original = _history(base, uid)
    np.testing.assert_allclose(
        returned["sales"].to_numpy(),
        original[original["period"] >= event.period]["sales"].to_numpy(),
    )


def test_too_short_histories_are_left_alone():
    short = panel(10, 5)  # five rows cannot leave three either side
    out = C.single_id_break(short, KEY, TIME, 3, np.random.default_rng(0))
    assert out.events == ()
    pd.testing.assert_frame_equal(
        out.df.sort_values(["period", "uid"]).reset_index(drop=True),
        short.astype({"uid": object}).sort_values(["period", "uid"]).reset_index(drop=True),
    )


def test_an_unknown_kind_is_refused():
    with pytest.raises(ValueError, match="unknown break kind"):
        C.single_id_break(panel(), KEY, TIME, 1, np.random.default_rng(0), kind="swap")
