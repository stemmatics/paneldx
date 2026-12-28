"""The break-detector experiment of validation/results/experiments/break_detector/plan.json.

    python -m validation.harness.break_experiment --half tuning --out DIR
    python -m validation.harness.break_experiment --half evaluation

The tuning half may be run as often as wanted, with any settings. The
evaluation half runs once: it refuses unless `freeze.json` is committed beside
the plan with the sha256 of paneldx/breaks.py as it is now, uses exactly the
settings frozen there, and refuses to overwrite a result already written.

Only the development and calibration panels named in the plan are read, through
cases.load_panel (sha256 checked). Nothing else in the manifest is touched.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from paneldx.breaks import BreakScan, BreakSettings, detect_breaks
from validation.harness.cases import load_panel
from validation.harness.corruptions import BREAK_PROCEDURES, Corrupted, rng_for
from validation.manifest import load_manifest, sha256_file

ROOT = Path(__file__).resolve().parents[2]
EXPERIMENT = ROOT / "validation" / "results" / "experiments" / "break_detector"
PLAN = EXPERIMENT / "plan.json"
FREEZE = EXPERIMENT / "freeze.json"
DETECTOR = ROOT / "paneldx" / "breaks.py"
DATA = ROOT.parent.parent.parent / "tests" / "validation" / "data"
ALLOWED_ROLES = ("development", "calibration")
WHEN = ("early", "middle", "late")


def plan() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(PLAN.read_text())
    return loaded


def data_directory() -> Path:
    """Where the fetched panels are: the worktree's own, or the main checkout's."""
    own = ROOT / "tests" / "validation" / "data"
    return own if own.exists() and any(own.iterdir()) else DATA


def panels_for(half: str, only: list[str] | None = None) -> list[dict[str, Any]]:
    """The manifest entries of one half, refusing anything outside dev/calibration."""
    spec = plan()["panels"]
    wanted = spec[half]
    if only:
        wanted = [p for p in wanted if p in only]
    by_id = {d["id"]: d for d in load_manifest()["datasets"]}
    out = []
    for name in wanted:
        entry = by_id[name]
        if entry["role"] not in ALLOWED_ROLES:
            raise SystemExit(f"{name} has role {entry['role']}; this experiment reads only dev/cal")
        out.append(entry)
    return out


# --- cases -------------------------------------------------------------------


def sub_panel(df: pd.DataFrame, key: list[str], time_col: str, rng) -> pd.DataFrame:
    """A random 80% of the IDs (at least 8), and of the periods when there are 12 or more."""
    ids = df[key].drop_duplicates()
    keep = max(min(len(ids), 8), round(0.8 * len(ids)))
    chosen = ids.iloc[np.sort(rng.choice(len(ids), size=keep, replace=False))]
    out = df.merge(chosen, on=key, how="inner")
    periods = np.sort(out[time_col].dropna().unique())
    if len(periods) >= 12:
        length = round(0.8 * len(periods))
        start = int(rng.integers(0, len(periods) - length + 1))
        out = out[out[time_col].isin(periods[start : start + length])]
    return out.reset_index(drop=True)


def cells(spec: dict[str, Any], extensive: list[str]) -> list[dict[str, Any]]:
    """Every (procedure, options, replicate) the plan asks for on one panel."""
    out: list[dict[str, Any]] = []
    grid = spec["planted_breaks"]["grid"]
    for name, options in grid["kinds"].items():
        if options["kind"] == "split" and len(extensive) < 2:
            continue
        for when in grid["when"]:
            for k in grid["ids_broken"]:
                for r in range(grid["replicates_per_cell"]):
                    out.append(
                        {
                            "cell": f"{name}|{when}|{k}",
                            "group": "break",
                            "variant": name,
                            "procedure": "single_id_break",
                            "level": k,
                            "options": {**options, "when": when, "extensive": extensive},
                            "replicate": r,
                        }
                    )
    controls = spec["negative_controls"]
    for name, variant in controls["variants"].items():
        options = {k: v for k, v in variant.items() if k not in ("procedure", "level")}
        options.pop("magnitude", None)  # the procedures' defaults are the planned sizes
        for r in range(controls["replicates_per_variant"]):
            out.append(
                {
                    "cell": name,
                    "group": "control",
                    "variant": name,
                    "procedure": variant["procedure"],
                    "level": variant["level"],
                    "options": {**options, "when": WHEN[r % 3]},
                    "replicate": r,
                }
            )
    for r in range(spec["clean"]["replicates"]):
        out.append(
            {
                "cell": "clean",
                "group": "clean",
                "variant": "clean",
                "procedure": None,
                "level": 0,
                "options": {},
                "replicate": r,
            }
        )
    return out


def apply(
    case: dict[str, Any], panel_id: str, df, key, time_col
) -> tuple[pd.DataFrame, Corrupted | None]:
    rng = rng_for(panel_id, case["cell"], 0, case["replicate"])
    base = sub_panel(df, key, time_col, rng)
    if case["procedure"] is None:
        return base, None
    made = BREAK_PROCEDURES[case["procedure"]](
        base, key, time_col, case["level"], rng, **case["options"]
    )
    return made.df, made


def _position(frame: pd.DataFrame, time_col: str):
    axis = pd.Index(np.sort(frame[time_col].dropna().unique()))
    return lambda value: int(axis.get_indexer(pd.Index([value]))[0])


def record(case, panel_id, frame, made, scan: BreakScan, seconds, time_col) -> dict[str, Any]:
    """One case's outcome: what was planted or touched, and what was flagged."""
    position = _position(frame, time_col)
    flagged = {f.entity: f for f in scan.flagged}
    touched = []
    for event in made.events if made is not None else ():
        name = "|".join(str(v) for v in event.entity)
        hit = flagged.get(name)
        touched.append(
            {
                "id": name,
                "is_break": event.is_break,
                "position": position(event.period),
                "scanned": name in scan.p_values,
                "p": scan.p_values.get(name),
                "flagged": hit is not None,
                "flagged_position": position(hit.period) if hit is not None else None,
            }
        )
    names = {t["id"] for t in touched}
    return {
        "panel": panel_id,
        "cell": case["cell"],
        "group": case["group"],
        "variant": case["variant"],
        "replicate": case["replicate"],
        "measured": scan.measured,
        "reason": scan.reason,
        "ids_scanned": scan.ids_scanned,
        "flagged": len(scan.flagged),
        "flagged_other": len([f for f in scan.flagged if f.entity not in names]),
        "touched": touched,
        "seconds": round(seconds, 4),
        "clean_p": sorted(scan.p_values.values()) if case["group"] == "clean" else None,
    }


