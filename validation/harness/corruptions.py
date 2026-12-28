"""Reproducible corruption procedures for a correctly keyed panel.

Most of these use seeded randomness rather than a fixed transformation, so they
are reproducible rather than deterministic: the same (dataset, corruption,
level, seed) gives the same panel, and a different seed gives a different one.

Two rules hold throughout:

  * **The input is never modified**, so one case cannot contaminate the next.
  * **Randomness comes only from the passed generator**, which `rng_for`
    derives from the case identity, so a run rebuilds from its record.

A corruption returns the frame, the key to validate it under, and a count of
what it touched. Provenance is recorded by the runner.
"""

from __future__ import annotations

import zlib
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

# Column names the corruptions introduce. Leading underscores keep them out of
# the way of real panel columns.
POSITIONAL_KEY = "_paneldx_positional_id"
SPLIT_SUFFIX = "__split"


@dataclass(frozen=True)
class Event:
    """One ID a single-ID procedure touched, and how.

    `period` is the first period of the changed history: the break date for a
    planted break, the onset for a negative control. `is_break` separates the
    two, so a scorer cannot count a control as something that should be found.
    """

    entity: tuple
    period: object
    kind: str
    is_break: bool
    donor: tuple | None = None
    columns: tuple[str, ...] = ()


@dataclass(frozen=True)
class Corrupted:
    """One corrupted panel, with what it took to make it."""

    df: pd.DataFrame
    key: list[str]
    time_column: str
    entities_affected: int
    rows_affected: int
    # What a column-based corruption actually managed, against what was asked.
    # A panel with two invariant columns cannot express "remove three", and the
    # frame it returns is identical to the level below.
    columns_changed: int = 0
    achieved_level: int | float | None = None
    # When set, `achieved_level` is a share to clear rather than a count to
    # match exactly. A rekey that moves almost nothing is not a broken key.
    minimum_effect: float | None = None
    # What a single-ID procedure planted (a break) or applied (a negative
    # control), one entry per touched ID. Empty for every other corruption.
    events: tuple[Event, ...] = ()

    @property
    def changed_anything(self) -> bool:
        return self.rows_affected > 0 or self.columns_changed > 0


def rng_for(dataset: str, corruption: str, level: float, seed: int) -> np.random.Generator:
    """A generator determined entirely by the case identity.

    crc32 rather than hash(): Python's string hashing is salted per process, so
    a run seeded from it would not reproduce tomorrow.
    """
    tag = f"{dataset}|{corruption}|{level}".encode()
    return np.random.default_rng(np.random.SeedSequence([seed, zlib.crc32(tag)]))


def _entities(df: pd.DataFrame, key: list[str]) -> pd.Series:
    return df.groupby(key, sort=False, dropna=False).ngroup()


def same_entity_partition(original, changed, key) -> bool:
    """Whether aligned rows form identical histories, allowing a bijective rename.

    Applicable to label-only corruptions that preserve row order. Canonical
    first-occurrence group codes avoid treating a consistent ID rename as a
    change in which rows belong together; composite keys need no string join.
    """
    if len(original) != len(changed):
        return False
    return bool(np.array_equal(_entities(original, key), _entities(changed, key)))


def _pick(
    values: np.ndarray, level: float, rng: np.random.Generator, minimum: int = 1
) -> np.ndarray:
    """Choose round(level * n) distinct items, never fewer than `minimum`.

    `minimum` exists because rounding a small fraction of a small panel gives
    zero or one, and a corruption that touches one entity often changes
    nothing: a single label cannot be shuffled with itself, and a single entity
    cannot be merged with anything.
    """
    n = len(values)
    take = int(round(level * n))
    if level > 0:
        take = max(take, minimum)
    take = min(take, n)
    return rng.choice(values, size=take, replace=False) if take else np.empty(0, values.dtype)


def _derange(block: np.ndarray, rng: np.random.Generator, attempts: int = 32) -> np.ndarray | None:
    """Permute rows so that none keeps its original position.

    A plain shuffle can return the identity, or leave most labels in place, and
    the case is then recorded as a broken key that was never broken. A
    derangement makes the corruption's effect equal to its stated size.
    """
    n = len(block)
    if n < 2:
        return None
    positions = np.arange(n)
    for _ in range(attempts):
        order = rng.permutation(n)
        if not np.any(order == positions):
            return np.asarray(block[order])
    # A single rotation is a derangement for any n >= 2, so this terminates.
    return np.asarray(block[np.roll(positions, 1)])


