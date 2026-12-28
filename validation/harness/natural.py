"""Natural experiments: real ID breaks in public panels, checked against official records.

    # the plan only: units, shards, plan hash; reads no data
    python -m validation.harness.natural --plan-only --shards 4

    # one shard (a Kaggle job), or everything at once without --shard
    python -m validation.harness.natural --open-natural --shard 2/4 \
        --data-dir <bundle> --out <dir> --workers 4

    # combine the downloaded shard outputs; writes results.json, outcomes.json, report.md
    python -m validation.harness.natural --open-natural --merge --shards-dir <dir> --out <dir>

The cases, controls and panels are registered in `validation/natural/cases.json`
under the rules of `criteria.md`; what counts as caught, as a false alarm and as
success is fixed in `plan.json`. This module is the run those files describe.

Two stages, sharded together:

- **Stage 1**: `paneldx.validate_key` on each panel's documented key, as shipped
  (default policy) and with sampling switched off, each with and without the
  panel's domain pack (a hook: `pack_kwargs`). Every registered case and control
  ID is scored from the report: flagged by the contamination fit, named in a
  split pair at its change, and queued by `paneldx review` (default 20 entities)
  with its shown pair at the change. IDs flagged that are neither are listed as
  `other_flags`.
- **Stage 2**: the anchor as shipped (`paneldx.anchor.draw_anchor` and
  `Anchor.score`), every lookup answered from the registered official records
  (`official_answers`), uniform and paneldx-targeted, at the plan's budgets,
  stated source errors and both fail rules, over preregistered seeds.

Shard k of n runs the units whose index is k - 1 modulo n. Every unit's
randomness comes from its identity, so a merged sharded run equals an unsharded
one except for recorded runtimes. Nothing runs without `--open-natural`, and
nothing runs on a data directory whose files do not match `bundle.json` and the
SHA-256s registered in `cases.json`.
"""

from __future__ import annotations

import argparse
import functools
import gzip
import hashlib
import importlib
import json
import os
import platform
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import numpy as np
import pandas as pd

from paneldx import KeyValidationPolicy, validate_key
from paneldx import __version__ as paneldx_version
from paneldx import anchor as anchor_module
from paneldx.active_anchor import FAIL, VERIFIED
from paneldx.anchor import draw_anchor, suspicion_from
from paneldx.keys import entity_key
from paneldx.periods import period_axis
from paneldx.review import pairs_to_review, review_candidates
from paneldx.verify import DAMAGE_REASONS
from validation.harness.real_source_anchor import wilson
from validation.manifest import ROOT, sha256_file

STUDY = "natural-experiments"
NATURAL = ROOT / "validation" / "natural"
CASES_FILE = NATURAL / "cases.json"
BUNDLE_FILE = "bundle.json"
PANELS = ("cow_nmc", "qcew_county", "finra_monthly", "asa_airports")
PRIMARY = ("merge", "split", "merge_and_split", "recycle")

# Stage 1: the shipped default, and the same with sampling switched off so every
# registered ID is measured. Both with and without the panel's domain pack.
POLICIES: dict[str, KeyValidationPolicy] = {
    "shipped": KeyValidationPolicy(),
    "unsampled": replace(KeyValidationPolicy(), sample_cells=10**12, sample_entities=10**9),
}
PACKS = ("none", "domain")
REVIEW_N = 20  # `paneldx review --n` default
FLAG_PROBABILITY = 0.5  # the fit flags an entity at this stranger probability
WINDOW_SLACK = 1  # periods either side of a documented change that still count

# Stage 2: the shipped draw and score, lookups answered from the official records.
ARMS = ("none", "paneldx")
BUDGETS = (10, 30, 100)
SOURCE_ERRORS = (0.05, 0.01)
RULES = ("robust", "independent")
DESIGNS = 1000
ALPHA, VERIFY_SHARE = 0.05, 0.10
CODE_SCOPES = ("paneldx", "validation/harness", "validation/manifest.py", "scripts")

# Which domain pack each panel would use once packs exist (0.7.0).
DOMAIN_PACKS = {
    "cow_nmc": "country_year",
    "qcew_county": "us_county_year",
    "finra_monthly": "exchange_ticker",
    "asa_airports": "airport_code",
}


# --------------------------------------------------------------------------
# Registry and plan
# --------------------------------------------------------------------------


def load_cases(path: Path = CASES_FILE) -> dict:
    registry: dict = json.loads(path.read_text())
    return registry


