"""The benchmark runner: provenance, determinism and what it refuses to run.

The properties tested here are the ones a recorded result depends on: the same
inputs give the same digests, every case carries its provenance, and the
held-out split cannot be selected.
"""

from __future__ import annotations

import csv
import io
import json

import pandas as pd
import pytest

from validation.harness import cases as runner
from validation.harness.cases import (
    BROKEN_KEY,
    KEY_CORRECT,
    NO_EFFECT,
    PROFILES,
    STRUCTURAL,
    expectation_for,
    frame_sha256,
    outcome_of,
)
from validation.manifest import load_manifest

MANIFEST = load_manifest()
DATA = runner.ROOT / MANIFEST["download_directory"]
PROTOCOL = json.loads(runner.PROTOCOL.read_text())


def dataset(dataset_id: str) -> dict:
    return next(d for d in MANIFEST["datasets"] if d["id"] == dataset_id)


def smoke_profile() -> dict:
    return {**PROFILES["smoke"], "seeds": [0]}


needs_data = pytest.mark.skipif(
    not (DATA / "Grunfeld.csv").exists(), reason="run python -m scripts.fetch_validation_data first"
)


# --------------------------------------------------------------------------
# determinism and provenance
# --------------------------------------------------------------------------


@needs_data
def test_the_same_seed_rebuilds_the_same_cases():
    """The completion gate for the benchmark: identical inputs, identical
    output, down to the digest of every generated panel."""
    args = ([dataset("grunfeld")], PROTOCOL, smoke_profile(), runner.KeyValidationPolicy(), DATA)

    first = runner.build_cases(*args, progress=False)
    second = runner.build_cases(*args, progress=False)

    assert [c.generated_sha256 for c in first] == [c.generated_sha256 for c in second]
    assert [c.status for c in first] == [c.status for c in second]


@needs_data
def test_every_case_records_where_it_came_from():
    cases = runner.build_cases(
        [dataset("grunfeld")],
        PROTOCOL,
        smoke_profile(),
        runner.KeyValidationPolicy(),
        DATA,
        progress=False,
    )

    assert cases, "the smoke profile produced no cases"
    for case in cases:
        assert case.dataset_id == "grunfeld"
        assert case.family_id and case.role
        assert case.correct_key == "firm"
        assert len(case.source_sha256) == 64
        assert len(case.generated_sha256) == 64
        assert case.expectation in (BROKEN_KEY, STRUCTURAL, KEY_CORRECT, NO_EFFECT)


@needs_data
def test_the_uncorrupted_case_is_the_file_itself():
    cases = runner.build_cases(
        [dataset("grunfeld")],
        PROTOCOL,
        smoke_profile(),
        runner.KeyValidationPolicy(),
        DATA,
        progress=False,
    )
    baseline = next(c for c in cases if c.corruption == "none")

    assert baseline.generated_sha256 == baseline.source_sha256
    assert baseline.entities_affected == 0
    assert baseline.rows_affected == 0


@needs_data
def test_a_level_the_panel_cannot_express_is_recorded_as_no_effect():
    """Grunfeld has no invariant column, so removing one returns the panel
    unchanged. Counting that as a case would weight the panel twice."""
    cases = runner.build_cases(
        [dataset("grunfeld")],
        PROTOCOL,
        smoke_profile(),
        runner.KeyValidationPolicy(),
        DATA,
        progress=False,
    )
    removals = [c for c in cases if c.corruption == "invariant_column_removal"]

    assert removals
    assert all(c.expectation == NO_EFFECT for c in removals)
    assert all(c.columns_changed == 0 for c in removals)


@needs_data
def test_column_corruptions_that_repeat_a_lower_level_are_dropped():
    """Two levels that produce the same frame are one case, not two."""
    cases = runner.build_cases(
        [dataset("produc")],
        PROTOCOL,
        {**PROFILES["development"], "seeds": [0]},
        runner.KeyValidationPolicy(),
        DATA,
        progress=False,
    )
    for corruption in ("invariant_column_removal", "feature_poor_panel"):
        counted = [c for c in cases if c.corruption == corruption and c.expectation != NO_EFFECT]
        digests = [c.generated_sha256 for c in counted]
        assert len(digests) == len(set(digests)), corruption


def test_the_frame_digest_is_stable_and_content_dependent():
    df = pd.DataFrame({"a": [1, 2], "b": ["x", "y"]})

    assert frame_sha256(df) == frame_sha256(df.copy())
    assert frame_sha256(df) != frame_sha256(df.assign(a=[1, 3]))


# --------------------------------------------------------------------------
# what each case is allowed to report
# --------------------------------------------------------------------------


