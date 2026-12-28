"""Anchor targeting: power and validity of `paneldx anchor` by suspicion source.

The plan is validation/results/experiments/anchor_targeting/plan.json, committed
before this file. Three arms draw the same anchor designs from different
suspicion scores:

- ``uniform``: no scores, the whole budget a uniform sample;
- ``v060``: `suspicion_from` on validate_key without the break scan (the
  contamination fit only, the 'paneldx' arm of the 3.32.x/3.33.x evaluations);
- ``v070``: `suspicion_from` on validate_key with the break scan, which is what
  `paneldx anchor` does without --scores in 0.7.0.

Each case (panel, cell, seed) runs validate_key twice (with and without the
scan, both timed), then draws 100 designs per arm and budget the way
`draw_anchor` does, answers them from a synthetic source wrong 5% of the time,
and scores them with `estimate`. The arms share each replicate's design seed and
answer coins, so they differ only by their scores.

    python -m validation.harness.anchor_targeting_eval --jobs 7
    python -m validation.harness.anchor_targeting_eval --shard 2 --of 4 --out DIR
    python -m validation.harness.anchor_targeting_eval --merge DIR

Only development panels with 20 or more IDs and two synthetic panels are read.
"""

from __future__ import annotations

import argparse
import copy
import dataclasses
import itertools
import json
import platform
import subprocess
import time
from collections.abc import Callable, Iterable
from concurrent.futures import ProcessPoolExecutor
from functools import cache
from pathlib import Path
from typing import Any, cast

import numpy as np
import pandas as pd

from paneldx import validate_key
from paneldx.active_anchor import FAIL, VERIFIED, binomial_tail, design, estimate
from paneldx.anchor import _all_uniform_note, draw_anchor, id_labels, population, suspicion_from
from paneldx.policy import DEFAULT_KEY_POLICY
from validation.harness.break_experiment import data_directory, sub_panel, wilson
from validation.harness.cases import load_panel
from validation.harness.corruptions import (
    entity_merge,
    late_window_damage,
    partial_corruption,
    rng_for,
    single_id_break,
    within_period_shuffle,
)
from validation.manifest import load_manifest, sha256_file

ROOT = Path(__file__).resolve().parents[2]
EXPERIMENT = ROOT / "validation" / "results" / "experiments" / "anchor_targeting"
ORIGIN = "_true_entity"
ARMS = ("uniform", "v060", "v070")
RULES = ("default", "independent")
BUDGETS = (10, 20, 30, 60)
ALPHA = 0.05
SOURCE_ERROR = 0.05
VERIFY_SHARE = 0.10
REPS = 100
REAL_PANELS = ("produc", "emplUK", "electricity_load", "online_retail_ii")
SYNTHETIC = {"synth_50": 50, "synth_200": 200}
PANELS = (*REAL_PANELS, *SYNTHETIC)
SEEDS = {"online_retail_ii": 3}
DEFAULT_SEEDS = 10
WHEN = ("early", "middle", "late")
BOOTSTRAP = 2000
BOOTSTRAP_SEED = 20261201

# cell -> (group, corruption). A corruption takes (df, key, time, rng, seed).
Corruption = Callable[[pd.DataFrame, list[str], str, Any, int], Any]


def _break(kind: str, donor: str, level: float) -> Corruption:
    def apply(df, key, time_col, rng, seed):
        when = WHEN[seed % 3]
        return single_id_break(df, key, time_col, level, rng, kind=kind, donor=donor, when=when)

    return apply


def _plain(procedure, level: float) -> Corruption:
    return lambda df, key, time_col, rng, seed: procedure(df, key, time_col, level, rng)