def _sortable_column(df: pd.DataFrame, key: list[str], time_column: str) -> str | None:
    """A column a real pipeline could have sorted each period by.

    Taking the first numeric column produced rekeys that changed almost nothing.
    On produc that column is `region`, an integer category constant within each
    state: sorting by it with a stable sort leaves every entity in the same
    position every period, so the "corrupted" key was very nearly the original.
    The measurement then said the detector had caught a rekey when what it had
    caught was an almost intact key.

    So the column must vary within an entity, and must actually order the rows
    rather than tie most of them. Among those, the one that spreads the rows
    furthest is chosen, because that is the sort a pipeline would produce.
    """
    entity = _entities(df, key)
    best, best_spread = None, -1.0
    for column in df.columns:
        if column in key or column == time_column:
            continue
        if not pd.api.types.is_numeric_dtype(df[column]):
            continue
        values = pd.to_numeric(df[column], errors="coerce")
        # Constant within an entity: sorting by it cannot move entities between
        # positions, so it cannot produce a positional key.
        if bool(values.groupby(entity).nunique(dropna=False).max() <= 1):
            continue
        # How much of the ordering the column actually decides. Preferred
        # rather than required: `laborsupply` records rounded log hours and
        # wages, so its most distinct column ties three rows in four, and
        # excluding it outright would leave the panel with no rekey at all.
        # `achieved_level` below is what stops a weak sort being scored.
        distinct = float(
            values.groupby(df[time_column])
            .apply(lambda block: block.nunique(dropna=False) / max(len(block), 1))
            .min()
        )
        if np.isfinite(distinct) and distinct > best_spread:
            best, best_spread = column, distinct
    return best


def positional_rekey(df, key, time_column, level, rng) -> Corrupted:
    """Sort each period by a value column, then key on within-period position.

    This is the PopNet defect: position *i* is a different entity each period.
    """
    column = _sortable_column(df, key, time_column)
    if column is None:
        raise ValueError("positional_rekey needs a numeric column to sort within a period")
    out = df.sort_values([time_column, column], ascending=[True, False]).reset_index(drop=True)
    out[POSITIONAL_KEY] = out.groupby(time_column, sort=False).cumcount()

    # How much of the panel the rekey actually moved: the share of rows whose
    # position now belongs to a different entity than it did. A rekey that moves
    # almost nothing is not a broken key, and scoring it as one credits the
    # detector for a case that was never broken.
    original = _entities(out, key)
    first_seen = original.groupby(out[POSITIONAL_KEY]).transform("first")
    moved = float((original != first_seen).mean())

    out = out.drop(columns=key)
    return Corrupted(
        out,
        [POSITIONAL_KEY],
        time_column,
        _entities(df, key).nunique(),
        len(df),
        columns_changed=1,
        achieved_level=moved,
        minimum_effect=0.5,
    )


def within_period_shuffle(df, key, time_column, level, rng) -> Corrupted:
    """Permute entity labels independently within each period."""
    return partial_corruption(df, key, time_column, 1.0, rng)


def partial_corruption(df, key, time_column, level, rng) -> Corrupted:
    """Deranged labels within each period, for a fraction of the entities.

    Unaffected entities keep their rows, so the panel degrades smoothly rather
    than jumping from intact to destroyed. At least two entities are always
    chosen: one cannot be shuffled with itself.
    """
    out = df.copy()
    labels = out[key].drop_duplicates()
    chosen = set(map(tuple, _pick(labels.to_numpy(), level, rng, minimum=2)))
    if not chosen:
        return Corrupted(out, list(key), time_column, 0, 0)

    affected = out[key].apply(tuple, axis=1).isin(chosen)
    rows = 0
    for _, index in out.loc[affected].groupby(time_column, sort=False).groups.items():
        # copy=True: pandas can hand back a read-only view, and the generator
        # refuses to shuffle one.
        block = out.loc[index, key].to_numpy(dtype=object, copy=True)
        deranged = _derange(block, rng)
        if deranged is None:
            continue
        out.loc[index, key] = deranged
        rows += len(index)
    return Corrupted(out, list(key), time_column, len(chosen), rows)


