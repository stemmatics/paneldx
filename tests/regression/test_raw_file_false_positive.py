"""The fingerprint must not fire on a file that carries a row index.

Real CSVs carry identifier-like columns: the row index R writes out as
`rownames`, an account number handed out in registration order, an enrolment
sequence, an age that rises by one each period. Each of those reproduces the
key's within-period order exactly, which is the whole of the fingerprint test.

This was measured, not imagined. The benchmark harness drops `rownames` through
the manifest's `drop_columns`, so the detector looked clean there while
rejecting eight of the ten development panels as row numberings when run on the
files exactly as downloaded.
"""

import numpy as np
import pandas as pd
import pytest

from paneldx import validate_key


def panel_with_identifier_columns(n=200, t=6, seed=0):
    """A correctly keyed panel carrying the columns real files carry."""
    rng = np.random.default_rng(seed)
    spend = rng.lognormal(6, 1.0, n)
    frames = []
    for period in range(t):
        spend = spend * rng.lognormal(0, 0.3, n)
        frames.append(
            pd.DataFrame(
                {
                    "uid": np.arange(n),
                    "period": period,
                    # Constant per entity, handed out in key order.
                    "account_no": 90_000 + np.arange(n),
                    # Rises by exactly one each period.
                    "age": 30 + period + (np.arange(n) % 40),
                    "spend": spend,
                    "score": rng.normal(0, 1, n),
                }
            )
        )
    out = pd.concat(frames, ignore_index=True)
    # The global row index, as R writes it.
    out.insert(0, "rownames", np.arange(1, len(out) + 1))
    return out


def renumbered(df, sort_column="spend"):
    """The genuine defect: sort each period, then number the rows."""
    out = df.sort_values(["period", sort_column], ascending=[True, False]).reset_index(drop=True)
    out["row_id"] = out.groupby("period").cumcount()
    return out.drop(columns=["uid", "rownames"])


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_a_correct_key_is_not_called_a_row_numbering(seed):
    report = validate_key(panel_with_identifier_columns(seed=seed), "uid", "period")

    assert report.reason != "positional_key_detected"
    assert report.status != "fail"


@pytest.mark.parametrize("column", ["rownames", "account_no", "age"])
def test_no_single_identifier_column_triggers_the_fingerprint(column):
    """Each one alone, so a failure names which kind of column did it."""
    df = panel_with_identifier_columns()
    report = validate_key(df[["uid", "period", "spend", "score", column]], "uid", "period")

    assert report.reason != "positional_key_detected"


def test_a_real_row_numbering_is_still_caught():
    """The filter must not cost the detection it exists to protect."""
    report = validate_key(renumbered(panel_with_identifier_columns()), "row_id", "period")

    assert report.status == "warn"
    assert report.reason == "positional_key_suspected"
    assert report.fingerprint.column == "spend"


def test_a_row_numbering_is_caught_even_beside_identifier_columns():
    """`account_no` and `age` are still in the frame and still identifier-like;
    the sort column is what must be named."""
    df = panel_with_identifier_columns()
    out = df.sort_values(["period", "spend"], ascending=[True, False]).reset_index(drop=True)
    out["row_id"] = out.groupby("period").cumcount()
    report = validate_key(out.drop(columns=["uid", "rownames"]), "row_id", "period")

    assert report.reason == "positional_key_suspected"
    assert report.fingerprint.column == "spend"