CELLS: dict[str, tuple[str, Corruption | None]] = {
    "clean": ("null", None),
    "switch_random_3": ("break_type", _break("switch", "random", 3)),
    "switch_random_10": ("break_type", _break("switch", "random", 0.10)),
    "switch_near_10": ("break_type", _break("switch", "near", 0.10)),
    "merge_break_10": ("break_type", _break("merge", "random", 0.10)),
    "entity_merge_10": ("merger_whole_history", _plain(entity_merge, 0.10)),
    "partial_10": ("non_break", _plain(partial_corruption, 0.10)),
    "partial_20": ("non_break", _plain(partial_corruption, 0.20)),
    "late_window_10": ("non_break", _plain(late_window_damage, 0.10)),
    "late_window_20": ("non_break", _plain(late_window_damage, 0.20)),
    "shuffle": ("non_break", _plain(within_period_shuffle, 1.0)),
}
BREAK_TYPE = tuple(c for c, (g, _) in CELLS.items() if g == "break_type")
DAMAGED = tuple(c for c in CELLS if c != "clean")
GROUPS = {**{c: g for c, (g, _) in CELLS.items()}, "aligned_clean": "null"}


# --- panels ------------------------------------------------------------------


@cache
def _real(panel: str, data_dir: str) -> tuple[pd.DataFrame, list[str], str]:
    entry = {d["id"]: d for d in load_manifest()["datasets"]}[panel]
    if entry["role"] != "development":
        raise SystemExit(f"{panel} has role {entry['role']}; this experiment reads development")
    df, _ = load_panel(entry, Path(data_dir))
    return df, list(entry["entity_key"]), entry["time_column"]


def synthetic_panel(name: str, n: int, seed: int, periods: int = 16) -> pd.DataFrame:
    """The plan's generator: strong, distinct entity levels in four measures."""
    rng = rng_for(name, "synthetic", 0, seed)
    mu = rng.normal(4.0, 1.0, (n, 4))
    region = rng.integers(0, 5, n)
    common = rng.normal(0.0, 0.05, (periods, 4))
    eps = rng.normal(0.0, 0.1 / np.sqrt(1 - 0.25), (n, 4))
    frames = []
    for t in range(periods):
        if t:
            eps = 0.5 * eps + rng.normal(0.0, 0.1, (n, 4))
        values = np.exp(mu + 0.02 * t + common[t] + eps)
        frame = pd.DataFrame(values, columns=["m1", "m2", "m3", "m4"])
        frame.insert(0, "region", region)
        frame.insert(0, "period", t)
        frame.insert(0, "entity", [f"e{i:03d}" for i in range(n)])
        frames.append(frame)
    return pd.concat(frames, ignore_index=True)


def base_case(panel: str, cell: str, seed: int, data_dir: str):
    """The uncorrupted case, its key and period, and the generator the cell uses."""
    rng = rng_for(panel, cell, 0, seed)
    if panel in SYNTHETIC:
        return synthetic_panel(panel, SYNTHETIC[panel], seed), ["entity"], "period", rng
    df, key, time_col = _real(panel, data_dir)
    return sub_panel(df, key, time_col, rng), key, time_col, rng


# --- truth -------------------------------------------------------------------


def _labels(df: pd.DataFrame, key: list[str], time_col: str) -> tuple[pd.DataFrame, pd.Series]:
    work = df.dropna(subset=[*key, time_col])
    return work, id_labels(work, key)


def truth(corrupted, key, time_col, sizes: dict, recipients: set[str]) -> dict[str, bool]:
    """Damaged unless the ID's rows are exactly all rows of one true entity, or a
    planted break's recipient."""
    work, labels = _labels(corrupted, key, time_col)
    out = {}
    for name, origin in work[ORIGIN].groupby(labels.to_numpy(), sort=False):
        values = origin.unique()
        whole = len(values) == 1 and len(origin) == sizes[values[0]]
        out[str(name)] = not whole or str(name) in recipients
    return out


def make_case(panel: str, cell: str, seed: int, data_dir: str):
    """(frame without the truth column, key, period, truth per ID)."""
    base, key, time_col, rng = base_case(panel, cell, seed, data_dir)
    base = base.copy()
    work, labels = _labels(base, key, time_col)
    base[ORIGIN] = pd.Series(labels, index=work.index).astype(object)
    base = base.dropna(subset=[*key, time_col])
    sizes = base[ORIGIN].value_counts().to_dict()
    corruption = CELLS[cell][1]
    if corruption is None:
        frame, recipients = base, set()
    else:
        made = corruption(base, key, time_col, rng, seed)
        frame = made.df
        recipients = {"|".join(str(v) for v in e.entity) for e in made.events if e.is_break}
    y = truth(frame, key, time_col, sizes, recipients)
    return frame.drop(columns=[ORIGIN]), key, time_col, y


