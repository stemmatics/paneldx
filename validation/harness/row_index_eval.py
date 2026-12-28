"""Evaluation of setting row identifiers aside (`paneldx.keys.row_index_columns`).

    git archive 60a5310 paneldx | tar -x -C /some/dir
    python -m validation.harness.row_index_eval \\
        --data-dir tests/validation/data --baseline-src /some/dir

Runs exactly what validation/results/experiments/row_index/plan.json fixes: the
documented key of every fetched development, calibration and external panel,
on the raw file and on the harness frame, with the fix and with the code before
it (`--baseline-src`, a directory holding the pre-fix `paneldx` package, run in
a subprocess so the two versions never share an interpreter). Each frame is
also run with its expected row identifiers dropped, which is criterion A1.

The manifest role is checked before a file is opened. held_out, held_out_2,
held_out_3, case_study and every unlisted role are never read; held_out_3 bytes
are refused as everywhere else (validation.harness.cases.load_panel).
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import platform
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from validation.harness.cases import load_panel, refuse_held_out_3_bytes
from validation.manifest import load_manifest, sha256_file

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "validation" / "results" / "experiments" / "row_index"
PLAN = OUT / "plan.json"
ROLES = ("development", "calibration", "external")
FRAMES = ("raw", "harness")
FIELDS = (
    "section",
    "panel",
    "role",
    "frame",
    "column",
    "expected_row_index",
    "found_row_index",
    "before_status",
    "before_reason",
    "before_supporting",
    "before_usable",
    "after_status",
    "after_reason",
    "after_supporting",
    "after_usable",
    "after_dropped_status",
    "after_dropped_reason",
    "before_dropped_status",
    "before_dropped_reason",
    "a1",
    "a2",
    "b",
    "present_share",
    "all_distinct",
    "on_progression",
    "fill",
    "set_aside",
)


def _plan() -> dict:
    loaded: dict = json.loads(PLAN.read_text(encoding="utf-8"))
    return loaded


def _datasets(data_dir: Path) -> list[dict]:
    """The planned panels, role checked before any file is touched."""
    planned = {p for group in _plan()["data"]["panels"].values() for p in group}
    chosen = []
    for dataset in load_manifest()["datasets"]:
        if dataset["id"] not in planned:
            continue
        if dataset["role"] not in ROLES:
            raise SystemExit(f"{dataset['id']} has role {dataset['role']}; refusing to open it")
        if not (data_dir / dataset["file"]).exists():
            raise SystemExit(f"{dataset['file']} not fetched")
        chosen.append(dataset)
    return chosen


def _frames(dataset: dict, data_dir: Path) -> dict[str, pd.DataFrame]:
    """The raw file, as `paneldx audit FILE` reads it, and the harness frame."""
    harness, _ = load_panel(dataset, data_dir)
    path = data_dir / dataset["file"]
    refuse_held_out_3_bytes(sha256_file(path), dataset["file"])
    return {"raw": pd.read_csv(path, low_memory=False), "harness": harness}


def _expected(dataset: dict, frame: str) -> list[str]:
    truth = _plan()["ground_truth"]["expected_row_index_columns"]
    return list(truth["raw"][dataset["id"]]) if frame == "raw" else []


def _key(dataset: dict) -> list[str]:
    key = dataset["entity_key"]
    return list(key) if isinstance(key, list) else [key]


def verdicts(data_dir: Path) -> dict[str, dict]:
    """Every planned validate_key call, under whichever paneldx is importable.

    Run in-process for the fix and in a subprocess for the baseline, so it reads
    only what both versions have: `row_index_columns` is None before the fix.
    """
    from paneldx import validate_key

    out: dict[str, dict] = {}
    for dataset in _datasets(data_dir):
        frames = _frames(dataset, data_dir)
        for name in FRAMES:
            frame = frames[name]
            expected = _expected(dataset, name)
            for variant, df in (
                ("as_is", frame),
                ("dropped", frame.drop(columns=expected)),
            ):
                report = validate_key(df, _key(dataset), dataset["time_column"])
                out[f"{dataset['id']}|{name}|{variant}"] = {
                    "status": report.status,
                    "reason": report.reason,
                    "supporting": sorted(map(str, report.supporting_cols)),
                    "usable": int(report.n_usable_cols),
                    "evidence_frac": round(float(report.evidence_frac), 12),
                    "row_index_columns": getattr(report, "row_index_columns", None),
                }
                print(
                    f"{dataset['id']:<20} {name:<8} {variant:<8} {report.status} / {report.reason}"
                )
    return out


def _baseline(data_dir: Path, baseline_src: Path) -> dict[str, dict]:
    env = {**os.environ, "PYTHONPATH": f"{baseline_src}{os.pathsep}{ROOT}"}
    done = subprocess.run(
        [
            sys.executable,
            "-m",
            "validation.harness.row_index_eval",
            "--emit",
            "--data-dir",
            str(data_dir),
        ],
        # Not ROOT: `python -m` puts the working directory ahead of PYTHONPATH,
        # and from ROOT it imported the fixed paneldx as the baseline.
        cwd=baseline_src,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    emitted: dict[str, dict] = json.loads(done.stdout.strip().splitlines()[-1])
    imported = Path(emitted.pop("__paneldx__")["file"]).resolve()
    if baseline_src not in imported.parents:
        raise SystemExit(f"the baseline imported {imported}, not the package in {baseline_src}")
    return emitted


def _same(a: dict, b: dict) -> bool:
    fields = ("status", "reason", "supporting", "usable", "evidence_frac")
    return all(a[f] == b[f] for f in fields)


def column_profile(values: pd.Series, n_rows: int) -> dict[str, Any]:
    """The rule's ingredients for one column, computed separately for the record."""
    present = np.sort(values.dropna().to_numpy(dtype="float64"))
    present = present[np.isfinite(present)]
    n = len(present)
    gaps = np.diff(present)
    distinct = bool(n >= 2 and (gaps > 0).all())
    fill = on_progression = None
    if distinct:
        step = float(gaps.min())
        positions = (present - present[0]) / step
        fill = float(n / (positions[-1] + 1))
        on_progression = bool(
            fill > 1e-9 and (np.abs(positions - np.round(positions)) <= 1e-6).all()
        )
    return {
        "present_share": round(n / max(n_rows, 1), 6),
        "all_distinct": distinct,
        "on_progression": on_progression,
        "fill": None if fill is None else round(fill, 6),
    }


