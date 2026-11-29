"""The two structural checks of protocol 3.30.0, and what became of each.

No-linkage is a diagnostic, not evidence of damage.
The exit/re-entry split check is measured and reported but does not drive the
verdict: it failed its gate on the one customer-shaped panel, on every seed,
because the customers who leave a churny panel resemble the ones who arrive.
"""

import numpy as np
import pandas as pd

from paneldx import audit, to_json, validate_key
from paneldx.evidence import exit_reentry
from paneldx.keys import _usable_columns, entity_key


def panel(entities=200, periods=40, rho=0.95, seed=0, columns=3):
    rng = np.random.default_rng(seed)
    series = [rng.normal(0, 1, entities) for _ in range(columns)]
    frames = []
    for period in range(periods):
        block = {"uid": np.arange(entities), "period": period}
        for i, values in enumerate(series):
            series[i] = rho * values + np.sqrt(1 - rho**2) * rng.normal(0, 1, entities)
            block[f"x{i}"] = series[i]
        frames.append(pd.DataFrame(block))
    frame = pd.concat(frames, ignore_index=True)
    frame["cohort"] = frame["uid"] % 7
    return frame


def shuffled(frame, seed=1):
    out = frame.copy()
    rng = np.random.default_rng(seed)
    for _, index in out.groupby("period").groups.items():
        out.loc[index, "uid"] = rng.permutation(out.loc[index, "uid"].to_numpy())
    return out


def split_at(frame, entities, period, offset=9000):
    """The named entities continue under a new integer label from `period` on."""
    out = frame.copy()
    late = out["uid"].isin(entities) & (out["period"] >= period)
    out.loc[late, "uid"] = out.loc[late, "uid"] + offset
    return out


# --- no linkage information: diagnostic only


def test_a_fully_shuffled_key_is_named_as_carrying_no_linkage():
    report = validate_key(shuffled(panel()), "uid", "period")

    assert report.status == "inconclusive"
    assert report.reason == "no_linkage_information"
    assert report.verification.outcome != "damage_suspected"
    assert report.linkage.measured
    assert report.linkage.p >= 0.05
    assert "does not establish damage" in report.verdict


def test_a_correct_key_links_rows_far_better_than_chance():
    report = validate_key(panel(), "uid", "period")

    assert report.linkage.measured
    assert report.linkage.share > 0.5, report.linkage.share
    assert report.linkage.p < 0.001
    assert report.reason != "no_linkage_information"


# --- exit and re-entry: measured, reported, not a verdict


def test_a_planted_split_is_found_by_the_check_and_the_pairs_are_named():
    frame = split_at(panel(), list(range(10)), period=20)
    ent = entity_key(frame, ["uid"])
    columns = list(_usable_columns(frame, ("uid",), "period"))

    check = exit_reentry(frame, ent, frame["period"], columns)

    assert check.measured and check.suspected, check
    named = {(int(a), int(b), t) for a, b, t in check.pairs}
    codes = dict(zip(frame["uid"], ent, strict=False))
    expected = {(codes[i], codes[i + 9000], 19) for i in range(10)}
    assert expected & named, f"none of the planted pairs was named: {sorted(named)[:5]}"


def test_the_split_check_does_not_drive_the_verdict():
    """It failed its gate on the customer-shaped panel, so it is reported only."""
    frame = split_at(panel(), list(range(10)), period=20)

    report = validate_key(frame, "uid", "period")

    assert report.split.suspected, "the measurement itself must still be there"
    assert report.reason != "entity_split_suspected"


def test_json_carries_both_and_says_which_drives_the_verdict():
    import json

    payload = json.loads(
        to_json(audit(split_at(panel(), list(range(10)), 20), "period", key="uid"))
    )

    key = payload["keys"][0]
    assert key["linkage"]["measured"] is True
    assert key["split"]["suspected"] is True
    assert key["split"]["drives_verdict"] is False
    assert key["split"]["pairs"]
