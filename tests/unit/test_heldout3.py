"""The locks on `held_out_3`, the 0.7.0 locked split (protocol 3.34.0).

Nothing here reads a held_out_3 panel, raw file or second source. Every frame
and file is built in the test; the registered manifest and the exclusion list
are read only for their ids, families and digests.
"""

import json

import pandas as pd
import pytest

from scripts import check_validation_setup as setup
from scripts import prepare_heldout3 as prep
from validation import llm_training_guard as guard
from validation import manifest as schema
from validation.harness import cases
from validation.harness import locked_final as lf
from validation.harness import real_source_anchor as rsa

EXCLUSION = schema.ROOT / "validation" / "held_out_3" / "llm_training_exclusion.json"
LOCKED_DIGEST = "ab" * 32


def locked_dataset(**extra):
    return {
        "id": "locked3",
        "role": "held_out_3",
        "family_id": "locked_family",
        "file": "locked3.csv",
        "sha256": LOCKED_DIGEST,
        **extra,
    }


def registered():
    return [d for d in schema.load_manifest()["datasets"] if d["role"] == "held_out_3"]


@pytest.fixture
def locked_bytes(monkeypatch, tmp_path):
    """A file whose digest every loader is told is a held_out_3 panel."""
    path = tmp_path / "anything.csv"
    path.write_text("unit,year,x\na,2000,1\na,2001,2\n")
    digests = frozenset({schema.sha256_file(path)})
    for module in (cases, lf, rsa):
        monkeypatch.setattr(module, "held_out_3_digests", lambda d=digests: d)
    return path


# --------------------------------------------------------------------------
# the fetcher and the manifest
# --------------------------------------------------------------------------


def test_the_fetcher_refuses_held_out_3_whatever_the_flags():
    for ids, roles in ((None, ["held_out_3"]), (["locked3"], None)):
        with pytest.raises(schema.ManifestError, match="held_out_3"):
            schema.select(
                [locked_dataset()],
                ids,
                roles,
                include_held_out=True,
                include_external=True,
                include_large=True,
            )


def test_the_default_fetch_never_includes_held_out_3():
    dev = {"id": "dev", "role": "development", "file": "dev.csv"}
    chosen = schema.select([dev, locked_dataset()], None, None, include_held_out=True)
    assert [d["id"] for d in chosen] == ["dev"]


def test_a_held_out_3_entry_must_say_what_it_is_excluded_from():
    where = "dataset 0 (locked3)"
    problems = schema._check_held_out_3(locked_dataset(), where)
    assert problems and "llm_training" in problems[0] and "prevalence_study" in problems[0]
    ok = locked_dataset(excluded_from=["llm_training", "prevalence_study"])
    assert schema._check_held_out_3(ok, where) == []
    assert schema._check_held_out_3({"role": "development"}, where) == []


def test_locked_digests_cover_panels_raw_inputs_and_second_sources():
    entry = locked_dataset(
        raw_inputs=[{"sha256": "cd" * 32}], second_source_inputs=[{"sha256": "ef" * 32}]
    )
    other = {"role": "development", "sha256": "01" * 32}
    digests = schema.locked_digests({"datasets": [entry, other]}, schema.HELD_OUT_3_ROLES)
    assert digests == {LOCKED_DIGEST, "cd" * 32, "ef" * 32}


# --------------------------------------------------------------------------
# the benchmark, the 0.6.0 locked runner and the real-source harness
# --------------------------------------------------------------------------


def test_the_benchmark_refuses_held_out_3_even_with_open_held_out():
    with pytest.raises(SystemExit, match="held_out_3"):
        cases.refuse_gated([locked_dataset()], open_held_out=True)
    assert all(not set(p["roles"]) & schema.LOCKED_ROLES for p in cases.PROFILES.values())


