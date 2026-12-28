"""Development evaluation of the label-free rank-lock fingerprint.

    python -m validation.harness.rank_lock_eval --data-dir tests/validation/data

Runs exactly what validation/results/experiments/rank_lock/plan.json fixes:
the correct key of every development panel on its raw file and on the harness
frame (false positives), the benchmark's positional rekey of every harness
frame, unrelabelled and under ten random bijections of its labels (detection),
and two secondary sets that are reported but not gated: rekeys sorted on every
considered column in both directions, and short windows of the correct keys.

Development panels only. The manifest role is checked before a file is opened,
and held_out_3 bytes are refused as everywhere else.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import platform
import subprocess
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from paneldx import __version__
from paneldx.fingerprints import rekey_fingerprint
from paneldx.keys import _usable_columns
from paneldx.periods import period_positions
from paneldx.rank_lock import RANK_LOCK_MINIMUM_ENTITIES, RANK_LOCK_SHARE, RankLock, rank_locks
from validation.harness import corruptions as C
from validation.harness.cases import load_panel, refuse_held_out_3_bytes
from validation.manifest import MANIFEST, sha256_file

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "validation" / "results" / "experiments" / "rank_lock"
ROLE = "development"
RELABEL_SEEDS = (0, 1, 2, 3, 4)
RELABEL_KINDS = ("int", "str")
WINDOW_LENGTHS = (3, 4, 6)
WINDOW_STARTS = 40
GATE_N = 4
DESCRIPTIVE_SHARES = (0.99, 0.95, 0.9)
DESCRIPTIVE_FLOORS = (5, 10)
FIELDS = (
    "panel",
    "frame",
    "case",
    "variant",
    "sort_column",
    "sort_direction",
    "window",
    "achieved_level",
    "counts",
    "label_order_fires",
    "label_order_column",
    "column",
    "direction",
    "share",
    "n_entities",
    "n_periods",
    "fires",
)


@dataclass
class Case:
    """One frame and key put through both fingerprints."""

    panel: str
    frame: str
    case: str
    variant: str = ""
    sort_column: str = ""
    sort_direction: str = ""
    window: str = ""
    achieved_level: float | None = None
    counts: bool = True
    label_order: str = ""
    locks: list[RankLock] = field(default_factory=list)

    @property
    def fires(self) -> bool:
        return any(fires(lock) for lock in self.locks)


def fires(lock: RankLock, share=RANK_LOCK_SHARE, floor=RANK_LOCK_MINIMUM_ENTITIES) -> bool:
    return bool(lock.share >= share and lock.n_entities >= floor)


def relabel(df: pd.DataFrame, key: str, seed: int, kind: str) -> pd.DataFrame:
    """tests/metamorphic/test_invariance.py::relabel, on a bare frame."""
    rng = np.random.default_rng(seed)
    ids = pd.unique(df[key].dropna())
    if kind == "int":
        new = rng.choice(10_000_000, size=len(ids), replace=False)
    else:
        new = np.array([f"ID-{v:07x}" for v in rng.choice(2**28, size=len(ids), replace=False)])
    out = df.copy()
    out[key] = out[key].map(dict(zip(ids, new, strict=True)))
    return out


def measure(df: pd.DataFrame, key: str, time_col: str, case: Case, label_order=True) -> Case:
    """Both fingerprints on one frame, over the columns validate_key would use."""
    time = period_positions(df[time_col])
    columns = _usable_columns(df, (key,), time_col)
    if label_order:
        found = rekey_fingerprint(df, (key,), time, columns)
        case.label_order = "" if found is None else found.column
    case.locks = rank_locks(df, (key,), time, columns)
    return case


# --- frames ---------------------------------------------------------------------


def development_panels(manifest: dict) -> list[dict]:
    return [d for d in manifest["datasets"] if d["role"] == ROLE]


def raw_frame(dataset: dict, data_dir: Path) -> pd.DataFrame:
    """The file exactly as downloaded: nothing dropped."""
    if dataset["role"] != ROLE:
        raise SystemExit(f"{dataset['id']} is not a development panel; refusing to open it.")
    path = data_dir / dataset["file"]
    digest = sha256_file(path)
    refuse_held_out_3_bytes(digest, dataset["file"])
    if digest != dataset["sha256"]:
        raise SystemExit(f"{dataset['file']} does not match its recorded sha256.")
    return pd.read_csv(path, low_memory=False)


def numbered(df: pd.DataFrame, key: str, time_col: str, column: str, ascending: bool):
    """A rekey on a chosen column and direction, numbered as positional_rekey numbers."""
    out = df.sort_values([time_col, column], ascending=[True, ascending]).reset_index(drop=True)
    out[C.POSITIONAL_KEY] = out.groupby(time_col, sort=False).cumcount()
    return out.drop(columns=[key])


# --- cases ------------------------------------------------------------------------


def correct_key_cases(name, frames, key, time_col) -> list[Case]:
    return [
        measure(df, key, time_col, Case(name, frame, "correct")) for frame, df in frames.items()
    ]


def rekey_cases(name: str, df: pd.DataFrame, key: str, time_col: str) -> list[Case]:
    """The benchmark's rekey, unrelabelled and under every planned bijection."""
    rng = C.rng_for("rank_lock", "positional_rekey", 1.0, 0)
    done = C.positional_rekey(df, [key], time_col, 1.0, rng)
    level = float(done.achieved_level or 0.0)
    counts = level >= float(done.minimum_effect or 0.0)
    sort_column = C._sortable_column(df, [key], time_col) or ""
    variants = [("none", done.df)] + [
        (f"{kind}-{seed}", relabel(done.df, C.POSITIONAL_KEY, seed, kind))
        for seed in RELABEL_SEEDS
        for kind in RELABEL_KINDS
    ]
    return [
        measure(
            frame,
            C.POSITIONAL_KEY,
            time_col,
            Case(
                name,
                "harness",
                "rekey",
                variant,
                sort_column,
                "descending",
                achieved_level=level,
                counts=counts,
            ),
        )
        for variant, frame in variants
    ]


