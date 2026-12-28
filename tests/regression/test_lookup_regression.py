"""The lookup rule in paneldx.lookup gives 0.6.0's per-ID answers, bit for bit.

The fixture was written from the harness code of release/0.6.0 before the rule
moved into the package. The full recomputation needs the gitignored raw data
and about ten minutes, so it runs only when PANELDX_LOOKUP_REGRESSION=1 (and
PANELDX_VALIDATION_DATA, if the data are not under tests/validation/data).
What can be checked without the data is checked always.
"""

import json
import os

import pytest

from validation.harness import lookup_regression as lr


def fixture():
    return json.loads(lr.FIXTURE.read_text())


def test_the_fixture_covers_every_panel_rule_cell_and_seed():
    units = fixture()["units"]
    assert len(units) == 828
    panels = {u.split("|")[0] for u in units}
    assert panels == {"produc", "cigar", "sumhes", *lr.HELD_OUT_2}
    for unit in units.values():
        assert unit["false_alarms"] + unit["damaged"] - unit["misses"] == unit["no"]


def test_compare_names_every_difference():
    units = fixture()["units"]
    changed = {**units, "cigar|primary|clean|0": {**units["cigar|primary|clean|0"], "sha256": "0"}}
    del changed["imf_weo|registered|rekey|0"]
    problems = lr.compare(units, changed)
    assert len(problems) == 2


@pytest.mark.skipif(
    os.environ.get("PANELDX_LOOKUP_REGRESSION") != "1",
    reason="set PANELDX_LOOKUP_REGRESSION=1 (needs the cached raw data)",
)
def test_paneldx_lookup_reproduces_every_0_6_0_answer():
    data, sources, bundle = lr.default_dirs()
    if not (sources.exists() and bundle.exists()):
        pytest.skip(f"raw data not found under {data}")
    actual = lr.compute(data, sources, bundle)
    assert lr.compare(fixture()["units"], actual) == []
