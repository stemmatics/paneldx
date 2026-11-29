"""The locked final test's adapters, preparation and harness, on synthetic frames only.

Nothing here reads a held_out_2 panel or a second source: every frame is built
in the test, so the rule and the plumbing are checked without opening the split.
"""

import gzip
import io
import json
import zipfile

import numpy as np
import pandas as pd
import pytest

from scripts import prepare_heldout2 as prep
from validation import manifest as schema
from validation.harness import cases
from validation.harness import heldout2_sources as src
from validation.harness import locked_final as lf
from validation.harness.real_source_anchor import ORIGIN, Check

POP = (Check("population", "population", 0.03),)
PERIODS = np.arange(2000, 2008)


def official(entity_values: dict, periods=PERIODS) -> pd.DataFrame:
    rows = [(e, p, v) for e, vs in entity_values.items() for p, v in zip(periods, vs, strict=True)]
    frame = pd.DataFrame(rows, columns=["entity", "period", "population"])
    return frame.set_index(["entity", "period"]).sort_index()


# --------------------------------------------------------------------------
# the lookup: R2 window from the ID's own first period
# --------------------------------------------------------------------------


def rows(values, periods):
    return pd.DataFrame({"year": periods, "population": values})


def record(values, periods=PERIODS):
    return pd.DataFrame({"population": values}, index=pd.Index(periods, name="period"))


def test_an_id_that_starts_late_is_not_missing_its_early_periods():
    late = PERIODS[3:]
    res = src.lookup_from_first(rows([100.0] * 5, late), "year", record([100.0] * 8), POP, PERIODS)
    assert not res.not_one_entity
    assert res.compared_periods == 5


def test_an_id_that_stops_early_is_missing_periods():
    early = PERIODS[:4]
    res = src.lookup_from_first(rows([100.0] * 4, early), "year", record([100.0] * 8), POP, PERIODS)
    assert res.not_one_entity and res.clause == "missing_period"


def test_a_gap_inside_the_ids_span_is_missing_a_period():
    gappy = np.delete(PERIODS, 2)
    res = src.lookup_from_first(rows([100.0] * 7, gappy), "year", record([100.0] * 8), POP, PERIODS)
    assert res.clause == "missing_period"


def test_two_rows_in_one_period_is_not_one_entity():
    doubled = np.append(PERIODS, PERIODS[0])
    res = src.lookup_from_first(
        rows([100.0] * 9, doubled), "year", record([100.0] * 8), POP, PERIODS
    )
    assert res.clause == "duplicate_period"


def test_values_beyond_tolerance_are_not_one_entity_and_within_are():
    off = [100.0] * 7 + [103.1]
    near = [100.0] * 7 + [102.9]
    rec = record([100.0] * 8)
    assert src.lookup_from_first(rows(off, PERIODS), "year", rec, POP, PERIODS).clause == "value"
    assert not src.lookup_from_first(rows(near, PERIODS), "year", rec, POP, PERIODS).not_one_entity


def test_an_unresolved_id_is_not_one_entity():
    res = src.lookup_from_first(rows([1.0] * 8, PERIODS), "year", None, POP, PERIODS)
    assert res.clause == "unresolved"


def test_answer_all_uses_the_crosswalk_and_never_guesses():
    df = pd.DataFrame(
        {"c": ["A"] * 8 + ["B"] * 8, "year": np.tile(PERIODS, 2), "population": [5.0] * 16}
    )
    off = official({"X": [5.0] * 8})
    ans = src.answer_all_from_first(df, "c", "year", {"A": "X"}, off, POP)
    assert not ans["A"].not_one_entity
    assert ans["B"].clause == "unresolved"


# --------------------------------------------------------------------------
# crosswalks and official records
# --------------------------------------------------------------------------


def test_crosswalks_are_fixed_tables():
    assert src.crosswalk("imf_weo", ["UVK", "WBG", "FRA"]) == {
        "UVK": "XKX",
        "WBG": "PSE",
        "FRA": "FRA",
    }
    assert src.crosswalk("bea_state_income", ["Alaska", "Puerto Rico"]) == {"Alaska": "AK"}
    assert len(src.STATES) == 51 and len(src.FIPS_TO_USPS) == 51
    with pytest.raises(ValueError):
        src.crosswalk("guns", ["x"])


def wpp_extract_frame():
    rows = []
    for iso, base in (("FRA", 50_000.0), ("GGY", 60.0), ("JEY", 90.0)):
        for year in (2022, 2023, 2024):
            rows.append((iso, year, base))
    rows.append(("GGY", 2021, 60.0))  # Jersey missing in 2021: no Channel Islands total
    return pd.DataFrame(rows, columns=["iso3", "year", "pop_thousands"])


