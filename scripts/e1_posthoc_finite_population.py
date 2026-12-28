"""E1-b read as a finite-population problem: a post hoc analysis of the frozen run.

    python -m scripts.e1_posthoc_finite_population [--permutations 10000]

Not registered. It reads `validation/results/experiments/e1/run/results.json.gz`
and `validation/results/held_out_3/v0.7.0/stage2/results.json`, changes neither,
and leaves every registered gate as it was. Written after the publication
recheck of 2026-12-12 (reports/v0.7.0-recheck-2026-12-12), which made the
argument and the first two calculations below.

E1-b asked whether a source card's 95% Clopper-Pearson bound, measured on one
half of a panel's IDs, covers the dispute share of the other half. In E1 each
ID's dispute flag on its clean cell is fixed: the same lookup on the same ID
gives the same answer. With N IDs, K disputes and n = N // 2 IDs drawn at
random for half A, the number X of disputes in A is hypergeometric, and half
B's share is (K - X) / (N - n). A low X lowers A's bound and raises B's share
at once, so a binomial bound on A is not a confidence bound for B.

1. **Replay.** E1-b's 200 halvings per scheme are rebuilt with the harness's
   own seeds (`halving_masks`) and the saved flags, and every saved exceedance
   count is reproduced. This checks that the inputs below are E1's.
2. **Exact rate, ID halving.** The probability that B exceeds A's bound,
   summed over the hypergeometric law of X. Conditional on K it does not
   depend on which IDs are disputed.
3. **Regional halving, permutation null.** Under regional halving it does
   depend on where the disputes sit. The flags are permuted over IDs (K and
   every region's size kept), E1's 200 regional halvings are applied to each
   permutation, and the observed exceedance count is compared with that
   distribution. A small p says the regional arrangement of the disputes
   raised the exceedance beyond what any arrangement of K disputes gives.
4. **A finite-population bound.** Inverting the lower tail of X's
   hypergeometric law gives a one-sided upper limit U on K, and (U - X) /
   (N - n) bounds B's share. Its exact exceedance under ID halving is at most
   delta by construction; its rate on E1's own regional halvings is reported
   beside it. It assumes a simple random sample of IDs, which regional
   halving is not.
5. **NCES (held_out_3).** The card's 99% Clopper-Pearson bound on 6 of 60 IDs
   and the finite-population bound, against the 44 of 266 remaining IDs, and
   the exact probability that each is exceeded over random 60-ID samples.
6. **The shipped guidance.** For 60 IDs sampled from populations of 120 to
   5,000 with 5-20% disputed, the exact probability that the rest exceeds
   each 99% bound, and each bound's mean (its cost in power).

Writes `validation/results/experiments/e1_posthoc_finite_population/`
(`results.json` and `results.md`).
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import platform
from functools import cache
from pathlib import Path

import numpy as np

import paneldx
from paneldx.sources import clopper_pearson_upper
from validation.harness.e1_source_cards import (
    HALVINGS,
    PANELS,
    RULES_E1,
    SCHEMES,
    exceed_limit,
    halving_masks,
)

ROOT = Path(__file__).resolve().parents[1]
E1 = ROOT / "validation/results/experiments/e1/run/results.json.gz"
HELD_OUT_3 = ROOT / "validation/results/held_out_3/v0.7.0/stage2/results.json"
OUT = ROOT / "validation/results/experiments/e1_posthoc_finite_population"
DELTA = 0.05  # E1-b's 95% bound
NCES = "nces_ccd_wa"
NCES_DELTA = 0.01  # the held_out_3 card's 99% bound
PERMUTATION_SEED = 20261212


def hypergeometric_pmf(population: int, disputes: int, drawn: int) -> np.ndarray:
    """P(X = x) for x = 0..min(drawn, disputes), exactly, as floats."""
    total = math.comb(population, drawn)
    top = min(drawn, disputes)
    return np.array(
        [
            math.comb(disputes, x) * math.comb(population - disputes, drawn - x) / total
            for x in range(top + 1)
        ]
    )


@cache
def finite_upper(population: int, drawn: int, seen: int, delta: float) -> float:
    """One-sided 1 - delta upper limit on the dispute share of the IDs not drawn.

    The largest total K still giving P(X <= seen | K) >= delta, less the `seen`
    disputes in the sample, over the N - n IDs left. P(X <= seen | K) falls as K
    rises, so the largest such K is found by bisection.
    """
    rest = population - drawn
    low, high = seen, seen + rest  # P(X <= seen | K = seen) = 1 >= delta
    while low < high:
        mid = (low + high + 1) // 2
        if hypergeometric_pmf(population, mid, drawn)[: seen + 1].sum() >= delta:
            low = mid
        else:
            high = mid - 1
    return (low - seen) / rest


@cache
def cp_upper(seen: int, drawn: int, delta: float) -> float:
    return clopper_pearson_upper(seen, drawn, delta)


def exceedances(flags: np.ndarray, masks: np.ndarray, bound: str, delta: float = DELTA) -> int:
    """How many halvings have B's share above A's bound (strictly, as E1-b counted)."""
    k = int(flags.sum())
    count = 0
    for mask in masks:
        drawn = int(mask.sum())
        seen = int(flags[mask].sum())
        rest = len(flags) - drawn
        share = (k - seen) / rest
        limit = (
            cp_upper(seen, drawn, delta)
            if bound == "clopper-pearson"
            else finite_upper(len(flags), drawn, seen, delta)
        )
        count += share > limit
    return count


def exact_rate(
    population: int, disputes: int, bound: str, delta: float = DELTA, drawn: int | None = None
) -> float:
    """P(the rest's share > the sample's bound), summed over X's hypergeometric law.

    `drawn` defaults to N // 2, E1's ID halving.
    """
    drawn = population // 2 if drawn is None else drawn
    rest = population - drawn
    pmf = hypergeometric_pmf(population, disputes, drawn)
    total = 0.0
    for seen, p in enumerate(pmf):
        limit = (
            cp_upper(seen, drawn, delta)
            if bound == "clopper-pearson"
            else finite_upper(population, drawn, seen, delta)
        )
        total += p * ((disputes - seen) / rest > limit)
    return float(total)


def mean_bound(population: int, disputes: int, drawn: int, bound: str, delta: float) -> float:
    """The bound's expected value over X: what the user would pass as e, on average."""
    pmf = hypergeometric_pmf(population, disputes, drawn)
    values = [
        cp_upper(x, drawn, delta)
        if bound == "clopper-pearson"
        else finite_upper(population, drawn, x, delta)
        for x in range(len(pmf))
    ]
    return float(np.dot(pmf, values))


