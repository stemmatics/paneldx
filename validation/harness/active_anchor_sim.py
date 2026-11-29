"""Simulation study for Stage 2 (paneldx.active_anchor): validity and power at small budgets.

What it measures, for each AI quality (adversarial, useless, weak, strong), budget,
damage share and source error:

- false fail on a correct key (must stay <= alpha whatever the AI does);
- detection (fail) rate on damaged keys;
- verified rate on a clean key, and false-verified rate at the claim line;
- bias of the active-inference estimate and coverage of its approximate interval;
- for comparison, "suspects first": ask only the top-k suspects and fail on the
  same exact binomial test, plus the naive damage share read off that list;
- the two AI sampling rules side by side: ``aim="detect"`` (in proportion to
  suspicion) against ``aim="estimate"`` (sqrt(s(1-s)), variance-optimal in active
  inference), and both against a uniform sample of the same expected size;
- false verified when the source errs one way only: it misses real damage at the
  stated rate and never raises a false alarm, the case a symmetric-error argument
  does not cover;
- every cell under both fail rules: the default (valid for a source wrong on fixed
  IDs that the AI may know) and ``independent_errors=True`` (valid only when the
  source's errors are independent of which IDs were asked);
- false fail on a correct key whose source disputes fixed IDs, with an AI that
  points exactly at them: the case the second rule cannot survive.

Planted truth is synthetic by design: the guarantees are about the sampling and
the decision rules, which see only IDs, scores and yes/no answers. Real-source
answers are a separate test (validation/harness/real_source_anchor.py).

    python validation/harness/active_anchor_sim.py \
        --out validation/results/experiments/active_anchor
"""

from __future__ import annotations

import argparse
import itertools
import json
import time
from pathlib import Path

import numpy as np

from paneldx.active_anchor import FAIL, VERIFIED, binomial_tail, design, estimate

N = 400
ALPHA = 0.05
VERIFY_SHARE = 0.10
QUALITIES = {"adversarial": -3.0, "useless": 0.0, "weak": 1.0, "strong": 3.0}
AIS = ["none", *QUALITIES]
ERRORS = (0.0, 0.05)
SHARES = (0.0, 0.05, 0.10, 0.20)
BUDGETS = (10, 20, 30, 60)
RULES = ("robust", "independent")


def truth(share: float, rng) -> np.ndarray:
    y = np.zeros(N, dtype=bool)
    y[rng.choice(N, int(round(share * N)), replace=False)] = True
    return y


def scores(y: np.ndarray, quality: float, rng) -> np.ndarray:
    logit = quality * (y.astype(float) * 2 - 1) + rng.normal(0, 1, len(y))
    return np.asarray(1 / (1 + np.exp(-logit)), dtype=float)


def auc(y: np.ndarray, s: np.ndarray) -> float:
    pos, neg = s[y], s[~y]
    if len(pos) == 0 or len(neg) == 0:
        return float("nan")
    return float((pos[:, None] > neg[None, :]).mean() + 0.5 * (pos[:, None] == neg[None, :]).mean())


def lookups(
    ids_mask: np.ndarray, y: np.ndarray, error: float, rng, miss: float | None = None
) -> np.ndarray:
    """Answer per ID (True = 'not one entity'), only meaningful where ids_mask is True.

    By default the source errs symmetrically at ``error``. With ``miss`` set, a damaged
    ID is answered "one entity" with probability ``miss`` and a correct ID is answered
    "not one entity" with probability ``error``.
    """
    u = rng.random(len(y))
    answer = y ^ (u < error) if miss is None else np.where(y, u >= miss, u < error)
    return np.where(ids_mask, answer, False)


def _suspects_first(s: np.ndarray, y: np.ndarray, budget: int, error: float, rng):
    """Ask only the top-``budget`` suspects; fail on the same exact test."""
    top = np.zeros(N, dtype=bool)
    top[np.argsort(-s)[:budget]] = True
    n_no = int(lookups(top, y, error, rng)[top].sum())
    return binomial_tail(n_no, budget, error) <= ALPHA, n_no / budget