def test_wpp_keeps_estimates_only_and_converts_units():
    wdi = src.official_wpp(wpp_extract_frame(), "wdi_population")
    imf = src.official_wpp(wpp_extract_frame(), "imf_weo")
    assert wdi.loc[("FRA", 2023), "population"] == 50_000_000.0
    assert imf.loc[("FRA", 2023), "population"] == 50.0
    assert ("FRA", 2024) not in wdi.index  # 2024 on are projections


def test_the_channel_islands_are_guernsey_plus_jersey_where_both_exist():
    wdi = src.official_wpp(wpp_extract_frame(), "wdi_population")
    assert wdi.loc[("CHI", 2023), "population"] == 150_000.0
    assert ("CHI", 2021) not in wdi.index
    assert "CHI" not in src.official_wpp(wpp_extract_frame(), "imf_weo").index


def test_census_decade_tables_keep_july_estimates_only():
    text = (
        "Intercensal Estimates\n"
        "Data for 4/1/70 and 4/1/80 are census counts.\n"
        "Fip St    4/1/70      7/71      7/72\n"
        "  1 AL   1000000   1010000   1020000\n"
        " 56 WY    300000    301000    302000\n"
        "    US 200000000 201000000 202000000\n"
        "            7/78      7/79    4/1/80\n"
        "  1 AL   1080000   1085000   1090000\n"
    )
    t = src._decade_table(text)
    got = {(r.usps, r.year): r.population for r in t.itertuples()}
    assert got[("AL", 1971)] == 1010000 and got[("AL", 1978)] == 1080000
    assert ("AL", 1970) not in got and ("AL", 1980) not in got  # April census counts
    assert got[("WY", 1972)] == 302000


def test_census_1990s_files_sum_counties_to_states(tmp_path):
    path = tmp_path / "stch-icen1993.txt"
    path.write_text("93 01001 0 1 1 10\n93 01003 5 2 2 15\n93 56001 0 1 1 7\n")
    t = src._stch_year(path).set_index("fips")
    assert t.loc[1, "population"] == 25 and t.loc[56, "population"] == 7
    assert set(t["year"]) == {1993}


def test_census_wide_estimates_melt_to_long():
    wide = pd.DataFrame({"STATE": [1, 2], "POPESTIMATE2020": [10, 20], "POPESTIMATE2021": [11, 21]})
    long = src._wide_estimates(wide, range(2020, 2022))
    assert len(long) == 4
    assert long.set_index(["fips", "year"]).loc[(2, 2021), "population"] == 21


# --------------------------------------------------------------------------
# preparation, on synthetic raw files
# --------------------------------------------------------------------------


def write_wdi_raw(raw):
    classification = [
        {},
        [
            {"id": "AAA", "region": {"value": "Europe"}},
            {"id": "WLD", "region": {"value": "Aggregates"}},
        ],
    ]
    (raw / "wb_country_classification.json").write_text(json.dumps(classification))
    for name, value in (("wdi_SP.POP.TOTL.json", 5), ("wdi_NY.GDP.MKTP.CD.json", None)):
        rows = [
            {"countryiso3code": c, "date": str(y), "value": value}
            for c in ("AAA", "WLD")
            for y in (1990, 1991, 2023)
        ]
        (raw / name).write_text(json.dumps([{}, rows]))


def test_wdi_drops_aggregates_and_keeps_every_economy_year(tmp_path):
    write_wdi_raw(tmp_path)
    df = prep.prepare_wdi(tmp_path)
    assert list(df.columns) == ["country", "year", "population", "gdp_usd"]
    assert set(df["country"]) == {"AAA"}
    assert list(df["year"]) == [1990, 1991]  # 2023 is outside 1990-2022
    assert df["gdp_usd"].isna().all()  # kept although empty: the panel stays balanced


def test_imf_keeps_listed_economies_and_actual_years(tmp_path):
    (tmp_path / "imf_countries.json").write_text(json.dumps({"countries": {"AAA": {}, "BBB": {}}}))
    lp = {"AAA": {"1979": 1.0, "1980": 1.0, "2024": 2.0, "2025": 3.0}, "GRP": {"1990": 9.0}}
    gdp = {"AAA": {"1981": 4.0}, "BBB": {"1990": 5.0}}
    (tmp_path / "imf_LP.json").write_text(json.dumps({"values": {"LP": lp}}))
    (tmp_path / "imf_NGDPD.json").write_text(json.dumps({"values": {"NGDPD": gdp}}))
    df = prep.prepare_imf(tmp_path)
    assert set(df["country"]) == {"AAA"}  # BBB has no population; GRP is not a country
    assert list(df["year"]) == [1980, 1981, 2024]


