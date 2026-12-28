"""The locked test of paneldx 0.7.0 (protocol 3.35.0, run under 3.35.1) on `held_out_3`.

Protocol 3.35.1 changes how the run is executed, not what it measures: a
Stage 2 unit whose card cannot run the anchor is recorded as skipped, each unit
is written to disk as it finishes, `--deadline-hours` stops a job before
Kaggle's 12-hour limit, and the plan is cut into more shards.

    # the plan only: units, shards, plan hash; reads no data
    python -m validation.harness.locked_070 --plan-only --shards 4

    # one shard (a Kaggle job)
    python -m validation.harness.locked_070 --open-held-out-3 --shard 2/20 \
        --data-dir <bundle> --out <dir> --workers 4 --deadline-hours 11

    # combine the downloaded shard outputs; writes stage1/, packs.json, stage2/, gates.json
    python -m validation.harness.locked_070 --open-held-out-3 --merge --shards-dir <dir> --out <dir>

The design is validation/held_out_3/plan.json (written from
validation/freeze_0.7.0_draft.md section 3):

- **Stage 1**: the `cases.py` benchmark on the nine panels, development profile
  (seeds 0-9, 3 shuffles, every level), in three arms on identical cases:
  `none` (no pack, 0.7.0's default), `auto` (`packs="auto"`) and `named` (each
  panel's domain pack named, `NAMED`). Per panel, a `packs` unit records each
  arm's pack runs on the documented key, `suggest_packs`, and the numeric-only
  view (every column renamed, non-numeric columns dropped) under `auto`.
- **Stage 2**: on `fdic_banks`, `nces_ccd_wa` and `faostat_crops`, the source
  error is *measured* as the guide tells users: a source card (`paneldx.sources`,
  one-sided Clopper-Pearson, delta 0.01) on m = 60 random in-scope IDs; the fail
  test then runs on the remaining IDs at the card's bound, in the 3.33.0 cells,
  budgets 10/20/30, 2,000 designs per cell, through `paneldx.anchor.draw_anchor`
  as a user runs it: arm `none` (uniform) and arm `paneldx` (the CLI's default
  suspicion, `suspicion_from` on a `validate_key` report with the CLI's policy
  for each fail rule).

Every unit's randomness comes from its identity, so shards are disjoint, cover
the plan, and a merged sharded run equals an unsharded one except for runtimes.
Nothing runs without `--open-held-out-3`, and nothing runs on a data directory
whose files differ from `bundle.json` and the SHA-256s in the manifest.
"""

from __future__ import annotations

import argparse
import dataclasses
import gzip
import hashlib
import json
import os
import random
import sys
import time
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from dataclasses import asdict, replace
from datetime import UTC, datetime
from functools import partial
from pathlib import Path

import numpy as np
import pandas as pd

import paneldx
from paneldx import KeyValidationPolicy
from paneldx import __version__ as paneldx_version
from paneldx.anchor import population, suspicion_from
from paneldx.lookup import WINDOW_FROM_FIRST, LookupRule
from paneldx.packs import NOT_RUN, suggest_packs
from paneldx.sources import make_card
from validation.harness import cases as benchmark
from validation.harness import gate_a
from validation.harness import locked_final as lf
from validation.harness import real_source_anchor as rsa
from validation.harness.heldout3_sources import (
    EXTRACT_FILES,
    SPECS,
    crosswalk,
    in_scope,
    official_for,
    stage2_frame,
)
from validation.manifest import HELD_OUT_3_ROLES, ROOT, load_manifest, sha256_file

AMENDMENT = "3.35.1"
ROLE = next(iter(HELD_OUT_3_ROLES))
BUNDLE_FILE = "bundle.json"
SEED = 20261129
STAGE1_PROFILE: dict = {**benchmark.PROFILES["development"], "roles": [ROLE]}
ARMS1 = ("none", "auto", "named")
NAMED: dict[str, list[str]] = {  # freeze draft 3.1, from the registration's domains
    "faostat_crops": ["geography"],
    "irs_soi_county": ["geography"],
    "fdic_banks": ["finance"],
    "ncua_credit_unions": ["finance"],
    "cms_nursing_homes": ["hospital"],
    "eicu_demo_labs": ["hospital", "lab"],
    "nces_ccd_wa": ["education_hr"],
    "ipeds_institutions": ["education_hr"],
    "gss_panel_2010": ["education_hr"],
}
STAGE2_PANELS = ("fdic_banks", "nces_ccd_wa", "faostat_crops")
CARD_IDS = 60
CARD_DELTA = 0.01
ARMS2 = ("none", "paneldx")
CELLS = rsa.CELLS
BUDGETS = rsa.BUDGETS
RULES = rsa.RULES
CORRUPTION_SEEDS = rsa.CORRUPTION_SEEDS
PACK_FAIL = "pack_rule_broken"
PACK_WARN = "pack_rule_violated"
CODE_SCOPES = ("paneldx", "validation/harness", "validation/manifest.py")


