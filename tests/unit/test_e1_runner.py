"""The E1 runner and its bundle, on synthetic frames only: no panel or source is read."""

import hashlib
import json
import math

import numpy as np
import pandas as pd
import pytest

from paneldx.active_anchor import design
from paneldx.lookup import WINDOW_PANEL, Check
from scripts import build_e1_bundle
from validation.harness import e1_bundle
from validation.harness import e1_source_cards as e1
from validation.harness import locked_final as lf
from validation.harness import real_source_anchor as rsa
from validation.harness.heldout2_sources import STATES

# --------------------------------------------------------------------------
# The bundle
# --------------------------------------------------------------------------


def test_the_registry_names_every_input_from_committed_files():
    files = e1_bundle.registered_files()
    assert len(files) == 107  # 3 panels, 96 FRED series, TBOT, PWT extract, 5 held_out_2, WB
    assert {"Produc.csv", "wdi_population.csv", e1_bundle.WB_CLASSIFICATION} <= set(files)
    assert all(len(s) == 64 for s in files.values())
    assert not any(n.endswith(".xls") or n == "prepared.json" for n in files)


def fake_registry(tmp_path, monkeypatch):
    src = tmp_path / "src"
    names = {"Produc.csv": b"a,b\n", "real_source/fred/X.csv": b"d,v\n", "wdi.csv": b"c\n"}
    names[e1_bundle.WB_CLASSIFICATION] = b"[]"
    reg = {}
    for name, data in names.items():
        path = src / ("wb.json" if name == e1_bundle.WB_CLASSIFICATION else name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        reg[name] = hashlib.sha256(data).hexdigest()
    monkeypatch.setattr(e1_bundle, "registered_files", lambda: reg)
    monkeypatch.setattr(build_e1_bundle, "registered_files", lambda: reg)
    monkeypatch.setattr(build_e1_bundle, "DEV_FILES", {"produc": "Produc.csv"})
    return src


def test_the_bundle_is_built_from_registered_bytes_and_verified(tmp_path, monkeypatch):
    src = fake_registry(tmp_path, monkeypatch)
    out = tmp_path / "bundle"
    build_e1_bundle.build(src, src, src / "wb.json", out)
    record = e1_bundle.verify_bundle(out)
    assert set(record["files"]) == {
        "Produc.csv",
        "real_source/fred/X.csv",
        "wdi.csv",
        "wb_country_classification.json",
    }
    (out / "wdi.csv").write_bytes(b"changed\n")
    with pytest.raises(SystemExit, match="does not match its registered sha256"):
        e1_bundle.verify_bundle(out)


def test_a_bundle_is_not_built_from_files_that_differ(tmp_path, monkeypatch):
    src = fake_registry(tmp_path, monkeypatch)
    (src / "Produc.csv").write_bytes(b"tampered\n")
    with pytest.raises(SystemExit, match="Produc.csv"):
        build_e1_bundle.build(src, src, src / "wb.json", tmp_path / "bundle")


def test_a_stray_file_in_the_record_is_refused(tmp_path, monkeypatch):
    src = fake_registry(tmp_path, monkeypatch)
    out = tmp_path / "bundle"
    record = build_e1_bundle.build(src, src, src / "wb.json", out)
    record["files"]["held_out_3_panel.csv"] = {"sha256": "0" * 64}
    (out / "bundle.json").write_text(json.dumps(record))
    with pytest.raises(SystemExit, match="not registered for E1"):
        e1_bundle.verify_bundle(out)


# --------------------------------------------------------------------------
# The plan and the code check
# --------------------------------------------------------------------------


def committed_cards():
    from paneldx.sources import load_card

    return [load_card(p) for p in sorted(e1.CARDS.glob("*.json"))]


@pytest.mark.parametrize("panel", e1.PANELS)
def test_each_panels_r3_rule_is_its_committed_cards_rule(panel):
    """The first Kaggle launch stopped here: the R3 rule was named "r3", the cards'
    rules "r3-3.32.1-primary" / "r3-3.33.0", and the name is part of the hash."""
    rule = e1.rule_for(panel, "R3")
    matching = [c for c in committed_cards() if c.rule_hash == rule.rule_hash()]
    assert len(matching) == 1, f"no committed card has {panel}'s R3 rule"
    card = matching[0]
    assert card.panel == panel
    assert json.loads(json.dumps(card.rule)) == json.loads(json.dumps(rule.describe()))


def test_rule_hashes_are_the_ones_plan_json_registered():
    hashes = e1.check_rule_hashes()
    plan = json.loads(e1.PLAN.read_text())["lookup_rules"]
    for panel in e1.PANELS:
        assert hashes[panel]["R3"] == plan["R3"]["rule_hash"][panel]
        assert hashes[panel]["F2"] == plan["F2_shape_1"]["rule_hash"][panel]


def test_the_committed_card_check_accepts_its_own_counts_and_refuses_others():
    from paneldx.sources import make_card

    for card in committed_cards():
        if card.panel not in e1.PANELS or card.variable not in (
            "emp",
            "sales",
            "pop",
            "population",
        ):
            continue
        rebuilt = make_card(
            card_id="rebuilt",
            panel=card.panel,
            panel_issuer="",
            source="",
            variable=card.variable,
            rule=e1.rule_for(card.panel, "R3"),
            split="",
            false_alarm_ids=card.false_alarm_ids,
            n_ids=card.n_ids,
            miss_by_cell=card.miss_by_cell,
        )
        e1.check_committed_r3(rebuilt)
        changed = {**card.miss_by_cell, "rekey": {"n": 1, "misses": 0}}
        wrong = make_card(
            card_id="wrong", panel=card.panel, panel_issuer="", source="",
            variable=card.variable, rule=e1.rule_for(card.panel, "R3"), split="",
            false_alarm_ids=card.false_alarm_ids, n_ids=card.n_ids, miss_by_cell=changed,
        )  # fmt: skip
        with pytest.raises(RuntimeError, match="differs from committed card"):
            e1.check_committed_r3(wrong)


def test_a_rule_hash_differing_from_the_plan_is_refused(tmp_path):
    plan = json.loads(e1.PLAN.read_text())
    plan["lookup_rules"]["R3"]["rule_hash"]["cigar"] = "0" * 64
    path = tmp_path / "plan.json"
    path.write_text(json.dumps(plan))
    with pytest.raises(SystemExit, match="cigar R3"):
        e1.check_rule_hashes(path)


def test_setups_build_the_same_rules_as_the_data_free_ones():
    setup = synthetic_setup()  # named "produc", with produc's check and window
    for which in e1.RULES_E1:
        assert setup.rule(which).rule_hash() == e1.rule_for("produc", which).rule_hash()


def test_the_plan_is_every_cell_and_seed_of_six_panels():
    units = e1.plan_units()
    assert len(units) == 6 * (2 + 9 * 10)
    assert {u[1] for u in units} == set(e1.PANELS)
    assert e1.plan_units() == units


def test_the_runner_refuses_code_the_plan_did_not_record(tmp_path):
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps({"runner": {"code_sha256": "0" * 64}}))
    with pytest.raises(SystemExit, match="differs from"):
        e1.check_code(plan)
    plan.write_text(json.dumps({"runner": {"code_sha256": e1.code_sha256()}}))
    assert e1.check_code(plan) == e1.code_sha256()


