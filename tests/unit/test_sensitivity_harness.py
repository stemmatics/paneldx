"""The sensitivity harness: its plan, its grids, its patching and its merge.

No panel is read: the merge is fed hand-built unit results.
"""

from __future__ import annotations

import argparse
import dataclasses
import json

import pandas as pd
import pytest

import paneldx.keys
from paneldx import KeyValidationPolicy
from scripts import make_sensitivity_kernels as kernels
from validation.harness import sensitivity as sens
from validation.harness import sensitivity_probe as probe

REGISTRY = json.loads(sens.REGISTRY.read_text())


# --- grids -----------------------------------------------------------------


def values(grid):
    return [value for _, value in grid]


def test_share_grid_scales_the_share_or_its_complement():
    assert values(sens.share_grid(0.02)) == [0.01, 0.016, 0.025, 0.04]
    assert values(sens.share_grid(0.99)) == [0.98, 0.9875, 0.992, 0.995]
    # x2 of 0.5 lands on 1 and becomes the midpoint of the default and the bound
    assert values(sens.share_grid(0.5)) == [0.25, 0.4, 0.625, 0.75]
    assert all(0 < v < 1 for d in (0.01, 0.4, 0.8, 0.98) for v in values(sens.share_grid(d)))


def test_share_grid_refuses_a_value_outside_the_unit_interval():
    with pytest.raises(ValueError):
        sens.share_grid(1.0)


def test_count_grid_steps_small_counts_and_scales_large_ones():
    assert values(sens.count_grid(3, 1)) == [1, 2, 4, 5]
    assert values(sens.count_grid(2, 1)) == [1, 3, 4]  # 0 is below the floor
    assert values(sens.count_grid(20, 2)) == [10, 16, 25, 40]
    assert values(sens.count_grid(199, 19)) == [100, 159, 249, 398]


def test_grid_labels_mark_inner_and_outer_points():
    labels = [label for label, _ in sens.share_grid(0.9)]
    assert labels == ["1-x2", "1-x1.25", "1-x0.8", "1-x0.5"]
    assert {"1-x1.25", "1-x0.8"} <= sens.INNER and "1-x2" not in sens.INNER


# --- the plan --------------------------------------------------------------


def test_every_registered_threshold_is_in_scope_or_excluded_with_a_reason():
    plan = sens.build_plan(REGISTRY)
    named = [t["name"] for t in plan["thresholds"]] + [e["name"] for e in plan["excluded"]]
    assert sorted(named) == sorted(e["name"] for e in REGISTRY["thresholds"])
    assert all(e["reason"] for e in plan["excluded"])


def test_the_committed_plan_is_what_the_registry_and_rules_give():
    assert sens.load_plan() == sens.build_plan(REGISTRY)


def test_scope_holds_unjustified_and_comparison_thresholds_only():
    plan = sens.build_plan(REGISTRY)
    bases = {t["basis"] for t in plan["thresholds"]}
    assert bases <= {"unjustified", "experiment", "convention"}
    active = {e["name"] for e in REGISTRY["thresholds"] if not e.get("inactive")}
    assert all(t["name"] in active for t in plan["thresholds"])
    for entry in plan["excluded"]:
        if entry["basis"] == "unjustified" and entry["name"] in active:
            assert entry["reason"].startswith("not reached by the development benchmark")


def test_plan_defaults_match_the_code():
    for entry in sens.load_plan()["thresholds"]:
        assert sens.code_default(entry["name"]) == entry["default"]
        assert entry["default"] not in [g["value"] for g in entry["grid"]]


def test_an_unaccounted_threshold_stops_the_plan():
    with pytest.raises(ValueError, match="neither in TARGETS nor excluded"):
        sens.exclusion({"name": "paneldx.keys.SOMETHING_NEW", "basis": "unjustified"})


def test_the_case_set_is_development_data_only():
    plan = sens.load_plan()
    assert set(plan["cases"]["roles"]) == {"development", "calibration"}
    bad = {**plan, "cases": {**plan["cases"], "roles": ["development", "held_out"]}}
    with pytest.raises(SystemExit):
        sens.benchmark_datasets(bad, {"datasets": []})


