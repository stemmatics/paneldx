"""Entity-key validation and discovery."""

from __future__ import annotations

import dataclasses
from collections.abc import Sequence
from dataclasses import dataclass, field
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd

from . import sampling
from .active_anchor import FAIL as ANCHOR_FAIL
from .active_anchor import VERIFIED as ANCHOR_VERIFIED
from .active_anchor import AnchorResult
from .anchor import Anchor, check_anchor, load_anchor
from .breaks import DEFAULT_SETTINGS as DEFAULT_BREAK_SETTINGS
from .breaks import BreakScan, detect_breaks
from .classify import key_status
from .describe import anchored_verdict, key_verdict, pack_before
from .evidence import (
    ColumnEvidence,
    Contamination,
    Linkage,
    Reference,
    SplitCheck,
    column_evidence,
    confirmed_reference,
    entity_discontinuity,
    estimate_contamination,
    exit_reentry,
    linkage_information,
    reference_shape_refusal,
    within_file_reference,
)
from .fingerprints import Fingerprint, rekey_fingerprint
from .packs import PackReport, PackSpec, resolve_packs, run_packs
from .periods import period_positions, require_orderable_time
from .policy import DEFAULT_KEY_POLICY, KeyValidationPolicy
from .rank_lock import label_free_fingerprint
from .review import Review, load_review
from .sampling import Sample
from .status import (
    ANCHOR_MISLINKED,
    CHECKS_DID_NOT_RUN,
    DECLARED_INVARIANT_BROKEN,
    DECLARED_MONOTONE_BROKEN,
    DUPLICATE_ENTITY_PERIOD,
    ENTITY_BREAK_SUSPECTED,
    FAIL,
    INCONCLUSIVE,
    INSUFFICIENT_EVIDENCE,
    MEASURED,
    NOT_MEASURED,
    PACK_RULE_BROKEN,
    PACK_RULE_VIOLATED,
    PARTIAL_DISCONTINUITY,
    PASS,
    POSITIONAL_KEY_SUSPECTED,
    PRIORITY,
    REVIEWED_HISTORY_MISMATCH,
    REVIEWED_PAIR_MISMATCH,
    SKIPPED_CONTRADICTION,
    SKIPPED_INSUFFICIENT,
    WARN,
    Reason,
    Status,
)
from .status import ANCHOR_VERIFIED as ANCHOR_VERIFIED_REASON
from .verify import DAMAGE_REASONS, Verification, verification_of

# Blocking codes that mean the key was ruled out rather than unmeasurable.
_CONTRADICTIONS = frozenset(
    {
        "duplicate_entity_period",
        "declared_invariant_broken",
        "declared_monotone_broken",
        "positional_key_detected",
    }
)


@dataclass
class KeyReport:
    """Evidence for one candidate key."""

    key: tuple[str, ...]
    n_entities: int
    n_rows_covered: int
    coverage: float
    duplicate_rate: float
    # Entities carrying duplicates in enough periods to look merged.
    merged_entities: int = 0
    invariant_cols: list[str] = field(default_factory=list)
    monotone_cols: list[str] = field(default_factory=list)
    invariance_violation: float = np.nan
    monotonicity_violation: float = np.nan
    null_invariance_violation: float = np.nan
    null_monotonicity_violation: float = np.nan
    n_usable_cols: int = 0
    evidence: float = 0.0
    evidence_frac: float = 0.0
    # Per-column persistence, one entry per usable column, including the ones
    # that were skipped and why. The verdict reads only `supports`; this is
    # here so a user can see what each column actually did.
    evidence_detail: list[ColumnEvidence] = field(default_factory=list)
    supporting_cols: list[str] = field(default_factory=list)
    # Row identifiers (a row index or record number, see `row_index_columns`)
    # set aside before anything was measured. Not evidence: they follow the
    # file's sort order, which agrees with whatever key it was sorted by.
    row_index_columns: list[str] = field(default_factory=list)
    # What the measurement actually ran on, and what it set aside. The
    # structural checks above always see every row.
    sample: Sample = field(default_factory=Sample)
    # Share of entities whose values jump between periods the way shuffled
    # labels do. Deprecated in favour of `contamination` and kept one release:
    # a count past a threshold cannot tell a tenth of the labels swapped from a
    # correct key on a panel of restless entities, and the mixture below can.
    discontinuous_share: float = np.nan
    # The estimated share of entities linked to the wrong rows, with a 95%
    # bootstrap interval and the entities most likely responsible.
    contamination: Contamination = field(default_factory=Contamination)
    # The level this panel is compared against, and where it came from. Without
    # one the estimate above is reported and drives no verdict.
    reference: Reference = field(default_factory=lambda: Reference(False, "not attempted"))
    # Protocol 3.30.0. Whether the key links rows better than random assignment,
    # and whether leavers are continued by arrivers under another label.
    linkage: Linkage = field(default_factory=lambda: Linkage(False, reason="not measured"))
    split: SplitCheck = field(default_factory=lambda: SplitCheck(False, reason="not measured"))
    # What the verdict rests on, beside what the verdict is. `status` keeps its
    # four values so existing callers are unaffected; this says whether anything
    # independent was available to check against.
    verification: Verification = field(default_factory=lambda: Verification(CHECKS_DID_NOT_RUN))
    # Confirmations offered but not usable, in the caller's own words. Empty
    # when none were offered. Never left unsaid: a fallback the caller cannot
    # see is exactly the defect this records.
    review_refusal: str = ""
    # Answers by scope, so a report states them separately rather than pooling
    # a look at two rows with an externally established history.
    review_counts: dict = field(default_factory=dict)
    # The same estimate re-fitted after a person confirmed which flagged
    # entities are genuine, and how many they looked at. Both estimates are
    # always reported; a review never replaces the unreviewed number.
    reviewed: Contamination | None = None
    review_confirmed: int = 0
    review_answered: int = 0
    sampled_entities: int = 0
    # Set when the key was identified as a within-period row numbering. Names
    # the column it was sorted on, which is what tells the user what happened.
    fingerprint: Fingerprint | None = None
    n_transitions: int = 0
    n_periods: int = 0
    declared_invariant_cols: list[str] = field(default_factory=list)
    declared_monotone_cols: list[str] = field(default_factory=list)
    declared_violations: dict[str, float] = field(default_factory=dict)
    declared_violation_entities: dict[str, int] = field(default_factory=dict)
    # Whether the shuffled-reference measurement ran. A key contradicted by a
    # declared column is settled before measuring, so the evidence fields keep
    # their defaults and must not be read as "explained 0 of 0 columns".
    measurement: str = NOT_MEASURED
    blocked_by: str | None = None
    # Stage 2: IDs the user looked up in the system that issued them, scored by
    # exact tests. None when no anchor was given. Applied after everything else,
    # including when the measurement abstained: lookups need no estimator.
    anchor: AnchorResult | None = None
    # Domain packs (docs/domain-packs.md): what each asked-for pack matched and
    # what each of its rules found. None when no pack was asked for.
    packs: PackReport | None = None
    # What the key read before a pack rule changed its verdict, in words.
    pack_before: str = ""
    # The single-ID break scan, when the policy runs it (paneldx/breaks.py), and
    # what the key read before a suspected break turned it into a warning.
    breaks: BreakScan | None = None
    break_before: str = ""
    # What the key read before a rank lock alone turned it into a warning.
    rank_lock_before: str = ""
    status: Status = INCONCLUSIVE
    reason: Reason = INSUFFICIENT_EVIDENCE
    verdict: str = "unknown"

    @property
    def was_measured(self) -> bool:
        return self.measurement == MEASURED

    def __str__(self) -> str:  # pragma: no cover
        return "\n".join(
            [
                f"key: {' + '.join(self.key)}",
                f"  entities            {self.n_entities:,}  "
                f"(covering {self.coverage:.1%} of rows)",
                f"  duplicate cells     {self.duplicate_rate:.2%} of (entity, period) cells",
                f"  invariant columns   {len(self.invariant_cols)}"
                + (f"  {self.invariant_cols[:4]}" if self.invariant_cols else ""),
                f"  monotone columns    {len(self.monotone_cols)}"
                + (f"  {self.monotone_cols[:4]}" if self.monotone_cols else ""),
                f"  invariance breach   {self.invariance_violation:.3f}"
                f"   (shuffled: {self.null_invariance_violation:.3f})",
                f"  monotonicity breach {self.monotonicity_violation:.3f}"
                f"   (shuffled: {self.null_monotonicity_violation:.3f})",
                f"  columns supporting  {self.evidence:.0f} of {self.n_usable_cols}"
                f"  ({self.evidence_frac:.0%})"
                if self.was_measured
                else f"  measurement         skipped ({self.blocked_by})",
                *(
                    [
                        f"  set aside           {', '.join(map(str, self.row_index_columns))}"
                        " (row identifiers, not evidence)"
                    ]
                    if self.row_index_columns
                    else []
                ),
                f"  VERDICT             {self.verdict}",
                f"  reason              {self.reason}",
                *_anchor_lines(self.anchor),
                *_pack_lines(self.packs),
                *_break_lines(self.breaks),
            ]
        )


