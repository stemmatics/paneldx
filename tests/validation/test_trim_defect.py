"""The defect the trim share was chosen to fix, asserted at its source.

`electricity_load` under damage that never touches the key was rejected outright:
the plain mean over squared steps is a maximum in disguise, so deleting rows at
random deleted some entities' single largest pair, split an undamaged panel into
two clean populations, and read that split as a key that had gone wrong.

These tests assert `rise_low`, not the verdict. Asserting the verdict would pass
at a 5% trim as well, where the rise rule is still firing at four times the line
and the only thing blocking `fail` is the stranger guard - a separate check that
happens to catch it. A test that cannot tell "fixed" from "caught by something
else" is not guarding the fix.
"""

import numpy as np
import pandas as pd
import pytest

import paneldx.evidence as ev
from paneldx import validate_key
from validation.harness.corruptions import CORRUPTIONS, rng_for
from validation.manifest import ROOT, load_manifest

MANIFEST = load_manifest()
DATA = ROOT / MANIFEST["download_directory"]
PANEL = "electricity_load"
# Damage that degrades the data and leaves the key correct, so any rise is wrong.
DAMAGE = ("period_gaps", "missing_time_values", "missing_entity_keys")
LEVEL = 0.2


@pytest.fixture(scope="module")
def electricity():
    dataset = next(d for d in MANIFEST["datasets"] if d["id"] == PANEL)
    path = DATA / dataset["file"]
    if not path.exists():
        pytest.skip(f"{PANEL} not fetched")
    return pd.read_csv(path), list(dataset["entity_key"]), dataset["time_column"]


def damaged(electricity, name):
    frame, key, time_column = electricity
    return CORRUPTIONS[name](frame, key, time_column, LEVEL, rng_for(PANEL, name, LEVEL, 1))


def rise_low_of(corrupted):
    report = validate_key(corrupted.df, corrupted.key, corrupted.time_column)
    assert report.reference.usable, report.reference.reason
    return report.reference.rise_low


@pytest.mark.parametrize("name", DAMAGE)
def test_the_rise_says_there_is_nothing_there(electricity, name):
    """The rule itself must decline, not be overruled downstream."""
    low = rise_low_of(damaged(electricity, name))

    assert low < 0, f"{name}: rise_low {low:+.3f} - the rise rule is firing on a correct key"


@pytest.mark.parametrize("name", DAMAGE)
def test_the_verdict_is_not_a_rejection(electricity, name):
    report = validate_key(
        *[getattr(damaged(electricity, name), f) for f in ("df", "key", "time_column")]
    )

    assert report.status != "fail", report.verdict


def test_a_five_percent_trim_would_not_pass_the_assertion_above(electricity):
    """The positive control: the test can tell "fixed" from "caught by something else".

    At a 5% trim every verdict here still reads `warn`, so a verdict-based test
    would pass. The lower bound of the rise sits far above the line, which is the
    condition for `fail`; only the stranger guard blocks it. This asserts that
    the measurement the other tests make is the one that separates them.
    """
    original = ev._trimmed.__defaults__
    try:
        ev._trimmed.__defaults__ = (0.05,)
        lows = {name: rise_low_of(damaged(electricity, name)) for name in DAMAGE}
    finally:
        ev._trimmed.__defaults__ = original

    assert all(low > 0.10 for low in lows.values()), lows
    assert np.isclose(ev.TRIM_SHARE, 0.10), "the applied share moved without this test moving"
