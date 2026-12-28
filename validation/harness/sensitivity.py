"""One-at-a-time threshold sensitivity on the development benchmark.

    # write the plan (plan.json) from the registry and the rules below; reads no data
    python -m validation.harness.sensitivity --write-plan
    # the units and shards the plan implies; reads no data
    python -m validation.harness.sensitivity --plan-only --shards 15
    # copy the development panels into a bundle for Kaggle
    python -m validation.harness.sensitivity --bundle <dir> --data-dir tests/validation/data
    # one shard (a Kaggle job), or everything at once without --shard
    python -m validation.harness.sensitivity --shard 2/15 --data-dir <dir> --out <dir> --workers 4
    # combine the shard outputs: results.csv, summary.md, run.json, units.csv.gz
    python -m validation.harness.sensitivity --merge --shards-dir <dir> --out <dir>

The plan is validation/results/experiments/sensitivity/plan.json, written and
committed before any perturbed run. Each in-scope threshold is moved to each
value of its grid with every other threshold at its default, and every case of
the stated development benchmark is rerun. A unit of work is one case under one
configuration; the baseline configuration is the default policy, run twice (once
traced for reach, once plain, which must agree).

How a threshold is changed depends on what it is (see sensitivity_probe):
a policy field through `dataclasses.replace`, a module constant by a checked,
restored monkeypatch inside the worker, and `validate_key(n_shuffles)` by the
argument the harness passes.

Development and calibration panels only. The roles are fixed in the plan, the
loader refuses the locked splits by role and by bytes (cases.load_panel), and no
option here selects anything else.

`--only`, `--max-values`, `--datasets` and `--max-cases` cut the plan down for a
smoke run; the cut is written into every shard and the merge checks it.
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import dataclasses
import gzip
import hashlib
import inspect
import io
import json
import os
import platform
import shutil
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

import paneldx
from paneldx import KeyValidationPolicy, validate_key
from paneldx.policy import TrapPolicy
from paneldx.traps import detect_counters
from validation.harness import cases as bench
from validation.harness import metrics
from validation.harness import sensitivity_probe as probe
from validation.harness.corruptions import CORRUPTIONS, rng_for
from validation.manifest import GATED_ROLES, ROOT, load_manifest, sha256_file

STUDY = "threshold-sensitivity-1"
OUT = ROOT / "validation" / "results" / "experiments" / "sensitivity"
PLAN = OUT / "plan.json"
REGISTRY = ROOT / "validation" / "thresholds.json"
BUNDLE_FILE = "bundle.json"
HARNESS_FILES = (
    "validation/harness/sensitivity.py",
    "validation/harness/sensitivity_probe.py",
    "validation/harness/cases.py",
    "validation/harness/corruptions.py",
    "validation/harness/metrics.py",
    "validation/manifest.py",
)

# --------------------------------------------------------------------------
# The case set
# --------------------------------------------------------------------------

# The development benchmark (cases.PROFILES["development"]) at one seed: every
# panel of both development roles, every corruption at every level, the
# deterministic procedures once and the seeded ones at seed 0. Ten seeds would
# be ten times the cost for repeats of the same procedure at the same level.
CASE_SET: dict[str, Any] = {
    "profile": "development",
    "roles": ["development", "calibration"],
    "seeds": [0],
    "n_shuffles": 3,
    "ends_only": False,
    # Each key-arm case is run twice, as the benchmark does: alone, and with
    # twenty untouched entities confirmed through review mode.
    "anchored": True,
}
ALLOWED_ROLES = frozenset({"development", "calibration"})

# --------------------------------------------------------------------------
# Thresholds in scope, and how each is moved
# --------------------------------------------------------------------------

FACTORS = (0.5, 0.8, 1.25, 2.0)
STEPS = (-2, -1, 1, 2)
SMALL_COUNT = 10
INNER = frozenset({"x0.8", "x1.25", "1-x0.8", "1-x1.25", "-1", "+1"})

# name -> (arm, rule, smallest valid value for a count)
# arm "key": validate_key on every case; arm "counters": detect_counters.
TARGETS: dict[str, tuple[str, str, int | None]] = {
    # basis unjustified, read on the key path
    "KeyValidationPolicy.invariant_violation_rate": ("key", "share", None),
    "KeyValidationPolicy.monotone_violation_rate": ("key", "share", None),
    "KeyValidationPolicy.duplicate_cell_rate": ("key", "share", None),
    "KeyValidationPolicy.pass_supported_fraction": ("key", "share", None),
    "KeyValidationPolicy.pass_minimum_supported_columns": ("key", "count", 1),
    "KeyValidationPolicy.warn_supported_fraction": ("key", "share", None),
    "KeyValidationPolicy.minimum_usable_columns": ("key", "count", 1),
    "KeyValidationPolicy.minimum_steps": ("key", "count", 1),
    "paneldx.evidence.MAX_DISTINCT_FRACTION": ("key", "share", None),
    "paneldx.evidence.NO_COMPARISON_SHARE": ("key", "share", None),
    "paneldx.evidence.REFERENCE_MINIMUM_ENTITIES": ("key", "count", 2),
    "paneldx.evidence.MIN_SCALE": ("key", "share", None),
    "paneldx.evidence.IDENTIFIABLE_SCALE": ("key", "share", None),
    "paneldx.fingerprints.RANK_CORRELATION_THRESHOLD": ("key", "share", None),
    "paneldx.fingerprints.MINIMUM_PERIODS": ("key", "count", 2),
    "paneldx.fingerprints.IDENTIFIER_SHARE": ("key", "share", None),
    "paneldx.keys.NEAR_FLAT_SHARE": ("key", "share", None),
    "paneldx.review.CONFIRMED_REAL_SHARE": ("key", "share", None),
    "paneldx.keys.validate_key(n_shuffles)": ("key", "count", 1),
    # basis unjustified, read by audit's counter screen
    "TrapPolicy.counter_decrease_rate": ("counters", "share", None),
    "TrapPolicy.minimum_steps": ("counters", "count", 1),
    # comparison: basis experiment or convention, read on the key path
    "KeyValidationPolicy.alpha": ("key", "share", None),
    "paneldx.evidence.PERMUTATIONS": ("key", "count", 19),
    "KeyValidationPolicy.merge_entities": ("key", "count", 1),
    "KeyValidationPolicy.merge_periods": ("key", "count", 1),
    "KeyValidationPolicy.linkage_alternatives": ("key", "count", 1),
    "KeyValidationPolicy.stranger_persistence_margin": ("key", "share", None),
    "KeyValidationPolicy.minimum_entities": ("key", "count", 2),
    "paneldx.evidence.TRIM_SHARE": ("key", "share", None),
    "paneldx.sampling.MINIMUM_WINDOW": ("key", "count", 2),
}

_BREAKS = (
    "read only by the single-ID break scan, which is off by default "
    "(KeyValidationPolicy.break_scan = False); no default verdict can depend on it"
)
_TARGET = (
    "read only by the leakage and persistence screens, which need a target column; "
    "the development benchmark has none (leakage has its own harness)"
)
# Prefix (or exact name) -> why the development benchmark cannot move it.
# Checked in order; the first match wins.
# Added to the key check after this plan was first written (plan amendment 1,
# before the full run): evaluated by their own preregistered experiment, so
# varying them here would repeat it rather than test a hand choice.
OWN_EVALUATION: tuple[tuple[str, str], ...] = (
    (
        "paneldx.rank_lock.",
        "the rank lock, evaluated under its own plan "
        "(validation/results/experiments/rank_lock/); added after this plan was written",
    ),
)

UNREACHED: tuple[tuple[str, str], ...] = (
    ("paneldx.evidence.ALPHA", "shadowed: validate_key passes KeyValidationPolicy.alpha "
     "explicitly, and its other use (exit_reentry) drives no verdict; varied through that field"),
    ("paneldx.evidence.linkage_information(alternatives)", "shadowed: validate_key passes "
     "KeyValidationPolicy.linkage_alternatives explicitly; varied through that field"),
    ("KeyValidationPolicy.break_scan", "the on/off switch of the break scan, not a magnitude; "
     "off by a preregistered rule (basis experiment)"),
    ("BreakSettings.", _BREAKS),
    ("paneldx.breaks.", _BREAKS),
    ("KeyValidationPolicy.break_", _BREAKS),
    ("paneldx.lookup.", "read only by paneldx.lookup; the benchmark makes no lookups"),
    ("Pack.", "read only by domain packs, which run only when asked; the benchmark asks for none"),
    ("paneldx.packs.", "read only by domain-pack matching, which suggests and decides nothing "
     "unless packs are asked for; the benchmark asks for none"),
    ("paneldx.anchor.", "read only by anchor designs and their tests; the benchmark offers no "
     "anchor design (its anchored arm confirms entities through review mode)"),
    ("paneldx.active_anchor.", "read only by anchor designs and their tests; the benchmark offers "
     "no anchor design"),
    ("paneldx.sources.", "read only by source cards, which the benchmark does not build"),
    ("paneldx.review.RANDOM_SHARE", "chooses which entities a person is shown; "
     "no verdict reads it"),
    ("paneldx.keys.discover_keys(", "read only by key discovery; the benchmark supplies the key"),
    ("paneldx.keys.ROW_INDEX_", "read only to set row identifiers aside; the benchmark frames "
     "have theirs removed by the manifest's drop_columns, and no other column is all distinct "
     "on a progression (validation/results/experiments/row_index/)"),
    ("TrapPolicy.", _TARGET),
    ("paneldx.nonlinear.", _TARGET),
)  # fmt: skip

# --------------------------------------------------------------------------
# The grid
# --------------------------------------------------------------------------


def _clean(value: float) -> float:
    return float(f"{value:.6g}")


def share_grid(default: float) -> list[tuple[str, float]]:
    """Values for a share in (0, 1).

    At or below one half the share itself is scaled by each factor; above one
    half its distance from 1 is, so 0.99 moves to 0.995 and 0.98 rather than
    past 1. A step that lands on or past a bound is replaced by the midpoint
    of the default and that bound. Labels name the factor applied ("x2"), or
    the factor applied to the complement ("1-x2").
    """
    if not 0.0 < default < 1.0:
        raise ValueError(f"a share must lie in (0, 1), got {default}")
    out = []
    for factor in FACTORS:
        if default <= 0.5:
            label, value = f"x{factor:g}", default * factor
        else:
            label, value = f"1-x{factor:g}", 1.0 - (1.0 - default) * factor
        if value >= 1.0:
            value = (default + 1.0) / 2
        elif value <= 0.0:
            value = default / 2
        out.append((label, _clean(value)))
    return _distinct(out, default)


def count_grid(default: int, minimum: int) -> list[tuple[str, int]]:
    """Values for an integer count.

    Up to ten: the default -2, -1, +1, +2. Above ten: the default times each
    factor, rounded. Values below the smallest valid one are dropped.
    """
    if default <= SMALL_COUNT:
        raw = [(f"{step:+d}", default + step) for step in STEPS]
    else:
        raw = [(f"x{factor:g}", round(default * factor)) for factor in FACTORS]
    return _distinct([(label, v) for label, v in raw if v >= minimum], default)


def _distinct(values: list[tuple[str, Any]], default: Any) -> list[tuple[str, Any]]:
    seen: set[Any] = {default}
    out = []
    for label, value in values:
        if value not in seen:
            seen.add(value)
            out.append((label, value))
    return sorted(out, key=lambda pair: pair[1])


def grid_for(rule: str, default: Any, minimum: int | None) -> list[tuple[str, Any]]:
    if rule == "share":
        return share_grid(float(default))
    if rule == "count":
        return count_grid(int(default), minimum if minimum is not None else 1)
    raise ValueError(f"unknown grid rule {rule!r}")


# --------------------------------------------------------------------------
# Where each threshold lives in the code
# --------------------------------------------------------------------------

POLICIES: dict[str, type] = {"KeyValidationPolicy": KeyValidationPolicy, "TrapPolicy": TrapPolicy}


def kind_of(name: str) -> str:
    """'policy' (a dataclass field), 'call' (an argument), or 'constant'."""
    if name.split(".")[0] in POLICIES:
        return "policy"
    if name.endswith(")"):
        return "call"
    return "constant"


def code_default(name: str) -> Any:
    """The value the code holds now, read the way the engine reads it."""
    kind = kind_of(name)
    if kind == "policy":
        cls, field = name.split(".")
        return getattr(POLICIES[cls](), field)
    if kind == "call":
        function, parameter = name[:-1].split("(")
        module, attr = function.rsplit(".", 1)
        target = getattr(probe.loaded(module), attr)
        return inspect.signature(target).parameters[parameter].default
    module, attr = name.rsplit(".", 1)
    return getattr(probe.loaded(module), attr)


def traceable(name: str) -> bool:
    """Whether the baseline's reach probe can see this threshold being read."""
    if kind_of(name) == "policy":
        return True
    if kind_of(name) == "call" or not name.startswith("paneldx."):
        return False
    module, attr = name.rsplit(".", 1)
    return isinstance(getattr(probe.loaded(module), attr, None), int | float)