def late_window_damage(df, key, time_column, level, rng) -> Corrupted:
    """Deranged labels in the later half of the periods, the earlier half left alone.

    Every other corruption here damages the whole file, so the panel is equally
    wrong in its first period and its last. That is one of the two shapes real
    damage takes, and it is the one a within-file comparison cannot see: if both
    halves are equally bad, nothing rises between them.

    This is the other shape. A key that was fine and went wrong - a pipeline
    change, a system migration, a vendor switch - leaves the early periods
    intact. The early window is then a reference the file carries inside itself,
    and the damage shows as a rise above it.

    The split is by period, not by row, so an entity's early rows keep their
    real labels and its later rows do not.
    """
    out = df.copy()
    periods = np.sort(pd.unique(out[time_column].dropna().to_numpy()))
    if len(periods) < 4:  # too few to leave a reference window and damage the rest
        return Corrupted(out, list(key), time_column, 0, 0)
    late = set(periods[len(periods) // 2 :])

    labels = out[key].drop_duplicates()
    chosen = set(map(tuple, _pick(labels.to_numpy(), level, rng, minimum=2)))
    if not chosen:
        return Corrupted(out, list(key), time_column, 0, 0)

    affected = out[key].apply(tuple, axis=1).isin(chosen) & out[time_column].isin(late)
    rows = 0
    for _, index in out.loc[affected].groupby(time_column, sort=False).groups.items():
        block = out.loc[index, key].to_numpy(dtype=object, copy=True)
        deranged = _derange(block, rng)
        if deranged is None:
            continue
        out.loc[index, key] = deranged
        rows += len(index)
    return Corrupted(out, list(key), time_column, len(chosen), rows)


def entity_merge(df, key, time_column, level, rng) -> Corrupted:
    """Collapse pairs of distinct entities onto one label.

    A merge is what a join on a non-unique column does: two entities' histories
    become one, and every within-entity quantity mixes them.
    """
    out = df.copy()
    labels = out[key].drop_duplicates().to_numpy()
    chosen = _pick(labels, level, rng, minimum=2)
    if len(chosen) < 2:
        return Corrupted(out, list(key), time_column, 0, 0)

    as_tuple = out[key].apply(tuple, axis=1)
    rows = 0
    pairs = [(chosen[i], chosen[i + 1]) for i in range(0, len(chosen) - 1, 2)]
    for keep, absorb in pairs:
        mask = as_tuple == tuple(absorb)
        out.loc[mask, key] = list(keep)
        rows += int(mask.sum())
    return Corrupted(out, list(key), time_column, len(pairs) * 2, rows)


def entity_split(df, key, time_column, level, rng) -> Corrupted:
    """Split an entity's rows across two labels at a random period.

    This is a re-identification pass losing continuity halfway through: one
    entity becomes two shorter ones.
    """
    out = df.copy()
    for column in key:
        out[column] = out[column].astype(object)
    labels = out[key].drop_duplicates().to_numpy()
    chosen = _pick(labels, level, rng)
    if not len(chosen):
        return Corrupted(out, list(key), time_column, 0, 0)

    as_tuple = out[key].apply(tuple, axis=1)
    rows = 0
    split = 0
    for label in chosen:
        mask = as_tuple == tuple(label)
        # The cut comes from this entity's own periods, not the panel's: a
        # global cut can fall after everything the entity was observed in, and
        # then the split moves no rows at all.
        own = np.sort(out.loc[mask, time_column].dropna().unique())
        if len(own) < 2:
            continue
        cut = own[rng.integers(1, len(own))]
        late = mask & (out[time_column] >= cut)
        out.loc[late, key[0]] = f"{label[0]}{SPLIT_SUFFIX}"
        rows += int(late.sum())
        split += 1
    return Corrupted(out, list(key), time_column, split, rows)


def duplicate_entity_periods(df, key, time_column, level, rng) -> Corrupted:
    """Duplicate a share of entity-period rows.

    A structural contradiction rather than a shortage of evidence: one entity
    cannot have two values in one period.
    """
    out = df.copy()
    picked = _pick(np.arange(len(out)), level, rng)
    if not len(picked):
        return Corrupted(out, list(key), time_column, 0, 0)
    duplicated = out.iloc[np.sort(picked)]
    out = pd.concat([out, duplicated], ignore_index=True)
    return Corrupted(
        out, list(key), time_column, int(_entities(duplicated, key).nunique()), len(picked)
    )


def _blank(df, key, time_column, columns, level, rng) -> Corrupted:
    out = df.copy()
    for column in columns:
        out[column] = out[column].astype(object)
    picked = _pick(np.arange(len(out)), level, rng)
    if not len(picked):
        return Corrupted(out, list(key), time_column, 0, 0)
    touched = out.iloc[picked]
    entities = int(_entities(touched, key).nunique())
    out.iloc[picked, [out.columns.get_loc(c) for c in columns]] = np.nan
    return Corrupted(out, list(key), time_column, entities, len(picked))


def missing_entity_keys(df, key, time_column, level, rng) -> Corrupted:
    """Blank the entity key on a share of rows: those rows cannot be placed."""
    return _blank(df, key, time_column, list(key), level, rng)


def missing_time_values(df, key, time_column, level, rng) -> Corrupted:
    """Blank the time column on a share of rows."""
    return _blank(df, key, time_column, [time_column], level, rng)


def panel_attrition(df, key, time_column, level, rng) -> Corrupted:
    """Drop a share of entities out of the panel from a random period onwards."""
    out = df.copy()
    labels = out[key].drop_duplicates().to_numpy()
    chosen = _pick(labels, level, rng)
    if not len(chosen):
        return Corrupted(out, list(key), time_column, 0, 0)

    as_tuple = out[key].apply(tuple, axis=1)
    periods = np.sort(out[time_column].dropna().unique())
    drop = pd.Series(False, index=out.index)
    for label in chosen:
        cut = periods[rng.integers(1, len(periods))] if len(periods) > 1 else periods[0]
        drop |= (as_tuple == tuple(label)) & (out[time_column] >= cut)
    return Corrupted(
        out[~drop].reset_index(drop=True), list(key), time_column, len(chosen), int(drop.sum())
    )


def period_gaps(df, key, time_column, level, rng) -> Corrupted:
    """Delete rows at random, opening gaps in entity histories."""
    out = df.copy()
    picked = _pick(np.arange(len(out)), level, rng)
    if not len(picked):
        return Corrupted(out, list(key), time_column, 0, 0)
    dropped = out.iloc[picked]
    entities = int(_entities(dropped, key).nunique())
    keep = np.setdiff1d(np.arange(len(out)), picked)
    return Corrupted(
        out.iloc[keep].reset_index(drop=True), list(key), time_column, entities, len(picked)
    )


def _invariant_columns(df, key, time_column) -> list[str]:
    entity = _entities(df, key)
    grouped = df.groupby(entity, sort=False)
    return [
        column
        for column in df.columns
        if column not in key
        and column != time_column
        and float((grouped[column].nunique(dropna=False) > 1).mean()) <= 0.02
    ]


def invariant_column_removal(df, key, time_column, level, rng) -> Corrupted:
    """Drop the columns that are invariant within an entity, one at a time.

    The key stays correct; what is removed is the evidence for it. A panel with
    fewer invariant columns than the level asks for returns the frame the level
    below already produced, so the achieved count is reported and the runner
    drops the case rather than counting the same panel twice.
    """
    invariant = _invariant_columns(df, key, time_column)[: int(level)]
    return Corrupted(
        df.drop(columns=invariant),
        list(key),
        time_column,
        0,
        0,
        columns_changed=len(invariant),
        achieved_level=len(invariant),
    )


def feature_poor_panel(df, key, time_column, level, rng) -> Corrupted:
    """Keep the correct key and reduce the panel to a few time-varying columns.

    Produc's problem, made reproducible: a well-keyed panel that offers almost
    nothing for the key to explain. A `fail` here is a false rejection.
    """
    invariant = set(_invariant_columns(df, key, time_column))
    varying = [c for c in df.columns if c not in key and c != time_column and c not in invariant]
    kept = varying[: int(level)]
    dropped = len(df.columns) - len([*key, time_column, *kept])
    return Corrupted(
        df[[*key, time_column, *kept]].copy(),
        list(key),
        time_column,
        0,
        0,
        columns_changed=dropped,
        achieved_level=len(kept),
    )


Corruption = Callable[..., Corrupted]

CORRUPTIONS: dict[str, Corruption] = {
    "positional_rekey": positional_rekey,
    "within_period_shuffle": within_period_shuffle,
    "entity_merge": entity_merge,
    "entity_split": entity_split,
    "partial_corruption": partial_corruption,
    "late_window_damage": late_window_damage,
    "duplicate_entity_periods": duplicate_entity_periods,
    "missing_entity_keys": missing_entity_keys,
    "missing_time_values": missing_time_values,
    "panel_attrition": panel_attrition,
    "period_gaps": period_gaps,
    "invariant_column_removal": invariant_column_removal,
    "feature_poor_panel": feature_poor_panel,
}

# Corruptions whose output does not depend on the generator. Running them under
# ten seeds would record ten identical rows and inflate every denominator.
DETERMINISTIC = frozenset({"invariant_column_removal", "feature_poor_panel", "positional_rekey"})

# Corruptions that leave the key correct: a `fail` on these is a false
# rejection, not a catch.
KEY_STAYS_CORRECT = frozenset(
    {
        "missing_entity_keys",
        "missing_time_values",
        "panel_attrition",
        "period_gaps",
        "invariant_column_removal",
        "feature_poor_panel",
    }
)


# --- single-ID breaks and their negative controls ---------------------------
#
# A single break is one ID whose history switches to a different entity at one
# date: a country split or merged keeping its code, a county absorbing a city, a
# recycled ticker or airport code. Every procedure above damages many IDs or the
# whole file; these damage one ID (or a few) at one date, which is the shape the
# entity score's trimmed mean is built to ignore.
#
# The negative controls are changes a real, correctly keyed entity can show, and
# a break detector must not call them breaks: a shock that recovers, a single
# column rescaled (a stock split, a change of units), a shift shared by many IDs
# at once, an ID-specific trend that keeps its columns' relationships, and a gap
# followed by re-entry of the same entity.
#
# None of these is in CORRUPTIONS: that registry must match the frozen
# protocol's corruption list. They are registered in BREAK_PROCEDURES and used by
# the break-detector experiment (validation/harness/break_experiment.py).

# Rows a planted change leaves on each side of its date, so the change is
# observable at all. The break detector's own minimum is the same number.
MINIMUM_SIDE = 3
# Where in an ID's own observed history a change is dated.
WHEN = {"early": 0.25, "middle": 0.5, "late": 0.75}
# A column with fewer distinct values than this is a category or a flag, and a
# control that "rescales" it would be inventing values no real entity has.
MEASURE_MINIMUM_DISTINCT = 10
BREAK_KINDS = ("switch", "merge", "split")
# Default sizes, in log units: a doubling, and a rise by half.
DOUBLING = float(np.log(2.0))
HALF_AGAIN = float(np.log(1.5))


def _label_tuples(df: pd.DataFrame, key: list[str]) -> pd.Series:
    return pd.Series(list(zip(*(df[c] for c in key), strict=True)), index=df.index)


def measure_columns(df: pd.DataFrame, key: list[str], time_column: str) -> list[str]:
    """Numeric columns that vary within an entity: the ones a change can move.

    Invariant columns (a region, a sector) and near-categorical ones (a flag, a
    count of children) are left alone: a real entity changing does not change
    its region, and scaling a flag produces values no entity has.
    """
    invariant = set(_invariant_columns(df, key, time_column))
    return [
        c
        for c in df.columns
        if c not in key
        and c != time_column
        and c not in invariant
        and pd.api.types.is_numeric_dtype(df[c])
        and not pd.api.types.is_bool_dtype(df[c])
        and df[c].nunique(dropna=True) >= MEASURE_MINIMUM_DISTINCT
    ]


def _positive(values: pd.Series) -> bool:
    present = values.dropna()
    return bool(len(present) and (present > 0).all())


def _changed(df: pd.DataFrame, column: str, rows, log_change) -> None:
    """Move `rows` of `column` by `log_change`, in place.

    A strictly positive column is multiplied by exp(log_change), so log(2) is a
    doubling. A column that can be zero or negative (often already a log) is
    shifted by log_change times its standard deviation across the panel instead:
    the same size of move measured in the column's own spread.
    """
    values = df[column].astype("float64")
    if _positive(values):
        values.loc[rows] = values.loc[rows] * np.exp(log_change)
    else:
        spread = float(values.std()) or 1.0
        values.loc[rows] = values.loc[rows] + np.asarray(log_change) * spread
    df[column] = values


def _date_row(n_rows: int, when: str | float, minimum_side: int) -> int | None:
    """Index into an ID's own ordered rows where a change starts, or None."""
    if n_rows < 2 * minimum_side:
        return None
    share = WHEN[when] if isinstance(when, str) else float(when)
    return int(np.clip(round(share * n_rows), minimum_side, n_rows - minimum_side))


def _histories(df: pd.DataFrame, key: list[str], time_column: str) -> dict[tuple, pd.Index]:
    """Each ID's row labels in period order."""
    ordered = df.sort_values(time_column, kind="stable")
    labels = _label_tuples(ordered, key)
    groups = ordered.groupby(labels, sort=False).groups
    return {tuple(label): pd.Index(idx) for label, idx in groups.items()}  # type: ignore[arg-type]


def _how_many(level: float, available: int) -> int:
    """`level` IDs when it is 1 or more, else that share of them, at least one."""
    wanted = int(level) if level >= 1 else max(1, round(level * available))
    return min(wanted, available)


def _eligible(histories: dict, minimum_side: int) -> list[tuple]:
    return sorted(label for label, idx in histories.items() if len(idx) >= 2 * minimum_side)


def _choose(labels: list[tuple], n: int, rng: np.random.Generator) -> list[tuple]:
    if not labels or n <= 0:
        return []
    picked = rng.choice(len(labels), size=min(n, len(labels)), replace=False)
    return [labels[i] for i in sorted(picked)]


def _donor_for(
    recipient: tuple,
    pool: list[tuple],
    df: pd.DataFrame,
    labels: pd.Series,
    time_column: str,
    after: np.ndarray,
    how: str,
    rng: np.random.Generator,
) -> tuple | None:
    """Another real entity observed in enough of the recipient's later periods.

    `random` draws uniformly among those that qualify. `near` takes the one whose
    numeric values at the last period before the break sit closest to the
    recipient's, in each column's own spread: the hardest switch to see, a
    similar entity taking over the code.
    """
    if how not in ("random", "near"):
        raise ValueError(f"unknown donor choice {how!r}")
    seen_after = labels[df[time_column].isin(after)].value_counts()
    allowed = set(pool) - {recipient}
    qualified = sorted(
        label for label, n in seen_after.items() if n >= MINIMUM_SIDE and label in allowed
    )
    if not qualified:
        return None
    if how == "random":
        return tuple(qualified[int(rng.integers(len(qualified)))])
    return tuple(_nearest(recipient, qualified, df, labels, time_column, after[0]))


def _nearest(recipient, qualified, df, labels, time_column, first_after) -> Any:
    numeric = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c]) and c != time_column]
    earlier = df[numeric][df[time_column] < first_after]
    last = earlier.groupby(labels[earlier.index], sort=False).last()
    if recipient not in last.index:
        return qualified[0]
    spread = df[numeric].std().replace(0, 1.0)
    candidates = last.loc[[label for label in qualified if label in last.index]]
    if candidates.empty:
        return qualified[0]
    distance = (((candidates - last.loc[[recipient]].to_numpy()) / spread) ** 2).sum(axis=1)
    return distance.idxmin()