# Panels whose IDs x periods exceed the shipped sampling budget (200,000 cells), from
# the registered counts alone: only there does switching sampling off change anything.
SAMPLED_PANELS = ("finra_monthly",)


def stage1_units(panels=PANELS) -> list[list]:
    return [
        ["stage1", p, policy, pack]
        for p in panels
        for policy in POLICIES
        if policy == "shipped" or p in SAMPLED_PANELS
        for pack in PACKS
    ]


def stage2_units(panels=PANELS) -> list[list]:
    return [["stage2", p, arm, e] for p in panels for arm in ARMS for e in SOURCE_ERRORS]


def plan_units(panels=PANELS) -> list[list]:
    """Every unit in plan order: Stage 1 per panel, then Stage 2 per panel."""
    return stage1_units(panels) + stage2_units(panels)


def plan_sha(units: list[list]) -> str:
    return hashlib.sha256(json.dumps(units, separators=(",", ":")).encode()).hexdigest()


def shard_indices(n_units: int, shard: int, shards: int) -> list[int]:
    """Unit indices of shard ``shard`` (1-based) of ``shards``: disjoint, together complete."""
    if not 1 <= shard <= shards:
        raise ValueError(f"shard must be in 1..{shards}, got {shard}")
    return list(range(shard - 1, n_units, shards))


def parse_shard(text: str) -> tuple[int, int]:
    k, _, n = text.partition("/")
    if not (k.isdigit() and n.isdigit()) or not 1 <= int(k) <= int(n):
        raise argparse.ArgumentTypeError(f"--shard must look like 2/4, got {text!r}")
    return int(k), int(n)


def code_sha256() -> str:
    """One digest over the code and the registry: shards from different ones refuse to merge."""
    h = hashlib.sha256()
    for scope in (*CODE_SCOPES, "validation/natural/cases.json"):
        base = ROOT / scope
        files = [base] if base.is_file() else sorted(base.rglob("*.py"))
        for path in files:
            h.update(str(path.relative_to(ROOT)).encode() + b"\0" + path.read_bytes() + b"\0")
    return h.hexdigest()


FREEZE = ROOT / "validation" / "natural" / "freeze.json"


def pack_binding() -> dict[str, dict | None]:
    """What the pack arm passes to validate_key for each panel, as freeze.json records it."""
    return {panel: pack_kwargs(panel) for panel in DOMAIN_PACKS}


def check_freeze(path: Path = FREEZE) -> dict:
    """Refuse to run without the freeze record the plan requires, or against other code.

    plan.json (method_frozen_at) names validation/natural/freeze.json as the one
    addition before the run: the release commit, natural.code_sha256() at it and
    the domain-pack binding. Amendment A1 (validation/natural/amendments.md)
    makes the runner check it rather than trust it.
    """
    if not path.exists():
        raise SystemExit(
            f"refusing to run: {path} is missing. The plan requires it "
            "before the run (release commit, code_sha256, pack binding)."
        )
    freeze: dict = json.loads(path.read_text())
    problems = []
    if freeze.get("code_sha256") != code_sha256():
        problems.append("code_sha256 differs from natural.code_sha256() of this checkout")
    if freeze.get("pack_binding") != pack_binding():
        problems.append("pack_binding differs from what paneldx.packs returns now")
    if not freeze.get("release_commit"):
        problems.append("release_commit is not named")
    if problems:
        raise SystemExit("refusing to run against this freeze record:\n  " + "\n  ".join(problems))
    return freeze


def design_seed(panel: str, budget: int, error: float, k: int) -> int:
    """Preregistered: the same seeds in both arms and rules, so they are paired."""
    return (
        10_000_000 * (1 + PANELS.index(panel))
        + 100_000 * (1 + BUDGETS.index(budget))
        + 10_000 * (1 + SOURCE_ERRORS.index(error))
        + k
    )


# --------------------------------------------------------------------------
# The data directory: verified before anything else
# --------------------------------------------------------------------------


def verify_bundle(data_dir: Path, registry: dict) -> dict:
    """Refuse a data directory whose files differ from bundle.json or from the registry."""
    path = data_dir / BUNDLE_FILE
    if not path.exists():
        raise SystemExit(f"{data_dir} has no {BUNDLE_FILE}; build it with scripts.prepare_natural")
    bundle: dict = json.loads(path.read_text())
    problems = []
    for name, info in bundle["files"].items():
        target = data_dir / name
        if not target.exists():
            problems.append(f"{name} is missing")
        elif sha256_file(target) != info["sha256"]:
            problems.append(f"{name} does not match its sha256 in {BUNDLE_FILE}")
    for panel, spec in registry["panels"].items():
        if bundle["files"].get(spec["file"], {}).get("sha256") != spec["sha256"]:
            problems.append(f"{spec['file']} is not the file registered for {panel}")
    if problems:
        raise SystemExit("refusing to run on this data directory:\n  " + "\n  ".join(problems))
    return bundle


