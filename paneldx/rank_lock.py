"""Recognise a row numbering without reading the key's labels.

`fingerprints.rekey_fingerprint` asks whether the key's *label order*
reproduces a column's within-period order. That reads the label values, so a
row numbering mapped through a lookup table or a hash — the same rows, linked
the same wrong way — is invisible to it, and the column the rows were sorted on
then persists perfectly under the key and corroborates it.

What survives any relabelling is the *rank* each ID holds. Sort a period
descending on a column and number the rows: the row labelled *i* has exactly
*i* rows above it, so its within-period rank on that column is *i* + 1 in every
period it appears, however many rows the period holds. Under a genuine key the
rank of a drifting measurement moves whenever two entities cross, and on an
unbalanced panel whenever an entity above enters or leaves.

So for one column, per direction: the share of IDs whose within-period rank
never changes. Exactly 1.0 under a manufactured key, by construction, on
balanced and unbalanced panels alike and on any subset of the IDs.

Two details keep it exact. The rank is "one plus the rows strictly above", not
an average: missing values are left out of the period, which is where pandas
puts them when it sorts (last), so they never sit above an observed row. And a
row tied with another on the column is dropped *after* ranking: the order among
tied rows is arbitrary (pandas' default sort is not stable), so a tied row
carries no rank to keep.

It is not exact for a numbering made with missing values sorted first on an
unbalanced panel (on a balanced one the rank from the bottom still locks: it is
the period size less the label), for rows dropped after numbering,
for a sort on several columns, or on any column other than the sort column.
And a correct key reaches 1.0 on a column whose entities never cross — few
entities with well-separated levels, a short record, or a column built as
`a_i + b_t` — which is what the entity floor and the evaluation in
validation/results/experiments/rank_lock/ are about.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .fingerprints import MINIMUM_PERIODS, RANK_LOCK, Fingerprint, identifier_like

# A manufactured key locks every ID, so nothing below 1.0 is needed to catch
# one; anything below only admits correct keys whose entities rarely cross.
RANK_LOCK_SHARE = 1.0

# IDs that must be judged before "every one kept its rank" means anything. With
# a handful of entities, no two crossing is ordinary; this is the package's
# own minimum for judging a key on evidence (KeyValidationPolicy.minimum_entities).
RANK_LOCK_MINIMUM_ENTITIES = 20

DESCENDING, ASCENDING = "descending", "ascending"


@dataclass(frozen=True)
class RankLock:
    """How many IDs kept one within-period rank on a column, in one direction."""

    column: str
    share: float
    direction: str
    n_entities: int
    n_periods: int


def _entity_codes(frame: pd.DataFrame, key: tuple[str, ...]) -> np.ndarray:
    """One integer per entity, -1 for a missing key. Only identity is used."""
    if len(key) == 1:
        return np.asarray(pd.factorize(frame[key[0]].to_numpy())[0])
    codes = frame.groupby(list(key), sort=False).ngroup()
    return np.asarray(codes.fillna(-1).to_numpy(dtype="int64"))


def _untied_ranks(entity: np.ndarray, values: np.ndarray, period: np.ndarray) -> pd.DataFrame:
    """Both one-plus-rows-strictly-above ranks of every untied observed row."""
    observed = np.isfinite(values) & (entity >= 0) & (period >= 0)
    data = pd.DataFrame({"e": entity[observed], "p": period[observed], "v": values[observed]})
    within = data.groupby("p", sort=False)["v"]
    data[DESCENDING] = within.rank(method="min", ascending=False)
    data[ASCENDING] = within.rank(method="min", ascending=True)
    # Ranked first, dropped second: a tied row still sits above or below the
    # untied ones, and removing it before ranking would shift their ranks.
    return data[~data.duplicated(["p", "v"], keep=False)]


def rank_lock(
    frame: pd.DataFrame, key: tuple[str, ...], time: pd.Series, column: str
) -> RankLock | None:
    """The locked share of IDs on one column, in its better direction, or None.

    An ID is judged when it keeps at least MINIMUM_PERIODS untied observations,
    and locked when its rank takes one value across all of them. None when no
    ID can be judged. Labels are reduced to codes first, so any bijective
    relabelling of the key gives the same answer.
    """
    values = pd.to_numeric(frame[column], errors="coerce").to_numpy(dtype="float64")
    period = np.asarray(pd.factorize(time.to_numpy())[0])
    ranks = _untied_ranks(_entity_codes(frame, key), values, period)
    per_entity = ranks.groupby("e", sort=False).agg(
        n=("p", "nunique"), rows=("p", "size"), d=(DESCENDING, "nunique"), a=(ASCENDING, "nunique")
    )
    # A repeated entity-period is not a rank kept over time.
    judged = per_entity[
        (per_entity["n"] >= MINIMUM_PERIODS) & (per_entity["n"] == per_entity["rows"])
    ]
    if judged.empty:
        return None
    shares = {
        DESCENDING: float((judged["d"] == 1).mean()),
        ASCENDING: float((judged["a"] == 1).mean()),
    }
    direction = max((DESCENDING, ASCENDING), key=lambda d: shares[d])
    n_periods = int(ranks.loc[ranks["e"].isin(judged.index), "p"].nunique())
    return RankLock(column, shares[direction], direction, len(judged), n_periods)


def _rankable(series: pd.Series) -> bool:
    return pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series)


def rank_locks(
    frame: pd.DataFrame, key: tuple[str, ...], time: pd.Series, columns: list[str]
) -> list[RankLock]:
    """`rank_lock` for every numeric column that is not a fixed function of the key.

    A column determined by the key — an account number, an age, a row index —
    keeps every rank under a correct key by construction, so it is excluded
    exactly as the label-order fingerprint excludes it.
    """
    found = []
    for column in columns:
        if not _rankable(frame[column]) or identifier_like(frame, key, time, column):
            continue
        lock = rank_lock(frame, key, time, column)
        if lock is not None:
            found.append(lock)
    return found


def rank_lock_fingerprint(
    frame: pd.DataFrame,
    key: tuple[str, ...],
    time: pd.Series,
    columns: list[str],
    *,
    share: float = RANK_LOCK_SHARE,
    minimum_entities: int = RANK_LOCK_MINIMUM_ENTITIES,
) -> RankLock | None:
    """The column whose ranks every judged ID kept, or None.

    Single-column keys only, as for the label-order fingerprint: a row
    numbering is one column. Among firing columns, the one judged on the most
    IDs is named.
    """
    if len(key) != 1:
        return None
    firing = [
        lock
        for lock in rank_locks(frame, key, time, columns)
        if lock.share >= share and lock.n_entities >= minimum_entities
    ]
    return max(firing, key=lambda lock: lock.n_entities, default=None)


def label_free_fingerprint(
    frame: pd.DataFrame, key: tuple[str, ...], time: pd.Series, columns: list[str]
) -> Fingerprint | None:
    """`rank_lock_fingerprint` as the Fingerprint a KeyReport carries, or None."""
    lock = rank_lock_fingerprint(frame, key, time, columns)
    if lock is None:
        return None
    return Fingerprint(
        column=lock.column,
        rank_correlation=None,
        n_periods=lock.n_periods,
        evidence=RANK_LOCK,
        n_entities=lock.n_entities,
    )