def _set_label(frame: pd.DataFrame, key: list[str], label: tuple) -> pd.DataFrame:
    frame = frame.copy()
    for column, value in zip(key, label, strict=True):
        frame[column] = value
    return frame


def _aggregated(rows: pd.DataFrame, key, time_column, extensive) -> pd.DataFrame:
    """Two entities' rows in one period, combined the way the panel would.

    Extensive columns (sizes, counts, totals) are summed; every other numeric
    column is averaged; anything else keeps the recipient's value, which is the
    first row of each period.
    """
    how = {}
    for column in rows.columns:
        if column in key or column == time_column:
            continue
        numeric = pd.api.types.is_numeric_dtype(rows[column])
        how[column] = "sum" if column in extensive else ("mean" if numeric else "first")
    grouped = rows.groupby([*key, time_column], sort=False, dropna=False)
    combined = grouped.agg(how)
    # A sum over a period where both are missing is 0, a value neither entity
    # had. Leave it missing.
    present = grouped[[c for c in extensive if c in rows]].count()
    for column in present.columns:
        combined.loc[present[column].to_numpy() == 0, column] = np.nan
    return combined.reset_index()[rows.columns]


def _broken_history(df, key, time_column, histories, recipient, donor, cut, kind, extensive, share):
    """The recipient's rows from `cut` on under each kind of break."""

    def from_cut(label):
        rows = df.loc[histories[label]]
        return rows[rows[time_column] >= cut]

    own = from_cut(recipient)
    if kind == "split":
        part = own.copy()
        for column in extensive:
            part[column] = part[column].astype("float64") * share
        return part
    theirs = _set_label(from_cut(donor), key, recipient)
    if kind == "switch":
        return theirs
    return _aggregated(pd.concat([own, theirs]), key, time_column, extensive)