def test_bea_keeps_the_51_states_and_strips_footnote_marks(tmp_path):
    years = list(range(1949, 2026))
    head = "GeoFIPS,GeoName,Region,TableName,LineCode,IndustryClassification,Description,Unit,"
    lines = [head + ",".join(map(str, years))]
    for fips, name in (('"00000"', "United States"), ('"02000"', "Alaska *"), ('"91000"', "X")):
        for line in (1, 2, 3):
            values = ["(NA)"] + [str(line * 10)] * (len(years) - 1)
            lines.append(f' {fips},"{name}",,SAINC1,{line},...,d,u,' + ",".join(values))
    lines.append('"Note: See the included footnote file."')
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(prep.BEA_MEMBER, "\n".join(lines) + "\n")
    (tmp_path / "SAINC.zip").write_bytes(buffer.getvalue())
    df = prep.prepare_bea(tmp_path)
    assert set(df["state"]) == {"Alaska"}
    assert df["year"].min() == 1950 and df["year"].max() == 2025
    assert list(df.columns) == ["state", "year", *prep.BEA_LINES.values()]
    assert (df["population"] == 20).all()


def test_csv_bytes_are_deterministic():
    df = pd.DataFrame({"k": ["b", "a"], "year": [1, 2], "v": [0.1, 2.0]})
    assert prep.csv_bytes(df) == prep.csv_bytes(df.copy())
    assert prep.csv_bytes(df).endswith(b"\n") and b"\r" not in prep.csv_bytes(df)


# --------------------------------------------------------------------------
# the locks
# --------------------------------------------------------------------------


def locked_dataset(**extra):
    return {"id": "locked", "role": "held_out_2", "file": "locked.csv", **extra}


def test_the_fetcher_refuses_the_locked_split_whatever_the_flags():
    for args in ((None, ["held_out_2"]), (["locked"], None)):
        with pytest.raises(schema.ManifestError, match="locked final test"):
            schema.select([locked_dataset()], *args, include_held_out=True, include_external=True)


def test_the_default_fetch_never_includes_the_locked_split():
    dev = {"id": "dev", "role": "development", "file": "dev.csv"}
    chosen = schema.select([dev, locked_dataset()], None, None, include_held_out=True)
    assert [d["id"] for d in chosen] == ["dev"]


def test_the_benchmark_refuses_the_locked_split_even_with_open_held_out():
    with pytest.raises(SystemExit, match="locked_final.py --open-held-out-2"):
        cases.refuse_gated([locked_dataset()], open_held_out=True)
    assert all("held_out_2" not in p["roles"] for p in cases.PROFILES.values())


def test_locked_final_refuses_without_its_flag(tmp_path):
    with pytest.raises(SystemExit, match="--open-held-out-2"):
        lf.main(["--data-dir", str(tmp_path), "--out", str(tmp_path)])
    with pytest.raises(SystemExit, match="--open-held-out-2"):
        lf.main(["--merge", "--out", str(tmp_path)])


def test_a_bundle_that_differs_from_its_record_is_refused(tmp_path):
    (tmp_path / "locked.csv").write_text("k,year\n")
    digest = schema.sha256_file(tmp_path / "locked.csv")
    files = {"locked.csv": {"sha256": digest, "bytes": 7}}
    files.update({s.official_file: {"sha256": digest, "bytes": 7} for s in src.SPECS.values()})
    (tmp_path / lf.BUNDLE_FILE).write_text(json.dumps({"files": files}))
    with pytest.raises(SystemExit, match="missing"):
        lf.verify_bundle(tmp_path, [locked_dataset(sha256=digest)])
    for spec in src.SPECS.values():
        (tmp_path / spec.official_file).write_text("k,year\n")
    lf.verify_bundle(tmp_path, [locked_dataset(sha256=digest)])  # consistent: accepted
    with pytest.raises(SystemExit, match="not the file registered"):
        lf.verify_bundle(tmp_path, [locked_dataset(sha256="0" * 64)])
    (tmp_path / "locked.csv").write_text("k,year\n1,2\n")
    with pytest.raises(SystemExit, match="does not match"):
        lf.verify_bundle(tmp_path, [locked_dataset(sha256=digest)])


# --------------------------------------------------------------------------
# the plan and its shards
# --------------------------------------------------------------------------