def _break_lines(scan: BreakScan | None) -> list[str]:
    """The break scan, for the text report. Nothing when it did not run."""
    if scan is None:
        return []
    if not scan.measured:
        return [f"  break scan          not run: {scan.reason}"]
    head = (
        f"  break scan          {len(scan.flagged)} of {scan.ids_scanned:,} IDs suspected "
        f"(q <= {scan.alpha:g})"
    )
    return [head] + [
        f"    {item.entity:<20} from {item.period}: "
        + ", ".join(f"{c.column} {c.before:.4g} -> {c.after:.4g}" for c in item.columns[:3])
        + f"  (q = {item.q_value:.2g})"
        for item in scan.flagged[:10]
    ]


def _anchor_lines(result: AnchorResult | None) -> list[str]:
    """The anchor, for the text report. Nothing when no anchor was given."""
    if result is None:
        return []
    low, high = result.approx_interval
    return [
        f"  anchor              {result.verdict}: {result.reason}",
        f"  anchor lookups      {result.asked} asked, {result.answered} answered, "
        f"{result.no_answers} not one entity",
        f"  anchor fail test    p = {result.fail_p_value:.3g} "
        f"(fails at {result.alpha:g} or less, "
        + (
            f"false-alarm rate {result.false_alarm:.0%}, miss rate {result.miss:.0%})"
            if result.rates_apart
            else f"source error {result.source_error:.0%})"
        ),
        f"  anchor upper bound  {result.verified_upper:.1%} mislinked at "
        f"{1 - result.alpha:.0%} ({result.uniform_no} of {result.uniform_asked} uniform "
        f"lookups not same or unanswered)",
        f"  anchor estimate     {result.theta_hat:.1%} mislinked "
        f"(approximate 95% interval {low:.1%}-{high:.1%}; not used for the verdict)",
    ]


def _pack_lines(packs: PackReport | None) -> list[str]:  # pragma: no cover
    """Each pack that ran, what it matched and what each rule that ran found."""
    if packs is None:
        return []
    lines = []
    for run in packs.runs:
        matched = ", ".join(f"{m.column}->{r}" for r, m in run.matches.items() if m.matched)
        lines.append(
            f"  pack {run.pack} v{run.version} ({run.applied}): {matched or 'no column matched'}"
        )
        ran = [r for r in run.results if r.outcome != "not_run"]
        for result in ran:
            lines.append(f"    {result.rule}: {result.summary()}")
        if len(ran) < len(run.results):
            lines.append(
                f"    {len(run.results) - len(ran)} rule(s) not run: their columns were not found"
            )
    return lines


def entity_key(df: pd.DataFrame, key: Sequence[str]) -> pd.Series:
    """Return integer codes for a compound entity key."""
    if not len(key):
        raise ValueError("entity key must name at least one column")
    return df.groupby(list(key), sort=False, dropna=False).ngroup()


# A column that holds one value almost everywhere is an amplifier, not a
# measurement. Persistence scales each column by its own standard deviation,
# and when a share s of rows carry the modal value that deviation is set by the
# 1 - s of rows that do not, so a step onto or off one of them is amplified by
# roughly 1 / (1 - s). At s = 0.99 that is a hundredfold. Past it the factor
# grows without bound, and a single anomalous observation decides an entity's
# entire score.
#
# Not hypothetical. The electricity panel carries `quarter_hours`, the number of
# readings behind each period. It is 96 every day except the 158 rows on
# 2011-01-01, where the source begins at 00:15 and holds 95. Two distinct
# values, a standard deviation of 0.0372, an amplification of 1/0.00138 = 723.
# Every meter alive on the first day scored 0.448 from that column alone while
# kwh and peak_kw contributed 0.00002 each; the panel split into "present on day
# one" and "not", and a documented-correct key came back `fail`.
#
# Little is given up by dropping such a column. One that reads the same 99% of
# the time says almost nothing about whether consecutive rows are the same
# entity. The 0.99 is the share already used for the same kind of degeneracy in
# fingerprints.identifier_like, carried over rather than chosen afresh.
NEAR_FLAT_SHARE = 0.99


def near_flat(values: pd.Series, share: float = NEAR_FLAT_SHARE) -> bool:
    """Whether a single value covers `share` or more of the column's known rows."""
    present = values.dropna()
    if present.empty:
        return True
    return bool(present.value_counts().iloc[0] / len(present) >= share)