@dataclass
class _Plan:
    """The breaks planted so far in one panel, and the donors they used."""

    out: pd.DataFrame
    key: list[str]
    time_column: str
    histories: dict
    labels: pd.Series
    pool: list[tuple]
    recipients: list[tuple]
    events: list[Event] = field(default_factory=list)
    replaced: list[tuple[tuple, object, pd.DataFrame]] = field(default_factory=list)
    donors_used: set[tuple] = field(default_factory=set)

    def plant(self, recipient, kind, when, donor, extensive, share, minimum_side, rng) -> None:
        own = self.out.loc[self.histories[recipient], self.time_column].to_numpy()
        at = _date_row(len(own), when, minimum_side)
        if at is None:
            return
        cut, after = own[at], own[at:]
        partner = None
        if kind != "split":
            free = [p for p in self.pool if p not in self.donors_used and p not in self.recipients]
            partner = _donor_for(
                recipient, free, self.out, self.labels, self.time_column, after, donor, rng
            )
            if partner is None:
                return
            self.donors_used.add(partner)
        part = _broken_history(
            self.out,
            self.key,
            self.time_column,
            self.histories,
            recipient,
            partner,
            cut,
            kind,
            extensive,
            share,
        )
        self.replaced.append((recipient, cut, part))
        columns = tuple(extensive) if kind != "switch" else ()
        self.events.append(Event(recipient, cut, kind, True, partner, columns))

    def result(self) -> Corrupted:
        """The panel with the donors removed and each recipient's later rows replaced."""
        out, labels = self.out, self.labels
        drop = labels.isin(self.donors_used)
        for recipient, cut, _ in self.replaced:
            drop |= (labels == recipient) & (out[self.time_column] >= cut)
        parts = [part for _, _, part in self.replaced]
        result = pd.concat([out[~drop], *parts], ignore_index=True)
        result = result.sort_values([self.time_column, *self.key], kind="stable")
        return Corrupted(
            result.reset_index(drop=True),
            self.key,
            self.time_column,
            len(self.events),
            int(sum(len(part) for part in parts)),
            achieved_level=len(self.events),
            events=tuple(self.events),
        )


