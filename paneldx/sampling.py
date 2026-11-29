"""Cut a panel down to a size the statistical work can afford, on both axes.

A panel is big in two independent ways, and cutting only one of them leaves
half the shapes unhandled. Capping entities alone handles a wide panel — many
customers, few periods — and does nothing for a deep one. 370 electricity
meters read every quarter of an hour for four years is 370 entities and 13
million rows: under any entity cap, and far past what 199 permutations over
35,064 period groups can finish.

So the budget is **cells**, entities times periods, and it is spent on both
axes in turn: entities first, then whatever periods the remaining budget can
buy. One rule covers all four shapes and needs no per-panel tuning.

Periods are taken as **blocks of consecutive periods**, never as scattered
single periods. Persistence compares a value to the same entity's previous
value, so dropping periods at random would manufacture gaps and destroy the
very thing being measured. Evenly spaced windows keep adjacency inside each
window and still span the whole record, so a break in the middle is not missed.

Nothing here touches the structural checks. A duplicate entity-period cell
anywhere is a contradiction, so duplicates, missing keys and missing periods
are found on every row before any of this runs.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .periods import period_axis

# How many windows the kept periods are spread across. Enough that a change
# halfway through a long record lands inside one of them, few enough that each
# window is a run long enough to measure a step.
WINDOWS = 20
# A window shorter than this measures too little to be worth its edge. Each
# window contributes one fewer step than it has periods, so short windows spend
# most of the budget on periods that begin a window and end nothing.
MINIMUM_WINDOW = 20


@dataclass(frozen=True)
class Sample:
    """What was measured, and what was set aside.

    `windows` holds the first and last period of each block kept, so a reader
    can see which stretches of the record the answer came from and reproduce
    it exactly.
    """

    entities: int = 0
    periods: int = 0
    entities_available: int = 0
    periods_available: int = 0
    windows: list[tuple[object, object]] = field(default_factory=list)

    @property
    def sampled(self) -> bool:
        return bool(self.entities or self.periods)

    @property
    def entities_sampled(self) -> bool:
        return bool(self.entities)

    @property
    def periods_sampled(self) -> bool:
        return bool(self.periods)

    def describe(self) -> str:
        """One line for the report, or nothing when the whole panel was used."""
        if not self.sampled:
            return ""
        parts = []
        if self.entities:
            parts.append(f"{self.entities:,} of {self.entities_available:,} entities")
        if self.periods:
            parts.append(
                f"{self.periods:,} of {self.periods_available:,} periods "
                f"in {len(self.windows)} consecutive windows"
            )
        return " and ".join(parts)


def periods_affordable(entities: int, cells: int, minimum: int) -> int:
    """How many periods the remaining budget buys, never fewer than `minimum`.

    The floor matters more than the budget: a handful of periods per entity
    cannot say whether that entity is steady, however many entities there are.
    """
    return max(minimum, cells // max(entities, 1))


def _window_plan(n_periods: int, keep: int) -> list[tuple[int, int]]:
    """Start and stop offsets of evenly spaced runs covering `keep` periods.

    The axis is divided into equal segments and the head of each segment is
    taken, which spreads the windows across the whole record without letting
    two of them overlap.
    """
    if keep >= n_periods:
        return [(0, n_periods)]
    windows = max(1, min(WINDOWS, keep // MINIMUM_WINDOW))
    length = max(MINIMUM_WINDOW, keep // windows)
    segment = n_periods // windows
    if length > segment:  # too many windows for the axis; use fewer, longer ones
        windows = max(1, n_periods // length)
        segment = n_periods // windows
    return [(i * segment, i * segment + length) for i in range(windows)]


def choose_periods(ordered: np.ndarray, keep: int) -> tuple[np.ndarray, list[tuple]]:
    """Periods to keep, as consecutive blocks, and the span of each block."""
    kept: list[np.ndarray] = []
    spans: list[tuple] = []
    for start, stop in _window_plan(len(ordered), keep):
        window = ordered[start:stop]
        if len(window):
            kept.append(window)
            spans.append((window[0], window[-1]))
    if not kept:
        return ordered, [(ordered[0], ordered[-1])] if len(ordered) else []
    return np.concatenate(kept), spans


def take(
    frame: pd.DataFrame,
    entity: pd.Series,
    time: pd.Series,
    *,
    max_cells: int,
    max_entities: int,
    minimum_periods: int,
    random_state: int = 0,
) -> tuple[pd.DataFrame, pd.Series, pd.Series, Sample]:
    """The part of the panel the measurement runs on.

    Whole entity histories and whole windows of time: never a scattered row.
    A panel already inside the budget is returned untouched, which is every
    panel in the benchmark today.
    """
    codes = entity.unique()
    ordered_periods = period_axis(time)
    available = Sample(entities_available=len(codes), periods_available=len(ordered_periods))
    if len(codes) * len(ordered_periods) <= max_cells:
        return frame, entity, time, available

    rng = np.random.default_rng(random_state)
    keep_entities = min(len(codes), max_entities)
    keep_periods = min(
        len(ordered_periods),
        periods_affordable(keep_entities, max_cells, minimum_periods),
    )

    mask = np.ones(len(frame), dtype=bool)
    entities_taken = 0
    if keep_entities < len(codes):
        chosen = pd.Index(rng.choice(codes, size=keep_entities, replace=False))
        mask &= entity.isin(chosen).to_numpy()
        entities_taken = keep_entities

    windows: list[tuple] = []
    periods_taken = 0
    if keep_periods < len(ordered_periods):
        kept_periods, windows = choose_periods(ordered_periods, keep_periods)
        mask &= time.isin(pd.Index(kept_periods)).to_numpy()
        periods_taken = len(kept_periods)

    return (
        frame.loc[mask].reset_index(drop=True),
        entity.loc[mask].reset_index(drop=True),
        time.loc[mask].reset_index(drop=True),
        Sample(
            entities=entities_taken,
            periods=periods_taken,
            entities_available=len(codes),
            periods_available=len(ordered_periods),
            windows=windows,
        ),
    )