# The shipped guidance measures a card on a sample of the user's own IDs and uses
# its 99% bound for the rest. How much the binomial bound undercovers depends on
# the share of the population sampled: a grid around the held_out_3 cards (60 IDs).
GUIDANCE_DRAWN = 60
GUIDANCE_POPULATIONS = (120, 326, 1000, 5000)
GUIDANCE_SHARES = (0.05, 0.10, 0.20)


def guidance_grid() -> list[dict]:
    rows = []
    for population in GUIDANCE_POPULATIONS:
        for share in GUIDANCE_SHARES:
            disputes = round(share * population)
            row: dict = {"ids": population, "drawn": GUIDANCE_DRAWN, "disputes": disputes}
            for bound in ("clopper-pearson", "finite"):
                row[bound] = {
                    "exceed": exact_rate(
                        population, disputes, bound, NCES_DELTA, drawn=GUIDANCE_DRAWN
                    ),
                    "mean_bound": mean_bound(
                        population, disputes, GUIDANCE_DRAWN, bound, NCES_DELTA
                    ),
                }
            rows.append(row)
    return rows


def panel_inputs(entry: dict, rule: str) -> tuple[list[str], np.ndarray, list[str]]:
    """IDs, clean-cell dispute flags and regions, in the order E1's masks index them."""
    ids = sorted(entry["rules"]["R3"]["clean"])
    flags = np.array([entry["rules"][rule]["clean"][i]["no"] for i in ids], dtype=bool)
    clusters = [entry["transfer"]["clusters"][i] for i in ids]
    return ids, flags, clusters


