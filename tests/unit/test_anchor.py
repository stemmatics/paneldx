"""The Stage 2 anchor as a workflow: design file, lookup sheet, verdict."""

import csv
import json

import numpy as np
import pandas as pd
import pytest

from paneldx import (
    AnchorMismatch,
    KeyValidationPolicy,
    audit,
    draw_anchor,
    load_anchor,
    read_answers,
    to_html,
    to_json,
    validate_key,
)
from paneldx.active_anchor import AnchorResult
from paneldx.anchor import (
    CONTAMINATION_FIT,
    NO_SCORES,
    anchor_path_for,
    population,
    save_anchor,
    sheet_path_for,
    suspicion_from,
    write_sheet,
)
from paneldx.cli import main
from paneldx.keys import KeyReport, _anchor_verdict
from paneldx.policy import DEFAULT_KEY_POLICY
from paneldx.review import sha256_of
from tests.unit.test_contamination import ar1_panel, plant


def panel(n=60, t=4, seed=0):
    df = ar1_panel(n=n, t=t, seed=seed)
    df["region"] = (df["uid"] % 5).astype(str)
    return df


def planted_ids(n, fraction, seed=0):
    """The entities `plant` scrambles, drawn the same way it draws them."""
    rng = np.random.default_rng(seed)
    return {str(i) for i in rng.choice(np.arange(n), size=int(round(n * fraction)), replace=False)}


def every_id(df, **kwargs):
    """A design that asks about every ID, uniformly: the simplest exact case."""
    n = len(population(df, ("uid",), "period"))
    return draw_anchor(df, "uid", "period", budget=n, uniform_share=1.0, **kwargs)


def answered(anchor, different=()):
    """Every drawn ID answered: `different` for those named, `same` for the rest."""
    return anchor.with_answers({i: i in different for i in anchor.to_ask})


def fill_sheet(path, different=(), blank=()):
    rows = list(csv.DictReader(path.open()))
    with path.open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["id", "answer"])
        for row in rows:
            name = row["id"]
            answer = "" if name in blank else ("different" if name in different else "same")
            writer.writerow([name, answer])


# --- the files --------------------------------------------------------------


def test_the_design_file_round_trips(tmp_path):
    df = panel()
    data = tmp_path / "panel.csv"
    df.to_csv(data, index=False)
    scores = np.linspace(0, 1, 60)
    anchor = draw_anchor(
        df, "uid", "period", scores=scores, budget=20, seed=3, data_sha256=sha256_of(data)
    )
    path = anchor_path_for(data)
    sheet = sheet_path_for(path)
    save_anchor(anchor, path, sheet=sheet)
    write_sheet(anchor, sheet)

    loaded = load_anchor(path, data_path=data)

    d, e = anchor.design, loaded.design
    assert e.ids == d.ids
    np.testing.assert_array_equal(e.scores, d.scores)
    np.testing.assert_array_equal(e.pi, d.pi)
    np.testing.assert_array_equal(e.uniform, d.uniform)
    np.testing.assert_array_equal(e.targeted, d.targeted)
    assert (e.seed, e.uniform_share) == (3, d.uniform_share)
    assert (loaded.key, loaded.time_col, loaded.score_source) == (("uid",), "period", "scores_file")
    assert loaded.answers == {}  # the sheet is there, still blank
    assert loaded.score() == anchor.score()


def test_the_sheet_lists_the_drawn_ids_most_suspicious_first(tmp_path):
    df = panel()
    anchor = draw_anchor(df, "uid", "period", scores=np.linspace(0, 1, 60), budget=20)
    sheet = tmp_path / "sheet.csv"
    write_sheet(anchor, sheet)

    rows = list(csv.DictReader(sheet.open()))

    assert [r["id"] for r in rows] == anchor.to_ask
    assert all(r["answer"] == "" for r in rows)
    by_id = dict(zip(anchor.design.ids, anchor.design.scores, strict=True))
    listed = [by_id[r["id"]] for r in rows]
    assert listed == sorted(listed, reverse=True)