def test_the_e1b_limit_is_the_registered_number():
    assert e1.exceed_limit(0.05) == pytest.approx(0.0808, abs=1e-4)
    assert e1.exceed_limit(0.01) == pytest.approx(0.0241, abs=1e-4)


# --------------------------------------------------------------------------
# Clusters
# --------------------------------------------------------------------------


def test_every_state_has_a_census_division():
    assert len(e1.DIVISION_OF) == 51
    assert {usps for usps, _ in STATES.values()} == set(e1.DIVISION_OF)
    for name in rsa.PRODUC_STATES:
        assert e1.cluster_of("produc", name, {}) != e1.UNCLASSIFIED
    for code in range(1, 52):
        assert e1.cluster_of("cigar", code, {}) != e1.UNCLASSIFIED


def test_countries_cluster_by_world_bank_region_and_aggregates_are_dropped():
    wb = [
        {},
        [
            {"id": "PSE", "region": {"id": "MEA", "value": "Middle East"}},
            {"id": "XKX", "region": {"id": "ECS", "value": "Europe"}},
            {"id": "DEU", "region": {"id": "ECS", "value": "Europe"}},
            {"id": "WLD", "region": {"id": "NA", "value": "Aggregates"}},
        ],
    ]
    regions = e1.wb_regions(wb)
    assert "WLD" not in regions
    assert e1.cluster_of("imf_weo", "WBG", regions) == "MEA"  # IMF code, crosswalked
    assert e1.cluster_of("imf_weo", "UVK", regions) == "ECS"
    assert e1.cluster_of("sumhes", "GERMANY WEST", regions) == "ECS"
    assert e1.cluster_of("sumhes", "U.S.S.R.", regions) == e1.UNCLASSIFIED
    assert e1.cluster_of("wdi_population", "ZZZ", regions) == e1.UNCLASSIFIED


