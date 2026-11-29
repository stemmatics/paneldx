"""Summarise fixed research candidates without selecting thresholds after results."""

from __future__ import annotations

import json
from collections import defaultdict

from validation.manifest import ROOT

BASE = ROOT / "validation/results/experiments"
CLEAN_PANELS = ("cigar", "emplUK", "produc", "snmesp", "sumhes")


def jsonl(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def rate(rows, flag, eligible):
    return (
        f"{sum(bool(r.get(flag)) for r in rows)} / {sum(eligible(r) for r in rows)} / {len(rows)}"
    )


def direct():
    path = BASE / "anchor_distribution_3.31.0"
    rows = jsonl(path / "cases.jsonl")
    lines = [
        "# Direct anchor comparison: rejected",
        "",
        "Counts are flagged / assessable / attempted. Budgets 50/100 are sensitivity analyses.",
        "",
        "| Budget | Controls | 10% damage | 20% damage | 50% damage |",
        "|---|---|---|---|---|",
    ]

    def eligible(row):
        return row["p"] is not None

    for budget in (20, 50, 100):
        group = [r for r in rows if r["budget"] == budget]
        cells = [
            rate([r for r in group if r["corruption"] != "partial_corruption"], "flagged", eligible)
        ]
        cells += [
            rate(
                [
                    r
                    for r in group
                    if r["corruption"] == "partial_corruption" and r["level"] == level
                ],
                "flagged",
                eligible,
            )
            for level in (0.1, 0.2, 0.5)
        ]
        lines.append(f"| {budget} | " + " | ".join(cells) + " |")
    lines += [
        "",
        "Primary budget 20, 10% damage:",
        "",
        "| Panel | Flagged / assessable / attempted |",
        "|---|---|",
    ]
    for name in (*CLEAN_PANELS, "online_retail_ii", "electricity_load"):
        group = [
            r
            for r in rows
            if r["budget"] == 20
            and r["dataset_id"] == name
            and r["corruption"] == "partial_corruption"
            and r["level"] == 0.1
        ]
        lines.append(f"| {name} | {rate(group, 'flagged', eligible)} |")
    lines += [
        "",
        "Primary gate fails: clean/control false flags and inadequate 10% sensitivity.",
        "No threshold changed; no rule promoted. These are development results, "
        "not publication estimates.",
    ]
    (path / "report.md").write_text("\n".join(lines) + "\n")


def transfer():
    path = BASE / "transfer_split_3.31.1"
    rows = json.loads((path / "predictions.json").read_text())
    groups = defaultdict(list)
    for row in rows:
        groups[(row["corruption"], row["level"])].append(row)
    lines = [
        "# Transfer and unique-split candidates: rejected",
        "",
        "Counts are flagged / assessable / attempted. A refusal is never counted as detection.",
        "",
        "| Condition | Level | Transfer model | Unique split check |",
        "|---|---|---|---|",
    ]
    for (corruption, level), group in groups.items():
        lines.append(
            f"| {corruption} | {level} | "
            + rate(group, "transfer_flag", lambda r: "transfer_flag" in r)
            + " | "
            + rate(group, "split_flag", lambda r: r["split_assessable"])
            + " |"
        )
    lines += [
        "",
        "Transfer thresholds were fitted using nested family exclusion; target-family data",
        "never entered training or threshold selection. The model missed all five 10% cases",
        "on each of the five clean gate panels, retail, and electricity. Its control performance",
        "does not compensate for that failed sensitivity gate.",
        "",
        "Unique nearest continuations still flag clean retail and its correct-key controls.",
        "That candidate fails the false-alarm gate. Neither candidate is shipped.",
    ]
    (path / "report.md").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    direct()
    transfer()