# A row identifier (R's `rownames`, an observation or record number) is not
# evidence about which rows belong to one entity. A file is usually sorted by
# its key and then by time, so the row number rises by one inside every entity
# and sits next to the entity's previous row: it persists and only rises, and it
# agrees with whatever key the file was sorted by, right or wrong. On the raw
# Snmesp file it was one of seven supporting columns and turned
# `warn / persistence_only` into `pass / supported`
# (validation/results/experiments/row_index/).
#
# Recognised by a property of the whole column, never of the key or the row
# order: values all distinct across the frame, on one arithmetic progression,
# filling at least ROW_INDEX_FILL of it, and present on at least that share of
# the rows. Not fingerprints.identifier_like, which also matches an age rising
# by one each period, and an age is a measurement of the person.
#
# A half is wider than "a few deleted rows", deliberately. Filtering a raw file
# to some years keeps a row index that still tracks the sort key. And inside a
# panel only row-level columns can be all distinct: n independent values on a
# progression of 2n points are all distinct with probability at most
# exp(-(n - 1) / 4), 6e-5 at the 40 rows of the smallest panel measured. Every
# row index on the local panels is complete, so they cannot tell 0.5 from 0.9.
ROW_INDEX_FILL = 0.5
# Distance from the progression, in steps, still read as on it. A numerical
# guard: a rescaled index rounds to about 1e-11 of a step (tests/metamorphic,
# relation 5), and a column off the progression misses by a sizeable fraction.
ROW_INDEX_LATTICE_TOLERANCE = 1e-6


def _is_row_identifier(values: pd.Series, n_rows: int) -> bool:
    """Whether a column's values are a row index in any unit and any row order."""
    if not pd.api.types.is_numeric_dtype(values) or pd.api.types.is_bool_dtype(values):
        return False
    present = np.sort(values.dropna().to_numpy(dtype="float64"))
    present = present[np.isfinite(present)]
    n = len(present)
    if n < 3 or n < ROW_INDEX_FILL * n_rows:
        return False
    gaps = np.diff(present)
    if not (gaps > 0).all():
        return False
    step = float(gaps.min())
    positions = (present - present[0]) / step
    # Fill first: a continuous column's smallest gap is tiny, so its span in
    # steps is huge, and past 2**53 every position would look integral.
    if n / (positions[-1] + 1) < ROW_INDEX_FILL:
        return False
    return bool((np.abs(positions - np.round(positions)) <= ROW_INDEX_LATTICE_TOLERANCE).all())


def row_index_columns(frame: pd.DataFrame, skip: Sequence[str] = ()) -> list[str]:
    """Columns that number rows rather than measure entities, in frame order.

    Numeric, all distinct, on one arithmetic progression (consecutive integers
    in any unit and step), filling at least `ROW_INDEX_FILL` of it and present on
    at least that share of rows. Neither the row order nor any key is read, so a
    shuffled file gives the same answer. Columns in `skip` are never returned.
    """
    skipped = set(skip)
    return [
        column
        for column in frame.columns
        if column not in skipped and _is_row_identifier(frame[column], len(frame))
    ]


def _usable_columns(df, key, time_col):
    skip = set(key) | {time_col}
    return [
        c
        for c in df.columns
        if c not in skip and df[c].nunique(dropna=False) > 1 and not near_flat(df[c])
    ]


def _invariance_rates(df, entity, cols):
    grouped = df.groupby(entity, sort=False)
    return {c: float((grouped[c].nunique(dropna=False) > 1).mean()) for c in cols}


def _monotonicity_rates(df, entity, time, cols, min_steps):
    order = np.lexsort((time.to_numpy(), entity.to_numpy()))
    ent, tim = entity.to_numpy()[order], time.to_numpy()[order]
    # Repeated observations of one period are not steps in time.
    same_entity = (ent[1:] == ent[:-1]) & (tim[1:] != tim[:-1])
    if not same_entity.any():
        return {}

    rates = {}
    for c in cols:
        if not pd.api.types.is_numeric_dtype(df[c]):
            continue
        v = df[c].to_numpy(dtype="float64", na_value=np.nan)[order]
        if np.nanmin(v) < 0:
            continue
        step = np.diff(v)
        valid = same_entity & np.isfinite(step)
        if valid.sum() < min_steps:
            continue
        if (step[valid] != 0).mean() < 0.5:
            continue
        rates[c] = float((step[valid] < 0).mean())
    return rates


def _shuffled_entity(entity, time, rng):
    # Shuffling within each period keeps the panel's shape and breaks row correspondence.
    out = entity.copy()
    for _, idx in time.groupby(time, sort=False).groups.items():
        vals = entity.loc[idx].to_numpy().copy()
        rng.shuffle(vals)
        out.loc[idx] = vals
    return out


def _mean_rate(dicts, col):
    vals = [d[col] for d in dicts if col in d]
    return float(np.mean(vals)) if vals else np.nan


def _measure(report, work, entity, time, cols, policy, n_shuffles, random_state):
    """Measure every route to support, and record which columns took one.

    Three routes, any one of which is enough: a column that does not change
    within an entity, one that only rises, and one whose value simply stays
    closer to the same entity's previous value than to another entity's. The
    third is persistence, and it is the route that works on a panel where
    nothing is constant and nothing only rises.
    """
    inv = _invariance_rates(work, entity, cols)
    mono = _monotonicity_rates(work, entity, time, cols, policy.minimum_steps)

    rng = np.random.default_rng(random_state)
    null_inv, null_mono = [], []
    for _ in range(n_shuffles):
        shuffled = _shuffled_entity(entity, time, rng)
        null_inv.append(_invariance_rates(work, shuffled, cols))
        null_mono.append(_monotonicity_rates(work, shuffled, time, cols, policy.minimum_steps))

    inv_tol, mono_tol = policy.invariant_violation_rate, policy.monotone_violation_rate
    report.invariant_cols = [
        c for c, rate in inv.items() if rate <= inv_tol and _mean_rate(null_inv, c) > inv_tol * 2
    ]
    report.monotone_cols = [
        c
        for c, rate in mono.items()
        if rate <= mono_tol and _mean_rate(null_mono, c) > mono_tol * 2
    ]

    null_inv_rates = [v for d in null_inv for v in d.values()]
    null_mono_rates = [v for d in null_mono for v in d.values()]
    report.invariance_violation = float(np.mean(list(inv.values()))) if inv else np.nan
    report.monotonicity_violation = float(np.mean(list(mono.values()))) if mono else np.nan
    report.null_invariance_violation = float(np.mean(null_inv_rates)) if null_inv_rates else np.nan
    report.null_monotonicity_violation = (
        float(np.mean(null_mono_rates)) if null_mono_rates else np.nan
    )

    report.discontinuous_share = entity_discontinuity(
        work, entity, time, cols, random_state=random_state
    )
    report.contamination = estimate_contamination(
        work, entity, time, cols, random_state=random_state
    )
    # The fit works in entity codes; a reader needs the key they typed. Left as
    # codes, `paneldx review` matched integers against a state name column and
    # offered nothing to review, and on an integer-keyed panel it offered the
    # wrong entities entirely.
    report.contamination.entities = _labels_for(work, entity, report.key, report.contamination)
    # The panel's own earlier periods, where its shape allows. Cheapest of the
    # three reference sources and the only one available on a first run.
    report.reference = within_file_reference(work, entity, time, cols, random_state=random_state)
    report.linkage = linkage_information(
        work,
        entity,
        time,
        cols,
        alternatives=policy.linkage_alternatives,
        random_state=random_state,
    )
    report.split = exit_reentry(
        work, entity, time, cols, alpha=policy.alpha, random_state=random_state
    )
    report.evidence_detail = column_evidence(
        work, entity, time, cols, alpha=policy.alpha, random_state=random_state
    )
    persistent = {item.column for item in report.evidence_detail if item.supports}

    report.n_usable_cols = len(cols)
    explained = set(report.invariant_cols) | set(report.monotone_cols) | persistent
    report.evidence = float(len(explained))
    report.evidence_frac = report.evidence / len(cols)
    report.supporting_cols = sorted(explained)