def test_the_sumhes_name_table_has_one_entry_per_country():
    assert len(e1.SUMHES_ISO3) == 125
    assert all(v is None or (len(v) == 3 and v.isupper()) for v in e1.SUMHES_ISO3.values())


# --------------------------------------------------------------------------
# Q1: halvings and transfer
# --------------------------------------------------------------------------

CLUSTERS = [f"c{i % 5}" for i in range(40)]


def test_halvings_are_fixed_by_the_plans_seeds():
    a = e1.halving_masks(CLUSTERS, "id", 2, count=20)
    assert all(
        np.array_equal(x, y)
        for x, y in zip(a, e1.halving_masks(CLUSTERS, "id", 2, count=20), strict=True)
    )
    assert all(m.sum() == 20 for m in a)
    assert not all(
        np.array_equal(x, y)
        for x, y in zip(a, e1.halving_masks(CLUSTERS, "id", 3, count=20), strict=True)
    )


def test_cluster_halvings_keep_clusters_whole_and_both_sides_filled():
    for mask in e1.halving_masks(CLUSTERS, "cluster", 0, count=50):
        assert mask.any() and not mask.all()
        for c in set(CLUSTERS):
            side = {bool(m) for m, k in zip(mask, CLUSTERS, strict=True) if k == c}
            assert len(side) == 1


def test_transfer_counts_exceedances_and_clustered_disputes_break_clopper_pearson():
    none = np.zeros(40, dtype=bool)
    masks = e1.halving_masks(CLUSTERS, "cluster", 0, count=30)
    clean = e1.transfer(none, CLUSTERS, masks)
    assert all(r["exceed"] == 0 and r["pass"] for r in clean.values())
    together = np.array([c == "c0" for c in CLUSTERS])  # every dispute in one cluster
    res = e1.transfer(together, CLUSTERS, masks)
    cp = res["clopper-pearson|0.95"]
    assert cp["share"] > e1.exceed_limit(0.05, 30) and not cp["pass"]


def test_transfer_decision_follows_the_plan():
    def cell(ok):
        return {"pass": ok}

    table = {}
    for panel in e1.PANELS:
        for which in e1.RULES_E1:
            for scheme in e1.SCHEMES:
                table[f"{panel}|{which}|{scheme}|clopper-pearson"] = cell(panel != "wdi_population")
                table[f"{panel}|{which}|{scheme}|cluster-bootstrap"] = cell(panel != "imf_weo")
    decision = e1.transfer_decision(table)
    assert decision["produc|R3"] == "clopper-pearson"
    assert decision["wdi_population|R3"] == "cluster-bootstrap"
    table["wdi_population|F2|cluster|cluster-bootstrap"] = cell(False)
    assert e1.transfer_decision(table)["wdi_population|F2"] == "exact-population only"


# --------------------------------------------------------------------------
# Q2: the split estimate reproduces 3.33.0's path when the rates are equal
# --------------------------------------------------------------------------

IDS = [f"id{i:02d}" for i in range(60)]
RNG = np.random.default_rng(4)
ANSWERS = {i: bool(RNG.random() < 0.2) for i in IDS}
SCORES = {i: float(RNG.random()) for i in IDS}


@pytest.mark.parametrize("e", [0.02, 0.05, 0.2])
def test_fast_estimate_split_with_equal_rates_is_the_old_one(e):
    y = np.array([ANSWERS[i] for i in IDS])
    for seed in range(10):
        d = design(IDS, np.array([SCORES[i] for i in IDS]), budget=20, seed=seed)
        assert e1.fast_estimate_split(d, y, e, e) == rsa.fast_estimate(d, y, e)


@pytest.mark.parametrize("scores", [None, SCORES])
def test_the_direct_path_with_equal_rates_is_3_33_0s(scores):
    ours = e1.run_direct(IDS, ANSWERS, scores, 20, 40, 1000, (0.05, 0.05))
    theirs = lf.run_direct(IDS, ANSWERS, scores, 20, 40, 1000, 0.05)
    assert ours == theirs