# --- units and shards ------------------------------------------------------


def test_configurations_put_two_baselines_first():
    plan = sens.load_plan()
    configs = sens.configurations(plan)
    assert configs[0]["trace"] and configs[0]["arm"] == "all"
    assert configs[1]["label"] == "baseline-plain" and not configs[1].get("trace")
    assert len(configs) == 2 + sum(len(t["grid"]) for t in plan["thresholds"])
    assert [c["id"] for c in configs] == list(range(len(configs)))


def test_units_are_case_major_and_shards_partition_them():
    every = sens.units(3, 4)
    assert every[:5] == [(0, 0, 0), (1, 0, 1), (2, 0, 2), (3, 0, 3), (4, 1, 0)]
    shards = [sens.shard_indices(len(every), k, 5) for k in range(1, 6)]
    assert sorted(i for s in shards for i in s) == list(range(len(every)))
    with pytest.raises(ValueError):
        sens.shard_indices(10, 6, 5)


def test_a_smoke_selection_keeps_named_thresholds_and_outer_values():
    plan = sens.load_plan()
    cut = sens.select(plan, {"only": ["KeyValidationPolicy.minimum_entities"], "max_values": 2})
    assert [t["name"] for t in cut["thresholds"]] == ["KeyValidationPolicy.minimum_entities"]
    assert [g["value"] for g in cut["thresholds"][0]["grid"]] == [10, 40]
    assert sens.select(plan, {}) == plan
    with pytest.raises(SystemExit):
        sens.select(plan, {"only": ["no.such.threshold"]})


def test_spread_keeps_both_ends():
    items = [{"i": i} for i in range(100)]
    kept = sens._spread(items, 5)
    assert kept[0]["i"] == 0 and kept[-1]["i"] == 99 and len(kept) == 5


def test_parse_shard():
    assert sens.parse_shard("2/10") == (2, 10)
    with pytest.raises(argparse.ArgumentTypeError):
        sens.parse_shard("11/10")


# --- patching and reach ----------------------------------------------------


def test_bindings_find_imports_defaults_and_captures():
    alpha = probe.bindings("paneldx.evidence", "ALPHA")
    assert ("paneldx.policy", "ALPHA") in alpha.globals
    assert ("paneldx.evidence", "column_evidence", "alpha") in alpha.defaults
    assert any(c.startswith("paneldx.policy:") for c in alpha.captured)
    window = probe.bindings("paneldx.sampling", "MINIMUM_WINDOW")
    assert window.statements and not window.defaults


def test_patched_moves_every_binding_and_restores_it():
    found = probe.bindings("paneldx.keys", "NEAR_FLAT_SHARE")
    assert found.defaults == [("paneldx.keys", "near_flat", "share")]
    with probe.patched(found, 0.99, 0.5):
        assert paneldx.keys.NEAR_FLAT_SHARE == 0.5
        assert paneldx.keys.near_flat(pd.Series([1, 1, 2, 2])) is True
    assert paneldx.keys.NEAR_FLAT_SHARE == 0.99
    assert probe.current_values(found) == [0.99, 0.99]
    assert paneldx.keys.near_flat(pd.Series([1, 1, 2, 2])) is False


def test_patched_restores_after_an_error_and_refuses_a_wrong_default():
    found = probe.bindings("paneldx.keys", "NEAR_FLAT_SHARE")
    with pytest.raises(KeyError), probe.patched(found, 0.99, 0.5):
        raise KeyError("inside")
    assert probe.current_values(found) == [0.99, 0.99]
    with pytest.raises(RuntimeError, match="refusing to continue"), probe.patched(found, 0.9, 0.5):
        pass
    assert probe.current_values(found) == [0.99, 0.99]


def test_keyword_only_defaults_are_patched_too():
    found = probe.bindings("paneldx.evidence", "PERMUTATIONS")
    with probe.patched(found, 199, 99):
        assert probe.current_values(found) == [99, 99]
    assert probe.current_values(found) == [199, 199]


