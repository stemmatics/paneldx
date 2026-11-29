"""Score every proposed transition on its own, instead of averaging an entity.

Preregistered in protocol 3.26.0. The continuity measure compresses an entity's
whole history to one number, which hides a damaged minority inside a mostly
clean entity and confuses a naturally restless entity with a broken one. Here
each proposed step - this row in one period to that row in the next, under the
supplied key - gets a comparison vector, and two latent groups are estimated:
transitions that look like the same thing continuing, and transitions that look
like two strangers placed under one label.

The stranger group is not guessed. Random pairs of rows from adjacent periods
that belong to *different* entities are strangers by construction, and they
supply that distribution directly. The genuine group is learned from the
proposed transitions themselves, by expectation-maximisation with the stranger
component held fixed. No corruption label is used anywhere; the benchmark's row
provenance is consulted only afterwards, to score the result.

This is not relinking. No replacement identity is proposed or searched for.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .periods import period_positions

# How many rows from the destination period each proposed transition is ranked
# against. The rank among a random sample estimates the rank among all
# alternatives; the full comparison is 115,896,526 pairs on online_retail_ii.
ALTERNATIVES = 20
# A column is read as categorical when fewer than this share of its values are
# numbers.
NUMERIC_SHARE = 0.9
EM_ROUNDS = 100
EM_TOLERANCE = 1e-6
# Floor on a variance, so a feature that is constant in one group cannot make
# every likelihood infinite.
VARIANCE_FLOOR = 1e-6


@dataclass
class Transitions:
    """Every proposed transition's comparison vector, and where it came from."""

    features: np.ndarray
    names: list[str]
    entity: np.ndarray
    from_row: np.ndarray
    to_row: np.ndarray
    # Transitions that exist under the key but could not be featurised, counted
    # rather than dropped.
    unmeasurable: int = 0

    def __len__(self) -> int:
        return len(self.from_row)


@dataclass
class TransitionFit:
    """Two latent groups over proposed transitions, and each one's posterior."""

    stranger_share: float
    posterior: np.ndarray  # P(stranger | features), one per proposed transition
    converged: bool
    rounds: int
    n_proposed: int
    n_strangers: int
    unmeasurable: int
    note: str = ""
    names: list[str] = field(default_factory=list)

    @property
    def measured(self) -> bool:
        return self.n_proposed > 0 and np.isfinite(self.stranger_share)


def _split_columns(frame: pd.DataFrame, columns: list[str]) -> tuple[list[str], list[str]]:
    numeric: list[str] = []
    categorical: list[str] = []
    for column in columns:
        values = pd.to_numeric(frame[column], errors="coerce")
        share = values.notna().mean() / max(frame[column].notna().mean(), 1e-12)
        (numeric if share >= NUMERIC_SHARE else categorical).append(column)
    return numeric, categorical