# --- scores ------------------------------------------------------------------


def _report(frame, key, time_col, breaks: bool):
    policy = dataclasses.replace(DEFAULT_KEY_POLICY, break_scan=breaks)
    started = time.perf_counter()
    report = validate_key(frame, key, time_col, policy=policy)
    return report, time.perf_counter() - started


def arm_scores(frame, key, time_col, ids) -> tuple[dict[str, list[float] | None], dict]:
    """Each arm's scores, and what the case says about the two fits."""
    off, seconds_off = _report(frame, key, time_col, False)
    on, seconds_on = _report(frame, key, time_col, True)
    v060, _ = suspicion_from(off, ids)
    v070, _ = suspicion_from(on, ids)
    stripped = copy.copy(on)
    stripped.breaks = None
    same = suspicion_from(stripped, ids)[0] == v060
    scan = on.breaks
    flagged = [f.entity for f in scan.flagged] if scan is not None else []
    info = {
        "seconds_off": round(seconds_off, 4),
        "seconds_on": round(seconds_on, 4),
        "contamination_identical": bool(same),
        "contamination_flagged": v060 is not None,
        "break_measured": bool(scan is not None and scan.measured),
        "break_flagged": len(flagged),
        "verdict_off": f"{off.status}/{off.reason}",
        "verdict_on": f"{on.status}/{on.reason}",
    }
    return {"uniform": None, "v060": v060, "v070": v070}, info | {"_flagged": flagged}


# --- designs -----------------------------------------------------------------


def effective(ids, scores: list[float] | None, size: float, rule: str) -> list[float] | None:
    """The scores draw_anchor would hand to design(): None after the uniform fallback."""
    if scores is None or rule == "independent":
        return scores
    return None if _all_uniform_note(ids, size, SOURCE_ERROR, ALPHA) else scores


def check_draw(frame, key, time_col, ids, scores, size, seed) -> None:
    """design() as called here is draw_anchor's design, for the same seed."""
    drawn = draw_anchor(frame, key, time_col, scores=scores, budget=size, seed=seed).design
    mine = design(ids, effective(ids, scores, size, "default"), budget=size, seed=seed)
    if not (
        np.array_equal(drawn.uniform, mine.uniform)
        and np.array_equal(drawn.targeted, mine.targeted)
        and np.allclose(drawn.pi, mine.pi)
    ):
        raise AssertionError("the harness draw differs from draw_anchor")


def _score(d, answer: np.ndarray, rule: str):
    asked = np.flatnonzero(d.asked)
    given = {d.ids[i]: bool(answer[i]) for i in asked}
    return estimate(
        d,
        given,
        source_error=SOURCE_ERROR,
        alpha=ALPHA,
        verify_share=VERIFY_SHARE,
        independent_errors=rule == "independent",
    )


def simulate(ids, scores: dict, answers: Callable[[int], np.ndarray], tag: int) -> list[dict]:
    """REPS designs per arm, budget and rule, sharing seeds and answer coins.

    Arms whose effective scores are equal draw the same design from the same
    seed and get the same answers, so each distinct design is scored once.
    """
    n = len(ids)
    rows = []
    for rule, budget in itertools.product(RULES, BUDGETS):
        size = min(float(budget), n)
        arms = _distinct(ids, scores, size, rule)
        tally = {key: dict.fromkeys(_COUNTS, 0.0) for key in arms}
        for rep in range(REPS):
            seed = int(np.random.SeedSequence([tag, budget, rep]).generate_state(1)[0])
            answer = answers(rep)
            for key, eff in arms.items():
                d = design(ids, eff, budget=size, seed=seed)
                res = _score(d, answer, rule)
                tally[key]["fails"] += res.verdict == FAIL
                tally[key]["verified"] += res.verdict == VERIFIED
                tally[key]["targeted_designs"] += bool(d.targeted.any())
                tally[key]["asked_total"] += res.asked
        for arm in ARMS:
            key = next(k for k in arms if arm in k)
            rows.append({"arm": arm, "rule": rule, "budget": budget, "reps": REPS, **tally[key]})
    return rows


