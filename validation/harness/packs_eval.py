"""Development evaluation of the domain packs.

    python -m validation.harness.packs_eval --data-dir tests/validation/data

Runs what validation/results/experiments/domain_packs/plan.json fixes, and
nothing else: the natural violation rate of every pack rule that a local
development or calibration panel can feed, under the panel's documented key;
the same rule on the development corruption plan (detection on planted key
damage, false alarms on correct keys, and the verdict with and without the
pack); the pre-written promotion rule; and pack suggestion on every panel's
columns. The plan's section numbers are cited where a step implements one.

Development and calibration panels only. The manifest role is checked before a
file is opened, the pack code's hash is checked against the plan, and
held_out_3 bytes are refused as everywhere else.
"""

from __future__ import annotations

import argparse
import copy
import csv
import dataclasses
import hashlib
import json
import platform
import subprocess
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from paneldx import __version__, validate_key
from paneldx.keys import apply_packs
from paneldx.packs import (
    CONTRADICTION,
    NOT_RUN,
    PACKS,
    TOO_FEW,
    WARNING,
    run_packs,
    suggest_packs,
)
from paneldx.packs.codes import registry
from paneldx.packs.matching import (
    MAX_CATEGORIES,
    TYPE_SHARE,
    YEAR_RANGE,
    _is_year,
    _sample,
    match_pack,
    named_like,
    parse_dates,
)
from paneldx.packs.rules import CATEGORY, CODE, DATE, IDENTIFIER, NUMBER, YEAR, NaturalRate, Pack
from paneldx.policy import DEFAULT_KEY_POLICY
from paneldx.sources import clopper_pearson_upper
from validation.harness import corruptions as C
from validation.harness.cases import (
    BROKEN_KEY,
    KEY_CORRECT,
    NO_EFFECT,
    case_expectation,
    load_panel,
    outcome_of,
)
from validation.manifest import MANIFEST

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "validation" / "results" / "experiments" / "domain_packs"
PLAN = OUT / "plan.json"
ROLES = ("development", "calibration")
DELTA = 0.05
METHOD = "one-sided 95% Clopper-Pearson upper bound, plan domain_packs/plan.json"

# Section 3: the role maps, written from documentation before the run.
EVALUABLE: dict[str, dict[str, Any]] = {
    "laborsupply": {"pack": "hospital", "pack_map": {"age": "age"}},
}
# Section 5: the promotion rule.
P1_PANELS, P1_FAMILIES, P1_UNITS = 2, 2, 1000
P2_MAX_UPPER = 0.25
# Section 6: gate G2.
G2_MAX_FALSE_ALARMS = 0.05
# Section 7: ground truth, written before the run.
APPLICABLE = {"parity": {"geography"}}
ROLE_TRUTH = {
    ("laborsupply", "age", "hospital.age"): (True, "plm LaborSupply: age, in years"),
    ("snmesp", "k", "lab.potassium"): (False, "plm Snmesp: k, log of real capital stock"),
}
RECALL_CHECK = ("parity", "country", "geography", "iso3")
FREQUENT_ROLE_SHARE = 1 / 3
SUGGESTION_CAPABILITIES = ("suggest_packs", "Suggestion", "Match", "PACKS")
KEY_DEPENDENT_PACKS = ("hospital", "lab", "finance", "education_hr")

FIELDS = (
    "panel",
    "corruption",
    "level",
    "seed",
    "expectation",
    "counted",
    "rows_affected",
    "rule",
    "unit",
    "checked",
    "violations",
    "rate",
    "v1_outcome",
    "candidate_outcome",
    "status",
    "reason",
    "outcome",
    "status_with_pack",
    "reason_with_pack",
    "outcome_with_pack",
)


# --- provenance -------------------------------------------------------------