def exclusion(entry: dict) -> str | None:
    """Why a registered threshold is out of scope, or None when it is in."""
    name = entry["name"]
    if entry.get("inactive"):
        return "inactive: no verdict reads it (registry)"
    if entry["basis"] == "engineering":
        return "engineering budget or resolution: it sets how much is measured, not the rule"
    if entry["basis"] == "derivation":
        return (
            "derivation: the value follows by arithmetic from a stated requirement; "
            "varying it would test the requirement, not a hand choice"
        )
    if name in TARGETS:
        return None
    for prefix, reason in OWN_EVALUATION:
        if name.startswith(prefix):
            return f"own evaluation: {reason}"
    for prefix, reason in UNREACHED:
        if name.startswith(prefix):
            return f"not reached by the development benchmark: {reason}"
    raise ValueError(f"{name} is neither in TARGETS nor excluded with a reason")


def _threshold_entry(entry: dict) -> dict:
    name = entry["name"]
    arm, rule, minimum = TARGETS[name]
    default = code_default(name)
    if default != entry["value"]:
        raise ValueError(f"{name}: the registry says {entry['value']}, the code holds {default}")
    group = "unjustified" if entry["basis"] == "unjustified" else "comparison"
    values = grid_for(rule, default, minimum)
    record = {
        "name": name,
        "basis": entry["basis"],
        "group": group,
        "kind": kind_of(name),
        "arm": arm,
        "rule": rule,
        "minimum": minimum,
        "default": default,
        "grid": [{"label": label, "value": value} for label, value in values],
    }
    if record["kind"] == "constant":
        module, attr = name.rsplit(".", 1)
        found = probe.bindings(module, attr)
        record["bindings"] = {
            "globals": [f"{m}.{a}" for m, a in found.globals],
            "defaults": [f"{m}.{q}({p})" for m, q, p in found.defaults],
            "statements": len(found.statements),
            "captured_at_import": found.captured,
        }
    return record