def test_answers_are_read_however_they_were_written(tmp_path):
    sheet = tmp_path / "answers.csv"
    sheet.write_text("id,answer\n1,same\n2,Yes\n3,y\n4,different\n5,NO\n6,n\n7,\n8,skip\n")

    assert read_answers(sheet) == {
        "1": False,
        "2": False,
        "3": False,
        "4": True,
        "5": True,
        "6": True,
    }


def test_an_unknown_answer_is_refused(tmp_path):
    sheet = tmp_path / "answers.csv"
    sheet.write_text("id,answer\n1,maybe\n")
    with pytest.raises(ValueError, match="not one of"):
        read_answers(sheet)


def test_an_answer_for_an_id_that_was_not_drawn_is_refused():
    anchor = draw_anchor(panel(), "uid", "period", budget=10)
    undrawn = next(i for i in anchor.design.ids if i not in set(anchor.to_ask))
    with pytest.raises(ValueError, match="not drawn"):
        anchor.with_answers({undrawn: False})


def test_an_anchor_from_a_different_file_is_refused(tmp_path):
    data, other = tmp_path / "panel.csv", tmp_path / "other.csv"
    panel().to_csv(data, index=False)
    panel(seed=9).to_csv(other, index=False)
    anchor = draw_anchor(panel(seed=9), "uid", "period", data_sha256=sha256_of(other))
    path = anchor_path_for(data)
    save_anchor(anchor, path)

    with pytest.raises(AnchorMismatch):
        load_anchor(path, data_path=data)


def test_an_anchor_for_another_key_or_population_is_refused():
    df = panel()
    anchor = draw_anchor(df, "uid", "period")
    renamed = df.rename(columns={"period": "quarter"})
    with pytest.raises(AnchorMismatch):
        validate_key(renamed, "uid", "quarter", anchor=anchor)
    with pytest.raises(AnchorMismatch):
        validate_key(df[df["uid"] < 50], "uid", "period", anchor=anchor)


def test_settings_can_be_made_stricter_after_the_draw_but_not_looser(tmp_path):
    df = panel()
    path = tmp_path / "design.json"
    save_anchor(draw_anchor(df, "uid", "period", source_error=0.05), path)

    assert load_anchor(path, source_error=0.10).source_error == 0.10
    with pytest.raises(ValueError, match="stricter"):
        load_anchor(path, source_error=0.01)


# --- where the suspicion comes from ----------------------------------------


def test_suspicion_comes_from_the_complete_contamination_fit_not_the_display_list():
    df = plant(ar1_panel(n=400, t=6), 0.20)
    report = validate_key(df, "uid", "period")
    estimate = report.contamination
    assert estimate.flagged_count > len(estimate.entities) == 50  # the display list is capped
    assert len(estimate.stranger_probability) == estimate.scored_count

    ids = population(df, ("uid",), "period")
    scores, note = suspicion_from(report, ids)

    planted = planted_ids(400, 0.20)
    by_id = dict(zip(ids, scores, strict=True))
    assert (
        np.mean([by_id[i] for i in planted])
        > 0.5
        > np.mean([v for i, v in by_id.items() if i not in planted])
    )
    assert "contamination fit" in note


def test_no_suspicion_is_invented_when_the_fit_did_not_measure():
    report = KeyReport(key=("uid",), n_entities=0, n_rows_covered=0, coverage=0, duplicate_rate=0)
    scores, note = suspicion_from(report, ["1", "2"])
    assert scores is None
    assert note.startswith("uniform")


# --- verdict rules ----------------------------------------------------------


def test_lookups_that_contradict_the_key_fail_it():
    df = plant(panel(n=200, t=6), 0.20)
    before = validate_key(df, "uid", "period")
    assert before.status != "fail"
    anchor = answered(every_id(df), different=planted_ids(200, 0.20))

    report = validate_key(df, "uid", "period", anchor=anchor)

    assert report.anchor.verdict == "fail"
    assert (report.status, report.reason) == ("fail", "anchor_mislinked")
    assert report.verification.outcome == "contradicted"
    assert "anchor_lookups" in report.verification.checked_against
    assert f"read {before.status} ({before.reason})" in report.verdict


