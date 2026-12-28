"""The shape rule (F2) as experiment E1 ran it. Not part of paneldx.

This module reproduces E1 (`validation/results/experiments/e1/plan.json`); no
code in ``paneldx/`` imports it. The shape rule was an opt-in variant of the
second-source lookup, shipped in no release. E1 found that it raises misses on
rekeyed panels (gate E1-e failed) and does not transfer between panels
(`validation/results/experiments/e1/run/summary.md`), so it was removed from
``paneldx.lookup`` before 0.7.0 and kept here, unchanged in what it computes,
so the experiment's rule, rule hashes and answers can still be built and read.

E1 ran at commit b7e32ce, where this code lived in ``paneldx/lookup.py``
(``LookupRule(..., shape=Shape())``). The runner refuses code other than the
code recorded in plan.json, so a run of the shards is a run from that commit;
this module keeps the experiment's rule-hash check, its tests and its merge
step working on later code.

**The rule.** R3 answers "not one entity" when *any single period* is beyond
the tolerance, so a 6% level difference held for thirty years and a switch to
another entity's rows give the same answer. ``ShapeRule(..., shape=Shape())``
replaces R3 for relative checks with a question about the series as a whole:
does the ID's series track the official one up to a stable or slowly moving
level difference? With r_t = log(x_t / o_t) and d_t = r_t - r_{t-1} over the
window, the ID is "one entity" only if

1. **level**: |median r| <= ``level`` (default log 2);
2. **steps and blips**: the jumps in d (points more than ``kappa`` robust
   standard deviations, and at least ``jump_min``, from the median of d) are
   at most ``max_blips`` isolated one-period blips and at most ``max_steps``
   level steps, each step no larger than ``max_step``; a larger step is
   ``ratio_break``, more jumps than that ``ratio_erratic``;
3. **stability**: the robust standard deviation (1.4826 MAD) of d outside the
   jumps is at most ``tau``, else ``ratio_erratic``;
4. **co-movement**: with at least ``comove_periods`` periods and an official
   series that moves (coefficient of variation of its log growth above
   ``comove_cv``), the correlation of the two log growth series outside the
   jumps is at least ``rho_min``, else ``growth_mismatch``.

R1 and R2 are paneldx's. With fewer than ``min_periods`` comparable periods, a
non-positive value, or an absolute check, the check falls back to R3's
tolerance (clause ``value``) and says so.
"""

from __future__ import annotations

import math
from collections.abc import Hashable, Mapping
from dataclasses import asdict, dataclass, field

import numpy as np
import pandas as pd

from paneldx.lookup import (
    DUPLICATE_PERIOD,
    MISSING_PERIOD,
    RELATIVE,
    UNRESOLVED,
    VALUE,
    WINDOW_FROM_FIRST,
    Check,
    Lookup,
    LookupRule,
    Reason,
    _coverage_reasons,
    _value_reasons,
)
from paneldx.lookup import answer_all as _r3_answer_all

# Shape-rule clauses, reported in place of VALUE for the checks they judge.
LEVEL = "level"
RATIO_BREAK = "ratio_break"
RATIO_ERRATIC = "ratio_erratic"
GROWTH_MISMATCH = "growth_mismatch"
SHAPE_CLAUSES = (LEVEL, RATIO_BREAK, RATIO_ERRATIC, GROWTH_MISMATCH)
# Order in which clauses are reported as the answer's ``clause`` (as at b7e32ce).
CLAUSES = (UNRESOLVED, MISSING_PERIOD, DUPLICATE_PERIOD, *SHAPE_CLAUSES, VALUE)

# Defaults on the log scale: a factor of 2, a 15% step.
LOG_2 = math.log(2.0)
LOG_1_15 = math.log(1.15)


@dataclass(frozen=True)
class Shape:
    """Parameters of the shape rule (F2), all on the log ratio r = log(x / o).

    Fixed a priori, before the rule was run on any panel: a level within a
    factor of 2; year-on-year changes of r with a robust sd of at most 0.02;
    jumps beyond 4 robust sd and at least 0.03; one rebase step of at most 15%;
    one one-period blip; co-movement checked from 8 periods when the official
    series' growth varies (CV above 0.5), requiring a correlation of 0.3.
    """

    level: float = LOG_2
    tau: float = 0.02
    kappa: float = 4.0
    jump_min: float = 0.03
    max_step: float = LOG_1_15
    max_steps: int = 1
    max_blips: int = 1
    min_periods: int = 6
    comove_periods: int = 8
    comove_cv: float = 0.5
    rho_min: float = 0.3

    def __post_init__(self) -> None:
        if min(self.level, self.tau, self.kappa, self.jump_min, self.max_step) <= 0:
            raise ValueError("shape level, tau, kappa, jump_min and max_step must be > 0")
        if min(self.max_steps, self.max_blips) < 0 or self.min_periods < 3:
            raise ValueError("max_steps and max_blips must be >= 0 and min_periods >= 3")