def every_column_cases(name: str, df: pd.DataFrame, key: str, time_col: str) -> list[Case]:
    """Secondary: a rekey on every considered column, both directions, relabelled once."""
    time = period_positions(df[time_col])
    columns = [
        lock.column for lock in rank_locks(df, (key,), time, _usable_columns(df, (key,), time_col))
    ]
    out = []
    for column in columns:
        for ascending in (False, True):
            frame = relabel(
                numbered(df, key, time_col, column, ascending), C.POSITIONAL_KEY, 0, "str"
            )
            direction = "ascending" if ascending else "descending"
            case = Case(name, "harness", "every_column", "str-0", column, direction)
            out.append(measure(frame, C.POSITIONAL_KEY, time_col, case, label_order=False))
    return out


def window_cases(name: str, frames: dict, key: str, time_col: str) -> list[Case]:
    """Secondary: the correct key on short contiguous windows of the record."""
    out = []
    for frame, df in frames.items():
        periods = np.sort(pd.unique(df[time_col]))
        for length in WINDOW_LENGTHS:
            last = len(periods) - length
            if last < 0:
                continue
            starts = np.unique(
                np.linspace(0, last, min(WINDOW_STARTS, last + 1)).round().astype(int)
            )
            for start in starts:
                kept = df[df[time_col].isin(periods[start : start + length])]
                case = Case(name, frame, "window", window=f"{length}@{periods[start]}")
                out.append(measure(kept, key, time_col, case, label_order=False))
    return out


# --- output ------------------------------------------------------------------------


def rows_of(case: Case) -> list[dict]:
    common = {
        "panel": case.panel,
        "frame": case.frame,
        "case": case.case,
        "variant": case.variant,
        "sort_column": case.sort_column,
        "sort_direction": case.sort_direction,
        "window": case.window,
        "achieved_level": "" if case.achieved_level is None else round(case.achieved_level, 4),
        "counts": case.counts,
        "label_order_fires": bool(case.label_order),
        "label_order_column": case.label_order,
    }
    if not case.locks:
        return [{**common, "fires": False}]
    return [
        {
            **common,
            "column": lock.column,
            "direction": lock.direction,
            "share": round(lock.share, 6),
            "n_entities": lock.n_entities,
            "n_periods": lock.n_periods,
            "fires": fires(lock),
        }
        for lock in case.locks
    ]


def write_csv(cases: list[Case], path: Path) -> None:
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        for case in cases:
            writer.writerows(rows_of(case))