def read_panel(data_dir: Path, spec: dict) -> pd.DataFrame:
    """The prepared panel, the key read as text (so "NA" and "08001" survive)."""
    frame = pd.read_csv(
        data_dir / spec["file"],
        dtype={spec["key"]: str},
        keep_default_na=False,
        na_values=[""],
        low_memory=False,
    )
    frame[spec["key"]] = frame[spec["key"]].astype(str)
    return frame


# --------------------------------------------------------------------------
# Windows: is a pair of periods at a documented change?
# --------------------------------------------------------------------------


def axis_position(axis: np.ndarray, period) -> int:
    """Position of ``period`` on the axis; a period not on it sits where it would be inserted."""
    return int(np.searchsorted(axis, period, side="left"))


def at_change(pair, changes: list[dict], axis: np.ndarray, slack: int = WINDOW_SLACK) -> bool:
    """Whether the adjacent pair (a, b) lies within ``slack`` periods of any documented change."""
    if pair is None:
        return False
    a, b = (axis_position(axis, p) for p in pair)
    for change in changes:
        lo = axis_position(axis, change["last_before"]) - slack
        hi = axis_position(axis, change["first_after"]) + slack
        if lo <= a and b <= hi:
            return True
    return False


def registered_ids(registry: dict, panel: str) -> dict[str, dict]:
    """Every case and control ID of one panel, with its entry."""
    out: dict[str, dict] = {}
    for group in ("cases", "controls"):
        for entry in registry[group]:
            if entry["panel"] == panel:
                for ident in entry["ids"]:
                    out[str(ident)] = {**entry, "group": group}
    return out


# --------------------------------------------------------------------------
# Stage 2's lookup: the official record, never the panel's values
# --------------------------------------------------------------------------


def official_answers(frame: pd.DataFrame, key: str, time_col: str, registry: dict, panel: str):
    """Every ID's lookup: True ("not one entity") when a registered primary change of that ID
    falls strictly inside the span of its rows (first period <= last_before and
    first_after <= last period). Reads only the IDs' first and last periods."""
    spans = frame.groupby(key)[time_col].agg(["min", "max"])
    broken: set[str] = set()
    for entry in registry["cases"]:
        if entry["panel"] != panel or entry["truth"] not in PRIMARY:
            continue
        for ident in map(str, entry["ids"]):
            if ident not in spans.index:
                continue
            first, last = spans.loc[ident, "min"], spans.loc[ident, "max"]
            if any(
                first <= c["last_before"] and c["first_after"] <= last for c in entry["changes"]
            ):
                broken.add(ident)
    return {str(i): str(i) in broken for i in spans.index}


# --------------------------------------------------------------------------
# Stage 1: one panel, one policy, with or without the domain pack
# --------------------------------------------------------------------------


def pack_kwargs(panel: str) -> dict | None:
    """The hook for 0.7.0 domain packs: extra `validate_key` arguments, or None.

    Bound at the 0.7.0 freeze: `paneldx.packs.validate_key_kwargs(name)` returning
    a mapping (for example declared invariant or monotone columns, or a policy).
    Until a pack module exists the `domain` units record that no pack was available.
    """
    try:
        module = importlib.import_module("paneldx.packs")
    except ImportError:
        return None
    loader = getattr(module, "validate_key_kwargs", None)
    if loader is None:
        return None
    kwargs = loader(DOMAIN_PACKS[panel])
    return dict(kwargs) if kwargs else None