@dataclass(frozen=True)
class ShapeRule(LookupRule):
    """A lookup rule whose relative checks are judged by the shape rule.

    Its description is the R3 rule's plus ``"shape"``, exactly as b7e32ce's
    ``LookupRule(..., shape=Shape())`` described itself, so its ``rule_hash`` is
    the one E1's plan.json registered."""

    shape: Shape = field(default_factory=Shape)

    def describe(self) -> dict:
        return {**super().describe(), "shape": asdict(self.shape)}


@dataclass(frozen=True)
class ShapeLookup(Lookup):
    """A lookup with the shape-rule statistics per check column (not part of equality)."""

    stats: Mapping[str, Mapping[str, float]] = field(default_factory=dict, compare=False)


def _unresolved(detail: str) -> ShapeLookup:
    return ShapeLookup(True, UNRESOLVED, 0, (Reason(UNRESOLVED, detail),))


def lookup(
    rows: pd.DataFrame,
    time_col: str,
    official: pd.DataFrame | None,
    rule: ShapeRule,
    panel_periods: np.ndarray,
) -> ShapeLookup:
    """One lookup under the shape rule: R1 and R2 as paneldx, F2 in place of R3."""
    if rule.window == WINDOW_FROM_FIRST:
        if rows.empty:
            return _unresolved("the ID has no rows")
        panel_periods = panel_periods[panel_periods >= rows[time_col].min()]
    if official is None or official.empty:
        return _unresolved("the ID maps to no entity with an official record")
    primary = rule.checks[0].official
    present = official.index[np.isfinite(official[primary].to_numpy(dtype=float))]
    window = np.intersect1d(np.asarray(present), panel_periods)
    if len(window) == 0:
        return _unresolved("the official record and the panel share no period")
    in_window = rows[rows[time_col].isin(window)]
    counts = in_window[time_col].value_counts()
    reasons = _coverage_reasons(window, counts)
    stats: dict[str, dict[str, float]] = {}
    if not any(r.clause == DUPLICATE_PERIOD for r in reasons):
        # Two rows in one period already answer "not one entity"; a series with
        # two values in a period has no shape to judge.
        reasons += _shape_reasons(in_window, time_col, official, rule, stats)
    if not reasons:
        return ShapeLookup(False, "", int(len(window)), (), stats)
    first = min(reasons, key=lambda r: CLAUSES.index(r.clause)).clause
    compared = len(counts) if first in (MISSING_PERIOD, DUPLICATE_PERIOD) else len(window)
    return ShapeLookup(True, first, int(compared), tuple(reasons), stats)


def answer_all(
    df: pd.DataFrame,
    key: str,
    time_col: str,
    crosswalk: Mapping,
    official: pd.DataFrame,
    rule: LookupRule,
) -> dict[Hashable, Lookup]:
    """Every ID's lookup: a ``ShapeRule`` here, any other rule by ``paneldx.lookup``."""
    if not isinstance(rule, ShapeRule):
        return _r3_answer_all(df, key, time_col, crosswalk, official, rule)
    periods = np.sort(np.asarray(pd.unique(df[time_col].dropna())))
    known = set(official.index.get_level_values(0))
    out: dict[Hashable, Lookup] = {}
    for ident, rows in df.groupby(key, sort=False):
        entity = crosswalk.get(ident)
        record = pd.DataFrame(official.loc[entity]) if entity in known else None
        out[ident] = lookup(rows, time_col, record, rule, periods)
    return out


def _shape_reasons(
    in_window: pd.DataFrame,
    time_col: str,
    official: pd.DataFrame,
    rule: ShapeRule,
    stats: dict,
) -> list[Reason]:
    """F2: each relative check judged by the shape of its log ratio; R3 where there is none."""
    shape = rule.shape
    ordered = in_window.sort_values(time_col, kind="stable")
    times = ordered[time_col].to_numpy()
    aligned = official.reindex(times)
    out: list[Reason] = []
    for check in rule.checks:
        x = pd.to_numeric(ordered[check.panel], errors="coerce").to_numpy(dtype=float)
        o = pd.to_numeric(aligned[check.official], errors="coerce").to_numpy(dtype=float)
        both = np.isfinite(x) & np.isfinite(o)
        why = _no_shape(check, x[both], o[both], shape)
        if why:
            out += _value_reasons(ordered, time_col, official, (check,))
            out = [_fallback(r, why) if r.check == check.panel else r for r in out]
            stats[check.panel] = {"periods": float(both.sum()), "shape": 0.0}
            continue
        fired, stats[check.panel] = shape_test(x[both], o[both], shape)
        out += [Reason(c, f"{check.panel}: {d}", (), check.panel) for c, d in fired]
    return out


def _no_shape(check: Check, x: np.ndarray, o: np.ndarray, shape: Shape) -> str:
    """Why a check cannot be judged by its shape ("" when it can)."""
    if check.kind != RELATIVE:
        return "an absolute check"
    if len(x) < shape.min_periods:
        return f"{len(x)} comparable periods, fewer than {shape.min_periods}"
    if (x <= 0).any() or (o <= 0).any():
        return "a value at or below zero"
    return ""