def _verdict_row(dataset, name, expected, found, before, after) -> dict:
    """One frame's verdicts, and whether criteria A1, A2 and B held on it."""
    tag = f"{dataset['id']}|{name}"
    b_now, b_drop = before[f"{tag}|as_is"], before[f"{tag}|dropped"]
    a_now, a_drop = after[f"{tag}|as_is"], after[f"{tag}|dropped"]
    a2 = _same(a_now, b_now) if not expected else ""
    return {
        "section": "verdict",
        "panel": dataset["id"],
        "role": dataset["role"],
        "frame": name,
        "expected_row_index": ";".join(expected),
        "found_row_index": ";".join(found),
        **{f"before_{k}": _cell(b_now[k]) for k in ("status", "reason", "supporting", "usable")},
        **{f"after_{k}": _cell(a_now[k]) for k in ("status", "reason", "supporting", "usable")},
        "after_dropped_status": a_drop["status"],
        "after_dropped_reason": a_drop["reason"],
        "before_dropped_status": b_drop["status"],
        "before_dropped_reason": b_drop["reason"],
        "a1": _same(a_now, a_drop) and _same(a_now, b_drop),
        "a2": a2,
        "b": found == expected and a_now["row_index_columns"] == expected,
    }


def _cell(value) -> Any:
    return ";".join(value) if isinstance(value, list) else value


def _column_rows(dataset, name, frame, skip, found) -> list[dict]:
    """The rule's ingredients for every numeric column outside the key and period."""
    rows = []
    for column in frame.columns:
        values = frame[column]
        if column in skip or not pd.api.types.is_numeric_dtype(values):
            continue
        if pd.api.types.is_bool_dtype(values):
            continue
        rows.append(
            {
                "section": "column",
                "panel": dataset["id"],
                "role": dataset["role"],
                "frame": name,
                "column": column,
                "set_aside": column in found,
                **column_profile(values, len(frame)),
            }
        )
    return rows


def _rows(datasets, data_dir, before, after) -> list[dict]:
    from paneldx.keys import row_index_columns

    rows: list[dict] = []
    for dataset in datasets:
        frames = _frames(dataset, data_dir)
        for name in FRAMES:
            expected = _expected(dataset, name)
            skip = [*_key(dataset), dataset["time_column"]]
            found = row_index_columns(frames[name], skip=skip)
            rows.append(_verdict_row(dataset, name, expected, found, before, after))
            rows.extend(_column_rows(dataset, name, frames[name], skip, found))
    return rows


def _checks(rows: list[dict]) -> dict[str, list[bool]]:
    verdict_rows = [r for r in rows if r["section"] == "verdict"]
    return {
        "A1": [bool(r["a1"]) for r in verdict_rows],
        "A2": [bool(r["a2"]) for r in verdict_rows if r["a2"] != ""],
        "B": [bool(r["b"]) for r in verdict_rows],
    }


def _closest(rows: list[dict]) -> list[dict]:
    """Non-row-identifier columns ranked by how close they came to the rule."""
    others = [r for r in rows if r["section"] == "column" and not r["set_aside"]]
    distinct = [r for r in others if r["all_distinct"]]
    return sorted(distinct, key=lambda r: -(r["fill"] or 0.0))[:5]


def _acceptance_lines(checks: dict[str, list[bool]]) -> list[str]:
    names = {
        "A1": "A1 raw files read like the harness",
        "A2": "A2 nothing else moves",
        "B": "B the rule finds exactly the row identifiers",
    }
    return [
        "## Acceptance",
        "",
        "| criterion | frames | held |",
        "|---|---|---|",
        *(f"| {names[k]} | {len(v)} | {sum(v)} of {len(v)} |" for k, v in checks.items()),
        "",
        "C (tests) is recorded in the commit that adds them: `tests/unit/test_row_index.py`,",
        "`tests/validation/test_raw_panels.py`, and the metamorphic suite.",
        "",
    ]


