"""What paneldx 0.7.1 would have said on the 0.7.0 studies' spent panels.

Post hoc; the plan is validation/results/experiments/sensitivity_071/plan.md.

    python scripts/sensitivity_071.py run --v070 <checkout> --v071 <checkout> \
        --half-a <half-A panels> --held-out-2 <bundle> --held-out-3 <bundle> --work <dir>
    python scripts/sensitivity_071.py report --work <dir>

Each panel and version runs in its own process with that version's checkout
first on the path (an export without git works; name the commits with
--commit-v070 and --commit-v071), and the child refuses to start if it imported another
paneldx. Outcomes are one file each, so a stopped run resumes. Only verdicts,
reasons and counts are written, never a panel value.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import platform
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "validation" / "results" / "experiments" / "sensitivity_071"
HALF_A = ROOT / "validation" / "results" / "prevalence" / "half_a" / "v0.7.0"
LOCKED = {
    "held_out_2": ROOT / "validation/results/held_out_2/v0.6.0/stage1/cases.csv.gz",
    "held_out_3": ROOT / "validation/results/held_out_3/v0.7.0/stage1/none/cases.csv.gz",
}
N_SHUFFLES = 3  # the locked tests' Stage 1 setting
DAMAGE = {"positional_key_suspected", "partial_discontinuity", "entity_split_suspected"}
STATUSES = ("fail", "warn", "inconclusive", "pass", "refused", "error")


# ---------------------------------------------------------------- children


def check_version(code: Path) -> None:
    import paneldx

    found = Path(paneldx.__file__).resolve()
    if not found.is_relative_to(code.resolve()):
        raise SystemExit(f"imported {found}, not the paneldx of {code}")


def half_a_child(panel: str, data: Path, parsed: bool) -> dict:
    from scripts.prevalence import human_labelling, run_half

    candidate = next(c for c in run_half.half_candidates("A") if c["id"] == panel)
    ineligible, frame = run_half.eligibility(candidate, data)
    if ineligible:
        raise SystemExit(f"{panel} was eligible in the saved run but is {ineligible} here")
    time_col = candidate["time_column"]
    out: dict = {}
    if parsed:
        before = int(frame[time_col].nunique())
        keys, note = human_labelling.time_order(frame[time_col])
        frame = frame.assign(**{time_col: keys})
        out["time_order"] = note
        out["periods_before_after"] = [before, int(frame[time_col].nunique())]
        out["rows_without_a_period"] = int(keys.isna().sum())
    try:
        record = run_half.run_audit(candidate, frame)["key"]
    except ValueError as error:
        if "whose alphabetical order is not their order in time" in str(error):
            return out | {"status": "refused", "reason": "text_dates_out_of_order"}
        return out | {"status": "error", "reason": f"ValueError: {str(error)[:200]}"}
    except Exception as error:
        return out | {"status": "error", "reason": f"{type(error).__name__}: {str(error)[:200]}"}
    return out | {"status": record["status"], "reason": record["reason"]}


def locked_child(panel: str, data: Path, corruption: str) -> dict:
    import pandas as pd

    from paneldx import validate_key
    from validation.harness.corruptions import positional_rekey

    manifest = json.loads((ROOT / "validation/manifests/datasets.json").read_text())
    entry = next(d for d in manifest["datasets"] if d["id"] == panel)
    path = data / entry["file"]
    if hashlib.sha256(path.read_bytes()).hexdigest() != entry["sha256"]:
        raise SystemExit(f"{path} is not the registered file")
    frame = pd.read_csv(path, low_memory=False).drop(columns=entry.get("drop_columns", []))
    key, time_col = list(entry["entity_key"]), entry["time_column"]
    if corruption == "positional_rekey":
        done = positional_rekey(frame, key, time_col, 1.0, None)
        frame, key, time_col = done.df, done.key, done.time_column
    report = validate_key(frame, key, time_col, n_shuffles=N_SHUFFLES)
    return {"status": str(report.status), "reason": str(report.reason)}


# ---------------------------------------------------------------- driver


def outcome(work: Path, arm: str, name: str) -> Path:
    return work / arm / f"{name}.json"


def launch(code: Path, target: Path, arguments: list[str]) -> None:
    if target.exists():
        return  # resume: an outcome is never recomputed
    target.parent.mkdir(parents=True, exist_ok=True)
    command = [
        sys.executable,
        str(Path(__file__).resolve()),
        "child",
        "--code",
        str(code),
        "--result",
        str(target),
        *arguments,
    ]
    env = os.environ | {"PYTHONPATH": str(code)}
    done = subprocess.run(command, cwd=code, env=env, capture_output=True, text=True, check=False)
    if not target.exists():
        where = f"{target.parent.name}/{target.name}"
        raise SystemExit(f"{where} ended early:\n{done.stderr[-2000:]}")


def read(path: Path) -> dict:
    record: dict = json.loads(path.read_text())
    return record


def saved_half_a() -> dict[str, dict]:
    lines = (HALF_A / "outcomes.jsonl").read_text().splitlines()
    return {r["id"]: r for r in map(json.loads, filter(str.strip, lines)) if r.get("eligible")}


def code_sha(code: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted((code / "paneldx").rglob("*.py")):
        digest.update(str(path.relative_to(code)).encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def write_environment(a: argparse.Namespace, versions: dict[str, Path]) -> None:
    import numpy
    import pandas

    commits = {"control": a.commit_v070, "shipped": a.commit_v071}
    record = {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "pandas": pandas.__version__,
        "numpy": numpy.__version__,
        "code": {
            arm: {"commit": commits[arm], "paneldx_sha256": code_sha(code)}
            for arm, code in versions.items()
        },
    }
    (a.work / "environment.json").write_text(json.dumps(record, indent=1) + "\n")


Job = tuple[Path, Path, list[str]]


def half_a_jobs(a: argparse.Namespace, versions: dict[str, Path], panels: list[str]) -> list[Job]:
    return [
        (
            code,
            outcome(a.work, f"half_a_{arm}", p),
            ["--panel", p, "--data", str(a.half_a), "--part", "half_a"],
        )
        for arm, code in versions.items()
        for p in panels
    ]


def locked_jobs(a: argparse.Namespace, versions: dict[str, Path]) -> list[Job]:
    return [
        (
            code,
            outcome(a.work, f"{split}_{arm}", f"{p}.{corruption}"),
            ["--panel", p, "--data", str(data), "--part", corruption],
        )
        for split, data in (("held_out_2", a.held_out_2), ("held_out_3", a.held_out_3))
        for p in sorted({r["dataset_id"] for r in locked_rows(split)})
        for corruption in ("none", "positional_rekey")
        for arm, code in versions.items()
    ]


def parsed_jobs(a: argparse.Namespace, panels: list[str]) -> list[Job]:
    """The panels 0.7.1 refused, and those amendment A2 lists as out of time order."""
    shipped = {p: read(outcome(a.work, "half_a_shipped", p)) for p in panels}
    refused = {p for p, r in shipped.items() if r["status"] == "refused"}
    listed = {m["id"] for m in read(HALF_A / "amendment_a2/text_periods.json")["misordered"]}
    return [
        (
            a.v071,
            outcome(a.work, "half_a_parsed", p),
            ["--panel", p, "--data", str(a.half_a), "--part", "half_a_parsed"],
        )
        for p in sorted(refused | listed)
    ]


def launch_all(jobs: list[Job], workers: int) -> None:
    with ThreadPoolExecutor(workers) as pool:
        list(pool.map(lambda job: launch(*job), jobs))


def run(a: argparse.Namespace) -> None:
    versions = {"control": a.v070, "shipped": a.v071}
    a.work.mkdir(parents=True, exist_ok=True)
    write_environment(a, versions)
    panels = sorted(saved_half_a())
    launch_all(half_a_jobs(a, versions, panels) + locked_jobs(a, versions), a.workers)
    launch_all(parsed_jobs(a, panels), a.workers)


# ---------------------------------------------------------------- report


def locked_rows(split: str) -> list[dict]:
    import csv
    import gzip

    with gzip.open(LOCKED[split], "rt") as handle:
        kept = ("none", "positional_rekey")
        return [r for r in csv.DictReader(handle) if r["corruption"] in kept]


def wilson(k: int, n: int, z: float = 1.959964) -> list[float]:
    p, d = k / n, 1 + z * z / n
    centre = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(centre - half, 4), round(centre + half, 4)]


def half_a_report(work: Path) -> dict:
    saved = saved_half_a()
    control = {p: read(outcome(work, "half_a_control", p)) for p in saved}
    shipped = {p: read(outcome(work, "half_a_shipped", p)) for p in saved}
    redone = {
        p: read(outcome(work, "half_a_parsed", p))
        for p in saved
        if outcome(work, "half_a_parsed", p).exists()
    }
    parsed = shipped | redone
    pair = lambda r: (r["status"], r["reason"])  # noqa: E731
    differs = [p for p, r in saved.items() if pair(r["key"]) != pair(control[p])]
    arms = {}
    for name, arm in (("control", control), ("shipped", shipped), ("parsed", parsed)):
        counts = {s: sum(r["status"] == s for r in arm.values()) for s in STATUSES}
        fails = counts["fail"]
        arms[name] = {
            "n": len(arm),
            "counts": counts,
            "fail_share": round(fails / len(arm), 4),
            "fail_wilson95": wilson(fails, len(arm)),
        }
    changed = [
        {
            "id": p,
            "v070": pair(control[p]),
            "shipped": pair(shipped[p]),
            "parsed": pair(parsed[p]),
            **{k: v for k, v in redone.get(p, {}).items() if k not in ("status", "reason")},
        }
        for p in sorted(saved)
        if len({pair(control[p]), pair(shipped[p]), pair(parsed[p])}) > 1
    ]
    return {"control_differs_from_saved": differs, "arms": arms, "changed": changed}


def locked_report(work: Path) -> list[dict]:
    out = []
    for split in LOCKED:
        for r in locked_rows(split):
            name = f"{r['dataset_id']}.{r['corruption']}"
            old = read(outcome(work, f"{split}_control", name))
            new = read(outcome(work, f"{split}_shipped", name))
            out.append(
                {
                    "split": split,
                    "panel": r["dataset_id"],
                    "corruption": r["corruption"],
                    "saved": [r["status"], r["reason"]],
                    "control": [old["status"], old["reason"]],
                    "v071": [new["status"], new["reason"]],
                }
            )
    return out


def renumberings(cases: list[dict]) -> dict[str, int]:
    """How each version read one split's renumbered keys."""
    old, new = [r["control"] for r in cases], [r["v071"] for r in cases]
    return {
        "n": len(cases),
        "fail_v070": sum(status == "fail" for status, _ in old),
        "fail_v071": sum(status == "fail" for status, _ in new),
        "warn_naming_damage_v071": sum(
            status == "warn" and reason in DAMAGE for status, reason in new
        ),
    }