def split_pairs_labelled(frame, key: str, time_col: str, report, policy) -> list[tuple]:
    """The report's split pairs as (leaver ID, arriver ID, last period of the leaver).

    `report.split.pairs` holds internal entity codes and positions on the measured
    period axis. Rebuilt here the way `validate_key` built them: codes from
    `entity_key` on the placeable rows, the axis of the entities kept by
    `minimum_periods_per_entity`, cut to the sampled windows when sampling ran.
    """
    work = frame.dropna(subset=[key, time_col]).reset_index(drop=True)
    codes = entity_key(work, [key])
    labels = dict(zip(codes.to_numpy(), work[key].astype(str).to_numpy(), strict=True))
    counts = codes.value_counts()
    kept = codes.isin(counts[counts >= policy.minimum_periods_per_entity].index)
    axis = period_axis(work.loc[kept.to_numpy(), time_col])
    windows = report.sample.windows if report.sample.periods else []
    if windows:
        index = np.arange(len(axis))
        inside = np.zeros(len(axis), dtype=bool)
        for lo, hi in windows:
            inside |= (index >= lo) & (index <= hi)
        axis = axis[inside]
    out = []
    for a, b, t in report.split.pairs:
        period = axis[t] if 0 <= t < len(axis) else None
        out.append((labels.get(a, str(a)), labels.get(b, str(b)), _plain(period)))
    return out


def _plain(value):
    return value.item() if isinstance(value, np.generic) else value


def review_queue(frame, key: str, time_col: str, report) -> dict[str, tuple]:
    """What `paneldx review` would show (default --n 20): ID -> the pair of periods shown."""
    candidates, _ = review_candidates(
        frame, (key,), time_col, report.contamination.entities, n=REVIEW_N
    )
    pairs = pairs_to_review(frame, (key,), time_col, [e for e, _ in candidates], n=REVIEW_N)
    return {
        str(entity): tuple(_plain(v) for v in rows[time_col].tolist()) for entity, rows in pairs
    }


def score_ids(registered: dict, report, split_pairs, queue, axis) -> dict:
    """Per registered ID: flagged, named in a split pair at its change, queued at its change."""
    probability = report.contamination.stranger_probability
    out = {}
    for ident, entry in registered.items():
        changes = entry["changes"]
        p = probability.get(ident)
        split_hits = [
            list(pair)
            for pair in split_pairs
            if ident in pair[:2] and _split_at(pair, changes, axis)
        ]
        shown = queue.get(ident)
        out[ident] = {
            "entry": entry["id"],
            "group": entry["group"],
            "stranger_probability": None if p is None else float(p),
            "flagged": p is not None and p >= FLAG_PROBABILITY,
            "split_pairs_at_change": split_hits,
            "split_pairs_any": [list(pair) for pair in split_pairs if ident in pair[:2]],
            "queued": shown is not None,
            "queued_pair": None if shown is None else list(shown),
            "queued_at_change": at_change(shown, changes, axis),
        }
    return out


def _split_at(pair, changes, axis) -> bool:
    """A split pair names a leaver's last period t; the step is (t, next period)."""
    t = pair[2]
    if t is None:
        return False
    position = axis_position(axis, t)
    following = axis[min(position + 1, len(axis) - 1)]
    return at_change((t, following), changes, axis)


def report_summary(report) -> dict:
    c = report.contamination
    return {
        "status": report.status,
        "reason": report.reason,
        "verdict": report.verdict,
        "verification": report.verification.outcome,
        "measurement": report.measurement,
        "n_entities": report.n_entities,
        "n_periods": report.n_periods,
        "contamination": {
            "status": c.status,
            "fraction": _finite(c.fraction),
            "low": _finite(c.low),
            "high": _finite(c.high),
            "flagged_count": c.flagged_count,
            "scored_count": c.scored_count,
        },
        "split": {
            "measured": report.split.measured,
            "suspected": report.split.suspected,
            "periods_tested": report.split.periods_tested,
            "periods_flagged": report.split.periods_flagged,
        },
        "sample": {
            "entities": report.sample.entities,
            "periods": report.sample.periods,
            "entities_available": report.sample.entities_available,
            "periods_available": report.sample.periods_available,
        },
        "supporting_cols": list(report.supporting_cols),
    }


def _finite(x: float) -> float | None:
    return float(x) if np.isfinite(x) else None


def run_stage1_unit(frame, spec: dict, registry: dict, panel: str, policy_name: str, pack: str):
    """One validate_key run and the per-ID scores of every registered case and control."""
    key, time_col = spec["key"], spec["time"]
    kwargs: dict = {}
    if pack == "domain":
        found = pack_kwargs(panel)
        if found is None:
            return {"skipped": "no domain pack available in this paneldx"}
        kwargs = found
    policy = kwargs.pop("policy", POLICIES[policy_name])
    if policy_name == "unsampled":
        policy = replace(policy, sample_cells=10**12, sample_entities=10**9)
    report = validate_key(frame, key, time_col, policy=policy, **kwargs)
    registered = registered_ids(registry, panel)
    axis = period_axis(frame[time_col])
    pairs = split_pairs_labelled(frame, key, time_col, report, policy)
    queue = review_queue(frame, key, time_col, report)
    flagged = sorted(
        i for i, p in report.contamination.stranger_probability.items() if p >= FLAG_PROBABILITY
    )
    return {
        "report": report_summary(report),
        "pack_kwargs": sorted(kwargs),
        "ids": score_ids(registered, report, pairs, queue, axis),
        "other_flags": [i for i in flagged if i not in registered],
        "split_pairs": [list(p) for p in pairs],
        "review_queue": {k: list(v) for k, v in queue.items()},
    }


