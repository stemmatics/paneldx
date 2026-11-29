"""Review mode: a person's answers change the estimate, never silently."""

import json

import numpy as np
import pandas as pd
import pytest

from paneldx import KeyValidationPolicy, audit, to_html, validate_key
from paneldx.cli import main
from paneldx.review import (
    Review,
    ReviewMismatch,
    label,
    load_review,
    pairs_to_review,
    review_candidates,
    review_path_for,
    save_review,
    sha256_of,
)
from tests.unit.test_contamination import ar1_panel, plant


def panel_with_invariant(**kwargs):
    """A persistent panel with one column that can lift it to `pass`."""
    df = ar1_panel(**kwargs)
    df["region"] = (df["uid"] % 5).astype(str)
    return df


def review_saying(report, answer, data_path=None, key=("uid",), time="period", scope="history"):
    """A review of every flagged entity.

    `scope` defaults to "history" here, not because that is the common case but
    because these tests exercise the re-fit, and only a confirmed history may
    hold an entity in the real component. A pair answer deliberately cannot, and
    `test_a_confirmed_pair_does_not_clear_the_whole_entity` is what holds that.
    """
    digest = sha256_of(data_path) if data_path is not None else "0" * 64
    review = Review(data_sha256=digest, key=key, time_col=time)
    for entity in report.contamination.entities:
        review.labels.append(label(entity, (0, 1), answer, scope=scope))
    return review


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Premise deleted by protocol 3.16.0, so this is kept as a strict expected "
        "failure rather than edited. It asserts a verdict from the *absolute* "
        "contamination level, and the verdict now comes from the rise above the "
        "panel's own reference. This panel plants damage in every period, so both "
        "windows read the same level and the rise is nil by construction - measured "
        "here as +0.003 at 10% planted, -0.006 at 50% and +0.003 at 90%, while the "
        "estimate stays exact at 0.100, 0.500 and 0.900. That is the accepted limit "
        "recorded in 3.14.0: damage present from the first period is invisible to an "
        "early-versus-late comparison. Strict, so it shouts if a rise-bearing "
        "reference ever makes this panel judgeable again."
    ),
)
def test_confirming_the_flagged_entities_real_lifts_a_flagged_key():
    """The case review mode exists for: a heterogeneous panel whose restless
    half is flagged, and a reviewer who looks and confirms they are the same
    entity. The stranger check is switched off here so the panel is flagged
    whatever margin the calibration settles on; the test is about what the
    answers do, not about where the line sits."""
    n = 400
    rho = np.where(np.arange(n) < n // 2, 0.9, 0.3)
    df = panel_with_invariant(n=n, rho_by_entity=rho)
    # Guard off so the panel is flagged whatever margin the calibration picks,
    # and the fail line out of reach so the flag lands as `warn`, which is the
    # verdict a review is meant to lift.
    guard_off = KeyValidationPolicy(stranger_persistence_margin=1.0, fail_contaminated_low=1.0)
    before = validate_key(df, "uid", "period", policy=guard_off)
    assert before.reason == "partial_discontinuity"

    after = validate_key(
        df, "uid", "period", policy=guard_off, review=review_saying(before, "same")
    )

    assert after.status == "pass"
    assert after.reviewed is not None
    assert after.contamination.fraction < before.contamination.fraction
    assert "you confirmed" in after.verdict


def test_confirming_genuinely_swapped_entities_real_cannot_rescue_a_broken_invariant():
    """A reviewer can be wrong. Confirming swapped entities as real lowers the
    estimate, but the invariant those entities broke stays broken, so the key
    does not reach `pass` on their word alone."""
    df = plant(panel_with_invariant(), 0.10)
    before = validate_key(df, "uid", "period")

    after = validate_key(df, "uid", "period", review=review_saying(before, "same"))

    assert after.contamination.fraction < before.contamination.fraction
    assert after.status != "pass"
    assert not after.invariant_cols


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Premise deleted by protocol 3.16.0, so this is kept as a strict expected "
        "failure rather than edited. It asserts a verdict from the *absolute* "
        "contamination level, and the verdict now comes from the rise above the "
        "panel's own reference. This panel plants damage in every period, so both "
        "windows read the same level and the rise is nil by construction - measured "
        "here as +0.003 at 10% planted, -0.006 at 50% and +0.003 at 90%, while the "
        "estimate stays exact at 0.100, 0.500 and 0.900. That is the accepted limit "
        "recorded in 3.14.0: damage present from the first period is invisible to an "
        "early-versus-late comparison. Strict, so it shouts if a rise-bearing "
        "reference ever makes this panel judgeable again."
    ),
)
def test_confirming_the_flagged_entities_different_keeps_the_contradiction():
    df = plant(ar1_panel(), 0.50)
    before = validate_key(df, "uid", "period")
    assert before.status == "fail"

    after = validate_key(df, "uid", "period", review=review_saying(before, "different"))

    assert after.status == "fail"
    assert after.reason == "entity_discontinuity"
    assert after.reviewed is None
    assert "the estimate stands" in after.verdict