def _labels_for(work, entity, key, contamination) -> list:
    """Turn flagged entity codes back into the key values the caller supplied.

    The per-entity stranger probabilities are re-keyed the same way, so an
    anchor can target IDs by the values the user will look up. They are only
    kept when something was flagged: with no suspect there is nothing to target.
    """
    if not len(contamination.entities):
        contamination.stranger_probability = {}
        return []
    labels = (
        work[list(key)].astype(str).agg("|".join, axis=1)
        if len(key) > 1
        else work[key[0]].astype(str)
    )
    by_code = dict(zip(entity.to_numpy(), labels.to_numpy(), strict=True))
    contamination.stranger_probability = {
        by_code[code]: value
        for code, value in contamination.stranger_probability.items()
        if code in by_code
    }
    return [by_code[code] for code in contamination.entities if code in by_code]


def _declared_monotone_rates(df, entity, time, cols):
    """Decrease rate for columns the caller asserted only ever rise.

    Unlike discovery, nothing is filtered out here. The caller has stated the
    column is a counter, so a column that barely moves, or that dips below
    zero, is still held to that claim.
    """
    order = np.lexsort((time.to_numpy(), entity.to_numpy()))
    ent, tim = entity.to_numpy()[order], time.to_numpy()[order]
    adjacent = (ent[1:] == ent[:-1]) & (tim[1:] != tim[:-1])

    rates = {}
    for c in cols:
        v = pd.to_numeric(df[c], errors="coerce").to_numpy(dtype="float64")[order]
        step = np.diff(v)
        valid = adjacent & np.isfinite(step)
        rates[c] = float((step[valid] < 0).mean()) if valid.any() else 0.0
    return rates


def _count_transitions(entity, time) -> int:
    """Adjacent within-entity observations in different periods."""
    if not len(entity):
        return 0
    order = np.lexsort((time.to_numpy(), entity.to_numpy()))
    ent, tim = entity.to_numpy()[order], time.to_numpy()[order]
    if len(ent) < 2:
        return 0
    return int(((ent[1:] == ent[:-1]) & (tim[1:] != tim[:-1])).sum())


def _declared(name, columns, key, time_col, df) -> list[str]:
    if columns is None:
        return []
    named: list[str] = [columns] if isinstance(columns, str) else [str(c) for c in columns]
    missing = [c for c in named if c not in df.columns]
    if missing:
        raise KeyError(f"{name} columns not in frame: {missing}")
    overlap = [c for c in named if c in {*key, time_col}]
    if overlap:
        raise ValueError(f"{name} columns cannot be part of the key or the time column: {overlap}")
    return named


def _declarations(df, key, time_col, invariant_cols, monotone_cols):
    """Normalise and check the caller's declared columns."""
    invariant = _declared("invariant", invariant_cols, key, time_col, df)
    monotone = _declared("monotone", monotone_cols, key, time_col, df)
    non_numeric = [c for c in monotone if not pd.api.types.is_numeric_dtype(df[c])]
    if non_numeric:
        raise ValueError(f"monotone columns must be numeric: {non_numeric}")
    return invariant, monotone


def _prepare(df, key, time_col, policy):
    """Drop unplaceable rows, then entities seen in too few periods.

    Returns the working frame, its entity codes and periods, the period count,
    the duplicate entity-period rate and the number of cells. Rows without an
    entity or period cannot be placed at all; a fresh index keeps label
    selection exact under a non-unique input index.
    """
    work = df.dropna(subset=[*key, time_col]).reset_index(drop=True)
    entity = entity_key(work, key)
    time = work[time_col]
    n_periods = int(time.nunique())

    per_period = work.groupby([entity, time], sort=False).size()
    duplicate_rate = float((per_period > 1).mean()) if len(per_period) else 1.0
    # How many entities carry *conflicts* in enough periods to look like a
    # merged history rather than a slip (3.30.7). A duplicated cell whose rows
    # are identical is a copy; one whose rows differ holds two observations of
    # one entity in one period, which is what a merge leaves behind.
    distinct = work.assign(_entity=entity.to_numpy()).drop_duplicates()
    distinct_per_cell = distinct.groupby(["_entity", time_col], sort=False).size()
    conflicting_periods = (distinct_per_cell > 1).groupby(level=0).sum()
    merged = int((conflicting_periods >= policy.merge_periods).sum())

    counts = entity.value_counts()
    mask = entity.isin(counts[counts >= policy.minimum_periods_per_entity].index)
    return work[mask], entity[mask], time[mask], n_periods, duplicate_rate, len(per_period), merged


def _insufficient(report, policy, n_periods) -> str | None:
    """Which minimum the panel misses, or None if it misses none.

    Returns a code rather than a sentence: the numbers behind it are already on
    the report, and the wording belongs in describe.py.
    """
    report.n_periods = n_periods
    if n_periods < 2:
        return "too_few_periods"
    if report.n_entities < policy.minimum_entities:
        return "too_few_entities"
    if report.n_transitions < policy.minimum_steps:
        return "too_few_transitions"
    return None


def _skip(report: KeyReport, blocked_by: str, policy) -> KeyReport:
    """Record why the measurement did not run, then word the report."""
    report.measurement = (
        SKIPPED_CONTRADICTION if blocked_by in _CONTRADICTIONS else SKIPPED_INSUFFICIENT
    )
    report.blocked_by = blocked_by
    # Name the condition rather than saying nothing was attempted. A panel whose
    # measurement never ran still has a shape, and the shape is usually why.
    report.reference = reference_shape_refusal(report.n_entities, report.n_periods) or Reference(
        False, "the measurement did not run"
    )
    report.verification = verification_of(report.status, report.reference, reason=report.reason)
    report.verdict = key_verdict(report, policy)
    return report


def _contradicted(report, work, entity, time, policy) -> str | None:
    """Test the caller's declared columns, recording what broke and by how much.

    Returns the blocking code, or None. Only facts are written here; the
    sentence is composed in describe.py from those facts.
    """
    if report.declared_invariant_cols:
        broken = {
            c: rate
            for c, rate in _invariance_rates(work, entity, report.declared_invariant_cols).items()
            if rate > policy.invariant_violation_rate
        }
        if broken:
            report.status, report.reason = FAIL, DECLARED_INVARIANT_BROKEN
            report.declared_violations = broken
            report.declared_violation_entities = {
                c: round(rate * report.n_entities) for c, rate in broken.items()
            }
            return "declared_invariant_broken"

    if report.declared_monotone_cols:
        rates = _declared_monotone_rates(work, entity, time, report.declared_monotone_cols)
        broken = {c: rate for c, rate in rates.items() if rate > policy.monotone_violation_rate}
        if broken:
            report.status, report.reason = FAIL, DECLARED_MONOTONE_BROKEN
            report.declared_violations = broken
            report.declared_violation_entities = {
                c: round(rate * report.n_transitions) for c, rate in broken.items()
            }
            return "declared_monotone_broken"
    return None