# --------------------------------------------------------------------------
# Stage 2: the shipped anchor, answered from the official records
# --------------------------------------------------------------------------


def two_rows_each(frame: pd.DataFrame, key: str, time_col: str) -> pd.DataFrame:
    """At most two rows per ID: the same anchor population, drawn without the whole panel."""
    return frame[[key, time_col]].dropna().groupby(key, sort=False).head(2)


def paneldx_scores(frame, spec: dict) -> tuple[dict | None, str]:
    """The suspicion the CLI passes to draw_anchor: the shipped contamination fit."""
    report = validate_key(frame, spec["key"], spec["time"])
    ids = sorted(frame[spec["key"]].astype(str).unique())
    scores, note = suspicion_from(report, ids)
    return (None if scores is None else dict(zip(ids, scores, strict=True))), note


class _SameFramePopulation:
    """`paneldx.anchor.population`, computed once per frame object.

    Performance only. `population` is a pure function of the frame and
    `robust_fail_threshold` of (N, e, alpha); draw_anchor recomputes both on every
    draw, which on 23,000 IDs costs about a second a draw. Caching returns the same
    values, so every design and verdict is the one the shipped code produces
    (checked by tests/unit/test_natural.py on synthetic IDs).
    """

    def __init__(self, original):
        self.original, self.frame, self.value = original, None, None

    def __call__(self, df, key, time_col):
        if df is not self.frame:
            self.frame, self.value = df, self.original(df, key, time_col)
        return list(cast(Any, self.value))


@contextmanager
def cached_anchor_helpers():
    population = _SameFramePopulation(anchor_module.population)
    threshold = functools.cache(anchor_module.robust_fail_threshold)
    saved = (anchor_module.population, anchor_module.robust_fail_threshold)
    anchor_module.population, anchor_module.robust_fail_threshold = population, threshold
    try:
        yield
    finally:
        anchor_module.population, anchor_module.robust_fail_threshold = saved


def run_designs(mini, spec, answers, scores, panel: str, error: float) -> dict:
    """Every budget and rule over the preregistered seeds, drawn and scored as shipped."""
    with cached_anchor_helpers():
        return _run_designs(mini, spec, answers, scores, panel, error)


def _run_designs(mini, spec, answers, scores, panel: str, error: float) -> dict:
    key, time_col = spec["key"], spec["time"]
    out: dict = {}
    for budget in BUDGETS:
        for rule in RULES:
            acc = {"fail": 0, "verified": 0, "asked": 0, "no": 0, "asked_broken": 0, "uniform": 0}
            first: dict = {}
            for k in range(DESIGNS):
                anchor = draw_anchor(
                    mini,
                    key,
                    time_col,
                    scores=scores,
                    budget=budget,
                    seed=design_seed(panel, budget, error, k),
                    source_error=error,
                    alpha=ALPHA,
                    verify_share=VERIFY_SHARE,
                    independent_errors=rule == "independent",
                )
                ask = anchor.to_ask
                result = anchor.with_answers({i: answers[i] for i in ask}).score()
                acc["fail"] += result.verdict == FAIL
                acc["verified"] += result.verdict == VERIFIED
                acc["asked"] += result.asked
                acc["no"] += result.no_answers
                acc["asked_broken"] += any(answers[i] for i in ask)
                acc["uniform"] += anchor.design.uniform_share == 1.0
                if k == 0:
                    first = _first_design(anchor, result, answers)
            out[f"{budget}|{rule}"] = {**acc, "designs": DESIGNS, "first_design": first}
    return out


def _first_design(anchor, result, answers) -> dict:
    """The draw a user with seed k = 0 would have made, in full."""
    return {
        "verdict": result.verdict,
        "reason": result.reason,
        "fail_p_value": result.fail_p_value,
        "asked": anchor.to_ask,
        "said_not_one": [i for i in anchor.to_ask if answers[i]],
        "score_note": anchor.score_note,
    }