def test_both_estimates_are_always_reported():
    """A review never replaces the number a reader would otherwise have seen."""
    df = plant(panel_with_invariant(), 0.10)
    before = validate_key(df, "uid", "period")
    after = validate_key(df, "uid", "period", review=review_saying(before, "same"))

    html = to_html(audit(df, "period", key="uid", review=review_saying(before, "same")))

    assert after.reviewed.fraction == pytest.approx(before.contamination.fraction)
    assert "before review" in html


def test_a_review_made_from_a_different_file_is_refused(tmp_path):
    data = tmp_path / "panel.csv"
    ar1_panel(n=60, t=4).to_csv(data, index=False)
    other = tmp_path / "other.csv"
    ar1_panel(n=60, t=4, seed=9).to_csv(other, index=False)
    review = Review(data_sha256=sha256_of(other), key=("uid",), time_col="period")
    path = review_path_for(data)
    save_review(review, path)

    with pytest.raises(ReviewMismatch):
        load_review(path, data_path=data)


def test_the_audit_command_refuses_a_mismatched_review(tmp_path, capsys):
    data = tmp_path / "panel.csv"
    ar1_panel(n=60, t=4).to_csv(data, index=False)
    path = review_path_for(data)
    save_review(Review(data_sha256="f" * 64, key=("uid",), time_col="period"), path)

    with pytest.raises(SystemExit) as stop:
        main(["audit", str(data), "--time", "period", "--key", "uid", "--review", str(path)])

    assert "refusing the review" in str(stop.value)


def test_the_review_command_writes_the_answers_beside_the_data(tmp_path, monkeypatch):
    import paneldx.cli as cli

    data = tmp_path / "panel.csv"
    df = plant(panel_with_invariant(n=200, t=6), 0.10)
    df.to_csv(data, index=False)
    answers = iter(["y", "n", "", "yes", "no"] * 10)
    monkeypatch.setattr(cli, "ask", lambda prompt: next(answers))

    code = main(["review", str(data), "--key", "uid", "--time", "period", "--n", "5"])

    assert code == 0
    written = json.loads(review_path_for(data).read_text())
    assert written["data_sha256"] == sha256_of(data)
    assert [item["answer"] for item in written["labels"]] == [
        "same",
        "different",
        "skip",
        "same",
        "different",
    ]
    assert all(len(item["periods"]) == 2 for item in written["labels"])


def test_the_review_command_can_start_when_nothing_was_flagged(tmp_path, capsys, monkeypatch):
    """Protocol 3.25.0. Review used to refuse here, which was the whole problem.

    Candidates came only from flagged entities, so review depended on the
    detector it exists to rescue: on 192 of 351 benchmark cases there was
    nothing to ask. It now falls back to the least convincing transitions in the
    panel, flagged or not, plus a small random share.
    """
    import paneldx.cli as cli

    data = tmp_path / "panel.csv"
    ar1_panel(n=60, t=4).to_csv(data, index=False)
    monkeypatch.setattr(cli, "ask", lambda prompt: "")

    code = main(["review", str(data), "--key", "uid", "--time", "period", "--n", "5"])

    out = capsys.readouterr().out
    assert code == 0
    assert "nothing to review" not in out
    assert "entities to review" in out