def validate_key(
    df: pd.DataFrame,
    key: str | Sequence[str],
    time_col: str,
    *,
    invariant_cols: str | Sequence[str] | None = None,
    monotone_cols: str | Sequence[str] | None = None,
    policy: KeyValidationPolicy = DEFAULT_KEY_POLICY,
    n_shuffles: int = 3,
    random_state: int = 0,
    review: str | Path | Review | None = None,
    anchor: str | Path | Anchor | None = None,
    packs: PackSpec = None,
    pack_map: dict[str, str] | None = None,
) -> KeyReport:
    """Evaluate whether a candidate key supports longitudinal linkage.

    `packs` names domain packs to apply (`"hospital"`, `["lab", "hospital"]`, a
    `paneldx.packs.Pack`, or `"auto"` for the confident suggestions); none run
    unless asked. `pack_map` maps columns to roles where names do not
    (`{"dob": "birth_date"}`). A pack rule broken above its warning line makes
    the key `warn / pack_rule_violated`; only a rule with a natural rate
    measured on development data, broken well above it, makes it
    `fail / pack_rule_broken`. See docs/domain-packs.md and `_pack_verdict`.

    `anchor` is a design file written by `paneldx anchor` (its filled lookup
    sheet is read from beside it), or the `Anchor` that `paneldx.anchor`
    loads: IDs the user looked up in the system that issued them. It is refused
    when drawn under another key, period column or set of IDs. Its exact tests
    are applied last, whether or not the measurement ran: a `fail` fails the
    key, a `verified` is named as what the verdict was checked against. See
    `_anchor_verdict` for the rules.

    `review` is a file written by `paneldx review`, or the Review it holds: a
    person's answers on the entities the estimate was least sure about. When
    most of the reviewed entities were confirmed genuine, the contamination
    estimate is re-fitted with those entities held in the real component and
    the verdict is re-read from it. The unreviewed estimate stays on the report
    beside it.

    `invariant_cols` and `monotone_cols` are domain knowledge, not hints. A
    declared invariant that changes within an entity, or a declared counter
    that falls, contradicts the key outright, and those are the only routes to
    `fail` besides duplicate entity-period cells. Everything else measured here
    is positive evidence, and a shortage of it means the data could not decide.
    """
    key = (key,) if isinstance(key, str) else tuple(key)
    missing = [c for c in (*key, time_col) if c not in df.columns]
    if missing:
        raise KeyError(f"columns not in frame: {missing}")
    if n_shuffles < 1:
        raise ValueError("n_shuffles must be at least 1")
    require_orderable_time(df, time_col)

    declared_invariant, declared_monotone = _declarations(
        df, key, time_col, invariant_cols, monotone_cols
    )
    # Checked before the measurement, so a mismatched anchor costs nothing.
    lookups = _anchor_of(anchor, df, key, time_col) if anchor is not None else None
    # The packs too: they read only the rows, and a bad --pack-map should fail
    # before a measurement it cannot use has been paid for.
    pack_report = (
        _run_packs_for(df, key, time_col, packs, pack_map, policy) if packs is not None else None
    )
    # Row identifiers leave the frame before anything reads its columns, so a
    # raw file is measured exactly as it would be without them. A declared
    # column is the caller's knowledge and is never set aside.
    row_index = row_index_columns(
        df, skip=(*key, time_col, *declared_invariant, *declared_monotone)
    )
    report = _validated(
        df.drop(columns=row_index) if row_index else df,
        key,
        time_col,
        declared_invariant,
        declared_monotone,
        policy,
        n_shuffles,
        random_state,
        review,
    )
    report.row_index_columns = row_index
    if pack_report is not None:
        _pack_verdict(report, pack_report, policy)
    if lookups is not None:
        _anchor_verdict(report, lookups.score(), policy)
    return report


def apply_packs(
    report: KeyReport,
    df: pd.DataFrame,
    time_col: str,
    packs: PackSpec,
    *,
    pack_map: dict[str, str] | None = None,
    policy: KeyValidationPolicy = DEFAULT_KEY_POLICY,
) -> KeyReport:
    """Run the asked-for packs on a finished report and apply their verdict."""
    result = _run_packs_for(df, report.key, time_col, packs, pack_map, policy)
    _pack_verdict(report, result, policy)
    return report


def _run_packs_for(df, key, time_col, packs, pack_map, policy) -> PackReport:
    chosen, applied = resolve_packs(packs, df, key, time_col)
    return run_packs(df, key, time_col, chosen, pack_map=pack_map, policy=policy, applied=applied)


def _pack_verdict(report: KeyReport, packs: PackReport, policy) -> None:
    """What the pack rules do to the verdict.

    - A key-dependent rule at `contradiction` fails the key, `pack_rule_broken`.
    - Otherwise one at `warning` makes it `warn / pack_rule_violated`, from
      `pass`, `inconclusive` or a `warn` that names no damage; a `warn` that
      already names damage keeps its own reason.
    - An existing `fail` stands: a duplicate cell, a declared column or a row
      numbering is the more specific finding. The pack results are still on
      the report beside it.

    Rules that hold add nothing: a curated rule that is not broken is not
    evidence the key is right, and the measurement already counts any column
    that does not change within an entity.
    """
    report.packs = packs
    if report.status == FAIL:
        return
    if packs.contradictions:
        status, reason = FAIL, PACK_RULE_BROKEN
    elif packs.warnings and not (report.status == WARN and report.reason in DAMAGE_REASONS):
        status, reason = WARN, PACK_RULE_VIOLATED
    else:
        return
    report.pack_before = pack_before(report)
    report.status, report.reason = status, reason
    report.verification = verification_of(
        report.status, report.reference, report.review_refusal, report.reason
    )
    report.verdict = key_verdict(report, policy)


