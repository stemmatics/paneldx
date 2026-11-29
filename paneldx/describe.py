"""Wording for verdicts and findings."""

from __future__ import annotations

from dataclasses import dataclass

from .classify import too_few_columns
from .status import (
    ANCHOR_MISLINKED,
    ANCHOR_VERIFIED,
    ENTITY_DISCONTINUITY,
    ENTITY_SPLIT_SUSPECTED,
    FAIL,
    INCONCLUSIVE,
    NO_LINKAGE_INFORMATION,
    NO_WITHIN_ENTITY_CONTINUITY,
    PARTIAL_DISCONTINUITY,
    PASS,
    PERSISTENCE_ONLY,
    PRIORITY,
    REVIEWED_HISTORY_MISMATCH,
    REVIEWED_PAIR_MISMATCH,
    WARN,
    Status,
)
from .verify import source_words


def _worst_declared(report) -> tuple[str, float, int]:
    """The declared column that broke worst, its rate and how many it affected."""
    column = max(report.declared_violations, key=lambda c: report.declared_violations[c])
    return (
        column,
        report.declared_violations[column],
        report.declared_violation_entities.get(column, 0),
    )


def _blocked_verdict(report, policy) -> str:
    """Word a report whose measurement never ran, from the facts it recorded."""
    if report.blocked_by == "no_complete_rows":
        return "no rows carry both a complete key and a period"

    if report.blocked_by == "duplicate_entity_period":
        return (
            f"contradicted - the key repeats within a period, in "
            f"{report.duplicate_rate:.1%} of entity-period cells"
        )

    if report.blocked_by == "declared_invariant_broken":
        column, rate, entities = _worst_declared(report)
        return (
            f"contradicted - {column!r} was declared invariant but changes within "
            f"{rate:.1%} of entities ({entities:,} of {report.n_entities:,})"
        )

    if report.blocked_by == "declared_monotone_broken":
        column, rate, steps = _worst_declared(report)
        return (
            f"contradicted - {column!r} was declared monotone but falls in "
            f"{rate:.1%} of within-entity steps ({steps:,} of {report.n_transitions:,})"
        )

    if report.blocked_by == "too_few_periods":
        return (
            f"{report.n_periods} period(s) in the data; entities can only be "
            "tracked across at least 2"
        )

    if report.blocked_by == "too_few_entities":
        return (
            f"too few entities to judge: {report.n_entities:,} observed in at least "
            f"{policy.minimum_periods_per_entity} periods, {policy.minimum_entities} needed"
        )

    if report.blocked_by == "too_few_transitions":
        return (
            f"too few within-entity transitions to judge: {report.n_transitions:,} "
            f"observed, {policy.minimum_steps} needed"
        )

    if report.blocked_by == "no_usable_columns":
        return "no evidence-bearing columns: everything outside the key and time column is constant"

    return "unknown"


def _status_phrase(report) -> str:
    if report.status == PASS:
        return "supported by the data"
    if report.reason == PERSISTENCE_ONLY:
        return f"weak - {report.evidence_frac:.0%} of usable columns persist within this key"
    return "weak - inspect manually"


def _passed_phrase(report) -> str:
    """What a `pass` may honestly be called.

    Never "supported by the data" on its own. Every check the tool can run
    compares an entity with its own past, so a key that was already wrong when
    the file began looks perfectly consistent: the wrong rows agree with the
    wrong rows. Where nothing independent was available to check against, the
    honest word is `not verified` - no contradiction was found, and nothing here
    can rule out damage that was there from the first period.
    """
    check = report.verification
    if check.independent:
        return f"checked against {source_words(check.checked_against)}"
    return (
        "not verified - no contradiction was found, but nothing here can rule out "
        "damage that was present from the first period; confirming about 20 entities "
        "you know are genuine would give this a reference to be checked against"
    )


