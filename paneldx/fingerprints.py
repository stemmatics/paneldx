"""Recognise a key that was manufactured by sorting rows and numbering them.

This is the defect the package was built from: each period was sorted on some
column and the rows numbered, so the identifier linked a different entity every
period. Persistence evidence alone cannot catch it. Sorting on a column that
drifts slowly keeps ranks roughly stable between periods, so the manufactured
key inherits real persistence and can look supported.

What gives it away is that the key *is* a rank. In every period, ordering the
rows by the sort column reproduces the key exactly. A genuine entity identifier
has no such relation to any measurement: it may correlate with size or age, but
it does not reproduce an ordering period after period.

An earlier version of this check also required the key's value set to repeat
every period and exactly one column to persist above a threshold. Measured on
the ten development panels it caught three of ten, because real panels break
both extra conditions: `produc` holds eight columns persisting above 0.98 and
`cigar` three, so "exactly one" never fired, and `emplUK` is unbalanced, so the
repeating value set never fired either. Where the rank condition was reached it
was exact, so it became the whole test.

That alone was not safe either. Real files carry columns that are a fixed
function of the identifier — the row index R writes out as `rownames`, an
account number handed out in registration order, an enrolment sequence, an age
that rises by one each period — and every one of those reproduces the key's
order in every period. Run on the ten development panels exactly as downloaded,
rather than through the benchmark harness that drops `rownames`, the single
condition rejected eight of ten correct keys. `identifier_like` is the guard the
two dropped conditions used to provide, and it is aimed at the actual cause: a
column that no one could have sorted on to *produce* the key, because it is
already determined by it.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

# A manufactured key is a rank, so it reproduces the sort column's order almost
# exactly, in every period. Genuine keys do not: an identifier assigned by size
# at the panel's start correlates with size and then drifts away from it.
RANK_CORRELATION_THRESHOLD = 0.98

# Periods needed before the agreement means anything. Two periods can agree by
# chance often enough to matter; a run of them cannot.
MINIMUM_PERIODS = 3

# Share of an entity's histories that must be flat before a column counts as a
# fixed function of the key. Not 1.0: a real file has a handful of entities with
# a repaired or back-filled value, and one of those should not make a row index
# look like a measurement.
IDENTIFIER_SHARE = 0.99


def identifier_like(
    frame: pd.DataFrame, key: tuple[str, ...], time: pd.Series, column: str
) -> bool:
    """Whether a column is a fixed function of the key rather than a measurement.

    Ordered by time inside each entity, such a column is constant or moves by a
    constant step, so its second difference is zero: a row index, an account
    number, an enrolment sequence, an age. A quantity anyone could have sorted a
    period by — spend, output, a vital sign — never has exactly zero second
    differences.

    This matters because the fingerprint asks whether the key reproduces a
    column's order. A column determined by the key reproduces it by
    construction, and reading that as evidence of a row numbering rejected eight
    of the ten development panels on their raw files.
    """
    values = pd.to_numeric(frame[column], errors="coerce")
    ordered = pd.DataFrame({"value": values, "_t": time.to_numpy()})
    for part in key:
        ordered[part] = frame[part].to_numpy()
    ordered = ordered.dropna(subset=["value"]).sort_values([*key, "_t"])

    grouped = ordered.groupby(list(key), sort=False)["value"]
    # Flat relative to the column's own magnitude, not to an absolute 1e-8:
    # second differences of values near 1e8 carry rounding above 1e-8, which
    # made a scaled row index read as a measurement and a correct key fail
    # (tests/metamorphic, relation 5).
    tolerance = 1e-8 * max(1.0, float(ordered["value"].abs().max()))
    curved = grouped.diff().diff().abs() > tolerance
    # Groups of fewer than three rows have no second difference to judge.
    judgeable = grouped.transform("size") >= 3
    if not judgeable.any():
        return False

    per_entity = curved[judgeable].groupby([ordered.loc[judgeable, part] for part in key]).any()
    if not len(per_entity):
        return False
    return float((~per_entity).mean()) >= IDENTIFIER_SHARE


# What gave the row numbering away: the key's own label order, or (when the
# labels were mapped through a lookup and no longer order anything) the rank
# each ID holds, which paneldx.rank_lock reads without the labels.
LABEL_ORDER, RANK_LOCK = "label_order", "rank_lock"


@dataclass(frozen=True)
class Fingerprint:
    """A key identified as a within-period row numbering.

    `rank_correlation` is the weakest period's agreement between the labels and
    the column; a rank lock reads no labels and leaves it None, and records how
    many IDs kept their rank in `n_entities` instead.
    """

    column: str
    rank_correlation: float | None
    n_periods: int
    evidence: str = LABEL_ORDER
    n_entities: int | None = None


def _is_numeric(series: pd.Series) -> bool:
    return pd.api.types.is_numeric_dtype(series) and not pd.api.types.is_bool_dtype(series)


def orderable(key: pd.Series) -> pd.Series | None:
    """The key as something that can be ranked, or None.

    A row numbering is consecutive integers, and a zero-padded one sorts the
    same way as a string, so both are orderable. A key of mixed types is not:
    pandas refuses to rank it, and an order invented for it would be arbitrary.
    """
    if _is_numeric(key):
        return key
    # Sorting the distinct values with Python's own comparison, not
    # `Series.rank`: pandas 1.5 ranks a mixed column after silently dropping
    # what it cannot compare, where later versions raise.
    try:
        sorted(pd.unique(key.dropna()))
    except TypeError:
        return None
    return key


def _within_period_ranks(frame: pd.DataFrame, columns: list[str], period: pd.Series):
    """Average ranks of every column inside each period, in one pass.

    One grouped call rather than a rank per period per column. On a panel with
    1,461 periods and 11 numeric columns the loop was 16,071 separate ranks and
    dominated the whole audit; it also re-ranked the key once per column.
    Averaged ties, as `Series.rank` gives, so the correlations are unchanged.
    """
    return frame[columns].groupby(period.to_numpy(), sort=False).rank()


def _per_period_correlation(
    ranked_key: np.ndarray, ranked_column: np.ndarray, codes: np.ndarray, n_periods: int
) -> np.ndarray:
    """Pearson of two rank vectors inside each period, from grouped sums.

    Pearson on averaged ranks is Spearman. Computing it from bincount sums
    keeps the whole thing in numpy: one pass per column instead of one pass per
    period.
    """
    usable = np.isfinite(ranked_key) & np.isfinite(ranked_column)
    if not usable.any():
        return np.array([])
    group = codes[usable]
    a, b = ranked_key[usable], ranked_column[usable]
    n = np.bincount(group, minlength=n_periods).astype("float64")
    sa, sb = np.bincount(group, a, n_periods), np.bincount(group, b, n_periods)
    saa = np.bincount(group, a * a, n_periods)
    sbb = np.bincount(group, b * b, n_periods)
    sab = np.bincount(group, a * b, n_periods)
    with np.errstate(invalid="ignore", divide="ignore"):
        covariance = sab - sa * sb / n
        spread = np.sqrt((saa - sa * sa / n) * (sbb - sb * sb / n))
        correlation = np.abs(covariance / spread)
    # Fewer than three rows in a period says nothing about an ordering.
    return np.asarray(correlation[(n >= 3) & np.isfinite(correlation)])


def within_period_rank_correlations(
    key: pd.Series, column: pd.Series, time: pd.Series
) -> list[float]:
    """Absolute Spearman correlation between key and column, one per period.

    Per period rather than pooled: a row numbering is a rank *inside* each
    period, and pooling would dilute that with between-period variation.
    """
    frame = pd.DataFrame({"key": key.to_numpy(), "column": pd.to_numeric(column, errors="coerce")})
    codes, uniques = pd.factorize(time.to_numpy(), sort=False)
    ranked = _within_period_ranks(frame, ["key", "column"], pd.Series(codes))
    return list(
        _per_period_correlation(
            ranked["key"].to_numpy(dtype="float64"),
            ranked["column"].to_numpy(dtype="float64"),
            codes,
            len(uniques),
        )
    )


def rekey_fingerprint(
    frame: pd.DataFrame,
    key: tuple[str, ...],
    time: pd.Series,
    columns: list[str],
    *,
    rank_correlation_threshold: float = RANK_CORRELATION_THRESHOLD,
) -> Fingerprint | None:
    """The sort column behind a manufactured key, or None.

    Every period must agree, and the weakest one decides rather than the
    average: a genuine identifier assigned in order of size at the panel's start
    reproduces that order well early on and then drifts, which an average would
    happily hide.

    Only single-column keys are considered. A row numbering is one column of
    consecutive integers; a compound key is not one, and testing compound keys
    would invite a false positive on a genuine key that happens to track a
    measurement.
    """
    if len(key) != 1:
        return None

    entity = orderable(frame[key[0]])
    if entity is None:
        return None

    best: Fingerprint | None = None
    best_weakest = -1.0
    for column in columns:
        if not _is_numeric(frame[column]):
            continue
        if identifier_like(frame, key, time, column):
            continue
        per_period = within_period_rank_correlations(entity, frame[column], time)
        if len(per_period) < MINIMUM_PERIODS:
            continue
        weakest = min(per_period)
        if weakest < rank_correlation_threshold:
            continue
        if weakest > best_weakest:
            best_weakest = weakest
            best = Fingerprint(column=column, rank_correlation=weakest, n_periods=len(per_period))
    return best