def run_panel(entry, spec, settings: BreakSettings, scale: float = 1.0) -> list[dict[str, Any]]:
    df, _ = load_panel(entry, data_directory())
    key, time_col = list(entry["entity_key"]), entry["time_column"]
    extensive = spec["panel_handling"]["extensive_columns"][entry["id"]]
    out = []
    for case in cells(spec, extensive):
        if scale < 1 and case["replicate"] >= max(1, round(scale * _replicates(spec, case))):
            continue
        frame, made = apply(case, entry["id"], df, key, time_col)
        started = time.perf_counter()
        scan = detect_breaks(frame, key, time_col, settings=settings)
        out.append(
            record(case, entry["id"], frame, made, scan, time.perf_counter() - started, time_col)
        )
    return out


def _replicates(spec, case) -> int:
    if case["group"] == "break":
        return int(spec["planted_breaks"]["grid"]["replicates_per_cell"])
    if case["group"] == "control":
        return int(spec["negative_controls"]["replicates_per_variant"])
    return int(spec["clean"]["replicates"])


# --- metrics -----------------------------------------------------------------


def wilson(k: int, n: int, z: float = 1.959963984540054) -> list[float | None]:
    if not n:
        return [None, None]
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return [round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4)]


def _rate(k: int, n: int) -> dict[str, Any]:
    return {"k": k, "n": n, "rate": round(k / n, 4) if n else None, "wilson95": wilson(k, n)}


def _pooled(per_panel: dict[str, dict[str, Any]]) -> dict[str, Any]:
    rates = [v["rate"] for v in per_panel.values() if v["rate"] is not None]
    return {"rate": round(float(np.mean(rates)), 4) if rates else None, "panels": len(rates)}


def summarise(records: list[dict[str, Any]]) -> dict[str, Any]:
    by_panel: dict[str, list[dict[str, Any]]] = {}
    for item in records:
        by_panel.setdefault(item["panel"], []).append(item)
    summary: dict[str, Any] = {
        "clean": _clean(by_panel),
        "controls": _controls(by_panel),
        "recall": _recall(by_panel),
        "date_accuracy": _dates(by_panel),
        "collateral": _collateral(by_panel),
        "recall_at_1pct_id_false_alarm": _fixed_rate(by_panel),
        "runtime": {
            panel: {
                "median_s": round(float(np.median([r["seconds"] for r in rows])), 4),
                "max_s": round(float(np.max([r["seconds"] for r in rows])), 4),
            }
            for panel, rows in by_panel.items()
        },
        "unmeasured_cases": {
            panel: sum(not r["measured"] for r in rows) for panel, rows in by_panel.items()
        },
    }
    summary["gates"] = gates(summary)
    return summary