def _reviewed_sentence(report) -> str:
    """The finding, when it is one of the named structural or reviewed ones."""
    if report.reason == NO_LINKAGE_INFORMATION:
        link = report.linkage
        return (
            f"the linkage check did not establish stronger linkage than random: the assigned next "
            f"row was the closest of {link.alternatives + 1} candidates {link.share:.0%} of "
            f"the time against {link.chance:.0%} by chance (p = {link.p:.2f}). A panel with "
            f"no structure can give the same result; this does not establish damage. "
            f"The result alone does not determine whether within-entity modelling is appropriate"
        )
    if report.reason == ENTITY_SPLIT_SUSPECTED:
        sp = report.split
        shown = ", ".join(f"{a}→{b} at {t}" for a, b, t in sp.pairs[:5])
        return (
            f"entities that leave are continued by entities that arrive under another "
            f"label, in {sp.periods_flagged} of {sp.periods_tested} periods tested, more "
            f"often than random pairs would ({len(sp.pairs)} suspected pairs, e.g. {shown}). "
            f"This is not a rejection: a customer leaving as another joins looks the same. "
            f"Look at the named pairs"
        )
    if report.reason == REVIEWED_HISTORY_MISMATCH:
        return (
            "your review established that at least one entity under this key is not "
            "one entity across its periods; that is a contradiction, not a suspicion"
        )
    if report.reason == REVIEWED_PAIR_MISMATCH:
        return (
            f"your review confirmed that at least one pair under this key describes "
            f"different entities ({_mismatch_count(report)}). That is direct evidence "
            f"against the key from a person who looked at the rows, and it is reported "
            f"as a warning rather than a rejection because it is your judgement rather "
            f"than a structural contradiction the tool established on its own"
        )
    return ""


def _mismatch_count(report) -> str:
    counts = getattr(report, "review_counts", {}) or {}
    seen = counts.get("different_pairs", 0)
    checked = seen + counts.get("same_pairs", 0) + counts.get("skipped", 0)
    return f"{seen} of {checked} reviewed pairs" if checked else f"{seen} reviewed pairs"


def _refusal_note(report) -> str:
    """Confirmations that were offered and could not be used, said out loud."""
    refusal = getattr(report, "review_refusal", "")
    return f". {refusal[0].upper()}{refusal[1:]}" if refusal else ""


def _review_note(report) -> str:
    """What the reviewer's answers did to the estimate, stated either way."""
    if not report.review_answered:
        return ""
    if report.reviewed is None:
        return (
            f"; you confirmed only {report.review_confirmed} of {report.review_answered} "
            f"reviewed entities as the same entity, so the estimate stands"
        )
    before = report.reviewed
    return (
        f"; you confirmed {report.review_confirmed} of {report.review_answered} flagged "
        f"entities are real, revising the estimate from {before.fraction:.0%} "
        f"({before.low:.0%}-{before.high:.0%}) to {report.contamination.fraction:.0%} "
        f"({report.contamination.low:.0%}-{report.contamination.high:.0%})"
    )


REFERENCE_WORDS = {
    "within_file": "this file's own earlier periods",
    "previous_run": "the level stored from the last run",
    "confirmed_entities": "the entities you confirmed",
}


def _contamination_sentence(estimate, reference=None) -> str:
    """The raw level and, where a reference exists, the rise that decides.

    Both numbers, always, and labelled. The raw level is not evidence on its
    own - a panel whose clean floor is a third is not a third broken - so the
    sentence says which number the verdict came from rather than leaving a
    reader to assume it was the big one.
    """
    listed = len(estimate.entities)
    tail = f"; the {listed} most likely are listed" if listed else ""
    raw = (
        f"an estimated {estimate.fraction:.0%} of entities show no continuity "
        f"between periods (95% interval {estimate.low:.0%}-{estimate.high:.0%})"
    )
    if reference is None or not reference.usable:
        why = f" ({reference.reason})" if reference is not None and reference.reason else ""
        return (
            f"{raw}{tail}. There is nothing to compare that against{why}, so no verdict "
            f"is drawn from it. Confirming about 20 entities you know are genuine would "
            f"give this file a reference of its own"
        )
    return (
        f"{raw}{tail}. Against {REFERENCE_WORDS.get(reference.source, reference.source)} "
        f"that is a rise of {reference.rise:+.0%} "
        f"(95% interval {reference.rise_low:+.0%} to {reference.rise_high:+.0%}), "
        f"and the rise is what the verdict rests on"
    )


