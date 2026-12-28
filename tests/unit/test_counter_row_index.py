"""detect_counters sets row identifiers aside instead of calling them counters."""

from paneldx import detect_counters
from tests.factories import make_panel


def test_a_row_number_is_not_a_counter():
    df = make_panel().sort_values(["uid", "period"]).reset_index(drop=True)
    df["rownames"] = range(1, len(df) + 1)
    report = detect_counters(df, "uid", "period")
    assert "rownames" not in report.counters
    assert report.row_index_columns == ["rownames"]
    # The real cumulative columns are still found.
    assert {"total_visits", "total_spend"} <= set(report.counters)


def test_without_a_row_number_nothing_is_set_aside():
    report = detect_counters(make_panel(), "uid", "period")
    assert report.row_index_columns == []