# --------------------------------------------------------------------------
# The plan
# --------------------------------------------------------------------------


def held_out_3_datasets(manifest: dict) -> list[dict]:
    found = [d for d in manifest["datasets"] if d["role"] == ROLE]
    if sorted(d["id"] for d in found) != sorted(NAMED):
        raise SystemExit(f"held_out_3 in the manifest is not the nine registered panels: {found}")
    return sorted(found, key=lambda d: d["id"])


def stage1_items(datasets: list[dict], protocol: dict) -> list[tuple]:
    """benchmark.work_plan's items, without its held_out_3 lock (this is the runner it names)."""
    specs = {spec["id"]: spec for spec in protocol["corruption_tests"]}
    plan = []
    for di, dataset in enumerate(datasets):
        plan.append(((di, 0), dataset, None, None, None))
        cases = benchmark._corruption_plan(dataset["id"], specs, STAGE1_PROFILE)
        for ci, (name, level, seed, _rng) in enumerate(cases, start=1):
            plan.append(((di, ci), dataset, name, level, seed))
    return plan


def stage2_units() -> list[list]:
    units: list[list] = []
    for panel in STAGE2_PANELS:
        units.append(["card", panel])
        for name, kind, _ in CELLS:
            seeds = (0,) if kind in ("clean", "rekey") else CORRUPTION_SEEDS
            units.extend(["stage2", panel, name, int(s)] for s in seeds)
    return units


def plan_units(manifest: dict, protocol: dict) -> tuple[list[list], list[tuple | None]]:
    datasets = held_out_3_datasets(manifest)
    units: list[list] = [["packs", d["id"]] for d in datasets]
    items: list[tuple | None] = [None] * len(units)
    for arm in ARMS1:
        for item in stage1_items(datasets, protocol):
            (_, ci), dataset, name, level, seed = item
            units.append(["stage1", arm, dataset["id"], ci, name, level, seed])
            items.append(item)
    for unit in stage2_units():
        units.append(unit)
        items.append(None)
    return units, items


def plan_sha(units: list[list]) -> str:
    return hashlib.sha256(json.dumps(units, sort_keys=True).encode()).hexdigest()


def code_sha256() -> str:
    digest = hashlib.sha256()
    for scope in CODE_SCOPES:
        path = ROOT / scope
        files = sorted(path.rglob("*.py")) if path.is_dir() else [path]
        for f in files:
            digest.update(str(f.relative_to(ROOT)).encode())
            digest.update(f.read_bytes())
    return digest.hexdigest()


# --------------------------------------------------------------------------
# The bundle
# --------------------------------------------------------------------------


def verify_bundle(data_dir: Path, datasets: list[dict]) -> dict:
    path = data_dir / BUNDLE_FILE
    if not path.exists():
        raise SystemExit(f"{data_dir} has no {BUNDLE_FILE}")
    bundle = json.loads(path.read_text())
    problems = []
    for name, info in bundle["files"].items():
        target = data_dir / name
        if not target.exists():
            problems.append(f"{name} is missing")
        elif sha256_file(target) != info["sha256"]:
            problems.append(f"{name} does not match its sha256 in {BUNDLE_FILE}")
    for d in datasets:
        if bundle["files"].get(d["file"], {}).get("sha256") != d["sha256"]:
            problems.append(f"{d['file']} is not the file registered for {d['id']}")
    problems += [
        f"{f} (second source) is not in the bundle"
        for f in EXTRACT_FILES
        if f not in bundle["files"]
    ]
    if problems:
        raise SystemExit("refusing to run on this data directory:\n  " + "\n  ".join(problems))
    return dict(bundle)


def read_panel(dataset: dict, data_dir: Path) -> pd.DataFrame:
    frame = pd.read_csv(data_dir / dataset["file"], low_memory=False)
    return frame.drop(columns=dataset.get("drop_columns", []))


# --------------------------------------------------------------------------
# Stage 1
# --------------------------------------------------------------------------


def arm_kwargs(arm: str, panel: str) -> dict:
    if arm == "none":
        return {}
    if arm == "auto":
        return {"packs": "auto"}
    return {"packs": list(NAMED[panel])}


def run_stage1(arm: str, item: tuple) -> dict:
    dataset = item[1]
    benchmark.validate_key = partial(paneldx.validate_key, **arm_kwargs(arm, dataset["id"]))
    try:
        _, case, note = benchmark.run_one(item)
    finally:
        benchmark.validate_key = paneldx.validate_key
    return {"case": None if case is None else asdict(case), "note": note}


