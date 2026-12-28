"""The second-source lookup: does an ID's rows agree with the official record it claims?

Stage 2's anchor asks, for a few drawn IDs, whether all the rows under the ID
belong to one real entity. When the entity has an official record in a second
source (a statistical office, a registry, another issuer's release), the
question can be answered by a fixed rule instead of by hand. This module is
that rule, as the validation runs of protocol 3.32.1-3.33.1 applied it.

**The rule.** An ID is answered "not one entity" when any clause fires:

- **R1 unresolved**: the ID does not map to an entity of the source (the
  crosswalk has no entry, the source has no record for the entity, or the
  record and the panel share no period);
- **R2 coverage**: inside the window where the official record has a value and
  the panel has rows, the ID is missing a period, or has two rows in one
  (a merge shows up here, and so does a split's fragment);
- **R3 tolerance**: in at least one period of that window, a compared value
  differs from the official one by more than the declared tolerance.

The answer names the first clause that fired, in the order R1, R2 missing,
R2 duplicate, R3, exactly as the harness rule did; ``reasons`` lists every
clause that fired, each with the periods it fired in, so a reader can see
whether a dispute is one blip or a whole history.

**The window.** ``window="panel"`` (3.32.1) compares every period in which the
panel has rows; ``window="from_first"`` (3.33.0) starts at the ID's own first
period, so an entity that enters an unbalanced panel late is not "missing" the
years before it. On a balanced panel the two coincide for every undamaged ID.

**What a lookup's error means for the anchor.** A lookup is a measuring
instrument with two error rates: a *false alarm* answers "not one entity" for
a correct ID (a definitional or vintage difference beyond the tolerance), and
a *miss* answers "one entity" for a mislinked ID (the mix-up happens to fall
inside the tolerance). The anchor's ``fail`` test needs a bound on the first,
its ``verified`` bound a bound on the second; ``paneldx.sources`` measures
both. A tolerance is chosen from documentation, before any value is
compared, and is part of the rule: changing it makes a different instrument.

``rule_hash`` identifies a rule (its checks, tolerances and window) so a
measured error rate can be tied to the exact rule it was measured for.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Hashable, Mapping
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

UNRESOLVED = "unresolved"
MISSING_PERIOD = "missing_period"
DUPLICATE_PERIOD = "duplicate_period"
VALUE = "value"
# Order in which clauses are reported as the answer's ``clause``.
CLAUSES = (UNRESOLVED, MISSING_PERIOD, DUPLICATE_PERIOD, VALUE)

WINDOW_PANEL = "panel"
WINDOW_FROM_FIRST = "from_first"
WINDOWS = (WINDOW_PANEL, WINDOW_FROM_FIRST)

RELATIVE = "relative"
ABSOLUTE = "absolute"


@dataclass(frozen=True)
class Check:
    """One compared column: panel column, official column, tolerance and its kind.

    ``kind="relative"`` compares |x - o| / |o| (an official zero tolerates only a
    zero); ``kind="absolute"`` compares |x - o|. A period where either value is
    missing is not a disagreement.
    """

    panel: str
    official: str
    tolerance: float
    kind: str = RELATIVE

    def disagrees(self, x: np.ndarray, o: np.ndarray) -> np.ndarray:
        """Per period: True where both values exist and differ beyond the tolerance."""
        both = np.isfinite(x) & np.isfinite(o)
        if self.kind == RELATIVE:
            with np.errstate(divide="ignore", invalid="ignore"):
                gap = np.abs(x - o) / np.abs(o)
            gap = np.where(o == 0, np.where(x == 0, 0.0, np.inf), gap)
        elif self.kind == ABSOLUTE:
            gap = np.abs(x - o)
        else:
            raise ValueError(f"unknown tolerance kind {self.kind!r}")
        return np.asarray(both & (gap > self.tolerance))


@dataclass(frozen=True)
class Reason:
    """One clause that fired: its name, what it compared, and the periods it fired in."""

    clause: str
    detail: str
    periods: tuple = ()
    check: str | None = None  # the panel column, for a value clause


@dataclass(frozen=True)
class Lookup:
    """One ID's answer.

    ``not_one_entity`` is the answer the anchor counts; ``clause`` the first
    clause that fired ("" when none did); ``compared_periods`` the periods in the
    window (for an R2 answer: the window periods the ID has rows in).
    ``reasons`` lists every clause that fired and is not part of equality, so
    two lookups with the same answer compare equal however they were explained.
    """

    not_one_entity: bool
    clause: str
    compared_periods: int
    reasons: tuple[Reason, ...] = field(default=(), compare=False)


@dataclass(frozen=True)
class LookupRule:
    """The checks, in order, and the R2 window. The first check's official column
    defines where the official record exists."""

    checks: tuple[Check, ...]
    window: str = WINDOW_PANEL
    name: str = "r3"

    def __post_init__(self) -> None:
        if not self.checks:
            raise ValueError("a lookup rule needs at least one check")
        if self.window not in WINDOWS:
            raise ValueError(f"window must be one of {WINDOWS}, got {self.window!r}")
        for c in self.checks:
            if c.kind not in (RELATIVE, ABSOLUTE):
                raise ValueError(f"unknown tolerance kind {c.kind!r}")
            if not c.tolerance >= 0:
                raise ValueError(f"tolerance must be >= 0, got {c.tolerance}")

    def describe(self) -> dict:
        """The rule as plain data: what ``rule_hash`` is computed from."""
        return {
            "name": self.name,
            "window": self.window,
            "checks": [
                {"panel": c.panel, "official": c.official, "tolerance": c.tolerance, "kind": c.kind}
                for c in self.checks
            ],
        }

    def rule_hash(self) -> str:
        """SHA-256 of the canonical description: the same rule always has the same hash."""
        text = json.dumps(self.describe(), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(text.encode()).hexdigest()


def _periods(values) -> tuple:
    return tuple(v.item() if hasattr(v, "item") else v for v in sorted(pd.unique(values)))


def _unresolved(detail: str) -> Lookup:
    return Lookup(True, UNRESOLVED, 0, (Reason(UNRESOLVED, detail),))


def lookup(
    rows: pd.DataFrame,
    time_col: str,
    official: pd.DataFrame | None,
    rule: LookupRule,
    panel_periods: np.ndarray,
) -> Lookup:
    """One lookup: do this ID's rows agree with the official record it claims?

    ``rows`` are the panel rows under the ID; ``official`` is the official series
    for the entity the ID maps to, indexed by period (None when the ID does not
    resolve); ``panel_periods`` are the periods in which the panel has any rows,
    sorted.
    """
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
    reasons += _value_reasons(in_window, time_col, official, rule.checks)
    if not reasons:
        return Lookup(False, "", int(len(window)))
    first = min(reasons, key=lambda r: CLAUSES.index(r.clause)).clause
    compared = len(counts) if first in (MISSING_PERIOD, DUPLICATE_PERIOD) else len(window)
    return Lookup(True, first, int(compared), tuple(reasons))


def _coverage_reasons(window: np.ndarray, counts: pd.Series) -> list[Reason]:
    """R2: window periods with no row, and periods with two or more."""
    out = []
    missing = np.setdiff1d(window, np.asarray(counts.index))
    if len(counts) < len(window):
        out.append(
            Reason(
                MISSING_PERIOD,
                f"no row in {len(missing)} of {len(window)} periods",
                _periods(missing),
            )
        )
    doubled = counts.index[counts.to_numpy() > 1]
    if len(counts) and int(counts.max()) > 1:
        out.append(
            Reason(
                DUPLICATE_PERIOD, f"two or more rows in {len(doubled)} periods", _periods(doubled)
            )
        )
    return out


def _value_reasons(
    in_window: pd.DataFrame, time_col: str, official: pd.DataFrame, checks: tuple[Check, ...]
) -> list[Reason]:
    """R3: for each check, the periods whose value is beyond the tolerance."""
    times = in_window[time_col].to_numpy()
    aligned = official.reindex(times)
    out = []
    for check in checks:
        x = pd.to_numeric(in_window[check.panel], errors="coerce").to_numpy(dtype=float)
        o = pd.to_numeric(aligned[check.official], errors="coerce").to_numpy(dtype=float)
        bad = check.disagrees(x, o)
        if bad.any():
            out.append(
                Reason(
                    VALUE,
                    f"{check.panel} beyond {check.kind} tolerance {check.tolerance:g} "
                    f"in {int(bad.sum())} of {len(bad)} rows",
                    _periods(times[bad]),
                    check=check.panel,
                )
            )
    return out


def answer_all(
    df: pd.DataFrame,
    key: str,
    time_col: str,
    crosswalk: Mapping,
    official: pd.DataFrame,
    rule: LookupRule,
) -> dict[Hashable, Lookup]:
    """Every ID's lookup. ``official`` is indexed by (entity, period); ``crosswalk``
    maps a panel ID to its entity in the source, and an ID absent from it is
    unresolved (R1): the crosswalk is a fixed table, never guessed from values."""
    periods = np.sort(np.asarray(pd.unique(df[time_col].dropna())))
    known = set(official.index.get_level_values(0))
    out: dict[Hashable, Lookup] = {}
    for ident, rows in df.groupby(key, sort=False):
        entity = crosswalk.get(ident)
        record = pd.DataFrame(official.loc[entity]) if entity in known else None
        out[ident] = lookup(rows, time_col, record, rule, periods)
    return out