def firing_columns(case: Case) -> str:
    return "+".join(lock.column for lock in case.locks if fires(lock))


def gates(cases: list[Case]) -> dict:
    correct = [c for c in cases if c.case == "correct"]
    false_positives = sorted({f"{c.panel}/{c.frame}" for c in correct if c.fires})
    rekeys = [c for c in cases if c.case == "rekey" and c.counts]
    k = sorted({c.panel for c in rekeys if c.variant == "none" and c.label_order})
    relabelled = [c for c in rekeys if c.variant != "none"]
    caught = sorted(p for p in k if all(c.fires for c in relabelled if c.panel == p))
    return {
        "A_false_positives": false_positives,
        "A_met": not false_positives,
        "K_label_order_catches_unrelabelled": k,
        "B_caught_on_all_relabellings": caught,
        "B_N": GATE_N,
        "B_met": len(caught) >= GATE_N,
        "met": not false_positives and len(caught) >= GATE_N,
    }


def descriptive(cases: list[Case]) -> dict:
    """What lower shares and floors would have done; not selectable by this run."""
    correct = [c for c in cases if c.case == "correct"]
    out = {}
    for share in (RANK_LOCK_SHARE, *DESCRIPTIVE_SHARES):
        for floor in (RANK_LOCK_MINIMUM_ENTITIES, *DESCRIPTIVE_FLOORS):
            hit = sorted(
                f"{c.panel}/{c.frame}"
                for c in correct
                if any(fires(lock, share, floor) for lock in c.locks)
            )
            out[f"share>={share},floor>={floor}"] = hit
    return out


def git_commit() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def run_record(datasets: list[dict], result: dict, started: str) -> dict:
    files = ["paneldx/fingerprints.py", "paneldx/rank_lock.py", "validation/harness/corruptions.py"]
    files.append("validation/harness/rank_lock_eval.py")
    return {
        "experiment": "rank_lock",
        "plan": "validation/results/experiments/rank_lock/plan.json",
        "started": started,
        "git_commit": git_commit(),
        "paneldx": __version__,
        "python": platform.python_version(),
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "code_sha256": {f: hashlib.sha256((ROOT / f).read_bytes()).hexdigest() for f in files},
        "data_sha256": {d["id"]: d["sha256"] for d in datasets},
        "rule": {"share": RANK_LOCK_SHARE, "minimum_entities": RANK_LOCK_MINIMUM_ENTITIES},
        **result,
    }


def panel_cases(dataset: dict, data_dir: Path) -> list[Case]:
    key, time_col = dataset["entity_key"][0], dataset["time_column"]
    harness, _ = load_panel(dataset, data_dir)
    frames = {"raw": raw_frame(dataset, data_dir), "harness": harness}
    name = dataset["id"]
    return [
        *correct_key_cases(name, frames, key, time_col),
        *rekey_cases(name, harness, key, time_col),
        *every_column_cases(name, harness, key, time_col),
        *window_cases(name, frames, key, time_col),
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args(argv)
    started = datetime.now(UTC).isoformat(timespec="seconds")
    datasets = development_panels(json.loads(MANIFEST.read_text()))
    cases = [case for dataset in datasets for case in panel_cases(dataset, args.data_dir)]
    args.out.mkdir(parents=True, exist_ok=True)
    write_csv(cases, args.out / "results.csv")
    result = {
        "gates": gates(cases),
        "descriptive_false_positives_on_correct_keys": descriptive(cases),
        "secondary": secondary(cases),
    }
    record = run_record(datasets, result, started)
    (args.out / "run.json").write_text(json.dumps(record, indent=2) + "\n")
    print(json.dumps(result, indent=2))
    return 0


def secondary(cases: list[Case]) -> dict:
    every = [c for c in cases if c.case == "every_column"]
    windows = [c for c in cases if c.case == "window"]
    return {
        "every_column_rekeys": len(every),
        "every_column_caught": sum(c.fires for c in every),
        "every_column_missed": sorted(
            f"{c.panel}/{c.sort_column}/{c.sort_direction}" for c in every if not c.fires
        ),
        "windows": len(windows),
        "window_false_positives": sorted(
            f"{c.panel}/{c.frame}/{c.window}/{firing_columns(c)}" for c in windows if c.fires
        ),
    }


if __name__ == "__main__":
    raise SystemExit(main())