def run_stage2_unit(frame, spec: dict, registry: dict, panel: str, arm: str, error: float):
    key, time_col = spec["key"], spec["time"]
    answers = official_answers(frame, key, time_col, registry, panel)
    mini = two_rows_each(frame, key, time_col)
    population = {i for i, n in mini[key].astype(str).value_counts().items() if n >= 2}
    scores, note = (None, "uniform: no scores (arm none)")
    if arm == "paneldx":
        scores, note = paneldx_scores(frame, spec)
    return {
        "population": len(population),
        "not_one_entity": sorted(i for i in population if answers[i]),
        "suspicion_note": note,
        "results": run_designs(mini, spec, answers, scores, panel, error),
    }


# --------------------------------------------------------------------------
# Running a shard
# --------------------------------------------------------------------------

_STATE: dict = {}


def _init(data_dir: Path) -> None:
    _STATE.clear()
    _STATE["data_dir"] = data_dir
    _STATE["registry"] = load_cases()


def _panel(panel: str) -> pd.DataFrame:
    if panel not in _STATE:
        spec = _STATE["registry"]["panels"][panel]
        _STATE[panel] = read_panel(_STATE["data_dir"], spec)
    frame: pd.DataFrame = _STATE[panel]
    return frame


def run_unit(task: tuple) -> dict:
    index, unit = task
    registry = _STATE["registry"]
    stage, panel, a, b = unit
    spec = registry["panels"][panel]
    started = time.perf_counter()
    if stage == "stage1":
        out = run_stage1_unit(_panel(panel), spec, registry, panel, a, b)
    else:
        out = run_stage2_unit(_panel(panel), spec, registry, panel, a, b)
    return {"index": index, "unit": unit, "seconds": round(time.perf_counter() - started, 3), **out}


def run_tasks(tasks: list[tuple], data_dir: Path, workers: int) -> list[dict]:
    if workers <= 1:
        _init(data_dir)
        return [run_unit(t) for t in tasks]
    with ProcessPoolExecutor(max_workers=workers, initializer=_init, initargs=(data_dir,)) as pool:
        done = list(pool.map(run_unit, tasks, chunksize=1))
    return sorted(done, key=lambda r: r["index"])


def environment() -> dict:
    return {
        "paneldx_version": paneldx_version,
        "python": platform.python_version(),
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "platform": platform.platform(),
        "cpu_count": os.cpu_count(),
    }


def run_shard(args: argparse.Namespace) -> Path:
    registry = load_cases()
    bundle = verify_bundle(args.data_dir, registry)
    units = plan_units()
    k, n = args.shard
    chosen = shard_indices(len(units), k, n)
    opened = datetime.now(UTC).isoformat(timespec="seconds")
    print(f"shard {k}/{n}: {len(chosen)} of {len(units)} units, workers {args.workers}")
    started = time.time()
    results = run_tasks([(i, units[i]) for i in chosen], args.data_dir, args.workers)
    record = {
        "format": "paneldx-natural-shard",
        "study": STUDY,
        "shard": [k, n],
        "plan_sha256": plan_sha(units),
        "units_in_plan": len(units),
        "code_sha256": code_sha256(),
        "bundle_files": bundle["files"],
        "opened_at": opened,
        "elapsed_seconds": round(time.time() - started, 1),
        "environment": environment(),
        "results": results,
    }
    out = args.out / "shards" / f"shard-{k:02d}-of-{n:02d}.json.gz"
    out.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(out, "wt") as handle:
        json.dump(record, handle, default=_plain)
    print(f"wrote {out} in {record['elapsed_seconds']} s")
    return Path(out)


# --------------------------------------------------------------------------
# Merging and the preregistered outcomes
# --------------------------------------------------------------------------


def read_shards(directory: Path) -> list[dict]:
    paths = sorted(directory.glob("shard-*.json.gz"))
    if not paths:
        raise SystemExit(f"no shard outputs in {directory}")
    shards = []
    for path in paths:
        with gzip.open(path, "rt") as handle:
            shards.append(json.load(handle))
    return shards


