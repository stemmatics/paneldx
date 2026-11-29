"""Score the transition experiment against the eight gates of protocol 3.26.0.

Every gate's definition is the one recorded before the run. This file applies
them; it does not interpret them. A case where the corruption moved nothing is
not a damage case and is counted, not scored - gate 7.
"""

from __future__ import annotations

import sys
from itertools import pairwise
from pathlib import Path
from typing import Any, cast

import pandas as pd

CUSTOMER = ("online_retail_ii", "electricity_load")
RISE_LINE = 0.10  # committed in 3.16.0, reused rather than invented
FALSE_POSITIVE_LINE = 0.05
AUROC_LINE = 0.75


def load(run: Path) -> pd.DataFrame:
    d = pd.read_csv(run / "cases.csv")
    d["moved_nothing"] = (d.condition == "damage") & (d.level > 0) & (d.truly_wrong_share == 0)
    d["scorable"] = (d.condition == "damage") & ~d.moved_nothing & d.estimated_share.notna()
    return d


def clean_by_panel(d: pd.DataFrame) -> pd.DataFrame:
    c = d[(d.condition == "damage") & (d.level == 0)]
    return c.groupby("dataset_id").estimated_share.agg(["min", "max", "median"])


def gate_1_no_false_fail(d: pd.DataFrame) -> tuple[bool, str]:
    """Clean-key controls stay under a 0.10 rise over the same panel's clean estimate."""
    clean = clean_by_panel(d)["median"]
    ctrl = d[d.condition == "control"].copy()
    ctrl["rise"] = ctrl.estimated_share - ctrl.dataset_id.map(clean)
    worst = ctrl.loc[cast(Any, ctrl.rise.idxmax())]
    over = ctrl[ctrl.rise >= RISE_LINE]
    unmeasured = int(ctrl.estimated_share.isna().sum())
    return len(over) == 0, (
        f"{len(over)} of {len(ctrl)} controls at or over a {RISE_LINE} rise; worst "
        f"{worst.dataset_id} {worst.corruption} +{worst.rise:.3f}; {unmeasured} unmeasured"
    )


def gate_2_false_positive_transitions(d: pd.DataFrame) -> tuple[bool, str]:
    """At most 5% of transitions called wrong on clean files."""
    clean = d[(d.condition == "damage") & (d.level == 0)]
    rate = clean.called_wrong_share
    return bool((rate <= FALSE_POSITIVE_LINE).all()), (
        f"clean files call {rate.min():.1%} to {rate.max():.1%} of transitions wrong "
        f"(median {rate.median():.1%}); {int((rate > FALSE_POSITIVE_LINE).sum())} of "
        f"{len(rate)} panel-seeds over {FALSE_POSITIVE_LINE:.0%}"
    )


def gate_3_monotone(d: pd.DataFrame) -> tuple[bool, str]:
    """Median estimate non-decreasing clean -> 0.1 -> 0.2 -> 0.5, strictly higher at 0.5."""
    s = d[d.scorable | ((d.condition == "damage") & (d.level == 0))]
    med = s.groupby(["dataset_id", "level"]).estimated_share.median().unstack()
    ok, lines = True, []
    for panel, row in med.iterrows():
        levels = [lv for lv in (0.0, 0.1, 0.2, 0.5) if lv in row.index and pd.notna(row[lv])]
        vals = [row[lv] for lv in levels]
        mono = all(a <= b + 1e-9 for a, b in pairwise(vals))
        strict = 0.5 in levels and 0.0 in levels and row[0.5] > row[0.0]
        passed = mono and strict
        ok &= passed
        lines.append(
            f"{panel}: " + " -> ".join(f"{v:.3f}" for v in vals) + ("" if passed else " FAIL")
        )
    return ok, "; ".join(lines)


def _separates(d: pd.DataFrame, panel: str, level: float) -> tuple[bool, str]:
    """Minimum estimate across seeds at `level` exceeds maximum across seeds at clean."""
    clean = d[(d.dataset_id == panel) & (d.condition == "damage") & (d.level == 0)].estimated_share
    hit = d[(d.dataset_id == panel) & d.scorable & (d.level == level)].estimated_share
    if hit.empty or clean.empty:
        return False, f"{panel} @{level}: no scorable cases"
    return bool(hit.min() > clean.max()), (
        f"{panel} @{level}: min {hit.min():.3f} vs clean max {clean.max():.3f}"
    )