def _one(quality, error, share, budget, rng, aim="detect", miss=None, rule="robust") -> dict:
    """One simulated anchor: draw truth and scores, design, answer, score."""
    y = truth(share, rng)
    s = None if quality is None else scores(y, quality, rng)
    d = design(range(N), s, budget=budget, seed=int(rng.integers(1 << 31)), aim=aim)
    ans = lookups(d.asked, y, error, rng, miss=miss)
    stated = error if miss is None else max(error, miss)
    res = estimate(
        d,
        {i: bool(ans[i]) for i in np.flatnonzero(d.asked)},
        source_error=stated,
        alpha=ALPHA,
        verify_share=VERIFY_SHARE,
        independent_errors=rule == "independent",
    )
    lo, hi = res.approx_interval
    out = {
        "fail": res.verdict == FAIL,
        "verified": res.verdict == VERIFIED,
        "theta_hat": res.theta_hat,
        "covered": lo <= share <= hi,
        "auc": auc(y, s) if s is not None and share > 0 else float("nan"),
    }
    if s is not None and aim == "detect" and miss is None:
        out["top_fail"], out["naive"] = _suspects_first(s, y, budget, error, rng)
    return out


def _cell(reps, rng, ai, error, share, budget, aim="detect", miss=None, rule="robust") -> dict:
    quality = QUALITIES.get(ai)
    draws = [_one(quality, error, share, budget, rng, aim, miss, rule) for _ in range(reps)]
    est = np.array([d["theta_hat"] for d in draws])
    aucs = np.array([d["auc"] for d in draws])
    row = {
        "ai": ai,
        "rule": rule,
        "aim": aim,
        "source_error": error,
        "miss_rate": error if miss is None else miss,
        "damaged_share": share,
        "budget": budget,
        "reps": reps,
        "fail_rate": float(np.mean([d["fail"] for d in draws])),
        "verified_rate": float(np.mean([d["verified"] for d in draws])),
        "estimate_mean": float(est.mean()),
        "estimate_sd": float(est.std()),
        "approx_interval_coverage": float(np.mean([d["covered"] for d in draws])),
        "mean_auc": None if np.all(np.isnan(aucs)) else float(np.nanmean(aucs)),
    }
    if "top_fail" in draws[0]:
        row["suspects_first_fail_rate"] = float(np.mean([d["top_fail"] for d in draws]))
        row["suspects_first_naive_share_mean"] = float(np.mean([d["naive"] for d in draws]))
    return row


def _aligned(reps, rng, disputed_share: float, budget: int, rule: str) -> dict:
    """Correct key; the source says "no" on fixed IDs every time; the AI points at them."""
    disputed = np.zeros(N, dtype=bool)
    disputed[: int(round(disputed_share * N))] = True
    fails = 0
    for _ in range(reps):
        d = design(range(N), disputed.astype(float), budget=budget, seed=int(rng.integers(1 << 31)))
        res = estimate(
            d,
            {i: bool(disputed[i]) for i in np.flatnonzero(d.asked)},
            source_error=0.05,
            alpha=ALPHA,
            verify_share=VERIFY_SHARE,
            independent_errors=rule == "independent",
        )
        fails += res.verdict == FAIL
    return {
        "aligned": True,
        "rule": rule,
        "disputed_share": disputed_share,
        "budget": budget,
        "reps": reps,
        "fail_rate": fails / reps,
    }


def run(reps: int, seed: int) -> list[dict]:
    rng = np.random.default_rng(seed)
    rows = [
        _cell(reps, rng, ai, e, share, b, rule=rule)
        for rule, ai, e, share, b in itertools.product(RULES, AIS, ERRORS, SHARES, BUDGETS)
    ]
    # The variance-optimal rule, on the cells where it could differ: an AI with signal.
    # Under the independent-errors test, where the AI part's answers carry the power.
    rows += [
        _cell(reps, rng, ai, 0.05, share, b, aim="estimate", rule="independent")
        for ai, share, b in itertools.product(("weak", "strong"), SHARES[1:], BUDGETS)
    ]
    rows += [
        _aligned(reps, rng, ds, b, rule)
        for rule, ds, b in itertools.product(RULES, (0.025, 0.05), BUDGETS)
    ]
    # One-sided source: misses damage at 5%, never a false alarm. At the claim line,
    # verified must still be reached at most alpha of the time.
    rows += [
        _cell(reps, rng, ai, 0.0, VERIFY_SHARE, b, miss=0.05)
        for ai, b in itertools.product(("none", "strong"), (60, 120, 200))
    ]
    return rows