def _fallback(reason: Reason, why: str) -> Reason:
    if reason.clause != VALUE or "shape rule not applied" in reason.detail:
        return reason
    detail = f"{reason.detail} (shape rule not applied: {why}; R3 tolerance used)"
    return Reason(reason.clause, detail, reason.periods, reason.check)


def _robust_sd(values: np.ndarray) -> float:
    if len(values) == 0:
        return 0.0
    return float(1.4826 * np.median(np.abs(values - np.median(values))))


def _jumps(d: np.ndarray, shape: Shape) -> tuple[list[int], list[int], float]:
    """Indices of d that are one-period blips (jump and reversal) and level steps.

    A jump is a change of the log ratio more than ``kappa`` robust sd (and at
    least ``jump_min``) from the median change. Two adjacent jumps of opposite
    sign that cancel are one blip; a jump on the first or last change is a blip
    (a revised end value cannot be told from a step there); the rest are steps.
    Returns (blip indices, step indices, threshold).
    """
    centre = float(np.median(d))
    threshold = max(shape.kappa * _robust_sd(d), shape.jump_min)
    dev = d - centre
    jumped = set(np.flatnonzero(np.abs(dev) > threshold).tolist())
    blips: list[int] = []
    steps: list[int] = []
    for t in sorted(jumped):
        if t in blips:
            continue
        nxt = t + 1
        if nxt in jumped and dev[t] * dev[nxt] < 0 and abs(dev[t] + dev[nxt]) <= threshold:
            blips += [t, nxt]
        elif t in (0, len(d) - 1):
            blips.append(t)
        else:
            steps.append(t)
    return blips, steps, threshold


def shape_test(
    x: np.ndarray, o: np.ndarray, shape: Shape
) -> tuple[list[tuple[str, str]], dict[str, float]]:
    """The shape rule on one positive series and its official counterpart, in period order.

    Returns the clauses that fired, each with a sentence, and the statistics.
    An empty list means "tracks one entity up to a stable or slowly moving level".
    """
    r = np.log(x) - np.log(o)
    d = np.diff(r)
    blips, steps, threshold = _jumps(d, shape)
    centre = float(np.median(d))
    quiet = np.delete(d, blips + steps)
    stats = {
        "periods": float(len(r)),
        "median_log_ratio": float(np.median(r)),
        "jump_threshold": threshold,
        "blips": float(_count_blips(blips)),
        "steps": float(len(steps)),
        "largest_step": float(max((abs(d[t] - centre) for t in steps), default=0.0)),
        "sd_change": _robust_sd(quiet),
    }
    fired: list[tuple[str, str]] = []
    if abs(stats["median_log_ratio"]) > shape.level:
        fired.append(
            (LEVEL, f"median log ratio {stats['median_log_ratio']:+.3f} beyond {shape.level:.3f}")
        )
    if stats["largest_step"] > shape.max_step:
        fired.append(
            (
                RATIO_BREAK,
                f"a level step of {stats['largest_step']:.3f} beyond {shape.max_step:.3f}",
            )
        )
    erratic = _erratic(stats, shape)
    if erratic:
        fired.append((RATIO_ERRATIC, erratic))
    mismatch = _comovement(x, o, sorted(blips + steps), shape, stats)
    if mismatch:
        fired.append((GROWTH_MISMATCH, mismatch))
    return fired, stats


def _count_blips(blips: list[int]) -> int:
    """Blips are stored as their indices; an adjacent pair is one blip."""
    count, t = 0, 0
    ordered = sorted(blips)
    while t < len(ordered):
        pair = t + 1 < len(ordered) and ordered[t + 1] == ordered[t] + 1
        count += 1
        t += 2 if pair else 1
    return count


def _erratic(stats: dict[str, float], shape: Shape) -> str:
    """Why the ratio is unstable, or ""."""
    if stats["blips"] > shape.max_blips or stats["steps"] > shape.max_steps:
        return (
            f"{stats['blips']:.0f} blips and {stats['steps']:.0f} steps, more than "
            f"{shape.max_blips} and {shape.max_steps}"
        )
    if stats["sd_change"] > shape.tau:
        return f"robust sd of the ratio's change {stats['sd_change']:.4f} beyond {shape.tau:g}"
    return ""


def _comovement(
    x: np.ndarray, o: np.ndarray, jumps: list[int], shape: Shape, stats: dict[str, float]
) -> str:
    """Whether the two series' growth moves together, where the official one moves."""
    if len(x) < shape.comove_periods:
        return ""
    gx = np.delete(np.diff(np.log(x)), jumps)
    go = np.delete(np.diff(np.log(o)), jumps)
    mean = abs(float(np.mean(go))) if len(go) else 0.0
    spread = float(np.std(go)) if len(go) else 0.0
    cv = math.inf if mean == 0 else spread / mean
    stats["official_growth_cv"] = cv
    if len(go) < 3 or cv <= shape.comove_cv or spread == 0 or float(np.std(gx)) == 0:
        return ""
    rho = float(np.corrcoef(gx, go)[0, 1])
    stats["growth_correlation"] = rho
    if rho < shape.rho_min:
        return f"growth correlation {rho:.2f} below {shape.rho_min:g}"
    return ""