def packs_sha256() -> str:
    digest = hashlib.sha256()
    for path in sorted((ROOT / "paneldx" / "packs").glob("*.py")):
        digest.update(path.name.encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
    return digest.hexdigest()


def file_sha256(relative: str) -> str:
    return hashlib.sha256((ROOT / relative).read_bytes()).hexdigest()


def git_commit() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def check_frozen(plan: dict) -> None:
    frozen = plan["frozen"]
    if packs_sha256() != frozen["packs_sha256"]:
        raise SystemExit("paneldx/packs differs from the code the plan froze; refusing to run")
    if file_sha256("validation/harness/corruptions.py") != frozen["corruptions_sha256"]:
        raise SystemExit("corruptions.py differs from the code the plan froze; refusing to run")


def panels(manifest: dict, plan: dict) -> list[dict]:
    wanted = set(plan["data"]["panels"])
    chosen = [d for d in manifest["datasets"] if d["id"] in wanted]
    wrong = [d["id"] for d in chosen if d["role"] not in ROLES]
    if wrong or len(chosen) != len(wanted):
        raise SystemExit(f"plan panels outside {ROLES} or missing: {wrong or sorted(wanted)}")
    return chosen


# --- natural rates (section 4) -------------------------------------------------


def _pack_for(name: str, candidates: dict[str, NaturalRate] | None = None) -> Pack:
    pack = PACKS[name]
    if not candidates:
        return pack
    rules = tuple(
        dataclasses.replace(r, natural=candidates[r.id]) if r.id in candidates else r
        for r in pack.rules
    )
    return dataclasses.replace(pack, rules=rules, version=f"{pack.version}+candidate")


def rule_results(df, key, time_col, pack: Pack, pack_map) -> dict:
    """The key-dependent rules that ran, by id, as run_packs counts them."""
    report = run_packs(df, key, time_col, [pack], pack_map=pack_map, policy=DEFAULT_KEY_POLICY)
    return {
        r.rule: r
        for run in report.runs
        for r in run.results
        if r.key_dependent and r.outcome != NOT_RUN
    }


def age_deviations(df: pd.DataFrame, key: list[str], time_col: str, column: str) -> dict:
    """Descriptive: change in age less years elapsed, for steps outside +-1."""
    work = df.dropna(subset=[*key, time_col, column]).sort_values([*key, time_col])
    same = (work[key].shift() == work[key]).all(axis=1)
    deviation = work[column].diff() - work[time_col].diff()
    outside = deviation[same & ((deviation < -1) | (deviation > 1))]
    return {str(int(v)) if float(v).is_integer() else str(v): n for v, n in
            sorted(Counter(outside.round(3)).items())}  # fmt: skip


def natural_rates(datasets: dict[str, dict], frames: dict[str, pd.DataFrame]) -> list[dict]:
    rows = []
    for name, spec in EVALUABLE.items():
        meta, df = datasets[name], frames[name]
        key, time_col = meta["entity_key"], meta["time_column"]
        pack = PACKS[spec["pack"]]
        for rule_id, r in rule_results(df, key, time_col, pack, spec["pack_map"]).items():
            upper = clopper_pearson_upper(r.violations, r.checked, DELTA) if r.checked else 1.0
            column = next(iter(r.columns.values()))
            rows.append(
                {
                    "rule": rule_id,
                    "panel": name,
                    "family": meta["family_id"],
                    "unit": r.unit,
                    "checked": r.checked,
                    "violations": r.violations,
                    "rate": r.rate,
                    "upper": upper,
                    "v1_outcome": r.outcome,
                    "warn_line": r.warn_line,
                    "examples": r.examples,
                    "deviations": age_deviations(df, key, time_col, column),
                }
            )
    return rows


def candidates(natural: list[dict]) -> dict[str, NaturalRate]:
    """Per rule: the largest upper bound across its panels (section 4.4)."""
    out = {}
    for rule in sorted({row["rule"] for row in natural}):
        mine = [r for r in natural if r["rule"] == rule and r["v1_outcome"] != TOO_FEW]
        if not mine:
            continue
        worst = max(mine, key=lambda r: r["upper"])
        out[rule] = NaturalRate(
            rate=float(worst["rate"]),
            upper=float(worst["upper"]),
            n=int(sum(r["checked"] for r in mine)),
            measured_on=tuple(sorted(r["panel"] for r in mine)),
            method=METHOD,
        )
    return out


# --- detection on planted damage (section 6) ----------------------------------


@dataclass
class Case:
    panel: str
    corruption: str
    level: float | None
    seed: int | None
    corrupted: C.Corrupted
    expectation: str


def case_list(name: str, df: pd.DataFrame, key, time_col, plan: dict) -> list[Case]:
    detection = plan["detection"]
    out = [
        Case(name, "correct", None, None, C.Corrupted(df, list(key), time_col, 0, 0), KEY_CORRECT)
    ]
    for corruption, levels in detection["corruptions"].items():
        if corruption == "correct":
            continue
        seeds = [0] if corruption in detection["deterministic_once"] else detection["seeds"]
        for level in levels:
            for seed in seeds:
                rng = C.rng_for(name, corruption, level, seed)
                done = C.CORRUPTIONS[corruption](df, list(key), time_col, level, rng)
                expectation, _ = case_expectation(done, corruption, level, 0.0, 1.0, df)
                out.append(Case(name, corruption, level, seed, done, expectation))
    return out


def run_case(case: Case, spec: dict, candidate: dict[str, NaturalRate]) -> list[dict]:
    df, key, time_col = case.corrupted.df, case.corrupted.key, case.corrupted.time_column
    pack = PACKS[spec["pack"]]
    report = validate_key(df, key, time_col, policy=DEFAULT_KEY_POLICY, n_shuffles=3)
    with_pack = apply_packs(copy.deepcopy(report), df, time_col, [pack], pack_map=spec["pack_map"])
    assert with_pack.packs is not None
    v1 = {r.rule: r for run in with_pack.packs.runs for r in run.results if r.key_dependent}
    cand = rule_results(df, key, time_col, _pack_for(spec["pack"], candidate), spec["pack_map"])
    rows = []
    for rule_id, r in v1.items():
        if r.outcome == NOT_RUN:
            continue
        rows.append(
            {
                "panel": case.panel,
                "corruption": case.corruption,
                "level": case.level,
                "seed": case.seed,
                "expectation": case.expectation,
                "counted": case.expectation != NO_EFFECT,
                "rows_affected": case.corrupted.rows_affected,
                "rule": rule_id,
                "unit": r.unit,
                "checked": r.checked,
                "violations": r.violations,
                "rate": r.rate,
                "v1_outcome": r.outcome,
                "candidate_outcome": cand[rule_id].outcome if rule_id in cand else "",
                "status": report.status,
                "reason": report.reason or "",
                "outcome": outcome_of(case.expectation, report.status, report.reason),
                "status_with_pack": with_pack.status,
                "reason_with_pack": with_pack.reason or "",
                "outcome_with_pack": outcome_of(
                    case.expectation, with_pack.status, with_pack.reason
                ),
            }
        )
    return rows


def detection_rows(datasets, frames, plan, candidate) -> list[dict]:
    rows = []
    for name, spec in EVALUABLE.items():
        meta = datasets[name]
        cases = case_list(name, frames[name], meta["entity_key"], meta["time_column"], plan)
        for i, case in enumerate(cases):
            rows.extend(run_case(case, spec, candidate))
            if i % 25 == 0:
                print(f"  {name}: case {i + 1} of {len(cases)}", flush=True)
    return rows


def _share(hits: int, n: int) -> float | None:
    return hits / n if n else None


def detection_table(rows: list[dict]) -> list[dict]:
    """Per rule and corruption: counted cases, v1 warnings, candidate contradictions."""
    out = []
    keys = sorted({(r["rule"], r["corruption"]) for r in rows})
    for rule, corruption in keys:
        mine = [r for r in rows if r["rule"] == rule and r["corruption"] == corruption]
        counted = [r for r in mine if r["counted"]]
        warned = sum(r["v1_outcome"] in (WARNING, CONTRADICTION) for r in counted)
        contradicted = sum(r["candidate_outcome"] == CONTRADICTION for r in counted)
        out.append(
            {
                "rule": rule,
                "corruption": corruption,
                "expectation": counted[0]["expectation"] if counted else mine[0]["expectation"],
                "cases": len(mine),
                "counted": len(counted),
                "v1_warning": warned,
                "v1_warning_share": _share(warned, len(counted)),
                "candidate_contradiction": contradicted,
                "candidate_contradiction_share": _share(contradicted, len(counted)),
                "median_rate": float(np.median([r["rate"] for r in counted])) if counted else None,
            }
        )
    return out


def _case_level(rows: list[dict]) -> list[dict]:
    """One row per case (the verdict columns repeat across a case's rules)."""
    seen, out = set(), []
    for r in rows:
        ident = (r["panel"], r["corruption"], r["level"], r["seed"])
        if ident not in seen:
            seen.add(ident)
            out.append(r)
    return out


def _rates(cases: list[dict], status_field: str, outcome_field: str) -> dict:
    broken = [c for c in cases if c["expectation"] == BROKEN_KEY]
    correct = [c for c in cases if c["expectation"] == KEY_CORRECT]
    return {
        "inconclusive": _share(sum(c[status_field] == "inconclusive" for c in cases), len(cases)),
        "unsafe_acceptance": _share(
            sum(c[outcome_field] == "unsafe_acceptance" for c in broken), len(broken)
        ),
        "false_rejection": _share(
            sum(c[outcome_field] == "false_rejection" for c in correct), len(correct)
        ),
    }


def _verdict_changes(cases: list[dict]) -> dict[str, int]:
    changed = Counter(
        f"{c['expectation']}: {c['status']}/{c['reason'] or '-'} -> "
        f"{c['status_with_pack']}/{c['reason_with_pack'] or '-'}"
        for c in cases
        if (c["status"], c["reason"]) != (c["status_with_pack"], c["reason_with_pack"])
    )
    return dict(changed)


def _panel_gates(mine: list[dict]) -> dict:
    cases = _case_level(mine)
    correct = [c for c in cases if c["expectation"] == KEY_CORRECT]
    alarms = {
        (r["corruption"], r["level"], r["seed"])
        for r in mine
        if r["expectation"] == KEY_CORRECT and r["v1_outcome"] in (WARNING, CONTRADICTION)
    }
    alarm_share = _share(len(alarms), len(correct))
    with_pack = _rates(cases, "status_with_pack", "outcome_with_pack")
    roles = len({r["rule"] for r in mine})
    return {
        "counted_cases": len(cases),
        "correct_key_cases": len(correct),
        "without_pack": _rates(cases, "status", "outcome"),
        "with_pack": with_pack,
        "pack_false_alarms": len(alarms),
        "pack_false_alarm_share": alarm_share,
        "G1_met": not with_pack["false_rejection"],
        "G2_met": (alarm_share or 0.0) <= G2_MAX_FALSE_ALARMS,
        "G3": "not applicable: one role matched" if roles < 2 else "evaluate",
        "verdict_changes": _verdict_changes(cases),
    }


def gates(rows: list[dict]) -> dict:
    return {
        panel: _panel_gates([r for r in rows if r["panel"] == panel and r["counted"]])
        for panel in sorted({r["panel"] for r in rows})
    }


# --- the promotion rule (section 5) -------------------------------------------

PROMOTION_CHECKS = ("P1_coverage", "P2_usable_rate", "P3_no_false_contradiction", "P4_detection")


def _coverage(rule: str, rate: NaturalRate, natural: list[dict]) -> dict:
    measured = [r for r in natural if r["rule"] == rule and r["v1_outcome"] != TOO_FEW]
    families = {r["family"] for r in measured}
    enough = len(measured) >= P1_PANELS and len(families) >= P1_FAMILIES
    return {
        "P1_coverage": enough and rate.n >= P1_UNITS,
        "P1_detail": f"{len(measured)} panel(s), {len(families)} family(ies), {rate.n} units",
    }


def _checks(rule: str, rate: NaturalRate, natural: list[dict], rows: list[dict]) -> dict:
    mine = [r for r in rows if r["rule"] == rule and r["counted"]]
    contradicted = [r["candidate_outcome"] == CONTRADICTION for r in mine]
    false_contra = sum(
        hit for hit, r in zip(contradicted, mine, strict=True) if r["expectation"] == KEY_CORRECT
    )
    shuffles = [
        hit for hit, r in zip(contradicted, mine, strict=True)
        if r["corruption"] == "within_period_shuffle"
    ]  # fmt: skip
    return {
        **_coverage(rule, rate, natural),
        "P2_usable_rate": rate.upper <= P2_MAX_UPPER,
        "P3_no_false_contradiction": false_contra == 0,
        "P3_false_contradictions": false_contra,
        "P4_detection": bool(shuffles) and all(shuffles),
        "P4_detail": f"{sum(shuffles)} of {len(shuffles)} shuffles",
    }


def promotion(natural: list[dict], candidate: dict[str, NaturalRate], rows: list[dict]) -> dict:
    out = {}
    for rule, rate in candidate.items():
        checks = _checks(rule, rate, natural, rows)
        out[rule] = {
            "candidate": dataclasses.asdict(rate),
            "contradiction_line": max(DEFAULT_KEY_POLICY.invariant_violation_rate, 2 * rate.upper),
            **checks,
            "promoted": all(checks[k] for k in PROMOTION_CHECKS),
        }
    return out


# --- suggestion (section 7) ---------------------------------------------------


def type_statistic(series: pd.Series, kind: str, registry_name: str = "") -> dict:
    """What each matching constant tests, on the same 500-value sample."""
    sample = _sample(series)
    if sample.empty:
        return {"values": 0}
    if kind == NUMBER:
        numeric = pd.api.types.is_numeric_dtype(sample) and not pd.api.types.is_bool_dtype(sample)
        return {"numeric_dtype": bool(numeric)}
    if kind == DATE:
        return {"date_share": float(parse_dates(sample).notna().mean()), "line": TYPE_SHARE}
    if kind == YEAR:
        return {"is_year": _is_year(sample), "year_range": list(YEAR_RANGE),
                "date_share": float(parse_dates(sample).notna().mean())}  # fmt: skip
    if kind == CATEGORY:
        distinct = int(sample.astype("string").str.strip().str.lower().nunique())
        return {"distinct": distinct, "line": MAX_CATEGORIES}
    if kind == CODE:
        codes = registry(registry_name)
        share = float(pd.Series([codes.matches(v) for v in sample.unique()]).mean())
        return {"code_share": share, "line": TYPE_SHARE}
    assert kind == IDENTIFIER
    return {"numeric_dtype": bool(pd.api.types.is_numeric_dtype(sample))}


def role_rows(name: str, df: pd.DataFrame, key, time_col) -> list[dict]:
    """Every role named like a column of this panel, whether it matched or not."""
    rows = []
    for pack in PACKS.values():
        matches = match_pack(df, pack, key, time_col)
        for role in pack.roles:
            named = [c for c in df.columns if named_like(c, role)]
            if not named:
                continue
            m = matches[role.name]
            for column in named:
                truth = ROLE_TRUTH.get((name, str(column), f"{pack.name}.{role.name}"))
                rows.append(
                    {
                        "panel": name,
                        "column": str(column),
                        "role": f"{pack.name}.{role.name}",
                        "kind": role.kind,
                        "matched": m.column == column,
                        "note": m.note,
                        "statistic": type_statistic(df[column], role.kind, role.registry),
                        "correct": None if truth is None else truth[0],
                        "judgement": "unjudged" if truth is None else truth[1],
                    }
                )
    return rows


def suggestion_rows(name: str, df: pd.DataFrame, key, time_col) -> list[dict]:
    rows = []
    for setting, k in (("key", list(key)), ("no_key", [])):
        for s in suggest_packs(df, k, time_col):
            rows.append(
                {
                    "panel": name,
                    "setting": setting,
                    "pack": s.pack,
                    "matched": s.matched,
                    "confident": s.confident,
                    "applicable": s.pack in APPLICABLE.get(name, set()),
                    "min_signature": PACKS[s.pack].min_signature,
                }
            )
    return rows


def recall_check(frames: dict, datasets: dict) -> dict:
    name, column, pack, role = RECALL_CHECK
    meta = datasets[name]
    try:
        match_pack(
            frames[name], PACKS[pack], meta["entity_key"], meta["time_column"], {role: column}
        )
        fits, why = True, ""
    except ValueError as error:
        fits, why = False, str(error)
    found = any(
        s.pack == pack
        for k in (list(meta["entity_key"]), list[str]())
        for s in suggest_packs(frames[name], k, meta["time_column"])
    )
    return {"panel": name, "column": column, "role": f"{pack}.{role}", "fits_when_mapped": fits,
            "why_not": why, "found_without_map": found}  # fmt: skip


def suggestion_summary(suggestions: list[dict], roles: list[dict], n_panels: int) -> dict:
    out: dict[str, Any] = {"panels": n_panels}
    for setting in ("key", "no_key"):
        mine = [s for s in suggestions if s["setting"] == setting]
        confident_wrong = {s["panel"] for s in mine if s["confident"] and not s["applicable"]}
        any_wrong = {s["panel"] for s in mine if not s["applicable"]}
        out[setting] = {
            "confident_mismatch_panels": sorted(confident_wrong),
            "confident_mismatch_rate": len(confident_wrong) / n_panels,
            "any_mismatch_panels": sorted(any_wrong),
            "any_mismatch_rate": len(any_wrong) / n_panels,
        }
    matched = [r for r in roles if r["matched"]]
    wrong = [r for r in matched if r["correct"] is False]
    unjudged = [r for r in matched if r["correct"] is None]
    share = len(wrong) / len(matched) if matched else 0.0
    confident_any = any(out[s]["confident_mismatch_panels"] for s in ("key", "no_key"))
    out.update(
        {
            "role_matches": len(matched),
            "role_mismatches": len(wrong),
            "role_unjudged": len(unjudged),
            "role_mismatch_rate": share,
            "frequent": confident_any or share > FREQUENT_ROLE_SHARE,
            "S1_met": not confident_any,
        }
    )
    return out


# --- status rules (section 8) ---------------------------------------------------


def status_decisions(natural: list[dict], promoted: dict, suggestion: dict) -> dict:
    measured_packs = {r["rule"].split(".")[0] for r in natural if r["v1_outcome"] != TOO_FEW}
    every = all(p in measured_packs for p in KEY_DEPENDENT_PACKS)
    return {
        "pack_suggestion": {
            "status": "development",
            "S1_met": suggestion["S1_met"],
            "retire_known_findings": suggestion["S1_met"],
            "capabilities": [f"api:paneldx.packs.{c}" for c in SUGGESTION_CAPABILITIES],
        },
        "domain_packs": {
            "packs_with_a_measured_rule": sorted(measured_packs),
            "status": "development" if every else "experimental",
        },
        "promoted_rules": sorted(r for r, p in promoted.items() if p["promoted"]),
    }


# --- output ---------------------------------------------------------------------


def write_csv(rows: list[dict], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: _cell(row[k]) for k in FIELDS})


