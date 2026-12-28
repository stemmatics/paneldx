"""Map measurements to statuses."""

import numpy as np

from .status import (
    ENTITY_DISCONTINUITY,
    FAIL,
    INCONCLUSIVE,
    INSUFFICIENT_EVIDENCE,
    NO_LINKAGE_INFORMATION,
    NO_WITHIN_ENTITY_CONTINUITY,
    PARTIAL_DISCONTINUITY,
    PASS,
    PERSISTENCE_ONLY,
    SUPPORTED,
    WARN,
    WEAK_SUPPORT,
)


def too_few_columns(report, policy):
    """Whether the panel offered too little to decide either way.

    A fraction computed over one or two columns swings between 0 and 1 on a
    single result, so it is reported but never converted into a verdict.
    """
    return report.n_usable_cols < policy.minimum_usable_columns


def corroborated(report):
    """Whether anything beyond persistence supports the key.

    Persistence alone cannot tell a correct key from a partly corrupted one.
    Both beat the shuffled null decisively, because that null asks only whether
    any linkage exists and a half-corrupted key still has plenty. Measured on
    the benchmark, persistence accepted 70% of `partial_corruption` cases at
    every level from 1% to 50% — the same count at each, so the verdict did not
    move with the damage at all.

    An invariant or a counter is different in kind: it can be *broken*, and a
    corrupted key breaks it. So `pass` requires one of those, and a key resting
    on persistence alone stops at `warn`.
    """
    return bool(report.invariant_cols or report.monotone_cols)


def _flagged_are_strangers(report, policy) -> bool:
    """Whether the entities the mixture flagged behave like mislinked ones.

    The mixture says how many entities sit outside the tight component. It
    cannot say why. Half a panel of restless entities and half a panel of
    swapped ones give the same step sizes, and on a clean panel with one noisy
    column the flagged set was simply the noisiest quarter of *correct* rows,
    persisting at 0.61 of the panel's gap. Only a set that has lost its
    within-entity persistence, the way a swapped entity does, is evidence about
    the key; and when that check could not run - one step per entity, or too
    few flagged - the estimate drives no verdict at all.
    """
    estimate = report.contamination
    if not estimate.identifiable:
        return False
    margin = estimate.persistence_margin
    if not np.isfinite(margin):
        return _no_margin_but_still_strangers(report, policy)
    return bool(margin < policy.stranger_persistence_margin)


def _no_margin_but_still_strangers(report, policy) -> bool:
    """Whether a missing margin still leaves the flagged entities strangers.

    Three ways the margin goes missing, and they do not mean the same thing.

    The check could not run at all - two periods give one step per entity, and
    a single step is not a history. Nothing was measured, so nothing follows.

    A real unflagged group existed and the comparison still returned nothing.
    An unanswered question is not evidence.

    Nearly every entity is flagged, so there is no unflagged group for them to
    differ from. Here the question is not in doubt *if the panel has continuity
    to lose*: a fully shuffled panel read 99.7% mislinked and was accepted
    because one entity in 370 was left unflagged. But a correctly keyed panel
    whose columns are noise within an entity reads the same way - 998 of 1000
    flagged - and rejecting that would fail a correct key. The two are
    indistinguishable from continuity alone; what separates them is whether any
    column persists under this key at all.
    """
    estimate = report.contamination
    if not estimate.persistence_scored or not estimate.no_comparison_group:
        return False
    return bool(report.evidence_frac >= policy.warn_supported_fraction)


def has_reference(report) -> bool:
    """Whether any reference level exists to measure a rise against.

    Nothing judges without one. A panel with no reference still receives a
    verdict from the fingerprint, the declared invariants, the counters and
    persistence - only the contamination estimate falls silent, and the
    estimate and its interval are still reported.
    """
    return bool(report.reference.usable)


def contradicted_by_contamination(report, policy):
    """Whether the rise above the reference is large enough to reject.

    The *lower* end of the rise's interval has to clear the line. A point
    estimate is one number; a lower bound past the threshold says that even the
    most favourable reading of the two windows leaves the panel materially
    worse than its own earlier self, and that is evidence against the key
    rather than a shortage of evidence for it.
    """
    if not has_reference(report):
        return False
    return _flagged_are_strangers(report, policy) and bool(
        report.reference.rise_low >= policy.contamination_rise_warn
    )


