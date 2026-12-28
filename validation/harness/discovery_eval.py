"""Key discovery on development panels: does `discover_keys` find the key?

    python -m validation.harness.discovery_eval --data-dir tests/validation/data

Runs the plan in validation/results/experiments/discovery/plan.json (v1),
committed before this file was run: every `development` panel of the manifest
as the benchmark harness reads it, synthetic panels from tests/factories.py
with a known single or compound key, and the same panels with the key removed,
each at max_columns 1 and 2. Writes results.csv, summary.md and run.json.

Plan v2 (plan_v2.json) adds the `calibration` panels as a confirmation set:

    python -m validation.harness.discovery_eval --roles development calibration \
        --plan plan_v2.json --out validation/results/experiments/discovery/v2

D1-D4 are read separately for each role. Only `development` and `calibration`
can be named; any other role is refused before a file is opened.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import platform
import subprocess
import time
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from statistics import median
from typing import Any

import numpy as np
import pandas as pd

from paneldx import DEFAULT_KEY_POLICY, KeyReport, discover_keys
from paneldx import __version__ as paneldx_version
from paneldx.keys import _qualifying_entities, _too_small_to_search
from validation.harness.cases import load_panel
from validation.harness.metrics import wilson_interval
from validation.manifest import ROOT, load_manifest, sha256_file

OUT = ROOT / "validation" / "results" / "experiments" / "discovery"
KEYS_PY = ROOT / "paneldx" / "keys.py"
HARNESS = Path(__file__).resolve()
ROLE = "development"
ALLOWED_ROLES = ("development", "calibration")
AUDIT_PY = ROOT / "paneldx" / "audit.py"
MAX_COLUMNS = (1, 2)
DEFAULT_MAX_COLUMNS = 2
TOP_K = 3
SEEDS = (0, 1, 2, 3, 4)
SLOW_SECONDS = 60.0
PASS = "pass"


@dataclass
class Frame:
    """One panel as discovery sees it, with the documented key kept aside."""

    panel: str
    source: str
    generator: str
    seed: int | None
    variant: str
    key: tuple[str, ...]
    time_column: str
    df: pd.DataFrame
    truth: np.ndarray
    eligible: bool
    data_sha256: str = ""


@dataclass
class Row:
    panel: str
    source: str
    generator: str
    seed: int | None
    variant: str
    documented_key: str
    time_column: str
    max_columns: int
    eligible: bool
    n_rows: int
    n_columns: int
    n_candidates: int
    n_rejections: int
    runtime_seconds: float
    rank1: str
    rank2: str
    rank3: str
    rank1_status: str
    rank1_same_partition: bool | None
    documented_rank: int | None
    documented_status: str
    top1: bool | None
    top3: bool | None
    equivalent_partition: bool | None
    top1_supported: bool | None
    wrong_pass_rank1: bool | None
    refuses: bool | None
    alias: bool | None
    false_discovery: bool | None
    pass_candidates: str
    false_discovery_detail: str
    # What `audit` would report when the search returns nothing (plan v2).
    empty_search_finding: str = ""


# --- building the frames -------------------------------------------------------


def _truth(df: pd.DataFrame, key: Iterable[str]) -> np.ndarray:
    """Documented entity codes per row, -1 where the key is incomplete."""
    cols = list(key)
    codes = df.groupby(cols, sort=False, dropna=False).ngroup().to_numpy().copy()
    codes[~df[cols].notna().all(axis=1).to_numpy()] = -1
    return codes


def _eligible(df: pd.DataFrame, key: tuple[str, ...], time_column: str) -> bool:
    return _qualifying_entities(df, key, time_column, DEFAULT_KEY_POLICY) is not None


def _variants(
    panel: str,
    source: str,
    generator: str,
    seed: int | None,
    df: pd.DataFrame,
    key: tuple[str, ...],
    time_column: str,
    digest: str = "",
) -> list[Frame]:
    """The panel with its key, without it, and for a compound key without its finer part."""
    truth = _truth(df, key)
    eligible = _eligible(df, key, time_column)

    def frame(variant: str, dropped: list[str]) -> Frame:
        return Frame(
            panel=panel,
            source=source,
            generator=generator,
            seed=seed,
            variant=variant,
            key=key,
            time_column=time_column,
            df=df.drop(columns=dropped),
            truth=truth,
            eligible=eligible,
            data_sha256=digest,
        )

    out = [frame("present", []), frame("absent", list(key))]
    if len(key) > 1:
        out.append(frame("partial", [key[-1]]))
    return out


def panel_frames(data_dir: Path, roles: tuple[str, ...] = (ROLE,)) -> list[Frame]:
    refused = sorted(set(roles) - set(ALLOWED_ROLES))
    if refused:
        raise SystemExit(f"refusing to open role(s) {refused}: only {ALLOWED_ROLES} may be named")
    manifest = load_manifest()
    frames: list[Frame] = []
    for dataset in manifest["datasets"]:
        role = dataset["role"]
        if role not in roles:
            continue
        df, digest = load_panel(dataset, data_dir)
        key = tuple(dataset["entity_key"])
        frames += _variants(
            dataset["id"], role, dataset["id"], None, df, key, dataset["time_column"], digest
        )
    return frames


def _single(seed: int, n_entities: int, n_periods: int) -> pd.DataFrame:
    from tests.factories import make_panel

    panel: pd.DataFrame = make_panel(n_entities=n_entities, n_periods=n_periods, seed=seed)
    return panel


def _compound_mod(seed: int) -> pd.DataFrame:
    df = _single(seed, 150, 4)
    df.insert(0, "local_id", df["uid"] // 3)
    df.insert(0, "site", df["uid"] % 3)
    return df.drop(columns=["uid"])


def _compound_region(seed: int) -> pd.DataFrame:
    df = _single(seed, 250, 4)
    df["local_no"] = df.groupby("region")["uid"].rank(method="dense").astype(int)
    return df.drop(columns=["uid"])


SYNTHETIC: dict[str, tuple[Callable[[int], pd.DataFrame], tuple[str, ...]]] = {
    "syn_single": (lambda s: _single(s, 250, 4), ("uid",)),
    "syn_single_long": (lambda s: _single(s, 60, 10), ("uid",)),
    "syn_compound_mod": (_compound_mod, ("site", "local_id")),
    "syn_compound_region": (_compound_region, ("region", "local_no")),
}


def synthetic_frames() -> list[Frame]:
    frames: list[Frame] = []
    for generator, (build, key) in SYNTHETIC.items():
        for seed in SEEDS:
            df = build(seed)
            name = f"{generator}_s{seed}"
            frames += _variants(name, "synthetic", generator, seed, df, key, "period")
    return frames


# --- scoring one run -------------------------------------------------------------


def same_partition(df: pd.DataFrame, columns: Iterable[str], truth: np.ndarray) -> bool:
    """Whether the columns split the rows into exactly the documented entities."""
    cols = list(columns)
    mask = df[cols].notna().all(axis=1).to_numpy() & (truth >= 0)
    if not mask.any():
        return False
    candidate = df.loc[mask, cols].groupby(cols, sort=False).ngroup().to_numpy()
    pairs = pd.DataFrame({"c": candidate, "t": truth[mask]}).drop_duplicates()
    return bool(pairs["c"].is_unique and pairs["t"].is_unique)


def _name(key: Iterable[str]) -> str:
    return "+".join(key)


def _describe(report: KeyReport) -> str:
    return (
        f"{_name(report.key)}:{report.status}/{report.reason}"
        f"/n={report.n_entities}/ev={report.evidence_frac:.2f}"
    )


def _documented_rank(reports: list[KeyReport], key: tuple[str, ...]) -> int | None:
    for rank, report in enumerate(reports, start=1):
        if set(report.key) == set(key):
            return rank
    return None


def _passes(frame: Frame, reports: list[KeyReport]) -> list[tuple[KeyReport, bool]]:
    return [(r, same_partition(frame.df, r.key, frame.truth)) for r in reports if r.status == PASS]


def _present_scores(frame: Frame, reports: list[KeyReport]) -> dict[str, Any]:
    rank = _documented_rank(reports, frame.key)
    first = reports[0] if reports else None
    first_same = same_partition(frame.df, first.key, frame.truth) if first else False
    return {
        "top1": rank == 1,
        "top3": rank is not None and rank <= TOP_K,
        "equivalent_partition": first_same,
        "top1_supported": rank == 1 and first is not None and first.status == PASS,
        "wrong_pass_rank1": first is not None and first.status == PASS and not first_same,
    }


def _absent_scores(passes: list[tuple[KeyReport, bool]]) -> dict[str, Any]:
    wrong = [r for r, same in passes if not same]
    return {
        "refuses": not passes,
        "alias": bool(passes) and not wrong,
        "false_discovery": bool(wrong),
        "false_discovery_detail": "; ".join(_describe(r) for r in wrong),
    }


def _empty_search_finding(frame: Frame, max_columns: int) -> str:
    """The finding `audit` gives when discovery returns nothing."""
    policy = DEFAULT_KEY_POLICY
    if len(frame.df) < policy.minimum_entities * policy.minimum_periods_per_entity:
        return "discovery_inconclusive"
    closest = _too_small_to_search(frame.df, frame.time_column, max_columns=max_columns)
    return "discovery_inconclusive" if closest else "key_missing"


def run_one(frame: Frame, max_columns: int) -> Row:
    rejections: list[tuple[tuple[str, ...], str]] = []
    started = time.perf_counter()
    reports = discover_keys(
        frame.df,
        frame.time_column,
        max_columns=max_columns,
        top_k=10**9,
        rejections=rejections,
    )
    runtime = time.perf_counter() - started
    top = [_describe(r) for r in reports[:TOP_K]] + ["", "", ""]
    rank = _documented_rank(reports, frame.key)
    passes = _passes(frame, reports)
    blank: dict[str, Any] = dict.fromkeys(
        ["top1", "top3", "equivalent_partition", "top1_supported", "wrong_pass_rank1"]
    )
    blank.update(dict.fromkeys(["refuses", "alias", "false_discovery"]))
    blank["false_discovery_detail"] = ""
    scores = (
        _present_scores(frame, reports) if frame.variant == "present" else _absent_scores(passes)
    )
    blank.update(scores)
    return Row(
        panel=frame.panel,
        source=frame.source,
        generator=frame.generator,
        seed=frame.seed,
        variant=frame.variant,
        documented_key=_name(frame.key),
        time_column=frame.time_column,
        max_columns=max_columns,
        eligible=frame.eligible,
        n_rows=len(frame.df),
        n_columns=frame.df.shape[1],
        n_candidates=len(reports),
        n_rejections=len(rejections),
        runtime_seconds=round(runtime, 3),
        rank1=top[0],
        rank2=top[1],
        rank3=top[2],
        rank1_status=reports[0].status if reports else "",
        rank1_same_partition=(
            same_partition(frame.df, reports[0].key, frame.truth) if reports else None
        ),
        documented_rank=rank,
        documented_status=reports[rank - 1].status if rank else "",
        pass_candidates="; ".join(
            f"{_name(r.key)}[{'same' if same else 'other'}]" for r, same in passes
        ),
        empty_search_finding=(
            _empty_search_finding(frame, max_columns)
            if not reports and frame.variant == "present"
            else ""
        ),
        **blank,
    )


# --- summarising ------------------------------------------------------------------


def _count(rows: list[Row], metric: str) -> dict[str, Any]:
    hits = sum(bool(getattr(r, metric)) for r in rows)
    interval = wilson_interval(hits, len(rows))
    return {"successes": hits, "n": len(rows), "low": interval["low"], "high": interval["high"]}


def _select(rows: list[Row], **where: Any) -> list[Row]:
    return [r for r in rows if all(getattr(r, k) == v for k, v in where.items())]


def _development_block(rows: list[Row], max_columns: int, role: str = ROLE) -> dict[str, Any]:
    present = _select(rows, source=role, variant="present", max_columns=max_columns)
    eligible = [r for r in present if r.eligible]
    absent = _select(rows, source=role, variant="absent", max_columns=max_columns)
    present_metrics = ["top1", "top3", "equivalent_partition", "top1_supported", "wrong_pass_rank1"]
    return {
        "eligible_panels": [r.panel for r in eligible],
        "all_panels": {m: _count(present, m) for m in present_metrics},
        "eligible": {m: _count(eligible, m) for m in present_metrics},
        "key_absent": {m: _count(absent, m) for m in ("refuses", "alias", "false_discovery")},
    }


def _synthetic_block(rows: list[Row], max_columns: int) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for generator in SYNTHETIC:
        mine = _select(rows, generator=generator, max_columns=max_columns)
        present = [r for r in mine if r.variant == "present"]
        entry = {
            m: _count(present, m)
            for m in ("top1", "top3", "equivalent_partition", "wrong_pass_rank1")
        }
        for variant in ("absent", "partial"):
            some = [r for r in mine if r.variant == variant]
            if some:
                entry[variant] = {
                    m: _count(some, m) for m in ("refuses", "alias", "false_discovery")
                }
        out[generator] = entry
    return out


def _d1(rows: list[Row], role: str = ROLE) -> bool:
    """Top-1 recovery on every eligible panel of the role at the default."""
    dev2 = _select(rows, source=role, variant="present", max_columns=DEFAULT_MAX_COLUMNS)
    eligible = [r for r in dev2 if r.eligible]
    return bool(eligible) and all(r.top1 for r in eligible)


def _d4(rows: list[Row]) -> bool:
    """Top-1 on every synthetic panel at the default, and on single keys at 1."""
    syn2 = _select(rows, source="synthetic", variant="present", max_columns=DEFAULT_MAX_COLUMNS)
    syn1 = _select(rows, source="synthetic", variant="present", max_columns=1)
    single = [r for r in syn1 if "+" not in r.documented_key]
    return all(r.top1 for r in syn2 + single)


def decide(rows: list[Row], role: str = ROLE) -> dict[str, Any]:
    """The plan's decision rule for one role's panels and the synthetic ones."""
    rows = [r for r in rows if r.source in (role, "synthetic")]
    checks = {
        "D1": _d1(rows, role),
        "D2": not any(r.false_discovery for r in rows if r.variant in ("absent", "partial")),
        "D3": not any(r.wrong_pass_rank1 for r in rows if r.variant == "present"),
        "D4": _d4(rows),
    }
    if all(checks.values()):
        outcome = "keep_on_by_default"
    elif not (checks["D2"] and checks["D3"]):
        outcome = "recommend_opt_in"
    else:
        outcome = "recommend_warning"
    return {"checks": checks, "outcome": outcome}


def _runtime(rows: list[Row]) -> dict[str, Any]:
    dev = [
        r
        for r in _select(rows, max_columns=DEFAULT_MAX_COLUMNS, variant="present")
        if r.source != "synthetic"
    ]
    times = [r.runtime_seconds for r in rows if r.source != "synthetic"]
    syn = [r.runtime_seconds for r in _select(rows, source="synthetic")]
    return {
        "panels_default_seconds": {r.panel: r.runtime_seconds for r in dev},
        "panels_all_runs": {"median": median(times), "max": max(times)},
        "synthetic_all_runs": {"median": median(syn), "max": max(syn)},
        "slow_panels": [r.panel for r in dev if r.runtime_seconds > SLOW_SECONDS],
    }


def _roles(rows: list[Row]) -> list[str]:
    return [role for role in ALLOWED_ROLES if any(r.source == role for r in rows)]


def deciding_role(rows: list[Row]) -> str:
    """The set whose result decides: calibration when it was run (plan v2)."""
    return "calibration" if "calibration" in _roles(rows) else ROLE


def summarise(rows: list[Row]) -> dict[str, Any]:
    by_role = {
        role: {
            **{f"max_columns_{m}": _development_block(rows, m, role) for m in MAX_COLUMNS},
            "decision": decide(rows, role),
        }
        for role in _roles(rows)
    }
    return {
        "roles": _roles(rows),
        "by_role": by_role,
        "synthetic": {f"max_columns_{m}": _synthetic_block(rows, m) for m in MAX_COLUMNS},
        "runtime": _runtime(rows),
        "deciding_role": deciding_role(rows),
        "decision": by_role[deciding_role(rows)]["decision"],
    }


# --- writing -------------------------------------------------------------------


def _frac(c: dict[str, Any]) -> str:
    if not c["n"]:
        return "-"
    return f"{c['successes']}/{c['n']} [{c['low']:.2f}, {c['high']:.2f}]"


def _yn(value: bool | None) -> str:
    return "-" if value is None else ("yes" if value else "no")


def _panel_table(rows: list[Row], role: str) -> list[str]:
    lines = [
        "| Panel | Variant | max_columns | Eligible | Rank 1 | Documented rank | top-1 | top-3 "
        "| Same partition at 1 | Refuses | False discovery | Empty search | Seconds |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in _select(rows, source=role):
        lines.append(
            f"| {r.panel} | {r.variant} | {r.max_columns} | {_yn(r.eligible)} | "
            f"{r.rank1 or '(none)'} | {r.documented_rank or '-'} | {_yn(r.top1)} | "
            f"{_yn(r.top3)} | {_yn(r.rank1_same_partition)} | {_yn(r.refuses)} | "
            f"{_yn(r.false_discovery)} | {r.empty_search_finding or '-'} | "
            f"{r.runtime_seconds:.1f} |"
        )
    return lines


def _synthetic_table(summary: dict[str, Any]) -> list[str]:
    lines = [
        "| Generator | max_columns | top-1 | top-3 | Wrong pass at 1 | Absent: refuses "
        "| Absent: false | Partial: refuses | Partial: false |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for m in MAX_COLUMNS:
        for gen, e in summary["synthetic"][f"max_columns_{m}"].items():
            part, absent = e.get("partial"), e.get("absent")
            lines.append(
                f"| {gen} | {m} | {_frac(e['top1'])} | {_frac(e['top3'])} | "
                f"{_frac(e['wrong_pass_rank1'])} | "
                f"{_frac(absent['refuses']) if absent else '-'} | "
                f"{_frac(absent['false_discovery']) if absent else '-'} | "
                f"{_frac(part['refuses']) if part else '-'} | "
                f"{_frac(part['false_discovery']) if part else '-'} |"
            )
    return lines


def _role_lines(summary: dict[str, Any], role: str) -> list[str]:
    block_by_m = summary["by_role"][role]
    decision = block_by_m["decision"]
    checks = ", ".join(f"{k} {'met' if v else 'NOT met'}" for k, v in decision["checks"].items())
    lines = [f"D1-D4 on {role} with the synthetic panels: {checks}.", ""]
    for m in MAX_COLUMNS:
        block = block_by_m[f"max_columns_{m}"]
        a, e, k = block["all_panels"], block["eligible"], block["key_absent"]
        lines += [
            f"**max_columns={m}.** Eligible: {', '.join(block['eligible_panels']) or 'none'}.",
            "",
            f"- top-1 recovery: {_frac(e['top1'])} eligible, {_frac(a['top1'])} all",
            f"- top-3 recovery: {_frac(e['top3'])} eligible, {_frac(a['top3'])} all",
            f"- equivalent-partition recovery: {_frac(e['equivalent_partition'])} eligible, "
            f"{_frac(a['equivalent_partition'])} all",
            f"- top-1 supported (`pass`): {_frac(e['top1_supported'])} eligible, "
            f"{_frac(a['top1_supported'])} all",
            f"- wrong pass at rank 1: {_frac(a['wrong_pass_rank1'])} all",
            f"- key absent, refuses: {_frac(k['refuses'])}; alias: {_frac(k['alias'])}; "
            f"false discovery: {_frac(k['false_discovery'])}",
            "",
        ]
    return lines


def _false_lines(rows: list[Row]) -> list[str]:
    wrong = [r for r in rows if r.false_discovery or r.wrong_pass_rank1]
    if not wrong:
        return ["None."]
    return [
        f"- {r.panel} ({r.source}, {r.variant}, max_columns={r.max_columns}): "
        f"{r.false_discovery_detail or r.rank1}"
        for r in wrong
    ]


def _runtime_lines(runtime: dict[str, Any]) -> list[str]:
    return [
        "Seconds per `discover_keys` call at max_columns=2, key present: "
        + ", ".join(f"{p} {s:.1f}" for p, s in runtime["panels_default_seconds"].items())
        + f". All real-panel runs: median {runtime['panels_all_runs']['median']:.1f} s, "
        f"max {runtime['panels_all_runs']['max']:.1f} s. Synthetic: median "
        f"{runtime['synthetic_all_runs']['median']:.2f} s, max "
        f"{runtime['synthetic_all_runs']['max']:.2f} s. Over {SLOW_SECONDS:.0f} s: "
        f"{', '.join(runtime['slow_panels']) or 'none'}.",
        "",
    ]


def summary_markdown(rows: list[Row], summary: dict[str, Any], plan: str) -> str:
    decision = summary["decision"]
    lines = [
        "# Key discovery: results",
        "",
        f"Generated by `validation/harness/discovery_eval.py` under `{plan}` (committed "
        "before the run). Counts are over panels, with Wilson 95% intervals; each "
        "real panel is its own family. Synthetic counts are over five seeds of one "
        "generator and are not pooled with the real panels.",
        "",
        "## Decision rule",
        "",
        f"Decided on **{summary['deciding_role']}**. Outcome: **{decision['outcome']}**.",
        "",
    ]
    for role in summary["roles"]:
        lines += [
            f"## {role.capitalize()} panels",
            "",
            *_role_lines(summary, role),
            *_panel_table(rows, role),
            "",
        ]
    lines += [
        "Rank-1 entries read `columns:status/reason/n=entities/ev=evidence share`. "
        "`Empty search` is the finding `audit` gives when discovery returns nothing.",
        "",
        "## Synthetic panels",
        "",
        *_synthetic_table(summary),
        "",
        "## Wrong keys reported `pass`",
        "",
        *_false_lines(rows),
        "",
        "## Runtime",
        "",
        *_runtime_lines(summary["runtime"]),
    ]
    return "\n".join(lines)


def _git_head() -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True
        )
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    return out.stdout.strip()


def run_record(frames: list[Frame], started: str, finished: str, plan: str) -> dict[str, Any]:
    policy = DEFAULT_KEY_POLICY
    roles = sorted({f.source for f in frames if f.source != "synthetic"})
    return {
        "experiment": "key_discovery",
        "plan": f"validation/results/experiments/discovery/{plan}",
        "started": started,
        "finished": finished,
        "git_head": _git_head(),
        "paneldx_version": paneldx_version,
        "python": platform.python_version(),
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "platform": platform.platform(),
        "keys_py_sha256": sha256_file(KEYS_PY),
        "audit_py_sha256": sha256_file(AUDIT_PY),
        "harness_sha256": hashlib.sha256(HARNESS.read_bytes()).hexdigest(),
        "plan_sha256": sha256_file(OUT / plan),
        "call": {
            "max_columns": list(MAX_COLUMNS),
            "top_k_read": TOP_K,
            "n_shuffles": 2,
            "random_state": 0,
            "policy": {
                "minimum_entities": policy.minimum_entities,
                "minimum_periods_per_entity": policy.minimum_periods_per_entity,
                "duplicate_cell_rate": policy.duplicate_cell_rate,
            },
        },
        "roles_opened": roles,
        "data_sha256": {
            f.panel: f.data_sha256
            for f in frames
            if f.source != "synthetic" and f.variant == "present"
        },
        "synthetic_seeds": list(SEEDS),
        "n_runs": len(frames) * len(MAX_COLUMNS),
    }


def write_rows(out: Path, rows: list[Row]) -> None:
    out.mkdir(parents=True, exist_ok=True)
    fields = list(asdict(rows[0]))
    with (out / "results.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(asdict(r) for r in rows)


def write(
    out: Path, rows: list[Row], summary: dict[str, Any], record: dict[str, Any], plan: str
) -> None:
    (out / "summary.md").write_text(summary_markdown(rows, summary, plan), encoding="utf-8")
    record["summary"] = summary
    (out / "run.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data-dir", type=Path, default=ROOT / "tests" / "validation" / "data")
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--roles", nargs="+", default=[ROLE], choices=ALLOWED_ROLES)
    parser.add_argument("--plan", default="plan.json", help="plan file in the discovery folder")
    args = parser.parse_args(argv)

    started = datetime.now(UTC).isoformat(timespec="seconds")
    frames = panel_frames(args.data_dir, tuple(args.roles)) + synthetic_frames()
    rows = []
    for frame in frames:
        for max_columns in MAX_COLUMNS:
            row = run_one(frame, max_columns)
            print(
                f"{row.panel:28} {row.variant:8} M={max_columns} {row.runtime_seconds:7.1f}s "
                f"rank1={row.rank1 or '(none)'}",
                flush=True,
            )
            rows.append(row)
    finished = datetime.now(UTC).isoformat(timespec="seconds")
    write_rows(args.out, rows)
    summary = summarise(rows)
    write(args.out, rows, summary, run_record(frames, started, finished, args.plan), args.plan)
    print(json.dumps(summary["decision"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