@pytest.mark.parametrize("n_units, shards", [(1440, 4), (1440, 5), (7, 3), (2, 4)])
def test_shards_are_disjoint_and_cover_the_plan(n_units, shards):
    seen = [i for k in range(1, shards + 1) for i in lf.shard_indices(n_units, k, shards)]
    assert sorted(seen) == list(range(n_units))


def test_a_shard_outside_its_count_is_refused():
    with pytest.raises(ValueError):
        lf.shard_indices(10, 0, 4)
    with pytest.raises(Exception, match="2/4"):
        lf.parse_shard("5/4")
    assert lf.parse_shard("2/4") == (2, 4)


def test_the_plan_holds_the_registered_panels_only():
    manifest = schema.load_manifest()
    protocol = json.loads(cases.PROTOCOL.read_text())
    units, items = lf.plan_units(manifest, protocol)
    panels = {u[1] for u in units}
    assert panels == {d["id"] for d in manifest["datasets"] if d["role"] == "held_out_2"}
    assert sum(u[0] == "stage2" for u in units) == 3 * (2 + 9 * len(lf.CORRUPTION_SEEDS))
    assert all((item is None) == (u[0] == "stage2") for u, item in zip(units, items, strict=True))
    assert lf.plan_sha(units) == lf.plan_sha(lf.plan_units(manifest, protocol)[0])


# --------------------------------------------------------------------------
# Stage 2 on a synthetic panel
# --------------------------------------------------------------------------

SPEC = src.SourceSpec(
    panel="synthetic",
    file="synthetic.csv",
    key="unit",
    time_column="year",
    checks=POP,
    official_file="none",
    stated_source_error=0.05,
    tolerance_basis="test",
    source_error_basis="test",
)


def synthetic_context(n=24, periods=10, disputed=("u00",)):
    rng = np.random.default_rng(7)
    level = np.exp(rng.uniform(10, 16, n))
    frames, truth = [], {}
    for i in range(n):
        path = level[i] * np.cumprod(1 + rng.normal(0.01, 0.01, periods))
        name = f"u{i:02d}"
        truth[name] = path * (1.5 if name in disputed else 1.0)
        frames.append(
            pd.DataFrame(
                {
                    "unit": name,
                    "year": 2000 + np.arange(periods),
                    "population": path,
                    "other": rng.normal(size=periods),
                }
            )
        )
    df = pd.concat(frames, ignore_index=True)
    off = official(truth, periods=2000 + np.arange(periods))
    return lf.make_context(SPEC, df, off, {u: u for u in truth})


@pytest.fixture
def small_grid(monkeypatch):
    monkeypatch.setattr(lf, "DESIGNS_PER_PANEL", 4)
    monkeypatch.setattr(lf, "CORRUPTION_SEEDS", (0, 1))
    monkeypatch.setattr(lf, "BUDGETS", (5, 12))


def test_the_clean_key_records_the_sources_disputes():
    ctx = synthetic_context()
    rec = lf.clean_record(ctx)
    assert rec["no_ids"] == ["u00"] and rec["clauses"] == {"value": 1}
    scores = lf.arm_scores(["u00", "u01"], {"u00": 0.2, "u01": 0.9}, ctx.disputed)
    assert scores["aligned"] == {"u00": 1.0, "u01": 0.0}
    assert scores["adversarial"]["u01"] == pytest.approx(0.1)
    assert scores["none"] is None


def test_rekey_labels_each_position_with_a_real_name():
    ctx = synthetic_context()
    df = lf.corrupt(ctx, "rekey", 1.0, 0)
    assert set(df["unit"]) <= set(ctx.base["unit"])
    assert (df["unit"] != df[ORIGIN]).any()


def test_a_stage2_unit_runs_every_arm_budget_and_path(small_grid):
    ctx = synthetic_context()
    out = lf.run_stage2_unit(ctx, "merge_20", 0)
    assert set(out["results"]) == {
        f"{a}|{b}|{p}" for a in lf.ARMS for b in lf.BUDGETS for p in lf.PATHS
    }
    shipped = out["results"]["paneldx|5|shipped"]
    assert shipped["designs"] == 4 and shipped["checks"] == 2 * lf.CHECK_AGAINST_SCORE


def test_draw_anchor_falls_back_to_uniform_when_the_budget_cannot_reach_a_fail():
    ids = [f"u{i:02d}" for i in range(24)]
    frame = pd.DataFrame({"unit": np.repeat(ids, 2), "year": np.tile([1, 2], 24)})
    answers = dict.fromkeys(ids, False)
    scores = {i: float(i == "u03") for i in ids}
    # 24 IDs at a stated 20% error: a fail needs more "no" answers than 3 lookups can give.
    out = lf.run_shipped(frame, "unit", "year", answers, scores, 3, 5, 100, 0.20)
    assert out["all_uniform"] == {"robust": 5, "independent": 0}
    assert out["fail"] == {"robust": 0, "independent": 0}