def key_verdict(report, policy):
    """One sentence for a key report, whether or not it was measured.

    The facts come from `validate_key`; the wording is assembled here, so a
    caller reading `verdict` never sees a measurement that did not happen.
    """
    if not report.was_measured:
        return _blocked_verdict(report, policy)
    if report.fingerprint is not None:
        mark = report.fingerprint
        return (
            f"contradicted - this key is a row numbering: in all "
            f"{mark.n_periods} periods it reproduces the order of {mark.column!r}, "
            f"so it links a different entity every period"
        )
    if report.reason == ENTITY_DISCONTINUITY:
        return (
            f"contradicted - "
            f"{_contamination_sentence(report.contamination, report.reference)}"
            f"{_review_note(report)}"
        )
    if report.reason == PARTIAL_DISCONTINUITY:
        return (
            f"weak - {_contamination_sentence(report.contamination, report.reference)}, which is "
            f"short of a contradiction but too many to call the key supported"
            f"{_review_note(report)}"
        )
    if report.reviewed is not None and report.status in (PASS, WARN):
        return f"{_status_phrase(report)}{_review_note(report)}{_refusal_note(report)}"
    reviewed = _reviewed_sentence(report)
    if reviewed:
        return reviewed
    if report.status == PASS:
        return f"{_passed_phrase(report)}{_refusal_note(report)}"
    if report.reason == PERSISTENCE_ONLY:
        return (
            f"weak - {report.evidence_frac:.0%} of usable columns persist within "
            f"this key, but nothing here can be broken by a partly corrupted key; "
            f"declare an invariant or a counter to get a definite answer"
        )
    if report.status == WARN:
        return "weak - inspect manually"
    return _inconclusive_verdict(report, policy)


def anchored_verdict(report, status_before: str, reason_before: str, before: str) -> str:
    """The verdict when anchor lookups decided it, with what the data alone said.

    The earlier reading is kept in the sentence rather than dropped: a reader
    should see that the key passed every check on the file and was then
    contradicted by the issuing system, or that the file could not decide and
    the lookups did.
    """
    result = report.anchor
    if report.reason == ANCHOR_MISLINKED:
        return (
            f"contradicted - anchor lookups in the issuing system: {result.reason}. "
            f"Without the lookups the key read {status_before} ({reason_before})"
        )
    if report.reason == ANCHOR_VERIFIED:
        alone = _sentence(before)
        return (
            f"checked against anchor lookups in the issuing system: {result.reason}. "
            f"The data alone could not decide: {alone[:1].lower()}{alone[1:]}"
        )
    return before


def _inconclusive_verdict(report, policy) -> str:
    """Why nothing could be decided, in the terms of what was missing.

    Each of these is an absence of evidence rather than evidence of absence,
    and each says so, because "inconclusive" reads to most people as a soft no.
    """
    if too_few_columns(report, policy):
        return (
            f"INCONCLUSIVE - only {report.n_usable_cols} column(s) could be "
            f"tested, too few to decide; this is not evidence against the key"
        )
    if report.reason == NO_WITHIN_ENTITY_CONTINUITY:
        return (
            f"INCONCLUSIVE - no column in this panel keeps its shape within an "
            f"entity: all {report.n_usable_cols} move as freely inside one as "
            f"across the whole panel, so no key can be checked from continuity "
            f"here. That is a fact about the data, not about this key"
        )
    return (
        f"INCONCLUSIVE - too little is explained to support the key "
        f"({report.evidence_frac:.0%} of usable columns); this is not evidence against it"
    )


def leakage_verdict(status):
    if status == FAIL:
        return "Target is nearly deterministic under linear reconstruction."
    if status == WARN:
        return "Target is strongly linearly reconstructible from the supplied features."
    return "Linear reconstruction remained below the warning threshold."