def test_an_anchor_fail_does_not_replace_a_structural_contradiction():
    df = panel(n=60)
    df = pd.concat([df, df[df["uid"] < 10]], ignore_index=True)
    df.loc[df.index[-10:], "x0"] += 5.0  # conflicting rows, not copies
    anchor = answered(every_id(df), different={str(i) for i in range(20)})

    report = validate_key(df, "uid", "period", anchor=anchor)

    assert report.anchor.verdict == "fail"
    assert (report.status, report.reason) == ("fail", "duplicate_entity_period")


def test_verified_lookups_are_what_a_pass_was_checked_against():
    df = panel(n=60)
    before = validate_key(df, "uid", "period")
    assert before.status == "pass"
    assert before.verification.outcome == "not_verified"

    report = validate_key(df, "uid", "period", anchor=answered(every_id(df)))

    assert report.anchor.verdict == "verified"
    assert (report.status, report.reason) == (before.status, before.reason)
    assert report.verification.outcome == "checked_against"
    assert report.verification.checked_against == "anchor_lookups"
    assert "anchor lookups in the issuing system" in report.verdict


def _result(verdict):
    return AnchorResult(
        verdict=verdict,
        theta_hat=0.0,
        approx_interval=(0.0, 0.05),
        fail_p_value=1.0,
        verified_upper=0.05,
        asked=60,
        answered=60,
        no_answers=0,
        uniform_asked=60,
        uniform_no=0,
        alpha=0.05,
        source_error=0.05,
        verify_share=0.10,
        reason="0 of 60 uniformly drawn lookups said no",
    )


@pytest.mark.parametrize(
    ("status", "reason", "outcome"),
    [
        ("warn", "partial_discontinuity", "damage_suspected"),
        ("fail", "declared_invariant_broken", "contradicted"),
    ],
)
def test_verified_lookups_never_cancel_a_finding_against_the_key(status, reason, outcome):
    report = KeyReport(
        key=("uid",), n_entities=60, n_rows_covered=240, coverage=1, duplicate_rate=0
    )
    report.status, report.reason, report.verdict = status, reason, "as measured"

    _anchor_verdict(report, _result("verified"), DEFAULT_KEY_POLICY)

    assert (report.status, report.reason) == (status, reason)
    assert report.verification.outcome == outcome
    assert report.verification.checked_against == "anchor_lookups"
    assert report.anchor.verdict == "verified"


def test_inconclusive_lookups_change_nothing_but_are_reported():
    df = plant(panel(n=200, t=6), 0.20)
    before = validate_key(df, "uid", "period")
    anchor = draw_anchor(df, "uid", "period", budget=30)  # nobody answered

    report = validate_key(df, "uid", "period", anchor=anchor)

    assert report.anchor.verdict == "inconclusive"
    assert report.anchor.answered == 0
    assert (report.status, report.reason) == (before.status, before.reason)
    assert report.verification == before.verification
    assert report.verdict == before.verdict


def test_lookups_are_applied_when_the_measurement_abstained():
    df = panel(n=60)
    strict = KeyValidationPolicy(minimum_entities=100)  # too few entities to measure
    before = validate_key(df, "uid", "period", policy=strict)
    assert (before.status, before.blocked_by) == ("inconclusive", "too_few_entities")

    failed = validate_key(
        df,
        "uid",
        "period",
        policy=strict,
        anchor=answered(every_id(df), different={str(i) for i in range(10)}),
    )
    verified = validate_key(df, "uid", "period", policy=strict, anchor=answered(every_id(df)))

    assert (failed.status, failed.reason) == ("fail", "anchor_mislinked")
    assert (verified.status, verified.reason) == ("pass", "anchor_verified")
    assert verified.verification.outcome == "checked_against"
    assert "could not decide" in verified.verdict
    assert "too few entities" in verified.verdict


def test_the_reports_carry_the_anchor():
    df = panel(n=60)
    result = audit(df, "period", key="uid", anchor=answered(every_id(df)))

    html = to_html(result)
    data = json.loads(to_json(result))["keys"][0]["anchor"]

    assert "anchor upper bound (exact)" in html
    assert "anchor estimate (approximate)" in html
    assert data["verdict"] == "verified"
    assert data["asked"] == data["answered"] == 60
    assert len(data["approximate_interval_95"]) == 2
    assert json.loads(to_json(audit(df, "period", key="uid")))["keys"][0]["anchor"] is None