def _adjacent_pairs(entity: np.ndarray, position: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Row indices (from, to) of every same-entity step one period apart."""
    order = np.lexsort((position, entity))
    e, p = entity[order], position[order]
    step = (e[1:] == e[:-1]) & (p[1:] - p[:-1] == 1)
    return order[:-1][step], order[1:][step]


def _cross_entity_pairs(
    entity: np.ndarray, position: np.ndarray, n: int, rng: np.random.Generator
) -> tuple[np.ndarray, np.ndarray]:
    """Row indices of random pairs one period apart under *different* entities.

    Strangers by construction. Drawn period by period in proportion to how many
    rows each period holds, so the stranger sample has the same time profile as
    the proposed transitions it will be compared with.
    """
    by_period: dict = {}
    for row, pos in enumerate(position):
        by_period.setdefault(pos, []).append(row)
    periods = sorted(by_period)
    pairs_from, pairs_to = [], []
    weights = np.array([len(by_period[p]) for p in periods[:-1] if p + 1 in by_period], dtype=float)
    eligible = [p for p in periods[:-1] if p + 1 in by_period]
    if not eligible or weights.sum() == 0:
        return np.array([], dtype=int), np.array([], dtype=int)
    draws = rng.multinomial(n, weights / weights.sum())
    for period, count in zip(eligible, draws, strict=True):
        a_rows = np.array(by_period[period])
        b_rows = np.array(by_period[period + 1])
        for _ in range(count):
            a = a_rows[rng.integers(len(a_rows))]
            b = b_rows[rng.integers(len(b_rows))]
            if entity[a] != entity[b]:
                pairs_from.append(a)
                pairs_to.append(b)
    return np.array(pairs_from, dtype=int), np.array(pairs_to, dtype=int)


def _featurise(
    frame: pd.DataFrame,
    position: np.ndarray,
    numeric: list[str],
    categorical: list[str],
    a: np.ndarray,
    b: np.ndarray,
    rng: np.random.Generator,
    alternatives: int,
) -> tuple[np.ndarray, list[str]]:
    """The comparison vector for each (a -> b) pair, as preregistered.

    Six kinds of feature, in this order: standardised absolute change per
    numeric field; agreement per categorical field; missingness agreement; time
    gap; the change with the field's usual drift between those two periods
    removed; and the rank of b among random alternatives from its period.
    """
    values = {
        c: pd.to_numeric(frame[c], errors="coerce").to_numpy(dtype="float64") for c in numeric
    }
    spreads = {c: float(np.nanstd(v)) or 1.0 for c, v in values.items()}
    blocks, names = _numeric_blocks(values, spreads, position, numeric, a, b)
    more, more_names = _other_blocks(frame, position, numeric, categorical, a, b)
    blocks += more
    names += more_names
    if numeric:
        blocks.append(
            _alternative_rank(values, spreads, position, numeric, a, b, rng, alternatives)
        )
        names.append("alternative_rank")
    matrix = np.column_stack(blocks) if blocks else np.empty((len(a), 0))
    return matrix, names


def _numeric_blocks(values, spreads, position, numeric, a, b):
    """Features 1 and 5: each field's change, raw and with its usual drift removed.

    log1p of the absolute standardised change, so heavy tails do not own the
    Gaussian. The drift removed in feature 5 is the median change every entity
    showed over that same step, so a field that rises for everyone in one
    period does not make every transition in it look like a stranger.
    """
    blocks, names = [], []
    pair_key = position[a]
    for c in numeric:
        raw = values[c][b] - values[c][a]
        blocks.append(np.log1p(np.abs(raw) / spreads[c]))
        names.append(f"change:{c}")
    for c in numeric:
        raw = values[c][b] - values[c][a]
        drift = pd.Series(raw).groupby(pair_key).transform("median").to_numpy()
        blocks.append(np.log1p(np.abs(raw - drift) / spreads[c]))
        names.append(f"detrended:{c}")
    return blocks, names


def _other_blocks(frame, position, numeric, categorical, a, b):
    """Features 2, 3 and 4: categorical agreement, missingness agreement, time gap."""
    blocks, names = [], []
    for c in categorical:
        col = frame[c].astype(str).to_numpy()
        blocks.append((col[a] == col[b]).astype(float))
        names.append(f"agree:{c}")
    missing = frame[numeric + categorical].isna().to_numpy()
    if missing.shape[1]:
        blocks.append((missing[a] == missing[b]).mean(axis=1))
        names.append("missingness_agreement")
    blocks.append((position[b] - position[a]).astype(float))
    names.append("time_gap")
    return blocks, names


def _alternative_rank(values, spreads, position, numeric, a, b, rng, alternatives) -> np.ndarray:
    standardised = np.column_stack([values[c] / spreads[c] for c in numeric])
    standardised = np.where(np.isfinite(standardised), standardised, 0.0)
    rows_in: dict = {}
    for row, pos in enumerate(position):
        rows_in.setdefault(pos, []).append(row)
    rank = np.full(len(a), np.nan)
    for i, (src, dst) in enumerate(zip(a, b, strict=True)):
        pool = rows_in.get(position[dst], [])
        pool = [r for r in pool if r != dst]
        if len(pool) < 2:
            continue
        drawn = rng.choice(pool, size=min(alternatives, len(pool)), replace=False)
        here = standardised[src]
        own = np.linalg.norm(standardised[dst] - here)
        others = np.linalg.norm(standardised[drawn] - here, axis=1)
        rank[i] = float((others < own).mean())
    return rank


def transition_features(
    frame: pd.DataFrame,
    entity: pd.Series,
    time: pd.Series,
    columns: list[str],
    *,
    alternatives: int = ALTERNATIVES,
    random_state: int = 0,
) -> Transitions:
    """Every proposed transition under the supplied key, featurised."""
    frame = frame.reset_index(drop=True)
    ent = entity.to_numpy()
    pos = period_positions(time.reset_index(drop=True)).to_numpy()
    numeric, categorical = _split_columns(frame, columns)
    a, b = _adjacent_pairs(ent, pos)
    rng = np.random.default_rng(random_state)
    matrix, names = _featurise(frame, pos, numeric, categorical, a, b, rng, alternatives)
    ok = np.isfinite(matrix).all(axis=1) if matrix.size else np.zeros(len(a), dtype=bool)
    return Transitions(
        features=matrix[ok],
        names=names,
        entity=ent[a][ok],
        from_row=a[ok],
        to_row=b[ok],
        unmeasurable=int((~ok).sum()),
    )


def stranger_features(
    frame: pd.DataFrame,
    entity: pd.Series,
    time: pd.Series,
    columns: list[str],
    n: int,
    *,
    alternatives: int = ALTERNATIVES,
    random_state: int = 0,
) -> np.ndarray:
    """Comparison vectors for random cross-entity pairs: strangers by construction."""
    frame = frame.reset_index(drop=True)
    ent = entity.to_numpy()
    pos = period_positions(time.reset_index(drop=True)).to_numpy()
    numeric, categorical = _split_columns(frame, columns)
    rng = np.random.default_rng(random_state + 1)
    a, b = _cross_entity_pairs(ent, pos, n, rng)
    if not len(a):
        return np.empty((0, 0))
    matrix, _ = _featurise(frame, pos, numeric, categorical, a, b, rng, alternatives)
    return np.asarray(matrix[np.isfinite(matrix).all(axis=1)], dtype=float)


def _log_density(x: np.ndarray, mean: np.ndarray, var: np.ndarray) -> np.ndarray:
    var = np.maximum(var, VARIANCE_FLOOR)
    return np.asarray(-0.5 * (np.log(2 * np.pi * var) + (x - mean) ** 2 / var).sum(axis=1))


def _em(x: np.ndarray, s: np.ndarray, share: float) -> tuple[float, np.ndarray, bool, int]:
    """EM with the stranger component fixed at the cross-entity sample's moments."""
    stranger_mean, stranger_var = s.mean(axis=0), s.var(axis=0)
    genuine_mean, genuine_var = x.mean(axis=0), x.var(axis=0)
    log_stranger = _log_density(x, stranger_mean, stranger_var)
    posterior = np.full(len(x), share)
    previous = -np.inf
    for rounds in range(1, EM_ROUNDS + 1):
        log_genuine = _log_density(x, genuine_mean, genuine_var)
        a = np.log(max(share, 1e-12)) + log_stranger
        b = np.log(max(1 - share, 1e-12)) + log_genuine
        top = np.maximum(a, b)
        loglik = float((top + np.log(np.exp(a - top) + np.exp(b - top))).sum())
        posterior = np.exp(a - top) / (np.exp(a - top) + np.exp(b - top))
        weight = 1 - posterior
        total = weight.sum()
        if total <= 0:
            return share, posterior, False, rounds
        genuine_mean = (weight[:, None] * x).sum(axis=0) / total
        genuine_var = (weight[:, None] * (x - genuine_mean) ** 2).sum(axis=0) / total
        share = float(posterior.mean())
        if abs(loglik - previous) < EM_TOLERANCE:
            return share, posterior, True, rounds
        previous = loglik
    return share, posterior, False, EM_ROUNDS


def fit_transition_mixture(
    proposed: np.ndarray, strangers: np.ndarray, *, initial_share: float = 0.1
) -> TransitionFit:
    """Two diagonal Gaussians over the proposed transitions.

    The stranger component's mean and variance are estimated once from the
    cross-entity sample and held fixed - it is a directly observed distribution,
    not a latent one. Expectation-maximisation then estimates the genuine
    component and the mixing share from the proposed transitions alone.
    """
    if proposed.size == 0 or strangers.size == 0 or proposed.shape[1] != strangers.shape[1]:
        return TransitionFit(
            float("nan"),
            np.array([]),
            False,
            0,
            len(proposed),
            len(strangers),
            0,
            note="nothing to fit",
        )
    # Standardise every feature on the pooled sample, so no field dominates
    # the likelihood by its units.
    pooled = np.vstack([proposed, strangers])
    centre, scale = pooled.mean(axis=0), pooled.std(axis=0)
    scale = np.where(scale > 0, scale, 1.0)
    x = (proposed - centre) / scale
    s = (strangers - centre) / scale

    share, posterior, converged, rounds = _em(x, s, initial_share)
    return TransitionFit(
        stranger_share=share,
        posterior=posterior,
        converged=converged,
        rounds=rounds,
        n_proposed=len(proposed),
        n_strangers=len(strangers),
        unmeasurable=0,
    )