def numeric_view(frame: pd.DataFrame, key: list[str], time_col: str) -> tuple:
    """Every name removed: key columns k1.., time t, numeric columns x1..; others dropped."""
    rename = {c: f"k{i}" for i, c in enumerate(key, 1)} | {time_col: "t"}
    numeric = [
        c for c in frame.columns if c not in rename and pd.api.types.is_numeric_dtype(frame[c])
    ]
    rename |= {c: f"x{i}" for i, c in enumerate(numeric, 1)}
    view = frame[list(rename)].rename(columns=rename)
    return view, list(rename.values())[: len(key)], "t"


def _suggestions(frame, key, time_col) -> list[dict]:
    return [dataclasses.asdict(s) for s in suggest_packs(frame, key, time_col)]


def _pack_record(report) -> dict:
    runs = report.packs.runs if report.packs is not None else []
    applied = [
        f"{run.pack}.{r.rule}"
        for run in runs
        for r in run.results
        if r.outcome != NOT_RUN and r.key_dependent
    ]
    return {
        "status": report.status,
        "reason": report.reason,
        "pack_before": report.pack_before,
        "key_rules_applied": applied,
        "packs": report.packs.to_dict() if report.packs is not None else None,
    }


def run_packs(dataset: dict, frame: pd.DataFrame) -> dict:
    key, tc = list(dataset["entity_key"]), dataset["time_column"]
    out: dict = {"suggestions": _suggestions(frame, key, tc), "arms": {}}
    for arm in ARMS1:
        report = paneldx.validate_key(
            frame, key, tc, n_shuffles=3, **arm_kwargs(arm, dataset["id"])
        )
        out["arms"][arm] = _pack_record(report)
    view, vkey, vtc = numeric_view(frame, key, tc)
    report = paneldx.validate_key(view, vkey, vtc, n_shuffles=3, packs="auto")
    out["numeric_view"] = {
        "columns": list(view.columns),
        "suggestions": _suggestions(view, vkey, vtc),
        "auto": _pack_record(report),
    }
    return out


# --------------------------------------------------------------------------
# Stage 2: the measured source card, then the fail test on the other IDs
# --------------------------------------------------------------------------


def lookup_rule(spec) -> LookupRule:
    return LookupRule(tuple(spec.checks), window=WINDOW_FROM_FIRST)


def card_sample(ids: list) -> list:
    """m = 60 IDs, uniform without replacement, seeded and ordered by the IDs' text."""
    ordered = sorted(ids, key=str)
    return random.Random(f"{SEED}:card").sample(ordered, min(CARD_IDS, len(ordered)))


@dataclasses.dataclass(frozen=True)
class Stage2:
    ctx: lf.Context  # the remaining IDs, with spec.stated_source_error = the card's bound
    card: dict
    scope: dict


def build_stage2(panel: str, frame: pd.DataFrame, data_dir: Path) -> Stage2:
    spec = SPECS[panel]
    frame = stage2_frame(panel, frame)
    official = official_for(panel, data_dir)
    ids = list(pd.unique(frame[spec.key]))
    cw = crosswalk(panel, ids, data_dir)
    scoped = in_scope(ids, cw, official)
    frame = frame[frame[spec.key].isin(set(scoped))].reset_index(drop=True)
    full = lf.make_context(spec, frame, official, cw)
    sample = card_sample(list(full.clean))
    alarms = [str(i) for i in sample if full.clean[i].not_one_entity]
    card = make_card(
        card_id=f"held_out_3:{panel}",
        panel=panel,
        panel_issuer=panel,
        source=spec.official_file,
        variable=",".join(c.panel for c in spec.checks),
        rule=lookup_rule(spec),
        split="held_out_3",
        false_alarm_ids=alarms,
        n_ids=len(sample),
        delta=CARD_DELTA,
    )
    rest = frame[~frame[spec.key].isin(set(sample))].reset_index(drop=True)
    measured = replace(spec, stated_source_error=float(card.false_alarm_ucb))
    ctx = lf.make_context(measured, rest, official, cw)
    record = {
        "n_ids": card.n_ids,
        "false_alarms": card.false_alarms,
        "false_alarm_ids": list(card.false_alarm_ids),
        "false_alarm_ucb": card.false_alarm_ucb,
        "usable": card.usable(),
        "rule_hash": card.rule_hash,
        "sample_ids": [str(i) for i in sample],
        "clauses": {str(i): full.clean[i].clause for i in sample if full.clean[i].not_one_entity},
    }
    scope = {
        "panel_ids": len(ids),
        "resolved": len(cw),
        "in_scope": len(scoped),
        "card_ids": len(sample),
        "remaining_ids": len(ctx.clean),
    }
    return Stage2(ctx, record, scope)