def single_id_break(
    df,
    key,
    time_column,
    level,
    rng,
    *,
    kind: str = "switch",
    when: str | float = "middle",
    donor: str = "random",
    extensive: list[str] | None = None,
    share: float = 0.5,
    minimum_side: int = MINIMUM_SIDE,
) -> Corrupted:
    """Break `level` IDs at one date each: their history becomes another entity's.

    - `switch`: from the date the ID's rows are another real entity's rows (a
      recycled code). The donor is taken out of the panel entirely, so its rows
      appear once, under the recipient's code, and nowhere else.
    - `merge`: from the date the ID's rows are the union of itself and a donor,
      combined as the panel would (extensive columns summed, others averaged).
      The donor leaves the panel, as an absorbed entity does.
    - `split`: from the date only part of the entity continues under the code:
      its extensive columns are multiplied by `share`, the rest unchanged.

    `level` is a number of IDs when 1 or more, else a share of them. `when`
    dates the break inside each recipient's own observed history, never fewer
    than `minimum_side` rows from either end. `donor` is `random` or `near`
    (the most similar entity just before the date). `extensive` names the summed
    and split columns; by default, the strictly positive measure columns.
    """
    if kind not in BREAK_KINDS:
        raise ValueError(f"unknown break kind {kind!r}")
    out = df.copy()
    for column in key:
        out[column] = out[column].astype(object)
    if extensive is None:
        extensive = [c for c in measure_columns(out, list(key), time_column) if _positive(out[c])]
    histories = _histories(out, list(key), time_column)
    labels = _label_tuples(out, list(key))
    pool = sorted(histories)
    recipients = _choose(_eligible(histories, minimum_side), _how_many(level, len(pool)), rng)

    plan = _Plan(out, list(key), time_column, histories, labels, pool, recipients)
    for recipient in recipients:
        plan.plant(recipient, kind, when, donor, extensive, share, minimum_side, rng)
    return plan.result()


