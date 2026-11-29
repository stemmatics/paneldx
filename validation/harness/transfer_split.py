"""Frozen development experiments for transfer without anchors and unique splits."""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ProcessPoolExecutor

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier  # type: ignore[import-untyped]

from paneldx import KeyValidationPolicy, sampling
from paneldx.evidence import (
    _endpoints,
    _entity_step_sizes,
    _standardised_numeric,
    period_blocks,
    shuffle_within_periods,
)
from paneldx.keys import _prepare, _usable_columns
from paneldx.periods import period_positions
from validation.harness.cases import load_panel
from validation.harness.corruptions import CORRUPTIONS, rng_for
from validation.manifest import ROOT, load_manifest

OUT = ROOT / "validation/results/experiments/transfer_split_3.31.1"
QUANTILES = np.array([0.05, 0.1, 0.25, 0.5, 0.75, 0.9, 0.95])


def unique_pairs(a, b, ratio=0.1):
    """Mutual nearest neighbours separated from both alternatives, ties refused."""
    if len(a) < 2 or len(b) < 2:
        return []
    distance = np.linalg.norm(a[:, None, :] - b[None, :, :], axis=2)
    forward, backward = distance.argmin(axis=1), distance.argmin(axis=0)
    second_b = np.partition(distance, 1, axis=1)[:, 1]
    second_a = np.partition(distance, 1, axis=0)[1, :]
    return [
        (i, int(j))
        for i, j in enumerate(forward)
        if backward[j] == i
        and second_b[i] > 0
        and second_a[j] > 0
        and distance[i, j] <= ratio * min(second_b[i], second_a[j])
    ]


def split_reading(work, entity, time, cols):
    values = _standardised_numeric(work, cols)
    if values is None:
        return dict(split_assessable=False, split_pairs=0, split_flag=False)
    first, last, starts, ends = _endpoints(entity.to_numpy(), time.to_numpy())
    pairs, periods = 0, 0
    for t in sorted(set(ends) & {x - 1 for x in starts}):
        a, b = last[ends == t][:500], first[starts == t + 1][:500]
        if len(a) < 2 or len(b) < 2:
            continue
        periods += 1
        pairs += len(unique_pairs(values[a], values[b]))
    return dict(split_assessable=periods > 0, split_pairs=pairs, split_flag=pairs >= 2)


def features(work, entity, time, cols, seed):
    scores, _, short = _entity_step_sizes(work, entity.to_numpy(), time.to_numpy(), cols)
    shuffled = shuffle_within_periods(
        entity.to_numpy(), period_blocks(time), np.random.default_rng(seed + 10000)
    )
    null, _, _ = _entity_step_sizes(work, shuffled, time.to_numpy(), cols)
    if len(scores) < 20 or len(null) < 20:
        return None
    actual, reference = np.log(np.maximum(scores, 1e-12)), np.log(np.maximum(null, 1e-12))
    cuts = np.quantile(reference, QUANTILES)
    delta = np.quantile(actual, QUANTILES) - cuts
    cdf = np.searchsorted(np.sort(actual), cuts, side="right") / len(actual)
    return [
        *delta.tolist(),
        *cdf.tolist(),
        float(np.log1p(len(scores))),
        short / (len(scores) + short),
    ]


def run_case(task):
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
    policy = KeyValidationPolicy()
    work, entity, time, *_ = _prepare(frame, key, tc, policy)
    cols = list(_usable_columns(work, tuple(key), tc))
    work, entity, time, _ = sampling.take(
        work,
        entity,
        period_positions(time),
        max_cells=policy.sample_cells,
        max_entities=policy.sample_entities,
        minimum_periods=policy.sample_minimum_periods,
        random_state=seed,
    )
    return dict(
        dataset_id=dataset["id"],
        family=dataset["family_id"],
        corruption=corruption,
        level=level,
        seed=seed,
        changed=changed is None or changed.changed_anything,
        features=features(work, entity, time, cols, seed),
        **split_reading(work, entity, time, cols),
    )


def model():
    return HistGradientBoostingClassifier(
        max_iter=100, max_leaf_nodes=7, min_samples_leaf=20, l2_regularization=1, random_state=0
    )


def fit_model(rows):
    return model().fit(
        [r["features"] for r in rows], [r["corruption"] == "partial_corruption" for r in rows]
    )


def calibration_threshold(train):
    """Maximum genuinely out-of-family clean/control prediction."""
    clean_scores = []
    for inner in sorted({r["family"] for r in train}):
        source = [r for r in train if r["family"] != inner]
        validation = [
            r for r in train if r["family"] == inner and r["corruption"] != "partial_corruption"
        ]
        if validation:
            clean_scores.extend(
                fit_model(source).predict_proba([r["features"] for r in validation])[:, 1]
            )
    return max(clean_scores)


def fit_predict(rows):
    """Nested family holdout; no target-family information reaches fitting."""
    usable = [r for r in rows if r["features"] is not None and r["changed"]]
    for target in sorted({r["family"] for r in usable}):
        train = [r for r in usable if r["family"] != target and r["corruption"] != "entity_split"]
        threshold = calibration_threshold(train)
        test = [r for r in usable if r["family"] == target]
        scores = fit_model(train).predict_proba([r["features"] for r in test])[:, 1]
        for row, score in zip(test, scores, strict=True):
            row.update(
                transfer_score=float(score),
                transfer_threshold=float(threshold),
                transfer_flag=bool(score > threshold),
            )
        print(f"outer family {target} threshold {threshold:.5f}", flush=True)
    return rows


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
        for seed in plan["seeds"]
    ]
    rows = []
    with (OUT / "features.jsonl").open("x") as handle, ProcessPoolExecutor(args.workers) as pool:
        for i, row in enumerate(pool.map(run_case, tasks, chunksize=1), 1):
            rows.append(row)
            handle.write(json.dumps(row, allow_nan=False) + "\n")
            handle.flush()
            print(f"{i}/{len(tasks)} {row['dataset_id']} {row['corruption']}", flush=True)
    fit_predict(rows)
    (OUT / "predictions.json").write_text(json.dumps(rows, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