def baseline_verdict(r2, policy):
    if r2 >= policy.strong_persistence_r2:
        share = policy.strong_persistence_r2
        return f"Carry-forward explains at least {share:.0%} of target variance."
    if r2 >= policy.moderate_persistence_r2:
        share = policy.moderate_persistence_r2
        return f"Carry-forward explains at least {share:.0%} of target variance."
    share = policy.moderate_persistence_r2
    return f"Carry-forward explains less than {share:.0%} of target variance."


@dataclass(frozen=True)
class Finding:
    """One audit finding."""

    code: str
    status: Status
    headline: str
    detail: str


_VERDICT_PREFIXES = ("contradicted - ", "INCONCLUSIVE - ", "invalid - ")


def _sentence(verdict: str) -> str:
    """Turn a verdict into a standalone sentence.

    Verdicts are written as fragments so they read well in a table, which is
    why they cannot be concatenated onto explanatory prose unchanged.
    """
    text = verdict
    for prefix in _VERDICT_PREFIXES:
        if text.startswith(prefix):
            text = text[len(prefix) :]
            break
    text = text[:1].upper() + text[1:]
    return text if text.endswith(".") else text + "."


def _positional_finding(key, name):
    """A key recognised as a within-period row numbering.

    Named separately from the other contradictions because the useful part is
    the column it was sorted on: that tells the user what happened rather than
    that something is wrong.
    """
    return Finding(
        code="key_positional",
        status=FAIL,
        headline=f"Entity key is a row numbering ({name})",
        detail=(
            f"Each period was sorted on {key.fingerprint.column!r} and the rows "
            f"numbered, so {name} links a different entity every period. Anything "
            f"built from within-entity change under this key is measuring the sort "
            f"order rather than the entity."
        ),
    )


def _passed_finding(key, name: str) -> Finding:
    """A key nothing contradicted, worded by what it was checked against.

    Never "supported" on its own. Every check here compares an entity with its
    own past, so a key that was already wrong when the file began agrees with
    itself and passes.
    """
    check = key.verification
    if key.reason == ANCHOR_VERIFIED:
        # The measurement did not decide, so there is no column share to quote.
        return Finding(
            code="key_checked_against",
            status=PASS,
            headline=f"Entity key checked against anchor lookups ({name})",
            detail=f"{_sentence(key.verdict)} That is what it was checked against; it is "
            f"not a claim that the key is correct in every respect.",
        )
    if check.independent:
        source = source_words(check.checked_against)
        return Finding(
            code="key_checked_against",
            status=PASS,
            headline=f"Entity key checked against {source} ({name})",
            detail=f"Explains {key.evidence_frac:.0%} of columns across "
            f"{key.n_entities:,} entities, and was compared with {source}. That is "
            f"what it was checked against; it is not a claim that the key is correct "
            f"in every respect.{_refusal_note(key)}",
        )
    return Finding(
        code="key_not_verified",
        status=PASS,
        headline=f"Entity key not verified ({name})",
        detail=f"No contradiction was found, and it explains "
        f"{key.evidence_frac:.0%} of columns across {key.n_entities:,} entities. But "
        f"nothing here can rule out damage that was present from the first period: "
        f"every check compares an entity with its own past, and a key that was "
        f"already wrong when the file began agrees with itself. Confirming about 20 "
        f"entities you know are genuine would give this something independent to be "
        f"checked against.{_refusal_note(key)}",
    )