# --------------------------------------------------------------------------
# The plan
# --------------------------------------------------------------------------


def build_plan(registry: dict) -> dict:
    """The plan, from the registry and the tables above. Deterministic."""
    entries = registry["thresholds"]
    unknown = sorted(set(TARGETS) - {e["name"] for e in entries})
    if unknown:
        raise ValueError(f"TARGETS names thresholds the registry lacks: {unknown}")
    scope, excluded = [], []
    for entry in entries:
        reason = exclusion(entry)
        if reason is None:
            scope.append(_threshold_entry(entry))
        else:
            excluded.append({"name": entry["name"], "basis": entry["basis"], "reason": reason})
    return {
        "study": STUDY,
        "registry_sha256": hashlib.sha256(REGISTRY.read_bytes()).hexdigest(),
        # Out of scope but traced in the baseline anyway, to check the reason given.
        "traced_excluded": [e["name"] for e in excluded if traceable(e["name"])],
        "cases": dict(CASE_SET),
        "factors": list(FACTORS),
        "steps": list(STEPS),
        "small_count": SMALL_COUNT,
        "inner_labels": sorted(INNER),
        "thresholds": scope,
        "excluded": excluded,
    }


def plan_sha256(plan: dict) -> str:
    return hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()


def load_plan(path: Path = PLAN) -> dict:
    plan: dict = json.loads(path.read_text())
    return plan


def select(plan: dict, selection: dict) -> dict:
    """The plan cut down for a smoke run. An empty selection changes nothing."""
    out: dict = json.loads(json.dumps(plan))
    if selection.get("only"):
        wanted = set(selection["only"])
        missing = wanted - {t["name"] for t in out["thresholds"]}
        if missing:
            raise SystemExit(f"--only names thresholds outside the plan: {sorted(missing)}")
        out["thresholds"] = [t for t in out["thresholds"] if t["name"] in wanted]
    if selection.get("max_values"):
        for entry in out["thresholds"]:
            entry["grid"] = _ends(entry["grid"], selection["max_values"])
    return out


def _ends(grid: list[dict], keep: int) -> list[dict]:
    """The outermost values first: a smoke run should see the largest moves."""
    if len(grid) <= keep:
        return grid
    order = [grid[0], grid[-1], *grid[1:-1]]
    chosen = order[:keep]
    return [g for g in grid if g in chosen]


# --------------------------------------------------------------------------
# Units of work
# --------------------------------------------------------------------------


def configurations(plan: dict) -> list[dict]:
    """Baseline (traced), baseline (plain), then one per threshold x value."""
    configs = [
        {"id": 0, "threshold": "", "label": "baseline", "value": None, "arm": "all", "trace": True},
        {"id": 1, "threshold": "", "label": "baseline-plain", "value": None, "arm": "all"},
    ]
    for entry in plan["thresholds"]:
        for point in entry["grid"]:
            configs.append(
                {
                    "id": len(configs),
                    "threshold": entry["name"],
                    "label": point["label"],
                    "value": point["value"],
                    "arm": entry["arm"],
                }
            )
    return configs


def benchmark_datasets(plan: dict, manifest: dict, only: list[str] | None = None) -> list[dict]:
    roles = set(plan["cases"]["roles"])
    if not roles <= ALLOWED_ROLES or roles & GATED_ROLES:
        raise SystemExit(f"the sensitivity study runs on development roles only, not {roles}")
    datasets = [d for d in manifest["datasets"] if d["role"] in roles]
    if only:
        datasets = [d for d in datasets if d["id"] in set(only)]
    bench.refuse_held_out_3(datasets)
    return datasets


def case_list(plan: dict, datasets: list[dict], max_cases: int | None = None) -> list[dict]:
    """Every case of the benchmark profile the plan names, in benchmark order."""
    protocol = json.loads(bench.PROTOCOL.read_text())
    specs = {spec["id"]: spec for spec in protocol["corruption_tests"]}
    cases = plan["cases"]
    profile = {"seeds": cases["seeds"], "ends_only": cases["ends_only"]}
    out = []
    for _, dataset, name, level, seed in bench.work_plan(datasets, specs, profile):
        out.append({"dataset": dataset["id"], "corruption": name, "level": level, "seed": seed})
    if max_cases:
        out = _spread(out, max_cases)
    return [{"index": i, **case} for i, case in enumerate(out)]


def _spread(items: list[dict], keep: int) -> list[dict]:
    """`keep` items spread evenly over the list, so a smoke run sees every panel."""
    if keep >= len(items):
        return items
    picks = sorted({round(i * (len(items) - 1) / max(1, keep - 1)) for i in range(keep)})
    return [items[i] for i in picks]


def units(n_cases: int, n_configs: int) -> list[tuple[int, int, int]]:
    """(unit index, case index, config index), case-major.

    Case-major so a worker meets the same case many times in a row and builds
    its corrupted panel once.
    """
    return [
        (case * n_configs + config, case, config)
        for case in range(n_cases)
        for config in range(n_configs)
    ]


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


def task_digest(cases: list[dict], configs: list[dict]) -> str:
    """One digest over exactly what is run: shards with different ones refuse to merge."""
    body = json.dumps({"cases": cases, "configs": configs}, sort_keys=True)
    return hashlib.sha256(body.encode()).hexdigest()


# --------------------------------------------------------------------------
# Running one unit (inside a worker)
# --------------------------------------------------------------------------

_STATE: dict[str, Any] = {}
_PREPARED: dict[int, dict] = {}
_KEEP_PREPARED = 3


