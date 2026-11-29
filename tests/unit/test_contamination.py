"""The contaminated-fraction estimate: a truthful number, with an interval.

Counting entities past a threshold could not separate a tenth of the labels
swapped from a correct key on a panel of restless entities. A mixture can,
because one component is known rather than fitted: the shuffled labels give
exactly the score distribution a stranger has.
"""

import numpy as np
import pandas as pd
import pytest

from paneldx import KeyValidationPolicy, validate_key
from paneldx.evidence import estimate_contamination
from paneldx.keys import _usable_columns, entity_key


def ar1_panel(n=400, t=8, rho=0.9, seed=0, k=4, rho_by_entity=None):
    """A persistent panel; `rho_by_entity` makes half the entities restless."""
    rng = np.random.default_rng(seed)
    rho_vector = np.full(n, rho) if rho_by_entity is None else rho_by_entity
    series = [rng.normal(0, 1, n) for _ in range(k)]
    frames = []
    for period in range(t):
        columns = {"uid": np.arange(n), "period": period}
        for i, values in enumerate(series):
            series[i] = rho_vector * values + np.sqrt(1 - rho_vector**2) * rng.normal(0, 1, n)
            columns[f"x{i}"] = series[i]
        frames.append(pd.DataFrame(columns))
    return pd.concat(frames, ignore_index=True)


def plant(df, fraction, seed=0):
    """Scramble the labels of exactly `fraction` of the entities, every period.

    Two things have to hold. Every chosen entity must really be linked to
    someone else's rows, so the block is deranged rather than shuffled. And the
    derangement must *differ from period to period*: the same permutation in
    every period is a consistent relabelling, which is a valid key under a
    different name, and the estimator correctly read zero when this fixture
    first did that.
    """
    rng = np.random.default_rng(seed)
    out = df.copy()
    ids = np.sort(out["uid"].unique())
    chosen = np.sort(rng.choice(ids, size=int(round(len(ids) * fraction)), replace=False))
    if len(chosen) < 2:
        return out
    for ordinal, (_, index) in enumerate(
        out[out["uid"].isin(chosen)].groupby("period").groups.items()
    ):
        block = out.loc[index, "uid"].to_numpy(copy=True)
        order = np.argsort(block)
        shift = 1 + ordinal % (len(block) - 1)
        rolled = block[order][np.roll(np.arange(len(block)), shift)]
        out.loc[index[order], "uid"] = rolled
    return out


def estimate(df, key="uid", time="period", **kwargs):
    columns = _usable_columns(df, (key,), time)
    return estimate_contamination(df, entity_key(df, [key]), df[time], columns, **kwargs)


@pytest.mark.parametrize("seed", [0, 1, 2])
@pytest.mark.parametrize("planted", [0.0, 0.10, 0.30, 0.50])
def test_the_estimate_is_within_five_points_of_the_planted_fraction(planted, seed):
    result = estimate(plant(ar1_panel(seed=seed), planted, seed=seed))

    assert result.measured
    assert abs(result.fraction - planted) <= 0.05, (planted, result.fraction)


@pytest.mark.parametrize("seed", [0, 1, 2])
@pytest.mark.parametrize("planted", [0.10, 0.30, 0.50])
def test_the_interval_covers_the_planted_fraction(planted, seed):
    result = estimate(plant(ar1_panel(seed=seed), planted, seed=seed))

    assert result.low <= planted <= result.high, (planted, result.low, result.high)


def test_a_clean_panel_has_an_interval_at_zero():
    result = estimate(ar1_panel())

    assert result.fraction < 0.03
    # Not exactly zero: the mixing weight is clipped away from 0 so the log
    # likelihood stays finite, and the clip is what the bootstrap returns.
    assert result.low < 0.01


def test_the_flagged_entities_are_the_planted_ones():
    """Not merely the right count: the right entities."""
    df = ar1_panel()
    planted = plant(df, 0.10)
    moved = set(planted.loc[planted["uid"] != df["uid"], "uid"].unique())

    result = estimate(planted)
    flagged = set(result.entities)

    assert len(flagged & moved) / max(len(flagged), 1) >= 0.8