def _pick(rows, **want) -> list[dict]:
    """Rows matching every field in ``want``, by budget; default aim detect, symmetric error,
    robust rule."""
    want.setdefault("aim", "detect")
    want.setdefault("rule", "robust")
    if "miss_rate" not in want and "source_error" in want:
        want["miss_rate"] = want["source_error"]
    hit = [r for r in rows if all(r.get(k) == v for k, v in want.items())]
    return sorted(hit, key=lambda r: r["budget"])


def _false_fail_table(rows, rule) -> list[str]:
    lines = [
        f"## False fail on a correct key, {rule} rule (damaged share 0; must be <= 0.05)\n",
        "| AI | source error | budget 10 | 20 | 30 | 60 |",
        "|---|---|---|---|---|---|",
    ]
    for ai, e in itertools.product(AIS, ERRORS):
        r = _pick(rows, ai=ai, source_error=e, damaged_share=0.0, rule=rule)
        lines.append(f"| {ai} | {e:.0%} | " + " | ".join(f"{x['fail_rate']:.3f}" for x in r) + " |")
    return lines


def _detection_cell(x: dict) -> str:
    top = x.get("suspects_first_fail_rate")
    return f"{x['fail_rate']:.2f}" + ("" if top is None else f" [{top:.2f}]")


def _detection_table(rows, e: float, rule: str) -> list[str]:
    lines = [
        f"\n## Detection (fail rate), {rule} rule, source error {e:.0%}: "
        "active design vs suspects-first (in brackets)\n",
        "| AI (mean AUC) | damaged share | budget 10 | 20 | 30 | 60 |",
        "|---|---|---|---|---|---|",
    ]
    for ai, share in itertools.product(AIS, SHARES[1:]):
        r = _pick(rows, ai=ai, source_error=e, damaged_share=share, rule=rule)
        a = r[0]["mean_auc"]
        cells = " | ".join(_detection_cell(x) for x in r)
        lines.append(f"| {ai} ({'-' if a is None else f'{a:.2f}'}) | {share:.0%} | {cells} |")
    return lines


def _estimate_table(rows) -> list[str]:
    lines = [
        "\n## Estimate of the damaged share (active inference) vs naive share from "
        "suspects-first, budget 30, source error 5%\n",
        "| AI | true share | active estimate (mean ± sd) | approx-interval coverage "
        "| suspects-first naive share |",
        "|---|---|---|---|---|",
    ]
    for ai, share in itertools.product(AIS, SHARES):
        x = _pick(rows, ai=ai, source_error=0.05, damaged_share=share, budget=30)[0]
        naive = x.get("suspects_first_naive_share_mean")
        lines.append(
            f"| {ai} | {share:.0%} | {x['estimate_mean']:.3f} ± {x['estimate_sd']:.3f} "
            f"| {x['approx_interval_coverage']:.2f} | {'-' if naive is None else f'{naive:.3f}'} |"
        )
    return lines


def _verified_table(rows) -> list[str]:
    lines = [
        f"\n## Verified (< {VERIFY_SHARE:.0%} mislinked) on a clean key, "
        f"and false-verified at {VERIFY_SHARE:.0%} damage\n",
        "| AI | source error | clean: budget 10 | 20 | 30 | 60 | at 10% damage: budget 60 |",
        "|---|---|---|---|---|---|---|",
    ]
    for ai, e in itertools.product(("none", "strong", "adversarial"), ERRORS):
        clean = _pick(rows, ai=ai, source_error=e, damaged_share=0.0)
        fv = _pick(rows, ai=ai, source_error=e, damaged_share=VERIFY_SHARE, budget=60)[0]
        cells = " | ".join(f"{x['verified_rate']:.2f}" for x in clean)
        lines.append(f"| {ai} | {e:.0%} | {cells} | {fv['verified_rate']:.3f} |")
    return lines