def test_recording_policy_notes_engine_reads_only():
    reads: set[str] = set()
    policy = probe.recording_class(KeyValidationPolicy, reads)()
    assert isinstance(policy, KeyValidationPolicy)
    moved = dataclasses.replace(policy, alpha=0.1)
    assert moved.alpha == 0.1 and type(moved) is type(policy)
    assert reads == set()  # copying, and a read from outside paneldx, are not reads
    # paneldx.classify reads minimum_usable_columns to decide too_few_columns
    from paneldx.classify import too_few_columns

    report = type("Report", (), {"n_usable_cols": 5})()
    assert too_few_columns(report, moved) is False
    assert reads == {"KeyValidationPolicy.minimum_usable_columns"}


def test_reach_sees_a_default_and_a_statement():
    flat = probe.bindings("paneldx.keys", "NEAR_FLAT_SHARE")
    window = probe.bindings("paneldx.sampling", "MINIMUM_WINDOW")
    reach = probe.reach_for({"flat": flat, "window": window})
    with reach.tracing():
        paneldx.keys.near_flat(pd.Series([1, 2]))
    assert reach.reads == {"flat"}


# --- merging ---------------------------------------------------------------


def test_transitions_name_the_costly_direction_first():
    assert sens.transition("pass", "pass") == "same"
    assert sens.transition("inconclusive", "fail") == "to_fail"
    assert sens.transition("fail", "inconclusive") == "from_fail"
    assert sens.transition("pass", "inconclusive") == "to_inconclusive"
    assert sens.transition("inconclusive", "warn") == "from_inconclusive"
    assert sens.transition("pass", "warn") == "pass_warn"
    assert sens.transition("pass", "error") == "error"


def test_categories_and_detection_follow_the_benchmark():
    assert sens.category("key_correct") == sens.CLEAN
    assert sens.category("broken_key") == sens.category("structural") == sens.DAMAGED
    assert sens.category("no_effect") is None
    assert sens.detected("structural", "fail", "")
    assert not sens.detected("structural", "inconclusive", "")
    assert not sens.detected("broken_key", "pass", "")


def fake_plan():
    def entry(name, kind, arm, grid):
        return {
            "name": name,
            "basis": "unjustified",
            "group": "unjustified",
            "kind": kind,
            "arm": arm,
            "default": 1,
            "grid": [{"label": label, "value": v} for label, v in grid],
        }

    return {
        "thresholds": [
            entry("A.moves", "policy", "key", [("x0.5", 0.5), ("x2", 2)]),
            entry("A.still", "policy", "key", [("x0.8", 0.8)]),
            entry("paneldx.unread.X", "constant", "key", [("x2", 2)]),
            entry("T.counter", "policy", "counters", [("x2", 2)]),
        ],
        "excluded": [{"name": "B.off", "basis": "unjustified", "reason": "not reached: off"}],
        "traced_excluded": ["B.off"],
    }


def fake_results():
    base = {"reason": "", "anchored_status": "", "anchored_reason": ""}
    cases = [
        ("key_correct", "pass", "pass", ["A.moves", "A.still", "T.counter"]),
        ("key_correct", "inconclusive", "pass", ["A.moves", "A.still", "T.counter"]),
        ("broken_key", "pass", "pass", ["A.moves", "A.still", "T.counter"]),
        ("structural", "fail", "pass", ["A.still", "T.counter"]),
    ]
    # config: 0 traced, 1 plain, 2 A.moves@0.5, 3 A.moves@2, 4 A.still, 5 X, 6 T.counter
    moved = {(0, 3): "fail", (2, 2): "fail", (2, 3): "inconclusive"}
    results, index = [], 0
    for case, (expectation, status, counter, reach) in enumerate(cases):
        for config in range(7):
            row = {"index": index, "case": case, "config": config, **base}
            row.update(status=moved.get((case, config), status), counter_status=counter)
            row["counters"] = ["c"] if (case, config) == (1, 6) else []
            if config == 0:
                row.update(expectation=expectation, reach=reach)
            results.append(row)
            index += 1
    return results