def default_suspicion(frame: pd.DataFrame, key: str, tc: str, rule: str) -> tuple:
    """What `paneldx anchor` passes as scores: suspicion_from on a validate_key report,
    with the break scan on under independent errors only (paneldx/cli.py `_draw`)."""
    breaks = True if rule == "independent" else None
    policy = KeyValidationPolicy()
    if breaks is not None:
        policy = replace(policy, break_scan=breaks)
    ids = population(frame, [key], tc)
    report = paneldx.validate_key(frame, [key], tc, policy=policy)
    scores, note = suspicion_from(report, ids)
    return (None if scores is None else dict(zip(ids, scores, strict=True))), note


def run_shipped_rule(frame, s, answers, scores, budget, designs, seed_base, e, rule) -> dict:
    by_text = {str(i): bool(v) for i, v in answers.items()}
    out = {"fail": 0, "verified": 0, "all_uniform": 0, "asked": 0, "designs": designs}
    for k in range(designs):
        anchor = lf.draw_anchor(
            frame,
            s.key,
            s.time_column,
            scores=scores,
            budget=budget,
            seed=seed_base + k,
            source_error=e,
            alpha=lf.ALPHA,
            verify_share=lf.VERIFY_SHARE,
            independent_errors=rule == "independent",
        )
        d = anchor.design
        res = rsa.fast_estimate(d, np.array([by_text[i] for i in d.ids]), e)
        if k < lf.CHECK_AGAINST_SCORE:
            lf._check_shipped(anchor, by_text, res, rule)
        out["fail"] += res.fail(rule)
        out["verified"] += res.verified(rule)
        out["all_uniform"] += d.uniform_share == 1.0
        out["asked"] += res.asked
    return out


def run_stage2_unit(st: Stage2, cell_name: str, seed: int) -> dict:
    ctx = st.ctx
    s = ctx.spec
    _, kind, level = next(c for c in CELLS if c[0] == cell_name)
    df = lf.corrupt(ctx, kind, level, seed)
    df[s.key] = df[s.key].astype(object)
    ans_full = ctx.oracle(df)
    truth = rsa.damaged_ids(df, s.key, ctx.sizes)
    ids = list(ans_full)
    answers = {i: ans_full[i].not_one_entity for i in ids}
    diag: dict = {"truth": [], "oracle_no": [], "sens": [], "spec_err": [], "clauses": {}}
    rsa._record_lookup(diag, ans_full, ids, np.array([truth[i] for i in ids]))
    visible = df.drop(columns=[rsa.ORIGIN])
    frame = visible[[s.key, s.time_column]]
    designs = lf.designs_for(kind)
    results, notes = {}, {}
    for rule in RULES:
        scores, notes[rule] = default_suspicion(visible, s.key, s.time_column, rule)
        for arm_index, (arm, arm_scores) in enumerate((("none", None), ("paneldx", scores))):
            for budget in BUDGETS:
                seed_base = 1_000_000 * (seed + 1) + 1000 * budget + arm_index
                results[f"{arm}|{budget}|{rule}"] = run_shipped_rule(
                    frame,
                    s,
                    answers,
                    arm_scores,
                    budget,
                    designs,
                    seed_base,
                    s.stated_source_error,
                    rule,
                )
    return {
        "ids": len(ids),
        "damaged": int(sum(truth.values())),
        "diag": diag,
        "suspicion_notes": notes,
        "results": results,
    }


# --------------------------------------------------------------------------
# Running a shard
# --------------------------------------------------------------------------

_STATE: dict = {}


def _init(data_dir: Path) -> None:
    benchmark._init_worker(STAGE1_PROFILE, KeyValidationPolicy(), data_dir)
    _STATE.clear()
    _STATE["data_dir"] = data_dir
    _STATE["datasets"] = {d["id"]: d for d in held_out_3_datasets(load_manifest())}


def _frame(panel: str) -> pd.DataFrame:
    if ("frame", panel) not in _STATE:
        dataset = _STATE["datasets"][panel]
        frame = read_panel(dataset, _STATE["data_dir"])
        _STATE[("frame", panel)] = frame
        benchmark._PANELS[panel] = (frame, dataset["sha256"])  # bypasses load_panel's lock
    frame: pd.DataFrame = _STATE[("frame", panel)]
    return frame


def _stage2(panel: str) -> Stage2:
    if ("stage2", panel) not in _STATE:
        _STATE[("stage2", panel)] = build_stage2(panel, _frame(panel), _STATE["data_dir"])
    st: Stage2 = _STATE[("stage2", panel)]
    return st