def _init(data_dir: Path, plan: dict, cases: list[dict], configs: list[dict]) -> None:
    _STATE.clear()
    _PREPARED.clear()
    manifest = load_manifest()
    _STATE.update(
        data_dir=data_dir,
        plan=plan,
        cases=cases,
        configs=configs,
        datasets={d["id"]: d for d in benchmark_datasets(plan, manifest)},
        thresholds={t["name"]: t for t in plan["thresholds"]},
        bindings={},
        panels={},
    )


def _panel(dataset: dict) -> pd.DataFrame:
    panels = _STATE["panels"]
    if dataset["id"] not in panels:
        panels[dataset["id"]] = bench.load_panel(dataset, _STATE["data_dir"])[0]
    frame: pd.DataFrame = panels[dataset["id"]]
    return frame


def prepare(case: dict) -> dict:
    """The case's panel, key and confirmed entities, built once per worker."""
    if case["index"] in _PREPARED:
        return _PREPARED[case["index"]]
    dataset = _STATE["datasets"][case["dataset"]]
    original = _panel(dataset)
    key, time_column = list(dataset["entity_key"]), dataset["time_column"]
    prepared: dict[str, Any] = {"original": original, "corrupted": None, "skip": ""}
    if case["corruption"] is None:
        prepared.update(df=original, key=key, time_column=time_column)
        prepared["confirmed"] = (
            original[key[0]].astype(str).unique() if len(key) == 1 else np.array([])
        )
    else:
        rng = rng_for(dataset["id"], case["corruption"], case["level"], case["seed"])
        try:
            corrupted = CORRUPTIONS[case["corruption"]](
                original, key, time_column, case["level"], rng
            )
        except ValueError as error:  # a corruption this panel cannot express
            prepared["skip"] = str(error)
            corrupted = None
        if corrupted is not None:
            prepared.update(
                df=corrupted.df,
                key=corrupted.key,
                time_column=corrupted.time_column,
                corrupted=corrupted,
                confirmed=bench.untouched_entities(original, corrupted.df, corrupted.key),
            )
    while len(_PREPARED) >= _KEEP_PREPARED:
        _PREPARED.pop(next(iter(_PREPARED)))
    _PREPARED[case["index"]] = prepared
    return prepared


def _bindings(name: str) -> probe.Bindings:
    cache = _STATE["bindings"]
    if name not in cache:
        module, attr = name.rsplit(".", 1)
        cache[name] = probe.bindings(module, attr)
    found: probe.Bindings = cache[name]
    return found


def _setting(config: dict) -> tuple[KeyValidationPolicy, TrapPolicy, int, Any]:
    """The policies, n_shuffles and patch context one configuration runs under."""
    key_policy, trap_policy = KeyValidationPolicy(), TrapPolicy()
    n_shuffles = int(_STATE["plan"]["cases"]["n_shuffles"])
    context: Any = contextlib.nullcontext()
    name, value = config["threshold"], config["value"]
    if not name:
        return key_policy, trap_policy, n_shuffles, context
    kind = kind_of(name)
    if kind == "policy":
        cls, field = name.split(".")
        if cls == "KeyValidationPolicy":
            key_policy = dataclasses.replace(key_policy, **{field: value})
        else:
            trap_policy = dataclasses.replace(trap_policy, **{field: value})
    elif kind == "call":
        n_shuffles = int(value)
    else:
        default = _STATE["thresholds"][name]["default"]
        context = probe.patched(_bindings(name), default, value)
    return key_policy, trap_policy, n_shuffles, context


def _key_arm(prepared: dict, policy: KeyValidationPolicy, n_shuffles: int, anchored: bool):
    report = validate_key(
        prepared["df"],
        prepared["key"],
        prepared["time_column"],
        policy=policy,
        n_shuffles=n_shuffles,
    )
    out = {"status": report.status, "reason": bench.reason_of(report)}
    if anchored:
        run = bench.anchored_run(
            prepared["df"],
            prepared["key"],
            prepared["time_column"],
            prepared["confirmed"],
            policy,
            n_shuffles,
        )
        out.update(anchored_status=run["anchored_status"], anchored_reason=run["anchored_reason"])
    return report, out


def _counter_arm(prepared: dict, policy: TrapPolicy) -> dict:
    report = detect_counters(
        prepared["df"], prepared["key"], prepared["time_column"], policy=policy
    )
    return {"counter_status": report.status, "counters": sorted(report.counters)}


def _expectation(case: dict, prepared: dict, duplicate_rate: float) -> tuple[str, str]:
    if case["corruption"] is None:
        return bench.KEY_CORRECT, ""
    return bench.case_expectation(
        prepared["corrupted"],
        case["corruption"],
        case["level"],
        duplicate_rate,
        KeyValidationPolicy().duplicate_cell_rate,
        prepared["original"],
    )


def _arms(case: dict, prepared: dict, config: dict, reads: set[str] | None) -> dict:
    key_policy, trap_policy, n_shuffles, context = _setting(config)
    if reads is not None:
        key_policy = probe.recording_class(KeyValidationPolicy, reads)()
        trap_policy = probe.recording_class(TrapPolicy, reads)()
    out: dict[str, Any] = {}
    with context:
        if config["arm"] in ("key", "all"):
            report, fields = _key_arm(
                prepared, key_policy, n_shuffles, _STATE["plan"]["cases"]["anchored"]
            )
            out.update(fields)
            if config["arm"] == "all":
                expectation, effect = _expectation(case, prepared, report.duplicate_rate)
                out.update(expectation=expectation, linkage_effect=effect)
        if config["arm"] in ("counters", "all"):
            out.update(_counter_arm(prepared, trap_policy))
    return out


def _traced(case: dict, prepared: dict, config: dict) -> dict:
    """The baseline with every threshold read recorded."""
    reads: set[str] = set()
    plan = _STATE["plan"]
    names = [t["name"] for t in plan["thresholds"] if t["kind"] == "constant"]
    names += [n for n in plan.get("traced_excluded", []) if kind_of(n) == "constant"]
    constants = {name: _bindings(name) for name in names}
    reach = probe.reach_for(constants)
    with reach.tracing():
        out = _arms(case, prepared, config, reads)
    calls = {t["name"] for t in plan["thresholds"] if t["kind"] == "call"}
    out["reach"] = sorted(reads | reach.reads | calls)
    return out


def run_unit(task: tuple[int, int, int]) -> dict:
    index, case_index, config_index = task
    case = _STATE["cases"][case_index]
    config = _STATE["configs"][config_index]
    started, cpu = time.perf_counter(), time.process_time()
    result: dict[str, Any] = {"index": index, "case": case_index, "config": config_index}
    prepared = prepare(case)
    if prepared["skip"]:
        return {
            **result,
            "status": "skipped",
            "reason": prepared["skip"],
            "seconds": 0.0,
            "cpu": 0.0,
        }
    try:
        if config.get("trace"):
            result.update(_traced(case, prepared, config))
        else:
            result.update(_arms(case, prepared, config, None))
    except Exception as error:  # recorded, not raised: an error is a result here
        result.update(status="error", reason=f"{type(error).__name__}: {error}"[:300])
        if isinstance(error, RuntimeError) and "refusing to continue" in str(error):
            raise
    # Wall time, and this process's CPU time: on a shared machine only the
    # second says what a dedicated core would take.
    result["seconds"] = round(time.perf_counter() - started, 4)
    result["cpu"] = round(time.process_time() - cpu, 4)
    return result


