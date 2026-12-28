"""Single-ID breaks: one ID whose history becomes a different entity at one date.

The entity score elsewhere in paneldx is a trimmed mean of an entity's steps,
with the largest tenth dropped. That protects a verdict against shocks, and it
makes a single break invisible: a country that split but kept its code, a county
that absorbed a city, a ticker or an airport code handed to someone else - each
is one large step in an otherwise steady history, and the trim drops it.

This module looks for exactly that step, one ID at a time. In outline:

1. **Positions, not values.** Each numeric column is replaced, period by
   period, by the row's normal score within that period's cross-section
   (rank, then the standard normal quantile). Units, inflation and anything
   else that moves every ID together vanish; what is left is where the ID sits
   among the others.
2. **A jump at each candidate date.** For every ID and every date with at least
   `minimum_side` of its rows on each side, the ID's position just before and
   just after are compared, per column, from up to `window` rows each side.
   Each side's level is a median, so a shock lasting less than half a window
   does not move it; with `trend` on, each side's own robust slope (the median
   step) is removed first and both lines are read at the date itself, so an
   entity that starts growing has no jump - only a level that changes at one
   date does. That is a regression-discontinuity estimate, made robust.
3. **Against the panel's own steady entities.** Each column's jump is divided
   by a scale measured on every other candidate date of the same shape in the
   same panel (the same gap, the same window sizes): mostly the same entity
   either side, so the scale says how far a real entity's position moves at a
   date. The scale is matched to that distribution's tail (its 50th, 90th and
   99th percentiles, whichever implies the widest normal), so a column whose
   real moves are heavy-tailed or rare-but-large counts for less. A shift
   shared by many IDs at one date is taken out first: each date's jumps are
   centred on that date's median and shrunk by however much wider that date's
   spread is than the panel's.
4. **Several columns at once.** Switching to another entity moves several
   columns jointly; a stock split or a change of units moves one. The joint
   statistic is the mean squared standardised jump over the columns *after the
   largest `drop_top` are dropped*, so no single column can raise it.
5. **A calibrated p-value.** The statistic's null is fitted from the bulk of
   all candidate dates in the panel (Efron's empirical null: a normal fitted to
   the centre of the log statistic by median and interquartile range), and each
   date's upper-tail p-value read from it. An ID's p-value is its smallest over
   its candidate dates, times the number of dates (Bonferroni), and the IDs are
   then corrected together by Benjamini-Hochberg. An ID whose q-value is at or
   below `alpha` is flagged, with the date, the columns that moved and by how
   much.

What it cannot see: a break inside a gap longer than `max_gap` periods (the
history is scanned as two pieces), a break within `minimum_side` rows of either
end, a switch to an entity that sits where the old one sat in every column, and
a split or merge that changes only one column. It reports suspicion, never a
contradiction: a real entity can change abruptly (an acquisition is a real
merger), and the flags name IDs and dates for a person or an anchor lookup to
settle.
"""

from __future__ import annotations

import math
import warnings
from collections.abc import Sequence
from dataclasses import dataclass, field
from functools import lru_cache

import numpy as np
import pandas as pd

from . import sampling
from .periods import period_positions


@dataclass(frozen=True)
class BreakSettings:
    """Every setting the detector reads. Frozen before its evaluation."""

    # IDs whose Benjamini-Hochberg q-value reaches this are flagged. 0.01, not
    # 0.05: dates of one ID overlap, and at 0.05 the tuning half's clean
    # sub-panels warned 9.5% of the time (results.md).
    alpha: float = 0.01
    # Rows needed on each side of a date before it is a candidate.
    minimum_side: int = 3
    # Rows used on each side, at most.
    window: int = 6
    # Remove each side's own slope before comparing levels.
    trend: bool = True
    # Largest standardised column jumps left out of the joint statistic.
    drop_top: int = 1
    # A gap longer than this many missing periods ends a history; the two
    # pieces are scanned separately.
    max_gap: int = 6
    # No single column's standardised jump counts for more than this.
    score_cap: float = 10.0
    # Fewest candidate dates of one shape from which a scale is measured.
    minimum_reference: int = 30
    # Fewest IDs at one date for that date's own centre and spread to be used.
    macro_minimum_ids: int = 8
    # How a value becomes a position in its period's cross-section: `robust`
    # (robust_positions) or `rank` (normal_scores).
    positions: str = "robust"
    # The null fitted to the panel's own dates: `pareto`, `chi_square` or `lognormal`
    # (see empirical_null_p), and the upper quantile it is matched at.
    null: str = "pareto"
    null_quantile: float = 0.9
    # The IDs with the largest statistics that are tested against a null
    # fitted without their own dates (see _date_p_values). 0 turns it off.
    leave_one_out: int = 100
    # Divide each history's positions by its own step volatility, shrunk
    # towards the panel's with the weight of this many steps (studentized).
    studentize: bool = True
    studentize_prior: float = 5.0
    # Also calibrate each suspicious ID's p-value against the other IDs'
    # (see id_calibrated), keeping the larger.
    id_calibration: bool = True
    # Fewest IDs with a candidate date for the scan to run at all: the key
    # check's own minimum (KeyValidationPolicy.minimum_entities). Fewer cannot
    # say what a steady entity does at a date.
    minimum_ids: int = 20
    # Entity-period cells scanned, at most; a larger panel is sampled by whole
    # IDs and consecutive blocks of periods (paneldx.sampling).
    cells: int = 2_000_000
    entities: int = 200_000
    minimum_periods: int = 30


DEFAULT_SETTINGS = BreakSettings()

# Percentiles of |jump| a scale is matched at, with the normal quantile each
# corresponds to. A distribution with normal tails gives the same scale at all
# three; a heavy-tailed or rare-but-large one gives a wider scale at the top.
_TAIL = ((0.50, 0.6744897501960817), (0.90, 1.6448536269514722), (0.99, 2.5758293035489004))
# Reference values needed before the 99th percentile is trusted.
_TAIL_99_MINIMUM = 100
# Added before taking logs, so a statistic of exactly zero has a finite log.
_LOG_FLOOR = 1e-6
# Candidate dates processed at once, which bounds memory on a large panel.
_CHUNK = 20_000


@dataclass(frozen=True)
class ColumnShift:
    """How one column moved at a suspected break."""

    column: str
    # Standardised jump (step 3 of the module docstring), signed.
    score: float
    # Jump in the column's cross-sectional normal score, signed.
    shift: float
    # Medians of the column's own values in the windows either side.
    before: float
    after: float


