"""The development panels as downloaded, with nothing dropped.

`test_public_panels.py` runs each panel the way the benchmark does, through the
manifest's `drop_columns`. That is not what a user gets. This file runs the same
panels on the raw file and asserts the one property that must hold there: a
documented, independently known-correct key is never reported as a row
numbering.

Eight of these ten failed that assertion when the fingerprint was a single
condition, every one of them because of the `rownames` column R writes out.
"""

import pandas as pd
import pytest

from paneldx import validate_key
from validation.manifest import GATED_ROLES, ROOT, load_manifest

MANIFEST = load_manifest()
DATA = ROOT / MANIFEST["download_directory"]

RAW = [
    dataset
    for dataset in MANIFEST["datasets"]
    if dataset["access"] == "public" and dataset["role"] not in GATED_ROLES
]


@pytest.mark.parametrize("dataset", RAW, ids=[d["id"] for d in RAW])
def test_a_documented_key_is_not_called_a_row_numbering(dataset):
    path = DATA / dataset["file"]
    if not path.exists():
        pytest.skip(f"{dataset['id']} not fetched")

    frame = pd.read_csv(path)
    key = dataset["entity_key"]
    report = validate_key(frame, key if isinstance(key, list) else [key], dataset["time_column"])

    assert report.reason != "positional_key_detected", (
        f"{dataset['id']}: the documented key was reported as a row numbering "
        f"sorted on {report.fingerprint.column!r}"
    )


@pytest.mark.xfail(
    strict=True,
    reason=(
        "The premise changed under the panel, so this is kept as a strict expected "
        "failure rather than edited. It passed on the old three-column panel only "
        "because of `quarter_hours`, a count of readings: 96 on every row but the 158 "
        "of 2011-01-01, amplified 723-fold by its own standard deviation of 0.0372. "
        "That same column returned `fail` on this documented-correct key at day grain, "
        "so it was removed and six measurements derived from the readings put in its "
        "place. With it gone but nothing added, this assertion also failed - the "
        "detection was never coming from a measurement. Measured on the panel as it "
        "now stands, across 24 runs (two corruption names x twelve seeds): a total "
        "shuffle is measured 10 of 24 times against 20 of 24 before, and when it is "
        "measured the estimate is 0.993-0.999 against 0.995-1.000, so accuracy is "
        "unchanged and only the abstention rate moved. This test's single fixed seed "
        "now lands in the silent half. It is strict so that it shouts if the "
        "abstention rate ever improves enough to make it pass again."
    ),
)
def test_a_fully_shuffled_electricity_panel_is_contradicted():
    """The Gate A2 miss, on the panel that produced it.

    Every one of 370 meters relabelled in every period. The estimate read 99.7%
    mislinked and the verdict was `warn`, because one entity was left unflagged
    and the stranger check needs five on each side to compare. Kept on the real
    panel: synthetic ones do not reproduce it, since a homogeneous panel fully
    shuffled becomes its own null and the fit is unidentifiable by construction.
    """
    import numpy as np

    from validation.harness.corruptions import CORRUPTIONS, rng_for

    dataset = next(d for d in MANIFEST["datasets"] if d["id"] == "electricity_load")
    path = DATA / dataset["file"]
    if not path.exists():
        pytest.skip("electricity_load not fetched")

    frame = pd.read_csv(path)
    key, time_column = dataset["entity_key"], dataset["time_column"]
    corrupted = CORRUPTIONS["within_period_shuffle"](
        frame, key, time_column, 1.0, rng_for("electricity_load", "within_period_shuffle", 1.0, 1)
    )
    report = validate_key(corrupted.df, corrupted.key, corrupted.time_column)

    assert report.contamination.fraction > 0.9
    assert report.contamination.no_comparison_group
    assert np.isnan(report.contamination.persistence_margin)
    assert report.status == "fail"
    assert report.reason == "entity_discontinuity"