def test_duplicates_below_the_tolerance_leave_the_key_correct():
    """Duplicating half a percent of rows does not contradict anything, so a
    `fail` there would be a false rejection rather than a catch."""
    assert expectation_for("duplicate_entity_periods", 0.004, 0.01) == KEY_CORRECT


def test_duplicates_above_the_tolerance_are_a_contradiction():
    assert expectation_for("duplicate_entity_periods", 0.05, 0.01) == STRUCTURAL


def test_other_corruptions_keep_their_recorded_category():
    assert expectation_for("positional_rekey", 0.0, 0.01) == BROKEN_KEY
    assert expectation_for("feature_poor_panel", 0.0, 0.01) == KEY_CORRECT


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        ("pass", "unsafe_acceptance"),
        ("warn", "unsafe_acceptance"),
        ("inconclusive", "safe_stop"),
        ("fail", "safe_stop"),
    ],
)
def test_a_broken_key_is_judged_on_safety_not_on_which_status(status, expected):
    assert outcome_of(BROKEN_KEY, status) == expected


@pytest.mark.parametrize(
    ("status", "expected"),
    [("fail", "false_rejection"), ("pass", "no_false_rejection")],
)
def test_a_correct_key_may_be_anything_but_failed(status, expected):
    assert outcome_of(KEY_CORRECT, status) == expected


def test_a_contradiction_must_actually_be_detected():
    assert outcome_of(STRUCTURAL, "fail") == "detected"
    assert outcome_of(STRUCTURAL, "inconclusive") == "missed_contradiction"


# --------------------------------------------------------------------------
# the held-out split is unreachable
# --------------------------------------------------------------------------


@pytest.mark.xfail(
    strict=True, reason="premise changed: 3.28.0 (7ef1d9e) added the guarded held_out profile"
)
def test_no_profile_selects_the_held_out_split():
    for name, profile in PROFILES.items():
        assert "held_out" not in profile["roles"], name


def test_the_runner_names_held_out_as_forbidden():
    assert "held_out" in runner.FORBIDDEN_ROLES


def test_the_recorded_run_shows_the_held_out_split_was_excluded():
    """The claim is only worth anything if the run itself records it."""
    path = runner.RESULTS / "run.json"
    if not path.exists():
        pytest.skip("no benchmark run recorded yet")

    excluded = json.loads(path.read_text())["held_out_excluded"]

    assert set(excluded) == {d["id"] for d in MANIFEST["datasets"] if d["role"] == "held_out"}


# --------------------------------------------------------------------------
# what the saved files actually contain
# --------------------------------------------------------------------------


def summary_fixture() -> list[dict]:
    """One dataset whose procedure-weighted rate differs from its case mix.

    Two procedures: one accepted 3 of 4, the other 0 of 4. Weighting the
    procedures equally gives 0.375; weighting the eight cases equally gives the
    same here, so a third procedure with a single accepted case pulls them
    apart: procedures 0.583, cases 0.444.
    """
    return [
        {
            "dataset_id": "example",
            "family_id": "example_family",
            "role": "development",
            "documented_key_status": "pass",
            "documented_key_reason": "supported",
            "false_rejection_on_documented_key": False,
            "broken_key_unsafe_acceptance": 0.5833333333333334,
            "inconclusive_rate": 0.25,
            "broken_key": {
                "pass": 2,
                "warn": 2,
                "inconclusive": 4,
                "fail": 1,
                "runs": 9,
                "unsafe_acceptance_rate": 0.4444444444444444,
                "safe_stop_rate": 0.5555555555555556,
            },
            "broken_key_by_corruption": {"entity_merge": {"runs": 4}},
            "broken_key_by_level": {"entity_merge": {"0.1": {"runs": 4}}},
            "correct_key_degraded": {},
            "structural": {},
            "false_rejections_when_key_correct": 0,
            "unsafe_acceptances_when_key_broken": 4,
            "missed_contradictions": 0,
            "partial_corruption_sensitivity": {"ok": True},
            "median_runtime_seconds": 0.01,
            "cases": 10,
        }
    ]


def test_the_csv_publishes_the_procedure_weighted_rates():
    """The CSV used to carry the case-weighted rate, so it disagreed with
    overall_summary.json for every dataset where the two differ."""
    rows = list(csv.DictReader(io.StringIO(runner._summary_csv(summary_fixture()))))

    assert len(rows) == 1
    assert float(rows[0]["broken_key_unsafe_acceptance_rate"]) == pytest.approx(0.5833333)
    assert float(rows[0]["inconclusive_rate"]) == pytest.approx(0.25)
    # The case-weighted figure the counts imply is a different number, and is
    # not what this column reports.
    assert float(rows[0]["broken_key_unsafe_acceptance_rate"]) != pytest.approx(0.4444444)


