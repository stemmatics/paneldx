"""Aggregation and uncertainty for benchmark results.

Enforces two rules from validation/protocol/protocol.md: statuses are never
ranked, and rates aggregate by corruption procedure, then dataset, then family
before any interval is computed.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from itertools import pairwise

import numpy as np

from paneldx.verify import DAMAGE_REASONS

STATUSES = ("pass", "warn", "inconclusive", "fail")
# Three acceptances, named apart (0.7.1, publication review item 10):
# - pass or warn: what an exit code lets through (`PASS_OR_WARN`, status only);
# - unsafe acceptance: `pass`, or `warn` naming no damage (`is_unsafe`);
# - pass only: what gate H2 of held_out_3 was registered on (locked_070).
PASS_OR_WARN = ("pass", "warn")
SAFE_STOP = ("fail", "inconclusive")

# A `warn` is not one thing. One kind says the evidence *for* the key is thin
# (`weak_support`, `persistence_only`); a pipeline that proceeds on it has
# accepted a key the data did not support, and that is unsafe acceptance. The
# other kind says there is evidence *against* the key (`partial_discontinuity`);
# that is a flag, and a flag is a safe stop. Scoring both the same, as the
# tuple above does, made the headline blind to the engine learning to flag.
# v0.5.0 had no such reasons, so its `warn` stays acceptance when compared.
# The warn reasons that are evidence against the key, read from the
# verification contract itself (paneldx.verify.DAMAGE_REASONS) so the harness
# and the tool cannot disagree. Until 3.30.8 this was a hand-copied set holding
# only partial_discontinuity, and the harness scored a
# warn / no_linkage_information as an unsafe acceptance.
EVIDENCE_AGAINST = frozenset(DAMAGE_REASONS)


def is_unsafe(status: str, reason: str | None = None) -> bool:
    """Whether a verdict lets a broken key through."""
    if status == "pass":
        return True
    return status == "warn" and reason not in EVIDENCE_AGAINST


def is_flagged(status: str, reason: str | None = None) -> bool:
    """Whether a verdict stopped on evidence against the key."""
    return status == "fail" or (status == "warn" and reason in EVIDENCE_AGAINST)


def status_counts(statuses: Iterable[str]) -> dict[str, int]:
    counted = Counter(statuses)
    unknown = set(counted) - set(STATUSES)
    if unknown:
        raise ValueError(f"unknown status(es): {sorted(unknown)}")
    return {status: int(counted.get(status, 0)) for status in STATUSES}


def rates(counts: dict[str, int]) -> dict[str, float | int | None]:
    """The two rates, always returned beside the counts that produced them.

    A rate alone cannot tell a tool that rejected a broken key from one that
    declined to look at it, so nothing here ever returns a bare proportion.
    """
    runs = sum(counts[status] for status in STATUSES)
    if not runs:
        return {**counts, "runs": 0, "pass_or_warn_rate": None, "safe_stop_rate": None}
    accepted = sum(counts[status] for status in PASS_OR_WARN)
    return {
        **counts,
        "runs": runs,
        "pass_or_warn_rate": accepted / runs,
        "safe_stop_rate": sum(counts[status] for status in SAFE_STOP) / runs,
    }


def summarise(statuses: Iterable[str]) -> dict[str, float | int | None]:
    return rates(status_counts(statuses))


def mean_of_group_means(groups: dict[str, list], predicate) -> float | None:
    """Average within each group, then across groups.

    Without this the aggregate is a case-weighted mixture: `partial_corruption`
    contributes six levels and `positional_rekey` one, so the headline rate
    mostly reflects how many levels each procedure happens to declare rather
    than how the tool behaves.
    """
    per_group = [
        float(np.mean([predicate(item) for item in items])) for items in groups.values() if items
    ]
    return float(np.mean(per_group)) if per_group else None


def _pair(item) -> tuple[str, str | None]:
    """Groups may hold bare statuses or (status, reason) pairs."""
    return (item, None) if isinstance(item, str) else (item[0], item[1])


def unsafe_acceptance(groups: dict[str, list]) -> float | None:
    """Unsafe acceptance, weighting each corruption procedure equally."""
    return mean_of_group_means(groups, lambda item: is_unsafe(*_pair(item)))


def flag_rate(groups: dict[str, list]) -> float | None:
    """Share stopped on evidence against the key, procedure-weighted.

    The complement of unsafe acceptance would count abstention as success.
    This counts only the cases where the tool said something was wrong.
    """
    return mean_of_group_means(groups, lambda item: is_flagged(*_pair(item)))


def inconclusive_rate(groups: dict[str, list]) -> float | None:
    """Inconclusive, weighting each corruption procedure equally.

    Reported next to unsafe acceptance under the same weighting: a tool can
    drive acceptance to zero by declining to judge, and the two rates only mean
    something together.
    """
    return mean_of_group_means(groups, lambda item: _pair(item)[0] == "inconclusive")


def by_family(dataset_values: dict[str, float], families: dict[str, str]) -> dict[str, float]:
    """Collapse per-dataset values to one value per family."""
    grouped: dict[str, list[float]] = defaultdict(list)
    for dataset, value in dataset_values.items():
        if value is None:
            continue
        grouped[families[dataset]].append(value)
    return {family: float(np.mean(values)) for family, values in sorted(grouped.items())}


def bootstrap_interval(
    values: Sequence[float],
    *,
    n_resamples: int = 10_000,
    seed: int = 0,
    confidence: float = 0.95,
) -> dict[str, float | int | None]:
    """Percentile bootstrap over families.

    Families are resampled, not runs. With six families the interval is wide;
    that width is the result.
    """
    values = [float(v) for v in values if v is not None]
    k = len(values)
    if not k:
        return {"point": None, "low": None, "high": None, "k": 0, "n_resamples": 0}
    point = float(np.mean(values))
    if k == 1:
        return {"point": point, "low": None, "high": None, "k": 1, "n_resamples": 0}

    rng = np.random.default_rng(seed)
    draws = rng.choice(np.asarray(values), size=(n_resamples, k), replace=True).mean(axis=1)
    tail = (1 - confidence) / 2
    return {
        "point": point,
        "low": float(np.quantile(draws, tail)),
        "high": float(np.quantile(draws, 1 - tail)),
        "k": k,
        "n_resamples": n_resamples,
    }


def wilson_interval(successes: int, n: int, *, confidence: float = 0.95) -> dict:
    """Wilson score interval, valid only for one independent binary outcome per
    family. Anything averaged over runs must use the bootstrap instead."""
    if n <= 0:
        return {"point": None, "low": None, "high": None, "n": 0}
    if not 0 <= successes <= n:
        raise ValueError(f"{successes} successes out of {n}")
    # 1.959963985 is the two-sided normal quantile at 95%; kept explicit so the
    # confidence level cannot silently disagree with the constant.
    z = {0.95: 1.959963985, 0.99: 2.5758293035}.get(confidence)
    if z is None:
        raise ValueError(f"no z value recorded for confidence {confidence}")
    p = successes / n
    denominator = 1 + z**2 / n
    centre = (p + z**2 / (2 * n)) / denominator
    half = z * math.sqrt(p * (1 - p) / n + z**2 / (4 * n**2)) / denominator
    return {
        "point": p,
        "low": max(0.0, centre - half),
        "high": min(1.0, centre + half),
        "n": n,
        "successes": successes,
    }


def sensitivity(levels: dict[float, float]) -> dict:
    """Check that unsafe acceptance never rises as corruption rises.

    Stated on proportions, not on a rank: more damage must not make the tool
    more willing to accept the key, and a flat curve is a reported failure of
    sensitivity rather than a pass.
    """
    ordered = sorted(levels)
    series = [levels[level] for level in ordered]
    if len(series) < 2:
        return {"levels": ordered, "series": series, "monotone": None, "moves": None, "ok": None}
    monotone = all(later <= earlier + 1e-12 for earlier, later in pairwise(series))
    moves = series[-1] < series[0] - 1e-12
    return {
        "levels": ordered,
        "series": series,
        "monotone": monotone,
        "moves": moves,
        "ok": bool(monotone and moves),
    }