def test_the_review_command_still_refuses_when_no_entity_has_two_periods(tmp_path, capsys):
    """The one case where there is genuinely nothing to ask about."""
    data = tmp_path / "panel.csv"
    frame = ar1_panel(n=60, t=4)
    # One row each, so no entity has an adjacent pair anywhere.
    frame.drop_duplicates(subset=["uid"]).to_csv(data, index=False)

    code = main(["review", str(data), "--key", "uid", "--time", "period"])

    assert code == 0
    assert "nothing to review" in capsys.readouterr().out


def test_a_review_that_answers_nothing_changes_nothing():
    df = plant(panel_with_invariant(), 0.10)
    before = validate_key(df, "uid", "period")
    skipped = review_saying(before, "skip")

    after = validate_key(df, "uid", "period", review=skipped)

    assert after.status == before.status
    assert after.reviewed is None


def test_a_review_file_round_trips(tmp_path):
    review = Review(data_sha256="a" * 64, key=("id",), time_col="t")
    review.labels.append(label(7, (2001, 2002), "same", scope="history"))
    review.labels.append(label("x|y", ("Q1", "Q2"), "different"))
    path = tmp_path / "r.json"
    save_review(review, path)

    loaded = load_review(path)

    assert loaded.key == ("id",)
    assert loaded.confirmed_real == ["7"]
    assert loaded.labels[0].scope == "history"
    # The `different` label was written at the default pair scope, so it round
    # trips as a mismatched pair rather than an externally established history.
    # The two are separate claims and the file has to keep them apart.
    assert loaded.confirmed_different == []
    assert loaded.mismatched_pairs == [("x|y", ("Q1", "Q2"))]
    assert loaded.labels[0].periods == ("2001", "2002")


def test_an_unknown_answer_is_rejected():
    with pytest.raises(ValueError, match="answer must be one of"):
        label(1, (0, 1), "maybe")


def test_numpy_entity_codes_are_stored_as_text():
    """Codes come back from numpy; the file must not depend on that."""
    made = label(np.int64(3), (np.int64(0), np.int64(1)), "same")

    assert made.entity == "3"
    assert made.periods == ("0", "1")


# A pair answer speaks for its pair. Protocol 3.24.0.


def test_a_confirmed_pair_does_not_clear_the_whole_entity():
    """The unsafe case, held shut.

    A reviewer shown two rows can say those two rows are one entity. Treating
    that as covering the whole sequence is how a key mislinked from period
    twenty gets cleared by a look at periods one and two.
    """
    frame = ar1_panel()
    planted = plant(frame, 0.2)
    report = validate_key(planted, "uid", "period")

    pairs = review_saying(report, "same", scope="pair")
    histories = review_saying(report, "same", scope="history")

    assert pairs.confirmed_real == [], "a pair must never enter the real component"
    assert len(pairs.confirmed_pairs) == len(report.contamination.entities)
    assert len(histories.confirmed_real) == len(report.contamination.entities)
    assert histories.confirmed_pairs == []


def test_a_pair_answer_leaves_the_estimate_alone():
    frame = ar1_panel()
    planted = plant(frame, 0.2)
    before = validate_key(planted, "uid", "period")

    after = validate_key(
        planted, "uid", "period", review=review_saying(before, "same", scope="pair")
    )

    assert after.reviewed is None, "no re-fit may follow from pair answers alone"
    assert after.contamination.fraction == pytest.approx(before.contamination.fraction)


def test_an_older_review_without_a_scope_is_read_as_the_weaker_claim(tmp_path):
    """A file written before the two were distinguished cannot be assumed to
    have meant the stronger one."""
    payload = {
        "data_sha256": "0" * 64,
        "key": ["uid"],
        "time_col": "period",
        "labels": [
            {"entity": "3", "periods": ["0", "1"], "answer": "same", "timestamp": "2026-01-01"}
        ],
    }
    path = tmp_path / "old.json"
    path.write_text(json.dumps(payload))

    loaded = load_review(path)

    assert loaded.labels[0].scope == "pair"
    assert loaded.confirmed_real == []
    assert loaded.confirmed_pairs == [("3", ("0", "1"))]