@dataclass(frozen=True)
class SuspectedBreak:
    """One ID whose history looks like a different entity from `period` on."""

    entity: str
    # The first period of the history that looks different: the break date.
    period: object
    p_value: float
    q_value: float
    statistic: float
    columns: tuple[ColumnShift, ...] = ()


@dataclass
class BreakScan:
    """What the single-break scan found, and what it covered."""

    measured: bool
    reason: str = ""
    flagged: list[SuspectedBreak] = field(default_factory=list)
    ids_scanned: int = 0
    ids_available: int = 0
    candidates: int = 0
    columns: list[str] = field(default_factory=list)
    alpha: float = DEFAULT_SETTINGS.alpha
    # Per scanned ID: the Bonferroni p-value over its dates, and its q-value.
    p_values: dict[str, float] = field(default_factory=dict)
    q_values: dict[str, float] = field(default_factory=dict)
    sample: str = ""

    @property
    def suspected(self) -> bool:
        return bool(self.measured and self.flagged)

    def suspicion(self) -> dict[str, float]:
        """Per scanned ID, 1 - q: near 1 for a flagged ID, 0 for a clear one."""
        return {name: float(1.0 - min(1.0, q)) for name, q in self.q_values.items()}

    def describe(self, limit: int = 5) -> str:
        """The flagged IDs and their dates, for a sentence or a report row."""
        shown = []
        for item in self.flagged[:limit]:
            moved = ", ".join(c.column for c in item.columns[:3])
            shown.append(f"{item.entity} from {item.period} ({moved}; q = {item.q_value:.2g})")
        more = len(self.flagged) - len(shown)
        return "; ".join(shown) + (f"; and {more} more" if more > 0 else "")


# --- normal distribution, without scipy --------------------------------------

_A = (
    -39.69683028665376,
    220.9460984245205,
    -275.9285104469687,
    138.3577518672690,
    -30.66479806614716,
    2.506628277459239,
)
_B = (
    -54.47609879822406,
    161.5858368580409,
    -155.6989798598866,
    66.80131188771972,
    -13.28068155288572,
)
_C = (
    -0.007784894002430293,
    -0.3223964580411365,
    -2.400758277161838,
    -2.549732539343734,
    4.374664141464968,
    2.938163982698783,
)
_D = (0.007784695709041462, 0.3224671290700398, 2.445134137142996, 3.754408661907416)


def normal_quantile(p: np.ndarray) -> np.ndarray:
    """The standard normal quantile (Acklam's rational approximation, |error| < 1.2e-9)."""
    p = np.asarray(p, dtype="float64")
    out = np.full(p.shape, np.nan)
    low, high = p < 0.02425, p > 1 - 0.02425
    mid = ~low & ~high & np.isfinite(p)
    q = p[mid] - 0.5
    r = q * q
    num = ((((_A[0] * r + _A[1]) * r + _A[2]) * r + _A[3]) * r + _A[4]) * r + _A[5]
    den = ((((_B[0] * r + _B[1]) * r + _B[2]) * r + _B[3]) * r + _B[4]) * r + 1
    out[mid] = q * num / den
    for mask, sign, value in ((low, 1.0, p), (high, -1.0, 1 - p)):
        mask = mask & (p > 0) & (p < 1)
        t = np.sqrt(-2 * np.log(value[mask]))
        num = ((((_C[0] * t + _C[1]) * t + _C[2]) * t + _C[3]) * t + _C[4]) * t + _C[5]
        den = (((_D[0] * t + _D[1]) * t + _D[2]) * t + _D[3]) * t + 1
        out[mask] = sign * num / den
    return out


_ERFC = np.vectorize(math.erfc, otypes=[float])


def normal_upper_tail(z: np.ndarray) -> np.ndarray:
    """P(Z >= z) for a standard normal Z."""
    return np.asarray(0.5 * _ERFC(np.asarray(z, dtype="float64") / math.sqrt(2.0)), dtype="float64")


def benjamini_hochberg(p_values: np.ndarray) -> np.ndarray:
    """Step-up adjusted p-values (q-values), in the input order."""
    p = np.asarray(p_values, dtype="float64")
    n = len(p)
    if not n:
        return p
    order = np.argsort(p)
    ranked = p[order] * n / np.arange(1, n + 1)
    adjusted = np.minimum.accumulate(ranked[::-1])[::-1]
    out = np.empty(n)
    out[order] = np.minimum(adjusted, 1.0)
    return out


# --- the panel, laid out for scanning ----------------------------------------


def scan_columns(frame: pd.DataFrame, key: Sequence[str], time_col: str) -> list[str]:
    """Numeric columns outside the key that take more than one value.

    Text columns are left out: a normal score needs an order. A column that is
    one value almost everywhere is left out for the reason the key check drops
    it (paneldx.keys.near_flat): its spread is set by a handful of rows.
    """
    skip = {*key, time_col}
    out = []
    for column in frame.columns:
        if column in skip or not pd.api.types.is_numeric_dtype(frame[column]):
            continue
        if pd.api.types.is_bool_dtype(frame[column]):
            continue
        present = frame[column].dropna()
        if present.nunique() < 2 or present.value_counts().iloc[0] / len(present) >= 0.99:
            continue
        out.append(column)
    return out


def normal_scores(frame: pd.DataFrame, columns: list[str], period: np.ndarray) -> np.ndarray:
    """Each value's normal score within its period's cross-section, per column."""
    scores = np.full((len(frame), len(columns)), np.nan)
    groups = pd.Series(period, index=frame.index)
    for j, column in enumerate(columns):
        values = pd.to_numeric(frame[column], errors="coerce").astype("float64")
        by_period = values.groupby(groups)
        rank = by_period.rank(method="average")
        count = by_period.transform("count")
        scores[:, j] = normal_quantile(((rank - 0.5) / count).to_numpy())
    return scores


def robust_positions(frame: pd.DataFrame, columns: list[str], period: np.ndarray) -> np.ndarray:
    """Each value's distance from its period's median, in the column's pooled spread.

    A non-negative column is logged first (after adding its smallest positive
    value when it holds zeros), so a doubling is the same distance at any size
    and a change of units is a constant. Centring on each
    period's median removes whatever moved the whole cross-section; the spread
    is pooled over all periods (1.4826 times the median absolute deviation from
    the period medians), so a small cross-section does not make every ID's
    position jitter with its period's own spread.
    """
    out = np.full((len(frame), len(columns)), np.nan)
    groups = pd.Series(period, index=frame.index)
    for j, column in enumerate(columns):
        values = pd.to_numeric(frame[column], errors="coerce").astype("float64")
        present = values.dropna()
        if len(present) and (present >= 0).all() and (present > 0).any():
            # Zeros stay finite: the smallest positive value is added first.
            offset = 0.0 if (present > 0).all() else float(present[present > 0].min())
            values = pd.Series(np.log(values.to_numpy() + offset), index=values.index)
        centred = values - values.groupby(groups).transform("median")
        spread = 1.4826 * float(np.nanmedian(np.abs(centred)))
        if not spread > 0:
            spread = float(np.nanstd(centred)) or 1.0
        out[:, j] = (centred / spread).to_numpy()
    return out


