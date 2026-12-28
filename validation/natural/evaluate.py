"""Evaluate the natural-experiments success criteria C1-C5 (plan.json) from the run's outputs.

    python -m validation.natural.evaluate [--results validation/results/natural/v0.7.0]

Reads outcomes.json and results.json as the merge wrote them and applies each
rule exactly as `plan.json` `success_criteria` words it. Writes criteria.json
next to them. Nothing here reads a panel.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT = ROOT / "validation" / "results" / "natural" / "v0.7.0"


def _caught_kinds(summary: dict) -> int:
    return sum(1 for k in summary["primary_by_kind"].values() if k["caught"] > 0)


def c1(summary: dict) -> dict:
    met = (
        summary["primary_caught"] >= 3
        and _caught_kinds(summary) >= 2
        and summary["control_false_alarms_named"] <= 1
    )
    return {
        "met": met,
        "primary_caught": summary["primary_caught"],
        "kinds_with_a_catch": _caught_kinds(summary),
        "control_false_alarms_named": summary["control_false_alarms_named"],
    }


def c2(summary: dict) -> dict:
    met = summary["primary_named"] >= 5 and summary["control_false_alarms_named"] <= 1
    return {
        "met": met,
        "primary_named": summary["primary_named"],
        "control_false_alarms_named": summary["control_false_alarms_named"],
    }


def c3(summary: dict) -> dict:
    primary = summary["primary_queued_at_change"] / summary["primary"]
    control = summary["control_queued_at_event"] / summary["controls"]
    met = primary > control and summary["primary_queued_at_change"] >= 5
    return {
        "met": met,
        "primary_queued_at_change": summary["primary_queued_at_change"],
        "primary": summary["primary"],
        "control_queued_at_event": summary["control_queued_at_event"],
        "controls": summary["controls"],
        "primary_share": round(primary, 4),
        "control_share": round(control, 4),
    }


def _cells(stage2: list[dict], **match) -> list[dict]:
    return [r for r in stage2 if all(r[k] == v for k, v in match.items())]


def c4(stage2: list[dict]) -> dict:
    cells = _cells(stage2, arm="paneldx", source_error=0.05, budget=30, rule="robust")
    rates = {r["panel"]: r["fail_rate"] for r in cells}
    return {"met": any(v >= 0.5 for v in rates.values()), "fail_rate_by_panel": rates}


def c5(stage2: list[dict]) -> dict:
    hits = [
        {k: r[k] for k in ("panel", "arm", "source_error", "budget", "rule", "fail_rate")}
        for r in stage2
        if r["rule"] == "robust"
        and (r["source_error"] == 0.01 or r["budget"] == 100)
        and r["fail_rate"] >= 0.5
    ]
    return {"met": bool(hits), "cells_at_or_above_0.5": hits}


def evaluate(results: Path) -> dict:
    outcomes = json.loads((results / "outcomes.json").read_text())
    stage2 = json.loads((results / "results.json").read_text())["stage2"]
    summary = outcomes["summary"]
    record = {
        "C1_stage1_catches": c1(summary["shipped|none"]),
        "C1_pack": c1(summary["shipped|domain"]),
        "C2_stage1_names": c2(summary["shipped|none"]),
        "C3_review_surfaces": c3(summary["shipped|none"]),
        "C4_anchor_fails": c4(stage2),
        "C5_anchor_fails_secondary": c5(stage2),
    }
    (results / "criteria.json").write_text(json.dumps(record, indent=1) + "\n")
    return record


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--results", type=Path, default=DEFAULT)
    print(json.dumps(evaluate(p.parse_args(argv).results), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