def check_shards(shards: list[dict], units: list[list]) -> list[dict]:
    """All shards from one plan and one code, each unit exactly once; results in plan order."""
    expected = plan_sha(units)
    problems = [
        f"shard {s['shard']} has plan {s['plan_sha256'][:12]}, expected {expected[:12]}"
        for s in shards
        if s["plan_sha256"] != expected
    ]
    if len({s["code_sha256"] for s in shards}) > 1:
        problems.append("shards were run on different code")
    if len({s["shard"][1] for s in shards}) > 1:
        problems.append("shards come from different shard counts")
    results = sorted((r for s in shards for r in s["results"]), key=lambda r: r["index"])
    seen = [r["index"] for r in results]
    if seen != list(range(len(units))):
        problems.append(f"units covered {len(set(seen))} of {len(units)}, {len(seen)} results")
    problems += [
        f"unit {r['index']} differs from the plan"
        for r in results
        if r["unit"] != units[r["index"]]
    ][:5]
    if problems:
        raise SystemExit("refusing to merge:\n  " + "\n  ".join(problems))
    return results


# A warn is a damage warning only for these reasons (paneldx.verify maps them to
# damage_suspected); persistence_only and weak_support are not.


def id_outcome(score: dict, report: dict) -> dict:
    """The plan's tiers for one ID in one Stage 1 run."""
    named = bool(score["flagged"] or score["split_pairs_at_change"])
    damaged_verdict = report["status"] == "fail" or (
        report["status"] == "warn" and report["reason"] in DAMAGE_REASONS
    )
    return {
        "named": named,
        "caught": named and damaged_verdict,
        "queued_at_change": bool(score["queued_at_change"]),
        "split_named_any": bool(score["split_pairs_any"]),
    }


def stage1_outcomes(results: list[dict], registry: dict) -> dict:
    """Entry -> run -> its IDs' tiers; an entry is named/caught when any of its IDs is."""
    out: dict = {}
    for r in results:
        if r["unit"][0] != "stage1" or "skipped" in r:
            continue
        run = "|".join(r["unit"][2:])
        for ident, score in r["ids"].items():
            tiers = id_outcome(score, r["report"])
            entry = out.setdefault(score["entry"], {}).setdefault(run, {"ids": {}})
            entry["ids"][ident] = tiers
    for runs in out.values():
        for run in runs.values():
            for tier in ("named", "caught", "queued_at_change", "split_named_any"):
                run[tier] = any(t[tier] for t in run["ids"].values())
    return out


def stage2_rows(results: list[dict]) -> list[dict]:
    rows = []
    for r in results:
        if r["unit"][0] != "stage2":
            continue
        _, panel, arm, error = r["unit"]
        for key, acc in r["results"].items():
            budget, rule = key.split("|")
            n = acc["designs"]
            low, high = wilson(acc["fail"], n)
            rows.append(
                {
                    "panel": panel,
                    "arm": arm,
                    "source_error": error,
                    "budget": int(budget),
                    "rule": rule,
                    "population": r["population"],
                    "not_one_entity": len(r["not_one_entity"]),
                    "fail_rate": acc["fail"] / n,
                    "fail_wilson95": [low, high],
                    "verified_rate": acc["verified"] / n,
                    "asked_mean": acc["asked"] / n,
                    "no_mean": acc["no"] / n,
                    "asked_any_broken_share": acc["asked_broken"] / n,
                    "all_uniform_share": acc["uniform"] / n,
                    "first_design": acc["first_design"],
                    "designs": n,
                }
            )
    return rows


def summarise(outcomes: dict, stage2: list[dict], registry: dict, run: str) -> dict:
    """The plan's headline counts for one Stage 1 run (e.g. 'shipped|none')."""

    def tally(entries, tier):
        return sum(1 for e in entries if outcomes.get(e["id"], {}).get(run, {}).get(tier))

    primary = [c for c in registry["cases"] if c["truth"] in PRIMARY]
    secondary = [c for c in registry["cases"] if c["truth"] not in PRIMARY]
    controls = registry["controls"]
    kinds = sorted({c["kind"] for c in primary})
    by_kind = {
        k: {t: tally([c for c in primary if c["kind"] == k], t) for t in ("named", "caught")}
        for k in kinds
    }
    headline = [
        r for r in stage2
        if (r["arm"], r["source_error"], r["budget"], r["rule"]) == ("paneldx", 0.05, 30, "robust")
    ]  # fmt: skip
    return {
        "run": run,
        "primary": len(primary),
        "primary_named": tally(primary, "named"),
        "primary_caught": tally(primary, "caught"),
        "primary_queued_at_change": tally(primary, "queued_at_change"),
        "primary_by_kind": by_kind,
        "secondary": len(secondary),
        "secondary_split_named_at_change": tally(secondary, "named"),
        "controls": len(controls),
        "control_false_alarms_named": tally(controls, "named"),
        "control_split_pairs_any": tally(controls, "split_named_any"),
        "control_queued_at_event": tally(controls, "queued_at_change"),
        "stage2_headline_fail_rate": {r["panel"]: r["fail_rate"] for r in headline},
    }