def run_tasks(tasks: list[tuple[int, int, int]], context: tuple, workers: int) -> list[dict]:
    if workers <= 1:
        _init(*context)
        return [run_unit(t) for t in tasks]
    with ProcessPoolExecutor(max_workers=workers, initializer=_init, initargs=context) as pool:
        done = list(pool.map(run_unit, tasks, chunksize=1))
    return sorted(done, key=lambda r: r["index"])


# --------------------------------------------------------------------------
# A shard
# --------------------------------------------------------------------------


def code_files() -> list[str]:
    package = sorted(
        str(p.relative_to(ROOT)) for p in Path(paneldx.__file__).resolve().parent.rglob("*.py")
    )
    return package + list(HARNESS_FILES)


def code_digests() -> dict[str, str]:
    return {name: sha256_file(ROOT / name) for name in code_files()}


def code_sha256(digests: dict[str, str]) -> str:
    return hashlib.sha256(json.dumps(digests, sort_keys=True).encode()).hexdigest()


def environment() -> dict:
    return {
        "paneldx_version": paneldx.__version__,
        "python": platform.python_version(),
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "platform": platform.platform(),
        "cpu_count": os.cpu_count(),
    }


def verify_bundle(data_dir: Path, datasets: list[dict]) -> dict:
    """When the data directory is a bundle, every file must match it and the manifest."""
    path = data_dir / BUNDLE_FILE
    if not path.exists():
        return {}
    bundle: dict = json.loads(path.read_text())
    problems = [
        f"{d['file']} is not the file the manifest registers for {d['id']}"
        for d in datasets
        if bundle["files"].get(d["file"], {}).get("sha256") != d["sha256"]
    ]
    if problems:
        raise SystemExit("refusing to run on this bundle:\n  " + "\n  ".join(problems))
    return dict(bundle["files"])


def _selection(args: argparse.Namespace) -> dict:
    return {
        "only": sorted(args.only or []),
        "max_values": args.max_values,
        "datasets": sorted(args.datasets or []),
        "max_cases": args.max_cases,
    }


def resolve(selection: dict) -> tuple[dict, list[dict], list[dict], list[dict]]:
    """(effective plan, datasets, cases, configurations) for a selection."""
    plan = select(load_plan(), selection)
    datasets = benchmark_datasets(plan, load_manifest(), selection.get("datasets") or None)
    cases = case_list(plan, datasets, selection.get("max_cases"))
    return plan, datasets, cases, configurations(plan)


def run_shard(args: argparse.Namespace) -> Path:
    selection = _selection(args)
    plan, datasets, cases, configs = resolve(selection)
    bundle = verify_bundle(args.data_dir, datasets)
    every = units(len(cases), len(configs))
    k, n = args.shard
    chosen = [every[i] for i in shard_indices(len(every), k, n)]
    print(f"shard {k}/{n}: {len(chosen)} of {len(every)} units, workers {args.workers}")
    # Digested before the run, so the record names the code that ran.
    digests = code_digests()
    started = time.time()
    results = run_tasks(chosen, (args.data_dir, plan, cases, configs), args.workers)
    record = {
        "format": "paneldx-sensitivity-shard",
        "study": STUDY,
        "shard": [k, n],
        "plan_sha256": plan_sha256(load_plan()),
        "selection": selection,
        "task_sha256": task_digest(cases, configs),
        "units_in_plan": len(every),
        "code_sha256": code_sha256(digests),
        "code_files": digests,
        "bundle_files": bundle,
        "opened_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "elapsed_seconds": round(time.time() - started, 1),
        "environment": environment(),
        "results": results,
    }
    out = args.out / "shards" / f"shard-{k:02d}-of-{n:02d}.json.gz"
    out.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(out, "wt") as handle:
        json.dump(record, handle)
    print(f"wrote {out} in {record['elapsed_seconds']} s")
    return Path(out)


# --------------------------------------------------------------------------
# Merging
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


def _shard_problems(shards: list[dict], task_sha: str, plan_sha: str) -> list[str]:
    problems = [
        f"shard {s['shard']} was run on another task list or plan"
        for s in shards
        if s["task_sha256"] != task_sha or s["plan_sha256"] != plan_sha
    ]
    if len({s["code_sha256"] for s in shards}) > 1:
        problems.append("shards were run on different code")
    if len({s["shard"][1] for s in shards}) > 1:
        problems.append("shards come from different shard counts")
    return problems


def check_shards(shards: list[dict], n_units: int, task_sha: str, plan_sha: str) -> list[dict]:
    """All shards from one plan, one cut and one code; every unit exactly once."""
    problems = _shard_problems(shards, task_sha, plan_sha)
    results = sorted((r for s in shards for r in s["results"]), key=lambda r: r["index"])
    if [r["index"] for r in results] != list(range(n_units)):
        problems.append(f"units covered {len({r['index'] for r in results})} of {n_units}")
    if problems:
        raise SystemExit("refusing to merge:\n  " + "\n  ".join(problems))
    return results


CLEAN = "clean"
DAMAGED = "damaged"


def category(expectation: str) -> str | None:
    """Clean: the key is still correct. Damaged: a broken key or a contradiction."""
    if expectation == bench.KEY_CORRECT:
        return CLEAN
    if expectation in (bench.BROKEN_KEY, bench.STRUCTURAL):
        return DAMAGED
    return None  # no_effect, future_information: not scored


def detected(expectation: str, status: str, reason: str) -> bool:
    """The benchmark's own reading: a contradiction needs `fail`; a broken key a flag."""
    if expectation == bench.STRUCTURAL:
        return status == "fail"
    return metrics.is_flagged(status, reason)


def transition(before: str, after: str) -> str:
    """How one status moved. Fail first: that is the costly direction."""
    if before == after:
        return "same"
    if after == "error":
        return "error"
    if after == "fail":
        return "to_fail"
    if before == "fail":
        return "from_fail"
    if after == "inconclusive":
        return "to_inconclusive"
    if before == "inconclusive":
        return "from_inconclusive"
    return "pass_warn"


TRANSITIONS = ("to_fail", "from_fail", "to_inconclusive", "from_inconclusive", "pass_warn", "error")


def baseline_rows(results: list[dict]) -> dict[int, dict]:
    """case index -> the traced baseline, for every case that ran without error."""
    return {
        r["case"]: r
        for r in results
        if r["config"] == 0 and r.get("status") not in ("skipped", "error", None)
    }