def test_a_heterogeneous_panel_does_not_fail_on_its_correct_key():
    """Half the entities restless, half persistent.

       This was a strict xfail: at persistence margin 0.33 the restless half was
       read as strangers and the key failed, recorded as the cost of the frozen
       margin of 0.5. Protocol 3.16.0 removed the cause rather than the symptom.
       The verdict now needs a *rise* above the panel's own reference, and a panel
       that is heterogeneous from its first period to its last has no rise - both
       windows read the same 50%. The marker said it would be revisited the moment
       it started passing, so it is.
    The restless half look
       stranger-like to a count, and to the mixture alone: it read 50% [45-55%]
       here. What spares the key is the stranger check - the flagged entities
       keep a share of the panel's persistence that a swapped entity would not."""
    n = 400
    rho = np.where(np.arange(n) < n // 2, 0.9, 0.3)
    df = ar1_panel(n=n, rho_by_entity=rho)

    report = validate_key(df, "uid", "period")

    assert report.status != "fail"
    assert report.reason != "entity_discontinuity"
    assert report.contamination.persistence_margin > 0.25


def test_a_panel_of_noise_is_not_identifiable_and_never_contradicted():
    """With no continuity anywhere the real component lands on the stranger
    one and the mixing weight is arbitrary. The estimate says so, and the
    verdict is inconclusive rather than a contradiction of a correct key."""
    report = validate_key(ar1_panel(rho=0.0), "uid", "period")

    assert not report.contamination.identifiable
    assert report.status == "inconclusive"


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
def test_a_heavily_corrupted_key_is_contradicted_with_the_interval_clear_of_the_line():
    report = validate_key(plant(ar1_panel(), 0.50), "uid", "period")

    assert report.status == "fail"
    assert report.reason == "entity_discontinuity"
    assert report.contamination.low >= 0.35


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
def test_a_lightly_corrupted_key_is_flagged_not_rejected():
    report = validate_key(plant(ar1_panel(), 0.10), "uid", "period")

    assert report.status == "warn"
    assert report.reason == "partial_discontinuity"
    assert report.contamination.entities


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
def test_the_verdict_sentence_carries_the_interval():
    report = validate_key(plant(ar1_panel(), 0.10), "uid", "period")

    assert "95% interval" in report.verdict
    assert "most likely are listed" in report.verdict


def test_the_same_seed_gives_the_same_estimate():
    first = estimate(plant(ar1_panel(), 0.30), random_state=3)
    second = estimate(plant(ar1_panel(), 0.30), random_state=3)

    assert (first.fraction, first.low, first.high) == (second.fraction, second.low, second.high)


def test_too_few_entities_yield_no_estimate():
    df = ar1_panel(n=4)
    result = estimate(df)

    assert not result.measured
    assert np.isnan(result.fraction)


# the guard must not suppress the strongest evidence there is


class _Report:
    """Just enough of a report for the guard to read."""

    def __init__(self, contamination, evidence_frac):
        self.contamination = contamination
        self.evidence_frac = evidence_frac


def guard(evidence_frac=0.667, **fields):
    from paneldx.classify import _flagged_are_strangers
    from paneldx.evidence import MEASURED, Contamination

    defaults = {
        "fraction": 0.5,
        "low": 0.4,
        "high": 0.6,
        "scale": 0.2,
        "status": MEASURED,
        "scored_count": 370,
        "persistence_scored": 370,
    }
    return _flagged_are_strangers(
        _Report(Contamination(**{**defaults, **fields}), evidence_frac), POLICY
    )


POLICY = KeyValidationPolicy()


def test_the_guard_stands_aside_when_there_is_nothing_to_compare_against():
    """The case it used to swallow.

    With nearly every entity flagged there is no unflagged group for them to
    differ from, so the comparison returns nothing. That was read as "not shown
    to be strangers" and the estimate was discarded - on a panel where it read
    99.7% mislinked, with one entity in 370 left unflagged. The worse the
    damage, the more certainly it was ignored.
    """
    assert guard(flagged_count=369, flagged_persistence=float("nan"))


def test_a_panel_with_no_continuity_is_not_contradicted_by_the_same_reading():
    """The other half of the same rule, and why it needs one.

    A correctly keyed panel whose columns are noise within an entity reads
    998 of 1000 flagged - the same shape as a fully shuffled panel. The two
    cannot be told apart from continuity alone, so the estimate only stands
    where some column persists under the key.
    """
    assert not guard(flagged_count=369, flagged_persistence=float("nan"), evidence_frac=0.0)


def test_a_margin_that_could_not_be_computed_at_all_is_not_evidence():
    """Two periods give one step per entity, and one step is not a history."""
    assert not guard(flagged_count=369, flagged_persistence=float("nan"), persistence_scored=0)


def test_the_guard_still_fires_when_a_few_entities_are_flagged():
    """Unchanged for the case it was built for. A handful flagged on a panel
    whose entities simply vary leaves a real group to compare against, and an
    unanswered question is not evidence."""
    assert not guard(flagged_count=12, flagged_persistence=float("nan"))


def test_the_guard_reads_the_margin_when_one_can_be_computed():
    restless = {
        "flagged_count": 40,
        "flagged_persistence": 0.5,
        "null_persistence": 0.0,
        "unflagged_persistence": 0.8,
    }
    strangers = {**restless, "flagged_persistence": 0.05}

    assert not guard(**restless), "flagged entities that keep the panel's continuity are restless"
    assert guard(**strangers), "flagged entities that have lost it are strangers"


def test_an_unidentifiable_fit_never_drives_a_verdict():
    """Whatever the flagged share, a fit whose components sit on top of each
    other says nothing about the key - and reports no number either."""
    from paneldx.evidence import NOT_IDENTIFIABLE

    assert not guard(
        flagged_count=369,
        scale=1.0,
        status=NOT_IDENTIFIABLE,
        fraction=float("nan"),
        flagged_persistence=float("nan"),
    )


def test_the_flagged_share_comes_from_the_fit_not_the_display_list():
    """`entities` is capped at fifty for the report. Working the share out from
    that list would understate it on any larger panel, which is how the 99.7%
    case first read as 50 flagged of 370."""
    from paneldx.evidence import Contamination

    estimate = Contamination(
        fraction=0.99, flagged_count=369, scored_count=370, entities=list(range(50))
    )

    assert len(estimate.entities) == 50
    assert estimate.flagged_share == pytest.approx(369 / 370)
    assert estimate.no_comparison_group


# a fit that failed reports its failure, never a number


def test_a_failed_fit_reports_no_number():
    """The share the search returns when it fails is wherever it started, not
    anything it found. 45 of 130 shuffled benchmark cases printed exactly
    0.500 with the scale pinned at 1.000, which is the start value and a flat
    likelihood, and it read as a measurement."""
    from paneldx.evidence import NOT_IDENTIFIABLE, Contamination

    failed = Contamination(scale=1.0, status=NOT_IDENTIFIABLE, flagged_count=181, scored_count=200)

    assert not failed.measured and not failed.identifiable
    assert np.isnan(failed.fraction) and np.isnan(failed.low) and np.isnan(failed.high)


def test_the_report_names_the_failure_rather_than_printing_a_share():
    from paneldx.evidence import NOT_IDENTIFIABLE, Contamination
    from paneldx.report import _contamination_cell

    failed = Contamination(scale=1.0, status=NOT_IDENTIFIABLE)
    measured = Contamination(fraction=0.12, low=0.06, high=0.19, scale=0.2, status="measured")

    assert "could not separate" in _contamination_cell(failed)
    assert "0" not in _contamination_cell(failed).split("-")[0]
    assert _contamination_cell(measured) == "12% (95% interval 6%-19%)"


def test_a_panel_where_nothing_holds_its_shape_says_so():
    """Not "insufficient evidence", which reads as though the tool did not
    look. It looked, every column was measurable, and none of them held."""
    report = validate_key(ar1_panel(rho=0.0), "uid", "period")

    assert report.status == "inconclusive"
    assert report.reason == "no_within_entity_continuity"
    assert "no column in this panel keeps its shape" in report.verdict


def test_a_panel_too_short_to_measure_is_not_the_same_finding():
    """A panel whose columns could not be measured at all keeps the older
    reason: nothing was measured, so nothing can be said about what holds."""
    from paneldx.classify import measured_nothing

    class _R:
        def __init__(self):
            self.evidence_detail = []
            self.evidence = 0.0

    assert not measured_nothing(_R())