def _cell(value: object) -> object:
    if isinstance(value, float):
        return "" if np.isnan(value) else f"{value:.6g}"
    return "" if value is None else value


def _pct(value: float | None) -> str:
    return "-" if value is None else f"{value:.1%}"


SUMMARY_HEAD = """# Domain packs: development evaluation results

Generated by `validation/harness/packs_eval.py` under
`validation/results/experiments/domain_packs/plan.json` (committed before the
run). Development and calibration panels only. Per-case rows:
`results.csv`; everything below and more: `run.json`.
"""


def _natural_lines(record: dict) -> list[str]:
    lines = ["## Natural rates under the correct key (plan section 4)", ""]
    lines += ["| Rule | Panel | Unit | n | k | rate | 95% upper | v1 outcome |"]
    lines += ["|---|---|---|---|---|---|---|---|"]
    for r in record["natural_rates"]:
        lines.append(
            f"| `{r['rule']}` | {r['panel']} | {r['unit']} | {r['checked']:,} | "
            f"{r['violations']:,} | {_pct(r['rate'])} | {_pct(r['upper'])} | {r['v1_outcome']} |"
        )
    for r in record["natural_rates"]:
        lines += ["", f"`{r['rule']}` on {r['panel']}: deviations of violating steps "
                  f"(age change less years elapsed, value: steps) {r['deviations']}; "
                  f"first violating entities {r['examples']}."]  # fmt: skip
    return lines