POSITIONS = {"robust": robust_positions, "rank": normal_scores}


@dataclass
class _Layout:
    """Rows sorted by ID then period, cut into histories without long gaps."""

    entity: np.ndarray  # entity code per row
    position: np.ndarray  # period position per row
    segment: np.ndarray  # history piece per row
    start: np.ndarray  # first row of the row's piece
    stop: np.ndarray  # one past the last row of the row's piece
    scores: np.ndarray  # (rows, columns) normal scores
    values: np.ndarray  # (rows, columns) the columns' own values
    order: np.ndarray  # sorted row -> original row


def _layout(entity, position, scores, values, max_gap) -> _Layout:
    order = np.lexsort((position, entity))
    ent, pos = entity[order], position[order]
    new_piece = np.ones(len(ent), dtype=bool)
    new_piece[1:] = (ent[1:] != ent[:-1]) | (pos[1:] - pos[:-1] - 1 > max_gap)
    segment = np.cumsum(new_piece) - 1
    starts = np.flatnonzero(new_piece)
    stops = np.append(starts[1:], len(ent))
    return _Layout(
        ent, pos, segment, starts[segment], stops[segment], scores[order], values[order], order
    )


def studentized(layout: _Layout, prior: float) -> np.ndarray:
    """Positions rescaled by each history's own step volatility, per column.

    A restless entity moves further at every date than a steady one, and judged
    on the panel's scale alone it looks broken at its largest step. Each
    history's volatility is 1.4826 times the median absolute step (per period
    of elapsed time), which one break step among several does not move; it is
    shrunk towards the panel's median volatility with the weight of `prior`
    steps, so a short history is not divided by a noisy number; and the
    positions are divided by its ratio to the panel's. A break is then a step
    large for that entity, not merely large.
    """
    scores = layout.scores
    same = layout.segment[1:] == layout.segment[:-1]
    elapsed = np.maximum(np.diff(layout.position), 1).astype("float64")
    steps = np.abs(np.diff(scores, axis=0)) / np.sqrt(elapsed)[:, None]
    steps[~same] = np.nan
    owner = layout.segment[:-1]
    frame = pd.DataFrame(steps).groupby(owner)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        own = 1.4826 * frame.median()
        count = frame.count()
        panel = np.nanmedian(own.to_numpy(), axis=0)
    panel = np.where(np.isfinite(panel) & (panel > 0), panel, 1.0)
    shrunk = pd.DataFrame(
        np.sqrt((count * own.fillna(0) ** 2 + prior * panel**2) / (count + prior)),
        index=own.index,
    )
    relative = pd.DataFrame(shrunk.to_numpy() / panel, index=shrunk.index)
    ratio = relative.reindex(np.unique(layout.segment)).fillna(1.0).to_numpy()
    ratio = np.where(ratio > 0, ratio, 1.0)
    return np.asarray(scores / ratio[layout.segment])


# --- the jump at a date ------------------------------------------------------


def _side_rows(rows: np.ndarray, layout: _Layout, offsets: np.ndarray, piece: np.ndarray):
    """Row indices at `rows + offsets`, and whether each lies in `piece`."""
    index = rows[:, None] + offsets[None, :]
    inside = (index >= 0) & (index < len(layout.segment))
    clipped = np.clip(index, 0, len(layout.segment) - 1)
    inside &= layout.segment[clipped] == piece[:, None]
    return clipped, inside


def _robust_slope(z: np.ndarray, pos: np.ndarray, inside: np.ndarray) -> np.ndarray:
    """Median step per period within each window, per column; 0 when undefined."""
    dz = np.diff(z, axis=1)
    dp = np.diff(pos, axis=1).astype("float64")
    ok = inside[:, 1:] & inside[:, :-1] & (dp > 0)
    with np.errstate(invalid="ignore", divide="ignore"):
        steps = np.where(ok[:, :, None], dz / dp[:, :, None], np.nan)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        slope = np.nanmedian(steps, axis=1)
    return np.where(np.isfinite(slope), slope, 0.0)


def _level(z, pos, inside, cutoff, trend: bool) -> np.ndarray:
    """A window's robust level per column, read at `cutoff` when `trend` is on."""
    z = np.where(inside[:, :, None], z, np.nan)
    if trend:
        slope = _robust_slope(z, pos, inside)
        z = z - slope[:, None, :] * (pos - cutoff[:, None])[:, :, None]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return np.asarray(np.nanmedian(z, axis=1), dtype="float64")


@dataclass
class _Jumps:
    rows: np.ndarray  # first row after the date
    last_before: np.ndarray  # last row before the date
    jump: np.ndarray  # (n, columns)
    side: np.ndarray  # min rows either side, capped at the window
    gap: np.ndarray  # missing periods between the two sides
    boundary: np.ndarray  # period position of the first row after the date


def _jumps(layout: _Layout, rows: np.ndarray, skip: int, settings: BreakSettings) -> _Jumps:
    """The per-column jump at each date: after-window level minus before-window level.

    The after window starts `skip` rows later than `rows`, which is how a
    same-entity reference across a gap is built from contiguous histories.
    """
    window = settings.window
    before_last = rows - 1
    after_first = rows + skip
    piece = layout.segment[before_last]
    b_idx, b_in = _side_rows(before_last, layout, -np.arange(window)[::-1], piece)
    a_idx, a_in = _side_rows(after_first, layout, np.arange(window), piece)
    cutoff = (layout.position[before_last] + layout.position[after_first]) / 2.0
    before = _level(layout.scores[b_idx], layout.position[b_idx], b_in, cutoff, settings.trend)
    after = _level(layout.scores[a_idx], layout.position[a_idx], a_in, cutoff, settings.trend)
    side = np.minimum(b_in.sum(axis=1), a_in.sum(axis=1))
    gap = layout.position[after_first] - layout.position[before_last] - 1
    return _Jumps(after_first, before_last, after - before, side, gap, layout.position[after_first])