def test_an_anchor_needs_the_key_it_was_drawn_for():
    df = panel(n=60)
    with pytest.raises(ValueError, match="key"):
        audit(df, "period", anchor=every_id(df))


# --- the command line -------------------------------------------------------


def test_anchor_then_audit_from_the_command_line(tmp_path, capsys):
    df = plant(panel(n=200, t=6), 0.20)
    data = tmp_path / "panel.csv"
    df.to_csv(data, index=False)

    args = ["anchor", str(data), "--key", "uid", "--time", "period", "--budget", "30"]
    # A tightly bounded source: with a 5% bound a register may dispute 10 of 200
    # IDs, so the robust test needs far more "no" answers than 30 lookups give.
    assert main([*args, "--source-error", "0.01"]) == 0
    out = capsys.readouterr().out
    design = anchor_path_for(data)
    sheet = sheet_path_for(design)
    assert design.exists() and sheet.exists()
    assert "Look each ID up in the system that issued it" in out
    payload = json.loads(design.read_text())
    assert payload["data_sha256"] == sha256_of(data)
    assert payload["score_source"] == CONTAMINATION_FIT
    assert len(payload["ids"]) == len(payload["pi"]) == 200

    fill_sheet(sheet, different=planted_ids(200, 0.20))
    code = main(["audit", str(data), "--time", "period", "--key", "uid", "--anchor", str(design)])

    assert code == 1
    assert "contradicted by anchor lookups" in capsys.readouterr().out


def test_a_uniform_anchor_from_the_command_line_can_verify(tmp_path, capsys):
    df = panel(n=60)
    data = tmp_path / "panel.csv"
    df.to_csv(data, index=False)
    answers = tmp_path / "answers.csv"
    args = ["anchor", str(data), "--key", "uid", "--time", "period", "--budget", "60"]
    assert main([*args, "--uniform-share", "1", "--scores", str(_zeros(tmp_path))]) == 0
    design = anchor_path_for(data)
    assert json.loads(design.read_text())["uniform_share"] == 1.0
    sheet = sheet_path_for(design)
    fill_sheet(sheet)
    sheet.rename(answers)
    capsys.readouterr()

    code = main(
        [
            "audit",
            str(data),
            "--time",
            "period",
            "--key",
            "uid",
            "--anchor",
            str(design),
            "--anchor-answers",
            str(answers),
            "--source-error",
            "0.10",
        ]
    )

    out = capsys.readouterr().out
    assert code == 0
    assert "checked against anchor lookups" in out
    assert "source error 10%" in out


def _zeros(tmp_path):
    path = tmp_path / "scores.csv"
    path.write_text("id,score\n" + "".join(f"{i},0\n" for i in range(60)))
    return path


def test_the_audit_command_refuses_a_mismatched_anchor(tmp_path):
    data = tmp_path / "panel.csv"
    panel().to_csv(data, index=False)
    design = anchor_path_for(data)
    save_anchor(draw_anchor(panel(), "uid", "period", data_sha256="f" * 64), design)

    with pytest.raises(SystemExit) as stop:
        main(["audit", str(data), "--time", "period", "--key", "uid", "--anchor", str(design)])

    assert "refusing the anchor" in str(stop.value)


def test_a_uniform_design_says_so():
    anchor = draw_anchor(panel(), "uid", "period")
    assert anchor.score_source == NO_SCORES
    assert anchor.design.uniform_share == 1.0


def test_targeted_lookups_are_dropped_when_the_budget_cannot_reach_a_robust_fail():
    # 400 IDs and a 5% source: a correct key's source may dispute about 20 of them,
    # so 30 lookups cannot fail a key on targeted answers alone.
    df = panel(n=400)
    scores = np.linspace(0, 1, 400)
    loose = draw_anchor(df, "uid", "period", scores=scores, budget=30, source_error=0.05)
    assert loose.design.uniform_share == 1.0
    assert "every lookup is drawn uniformly" in loose.score_note
    tight = draw_anchor(df, "uid", "period", scores=scores, budget=30, source_error=0.005)
    assert tight.design.uniform_share < 1.0
    declared = draw_anchor(df, "uid", "period", scores=scores, budget=30, independent_errors=True)
    assert declared.design.uniform_share < 1.0