def _promotion_lines(record: dict) -> list[str]:
    lines = ["", "## Promotion rule (plan section 5)", ""]
    lines += ["| Rule | U | P1 coverage | P2 U<=0.25 | P3 no false contradiction | "
              "P4 detection | promoted |", "|---|---|---|---|---|---|---|"]  # fmt: skip
    for rule, p in record["promotion"].items():
        lines.append(
            f"| `{rule}` | {_pct(p['candidate']['upper'])} | {p['P1_coverage']} "
            f"({p['P1_detail']}) | {p['P2_usable_rate']} | {p['P3_no_false_contradiction']} "
            f"({p['P3_false_contradictions']}) | {p['P4_detection']} ({p['P4_detail']}) | "
            f"**{p['promoted']}** |"
        )
    return lines


def _detection_lines(record: dict) -> list[str]:
    lines = ["", "## Detection and false alarms (plan section 6)", ""]
    lines.append(
        "| Rule | Corruption | Expectation | counted / cases | v1 warning | "
        "candidate contradiction | median rate |"
    )
    lines.append("|---|---|---|---|---|---|---|")
    for d in record["detection"]:
        median = "-" if d["median_rate"] is None else f"{d['median_rate']:.2%}"
        lines.append(
            f"| `{d['rule']}` | {d['corruption']} | {d['expectation']} | {d['counted']} / "
            f"{d['cases']} | {d['v1_warning']} ({_pct(d['v1_warning_share'])}) | "
            f"{d['candidate_contradiction']} ({_pct(d['candidate_contradiction_share'])}) | "
            f"{median} |"
        )
    for panel, g in record["gates"].items():
        lines += ["", f"**{panel}**: {g['counted_cases']} counted cases, "
                  f"{g['correct_key_cases']} with a correct key. Pack false alarms "
                  f"{g['pack_false_alarms']} ({_pct(g['pack_false_alarm_share'])}); "
                  f"G1 {g['G1_met']}, G2 {g['G2_met']}, G3 {g['G3']}."]  # fmt: skip
        lines += [
            "",
            "| | inconclusive | unsafe acceptance | false rejection |",
            "|---|---|---|---|",
        ]
        for label, field in (("without pack", "without_pack"), ("with pack", "with_pack")):
            v = g[field]
            lines.append(
                f"| {label} | {_pct(v['inconclusive'])} | {_pct(v['unsafe_acceptance'])} | "
                f"{_pct(v['false_rejection'])} |"
            )
        lines += [
            "",
            "Verdicts the pack changed: "
            + (json.dumps(g["verdict_changes"]) if g["verdict_changes"] else "none")
            + ".",
        ]
    return lines