def _aim_table(rows) -> list[str]:
    lines = [
        "\n## Detection by sampling rule, independent-errors rule, source error 5%: "
        "uniform (no AI) | "
        "aim=detect (s) | aim=estimate (sqrt(s(1-s)))\n",
        "| AI | damaged share | budget 10 | 20 | 30 | 60 |",
        "|---|---|---|---|---|---|",
    ]
    for ai, share in itertools.product(("weak", "strong"), SHARES[1:]):
        kw = {"source_error": 0.05, "damaged_share": share, "rule": "independent"}
        uni = _pick(rows, ai="none", **kw)
        det = _pick(rows, ai=ai, **kw)
        est = _pick(rows, ai=ai, aim="estimate", **kw)
        cells = " | ".join(
            f"{u['fail_rate']:.2f} / {d['fail_rate']:.2f} / {x['fail_rate']:.2f}"
            for u, d, x in zip(uni, det, est, strict=True)
        )
        lines.append(f"| {ai} | {share:.0%} | {cells} |")
    return lines


def _one_sided_table(rows) -> list[str]:
    lines = [
        f"\n## False verified at {VERIFY_SHARE:.0%} damage when the source misses damage at 5% "
        "and never raises a false alarm (stated error 5%; must be <= 0.05)\n",
        "| AI | budget 60 | 120 | 200 |",
        "|---|---|---|---|",
    ]
    for ai in ("none", "strong"):
        r = _pick(rows, ai=ai, source_error=0.0, miss_rate=0.05, damaged_share=VERIFY_SHARE)
        lines.append(f"| {ai} | " + " | ".join(f"{x['verified_rate']:.3f}" for x in r) + " |")
    return lines


def _aligned_table(rows) -> list[str]:
    lines = [
        "\n## False fail on a correct key whose source disputes fixed IDs, the AI pointing "
        "exactly at them (stated error 5%; must be <= 0.05)\n",
        "| rule | disputed share | budget 10 | 20 | 30 | 60 |",
        "|---|---|---|---|---|---|",
    ]
    for rule, ds in itertools.product(RULES, (0.025, 0.05)):
        r = sorted(
            [
                x
                for x in rows
                if x.get("aligned") and x["rule"] == rule and x["disputed_share"] == ds
            ],
            key=lambda x: x["budget"],
        )
        lines.append(
            f"| {rule} | {ds:.1%} | " + " | ".join(f"{x['fail_rate']:.3f}" for x in r) + " |"
        )
    return lines


def table(rows: list[dict]) -> str:
    lines = []
    for rule in RULES:
        lines += _false_fail_table(rows, rule)
    lines += _aligned_table(rows)
    for rule, e in itertools.product(RULES, ERRORS):
        lines += _detection_table(rows, e, rule)
    lines += _estimate_table(rows)
    lines += _verified_table(rows)
    lines += _aim_table(rows)
    lines += _one_sided_table(rows)
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="validation/results/experiments/active_anchor")
    ap.add_argument("--reps", type=int, default=1000)
    ap.add_argument("--seed", type=int, default=20261129)
    a = ap.parse_args()
    t0 = time.time()
    rows = run(a.reps, a.seed)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    meta = {
        "n_ids": N,
        "alpha": ALPHA,
        "reps": a.reps,
        "seed": a.seed,
        "seconds": round(time.time() - t0, 1),
    }
    (out / "results.json").write_text(json.dumps({"meta": meta, "rows": rows}, indent=1))
    head = (
        f"# Stage 2 active-anchor simulation\n\n{N} IDs, alpha {ALPHA}, {a.reps} reps per cell, "
        f"seed {a.seed}, {meta['seconds']} s.\n\n"
    )
    (out / "results.md").write_text(head + table(rows) + "\n")
    print(head + table(rows))


if __name__ == "__main__":
    main()