def locked_summary(locked: list[dict]) -> dict:
    documented = [r for r in locked if r["corruption"] == "none"]
    rekeys = [r for r in locked if r["corruption"] == "positional_rekey"]
    return {
        "locked_control_differs": [r for r in locked if r["saved"] != r["control"]],
        "documented_keys_failed_v071": sum(r["v071"][0] == "fail" for r in documented),
        "renumberings": {
            split: renumberings([r for r in rekeys if r["split"] == split]) for split in LOCKED
        },
    }


def report(work: Path) -> None:
    half, locked = half_a_report(work), locked_report(work)
    results = {
        "status": "post hoc sensitivity analysis; not preregistered",
        "environment": read(work / "environment.json"),
        "half_a": half,
        "locked_tests": {"summary": locked_summary(locked), "cases": locked},
    }
    (OUT / "results.json").write_text(json.dumps(results, indent=1) + "\n")
    (OUT / "results.md").write_text(markdown(results))


def markdown(r: dict) -> str:
    half, locked = r["half_a"], r["locked_tests"]
    lines = [
        "# What paneldx 0.7.1 would have said (post hoc, not preregistered)",
        "",
        "Generated by `scripts/sensitivity_071.py`; plan in `plan.md`. The registered results",
        "are those of 0.7.0 and do not change.",
        "",
        "## Prevalence half A",
        "",
        f"Control: {len(half['control_differs_from_saved'])} of {half['arms']['control']['n']} "
        "panels differ from the saved 0.7.0 status and reason.",
        "",
        "| Arm | " + " | ".join(STATUSES) + " | fail share (Wilson 95%) |",
        "|---" * (len(STATUSES) + 2) + "|",
    ]
    for name, arm in half["arms"].items():
        lo, hi = arm["fail_wilson95"]
        cells = " | ".join(str(arm["counts"][s]) for s in STATUSES)
        lines.append(f"| {name} | {cells} | {arm['fail_share']:.3f} [{lo:.3f}, {hi:.3f}] |")
    lines += [
        "",
        "Panels whose status or reason is not the same in all three arms:",
        "",
        "| Panel | 0.7.0 | 0.7.1 as shipped | 0.7.1, dates parsed |",
        "|---|---|---|---|",
    ]
    for c in half["changed"]:
        lines.append(
            f"| {c['id']} | "
            + " | ".join(" / ".join(c[k]) for k in ("v070", "shipped", "parsed"))
            + " |"
        )
    lines += [
        "",
        "## The two locked tests",
        "",
        f"Control: {len(locked['summary']['locked_control_differs'])} of "
        f"{len(locked['cases'])} cases differ from the saved ones.",
        "",
        "| Split | Panel | Key | 0.7.0 | 0.7.1 |",
        "|---|---|---|---|---|",
    ]
    for c in locked["cases"]:
        key = "documented" if c["corruption"] == "none" else "renumbered"
        lines.append(
            f"| {c['split']} | {c['panel']} | {key} | {' / '.join(c['control'])} | "
            f"{' / '.join(c['v071'])} |"
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("stage", choices=("run", "child", "report"))
    for name in (
        "v070",
        "v071",
        "half-a",
        "held-out-2",
        "held-out-3",
        "work",
        "code",
        "data",
        "result",
    ):
        p.add_argument(f"--{name}", type=lambda s: Path(s).resolve())
    p.add_argument("--commit-v070", default="not given")
    p.add_argument("--commit-v071", default="not given")
    p.add_argument("--panel")
    p.add_argument("--part")
    p.add_argument("--workers", type=int, default=4)
    a = p.parse_args()
    if a.stage == "run":
        run(a)
    elif a.stage == "report":
        report(a.work)
    else:
        check_version(a.code)
        if a.part.startswith("half_a"):
            record = half_a_child(a.panel, a.data, parsed=a.part == "half_a_parsed")
        else:
            record = locked_child(a.panel, a.data, a.part)
        a.result.write_text(json.dumps(record, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