def run_unit(task: tuple) -> dict:
    index, unit, item = task
    started = time.perf_counter()
    kind = unit[0]
    if kind == "packs":
        out = run_packs(_STATE["datasets"][unit[1]], _frame(unit[1]))
    elif kind == "stage1":
        _frame(unit[2])
        out = run_stage1(unit[1], item)
    elif kind == "card":
        st = _stage2(unit[1])
        out = {"card": st.card, "scope": st.scope, "clean_record": lf.clean_record(st.ctx)}
    else:
        st = _stage2(unit[1])
        # A card bound of 0.5 or more cannot run the anchor (paneldx.sources.MAX_USABLE_RATE);
        # plan.json G1 counts the panel as violated, so its fail test is recorded, not run.
        out = (
            run_stage2_unit(st, unit[2], unit[3])
            if st.card["usable"]
            else {"skipped": "card_unusable", "results": {}}
        )
    return {"index": index, "unit": unit, "seconds": round(time.perf_counter() - started, 3), **out}


def _pool(tasks: list[tuple], data_dir: Path, workers: int, keep, deadline: float | None):
    with ProcessPoolExecutor(max_workers=workers, initializer=_init, initargs=(data_dir,)) as pool:
        pending = {pool.submit(run_unit, task) for task in tasks}
        while pending:
            finished, pending = wait(pending, timeout=60, return_when=FIRST_COMPLETED)
            for future in finished:
                keep(future.result())
            if deadline is not None and time.time() > deadline:
                for future in pending:
                    future.cancel()
                for future in wait(pending)[0]:
                    if not future.cancelled():
                        keep(future.result())
                return


def run_tasks(
    tasks: list[tuple], data_dir: Path, workers: int, log: Path | None = None,
    deadline: float | None = None,
) -> list[dict]:  # fmt: skip
    """Every task's result, in index order. Each result is appended to `log` as it
    finishes, so a job stopped early keeps what it did; after `deadline` (a
    time.time() value) no further task starts and the run stops without a result."""
    done: list[dict] = []

    def keep(result: dict) -> None:
        done.append(result)
        if log is not None:
            with log.open("a") as handle:
                handle.write(json.dumps(result) + "\n")

    if workers <= 1:
        _init(data_dir)
        for task in tasks:
            if deadline is not None and time.time() > deadline:
                break
            keep(run_unit(task))
    else:
        _pool(tasks, data_dir, workers, keep, deadline)
    if len(done) < len(tasks):
        where = f"; each is in {log}" if log else ""
        raise SystemExit(f"deadline reached: {len(done)} of {len(tasks)} units done{where}")
    return sorted(done, key=lambda r: r["index"])


FREEZE = ROOT / "validation" / "held_out_3" / "freeze.json"


def check_freeze(units: list[list], bundle: dict) -> dict:
    """Refuse unless code, plan and bundle are the ones held_out_3/freeze.json fixed."""
    if not FREEZE.exists():
        raise SystemExit(
            f"{FREEZE.relative_to(ROOT)} is missing: the split opens only after the freeze"
        )
    freeze = json.loads(FREEZE.read_text())
    problems = [
        f"{name} is {now[:12]}, the freeze fixed {freeze[name][:12]}"
        for name, now in (("code_sha256", code_sha256()), ("plan_sha256", plan_sha(units)))
        if freeze.get(name) != now
    ]
    if freeze.get("bundle_files") != bundle["files"]:
        problems.append("the bundle differs from the one the freeze fixed")
    if problems:
        raise SystemExit("refusing to open held_out_3:\n  " + "\n  ".join(problems))
    return dict(freeze)


def run_shard(args: argparse.Namespace) -> Path:
    manifest = load_manifest()
    protocol = json.loads(benchmark.PROTOCOL.read_text())
    bundle = verify_bundle(args.data_dir, held_out_3_datasets(manifest))
    units, items = plan_units(manifest, protocol)
    check_freeze(units, bundle)
    k, n = args.shard
    chosen = lf.shard_indices(len(units), k, n)
    opened = datetime.now(UTC).isoformat(timespec="seconds")
    print(f"shard {k}/{n}: {len(chosen)} of {len(units)} units, workers {args.workers}")
    started = time.time()
    shards_dir = args.out / "shards"
    shards_dir.mkdir(parents=True, exist_ok=True)
    log = shards_dir / f"shard-{k:02d}-of-{n:02d}.partial.jsonl"
    log.unlink(missing_ok=True)
    deadline = None if args.deadline_hours is None else started + 3600 * args.deadline_hours
    tasks = [(i, units[i], items[i]) for i in chosen]
    results = run_tasks(tasks, args.data_dir, args.workers, log, deadline)
    record = {
        "format": "paneldx-locked-070-shard",
        "amendment": AMENDMENT,
        "shard": [k, n],
        "plan_sha256": plan_sha(units),
        "units_in_plan": len(units),
        "code_sha256": code_sha256(),
        "bundle_files": bundle["files"],
        "held_out_3_opened_at": opened,
        "elapsed_seconds": round(time.time() - started, 1),
        "environment": lf.environment(),
        "results": results,
    }
    out = shards_dir / f"shard-{k:02d}-of-{n:02d}.json.gz"
    with gzip.open(out, "wt") as handle:
        json.dump(record, handle)
    log.unlink()  # every unit is in the shard file now
    print(f"wrote {out} in {record['elapsed_seconds']} s")
    return Path(out)