def _distinct(ids, scores: dict, size: float, rule: str) -> dict[tuple, list[float] | None]:
    """Arms grouped by their effective scores: {(arm, ...): scores}."""
    groups: list[tuple[list[str], list[float] | None]] = []
    for arm in ARMS:
        eff = effective(ids, scores[arm], size, rule)
        match = next((g for g in groups if g[1] == eff), None)
        if match is None:
            groups.append(([arm], eff))
        else:
            match[0].append(arm)
    return {tuple(arms): eff for arms, eff in groups}


_COUNTS = ("fails", "verified", "targeted_designs", "asked_total")


def _coins(tag: int, y: np.ndarray) -> Callable[[int], np.ndarray]:
    def answers(rep: int) -> np.ndarray:
        u = np.random.default_rng([tag, rep, 7]).random(len(y))
        return np.asarray(y ^ (u < SOURCE_ERROR), dtype=bool)

    return answers


def aligned_disputes(ids, scores: dict, n: int) -> np.ndarray:
    """The round(e N) IDs the v070 suspicion ranks highest (else v060, else the first)."""
    ranked = scores["v070"] if scores["v070"] is not None else scores["v060"]
    k = round(SOURCE_ERROR * n)
    order = np.arange(n) if ranked is None else np.argsort(-np.asarray(ranked), kind="stable")
    disputed = np.zeros(n, dtype=bool)
    disputed[order[:k]] = True
    return disputed


# --- one case ----------------------------------------------------------------


def run_case(task: tuple[str, str, int, str]) -> list[dict]:
    panel, cell, seed, data_dir = task
    frame, key, time_col, y_by_id = make_case(panel, cell, seed, data_dir)
    ids = population(frame, key, time_col)
    y = np.array([y_by_id.get(i, False) for i in ids], dtype=bool)
    scores, info = arm_scores(frame, key, time_col, ids)
    flagged = set(info.pop("_flagged"))
    info["break_flagged_damaged"] = sum(bool(y_by_id.get(f, False)) for f in flagged)
    if seed == 0:
        for arm in ARMS:
            check_draw(frame, key, time_col, ids, scores[arm], min(30.0, len(ids)), 7 + seed)
    tag = int(np.random.SeedSequence([seed, *map(ord, f"{panel}|{cell}")]).generate_state(1)[0])
    common = {"panel": panel, "seed": seed, "n_ids": len(ids), "n_damaged": int(y.sum()), **info}
    common["had_scores_v060"] = scores["v060"] is not None
    common["had_scores_v070"] = scores["v070"] is not None
    rows = [{"cell": cell, **common, **r} for r in simulate(ids, scores, _coins(tag, y), tag)]
    if cell == "clean":
        disputed = aligned_disputes(ids, scores, len(ids))
        sim = simulate(ids, scores, lambda rep: disputed, tag + 1)
        rows += [{"cell": "aligned_clean", **common, **r} for r in sim]
    return rows


def tasks(panels: Iterable[str], cells: Iterable[str], seeds: int | None, data_dir: str):
    """Every case, most expensive panel first."""
    out = []
    for panel, cell in itertools.product(panels, cells):
        n = seeds if seeds is not None else SEEDS.get(panel, DEFAULT_SEEDS)
        out += [(panel, cell, s, data_dir) for s in range(n)]
    return out


# --- summary -----------------------------------------------------------------


