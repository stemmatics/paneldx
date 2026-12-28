"""Compare a benchmark run against a saved baseline run.

    python -m validation.harness.comparison

Writes comparison.md, comparison.json and comparison_changes.csv.gz to the
current run's directory. Refuses to proceed unless both runs cover the same
cases, because a table across two different case sets is not a comparison.

`--on-shared-cases` is the exception, for when the manifest has grown between
the runs: both sides are restricted to the cases they have in common, and the
document says how many were set aside and which panels are new. What it must
never do is quietly average over different panels.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import sys
from collections import Counter
from pathlib import Path

from validation.harness.cases import CASES_FILE
from validation.harness.metrics import is_unsafe
from validation.manifest import ROOT

RESULTS = ROOT / "validation" / "results" / "development"
BASELINE = RESULTS / "v0.4.0"
CURRENT = RESULTS / "current"
CHANGES_FILE = "comparison_changes.csv.gz"

KEY_FIELDS = ("dataset_id", "corruption", "level", "seed")


def load_cases(directory: Path) -> dict[tuple, dict]:
    path = directory / CASES_FILE
    if not path.exists():
        raise SystemExit(f"no {CASES_FILE} in {directory}")
    with gzip.open(path, "rt", newline="") as handle:
        return {tuple(row[f] for f in KEY_FIELDS): row for row in csv.DictReader(handle)}


def counts(rows, predicate) -> int:
    return sum(1 for row in rows if predicate(row))


def measure(cases: dict[tuple, dict]) -> dict:
    rows = list(cases.values())
    correct = [r for r in rows if r["expectation"] == "key_correct"]
    broken = [r for r in rows if r["expectation"] == "broken_key"]
    structural = [r for r in rows if r["expectation"] == "structural"]
    documented = [r for r in rows if r["corruption"] == "none"]
    runtimes = sorted(float(r["runtime_seconds"]) for r in rows)
    return {
        "documented_keys_failed": counts(documented, lambda r: r["status"] == "fail"),
        "documented_keys_inconclusive": counts(documented, lambda r: r["status"] == "inconclusive"),
        "documented_keys": len(documented),
        "correct_keys_failed": counts(correct, lambda r: r["status"] == "fail"),
        "correct_keys": len(correct),
        # Three acceptances, named apart (metrics.PASS_OR_WARN): what an exit
        # code lets through, the reason-aware headline, and `pass` alone.
        "corrupted_pass_or_warn": counts(broken, lambda r: r["status"] in ("pass", "warn")),
        "corrupted_unsafe": counts(broken, lambda r: is_unsafe(r["status"], r.get("reason"))),
        "corrupted_passed": counts(broken, lambda r: r["status"] == "pass"),
        "corrupted_stopped": counts(broken, lambda r: r["status"] in ("fail", "inconclusive")),
        "corrupted": len(broken),
        "contradictions_detected": counts(structural, lambda r: r["status"] == "fail"),
        "contradictions": len(structural),
        "median_runtime_seconds": runtimes[len(runtimes) // 2] if runtimes else None,
        "status_mix": dict(Counter(r["status"] for r in rows)),
    }


def changed_verdicts(before: dict, after: dict) -> list[dict]:
    out = []
    for identity, old in before.items():
        new = after.get(identity)
        same = new is not None and (old["status"], old.get("reason")) == (
            new["status"],
            new.get("reason"),
        )
        if new is None or same:
            continue
        out.append(
            {
                "dataset_id": old["dataset_id"],
                "corruption": old["corruption"],
                "level": old["level"],
                "seed": old["seed"],
                "expectation": old["expectation"],
                "from": old["status"],
                "to": new["status"],
                "from_reason": old.get("reason"),
                "reason": new["reason"],
            }
        )
    return out


ROW = "| {measure} | {before} | {after} |"


def table(before: dict, after: dict, labels: tuple[str, str]) -> str:
    rows = [
        ("Correct keys failed", "correct_keys_failed", "correct_keys"),
        ("Documented keys failed", "documented_keys_failed", "documented_keys"),
        ("Documented keys inconclusive", "documented_keys_inconclusive", "documented_keys"),
        (
            "Corrupted keys let through by exit code (pass/warn)",
            "corrupted_pass_or_warn",
            "corrupted",
        ),
        (
            "Corrupted keys unsafely accepted (pass, or warn naming no damage)",
            "corrupted_unsafe",
            "corrupted",
        ),
        ("Corrupted keys passed (pass only)", "corrupted_passed", "corrupted"),
        ("Corrupted keys stopped (fail/inconclusive)", "corrupted_stopped", "corrupted"),
        ("Contradictions detected", "contradictions_detected", "contradictions"),
    ]
    lines = [f"| Measure | {labels[0]} | {labels[1]} |", "|---|---:|---:|"]
    for label, field, total in rows:
        lines.append(
            ROW.format(
                measure=label,
                before=f"{before[field]} of {before[total]}",
                after=f"{after[field]} of {after[total]}",
            )
        )
    lines.append(
        ROW.format(
            measure="Median runtime (s)",
            before=f"{before['median_runtime_seconds']:.4f}",
            after=f"{after['median_runtime_seconds']:.4f}",
        )
    )
    return "\n".join(lines)


def _scope(cases, set_aside: dict, labels: tuple[str, str]) -> str:
    """What was compared, and what was not."""
    if not set_aside["baseline_only"] and not set_aside["current_only"]:
        return (
            f"Both runs cover the same {len(cases):,} cases on the same panels, under "
            f"the profile and seeds recorded in `environment.json`."
        )
    new = ", ".join(f"`{panel}`" for panel in set_aside["panels_only_in_current"])
    return (
        f"**Compared on the {len(cases):,} cases the two runs share.** The manifest "
        f"grew between them: {set_aside['current_only']:,} cases exist only in "
        f"{labels[1]} and {set_aside['baseline_only']:,} only in {labels[0]}, and "
        f"those are set aside rather than averaged into either column. Panels new "
        f"in {labels[1]}: {new or 'none'}. Their verdicts are in that run's own "
        f"summary, not in this table."
    )


def _document(
    cases, before, after, changes, moves, baseline_env, current_env, labels, set_aside
) -> str:
    """The human-readable comparison."""
    moved = "\n".join(f"| `{move}` | {n:,} |" for move, n in moves.most_common())
    return f"""# {labels[0]} against {labels[1]}