def _control_targets(df, key, time_column, level, rng, when, minimum_side, room=0):
    """IDs a control touches, each with its ordered rows and the row it starts at.

    `room` is how many rows the control occupies after its start (a shock's
    length, a gap's length); `minimum_side` rows are left after those too.
    """
    histories = _histories(df, list(key), time_column)
    eligible = [
        label
        for label in _eligible(histories, minimum_side)
        if len(histories[label]) >= 2 * minimum_side + room
    ]
    chosen = _choose(eligible, _how_many(level, len(histories)), rng)
    targets = []
    for label in chosen:
        rows = histories[label]
        at = _date_row(len(rows), when, minimum_side)
        if at is not None:
            targets.append((label, rows, min(at, len(rows) - minimum_side - room)))
    return targets


def _control(df, key, time_column, events, rows) -> Corrupted:
    return Corrupted(
        df,
        list(key),
        time_column,
        len(events),
        rows,
        achieved_level=len(events),
        events=tuple(events),
    )


def transient_shock(
    df,
    key,
    time_column,
    level,
    rng,
    *,
    when="middle",
    length=1,
    magnitude=DOUBLING,
    minimum_side=MINIMUM_SIDE,
) -> Corrupted:
    """A shock to every measure column for `length` rows, then full recovery.

    The direction is drawn per ID. At least `minimum_side` rows follow the
    recovery, so it is a shock that is seen to end, not a break at the edge.
    """
    out = df.copy()
    measures = measure_columns(out, list(key), time_column)
    events, touched = [], 0
    targets = _control_targets(out, key, time_column, level, rng, when, minimum_side, length)
    for label, rows, at in targets:
        hit = rows[at : at + length]
        sign = 1.0 if rng.random() < 0.5 else -1.0
        for column in measures:
            _changed(out, column, hit, sign * magnitude)
        touched += len(hit)
        start = out.loc[rows[at], time_column]
        events.append(Event(label, start, "transient", False, columns=tuple(measures)))
    return _control(out, key, time_column, events, touched)