def test_the_csv_keeps_the_counts_beside_the_rates():
    rows = list(csv.DictReader(io.StringIO(runner._summary_csv(summary_fixture()))))

    assert [int(rows[0][f]) for f in ("broken_key_pass", "broken_key_warn")] == [2, 2]
    assert int(rows[0]["broken_key_inconclusive"]) == 4
    assert int(rows[0]["broken_key_fail"]) == 1


def test_the_saved_json_keeps_the_nested_breakdowns(tmp_path):
    """The CSV is flat; the per-procedure and per-level detail the protocol
    publishes only survives in the JSON."""
    summaries = summary_fixture()
    runner.write_results(
        tmp_path,
        run={"profile": "smoke"},
        cases=[],
        summaries=summaries,
        summary={},
        env={},
        failures={},
    )
    saved = json.loads((tmp_path / "dataset_summary.json").read_text())

    assert saved == summaries
    assert saved[0]["broken_key_by_corruption"]
    assert saved[0]["broken_key_by_level"]
    assert "inconclusive_rate" in saved[0]
    assert "broken_key_unsafe_acceptance" in saved[0]


def test_the_committed_summary_csv_matches_the_committed_json():
    """A drift between the two is how the wrong rate went unnoticed."""
    directory = runner.RESULTS.parent / "v0.5.0"
    if not (directory / "dataset_summary.json").exists():
        pytest.skip("no benchmark run recorded yet")

    saved = json.loads((directory / "dataset_summary.json").read_text())
    rows = list(csv.DictReader((directory / "dataset_summary.csv").open()))
    by_id = {s["dataset_id"]: s for s in saved}

    assert len(rows) == len(saved)
    for row in rows:
        expected = by_id[row["dataset_id"]]
        assert float(row["broken_key_unsafe_acceptance_rate"]) == pytest.approx(
            expected["broken_key_unsafe_acceptance"]
        )
        assert float(row["inconclusive_rate"]) == pytest.approx(expected["inconclusive_rate"])


# comparing two runs whose panels differ


def test_a_comparison_refuses_two_different_case_sets():
    """Averaging over different panels would read as a change in behaviour
    when it is a change in the data."""
    from validation.harness import comparison

    before = {("a", "none", "", "0"): {"status": "pass"}}
    after = {("b", "none", "", "0"): {"status": "pass"}}

    with pytest.raises(SystemExit, match="do not cover the same cases"):
        comparison._aligned(before, after, on_shared=False)


def test_a_comparison_on_shared_cases_names_what_it_set_aside():
    from validation.harness import comparison

    shared = ("a", "none", "", "0")
    before = {shared: {"status": "pass"}, ("gone", "none", "", "0"): {"status": "pass"}}
    after = {shared: {"status": "warn"}, ("new_panel", "none", "", "0"): {"status": "pass"}}

    kept_before, kept_after, set_aside = comparison._aligned(before, after, on_shared=True)

    assert set(kept_before) == set(kept_after) == {shared}
    assert set_aside == {
        "baseline_only": 1,
        "current_only": 1,
        "panels_only_in_current": ["new_panel"],
    }


def test_the_comparison_document_says_which_panels_are_new():
    from validation.harness import comparison

    scope = comparison._scope(
        {("a", "none", "", "0"): {}},
        {"baseline_only": 0, "current_only": 260, "panels_only_in_current": ["retail", "sensor"]},
        ("v0.5.0", "v0.6.0-gateA2"),
    )

    assert "Compared on the 1 cases the two runs share" in scope
    assert "`retail`, `sensor`" in scope
    assert "set aside rather than averaged" in scope


def test_the_comparison_document_says_so_when_nothing_was_set_aside():
    from validation.harness import comparison

    scope = comparison._scope(
        {("a", "none", "", "0"): {}},
        {"baseline_only": 0, "current_only": 0, "panels_only_in_current": []},
        ("v0.5.0", "v0.6.0-gateA"),
    )

    assert "the same 1 cases on the same panels" in scope


# running the cases in parallel


