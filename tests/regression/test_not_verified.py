"""A key nothing contradicted is not a key known to be right.

Every check paneldx can run compares an entity with its own past. A key that was
already wrong when the file began agrees with itself forever: the wrong rows
follow the wrong rows, consistently. Protocols 3.21.1 and 3.22.1 measured how
much of that is recoverable - with the correct answer handed over free and no
search performed, day-one damage separated on 6 of 13 panels at 10% damage and 8
of 13 at 20%, and on the most customer-shaped panel in the benchmark on neither.

So a pass says "nothing contradicted this", and these tests hold the wording to
that. The contract is protocol 3.23.0.
"""

import json

import numpy as np
import pandas as pd

from paneldx import audit, to_html, to_json, validate_key
from paneldx.review import Label, Review
from paneldx.status import CHECKED_AGAINST, CONTRADICTED, NOT_VERIFIED
from paneldx.verify import DAMAGE_SUSPECTED

FORBIDDEN = ("fine", "valid", "correct", "verified by", "is verified")


def panel(entities=120, periods=30, rho=0.95, seed=0, columns=3):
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
    # An invariant so the key can reach `pass` rather than stopping at `warn`.
    frame["cohort"] = frame["uid"] % 7
    return frame


def deranged(frame, share, first_period=0, seed=1):
    """Relabel a share of entities within each period from `first_period` on."""
    out = frame.copy()
    rng = np.random.default_rng(seed)
    chosen = rng.choice(out["uid"].unique(), size=int(out["uid"].nunique() * share), replace=False)
    touched = out["uid"].isin(chosen) & (out["period"] >= first_period)
    for ordinal, (_, index) in enumerate(out[touched].groupby("period").groups.items()):
        block = out.loc[index, "uid"].to_numpy(copy=True)
        if len(block) < 2:
            continue
        order = np.argsort(block)
        shift = 1 + ordinal % (len(block) - 1)
        out.loc[index[order], "uid"] = block[order][np.roll(np.arange(len(block)), shift)]
    return out


def confirmations(frame, original, key="uid", n=20):
    """Labels for entities the damage genuinely left alone."""
    same = (original[[key]].to_numpy() == frame[[key]].to_numpy()).all(axis=1)
    labels = frame[key].astype(str)
    moved = set(labels[~same].unique())
    untouched = [e for e in labels.unique() if e not in moved]
    return Review(
        data_sha256="",
        key=(key,),
        time_col="period",
        labels=[
            # scope="history": this fixture stands for an external source that
            # establishes the whole sequence, which is the only answer that may
            # hold an entity in the real component. A pair answer deliberately
            # cannot, and tests/unit/test_review.py holds that.
            Label(entity=str(e), periods=("", ""), answer="same", timestamp="", scope="history")
            for e in untouched[:n]
        ],
    )


# 1. day-one corruption is never headlined as fine


def test_day_one_corruption_is_not_called_fine():
    report = validate_key(deranged(panel(), 0.2), "uid", "period")

    assert report.verification.outcome != CHECKED_AGAINST
    lowered = report.verdict.lower()
    assert not any(word in lowered for word in FORBIDDEN), report.verdict
    assert "supported by the data" not in lowered


# 2. a clean file is not called broken


def test_a_clean_file_is_not_called_broken():
    report = validate_key(panel(), "uid", "period")

    assert report.status != "fail"
    assert report.verification.outcome != CONTRADICTED
    assert "not verified" in report.verdict.lower(), report.verdict


def test_a_clean_pass_says_not_verified_rather_than_supported():
    report = validate_key(panel(), "uid", "period")

    if report.status == "pass":
        assert report.verification.outcome == NOT_VERIFIED
        assert "no contradiction was found" in report.verdict


# 3. existing contradictions still fail


def test_a_duplicated_entity_period_still_fails():
    frame = panel(entities=40, periods=10)
    doubled = pd.concat([frame, frame.head(80)], ignore_index=True)

    report = validate_key(doubled, "uid", "period")

    assert report.status == "fail"
    assert report.verification.outcome == CONTRADICTED


def test_a_row_numbering_is_still_caught_by_the_fingerprint():
    frame = panel(entities=60, periods=12)
    ranked = frame.sort_values(["period", "x0"], ascending=[True, False]).reset_index(drop=True)
    ranked["row_id"] = ranked.groupby("period").cumcount()

    report = validate_key(ranked.drop(columns=["uid"]), "row_id", "period")

    # Flagged as damage, never as verified; a contradiction needs more than the
    # label order from 0.7.1 (a correct key numbered once looks the same).
    assert report.status == "warn"
    assert report.reason == "positional_key_suspected"
    assert report.verification.outcome == DAMAGE_SUSPECTED


# 4. later-arising damage is still detected


def test_damage_arriving_later_is_still_detected():
    frame = panel(entities=200, periods=40)
    late = deranged(frame, 0.5, first_period=20)

    report = validate_key(late, "uid", "period")

    assert report.reference.usable, report.reference.reason
    assert report.reference.rise > 0.10, report.reference.rise
    assert report.status in ("warn", "fail")


# 5. missing or collapsed confirmations are refused out loud


def test_too_few_confirmations_are_refused_explicitly():
    frame = panel()
    damaged = deranged(frame, 0.2)
    thin = confirmations(damaged, frame, n=5)

    report = validate_key(damaged, "uid", "period", review=thin)

    assert report.verification.outcome != CHECKED_AGAINST
    assert report.review_refusal, "a refusal must be recorded, not silently ignored"
    assert "could be used" in report.review_refusal


def test_usable_confirmations_are_named_as_what_it_was_checked_against():
    frame = panel()
    damaged = deranged(frame, 0.2)

    report = validate_key(damaged, "uid", "period", review=confirmations(damaged, frame))

    # Either the confirmations became the reference, or the report says why not.
    # A `warn` can rest on confirmed entities too, so this asks what it was
    # compared with rather than what the verdict was.
    if report.reference.source == "confirmed_entities":
        assert report.verification.checked_against == "confirmed_entities"
    else:
        assert report.review_refusal, "either it was used, or it says why not"


# 6. every output names the evidence source


def test_json_names_the_evidence_source():
    result = audit(panel(), "period", key="uid")

    payload = json.loads(to_json(result))

    key = payload["keys"][0]
    assert key["verification"] in (NOT_VERIFIED, CHECKED_AGAINST)
    assert "checked_against" in key
    assert "confirmations_refused" in key
    # the raw measurements survive alongside the summary
    assert key["contamination"]["status"]
    assert key["reference"]["usable"] in (True, False)


def test_html_names_the_evidence_source():
    html = to_html(audit(panel(), "period", key="uid"))

    assert "verification" in html
    assert "checked against" in html.lower()


def test_the_command_line_headline_does_not_say_supported():
    result = audit(panel(), "period", key="uid")

    headlines = " ".join(f.headline for f in result.findings).lower()

    assert "entity key supported" not in headlines
    assert "not verified" in headlines or "checked against" in headlines
