"""Development-only anchor comparison; never imported by the shipped verdict.

The plan beside the results fixes the population, budgets and promotion gates.
Scores are computed once on a common frame, avoiding separately normalising
anchors and target. Labels are permuted at entity level, not at row level.
"""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from paneldx import KeyValidationPolicy, sampling
from paneldx.evidence import _entity_step_sizes, period_blocks, shuffle_within_periods
from paneldx.keys import _prepare, _usable_columns
from paneldx.periods import period_positions
from validation.harness.cases import load_panel, untouched_entities
from validation.harness.corruptions import CORRUPTIONS, rng_for
from validation.manifest import ROOT, load_manifest

OUT = ROOT / "validation/results/experiments/anchor_distribution_3.31.0"


def permutation_test(scores, known, permutations=999, seed=0):
    """One-sided two-sample CDF test, with exact treatment of tied scores."""
    scores = np.asarray(scores, dtype=float)
    known = np.asarray(known, dtype=bool)
    if not np.isfinite(scores).all() or len(scores) != len(known):
        raise ValueError("finite aligned entity scores required")
    n, k = len(scores), int(known.sum())
    if not 0 < k < n:
        raise ValueError("two nonempty disjoint groups required")
    order = np.argsort(scores, kind="stable")
    ordered = scores[order]
    right = np.searchsorted(ordered, ordered, side="right")
    counts = np.arange(1, k + 1)

    def statistic(indices):
        end = right[np.sort(indices)]
        return float(max(0, np.max(counts / k - (end - counts) / (n - k))))

    observed = statistic(np.flatnonzero(known[order]))
    rng = np.random.default_rng(seed)
    exceed = sum(
        statistic(rng.choice(n, k, replace=False)) >= observed - 1e-12 for _ in range(permutations)
    )
    return observed, (exceed + 1) / (permutations + 1)


def descriptive_fraction(scores, known, strangers):
    """CDF projection onto anchor/stranger mixture; not a validated estimator."""
    anchors, target = np.sort(scores[known]), np.sort(scores[~known])
    if not len(strangers):
        return None
    strangers = np.sort(strangers)
    grid = np.unique(np.quantile(np.concatenate([scores, strangers]), np.linspace(0, 1, 101)))
    fa = np.searchsorted(anchors, grid, side="right") / len(anchors)
    ft = np.searchsorted(target, grid, side="right") / len(target)
    fs = np.searchsorted(strangers, grid, side="right") / len(strangers)
    direction = fs - fa
    denominator = float(direction @ direction)
    if denominator < 1e-12:
        return None
    return float(np.clip((ft - fa) @ direction / denominator, 0, 1))


def run_case(task):
    dataset, corruption, level, seed, plan = task
    manifest = load_manifest()
    base, _ = load_panel(dataset, ROOT / manifest["download_directory"])
    key, tc = list(dataset["entity_key"]), dataset["time_column"]
    frame = (
        base
        if corruption == "none"
        else CORRUPTIONS[corruption](
            base, key, tc, level, rng_for(dataset["id"], corruption, level, seed)
        ).df
    )
    # Correct-key controls may drop rows; all remaining identities are genuine.
    confirmed = (
        untouched_entities(base, frame, key)
        if corruption == "partial_corruption"
        else frame[key[0]].dropna().astype(str).unique()
    )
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
    scores, codes, short = _entity_step_sizes(work, entity.to_numpy(), time.to_numpy(), cols)
    null_entity = shuffle_within_periods(
        entity.to_numpy(), period_blocks(time), np.random.default_rng(seed + 10000)
    )
    strangers, _, _ = _entity_step_sizes(work, null_entity, time.to_numpy(), cols)
    labels = dict(zip(entity.to_numpy(), work[key[0]].astype(str), strict=False))
    return budget_readings(
        dataset, corruption, level, seed, plan, scores, codes, short, strangers, labels, confirmed
    )


def budget_readings(
    dataset, corruption, level, seed, plan, scores, codes, short, strangers, labels, confirmed
):
    """Evaluate the fixed budgets without choosing anchors by their scores."""
    rows = []
    for budget in plan["anchor_budgets"]:
        row = dict(
            dataset_id=dataset["id"],
            corruption=corruption,
            level=level,
            seed=seed,
            budget=budget,
            scored=len(scores),
            too_short=short,
            p=None,
            flagged=False,
            estimated_fraction=None,
            usable_anchors=0,
        )
        if len(confirmed) < budget:
            row["refusal"] = "fewer confirmed histories than requested"
        else:
            picked = set(
                np.random.default_rng(seed + 20000).choice(confirmed, budget, replace=False)
            )
            known = np.array([labels[c] in picked for c in codes])
            row["usable_anchors"] = int(known.sum())
            if known.sum() < plan["minimum_usable_anchors"] or (~known).sum() < 20:
                row["refusal"] = "too few usable histories in one group"
            else:
                effect, p = permutation_test(scores, known, plan["permutations"], seed)
                row.update(
                    effect=effect,
                    p=p,
                    flagged=p <= plan["alpha"],
                    estimated_fraction=descriptive_fraction(scores, known, strangers),
                )
        rows.append(row)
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
        (d, c, level, seed, plan)
        for d in datasets
        for c, levels in plan["conditions"].items()
        for level in levels
        for seed in plan["seeds"]
    ]
    with (OUT / "cases.jsonl").open("x") as handle, ProcessPoolExecutor(args.workers) as pool:
        for i, rows in enumerate(pool.map(run_case, tasks, chunksize=1), 1):
            for row in rows:
                handle.write(json.dumps(row, allow_nan=False) + "\n")
            handle.flush()
            print(f"{i}/{len(tasks)} {rows[0]['dataset_id']} {rows[0]['corruption']}", flush=True)


if __name__ == "__main__":
    main()
