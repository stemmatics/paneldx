"""Lab pack v2: one- and two-letter names are not matched automatically."""

import numpy as np
import pandas as pd

from paneldx.packs import get_pack, suggest_packs
from paneldx.packs.matching import match_pack


def _panel():
    rng = np.random.default_rng(0)
    n, t = 40, 5
    return pd.DataFrame(
        {
            "firm": np.repeat(np.arange(n), t),
            "year": np.tile(np.arange(2000, 2000 + t), n),
            "k": rng.lognormal(3, 1, n * t),
            "na": rng.normal(140, 3, n * t),
        }
    )


def test_short_names_are_not_matched_by_name():
    matches = match_pack(_panel(), get_pack("lab"), ["firm"], "year")
    assert matches["potassium"].column is None
    assert matches["sodium"].column is None


def test_a_short_name_can_still_be_mapped():
    matches = match_pack(_panel(), get_pack("lab"), ["firm"], "year", {"potassium": "k"})
    assert matches["potassium"].column == "k"


def test_a_capital_stock_called_k_suggests_no_lab_pack():
    assert not [s for s in suggest_packs(_panel(), ["firm"], "year") if s.pack == "lab"]