def _key_finding(key, discovery_blocked):
    if key is None:
        if discovery_blocked:
            return Finding(
                code="discovery_inconclusive",
                status=INCONCLUSIVE,
                headline="Key discovery could not run",
                detail=discovery_blocked,
            )
        return Finding(
            code="key_missing",
            status=FAIL,
            headline="No usable entity key",
            detail="Nothing in this table behaves like an entity tracked over time.",
        )

    name = " + ".join(key.key)
    if key.status == INCONCLUSIVE:
        return Finding(
            code="key_inconclusive",
            status=INCONCLUSIVE,
            headline=f"Entity key could not be judged ({name})",
            detail=f"{_sentence(key.verdict)} Treat within-entity quantities as "
            "unverified rather than as wrong.",
        )
    if key.fingerprint is not None:
        return _positional_finding(key, name)
    if key.status == FAIL and key.reason == ANCHOR_MISLINKED:
        return Finding(
            code="key_contradicted",
            status=FAIL,
            headline=f"Entity key is contradicted by anchor lookups ({name})",
            detail=f"{_sentence(key.verdict)} Lags, differences, trajectories and grouped "
            "splits built on this key are unreliable.",
        )
    if key.status == FAIL:
        return Finding(
            code="key_contradicted",
            status=FAIL,
            headline=f"Entity key is contradicted by the data ({name})",
            detail=f"{_sentence(key.verdict)} Lags, differences, trajectories and grouped "
            "splits built on this key are unreliable.",
        )
    if key.status == WARN:
        return Finding(
            code="key_weak",
            status=WARN,
            headline=f"Entity key is only weakly supported ({name})",
            detail=f"Explains {key.evidence_frac:.0%} of columns. Inspect the "
            "listed invariants and counters before relying on it. "
            "Within-entity diagnostics are not run under a weak key "
            "unless allow_weak_key is set.",
        )
    if key.status == PASS:
        return _passed_finding(key, name)
    raise ValueError(f"unknown key status {key.status!r}")


def _leakage_finding(leakage, target):
    if leakage.status == FAIL:
        return Finding(
            code="leakage",
            status=FAIL,
            headline=f"Target '{target}' is reconstructible",
            detail=leakage.verdict,
        )
    if leakage.status == WARN:
        return Finding(
            code="leakage_suspect",
            status=WARN,
            headline=f"Target '{target}' is largely reconstructible",
            detail=leakage.verdict,
        )
    if leakage.status == INCONCLUSIVE:
        return Finding(
            code="leakage_inconclusive",
            status=INCONCLUSIVE,
            headline=f"Leakage test for '{target}' could not run",
            detail=leakage.verdict,
        )
    if leakage.status == PASS:
        return Finding(
            code="leakage_clean",
            status=PASS,
            headline=f"Target '{target}' is not linearly reconstructible",
            detail=leakage.verdict,
        )
    raise ValueError(f"unknown leakage status {leakage.status!r}")


def _baseline_finding(baseline, target):
    if baseline.status == INCONCLUSIVE:
        return Finding(
            code="baseline_inconclusive",
            status=INCONCLUSIVE,
            headline=f"Persistence baseline for '{target}' could not be scored",
            detail=baseline.verdict,
        )
    if baseline.status in (WARN, PASS):
        return Finding(
            code="baseline",
            status=baseline.status,
            headline=f"Carry-forward alone scores R2 {baseline.persistence_r2:.3f} on '{target}'",
            detail=baseline.verdict,
        )
    raise ValueError(f"unknown baseline status {baseline.status!r}")


def _counter_finding(counters):
    if counters.status == INCONCLUSIVE:
        return Finding(
            code="counters_inconclusive",
            status=INCONCLUSIVE,
            headline="Counter detection could not run",
            detail="No feature had enough within-entity history to test for cumulative behaviour.",
        )
    if counters.counters:
        return Finding(
            code="counters",
            status=WARN,
            headline=f"{len(counters.counters)} cumulative counter(s) among the features",
            detail="These columns rarely decrease within an entity, so targets "
            "derived from them can become strongly autocorrelated. Use "
            "per-period changes when the question concerns new activity.",
        )
    return None


def build_findings(result):
    out = [_key_finding(result.chosen, result.discovery_blocked)]
    if result.leakage is not None:
        out.append(_leakage_finding(result.leakage, result.target))
    if result.baseline is not None:
        out.append(_baseline_finding(result.baseline, result.target))
    if result.counters is not None:
        counter_finding = _counter_finding(result.counters)
        if counter_finding is not None:
            out.append(counter_finding)
    return tuple(sorted(out, key=lambda f: PRIORITY[f.status]))