def _suggestion_lines(record: dict) -> list[str]:
    s = record["suggestion"]
    summary = s["summary"]
    lines = ["", "## Pack suggestion on every panel's columns (plan section 7)", ""]
    for setting in ("key", "no_key"):
        v = summary[setting]
        lines.append(
            f"- `{setting}`: confident mis-match on {len(v['confident_mismatch_panels'])} of "
            f"{summary['panels']} panels {v['confident_mismatch_panels']}; any suggestion of a "
            f"non-applicable pack on {len(v['any_mismatch_panels'])} {v['any_mismatch_panels']}."
        )
    lines.append(
        f"- Role matches: {summary['role_matches']}, wrong {summary['role_mismatches']} "
        f"({_pct(summary['role_mismatch_rate'])}), unjudged {summary['role_unjudged']}. "
        f"Frequent by the plan's rule: **{summary['frequent']}**. S1: **{summary['S1_met']}**."
    )
    lines += [
        "",
        "| Panel | Column | Role | matched | statistic | judgement |",
        "|---|---|---|---|---|---|",
    ]
    for r in s["roles"]:
        lines.append(
            f"| {r['panel']} | `{r['column']}` | `{r['role']}` | {r['matched']} | "
            f"{json.dumps(r['statistic'])} | {r['judgement']} |"
        )
    lines += ["", "Suggestions recorded (`AuditResult.pack_suggestions`):", ""]
    for x in s["suggestions"]:
        lines.append(f"- {x['panel']} ({x['setting']}): {x['pack']} {x['matched']}, "
                     f"confident {x['confident']}, applicable {x['applicable']}")  # fmt: skip
    lines += ["", f"Recall check: {json.dumps(s['recall_check'])}"]
    return lines