def _validated(
    df,
    key,
    time_col,
    declared_invariant,
    declared_monotone,
    policy,
    n_shuffles,
    random_state,
    review,
) -> KeyReport:
    """Every check `validate_key` runs on the data itself, without the anchor."""
    work, entity, time, n_periods, duplicate_rate, n_cells, merged = _prepare(
        df, key, time_col, policy
    )

    report = KeyReport(
        key=key,
        n_entities=int(entity.nunique()),
        n_rows_covered=len(work),
        coverage=float(len(work) / max(len(df), 1)),
        duplicate_rate=duplicate_rate,
        n_transitions=_count_transitions(entity, time),
        declared_invariant_cols=list(declared_invariant),
        declared_monotone_cols=list(declared_monotone),
    )

    # A structural contradiction: one entity cannot hold two values in one period.
    if not n_cells:
        return _skip(report, "no_complete_rows", policy)
    # Either too many duplicate cells overall, or duplicates concentrated the
    # way a merge concentrates them - whole histories doubled up in a few
    # entities - which the overall rate can hide on a large panel.
    if duplicate_rate > policy.duplicate_cell_rate or merged >= policy.merge_entities:
        report.status, report.reason = FAIL, DUPLICATE_ENTITY_PERIOD
        report.merged_entities = merged
        return _skip(report, "duplicate_entity_period", policy)

    # Declared knowledge first: the caller stated the rule, so the report should
    # name the rule they stated rather than a mechanism they did not ask about.
    contradiction = _contradicted(report, work, entity, time, policy)
    if contradiction is not None:
        return _skip(report, contradiction, policy)

    # Then the fingerprint, still ahead of the sufficiency gate, because a row
    # numbering is a structural fact like a duplicate cell rather than a rate
    # that needs entities to estimate. Three development panels hold fewer than
    # twenty entities and can never be judged on evidence; that their key is a
    # rank of a column is still plain to see.
    cols = _usable_columns(work, key, time_col)

    report.breaks = _scan_breaks(work, key, time_col, policy, random_state)
    # Positions on the period axis, taken before anything is cut away. What
    # follows asks whether two rows are one period apart, and after sampling
    # the raw dates either side of a window boundary say nothing about that.
    time = period_positions(time)
    report = _sampled_checks(
        report, work, entity, time, cols, n_periods, policy, n_shuffles, random_state, review
    )
    return _break_verdict(_rank_lock_verdict(report, policy), policy)


def _scan_breaks(work, key, time_col, policy, random_state) -> BreakScan | None:
    """The single-ID break scan at the policy's alpha, or None when the policy is off."""
    if not policy.break_scan:
        return None
    settings = dataclasses.replace(
        DEFAULT_BREAK_SETTINGS,
        alpha=policy.break_alpha,
        cells=policy.break_sample_cells,
        entities=policy.break_sample_entities,
    )
    return detect_breaks(work, key, time_col, settings=settings, random_state=random_state)


def _rank_lock_verdict(report: KeyReport, policy) -> KeyReport:
    """Turn a rank lock into a warning, where nothing worse stands.

    From `pass`, `inconclusive`, or a `warn` that names no damage. A `fail`
    keeps its own reason, and so does a warn that already names damage: the
    lock is still reported beside it. Never `fail`: see
    paneldx.status.POSITIONAL_KEY_SUSPECTED.
    """
    mark = report.fingerprint
    if mark is None or report.status == FAIL:
        return report
    if report.status == WARN and report.reason in DAMAGE_REASONS:
        return report
    report.rank_lock_before = f"{report.status} ({report.reason})"
    report.status, report.reason = WARN, POSITIONAL_KEY_SUSPECTED
    report.verification = verification_of(
        report.status, report.reference, report.review_refusal, report.reason
    )
    report.verdict = key_verdict(report, policy)
    return report


def _break_verdict(report: KeyReport, policy) -> KeyReport:
    """Turn a suspected single-ID break into a warning, where nothing worse stands.

    From `pass`, `inconclusive`, or a `warn` that names no damage. A `fail`
    keeps its own reason, and so does a warn that already names damage (a
    measured rise, a reviewed mismatch): the scan is still reported beside it.
    Never `fail`: see paneldx.status.ENTITY_BREAK_SUSPECTED.
    """
    scan = report.breaks
    if scan is None or not scan.suspected or report.status == FAIL:
        return report
    if report.status == WARN and report.reason in DAMAGE_REASONS:
        return report
    report.break_before = f"{report.status} ({report.reason})"
    report.status, report.reason = WARN, ENTITY_BREAK_SUSPECTED
    report.verification = verification_of(
        report.status, report.reference, report.review_refusal, report.reason
    )
    report.verdict = key_verdict(report, policy)
    return report


def _sampled_checks(
    report: KeyReport,
    work,
    entity,
    time,
    cols,
    n_periods,
    policy,
    n_shuffles,
    random_state,
    review,
) -> KeyReport:
    """The fingerprint, the sufficiency gate and the measurement, on a sample.

    Sampled from here down. The structural checks before this ran on the whole
    panel, because a duplicate cell anywhere contradicts the key. What follows
    reads rates and orderings, which a large sample already pins down: a key
    that is a rank of a column is still that rank on any subset of the rows, and
    a column determined by the key is still determined by it.
    """
    work, entity, time, report.sample = sampling.take(
        work,
        entity,
        time,
        max_cells=policy.sample_cells,
        max_entities=policy.sample_entities,
        minimum_periods=policy.sample_minimum_periods,
        random_state=random_state,
    )
    report.sampled_entities = report.sample.entities

    cols = _fingerprints(report, work, time, cols)

    blocked = _insufficient(report, policy, n_periods)
    if blocked is not None:
        return _skip(report, blocked, policy)

    if not cols:
        return _skip(report, "no_usable_columns", policy)

    _measure(report, work, entity, time, cols, policy, n_shuffles, random_state)
    report.measurement = MEASURED
    if review is not None:
        _apply_review(report, work, entity, time, cols, random_state, _review_of(review))
    report.status, report.reason = key_status(report, policy)
    if review is not None:
        _review_verdict(report, _review_of(review))
    report.verification = verification_of(
        report.status, report.reference, report.review_refusal, report.reason
    )
    report.verdict = key_verdict(report, policy)
    return report


def _fingerprints(report: KeyReport, work, time, cols: list[str]) -> list[str]:
    """Set `report.fingerprint`; the columns left to measure.

    Two fingerprints of a row numbering: the labels reproduce a column's order
    in every period, or (reading no labels) every ID keeps one rank on it. A
    correct key whose entities never cross on that column shows both, numbered
    in that order or not, so neither is a contradiction (0.7.1; through 0.7.0
    the label order failed the key, a false rejection the publication review
    reproduced). The key is measured on the other columns and the fingerprint
    is applied afterwards as a warning (`_rank_lock_verdict`): a renumbered key
    still fails when the measurement contradicts it. The column is left out
    because under a numbering it persists perfectly and would corroborate the
    key it is suspected of manufacturing.
    """
    report.fingerprint = rekey_fingerprint(work, report.key, time, cols)
    if report.fingerprint is None:
        report.fingerprint = label_free_fingerprint(work, report.key, time, cols)
    if report.fingerprint is None:
        return cols
    return [c for c in cols if c != report.fingerprint.column]


def _anchor_of(anchor: str | Path | Anchor, df, key, time_col) -> Anchor:
    loaded = anchor if isinstance(anchor, Anchor) else load_anchor(Path(anchor))
    check_anchor(loaded, df, key, time_col)
    return loaded


