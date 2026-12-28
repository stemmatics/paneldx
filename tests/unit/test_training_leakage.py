"""The LLM training-data leakage guard, on synthetic files only.

Every fixture here is generated in the test; none is a registered prevalence
candidate, so the tests never touch the registry's data.
"""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from scripts import check_training_leakage as guard


def excluded_panel(n_entities: int = 60, n_periods: int = 6, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    for e in range(n_entities):
        for t in range(n_periods):
            rows.append(
                {
                    "district_code": f"D{e:04d}",
                    "year": 2001 + t,
                    "enrolment": int(rng.integers(100, 5000)),
                    "spending": round(float(rng.normal(1e6, 2e5)), 2),
                    "region": f"R{e % 7}",
                }
            )
    return pd.DataFrame(rows)


@pytest.fixture
def setup(tmp_path):
    """An excluded source file, its exclusion list, and an unrelated clean file."""
    source = tmp_path / "excluded_source.csv"
    frame = excluded_panel()
    frame.to_csv(source, index=False)
    record = guard.fingerprint(source)
    exclusion = tmp_path / "llm_training_exclusion.json"
    exclusion.write_text(
        json.dumps(
            {
                "schema": guard.SCHEMA,
                "family_ids": ["synthetic_family_x"],
                "datasets": [
                    {
                        "id": "kaggle__someone__district-panel",
                        "family_id": "kaggle:someone/district-panel",
                        "refs": ["someone/district-panel", "https://example.org/district.csv"],
                        "files": [record],
                    }
                ],
            }
        )
    )
    clean = tmp_path / "clean.csv"
    excluded_panel(seed=99).rename(columns=lambda c: f"other_{c}").assign(extra=1).to_csv(
        clean, index=False
    )
    return {"source": source, "frame": frame, "exclusion": exclusion, "clean": clean}


def run(args):
    return guard.main(["check", *args])


def write_jsonl(path, examples):
    path.write_text("\n".join(json.dumps(e) for e in examples) + "\n")
    return path


# --------------------------------------------------------------- normalisation ---


def test_cells_normalise_numbers_case_and_quotes():
    assert guard.normalise_cell("2001.0") == guard.normalise_cell(2001) == "2001"
    assert guard.normalise_cell(' "Paris" ') == "paris"
    assert guard.normalise_cell("NaN") == guard.normalise_cell(None) == ""
    assert guard.normalise_cell("0.1000000000001") == "0.1"


def test_column_normaliser_matches_cell_normaliser():
    values = [
        "2001",
        "2001.0",
        " 7 ",
        "1,234",
        "-0",
        "0.1000000000001",
        "1e5",
        "1e400",
        "1.2.3",
        "e",
        "-",
        "",
        "NaN",
        "null",
        ' "Paris" ',
        "New   York",
        "ÉCOLE",
        "3.14159265358979",
        "1e15",
        "123456789012345678",
        None,
        4.5,
        12,
    ]
    column = guard.normalise_column(pd.Series(values, dtype=object))
    assert list(column) == [guard.normalise_cell(v) for v in values]


def test_file_rows_hash_like_text_rows(tmp_path):
    frame = pd.DataFrame({"a": ["X1", "Y2"], "b": [2001.0, 2002.0], "c": ["Foo Bar", "bazooka"]})
    path = tmp_path / "f.csv"
    frame.to_csv(path, index=False)
    _, hashes = guard.table_fingerprint(path)
    assert hashes == {guard.row_hash(row) for row in frame.itertuples(index=False)}


def test_row_hash_ignores_column_order_and_skips_thin_rows():
    assert guard.row_hash(["D0001", 2001, 345]) == guard.row_hash([345, "d0001", "2001.0"])
    assert guard.row_hash([1, 2, 3]) is None  # too little content to be distinctive
    assert guard.row_hash(["a", ""]) is None


def test_column_set_hash_ignores_order_case_and_index_columns():
    a = guard.column_set_hash(["Year", "District Code", "enrolment"])
    b = guard.column_set_hash(["rownames", "enrolment", "district_code", "YEAR"])
    assert a == b is not None
    assert guard.column_set_hash(["a", "b"]) is None


def test_fingerprint_is_deterministic_and_bounded(setup):
    first = guard.fingerprint(setup["source"])
    assert first == guard.fingerprint(setup["source"])
    assert len(first["row_hashes"]) == guard.SKETCH_SIZE
    assert first["row_hashes"] == sorted(first["row_hashes"])
    assert len(first["sha256"]) == 64


# ---------------------------------------------------------------- source files ---


def test_identical_file_is_caught(setup, capsys):
    assert run(["--files", str(setup["source"]), "--exclusion", str(setup["exclusion"])]) == 1
    assert "file sha256" in capsys.readouterr().out


def test_renamed_reordered_subset_copy_is_caught(setup, tmp_path):
    """A derived copy: columns renamed and reordered, rows shuffled, half dropped."""
    frame = setup["frame"].sample(frac=0.5, random_state=1)
    derived = frame.rename(
        columns={"district_code": "unit", "year": "t", "enrolment": "y", "spending": "x"}
    )[["x", "y", "t", "unit", "region"]]
    pytest.importorskip("pyarrow")  # an optional dependency ([parquet]); lower-bounds has none
    path = tmp_path / "derived.parquet"
    derived.to_parquet(path, index=False)
    assert run(["--files", str(path), "--exclusion", str(setup["exclusion"])]) == 1


def test_same_header_different_values_is_caught(setup, tmp_path):
    path = tmp_path / "same_columns.csv"
    excluded_panel(seed=5).to_csv(path, index=False)
    assert run(["--files", str(path), "--exclusion", str(setup["exclusion"])]) == 1


def test_unrelated_file_is_clean(setup, capsys):
    assert run(["--files", str(setup["clean"]), "--exclusion", str(setup["exclusion"])]) == 0
    assert "clean: 0 hit(s)" in capsys.readouterr().out


def test_files_from_list(setup, tmp_path):
    listing = tmp_path / "sources.txt"
    listing.write_text(f"{setup['clean']}\n{setup['source']}\n")
    assert run(["--files-from", str(listing), "--exclusion", str(setup["exclusion"])]) == 1


# ------------------------------------------------------------- training JSONL ---


def test_jsonl_example_embedding_excluded_rows_is_caught(setup, tmp_path):
    """Rows pasted into a prompt as CSV text, with a renamed header."""
    rows = setup["frame"].sample(frac=0.6, random_state=3)
    table = rows.to_csv(index=False, header=["a", "b", "c", "d", "e"])
    jsonl = write_jsonl(
        tmp_path / "train.jsonl",
        [
            {"prompt": "Is this key stable?", "completion": "yes"},
            {"messages": [{"role": "user", "content": f"Check this panel:\n{table}"}]},
        ],
    )
    assert run(["--jsonl", str(jsonl), "--exclusion", str(setup["exclusion"])]) == 1


def test_jsonl_records_are_caught(setup, tmp_path):
    records = setup["frame"].sample(frac=0.6, random_state=4).to_dict(orient="records")
    jsonl = write_jsonl(tmp_path / "train.jsonl", [{"table": records, "label": "pass"}])
    assert run(["--jsonl", str(jsonl), "--exclusion", str(setup["exclusion"])]) == 1


def test_jsonl_reference_to_dataset_or_family_is_caught(setup, tmp_path, capsys):
    jsonl = write_jsonl(
        tmp_path / "train.jsonl",
        [
            {"meta": {"source": "kaggle:someone/district-panel"}, "text": "ok"},
            {"text": "built from synthetic_family_x"},
        ],
    )
    assert run(["--jsonl", str(jsonl), "--exclusion", str(setup["exclusion"])]) == 1
    out = capsys.readouterr().out
    assert "train.jsonl:1" in out and "train.jsonl:2" in out


def test_reference_matching_is_whole_token(setup, tmp_path):
    jsonl = write_jsonl(
        tmp_path / "train.jsonl",
        [{"text": "see synthetic_family_xyz and notsomeone/district-panels"}],
    )
    assert run(["--jsonl", str(jsonl), "--exclusion", str(setup["exclusion"])]) == 0


def test_clean_jsonl_passes(setup, tmp_path):
    other = excluded_panel(seed=42).rename(columns=lambda c: c.upper() + "_Z")
    jsonl = write_jsonl(
        tmp_path / "train.jsonl",
        [{"prompt": other.head(30).to_csv(index=False), "completion": "inconclusive"}],
    )
    assert run(["--jsonl", str(jsonl), "--exclusion", str(setup["exclusion"])]) == 0


# ------------------------------------------------------------------ interface ---


def test_usage_errors_exit_2(setup, tmp_path):
    assert run(["--exclusion", str(setup["exclusion"])]) == 2
    bad = tmp_path / "bad.jsonl"
    bad.write_text("{not json\n")
    assert run(["--jsonl", str(bad), "--exclusion", str(setup["exclusion"])]) == 2
    wrong = tmp_path / "wrong.json"
    wrong.write_text(json.dumps({"schema": "something-else", "datasets": []}))
    assert run(["--files", str(setup["clean"]), "--exclusion", str(wrong)]) == 2


def test_several_exclusion_lists_combine(setup, tmp_path):
    second = tmp_path / "second.json"
    second.write_text(
        json.dumps(
            {"schema": guard.SCHEMA, "datasets": [{"id": "held_x", "family_id": "fam_held_x"}]}
        )
    )
    jsonl = write_jsonl(tmp_path / "train.jsonl", [{"text": "derived from fam_held_x"}])
    args = ["--jsonl", str(jsonl), "--exclusion", str(setup["exclusion"])]
    assert run(args) == 0
    assert run([*args, "--exclusion", str(second)]) == 1


def test_fingerprint_command_prints_records(setup, capsys):
    assert guard.main(["fingerprint", str(setup["source"])]) == 0
    records = json.loads(capsys.readouterr().out)
    assert records[0]["sha256"] == guard.sha256_file(setup["source"])


def test_default_lists_are_found_under_validation(tmp_path):
    target = tmp_path / "validation" / "prevalence"
    target.mkdir(parents=True)
    (target / "llm_training_exclusion.json").write_text("{}")
    assert guard.default_exclusion_files(tmp_path) == [target / "llm_training_exclusion.json"]