def _candidates(layout: _Layout, skip: int, minimum_side: int) -> np.ndarray:
    """First-after rows of every date with enough rows either side, `skip` rows apart."""
    rows = np.arange(1, len(layout.segment) - skip)
    after = rows + skip
    same = layout.segment[rows - 1] == layout.segment[after]
    enough = (rows - layout.start[rows - 1] >= minimum_side) & (
        layout.stop[after] - after >= minimum_side
    )
    return np.asarray(rows[same & enough])


def _scan_jumps(layout: _Layout, skip: int, settings: BreakSettings) -> _Jumps:
    rows = _candidates(layout, skip, settings.minimum_side)
    parts = [
        _jumps(layout, rows[i : i + _CHUNK], skip, settings) for i in range(0, len(rows), _CHUNK)
    ]
    if not parts:
        empty = np.array([], dtype=int)
        return _Jumps(empty, empty, np.empty((0, layout.scores.shape[1])), empty, empty, empty)
    return _Jumps(
        *(np.concatenate([getattr(p, f) for p in parts]) for f in _Jumps.__dataclass_fields__)
    )


# --- standardising jumps against the panel's own entities --------------------


def _gap_class(gap: np.ndarray) -> np.ndarray:
    """0, 1, 2, then 3-4 and 5 or more: few enough classes to measure each."""
    return np.select([gap <= 2, gap <= 4], [gap, 3], 5).astype(int)


def _macro_adjusted(jumps: _Jumps, settings: BreakSettings) -> np.ndarray:
    """Jumps with what the whole cross-section did at that date taken out.

    Centred on the date's median jump and shrunk by how much wider the date's
    spread is than the panel's, per column. A shift that half the IDs share
    widens its date's spread, and is shrunk back to ordinary; a lone ID's
    break is one value among many and moves neither the median nor the spread.
    """
    jump = jumps.jump.copy()
    contiguous = jumps.gap == 0
    if not contiguous.any():
        return jump
    pooled = _mad(jump[contiguous])
    frame = pd.DataFrame(jump[contiguous])
    by_date = frame.groupby(jumps.boundary[contiguous])
    counts = by_date.size()
    usable = counts.index[counts >= settings.macro_minimum_ids]
    if not len(usable):
        return jump
    centre = by_date.median()
    deviation = (frame - centre.loc[jumps.boundary[contiguous]].to_numpy()).abs()
    spread = 1.4826 * deviation.groupby(jumps.boundary[contiguous]).median().loc[usable]
    centre = centre.loc[usable]
    stretch = np.maximum(1.0, spread.to_numpy() / np.where(pooled > 0, pooled, np.inf))
    lookup = pd.Index(usable).get_indexer(jumps.boundary)
    hit = lookup >= 0
    jump[hit] = (jump[hit] - centre.to_numpy()[lookup[hit]]) / stretch[lookup[hit]]
    return jump


def _mad(values: np.ndarray) -> np.ndarray:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        centre = np.nanmedian(values, axis=0)
        return np.asarray(1.4826 * np.nanmedian(np.abs(values - centre), axis=0))


def tail_scale(values: np.ndarray) -> np.ndarray:
    """Per column, the widest normal scale implied by |values| at the matched percentiles."""
    absolute = np.abs(values)
    n = np.sum(np.isfinite(absolute), axis=0)
    scale = np.zeros(values.shape[1])
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        for level, z in _TAIL:
            implied = np.nanquantile(absolute, level, axis=0) / z
            if level == 0.99:
                implied = np.where(n >= _TAIL_99_MINIMUM, implied, 0.0)
            scale = np.fmax(scale, implied)
    return scale


def _shape(jumps: _Jumps, settings: BreakSettings) -> np.ndarray:
    return np.asarray(_gap_class(jumps.gap) * (settings.window + 1) + jumps.side)


def _scales(
    reference: _Jumps, adjusted: np.ndarray, settings: BreakSettings
) -> dict[int, np.ndarray]:
    """A scale per column for every shape (gap class, window size) with enough reference.

    A shape short of reference borrows from the same gap class's smaller
    windows, which are noisier - the borrowed scale is wider, never narrower -
    and failing that from the whole gap class. A shape that still has too few
    is left out, and its dates are not tested.
    """
    shapes = _shape(reference, settings)
    gaps = _gap_class(reference.gap)
    out: dict[int, np.ndarray] = {}
    for shape in np.unique(shapes):
        gap_class, side = divmod(int(shape), settings.window + 1)
        for chosen in (
            shapes == shape,
            (gaps == gap_class) & (reference.side <= side),
            gaps == gap_class,
        ):
            if chosen.sum() >= settings.minimum_reference:
                scale = tail_scale(adjusted[chosen])
                out[int(shape)] = np.where(scale > 0, scale, np.nan)
                break
    return out


def _standardised(jumps: _Jumps, adjusted, scales, settings) -> np.ndarray:
    shapes = _shape(jumps, settings)
    out = np.full(adjusted.shape, np.nan)
    for shape, scale in scales.items():
        here = shapes == shape
        out[here] = adjusted[here] / scale
    return np.clip(out, -settings.score_cap, settings.score_cap)


def joint_statistic(scores: np.ndarray, drop_top: int) -> np.ndarray:
    """Mean squared score after the `drop_top` largest are dropped; NaN when too few."""
    squared = np.where(np.isfinite(scores), scores**2, np.nan)
    ordered = np.sort(np.where(np.isfinite(squared), squared, -np.inf), axis=1)[:, ::-1]
    present = np.isfinite(squared).sum(axis=1)
    kept = ordered[:, drop_top:]
    total = np.where(np.isfinite(kept), kept, 0.0).sum(axis=1)
    count = present - drop_top
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(count >= 1, total / np.maximum(count, 1), np.nan)


def _upper_gamma(shape: float, x: float) -> float:
    """Regularised upper incomplete gamma Q(shape, x), by series or continued fraction."""
    if x <= 0:
        return 1.0
    log_front = shape * math.log(x) - x - math.lgamma(shape)
    if x < shape + 1:
        term = total = 1.0 / shape
        a = shape
        for _ in range(1000):
            a += 1
            term *= x / a
            total += term
            if abs(term) < abs(total) * 1e-15:
                break
        return max(0.0, 1.0 - total * math.exp(log_front))
    b = x + 1 - shape
    c, d = 1e300, 1 / b
    h = d
    for i in range(1, 1000):
        an = -i * (i - shape)
        b += 2
        d = an * d + b
        d = 1e-300 if abs(d) < 1e-300 else d
        c = b + an / c
        c = 1e-300 if abs(c) < 1e-300 else c
        d = 1 / d
        delta = d * c
        h *= delta
        if abs(delta - 1) < 1e-15:
            break
    return math.exp(log_front) * h