def summary_markdown(record: dict) -> str:
    status = record["status"]
    lines = [SUMMARY_HEAD]
    lines += _natural_lines(record) + _promotion_lines(record)
    lines += _detection_lines(record) + _suggestion_lines(record)
    lines += [
        "",
        "## Status decisions (plan section 8)",
        "",
        "```",
        json.dumps(status, indent=2),
        "```",
    ]
    lines += ["", f"Run: commit `{record['git_commit']}`, paneldx {record['paneldx']}, "
              f"packs sha256 `{record['packs_sha256']}`."]  # fmt: skip
    return "\n".join(lines) + "\n"


def load(datasets: list[dict], data_dir: Path) -> dict[str, pd.DataFrame]:
    return {d["id"]: load_panel(d, data_dir)[0] for d in datasets}


def evaluate(datasets: list[dict], frames: dict, plan: dict) -> tuple[dict, list[dict]]:
    by_id = {d["id"]: d for d in datasets}
    natural = natural_rates(by_id, frames)
    candidate = candidates(natural)
    rows = detection_rows(by_id, frames, plan, candidate)
    promoted = promotion(natural, candidate, rows)
    roles = [
        r
        for d in datasets
        for r in role_rows(d["id"], frames[d["id"]], d["entity_key"], d["time_column"])
    ]
    suggestions = [
        s
        for d in datasets
        for s in suggestion_rows(d["id"], frames[d["id"]], d["entity_key"], d["time_column"])
    ]
    suggestion = suggestion_summary(suggestions, roles, len(datasets))
    result = {
        "natural_rates": natural,
        "promotion": promoted,
        "detection": detection_table(rows),
        "gates": gates(rows),
        "suggestion": {
            "summary": suggestion,
            "suggestions": suggestions,
            "roles": roles,
            "recall_check": recall_check(frames, by_id),
            "constants": {
                "TYPE_SHARE": TYPE_SHARE,
                "MAX_CATEGORIES": MAX_CATEGORIES,
                "YEAR_RANGE": list(YEAR_RANGE),
                "min_signature": {p.name: p.min_signature for p in PACKS.values()},
            },  # fmt: skip
        },
        "status": status_decisions(natural, promoted, suggestion),
    }
    return result, rows