# --------------------------------------------------------------------------
# Merging and the gates (freeze draft 3.3)
# --------------------------------------------------------------------------


def wilson(k: int, n: int, z: float = 1.959964) -> list[float] | None:
    if n == 0:
        return None
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / (1 + z * z / n)
    return [max(0.0, centre - half), min(1.0, centre + half)]


def _cases(results: list[dict], arm: str) -> list[dict]:
    return [
        r["case"] for r in results if r["unit"][0] == "stage1" and r["unit"][1] == arm and r["case"]
    ]


def gate_h1(cases: dict[str, list[dict]]) -> dict:
    """Packs do no harm: share of correct-key cases a pack rule turned into warn."""
    out: dict = {"panels": {}, "pack_fails": 0}
    for arm in ("auto", "named"):
        for panel in NAMED:
            mine = [
                c
                for c in cases[arm]
                if c["dataset_id"] == panel and c["expectation"] == benchmark.KEY_CORRECT
            ]
            k = sum(c["reason"] == PACK_WARN for c in mine)
            ci = wilson(k, len(mine))
            out["panels"][f"{arm}|{panel}"] = {
                "pack_warn": k,
                "correct_key_cases": len(mine),
                "wilson95": ci,
                "violated": bool(ci and ci[0] > 0.05),
            }
        out["pack_fails"] += sum(c["reason"] == PACK_FAIL for c in cases[arm])
    out["met"] = not any(v["violated"] for v in out["panels"].values()) and not out["pack_fails"]
    return out


def _accepted(cases: list[dict], panels: set[str]) -> tuple[int, int]:
    broken = [
        c for c in cases if c["dataset_id"] in panels and c["expectation"] == benchmark.BROKEN_KEY
    ]
    return sum(c["status"] == "pass" for c in broken), len(broken)


def gate_h2(cases: dict[str, list[dict]], packs: dict) -> dict:
    """Packs help: pass-only acceptance of a broken key, named vs none, pooled over
    the panels where the named arm applied at least one key rule.

    Registered on `pass` alone, and kept so; it is not the reason-aware unsafe
    acceptance the other summaries report (metrics.PASS_OR_WARN names all three).
    """
    applied = {p for p, rec in packs.items() if rec["arms"]["named"]["key_rules_applied"]}
    out: dict = {"panels_with_a_rule": sorted(applied)}
    for arm in ARMS1:
        k, n = _accepted(cases[arm], applied)
        out[arm] = {"pass_on_broken": k, "broken_cases": n, "rate": k / n if n else None}
    none, named = out["none"]["rate"], out["named"]["rate"]
    out["drop"] = None if none is None or named is None else none - named
    out["met"] = bool(out["drop"] is not None and out["drop"] >= 0.10)
    return out


def report_h3(cases: dict[str, list[dict]]) -> dict:
    out = {}
    for arm in ARMS1:
        counted = [c for c in cases[arm] if c["expectation"] != benchmark.NO_EFFECT]
        k = sum(c["status"] == "inconclusive" for c in counted)
        out[arm] = {
            "inconclusive": k,
            "cases": len(counted),
            "share": k / len(counted) if counted else None,
        }
    return out


def gate_h4(packs: dict) -> dict:
    wrong = {
        p: [s["pack"] for s in rec["suggestions"] if s["confident"] and s["pack"] not in NAMED[p]]
        for p, rec in packs.items()
    }
    numeric = {
        p: [s["pack"] for s in rec["numeric_view"]["suggestions"] if s["confident"]]
        for p, rec in packs.items()
    }
    applied = {p: rec["numeric_view"]["auto"]["key_rules_applied"] for p, rec in packs.items()}
    return {
        "confident_wrong": {p: v for p, v in wrong.items() if v},
        "numeric_view_confident": {p: v for p, v in numeric.items() if v},
        "numeric_view_rules_applied": {p: v for p, v in applied.items() if v},
        "met": not any(wrong.values()) and not any(numeric.values()) and not any(applied.values()),
    }


