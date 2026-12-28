"""Follow-up to the 0.7.1 sensitivity run, made after its result was seen.

In the `parsed` arm three ONS panels went from pass to fail. Their time column
mixes months, quarters and years, and the conversion rule (A2's
`human_labelling.time_order`) gives a quarter the position of its last month,
so a month and a quarter fall on one period and look like duplicate cells. Here
a quarter is placed just after its last month instead, and the months are also
checked alone. Run with the 0.7.1 checkout first on PYTHONPATH:

    PYTHONPATH=<0.7.1> python scripts/sensitivity_071_mixed_periods.py --data <half-A panels>

Writes validation/results/experiments/sensitivity_071/mixed_periods.json.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from scripts.prevalence import human_labelling, run_half

OUT = Path(__file__).resolve().parents[1] / "validation/results/experiments/sensitivity_071"
PANELS = (
    "ons__output-in-the-construction-industry",
    "ons__retail-sales-index-all-businesses",
    "ons__retail-sales-index-large-and-small-businesses",
)


def kind_of(value: str) -> str:
    if human_labelling._QUARTER.match(value):
        return "quarter"
    return "year" if human_labelling._YEAR.match(value) else "month"


def check(candidate: dict, data: Path) -> dict:
    frame = run_half.eligibility(candidate, data)[1]
    time_col = candidate["time_column"]
    text = frame[time_col].astype(str).str.strip()
    distinct = pd.Series(text.unique())
    kinds = distinct.map(kind_of)
    keys = human_labelling.time_order(distinct)[0]
    untied = dict(zip(distinct, keys + kinds.eq("quarter") * 0.5, strict=True))
    ordered = frame.assign(**{time_col: text.map(untied)})
    months = ordered[text.map(kind_of).eq("month").to_numpy()]
    out = {
        "id": candidate["id"],
        "periods_by_kind": {str(k): int(v) for k, v in kinds.value_counts().items()},
        "positions_shared_under_a2_rule": int((keys.value_counts() > 1).sum()),
    }
    for name, part in (("all_rows_untied", ordered), ("months_only", months)):
        key = run_half.run_audit(candidate, part)["key"]
        out[name] = {"status": key["status"], "reason": key["reason"]}
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, required=True)
    data = parser.parse_args().data
    candidates = {c["id"]: c for c in run_half.half_candidates("A")}
    rows = [check(candidates[p], data) for p in PANELS]
    (OUT / "mixed_periods.json").write_text(json.dumps(rows, indent=1) + "\n")
    print(json.dumps(rows, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
