"""The locked final test of paneldx 0.6.0 (protocol 3.33.0): both stages, once, on `held_out_2`.

    # the plan only: units, shards, plan hash; reads no data
    python -m validation.harness.locked_final --plan-only --shards 4

    # one shard (a Kaggle job), or everything at once with --shard 1/1
    python -m validation.harness.locked_final --open-held-out-2 --shard 2/4 \
        --data-dir <bundle> --out <dir> --workers 4

    # combine the downloaded shard outputs; writes stage1/, stage2/ and gates.json
    python -m validation.harness.locked_final --open-held-out-2 --merge --out <dir>

Two parts, run in the same job and sharded together:

- **Stage 1**: the corruption benchmark of `cases.py` on the three `held_out_2`
  panels, with the development profile v0.6.0-final used (seeds 0-9, 3 shuffles,
  every level), the same per-case records, and Gate A from `gate_a.py`.
- **Stage 2**: the real-source anchor of 3.32.1/3.32.2 on the same panels, each
  lookup a comparison with an official second source (`heldout2_sources`).
  Eleven cells, four arms (none, paneldx suspicion, adversarial, aligned with the
  source's clean-key disputes), budgets 10/20/30, 2,000 designs per cell, both
  fail rules, and the same designs drawn a second way: through
  `paneldx.anchor.draw_anchor`, so the shipped rule (every lookup uniform when
  targeted lookups cannot reach a fail) is what is scored.

The plan is a fixed list of units (one benchmark case, or one corrupted panel of
Stage 2). Shard k of n runs the units whose index is k - 1 modulo n, so shards
are disjoint, cover the plan, and do not depend on how many workers ran them.
Every unit's randomness comes from its own identity, so a merged sharded run
equals an unsharded one except for recorded runtimes.

Nothing runs without `--open-held-out-2`, and nothing runs on a data directory
whose files do not match `bundle.json` and the SHA-256s registered in the
manifest.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import os
import platform
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from paneldx import KeyValidationPolicy
from paneldx import __version__ as paneldx_version
from paneldx.anchor import draw_anchor
from validation.harness import cases as benchmark
from validation.harness import gate_a
from validation.harness import real_source_anchor as rsa
from validation.harness.corruptions import POSITIONAL_KEY, positional_rekey, rng_for
from validation.harness.heldout2_sources import (
    SPECS,
    SourceSpec,
    answer_all_from_first,
    crosswalk,
    official_for,
)
from validation.manifest import (
    HELD_OUT_2_ROLES,
    HELD_OUT_3_ROLES,
    ROOT,
    held_out_3_digests,
    load_manifest,
    sha256_file,
)

AMENDMENT = "3.33.0"
ROLE = next(iter(HELD_OUT_2_ROLES))
BUNDLE_FILE = "bundle.json"
# Stage 1: the development profile exactly as v0.6.0-final ran it; only the role differs.
STAGE1_PROFILE: dict = {**benchmark.PROFILES["development"], "roles": [ROLE]}
# Stage 2: 3.32.1's grid, plus the aligned arm and the shipped draw.
ARMS = ("none", "paneldx", "adversarial", "aligned")
PATHS = ("direct", "shipped")
CELLS = rsa.CELLS
BUDGETS = rsa.BUDGETS
RULES = rsa.RULES
CORRUPTION_SEEDS = rsa.CORRUPTION_SEEDS
DESIGNS_PER_PANEL = rsa.DESIGNS_PER_PANEL
ALPHA, VERIFY_SHARE = rsa.ALPHA, rsa.VERIFY_SHARE
CHECK_AGAINST_SCORE = 3  # shipped designs per group re-scored with Anchor.score()
CODE_SCOPES = ("paneldx", "validation/harness", "validation/manifest.py", "scripts")


# --------------------------------------------------------------------------
# The plan
# --------------------------------------------------------------------------


def held_out_2_datasets(manifest: dict) -> list[dict]:
    return refuse_held_out_3([d for d in manifest["datasets"] if d["role"] == ROLE])


def refuse_held_out_3(datasets: list[dict]) -> list[dict]:
    """This runner is 0.6.0's; the 0.7.0 locked split is never one of its panels."""
    locked = [d["id"] for d in datasets if d.get("role") in HELD_OUT_3_ROLES]
    locked += [d["id"] for d in datasets if d.get("sha256") in held_out_3_digests()]
    if locked:
        names = ", ".join(sorted(set(locked)))
        raise SystemExit(
            f"refusing held_out_3 panels in the 0.6.0 locked runner: {names}. "
            "Only the 0.7.0 locked runner opens them (protocol 3.34.0)."
        )
    return datasets