def merge_stage2(results: list[dict]) -> dict:
    out: dict = {"panels": {}}
    for panel in STAGE2_PANELS:
        card = next(r for r in results if r["unit"] == ["card", panel])
        cells: dict = {}
        for r in results:
            if r["unit"][0] != "stage2" or r["unit"][1] != panel:
                continue
            cell = cells.setdefault(r["unit"][2], {})
            for name, v in r["results"].items():
                acc = cell.setdefault(name, {"fail": 0, "verified": 0, "designs": 0})
                for f in ("fail", "verified", "designs"):
                    acc[f] += v[f]
        for cell in cells.values():
            for acc in cell.values():
                acc["fail_rate"] = acc["fail"] / acc["designs"]
                acc["fail_wilson95"] = wilson(acc["fail"], acc["designs"])
        out["panels"][panel] = {
            "card": card["card"],
            "scope": card["scope"],
            "clean_record": card["clean_record"],
            "cells": cells,
        }
    return out


def gates_stage2(stage2: dict) -> dict:
    out = {}
    for panel, rec in stage2["panels"].items():
        clean = rec["cells"].get("clean", {})
        g1 = {name: v["fail_wilson95"] for name, v in clean.items() if name.endswith("|robust")}
        g1_violated = [n for n, ci in g1.items() if ci and ci[0] > 0.05]
        power = {
            c: rec["cells"].get(c, {}).get("paneldx|30|robust", {}).get("fail_rate")
            for c in ("partial_first_20", "late_window_20")
        }
        out[panel] = {
            "card_e": rec["card"]["false_alarm_ucb"],
            "card_usable": rec["card"]["usable"],
            "G1": {
                "clean_false_fail_wilson95": g1,
                "violated": g1_violated,
                "met": rec["card"]["usable"] and not g1_violated,
            },
            "G2": {
                "evaluable": rec["card"]["usable"],
                "fail_rate_budget30_paneldx_robust": power,
                "met": all(v is not None and v >= 0.5 for v in power.values()),
            },
        }
    return out


def write_stage1(out: Path, results: list[dict], protocol, manifest, shards, units) -> bool | None:
    green = None
    for arm in ARMS1:
        cases = [benchmark.Case(**c) for c in _cases(results, arm)]
        summaries = benchmark.dataset_summaries(cases)
        summary = benchmark.overall(summaries, cases)
        # The numbers were computed on the shards' runtime; this machine only
        # added them up, and is recorded apart as the aggregation runtime.
        env = {
            **benchmark.environment("development", STAGE1_PROFILE),
            **runtime_of(shards),
            "platform": shards[0]["environment"].get("platform"),
            "roles": [ROLE],
            "arm": arm,
            "aggregated_on": lf.environment(),
        }
        failures = benchmark.collect_failures(cases, summaries)
        run = {
            "profile": "development settings (locked_070.STAGE1_PROFILE), role held_out_3",
            "arm": arm,
            "protocol_version": protocol["protocol_version"],
            "manifest_version": manifest["manifest_version"],
            "paneldx_version": paneldx_version,
            "held_out_3_opened_at": min(s["held_out_3_opened_at"] for s in shards),
            "held_out_3_opened_under": f"protocol {AMENDMENT}",
            "datasets": sorted(NAMED),
            "cases": len(cases),
            "plan_sha256": plan_sha(units),
        }
        target = out / "stage1" / arm
        benchmark.write_results(target, run, cases, summaries, summary, env, failures)
        if arm == "none":
            green, text = gate_a.evaluate(target)
            (target / "gate_a.md").write_text(text)
    return green


# What makes two shards' numbers comparable. The platform string is left out:
# hosted runners report different kernel builds of one image.
RUNTIME = ("paneldx_version", "python", "numpy", "pandas")


def runtime_of(shards: list[dict]) -> dict:
    """The one runtime the shards ran on; refused when they disagree."""
    seen = {tuple(s["environment"].get(k) for k in RUNTIME) for s in shards}
    if len(seen) != 1:
        raise SystemExit(f"refusing to merge: shards ran on {len(seen)} runtimes {sorted(seen)}")
    return dict(zip(RUNTIME, seen.pop(), strict=True))


def against_freeze(shards: list[dict], units: list[list], freeze: dict) -> list[str]:
    """How the shards differ from the code, plan and bundle the freeze fixed."""
    problems = []
    frozen = str(freeze.get("code_sha256"))
    if plan_sha(units) != freeze.get("plan_sha256"):
        problems.append("the plan rebuilt here is not the one the freeze fixed")
    for s in shards:
        name = "shard {}/{}".format(*s["shard"])
        if s["code_sha256"] != frozen:
            problems.append(
                f"{name} ran code {s['code_sha256'][:12]}, the freeze fixed {frozen[:12]}"
            )
        if s["plan_sha256"] != freeze.get("plan_sha256"):
            problems.append(f"{name} ran another plan")
        if s["bundle_files"] != freeze.get("bundle_files"):
            problems.append(f"{name} read another bundle")
    return problems