def _verdict_lines(verdict_rows: list[dict]) -> list[str]:
    lines = [
        "## Verdicts, before and after the fix",
        "",
        "`before` is paneldx at 60a5310; `harness before` is the benchmark's view",
        "(the frame with its row identifiers dropped, before the fix).",
        "",
        "| panel | frame | set aside | before | after | harness before |",
        "|---|---|---|---|---|---|",
    ]
    for r in verdict_rows:
        lines.append(
            f"| {r['panel']} | {r['frame']} | {r['found_row_index'] or '-'} | "
            f"{r['before_status']} / {r['before_reason']} | "
            f"{r['after_status']} / {r['after_reason']} | "
            f"{r['before_dropped_status']} / {r['before_dropped_reason']} |"
        )
    changed = [
        r
        for r in verdict_rows
        if (r["before_status"], r["before_reason"]) != (r["after_status"], r["after_reason"])
    ]
    lines += ["", f"## Verdicts that changed ({len(changed)})", ""]
    lines += [
        f"- `{r['panel']}` {r['frame']}: {r['before_status']} / {r['before_reason']} -> "
        f"{r['after_status']} / {r['after_reason']} (usable columns {r['before_usable']} "
        f"before, {r['after_usable']} after; supporting before: {r['before_supporting']})"
        for r in changed
    ] or ["None."]
    return lines


def _closest_lines(closest: list[dict]) -> list[str]:
    lines = [
        "",
        "## How close any other column came",
        "",
        "Numeric columns that are not set aside but are all distinct across the frame,",
        "by fill of the progression on their smallest gap (the rule needs 0.5 and a",
        "progression):",
        "",
        "| panel | frame | column | present | on progression | fill |",
        "|---|---|---|---|---|---|",
    ]
    lines += [
        f"| {r['panel']} | {r['frame']} | {r['column']} | {r['present_share']} | "
        f"{r['on_progression']} | {r['fill']} |"
        for r in closest
    ] or ["| - | - | none all distinct | - | - | - |"]
    return lines


def _summary(rows, checks, closest, run) -> str:
    verdict_rows = [r for r in rows if r["section"] == "verdict"]
    lines = [
        "# Row identifiers are not evidence: results",
        "",
        f"Run {run['started']} at commit `{run['git_commit'][:7]}`, against the plan in",
        "`plan.json` (committed before the rule existed). Generated by",
        "`validation/harness/row_index_eval.py`; every number is in `results.csv`.",
        "",
        *_acceptance_lines(checks),
        *_verdict_lines(verdict_rows),
        *_closest_lines(closest),
    ]
    return "\n".join(lines) + "\n"


def _run_record(started, datasets, data_dir, checks, before, after) -> dict:
    import paneldx

    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.strip()
    return {
        "experiment": "row_index",
        "plan": "validation/results/experiments/row_index/plan.json",
        "started": started,
        "git_commit": commit,
        "baseline": "60a5310 (paneldx/ exported with git archive)",
        "paneldx": paneldx.__version__,
        "python": platform.python_version(),
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "code_sha256": {
            path: sha256_file(ROOT / path)
            for path in ("paneldx/keys.py", "validation/harness/row_index_eval.py")
        },
        "data_sha256": {d["id"]: sha256_file(data_dir / d["file"]) for d in datasets},
        "acceptance": {
            "A1_raw_reads_like_harness": all(checks["A1"]),
            "A2_nothing_else_moves": all(checks["A2"]),
            "B_exact_exclusion": all(checks["B"]),
            "counts": {k: [sum(v), len(v)] for k, v in checks.items()},
        },
        "before": before,
        "after": after,
    }


def _write(rows: list[dict], run: dict, closest: list[dict], checks) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / "results.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in FIELDS})
    (OUT / "run.json").write_text(json.dumps(run, indent=2) + "\n", encoding="utf-8")
    (OUT / "summary.md").write_text(_summary(rows, checks, closest, run), encoding="utf-8")


def _emit(data_dir: Path) -> int:
    """Baseline mode: the verdicts as one JSON line, with the package it imported."""
    import paneldx as imported

    result: dict[str, dict] = {"__paneldx__": {"file": str(imported.__file__)}}
    result.update(verdicts(data_dir))
    print(json.dumps(result))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--baseline-src", type=Path)
    parser.add_argument("--emit", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    data_dir = args.data_dir.resolve()
    if args.emit:
        return _emit(data_dir)
    if args.baseline_src is None:
        parser.error("--baseline-src is required")

    started = datetime.now(UTC).isoformat(timespec="seconds")
    datasets = _datasets(data_dir)
    before = _baseline(data_dir, args.baseline_src.resolve())
    after = verdicts(data_dir)
    rows = _rows(datasets, data_dir, before, after)
    checks = _checks(rows)
    run = _run_record(started, datasets, data_dir, checks, before, after)
    _write(rows, run, _closest(rows), checks)
    print(json.dumps(run["acceptance"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
