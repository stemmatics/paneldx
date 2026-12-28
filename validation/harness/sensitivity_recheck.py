"""Amendment 7 of the sensitivity plan: re-run the baseline at the release head.

The Kaggle shards were built at commit 747add6. The row-index fix changed
`validate_key` afterwards, so the two baseline configurations (0, traced, and 1,
plain) are re-run on every case of the plan at the current code and compared,
unit by unit, with the shards:

    python -m validation.harness.sensitivity_recheck \\
        --data-dir <bundle> --shards-dir <dir> --out <file> --workers 7

Every field of a unit is compared except its timing (`seconds`, `cpu`). The
record names both code digests, so it says which code each side ran.
"""

from __future__ import annotations

import argparse
import glob
import gzip
import json
import sys
import time
from collections import Counter
from pathlib import Path

import paneldx
from validation.harness import sensitivity as s

TIMING = frozenset({"seconds", "cpu"})
BASELINES = (0, 1)


def read_kaggle(directory: Path) -> list[dict]:
    paths = sorted(glob.glob(str(directory / "*.json.gz")))
    if not paths:
        raise SystemExit(f"no shards in {directory}")
    return [json.load(gzip.open(p)) for p in paths]


def differences(head: list[dict], kaggle: list[dict]) -> list[dict]:
    before = {r["index"]: r for shard in kaggle for r in shard["results"]}
    found = []
    for unit in head:
        old = before[unit["index"]]
        changed = sorted(k for k in (set(unit) | set(old)) - TIMING if unit.get(k) != old.get(k))
        if changed:
            found.append(
                {
                    "index": unit["index"],
                    "case": unit["case"],
                    "config": unit["config"],
                    "fields": changed,
                    "kaggle": {k: old.get(k) for k in changed},
                    "head": {k: unit.get(k) for k in changed},
                }
            )
    return found


def recheck(data_dir: Path, shards_dir: Path, workers: int) -> dict:
    kaggle = read_kaggle(shards_dir)
    selection = kaggle[0]["selection"]
    plan, datasets, cases, configs = s.resolve(selection)
    task = s.task_digest(cases, configs)
    if task != kaggle[0]["task_sha256"]:
        raise SystemExit("the head's cases or configurations differ from the shards'")
    s.verify_bundle(data_dir, datasets)
    tasks = [u for u in s.units(len(cases), len(configs)) if u[2] in BASELINES]
    started = time.time()
    head = s.run_tasks(tasks, (data_dir, plan, cases, configs), workers)
    found = differences(head, kaggle)
    fields: Counter = Counter()
    for item in found:
        fields.update(item["fields"])
    return {
        "purpose": "sensitivity plan amendment 7: baseline re-check at the release head",
        "selection": selection,
        "task_sha256": task,
        "plan_sha256_head": s.plan_sha256(s.load_plan()),
        "code_sha256_head": s.code_sha256(s.code_digests()),
        "code_sha256_kaggle": kaggle[0]["code_sha256"],
        "paneldx_version": paneldx.__version__,
        "units_compared": len(head),
        "cases": len(cases),
        "elapsed_seconds": round(time.time() - started, 1),
        "environment": s.environment(),
        "units_differing": len(found),
        "fields_differing": dict(fields),
        "differences": found,
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--data-dir", type=Path, required=True)
    p.add_argument("--shards-dir", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--workers", type=int, default=1)
    args = p.parse_args(argv)
    record = recheck(args.data_dir, args.shards_dir, args.workers)
    args.out.write_text(json.dumps(record, indent=1) + "\n")
    print(json.dumps({k: v for k, v in record.items() if k != "differences"}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
