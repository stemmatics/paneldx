"""The 0.7.0 locked runner and its second sources, on synthetic data only."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from validation.harness import cases as benchmark
from validation.harness import heldout3_sources as h3
from validation.harness import locked_070 as l7
from validation.harness import locked_final as lf


def test_relative_with_floor_needs_both_gaps():
    check = h3.RelativeWithFloor("total", "all_students", 0.05, floor=10.0)
    x = np.array([100.0, 1000.0, 1000.0, np.nan])
    o = np.array([108.0, 1080.0, 1005.0, 50.0])
    # 8%/8 students: under the floor; 8%/80: both; 0.5%: under the relative bound; missing: never
    assert check.disagrees(x, o).tolist() == [False, True, False, False]


def test_fao_psd_crosswalk_uses_names_and_exclusions():
    fao = pd.DataFrame(
        {
            "Area Code": ["2", "231", "79", "41", "5100"],
            "Area": [
                "Afghanistan",
                "United States of America",
                "Germany",
                "China; mainland",
                "Africa",
            ],
        }
    )
    psd = pd.DataFrame(
        {
            "code": ["AF", "US", "GM", "CH"],
            "name": ["Afghanistan", "United States", "Germany", "China"],
        }
    )
    cw = h3.fao_psd_crosswalk(fao, psd)
    assert dict(zip(cw["area_code"], cw["psd_code"], strict=True)) == {"2": "AF", "231": "US"}


def test_psd_extract_shifts_southern_market_years():
    psd = pd.DataFrame(
        {
            "Commodity_Description": ["Wheat", "Wheat", "Corn"],
            "Attribute_Description": ["Production"] * 3,
            "Unit_Description": ["(1000 MT)"] * 3,
            "Country_Code": ["AR", "US", "US"],
            "Market_Year": ["2015", "2015", "2015"],
            "Calendar_Year": ["2020"] * 3,
            "Month": ["1"] * 3,
            "Value": ["10", "20", "30"],
        }
    )
    cw = pd.DataFrame({"psd_code": ["AR", "US"], "southern": [True, False]})
    out = h3.psd_extract(psd, cw).set_index("entity")
    assert out.loc["AR|15", "period"] == 2016 and out.loc["US|15", "period"] == 2015
    assert out.loc["US|56", "production_t"] == 30_000.0


def _synthetic_fdic(tmp_path, banks: int = 150, years: int = 6, disputed: int = 0):
    rng = np.random.default_rng(1)
    rows = [
        (c, 2015 + t, float(rng.integers(1_000, 100_000)))
        for c in range(1, banks + 1)
        for t in range(years)
    ]
    panel = pd.DataFrame(rows, columns=["cert", "year", "asset"])
    panel["dep"] = panel["asset"] * 0.8
    official = panel.rename(columns={"cert": "entity", "year": "period", "asset": "total_assets"})
    official = official[["entity", "period", "total_assets"]].copy()
    official.loc[official["entity"] <= disputed, "total_assets"] *= 2  # disputes
    official["entity"] = official["entity"].astype(str)
    official.to_csv(tmp_path / h3.FFIEC_FILE, index=False)
    return panel


def test_card_is_measured_on_sixty_ids_and_the_test_runs_on_the_rest(tmp_path):
    panel = _synthetic_fdic(tmp_path, disputed=30)
    st = l7.build_stage2("fdic_banks", panel, tmp_path)
    assert st.card["n_ids"] == 60 and st.scope["remaining_ids"] == 90
    assert not set(st.card["sample_ids"]) & {str(i) for i in st.ctx.clean}
    # the card counts exactly the disputed IDs it drew, and e is its Clopper-Pearson bound
    drawn = sum(int(i) <= 30 for i in st.card["sample_ids"])
    assert st.card["false_alarms"] == drawn
    assert st.ctx.spec.stated_source_error == pytest.approx(st.card["false_alarm_ucb"])
    assert st.card == l7.build_stage2("fdic_banks", panel, tmp_path).card


def test_out_of_scope_ids_are_dropped_before_the_card(tmp_path):
    panel = _synthetic_fdic(tmp_path)
    extra = panel[panel["cert"] <= 5].assign(cert=lambda d: d["cert"] + 10_000)
    st = l7.build_stage2("fdic_banks", pd.concat([panel, extra]), tmp_path)
    assert st.scope["panel_ids"] == 155 and st.scope["in_scope"] == 150


def test_a_stage2_unit_runs_every_arm_budget_and_rule(tmp_path, monkeypatch):
    monkeypatch.setattr(lf, "DESIGNS_PER_PANEL", 1)
    st = l7.build_stage2("fdic_banks", _synthetic_fdic(tmp_path), tmp_path)
    out = l7.run_stage2_unit(st, "split_20", 0)
    assert set(out["results"]) == {
        f"{a}|{b}|{r}" for a in l7.ARMS2 for b in l7.BUDGETS for r in l7.RULES
    }
    assert out["damaged"] > 0


def test_numeric_view_removes_every_name():
    frame = pd.DataFrame(
        {"ccn": ["a", "b"], "year": [1, 2], "state": ["x", "y"], "beds": [1.0, 2.0]}
    )
    view, key, tc = l7.numeric_view(frame, ["ccn"], "year")
    assert list(view.columns) == ["k1", "t", "x1"] and key == ["k1"] and tc == "t"


def test_stage1_arm_restores_validate_key(monkeypatch):
    seen = {}

    def fake_run_one(item):
        seen["kwargs"] = benchmark.validate_key.keywords
        return item[0], None, None

    monkeypatch.setattr(benchmark, "run_one", fake_run_one)
    l7.run_stage1("named", ((0, 0), {"id": "eicu_demo_labs"}, None, None, None))
    assert seen["kwargs"] == {"packs": ["hospital", "lab"]}
    assert benchmark.validate_key is l7.paneldx.validate_key


def _case(panel, expectation, status, reason=""):
    return {"dataset_id": panel, "expectation": expectation, "status": status, "reason": reason}


def test_gates_h1_to_h3_on_synthetic_cases():
    ok, bad = benchmark.KEY_CORRECT, benchmark.BROKEN_KEY
    cases = {
        "none": [_case("gss_panel_2010", bad, "pass")] * 10 + [_case("gss_panel_2010", ok, "pass")],
        "auto": [_case("gss_panel_2010", bad, "pass")] * 10 + [_case("gss_panel_2010", ok, "pass")],
        "named": [_case("gss_panel_2010", bad, "warn", l7.PACK_WARN)] * 10
        + [_case("gss_panel_2010", ok, "warn", l7.PACK_WARN)],
    }
    packs = {p: {"arms": {"named": {"key_rules_applied": []}}} for p in l7.NAMED}
    packs["gss_panel_2010"]["arms"]["named"]["key_rules_applied"] = ["education_hr.birth_year"]
    h2 = l7.gate_h2(cases, packs)
    assert h2["panels_with_a_rule"] == ["gss_panel_2010"] and h2["drop"] == 1.0 and h2["met"]
    h1 = l7.gate_h1(cases)
    assert h1["panels"]["named|gss_panel_2010"]["pack_warn"] == 1
    assert l7.report_h3(cases)["none"]["share"] == 0.0


def test_h4_flags_a_confident_wrong_suggestion():
    rec = {
        "suggestions": [],
        "numeric_view": {"suggestions": [], "auto": {"key_rules_applied": []}},
    }
    packs = {p: rec for p in l7.NAMED}
    assert l7.gate_h4(packs)["met"]
    packs = dict(
        packs, fdic_banks={**rec, "suggestions": [{"pack": "hospital", "confident": True}]}
    )
    assert l7.gate_h4(packs)["confident_wrong"] == {"fdic_banks": ["hospital"]}


def test_plan_is_fixed_and_refuses_without_the_flag():
    manifest = l7.load_manifest()
    protocol = l7.json.loads(benchmark.PROTOCOL.read_text())
    units, items = l7.plan_units(manifest, protocol)
    assert l7.plan_sha(units) == l7.plan_sha(l7.plan_units(manifest, protocol)[0])
    assert sum(u[0] == "stage2" for u in units) == 3 * (2 + 9 * 10)
    with pytest.raises(SystemExit):
        l7.main(["--data-dir", "x"])


def test_an_unusable_card_skips_the_fail_test_and_fails_g1(tmp_path, monkeypatch):
    # every official value disputed: the card's bound is far above one half
    panel = _synthetic_fdic(tmp_path, disputed=150)
    st = l7.build_stage2("fdic_banks", panel, tmp_path)
    assert not st.card["usable"]
    monkeypatch.setitem(l7._STATE, ("stage2", "fdic_banks"), st)
    out = l7.run_unit((7, ["stage2", "fdic_banks", "clean", 0], None))
    assert out["skipped"] == "card_unusable" and out["results"] == {}
    card = {"unit": ["card", "fdic_banks"], "card": st.card, "scope": st.scope, "clean_record": {}}
    merged = l7.merge_stage2([card, out] + [
        {"unit": ["card", p], "card": {**st.card, "usable": True}, "scope": {}, "clean_record": {}}
        for p in l7.STAGE2_PANELS if p != "fdic_banks"
    ])  # fmt: skip
    gates = l7.gates_stage2(merged)["fdic_banks"]
    assert not gates["G1"]["met"] and not gates["G2"]["evaluable"] and not gates["G2"]["met"]


def test_units_are_logged_as_they_finish_and_a_deadline_ends_the_shard(tmp_path, monkeypatch):
    monkeypatch.setattr(l7, "_init", lambda data_dir: None)
    monkeypatch.setattr(l7, "run_unit", lambda task: {"index": task[0], "unit": task[1]})
    tasks = [(i, ["packs", str(i)], None) for i in range(3)]
    log = tmp_path / "shard.partial.jsonl"
    assert [r["index"] for r in l7.run_tasks(tasks, tmp_path, 1, log)] == [0, 1, 2]
    assert len(log.read_text().splitlines()) == 3
    with pytest.raises(SystemExit, match="deadline reached: 0 of 3"):
        l7.run_tasks(tasks, tmp_path, 1, tmp_path / "late.jsonl", deadline=0.0)


# --- merge against the freeze (0.7.1, review item 8) ---------------------------


def _merge_case():
    units = [["stage1", "a", 0], ["stage1", "b", 1]]
    freeze = {
        "code_sha256": "c" * 64,
        "plan_sha256": l7.plan_sha(units),
        "bundle_files": {"a.csv": {"sha256": "1" * 64, "role": "panel"}},
    }
    env = {"paneldx_version": "0.7.0", "python": "3.13.1", "numpy": "2.1.3", "pandas": "2.3.3"}

    def shard(k, index):
        return {
            "shard": [k, 2],
            "code_sha256": freeze["code_sha256"],
            "plan_sha256": freeze["plan_sha256"],
            "bundle_files": dict(freeze["bundle_files"]),
            "environment": {**env, "platform": f"Linux-{k}"},
            "results": [{"index": index, "unit": units[index]}],
        }

    return units, freeze, [shard(1, 0), shard(2, 1)]


def test_merge_accepts_shards_that_match_the_freeze():
    units, freeze, shards = _merge_case()
    assert [r["index"] for r in l7.checked_results(shards, units, freeze)] == [0, 1]


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("code_sha256", "f" * 64, "ran code ffffffffffff"),
        ("bundle_files", {}, "read another bundle"),
        ("plan_sha256", "0" * 64, "ran another plan"),
    ],
)
def test_merge_refuses_a_shard_that_left_the_freeze(field, value, message):
    # Both shards agree with each other; agreeing is not enough.
    units, freeze, shards = _merge_case()
    for s in shards:
        s[field] = value
    with pytest.raises(SystemExit, match=message):
        l7.checked_results(shards, units, freeze)


def test_merge_refuses_shards_from_two_runtimes():
    units, freeze, shards = _merge_case()
    shards[1]["environment"]["pandas"] = "3.0.0"
    with pytest.raises(SystemExit, match="2 runtimes"):
        l7.checked_results(shards, units, freeze)