def per_panel(results: pd.DataFrame) -> pd.DataFrame:
    keys = ["panel", "cell", "rule", "arm", "budget"]
    g = results.groupby(keys)[["fails", "verified", "targeted_designs", "reps"]].sum()
    g["power"] = g["fails"] / g["reps"]
    g["verified_rate"] = g["verified"] / g["reps"]
    g["targeted_rate"] = g["targeted_designs"] / g["reps"]
    return g.reset_index()


def pooled(table: pd.DataFrame, panels: Iterable[str], column: str = "power") -> pd.DataFrame:
    """Unweighted mean over the given panels, per cell x rule x arm x budget."""
    mine = table[table["panel"].isin(list(panels))]
    out = mine.groupby(["cell", "rule", "arm", "budget"])[column].agg(["mean", "count"])
    return out.reset_index()


def _seed_rates(results: pd.DataFrame, rule: str = "default") -> pd.DataFrame:
    r = results[results["rule"] == rule]
    wide = r.pivot_table(
        index=["panel", "cell", "budget", "seed"], columns="arm", values="fails", aggfunc="sum"
    )
    reps = r.groupby(["panel", "cell", "budget", "seed"])["reps"].first()
    return wide.div(reps, axis=0).reset_index()


def benefit(results: pd.DataFrame) -> dict[str, Any]:
    """B: mean pooled gain of v070 over v060 on break-type cells, with a bootstrap."""
    rates = _seed_rates(results)
    rates = rates[rates["cell"].isin(BREAK_TYPE)]
    rates["diff"] = rates["v070"] - rates["v060"]
    point = _b_statistic(rates)
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    groups = {p: g for p, g in rates.groupby("panel")}
    draws = []
    for _ in range(BOOTSTRAP):
        parts = []
        for g in groups.values():
            seeds = g["seed"].unique()
            pick = rng.choice(seeds, size=len(seeds), replace=True)
            parts.append(pd.concat([g[g["seed"] == s] for s in pick]))
        draws.append(_b_statistic(pd.concat(parts)))
    low, high = np.quantile(draws, [0.025, 0.975])
    return {"mean_gain": point, "ci95": [float(low), float(high)]}


def _b_statistic(rates: pd.DataFrame) -> float:
    per_panel_ = rates.groupby(["cell", "budget", "panel"])["diff"].mean()
    return float(per_panel_.groupby(["cell", "budget"]).mean().mean())


def validity(table: pd.DataFrame, results: pd.DataFrame) -> list[dict]:
    out = []
    null = table[table["cell"].isin(["clean", "aligned_clean"])]
    for row in null.to_dict("records"):
        k, n = int(row["fails"]), int(row["reps"])
        p = binomial_tail(k, n, ALPHA)
        out.append(
            {
                **{c: row[c] for c in ("panel", "cell", "rule", "arm", "budget")},
                "false_fail": k / n,
                "n": n,
                "wilson95": wilson(k, n),
                "p_above_alpha": p,
                "violation": bool(k / n > ALPHA and p < 0.001),
            }
        )
    return out


def decide(table: pd.DataFrame, results: pd.DataFrame) -> dict[str, Any]:
    default = table[table["rule"] == "default"]
    checks = validity(table, results)
    default_violations = [c for c in checks if c["violation"] and c["rule"] == "default"]
    secondary = [c for c in checks if c["violation"] and c["rule"] == "independent"]
    v_ok = not default_violations
    harm = _harm(default)
    verified = _verified_harm(default)
    b = benefit(results)
    b_ok = b["mean_gain"] >= 0.01 and b["ci95"][0] > 0
    keep = v_ok and not harm["pooled"] and not harm["panel"] and not verified and b_ok
    return {
        "V_validity": {
            "passed": v_ok,
            "violations_default_rule": default_violations,
            "secondary_independent_rule_violations": len(secondary),
            "secondary_note": "independent_errors=True on aligned_clean, the known way it breaks",
        },
        "H_no_harm_power": {"passed": not harm["pooled"] and not harm["panel"], **harm},
        "H_no_harm_verified": {"passed": not verified, "failures": verified},
        "B_benefit": {"passed": b_ok, **b},
        "default_on_kept": keep,
    }