def column_rescale(
    df, key, time_column, level, rng, *, when="middle", factor=0.5, minimum_side=MINIMUM_SIDE
) -> Corrupted:
    """One measure column of an ID multiplied by `factor` from a date on.

    A stock split (0.5) or a change of units (1000): one column, permanently.
    The column is drawn per ID.
    """
    out = df.copy()
    measures = measure_columns(out, list(key), time_column)
    events: list[Event] = []
    touched = 0
    if not measures:
        return _control(out, key, time_column, events, touched)
    for label, rows, at in _control_targets(out, key, time_column, level, rng, when, minimum_side):
        column = measures[int(rng.integers(len(measures)))]
        hit = rows[at:]
        out[column] = out[column].astype("float64")
        out.loc[hit, column] = out.loc[hit, column] * factor
        touched += len(hit)
        start = out.loc[rows[at], time_column]
        events.append(Event(label, start, "rescale", False, columns=(column,)))
    return _control(out, key, time_column, events, touched)


def macro_shock(
    df,
    key,
    time_column,
    level,
    rng,
    *,
    when="middle",
    magnitude=HALF_AGAIN,
    minimum_side=MINIMUM_SIDE,
) -> Corrupted:
    """A permanent shift of every measure column, shared by many IDs at one date.

    `level` is the share of IDs that move together (1.0: all of them), never a
    count. The date
    is a panel period, the same for every touched ID, at `when` along the period
    axis, with `minimum_side` periods either side.
    """
    out = df.copy()
    measures = measure_columns(out, list(key), time_column)
    periods = np.sort(pd.unique(out[time_column].dropna()))
    at = _date_row(len(periods), when, minimum_side)
    if at is None or not measures:
        return _control(out, key, time_column, [], 0)
    cut = periods[at]
    labels = _label_tuples(out, list(key))
    every = sorted(set(labels))
    # A share here, including 1.0: the point is how many move together.
    share = min(float(level), 1.0)
    chosen = _choose(every, max(1, round(share * len(every))), rng)
    hit = out.index[labels.isin(chosen) & (out[time_column] >= cut)]
    for column in measures:
        _changed(out, column, hit, magnitude)
    events = [Event(label, cut, "macro", False, columns=tuple(measures)) for label in chosen]
    return _control(out, key, time_column, events, len(hit))


def trend_change(
    df, key, time_column, level, rng, *, when="middle", growth=0.10, minimum_side=MINIMUM_SIDE
) -> Corrupted:
    """An ID starts growing (or shrinking) by `growth` a period, every column together.

    Every measure column moves by the same log factor, so the ratios between
    them hold: a real entity changing, not a different one. The direction is
    drawn per ID, and the trend runs from the date to the end of the panel.
    """
    out = df.copy()
    measures = measure_columns(out, list(key), time_column)
    axis = pd.Index(np.sort(pd.unique(out[time_column].dropna())))
    positions = pd.Series(axis.get_indexer(out[time_column]), index=out.index)
    events, touched = [], 0
    for label, rows, at in _control_targets(out, key, time_column, level, rng, when, minimum_side):
        hit = rows[at:]
        sign = 1.0 if rng.random() < 0.5 else -1.0
        elapsed = (positions.loc[hit] - positions.loc[rows[at]] + 1).to_numpy(dtype="float64")
        log_change = sign * np.log1p(growth) * elapsed
        for column in measures:
            _changed(out, column, hit, log_change)
        touched += len(hit)
        start = out.loc[rows[at], time_column]
        events.append(Event(label, start, "trend", False, columns=tuple(measures)))
    return _control(out, key, time_column, events, touched)


def gap_reentry(
    df, key, time_column, level, rng, *, when="middle", length=2, minimum_side=MINIMUM_SIDE
) -> Corrupted:
    """An ID is missing for `length` of its periods, then the same entity returns."""
    out = df.copy()
    events, drop = [], []
    targets = _control_targets(out, key, time_column, level, rng, when, minimum_side, length)
    for label, rows, at in targets:
        drop.extend(rows[at : at + length])
        events.append(Event(label, out.loc[rows[at + length], time_column], "gap", False))
    out = out.drop(index=drop).reset_index(drop=True)
    return _control(out, key, time_column, events, len(drop))


# Planted breaks and negative controls, kept out of CORRUPTIONS (see above).
BREAK_PROCEDURES: dict[str, Corruption] = {
    "single_id_break": single_id_break,
    "transient_shock": transient_shock,
    "column_rescale": column_rescale,
    "macro_shock": macro_shock,
    "trend_change": trend_change,
    "gap_reentry": gap_reentry,
}
NEGATIVE_CONTROLS = frozenset(set(BREAK_PROCEDURES) - {"single_id_break"})
