"""Non-linear reconstruction of a target from its features.

`target_leakage` fits a straight line. It catches a target built as a weighted
sum of other columns and misses one built as a product, a ratio, a threshold, a
lookup or a log: `margin = profit / revenue` reconstructs perfectly from the
two columns and a linear fit of it can score well below its warning line. This
check fits gradient-boosted trees instead, which represent those forms and the
interactions between them.

Two choices matter more than the model.

**Whole entities are held out, not rows.** A flexible model scored on rows of
entities it was trained on can reach a high R² by recognising the entity rather
than by reconstructing the target: an entity's fixed traits identify it, and
its target is then remembered, not computed. Training on half the entities and
scoring the other half removes that route. A target that is merely constant
within each entity scores near or below zero here, while a target that is a
function of the row's features scores the same as it would on a row split,
because the function does not depend on which entity it is applied to.

**Not a forward-in-time split.** Trees cannot extrapolate: a feature that grows
over the panel would put the later periods outside the range trained on, and a
genuine leak would score low because of it. Leakage is a property of each row,
so splitting by entity is the split that matches the question.

A high score says the target can be rebuilt from the features. Whether that is
leakage or a strong legitimate relationship is a question about how the columns
were made, which no score answers; the verdicts say "reconstructible", and the
contributors say where to look.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .classify import nonlinear_leakage_status
from .describe import nonlinear_leakage_verdict
from .keys import entity_key
from .optional import require
from .policy import DEFAULT_TRAP_POLICY, TrapPolicy
from .status import INCONCLUSIVE, Status
from .traps import leakage_inputs, linear_r2


@dataclass
class NonlinearLeakageReport:
    """Held-out reconstruction of the target by gradient-boosted trees.

    `r2` is on the target's rank scale (see `normal_scores`); `linear_r2` is a
    straight line on the raw target over the same split, for comparison.
    """

    r2: float = float("nan")
    linear_r2: float = float("nan")
    n_features: int = 0
    n_rows: int = 0
    n_entities: int = 0
    split: str = ""
    top_contributors: list[tuple[str, float]] = field(default_factory=list)
    status: Status = INCONCLUSIVE
    verdict: str = "unknown"

    def __str__(self) -> str:  # pragma: no cover
        rows = [
            f"target reconstructed by trees: R2 = {self.r2:.4f} on its rank scale "
            f"(held out by {self.split or '?'}, {self.n_features} numeric features, "
            f"{self.n_rows:,} rows)",
            f"  straight line on the same split: R2 = {self.linear_r2:.4f}",
        ]
        if self.top_contributors:
            top = ", ".join(f"{n} ({w:.2f})" for n, w in self.top_contributors[:5])
            rows.append(f"  R2 lost when each is shuffled: {top}")
        rows.append(f"  VERDICT  {self.verdict}")
        return "\n".join(rows)


def normal_scores(values: np.ndarray) -> np.ndarray:
    """The target on a rank scale: average ranks mapped to normal quantiles.

    A target that is a function of the features stays one under any
    order-preserving transform, so nothing a leak looks like is lost. What is
    lost is the power of a few extreme rows to decide R²: a ratio such as
    `(revenue - cost) / revenue` has a tail that a tree reconstructs everywhere
    except at the handful of rows that dominate the squared error, and scored on
    its raw scale the leak read 0.64.
    """
    return normal_scores_from(values, values)


def normal_scores_from(reference: np.ndarray, values: np.ndarray) -> np.ndarray:
    """`values` on the rank scale of `reference`: the training rows' scale, applied to any rows.

    The average rank a value takes among `reference` (ties averaged, a value
    between two reference values half-way between their ranks), mapped to normal
    quantiles. On `reference` itself this is `normal_scores` exactly. The
    held-out rows are placed on the training rows' scale, so nothing about the
    held-out targets enters what the model is trained on.
    """
    from scipy.special import ndtri  # scikit-learn depends on scipy

    ordered = np.sort(np.asarray(reference, dtype="float64"))
    values = np.asarray(values, dtype="float64")
    below = np.searchsorted(ordered, values, side="left")
    through = np.searchsorted(ordered, values, side="right")
    ranks = (below + through + 1) / 2
    return np.asarray(ndtri(ranks / (len(ordered) + 1)), dtype="float64")


def _split(n_rows: int, entities: np.ndarray | None, seed: int) -> np.ndarray:
    """Boolean mask of held-out rows: half the entities, or half the rows."""
    rng = np.random.default_rng(seed)
    if entities is None:
        held = np.zeros(n_rows, dtype=bool)
        held[rng.permutation(n_rows)[n_rows // 2 :]] = True
        return held
    unique = np.unique(entities)
    chosen = rng.permutation(unique)[len(unique) // 2 :]
    return np.isin(entities, chosen)


def _r2(y: np.ndarray, predicted: np.ndarray) -> float:
    denominator = float(((y - y.mean()) ** 2).sum())
    if denominator <= 0:
        return float("nan")
    return float(1 - ((y - predicted) ** 2).sum() / denominator)


def _contributors(model, X, y, features, seed, base_r2, limit=5):
    """R² lost on the held-out rows when one feature is shuffled.

    One shuffle per feature, on at most 20,000 rows: the point is to name
    where the reconstruction comes from, not to rank close seconds.
    """
    rng = np.random.default_rng(seed)
    if len(y) > 20_000:
        keep = rng.choice(len(y), 20_000, replace=False)
        X, y = X[keep], y[keep]
        base_r2 = _r2(y, model.predict(X))
    lost = []
    for j, name in enumerate(features):
        shuffled = X.copy()
        shuffled[:, j] = rng.permutation(shuffled[:, j])
        lost.append((name, base_r2 - _r2(y, model.predict(shuffled))))
    lost.sort(key=lambda kv: -kv[1])
    return [(n, float(v)) for n, v in lost[:limit]]


def _keys(df: pd.DataFrame, key: str | Sequence[str] | None) -> list[str]:
    keys = [] if key is None else ([key] if isinstance(key, str) else list(key))
    missing = [k for k in keys if k not in df.columns]
    if missing:
        raise KeyError(f"key columns not in frame: {missing}")
    return keys


def _too_small(report: NonlinearLeakageReport, keyed: bool, policy: TrapPolicy) -> str | None:
    """Why the panel is too small for a verdict, or None."""
    if report.n_rows < policy.nonlinear_minimum_rows:
        return (
            f"{report.n_rows:,} complete rows; a tree model needs at least "
            f"{policy.nonlinear_minimum_rows:,} before its held-out score separates a "
            "reconstruction from a strong relationship"
        )
    if keyed and report.n_entities < 2 * policy.nonlinear_minimum_entities:
        return (
            f"{report.n_entities} entities; holding out half needs at least "
            f"{2 * policy.nonlinear_minimum_entities} so each half is more than a handful"
        )
    return None


def _fold_too_small(
    held: np.ndarray, entities: np.ndarray | None, policy: TrapPolicy
) -> str | None:
    """Why one half of the split is too small to train or score on, or None.

    Each half must hold half the minimum rows and, held out by entity, the
    minimum entities: the panel-level minimums are what a verdict needs, and an
    uneven split of whole entities can leave one half short of them.
    """
    for name, mask in (("training", ~held), ("held-out", held)):
        rows = int(mask.sum())
        if rows < policy.nonlinear_minimum_rows // 2:
            return (
                f"the {name} half holds {rows:,} rows; each half needs at least "
                f"{policy.nonlinear_minimum_rows // 2:,}"
            )
        if entities is not None:
            n = len(np.unique(entities[mask]))
            if n < policy.nonlinear_minimum_entities:
                return (
                    f"the {name} half holds {n} entities; each half needs at least "
                    f"{policy.nonlinear_minimum_entities}"
                )
    return None


def _subsample(
    sub: pd.DataFrame, entities: np.ndarray | None, limit: int, seed: int
) -> tuple[pd.DataFrame, np.ndarray | None]:
    """At most about `limit` rows: whole entities when there is a key.

    A random subset keeps the fit to seconds. The score of a row-level function
    does not depend on how many rows past a few thousand it is measured on.
    """
    if len(sub) <= limit:
        return sub, entities
    rng = np.random.default_rng(seed)
    if entities is not None:
        unique = np.unique(entities)
        count = max(1, math.ceil(len(unique) * limit / len(sub)))
        keep = np.isin(entities, rng.permutation(unique)[:count])
    else:
        keep = np.zeros(len(sub), dtype=bool)
        keep[rng.choice(len(sub), limit, replace=False)] = True
    return sub[keep], (entities[keep] if entities is not None else None)


def _fit(
    report: NonlinearLeakageReport,
    sub: pd.DataFrame,
    target: str,
    features: list[str],
    entities: np.ndarray | None,
    seed: int,
    policy: TrapPolicy,
    grouped: bool,
) -> NonlinearLeakageReport:
    """Fit on one half, score the other, and fill the report."""
    from sklearn.ensemble import HistGradientBoostingRegressor

    raw = sub[target].to_numpy(dtype="float64")
    X = sub[features].to_numpy(dtype="float64")
    # Split first: the rank scale is fitted on the training rows alone.
    held = _split(len(raw), entities, seed)
    reason = _fold_too_small(held, entities, policy)
    if reason is not None:
        report.verdict = reason
        return report
    if np.ptp(raw[held]) == 0 or np.ptp(raw[~held]) == 0:
        report.verdict = (
            "target is constant on one half of the split; a reconstruction test "
            "needs variance in the target"
        )
        return report
    y = np.empty(len(raw), dtype="float64")
    y[~held] = normal_scores(raw[~held])
    y[held] = normal_scores_from(raw[~held], raw[held])
    if np.ptp(y[held]) == 0:
        report.verdict = (
            "the held-out targets all take one value on the training rows' rank scale "
            "(they lie between the same two training targets, or beyond the training "
            "range); a reconstruction test needs variance in the scored target"
        )
        return report
    model = HistGradientBoostingRegressor(max_iter=300, early_stopping=False, random_state=seed)
    model.fit(X[~held], y[~held])
    report.r2 = _r2(y[held], model.predict(X[held]))
    if not np.isfinite(report.r2):
        report.verdict = (
            "R2 on the held-out rows is not finite; the screen cannot judge this target"
        )
        return report
    # On the raw target, which is what the linear screen sees.
    report.linear_r2 = linear_r2(raw, X, held)
    report.top_contributors = _contributors(model, X[held], y[held], features, seed, report.r2)
    report.status = nonlinear_leakage_status(report.r2, policy, grouped=grouped)
    report.verdict = nonlinear_leakage_verdict(report, policy)
    return report


def nonlinear_leakage(
    df: pd.DataFrame,
    target: str,
    features: Sequence[str] | None = None,
    *,
    key: str | Sequence[str] | None = None,
    random_state: int = 0,
    policy: TrapPolicy = DEFAULT_TRAP_POLICY,
) -> NonlinearLeakageReport:
    """Screen a numeric target for non-linear reconstruction from its features.

    Needs scikit-learn (`pip install "paneldx[ml]"`). With `key`, whole
    entities are held out; without one, rows are, and because a flexible model
    can then score by recognising entities the verdict is capped at `warn`.
    """
    require("sklearn")
    keys = _keys(df, key)
    inputs = leakage_inputs(df, target, features, policy, extra=keys, purpose="non-linear")
    if inputs.rows is None:
        return NonlinearLeakageReport(n_features=len(inputs.features), verdict=str(inputs.reason))
    sub, features = inputs.rows, inputs.features

    entities = entity_key(sub, keys).to_numpy() if keys else None
    # Sampled before the size rules, so they judge the rows the model will see:
    # a sampling budget below the minimum gives `inconclusive`, never a verdict.
    sub, entities = _subsample(sub, entities, policy.nonlinear_sample_rows, random_state)
    report = NonlinearLeakageReport(
        n_features=len(features),
        n_rows=len(sub),
        n_entities=int(len(np.unique(entities))) if entities is not None else 0,
        split="entity" if keys else "row",
    )
    reason = _too_small(report, bool(keys), policy)
    if reason is not None:
        report.verdict = reason
        return report
    return _fit(report, sub, target, features, entities, random_state, policy, bool(keys))