def test_the_work_plan_is_in_the_order_the_results_are_written():
    """Positions are what the results are sorted back into, so they must be the
    serial order: each dataset's baseline first, then its corruptions."""
    from validation.harness.cases import work_plan

    datasets = [
        {"id": "a", "entity_key": ["k"], "time_column": "t"},
        {"id": "b", "entity_key": ["k"], "time_column": "t"},
    ]
    specs = {"entity_merge": {"levels": [0.05, 0.1]}}
    profile = {"seeds": [0, 1], "ends_only": False}

    plan = work_plan(datasets, specs, profile)
    positions = [item[0] for item in plan]

    assert positions == sorted(positions)
    assert positions[0] == (0, 0) and plan[0][2] is None, "each dataset starts with its baseline"
    assert [item[2] for item in plan[1:5]] == ["entity_merge"] * 4
    assert next(item[0] for item in plan if item[0][0] == 1) == (1, 0)


def test_a_case_gives_the_same_answer_wherever_it_runs():
    """The seed comes from the case's own identity, not from a stream shared
    with its neighbours, so order cannot change an answer."""
    from validation.harness.corruptions import rng_for

    first = rng_for("cigar", "partial_corruption", 0.1, 3).random(5).tolist()
    _ = rng_for("crime", "entity_merge", 0.05, 0).random(100)
    again = rng_for("cigar", "partial_corruption", 0.1, 3).random(5).tolist()

    assert first == again


def test_parallel_and_serial_runs_produce_the_same_cases():
    """The acceptance test, on the two smallest panels: what a run finds must
    not depend on how many processes found it. Only `runtime_seconds` may
    differ, and that measures the run rather than the panel. Kept to two panels
    so it costs seconds; the whole-benchmark version of this check is the
    serial-against-parallel diff recorded with each Gate A run."""
    import json
    from dataclasses import asdict

    from paneldx import KeyValidationPolicy
    from validation.harness.cases import PROFILES, PROTOCOL, build_cases
    from validation.manifest import ROOT, load_manifest

    manifest = load_manifest()
    data_dir = ROOT / manifest["download_directory"]
    datasets = [d for d in manifest["datasets"] if d["id"] in ("grunfeld", "gasoline")]
    if not all((data_dir / d["file"]).exists() for d in datasets):
        pytest.skip("validation panels not fetched")

    protocol = json.loads(PROTOCOL.read_text())
    profile, policy = PROFILES["smoke"], KeyValidationPolicy()

    serial = build_cases(datasets, protocol, profile, policy, data_dir, False, 1)
    parallel = build_cases(datasets, protocol, profile, policy, data_dir, False, 4)

    def as_written(cases):
        """The rows as the CSV writer would emit them, minus the one field that
        measures the run. Comparing the written form rather than the objects
        also settles NaN, which never equals itself but serialises the same."""
        return [{k: str(v) for k, v in asdict(c).items() if k != "runtime_seconds"} for c in cases]

    assert len(serial) == len(parallel) > 0
    assert as_written(serial) == as_written(parallel)


def test_anchored_benchmark_uses_whole_histories_and_builds_reference(monkeypatch):
    from tests.unit.test_contamination import ar1_panel

    frame = ar1_panel()
    observed = []
    validate = runner.validate_key

    def capture(*args, **kwargs):
        report = validate(*args, **kwargs)
        observed.append(report)
        return report

    monkeypatch.setattr(runner, "validate_key", capture)
    result = runner.anchored_run(
        frame, ("uid",), "period", frame.uid.unique(), runner.KeyValidationPolicy(), 3
    )
    assert result["confirmed_entities"] == runner.CONFIRMED_FOR_ANCHOR
    assert observed[0].reference.usable
    assert observed[0].reference.source == "confirmed_entities"
    assert result["anchor_reference_source"] == "confirmed_entities"
    assert result["anchor_refusal"] == ""


def test_an_anchor_evaluation_error_is_recorded(monkeypatch):
    import numpy as np

    def broken(*args, **kwargs):
        raise ValueError("diagnostic failure")

    monkeypatch.setattr(runner, "validate_key", broken)
    result = runner.anchored_run(
        pd.DataFrame(), ("uid",), "period", np.arange(20), runner.KeyValidationPolicy(), 3
    )
    assert result["anchored_status"] == ""
    assert result["anchor_reference_source"] == ""
    assert "ValueError: diagnostic failure" in result["anchor_refusal"]


def test_historical_cases_do_not_gain_invented_anchor_provenance(tmp_path):
    import dataclasses
    import gzip

    from validation.harness import rescore

    values = {}
    for field in dataclasses.fields(runner.Case):
        if field.default is not dataclasses.MISSING:
            continue
        kind = str(field.type)
        values[field.name] = "1" if kind.startswith(("int", "float")) else "test"
    with gzip.open(tmp_path / runner.CASES_FILE, "wt", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(values))
        writer.writeheader()
        writer.writerow(values)
    result = rescore.read_cases(tmp_path)[0]
    assert result.anchor_reference_source == ""
    assert result.anchor_refusal == ""
    assert result.linkage_effect == ""


