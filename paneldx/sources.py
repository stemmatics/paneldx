"""Source cards: a lookup instrument's measured error, so the anchor's e is counted, not asserted.

The anchor (`paneldx.active_anchor`) is exact *given* the source error e: the
``fail`` test needs a bound on how often a lookup raises a false alarm on a
correct ID, the ``verified`` bound a bound on how often it misses a mislinked
one. Protocol 3.33.1 showed what happens when e is assumed rather than
measured: under one lookup rule and tolerance, UN WPP disputed 7.8% of World
Bank economies and 21% of IMF economies whose keys were correct, against the
5% and 10% limits the study's preregistration chose (the software default, and
an allowance for definitional differences). Those limits are the study's, not
error rates the agencies state, and a dispute does not say which source is
wrong.

A **source card** records, for one instrument - a panel family, a second
source, the compared variable and a lookup rule (`paneldx.lookup`, identified by
its ``rule_hash``) - the two rates as measured:

- **false alarms**: of ``n_ids`` IDs whose key is documented correct (trusted),
  how many the lookup answered "not one entity";
- **misses**: of ``n_damaged`` IDs mislinked on purpose (planted damage), how
  many it answered "one entity", per kind of damage.

Each is turned into a one-sided Clopper-Pearson upper bound at confidence
1 - ``delta``. On exactly the IDs the card was measured on, the count is known
and the bound is conservative. The miss bound is the largest over the kinds of
damage planted, because a user does not know which kind their key suffered.

What the bound covers elsewhere depends on how the source errs:

- If each new lookup errs independently at one fixed rate, the bound covers
  that rate with probability 1 - ``delta``, and taking e as the bound, a
  correct key fails with probability at most alpha + delta (a union bound).
- If the disputes are a fixed property of particular IDs (a definitional
  difference that recurs every time the ID is asked), the quantity that
  matters for the IDs not measured is the dispute share among them, a
  finite-population quantity. A binomial bound on the measured IDs is not a
  confidence bound for it: with K disputes among N IDs, fewer disputes in the
  measured half lower the bound and raise the share in the rest. In E1's
  random-ID halvings the Clopper-Pearson bound was exceeded in 1.5-13.5% of
  splits, and the exact hypergeometric probabilities given K (3.4-12.4%)
  reproduce those rates (a post hoc analysis; the preregistered gates are
  unchanged). Regional splits are a different design. The alpha + delta
  argument needs a bound calibrated for the IDs left over: with a simple random
  sample, `finite_population_upper` is one. A card does not use it by default.

`CardUse` and `check_applies` check that a card is used where it was measured
(the declared population name and the lookup rule hash). They cannot check
that the card's bound covers the IDs it is applied to; that is the sampling
question above, and it is the user's to answer.

What a card cannot do: make a bad source good. A card whose false-alarm bound
is 0.5 or more says that this instrument cannot decide anything, and the
anchor refuses it. Clopper-Pearson treats IDs as independent; when a source
disputes many IDs for one shared reason (a vintage change, a regional
definition) its rate on new IDs varies more than that, which is what the
cluster bootstrap (``cluster_bootstrap_upper``) is for.

Refusal: ``check_stated`` raises `SourceCardError` when a stated rate is below
the card's bound. A stated rate above it is allowed (it is stricter).
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Hashable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

FORMAT = "paneldx-source-card"
FORMAT_VERSION = 1
DEFAULT_DELTA = 0.01
CLOPPER_PEARSON = "clopper-pearson"
# The anchor's tests need each rate below one half.
MAX_USABLE_RATE = 0.5


class SourceCardError(ValueError):
    """A stated source error below what a card measured, or a card that cannot be used."""


def _binomial_cdf(k: int, n: int, p: float) -> float:
    """P(X <= k) for X ~ Binomial(n, p), exact (log-space terms)."""
    if k >= n or p <= 0.0:
        return 1.0
    if k < 0 or p >= 1.0:
        return 0.0
    log_p, log_q = math.log(p), math.log1p(-p)
    terms = [
        math.lgamma(n + 1)
        - math.lgamma(i + 1)
        - math.lgamma(n - i + 1)
        + i * log_p
        + (n - i) * log_q
        for i in range(k + 1)
    ]
    top = max(terms)
    return min(1.0, math.exp(top) * sum(math.exp(t - top) for t in terms))


def clopper_pearson_upper(k: int, n: int, delta: float = DEFAULT_DELTA) -> float:
    """One-sided (1 - delta) Clopper-Pearson upper bound on a rate seen k times in n.

    The largest p with P(Binomial(n, p) <= k) >= delta, found by bisection and
    rounded up (the returned value is never below the exact bound). With k = 0
    it is 1 - delta ** (1 / n); with k = n, or n = 0, it is 1.
    """
    if not 0 < delta < 1:
        raise ValueError("delta must be in (0, 1)")
    if n < 0 or not 0 <= k <= max(n, 0):
        raise ValueError(f"need 0 <= k <= n, got k={k}, n={n}")
    if n == 0 or k == n:
        return 1.0
    lo, hi = k / n, 1.0
    for _ in range(200):
        mid = (lo + hi) / 2
        if _binomial_cdf(k, n, mid) > delta:
            lo = mid
        else:
            hi = mid
        if hi - lo < 1e-15:
            break
    return hi


def _hypergeometric_cdf(k: int, population: int, disputes: int, drawn: int) -> float:
    """P(X <= k), X the disputes among ``drawn`` of ``population`` IDs, exact."""
    total = math.comb(population, drawn)
    ways = sum(
        math.comb(disputes, x) * math.comb(population - disputes, drawn - x)
        for x in range(min(k, disputes, drawn) + 1)
    )
    return ways / total


def finite_population_upper(k: int, n: int, population: int, delta: float = DEFAULT_DELTA) -> float:
    """One-sided (1 - delta) upper bound on the dispute share among the IDs *not* measured.

    ``k`` of ``n`` IDs drawn by simple random sampling, without replacement, from
    ``population`` IDs were disputed, and each ID's dispute is fixed: the source
    answers the same whenever it is asked. The largest total K with
    P(X <= k | K) >= delta (X hypergeometric) bounds the disputes in the panel, and
    (K - k) / (population - n) bounds the share left among the other IDs. Unlike
    `clopper_pearson_upper`, it stays valid when the sample is a large part of the
    panel. It does not hold for IDs sampled by region or by convenience, or for a
    source that changes after the measurement.
    """
    if not 0 < delta < 1:
        raise ValueError("delta must be in (0, 1)")
    if not 0 <= k <= n or not 0 < n < population:
        raise ValueError(
            f"need 0 <= k <= n and 0 < n < population, got k={k}, n={n}, population={population}"
        )
    low, high = k, k + population - n
    while low < high:
        mid = (low + high + 1) // 2
        if _hypergeometric_cdf(k, population, mid, n) >= delta:
            low = mid
        else:
            high = mid - 1
    return (low - k) / (population - n)


def cluster_bootstrap_upper(
    flags: Sequence[bool] | np.ndarray,
    clusters: Sequence[Hashable],
    delta: float = DEFAULT_DELTA,
    draws: int = 10_000,
    seed: int = 0,
) -> float:
    """(1 - delta) percentile of the pooled rate over clusters resampled with replacement.

    For IDs that err together within a declared cluster (a region, a block of
    years): each draw takes as many clusters as there are, with replacement, and
    pools their IDs. With no flagged ID at all every draw is 0, which certifies
    nothing about new IDs; use `clopper_pearson_upper` then.
    """
    if not 0 < delta < 1:
        raise ValueError("delta must be in (0, 1)")
    f = np.asarray(flags, dtype=float)
    if len(f) == 0 or len(f) != len(clusters):
        raise ValueError("flags and clusters must be non-empty and of equal length")
    _, inverse = np.unique(np.asarray([str(c) for c in clusters]), return_inverse=True)
    size = np.bincount(inverse).astype(float)
    hits = np.bincount(inverse, weights=f)
    rng = np.random.default_rng(seed)
    pick = rng.integers(0, len(size), size=(draws, len(size)))
    rates = hits[pick].sum(axis=1) / size[pick].sum(axis=1)
    return float(np.quantile(rates, 1.0 - delta, method="higher"))


@dataclass(frozen=True)
class SourceCard:
    """One lookup instrument's measured error rates and where they were measured."""

    card_id: str
    panel: str  # panel family / manifest id whose IDs were checked
    panel_issuer: str
    source: str  # issuer and vintage of the second source
    variable: str
    rule: Mapping  # paneldx.lookup.LookupRule.describe()
    rule_hash: str
    split: str  # e.g. "development", "held_out_2 (opened and spent at 3.33.1)"
    n_ids: int
    false_alarms: int
    n_damaged: int | None
    misses: int | None
    false_alarm_ucb: float
    miss_ucb: float | None
    delta: float = DEFAULT_DELTA
    method: str = CLOPPER_PEARSON
    false_alarm_ids: tuple[str, ...] = ()
    # Planted damage per kind: cell -> {"n": damaged IDs, "misses": answered "one entity"}.
    miss_by_cell: Mapping[str, Mapping[str, int]] = field(default_factory=dict)
    data: Mapping = field(default_factory=dict)  # vintages and SHA-256s
    measured_from: Mapping = field(default_factory=dict)  # committed results it was built from
    notes: str = ""

    @property
    def false_alarm_rate(self) -> float:
        """The measured share (exact on the IDs it was measured on)."""
        return self.false_alarms / self.n_ids if self.n_ids else float("nan")

    @property
    def miss_rate(self) -> float | None:
        if self.misses is None or not self.n_damaged:
            return None
        return self.misses / self.n_damaged

    def bounds(self, delta: float) -> tuple[float, float | None]:
        """(false-alarm, miss) upper bounds at another confidence, from the same counts."""
        fa = clopper_pearson_upper(self.false_alarms, self.n_ids, delta)
        return fa, worst_cell_upper(self.miss_by_cell, delta)

    def usable(self) -> bool:
        """Whether the anchor can run on this card's bounds at all (each below one half)."""
        return self.false_alarm_ucb < MAX_USABLE_RATE and (
            self.miss_ucb is None or self.miss_ucb < MAX_USABLE_RATE
        )

    def summary(self) -> str:
        """One line: the counts and the bounds the anchor takes."""
        fa = f"false alarms {self.false_alarms}/{self.n_ids} (bound {self.false_alarm_ucb:.3f})"
        if self.miss_ucb is None:
            return f"{fa}; misses not measured"
        return f"{fa}; misses {self.misses}/{self.n_damaged} (worst-cell bound {self.miss_ucb:.3f})"