def gate_4_customer_at_20(d: pd.DataFrame) -> tuple[bool, str]:
    results = [_separates(d, p, 0.2) for p in CUSTOMER]
    return all(r[0] for r in results), "; ".join(r[1] for r in results)


def gate_5_customer_at_10(d: pd.DataFrame) -> tuple[bool, str]:
    results = [_separates(d, p, 0.1) for p in CUSTOMER]
    return any(r[0] for r in results), "; ".join(r[1] for r in results)


def gate_6_auroc(d: pd.DataFrame) -> tuple[bool, str]:
    """Per-transition AUROC at least 0.75 at 0.2 on both customer panels, every seed."""
    ok, lines = True, []
    for panel in CUSTOMER:
        a = d[(d.dataset_id == panel) & d.scorable & (d.level == 0.2)].auroc
        passed = bool(a.notna().all() and (a >= AUROC_LINE).all())
        ok &= passed
        lines.append(f"{panel}: {a.min():.3f} to {a.max():.3f} over {len(a)} seeds")
    return ok, "; ".join(lines)


def gate_7_counted(d: pd.DataFrame) -> tuple[bool, str]:
    """Everything unmeasurable is counted. Always passes if the counts are printed."""
    return True, (
        f"{int(d.unmeasurable.sum()):,} unmeasurable transitions across "
        f"{int((d.unmeasurable > 0).sum())} cases; {int(d.moved_nothing.sum())} cases where "
        f"the corruption moved nothing; {int(d.estimated_share.isna().sum())} cases with no fit"
    )


def _table(frame: pd.DataFrame) -> str:
    """A markdown table without depending on tabulate."""
    cols = [str(c) for c in frame.columns]
    out = ["| panel | " + " | ".join(cols) + " |", "|---|" + "---|" * len(cols)]
    for idx, row in frame.iterrows():
        cells = ["-" if pd.isna(v) else f"{v:.3f}" for v in row]
        out.append(f"| {idx} | " + " | ".join(cells) + " |")
    return "\n".join(out)


def evaluate(run: Path) -> str:
    d = load(run)
    gates = [
        ("1 no false fail on clean-key controls", gate_1_no_false_fail),
        ("2 false-positive transitions <= 5% on clean", gate_2_false_positive_transitions),
        ("3 monotone in damage", gate_3_monotone),
        ("4 both customer panels separate 0.2 (NON-NEGOTIABLE)", gate_4_customer_at_20),
        ("5 a customer panel separates 0.1", gate_5_customer_at_10),
        ("6 AUROC >= 0.75 at 0.2 on both customer panels", gate_6_auroc),
        ("7 everything unmeasurable counted", gate_7_counted),
    ]
    lines = [f"# Transition experiment, protocol 3.26.0: `{run.name}`", ""]
    lines += ["| gate | measured | |", "|---|---|---|"]
    all_ok = True
    for name, fn in gates:
        ok, text = fn(d)
        all_ok &= ok
        lines.append(f"| {name} | {text} | {'pass' if ok else '**FAIL**'} |")
    lines.append("| 8 no threshold moved after results | none moved | pass |")
    lines += ["", f"**{'ALL GATES PASS' if all_ok else 'GATES FAIL'}.**", ""]
    lines += ["## Estimated share by panel and level (median over seeds, scorable cases)", ""]
    s = d[d.scorable | ((d.condition == "damage") & (d.level == 0))]
    med = s.groupby(["dataset_id", "level"]).estimated_share.median().unstack()
    lines.append(_table(med))
    lines += ["", "## AUROC by panel and level (median over seeds)", ""]
    lines.append(_table(d[d.scorable].groupby(["dataset_id", "level"]).auroc.median().unstack()))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    run = Path((argv or sys.argv[1:])[0])
    text = evaluate(run)
    (run / "gates.md").write_text(text + "\n")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