def permutation_null(
    flags: np.ndarray, masks: np.ndarray, draws: int, rng: np.random.Generator
) -> np.ndarray:
    """Exceedance counts on E1's regional halvings with the flags shuffled over IDs.

    The same count as `exceedances` with the Clopper-Pearson bound, for many
    shuffles at once: X per halving is a matrix product, and the bound is
    looked up per (X, size of A).
    """
    k, n_ids = int(flags.sum()), len(flags)
    drawn = masks.sum(axis=1)
    rest = n_ids - drawn
    limits = np.array(  # x > size of A cannot occur; 1.0 fills the table
        [[cp_upper(x, int(a), DELTA) if x <= a else 1.0 for x in range(k + 1)] for a in drawn]
    )
    shuffled = np.stack([rng.permutation(flags) for _ in range(draws)]).astype(np.int64)
    seen = shuffled @ masks.T.astype(np.int64)  # draws x halvings
    share = (k - seen) / rest
    bound = limits[np.arange(len(drawn)), seen]
    counts: np.ndarray = (share > bound).sum(axis=1)
    return counts


def pair_row(panel: str, entry: dict, rule: str, permutations: int, rng) -> dict:
    """One panel and rule: the replay, the exact ID rate, the regional null, the finite bound."""
    _, flags, clusters = panel_inputs(entry, rule)
    n_ids, k = len(flags), int(flags.sum())
    ordinal = PANELS.index(panel)
    masks = {s: np.array(halving_masks(clusters, s, ordinal)) for s in SCHEMES}
    saved = entry["transfer"]["results"]
    row: dict = {"panel": panel, "rule": rule, "ids": n_ids, "disputes": k}
    for scheme in SCHEMES:
        got = exceedances(flags, masks[scheme], "clopper-pearson")
        want = saved[f"{rule}|{scheme}"]["clopper-pearson|0.95"]["exceed"]
        if got != want:
            raise RuntimeError(f"{panel} {rule} {scheme}: replay {got}, saved {want}")
        row[f"{scheme}_observed"] = got / HALVINGS
    if k == 0:
        return row
    exact = exact_rate(n_ids, k, "clopper-pearson")
    se = math.sqrt(exact * (1 - exact) / HALVINGS)
    row["id_exact"] = exact
    row["id_exact_mc_se"] = se
    row["id_observed_minus_exact_in_se"] = (row["id_observed"] - exact) / se
    null = permutation_null(flags, masks["cluster"], permutations, rng)
    observed = round(row["cluster_observed"] * HALVINGS)
    row["cluster_permutation"] = {
        "draws": permutations,
        "null_mean_share": float(null.mean() / HALVINGS),
        "null_95th_share": float(np.quantile(null, 0.95) / HALVINGS),
        "p_at_least_observed": float((1 + (null >= observed).sum()) / (1 + permutations)),
    }
    row["finite_bound"] = {
        "id_exact": exact_rate(n_ids, k, "finite"),
        "id_observed": exceedances(flags, masks["id"], "finite") / HALVINGS,
        "cluster_observed": exceedances(flags, masks["cluster"], "finite") / HALVINGS,
    }
    return row


def nces_row() -> dict:
    """The held_out_3 NCES card's two 99% bounds against the remaining IDs' share."""
    nces = json.loads(HELD_OUT_3.read_text())["panels"][NCES]
    card, rest = nces["card"], nces["clean_record"]
    population = card["n_ids"] + rest["ids"]
    row = {
        "card": f"{card['false_alarms']}/{card['n_ids']}",
        "remaining": f"{rest['no']}/{rest['ids']}",
        "remaining_share": rest["no"] / rest["ids"],
        "clopper_pearson_99": cp_upper(card["false_alarms"], card["n_ids"], NCES_DELTA),
        "finite_99": finite_upper(population, card["n_ids"], card["false_alarms"], NCES_DELTA),
    }
    disputes = card["false_alarms"] + rest["no"]  # every in-scope ID was looked up once
    for bound in ("clopper-pearson", "finite"):
        row[f"exact_exceed_{bound}"] = exact_rate(
            population, disputes, bound, NCES_DELTA, drawn=card["n_ids"]
        )
    if abs(row["clopper_pearson_99"] - card["false_alarm_ucb"]) > 1e-12:
        raise RuntimeError("NCES: Clopper-Pearson bound differs from the saved card")
    return row