_UPPER_GAMMA = np.vectorize(_upper_gamma, otypes=[float])


def chi_square_upper_tail(x: np.ndarray, df: float) -> np.ndarray:
    """P(X >= x) for X chi-square with `df` (possibly fractional) degrees of freedom."""
    x = np.maximum(np.asarray(x, dtype="float64"), 0.0)
    return np.asarray(_UPPER_GAMMA(df / 2.0, x / 2.0), dtype="float64")


def chi_square_quantile(level: float, df: float) -> float:
    """The `level` quantile of chi-square(df), by bisection on the upper tail."""
    low, high = 0.0, max(10.0, df * 10 + 100)
    for _ in range(80):
        mid = (low + high) / 2
        if 1 - _upper_gamma(df / 2.0, mid / 2.0) < level:
            low = mid
        else:
            high = mid
    return (low + high) / 2


# Degrees of freedom the fit can choose, on a log grid from 0.1 to 1000.
_DF_GRID = np.exp(np.linspace(math.log(0.1), math.log(1000.0), 97))
# The median and 90th percentile of chi-square at each grid point, computed once
# with chi_square_quantile and kept here, because computing them costs seconds
# (tests/unit/test_breaks.py recomputes and compares them).
_MEDIAN_TABLE = (
    1.114775688e-06,
    3.978122401e-06,
    1.264580584e-05,
    3.619249447e-05,
    9.416761942e-05,
    0.0002247112637,
    0.0004957654077,
    0.00101867769,
    0.001962510653,
    0.003566643911,
    0.006149143872,
    0.01010901754,
    0.01592170374,
    0.0241285905,
    0.03532253008,
    0.05013193604,
    0.06920601266,
    0.09320312226,
    0.1227834946,
    0.1586066736,
    0.2013334515,
    0.2516316358,
    0.3101848139,
    0.3777032833,
    0.4549364231,
    0.5426859481,
    0.6418196583,
    0.7532854603,
    0.8781255652,
    1.017490877,
    1.172655658,
    1.345032627,
    1.536188657,
    1.747861302,
    1.981976378,
    2.240666835,
    2.526293175,
    2.84146569,
    3.18906877,
    3.572287575,
    3.994637361,
    4.459995774,
    4.972638417,
    5.537278079,
    6.15910796,
    6.843849342,
    7.597804116,
    8.427912687,
    9.341817766,
    10.34793465,
    11.45552863,
    12.67480027,
    14.01697925,
    15.49442781,
    17.12075451,
    18.91093956,
    20.88147281,
    23.05050556,
    25.43801778,
    28.06600213,
    30.95866651,
    34.14265707,
    37.64730365,
    41.50488992,
    45.75095081,
    50.4245998,
    55.56888921,
    61.23120684,
    67.46371244,
    74.3238182,
    81.8747176,
    90.18596759,
    99.33412924,
    109.4034731,
    120.4867553,
    132.6860723,
    146.1138011,
    160.8936344,
    177.1617205,
    195.0679167,
    214.7771703,
    236.4710381,
    260.3493585,
    286.6320924,
    315.5613498,
    347.4036197,
    382.4522249,
    421.0300245,
    463.4923872,
    510.2304657,
    561.6747992,
    618.29928,
    680.6255185,
    749.2276481,
    824.7376144,
    907.850996,
    999.3334124,
)
_UPPER_90_TABLE = (
    0.1526342278,
    0.1888450493,
    0.2300916596,
    0.2765232864,
    0.3282593399,
    0.3853975387,
    0.4480220985,
    0.5162116648,
    0.5900468082,
    0.6696170039,
    0.7550270898,
    0.8464032465,
    0.9438985686,
    1.047698312,
    1.158024901,
    1.275142793,
    1.399363261,
    1.531049198,
    1.670619987,
    1.818556516,
    1.975406397,
    2.141789447,
    2.318403491,
    2.506030545,
    2.705543454,
    2.917913045,
    3.14421588,
    3.385642698,
    3.643507633,
    3.919258324,
    4.21448703,
    4.530942878,
    4.870545384,
    5.235399397,
    5.627811621,
    6.050308907,
    6.505658468,
    6.996890253,
    7.527321658,
    8.100584841,
    8.720656858,
    9.391892919,
    10.11906305,
    10.9073925,
    11.76260623,
    12.69097791,
    13.69938387,
    14.79536242,
    15.98717917,
    17.28389887,
    18.69546442,
    20.2327838,
    21.90782569,
    23.73372466,
    25.7248968,
    27.89716704,
    30.26790902,
    32.85619914,
    35.68298587,
    38.77127606,
    42.1463399,
    45.83593637,
    49.87056129,
    54.28372019,
    59.11222853,
    64.396542,
    70.18111995,
    76.51482518,
    83.45136393,
    91.04976987,
    99.37493675,
    108.4982045,
    118.4980038,
    129.4605662,
    141.4807043,
    154.6626714,
    169.1211067,
    184.9820757,
    202.3842154,
    221.4799937,
    242.4370963,
    265.4399523,
    290.6914131,
    318.4146004,
    348.8549399,
    382.2823985,
    418.993948,
    459.3162747,
    503.6087631,
    552.2667781,
    605.7252781,
    664.4627912,
    729.0057912,
    799.9335141,
    877.8832578,
    963.5562167,
    1057.723901,
)


@lru_cache(maxsize=8)
def _quantile_table(level: float) -> tuple[np.ndarray, np.ndarray]:
    """The median and the `level` quantile of chi-square at every grid point."""
    if level == 0.9:
        return np.array(_MEDIAN_TABLE), np.array(_UPPER_90_TABLE)
    medians = np.array([chi_square_quantile(0.5, df) for df in _DF_GRID])
    uppers = np.array([chi_square_quantile(level, df) for df in _DF_GRID])
    return medians, uppers


def scaled_chi_square_fit(sample: np.ndarray, level: float) -> tuple[float, float]:
    """Scale a and degrees of freedom v with a * chi-square(v) matching two quantiles.

    The median and the `level` quantile of `sample`, robust to a small share of
    outliers (the breaks) in the sample's upper tail. The ratio of the two
    quantiles fixes v (it falls as v rises), interpolated on a log grid between
    0.1 and 1000 and clamped to it; the median then fixes a.
    """
    median = float(np.median(sample))
    upper = float(np.quantile(sample, level))
    if not median > 0:
        return float("nan"), float("nan")
    medians, uppers = _quantile_table(level)
    ratios = uppers / medians  # decreasing along the grid
    log_df = np.interp(
        -upper / median, -ratios, np.log(_DF_GRID), left=math.log(0.1), right=math.log(1000.0)
    )
    df = float(math.exp(log_df))
    return median / float(np.interp(log_df, np.log(_DF_GRID), medians)), df