def test_the_shipped_path_with_equal_rates_is_3_33_0s():
    frame = pd.DataFrame({"id": np.repeat(IDS, 3), "t": np.tile([1, 2, 3], len(IDS))})
    ours = e1.run_shipped(frame, "id", "t", ANSWERS, SCORES, 20, 15, 500, (0.05, 0.05))
    theirs = lf.run_shipped(frame, "id", "t", ANSWERS, SCORES, 20, 15, 500, 0.05)
    assert ours == theirs


def test_rates_apart_are_checked_against_paneldx_estimate():
    res = e1.run_direct(IDS, ANSWERS, SCORES, 20, 10, 7, (0.02, 0.2))
    assert res["checks"] == 2 * e1.CHECK_FIRST
    frame = pd.DataFrame({"id": np.repeat(IDS, 3), "t": np.tile([1, 2, 3], len(IDS))})
    shipped = e1.run_shipped(frame, "id", "t", ANSWERS, SCORES, 20, 5, 7, (0.02, 0.2))
    assert shipped["checks"] == 2 * e1.CHECK_FIRST


# --------------------------------------------------------------------------
# A whole synthetic panel through phase 1 and one grid unit
# --------------------------------------------------------------------------


def synthetic_setup():
    n, periods = 16, np.arange(2000, 2012)
    rng = np.random.default_rng(0)
    level = rng.uniform(1e5, 1e6, n)
    rows = []
    for i in range(n):
        series = level[i] * np.exp(0.02 * (periods - 2000) + rng.normal(0, 0.003, len(periods)))
        rows += [
            {"state": f"s{i:02d}", "year": int(t), "emp": float(v)}
            for t, v in zip(periods, series, strict=True)
        ]
    base = pd.DataFrame(rows)
    official = base.assign(entity=base["state"], period=base["year"], emp=base["emp"] * 1.02)
    official = official.set_index(["entity", "period"])[["emp"]].sort_index()
    base[rsa.ORIGIN] = base["state"].astype(object)
    checks = (Check("emp", "emp", 0.05),)
    panel = rsa.Panel("synthetic", "s.csv", "state", "year", checks, checks)
    return e1.Setup(
        "produc", "state", "year", panel, base, base.groupby(rsa.ORIGIN).size().to_dict(),
        official, {f"s{i:02d}": f"s{i:02d}" for i in range(n)}, WINDOW_PANEL, checks, 0.05,
        lambda kind, level, seed: rsa.corrupt(base, panel, kind, level, seed),
    )  # fmt: skip


@pytest.fixture(scope="module")
def phase1():
    setup = synthetic_setup()
    summary, store = e1.measure_panel(setup, fixture=None)
    cards = {w: e1.card_of(setup, w, summary[w]) for w in e1.RULES_E1}
    entry = {
        "rules": summary,
        "cards": cards,
        "rates": e1.rates_for(setup, cards),
    }
    return setup, entry, store


def usable(entry):
    """The synthetic cards' arms with a stated miss rate, so the grid has every arm to run."""
    fa = entry["cards"]["F2"].false_alarm_ucb
    return {**entry, "rates": {**entry["rates"], "R3_card": [fa, 0.1], "F2_card": [fa, 0.12]}}


def test_phase_one_answers_every_cell_and_seed_under_both_rules(phase1):
    setup, entry, store = phase1
    assert len(store) == 2 * 92
    for which in e1.RULES_E1:
        clean = entry["rules"][which]["clean"]
        assert len(clean) == 16 and not any(v["no"] for v in clean.values())
        assert set(entry["rules"][which]["cells"]) == {c[0] for c in e1.CELLS}
    shuffle = entry["rules"]["R3"]["cells"]["shuffle"]
    assert len(shuffle) == 10 and all(u["damaged"] > 0 for u in shuffle)
    assert entry["cards"]["R3"].false_alarms == 0
    assert entry["rates"]["stated"] == [0.05, 0.05]
    # Sixteen IDs: the rekey cell has 4 damaged IDs, all missed, so the worst-cell
    # miss bound is 1 and the card cannot run; its arm of e is then skipped.
    r3 = entry["cards"]["R3"]
    assert r3.miss_by_cell["rekey"] == {"n": 4, "misses": 4} and not r3.usable()
    assert entry["rates"]["R3_card"] is None
    assert entry["rates"]["F2_card"] is None


