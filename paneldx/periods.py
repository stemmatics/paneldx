"""The panel's period axis, in one place.

Two questions are asked of a time column all over this package: what are its
distinct periods, in order, and where on that list does each row sit. Both had
been written out by hand at every call site, and the hand-written version is
the kind that goes quietly wrong: `within_file_reference` subtracted raw time
values, which raises on a date column and silently closes up holes in an
unbalanced panel.

Adjacency is a difference of one **position**, never a difference of one in the
raw values. That is what makes a hole in an unbalanced panel, or the space
between two sampled windows, plainly not a step. The axis has to be taken on
the whole panel before anything is cut away, or the space between two windows
closes up and the boundary looks adjacent again.
"""

from __future__ import annotations

import warnings

import numpy as np
import pandas as pd

# A text column is read as dates when at least this share of its distinct
# values parse; below it the column is taken for labels, not dates.
DATE_SHARE = 0.95


def period_axis(time: pd.Series | np.ndarray) -> np.ndarray:
    """The panel's distinct periods, in order.

    Sorted, so position on this list is comparable across entities however the
    rows happen to be laid out in the file.
    """
    return np.sort(pd.unique(np.asarray(time)))


def period_positions(time: pd.Series) -> pd.Series:
    """Each row's position on the panel's period axis, counted from zero."""
    ordered = pd.Index(period_axis(time))
    positions = np.asarray(ordered.get_indexer(pd.Index(time.to_numpy())), dtype="int64")
    return pd.Series(positions, index=time.index)


# pandas 2.0 added format="mixed" (each value parsed on its own). Before it,
# that string is taken for a literal format and, under errors="coerce", every
# value silently becomes NaT, so the version is checked rather than an
# exception awaited; pandas 1.x parses each value on its own by default.
_MIXED_FORMAT = int(pd.__version__.split(".")[0]) >= 2


# Month-year text that pandas' own parser reads differently by version: pandas
# 1.5 gives NaT for 'Jul-17' (so the column passed as labels and was never
# checked), pandas 3.1.2 reads it as 17 July of year 1. An explicit
# format that fits the column is tried first, so every version reads it the
# same way, as a month.
_MONTH_YEAR_FORMATS = ("%b-%y", "%b %y", "%b-%Y", "%b %Y", "%B-%y", "%B %y", "%B-%Y", "%B %Y")


def _as_dates(text: pd.Series) -> pd.Series:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for fmt in _MONTH_YEAR_FORMATS:
            dates = pd.to_datetime(text, format=fmt, errors="coerce", utc=True)
            if dates.notna().mean() >= DATE_SHARE:
                return dates
        if _MIXED_FORMAT:
            return pd.to_datetime(text, format="mixed", errors="coerce", utc=True)
        return pd.to_datetime(text, errors="coerce", utc=True)


def text_time_problem(time: pd.Series, name: str) -> str | None:
    """Why a text time column cannot be ordered as written, or None if it can.

    Periods are ordered by sorting their values, so a text column is put in
    alphabetical order: right for '2019-03-01' or '2019Q1', wrong for
    '03/01/2019' or 'Mar 2019'. When the column reads as dates and the two
    orders disagree, every check that steps from one period to the next would
    step through the wrong sequence, so the column is refused rather than
    guessed at (month first or day first cannot always be told apart).
    """
    if pd.api.types.is_numeric_dtype(time) or pd.api.types.is_datetime64_any_dtype(time):
        return None
    distinct = pd.Series(pd.unique(time.dropna().astype(str).to_numpy()), dtype=object)
    if len(distinct) < 2:
        return None
    dates = _as_dates(distinct)
    read = dates.notna()
    if read.mean() < DATE_SHARE:
        return None
    alphabetical = distinct[read].sort_values(kind="stable").index
    if dates[alphabetical].is_monotonic_increasing:  # ties (one instant, two spellings) are fine
        return None
    examples = ", ".join(repr(v) for v in distinct[read][alphabetical[:3]])
    return (
        f"time column {name!r} holds dates as text ({examples}, ...) whose alphabetical "
        "order is not their order in time, and periods are ordered by sorting; convert "
        "it first, e.g. df[col] = pd.to_datetime(df[col], format=...), or give periods "
        "as numbers"
    )


def require_orderable_time(df: pd.DataFrame, time_col: str) -> None:
    """Raise ValueError for a text time column that sorts out of time order."""
    problem = text_time_problem(df[time_col], time_col)
    if problem is not None:
        raise ValueError(problem)