def partly_contaminated(report, policy):
    """Whether the rise is large enough to flag, though not to reject.

    The point estimate of the rise alone decides here. `fail` also requires the
    interval's lower end to clear the line, and that is the right price there:
    telling a user their data is broken when it is not is a serious error.
    Flagging is not the same error. Being wrong means telling them to look;
    being right and silent means they ship a panel with a tenth of it
    mislinked. The two are not the same size and should not share a threshold.
    """
    if not has_reference(report):
        return False
    return (
        _flagged_are_strangers(report, policy)
        and report.reference.rise >= policy.contamination_rise_warn
    )


def measured_nothing(report) -> bool:
    """Whether no column in the panel keeps its shape within an entity.

    Distinct from a panel too short to measure: the columns were measured and
    every one of them moved as freely inside an entity as across the panel.
    Nothing here can check a key, and saying "insufficient evidence" reads as
    though the tool did not look. It looked, and there was nothing to find.
    """
    measurable = sum(1 for item in report.evidence_detail if np.isfinite(item.observed))
    return bool(measurable and report.evidence == 0)


def no_linkage(report, policy) -> bool:
    """Whether the linkage test failed to establish an advantage over chance.

    This cannot distinguish damaged keys from correctly keyed noise and is
    uncertainty, never evidence of damage.
    """
    linkage = getattr(report, "linkage", None)
    return bool(linkage is not None and linkage.measured and linkage.p >= policy.alpha)


def key_status(report, policy):
    """Status and reason for a key that reached the measurement stage.

    One route to `fail` starts here, and it is evidence *against* the key rather
    than a shortage of evidence for it: entities whose values jump between
    periods the way shuffled labels do. Everything else measured here is
    positive evidence, and too little of it is an absence of evidence rather
    than evidence of absence.
    """
    if contradicted_by_contamination(report, policy):
        return FAIL, ENTITY_DISCONTINUITY

    if too_few_columns(report, policy):
        return INCONCLUSIVE, INSUFFICIENT_EVIDENCE
    if measured_nothing(report):
        return INCONCLUSIVE, NO_WITHIN_ENTITY_CONTINUITY
    if no_linkage(report, policy) and not corroborated(report):
        return INCONCLUSIVE, NO_LINKAGE_INFORMATION
    supported_enough = (
        report.evidence_frac >= policy.pass_supported_fraction
        and report.evidence >= policy.pass_minimum_supported_columns
    )
    if partly_contaminated(report, policy):
        return WARN, PARTIAL_DISCONTINUITY
    # The exit/re-entry split check is measured and reported but does not drive
    # the verdict: it failed its preregistered gate on the one customer-shaped
    # panel (protocol 3.30.1), because on a churny panel the customers who leave
    # genuinely resemble the ones who arrive. report.split carries the result.
    if supported_enough:
        return (PASS, SUPPORTED) if corroborated(report) else (WARN, PERSISTENCE_ONLY)
    if report.evidence_frac >= policy.warn_supported_fraction:
        return WARN, WEAK_SUPPORT
    return INCONCLUSIVE, INSUFFICIENT_EVIDENCE


def counter_status(report):
    if report.counters:
        return WARN
    if report.n_columns_tested:
        return PASS
    return INCONCLUSIVE


def leakage_status(r2, policy):
    if r2 >= policy.deterministic_r2:
        return FAIL
    if r2 >= policy.reconstructible_r2:
        return WARN
    return PASS


def nonlinear_leakage_status(r2, policy, *, grouped):
    """Fail, warn or pass on held-out R² of the tree reconstruction.

    Without whole entities held out, a flexible model can score by
    recognising entities, so a row split can warn but not fail.
    """
    if r2 >= policy.nonlinear_deterministic_r2:
        return FAIL if grouped else WARN
    if r2 >= policy.nonlinear_reconstructible_r2:
        return WARN
    return PASS


def baseline_status(r2, policy):
    if r2 >= policy.moderate_persistence_r2:
        return WARN
    return PASS