def _changes(rows: list[tuple[dict, dict]], field: str) -> Counter:
    return Counter(
        transition(base.get(field, ""), row.get(field, "") or "")
        for base, row in rows
        if base.get(field)
    )


def _rates(rows: list[tuple[dict, dict]], use_row: bool) -> dict[str, float | None]:
    clean = [(b, r) for b, r in rows if category(b["expectation"]) == CLEAN]
    damaged = [(b, r) for b, r in rows if category(b["expectation"]) == DAMAGED]

    def pick(pair: tuple[dict, dict]) -> dict:
        return pair[1] if use_row else pair[0]

    def share(items: list, hit) -> float | None:
        return round(sum(map(hit, items)) / len(items), 6) if items else None

    return {
        "false_fail": share(clean, lambda p: pick(p)["status"] == "fail"),
        "detection": share(
            damaged,
            lambda p: detected(p[0]["expectation"], pick(p)["status"], pick(p).get("reason", "")),
        ),
        "unsafe": share(
            [p for p in damaged if p[0]["expectation"] == bench.BROKEN_KEY],
            lambda p: metrics.is_unsafe(pick(p)["status"], pick(p).get("reason", "")),
        ),
    }


def _share(counter: Counter, total: int) -> float | None:
    changed = sum(v for k, v in counter.items() if k != "same")
    return round(changed / total, 6) if total else None


def _arm_fields(config: dict) -> tuple[str, ...]:
    if config["arm"] == "counters":
        return ("counter_status", "counters")
    return ("status", "anchored_status")


def config_row(config: dict, threshold: dict, pairs: list[tuple[dict, dict]]) -> dict:
    """One row of results.csv: one threshold at one value against the baseline."""
    row: dict[str, Any] = {
        "threshold": config["threshold"],
        "group": threshold["group"],
        "basis": threshold["basis"],
        "arm": config["arm"],
        "default": threshold["default"],
        "label": config["label"],
        "value": config["value"],
        "cases": len(pairs),
        "reached_cases": sum(config["threshold"] in b.get("reach", ()) for b, _ in pairs),
    }
    field = _arm_fields(config)[0]
    for name in (CLEAN, DAMAGED):
        part = [(b, r) for b, r in pairs if category(b["expectation"]) == name]
        moved = _moved(part, config)
        row[f"{name}_cases"] = len(part)
        row[f"{name}_changed"] = len(moved)
        row[f"{name}_changed_share"] = round(len(moved) / len(part), 6) if part else None
        counts = _changes(moved, field)
        for kind in TRANSITIONS:
            row[f"{name}_{kind}"] = counts.get(kind, 0)
    row["changed"] = row[f"{CLEAN}_changed"] + row[f"{DAMAGED}_changed"]
    row["changed_share"] = round(row["changed"] / len(pairs), 6) if pairs else None
    if config["arm"] == "key":
        row.update(_key_extras(pairs))
    row["errors"] = sum(r.get("status") == "error" for _, r in pairs)
    return row


def _moved(pairs: list[tuple[dict, dict]], config: dict) -> list[tuple[dict, dict]]:
    fields = _arm_fields(config)
    return [(b, r) for b, r in pairs if any(b.get(f) != r.get(f) for f in fields)]


def _key_extras(pairs: list[tuple[dict, dict]]) -> dict:
    base, now = _rates(pairs, use_row=False), _rates(pairs, use_row=True)
    out: dict[str, Any] = {}
    for name in ("false_fail", "detection", "unsafe"):
        out[f"baseline_{name}"] = base[name]
        out[name] = now[name]
    anchored = Counter(
        transition(b["anchored_status"], r.get("anchored_status", ""))
        for b, r in pairs
        if b.get("anchored_status")
    )
    out["anchored_changed"] = sum(v for k, v in anchored.items() if k != "same")
    out["status_changed"] = sum(b["status"] != r.get("status") for b, r in pairs)
    out["reason_only_changes"] = sum(
        b["status"] == r.get("status") and b.get("reason") != r.get("reason") for b, r in pairs
    )
    return out


def classify(rows: list[dict], kind: str) -> dict:
    """The class the plan defines, from every grid value of one threshold."""
    reached = kind == "call" or any(r["reached_cases"] for r in rows)
    changed = [r for r in rows if r["changed"]]
    if not reached:
        verdict = "inconsistent" if changed else "not_reached"
    elif not changed:
        verdict = "insensitive"
    else:
        verdict = "sensitive"
    return {
        "class": verdict,
        "inner": any(r["label"] in INNER for r in changed),
        "max_changed_share": _largest(rows, "changed_share"),
        "max_clean_changed_share": _largest(rows, "clean_changed_share"),
        "max_damaged_changed_share": _largest(rows, "damaged_changed_share"),
        "false_fails_up": any(_above(r, "false_fail") for r in rows),
        "detection_down": any(_above(r, "detection", lower=True) for r in rows),
    }


def _largest(rows: list[dict], name: str) -> float:
    return max((r[name] or 0.0 for r in rows), default=0.0)


def _above(row: dict, name: str, lower: bool = False) -> bool:
    """Whether a rate moved away from its baseline (down, with `lower`)."""
    now, base = row.get(name), row.get(f"baseline_{name}")
    if now is None or base is None:
        return False
    return bool(now < base) if lower else bool(now > base)


def note_for(entry: dict, rows: list[dict], verdict: dict, plan_sha: str) -> str:
    """The sentence the merge proposes for the registry note. Basis is not changed."""
    head = f"One-at-a-time sensitivity study (plan {plan_sha[:12]}): "
    values = ", ".join(f"{r['value']:g}" for r in rows)
    cases = rows[0]["cases"] if rows else 0
    if verdict["class"] == "not_reached":
        return head + f"not read on any of {cases} development cases; untested here."
    if verdict["class"] == "insensitive":
        return head + f"no verdict changed on {cases} development cases at {values}."
    worst = max(rows, key=lambda r: r["changed_share"] or 0.0)
    where = "including the inner steps" if verdict["inner"] else "at the outer steps only"
    return head + (
        f"verdicts change {where}; at {worst['value']:g} ({worst['label']}) "
        f"{worst['clean_changed']} of {worst['clean_cases']} clean and "
        f"{worst['damaged_changed']} of {worst['damaged_cases']} damaged cases changed status."
    )


def _pairs(results: list[dict], base: dict[int, dict], config_id: int) -> list[tuple[dict, dict]]:
    return [
        (base[r["case"]], r)
        for r in results
        if r["config"] == config_id
        and r["case"] in base
        and category(base[r["case"]]["expectation"])
    ]


