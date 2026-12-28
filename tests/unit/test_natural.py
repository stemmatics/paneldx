"""The natural-experiments harness and its preparation, on synthetic frames only.

Nothing here reads a registered panel: every frame is built in the test. The
registry file itself (cases.json: documentation, not data) is checked for
internal consistency.
"""

import argparse
import gzip
import json
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from paneldx import KeyValidationPolicy
from paneldx.keys import entity_key
from scripts import prepare_natural as prep
from validation.harness import natural as nat

PERIODS = list(range(2000, 2012))


def walk_panel(n_ids=30, periods=PERIODS, seed=0, recycled="R", at=2006):
    """Random-walk panel; ``recycled`` takes a stranger's history from ``at`` on."""
    rng = np.random.default_rng(seed)
    rows = []
    for i in range(n_ids):
        ident = recycled if i == 0 else f"E{i:02d}"
        level = rng.normal(100, 30)
        other = rng.normal(400, 30)
        for p in periods:
            level += rng.normal(0, 1)
            other += rng.normal(0, 1)
            value = other if (ident == recycled and p >= at) else level
            rows.append({"id": ident, "year": p, "x": value, "y": value * 0.5 + rng.normal(0, 1)})
    return pd.DataFrame(rows)


def registry(panel="toy"):
    return {
        "panels": {panel: {"file": "toy.csv", "sha256": "", "key": "id", "time": "year"}},
        "cases": [
            {
                "id": "toy-R",
                "panel": panel,
                "kind": "ticker_recycle",
                "ids": ["R"],
                "truth": "recycle",
                "changes": [{"date": "2006-01-01", "last_before": 2005, "first_after": 2006}],
            },
            {
                "id": "toy-late",
                "panel": panel,
                "kind": "territorial",
                "ids": ["E01"],
                "truth": "split",
                "changes": [{"date": "2030-01-01", "last_before": 2029, "first_after": 2030}],
            },
            {
                "id": "toy-recode",
                "panel": panel,
                "kind": "county_fips",
                "ids": ["E02", "E03"],
                "truth": "recode",
                "changes": [{"date": "2004-01-01", "last_before": 2003, "first_after": 2004}],
            },
        ],
        "controls": [
            {
                "id": "toy-shock",
                "panel": panel,
                "kind": "shock",
                "ids": ["E04"],
                "changes": [{"date": "2008-01-01", "last_before": 2007, "first_after": 2008}],
            }
        ],
    }


# --------------------------------------------------------------------------
# the plan
# --------------------------------------------------------------------------


def test_plan_units_are_fixed_and_shards_partition_them():
    units = nat.plan_units()
    assert units == nat.plan_units()
    stage1 = [u for u in units if u[0] == "stage1"]
    # shipped x 2 packs for every panel, unsampled x 2 packs for the sampled panel only
    assert len(stage1) == 2 * len(nat.PANELS) + 2 * len(nat.SAMPLED_PANELS)
    assert all(u[2] == "shipped" or u[1] in nat.SAMPLED_PANELS for u in stage1)
    covered = sorted(i for k in range(1, 5) for i in nat.shard_indices(len(units), k, 4))
    assert covered == list(range(len(units)))
    with pytest.raises(ValueError):
        nat.shard_indices(len(units), 5, 4)


def test_plan_sha_changes_with_the_units():
    units = nat.plan_units()
    assert nat.plan_sha(units) != nat.plan_sha(units[:-1])


def test_design_seeds_are_distinct_across_the_grid():
    seeds = {
        nat.design_seed(p, b, e, k)
        for p in nat.PANELS
        for b in nat.BUDGETS
        for e in nat.SOURCE_ERRORS
        for k in range(nat.DESIGNS)
    }
    assert len(seeds) == len(nat.PANELS) * len(nat.BUDGETS) * len(nat.SOURCE_ERRORS) * nat.DESIGNS


def test_refuses_without_the_open_flag():
    with pytest.raises(SystemExit, match="--open-natural"):
        nat.main(["--data-dir", "nowhere"])