def analyse(permutations: int) -> dict:
    with gzip.open(E1) as handle:
        phase1 = json.load(handle)["phase1"]
    rng = np.random.default_rng(PERMUTATION_SEED)
    pairs = [
        pair_row(panel, phase1[panel], rule, permutations, rng)
        for panel in PANELS
        for rule in RULES_E1
    ]
    return {
        "analysis": "post hoc, not registered; E1-b's gates and decision are unchanged",
        "code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "inputs_sha256": {
            str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in (E1, HELD_OUT_3)
        },
        "environment": {
            "python": platform.python_version(),
            "numpy": np.__version__,
            "paneldx": paneldx.__version__,
        },
        "delta": DELTA,
        "halvings": HALVINGS,
        "limit": exceed_limit(DELTA),
        "bound_replayed": "clopper-pearson",
        "permutations": permutations,
        "permutation_seed": PERMUTATION_SEED,
        "pairs": pairs,
        "nces_ccd_wa": nces_row(),
        "guidance_grid_99": guidance_grid(),
    }


def _pct(value: float | None) -> str:
    return "" if value is None else f"{100 * value:.1f}%"


def markdown(result: dict) -> str:
    lines = [
        "# E1-b as a finite-population problem (post hoc, not registered)",
        "",
        "Generated by `scripts/e1_posthoc_finite_population.py` from the frozen E1 run. "
        "E1-b's registered gates and decision are unchanged. Every observed count below "
        "was reproduced from the saved flags with the harness's own halving seeds.",
        "",
        f"95% Clopper-Pearson bound from half A; limit {_pct(result['limit'])} of "
        f"{result['halvings']} halvings. Exact: the hypergeometric probability under "
        "random ID halving. Permutation: dispute flags shuffled over IDs "
        f"({result['permutations']} draws, seed {result['permutation_seed']}), "
        "E1's regional halvings applied.",
        "",
        "| panel | rule | disputes | ID observed | ID exact | (obs - exact) / SE "
        "| regional observed | regional null mean | p (regional) "
        "| finite bound: ID exact | ID observed | regional observed |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in result["pairs"]:
        if not r["disputes"]:
            continue
        perm, fin = r["cluster_permutation"], r["finite_bound"]
        lines.append(
            f"| {r['panel']} | {r['rule']} | {r['disputes']}/{r['ids']} "
            f"| {_pct(r['id_observed'])} | {_pct(r['id_exact'])} "
            f"| {r['id_observed_minus_exact_in_se']:+.2f} "
            f"| {_pct(r['cluster_observed'])} | {_pct(perm['null_mean_share'])} "
            f"| {perm['p_at_least_observed']:.3f} "
            f"| {_pct(fin['id_exact'])} | {_pct(fin['id_observed'])} "
            f"| {_pct(fin['cluster_observed'])} |"
        )
    n = result["nces_ccd_wa"]
    lines += [
        "",
        f"NCES CCD (held_out_3): card {n['card']}, remaining {n['remaining']} "
        f"({_pct(n['remaining_share'])}). 99% Clopper-Pearson bound "
        f"{_pct(n['clopper_pearson_99'])}; 99% finite-population bound "
        f"{_pct(n['finite_99'])}. Both cover the remaining share. Exact probability, over "
        "random 60-ID samples of these 326 IDs, that the rest exceeds the bound: "
        f"{_pct(n['exact_exceed_clopper-pearson'])} (Clopper-Pearson), "
        f"{_pct(n['exact_exceed_finite'])} (finite), against 1%.",
        "",
        "## The shipped guidance: 60 IDs sampled, 99% bound used for the rest",
        "",
        "| IDs | disputes | Clopper-Pearson: P(rest exceeds) | mean bound "
        "| finite: P(rest exceeds) | mean bound |",
        "|---|---|---|---|---|---|",
        *[
            f"| {g['ids']} | {g['disputes']} ({_pct(g['disputes'] / g['ids'])}) "
            f"| {100 * g['clopper-pearson']['exceed']:.2f}% "
            f"| {_pct(g['clopper-pearson']['mean_bound'])} "
            f"| {100 * g['finite']['exceed']:.2f}% | {_pct(g['finite']['mean_bound'])} |"
            for g in result["guidance_grid_99"]
        ],
        "",
        "Panels and rules with no disputes (every share 0) are in `results.json`.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--permutations", type=int, default=10_000)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args(argv)
    result = analyse(args.permutations)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "results.json").write_text(json.dumps(result, indent=1) + "\n")
    (args.out / "results.md").write_text(markdown(result))
    print(markdown(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