def _chi_square_p(statistic: np.ndarray, finite: np.ndarray, level: float) -> np.ndarray:
    """Scaled chi-square p-values, with the statistic's mass at zero kept apart.

    Columns that rarely move (counts, flags) give a statistic of exactly zero
    at many dates, which no chi-square has. The fit is made to the positive
    values only, and a positive value's p-value is the share of dates that are
    positive times its tail probability under that fit; a zero's is 1.
    """
    out = np.full(statistic.shape, np.nan)
    positive = finite[finite > _LOG_FLOOR]
    if len(positive) < 2:
        return out
    scale, df = scaled_chi_square_fit(positive, level)
    if not (np.isfinite(scale) and scale > 0):
        return out
    share = len(positive) / len(finite)
    ok = np.isfinite(statistic)
    out[ok] = np.where(
        statistic[ok] > _LOG_FLOOR, share * chi_square_upper_tail(statistic[ok] / scale, df), 1.0
    )
    return out


# The tail fit reads three percentiles of the panel's date statistics: the
# threshold at 1 - 10a, a middle point at 1 - 5a and the top at 1 - a, with a
# the larger of 1% and five dates. Above the top one nothing is read, so the few
# dates a break lights up cannot shape the null they are tested against. A panel
# needs at least `_TAIL_DATES` dates for the threshold to sit at or above its
# median.
_TAIL_TOP = 0.01
_TAIL_TOP_DATES = 5
_TAIL_DATES = 100
_LN2, _LN10 = math.log(2.0), math.log(10.0)


def pareto_from_percentiles(middle: float, top: float) -> tuple[float, float]:
    """Shape and scale of a generalized Pareto from two excesses over its threshold.

    `middle` and `top` are the excesses at conditional exceedance probabilities
    1/2 and 1/10, which for shape k and scale s are s (2^k - 1) / k and
    s (10^k - 1) / k (Castillo and Hadi 1997 fit by percentiles the same way).
    Their ratio fixes k; it is ln 10 / ln 2 for the exponential (k = 0). The
    shape is floored at 0: a bounded fitted tail would put an end point on the
    null, past which every date is impossible - the anti-conservative mistake -
    and the scale is then the wider of the two the exponential gives.
    """
    if not (middle > 0 and top > middle):
        return 0.0, float("nan")
    ratio = top / middle
    if ratio <= _LN10 / _LN2:
        return 0.0, max(middle / _LN2, top / _LN10)
    low, high = 1e-9, 10.0
    for _ in range(100):
        k = (low + high) / 2
        if (10**k - 1) / (2**k - 1) < ratio:
            low = k
        else:
            high = k
    k = (low + high) / 2
    return k, middle * k / (2**k - 1)


def _pareto_tail_p(
    statistic: np.ndarray, finite: np.ndarray, sorted_already: bool = False
) -> np.ndarray:
    """Peaks over threshold: the empirical distribution below, a fitted tail above.

    The threshold is the panel's upper decile of date statistics (higher up
    when fewer dates would leave five above the top percentile read). Below it
    a date's p-value is the share of dates at least as large; above it, the
    share above the threshold times a generalized Pareto tail (Pickands 1975;
    for permutation p-values, Knijnenburg et al. 2009) fitted to the panel's
    percentiles by pareto_from_percentiles. The tail is the panel's own: a
    panel whose entities often jump has a heavy tail and a high bar, a steady
    one a light tail and a low one. Too few dates for the fit give NaN.
    """
    out = np.full(statistic.shape, np.nan)
    n = len(finite)
    top_share = max(_TAIL_TOP, _TAIL_TOP_DATES / max(n, 1))
    if n < _TAIL_DATES or 10 * top_share > 0.5:
        return out
    ordered = finite if sorted_already else np.sort(finite)
    threshold, middle, top = np.quantile(
        ordered, [1 - 10 * top_share, 1 - 5 * top_share, 1 - top_share]
    )
    shape, scale = pareto_from_percentiles(float(middle - threshold), float(top - threshold))
    if not (np.isfinite(scale) and scale > 0):
        return out
    ok = np.isfinite(statistic)
    x = statistic[ok]
    below = 1.0 - np.searchsorted(ordered, x, side="left") / n
    above = x > threshold
    excess = np.maximum(x - threshold, 0.0) / scale
    tail = (1 + shape * excess) ** (-1 / shape) if shape > 0 else np.exp(-excess)
    out[ok] = np.where(above, 10 * top_share * tail, below)
    return out


def empirical_null_p(
    statistic: np.ndarray,
    method: str = "pareto",
    level: float = 0.9,
    reference: np.ndarray | None = None,
) -> np.ndarray:
    """Upper-tail p-values for each date's statistic from a null fitted to the panel's bulk.

    Efron (2004): when a theoretical null does not fit - columns correlate,
    panels differ - the centre of the observed statistics, which is mostly
    null, fixes it. Only the bulk is used (the median and the `level`
    quantile, or the interquartile range), so the few breaks in the tail have
    no say in the fit.

    - `chi_square`: the statistic is a mean of squared standardised scores, a
      quadratic form, which Box (1954) showed is close to a scaled chi-square
      a * chi-square(v); a and v are matched to the median and the `level`
      quantile.
    - `pareto`: the panel's own upper decile, with a generalized Pareto tail
      fitted to it (see _pareto_tail_p). The only one of the three that reads
      the tail's shape from the panel instead of assuming it.
    - `lognormal`: a normal fitted to the centre of log(statistic). Its tail is
      far heavier than a chi-square's, so it is the more conservative of the two.

    `reference` is what the null is fitted to, `statistic` by default; the
    scan passes the panel's dates without the tested ID's own (leave one out).
    """
    pool = statistic if reference is None else reference
    finite = pool[np.isfinite(pool)]
    out = np.full(statistic.shape, np.nan)
    if len(finite) < 2:
        return out
    if method == "chi_square":
        return _chi_square_p(statistic, finite, level)
    if method == "pareto":
        return _pareto_tail_p(statistic, finite)
    logged = np.log(statistic + _LOG_FLOOR)
    centre = float(np.median(np.log(finite + _LOG_FLOOR)))
    q1, q3 = np.quantile(np.log(finite + _LOG_FLOOR), [0.25, 0.75])
    spread = float(q3 - q1) / 1.3489795003921634
    if not spread > 0:
        return out
    return normal_upper_tail((logged - centre) / spread)