def stage1_items(datasets: list[dict], protocol: dict) -> list[tuple]:
    specs = {spec["id"]: spec for spec in protocol["corruption_tests"]}
    return benchmark.work_plan(datasets, specs, STAGE1_PROFILE)


def stage2_units(panels: list[str]) -> list[list]:
    units: list[list] = []
    for panel in panels:
        for name, kind, _ in CELLS:
            seeds = (0,) if kind in ("clean", "rekey") else CORRUPTION_SEEDS
            units.extend(["stage2", panel, name, int(s)] for s in seeds)
    return units


def stage1_ident(item: tuple) -> list:
    (_, case_index), dataset, name, level, seed = item
    return ["stage1", dataset["id"], case_index, name, level, seed]


def plan_units(manifest: dict, protocol: dict) -> tuple[list[list], list[tuple | None]]:
    """Every unit in plan order, and the benchmark item behind each Stage 1 unit."""
    datasets = held_out_2_datasets(manifest)
    items = stage1_items(datasets, protocol)
    units = [stage1_ident(i) for i in items] + stage2_units([d["id"] for d in datasets])
    return units, [*items, *([None] * (len(units) - len(items)))]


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
    """One digest over the code the run depends on: shards from different code refuse to merge."""
    h = hashlib.sha256()
    for scope in CODE_SCOPES:
        base = ROOT / scope
        files = [base] if base.is_file() else sorted(base.rglob("*.py"))
        for path in files:
            h.update(str(path.relative_to(ROOT)).encode() + b"\0" + path.read_bytes() + b"\0")
    return h.hexdigest()


# --------------------------------------------------------------------------
# The data directory: verified before anything else
# --------------------------------------------------------------------------


def verify_bundle(data_dir: Path, datasets: list[dict]) -> dict:
    """Refuse a data directory whose files differ from bundle.json or from the manifest."""
    path = data_dir / BUNDLE_FILE
    if not path.exists():
        raise SystemExit(
            f"{data_dir} has no {BUNDLE_FILE}; build it with scripts.build_heldout2_bundle"
        )
    bundle = json.loads(path.read_text())
    problems = []
    locked = held_out_3_digests()
    for name, info in bundle["files"].items():
        target = data_dir / name
        if not target.exists():
            problems.append(f"{name} is missing")
            continue
        digest = sha256_file(target)
        if digest in locked or info["sha256"] in locked:
            problems.append(f"{name} is a held_out_3 file (protocol 3.34.0); never opened here")
        elif digest != info["sha256"]:
            problems.append(f"{name} does not match its sha256 in {BUNDLE_FILE}")
    for d in datasets:
        if bundle["files"].get(d["file"], {}).get("sha256") != d["sha256"]:
            problems.append(f"{d['file']} is not the file registered for {d['id']}")
    for spec in SPECS.values():
        if spec.official_file not in bundle["files"]:
            problems.append(f"{spec.official_file} (second source) is not in the bundle")
    if problems:
        raise SystemExit("refusing to run on this data directory:\n  " + "\n  ".join(problems))
    return dict(bundle)


# --------------------------------------------------------------------------
# Stage 2: one corrupted panel
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Context:
    """A panel with its truth column, its official record, and the source's clean disputes."""

    spec: SourceSpec
    panel: rsa.Panel
    base: pd.DataFrame
    sizes: dict
    official: pd.DataFrame
    crosswalk: dict
    clean: dict  # ID -> Lookup on the documented key

    @property
    def disputed(self) -> set[str]:
        return {str(i) for i, a in self.clean.items() if a.not_one_entity}

    def oracle(self, df: pd.DataFrame) -> dict:
        """Every ID's lookup, made without the truth column."""
        s = self.spec
        visible = df.drop(columns=[rsa.ORIGIN])
        cw = {i: self.crosswalk.get(i) for i in visible[s.key].unique()}
        return answer_all_from_first(visible, s.key, s.time_column, cw, self.official, s.checks)