def _clean(by_panel) -> dict[str, Any]:
    panel_level, id_level = {}, {}
    for panel, rows in by_panel.items():
        clean = [r for r in rows if r["group"] == "clean"]
        panel_level[panel] = _rate(sum(r["flagged"] > 0 for r in clean), len(clean))
        id_level[panel] = _rate(
            sum(r["flagged"] for r in clean), sum(r["ids_scanned"] for r in clean)
        )
    return {
        "panel_level": {"per_panel": panel_level, "pooled": _pooled(panel_level)},
        "id_level": {"per_panel": id_level, "pooled": _pooled(id_level)},
    }


def _controls(by_panel) -> dict[str, Any]:
    variants = sorted(
        {r["variant"] for rows in by_panel.values() for r in rows if r["group"] == "control"}
    )
    return {variant: _control_variant(by_panel, variant) for variant in variants}


def _control_variant(by_panel, variant: str) -> dict[str, Any]:
    attributable, any_flag, id_level = {}, {}, {}
    for panel, rows in by_panel.items():
        mine = [r for r in rows if r["variant"] == variant and r["touched"]]
        if not mine:
            continue
        attributable[panel] = _rate(
            sum(any(t["flagged"] for t in r["touched"]) for r in mine), len(mine)
        )
        any_flag[panel] = _rate(sum(r["flagged"] > 0 for r in mine), len(mine))
        touched = [t for r in mine for t in r["touched"]]
        id_level[panel] = _rate(sum(t["flagged"] for t in touched), len(touched))
    return {
        "attributable": {"per_panel": attributable, "pooled": _pooled(attributable)},
        "any_flag": {"per_panel": any_flag, "pooled": _pooled(any_flag)},
        "touched_ids": {"per_panel": id_level, "pooled": _pooled(id_level)},
    }


def _break_ids(rows):
    return [t for r in rows if r["group"] == "break" for t in r["touched"] if t["is_break"]]


def _recall(by_panel) -> dict[str, Any]:
    out: dict[str, Any] = {}
    axes = {
        "kind": lambda r: r["variant"],
        "when": lambda r: r["cell"].split("|")[1],
        "ids_broken": lambda r: r["cell"].split("|")[2],
        "kind_when": lambda r: "|".join(r["cell"].split("|")[:2]),
    }
    for axis, label in axes.items():
        groups: dict[str, dict[str, Any]] = {}
        for panel, rows in by_panel.items():
            for r in rows:
                if r["group"] != "break":
                    continue
                for t in r["touched"]:
                    slot = groups.setdefault(label(r), {}).setdefault(
                        panel, {"all": [0, 0], "scanned": [0, 0]}
                    )
                    slot["all"][0] += t["flagged"]
                    slot["all"][1] += 1
                    if t["scanned"]:
                        slot["scanned"][0] += t["flagged"]
                        slot["scanned"][1] += 1
        out[axis] = {}
        for name, panels in sorted(groups.items()):
            entry = {}
            for which in ("all", "scanned"):
                per = {p: _rate(*v[which]) for p, v in panels.items()}
                entry[which] = {"per_panel": per, "pooled": _pooled(per)}
            out[axis][name] = entry
    return out


def _dates(by_panel) -> dict[str, Any]:
    out = {}
    for panel, rows in by_panel.items():
        found = [t for t in _break_ids(rows) if t["flagged"]]
        error = [abs(t["flagged_position"] - t["position"]) for t in found]
        out[panel] = {
            "flagged": len(found),
            "exact": _rate(sum(e == 0 for e in error), len(error)),
            "within_1": _rate(sum(e <= 1 for e in error), len(error)),
            "within_2": _rate(sum(e <= 2 for e in error), len(error)),
        }
    return out


def _collateral(by_panel) -> dict[str, Any]:
    out = {}
    for panel, rows in by_panel.items():
        breaks = [r for r in rows if r["group"] == "break"]
        others = sum(r["ids_scanned"] - sum(t["scanned"] for t in r["touched"]) for r in breaks)
        out[panel] = _rate(sum(r["flagged_other"] for r in breaks), max(others, 0))
    return {"per_panel": out, "pooled": _pooled(out)}