def _wide(default: pd.DataFrame, column: str, panels: Iterable[str] = PANELS) -> pd.DataFrame:
    p = pooled(default, panels, column)
    return p.pivot_table(index=["cell", "budget"], columns="arm", values="mean").reset_index()


def _harm(default: pd.DataFrame) -> dict[str, list]:
    wide = _wide(default[default["cell"].isin(DAMAGED)], "power")
    bad = wide[wide["v070"] < wide["v060"] - 0.03]
    per = default[default["cell"].isin(DAMAGED)].pivot_table(
        index=["panel", "cell", "budget"], columns="arm", values="power"
    )
    gross = per[per["v070"] < per["v060"] - 0.10].reset_index()
    return {
        "pooled": bad[["cell", "budget", "v060", "v070"]].to_dict("records"),
        "panel": gross[["panel", "cell", "budget", "v060", "v070"]].to_dict("records"),
    }


def _verified_harm(default: pd.DataFrame) -> list:
    clean = default[default["cell"] == "clean"]
    if clean.empty:
        return []
    wide = _wide(clean, "verified_rate")
    bad = wide[wide["v070"] < wide["v060"] - 0.03]
    return list(bad[["budget", "v060", "v070"]].to_dict("records"))


# --- tables ------------------------------------------------------------------


def _fmt(x: float) -> str:
    return "-" if pd.isna(x) else f"{x:.2f}"


def power_table(table: pd.DataFrame, panels, title: str, column: str = "power") -> list[str]:
    wide = _wide(table, column, panels)
    lines = [
        f"\n### {title}\n",
        "uniform / v060 / v070 at each budget.\n",
        "| cell | " + " | ".join(f"budget {b}" for b in BUDGETS) + " |",
        "|---|" + "---|" * len(BUDGETS),
    ]
    for cell in wide["cell"].unique():
        rows = wide[wide["cell"] == cell].set_index("budget")
        cells = [
            " / ".join(_fmt(rows.loc[b, a]) for a in ARMS) if b in rows.index else "-"
            for b in BUDGETS
        ]
        lines.append(f"| {cell} | " + " | ".join(cells) + " |")
    return lines


