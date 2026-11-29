"""Per-column evidence that rows under one key value are one entity.

Three kinds of column can support a key: one that stays constant within an
entity, one that only rises, and one whose value is simply closer to the same
entity's previous value than to another entity's. The third is persistence, and
it is what lets the check work on a panel where nothing is constant and nothing
only rises, which is most panels.

Every measure is compared against the same null: entity labels permuted within
each period, which breaks the linkage while leaving each period's composition
alone. A column supports the key only when it beats that null.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from .periods import period_axis, period_positions

# A categorical column whose values are mostly distinct is stable under any key
# containing it, so it cannot be evidence for one. Numeric columns are exempt:
# a continuous measurement is distinct in nearly every row by nature.
MAX_DISTINCT_FRACTION = 0.5

# The permutation budget. A permutation test cannot report a p below 1/(n+1),
# so this sets the resolution of every column result; 199 puts that floor at
# 0.005, well under the 0.05 a column must beat.
PERMUTATIONS = 199

# A column supports the key when its adjusted p reaches this.
ALPHA = 0.05

# Above this share of entities flagged, there is no unflagged group left to
# compare against, and the question the stranger check asks - are these
# entities different from the rest? - has no rest to answer it. The estimate
# stands on its own there; see `Contamination.no_comparison_group`.
NO_COMPARISON_SHARE = 0.90

# An entity seen twice gives one step, and one squared difference is a number
# with no spread rather than a score. A panel made largely of those cannot be
# fitted: `online_retail_ii` has 48% of its entities in that state, and the same
# clean panel returned anything from 0.185 to 0.772 across six null draws, each
# with a confident-looking interval. Such entities are excluded from the fit and
# counted, which is also worth telling the user: a retail owner learning that
# three thousand of their customers appear in a single month has learned
# something about their data that no verdict conveys.
MINIMUM_STEPS = 2

# How an entity's per-pair step sizes become one score.
#
# The trimmed mean, chosen under protocol 3.19.0 against the two criteria
# declared in 3.18.0 before any of the three was measured.
#
# The plain mean is a maximum in disguise: squared steps are heavy-tailed enough
# that on the electricity panel the median entity drew 96.6% of its score from
# one pair out of twenty-four. Delete rows at random and some entities lose that
# pair, which split an undamaged panel into two clean populations and rejected a
# correct key. Its stability on that panel was 2.518 against a line of 1.0, with
# the ordering nearly gone at a rank correlation of 0.358.
#
# The median is more stable than either and fails sensitivity at 1.14: it barely
# moves for real damage, which is stability bought by not working. The trimmed
# mean passed both, at 0.420 and 2.03, and it clears sensitivity by 0.03 rather
# than comfortably - recorded as a cost, not smoothed over.
ENTITY_SCORE_METHODS = ("mean", "median", "trimmed")
# Read from the environment so the three can be compared across the benchmark's
# worker processes, which do not inherit a module global set after import. This
# is measurement scaffolding for protocol 3.18.0 and defaults to the behaviour
# the tool has always had; it is not a supported way to configure paneldx.
ENTITY_SCORE = os.environ.get("PANELDX_ENTITY_SCORE", "trimmed")
# Share of an entity's largest steps dropped by the trimmed mean.
TRIM_SHARE = 0.10


def _aggregate(grouped: Any, how: str) -> pd.Series:
    """One score per entity from its per-pair step sizes."""
    if how == "mean":
        return pd.Series(grouped.mean())
    if how == "median":
        return pd.Series(grouped.median())
    if how == "trimmed":
        return pd.Series(grouped.apply(_trimmed))
    raise ValueError(f"unknown entity score method {how!r}")


def _trimmed(values: pd.Series, share: float = TRIM_SHARE) -> float:
    """Mean of an entity's steps with its largest `share` dropped.

    At least one step is always kept, and nothing is dropped from an entity with
    too few steps for a tenth of them to be one whole step.
    """
    ordered = np.sort(values.to_numpy())
    drop = int(len(ordered) * share)
    kept = ordered[: len(ordered) - drop] if drop else ordered
    return float(kept.mean())


# Whether a panel can supply a reference from inside itself, decided before any
# verdict and from the panel's shape alone. Each number follows from something
# the measurement needs, not from which panels happen to pass.
#
# Entities: the share is fitted over entities and its interval is a bootstrap
# over them, so with fewer than twenty each entity is more than a twentieth of
# the sample and a percentile is coarser than the thing it describes. Twenty is
# the floor the rest of the key check already uses.
#
# Periods per window: an entity needs MINIMUM_STEPS steps to be scored at all,
# and n steps need n+1 observations. Three periods per window is the least that
# can produce a scored entity, so both halves need three and the panel needs six.
# Where a reference level came from, in the order the protocol prefers them.
WITHIN_FILE = "within_file"
PREVIOUS_RUN = "previous_run"
CONFIRMED_ENTITIES = "confirmed_entities"

REFERENCE_MINIMUM_ENTITIES = 20
REFERENCE_MINIMUM_PERIODS_PER_WINDOW = MINIMUM_STEPS + 1


@dataclass(frozen=True)
class Reference:
    """Whether the panel can be compared against its own earlier self."""

    usable: bool
    reason: str = ""
    source: str = ""
    early: float = float("nan")
    late: float = float("nan")
    early_half_width: float = float("nan")
    late_half_width: float = float("nan")

    @property
    def rise(self) -> float:
        """How much higher the later window reads than the earlier one."""
        return self.late - self.early

    @property
    def uncertainty(self) -> float:
        """Half-width of the rise's interval.

        The two windows are disjoint stretches of periods, so their errors are
        independent and their half-widths combine in quadrature rather than by
        addition.
        """
        return float(np.hypot(self.early_half_width, self.late_half_width))

    @property
    def rise_low(self) -> float:
        return self.rise - self.uncertainty

    @property
    def rise_high(self) -> float:
        return self.rise + self.uncertainty


def reference_shape_refusal(
    n_entities: int,
    n_periods: int,
    *,
    minimum_entities: int = REFERENCE_MINIMUM_ENTITIES,
    minimum_periods_per_window: int = REFERENCE_MINIMUM_PERIODS_PER_WINDOW,
) -> Reference | None:
    """Whether the panel's shape already rules out a within-file reference.

    Shape alone, so it can be answered for a panel whose measurement never ran.
    The third condition - that the fit completes on both halves - cannot be
    answered without fitting, and a panel refused here never got that far.
    """
    if n_entities < minimum_entities:
        return Reference(False, f"fewer than {minimum_entities} entities")
    if n_periods < 2 * minimum_periods_per_window:
        return Reference(
            False, f"fewer than {2 * minimum_periods_per_window} periods to split in two"
        )
    return None


def _window_split(
    entity: pd.Series, time: pd.Series, minimum_entities: int, minimum_periods_per_window: int
) -> Reference | tuple[np.ndarray, np.ndarray]:
    """Which rows are late and which entities may be compared, or why not.

    Returns the refusal itself when the panel is the wrong shape, so the caller
    has one thing to check rather than three.
    """
    periods = period_axis(time)
    refused = reference_shape_refusal(
        entity.nunique(),
        len(periods),
        minimum_entities=minimum_entities,
        minimum_periods_per_window=minimum_periods_per_window,
    )
    if refused is not None:
        return refused

    in_late = time.isin(set(periods[len(periods) // 2 :])).to_numpy()

    # Only entities present in both windows. The two levels are compared as if
    # they described one population, and they do not unless the same entities
    # are in each. A panel that gains entities over time - customers arriving,
    # meters installed - otherwise has its early level measured on one set and
    # its late level on another, and the gap between two populations is read as
    # a change over time.
    shared = np.intersect1d(entity[~in_late].unique(), entity[in_late].unique())
    if len(shared) < minimum_entities:
        return Reference(False, f"fewer than {minimum_entities} entities present in both windows")
    return in_late, entity.isin(shared).to_numpy()


def confirmed_reference(
    frame: pd.DataFrame,
    entity: pd.Series,
    time: pd.Series,
    columns: list[str],
    confirmed: Sequence,
    *,
    minimum_entities: int = REFERENCE_MINIMUM_ENTITIES,
    random_state: int = 0,
) -> Reference:
    """Entities a person confirmed, as the level the rest of the panel is read against.

    The within-file reference compares the panel's early periods with its later
    ones, and so cannot see damage that was there from the first period: both
    windows read the same level and the rise is nil. Confirmed entities do not
    have that blind spot. They are known to be genuinely the same entity across
    periods, so the level measured on them is what this panel looks like when it
    is right, whatever period it is in. The rise is the whole panel's level above
    that floor.

    Nothing is subtracted from the estimate here and no entity is held in the
    real component. This produces a *reference*, and the estimate stays what it
    was measured to be.
    """
    codes = np.unique(np.asarray(confirmed))
    if len(codes) < minimum_entities:
        return Reference(False, f"fewer than {minimum_entities} confirmed entities ({len(codes)})")
    known = entity.isin(codes).to_numpy()
    floor = estimate_contamination(
        frame.loc[known],
        entity.loc[known],
        time.loc[known],
        columns,
        random_state=random_state,
    )
    if floor.scored_count < minimum_entities:
        return Reference(
            False,
            f"fewer than {minimum_entities} confirmed histories supplied usable scores "
            f"({floor.scored_count} of {len(codes)} confirmed entities)",
        )
    whole = estimate_contamination(frame, entity, time, columns, random_state=random_state)
    if not floor.measured or not whole.measured:
        return Reference(False, "the fit did not complete on the confirmed entities")
    return Reference(
        True,
        "",
        source=CONFIRMED_ENTITIES,
        early=floor.fraction,
        late=whole.fraction,
        early_half_width=(floor.high - floor.low) / 2.0,
        late_half_width=(whole.high - whole.low) / 2.0,
    )


def within_file_reference(
    frame: pd.DataFrame,
    entity: pd.Series,
    time: pd.Series,
    columns: list[str],
    *,
    minimum_entities: int = REFERENCE_MINIMUM_ENTITIES,
    minimum_periods_per_window: int = REFERENCE_MINIMUM_PERIODS_PER_WINDOW,
    random_state: int = 0,
) -> Reference:
    """The panel's own early periods as a reference for its later ones.

    Three conditions, all checked before any verdict and none of them looking
    at the answer: enough entities to estimate a share over, enough periods in
    each half for an entity to have a history there, and a fit that completes
    on both halves. Failing any of them means this panel cannot say what its
    own normal is, and nothing judges without a reference.
    """
    # Adjacency is a difference of one *position* on the panel's axis, so the
    # halves are cut on positions too. A date column is not subtractable and a
    # panel with holes would otherwise close them up.
    time = period_positions(time)
    split = _window_split(entity, time, minimum_entities, minimum_periods_per_window)
    if isinstance(split, Reference):
        return split
    in_late, in_both = split

    levels: list[Contamination] = []
    for window in (in_both & ~in_late, in_both & in_late):
        estimate = estimate_contamination(
            frame.loc[window],
            entity.loc[window],
            time.loc[window],
            columns,
            random_state=random_state,
        )
        if not estimate.measured:
            return Reference(False, "the fit did not complete on both halves")
        levels.append(estimate)
    early, late = levels
    return Reference(
        True,
        "",
        source=WITHIN_FILE,
        early=early.fraction,
        late=late.fraction,
        early_half_width=(early.high - early.low) / 2.0,
        late_half_width=(late.high - late.low) / 2.0,
    )


@dataclass
class ColumnEvidence:
    """What one column says about a key, and how surely."""

    column: str
    measure: str
    observed: float = float("nan")
    null_mean: float = float("nan")
    null_sd: float = float("nan")
    n_null: int = 0
    p_value: float = float("nan")
    adjusted_p: float = float("nan")
    supports: bool = False
    skipped: str | None = None

    @property
    def gap(self) -> float:
        """How far the observation sits above the null."""
        return self.observed - self.null_mean


def _adjacent(entity: np.ndarray, period: np.ndarray) -> np.ndarray:
    """Mask of consecutive rows that are the same entity in the *next* period.

    `period` is a position on the panel's period axis, not a raw date, so
    "the next period" is a difference of exactly one. A gap is missing time
    rather than a small change, and counting a jump across one as a single
    step understates how much a column moves, which makes a real entity look
    less steady than it is.

    The rule used to be "same entity, different period", which counted any
    jump. Two things fell through it. A panel with genuine holes - an
    unbalanced one, or a corruption that removes periods - had every hole
    counted as a step. And once the sampler began keeping windows of periods,
    the last row of one window and the first of the next were counted as a
    step across the whole space between them: on a panel cut to sixty periods
    in windows of three, a third of the counted steps were that, and measured
    persistence fell 0.2 below the truth.
    """
    return np.asarray((entity[1:] == entity[:-1]) & (period[1:] - period[:-1] == 1))


def _order(entity: pd.Series, time: pd.Series) -> np.ndarray:
    return np.asarray(np.lexsort((time.to_numpy(), entity.to_numpy())))


def numeric_persistence(values: np.ndarray, adjacent: np.ndarray) -> float:
    """Within-entity lag-1 rank correlation over adjacent periods.

    Returns NaN when there is nothing to correlate: fewer than two usable
    pairs, or no variation on either side.
    """
    previous, current = values[:-1], values[1:]
    usable = adjacent & np.isfinite(previous) & np.isfinite(current)
    if usable.sum() < 2:
        return float("nan")

    return _pearson(previous[usable], current[usable])


def _pearson(a: np.ndarray, b: np.ndarray) -> float:
    """Correlation of two vectors, or NaN when either does not vary.

    Written out rather than taken from `np.corrcoef`, which builds a 2x2
    covariance matrix to yield one number. This runs once per column per
    permutation, so it dominated the audit: it was 60% of the time on a
    million-row panel.
    """
    centred_a = a - a.mean()
    centred_b = b - b.mean()
    spread = np.sqrt(np.dot(centred_a, centred_a) * np.dot(centred_b, centred_b))
    if spread == 0:
        return float("nan")
    return float(np.dot(centred_a, centred_b) / spread)


def categorical_stability(values: np.ndarray, adjacent: np.ndarray) -> float:
    """Share of adjacent within-entity steps whose value does not change."""
    if not adjacent.any():
        return float("nan")
    unchanged = values[:-1][adjacent] == values[1:][adjacent]
    return float(unchanged.mean())


def _is_numeric(series: pd.Series) -> bool:
    return pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series)


def _prepared(series: pd.Series) -> np.ndarray:
    """The column in the form the measure reads, computed once.

    Numeric columns are ranked. The measure is then Spearman rather than
    Pearson, so a curved but monotone relationship still counts as persistence,
    which is what the documentation has always described. Ranking once per
    column rather than once per permutation keeps the cost where it was: the
    ranks are a property of the column, and permuting entity labels does not
    change them.
    """
    if _is_numeric(series):
        numeric = pd.to_numeric(series, errors="coerce")
        return numeric.rank().mask(numeric.isna()).to_numpy(dtype="float64")
    return series.to_numpy(dtype=object)


def _measure_column(prepared: np.ndarray, order: np.ndarray, adjacent: np.ndarray) -> float:
    values = prepared[order]
    if values.dtype == object:
        return categorical_stability(values, adjacent)
    return numeric_persistence(values, adjacent)


def _too_distinct(series: pd.Series) -> bool:
    """Whether a categorical column is really a near-identifier.

    Only categoricals are judged this way. A continuous numeric column has a
    distinct value in almost every row by nature, and skipping those would
    discard the persistence measure entirely.
    """
    if _is_numeric(series):
        return False
    if not len(series):
        return True
    return series.nunique(dropna=False) / len(series) > MAX_DISTINCT_FRACTION


def benjamini_hochberg(p_values: list[float]) -> list[float]:
    """Benjamini-Hochberg step-up adjustment, preserving input order.

    The reported quantity is the *fraction* of columns that support the key, so
    the false discovery rate is the error this should control. Controlling the
    family-wise rate instead would be both stricter than the question asks and
    unusable at a practical number of permutations: the smallest p a permutation
    test can produce is 1/(n+1), and a step-down correction multiplies that by
    the column count, so on a wide panel no column could ever be supported
    however strong its persistence. Under this correction a single run of
    `PERMUTATIONS` shuffles resolves a panel of any width.
    """
    finite = [(p, i) for i, p in enumerate(p_values) if np.isfinite(p)]
    adjusted = [float("nan")] * len(p_values)
    total = len(finite)
    running = 1.0
    # Step up: from the largest p downwards, each adjusted value is held at or
    # below the one above it, so the adjusted ordering matches the raw one.
    for rank, (p, index) in reversed(list(enumerate(sorted(finite), start=1))):
        running = min(running, min(1.0, p * total / rank))
        adjusted[index] = running
    return adjusted


def column_evidence(
    frame: pd.DataFrame,
    entity: pd.Series,
    time: pd.Series,
    columns: list[str],
    *,
    n_shuffles: int = PERMUTATIONS,
    alpha: float = ALPHA,
    random_state: int = 0,
) -> list[ColumnEvidence]:
    """Measure every column against the within-period shuffled null.

    One pass builds the shuffled labels; each column is measured under the real
    labels and under every shuffle, and the permutation p-value is the share of
    shuffles that reached the observed value.
    """
    order = _order(entity, time)
    entity_sorted = entity.to_numpy()[order]
    time_sorted = time.to_numpy()[order]
    adjacent = _adjacent(entity_sorted, time_sorted)

    rng = np.random.default_rng(random_state)
    blocks, time_values = period_blocks(time), time.to_numpy()
    shuffles = [_shuffled_order(entity, time, rng, blocks, time_values) for _ in range(n_shuffles)]

    results = []
    for column in columns:
        series = frame[column]
        if _too_distinct(series):
            results.append(
                ColumnEvidence(column=column, measure="skipped", skipped="mostly distinct values")
            )
            continue

        measure = "persistence" if _is_numeric(series) else "stability"
        prepared = _prepared(series)
        observed = _measure_column(prepared, order, adjacent)
        if not np.isfinite(observed):
            results.append(
                ColumnEvidence(column=column, measure=measure, skipped="nothing to measure")
            )
            continue

        null = [
            _measure_column(prepared, shuffled_order, shuffled_adjacent)
            for shuffled_order, shuffled_adjacent in shuffles
        ]
        finite_null = [value for value in null if np.isfinite(value)]
        results.append(
            _score(column, measure, observed, finite_null),
        )

    _apply_correction(results, alpha)
    return results


def period_blocks(time: pd.Series) -> list[np.ndarray]:
    """Row positions of each period, computed once.

    Every null draw permutes labels inside these blocks. Recomputing the
    grouping per draw put a pandas groupby over the whole frame inside a loop
    that runs once per shuffle, which was most of the cost on a panel with many
    rows.
    """
    return [np.asarray(index) for index in time.groupby(time, sort=False).indices.values()]


def shuffle_within_periods(
    entity: np.ndarray, blocks: list[np.ndarray], rng: np.random.Generator
) -> np.ndarray:
    """Entity labels permuted inside each period."""
    shuffled = entity.copy()
    for index in blocks:
        block = shuffled[index]
        rng.shuffle(block)
        shuffled[index] = block
    return shuffled


def _shuffled_order(
    entity: pd.Series,
    time: pd.Series,
    rng: np.random.Generator,
    blocks: list[np.ndarray] | None = None,
    time_values: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """One null draw: entity labels permuted inside each period."""
    if blocks is None:
        blocks = period_blocks(time)
    if time_values is None:
        time_values = time.to_numpy()
    shuffled = shuffle_within_periods(entity.to_numpy(), blocks, rng)
    order = np.lexsort((time_values, shuffled))
    return order, _adjacent(shuffled[order], time_values[order])


def _score(column: str, measure: str, observed: float, null: list[float]) -> ColumnEvidence:
    if not null:
        return ColumnEvidence(
            column=column, measure=measure, observed=observed, skipped="the null could not be built"
        )
    array = np.asarray(null, dtype="float64")
    # Add-one: with n shuffles the smallest attainable p is 1/(n+1), never 0.
    # Reporting p = 0 from a finite permutation set would overstate what was
    # measured.
    p_value = float((np.sum(array >= observed) + 1) / (len(array) + 1))
    return ColumnEvidence(
        column=column,
        measure=measure,
        observed=observed,
        null_mean=float(array.mean()),
        null_sd=float(array.std(ddof=1)) if len(array) > 1 else 0.0,
        n_null=len(array),
        p_value=p_value,
    )


def _apply_correction(results: list[ColumnEvidence], alpha: float) -> None:
    scored = [item for item in results if np.isfinite(item.p_value)]
    adjusted = benjamini_hochberg([item.p_value for item in scored])
    for item, value in zip(scored, adjusted, strict=True):
        item.adjusted_p = value
        item.supports = value <= alpha


def worst_transition(
    frame: pd.DataFrame, entity: pd.Series, time: pd.Series, columns: list[str]
) -> dict:
    """Each entity's least convincing step, as the pair of periods either side.

    The reviewer gets one question per entity, so it should be the question
    worth asking. An entity damaged from period twenty looks perfect in periods
    one and two, and asking about those wastes the answer - which is how a
    `same` on a genuinely matching pair came to clear a history that was
    mislinked later.
    """
    positions = period_positions(time)
    order = _order(entity, positions)
    entity_sorted = entity.to_numpy()[order]
    period_sorted = positions.to_numpy()[order]
    raw_sorted = time.to_numpy()[order]
    adjacent = _adjacent(entity_sorted, period_sorted)

    totals = np.zeros(len(entity_sorted) - 1)
    counted = np.zeros(len(entity_sorted) - 1)
    for column in columns:
        values = pd.to_numeric(frame[column], errors="coerce").to_numpy(dtype="float64")[order]
        present = np.isfinite(values)
        if present.sum() < 2:
            continue
        spread = float(values[present].std())
        if spread == 0:
            continue
        step = np.diff(values / spread) ** 2
        usable = adjacent & np.isfinite(step)
        totals[usable] += step[usable]
        counted[usable] += 1

    worst: dict = {}
    seen: dict = {}
    for i in np.flatnonzero(counted > 0):
        score = totals[i] / counted[i]
        owner = entity_sorted[i]
        if score > seen.get(owner, -np.inf):
            seen[owner] = score
            worst[owner] = (raw_sorted[i], raw_sorted[i + 1])
    return worst


def worst_transition_scores(
    frame: pd.DataFrame, entity: pd.Series, time: pd.Series, columns: list[str]
) -> dict:
    """How bad each entity's worst step is, for ranking questions by risk.

    The same measurement as `worst_transition`, kept as a number rather than a
    pair of periods, so review can rank every entity in the panel and not only
    the ones the estimate flagged.
    """
    positions = period_positions(time)
    order = _order(entity, positions)
    entity_sorted = entity.to_numpy()[order]
    period_sorted = positions.to_numpy()[order]
    adjacent = _adjacent(entity_sorted, period_sorted)

    totals = np.zeros(len(entity_sorted) - 1)
    counted = np.zeros(len(entity_sorted) - 1)
    for column in columns:
        values = pd.to_numeric(frame[column], errors="coerce").to_numpy(dtype="float64")[order]
        present = np.isfinite(values)
        if present.sum() < 2:
            continue
        spread = float(values[present].std())
        if spread == 0:
            continue
        step = np.diff(values / spread) ** 2
        usable = adjacent & np.isfinite(step)
        totals[usable] += step[usable]
        counted[usable] += 1

    best: dict = {}
    for i in np.flatnonzero(counted > 0):
        score = float(totals[i] / counted[i])
        owner = entity_sorted[i]
        if score > best.get(owner, -np.inf):
            best[owner] = score
    return best


@dataclass(frozen=True)
class Linkage:
    """Whether the key links rows better than random assignment would.

    `share` is the fraction of assigned transitions where the next row is closer
    to the entity's previous row than every one of `alternatives` random rows
    from the same period. Under random assignment that is 1 / (alternatives+1).
    `p` is the one-sided binomial tail for the share being above that.
    """

    measured: bool
    share: float = float("nan")
    n: int = 0
    p: float = float("nan")
    alternatives: int = 0
    reason: str = ""

    @property
    def chance(self) -> float:
        return 1.0 / (self.alternatives + 1) if self.alternatives else float("nan")


def _binomial_upper_tail(k: int, n: int, prob: float) -> float:
    """P(X >= k) for X ~ Binomial(n, prob), exact via log-gamma."""
    from math import exp, lgamma, log

    if k <= 0:
        return 1.0
    if k > n:
        return 0.0
    log_p, log_q = log(prob), log(1.0 - prob)
    total = 0.0
    for i in range(k, n + 1):
        total += exp(
            lgamma(n + 1) - lgamma(i + 1) - lgamma(n - i + 1) + i * log_p + (n - i) * log_q
        )
    return min(1.0, total)


def _standardised_numeric(frame: pd.DataFrame, columns: list[str]) -> np.ndarray | None:
    """Numeric columns scaled by their own spread, NaN as zero; None if none."""
    numeric = [c for c in columns if pd.api.types.is_numeric_dtype(frame[c])]
    if not numeric:
        return None
    values = np.column_stack(
        [pd.to_numeric(frame[c], errors="coerce").to_numpy(dtype="float64") for c in numeric]
    )
    spread = np.nanstd(values, axis=0)
    spread = np.where(spread > 0, spread, 1.0)
    return np.asarray(np.where(np.isfinite(values), values / spread, 0.0))


def _assigned_pairs(entity: np.ndarray, positions: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Row indices (from, to) of every same-entity step one period apart."""
    order = np.lexsort((positions, entity))
    e, pos = entity[order], positions[order]
    step = (e[1:] == e[:-1]) & (pos[1:] - pos[:-1] == 1)
    return order[:-1][step], order[1:][step]


