"""Evaluation of cumulative-counter detection (`detect_counters`).

    python -m validation.harness.counters_eval --data-dir tests/validation/data

Runs exactly what validation/results/experiments/counters/plan.json fixes:
`detect_counters` under the documented key of every development and
calibration panel (harness frame, plus the raw file's `rownames`), on 40
synthetic panels with planted counters and upward-trending non-counters, a
plain `paneldx audit FILE --key --time` of every raw file, and a sweep of the
decrease allowance, the movement share and the step minimum on the development
panels and the synthetic panels.

Development and calibration roles only. The manifest role is checked before a
file is opened, and held_out_3 bytes are refused as everywhere else.
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import io
import json
import platform
import subprocess
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import numpy as np
import pandas as pd

from paneldx import __version__, audit, cli, detect_counters
from paneldx.status import PASS, WARN, worst
from paneldx.traps import _drop_unattributable, _entity_series
from validation.harness.cases import load_panel
from validation.manifest import MANIFEST, sha256_file

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "validation" / "results" / "experiments" / "counters"
PLAN = OUT / "plan.json"
ROLES = ("development", "calibration")
SWEEP_RATES = (0.0, 0.01, 0.02, 0.05, 0.10, 0.20)
SWEEP_MOVES = (0.3, 0.5, 0.7, 0.9)
SWEEP_STEPS = (10, 20, 40)
CONFIGS = {"long": (50, 20), "short": (200, 6)}
SEEDS = tuple(range(20))
FIELDS = (
    "section",
    "panel",
    "role",
    "frame",
    "seed",
    "column",
    "cumulative",
    "kind",
    "group",
    "in_scope",
    "tested",
    "n_steps",
    "move_share",
    "decrease_share",
    "flagged",
)
STOCKISH = {"stock", "time_trend"}


@dataclass(frozen=True)
class Rule:
    """The three settings of the counter rule."""

    decrease_rate: float = 0.05
    move_share: float = 0.5
    minimum_steps: int = 20


SHIPPED = Rule()


@dataclass(frozen=True)
class ColumnStats:
    """What `_score_counter` reads from one column."""

    nonnegative: bool
    n_steps: int
    move_share: float
    decrease_share: float

    def tested(self, rule: Rule) -> bool:
        return self.nonnegative and self.n_steps >= rule.minimum_steps

    def flagged(self, rule: Rule) -> bool:
        return (
            self.tested(rule)
            and self.move_share >= rule.move_share
            and self.decrease_share <= rule.decrease_rate
        )


# --- the rule, re-implemented so the literal movement share can be swept --------------


def column_stats(df: pd.DataFrame, key: list[str], time_col: str) -> dict[str, ColumnStats]:
    """Per numeric feature column, the quantities detect_counters tests."""
    df = _drop_unattributable(df, key, time_col)
    entity = _entity_series(df, key).to_numpy()
    time = df[time_col].to_numpy()
    order = np.lexsort((time, entity))
    ent, tim = entity[order], time[order]
    same_entity = (ent[1:] == ent[:-1]) & (tim[1:] != tim[:-1])
    out = {}
    for col in df.columns:
        if col in key or col == time_col or not pd.api.types.is_numeric_dtype(df[col]):
            continue
        values = df[col].to_numpy(dtype="float64", na_value=np.nan)[order]
        out[col] = _stats(values, same_entity)
    return out


def _stats(values: np.ndarray, same_entity: np.ndarray) -> ColumnStats:
    if not np.isfinite(values).any() or np.nanmin(values) < 0:
        return ColumnStats(False, 0, float("nan"), float("nan"))
    step = np.diff(values)
    valid = same_entity & np.isfinite(step)
    n = int(valid.sum())
    if n == 0:
        return ColumnStats(True, 0, float("nan"), float("nan"))
    return ColumnStats(True, n, float((step[valid] != 0).mean()), float((step[valid] < 0).mean()))


def check_against_shipped(df: pd.DataFrame, key: list[str], time_col: str, name: str) -> dict:
    """Stats for one frame, after confirming they reproduce detect_counters."""
    stats = column_stats(df, key, time_col)
    shipped = detect_counters(df, key, time_col)
    mine = [c for c, s in stats.items() if s.flagged(SHIPPED)]
    tested = sum(s.tested(SHIPPED) for s in stats.values())
    if mine != shipped.counters or tested != shipped.n_columns_tested:
        raise SystemExit(
            f"{name}: re-implementation disagrees with detect_counters "
            f"({mine} vs {shipped.counters}; {tested} vs {shipped.n_columns_tested} tested)"
        )
    return stats


# --- real panels --------------------------------------------------------------------


def panels() -> list[dict]:
    """Development and calibration entries; no other role is ever opened."""
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    return [d for d in manifest["datasets"] if d["role"] in ROLES]


def real_rows(dataset: dict, data_dir: Path, labels: dict) -> tuple[list[dict], dict]:
    """Rows for the harness frame's labelled columns and the raw file's raw-only ones."""
    key, time_col = list(dataset["entity_key"]), dataset["time_column"]
    harness, digest = load_panel(dataset, data_dir)
    raw = pd.read_csv(data_dir / dataset["file"], low_memory=False)
    h_stats = check_against_shipped(harness, key, time_col, f"{dataset['id']}/harness")
    r_stats = check_against_shipped(raw, key, time_col, f"{dataset['id']}/raw")
    cols = labels["columns"][dataset["id"]]
    if set(cols) != set(h_stats):
        raise SystemExit(f"{dataset['id']}: labelled {sorted(cols)} but found {sorted(h_stats)}")
    rows = [
        _row("real", dataset["id"], dataset["role"], "harness", c, cols[c], h_stats[c])
        for c in cols
    ]
    for col, label in labels["raw_only"].items():
        if dataset["id"] in label["panels"]:
            rows.append(
                _row("real", dataset["id"], dataset["role"], "raw", col, label, r_stats[col])
            )
    extra = set(r_stats) - set(h_stats) - set(labels["raw_only"])
    if extra:
        raise SystemExit(f"{dataset['id']}: raw-only columns with no label: {sorted(extra)}")
    frames = {"harness": (harness, h_stats), "raw": (raw, r_stats), "digest": digest}
    return rows, frames


def _row(section, panel, role, frame, column, label, stats, seed="", group="", in_scope=""):
    return {
        "section": section,
        "panel": panel,
        "role": role,
        "frame": frame,
        "seed": seed,
        "column": column,
        "cumulative": bool(label["cumulative"]),
        "kind": label["kind"],
        "group": group,
        "in_scope": in_scope,
        "tested": stats.tested(SHIPPED),
        "n_steps": stats.n_steps,
        "move_share": _r(stats.move_share),
        "decrease_share": _r(stats.decrease_share),
        "flagged": stats.flagged(SHIPPED),
    }


def _r(x: float) -> float | str:
    return "" if x != x else round(float(x), 6)


# --- synthetic panels ---------------------------------------------------------------


def _cumulative(rng: np.random.Generator, flows: np.ndarray, mean_flow: np.ndarray) -> np.ndarray:
    start = mean_flow * rng.uniform(0, 50, size=len(mean_flow))
    return np.asarray(start[:, None] + np.cumsum(flows, axis=1))


def _corrected(
    rng: np.random.Generator, scale: np.ndarray, periods: int, share: float
) -> np.ndarray:
    n = len(scale)
    flows = scale[:, None] * rng.lognormal(0, 1, size=(n, periods))
    level = scale * np.exp(0.5) * rng.uniform(0, 50, size=n)
    out = np.empty((n, periods))
    for t in range(periods):
        correct = rng.random(n) < share
        level = np.where(correct, level * 0.9, level + flows[:, t])
        out[:, t] = level
    return out


def _zero_inflated(rng: np.random.Generator, scale, shape, p_zero):
    amounts = scale[:, None] * rng.lognormal(0, 1, size=shape)
    return np.where(rng.random(shape) < p_zero, 0.0, amounts)


def planted(rng: np.random.Generator, scale: np.ndarray, periods: int) -> dict[str, np.ndarray]:
    n = len(scale)
    shape = (n, periods)
    ones = np.ones(n)
    return {
        "cum_poisson_10": _cumulative(rng, rng.poisson(10, shape), 10 * ones),
        "cum_poisson_1": _cumulative(rng, rng.poisson(1, shape), ones),
        "cum_poisson_0.3": _cumulative(rng, rng.poisson(0.3, shape), 0.3 * ones),
        "cum_lognormal_low": _cumulative(
            rng, scale[:, None] * rng.lognormal(0, 0.25, shape), scale * np.exp(0.03125)
        ),
        "cum_lognormal_high": _cumulative(
            rng, scale[:, None] * rng.lognormal(0, 1.5, shape), scale * np.exp(1.125)
        ),
        "cum_zero_inflated_40": _cumulative(
            rng, _zero_inflated(rng, scale, shape, 0.4), 0.6 * scale * np.exp(0.5)
        ),
        "cum_zero_inflated_70": _cumulative(
            rng, _zero_inflated(rng, scale, shape, 0.7), 0.3 * scale * np.exp(0.5)
        ),
        "cum_corrected_2": _corrected(rng, scale, periods, 0.02),
        "cum_corrected_10": _corrected(rng, scale, periods, 0.10),
    }


def _capital(rng: np.random.Generator, scale: np.ndarray, periods: int) -> np.ndarray:
    k = 5 * scale
    out = np.empty((len(scale), periods))
    for t in range(periods):
        k = 0.92 * k + scale * rng.lognormal(0, 0.5, size=len(scale))
        out[:, t] = k
    return out


def _ar1(rng: np.random.Generator, scale: np.ndarray, periods: int) -> np.ndarray:
    x = rng.normal(0, 5 / np.sqrt(1 - 0.64), size=len(scale)) * scale
    out = np.empty((len(scale), periods))
    for t in range(periods):
        x = 0.8 * x + rng.normal(0, 5, size=len(scale)) * scale
        out[:, t] = x
    return np.maximum(50 * scale[:, None] + out, 0.0)


def negatives(rng: np.random.Generator, scale: np.ndarray, periods: int) -> dict[str, np.ndarray]:
    n = len(scale)
    shape = (n, periods)
    growth = rng.normal(0.012, 0.006, size=n)[:, None] + rng.normal(0, 0.004, shape)
    inflation = rng.normal(0.035, 0.02, size=periods)[None, :] + rng.normal(0, 0.005, shape)
    drift = 100 * scale[:, None] + np.cumsum(rng.normal(1, 1, shape) * scale[:, None], axis=1)
    return {
        "population": 1000 * scale[:, None] * np.exp(np.cumsum(growth, axis=1)),
        "price_index": 100 * np.exp(np.cumsum(inflation, axis=1)),
        "nominal_gdp": 1000 * scale[:, None] * np.exp(np.cumsum(rng.normal(0.06, 0.03, shape), 1)),
        "real_gdp_pc": 10000 * np.exp(np.cumsum(rng.normal(0.02, 0.03, shape), axis=1)),
        "capital_stock": _capital(rng, scale, periods),
        "level_drift": np.maximum(drift, 0.0),
        "age": rng.integers(18, 61, size=n)[:, None] + np.arange(periods)[None, :],
        "stationary_level": _ar1(rng, scale, periods),
        "flow_poisson": rng.poisson(5, shape).astype(float),
    }


def synthetic_panel(config: str, seed: int) -> pd.DataFrame:
    n, periods = CONFIGS[config]
    rng = np.random.default_rng([list(CONFIGS).index(config), seed])
    scale = np.exp(rng.uniform(0, 4.6, size=n))
    columns = {**planted(rng, scale, periods), **negatives(rng, scale, periods)}
    frame = {
        "id": np.repeat(np.arange(n), periods),
        "t": np.tile(2000 + np.arange(periods), n),
    }
    frame.update({name: values.reshape(-1) for name, values in columns.items()})
    return pd.DataFrame(frame)


def synthetic_rows(plan: dict) -> tuple[list[dict], list[dict]]:
    spec = plan["synthetic"]
    labels = {}
    for name, info in spec["planted_counters"].items():
        labels[name] = ({"cumulative": True, "kind": "counter"}, "planted", info["in_scope"])
    for group in ("hard_negatives", "easy_negatives"):
        for name, info in spec[group].items():
            labels[name] = ({"cumulative": False, "kind": info["kind"]}, group, "")
    rows, frames = [], []
    for config in CONFIGS:
        for seed in SEEDS:
            df = synthetic_panel(config, seed)
            stats = check_against_shipped(df, ["id"], "t", f"synthetic/{config}/{seed}")
            if set(stats) != set(labels):
                raise SystemExit(f"synthetic columns {sorted(stats)} differ from the plan")
            frames.append({"config": config, "seed": seed, "stats": stats})
            for col, (label, group, scope) in labels.items():
                rows.append(
                    _row(
                        "synthetic",
                        config,
                        "",
                        "synthetic",
                        col,
                        label,
                        stats[col],
                        seed=seed,
                        group=group,
                        in_scope=scope,
                    )
                )
    return rows, frames


# --- metrics ------------------------------------------------------------------------


def _rate(num: int, den: int) -> float | None:
    return None if den == 0 else round(num / den, 4)


def synthetic_metrics(rows: list[dict]) -> dict:
    syn = pd.DataFrame([r for r in rows if r["section"] == "synthetic"])
    inscope = syn[(syn.group == "planted") & (syn.in_scope == True)]  # noqa: E712
    planted_all = syn[syn.group == "planted"]
    hard = syn[syn.group == "hard_negatives"]
    easy = syn[syn.group == "easy_negatives"]
    tp = int(planted_all.flagged.sum())
    fp = int(syn[~syn.cumulative].flagged.sum())
    by_family = syn.groupby(["group", "column", "panel"]).flagged.mean().round(4).unstack("panel")
    return {
        "M1_recall_in_scope": _rate(int(inscope.flagged.sum()), len(inscope)),
        "recall_all_planted": _rate(tp, len(planted_all)),
        "M2_hard_negative_false_warn_rate": _rate(int(hard.flagged.sum()), len(hard)),
        "M2b_easy_negative_false_warn_rate": _rate(int(easy.flagged.sum()), len(easy)),
        "precision_synthetic": _rate(tp, tp + fp),
        "flag_rate_by_family": {
            "/".join(map(str, cast(tuple, idx))): {str(k): float(v) for k, v in vals.items()}
            for idx, vals in by_family.iterrows()
        },
    }


def real_metrics(rows: list[dict], roles=ROLES, drop_kinds: frozenset = frozenset()) -> dict:
    real = [
        r
        for r in rows
        if r["section"] == "real" and r["role"] in roles and r["kind"] not in drop_kinds
    ]
    negatives = [r for r in real if not r["cumulative"]]
    tested = [r for r in negatives if r["tested"]]
    flagged = [r for r in negatives if r["flagged"]]
    true_flags = sum(r["flagged"] for r in real if r["cumulative"])
    n_flags = true_flags + len(flagged)
    return {
        "labelled_columns": len(real),
        "documented_counters": sum(r["cumulative"] for r in real),
        "non_counters_tested": len(tested),
        "M3_false_warns": len(flagged),
        "M3_rate": _rate(len(flagged), len(tested)),
        "real_precision": _rate(true_flags, n_flags),
        "false_warn_columns": [f"{r['panel']}/{r['column']} ({r['kind']})" for r in flagged],
    }


def decide(syn: dict, real: dict) -> str:
    m1, m2 = syn["M1_recall_in_scope"], syn["M2_hard_negative_false_warn_rate"]
    if real["M3_false_warns"] == 0 and m2 is not None and m2 <= 0.05 and m1 >= 0.90:
        return "keep_on_and_warn"
    if m1 >= 0.90 and real["M3_rate"] is not None and real["M3_rate"] <= 0.10:
        return "informational_note"
    return "opt_in"


# --- the sweep ----------------------------------------------------------------------


def _grid() -> list[Rule]:
    grid = [Rule(r, m, SHIPPED.minimum_steps) for r in SWEEP_RATES for m in SWEEP_MOVES]
    grid += [Rule(SHIPPED.decrease_rate, SHIPPED.move_share, s) for s in SWEEP_STEPS if s != 20]
    return grid


def sweep(
    real_items: list[tuple[dict, ColumnStats]], syn_items: list[tuple[dict, ColumnStats]]
) -> list[dict]:
    """M1, M2 and development M3 at every grid point."""
    out = []
    for rule in _grid():
        inscope = [s.flagged(rule) for lab, s in syn_items if lab["in_scope"] is True]
        hard = [s.flagged(rule) for lab, s in syn_items if lab["group"] == "hard_negatives"]
        tested = [s.tested(rule) for lab, s in real_items if not lab["cumulative"]]
        flagged = [
            f"{lab['panel']}/{lab['column']}"
            for lab, s in real_items
            if not lab["cumulative"] and s.flagged(rule)
        ]
        out.append(
            {
                "decrease_rate": rule.decrease_rate,
                "move_share": rule.move_share,
                "minimum_steps": rule.minimum_steps,
                "M1_recall_in_scope": _rate(sum(inscope), len(inscope)),
                "M2_hard_negative_false_warn_rate": _rate(sum(hard), len(hard)),
                "M3_dev_false_warns": len(flagged),
                "M3_dev_rate": _rate(len(flagged), sum(tested)),
                "M3_dev_columns": flagged,
            }
        )
    return out


def sweep_items(rows, real_frames, syn_frames, plan):
    """(label, stats) pairs: development real columns and every synthetic column."""
    real_items = []
    for row in rows:
        if row["section"] == "real" and row["role"] == "development":
            stats = real_frames[row["panel"]][row["frame"]][1][row["column"]]
            real_items.append((row, stats))
    groups = {n: "planted" for n in plan["synthetic"]["planted_counters"]}
    groups |= {n: "hard_negatives" for n in plan["synthetic"]["hard_negatives"]}
    groups |= {n: "easy_negatives" for n in plan["synthetic"]["easy_negatives"]}
    scope = {n: i["in_scope"] for n, i in plan["synthetic"]["planted_counters"].items()}
    syn_items = [
        ({"group": groups[c], "in_scope": scope.get(c, "")}, s)
        for frame in syn_frames
        for c, s in frame["stats"].items()
    ]
    return real_items, syn_items


# --- plain audits -------------------------------------------------------------------


def _alone(findings: list[dict]) -> dict:
    statuses = [f["status"] for f in findings]
    without = [f["status"] for f in findings if f["code"] != "counters"]
    has = any(f["code"] == "counters" for f in findings)
    worst_with, worst_without = worst(statuses), worst(without)
    return {
        "counters_finding": has,
        "worst": worst_with,
        "worst_without_counters": worst_without,
        "warn_because_of_counters_alone": bool(
            has and worst_with == WARN and worst_without == PASS
        ),
    }


def plain_audits(dataset: dict, data_dir: Path, harness: pd.DataFrame) -> dict:
    """`paneldx audit FILE --key K --time T` on the raw file, and audit() on the harness frame."""
    key, time_col = list(dataset["entity_key"]), dataset["time_column"]
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "audit.json"
        argv = ["audit", str(data_dir / dataset["file"]), "--time", time_col, "--key", *key]
        with contextlib.redirect_stdout(io.StringIO()):
            code = cli.main([*argv, "--quiet", "--json", str(out)])
        report = json.loads(out.read_text(encoding="utf-8"))
    findings = report["findings"]
    raw_key = report["keys"][0]["status"] if report["keys"] else None
    result = audit(harness, key=key, time_col=time_col)
    h_findings = [{"code": f.code, "status": f.status} for f in result.findings]
    return {
        "panel": dataset["id"],
        "role": dataset["role"],
        "command": "paneldx audit " + " ".join(argv[1:]),
        "raw": {"exit_code": code, "key_status": raw_key, **_alone(findings)},
        "harness": {"key_status": result.chosen.status if result.chosen else None}
        | _alone(h_findings),
        "counters_flagged_harness": result.counters.counters if result.counters else None,
    }


# --- output -------------------------------------------------------------------------


def _git_commit() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True, cwd=ROOT
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def write_csv(rows: list[dict]) -> None:
    with (OUT / "results.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def run_record(started, digests, metrics, audits, grid) -> dict:
    code = ["paneldx/traps.py", "paneldx/policy.py", "validation/harness/counters_eval.py"]
    return {
        "experiment": "counters",
        "plan": "validation/results/experiments/counters/plan.json",
        "started": started,
        "git_commit": _git_commit(),
        "paneldx": __version__,
        "python": platform.python_version(),
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "code_sha256": {p: sha256_file(ROOT / p) for p in code},
        "data_sha256": digests,
        "shipped_rule": vars(SHIPPED),
        "metrics": metrics,
        "plain_audits": audits,
        "sweep": grid,
    }


def _fmt(x: Any) -> str:
    return "n/a" if x is None else f"{x:.3f}" if isinstance(x, float) else str(x)


def _audit_lines(audits: list[dict]) -> list[str]:
    lines = [
        "| panel | role | key (raw / harness) | exit (raw) | worst (raw / harness) |"
        " counters finding (raw / harness) | warn by counters alone (raw / harness) |",
        "|---|---|---|---|---|---|---|",
    ]
    for a in audits:
        raw, har = a["raw"], a["harness"]
        lines.append(
            f"| {a['panel']} | {a['role']} | {raw['key_status']} / {har['key_status']} | "
            f"{raw['exit_code']} | {raw['worst']} / {har['worst']} | "
            f"{raw['counters_finding']} / {har['counters_finding']} | "
            f"{raw['warn_because_of_counters_alone']} / {har['warn_because_of_counters_alone']} |"
        )
    return lines


def _sweep_lines(grid: list[dict]) -> list[str]:
    lines = [
        "| decrease rate | move share | min steps | M1 | M2 | M3 dev (count / rate) |",
        "|---|---|---|---|---|---|",
    ]
    for g in grid:
        lines.append(
            f"| {g['decrease_rate']} | {g['move_share']} | {g['minimum_steps']} | "
            f"{_fmt(g['M1_recall_in_scope'])} | {_fmt(g['M2_hard_negative_false_warn_rate'])} | "
            f"{g['M3_dev_false_warns']} / {_fmt(g['M3_dev_rate'])} |"
        )
    return lines


def _family_lines(syn: dict) -> list[str]:
    lines = ["| group / column | long (50 x 20) | short (200 x 6) |", "|---|---|---|"]
    for name, vals in syn["flag_rate_by_family"].items():
        lines.append(f"| {name} | {_fmt(vals.get('long'))} | {_fmt(vals.get('short'))} |")
    return lines


def _criteria_lines(metrics: dict) -> list[str]:
    syn, real = metrics["synthetic"], metrics["real"]
    m1, m2, m3, rate = (
        syn["M1_recall_in_scope"],
        syn["M2_hard_negative_false_warn_rate"],
        real["M3_false_warns"],
        real["M3_rate"],
    )
    checks = [
        ("keep on at warn", "M3 == 0", m3 == 0, m3),
        ("keep on at warn", "M2 <= 0.05", m2 is not None and m2 <= 0.05, m2),
        ("keep on at warn / note", "M1 >= 0.90", m1 is not None and m1 >= 0.90, m1),
        ("note", "M3_rate <= 0.10", rate is not None and rate <= 0.10, rate),
    ]
    lines = ["| rule | criterion | value | met |", "|---|---|---|---|"]
    lines += [f"| {r} | {c} | {_fmt(v)} | {'yes' if ok else 'no'} |" for r, c, ok, v in checks]
    return lines


def _headline_lines(metrics: dict, audits: list[dict]) -> list[str]:
    syn, real = metrics["synthetic"], metrics["real"]
    n_alone = sum(a["raw"]["warn_because_of_counters_alone"] for a in audits)
    n_alone_h = sum(a["harness"]["warn_because_of_counters_alone"] for a in audits)
    n_exit = sorted({a["raw"]["exit_code"] for a in audits})
    return [
        f"- M1 recall on in-scope planted counters: {_fmt(syn['M1_recall_in_scope'])}"
        f" (all planted, in and out of scope: {_fmt(syn['recall_all_planted'])}).",
        f"- M2 false-warn rate on synthetic hard negatives: "
        f"{_fmt(syn['M2_hard_negative_false_warn_rate'])}; easy negatives "
        f"{_fmt(syn['M2b_easy_negative_false_warn_rate'])}; synthetic precision "
        f"{_fmt(syn['precision_synthetic'])}.",
        f"- Real panels: {real['labelled_columns']} labelled columns, "
        f"{real['documented_counters']} documented counters. M3 = {real['M3_false_warns']} "
        f"false warns out of {real['non_counters_tested']} non-counters tested "
        f"(M3_rate {_fmt(real['M3_rate'])}); real-panel precision {_fmt(real['real_precision'])}.",
        f"- By role: development {metrics['real_development']['M3_false_warns']} / "
        f"{metrics['real_development']['non_counters_tested']}, calibration "
        f"{metrics['real_calibration']['M3_false_warns']} / "
        f"{metrics['real_calibration']['non_counters_tested']}.",
        f"- Secondary (stocks and age removed from the negatives): "
        f"{metrics['real_secondary']['M3_false_warns']} false warns out of "
        f"{metrics['real_secondary']['non_counters_tested']} tested "
        f"(rate {_fmt(metrics['real_secondary']['M3_rate'])}).",
        f"- Not in the plan, descriptive: the documented columns alone (no raw `rownames`): "
        f"{metrics['real_documented_only']['M3_false_warns']} false warns out of "
        f"{metrics['real_documented_only']['non_counters_tested']} tested "
        f"(rate {_fmt(metrics['real_documented_only']['M3_rate'])}).",
        f"- Plain `paneldx audit FILE --key --time`: {n_alone} of {len(audits)} raw files end"
        f" `warn` because of the counters finding alone ({n_alone_h} of {len(audits)} harness"
        f" frames). Exit codes seen: {n_exit}; `warn` and `pass` both exit 0.",
    ]


def summary_text(metrics: dict, audits: list[dict], grid: list[dict]) -> str:
    syn, real = metrics["synthetic"], metrics["real"]
    lines = [
        "# Cumulative-counter detection: results",
        "",
        "Generated by `validation/harness/counters_eval.py` under `plan.json` (committed",
        "before the run). Shipped settings: decrease allowance 0.05, movement share 0.5,",
        "20 steps. Development and calibration panels only.",
        "",
        f"**Decision (pre-written rule): `{metrics['decision']}`.**",
        "",
        *_criteria_lines(metrics),
        "",
        "## Headline numbers",
        "",
        *_headline_lines(metrics, audits),
        "",
        "## False warns on real non-counters (shipped settings)",
        "",
        *[f"- {c}" for c in real["false_warn_columns"]],
        "",
        "## Plain audits",
        "",
        *_audit_lines(audits),
        "",
        "## Synthetic flag rate by column family",
        "",
        *_family_lines(syn),
        "",
        "## Sweep (development panels and synthetic only)",
        "",
        *_sweep_lines(grid),
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "tests" / "validation" / "data")
    args = parser.parse_args(argv)
    started = datetime.now(UTC).isoformat(timespec="seconds")
    plan = json.loads(PLAN.read_text(encoding="utf-8"))
    rows, real_frames, digests, audits = [], {}, {}, []
    for dataset in panels():
        panel_rows, frames = real_rows(dataset, args.data_dir, plan["labels"])
        rows += panel_rows
        real_frames[dataset["id"]] = frames
        digests[dataset["id"]] = frames["digest"]
        audits.append(plain_audits(dataset, args.data_dir, frames["harness"][0]))
    syn_rows, syn_frames = synthetic_rows(plan)
    rows += syn_rows
    metrics: dict[str, Any] = {
        "synthetic": synthetic_metrics(rows),
        "real": real_metrics(rows),
        "real_development": real_metrics(rows, roles=("development",)),
        "real_calibration": real_metrics(rows, roles=("calibration",)),
        "real_secondary": real_metrics(rows, drop_kinds=frozenset(STOCKISH)),
        # Not in the plan; descriptive: the harness frames alone, without `rownames`.
        "real_documented_only": real_metrics(rows, drop_kinds=frozenset({"row_index"})),
    }
    metrics["decision"] = decide(metrics["synthetic"], metrics["real"])
    grid = sweep(*sweep_items(rows, real_frames, syn_frames, plan))
    write_csv(rows)
    record = run_record(started, digests, metrics, audits, grid)
    (OUT / "run.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    (OUT / "summary.md").write_text(summary_text(metrics, audits, grid), encoding="utf-8")
    print(f"decision: {metrics['decision']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