def checked_results(
    shards: list[dict], units: list[list], freeze: dict | None = None
) -> list[dict]:
    """Every unit exactly once, from the frozen code, plan and bundle on one runtime."""
    freeze = json.loads(FREEZE.read_text()) if freeze is None else freeze
    problems = against_freeze(shards, units, freeze)
    if problems:
        raise SystemExit("refusing to merge:\n  " + "\n  ".join(problems))
    runtime_of(shards)
    results = sorted((r for s in shards for r in s["results"]), key=lambda r: r["index"])
    covered = [r["index"] for r in results] == list(range(len(units)))
    if not covered or any(r["unit"] != units[r["index"]] for r in results):
        raise SystemExit("refusing to merge: the shards do not cover the plan exactly once")
    return results


def pack_records(results: list[dict]) -> dict:
    skip = ("index", "unit", "seconds")
    return {
        r["unit"][1]: {k: v for k, v in r.items() if k not in skip}
        for r in results
        if r["unit"][0] == "packs"
    }


def merge(args: argparse.Namespace) -> dict:
    manifest = load_manifest()
    protocol = json.loads(benchmark.PROTOCOL.read_text())
    units, _ = plan_units(manifest, protocol)
    shards = lf.read_shards(args.shards_dir or args.out / "shards")
    results = checked_results(shards, units)
    for note in [r["note"] for r in results if r["unit"][0] == "stage1" and r["note"]]:
        print(note)
    green = write_stage1(args.out, results, protocol, manifest, shards, units)
    packs = pack_records(results)
    (args.out / "packs.json").write_text(json.dumps(packs, indent=1) + "\n")
    cases = {arm: _cases(results, arm) for arm in ARMS1}
    stage2 = merge_stage2(results)
    stage2["meta"] = {
        "amendment": AMENDMENT,
        "code_sha256": shards[0]["code_sha256"],
        "plan_sha256": plan_sha(units),
        "environments": [s["environment"] for s in shards],
    }
    (args.out / "stage2").mkdir(parents=True, exist_ok=True)
    (args.out / "stage2" / "results.json").write_text(json.dumps(stage2, indent=1) + "\n")
    gates = {
        "amendment": AMENDMENT,
        "H1_packs_do_no_harm": gate_h1(cases),
        "H2_packs_help": gate_h2(cases, packs),
        "H3_inconclusive_reported": report_h3(cases),
        "H4_pack_suggestion": gate_h4(packs),
        "stage2": gates_stage2(stage2),
        "G4_stage1_gate_a_green": green,
    }
    (args.out / "gates.json").write_text(json.dumps(gates, indent=1) + "\n")
    print(json.dumps({k: v.get("met") if isinstance(v, dict) else v for k, v in gates.items()}))
    return gates


# --------------------------------------------------------------------------
# Command line
# --------------------------------------------------------------------------


def plan_only(args: argparse.Namespace) -> None:
    units, _ = plan_units(load_manifest(), json.loads(benchmark.PROTOCOL.read_text()))
    kinds: dict[str, int] = {}
    for u in units:
        kinds[u[0]] = kinds.get(u[0], 0) + 1
    shards = {
        k: len(lf.shard_indices(len(units), k, args.shards)) for k in range(1, args.shards + 1)
    }
    print(
        json.dumps(
            {
                "units": len(units),
                "by_kind": kinds,
                "plan_sha256": plan_sha(units),
                "code_sha256": code_sha256(),
                "shards": shards,
            },
            indent=1,
        )
    )


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument(
        "--open-held-out-3",
        action="store_true",
        help=f"permit the held_out_3 split, once, under protocol {AMENDMENT}",
    )
    p.add_argument("--data-dir", type=Path)
    p.add_argument("--out", type=Path, default=ROOT / "validation/results/held_out_3/v0.7.0")
    p.add_argument("--shard", type=lf.parse_shard, default=None, help="k/n; default 1/1")
    p.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    p.add_argument("--merge", action="store_true")
    p.add_argument("--shards-dir", type=Path, default=None)
    p.add_argument("--plan-only", action="store_true", help="print the plan; reads no data")
    p.add_argument("--shards", type=int, default=4)
    p.add_argument(
        "--deadline-hours",
        type=float,
        default=None,
        help="start no unit after this many hours; the shard then ends without a result",
    )
    return p


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if args.plan_only:
        plan_only(args)
        return 0
    if not args.open_held_out_3:
        raise SystemExit(
            f"refusing to touch the held_out_3 split without --open-held-out-3 "
            f"(protocol {AMENDMENT}, opened once under its committed plan)"
        )
    if args.merge:
        merge(args)
        return 0
    if args.data_dir is None:
        raise SystemExit("--data-dir (the verified bundle) is required to run a shard")
    args.shard = args.shard or (1, 1)
    run_shard(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