def _fixed_rate(by_panel, rate: float = 0.01) -> dict[str, Any]:
    """Exploratory: switch_random recall at the p threshold flagging 1% of clean IDs."""
    out = {}
    for panel, rows in by_panel.items():
        clean = np.concatenate(
            [r["clean_p"] for r in rows if r["group"] == "clean" and r["clean_p"]] or [np.array([])]
        )
        if not len(clean):
            continue
        threshold = float(np.quantile(clean, rate))
        planted = [
            t
            for r in rows
            if r["variant"] == "switch_random"
            for t in r["touched"]
            if t["is_break"]
        ]
        hit = sum(t["p"] is not None and t["p"] <= threshold for t in planted)
        out[panel] = {"threshold_p": threshold, **_rate(hit, len(planted))}
    return {"per_panel": out, "pooled": _pooled(out)}


def gates(summary: dict[str, Any]) -> dict[str, Any]:
    clean = summary["clean"]["panel_level"]["pooled"]["rate"]
    controls = {
        name: value["attributable"]["pooled"]["rate"] for name, value in summary["controls"].items()
    }
    switch = summary["recall"]["kind"].get("switch_random", {}).get("all", {}).get("pooled", {})
    return {
        "G1_clean": {"value": clean, "line": 0.05, "passed": clean is not None and clean <= 0.05},
        "G2_controls": {
            name: {"value": v, "line": 0.05, "passed": v is not None and v <= 0.05}
            for name, v in controls.items()
        },
        "switch_random_recall": switch.get("rate"),
        "G3_below_half": sorted(
            name
            for name, v in summary["recall"]["kind"].items()
            if v["all"]["pooled"]["rate"] is not None and v["all"]["pooled"]["rate"] < 0.5
        ),
    }


# --- running it --------------------------------------------------------------


def frozen_settings() -> BreakSettings:
    """The frozen settings, refusing if the detector changed since the freeze."""
    if not FREEZE.exists():
        raise SystemExit("no freeze.json: freeze the detector and commit it before evaluating")
    freeze = json.loads(FREEZE.read_text())
    if sha256_file(DETECTOR) != freeze["breaks_py_sha256"]:
        raise SystemExit("paneldx/breaks.py differs from the frozen version; refusing")
    return BreakSettings(**freeze["settings"])


def _settings_and_output(args) -> tuple[BreakSettings, Path]:
    """Frozen settings and the one-time output folder for the evaluation; any for tuning."""
    if args.half == "evaluation":
        if args.settings != "{}" or args.scale != 1.0 or args.panels:
            raise SystemExit("the evaluation runs the plan as frozen: no overrides")
        out = EXPERIMENT / "evaluation"
        if out.exists():
            raise SystemExit(f"{out} exists: the evaluation runs once")
        return frozen_settings(), out
    return BreakSettings(**json.loads(args.settings)), args.out or Path("break_tuning")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--half", choices=("tuning", "evaluation"), required=True)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--panels", nargs="*", default=None)
    parser.add_argument("--settings", default="{}", help="JSON overrides (tuning only)")
    parser.add_argument("--scale", type=float, default=1.0, help="share of replicates (tuning)")
    parser.add_argument("--jobs", type=int, default=1, help="panels run in parallel processes")
    args = parser.parse_args(argv)

    spec = plan()
    settings, out = _settings_and_output(args)
    out.mkdir(parents=True, exist_ok=args.half != "evaluation")

    records: list[dict[str, Any]] = []
    started = time.time()
    entries = panels_for(args.half, args.panels)
    with ProcessPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        futures = [pool.submit(run_panel, e, spec, settings, args.scale) for e in entries]
        for entry, future in zip(entries, futures, strict=True):
            records.extend(future.result())
            print(f"{entry['id']} done", flush=True)
    summary = summarise(records)
    summary["meta"] = {
        "half": args.half,
        "settings": dataclasses.asdict(settings),
        "breaks_py_sha256": sha256_file(DETECTOR),
        "cases": len(records),
        "wall_seconds": round(time.time() - started, 1),
    }
    with (out / "cases.jsonl").open("w") as handle:
        for item in records:
            handle.write(json.dumps({k: v for k, v in item.items() if k != "clean_p"}) + "\n")
    (out / "summary.json").write_text(json.dumps(summary, indent=2, default=str) + "\n")
    print(json.dumps(summary["gates"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
