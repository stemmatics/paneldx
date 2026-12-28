"""Re-score a recorded benchmark run from its cases.csv.gz.

The verdicts are not recomputed - every status and reason is read back as it
was written - only the summaries are rebuilt with the current scoring in
`metrics`. Written for 3.30.8, when the harness's hand-copied set of
damage-naming warn reasons was replaced by the verification contract's own
list and the recorded run `v0.6.0-final` had to be scored the way the tool
means its verdicts. The original summaries are kept beside the new ones as
`*.before_rescore.*`, and run.json records the rescoring.

    python -m validation.harness.rescore validation/results/development/<run>
"""

from __future__ import annotations

import csv
import dataclasses
import gzip
import json
import shutil
import sys
from datetime import UTC, datetime
from pathlib import Path

from . import cases as harness


def _coerce(value: str, kind: str):
    if value == "":
        return None
    if kind.startswith("int"):
        return int(float(value))
    if kind.startswith("float"):
        return float(value)
    if kind.startswith("bool"):
        return value == "True"
    return value


def read_cases(run_dir: Path) -> list:
    fields = dataclasses.fields(harness.Case)
    with gzip.open(run_dir / harness.CASES_FILE, "rt") as handle:
        rows = list(csv.DictReader(handle))
    return [
        harness.Case(
            **{
                field.name: _coerce(row[field.name], str(field.type))
                for field in fields
                if field.name in row or field.default is dataclasses.MISSING
            }
        )
        for row in rows
    ]


def main(argv: list[str] | None = None) -> int:
    run_dir = Path((argv or sys.argv[1:])[0])
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    for name in ("dataset_summary.csv", "dataset_summary.json", "overall_summary.json"):
        source = run_dir / name
        kept = run_dir / f"{source.stem}.before_rescore_{stamp}{source.suffix}"
        if source.exists() and not kept.exists():
            shutil.copy2(source, kept)

    cases = read_cases(run_dir)
    summaries = harness.dataset_summaries(cases)
    run = json.loads((run_dir / "run.json").read_text())
    summary = harness.overall(summaries, cases, seed=int(run.get("bootstrap_seed", 0)))

    (run_dir / "dataset_summary.csv").write_text(harness._summary_csv(summaries))
    (run_dir / "dataset_summary.json").write_text(json.dumps(summaries, indent=2) + "\n")
    (run_dir / "overall_summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    run.setdefault("rescored", []).append(
        {
            "at": stamp,
            "evidence_against": sorted(harness.metrics.EVIDENCE_AGAINST),
            "note": "summaries rebuilt from the recorded verdicts; no case was re-run",
        }
    )
    (run_dir / "run.json").write_text(json.dumps(run, indent=2) + "\n")
    print(
        f"{len(cases)} recorded cases re-scored -> {run_dir}\n"
        f"unsafe acceptance {summary['broken_key_unsafe_acceptance']['point']:.3f} "
        f"beside inconclusive {summary['broken_key_inconclusive_rate']['point']:.3f} "
        f"on the same cases ({summary['inconclusive_rate']['point']:.3f} over every scored case)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