def test_summarise_counts_changes_and_classes():
    plan = fake_plan()
    rows, per, checks = sens.summarise(plan, sens.configurations(plan), fake_results())
    by_value = {(r["threshold"], r["value"]): r for r in rows}
    halved = by_value[("A.moves", 0.5)]
    assert (halved["damaged_changed"], halved["damaged_to_fail"], halved["clean_changed"]) == (
        1,
        1,
        0,
    )
    doubled = by_value[("A.moves", 2)]
    assert doubled["clean_to_fail"] == 1 and doubled["damaged_to_inconclusive"] == 1
    assert doubled["false_fail"] == 0.5 and doubled["baseline_false_fail"] == 0.0
    assert by_value[("T.counter", 2)]["clean_changed"] == 1  # the counter set moved
    classes = {t["name"]: t["class"] for t in per}
    assert classes == {
        "A.moves": "sensitive",
        "A.still": "insensitive",
        "paneldx.unread.X": "not_reached",
        "T.counter": "sensitive",
    }
    moves = next(t for t in per if t["name"] == "A.moves")
    assert moves["false_fails_up"] and not moves["inner"]
    assert per[0]["class"] == "sensitive" and per[-1]["class"] == "not_reached"
    assert checks["plain_baseline_disagrees_on"] == []
    assert checks["excluded"][0]["reached_cases"] == 0


def test_integrity_reports_a_plain_baseline_that_disagrees():
    plan = fake_plan()
    results = fake_results()
    plain = next(r for r in results if r["case"] == 1 and r["config"] == 1)
    plain["status"] = "warn"
    _, _, checks = sens.summarise(plan, sens.configurations(plan), results)
    assert checks["plain_baseline_disagrees_on"] == [1]


def test_registry_notes_cover_runs_and_unjustified_exclusions():
    plan = fake_plan()
    rows, per, checks = sens.summarise(plan, sens.configurations(plan), fake_results())
    notes = sens.registry_notes(per, checks["excluded"])
    assert set(notes) == {"A.moves", "A.still", "paneldx.unread.X", "T.counter", "B.off"}
    assert "outer steps only" in notes["A.moves"]
    assert "no verdict changed" in notes["A.still"]
    assert notes["B.off"].startswith("Not varied")
    assert "A.moves" in sens.results_csv(rows)


def shard(k, n, results, task="t", plan="p", code="c"):
    return {
        "shard": [k, n],
        "task_sha256": task,
        "plan_sha256": plan,
        "code_sha256": code,
        "results": results,
    }


def test_check_shards_wants_every_unit_once_from_one_plan_and_code():
    a = [{"index": 0}, {"index": 2}]
    b = [{"index": 1}, {"index": 3}]
    merged = sens.check_shards([shard(1, 2, a), shard(2, 2, b)], 4, "t", "p")
    assert [r["index"] for r in merged] == [0, 1, 2, 3]
    with pytest.raises(SystemExit, match="covered"):
        sens.check_shards([shard(1, 2, a)], 4, "t", "p")
    with pytest.raises(SystemExit, match="different code"):
        sens.check_shards([shard(1, 2, a), shard(2, 2, b, code="x")], 4, "t", "p")
    with pytest.raises(SystemExit, match="another task list"):
        sens.check_shards([shard(1, 2, a), shard(2, 2, b, plan="q")], 4, "t", "p")


# --- Kaggle kernels --------------------------------------------------------


def test_kernel_folders_fill_every_marker(tmp_path):
    values = kernels.markers("me", 3, 10, "me/paneldx-code-abc", "me/bundle", 4)
    kernels.write_kernel(tmp_path, values)
    meta = json.loads((tmp_path / "kernel-metadata.json").read_text())
    assert meta["id"] == "me/paneldx-sensitivity-shard-3-of-10"
    assert meta["dataset_sources"] == ["me/paneldx-code-abc", "me/bundle"]
    assert not meta["enable_internet"] and meta["is_private"]
    script = (tmp_path / "run_shard.py").read_text()
    assert 'SHARD = "3/10"' in script and "__" + "CODE_DATASET" + "__" not in script
    with pytest.raises(ValueError):
        kernels.fill("__USER__ __K__", {"__USER__": "me"})