def test_plan_only_reads_no_data(capsys):
    assert nat.main(["--plan-only", "--shards", "4"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["units"] == len(nat.plan_units())


def test_parse_shard():
    assert nat.parse_shard("2/4") == (2, 4)
    for bad in ("0/4", "5/4", "x/4", "2"):
        with pytest.raises(argparse.ArgumentTypeError):
            nat.parse_shard(bad)


# --------------------------------------------------------------------------
# the bundle check
# --------------------------------------------------------------------------


def _bundle(tmp_path, content=b"id,year\nA,1\n"):
    (tmp_path / "toy.csv").write_bytes(content)
    files = {"toy.csv": {"sha256": prep.sha256_bytes(content), "bytes": len(content)}}
    (tmp_path / "bundle.json").write_text(json.dumps({"files": files}))
    reg = registry()
    reg["panels"]["toy"]["sha256"] = prep.sha256_bytes(content)
    return reg


def test_verify_bundle_accepts_a_matching_directory(tmp_path):
    reg = _bundle(tmp_path)
    assert "toy.csv" in nat.verify_bundle(tmp_path, reg)["files"]


def test_verify_bundle_refuses_a_changed_file(tmp_path):
    reg = _bundle(tmp_path)
    (tmp_path / "toy.csv").write_bytes(b"id,year\nB,1\n")
    with pytest.raises(SystemExit, match="does not match"):
        nat.verify_bundle(tmp_path, reg)


def test_verify_bundle_refuses_a_file_other_than_the_registered_one(tmp_path):
    reg = _bundle(tmp_path)
    reg["panels"]["toy"]["sha256"] = "0" * 64
    with pytest.raises(SystemExit, match="not the file registered"):
        nat.verify_bundle(tmp_path, reg)


def test_verify_bundle_refuses_a_directory_without_bundle_json(tmp_path):
    with pytest.raises(SystemExit, match="bundle.json"):
        nat.verify_bundle(tmp_path, registry())


def test_read_panel_keeps_text_keys(tmp_path):
    (tmp_path / "toy.csv").write_text("id,year,x\nNA,2000,1\n08001,2000,\n")
    frame = nat.read_panel(tmp_path, {"file": "toy.csv", "key": "id"})
    assert frame["id"].tolist() == ["NA", "08001"]
    assert frame["x"].isna().tolist() == [False, True]


# --------------------------------------------------------------------------
# the official-record lookup and the windows
# --------------------------------------------------------------------------


def test_official_answers_only_for_primary_changes_inside_the_span():
    frame = walk_panel()
    answers = nat.official_answers(frame, "id", "year", registry(), "toy")
    assert answers["R"] is True
    assert answers["E01"] is False  # change after the panel ends
    assert answers["E02"] is False and answers["E03"] is False  # recode: one entity each
    assert answers["E04"] is False  # control
    assert sum(answers.values()) == 1


def test_official_answers_need_rows_on_both_sides():
    frame = walk_panel()
    frame = frame[~((frame["id"] == "R") & (frame["year"] >= 2006))]
    assert nat.official_answers(frame, "id", "year", registry(), "toy")["R"] is False


def test_at_change_window_with_slack():
    axis = np.array(PERIODS)
    change = [{"last_before": 2005, "first_after": 2006}]
    assert nat.at_change((2005, 2006), change, axis)
    assert nat.at_change((2004, 2005), change, axis)  # one period of slack
    assert nat.at_change((2006, 2007), change, axis)
    assert not nat.at_change((2002, 2003), change, axis)
    assert not nat.at_change(None, change, axis)


def test_at_change_handles_periods_missing_from_the_axis():
    axis = np.array([201801, 201802, 201806, 201807])
    change = [{"last_before": 201803, "first_after": 201805}]
    assert nat.at_change((201802, 201806), change, axis)


# --------------------------------------------------------------------------
# Stage 1 plumbing
# --------------------------------------------------------------------------


def test_split_pairs_are_mapped_back_to_ids_and_periods():
    frame = walk_panel(n_ids=4)
    codes = entity_key(frame.dropna(subset=["id", "year"]).reset_index(drop=True), ["id"])
    code_of = dict(zip(frame["id"], codes, strict=True))
    report = SimpleNamespace(
        split=SimpleNamespace(pairs=[(code_of["E01"], code_of["E02"], 3)]),
        sample=SimpleNamespace(periods=0, windows=[]),
    )
    pairs = nat.split_pairs_labelled(frame, "id", "year", report, KeyValidationPolicy())
    assert pairs == [("E01", "E02", 2003)]


def test_split_pairs_follow_the_sampled_windows():
    frame = walk_panel(n_ids=4)
    codes = entity_key(frame, ["id"])
    code_of = dict(zip(frame["id"], codes, strict=True))
    report = SimpleNamespace(
        split=SimpleNamespace(pairs=[(code_of["E01"], code_of["E02"], 2)]),
        sample=SimpleNamespace(periods=6, windows=[(0, 2), (8, 10)]),
    )
    pairs = nat.split_pairs_labelled(frame, "id", "year", report, KeyValidationPolicy())
    assert pairs == [("E01", "E02", 2002)]
    report.split.pairs = [(code_of["E01"], code_of["E02"], 3)]
    assert (
        nat.split_pairs_labelled(frame, "id", "year", report, KeyValidationPolicy())[0][2] == 2008
    )


def test_score_ids_reads_flags_split_pairs_and_queue():
    reg = registry()
    registered = nat.registered_ids(reg, "toy")
    report = SimpleNamespace(
        contamination=SimpleNamespace(stranger_probability={"R": 0.9, "E04": 0.2})
    )
    axis = np.array(PERIODS)
    split_pairs = [("E02", "E03", 2003), ("E04", "E09", 2001)]
    queue = {"R": (2005, 2006), "E04": (2001, 2002)}
    out = nat.score_ids(registered, report, split_pairs, queue, axis)
    assert out["R"]["flagged"] and out["R"]["queued_at_change"]
    assert out["E02"]["split_pairs_at_change"] == [["E02", "E03", 2003]]
    assert not out["E04"]["flagged"] and out["E04"]["queued"]
    assert not out["E04"]["queued_at_change"] and out["E04"]["split_pairs_any"]


def test_id_outcome_tiers():
    score = {"flagged": True, "split_pairs_at_change": [], "queued_at_change": False}
    score["split_pairs_any"] = []
    assert nat.id_outcome(score, {"status": "fail", "reason": "entity_discontinuity"})["caught"]
    warn = nat.id_outcome(score, {"status": "warn", "reason": "persistence_only"})
    assert warn["named"] and not warn["caught"]
    unflagged = {**score, "flagged": False}
    assert not nat.id_outcome(unflagged, {"status": "fail", "reason": "x"})["named"]


def test_stage1_unit_on_a_synthetic_panel():
    frame = walk_panel()
    out = nat.run_stage1_unit(
        frame, registry()["panels"]["toy"], registry(), "toy", "shipped", "none"
    )
    assert set(out["ids"]) == {"R", "E01", "E02", "E03", "E04"}
    assert out["report"]["status"] in ("pass", "warn", "fail", "inconclusive")
    assert all(isinstance(v["flagged"], bool) for v in out["ids"].values())
    assert len(out["review_queue"]) <= nat.REVIEW_N
    json.dumps(out, default=nat._plain)


def test_domain_unit_is_skipped_without_a_pack(monkeypatch):
    monkeypatch.setattr(nat, "pack_kwargs", lambda panel: None)
    out = nat.run_stage1_unit(
        walk_panel(), {"key": "id", "time": "year"}, registry(), "toy", "shipped", "domain"
    )
    assert "skipped" in out


def test_pack_hook_passes_declared_arguments(monkeypatch):
    seen = {}

    def fake_validate(frame, key, time_col, policy, **kwargs):
        seen.update(kwargs)
        raise RuntimeError("stop")

    monkeypatch.setattr(nat, "pack_kwargs", lambda panel: {"invariant_cols": ["y"]})
    monkeypatch.setattr(nat, "validate_key", fake_validate)
    with pytest.raises(RuntimeError):
        nat.run_stage1_unit(
            walk_panel(), {"key": "id", "time": "year"}, registry(), "toy", "shipped", "domain"
        )
    assert seen == {"invariant_cols": ["y"]}


# --------------------------------------------------------------------------
# Stage 2 plumbing
# --------------------------------------------------------------------------


def test_stage2_unit_on_a_synthetic_panel(monkeypatch):
    monkeypatch.setattr(nat, "DESIGNS", 3)
    monkeypatch.setattr(nat, "PANELS", ("toy",))
    frame = walk_panel()
    spec = {"key": "id", "time": "year"}
    out = nat.run_stage2_unit(frame, spec, registry(), "toy", "none", 0.05)
    assert out["population"] == 30 and out["not_one_entity"] == ["R"]
    row = out["results"]["30|robust"]
    assert row["designs"] == 3 and 0 <= row["fail"] <= 3
    assert row["first_design"]["verdict"] in ("fail", "verified", "inconclusive")
    assert set(row["first_design"]["said_not_one"]) <= {"R"}


def test_two_rows_each_keeps_the_anchor_population():
    frame = walk_panel()
    frame = frame[~((frame["id"] == "E05") & (frame["year"] > 2000))]
    mini = nat.two_rows_each(frame, "id", "year")
    assert mini.groupby("id").size().max() == 2
    assert (mini["id"] == "E05").sum() == 1


# --------------------------------------------------------------------------
# merging
# --------------------------------------------------------------------------


def _shard(units, indices, k, n, code="c"):
    return {
        "shard": [k, n],
        "plan_sha256": nat.plan_sha(units),
        "code_sha256": code,
        "results": [{"index": i, "unit": units[i]} for i in indices],
    }


def test_check_shards_accepts_a_complete_set_and_refuses_gaps_or_mixed_code():
    units = nat.plan_units()
    shards = [_shard(units, nat.shard_indices(len(units), k, 2), k, 2) for k in (1, 2)]
    assert [r["index"] for r in nat.check_shards(shards, units)] == list(range(len(units)))
    with pytest.raises(SystemExit, match="units covered"):
        nat.check_shards(shards[:1], units)
    shards[1]["code_sha256"] = "other"
    with pytest.raises(SystemExit, match="different code"):
        nat.check_shards(shards, units)


def test_read_shards_and_outcomes(tmp_path):
    reg = registry()
    result = {
        "index": 0,
        "unit": ["stage1", "toy", "shipped", "none"],
        "report": {"status": "warn", "reason": "partial_discontinuity"},
        "ids": {
            "R": {"entry": "toy-R", "flagged": True, "split_pairs_at_change": [],
                  "queued_at_change": True, "split_pairs_any": []},
            "E04": {"entry": "toy-shock", "flagged": False, "split_pairs_at_change": [],
                    "queued_at_change": False, "split_pairs_any": []},
        },
    }  # fmt: skip
    with gzip.open(tmp_path / "shard-01-of-01.json.gz", "wt") as handle:
        json.dump({"results": [result]}, handle)
    assert len(nat.read_shards(tmp_path)) == 1
    outcomes = nat.stage1_outcomes([result], reg)
    assert outcomes["toy-R"]["shipped|none"]["caught"]
    assert not outcomes["toy-shock"]["shipped|none"]["named"]
    summary = nat.summarise(outcomes, [], reg, "shipped|none")
    assert summary["primary"] == 2 and summary["primary_caught"] == 1
    assert summary["control_false_alarms_named"] == 0
    table = nat.case_table(reg, outcomes, "shipped|none")
    assert "toy-R" in table and "toy-shock" in table


# --------------------------------------------------------------------------
# preparation helpers (no network)
# --------------------------------------------------------------------------


def test_months_and_csv_bytes_are_deterministic():
    assert prep.months((2018, 11), (2019, 2)) == [(2018, 11), (2018, 12), (2019, 1), (2019, 2)]
    frame = pd.DataFrame({"a": ["x", "y"], "b": [0.1, np.nan]})
    assert prep.csv_bytes(frame) == prep.csv_bytes(frame.copy())
    assert prep.csv_bytes(frame).decode().splitlines() == ["a,b", "x,0.1", "y,"]


def test_finra_file_parser_drops_trailer_lines(tmp_path):
    path = tmp_path / "CNMSshvol20220601.txt"
    path.write_text(
        "Date|Symbol|ShortVolume|ShortExemptVolume|TotalVolume|Market\n"
        "20220601|NA|10|0|20|Q,N\n20220601|ABC|5|1|9|Q\n3\n"
    )
    frame = prep._finra_file(path)
    assert frame["symbol"].tolist() == ["NA", "ABC"]
    assert frame["month"].tolist() == [202206, 202206]


def test_qcew_year_keeps_counties_and_hides_undisclosed(tmp_path):
    path = tmp_path / "q.csv"
    path.write_text(
        "area_fips,agglvl_code,year,disclosure_code,area_title,annual_avg_estabs_count,"
        "annual_avg_emplvl,total_annual_wages,annual_avg_wkly_wage,avg_annual_pay\n"
        "08001,70,2001,,Adams,1,2,3,4,5\n08999,70,2001,,Unknown,1,2,3,4,5\n"
        "08013,70,2001,N,Boulder,0,0,0,0,0\nUS000,10,2001,,US,1,2,3,4,5\n"
    )
    frame = prep._qcew_year(path)
    assert frame["area_fips"].tolist() == ["08001", "08013"]
    assert frame.loc[1, ["estabs", "employment"]].isna().all()


# --------------------------------------------------------------------------
# the registry (documentation, not data)
# --------------------------------------------------------------------------


def test_registry_is_internally_consistent():
    if not nat.CASES_FILE.exists():
        pytest.skip("cases.json not yet registered")
    reg = nat.load_cases()
    assert set(reg["panels"]) == set(nat.PANELS)
    seen: dict = {}
    for group in ("cases", "controls"):
        for entry in reg[group]:
            assert entry["panel"] in reg["panels"]
            assert entry["ids"] and entry["changes"]
            for change in entry["changes"]:
                assert change["last_before"] < change["first_after"]
            for ident in entry["ids"]:
                assert (entry["panel"], ident) not in seen, ident
                seen[(entry["panel"], ident)] = entry["id"]
    labels = reg["truth_labels"]
    assert all(c["truth"] in labels["primary"] + labels["secondary"] for c in reg["cases"])
    assert all(c["kind"] in labels["control_kinds"] for c in reg["controls"])
    primary_kinds = {c["kind"] for c in reg["cases"] if c["truth"] in labels["primary"]}
    assert len(primary_kinds) >= 4


def test_kernel_folders_run_the_natural_harness(tmp_path):
    from scripts import make_natural_kernels as kernels

    assert (
        kernels.main(
            [
                "--user",
                "u",
                "--code-dataset",
                "u/code",
                "--data-dataset",
                "u/bundle",
                "--out",
                str(tmp_path),
            ]
        )
        == 0
    )
    script = (tmp_path / "shard-2-of-4" / "run_shard.py").read_text()
    assert (
        '"2/4"' in script and "validation.harness.natural" in script and "--open-natural" in script
    )
    meta = json.loads((tmp_path / "shard-2-of-4" / "kernel-metadata.json").read_text())
    assert meta["id"] == "u/paneldx-natural-shard-2-of-4" and meta["is_private"]
    assert not meta["enable_internet"]


def test_cached_anchor_helpers_draw_and_score_exactly_as_shipped():
    from paneldx import anchor as anchor_module
    from paneldx.anchor import draw_anchor

    frame = nat.two_rows_each(walk_panel(n_ids=60), "id", "year")
    answers = {f"E{i:02d}": i % 7 == 0 for i in range(1, 60)} | {"R": True}
    scores = {i: (0.9 if v else 0.1) for i, v in answers.items()}

    def draws():
        out = []
        for seed in range(5):
            for kwargs in ({}, {"scores": scores}, {"independent_errors": True}):
                a = draw_anchor(
                    frame, "id", "year", budget=10, seed=seed, source_error=0.01, **kwargs
                )
                r = a.with_answers({i: answers[i] for i in a.to_ask}).score()
                out.append((a.to_ask, a.design.uniform_share, r.verdict, r.fail_p_value))
        return out

    plain = draws()
    with nat.cached_anchor_helpers():
        cached = draws()
    assert cached == plain
    assert anchor_module.population.__name__ == "population"  # restored afterwards


def _launcher(tmp_path, code="paneldx-code-abc", data="paneldx-natural-bundle"):
    from scripts import make_natural_kernels as kernels

    namespace: dict = {"__name__": "launcher"}
    exec(kernels.render(1, 4, f"u/{code}", f"u/{data}", 4), namespace)
    namespace["INPUT"] = tmp_path
    return namespace


def test_launcher_finds_unpacked_code_and_a_nested_bundle_anywhere(tmp_path):
    repo = tmp_path / "datasets" / "u" / "paneldx-code-abc" / "paneldx-abc"
    (repo / "validation" / "harness").mkdir(parents=True)
    (repo / "validation" / "harness" / "natural.py").write_text("")
    bundle = tmp_path / "datasets" / "u" / "paneldx-natural-bundle" / "natural_bundle"
    bundle.mkdir(parents=True)
    (bundle / "bundle.json").write_text("{}")
    launcher = _launcher(tmp_path)
    assert launcher["code_root"]() == repo
    assert launcher["data_dir"]() == bundle


def test_launcher_extracts_a_code_zip_that_was_not_unpacked(tmp_path):
    import zipfile

    folder = tmp_path / "paneldx-code-abc"
    folder.mkdir()
    with zipfile.ZipFile(folder / "paneldx-code-abc.zip", "w") as archive:
        archive.writestr("validation/harness/natural.py", "")
    root = _launcher(tmp_path)["code_root"]()
    assert (root / "validation" / "harness" / "natural.py").exists()


# --------------------------------------------------------------------------
# Amendment A1: the pack hook is bound, the freeze record is checked
# --------------------------------------------------------------------------


def test_every_domain_kind_is_bound_to_a_shipped_pack_or_to_none():
    """The hook used to find no `validate_key_kwargs`, so every pack arm was skipped."""
    from paneldx.packs import PACKS

    binding = nat.pack_binding()
    assert set(binding) == set(nat.DOMAIN_PACKS)
    for kwargs in binding.values():
        assert kwargs is None or kwargs["packs"] in PACKS
    assert sum(kwargs is not None for kwargs in binding.values()) == 3


def test_an_unknown_pack_name_is_an_error():
    from paneldx.packs import validate_key_kwargs

    with pytest.raises(ValueError, match="no domain pack or panel kind"):
        validate_key_kwargs("no_such_kind")
    assert validate_key_kwargs("hospital") == {"packs": "hospital"}


def test_the_runner_refuses_without_a_matching_freeze_record(tmp_path):
    missing = tmp_path / "freeze.json"
    with pytest.raises(SystemExit, match="is missing"):
        nat.check_freeze(missing)

    good = {
        "release_commit": "abc1234",
        "code_sha256": nat.code_sha256(),
        "pack_binding": nat.pack_binding(),
    }
    missing.write_text(json.dumps(good))
    assert nat.check_freeze(missing) == good

    for field, value in (("code_sha256", "0" * 64), ("pack_binding", {}), ("release_commit", "")):
        missing.write_text(json.dumps(good | {field: value}))
        with pytest.raises(SystemExit, match="refusing to run against this freeze record"):
            nat.check_freeze(missing)