def test_the_reviewer_is_shown_the_least_convincing_transition():
    """Not the first two periods. An entity damaged from halfway looks perfect
    at its start, and asking about its start wastes the question."""
    frame = ar1_panel(n=60, t=20)
    late = frame.copy()
    rng = np.random.default_rng(3)
    chosen = rng.choice(60, 20, replace=False)
    touched = late["uid"].isin(chosen) & (late["period"] >= 10)
    for ordinal, (_, index) in enumerate(late[touched].groupby("period").groups.items()):
        block = late.loc[index, "uid"].to_numpy(copy=True)
        order = np.argsort(block)
        shift = 1 + ordinal % (len(block) - 1)
        late.loc[index[order], "uid"] = block[order][np.roll(np.arange(len(block)), shift)]

    shown = pairs_to_review(late, ("uid",), "period", list(chosen[:10]), n=10)

    assert shown, "some entity must be reviewable"
    late_pairs = sum(1 for _, rows in shown if rows["period"].min() >= 9)
    assert late_pairs > len(shown) // 2, (
        f"only {late_pairs} of {len(shown)} questions were about the damaged half"
    )


# A `different` answer, at both scopes. Protocol 3.24.1.


def review_of(report, answer, scope, n=None, key=("uid",), time="period"):
    entities = report.contamination.entities[:n] if n else report.contamination.entities
    review = Review(data_sha256="0" * 64, key=key, time_col=time)
    for entity in entities:
        review.labels.append(label(entity, (0, 1), answer, scope=scope))
    return review


def test_a_reviewed_pair_mismatch_warns_and_says_so():
    """The blocker this closes: `different` answers were recorded and dropped."""
    planted = plant(ar1_panel(), 0.3)
    before = validate_key(planted, "uid", "period")

    after = validate_key(planted, "uid", "period", review=review_of(before, "different", "pair"))

    assert after.status == "warn"
    assert after.reason == "reviewed_pair_mismatch"
    assert "describes different entities" in after.verdict or (
        "describe different entities" in after.verdict
    )
    assert after.review_counts["different_pairs"] > 0


def test_a_reviewed_pair_mismatch_never_becomes_a_rejection_on_its_own():
    """It is a customer's judgement, not a structural contradiction."""
    planted = plant(ar1_panel(), 0.3)
    before = validate_key(planted, "uid", "period")

    after = validate_key(planted, "uid", "period", review=review_of(before, "different", "pair"))

    assert after.status != "fail"
    assert "rather than a rejection" in after.verdict


def test_an_externally_established_history_mismatch_fails():
    planted = plant(ar1_panel(), 0.3)
    before = validate_key(planted, "uid", "period")

    after = validate_key(planted, "uid", "period", review=review_of(before, "different", "history"))

    assert after.status == "fail"
    assert after.reason == "reviewed_history_mismatch"
    assert "contradiction, not a suspicion" in after.verdict


def test_a_pair_mismatch_does_not_overwrite_a_measured_finding_of_damage():
    """`partial_discontinuity` names a rate, which says more than one pair."""
    planted = plant(ar1_panel(), 0.3)
    before = validate_key(planted, "uid", "period")
    if before.reason != "partial_discontinuity":
        pytest.skip("this panel did not reach partial_discontinuity")

    after = validate_key(planted, "uid", "period", review=review_of(before, "different", "pair"))

    assert after.reason == "partial_discontinuity"


def test_a_pair_mismatch_does_not_lift_an_existing_contradiction():
    frame = ar1_panel(n=40, t=8)
    doubled = pd.concat([frame, frame.head(40)], ignore_index=True)
    before = validate_key(doubled, "uid", "period")
    assert before.status == "fail"

    after = validate_key(doubled, "uid", "period", review=review_of(before, "different", "pair"))

    assert after.status == "fail"
    assert after.reason == before.reason