def test_the_benchmark_will_not_plan_or_load_a_held_out_3_panel(tmp_path):
    with pytest.raises(SystemExit, match="held_out_3"):
        cases.work_plan([locked_dataset()], {}, cases.PROFILES["smoke"])
    with pytest.raises(SystemExit, match="held_out_3"):
        cases.load_panel(locked_dataset(), tmp_path)


def test_the_benchmark_refuses_held_out_3_bytes_under_any_name(locked_bytes):
    disguised = {"id": "dev", "role": "development", "file": locked_bytes.name, "sha256": "0" * 64}
    with pytest.raises(SystemExit, match="held_out_3"):
        cases.load_panel(disguised, locked_bytes.parent)


def test_the_0_6_0_locked_runner_refuses_held_out_3():
    with pytest.raises(SystemExit, match="held_out_3"):
        lf.refuse_held_out_3([locked_dataset()])
    registered_digest = registered()[0]["sha256"]
    relabelled = locked_dataset(role="held_out_2", sha256=registered_digest)
    with pytest.raises(SystemExit, match="held_out_3"):
        lf.held_out_2_datasets({"datasets": [relabelled]})


def test_the_0_6_0_locked_runner_refuses_a_bundle_holding_held_out_3_bytes(locked_bytes):
    bundle = {"files": {locked_bytes.name: {"sha256": schema.sha256_file(locked_bytes)}}}
    (locked_bytes.parent / lf.BUNDLE_FILE).write_text(json.dumps(bundle))
    with pytest.raises(SystemExit, match="held_out_3"):
        lf.verify_bundle(locked_bytes.parent, [])


def test_the_real_source_harness_refuses_held_out_3_by_bytes(locked_bytes):
    panel = rsa.Panel("produc", locked_bytes.name, "unit", "year", (), ())
    with pytest.raises(SystemExit, match="held_out_3"):
        rsa.load_panel(panel, locked_bytes.parent)


def test_the_real_source_harness_refuses_held_out_3_by_name(tmp_path):
    names = [d["id"] for d in registered()]
    assert names, "held_out_3 is registered"
    (tmp_path / "x.csv").write_text("unit,year\na,2000\n")
    panel = rsa.Panel(names[0], "x.csv", "unit", "year", (), ())
    with pytest.raises(SystemExit, match="held_out_3"):
        rsa.load_panel(panel, tmp_path)


# --------------------------------------------------------------------------
# LLM training data
# --------------------------------------------------------------------------


def exclusions(**extra):
    found = {"ids": set(), "families": set(), "sha256": set(), "rows": set()}
    found.update(extra)
    return found


def test_training_data_refuses_the_role_listed_ids_families_and_digests():
    with pytest.raises(SystemExit, match="locked3"):
        guard.refuse_datasets([locked_dataset()], exclusions())
    dev = {"id": "dev", "role": "development", "family_id": "fam", "sha256": "0" * 64}
    guard.refuse_datasets([dev], exclusions())
    for found in (
        exclusions(ids={"dev"}),
        exclusions(families={"fam"}),
        exclusions(sha256={"0" * 64}),
    ):
        with pytest.raises(guard.TrainingLeak):
            guard.refuse_datasets([dev], found)


def test_training_data_refuses_a_listed_file_by_its_bytes(tmp_path):
    path = tmp_path / "f.csv"
    path.write_text("a,b,c\n1,2,3\n")
    guard.refuse_file(path, exclusions())
    with pytest.raises(guard.TrainingLeak):
        guard.refuse_file(path, exclusions(sha256={schema.sha256_file(path)}))


def test_row_fingerprints_survive_renaming_reordering_and_formatting(tmp_path):
    frame = pd.DataFrame(
        {"unit": ["Alpha Bank", "Beta Bank"], "year": [2001, 2002], "assets": [1500.0, 2.5]}
    )
    moved = frame[["assets", "unit", "year"]].rename(columns=str.upper)
    moved["ASSETS"] = moved["ASSETS"].map(lambda v: f" {v:,} ")
    moved["UNIT"] = moved["UNIT"].str.upper()
    assert guard.row_hashes(frame) == guard.row_hashes(moved)
    path = tmp_path / "listed.csv"
    frame.to_csv(path, index=True)  # an index column is dropped, not hashed
    entry = guard.fingerprint(path)
    assert set(entry["row_hashes"]) == guard.row_hashes(frame)
    assert entry["column_set_sha256"] == guard.column_set_sha256(["Unit", "YEAR", "assets"])
    with pytest.raises(guard.TrainingLeak, match="2 of its rows"):
        guard.refuse_frame(moved, exclusions(rows=set(entry["row_hashes"])))


