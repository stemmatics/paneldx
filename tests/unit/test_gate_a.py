"""The Gate A evaluator reads a recorded run and nothing else."""

import csv
import gzip
import json

import pytest

from validation.harness import gate_a

COLUMNS = [
    "dataset_id",
    "corruption",
    "level",
    "expectation",
    "status",
    "reason",
    "n_entities",
    "contaminated_fraction",
    "contaminated_low",
    "contaminated_high",
]


def case(dataset, corruption, level, expectation, status, reason, est=None, low=None, high=None):
    return {
        "dataset_id": dataset,
        "corruption": corruption,
        "level": "" if level is None else level,
        "expectation": expectation,
        "status": status,
        "reason": reason,
        "n_entities": 100,
        "contaminated_fraction": "" if est is None else est,
        "contaminated_low": "" if low is None else low,
        "contaminated_high": "" if high is None else high,
    }


def write_run(tmp_path, rows, unsafe=0.1, inconclusive=0.2, false_rejections=0):
    run = tmp_path / "run"
    run.mkdir()
    with gzip.open(run / "cases.csv.gz", "wt", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    (run / "overall_summary.json").write_text(
        json.dumps(
            {
                "protocol_version": "3.7.0",
                "cases": len(rows),
                "documented_key_false_rejection": {
                    "successes": false_rejections,
                    "n": 10,
                    "point": 0.0,
                },
                "broken_key_unsafe_acceptance": {"point": unsafe},
                "broken_key_flag_rate": 0.5,
                "inconclusive_rate": {"point": inconclusive},
            }
        )
    )
    (run / "run.json").write_text(json.dumps({"datasets": sorted({r["dataset_id"] for r in rows})}))
    return run


def good_rows():
    rows = []
    for panel in ("a", "b"):
        rows.append(case(panel, "none", None, "key_correct", "pass", "supported", 0.0, 0.0, 0.01))
        for _ in range(7):
            rows.append(
                case(panel, "invariant_column_removal", 1, "key_correct", "pass", "supported")
            )
        rows.append(
            case(panel, "positional_rekey", 1.0, "broken_key", "fail", "positional_key_detected")
        )
        rows.append(
            case(
                panel,
                "within_period_shuffle",
                1.0,
                "broken_key",
                "inconclusive",
                "insufficient_evidence",
            )
        )
        for level in (0.01, 0.02, 0.05, 0.1, 0.2):
            status, reason = (
                ("warn", "partial_discontinuity") if level >= 0.05 else ("pass", "supported")
            )
            rows.append(
                case(
                    panel,
                    "partial_corruption",
                    level,
                    "broken_key",
                    status,
                    reason,
                    level + 0.01,
                    max(level - 0.03, 0.0),
                    level + 0.04,
                )
            )
        rows.append(
            case(
                panel,
                "partial_corruption",
                0.5,
                "broken_key",
                "fail",
                "entity_discontinuity",
                0.5,
                0.45,
                0.55,
            )
        )
        rows.append(
            case(panel, "entity_merge", 0.01, "broken_key", "pass", "supported", 0.01, 0.0, 0.03)
        )
        for level in (0.05, 0.1):
            rows.append(
                case(
                    panel,
                    "entity_merge",
                    level,
                    "broken_key",
                    "fail",
                    "entity_discontinuity",
                    level,
                    level - 0.02,
                    level + 0.02,
                )
            )
    # make the rekey count reach ten
    for i in range(8):
        rows.append(
            case(f"p{i}", "positional_rekey", 1.0, "broken_key", "fail", "positional_key_detected")
        )
    return rows


@pytest.fixture
def baseline(monkeypatch, tmp_path):
    old = tmp_path / "v050"
    old.mkdir()
    (old / "overall_summary.json").write_text(
        json.dumps(
            {
                "broken_key_unsafe_acceptance": {"point": 0.129},
                "inconclusive_rate": {"point": 0.699},
                "documented_key_false_rejection": {"point": 0.0},
                "broken_key_by_corruption": {
                    "positional_rekey": {"unsafe_acceptance_rate": 0.1},
                    "within_period_shuffle": {"unsafe_acceptance_rate": 0.0},
                    "partial_corruption": {"unsafe_acceptance_rate": 0.143},
                    "entity_merge": {"unsafe_acceptance_rate": 0.1},
                },
            }
        )
    )
    (old / "run.json").write_text(
        json.dumps({"datasets": ["a", "b", *[f"p{i}" for i in range(8)]]})
    )
    monkeypatch.setattr(gate_a, "V050", old)
    monkeypatch.setattr(gate_a, "FIRST", tmp_path / "absent")
    return old


def test_a_run_that_meets_every_criterion_is_green(tmp_path, baseline):
    run = write_run(tmp_path, good_rows())

    green, text = gate_a.evaluate(run)

    assert green, text
    assert "Gate A is green" in text


def test_a_warn_on_evidence_against_the_key_is_not_acceptance(tmp_path, baseline):
    """4a is reason-aware. The same statuses with the other warn reason fail it."""
    rows = good_rows()
    for row in rows:
        if row["corruption"] == "partial_corruption" and row["level"] == 0.5:
            row["status"], row["reason"] = "warn", "persistence_only"
    run = write_run(tmp_path, rows)

    green, text = gate_a.evaluate(run)

    assert not green
    assert "`partial_corruption` (0.5)" in text and "**worse**" in text


def test_an_estimate_outside_the_tolerance_fails_4b(tmp_path, baseline):
    rows = good_rows()
    for row in rows:
        if (
            row["dataset_id"] == "a"
            and row["corruption"] == "partial_corruption"
            and row["level"] == 0.1
        ):
            row["contaminated_fraction"] = 0.3
    run = write_run(tmp_path, rows)

    green, text = gate_a.evaluate(run)

    assert not green
    assert "missed a (0/1)" in text.replace("missed ", "missed ")


def test_an_interval_is_not_asked_to_cover_damage_below_five_percent(tmp_path, baseline):
    """Amendment 3.12.0: at 1% the method's own limit says the damage is not
    detectable, and a bootstrap returning [0, 0] cannot cover it however right
    the point estimate is. The point estimate alone decides down there."""
    rows = good_rows()
    for row in rows:
        if (
            row["dataset_id"] == "b"
            and row["corruption"] == "entity_merge"
            and row["level"] == 0.01
        ):
            row["contaminated_low"], row["contaminated_high"] = 0.02, 0.05
    run = write_run(tmp_path, rows)

    _, text = gate_a.evaluate(run)

    assert "`entity_merge` 0.01" in text


def test_a_fit_that_declined_is_counted_apart_from_the_band(tmp_path, baseline):
    """A fit with no estimate is neither inside the band nor outside it."""
    rows = good_rows()
    for row in rows:
        if (
            row["dataset_id"] == "a"
            and row["corruption"] == "partial_corruption"
            and row["level"] == 0.2
        ):
            row["contaminated_fraction"] = ""
            row["contaminated_low"] = row["contaminated_high"] = ""
    run = write_run(tmp_path, rows)

    green, text = gate_a.evaluate(run)

    assert not green
    assert "not assessable: fit not identifiable" in text


def test_criterion_6_counts_flags_only_on_panels_that_are_clean(tmp_path, baseline):
    rows = good_rows()
    # Panel b is not clean: its baseline estimate is 0.26, like crime.
    for row in rows:
        if row["dataset_id"] == "b" and row["corruption"] == "none":
            row["contaminated_fraction"] = 0.26
        if (
            row["dataset_id"] == "b"
            and row["corruption"] == "partial_corruption"
            and row["level"] == 0.1
        ):
            row["status"], row["reason"] = "pass", "supported"
    run = write_run(tmp_path, rows)

    _, text = gate_a.evaluate(run)

    # Panel b is excluded from criterion 6, and its accepted 10% case does not
    # count against it. (It does make criterion 5's curve non-monotone, which
    # is that criterion doing its own job, so `green` is not asserted here.)
    assert "on 1 panels (a)" in text
    assert "1 of 1 assessable = 100.0%" in text


def test_a_run_without_the_estimate_fails_4b_rather_than_crashing(tmp_path, baseline):
    rows = good_rows()
    for row in rows:
        row["contaminated_fraction"] = row["contaminated_low"] = row["contaminated_high"] = ""
    run = write_run(tmp_path, rows)

    green, text = gate_a.evaluate(run)

    assert not green
    assert "4b" in text and "**FAIL**" in text


def test_the_command_writes_the_table_beside_the_run(tmp_path, baseline, capsys):
    run = write_run(tmp_path, good_rows())

    code = gate_a.main([str(run)])

    assert code == 0
    assert (run / "gate_a.md").exists()
    assert "Gate A is green" in capsys.readouterr().out


def test_disjoint_panels_are_not_compared_and_are_checked_as_new(baseline):
    rows = [case("heldout", "partial_corruption", 0.5, "broken_key", "pass", "supported")]
    old = json.loads((baseline / "overall_summary.json").read_text())
    _, lines = gate_a.criterion_4a(rows, old, set())
    assert "**worse**" not in "\n".join(lines)
    assert "no comparable cases" in "\n".join(lines)
    new = gate_a._without_baseline(rows, set())
    assert new == rows
    passed, _ = gate_a.criterion_4d(new)
    assert not passed


def test_offered_but_unusable_confirmations_are_not_scored_as_anchors():
    fallback = dict(anchored_status="warn", anchor_reference_source="within_file")
    unknown = dict(anchored_status="pass")
    valid = dict(anchored_status="pass", anchor_reference_source="confirmed_entities")
    assert gate_a.anchored([fallback, unknown]) == []
    assert len(gate_a.anchored([valid])) == 1