def _anchor_verdict(report: KeyReport, result: AnchorResult, policy) -> None:
    """Apply the anchor's exact tests to a finished report.

    Last, after the measurement and any review, so `key_status` cannot
    overwrite it, and on every path - including a measurement that abstained,
    because the lookups need nothing from the estimator.

    - `fail`: the lookups contradict the key. It becomes `fail /
      anchor_mislinked` from pass, warn or inconclusive. An existing `fail`
      keeps its own reason: a structural contradiction is the more specific
      finding, and the anchor is still reported beside it.
    - `verified`: anchor lookups become a source the verdict was checked
      against. The status is left as it is, with one exception. A structural
      `fail` stands, since a duplicate cell or a broken invariant is a fact
      about these rows that a sample of IDs cannot overrule. A `warn` naming
      damage stands too, still `damage_suspected`: the bound says fewer than
      `verify_share` of IDs are mislinked, which is compatible with the damage
      the measurement saw, so the warning is kept and the anchor recorded
      beside it rather than allowed to cancel it. The exception is
      `inconclusive`, which means no verdict could be reached; the lookups
      reached one, so it becomes `pass / anchor_verified`, checked against
      them, with the measurement's own reason kept in the verdict sentence.
    - `inconclusive`: nothing changes; the result is reported with its reason.
    """
    report.anchor = result
    before = report.verdict
    if result.verdict == ANCHOR_FAIL and report.status != FAIL:
        status_before, reason_before = report.status, report.reason
        report.status, report.reason = FAIL, ANCHOR_MISLINKED
        report.verdict = anchored_verdict(report, status_before, reason_before, before)
    elif result.verdict == ANCHOR_VERIFIED and report.status == INCONCLUSIVE:
        status_before, reason_before = report.status, report.reason
        report.status, report.reason = PASS, ANCHOR_VERIFIED_REASON
        report.verdict = anchored_verdict(report, status_before, reason_before, before)
    report.verification = verification_of(
        report.status,
        report.reference,
        report.review_refusal,
        report.reason,
        anchor=result.verdict,
    )
    if report.reason not in (ANCHOR_MISLINKED, ANCHOR_VERIFIED_REASON):
        # The sentence names what the verdict was checked against, so it is
        # re-worded now the lookups are part of that.
        report.verdict = key_verdict(report, policy)


def _pair_mismatch_is_the_news(report) -> bool:
    """Whether a reviewed mismatch is the most useful thing to report.

    Not when the key is already contradicted, and not when the measurement has
    already found damage of its own: `partial_discontinuity` names a rate, which
    says more than one reviewed pair does.
    """
    return PRIORITY[report.status] >= PRIORITY[WARN] and report.reason != PARTIAL_DISCONTINUITY


def _review_verdict(report, review: Review) -> None:
    """What the reviewer found against the key, applied after the measurement.

    This runs last because `key_status` decides from the measurements and would
    otherwise overwrite it. A `different` answer is the one kind of review
    evidence that needs nothing from the estimate: a person looked at the rows
    and said they are not the same thing.
    """
    if review.confirmed_different:
        # A trusted external source establishing that a whole sequence is not
        # one entity is a contradiction rather than a suspicion.
        report.status, report.reason = FAIL, REVIEWED_HISTORY_MISMATCH
    elif review.mismatched_pairs and _pair_mismatch_is_the_news(report):
        # User-supplied judgement about one transition. It never becomes
        # `fail` on its own, it cannot lift a verdict that is already worse, and
        # it does not overwrite a measured finding of damage - but it does
        # replace "nothing corroborated this key", because a person having
        # looked at two rows and said they are different things is a stronger
        # message than an absence of evidence.
        report.status, report.reason = WARN, REVIEWED_PAIR_MISMATCH


def _review_of(review: str | Path | Review) -> Review:
    return review if isinstance(review, Review) else load_review(Path(review))


def _apply_review(report, work, entity, time, cols, random_state, review: Review) -> None:
    """Re-fit the estimate around what a person confirmed.

    Only the entities they cleared are held in the real component; entities
    they judged different are left to the fit, which already places them with
    the strangers. When fewer than most were cleared, nothing is re-fitted and
    the verdict stands on the unreviewed estimate, and the report says so.
    """
    report.review_confirmed = len(review.confirmed_real)
    report.review_answered = review.answered
    report.review_counts = review.counts()

    if not review.mostly_real:
        # Say why nothing was used. Answering every question `same` about a pair
        # of rows is not the same as establishing an entity's whole history, and
        # a reviewer who did the work is owed the distinction rather than a
        # silent no-op.
        pairs = len(review.confirmed_pairs)
        report.review_refusal = (
            f"{review.answered} pairs were answered and {pairs} confirmed as genuine, "
            f"but {len(review.confirmed_real)} entities had their whole history "
            f"established; a confirmed pair speaks only for those two rows, so nothing "
            f"was held in the real component"
        )
        return
    labels = entity.astype(str) if len(report.key) > 1 else work[report.key[0]].astype(str)
    confirmed = set(review.confirmed_real)
    codes = entity[labels.isin(confirmed).to_numpy()].unique()

    # Confirmed entities as a reference level, which is a different thing from
    # the re-fit below. The re-fit holds them in the real component and changes
    # the estimate; this measures what the panel looks like where it is known to
    # be right, and reads the rest against that. It replaces the within-file
    # reference when it can be built, because it sees damage the early-versus-
    # late comparison cannot: damage present from the first period leaves both
    # windows level, and leaves confirmed entities untouched.
    from_confirmed = confirmed_reference(
        work, entity, time, cols, list(codes), random_state=random_state
    )
    if from_confirmed.usable:
        report.reference = from_confirmed
    else:
        # Say so. Twenty offered labels can arrive as seventeen entity codes -
        # a merge maps two labels onto one entity - and falling back to the
        # within-file window without a word is how a user comes to believe
        # their confirmations were used when they were not.
        report.review_refusal = (
            f"{len(review.confirmed_real)} entities were confirmed but "
            f"{len(codes)} could be used, and {from_confirmed.reason}; "
            f"they did not become a reference"
        )
    report.reviewed = estimate_contamination(
        work, entity, time, cols, random_state=random_state, confirmed_real=list(codes)
    )
    # The verdict reads the reviewed estimate from here; the original stays.
    report.contamination, report.reviewed = report.reviewed, report.contamination


def _is_redundant_superset(combo, scored, n_entities):
    return any(
        set(r.key) < set(combo) and r.status == PASS and r.n_entities >= n_entities for r in scored
    )


def _candidate_pool(df, time_col, candidate_columns) -> list[str]:
    """Columns worth trying as key parts.

    A column with one distinct value per row identifies rows, not entities, so
    it is dropped before the search rather than rejected once per combination.
    """
    if candidate_columns is not None:
        missing = [c for c in candidate_columns if c not in df.columns]
        if missing:
            raise KeyError(f"candidate columns not in frame: {missing}")
        pool = [c for c in candidate_columns if c != time_col]
    else:
        pool = [c for c in df.columns if c != time_col]
    return [c for c in pool if df[c].nunique(dropna=False) < len(df)]