def test_one_grid_unit_runs_every_arm_of_e(phase1, monkeypatch):
    setup, entry, store = phase1
    monkeypatch.setattr(lf, "DESIGNS_PER_PANEL", 2)
    out = e1.run_grid_unit(setup, "partial_first_20", 0, usable(entry), store)
    assert set(out["e_arms"]) == set(e1.E_ARMS)
    part = out["e_arms"]["F2_card"]
    assert len(part["results"]) == 4 * 3 * 2  # arms x budgets x paths
    assert all(r["checks"] > 0 for r in part["results"].values())
    rows = e1.grid_rows([{"unit": ["grid", "produc", "partial_first_20", 0], **out}])
    assert {r["e_arm"] for r in rows} == set(e1.E_ARMS)
    assert all(0 <= r["fail_rate"]["robust"] <= 1 for r in rows)


def test_an_unusable_card_skips_its_arm(phase1, monkeypatch):
    setup, entry, store = phase1
    monkeypatch.setattr(lf, "DESIGNS_PER_PANEL", 1)
    skipped = usable(entry)
    skipped["rates"] = {**skipped["rates"], "F2_card": None, "stated": None}
    out = e1.run_grid_unit(setup, "clean", 0, skipped, store)
    assert set(out["e_arms"]) == {"R3_card"}
    assert set(out["skipped"]) == {"F2_card", "stated"}


# --------------------------------------------------------------------------
# Gates and merging
# --------------------------------------------------------------------------


def phase1_record(f2_disputes=10, miss_f2=0):
    record = {}
    for panel in e1.PANELS:
        rules = {}
        for which in e1.RULES_E1:
            n_no = f2_disputes if which == "F2" else 20
            clean = {f"x{i}": {"no": i < n_no, "clause": "value"} for i in range(100)}
            misses = miss_f2 if which == "F2" else 0
            cells = {
                c: [{"damaged": 50, "misses": misses, "seed": s} for s in range(2)]
                for c, _, _ in e1.CELLS
            }
            rules[which] = {"clean": clean, "cells": cells}
        record[panel] = {"rules": rules}
    return record


def test_e1d_e1e_and_e1f_follow_the_plans_thresholds():
    ok = phase1_record(f2_disputes=14, miss_f2=1)  # 2 x 14 = 28 <= 29; rise 0.02
    assert e1.gate_e1d(ok)["pass"] and e1.gate_e1d(ok)["F2_pooled"] == 28
    assert e1.gate_e1e(ok)["pass"]
    bad = phase1_record(f2_disputes=15, miss_f2=2)  # 30 > 29; rise 0.04
    assert not e1.gate_e1d(bad)["pass"]
    assert not e1.gate_e1e(bad)["pass"]
    more = phase1_record(f2_disputes=25)
    assert e1.gate_e1f(more)["produc"] == {f"x{i}": "value" for i in range(20, 25)}


def test_merge_refuses_shards_with_different_phase_one_results():
    units = [["grid", "produc", "clean", 0], ["grid", "produc", "rekey", 0]]
    base = {"plan_sha256": lf.plan_sha(units), "code_sha256": "c"}
    shards = [
        {
            **base,
            "shard": [1, 2],
            "phase1_sha256": "a",
            "results": [{"index": 0, "unit": units[0]}],
        },
        {
            **base,
            "shard": [2, 2],
            "phase1_sha256": "b",
            "results": [{"index": 1, "unit": units[1]}],
        },
    ]
    with pytest.raises(SystemExit, match="phase-1"):
        e1.check_shards(shards, units)
    shards[1]["phase1_sha256"] = "a"
    assert len(e1.check_shards(shards, units)) == 2


def test_miss_rate_is_3_32_1s_oracle_miss_rate():
    units = [{"damaged": 10, "misses": 1}, {"damaged": 0, "misses": 0}, {"damaged": 5, "misses": 0}]
    assert e1.miss_rate(units) == pytest.approx(1 - (0.9 + 1.0) / 2)
    assert e1.miss_rate([{"damaged": 0, "misses": 0}]) is None
    assert math.isclose(e1.exceed_limit(0.05, 200), 0.05 + 2 * math.sqrt(0.0475 / 200))