def summarise(plan: dict, configs: list[dict], results: list[dict]) -> tuple[list, list, dict]:
    """(results.csv rows, per-threshold summaries, integrity checks)."""
    base = baseline_rows(results)
    entries = {t["name"]: t for t in plan["thresholds"]}
    rows = [
        config_row(c, entries[c["threshold"]], _pairs(results, base, c["id"]))
        for c in configs
        if c["threshold"]
    ]
    sha = plan_sha256(load_plan())
    per_threshold = []
    for entry in plan["thresholds"]:
        mine = [r for r in rows if r["threshold"] == entry["name"]]
        verdict = classify(mine, entry["kind"])
        per_threshold.append(
            {**_entry_summary(entry), **verdict, "note": note_for(entry, mine, verdict, sha)}
        )
    order = {"inconsistent": 0, "sensitive": 1, "insensitive": 2, "not_reached": 3}
    per_threshold.sort(key=lambda t: (order[t["class"]], -t["max_changed_share"], t["name"]))
    checks = integrity(results, base)
    checks["excluded"] = excluded_summary(plan, base, sha)
    return rows, per_threshold, checks


def excluded_summary(plan: dict, base: dict[int, dict], sha: str) -> list[dict]:
    """Every out-of-scope threshold, its reason, and how many baselines read it.

    `reached_cases` is None where the probe cannot see the threshold. A
    threshold excluded as unreached that the probe saw read is a scope error
    in the plan, reported here rather than quietly re-run; a shadowed default
    shows as read because the probe counts entry to the function.
    """
    traced = set(plan.get("traced_excluded", []))
    out = []
    for entry in plan["excluded"]:
        name = entry["name"]
        reached = sum(name in b.get("reach", ()) for b in base.values()) if name in traced else None
        note = (
            f"Not varied by the one-at-a-time sensitivity study (plan {sha[:12]}): "
            f"{entry['reason']}."
        )
        out.append({**entry, "reached_cases": reached, "note": note})
    return out


def _entry_summary(entry: dict) -> dict:
    return {
        "name": entry["name"],
        "group": entry["group"],
        "basis": entry["basis"],
        "arm": entry["arm"],
        "default": entry["default"],
        "grid": [g["value"] for g in entry["grid"]],
    }


def integrity(results: list[dict], base: dict[int, dict]) -> dict:
    """The plain baseline must reproduce the traced one on every case."""
    plain = {r["case"]: r for r in results if r["config"] == 1}
    fields = (
        "status",
        "reason",
        "anchored_status",
        "anchored_reason",
        "counter_status",
        "counters",
    )
    disagree = sorted(
        case for case, row in base.items() if any(row.get(f) != plain[case].get(f) for f in fields)
    )
    return {
        "cases_run": len(base),
        "cases_skipped": len({r["case"] for r in results if r.get("status") == "skipped"}),
        "baseline_errors": sum(r["config"] == 0 and r.get("status") == "error" for r in results),
        "plain_baseline_disagrees_on": disagree,
        "unscored_cases": sum(category(r["expectation"]) is None for r in base.values()),
    }


RESULT_FIELDS = (
    "threshold", "group", "basis", "arm", "default", "label", "value", "cases", "reached_cases",
    "changed", "changed_share", "clean_cases", "clean_changed", "clean_changed_share",
    "damaged_cases", "damaged_changed", "damaged_changed_share",
    *(f"{c}_{t}" for c in (CLEAN, DAMAGED) for t in TRANSITIONS),
    "status_changed", "anchored_changed", "reason_only_changes",
    "baseline_false_fail", "false_fail", "baseline_detection", "detection",
    "baseline_unsafe", "unsafe", "errors",
)  # fmt: skip


def results_csv(rows: list[dict]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(RESULT_FIELDS), extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue()


UNIT_FIELDS = (
    "index", "case", "config", "dataset", "corruption", "level", "seed", "threshold", "label",
    "value", "expectation", "status", "reason", "anchored_status", "anchored_reason",
    "counter_status", "counters", "seconds", "cpu",
)  # fmt: skip


def units_csv(results: list[dict], cases: list[dict], configs: list[dict], base: dict) -> bytes:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(UNIT_FIELDS), extrasaction="ignore")
    writer.writeheader()
    for r in results:
        case, config = cases[r["case"]], configs[r["config"]]
        writer.writerow(
            {
                **r,
                **{k: case[k] for k in ("dataset", "corruption", "level", "seed")},
                **{k: config[k] for k in ("threshold", "label", "value")},
                "expectation": base.get(r["case"], {}).get("expectation", ""),
                "counters": "|".join(r.get("counters", [])),
            }
        )
    return gzip.compress(buffer.getvalue().encode(), mtime=0)


def _fmt(value: Any) -> str:
    if value is None:
        return "-"
    if isinstance(value, float):
        return f"{value:.3g}"
    return str(value)


def _directions(rows: list[dict]) -> str:
    totals: Counter[str] = Counter()
    for r in rows:
        for name in (CLEAN, DAMAGED):
            for kind in TRANSITIONS:
                totals[f"{name} {kind}"] += r.get(f"{name}_{kind}", 0)
    return ", ".join(f"{k} {v}" for k, v in totals.items() if v) or "-"