def _rows_by_period(positions: np.ndarray) -> dict:
    """Period -> ascending row indices, as arrays."""
    order = np.argsort(positions, kind="stable")
    sorted_positions = positions[order]
    bounds = np.flatnonzero(np.diff(sorted_positions)) + 1
    return {int(positions[g[0]]): g for g in np.split(order, bounds)}


def _distinct_draws(m: int, avoid: np.ndarray, k: int, rng: np.random.Generator) -> np.ndarray:
    """For each row of `avoid`, k distinct indices in [0, m) that are not it.

    A uniform k-subset of the m - 1 other rows, taken as the k smallest of m
    random keys with the avoided row's key set to infinity. One pass, whatever
    the pool size: the earlier retry-on-duplicate draw all but stalled when the
    pool was barely larger than k (3.30.5 - a 1,380-row panel took three hours
    under period_gaps).
    """
    out = np.empty((len(avoid), k), dtype=np.int64)
    step = max(1, 4_000_000 // max(m, 1))
    for lo in range(0, len(avoid), step):
        hi = min(lo + step, len(avoid))
        keys = rng.random((hi - lo, m))
        keys[np.arange(hi - lo), avoid[lo:hi]] = np.inf
        out[lo:hi] = np.argpartition(keys, k - 1, axis=1)[:, :k]
    return out


def _closest_share(
    standardised: np.ndarray,
    positions: np.ndarray,
    a: np.ndarray,
    b: np.ndarray,
    alternatives: int,
    rng: np.random.Generator,
) -> tuple[int, int]:
    """How many assigned next rows beat every one of `alternatives` random rows.

    The alternatives are the destination rows of the other transitions landing
    in the same period (3.30.3): the rows an assigned row is exchangeable with
    under a within-period shuffle. Rows of entities absent from the source
    period are not drawn - on an unbalanced panel they differ systematically
    from persisting entities' rows, and even a shuffled assignment beat them.
    One draw per period for every transition landing there.
    """
    destination = positions[b]
    closest = counted = 0
    for period in np.unique(destination):
        here = destination == period
        src, dst = a[here], b[here]
        if len(dst) - 1 < alternatives:
            continue
        pool = np.sort(dst)
        drawn = pool[_distinct_draws(len(pool), np.searchsorted(pool, dst), alternatives, rng)]
        own = np.linalg.norm(standardised[dst] - standardised[src], axis=1)
        others = np.linalg.norm(standardised[drawn] - standardised[src][:, None, :], axis=2)
        counted += len(dst)
        closest += int((others > own[:, None]).all(axis=1).sum())
    return closest, counted


def linkage_information(
    frame: pd.DataFrame,
    entity: pd.Series,
    time: pd.Series,
    columns: list[str],
    *,
    alternatives: int = 20,
    random_state: int = 0,
) -> Linkage:
    """Does this key link rows better than random assignment would?

    A fully shuffled key still reads as `inconclusive - no within-entity
    continuity`, which is worded as a fact about the data. This asks a sharper
    question the same measurement can answer: is the row the key assigns to an
    entity next period any closer to its previous row than a random row from
    that period? Under a correct key it is, far more often than 1 in 21. Under
    a shuffle it may not be. Protocol 3.30.0: when the share is not
    distinguishable from 1/21 at alpha and nothing else corroborates the key
    (3.30.2), the key reads warn / no_linkage_information.
    """
    standardised = _standardised_numeric(frame, columns)
    if standardised is None:
        return Linkage(False, reason="no numeric columns", alternatives=alternatives)
    positions = period_positions(time).to_numpy()
    a, b = _assigned_pairs(entity.to_numpy(), positions)
    if len(a) < 20:
        return Linkage(False, reason="fewer than 20 transitions", alternatives=alternatives)
    rng = np.random.default_rng(random_state)
    closest, counted = _closest_share(standardised, positions, a, b, alternatives, rng)
    if counted < 20:
        return Linkage(
            False,
            reason="too few periods wide enough to draw alternatives",
            alternatives=alternatives,
        )
    chance = 1.0 / (alternatives + 1)
    return Linkage(
        True,
        share=closest / counted,
        n=counted,
        p=_binomial_upper_tail(closest, counted, chance),
        alternatives=alternatives,
    )


@dataclass(frozen=True)
class SplitCheck:
    """Whether entities that leave are continued by entities that arrive."""

    measured: bool
    suspected: bool = False
    periods_tested: int = 0
    periods_flagged: int = 0
    pairs: list = field(default_factory=list)  # (leaver, arriver, period) for flagged periods
    reason: str = ""


def _match_line(entity: np.ndarray, positions: np.ndarray, numeric: np.ndarray) -> float:
    """The panel's own median within-entity step: what a real continuation looks like."""
    a, b = _assigned_pairs(entity, positions)
    if not len(a):
        return float("nan")
    return float(np.median(np.linalg.norm(numeric[b] - numeric[a], axis=1)))


def _matched_share(numeric, rows, arr, line) -> tuple[float, np.ndarray]:
    """Share of `rows` whose closest arriver is within the match line, and which."""
    d = np.linalg.norm(numeric[rows][:, None, :] - arr[None, :, :], axis=2)
    best = d.argmin(axis=1)
    hit = d[np.arange(len(rows)), best] <= line
    return float(hit.mean()), best


def _endpoints(ent: np.ndarray, positions: np.ndarray):
    """Each entity's first and last row index, and the periods they sit in.

    Sorted by (entity, period), each entity is one contiguous block; its first
    row is where the block starts and its last row is one before the next block.
    """
    order = np.lexsort((positions, ent))
    _, starts = np.unique(ent[order], return_index=True)
    ends = np.r_[starts[1:] - 1, len(order) - 1]
    first, last = order[starts], order[ends]
    return first, last, positions[first], positions[last]


def _period_split_test(
    numeric, ent, leavers, arrivers, pool, line, permutations, rng
) -> tuple[float, list]:
    """One period: observed matched share against a null of random leavers."""
    arr = numeric[arrivers]
    observed, best = _matched_share(numeric, leavers, arr, line)
    # Distances are deterministic for a row and this fixed arriver set. Cache
    # their hit indicators once instead of rebuilding the same distance matrix
    # for every permutation. Chunking bounds the temporary matrix at 500 rows.
    hits = np.empty(len(pool), dtype=bool)
    for start in range(0, len(pool), 500):
        rows = pool[start : start + 500]
        distance = np.linalg.norm(numeric[rows, None, :] - arr[None, :, :], axis=2)
        hits[start : start + len(rows)] = distance.min(axis=1) <= line
    null = np.array(
        [
            hits[rng.choice(len(pool), size=len(leavers), replace=len(pool) < len(leavers))].mean()
            for _ in range(permutations)
        ]
    )
    p = (1 + int((null >= observed).sum())) / (permutations + 1)
    pairs = [
        (ent[leavers[i]], ent[arrivers[best[i]]])
        for i in range(len(leavers))
        if np.linalg.norm(numeric[leavers[i]] - arr[best[i]]) <= line
    ]
    return p, pairs


def _split_periods(numeric, ent, positions, line, permutations, cap, random_state) -> list:
    """Every period with both leavers and arrivers: (t, p-value, matched pairs)."""
    first, last, first_pos, last_pos = _endpoints(ent, positions)
    rows_in = _rows_by_period(positions)
    rng = np.random.default_rng(random_state)
    tested: list[tuple[int, float, list]] = []
    for t in sorted(set(last_pos) & {p - 1 for p in set(first_pos)}):
        if t == positions.max():
            continue
        leavers = last[last_pos == t][:cap]
        arrivers = first[first_pos == t + 1][:cap]
        if len(leavers) < 2 or len(arrivers) < 2:
            continue
        p, pairs = _period_split_test(
            numeric, ent, leavers, arrivers, np.array(rows_in[t]), line, permutations, rng
        )
        tested.append((int(t), p, [(a, b, int(t)) for a, b in pairs]))
    return tested


def exit_reentry(
    frame: pd.DataFrame,
    entity: pd.Series,
    time: pd.Series,
    columns: list[str],
    *,
    alpha: float = ALPHA,
    permutations: int = 199,
    cap: int = 500,
    random_state: int = 0,
) -> SplitCheck:
    """Do leavers get continued by arrivers, more than chance would give?

    A split puts one entity under two labels: A's history stops at t and B's
    starts at t+1 with A's next row. Neither label's own history shows anything
    wrong, which is why review by transition scored 0% on splits. This looks
    across labels instead. For each period t with both leavers and arrivers, a
    leaver is *matched* if its closest arriver is within the panel's own median
    within-entity step. The null replaces each leaver's last row with a random
    row from period t and repeats; a period is flagged when the observed matched
    share beats the null at `alpha`, Benjamini-Hochberg across periods. Never a
    `fail`: a customer leaving as another joins looks the same, so the pairs are
    named for a person to look at.
    """
    numeric = _standardised_numeric(frame, columns)
    if numeric is None:
        return SplitCheck(False, reason="no numeric columns")
    positions = period_positions(time).to_numpy()
    ent = entity.to_numpy()
    line = _match_line(ent, positions, numeric)
    if not np.isfinite(line):
        return SplitCheck(False, reason="no within-entity steps to set a match line")

    tested = _split_periods(numeric, ent, positions, line, permutations, cap, random_state)
    if not tested:
        return SplitCheck(False, reason="no period with both leavers and arrivers")
    adjusted = benjamini_hochberg([p for _, p, _ in tested])
    flagged = [tv for tv, q in zip(tested, adjusted, strict=True) if q <= alpha]
    return SplitCheck(
        True,
        suspected=bool(flagged),
        periods_tested=len(tested),
        periods_flagged=len(flagged),
        pairs=[pair for _, _, pairs in flagged for pair in pairs][:50],
    )


def _entity_step_sizes(
    frame: pd.DataFrame,
    entity: np.ndarray,
    time: np.ndarray,
    columns: list[str],
    minimum_steps: int = MINIMUM_STEPS,
) -> tuple[np.ndarray, np.ndarray, int]:
    """Mean standardised squared step per entity, the entity codes, and how
    many entities were too short to score.

    Each column is standardised first so that a column measured in millions does
    not drown one measured in units. Within an entity, the squared change
    between adjacent periods is small when consecutive rows really are the same
    thing and large when they are strangers.

    An entity with fewer than `minimum_steps` steps is left out. You cannot ask
    whether something stays consistent over time from a single observation of
    it, and averaging one squared difference produces a number that looks like a
    score without behaving like one.
    """
    order = np.lexsort((time, entity))
    entity_sorted, time_sorted = entity[order], time[order]
    adjacent = _adjacent(entity_sorted, time_sorted)

    totals = np.zeros(len(entity_sorted) - 1)
    counted = np.zeros(len(entity_sorted) - 1)
    for column in columns:
        values = pd.to_numeric(frame[column], errors="coerce").to_numpy(dtype="float64")[order]
        present = np.isfinite(values)
        if present.sum() < 2:
            continue
        spread = float(values[present].std())
        if spread == 0:
            continue
        step = np.diff(values / spread) ** 2
        usable = adjacent & np.isfinite(step)
        totals[usable] += step[usable]
        counted[usable] += 1

    usable = counted > 0
    if not usable.any():
        return np.array([]), np.array([]), len(np.unique(entity))

    per_step = np.divide(totals, counted, out=np.zeros_like(totals), where=usable)
    owner = entity_sorted[:-1][usable]
    grouped = pd.Series(per_step[usable]).groupby(owner)
    means, steps = _aggregate(grouped, ENTITY_SCORE), grouped.size()
    long_enough = steps >= minimum_steps
    scored = means[long_enough]
    return (
        scored.to_numpy(),
        np.asarray(scored.index),
        int(len(np.unique(entity)) - len(scored)),
    )


def entity_discontinuity(
    frame: pd.DataFrame,
    entity: pd.Series,
    time: pd.Series,
    columns: list[str],
    *,
    n_shuffles: int = 5,
    percentile: float = 25.0,
    random_state: int = 0,
) -> float:
    """Share of entities whose history looks like a stranger's.

    The panel-level permutation test cannot see a partly corrupted key: it asks
    whether *any* linkage exists, and a key with half its labels deranged still
    has half its entities intact. This asks the question one entity at a time.
    A corrupted entity's values jump between periods the way shuffled labels do;
    an intact one's do not.

    The reference is the same within-period shuffle, scored per entity and
    pooled. An entity at or above the shuffled distribution's lower quartile is
    counted as discontinuous: it is not distinguishable from a stranger.
    """
    entity_codes = entity.to_numpy()
    time_values = time.to_numpy()
    observed, _, _ = _entity_step_sizes(frame, entity_codes, time_values, columns)
    if not len(observed):
        return float("nan")

    rng = np.random.default_rng(random_state)
    null: list[np.ndarray] = []
    for _ in range(n_shuffles):
        shuffled = entity_codes.copy()
        for _, index in time.groupby(time, sort=False).indices.items():
            block = shuffled[index]
            rng.shuffle(block)
            shuffled[index] = block
        drawn, _, _ = _entity_step_sizes(frame, shuffled, time_values, columns)
        if len(drawn):
            null.append(drawn)

    if not null:
        return float("nan")
    threshold = float(np.percentile(np.concatenate(null), percentile))
    return float((observed >= threshold).mean())


# The stranger component's shape is known exactly: it is the distribution of
# per-entity scores under shuffled labels. What is unknown is how much of the
# panel is drawn from it, and how much tighter the real component sits.
KDE_GRID = 512
SCALE_CANDIDATES = 60
MIN_SCALE = 0.02
# What the fit managed. A number is printed only for MEASURED: a fit that could
# not separate two groups has no share to report, and printing one - 0.00, or
# the 0.500 the search starts from - reads as a measurement that was made.
NOT_MEASURED = "not_measured"
NOT_IDENTIFIABLE = "contamination_not_identifiable"
MEASURED = "measured"

# Above this fitted scale the real component sits on top of the stranger one
# and the mixing weight means nothing: any split of a single distribution fits
# equally well. A panel whose columns are noise within an entity lands here,
# and so would a fully scrambled key; the estimate cannot separate them, and
# says so rather than choosing.
IDENTIFIABLE_SCALE = 0.8
# Candidates either side of the fitted scale that a bootstrap draw re-searches.
# The scale is a nuisance parameter that moves little between resamples, and
# re-searching all sixty per draw cost fifty seconds at the sampling budget.
BOOTSTRAP_SCALE_NEIGHBOURHOOD = 3


@dataclass
class Contamination:
    """How much of a panel looks like it was linked to the wrong entity."""

    fraction: float = float("nan")
    low: float = float("nan")
    high: float = float("nan")
    scale: float = float("nan")
    entities: list = field(default_factory=list)
    # Whether the entities flagged as strangers behave like strangers. A swapped
    # entity's rows belong to someone else each period, so its within-entity
    # persistence sits at the shuffled null. A restless-but-real entity keeps
    # some. The mixture alone cannot tell those apart: half a panel at rho 0.3
    # and half a panel swapped give the same step-size distribution.
    flagged_persistence: float = float("nan")
    null_persistence: float = float("nan")
    unflagged_persistence: float = float("nan")
    # Counts from the fit itself. `entities` is capped for display, so it must
    # never be used to work out how much of the panel was flagged.
    status: str = NOT_MEASURED
    flagged_count: int = 0
    scored_count: int = 0
    # Entities that had a within-entity persistence value at all. Zero means
    # the stranger check could not run, which is not the same as running and
    # finding nothing.
    persistence_scored: int = 0
    # Entities seen too few times to score: fewer than two steps, so no spread
    # to read. Counted rather than mixed in, and worth reporting on its own.
    entities_too_short: int = 0
    # Each scored entity's posterior probability of belonging to the stranger
    # component, from the same fit that flags it (flagged = at least 0.5).
    # Complete rather than capped, and empty when the fit was not identifiable:
    # a split of one distribution carries no per-entity information. Keyed by
    # entity code here and by the caller's key value on a KeyReport. Used only
    # to target anchor lookups; no verdict reads it.
    stranger_probability: dict = field(default_factory=dict)

    @property
    def measured(self) -> bool:
        return self.status == MEASURED

    @property
    def flagged_share(self) -> float:
        """Share of scored entities the fit placed with the strangers."""
        if not self.scored_count:
            return float("nan")
        return self.flagged_count / self.scored_count

    @property
    def no_comparison_group(self) -> bool:
        """Whether nearly every entity is flagged, leaving nothing to compare.

        Distinct from a margin that could not be computed for any other reason:
        a small panel, or a handful of flagged entities, leaves a real group to
        compare against and the check applies as usual.
        """
        share = self.flagged_share
        return bool(np.isfinite(share) and share >= NO_COMPARISON_SHARE)

    @property
    def identifiable(self) -> bool:
        """Whether the two components were far enough apart to tell apart."""
        return self.status == MEASURED

    @property
    def persistence_margin(self) -> float:
        """Where the flagged set sits between strangers (0) and the rest (1).

        Under a swap the flagged entities persist like strangers and this is
        near zero. Under a panel that is merely heterogeneous they keep a share
        of the real entities' continuity and this is well above zero. The line
        between the two is a calibrated policy value, not a constant here,
        because on trending panels even strangers persist a little and the gap
        is narrow.
        """
        values = (self.flagged_persistence, self.null_persistence, self.unflagged_persistence)
        if not all(np.isfinite(v) for v in values):
            return float("nan")
        spread = self.unflagged_persistence - self.null_persistence
        if spread <= 0:
            return float("nan")
        return float((self.flagged_persistence - self.null_persistence) / spread)


def _kde_on_grid(sample: np.ndarray, bandwidth: float, grid: np.ndarray) -> np.ndarray:
    """Log density of a Gaussian KDE, evaluated once on a fixed grid.

    Evaluated on a grid and interpolated afterwards rather than at every point
    directly. The search below shifts the real component across sixty candidate
    scales, and each shift is then a lookup instead of another n-by-m kernel
    sum, which is what makes the estimate affordable at the sampling budget.
    """
    z = (grid[:, None] - sample[None, :]) / bandwidth
    density = np.mean(np.exp(-0.5 * z * z), axis=1) / (bandwidth * np.sqrt(2 * np.pi))
    return np.asarray(np.log(density + 1e-300))


def _interpolate(x: np.ndarray, grid: np.ndarray, log_density: np.ndarray) -> np.ndarray:
    """Grid lookup, clamped to the edges rather than extrapolated."""
    return np.asarray(np.interp(x, grid, log_density, left=log_density[0], right=log_density[-1]))


def _expectation_maximisation(
    stranger: np.ndarray,
    real: np.ndarray,
    iterations: int = 200,
    start: float = 0.5,
) -> tuple[np.ndarray, np.ndarray]:
    """Mixing weights for every candidate scale, and the log likelihood.

    `stranger` is one log density per entity, shape (..., n); `real` is one row
    per candidate scale, shape (scales, ..., n). Any leading batch axes are
    carried through, so a hundred bootstrap resamples are one call rather than
    a Python loop over a hundred fits.
    """
    shape = real.shape[:-1]
    weight = np.full(shape, float(np.clip(start, 1e-9, 1 - 1e-9)))
    for _ in range(iterations):
        with np.errstate(divide="ignore"):
            mixed = np.logaddexp(
                np.log(weight)[..., None] + stranger,
                np.log1p(-weight)[..., None] + real,
            )
            responsibility = np.exp(np.log(weight)[..., None] + stranger - mixed)
        updated = responsibility.mean(axis=-1)
        if np.max(np.abs(updated - weight)) < 1e-7:
            weight = updated
            break
        weight = np.clip(updated, 1e-9, 1 - 1e-9)

    with np.errstate(divide="ignore"):
        mixed = np.logaddexp(
            np.log(weight)[..., None] + stranger,
            np.log1p(-weight)[..., None] + real,
        )
    return weight, mixed.sum(axis=-1)


def _three_component_share(
    stranger: np.ndarray, tight: np.ndarray, restless: np.ndarray, iterations: int = 200
) -> tuple[float, np.ndarray]:
    """Stranger share when a person has shown what restless-but-real looks like.

    A third component, fixed at the scale the confirmed entities sit at, joins
    the fit. Nothing about it is fitted except its weight, so unlike a freely
    fitted second real scale it cannot drift onto the strangers. Returns the
    stranger weight and each entity's stranger responsibility.
    """
    logs = np.stack([stranger, tight, restless])
    weights = np.full(3, 1 / 3)
    for _ in range(iterations):
        with np.errstate(divide="ignore"):
            joint = np.log(weights)[:, None] + logs
            total = np.logaddexp.reduce(joint, axis=0)
            responsibility = np.exp(joint - total)
        updated = responsibility.mean(axis=1)
        if np.max(np.abs(updated - weights)) < 1e-7:
            weights = updated
            break
        weights = np.clip(updated, 1e-9, 1.0)
        weights /= weights.sum()
    with np.errstate(divide="ignore"):
        joint = np.log(weights)[:, None] + logs
        responsibility = np.exp(joint - np.logaddexp.reduce(joint, axis=0))
    return float(weights[0]), responsibility[0]


def _responsibilities(stranger: np.ndarray, real: np.ndarray, weight: float) -> np.ndarray:
    with np.errstate(divide="ignore"):
        mixed = np.logaddexp(np.log(weight) + stranger, np.log1p(-weight) + real)
        return np.asarray(np.exp(np.log(weight) + stranger - mixed))


def _entity_persistence(
    frame: pd.DataFrame, entity: np.ndarray, time: np.ndarray, columns: list[str]
) -> tuple[np.ndarray, np.ndarray]:
    """Mean within-entity lag-1 correlation per entity, pooled over columns.

    Standardised values rather than ranks, and pooled across columns before
    correlating, because a single entity offers only a handful of steps per
    column and the question is about the entity, not about any one column.
    """
    order = np.lexsort((time, entity))
    entity_sorted, time_sorted = entity[order], time[order]
    adjacent = _adjacent(entity_sorted, time_sorted)
    previous_all, current_all, owner_all = [], [], []
    for column in columns:
        values = pd.to_numeric(frame[column], errors="coerce").to_numpy(dtype="float64")[order]
        present = np.isfinite(values)
        if present.sum() < 2 or values[present].std() == 0:
            continue
        z = (values - values[present].mean()) / values[present].std()
        usable = adjacent & np.isfinite(z[:-1]) & np.isfinite(z[1:])
        previous_all.append(z[:-1][usable])
        current_all.append(z[1:][usable])
        owner_all.append(entity_sorted[:-1][usable])
    if not owner_all:
        return np.array([]), np.array([])
    previous = np.concatenate(previous_all)
    current = np.concatenate(current_all)
    owner = np.concatenate(owner_all)

    # Per-entity Pearson from grouped sums, so no Python loop over entities.
    codes, index = np.unique(owner, return_inverse=True)
    n = np.bincount(index).astype("float64")
    sp, sc = np.bincount(index, previous), np.bincount(index, current)
    spp, scc = np.bincount(index, previous * previous), np.bincount(index, current * current)
    spc = np.bincount(index, previous * current)
    with np.errstate(invalid="ignore", divide="ignore"):
        cov = spc - sp * sc / n
        var_p, var_c = spp - sp * sp / n, scc - sc * sc / n
        r = cov / np.sqrt(var_p * var_c)
    usable = (n >= 4) & np.isfinite(r)
    return r[usable], codes[usable]


def _shuffled_step_sizes(
    frame: pd.DataFrame,
    entity_codes: np.ndarray,
    time: pd.Series,
    columns: list[str],
    n_shuffles: int,
    rng: np.random.Generator,
) -> np.ndarray:
    """Per-entity step sizes under the within-period shuffle, pooled."""
    blocks, time_values = period_blocks(time), time.to_numpy()
    drawn: list[np.ndarray] = []
    for _ in range(n_shuffles):
        shuffled = shuffle_within_periods(entity_codes, blocks, rng)
        scores, _, _ = _entity_step_sizes(frame, shuffled, time_values, columns)
        if len(scores):
            drawn.append(scores)
    return np.concatenate(drawn) if drawn else np.array([])


def estimate_contamination(
    frame: pd.DataFrame,
    entity: pd.Series,
    time: pd.Series,
    columns: list[str],
    *,
    n_shuffles: int = 5,
    n_bootstrap: int = 100,
    random_state: int = 0,
    confirmed_real: Sequence | None = None,
) -> Contamination:
    """What share of entities were linked to the wrong rows, with an interval.

    `confirmed_real` names entities a person has looked at and confirmed as the
    same entity across periods. They are held in the real component, so a
    restless-but-real entity a reviewer has cleared cannot be counted as a
    stranger again, and the share is re-fitted around what is known.

    Counting entities past a threshold cannot separate "a tenth of the labels
    were swapped" from "a correct key on a panel of restless entities": `crime`
    reads 0.17 on a completely correct key. A mixture can, because one of its
    two components is known rather than fitted. Shuffling entity labels within
    each period produces exactly the score distribution a stranger has, and the
    only questions left are what share of the panel is drawn from it and how
    much tighter the rest sits.

    So each entity is either a stranger, with the shuffled distribution's
    density, or real, with the same shape drawn in by a scale the fit chooses.
    The share is fitted by expectation-maximisation and the scale by a search
    over it; the interval comes from resampling entities.
    """
    entity_codes = entity.to_numpy()
    observed, codes, too_short = _entity_step_sizes(frame, entity_codes, time.to_numpy(), columns)
    if len(observed) < 5:
        return Contamination(entities_too_short=too_short)

    rng = np.random.default_rng(random_state)
    null = _shuffled_step_sizes(frame, entity_codes, time, columns, n_shuffles, rng)
    if not len(null) or null.std() == 0:
        return Contamination()
    real_log = np.log(np.clip(observed, 1e-12, None))
    null_log = np.log(np.clip(null, 1e-12, None))

    fraction, low, high, scale, responsibility = _fit_mixture(
        real_log, null_log, n_bootstrap, rng, held_real=_held_mask(codes, confirmed_real)
    )
    # From the fit, not from the display list, which is capped at 50.
    flagged_codes = codes[np.flatnonzero(responsibility >= 0.5)]
    return _assembled(
        fraction,
        low,
        high,
        scale,
        flagged_codes,
        codes,
        _stranger_check(frame, entity_codes, time, columns, flagged_codes, n_shuffles, rng),
        too_short,
        responsibility,
    )


def _assembled(
    fraction: float,
    low: float,
    high: float,
    scale: float,
    flagged_codes: np.ndarray,
    codes: np.ndarray,
    persistence: tuple[float, float, float, int],
    too_short: int = 0,
    responsibility: np.ndarray | None = None,
) -> Contamination:
    """The estimate, its interval, who was flagged, and how they behave."""
    flagged_mean, null_mean, rest_mean, persistence_scored = persistence
    # The scale running up to the edge of its search range means the real
    # component landed on top of the stranger one: any split of a single
    # distribution fits as well as any other, and the share the search returns
    # is wherever it started rather than anything it found.
    identifiable = scale < IDENTIFIABLE_SCALE
    nan = float("nan")
    return Contamination(
        fraction=fraction if identifiable else nan,
        low=low if identifiable else nan,
        high=high if identifiable else nan,
        scale=scale,
        status=MEASURED if identifiable else NOT_IDENTIFIABLE,
        entities=list(flagged_codes[:50]),
        flagged_persistence=flagged_mean,
        null_persistence=null_mean,
        unflagged_persistence=rest_mean,
        flagged_count=len(flagged_codes),
        scored_count=len(codes),
        persistence_scored=persistence_scored,
        entities_too_short=too_short,
        # Per-entity probabilities only from a fit that separated the two
        # components; otherwise they are wherever the search started.
        stranger_probability=(
            dict(zip(codes.tolist(), responsibility.astype(float).tolist(), strict=True))
            if identifiable and responsibility is not None
            else {}
        ),
    )


def _stranger_check(
    frame: pd.DataFrame,
    entity_codes: np.ndarray,
    time: pd.Series,
    columns: list[str],
    flagged_codes: np.ndarray,
    n_shuffles: int,
    rng: np.random.Generator,
) -> tuple[float, float, float, int]:
    """Mean per-entity persistence of the flagged set, of strangers, and of the rest.

    Three numbers rather than a verdict, because the verdict depends on a
    calibrated margin. Strangers come from the same within-period shuffle the
    rest of the estimate uses, so a common time trend that makes even a
    stranger's rows correlate is present on both sides of the comparison.
    """
    nan = float("nan")
    observed, owners = _entity_persistence(frame, entity_codes, time.to_numpy(), columns)
    scored = len(observed)
    if len(flagged_codes) < 5 or not scored:
        return nan, nan, nan, scored
    keep = np.isin(owners, flagged_codes)
    if keep.sum() < 5 or (~keep).sum() < 5:
        return nan, nan, nan, scored

    blocks, time_values = period_blocks(time), time.to_numpy()
    drawn_means = []
    for _ in range(max(n_shuffles, 5)):
        shuffled = shuffle_within_periods(entity_codes, blocks, rng)
        drawn, _ = _entity_persistence(frame, shuffled, time_values, columns)
        if len(drawn):
            drawn_means.append(float(drawn.mean()))
    null_mean = float(np.mean(drawn_means)) if drawn_means else nan
    return float(observed[keep].mean()), null_mean, float(observed[~keep].mean()), scored


def _held_mask(codes: np.ndarray, confirmed_real: Sequence | None) -> np.ndarray | None:
    """Which entity codes a reviewer has cleared, or None when nobody has."""
    if not confirmed_real:
        return None
    return np.isin(codes, np.asarray(list(confirmed_real), dtype=codes.dtype))


def _fit_mixture(
    real_log: np.ndarray,
    null_log: np.ndarray,
    n_bootstrap: int,
    rng: np.random.Generator,
    held_real: np.ndarray | None = None,
) -> tuple[float, float, float, float, np.ndarray]:
    """Share of strangers, its interval, the real component's scale, and each
    entity's posterior probability of being a stranger (flagged at 0.5 or more).

    `held_real` marks entities pinned to the real component: their stranger
    density is set to nothing, so the fit cannot place them there.
    """
    bandwidth = 1.06 * float(null_log.std()) * len(null_log) ** -0.2
    span = np.concatenate([real_log, null_log])
    grid = np.linspace(span.min() - 4 * bandwidth, span.max() + 4 * bandwidth, KDE_GRID)
    log_density = _kde_on_grid(null_log, bandwidth, grid)

    stranger = _interpolate(real_log, grid, log_density)
    if held_real is not None:
        stranger = np.where(held_real, -np.inf, stranger)
    scales = np.exp(np.linspace(np.log(MIN_SCALE), 0.0, SCALE_CANDIDATES))
    real = np.stack([_interpolate(real_log - np.log(s), grid, log_density) for s in scales])

    weight, likelihood = _expectation_maximisation(stranger, real)
    best = int(np.argmax(likelihood))
    fraction = float(weight[best])
    responsibility = _responsibilities(stranger, real[best], fraction)

    restless = None
    if held_real is not None and held_real.any():
        # What a person confirmed generalises: entities whose scores sit where
        # the confirmed ones sit are restless rather than mislinked. The third
        # component is centred on the confirmed entities' median score and
        # only its weight is fitted.
        restless_scale = float(
            np.clip(np.exp(np.median(real_log[held_real]) - np.median(null_log)), MIN_SCALE, 1.0)
        )
        restless = _interpolate(real_log - np.log(restless_scale), grid, log_density)
        fraction, responsibility = _three_component_share(stranger, real[best], restless)

    low, high = _bootstrap_interval(
        stranger, real, best, scales, restless, fraction, n_bootstrap, rng
    )
    return fraction, low, high, float(scales[best]), responsibility


def _bootstrap_interval(
    stranger: np.ndarray,
    real: np.ndarray,
    best: int,
    scales: np.ndarray,
    restless: np.ndarray | None,
    fraction: float,
    n_bootstrap: int,
    rng: np.random.Generator,
) -> tuple[float, float]:
    """The 2.5th and 97.5th percentiles of the share over resampled entities.

    Under a review the interval is drawn under the three-component fit, so it
    belongs to the number it is printed beside. Otherwise every resample runs
    at once, warm-started from the fitted share and searching only the scales
    near the fitted one: shape (scales, draws, entities).
    """
    if not n_bootstrap:
        return float("nan"), float("nan")
    index = rng.integers(0, len(stranger), (n_bootstrap, len(stranger)))
    if restless is not None:
        draws = np.array(
            [
                _three_component_share(stranger[i], real[best][i], restless[i], iterations=60)[0]
                for i in index
            ]
        )
    else:
        window = slice(
            max(0, best - BOOTSTRAP_SCALE_NEIGHBOURHOOD),
            min(len(scales), best + BOOTSTRAP_SCALE_NEIGHBOURHOOD + 1),
        )
        drawn_weight, drawn_likelihood = _expectation_maximisation(
            stranger[index], real[window][:, index], iterations=40, start=fraction
        )
        draws = drawn_weight[np.argmax(drawn_likelihood, axis=0), np.arange(n_bootstrap)]
    return float(np.percentile(draws, 2.5)), float(np.percentile(draws, 97.5))


def contaminated_fraction(
    frame: pd.DataFrame,
    entity: pd.Series,
    time: pd.Series,
    columns: list[str],
    *,
    n_shuffles: int = 5,
    n_bootstrap: int = 100,
    random_state: int = 0,
) -> tuple[float, float, float]:
    """The estimate and its interval, without the entity list."""
    result = estimate_contamination(
        frame,
        entity,
        time,
        columns,
        n_shuffles=n_shuffles,
        n_bootstrap=n_bootstrap,
        random_state=random_state,
    )
    return result.fraction, result.low, result.high