Generated by `validation/harness/comparison.py`; do not edit by hand.

{_scope(cases, set_aside, labels)} Every panel is development or
calibration data, and both runs used `n_shuffles = {current_env["n_shuffles"]}`,
so this table describes a change in behaviour rather than an accuracy result.

- baseline: paneldx {baseline_env["paneldx_version"]}, profile {baseline_env["profile"]}
- current: paneldx {current_env["paneldx_version"]}, profile {current_env["profile"]}

{table(before, after, labels)}

## What moved

{len(changes):,} of {len(cases):,} verdicts changed.

| Change | Cases |
|---|---:|
{moved}

Every change is recorded case by case in `{CHANGES_FILE}`, with the reason code
attached to it.
"""


def _aligned(before: dict, after: dict, on_shared: bool) -> tuple[dict, dict, dict]:
    """Both runs restricted to what they share, and a record of what they did not.

    Refuses by default. Two runs over different panels averaged into one table
    would read as a change in behaviour when it is a change in the data.
    """
    only_before = set(before) - set(after)
    only_after = set(after) - set(before)
    if only_before or only_after:
        if not on_shared:
            raise SystemExit(
                "the two runs do not cover the same cases "
                f"({len(only_before)} only in the baseline, {len(only_after)} only in "
                "the current run); a comparison across different case sets would not "
                "be one. Pass --on-shared-cases to compare what they share."
            )
        shared = set(before) & set(after)
        before = {k: v for k, v in before.items() if k in shared}
        after = {k: v for k, v in after.items() if k in shared}
    return (
        before,
        after,
        {
            "baseline_only": len(only_before),
            "current_only": len(only_after),
            "panels_only_in_current": sorted(
                {k[0] for k in only_after} - {k[0] for k in only_before}
            ),
        },
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--baseline", type=Path, default=BASELINE)
    parser.add_argument("--current", type=Path, default=CURRENT)
    parser.add_argument(
        "--on-shared-cases",
        action="store_true",
        help="compare the cases the two runs have in common, naming what was set "
        "aside; for when the manifest grew between them",
    )
    parser.add_argument("--out", type=Path, default=None, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    before_cases, after_cases, set_aside = _aligned(
        load_cases(args.baseline), load_cases(args.current), args.on_shared_cases
    )
    labels = (args.baseline.name, args.current.name)
    before, after = measure(before_cases), measure(after_cases)
    changes = changed_verdicts(before_cases, after_cases)
    moves = Counter(f"{c['from']} -> {c['to']}" for c in changes)

    baseline_env = json.loads((args.baseline / "environment.json").read_text())
    current_env = json.loads((args.current / "environment.json").read_text())

    document = _document(
        before_cases, before, after, changes, moves, baseline_env, current_env, labels, set_aside
    )
    out = args.out or args.current
    (out / "comparison.md").write_text(document)
    (out / "comparison.json").write_text(
        json.dumps(
            {
                "baseline": {"environment": baseline_env, "measures": before},
                "current": {"environment": current_env, "measures": after},
                "cases": len(before_cases),
                "changed": len(changes),
                "moves": dict(moves),
                "changed_verdicts": CHANGES_FILE,
            },
            indent=2,
        )
        + "\n"
    )
    # One row per changed verdict, in the same gzipped form as cases.csv.gz.
    if changes:
        with gzip.open(out / CHANGES_FILE, "wt", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(changes[0]))
            writer.writeheader()
            writer.writerows(changes)
    print(f"{len(changes)} of {len(before_cases)} verdicts changed")
    for move, n in moves.most_common():
        print(f"  {move}: {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