def case_table(results: pd.DataFrame) -> list[str]:
    cases = results.drop_duplicates(["panel", "cell", "seed"])
    cases = cases[cases["cell"] != "aligned_clean"]
    g = cases.groupby("panel").agg(
        cases=("seed", "size"),
        ids=("n_ids", "median"),
        v060_scored=("had_scores_v060", "mean"),
        v070_scored=("had_scores_v070", "mean"),
        n_flags=("break_flagged", "sum"),
        flags_damaged=("break_flagged_damaged", "sum"),
        off_s=("seconds_off", "median"),
        on_s=("seconds_on", "median"),
        identical=("contamination_identical", "all"),
    )
    lines = [
        "\n## Cases, scores and runtime per panel\n",
        "| panel | cases | median IDs | v060 had scores | v070 had scores | break flags "
        "(on damaged IDs) | validate_key s, no scan / scan (median) | contamination identical |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for p, r in g.iterrows():
        lines.append(
            f"| {p} | {r.cases} | {r.ids:.0f} | {r.v060_scored:.2f} | {r.v070_scored:.2f} | "
            f"{r.n_flags} ({r.flags_damaged}) | {r.off_s:.2f} / {r.on_s:.2f} | {r.identical} |"
        )
    return lines


def _kind(case: pd.Series) -> str:
    if case["break_flagged"] > 0 and not case["had_scores_v060"]:
        return "scan only"
    return "scan and fit" if case["break_flagged"] > 0 else "no scan flag"


def differ_table(results: pd.DataFrame) -> list[str]:
    """Fails per 100 designs, damaged cells, by whether and how the scan flagged."""
    damaged = results[results["cell"].isin(DAMAGED)]
    cases = damaged.drop_duplicates(CASE_KEY).copy()
    cases["kind"] = cases.apply(_kind, axis=1)
    wide = damaged.pivot_table(
        index=[*CASE_KEY, "rule", "budget"], columns="arm", values="fails"
    ).reset_index()
    wide = wide.merge(cases[[*CASE_KEY, "kind"]], on=CASE_KEY)
    g = wide.groupby(["rule", "kind", "budget"])[list(ARMS)].mean()
    n = cases.groupby("kind").size().to_dict()
    lines = [
        "\n## Where the arms differ: damaged cases by what the break scan did\n",
        "Mean fails per 100 designs (uniform / v060 / v070). 'scan only': the scan "
        "flagged and the contamination fit did not, so v060 is uniform and v070 targets.\n",
        "| rule | cases (kind) | " + " | ".join(f"budget {b}" for b in BUDGETS) + " |",
        "|---|---|" + "---|" * len(BUDGETS),
    ]
    flat = g.reset_index()
    for (rule, kind), block in flat.groupby(["rule", "kind"]):
        at = block.set_index("budget")
        # Each cell is a mean: a float, whatever pandas' scalar type allows.
        cells = [" / ".join(f"{cast(float, at.at[b, a]):.1f}" for a in ARMS) for b in BUDGETS]
        lines.append(f"| {rule} | {n[kind]} ({kind}) | " + " | ".join(cells) + " |")
    return lines


def validity_lines(checks: list[dict]) -> list[str]:
    frame = pd.DataFrame(checks)
    lines = ["\n## False fail on correct keys (must be <= 0.05)\n"]
    if frame.empty:
        return [*lines, "- no clean case in this run"]
    for rule in RULES:
        f = frame[frame["rule"] == rule]
        lines.append(
            f"- {rule} rule: max over panel x arm x budget = clean "
            f"{f[f['cell'] == 'clean']['false_fail'].max():.3f}, aligned "
            f"{f[f['cell'] == 'aligned_clean']['false_fail'].max():.3f}; "
            f"violations (rate > 0.05 with binomial p < 0.001): {int(f['violation'].sum())}"
        )
    return lines


def summary_markdown(results: pd.DataFrame, decision: dict, meta: dict) -> str:
    table = per_panel(results)
    default = table[table["rule"] == "default"]
    real = [p for p in REAL_PANELS if p in set(table["panel"])]
    lines = [
        "# Anchor targeting: results\n",
        f"Plan: plan.json (committed before the run). {meta['cases']} cases, "
        f"{REPS} designs per case, arm, budget and rule; {meta['wall_seconds']} s wall.\n",
        "## Decision (plan.json `decision`)\n",
        "```json",
        json.dumps(decision, indent=1, default=float),
        "```",
    ]
    lines += case_table(results)
    lines += differ_table(results)
    lines += validity_lines(validity(table, results))
    lines.append("\n## Power (fail rate on damaged keys), default rule\n")
    lines += power_table(default, PANELS, "Pooled over all six panels")
    lines += power_table(default, real, "Pooled over the real development panels")
    lines += power_table(default, list(SYNTHETIC), "Pooled over the synthetic panels")
    for panel in PANELS:
        lines += power_table(default, [panel], f"{panel}")
    lines.append("\n## Verified rate on correct keys, default rule\n")
    lines += power_table(default[default["cell"] == "clean"], PANELS, "Pooled", "verified_rate")
    lines.append("\n## Targeted designs (share with any targeted lookup), default rule\n")
    lines += power_table(default, PANELS, "Pooled", "targeted_rate")
    indep = table[table["rule"] == "independent"]
    lines.append("\n## Secondary, exploratory: independent-errors rule\n")
    lines += power_table(indep, PANELS, "Pooled power and false fail, independent rule")
    return "\n".join(lines) + "\n"


# --- running -----------------------------------------------------------------


def _commit() -> str:
    try:
        out = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True)
        return out.stdout.strip()
    except OSError:
        return "unknown"