# --- the scan ----------------------------------------------------------------


def detect_breaks(
    df: pd.DataFrame,
    key: str | Sequence[str],
    time_col: str,
    *,
    settings: BreakSettings = DEFAULT_SETTINGS,
    random_state: int = 0,
) -> BreakScan:
    """Scan every ID for one date at which its history becomes another entity's.

    See the module docstring for the method. Returns a `BreakScan`; its
    `flagged` list holds the IDs whose q-value reaches `settings.alpha`, each
    with its estimated break date (the first period of the new history), its
    p- and q-value and the columns that moved, largest first.
    """
    key = (key,) if isinstance(key, str) else tuple(key)
    missing = [c for c in (*key, time_col) if c not in df.columns]
    if missing:
        raise KeyError(f"columns not in frame: {missing}")
    work = df.dropna(subset=[*key, time_col])
    work = work.drop_duplicates(subset=[*key, time_col]).reset_index(drop=True)
    columns = scan_columns(work, key, time_col)
    scan = BreakScan(measured=False, columns=columns, alpha=settings.alpha)
    if len(columns) < settings.drop_top + 1:
        scan.reason = (
            f"{len(columns)} numeric column(s); at least {settings.drop_top + 1} are needed "
            "so that no single column decides"
        )
        return scan
    entity = work.groupby(list(key), sort=False).ngroup()
    position = period_positions(work[time_col])
    scan.ids_available = int(entity.nunique())
    work, entity, position, taken = sampling.take(
        work,
        entity,
        position,
        max_cells=settings.cells,
        max_entities=settings.entities,
        minimum_periods=settings.minimum_periods,
        random_state=random_state,
    )
    scan.sample = taken.describe()
    return _scan(scan, work, key, time_col, entity, position, columns, settings)


def _labels(work: pd.DataFrame, key: Sequence[str]) -> np.ndarray:
    if len(key) > 1:
        return work[list(key)].astype(str).agg("|".join, axis=1).to_numpy()
    return work[key[0]].astype(str).to_numpy()


def _scan(scan: BreakScan, work, key, time_col, entity, position, columns, settings) -> BreakScan:
    values = work[columns].apply(pd.to_numeric, errors="coerce").to_numpy(dtype="float64")
    scores = POSITIONS[settings.positions](work, columns, position.to_numpy())
    layout = _layout(entity.to_numpy(), position.to_numpy(), scores, values, settings.max_gap)
    if settings.studentize:
        layout.scores = studentized(layout, settings.studentize_prior)
    observed = _scan_jumps(layout, 0, settings)
    scan.candidates = len(observed.rows)
    if scan.candidates < settings.minimum_reference:
        scan.reason = (
            f"{scan.candidates} candidate dates with {settings.minimum_side} rows either side; "
            f"at least {settings.minimum_reference} are needed to measure what a steady "
            "entity does"
        )
        return scan
    owners = layout.entity[observed.rows]
    if len(np.unique(owners)) < settings.minimum_ids:
        scan.reason = (
            f"{len(np.unique(owners))} IDs have {2 * settings.minimum_side} or more rows; "
            f"at least {settings.minimum_ids} are needed"
        )
        return scan

    reference = _reference(layout, observed, settings)
    statistic, scores_at = _statistic(observed, reference, settings)
    owners = layout.entity[observed.rows]
    p_date = _date_p_values(statistic, owners, settings)
    scan.measured = _per_id(
        scan, work, key, time_col, layout, observed, statistic, scores_at, p_date, settings
    )
    return scan


def _reference(layout: _Layout, observed: _Jumps, settings: BreakSettings) -> _Jumps:
    """Observed dates plus same-entity jumps across gaps, built by skipping rows.

    A date with a gap between its two windows is compared with steady entities
    across a gap of the same length, which a contiguous history supplies by
    skipping rows. That is what a same entity leaving and coming back looks like.
    """
    needed = sorted({int(c) for c in np.unique(_gap_class(observed.gap)) if c > 0})
    parts = [observed]
    for gap_class in needed:
        skip = {1: 1, 2: 2, 3: 3, 5: 5}[gap_class]
        made = _scan_jumps(layout, skip, settings)
        parts.append(made)
    if len(parts) == 1:
        return observed
    return _Jumps(
        *(np.concatenate([getattr(p, f) for p in parts]) for f in _Jumps.__dataclass_fields__)
    )


def _statistic(observed: _Jumps, reference: _Jumps, settings: BreakSettings):
    adjusted_reference = _macro_adjusted(reference, settings)
    scales = _scales(reference, adjusted_reference, settings)
    adjusted = adjusted_reference[: len(observed.rows)]
    standardised = _standardised(observed, adjusted, scales, settings)
    return joint_statistic(standardised, settings.drop_top), standardised


def _positions_in(ordered: np.ndarray, values: np.ndarray) -> np.ndarray:
    """Distinct indices in sorted `ordered` holding `values`, ties counted one each."""
    values = np.sort(values)
    left = np.searchsorted(ordered, values, side="left")
    _, first = np.unique(values, return_index=True)
    starts = np.repeat(first, np.diff(np.append(first, len(values))))
    return np.asarray(left + np.arange(len(values)) - starts)


def _date_p_values(statistic: np.ndarray, owners: np.ndarray, settings) -> np.ndarray:
    """Each date's p-value; for the most suspicious IDs, against a null without them.

    A break lights up a run of neighbouring dates (every window that straddles
    it), and they sit in exactly the tail the null is fitted to, so an ID
    fitted against itself hides its own break. The `leave_one_out` IDs with the
    largest statistics are therefore tested against a null fitted to every
    other ID's dates. The rest keep the panel-wide fit, which includes their
    own dates and so is the more conservative of the two.
    """
    p = empirical_null_p(statistic, settings.null, settings.null_quantile)
    if not settings.leave_one_out:
        return p
    top = pd.Series(statistic).groupby(owners).max().nlargest(settings.leave_one_out)
    finite = np.isfinite(statistic)
    ordered = np.sort(statistic[finite])
    for owner in top.index:
        mine = owners == owner
        own = statistic[mine & finite]
        if settings.null == "pareto":
            # The panel's sorted dates less this ID's own: no re-sort needed.
            rest = np.delete(ordered, _positions_in(ordered, own))
            p[mine] = _pareto_tail_p(statistic[mine], rest, sorted_already=True)
        else:
            p[mine] = empirical_null_p(
                statistic[mine], settings.null, settings.null_quantile, statistic[~mine]
            )
    return p


