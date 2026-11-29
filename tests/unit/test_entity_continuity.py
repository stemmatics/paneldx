"""Entity-level continuity: the measure that sees a partly corrupted key."""

import numpy as np
import pandas as pd
import pytest

from paneldx import KeyValidationPolicy, validate_key
from paneldx.evidence import entity_discontinuity
from paneldx.keys import _usable_columns, entity_key


def panel(n=300, t=6, rho=0.9, seed=0, k=4):
    rng = np.random.default_rng(seed)
    series = [rng.normal(0, 1, n) for _ in range(k)]
    frames = []
    for period in range(t):
        columns = {"uid": np.arange(n), "period": period}
        for i, values in enumerate(series):
            series[i] = rho * values + np.sqrt(1 - rho**2) * rng.normal(0, 1, n)
            columns[f"x{i}"] = series[i]
        frames.append(pd.DataFrame(columns))
    return pd.concat(frames, ignore_index=True)


def derange(df, level, seed=0):
    """Scramble the labels of `level` of the entities, within each period."""
    rng = np.random.default_rng(seed)
    out = df.copy()
    ids = out["uid"].unique()
    chosen = rng.choice(ids, size=max(2, int(len(ids) * level)), replace=False)
    for _, index in out[out["uid"].isin(chosen)].groupby("period").groups.items():
        block = out.loc[index, "uid"].to_numpy(copy=True)
        rng.shuffle(block)
        out.loc[index, "uid"] = block
    return out


def share_for(df, key="uid", time="period"):
    columns = _usable_columns(df, (key,), time)
    return entity_discontinuity(df, entity_key(df, [key]), df[time], columns)


def test_a_clean_panel_has_almost_no_discontinuous_entities():
    assert share_for(panel()) < 0.05


@pytest.mark.parametrize("level", [0.2, 0.5])
def test_the_share_rises_with_the_damage(level):
    """The property persistence does not have. Persistence accepted 70% of
    partially corrupted keys at every level from 1% to 50%, unchanged."""
    assert share_for(derange(panel(), level)) > share_for(panel()) + 0.1


def test_the_share_is_monotone_in_the_damage():
    shares = [share_for(derange(panel(), level)) for level in (0.0, 0.1, 0.3, 0.5)]

    assert shares == sorted(shares)


def test_a_panel_of_noise_reaches_the_ceiling_rather_than_failing():
    """A correctly keyed panel with no within-entity continuity looks exactly
    like a fully scrambled key. The measure cannot separate them, so the answer
    must be `inconclusive` and never a contradiction."""
    noise = panel(rho=0.0)

    assert share_for(noise) >= KeyValidationPolicy().no_continuity_share
    assert validate_key(noise, "uid", "period").status == "inconclusive"


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Premise deleted by protocol 3.16.0, so this is kept as a strict expected "
        "failure rather than edited. It asserts a verdict from the *absolute* "
        "contamination level, and the verdict now comes from the rise above the "
        "panel's own reference. This panel plants damage in every period, so both "
        "windows read the same level and the rise is nil by construction - measured "
        "here as +0.003 at 10% planted, -0.006 at 50% and +0.003 at 90%, while the "
        "estimate stays exact at 0.100, 0.500 and 0.900. That is the accepted limit "
        "recorded in 3.14.0: damage present from the first period is invisible to an "
        "early-versus-late comparison. Strict, so it shouts if a rise-bearing "
        "reference ever makes this panel judgeable again."
    ),
)
def test_a_badly_corrupted_key_is_contradicted():
    report = validate_key(derange(panel(), 0.5), "uid", "period")

    assert report.status == "fail"
    assert report.reason == "entity_discontinuity"


def test_a_clean_key_is_never_contradicted():
    report = validate_key(panel(), "uid", "period")

    assert report.status != "fail"
    assert np.isfinite(report.discontinuous_share)


def test_an_entity_split_is_not_detected():
    """Recorded because it is unsolved, not because it is acceptable. Both
    halves of a split entity keep coherent histories, so neither looks like a
    stranger; catching it needs the exit-then-re-entry signature, in 0.7."""
    df = panel()
    df["split_id"] = df["uid"].astype(str) + "_" + (df["period"] >= 3).astype(int).astype(str)

    assert share_for(df, key="split_id") < KeyValidationPolicy().fail_discontinuous_share