def run_record(datasets: list[dict], result: dict, started: str) -> dict:
    files = ["validation/harness/corruptions.py", "validation/harness/packs_eval.py"]
    return {
        "experiment": "domain_packs",
        "plan": "validation/results/experiments/domain_packs/plan.json",
        "started": started,
        "finished": datetime.now(UTC).isoformat(timespec="seconds"),
        "git_commit": git_commit(),
        "paneldx": __version__,
        "python": platform.python_version(),
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "packs_sha256": packs_sha256(),
        "code_sha256": {f: file_sha256(f) for f in files},
        "data_sha256": {d["id"]: d["sha256"] for d in datasets},
        **result,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args(argv)
    started = datetime.now(UTC).isoformat(timespec="seconds")
    plan = json.loads(PLAN.read_text(encoding="utf-8"))
    check_frozen(plan)
    datasets = panels(json.loads(MANIFEST.read_text(encoding="utf-8")), plan)
    result, rows = evaluate(datasets, load(datasets, args.data_dir), plan)
    args.out.mkdir(parents=True, exist_ok=True)
    write_csv(rows, args.out / "results.csv")
    record = run_record(datasets, result, started)
    (args.out / "run.json").write_text(json.dumps(record, indent=2, default=str) + "\n")
    (args.out / "summary.md").write_text(summary_markdown(record), encoding="utf-8")
    print(json.dumps({k: result[k] for k in ("promotion", "gates", "status")}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