def run(args) -> Path:
    data_dir = str(args.data_dir or data_directory())
    todo = tasks(args.panels or PANELS, args.cells or list(CELLS), args.seeds, data_dir)
    todo = [t for i, t in enumerate(todo) if i % args.of == args.shard - 1]
    started = time.time()
    rows: list[dict] = []
    with ProcessPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        for i, part in enumerate(pool.map(run_case, todo)):
            rows += part
            print(f"{i + 1}/{len(todo)} {todo[i][0]} {todo[i][1]} {todo[i][2]}", flush=True)
    out = Path(args.out) / "shards"
    out.mkdir(parents=True, exist_ok=True)
    name = f"shard_{args.shard}_of_{args.of}"
    pd.DataFrame(rows).to_csv(out / f"{name}.csv", index=False)
    meta = {"shard": args.shard, "of": args.of, "cases": len(todo)}
    meta["seconds"] = round(time.time() - started, 1)
    (out / f"{name}.json").write_text(json.dumps(meta) + "\n")
    return out


RESULT_COLUMNS = ["panel", "cell", "seed", "rule", "arm", "budget", "reps", *_COUNTS]
CASE_KEY = ["panel", "cell", "seed"]


def _load(directory: Path) -> tuple[pd.DataFrame, list[dict]]:
    """Rows from the shards, or from a merged results.csv and cases.csv."""
    shards = sorted((directory / "shards").glob("shard_*.csv"))
    if shards:
        results = pd.concat([pd.read_csv(p) for p in shards], ignore_index=True)
        return results, [json.loads(p.with_suffix(".json").read_text()) for p in shards]
    lean = pd.read_csv(directory / "results.csv")
    cases = pd.read_csv(directory / "cases.csv")
    metas = json.loads((directory / "run.json").read_text())["meta"]["shard_runs"]
    return lean.merge(cases, on=CASE_KEY, how="left"), metas


def merge(directory: Path, out: Path) -> dict:
    results, metas = _load(directory)
    decision = decide(per_panel(results), results)
    meta = {
        "plan": "validation/results/experiments/anchor_targeting/plan.json",
        "commit": _commit(),
        "breaks_py_sha256": sha256_file(ROOT / "paneldx" / "breaks.py"),
        "harness_sha256": sha256_file(Path(__file__)),
        "cases": int(
            results[results["cell"] != "aligned_clean"][CASE_KEY].drop_duplicates().shape[0]
        ),
        "shard_runs": metas,
        "wall_seconds": round(sum(m["seconds"] for m in metas), 1),
        "python": platform.python_version(),
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "settings": {"budgets": BUDGETS, "alpha": ALPHA, "source_error": SOURCE_ERROR},
    }
    meta["settings"] |= {"reps": REPS, "bootstrap": BOOTSTRAP, "bootstrap_seed": BOOTSTRAP_SEED}
    out.mkdir(parents=True, exist_ok=True)
    results[RESULT_COLUMNS].to_csv(out / "results.csv", index=False)
    case_columns = [c for c in results.columns if c not in RESULT_COLUMNS or c in CASE_KEY]
    results[case_columns].drop_duplicates(CASE_KEY).to_csv(out / "cases.csv", index=False)
    (out / "summary.md").write_text(summary_markdown(results, decision, meta))
    run_json = {"meta": meta, "decision": decision}
    (out / "run.json").write_text(json.dumps(run_json, indent=1, default=float) + "\n")
    return run_json


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=EXPERIMENT)
    parser.add_argument("--data-dir", type=Path, default=None)
    parser.add_argument("--shard", type=int, default=1)
    parser.add_argument("--of", type=int, default=1)
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--seeds", type=int, default=None, help="seeds per cell (smoke runs)")
    parser.add_argument("--panels", nargs="*", default=None)
    parser.add_argument("--cells", nargs="*", default=None)
    parser.add_argument("--merge", type=Path, default=None, help="merge shards in this directory")
    args = parser.parse_args(argv)
    if args.merge is not None:
        print(json.dumps(merge(args.merge, args.out)["decision"], indent=1, default=float))
        return 0
    if not 1 <= args.shard <= args.of:
        raise SystemExit("--shard must be in 1..--of")
    run(args)
    if args.of == 1:
        print(json.dumps(merge(args.out, args.out)["decision"], indent=1, default=float))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