def summary_md(per_threshold: list[dict], rows: list[dict], run: dict) -> str:
    lines = [
        "# Threshold sensitivity, one at a time",
        "",
        f"Generated by `python -m validation.harness.sensitivity --merge`; plan "
        f"`{run['plan_sha256'][:12]}`, {run['cases_run']} development cases, "
        f"{len(per_threshold)} thresholds. Development data only: a sensitivity record, "
        "not an accuracy measurement. Classes are defined in plan.md.",
        "",
        "| threshold | group | default | grid | class | max changed | clean | damaged "
        "| false fail (base -> range) | detection (base -> range) | reached | directions |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for t in per_threshold:
        mine = [r for r in rows if r["threshold"] == t["name"]]
        lines.append(
            f"| `{t['name']}` | {t['group']} | {_fmt(t['default'])} | "
            f"{', '.join(_fmt(v) for v in t['grid'])} | {t['class']}"
            f"{' (inner)' if t['class'] == 'sensitive' and t['inner'] else ''} | "
            f"{_fmt(t['max_changed_share'])} | {_fmt(t['max_clean_changed_share'])} | "
            f"{_fmt(t['max_damaged_changed_share'])} | {_span(mine, 'false_fail')} | "
            f"{_span(mine, 'detection')} | {max((r['reached_cases'] for r in mine), default=0)} | "
            f"{_directions(mine)} |"
        )
    checks = run["integrity"]
    lines += [
        "",
        f"Integrity: {checks['cases_run']} cases ran, {checks['cases_skipped']} skipped "
        f"(corruption not expressible), {checks['unscored_cases']} unscored (no effect), "
        f"{checks['baseline_errors']} baseline errors; the plain baseline disagrees with the "
        f"traced one on {len(checks['plain_baseline_disagrees_on'])} cases.",
        "",
    ]
    return "\n".join(lines)


def excluded_md(excluded: list[dict]) -> str:
    """The thresholds not varied, why, and whether the baseline read them."""
    lines = [
        "## Not varied",
        "",
        "Reasons are fixed in plan.json. `read on` counts baseline cases on which the "
        "reach probe saw the threshold read (- where it cannot see it); a nonzero count "
        "beside a 'not reached' reason is a scope error in the plan.",
        "",
        "| threshold | basis | read on | reason |",
        "|---|---|---|---|",
    ]
    for e in excluded:
        lines.append(
            f"| `{e['name']}` | {e['basis']} | {_fmt(e['reached_cases'])} | {e['reason']} |"
        )
    return "\n".join(lines) + "\n"


def _span(rows: list[dict], name: str) -> str:
    values = [float(r[name]) for r in rows if r.get(name) is not None]
    base = next((r.get(f"baseline_{name}") for r in rows), None)
    if not values:
        return "-"
    return f"{_fmt(base)} -> {_fmt(min(values))}..{_fmt(max(values))}"


def merge(args: argparse.Namespace) -> dict:
    shards = read_shards(args.shards_dir or args.out / "shards")
    selection = shards[0]["selection"]
    if any(s["selection"] != selection for s in shards):
        raise SystemExit("refusing to merge: shards were cut from the plan differently")
    plan, _, cases, configs = resolve(selection)
    results = check_shards(
        shards, len(cases) * len(configs), task_digest(cases, configs), plan_sha256(load_plan())
    )
    rows, per_threshold, checks = summarise(plan, configs, results)
    excluded = checks.pop("excluded")
    run = {
        "study": STUDY,
        "plan_sha256": plan_sha256(load_plan()),
        "selection": selection,
        "task_sha256": task_digest(cases, configs),
        "code_sha256": shards[0]["code_sha256"],
        "code_files": shards[0]["code_files"],
        "bundle_files": shards[0]["bundle_files"],
        "environments": [s["environment"] for s in shards],
        "shards": [{"shard": s["shard"], "elapsed_seconds": s["elapsed_seconds"]} for s in shards],
        "units": len(results),
        "cases_run": checks["cases_run"],
        "unit_wall_seconds": round(sum(r.get("seconds", 0.0) for r in results), 1),
        "unit_cpu_seconds": round(sum(r.get("cpu", 0.0) for r in results), 1),
        "integrity": checks,
        "merged_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    unit_bytes = units_csv(results, cases, configs, baseline_rows(results))
    write_outputs(args.out, rows, per_threshold, excluded, run, unit_bytes)
    return run


def registry_notes(per_threshold: list[dict], excluded: list[dict]) -> dict[str, str]:
    """Proposed registry notes: every threshold run, and every unjustified one not run.

    Applied by hand; the basis of an entry is never changed by this study.
    """
    notes = {t["name"]: t["note"] for t in per_threshold}
    notes.update({e["name"]: e["note"] for e in excluded if e["basis"] == "unjustified"})
    return notes


def write_outputs(
    out: Path, rows: list, per_threshold: list, excluded: list, run: dict, unit_bytes: bytes
) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.csv").write_text(results_csv(rows))
    (out / "thresholds.json").write_text(json.dumps(per_threshold, indent=1) + "\n")
    (out / "excluded.json").write_text(json.dumps(excluded, indent=1) + "\n")
    (out / "registry_notes.json").write_text(
        json.dumps(registry_notes(per_threshold, excluded), indent=1) + "\n"
    )
    (out / "summary.md").write_text(summary_md(per_threshold, rows, run) + excluded_md(excluded))
    (out / "run.json").write_text(json.dumps(run, indent=1) + "\n")
    (out / "units.csv.gz").write_bytes(unit_bytes)
    print(f"merged {run['units']} units -> {out}")


# --------------------------------------------------------------------------
# Plan views, the data bundle, the command line
# --------------------------------------------------------------------------


def write_plan(path: Path = PLAN) -> dict:
    plan = build_plan(json.loads(REGISTRY.read_text()))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(plan, indent=1) + "\n")
    print(f"wrote {path} ({len(plan['thresholds'])} thresholds, sha256 {plan_sha256(plan)[:12]})")
    return plan


def plan_only(args: argparse.Namespace) -> dict:
    plan, datasets, cases, configs = resolve(_selection(args))
    every = len(cases) * len(configs)
    shown = {
        "plan_sha256": plan_sha256(load_plan()),
        "datasets": [d["id"] for d in datasets],
        "thresholds": len(plan["thresholds"]),
        "configurations": len(configs),
        "cases": len(cases),
        "units": every,
        "shards": {k: len(shard_indices(every, k, args.shards)) for k in range(1, args.shards + 1)},
    }
    print(json.dumps(shown, indent=1))
    return shown


def build_bundle(target: Path, data_dir: Path) -> dict:
    """Copy the development panels into `target` beside a bundle.json of digests."""
    plan = load_plan()
    datasets = benchmark_datasets(plan, load_manifest())
    target.mkdir(parents=True, exist_ok=True)
    files = {}
    for dataset in datasets:
        source = data_dir / dataset["file"]
        if sha256_file(source) != dataset["sha256"]:
            raise SystemExit(f"{source} does not match the manifest; refusing to bundle it")
        shutil.copyfile(source, target / dataset["file"])
        files[dataset["file"]] = {"sha256": dataset["sha256"], "dataset": dataset["id"]}
    bundle = {"study": STUDY, "files": files}
    (target / BUNDLE_FILE).write_text(json.dumps(bundle, indent=1) + "\n")
    print(f"bundled {len(files)} panels into {target}")
    return bundle


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--write-plan", action="store_true", help="write plan.json and stop")
    p.add_argument("--plan-only", action="store_true", help="print units and shards and stop")
    p.add_argument("--bundle", type=Path, default=None, help="copy the panels here and stop")
    p.add_argument("--data-dir", type=Path, default=ROOT / "tests" / "validation" / "data")
    p.add_argument("--out", type=Path, default=OUT / "run")
    p.add_argument("--shard", type=parse_shard, default=None, help="k/n; default 1/1")
    p.add_argument("--shards", type=int, default=15, help="with --plan-only: shard count")
    p.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    p.add_argument("--merge", action="store_true", help="combine shard outputs")
    p.add_argument("--shards-dir", type=Path, default=None)
    p.add_argument("--only", action="append", help="smoke: run this threshold (repeatable)")
    p.add_argument("--max-values", type=int, default=None, help="smoke: grid values kept")
    p.add_argument("--datasets", action="append", help="smoke: keep this panel (repeatable)")
    p.add_argument("--max-cases", type=int, default=None, help="smoke: cases kept, spread out")
    return p


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if args.write_plan:
        write_plan()
    elif args.plan_only:
        plan_only(args)
    elif args.bundle is not None:
        build_bundle(args.bundle, args.data_dir)
    elif args.merge:
        merge(args)
    else:
        sharded = args.shard is not None
        args.shard = args.shard or (1, 1)
        run_shard(args)
        if not sharded:
            merge(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