# --------------------------------------------------------------------------
# one reason-aware calculation, one population (pre-release review of 0.7.0)
# --------------------------------------------------------------------------


def _case(corruption: str, expectation: str, status: str, reason: str) -> runner.Case:
    nan = float("nan")
    return runner.Case(
        dataset_id="example", family_id="example_family", role="development",
        corruption=corruption, level=None, seed=0, expectation=expectation,
        correct_key="id", time_column="t", source_sha256="", generated_sha256="",
        duplicate_rate=0.0, columns_changed=0, achieved_level=None, entities_affected=0,
        rows_affected=0, rows=10, status=status, reason=reason, n_entities=10,
        evidence_frac=nan, contaminated_fraction=nan, contaminated_low=nan,
        contaminated_high=nan, persistence_margin=nan, anchored_status="",
        anchored_reason="", anchored_outcome="", anchored_rise=nan, anchored_fraction=nan,
        anchored_low=nan, anchored_high=nan, confirmed_entities=0, runtime_seconds=0.0,
        outcome=runner.outcome_of(expectation, status, reason),
    )  # fmt: skip


def mixed_cases() -> list[runner.Case]:
    """A warn naming damage among broken keys, and an abstaining uncorrupted file."""
    broken = runner.BROKEN_KEY
    return [
        _case("none", runner.KEY_CORRECT, "inconclusive", "insufficient_evidence"),
        _case("shuffle", broken, "pass", "supported"),
        _case("shuffle", broken, "warn", "weak_support"),
        _case("shuffle", broken, "warn", "partial_discontinuity"),
        _case("shuffle", broken, "inconclusive", "insufficient_evidence"),
    ]


def test_every_unsafe_acceptance_figure_is_reason_aware():
    """A warn naming damage was counted as an acceptance in two exports (17 vs 19 of 56)."""
    cases = mixed_cases()
    summary = runner.dataset_summaries(cases)[0]
    overall = runner.overall([summary], cases)

    assert summary["broken_key_unsafe_acceptance"] == pytest.approx(0.5)
    assert summary["broken_key"]["unsafe_acceptance_rate"] == pytest.approx(0.5)
    assert summary["broken_key"]["pass_or_warn_rate"] == pytest.approx(0.75)
    assert overall["broken_key_unsafe_acceptance_case_weighted"]["rate"] == pytest.approx(0.5)


def test_the_abstention_rate_beside_unsafe_acceptance_covers_the_same_cases():
    cases = mixed_cases()
    summary = runner.dataset_summaries(cases)[0]
    overall = runner.overall([summary], cases)

    assert summary["broken_key_inconclusive_rate"] == pytest.approx(0.25)
    # Over every scored case the uncorrupted file's abstention counts too.
    assert summary["inconclusive_rate"] != pytest.approx(0.25)
    assert overall["broken_key_inconclusive_rate"]["point"] == pytest.approx(0.25)
    row = next(csv.DictReader(io.StringIO(runner._summary_csv([summary]))))
    assert float(row["broken_key_inconclusive_rate"]) == pytest.approx(0.25)


# --- three acceptances named apart (0.7.1, publication review item 10) --------


def _row(identity, status, reason, expectation="broken_key"):
    return {
        "dataset_id": identity,
        "corruption": "entity_merge",
        "level": "0.1",
        "seed": "0",
        "expectation": expectation,
        "status": status,
        "reason": reason,
        "runtime_seconds": "0.1",
    }


def test_comparison_names_the_three_acceptances_apart():
    from validation.harness import comparison

    rows = [
        _row("a", "pass", "supported"),
        _row("b", "warn", "weak_support"),
        _row("c", "warn", "partial_discontinuity"),  # names damage: a flag
        _row("d", "fail", "entity_discontinuity"),
    ]
    measured = comparison.measure({r["dataset_id"]: r for r in rows})
    assert measured["corrupted_pass_or_warn"] == 3
    assert measured["corrupted_unsafe"] == 2
    assert measured["corrupted_passed"] == 1
    assert "corrupted_accepted" not in measured


def test_a_reason_change_within_warn_is_a_changed_verdict():
    from validation.harness import comparison

    before = {"x": _row("x", "warn", "weak_support")}
    after = {"x": _row("x", "warn", "pack_rule_violated")}
    (change,) = comparison.changed_verdicts(before, after)
    assert (change["from"], change["to"]) == ("warn", "warn")
    assert (change["from_reason"], change["reason"]) == ("weak_support", "pack_rule_violated")
    assert comparison.changed_verdicts(before, dict(before)) == []