def make_context(
    spec: SourceSpec, frame: pd.DataFrame, official: pd.DataFrame, cw: dict
) -> Context:
    """The panel with its hidden truth column, and the source's answers on the documented key."""
    base = frame.copy()
    base[spec.key] = base[spec.key].astype(object)
    base[rsa.ORIGIN] = base[spec.key]
    panel = rsa.Panel(spec.panel, spec.file, spec.key, spec.time_column, spec.checks, spec.checks)
    sizes = base.groupby(rsa.ORIGIN).size().to_dict()
    ctx = Context(spec, panel, base, sizes, official, cw, {})
    return replace(ctx, clean=ctx.oracle(base))


def load_context(spec: SourceSpec, data_dir: Path) -> Context:
    frame = pd.read_csv(data_dir / spec.file)
    cw = crosswalk(spec.panel, frame[spec.key].unique())
    return make_context(spec, frame, official_for(spec.panel, data_dir), cw)


def rekey_valid_names(df: pd.DataFrame, panel: rsa.Panel, seed: int) -> pd.DataFrame:
    """Positional key, each position labelled with the name it held in its first period.

    3.32.1 took the panel's first period; on an unbalanced panel a position can
    first appear later, and the name it holds then is the valid-looking label.
    On a balanced panel the two are the same.
    """
    rng = rng_for(panel.name, "rekey", 1.0, seed)
    c = positional_rekey(df, [panel.key], panel.time_column, 1.0, rng).df
    ordered = c.sort_values(panel.time_column, kind="stable")
    first = ordered.groupby(POSITIONAL_KEY, sort=False)[rsa.ORIGIN].first()
    c[panel.key] = c[POSITIONAL_KEY].map(first)
    return c.drop(columns=[POSITIONAL_KEY])


def corrupt(ctx: Context, kind: str, level: float, seed: int) -> pd.DataFrame:
    if kind == "rekey":
        return rekey_valid_names(ctx.base, ctx.panel, seed)
    return rsa.corrupt(ctx.base, ctx.panel, kind, level, seed)


def arm_scores(ids: list, paneldx: dict, disputed: set[str]) -> dict:
    """Per arm, the suspicion mapping a design is drawn with (None: no AI)."""
    return {
        "none": None,
        "paneldx": {i: paneldx[i] for i in ids},
        "adversarial": {i: 1.0 - paneldx[i] for i in ids},
        "aligned": {i: float(str(i) in disputed) for i in ids},
    }


def run_direct(ids, answers, scores, budget, designs, seed_base, e) -> dict:
    """`paneldx.active_anchor.design` + `estimate` (both rules), as 3.32.1 ran them."""
    arm = "none" if scores is None else "paneldx"  # rsa reads the mapping as-is under "paneldx"
    table = scores if scores is not None else dict.fromkeys(ids, 0.0)
    return rsa.run_designs(ids, answers, table, arm, budget, designs, seed_base, e)


def _check_shipped(anchor, answers: dict, res: rsa.Scored, rule: str) -> None:
    ref = anchor.with_answers({i: answers[i] for i in anchor.design.ask}).score()
    if (
        (ref.verdict == rsa.FAIL) != res.fail(rule)
        or (ref.verdict == rsa.VERIFIED) != res.verified(rule)
        or ref.fail_p_value != res.fail_p[rule]
        or ref.verified_upper != res.verified_upper
    ):
        raise RuntimeError(f"fast_estimate drifted from Anchor.score ({rule}): {ref} vs {res}")


