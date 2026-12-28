"""Run the prevalence study on one half, once, under the frozen plan.

validation/prevalence/plan_draft.md sections 1, 1.1, 1.2, 2.1 and 4, with the
0.7.0 freeze decisions (validation/freeze_0.7.0_draft.md section 1):

    python -m scripts.prevalence.run_half bundle --half A --data <data root> --dest <dir>
    python -m scripts.prevalence.run_half run    --half A --data <bundle> --out <dir> \
        [--shard K --shards 4] [--timeout 3600]
    python -m scripts.prevalence.run_half merge  --out <dir>
    python -m scripts.prevalence.run_half dev    --registry <json> --data <root> --out <dir>

`run` refuses every half but A, and refuses to start unless the code and the
policies match `validation/prevalence/freeze_A.json`. Each candidate runs in its
own process with a hard time limit. Outcomes are written one file per candidate,
so a stopped shard resumes where it stopped with identical settings. No panel
value is printed or recorded; only verdicts, reasons, column names and counts.
`dev` runs the same code on a registry of development panels and never reads
the prevalence registry.
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import math
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PREVALENCE = ROOT / "validation" / "prevalence"
FREEZE = PREVALENCE / "freeze_A.json"
SEED = 20261129
TIMEOUT = 3600
SHARDS = 4
HALVES = ("A",)  # half B stays closed until the 0.8.0 freeze (plan rule 7)

# Section 3 as checked at the 0.7.0 freeze: every reason the half-A settings can give.
EXPECTED = {
    "fail": {"duplicate_entity_period", "positional_key_detected", "entity_discontinuity"},
    "warn": {
        "weak_support",
        "persistence_only",
        "partial_discontinuity",
        "entity_split_suspected",
        "positional_key_suspected",
    },
    "inconclusive": {
        "insufficient_evidence",
        "no_within_entity_continuity",
        "no_linkage_information",
    },
    "pass": {"supported"},
}


# --------------------------------------------------------------------------
# Registry and freeze
# --------------------------------------------------------------------------


def load_json(path: Path) -> dict:
    return json.loads(path.read_text())


def half_candidates(half: str) -> list[dict]:
    if half not in HALVES:
        raise SystemExit(f"refusing half {half!r}: only {HALVES} may be run at 0.7.0")
    split = load_json(PREVALENCE / "split.json")["assignments"]
    candidates = load_json(PREVALENCE / "candidates.json")["candidates"]
    targets = load_json(PREVALENCE / "targets.json")["targets"]
    chosen = [c for c in candidates if split.get(c["id"]) == half]
    for c in chosen:
        c["_leakage"] = leakage_target(c, targets)
    return sorted(chosen, key=lambda c: c["id"])


def leakage_target(candidate: dict, targets: dict) -> dict | None:
    """Plan 1.1: S1 to S4 targets from the registry, 1.0.0 targets from targets.json."""
    if candidate.get("supplement"):
        if not candidate.get("target_column"):
            return None
        return {
            "target": candidate["target_column"],
            "set_aside": list(candidate.get("set_aside_columns") or []),
        }
    entry = targets.get(candidate["id"])
    if not entry or not entry.get("leakage_eligible"):
        return None
    return {
        "target": entry["target_column"],
        "set_aside": list(entry.get("set_aside_columns") or []),
    }


def code_sha256() -> str:
    """paneldx/ and this runner, so the run is tied to the frozen code without git."""
    digest = hashlib.sha256()
    files = [*sorted((ROOT / "paneldx").rglob("*.py")), Path(__file__).resolve()]
    for path in files:
        digest.update(str(path.relative_to(ROOT)).encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def policy_hashes() -> dict[str, str]:
    from paneldx.policy import DEFAULT_KEY_POLICY, DEFAULT_TRAP_POLICY

    out = {}
    for name, policy in (("key_policy", DEFAULT_KEY_POLICY), ("trap_policy", DEFAULT_TRAP_POLICY)):
        text = json.dumps(dataclasses.asdict(policy), sort_keys=True, default=str)
        out[name] = hashlib.sha256(text.encode()).hexdigest()
    return out


def check_freeze() -> dict:
    if not FREEZE.exists():
        raise SystemExit(f"refusing to run: {FREEZE} is missing (the freeze commit adds it)")
    freeze = load_json(FREEZE)
    problems = []
    if freeze.get("code_sha256") != code_sha256():
        problems.append("code_sha256 differs from this checkout")
    if freeze.get("policies") != policy_hashes():
        problems.append("policy hashes differ from the shipped defaults")
    if not freeze.get("release_commit"):
        problems.append("release_commit is not named")
    if problems:
        raise SystemExit("refusing to run against this freeze record:\n  " + "\n  ".join(problems))
    return freeze


def shard_of(candidate_id: str, shards: int) -> int:
    digest = hashlib.sha256(f"{SEED}:shard:{candidate_id}".encode()).hexdigest()
    return int(digest, 16) % shards


# --------------------------------------------------------------------------
# One candidate (runs in its own process)
# --------------------------------------------------------------------------


def panel_path(candidate: dict, data_root: Path) -> tuple[Path | None, str | None]:
    for f in candidate.get("files") or []:
        if f.get("name") == candidate["panel_file"] and f.get("local_path"):
            relative = Path(f["local_path"]).relative_to("tests/validation/data/prevalence")
            return data_root / relative, f.get("sha256")
    return None, None


def read_panel(path: Path):
    from scripts.prevalence.collect_kaggle_s2 import read_frame

    if path.suffix.lower() == ".pq":  # one OpenML file; the S2 reader would take it as CSV
        import pandas as pd

        return pd.read_parquet(path)
    return read_frame(path)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def as_list(columns) -> list[str]:
    return list(columns) if isinstance(columns, list) else [columns]


def eligibility(candidate: dict, data_root: Path):
    """Plan 2.1, in order; the first check that fails is the outcome."""
    path, registered = panel_path(candidate, data_root)
    if path is None or not path.exists():
        return "file_missing", None
    if registered and sha256_file(path) != registered:
        return "ineligible_changed_bytes", None
    try:
        frame = read_panel(path)
    except Exception as error:
        return f"unreadable:{type(error).__name__}", None
    needed = [*as_list(candidate["entity_column"]), candidate["time_column"]]
    if candidate.get("_leakage"):
        needed.append(candidate["_leakage"]["target"])
    if any(column not in frame.columns for column in needed):
        return "columns_missing", None
    key = as_list(candidate["entity_column"])
    per_entity = frame.groupby(key, dropna=True)[candidate["time_column"]].nunique()
    if per_entity.empty or per_entity.median() < 2:
        return "not_longitudinal", None
    return None, frame


def shape(frame, key: list[str], time_col: str) -> dict:
    """Plan 1.2, panel shape: the first per-entity statistics, after eligibility only."""
    data = frame.dropna(subset=[*key, time_col])
    periods = sorted(data[time_col].unique(), key=str)
    position = {p: i for i, p in enumerate(periods)}
    spans = data.assign(_pos=data[time_col].map(position)).groupby(key)["_pos"]
    count, low, high = spans.nunique(), spans.min(), spans.max()
    return {
        "entities": int(len(count)),
        "periods": int(len(periods)),
        "median_periods_per_entity": float(count.median()),
        "balanced": bool((count == len(periods)).all()),
        "share_entities_with_gaps": float(((high - low + 1) > count).mean()),
    }


def features_for(frame, key: list[str], time_col: str, leakage: dict) -> list[str]:
    import pandas as pd

    drop = {*key, time_col, leakage["target"], *leakage["set_aside"]}
    return [c for c in frame.columns if c not in drop and pd.api.types.is_numeric_dtype(frame[c])]


def number(value):
    if value is None:
        return None
    value = float(value)
    return None if math.isnan(value) or math.isinf(value) else value


def key_record(report) -> dict:
    status, reason = str(report.status), str(report.reason)
    record = {
        "status": status,
        "reason": reason,
        "verdict": report.verdict,
        "measurement": report.measurement,
        "n_entities": int(report.n_entities),
        "coverage": number(report.coverage),
        "duplicate_rate": number(report.duplicate_rate),
        "n_usable_cols": int(report.n_usable_cols),
        "evidence_frac": number(report.evidence_frac),
        "discontinuous_share": number(report.discontinuous_share),
        "row_index_columns": list(report.row_index_columns),
        "rank_lock_before": report.rank_lock_before,
        "verification": str(report.verification.outcome),
    }
    if reason not in EXPECTED.get(status, set()):
        record["counted_as"] = "error"
        record["unexpected"] = f"{status}/{reason} is not in the frozen table (plan section 3)"
    else:
        record["counted_as"] = status
    return record


def screen_record(report) -> dict | None:
    if report is None:
        return None
    return {
        "status": str(report.status),
        "verdict": report.verdict,
        "r2": number(getattr(report, "r2", None)),
        "n_features": int(getattr(report, "n_features", 0)),
        "top_contributors": [name for name, _ in getattr(report, "top_contributors", [])][:5],
    }


def run_audit(candidate: dict, frame) -> dict:
    from paneldx import audit

    key = candidate["entity_column"]
    time_col = candidate["time_column"]
    leakage = candidate.get("_leakage")
    kwargs = {"key": key, "nonlinear": True, "counters": True}
    if leakage:
        kwargs["target"] = leakage["target"]
        kwargs["features"] = features_for(frame, as_list(key), time_col, leakage)
    result = audit(frame, time_col, **kwargs)
    report = result.key_reports[0] if result.key_reports else None
    baseline = result.baseline
    return {
        "key": key_record(report)
        if report
        else {"counted_as": "error", "unexpected": "no key report"},
        "leakage": screen_record(result.leakage) if leakage else None,
        "nonlinear_leakage": screen_record(result.nonlinear_leakage) if leakage else None,
        "persistence": (
            {
                "status": str(baseline.status),
                "verdict": baseline.verdict,
                "target_autocorrelation": number(baseline.target_autocorrelation),
            }
            if leakage and baseline is not None
            else None
        ),  # fmt: skip
        "counters": list(result.counters.counters) if result.counters else [],
        "pack_suggestions": [
            {"pack": s.pack, "matched": dict(s.matched), "confident": bool(s.confident)}
            for s in result.pack_suggestions
        ],
    }


def pack_arm(candidate: dict, frame, suggestions: list[dict]) -> dict | None:
    """Freeze decision 1: a descriptive second key check with packs="auto"."""
    if not any(s["confident"] for s in suggestions):
        return None
    from paneldx import validate_key

    report = validate_key(frame, candidate["entity_column"], candidate["time_column"], packs="auto")
    return {
        "status": str(report.status),
        "reason": str(report.reason),
        "pack_before": report.pack_before,
    }


def examine_one(candidate: dict, data_root: Path) -> dict:
    out = {"id": candidate["id"], "leakage_eligible": bool(candidate.get("_leakage"))}
    started = time.monotonic()
    try:
        ineligible, frame = eligibility(candidate, data_root)
        if ineligible:
            return out | {"eligible": False, "ineligible": ineligible}
        out["eligible"] = True
        out["shape"] = shape(frame, as_list(candidate["entity_column"]), candidate["time_column"])
        out |= run_audit(candidate, frame)
        out["pack_arm"] = pack_arm(candidate, frame, out["pack_suggestions"])
    except Exception as error:
        out |= {"error": f"{type(error).__name__}: {str(error)[:300]}"}
    out["seconds"] = round(time.monotonic() - started, 1)
    return out


# --------------------------------------------------------------------------
# Driving a shard
# --------------------------------------------------------------------------


def outcome_path(out: Path, candidate_id: str) -> Path:
    return out / "outcomes" / f"{candidate_id}.json"


def run_child(candidate: dict, data: Path, out: Path, timeout: int, registry: Path | None) -> dict:
    target = outcome_path(out, candidate["id"])
    command = [sys.executable, "-m", "scripts.prevalence.run_half", "one",
               "--id", candidate["id"], "--data", str(data), "--result", str(target)]  # fmt: skip
    if registry is not None:
        command += ["--registry", str(registry)]
    try:
        subprocess.run(command, cwd=ROOT, timeout=timeout, check=False, capture_output=True)
    except subprocess.TimeoutExpired:
        record = {"id": candidate["id"], "eligible": True, "error": f"timeout: {timeout} s"}
        target.write_text(json.dumps(record, indent=1))
    if not target.exists():
        record = {"id": candidate["id"], "error": "child process ended without an outcome"}
        target.write_text(json.dumps(record, indent=1))
    return load_json(target)


def drive(candidates: list[dict], data: Path, out: Path, timeout: int, registry=None) -> None:
    (out / "outcomes").mkdir(parents=True, exist_ok=True)
    for i, candidate in enumerate(candidates, 1):
        if outcome_path(out, candidate["id"]).exists():
            continue  # resume: an outcome is never recomputed
        record = run_child(candidate, data, out, timeout, registry)
        label = (
            record.get("error")
            or record.get("ineligible")
            or record.get("key", {}).get("counted_as")
        )
        print(f"[{i}/{len(candidates)}] {candidate['id']}: {label}", flush=True)


def provenance(out: Path, freeze: dict | None, shard: int, shards: int) -> None:
    import paneldx

    record = {
        "paneldx_version": getattr(paneldx, "__version__", "unknown"),
        "code_sha256": code_sha256(),
        "policies": policy_hashes(),
        "freeze": freeze,
        "shard": shard,
        "shards": shards,
        "timeout_seconds": TIMEOUT,
        "python": sys.version,
    }
    (out / f"provenance_shard{shard}.json").write_text(json.dumps(record, indent=1))


def merge(out: Path) -> dict:
    records = [load_json(p) for p in sorted((out / "outcomes").glob("*.json"))]
    with (out / "outcomes.jsonl").open("w") as handle:
        for record in records:
            handle.write(json.dumps(record, sort_keys=True) + "\n")
    eligible = [r for r in records if r.get("eligible") and not r.get("error")]
    counts = {
        "registered": len(records),
        "ineligible": sum(1 for r in records if r.get("eligible") is False),
        "error": sum(1 for r in records if r.get("error")),
        "eligible_with_verdict": len(eligible),
    }
    for verdict in ("fail", "warn", "inconclusive", "pass", "error"):
        counts[f"key_{verdict}"] = sum(1 for r in eligible if r["key"].get("counted_as") == verdict)
    (out / "counts.json").write_text(json.dumps(counts, indent=1))
    return counts


def bundle(half: str, data_root: Path, dest: Path) -> int:
    """Copy one half's panel files only, so the other half is never opened."""
    copied = 0
    for candidate in half_candidates(half):
        path, _ = panel_path(candidate, data_root)
        if path is None or not path.exists():
            continue
        target = dest / path.relative_to(data_root)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
        copied += 1
    return copied


