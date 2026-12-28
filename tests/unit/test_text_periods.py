"""Text time columns are ordered by sorting; one that sorts out of time order is refused (0.7.1)."""

from __future__ import annotations

import pandas as pd
import pytest

from paneldx import audit, discover_keys, validate_key
from paneldx.periods import text_time_problem


def _panel(periods: list[str]) -> pd.DataFrame:
    rows = [(f"e{i}", p, i * 10 + j) for i in range(6) for j, p in enumerate(periods)]
    return pd.DataFrame(rows, columns=["id", "t", "x"])


@pytest.mark.parametrize(
    "periods",
    [
        ["01/15/2019", "02/15/2019", "12/15/2018"],  # month first, years cross
        ["Jan 2020", "Feb 2020", "Mar 2020", "Apr 2020"],  # month names
        ["15.01.2019", "15.02.2019", "15.12.2018"],
        ["Jul-17", "Aug-17", "Sep-17", "Oct-17"],  # month-year: NaT on pandas 1.5 before 0.7.1
    ],
)
def test_text_dates_that_sort_out_of_time_order_are_refused(periods):
    assert text_time_problem(pd.Series(periods), "t") is not None
    df = _panel(periods)
    with pytest.raises(ValueError, match="alphabetical order is not their order in time"):
        validate_key(df, "id", "t")
    with pytest.raises(ValueError, match="alphabetical order"):
        audit(df, "t", key="id")
    with pytest.raises(ValueError, match="alphabetical order"):
        discover_keys(df, "t")


@pytest.mark.parametrize(
    "periods",
    [
        ["2019-01-15", "2019-02-15", "2020-01-01"],  # ISO dates sort in time order
        ["2001Q1", "2001Q2", "2002Q1"],
        ["2015-16", "2016-17", "2017-18"],  # spans
        ["1999", "2000", "2001"],
        ["wave a", "wave b", "wave c"],  # labels, not dates
        ["2019-01-01", "2019-01-01 00:00", "2019-02-01"],  # one instant, two spellings
    ],
)
def test_text_that_sorts_in_time_order_or_is_not_dates_is_accepted(periods):
    assert text_time_problem(pd.Series(periods), "t") is None


def test_typed_dates_are_never_refused():
    when = pd.to_datetime(pd.Series(["2019-01-15", "2019-02-15", "2018-12-15"]))
    assert text_time_problem(when, "t") is None
    assert text_time_problem(pd.Series([3, 1, 2]), "t") is None


def test_the_converted_column_is_accepted():
    df = _panel(["01/15/2019", "02/15/2019", "12/15/2018"])
    df["t"] = pd.to_datetime(df["t"], format="%m/%d/%Y")
    validate_key(df, "id", "t")  # no error


@pytest.mark.parametrize(
    "periods",
    [["Jul-17", "Aug-17"], ["Jul 17", "Aug 17"], ["July-2017", "August-2017"], ["Jul 2017"] * 2],
)
def test_month_year_text_is_read_as_a_month_on_every_pandas(periods):
    from paneldx.periods import _as_dates

    got = _as_dates(pd.Series(periods))
    assert got.notna().all()
    assert (got.dt.day == 1).all() and (got.dt.year == 2017).all()
    assert got.dt.month.tolist()[0] == 7