def run_shipped(frame, key, tc, answers, scores, budget, designs, seed_base, e) -> dict:
    """The same seeds drawn through `paneldx.anchor.draw_anchor`, each rule as the user would."""
    by_text = {str(i): bool(v) for i, v in answers.items()}
    mapping = None if scores is None else {str(i): float(v) for i, v in scores.items()}
    out: dict[str, Any] = {"fail": dict.fromkeys(RULES, 0), "verified": dict.fromkeys(RULES, 0)}
    out.update(all_uniform=dict.fromkeys(RULES, 0), asked=dict.fromkeys(RULES, 0), checks=0)
    for rule in RULES:
        for k in range(designs):
            anchor = draw_anchor(
                frame,
                key,
                tc,
                scores=mapping,
                budget=budget,
                seed=seed_base + k,
                source_error=e,
                alpha=ALPHA,
                verify_share=VERIFY_SHARE,
                independent_errors=rule == "independent",
            )
            d = anchor.design
            res = rsa.fast_estimate(d, np.array([by_text[i] for i in d.ids]), e)
            if k < CHECK_AGAINST_SCORE:
                _check_shipped(anchor, by_text, res, rule)
                out["checks"] += 1
            out["fail"][rule] += res.fail(rule)
            out["verified"][rule] += res.verified(rule)
            out["all_uniform"][rule] += d.uniform_share == 1.0
            out["asked"][rule] += res.asked
    out["designs"] = designs
    return out


def designs_for(kind: str) -> int:
    """200 per corrupted panel; the single clean or rekey panel gets the cell's 2,000."""
    single = kind in ("clean", "rekey")
    return DESIGNS_PER_PANEL * (len(CORRUPTION_SEEDS) if single else 1)


def run_stage2_unit(ctx: Context, cell_name: str, seed: int) -> dict:
    """One corrupted panel: its lookups, suspicion, and every arm x budget x path."""
    name, kind, level = next(c for c in CELLS if c[0] == cell_name)
    s = ctx.spec
    df = corrupt(ctx, kind, level, seed)
    df[s.key] = df[s.key].astype(object)
    ans_full = ctx.oracle(df)
    truth = rsa.damaged_ids(df, s.key, ctx.sizes)
    ids = list(ans_full)
    answers = {i: ans_full[i].not_one_entity for i in ids}
    paneldx = rsa.suspicion(df.drop(columns=[rsa.ORIGIN]), ctx.panel)
    dmg = np.array([truth[i] for i in ids])
    diag: dict = {"truth": [], "oracle_no": [], "sens": [], "spec_err": [], "clauses": {}}
    rsa._record_lookup(diag, ans_full, ids, dmg)
    frame = df[[s.key, s.time_column]]
    results = {}
    designs = designs_for(kind)
    for arm_index, (arm, scores) in enumerate(arm_scores(ids, paneldx, ctx.disputed).items()):
        for budget in BUDGETS:
            seed_base = 1_000_000 * (seed + 1) + 1000 * budget + arm_index
            args = (budget, designs, seed_base, s.stated_source_error)
            results[f"{arm}|{budget}|direct"] = run_direct(ids, answers, scores, *args)
            results[f"{arm}|{budget}|shipped"] = run_shipped(
                frame, s.key, s.time_column, answers, scores, *args
            )
    return {
        "ids": len(ids),
        "diag": diag,
        "auc": rsa._auc(dmg, np.array([paneldx[i] for i in ids])),
        "results": results,
    }


def clean_record(ctx: Context) -> dict:
    """G1's input: the lookup's false alarms on the documented key."""
    no = sorted(ctx.disputed)
    clauses = pd.Series([a.clause for a in ctx.clean.values() if a.not_one_entity])
    return {
        "ids": len(ctx.clean),
        "periods": int(ctx.base[ctx.spec.time_column].nunique()),
        "no": len(no),
        "empirical_error": len(no) / len(ctx.clean),
        "stated_source_error": ctx.spec.stated_source_error,
        "no_ids": no,
        "clauses": {str(k): int(v) for k, v in clauses.value_counts().items()},
        "compared_periods_median": float(
            np.median([a.compared_periods for a in ctx.clean.values()])
        ),
        "value_periods": {str(i): _value_periods(ctx, i) for i in ctx.clean if str(i) in no},
        "shared_period_disputes": _shared_periods(ctx),
    }


