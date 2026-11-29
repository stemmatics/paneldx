"""Measure the repaired shipped anchor path on the outstanding damage targets."""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict

import numpy as np

from paneldx import KeyValidationPolicy, validate_key
from paneldx.review import Label, Review
from validation.harness.cases import load_panel, untouched_entities
from validation.harness.corruptions import CORRUPTIONS, rng_for
from validation.manifest import ROOT, load_manifest

OUT = ROOT / "validation/results/experiments/anchored_gate6_3.30.9"


def measurement(report):
    return dict(
        status=report.status,
        reason=report.reason,
        fraction=report.contamination.fraction,
        low=report.contamination.low,
        high=report.contamination.high,
        margin=report.contamination.persistence_margin,
        reference=asdict(report.reference),
        rise=report.reference.rise,
        rise_low=report.reference.rise_low,
        refusal=report.review_refusal,
        confirmed=report.review_confirmed,
        verification=report.verification.outcome,
    )


def run(task):
    dataset, level, seed = task
    manifest = load_manifest()
    frame, _ = load_panel(dataset, ROOT / manifest["download_directory"])
    key, tc = list(dataset["entity_key"]), dataset["time_column"]
    damaged = (
        frame
        if not level
        else CORRUPTIONS["partial_corruption"](
            frame, key, tc, level, rng_for(dataset["id"], "partial_corruption", level, seed)
        ).df
    )
    confirmed = untouched_entities(frame, damaged, key)
    chosen = np.random.default_rng(0).choice(confirmed, 20, replace=False)
    review = Review(
        data_sha256="",
        key=tuple(key),
        time_col=tc,
        labels=[
            Label(entity=str(e), periods=("", ""), answer="same", timestamp="", scope="history")
            for e in chosen
        ],
    )
    policy = KeyValidationPolicy()
    free = validate_key(damaged, key, tc, policy=policy, n_shuffles=3)
    anchored = validate_key(damaged, key, tc, review=review, policy=policy, n_shuffles=3)
    return dict(
        dataset_id=dataset["id"],
        level=level,
        seed=seed,
        unanchored=measurement(free),
        anchored=measurement(anchored),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    plan = json.loads((OUT / "plan.json").read_text())
    datasets = [d for d in load_manifest()["datasets"] if d["id"] in plan["panels"]]
    tasks = [
        (d, level, seed) for d in datasets for level in plan["damage"] for seed in plan["seeds"]
    ]
    with (OUT / "cases.jsonl").open("x") as handle, ProcessPoolExecutor(args.workers) as pool:
        for i, row in enumerate(pool.map(run, tasks, chunksize=1), 1):
            handle.write(json.dumps(row) + "\n")
            handle.flush()
            print(f"{i}/{len(tasks)} {row['dataset_id']} {row['level']}", flush=True)


if __name__ == "__main__":
    main()