def unit_results(ctx, units):
    return [
        {
            "index": i,
            "unit": ["stage2", "synthetic", cell, seed],
            **lf.run_stage2_unit(ctx, cell, seed),
        }
        for i, (cell, seed) in units
    ]


def test_sharded_and_unsharded_stage2_merge_to_the_same_result(small_grid):
    plan = list(enumerate([("clean", 0), ("merge_20", 0), ("merge_20", 1), ("shuffle", 0)]))
    whole = unit_results(synthetic_context(), plan)
    whole[0]["clean_record"] = lf.clean_record(synthetic_context())
    # Two shards, each in a fresh context and in reverse order, then put back by index.
    shards = [unit_results(synthetic_context(), list(reversed(plan[k::2]))) for k in (0, 1)]
    pieces = sorted((r for s in shards for r in s), key=lambda r: r["index"])
    pieces[0]["clean_record"] = lf.clean_record(synthetic_context())
    merged_whole = lf.merge_stage2(whole)
    assert lf.merge_stage2(pieces) == merged_whole
    panel = merged_whole["panels"][0]
    assert panel["source_error"]["no"] == 1
    gates = lf.evaluate_gates(merged_whole, None)["panels"]["synthetic"]
    assert gates["G1_source_error"]["measured"] == pytest.approx(1 / 24)
    assert {c["arm"] for c in gates["G2_robust_clean_false_fail"]["cells"]} == set(lf.ARMS)


def test_merging_refuses_missing_or_foreign_units(tmp_path):
    units = [["stage2", "p", "clean", 0], ["stage2", "p", "merge_10", 0]]
    shard = {
        "shard": [1, 1],
        "plan_sha256": lf.plan_sha(units),
        "code_sha256": "c",
        "results": [{"index": 0, "unit": units[0]}],
    }
    with pytest.raises(SystemExit, match="covered 1 of 2"):
        lf.check_shards([shard], units)
    with pytest.raises(SystemExit, match="plan"):
        lf.check_shards([{**shard, "plan_sha256": "x"}], units)
    path = tmp_path / "shard-01-of-01.json.gz"
    with gzip.open(path, "wt") as handle:
        json.dump(shard, handle)
    assert lf.read_shards(tmp_path)[0]["shard"] == [1, 1]


# --------------------------------------------------------------------------
# the Kaggle kernels
# --------------------------------------------------------------------------


def test_kernels_are_private_offline_and_fill_every_marker():
    from scripts import make_heldout2_kernels as kernels

    meta = kernels.kernel_metadata("me", 2, 4, "me/code-abc", "me/bundle")
    assert meta["is_private"] is True and meta["enable_internet"] is False
    assert meta["dataset_sources"] == ["me/code-abc", "me/bundle"]
    script = kernels.render(2, 4, "me/code-abc", "me/bundle", 4)
    assert '"2/4"' in script and '"code-abc"' in script and '"bundle"' in script
    assert "__" + "SHARD__" not in script and "--open-held-out-2" in script
    compile(script, "run_shard.py", "exec")


def test_disputes_sharing_a_period_are_flagged_as_one_cause():
    ids = [f"u{i}" for i in range(6)]
    df = pd.DataFrame({"unit": np.repeat(ids, 8), "year": np.tile(PERIODS, 6), "population": 100.0})
    values = {i: [100.0] * 8 for i in ids}
    for i in ids[:3]:  # three IDs disputed in the same year, as a vintage change would
        values[i] = [100.0] * 7 + [120.0]
    ctx = lf.make_context(SPEC, df, official(values), {i: i for i in ids})
    rec = lf.clean_record(ctx)
    assert rec["value_periods"] == {i: [2007] for i in ids[:3]}
    assert rec["shared_period_disputes"] == {"2007": 3}
    assert lf.correlated_errors({"source_error": rec})["flagged"]


def test_the_fast_estimate_matches_estimate_when_nothing_was_targeted():
    from paneldx.active_anchor import design, estimate
    from validation.harness import real_source_anchor as rsa

    ids = [f"u{i:02d}" for i in range(40)]
    y = np.zeros(40, dtype=bool)
    y[:6] = True
    d = design(ids, None, budget=20, seed=3)
    assert not d.targeted.any()
    res = rsa.fast_estimate(d, y, 0.05)
    ref = estimate(d, {i: bool(v) for i, v in zip(ids, y, strict=True) if i in d.ask})
    assert ref.fail_p_value == res.fail_p["robust"]