def _value_periods(ctx: Context, ident) -> list[int]:
    """Periods in which a disputed ID's value is beyond tolerance ([] for other clauses)."""
    s = ctx.spec
    entity = ctx.crosswalk.get(ident)
    if ctx.clean[ident].clause != "value" or entity is None:
        return []
    rows = ctx.base[ctx.base[s.key] == ident].set_index(s.time_column)
    record = ctx.official.loc[entity].reindex(rows.index)
    bad = np.zeros(len(rows), dtype=bool)
    for check in s.checks:
        x = pd.to_numeric(rows[check.panel], errors="coerce").to_numpy(dtype=float)
        o = pd.to_numeric(record[check.official], errors="coerce").to_numpy(dtype=float)
        bad |= check.disagrees(x, o)
    return [int(p) for p in rows.index[bad]]


def _shared_periods(ctx: Context) -> dict:
    """Correlated-error diagnostic: periods in which two or more disputed IDs disagree.

    The fail test assumes IDs err independently of one another. A source that
    disagrees with many IDs in the same few periods (a vintage or definition
    change) is one common cause, not independent errors; this is where it shows.
    """
    counts: dict[int, int] = {}
    for ident in ctx.clean:
        for period in set(_value_periods(ctx, ident)):
            counts[period] = counts.get(period, 0) + 1
    return {str(p): n for p, n in sorted(counts.items()) if n >= 2}


# --------------------------------------------------------------------------
# Running a shard
# --------------------------------------------------------------------------

_STATE: dict = {}


def _init(data_dir: Path) -> None:
    benchmark._init_worker(STAGE1_PROFILE, KeyValidationPolicy(), data_dir)
    _STATE.clear()
    _STATE["data_dir"] = data_dir


def _context(panel: str) -> Context:
    if panel not in _STATE:
        _STATE[panel] = load_context(SPECS[panel], _STATE["data_dir"])
    ctx: Context = _STATE[panel]
    return ctx