# --------------------------------------------------------------------------
# Command line
# --------------------------------------------------------------------------


def dev_candidates(registry: Path) -> list[dict]:
    """Development panels in the registry's format; never the prevalence registry."""
    if registry.resolve().parent == PREVALENCE.resolve():
        raise SystemExit("dev refuses the prevalence registry")
    candidates = load_json(registry)["candidates"]
    for c in candidates:
        c["_leakage"] = (
            {"target": c["target_column"], "set_aside": c.get("set_aside_columns", [])}
            if c.get("target_column") else None
        )  # fmt: skip
    return candidates


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("stage", choices=("bundle", "run", "one", "merge", "dev"))
    p.add_argument("--half", default="A")
    p.add_argument("--data", type=Path)
    p.add_argument("--dest", type=Path)
    p.add_argument("--out", type=Path)
    p.add_argument("--id")
    p.add_argument("--result", type=Path)
    p.add_argument("--registry", type=Path)
    p.add_argument("--shard", type=int, default=0)
    p.add_argument("--shards", type=int, default=SHARDS)
    p.add_argument("--timeout", type=int, default=TIMEOUT)
    a = p.parse_args(argv)
    if a.stage == "bundle":
        print(f"copied {bundle(a.half, a.data, a.dest)} panel files of half {a.half}")
    elif a.stage == "one":
        pool = dev_candidates(a.registry) if a.registry else half_candidates(a.half)
        candidate = next(c for c in pool if c["id"] == a.id)
        a.result.write_text(json.dumps(examine_one(candidate, a.data), indent=1))
    elif a.stage == "run":
        freeze = check_freeze()
        chosen = [c for c in half_candidates(a.half) if shard_of(c["id"], a.shards) == a.shard]
        a.out.mkdir(parents=True, exist_ok=True)
        provenance(a.out, freeze, a.shard, a.shards)
        drive(chosen, a.data, a.out, a.timeout)
    elif a.stage == "dev":
        drive(dev_candidates(a.registry), a.data, a.out, a.timeout, registry=a.registry)
        print(json.dumps(merge(a.out), indent=1))
    else:
        print(json.dumps(merge(a.out), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