def test_answers_are_counted_by_scope_and_reported_separately():
    planted = plant(ar1_panel(), 0.3)
    before = validate_key(planted, "uid", "period")
    review = Review(data_sha256="0" * 64, key=("uid",), time_col="period")
    entities = before.contamination.entities
    for entity in entities[:4]:
        review.labels.append(label(entity, (0, 1), "same", scope="pair"))
    for entity in entities[4:7]:
        review.labels.append(label(entity, (0, 1), "different", scope="pair"))
    for entity in entities[7:9]:
        review.labels.append(label(entity, (0, 1), "skip", scope="pair"))

    after = validate_key(planted, "uid", "period", review=review)

    assert after.review_counts == {
        "same_pairs": 4,
        "different_pairs": 3,
        "same_histories": 0,
        "different_histories": 0,
        "skipped": 2,
    }


def test_flagged_entities_are_the_keys_the_caller_typed():
    """Review mode showed nothing, or the wrong rows, until this was fixed.

    The fit works in integer entity codes. Those were put on the report as the
    list of flagged entities, so `paneldx review` matched them against the key
    column: on a panel keyed by name it offered nothing to review, and on a
    panel keyed by integers it offered whichever entities happened to share a
    number with a code.
    """
    # Keys that are names, not numbers, so a code can never pass for a label.
    planted = plant(ar1_panel(), 0.3)
    planted["uid"] = "E" + planted["uid"].astype(str)
    report = validate_key(planted, "uid", "period")
    assert report.contamination.entities, "this panel must flag something to test the mapping"

    flagged = set(map(str, report.contamination.entities))

    assert flagged <= set(planted["uid"].astype(str)), flagged
    assert pairs_to_review(planted, ("uid",), "period", report.contamination.entities, n=5)


# Candidate selection no longer depends on the detector. Protocol 3.25.0.


def test_questions_exist_even_when_nothing_was_flagged():
    frame = ar1_panel(n=60, t=8)
    report = validate_key(frame, "uid", "period")
    assert not report.contamination.entities, "this panel is meant to flag nothing"

    candidates, _ = review_candidates(
        frame, ("uid",), "period", report.contamination.entities, n=20
    )

    assert len(candidates) == 20


def test_flagged_entities_are_asked_about_first():
    planted = plant(ar1_panel(), 0.3)
    report = validate_key(planted, "uid", "period")
    flagged = {str(e) for e in report.contamination.entities}
    assert flagged, "this panel is meant to flag something"

    candidates, _ = review_candidates(
        planted, ("uid",), "period", report.contamination.entities, n=20
    )

    # Random picks are spread through the order deliberately, so the flagged
    # ones are not a contiguous block. The property is that among the questions
    # the model chose, its own suspicions come before the merely low-scoring.
    model_chosen = [source for _, source in candidates if source != "random"]
    assert "flagged" in model_chosen
    assert model_chosen == sorted(model_chosen, key=lambda s: s != "flagged")


def test_every_budget_carries_a_share_of_random_questions():
    """Budgets are prefixes of one list, so appended randoms are never reached.

    The share was in the code and absent from every run until the picks were
    spread through the order instead of added at the end.
    """
    frame = ar1_panel(n=120, t=8)
    report = validate_key(frame, "uid", "period")

    candidates, _ = review_candidates(
        frame, ("uid",), "period", report.contamination.entities, n=50
    )

    for budget in (10, 20, 50):
        sources = [s for _, s in candidates[:budget]]
        assert "random" in sources, f"no random question within the first {budget}"


def test_entities_with_no_transition_are_named_not_dropped():
    frame = ar1_panel(n=40, t=6)
    lonely = frame[frame["uid"] == 0].head(1)
    frame = pd.concat([frame[frame["uid"] != 0], lonely], ignore_index=True)

    _, unreviewable = review_candidates(frame, ("uid",), "period", [], n=20)

    assert "0" in {str(e) for e in unreviewable}