def worst_cell_upper(miss_by_cell: Mapping[str, Mapping[str, int]], delta: float) -> float | None:
    """The largest per-cell Clopper-Pearson bound on the miss rate (None with no cell)."""
    bounds = [
        clopper_pearson_upper(int(c["misses"]), int(c["n"]), delta)
        for c in miss_by_cell.values()
        if int(c["n"]) > 0
    ]
    return max(bounds) if bounds else None


def make_card(
    *,
    card_id: str,
    panel: str,
    panel_issuer: str,
    source: str,
    variable: str,
    rule,
    split: str,
    false_alarm_ids: Sequence[str],
    n_ids: int,
    miss_by_cell: Mapping[str, Mapping[str, int]] | None = None,
    delta: float = DEFAULT_DELTA,
    data: Mapping | None = None,
    measured_from: Mapping | None = None,
    notes: str = "",
) -> SourceCard:
    """A card from counts: the false-alarm IDs among ``n_ids`` trusted IDs, and per
    planted cell the damaged IDs and how many were missed. ``rule`` is a
    `paneldx.lookup.LookupRule`."""
    cells = {
        str(k): {"n": int(v["n"]), "misses": int(v["misses"])}
        for k, v in (miss_by_cell or {}).items()
    }
    if any(not 0 <= c["misses"] <= c["n"] for c in cells.values()):
        raise ValueError("each cell needs 0 <= misses <= n")
    n_damaged = sum(c["n"] for c in cells.values()) if cells else None
    misses = sum(c["misses"] for c in cells.values()) if cells else None
    ids = tuple(sorted(str(i) for i in false_alarm_ids))
    return SourceCard(
        card_id=card_id,
        panel=panel,
        panel_issuer=panel_issuer,
        source=source,
        variable=variable,
        rule=rule.describe(),
        rule_hash=rule.rule_hash(),
        split=split,
        n_ids=int(n_ids),
        false_alarms=len(ids),
        n_damaged=n_damaged,
        misses=misses,
        false_alarm_ucb=clopper_pearson_upper(len(ids), int(n_ids), delta),
        miss_ucb=worst_cell_upper(cells, delta),
        delta=delta,
        false_alarm_ids=ids,
        miss_by_cell=cells,
        data=dict(data or {}),
        measured_from=dict(measured_from or {}),
        notes=notes,
    )