# The share of a panel's rows a discovered key must place (plan_v2, fix A1).
# An entity key identifies the entity of every row. Rows it leaves in
# one-period fragments, or cannot place because a key value is missing, are
# rows it says nothing about, so a combination that places fewer than half the
# rows describes a minority of the data and cannot be the panel's key. "At
# least half" is the plain reading of "most"; it is a requirement, not a fitted
# value. Without it a measurement combination that recurs on a few rows could
# be ranked first: on electricity_load `peak_kw + min_kw` placed 6% of the rows
# and outranked the documented key (validation/results/experiments/discovery/).
MINIMUM_KEY_COVERAGE = 0.5


def _screen(df, combo, time_col, policy) -> tuple[int, float] | None:
    """Entities seen in enough periods, and the share of rows they hold.

    None when the combination repeats within a period, which no key can do.
    Rows are counted as periods, as `_prepare` counts them.
    """
    sub = df.dropna(subset=[*combo, time_col]).reset_index(drop=True)
    if not len(sub):
        return None
    ent = entity_key(sub, combo)
    per_period = sub.groupby([ent, sub[time_col]], sort=False).size()
    if float((per_period > 1).mean()) > policy.duplicate_cell_rate:
        return None
    counts = ent.value_counts()
    kept = counts[counts >= policy.minimum_periods_per_entity]
    return len(kept), float(kept.sum() / len(df))


def _qualifying_entities(df, combo, time_col, policy) -> int | None:
    """Entities this combination would yield, or None if it cannot be a key.

    Cheap structural screening, so a combination that repeats within a period,
    covers too few entities or places less than half the rows never reaches
    the measurement.
    """
    if df[[*combo, time_col]].notna().all(axis=1).sum() < (
        policy.minimum_entities * policy.minimum_periods_per_entity
    ):
        return None
    screened = _screen(df, combo, time_col, policy)
    if screened is None:
        return None
    n, coverage = screened
    if n < policy.minimum_entities or coverage < MINIMUM_KEY_COVERAGE:
        return None
    return n


def _too_small_to_search(
    df, time_col, *, max_columns, candidate_columns=None, policy=DEFAULT_KEY_POLICY
) -> tuple[tuple[str, ...], int] | None:
    """The combination that would be a key but for its entity count, if any.

    When discovery finds no candidate this tells a panel too small to search
    (a combination placing most rows without repeating in a period, on fewer
    than `minimum_entities` entities) from one where nothing behaves like a key
    at all. The one with most entities is returned, fewer columns first.
    """
    best: tuple[tuple[str, ...], int] | None = None
    pool = _candidate_pool(df, time_col, candidate_columns)
    for size in range(1, max_columns + 1):
        for combo in combinations(pool, size):
            screened = _screen(df, combo, time_col, policy)
            if screened is None or screened[1] < MINIMUM_KEY_COVERAGE:
                continue
            n = screened[0]
            if 0 < n < policy.minimum_entities and (best is None or n > best[1]):
                best = (combo, n)
    return best


def _coarser_keys(df, time_col, policy) -> list[str]:
    """Columns that pass the discovery screen as keys on their own."""
    return [
        c
        for c in _candidate_pool(df, time_col, None)
        if _qualifying_entities(df, (c,), time_col, policy) is not None
    ]


def _leaned_on(df, combo, time_col, single_keys, declared, policy) -> list[str]:
    """Key columns a candidate would count as invariant support (plan_v2, fix A2).

    A column that is a key by itself has at most one row per entity and
    period, so a candidate whose entities sit inside its entities can only cut
    its histories into pieces. That column is then constant within each piece
    because of the cut, not because the candidate follows one entity over time,
    and it is the better key. Seen on electricity_load, where `client` made
    `peak_kw + min_kw` pass. Such columns are withheld from the candidate's
    evidence; a column the caller declared is never withheld.
    """
    others = [c for c in single_keys if c not in combo and c not in declared]
    if not others:
        return []
    sub = df.dropna(subset=[*combo, time_col]).reset_index(drop=True)
    ent = entity_key(sub, combo)
    counts = ent.value_counts()
    keep = ent.isin(counts[counts >= policy.minimum_periods_per_entity].index)
    rates = _invariance_rates(sub[keep], ent[keep], others)
    return [c for c, rate in rates.items() if rate <= policy.invariant_violation_rate]


def _rank(reports: list[KeyReport]) -> None:
    """Sort best first, in place.

    PRIORITY orders statuses worst-to-best for `worst()`, so it is negated
    here: sorting on it directly ranked a rejected candidate above a supported
    one, and `audit` takes reports[0] as the chosen key.
    """
    reports.sort(
        key=lambda r: (
            -PRIORITY[r.status],
            -round(r.evidence_frac * np.sqrt(r.coverage), 6),
            len(r.key),
            -r.n_entities,
        )
    )


def discover_keys(
    df: pd.DataFrame,
    time_col: str,
    *,
    max_columns: int = 2,
    top_k: int = 5,
    candidate_columns: Sequence[str] | None = None,
    invariant_cols: str | Sequence[str] | None = None,
    monotone_cols: str | Sequence[str] | None = None,
    policy: KeyValidationPolicy = DEFAULT_KEY_POLICY,
    n_shuffles: int = 2,
    random_state: int = 0,
    rejections: list[tuple[tuple[str, ...], str]] | None = None,
) -> list[KeyReport]:
    """Search column combinations for a plausible entity key."""
    if max_columns < 1:
        raise ValueError("max_columns must be at least 1")
    if top_k < 1:
        raise ValueError("top_k must be at least 1")
    require_orderable_time(df, time_col)
    n_periods = df[time_col].nunique()
    if n_periods < 2:
        raise ValueError(f"{time_col!r} has {n_periods} period(s); need at least 2")

    # Normalised once, here. Passed through per candidate, a bare string was
    # iterated character by character and every candidate was rejected for
    # columns named "b", "i", "r".
    declared_invariant = _declared("invariant", invariant_cols, (), time_col, df)
    declared_monotone = _declared("monotone", monotone_cols, (), time_col, df)
    pool = _candidate_pool(df, time_col, candidate_columns)

    single_keys = _coarser_keys(df, time_col, policy)
    declared = {*declared_invariant, *declared_monotone}

    reports: list[KeyReport] = []
    for size in range(1, max_columns + 1):
        for combo in combinations(pool, size):
            n_entities = _qualifying_entities(df, combo, time_col, policy)
            if n_entities is None or _is_redundant_superset(combo, reports, n_entities):
                continue
            withheld = _leaned_on(df, combo, time_col, single_keys, declared, policy)
            try:
                reports.append(
                    validate_key(
                        df.drop(columns=withheld) if withheld else df,
                        combo,
                        time_col,
                        invariant_cols=[c for c in declared_invariant if c not in combo] or None,
                        monotone_cols=[c for c in declared_monotone if c not in combo] or None,
                        policy=policy,
                        n_shuffles=n_shuffles,
                        random_state=random_state,
                    )
                )
            except (KeyError, TypeError, ValueError) as exc:
                if rejections is not None:
                    rejections.append((combo, f"{type(exc).__name__}: {exc}"))

    _rank(reports)
    return reports[:top_k]
