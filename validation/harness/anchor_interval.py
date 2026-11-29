"""Test a fixed confidence-bound candidate; no shipped verdict imports this."""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from paneldx import validate_key
from paneldx.review import Label, Review
from paneldx.verify import DAMAGE_REASONS
from validation.harness.anchored_diagnostic import measurement
from validation.harness.cases import load_panel, untouched_entities
from validation.harness.corruptions import CORRUPTIONS, rng_for
from validation.manifest import ROOT, load_manifest

OUT = ROOT / "validation/results/experiments/anchor_interval_3.31.2"


def run(task):
    dataset, corruption, level, seed = task
    manifest = load_manifest()
    base, _ = load_panel(dataset, ROOT / manifest["download_directory"])
    key, tc = list(dataset["entity_key"]), dataset["time_column"]
    changed = (
        None
        if corruption == "none"
        else CORRUPTIONS[corruption](
            base, key, tc, level, rng_for(dataset["id"], corruption, level, seed)
        )
    )
    frame = base if changed is None else changed.df
    confirmed = (
        untouched_entities(base, frame, key)
        if corruption == "partial_corruption"
        else frame[key[0]].dropna().astype(str).unique()
    )
    row = dict(
        dataset_id=dataset["id"],
        corruption=corruption,
        level=level,
        seed=seed,
        changed=changed is None or changed.changed_anything,
        eligible=False,
        current_flag=False,
        candidate_flag=False,
    )
    if len(confirmed) < 20:
        row["refusal"] = "fewer than twenty confirmed histories"
        return row
    selected = np.random.default_rng(seed).choice(confirmed, 20, replace=False)
    review = Review(
        data_sha256="",
        key=tuple(key),
        time_col=tc,
        labels=[Label(str(e), ("", ""), "same", "", scope="history") for e in selected],
    )
    report = validate_key(frame, key, tc, n_shuffles=3, review=review)
    current, eligible, additional = flags(report)
    row.update(
        eligible=eligible,
        current_flag=current,
        candidate_flag=bool(current or additional),
        reading=measurement(report),
    )
    return row


def flags(report):
    """The fixed candidate, separate from data loading and review construction."""
    current = report.status == "fail" or (
        report.status == "warn" and report.reason in DAMAGE_REASONS
    )
    eligible = report.reference.usable and report.reference.source == "confirmed_entities"
    additional = (
        eligible
        and report.reference.rise_low > 0
        and np.isfinite(report.contamination.persistence_margin)
        and report.contamination.persistence_margin < 0.5
    )
    return current, eligible, additional


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    plan = json.loads((OUT / "plan.json").read_text())
    datasets = [
        d for d in load_manifest()["datasets"] if d["role"] in ("development", "calibration")
    ]
    tasks = [
        (d, c, level, seed)
        for d in datasets
        for c, levels in plan["conditions"].items()
        for level in levels
        for seed in range(5)
    ]
    with (OUT / "cases.jsonl").open("x") as handle, ProcessPoolExecutor(args.workers) as pool:
        for i, row in enumerate(pool.map(run, tasks, chunksize=1), 1):
            handle.write(json.dumps(row) + "\n")
            handle.flush()
            print(f"{i}/{len(tasks)} {row['dataset_id']} {row['corruption']}", flush=True)


if __name__ == "__main__":
    main()