def merge(args: argparse.Namespace) -> dict:
    registry = load_cases()
    units = plan_units()
    shards = read_shards(args.shards_dir or args.out / "shards")
    results = check_shards(shards, units)
    outcomes = stage1_outcomes(results, registry)
    stage2 = stage2_rows(results)
    runs = sorted(
        {
            "|".join(r["unit"][2:])
            for r in results
            if r["unit"][0] == "stage1" and "skipped" not in r
        }
    )
    record = {
        "study": STUDY,
        "plan_sha256": plan_sha(units),
        "code_sha256": shards[0]["code_sha256"],
        "environments": [s["environment"] for s in shards],
        "opened_at": min(s["opened_at"] for s in shards),
        "stage1_units": [r for r in results if r["unit"][0] == "stage1"],
        "stage2": stage2,
    }
    summary = {run: summarise(outcomes, stage2, registry, run) for run in runs}
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "results.json").write_text(json.dumps(record, indent=1, default=_plain) + "\n")
    payload = {"outcomes": outcomes, "summary": summary}
    (args.out / "outcomes.json").write_text(json.dumps(payload, indent=1) + "\n")
    (args.out / "report.md").write_text(case_table(registry, outcomes, "shipped|none"))
    print(json.dumps(summary.get("shipped|none", {}), indent=1))
    return payload


def case_table(registry: dict, outcomes: dict, run: str) -> str:
    """One row per registered case and control, as found."""
    lines = [
        f"# Natural experiments: every case and control ({run})",
        "",
        "| entry | group | kind | panel | IDs | truth | named | caught | queued at change |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for group in ("cases", "controls"):
        for e in registry[group]:
            o = outcomes.get(e["id"], {}).get(run, {})
            truth = e.get("truth", e["kind"])
            cells = [o.get(t) for t in ("named", "caught", "queued_at_change")]
            marks = ["yes" if c else ("no" if c is not None else "n/a") for c in cells]
            lines.append(
                f"| {e['id']} | {group} | {e['kind']} | {e['panel']} | "
                f"{', '.join(map(str, e['ids']))} | {truth} | " + " | ".join(marks) + " |"
            )
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# Command line
# --------------------------------------------------------------------------


def plan_only(args: argparse.Namespace) -> None:
    units = plan_units()
    print(
        json.dumps(
            {
                "units": len(units),
                "stage1_units": sum(1 for u in units if u[0] == "stage1"),
                "stage2_units": sum(1 for u in units if u[0] == "stage2"),
                "plan_sha256": plan_sha(units),
                "code_sha256": code_sha256(),
                "shards": {
                    k: len(shard_indices(len(units), k, args.shards))
                    for k in range(1, args.shards + 1)
                },
            },
            indent=1,
        )
    )


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument(
        "--open-natural",
        action="store_true",
        help="permit the natural-experiments run, once, under validation/natural/plan.json",
    )
    p.add_argument("--data-dir", type=Path, help="the bundle built by scripts.prepare_natural")
    p.add_argument("--out", type=Path, default=ROOT / "validation/results/natural/v0.7.0")
    p.add_argument("--shard", type=parse_shard, default=None, help="k/n; default 1/1")
    p.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    p.add_argument("--merge", action="store_true", help="combine shard outputs under --out/shards")
    p.add_argument("--shards-dir", type=Path, default=None)
    p.add_argument("--plan-only", action="store_true", help="print the plan; reads no data")
    p.add_argument("--shards", type=int, default=4, help="with --plan-only: shard count to show")
    return p


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if args.plan_only:
        plan_only(args)
        return 0
    if not args.open_natural:
        raise SystemExit(
            "refusing to touch the natural-experiment panels without --open-natural. "
            "They are run once, under validation/natural/plan.json, after the 0.7.0 freeze."
        )
    if args.merge:
        merge(args)
        return 0
    if args.data_dir is None:
        raise SystemExit("--data-dir (the verified bundle) is required to run a shard")
    check_freeze()
    sharded = args.shard is not None
    args.shard = args.shard or (1, 1)
    run_shard(args)
    if not sharded:
        merge(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