def card_payload(card: SourceCard) -> dict:
    """The card as JSON-ready data, with its format header."""
    body = asdict(card)
    body["false_alarm_ids"] = list(card.false_alarm_ids)
    return {"format": FORMAT, "version": FORMAT_VERSION, **body}


def card_sha256(card: SourceCard) -> str:
    """SHA-256 of the card's canonical JSON: what a design records to bind itself to it."""
    text = json.dumps(card_payload(card), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


def save_card(card: SourceCard, path: str | Path) -> None:
    Path(path).write_text(json.dumps(card_payload(card), indent=1) + "\n", encoding="utf-8")


def load_card(path: str | Path) -> SourceCard:
    """Read a card; refuse a file that is not one, or whose bounds do not follow from its counts."""
    path = Path(path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("format") != FORMAT:
        raise SourceCardError(f"{path.name} is not a paneldx source card")
    if int(payload.get("version", 0)) > FORMAT_VERSION:
        raise SourceCardError(
            f"{path.name} is source-card format {payload['version']}; this paneldx reads "
            f"up to {FORMAT_VERSION}"
        )
    body = {k: v for k, v in payload.items() if k not in ("format", "version")}
    body["false_alarm_ids"] = tuple(body.get("false_alarm_ids", ()))
    card = SourceCard(**body)
    _check_consistent(card, path.name)
    return card


def _check_consistent(card: SourceCard, name: str) -> None:
    """A card's bounds must be what its counts give: a hand-lowered bound is refused."""
    fa, miss = card.bounds(card.delta)
    if not math.isclose(fa, card.false_alarm_ucb, rel_tol=1e-9, abs_tol=1e-12):
        raise SourceCardError(
            f"{name}: false_alarm_ucb {card.false_alarm_ucb} does not follow from "
            f"{card.false_alarms}/{card.n_ids} at delta "
            f"{card.delta} (expected {fa})"
        )
    if card.false_alarms != len(card.false_alarm_ids) and card.false_alarm_ids:
        raise SourceCardError(f"{name}: false_alarms does not match false_alarm_ids")
    if (miss is None) != (card.miss_ucb is None) or (
        miss is not None
        and card.miss_ucb is not None
        and not math.isclose(miss, card.miss_ucb, rel_tol=1e-9, abs_tol=1e-12)
    ):
        raise SourceCardError(
            f"{name}: miss_ucb {card.miss_ucb} does not follow from miss_by_cell at delta "
            f"{card.delta} (expected {miss})"
        )


def check_stated(card: SourceCard, false_alarm: float, miss: float | None = None) -> None:
    """Refuse stated rates below the card's bounds (F1 refusal).

    A stated false-alarm rate below what was measured lets a correct key fail
    more often than alpha; a stated miss rate below it lets a damaged key be
    verified more often than alpha.
    """
    if not card.usable():
        raise SourceCardError(
            f"source card {card.card_id}: {card.summary()}. A bound of "
            f"{MAX_USABLE_RATE} or more means this source and rule cannot fail or verify a "
            f"key; use another source or rule"
        )
    if false_alarm < card.false_alarm_ucb:
        raise SourceCardError(
            f"a source error (false-alarm rate) of {false_alarm:g} is below what source card "
            f"{card.card_id} measured: {card.false_alarms} of {card.n_ids} correct IDs "
            f"disputed, upper bound {card.false_alarm_ucb:.4f} at {1 - card.delta:.0%} "
            f"(Clopper-Pearson). A stated error below the measured one would let a correct "
            f"key fail more often than alpha. State at least {_ceil4(card.false_alarm_ucb)}, "
            f"or leave the source error out to take it from the card"
        )
    if miss is not None and card.miss_ucb is not None and miss < card.miss_ucb:
        raise SourceCardError(
            f"a source error (miss rate) of {miss:g} is below what source card "
            f"{card.card_id} measured: {card.misses} of {card.n_damaged} planted mislinks "
            f"answered 'one entity', worst-cell upper bound {card.miss_ucb:.4f} at "
            f"{1 - card.delta:.0%}. State at least {_ceil4(card.miss_ucb)}, or leave the "
            f"source error out to take it from the card"
        )


def _ceil4(x: float) -> str:
    return f"{math.ceil(x * 10_000) / 10_000:.4f}"


@dataclass(frozen=True)
class CardUse:
    """Where a card is being used: the IDs' population and the lookup rule applied to them.

    `population` is the panel family (or manifest id) the anchored IDs come
    from, as the card's `panel` names one; `rule_hash` is the
    `paneldx.lookup.LookupRule.rule_hash` the lookups follow.
    """

    population: str
    rule_hash: str


def check_applies(card: SourceCard, use: CardUse | None) -> None:
    """Refuse a card used anywhere but where it was measured.

    A card's bounds are counts on one population under one rule. They do not
    transfer: protocol 3.33.1 measured sources disputing correct keys at 7.8%
    and 21% where the preregistration had set limits of 5% and 10%. A match on
    population and rule is necessary, not sufficient: it does not show that
    the bound covers the IDs the card is used on (see the module docstring).
    Used elsewhere, the card is refused and the caller states a source error of
    their own (pre-release review of 0.7.0).
    """
    where = f"population {card.panel!r} with lookup rule {card.rule_hash}"
    if use is None:
        raise SourceCardError(
            f"source card {card.card_id} was measured on {where}; say where it is used "
            "(population and lookup rule hash). Its bounds are not carried to another "
            "population; without a matching card, state a source error instead."
        )
    problems = []
    if use.population != card.panel:
        problems.append(f"population {use.population!r}")
    if use.rule_hash != card.rule_hash:
        problems.append(f"lookup rule {use.rule_hash}")
    if problems:
        raise SourceCardError(
            f"source card {card.card_id} was measured on {where}, not on "
            f"{' and '.join(problems)}. Its bounds do not transfer; state a source "
            "error instead, or measure a card for this population and rule."
        )


def rates_from_card(
    card: SourceCard,
    source_error: float | None = None,
    false_alarm: float | None = None,
    miss: float | None = None,
    *,
    use: CardUse | None = None,
) -> tuple[float, float]:
    """(false-alarm rate, miss rate) for an anchor scored with this card.

    The card must be used where it was measured (`use`, see `check_applies`).
    Each rate is the stated one when given (``false_alarm`` / ``miss``, else
    ``source_error`` for both), and the card's bound otherwise. A stated rate
    below the card's bound is refused. A card that measured no misses needs a
    stated miss rate.
    """
    check_applies(card, use)
    stated_fa = false_alarm if false_alarm is not None else source_error
    stated_miss = miss if miss is not None else source_error
    fa = card.false_alarm_ucb if stated_fa is None else float(stated_fa)
    if stated_miss is not None:
        m = float(stated_miss)
    elif card.miss_ucb is not None:
        m = card.miss_ucb
    else:
        raise SourceCardError(
            f"source card {card.card_id} has no measured miss rate; state one with "
            f"--source-error (or miss=...)"
        )
    check_stated(card, fa, m)
    return fa, m


def card_reference(
    card: SourceCard, path: str | Path | None = None, use: CardUse | None = None
) -> dict:
    """What an anchor design records about the card it took its rates from."""
    ref = {
        "card_id": card.card_id,
        "population": card.panel,
        "sha256": card_sha256(card),
        "rule_hash": card.rule_hash,
        "delta": card.delta,
        "false_alarm_ucb": card.false_alarm_ucb,
        "miss_ucb": card.miss_ucb,
        "summary": card.summary(),
    }
    if path is not None:
        ref["file"] = Path(path).name
    if use is not None:
        ref["used_on"] = {"population": use.population, "rule_hash": use.rule_hash}
    return ref