def test_thin_rows_get_no_fingerprint():
    assert guard.row_hash(["a", "b"]) is None
    assert guard.row_hash(["a", "b", "c"]) is None  # under 10 characters
    assert guard.row_hash(["alpha", "beta", "gamma"]) is not None
    assert guard.row_hash(["1,500", "x" * 10, "na"]) == guard.row_hash(["1500", "X" * 10])


def test_the_exclusion_list_covers_every_registered_held_out_3_panel():
    data = json.loads(EXCLUSION.read_text())
    assert data["schema"] == guard.SCHEMA
    listed = {d["id"]: d for d in data["datasets"]}
    for dataset in registered():
        entry = listed[dataset["id"]]
        assert entry["family_id"] == dataset["family_id"]
        assert dataset["family_id"] in data["family_ids"]
        digests = {f["sha256"] for f in entry["files"]}
        assert dataset["sha256"] in digests
        assert {r["sha256"] for r in dataset["raw_inputs"]} <= digests
        panel = next(f for f in entry["files"] if f["sha256"] == dataset["sha256"])
        assert len(panel["row_hashes"]) == guard.SKETCH_SIZE
    found = guard.load_exclusions([EXCLUSION])
    with pytest.raises(guard.TrainingLeak):
        guard.refuse_datasets(registered(), found)


# --------------------------------------------------------------------------
# the registration itself
# --------------------------------------------------------------------------


def test_held_out_3_families_are_new_and_each_entry_is_complete():
    manifest = schema.load_manifest()
    others = {d["family_id"] for d in manifest["datasets"] if d["role"] != "held_out_3"}
    excluded = {c["family_id"] for c in manifest["excluded_candidates"]}
    for dataset in registered():
        assert dataset["family_id"] not in others | excluded
        assert set(schema.HELD_OUT_3_EXCLUSIONS) <= set(dataset["excluded_from"])
        assert dataset["domain"] and dataset["universe"]
        assert dataset["raw_inputs"] and all(r["sha256"] for r in dataset["raw_inputs"])


def test_the_setup_check_exempts_held_out_3_until_its_split_is_named():
    dataset = {"role": "held_out_3"}
    assert setup._awaiting_its_amendment(dataset, {"splits": {}})
    assert not setup._awaiting_its_amendment(dataset, {"splits": {"held_out_3": []}})


# --------------------------------------------------------------------------
# preparation helpers, on synthetic frames
# --------------------------------------------------------------------------


def test_prepared_panels_are_sorted_unique_and_shaped_by_compound_keys():
    df = pd.DataFrame(
        {"area": [2, 1, 1, 1], "item": [5, 5, 5, 6], "year": [2001, 2001, 2000, 2000], "v": 1.5}
    )
    out = prep._finish(df, ["area", "item"], "year", ["v"])
    assert out[["area", "item", "year"]].values.tolist() == [
        [1, 5, 2000],
        [1, 5, 2001],
        [1, 6, 2000],
        [2, 5, 2001],
    ]
    shape = prep.shape_of(out, ["area", "item"], "year")
    assert (shape["entities"], shape["periods"], shape["balanced"]) == (3, 2, False)
    assert prep.csv_bytes(out) == prep.csv_bytes(out.copy())
    with pytest.raises(ValueError, match="duplicate"):
        prep._finish(pd.concat([df, df]), ["area", "item"], "year", ["v"])
    assert set(prep.SPECS) == {d["id"] for d in registered()}