# How many of the most suspicious IDs id_calibrated scores against the rest.
_ID_CALIBRATION_TOP = 100


def id_calibrated(p_id: np.ndarray, top: int) -> np.ndarray:
    """Each suspicious ID's p-value against the panel's other IDs' p-values.

    The date-level null treats dates as separate draws; an ID's dates overlap
    (every window shares rows with its neighbours), so its smallest p-value
    over them can be smaller than the Bonferroni count allows for. The IDs
    themselves are the cleaner replicates: on a panel with few breaks, the
    other IDs show how small a Bonferroni p-value gets without one. The `top`
    smallest are therefore also scored against the rest, as -log p with a
    Pareto tail fitted to the other IDs' values (leave one out), and the scan
    keeps the larger of the two p-values - valid if either reference is.
    Returns NaN where there are too few IDs to fit a tail (the scan then keeps
    the date-level p-value alone).
    """
    out = np.full(len(p_id), np.nan)
    if len(p_id) <= _TAIL_DATES:
        return out
    x = -np.log(np.maximum(p_id, 1e-300))
    ordered = np.sort(x)
    for i in np.argsort(-x)[:top]:
        rest = np.delete(ordered, _positions_in(ordered, x[i : i + 1]))
        out[i] = _pareto_tail_p(x[i : i + 1], rest, sorted_already=True)[0]
    return out


def _per_id(
    scan, work, key, time_col, layout, observed, statistic, scores_at, p_date, settings
) -> bool:
    """Each ID's best date, its Bonferroni p-value, and Benjamini-Hochberg across IDs."""
    testable = np.isfinite(p_date)
    owners = layout.entity[observed.rows]
    frame = pd.DataFrame(
        {"owner": owners[testable], "p": p_date[testable], "statistic": statistic[testable]}
    )
    frame["candidate"] = np.flatnonzero(testable)
    if frame.empty:
        scan.reason = (
            f"{len(observed.rows)} candidate dates; the null's tail is read from at least "
            f"{_TAIL_DATES}"
            if len(observed.rows) < _TAIL_DATES
            else "no candidate date had a measurable scale"
        )
        return False
    # The largest statistic is the smallest p; ranking on the statistic keeps
    # the order where several p-values underflow to the same tiny number.
    best = frame.loc[frame.groupby("owner")["statistic"].idxmax()]
    dates = frame.groupby("owner").size()
    p_id = np.minimum(1.0, best["p"].to_numpy() * dates.loc[best["owner"]].to_numpy())
    if settings.id_calibration:
        p_id = np.fmax(p_id, id_calibrated(p_id, _ID_CALIBRATION_TOP))
    q_id = benjamini_hochberg(p_id)
    labels = _labels(work, key)[layout.order]
    names = labels[observed.rows[best["candidate"].to_numpy()]]
    scan.ids_scanned = len(names)
    scan.p_values = dict(zip(names, p_id.tolist(), strict=True))
    scan.q_values = dict(zip(names, q_id.tolist(), strict=True))
    times = work[time_col].to_numpy()[layout.order]
    candidate_of = {int(row): i for i, row in enumerate(observed.rows) if testable[i]}
    flagged = []
    for name, p, q, candidate in zip(names, p_id, q_id, best["candidate"].to_numpy(), strict=True):
        if q > settings.alpha:
            continue
        candidate = refined_date(layout, observed, scores_at, candidate, candidate_of, settings)
        row = observed.rows[candidate]
        flagged.append(
            SuspectedBreak(
                entity=str(name),
                period=times[row],
                p_value=float(p),
                q_value=float(q),
                statistic=float(statistic[candidate]),
                columns=_evidence(layout, observed, scores_at, candidate, scan.columns, settings),
            )
        )
    scan.flagged = sorted(flagged, key=lambda item: (item.q_value, item.entity))
    return True


def refined_date(layout, observed, scores_at, candidate, candidate_of, settings) -> int:
    """The break date within the best date's neighbourhood, by least squares.

    Median windows make a plateau: a date one or two rows off still has most
    of each window on the right side. Within `window - 1` rows of the best date,
    the date that minimises the squared error of a two-level fit to the ID's
    positions nearby (each column in its own scale, the most-moved column left
    out as in the statistic) is the least-squares change-point estimate (Bai
    1994), which is sharp exactly at the break.
    """
    best_row = int(observed.rows[candidate])
    jump, score = observed.jump[candidate], scores_at[candidate]
    with np.errstate(invalid="ignore", divide="ignore"):
        scale = np.abs(jump / score)
    usable = np.isfinite(scale) & (scale > 0) & (np.abs(score) < settings.score_cap)
    if usable.sum() > settings.drop_top:
        ranked = np.argsort(-np.where(usable, np.abs(score), -1.0))
        usable[ranked[: settings.drop_top]] = False
    if not usable.any():
        return int(candidate)
    reach = settings.window - 1
    lo = max(int(layout.start[best_row]), best_row - 2 * settings.window)
    hi = min(int(layout.stop[best_row]), best_row + 2 * settings.window)
    local = layout.scores[lo:hi][:, usable] / scale[usable]
    best, best_error = int(candidate), np.inf
    for row in range(max(lo + 1, best_row - reach), min(hi, best_row + reach + 1)):
        if row not in candidate_of:
            continue
        before, after = local[: row - lo], local[row - lo :]
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            error = np.nansum((before - np.nanmean(before, axis=0)) ** 2) + np.nansum(
                (after - np.nanmean(after, axis=0)) ** 2
            )
        if error < best_error:
            best, best_error = candidate_of[row], error
    return best


def _evidence(layout, observed, scores_at, candidate, columns, settings) -> tuple[ColumnShift, ...]:
    """The columns that moved at a date, largest standardised jump first."""
    row, last = observed.rows[candidate], observed.last_before[candidate]
    start, stop = layout.start[row], layout.stop[row]
    before = layout.values[max(start, last - settings.window + 1) : last + 1]
    after = layout.values[row : min(stop, row + settings.window)]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        before_median, after_median = np.nanmedian(before, axis=0), np.nanmedian(after, axis=0)
    score = scores_at[candidate]
    order = np.argsort(-np.where(np.isfinite(score), np.abs(score), -1.0))
    return tuple(
        ColumnShift(
            column=columns[j],
            score=float(score[j]),
            shift=float(observed.jump[candidate, j]),
            before=float(before_median[j]),
            after=float(after_median[j]),
        )
        for j in order
        if np.isfinite(score[j])
    )