def run_unit(task: tuple) -> dict:
    index, unit, item = task
    started = time.perf_counter()
    if unit[0] == "stage1":
        _, case, note = benchmark.run_one(item)
        out: dict = {"case": None if case is None else asdict(case), "note": note}
    else:
        _, panel, cell, seed = unit
        ctx = _context(panel)
        out = run_stage2_unit(ctx, cell, seed)
        if cell == "clean":
            out["clean_record"] = clean_record(ctx)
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
    manifest = load_manifest()
    protocol = json.loads(benchmark.PROTOCOL.read_text())
    bundle = verify_bundle(args.data_dir, held_out_2_datasets(manifest))
    units, items = plan_units(manifest, protocol)
    k, n = args.shard
    chosen = shard_indices(len(units), k, n)
    opened = datetime.now(UTC).isoformat(timespec="seconds")
    print(f"shard {k}/{n}: {len(chosen)} of {len(units)} units, workers {args.workers}")
    started = time.time()
    tasks = [(i, units[i], items[i]) for i in chosen]
    results = run_tasks(tasks, args.data_dir, args.workers)
    record = {
        "format": "paneldx-locked-final-shard",
        "amendment": AMENDMENT,
        "shard": [k, n],
        "plan_sha256": plan_sha(units),
        "units_in_plan": len(units),
        "code_sha256": code_sha256(),
        "bundle_files": bundle["files"],
        "held_out_2_opened_at": opened,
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


def _wilson_lower(rate: float, n: int) -> float:
    return rsa.wilson(round(rate * n), n)[0]


def merge_stage2(results: list[dict]) -> dict:
    """Stage 2 units, in plan order, to one row per (panel, cell, arm, budget, path)."""
    groups: dict = {}
    for r in results:
        if r["unit"][0] == "stage2":
            groups.setdefault((r["unit"][1], r["unit"][2]), []).append(r)
    panels: dict = {}
    for (panel, cell), units in groups.items():
        entry = panels.setdefault(panel, {"panel": panel, "rows": []})
        if cell == "clean":
            entry["source_error"] = units[0]["clean_record"]
        entry["rows"] += _cell_rows(panel, cell, units)
    return {"panels": list(panels.values())}


def _accumulate(units: list[dict]) -> tuple[dict, dict, list]:
    acc: dict = {}
    diag: dict = {"truth": [], "oracle_no": [], "sens": [], "spec_err": [], "clauses": {}}
    aucs = []
    for u in units:
        for k in ("truth", "oracle_no", "sens", "spec_err"):
            diag[k] += u["diag"][k]
        for c, v in u["diag"]["clauses"].items():
            diag["clauses"][c] = diag["clauses"].get(c, 0) + v
        aucs.append(u["auc"])
        for key, r in u["results"].items():
            _add(acc.setdefault(key, {}), r)
    return acc, diag, aucs


def _add(target: dict, r: dict) -> None:
    for k, v in r.items():
        if isinstance(v, dict):
            inner = target.setdefault(k, {})
            for rule, n in v.items():
                inner[rule] = inner.get(rule, 0) + n
        elif k in ("asked_mean", "budget_used"):
            target.setdefault(k, []).append(v)
        else:
            target[k] = target.get(k, 0) + v


def _cell_rows(panel: str, cell: str, units: list[dict]) -> list[dict]:
    acc, diag, aucs = _accumulate(units)
    rows = []
    for key, a in acc.items():
        arm, budget, path = key.split("|")
        n = a["designs"]
        row = {
            "panel": panel,
            "cell": cell,
            "arm": arm,
            "budget": int(budget),
            "path": path,
            "corruption_seeds": len(units),
            "designs": n,
            "fail_rate": {rule: a["fail"][rule] / n for rule in RULES},
            "verified_rate": {rule: a["verified"][rule] / n for rule in RULES},
            "theta_true_mean": float(np.mean(diag["truth"])),
            "oracle_miss_rate": 1.0 - float(np.mean(diag["sens"])) if diag["sens"] else None,
            "oracle_false_alarm_on_undamaged": float(np.mean(diag["spec_err"]))
            if diag["spec_err"]
            else None,
            "score_auc_mean": rsa._nanmean(aucs),
            "estimate_checks": a["checks"],
        }
        if path == "direct":
            mean = a["theta_hat_sum"] / n
            row["theta_hat_mean"] = mean
            row["theta_hat_sd"] = math.sqrt(max(0.0, a["theta_hat_sq_sum"] / n - mean**2))
            row["asked_mean"] = float(np.mean(a["asked_mean"]))
        else:
            row["all_uniform_share"] = {rule: a["all_uniform"][rule] / n for rule in RULES}
            row["asked_mean"] = {rule: a["asked"][rule] / n for rule in RULES}
        rows.append(row)
    return rows


# --------------------------------------------------------------------------
# The preregistered gates, evaluated mechanically
# --------------------------------------------------------------------------


def _rows(panel: dict, **match) -> list[dict]:
    return [r for r in panel["rows"] if all(r[k] == v for k, v in match.items())]


def gate_g1(panel: dict) -> dict:
    e = panel["source_error"]
    return {
        "measured": e["empirical_error"],
        "stated": e["stated_source_error"],
        "disputed": e["no"],
        "ids": e["ids"],
        "pass": e["empirical_error"] <= e["stated_source_error"],
    }


def gate_g2(panel: dict, rule: str = "robust") -> dict:
    """Clean false fail per arm, budget and path; a violation needs Wilson lower bound > 0.05."""
    cells = []
    for r in _rows(panel, cell="clean"):
        rate = r["fail_rate"][rule]
        lower = _wilson_lower(rate, r["designs"])
        cells.append(
            {
                "arm": r["arm"],
                "budget": r["budget"],
                "path": r["path"],
                "false_fail": rate,
                "wilson_lower": lower,
                "violation": lower > ALPHA,
            }
        )
    return {"rule": rule, "cells": cells, "pass": not any(c["violation"] for c in cells)}


def _rate(panel: dict, cell: str, arm: str, budget: int, path: str, rule: str = "robust"):
    rows = _rows(panel, cell=cell, arm=arm, budget=budget, path=path)
    return rows[0]["fail_rate"][rule] if rows else None


def _at_least(values: dict, bound: float) -> dict:
    return {"values": values, "bound": bound,
            "pass": all(v is not None and v >= bound for v in values.values())}  # fmt: skip


def _fallback_gaps(panel: dict) -> dict:
    """Shipped minus direct (paneldx arm, robust) where draw_anchor drew every lookup uniformly."""
    gaps = {}
    for cell, _, _ in CELLS[1:]:
        for budget in BUDGETS:
            rows = _rows(panel, cell=cell, arm="paneldx", budget=budget, path="shipped")
            if not rows or rows[0]["all_uniform_share"]["robust"] < 1.0:
                continue
            direct = _rate(panel, cell, "paneldx", budget, "direct")
            gaps[f"{cell}|{budget}"] = rows[0]["fail_rate"]["robust"] - direct
    return gaps


def gate_g3(panel: dict) -> dict:
    """Detection expectations: they decide which power claims may be made, not validity."""
    gross = {
        f"{c}|{p}": _rate(panel, c, "none", 10, p) for c in ("shuffle", "rekey") for p in PATHS
    }
    heavy = {
        f"{c}|{arm}": _rate(panel, c, arm, 30, "shipped")
        for c in ("partial_first_20", "late_window_20")
        for arm in ("none", "paneldx")
    }
    return {
        "G3a_gross_damage_budget10_none": _at_least(gross, 0.95),
        "G3b_20pct_partial_late_budget30_shipped": _at_least(heavy, 0.5),
        "G3c_fallback_shipped_minus_direct_paneldx": _at_least(_fallback_gaps(panel), -0.05),
    }


def correlated_errors(panel: dict) -> dict:
    """Reported, not gated: do the source's clean-key disputes share a common cause?

    Flagged when some period holds value disputes from at least three IDs and at
    least half of all disputed IDs: then the disputes are one event (a vintage or
    definition change), the independence across IDs the fail test assumes is in
    doubt for this source, and G2 is read with that caveat.
    """
    e = panel["source_error"]
    shared = e.get("shared_period_disputes", {})
    worst = max(shared.values(), default=0)
    flagged = worst >= 3 and worst >= 0.5 * e["no"]
    return {"clauses": e["clauses"], "shared_period_disputes": shared, "flagged": flagged}


def evaluate_gates(stage2: dict, gate_a_green: bool | None) -> dict:
    out: dict = {"amendment": AMENDMENT, "panels": {}}
    for panel in stage2["panels"]:
        g1 = gate_g1(panel)
        out["panels"][panel["panel"]] = {
            "G1_source_error": g1,
            "G2_robust_clean_false_fail": {**gate_g2(panel), "binding": g1["pass"]},
            "G2_independent_reported": gate_g2(panel, "independent"),
            "C1_correlated_errors": correlated_errors(panel),
            "G3": gate_g3(panel),
        }
    out["G4_stage1_gate_a_green"] = gate_a_green
    return out


# --------------------------------------------------------------------------
# Stage 1 records and the merge entry point
# --------------------------------------------------------------------------


def stage1_record(protocol, manifest, cases, shards, units) -> dict:
    datasets = held_out_2_datasets(manifest)
    policy = KeyValidationPolicy()
    return {
        "profile": "development settings (locked_final.STAGE1_PROFILE), role held_out_2",
        "protocol_version": protocol["protocol_version"],
        "manifest_version": manifest["manifest_version"],
        "paneldx_version": paneldx_version,
        "policy": {f: getattr(policy, f) for f in policy.__dataclass_fields__},
        "held_out_excluded": sorted(
            d["id"] for d in manifest["datasets"] if d["role"] == "held_out"
        ),
        "held_out_2_opened_at": min(s["held_out_2_opened_at"] for s in shards),
        "held_out_2_opened_under": f"protocol {AMENDMENT}",
        "held_out_2_panels": [d["id"] for d in datasets],
        "datasets": [d["id"] for d in datasets],
        "cases": len(cases),
        "cases_excluded_no_effect": sum(1 for c in cases if c.expectation == benchmark.NO_EFFECT),
        "corruptions_declared_not_run": benchmark.declared_not_run(protocol),
        "plan_sha256": plan_sha(units),
        "shards": len(shards),
        "workers": "per shard; see shard records",
        "elapsed_seconds": round(
            sum(r["seconds"] for s in shards for r in s["results"] if r["unit"][0] == "stage1"), 1
        ),
    }


def write_stage1(out: Path, results, protocol, manifest, shards, units) -> bool | None:
    for r in results:
        if r["unit"][0] == "stage1" and r["note"]:
            print(r["note"])
    cases = [benchmark.Case(**r["case"]) for r in results if r["unit"][0] == "stage1" and r["case"]]
    summaries = benchmark.dataset_summaries(cases)
    summary = benchmark.overall(summaries, cases)
    env = {**benchmark.environment("development", STAGE1_PROFILE), "roles": [ROLE]}
    failures = benchmark.collect_failures(cases, summaries)
    run = stage1_record(protocol, manifest, cases, shards, units)
    target = out / "stage1"
    benchmark.write_results(target, run, cases, summaries, summary, env, failures)
    green, text = gate_a.evaluate(target)
    (target / "gate_a.md").write_text(text)
    return green


def merge(args: argparse.Namespace) -> dict:
    manifest = load_manifest()
    protocol = json.loads(benchmark.PROTOCOL.read_text())
    units, _ = plan_units(manifest, protocol)
    shards = read_shards(args.shards_dir or args.out / "shards")
    results = check_shards(shards, units)
    green = write_stage1(args.out, results, protocol, manifest, shards, units)
    stage2 = merge_stage2(results)
    stage2["meta"] = {
        "amendment": AMENDMENT,
        "alpha": ALPHA,
        "verify_share": VERIFY_SHARE,
        "budgets": BUDGETS,
        "arms": ARMS,
        "paths": PATHS,
        "cells": [c[0] for c in CELLS],
        "rules": {"robust": "independent_errors=False", "independent": "independent_errors=True"},
        "corruption_seeds": len(CORRUPTION_SEEDS),
        "designs_per_corrupted_panel": DESIGNS_PER_PANEL,
        "stated_source_error": {p: s.stated_source_error for p, s in SPECS.items()},
        "shards": [s["shard"] for s in shards],
        "environments": [s["environment"] for s in shards],
        "code_sha256": shards[0]["code_sha256"],
        "plan_sha256": plan_sha(units),
    }
    (args.out / "stage2").mkdir(parents=True, exist_ok=True)
    (args.out / "stage2" / "results.json").write_text(json.dumps(stage2, indent=1) + "\n")
    gates = evaluate_gates(stage2, green)
    (args.out / "gates.json").write_text(json.dumps(gates, indent=1) + "\n")
    print(json.dumps({"gate_a_green": green, "panels": list(gates["panels"])}))
    return gates


# --------------------------------------------------------------------------
# Command line
# --------------------------------------------------------------------------


def plan_only(args: argparse.Namespace) -> None:
    manifest = load_manifest()
    protocol = json.loads(benchmark.PROTOCOL.read_text())
    units, _ = plan_units(manifest, protocol)
    stage1 = sum(1 for u in units if u[0] == "stage1")
    print(
        json.dumps(
            {
                "units": len(units),
                "stage1_units": stage1,
                "stage2_units": len(units) - stage1,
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
        "--open-held-out-2",
        action="store_true",
        help=f"permit the held_out_2 split, once, under protocol {AMENDMENT} and its plan",
    )
    p.add_argument(
        "--data-dir", type=Path, help="the bundle built by scripts.build_heldout2_bundle"
    )
    p.add_argument("--out", type=Path, default=ROOT / "validation/results/held_out_2/v0.6.0")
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
    if not args.open_held_out_2:
        raise SystemExit(
            f"refusing to touch the held_out_2 split without --open-held-out-2. "
            f"It is opened once, under the plan protocol {AMENDMENT} commits beforehand."
        )
    if args.merge:
        merge(args)
        return 0
    if args.data_dir is None:
        raise SystemExit("--data-dir (the verified bundle) is required to run a shard")
    sharded = args.shard is not None
    args.shard = args.shard or (1, 1)
    run_shard(args)
    if not sharded:
        merge(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
