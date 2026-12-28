"""Stage 2: a small, AI-targeted anchor whose verdicts do not depend on the AI being right.

The question an anchor answers: of the N IDs in a panel, what share theta are
*not* one entity (their rows belong to two or more real entities)? The user
looks an ID up in the system that issued it and answers yes or no. Looking up
every ID is a full audit; looking up a few gives evidence, and this module
turns that evidence into exact tests.

"The AI" below is whatever produced the suspicion scores: paneldx's own
contamination fit, or scores the caller supplies. The name follows the
active-inference literature cited below; nothing here assumes it is right.

**Why not simply "ask the suspects first".** Asking only the IDs the AI is most
suspicious of finds damage quickly, but the answers stop being a sample of the
panel. A damaged key whose damage the model missed looks clean, and no error
rate can be read off such a list.

**The design.** Two independent draws, merged into one list for the user:

- a *uniform* part: every ID is asked with the same probability. This is what
  the ``verified`` claim rests on;
- an *AI* part, drawn by one of two rules:
  - ``aim="detect"`` (default): probability proportional to the AI's suspicion s.
    This puts the most likely damaged IDs in front of the user, which raises the
    expected number of "no" answers that the ``fail`` test counts.
  - ``aim="estimate"``: probability proportional to sqrt(s(1 - s)), the
    variance-optimal rule for a yes/no target in active inference (Zrnic & Candès,
    *Active Statistical Inference*, ICML 2024; with LLM confidence, Gligorić et
    al., NAACL 2025). It asks where the AI is *unsure*, so it narrows the estimate
    of theta, but a good AI is *sure* about the damaged IDs, and this rule then
    asks about them less: in simulation it detected damage about as often as a
    uniform sample of the same size (within 0.03) and far less often than
    ``aim="detect"`` (strong AI, 5% damage, 30 lookups: 0.19 against 0.95).
    Estimation-optimal is not detection-optimal.

Every ID's total inclusion probability pi_i is known, so the share is estimated
by the augmented inverse-probability-weighted (active inference) estimator

    theta_hat = (1/N) * sum_i [ s_i + xi_i * (Z_i - s_i) / pi_i ],

with Z_i the answer de-biased for the stated source error. Its expectation is
theta **whatever the AI said**: a good model narrows the interval, a bad one only
widens it. That interval is asymptotic (as in the papers), so it is reported,
labelled approximate, and never used for a verdict.

**Verdicts use exact, finite-sample tests**, valid at 20 or 30 lookups:

``source_error`` = e bounds *both* ways a lookup can be wrong: a false alarm (a
correct ID answered "no") and a miss (a mislinked ID answered "yes"). Each ID
has its own chance of either, fixed or random, averaging at most e over the
panel's IDs (for misses: over this panel's mislinked IDs), and IDs err
independently of one another. A register wrong on particular IDs every time is
allowed; a source that answers every lookup the same way at once is not.

The two rates can be given apart (``false_alarm`` and ``miss``; each defaults
to ``source_error``, so a caller who gives neither scores exactly as before).
The ``fail`` test uses only the false-alarm rate and the ``verified`` bound only
the miss rate, so each claim rests on its own measured bound
(``paneldx.sources`` measures both for a lookup rule and a second source).

- ``fail`` (default): on a correct key a "no" is a false alarm, and the AI may
  know which IDs the source disputes. Two counts are bounded whatever it chose:
  the uniform part's "no" answers (each ID enters with a fixed probability q,
  independently of everything) against Binomial(N, q e), and all "no" answers,
  which cannot outnumber the source's false alarms over all N IDs, against
  Binomial(N, e) (Hoeffding 1956, Theorem 4). Bonferroni-combined, or the
  uniform count alone when the design aims no lookup. A correct key fails at most
  ``alpha`` of the time if the source errs at most e. With
  ``independent_errors=True`` the caller asserts that errors do not depend on
  which IDs were asked, and the "no" count among the asked IDs is compared with
  Binomial(asked, e): far more powerful, and broken by an AI aligned with a
  register's fixed disputes. See ``fail_p_value``.
- ``verified``: from the uniform part alone, a uniform random sample of IDs.
  The share of "no" answers there has expectation theta(1 - e_miss) +
  (1 - theta) e_false, which is at least theta(1 - e) whatever the false-alarm
  rate. A Chernoff (relative-entropy) upper bound on that share, divided by
  1 - e, is therefore an upper bound on theta, finite-sample, and still valid
  for sampling without replacement. Without the division the bound assumed
  symmetric error: a source that misses damage more often than it raises false
  alarms (one that confirms whatever ID it is shown) gives a share below theta,
  and the claim could be wrong more than alpha of the time. No credit is taken
  for false alarms, which can only make the claim harder to reach.

Missing answers count against the claim being made: as "yes" for ``fail`` and
as "no" for ``verified``. Missing answers alone can never produce a verdict.

**The draw is random and drawn once.** With no ``seed`` given, a fresh random
seed is drawn and recorded in the design. A fixed default seed would make the
uniform part a fixed function of the IDs, and against a register wrong on fixed
IDs the verdict would then be fixed too, not a test. Redrawing a design until
the verdict suits voids ``alpha``; a design is drawn before any answer and kept.
"""

from __future__ import annotations

import math
import secrets
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np

FAIL = "fail"
VERIFIED = "verified"
INCONCLUSIVE = "inconclusive"

# Share of the expected budget given to the uniform part. Zrnic & Candès report
# that mixing the uncertainty-proportional rule with a uniform rule stabilises it;
# here the uniform part is also what the verified claim is computed from.
DEFAULT_UNIFORM_SHARE = 0.5


@dataclass(frozen=True)
class AnchorDesign:
    """Which IDs to ask about, why, and the probability each one had of being asked."""

    ids: tuple
    scores: np.ndarray  # AI suspicion per ID in [0, 1]; the prediction f_i
    pi: np.ndarray  # total inclusion probability per ID, in (0, 1]
    uniform: np.ndarray  # bool per ID: drawn by the uniform part
    targeted: np.ndarray  # bool per ID: drawn by the AI part
    seed: int
    uniform_share: float
    # Probability with which the uniform part drew each ID. The robust fail test
    # compares the uniform part's "no" count with Binomial(N, q * e).
    q: float = float("nan")

    @property
    def asked(self) -> np.ndarray:
        return np.asarray(self.uniform | self.targeted, dtype=bool)

    @property
    def expected_budget(self) -> float:
        return float(self.pi.sum())

    @property
    def ask(self) -> list:
        """The IDs to look up, most suspicious first. The order does not affect validity."""
        idx = np.flatnonzero(self.asked)
        idx = idx[np.argsort(-self.scores[idx], kind="stable")]
        return [self.ids[i] for i in idx]


@dataclass(frozen=True)
class AnchorResult:
    verdict: str  # FAIL, VERIFIED or INCONCLUSIVE
    theta_hat: float  # active-inference estimate of the share of IDs that are not one entity
    approx_interval: tuple[float, float]  # asymptotic 95% interval; reported, not used for verdicts
    fail_p_value: float  # exact; P(at least this many "no" answers | correct key, stated error)
    verified_upper: float  # finite-sample (1 - alpha) upper bound on theta from the uniform part
    asked: int
    answered: int
    no_answers: int
    uniform_asked: int
    uniform_no: int
    alpha: float
    source_error: float  # the larger of the two rates below
    verify_share: float
    reason: str
    # Whether the caller asserted that the source's errors are independent of
    # which IDs were asked; False (the default) is the test that holds whatever
    # the AI chose.
    independent_errors: bool = False
    # The rates each test used: the fail test the false-alarm rate, the verified
    # bound and the estimate's de-biasing the miss rate. Both equal source_error
    # unless they were given apart.
    false_alarm: float = float("nan")
    miss: float = float("nan")

    @property
    def rates_apart(self) -> bool:
        """Whether the false-alarm and miss rates were given apart and differ."""
        return not math.isnan(self.false_alarm) and self.false_alarm != self.miss


def _scores(scores, n: int) -> np.ndarray:
    if scores is None:
        return np.zeros(n)
    s = np.asarray(scores, dtype=float)
    if s.shape != (n,):
        raise ValueError(f"scores must have one value per ID ({n}), got shape {s.shape}")
    if not np.all(np.isfinite(s)):
        raise ValueError("scores must be finite")
    return np.asarray(np.clip(s, 0.0, 1.0), dtype=float)


def _capped(weights: np.ndarray, budget: float) -> np.ndarray:
    """budget * weights, capped at 1 with the excess spread over the uncapped entries."""
    p = budget * weights / weights.sum()
    for _ in range(len(p)):
        over = p > 1.0
        if not over.any():
            break
        excess = float((p[over] - 1.0).sum())
        p[over] = 1.0
        free = p < 1.0
        if not free.any() or p[free].sum() == 0:
            break
        p[free] += excess * p[free] / p[free].sum()
    return np.asarray(np.minimum(p, 1.0), dtype=float)


def design(
    ids: Sequence,
    scores=None,
    budget: float = 30,
    uniform_share: float = DEFAULT_UNIFORM_SHARE,
    seed: int | None = None,
    aim: str = "detect",
) -> AnchorDesign:
    """Draw the IDs to ask about. Keep the returned design: the answers are scored against it.

    ``budget`` bounds the expected number of lookups; an ID drawn by both parts is
    asked once, so the expectation is a little under it. With no scores (no AI), or
    with ``uniform_share=1``, the whole budget is a uniform random sample.
    """
    ids = tuple(ids)
    n = len(ids)
    if n == 0:
        raise ValueError("no IDs to sample from")
    if len(set(ids)) != n:
        raise ValueError("IDs must be unique")
    if not 0 < budget <= n:
        raise ValueError(f"budget must be in (0, {n}], got {budget}")
    if not 0 < uniform_share <= 1:
        raise ValueError(
            "uniform_share must be in (0, 1]: the verified claim needs a uniform sample"
        )
    if aim not in ("detect", "estimate"):
        raise ValueError('aim must be "detect" or "estimate"')
    s = _scores(scores, n)
    u = s.copy() if aim == "detect" else np.sqrt(s * (1.0 - s))
    if scores is None or u.sum() == 0:
        uniform_share = 1.0
    q = min(1.0, uniform_share * budget / n)  # uniform part: same probability for every ID
    p_ai = _capped(u, (1.0 - uniform_share) * budget) if uniform_share < 1 else np.zeros(n)
    if seed is None:
        seed = new_seed()
    rng = np.random.default_rng(seed)
    uniform = rng.random(n) < q
    targeted = rng.random(n) < p_ai
    pi = 1.0 - (1.0 - q) * (1.0 - p_ai)
    return AnchorDesign(
        ids=ids,
        scores=s,
        pi=pi,
        uniform=uniform,
        targeted=targeted,
        seed=seed,
        uniform_share=uniform_share,
        q=q,
    )


def new_seed() -> int:
    """A fresh random seed for a design, from the operating system."""
    return secrets.randbits(63)


def binomial_tail(k: int, n: int, p: float) -> float:
    """P(X >= k) for X ~ Binomial(n, p), exact."""
    if k <= 0:
        return 1.0
    if k > n:
        return 0.0
    if p <= 0.0:
        return 0.0
    if p >= 1.0:
        return 1.0
    log_p, log_q = math.log(p), math.log1p(-p)
    terms = [
        math.lgamma(n + 1)
        - math.lgamma(i + 1)
        - math.lgamma(n - i + 1)
        + i * log_p
        + (n - i) * log_q
        for i in range(k, n + 1)
    ]
    top = max(terms)
    return min(1.0, math.exp(top) * sum(math.exp(t - top) for t in terms))


def independent_trials_tail(k: int, n: int, mean_p: float) -> float:
    """Upper bound on P(S >= k), S a sum of n independent Bernoullis averaging at most mean_p.

    Hoeffding (1956, Theorem 4): for k >= n * mean_p + 1 the tail of S is at most
    that of Binomial(n, mean_p), and a binomial tail grows with its p. Below that
    point no bound short of 1 holds for every set of probabilities: a source that
    is wrong on fixed IDs (each p_i 0 or 1) gives S its mean with certainty.
    """
    if k < n * mean_p + 1 - 1e-9:  # the product can round below an integer
        return 1.0
    return binomial_tail(k, n, mean_p)


def fail_p_value(
    no_all: int,
    no_uniform: int,
    n_ids: int,
    q: float,
    source_error: float,
    asked: int | None = None,
    independent_errors: bool = False,
    targeted: bool = True,
) -> float:
    """The fail test's p-value on a correct key.

    Default (``independent_errors=False``): valid when each ID has its own fixed
    chance of a false alarm, those chances average at most ``source_error`` and
    IDs err independently of one another. That is a register wrong on particular
    IDs, and an AI that may know which. Two counts, each bounded whatever the AI
    did, Bonferroni-combined:

    - the uniform part's "no" answers: each ID enters with probability q,
      independently of everything, so the count is a sum of N independent
      Bernoullis with mean at most q N e;
    - all "no" answers: they cannot outnumber the "no" answers the source would
      give over all N IDs, a sum of N independent Bernoullis with mean at most N e.

    With ``independent_errors=True`` the caller asserts that the source's errors
    are independent of which IDs were asked (random slips, not fixed disputes);
    then the count of "no" among the ``asked`` lookups is at most
    Binomial(asked, e), a far more powerful test that an AI aligned with the
    source's disputes can break.
    """
    if independent_errors:
        if asked is None:
            raise ValueError("asked is needed when independent_errors=True")
        return binomial_tail(no_all, asked, source_error) if asked else 1.0
    p_uniform = independent_trials_tail(no_uniform, n_ids, q * source_error)
    if not targeted:
        # The design aims no lookup: every "no" is in the uniform part, its test is
        # never weaker than the all-lookups one, and no Bonferroni factor is due.
        # `targeted` must be a property of the design, not of the draw: dropping
        # the factor because the aimed draw came out empty would let a score that
        # foresees the answers choose the test's level.
        return p_uniform
    p_all = independent_trials_tail(no_all, n_ids, source_error)
    return min(1.0, 2.0 * min(p_uniform, p_all))


def _kl(a: float, b: float) -> float:
    """Bernoulli relative entropy KL(a || b)."""
    eps = 1e-12
    b = min(max(b, eps), 1 - eps)
    out = 0.0
    if a > 0:
        out += a * math.log(a / b)
    if a < 1:
        out += (1 - a) * math.log((1 - a) / (1 - b))
    return out


def chernoff_upper(x: int, n: int, alpha: float) -> float:
    """Largest p with exp(-n KL(x/n || p)) >= alpha: a finite-sample upper bound on a mean.

    Valid for independent Bernoulli draws and, by Hoeffding (1963), for draws without
    replacement from a finite population, whose sums are dominated in convex order.
    """
    if n == 0:
        return 1.0
    phat = x / n
    if phat >= 1.0:
        return 1.0
    target = math.log(1.0 / alpha) / n
    lo, hi = phat, 1.0
    for _ in range(100):
        mid = (lo + hi) / 2
        if _kl(phat, mid) > target:
            hi = mid
        else:
            lo = mid
    return hi


def _answers_on(d: AnchorDesign, answers: Mapping) -> np.ndarray:
    """1 for "not one entity", 0 for "one entity", NaN where unanswered or not drawn."""
    asked = d.asked
    index = {k: i for i, k in enumerate(d.ids)}
    answer = np.full(len(d.ids), np.nan)
    for k, v in answers.items():
        i = index.get(k)
        if i is not None and asked[i]:
            answer[i] = 1.0 if bool(v) else 0.0
    return answer


def _verified_bound(u_no: int, u_asked: int, alpha: float, source_error: float) -> float:
    """Finite-sample (1 - alpha) upper bound on theta from the uniform part.

    A mislinked ID is answered "no" with probability at least 1 - e (e bounds
    the miss rate), so the expected share of "no" answers is at least
    theta(1 - e) whatever the false-alarm rate. Dividing the Chernoff bound on
    that share by 1 - e bounds theta; with e = 0 it is the bound itself.
    """
    if not u_asked:
        return 1.0
    return min(1.0, chernoff_upper(u_no, u_asked, alpha) / (1.0 - source_error))


def _aipw(
    d: AnchorDesign, answer: np.ndarray, answered: np.ndarray, false_alarm: float, miss: float
) -> tuple[float, tuple[float, float]]:
    """Active-inference estimate over answered IDs, de-biased for the stated errors,
    and its asymptotic 95% interval (reported, never used for a verdict).

    E[answer] = theta (1 - miss) + (1 - theta) false_alarm, so
    (answer - false_alarm) / (1 - false_alarm - miss) has expectation theta. With
    equal rates e this is (answer - e) / (1 - 2e), bit for bit (e + e is exact).
    """
    n = len(d.ids)
    scale = 1.0 - (false_alarm + miss)
    z = np.where(answered, (np.nan_to_num(answer) - false_alarm) / scale, 0.0)
    pi_eff = np.where(answered, d.pi, 1.0)
    terms = d.scores + np.where(answered, (z - d.scores) / pi_eff, 0.0)
    theta_hat = float(terms.mean())
    var = float(np.where(answered, (z - d.scores) ** 2 * (1.0 - d.pi) / d.pi**2, 0.0).sum()) / n**2
    half = 1.959963984540054 * math.sqrt(var)
    return theta_hat, (max(0.0, theta_hat - half), min(1.0, theta_hat + half))


def _verdict(
    counts: tuple[int, int, int, int],
    fail_p: float,
    upper: float,
    rates: tuple[float, float],
    alpha: float,
    verify_share: float,
) -> tuple[str, str]:
    """The verdict and its reason sentence, from the two exact tests.

    ``rates`` is (false-alarm rate, miss rate): each sentence names the one its
    test used."""
    n_asked, n_no, u_asked, u_no = counts
    false_alarm, miss = rates
    if n_asked and fail_p <= alpha:
        return FAIL, (
            f"{n_no} of {n_asked} lookups say the rows are not one entity; a correct key "
            f"gives that many with probability at most {fail_p:.2g} even if the source raises a "
            f"false alarm {false_alarm:.0%} of the time"
        )
    if upper < verify_share:
        return VERIFIED, (
            f"{u_no} of {u_asked} uniformly drawn lookups said no or were unanswered; fewer "
            f"than {upper:.1%} of IDs are mislinked at {1 - alpha:.0%} confidence "
            f"(below the {verify_share:.0%} claim), allowing for a source that misses "
            f"damage up to {miss:.0%} of the time"
        )
    return INCONCLUSIVE, (
        f"{n_no} of {n_asked} lookups said no (p = {fail_p:.2g}); the uniform part bounds the "
        f"mislinked share only below {upper:.1%}; ask more IDs or use a more reliable source"
    )


def estimate(
    d: AnchorDesign,
    answers: Mapping,
    source_error: float = 0.05,
    alpha: float = 0.05,
    verify_share: float = 0.10,
    independent_errors: bool = False,
    *,
    false_alarm: float | None = None,
    miss: float | None = None,
) -> AnchorResult:
    """Score the lookups. ``answers[id]`` is True when the ID's rows are NOT one entity.

    ``source_error`` is an upper bound on *both* ways a lookup can be wrong: a
    false alarm (a correct ID answered "no") and a miss (a mislinked ID answered
    "yes"). The ``fail`` test needs only the first, the ``verified`` bound only
    the second; ``false_alarm`` and ``miss`` set either apart (each defaults to
    ``source_error``, which scores exactly as before). Answers for IDs that were
    not drawn are ignored: using them would break the design.
    """
    false_alarm, miss = split_rates(source_error, false_alarm, miss)
    if not 0 < alpha < 1:
        raise ValueError("alpha must be in (0, 1)")
    asked = d.asked
    answer = _answers_on(d, answers)
    answered = asked & ~np.isnan(answer)
    said_no = answered & (answer == 1.0)
    n_asked, n_no = int(asked.sum()), int(said_no.sum())
    fail_p = _fail_p(d, said_no, n_asked, false_alarm, independent_errors)

    # VERIFIED: uniform part only; unanswered IDs count as "no"; corrected for misses.
    u_asked = int(d.uniform.sum())
    u_no = int((d.uniform & (said_no | ~answered)).sum())
    upper = _verified_bound(u_no, u_asked, alpha, miss)

    theta_hat, approx = _aipw(d, answer, answered, false_alarm, miss)
    verdict, reason = _verdict(
        (n_asked, n_no, u_asked, u_no), fail_p, upper, (false_alarm, miss), alpha, verify_share
    )
    if verdict == FAIL and not independent_errors:
        reason += "; this holds even for a source wrong on fixed IDs that the AI singled out"
    return AnchorResult(
        verdict=verdict,
        theta_hat=theta_hat,
        approx_interval=approx,
        fail_p_value=fail_p,
        verified_upper=upper,
        asked=n_asked,
        answered=int(answered.sum()),
        no_answers=n_no,
        uniform_asked=u_asked,
        uniform_no=u_no,
        alpha=alpha,
        source_error=max(false_alarm, miss),
        verify_share=verify_share,
        reason=reason,
        independent_errors=independent_errors,
        false_alarm=false_alarm,
        miss=miss,
    )


def split_rates(
    source_error: float, false_alarm: float | None = None, miss: float | None = None
) -> tuple[float, float]:
    """(false-alarm rate, miss rate), each defaulting to ``source_error``, checked."""
    out = []
    for name, given in (("false_alarm", false_alarm), ("miss", miss)):
        value, label = (source_error, "source_error") if given is None else (given, name)
        if not 0 <= value < 0.5:
            raise ValueError(f"{label} must be in [0, 0.5)")
        out.append(float(value))
    return out[0], out[1]


def _fail_p(
    d: AnchorDesign, said_no: np.ndarray, n_asked: int, source_error: float, independent: bool
) -> float:
    """The fail test on the answers. Unanswered IDs count as "yes". By default
    valid for a source wrong on fixed IDs that the AI may know; see fail_p_value."""
    return fail_p_value(
        int(said_no.sum()),
        int((d.uniform & said_no).sum()),
        len(d.ids),
        _uniform_q(d),
        source_error,
        asked=n_asked,
        independent_errors=independent,
        targeted=d.uniform_share < 1.0,
    )


def _uniform_q(d: AnchorDesign) -> float:
    """The uniform part's inclusion probability, recovered for designs saved without it.

    Every ID's total probability is 1 - (1 - q)(1 - p_ai) >= q, with equality
    where the AI part gave it nothing, so the smallest pi is q whenever any ID
    had no AI weight, and an upper bound on q otherwise. Overstating q only makes
    the uniform count's reference larger, so the test stays valid.
    """
    if not math.isnan(d.q):
        return d.q
    return float(np.min(d.pi)) if len(d.pi) else 1.0


def fail_threshold(asked: int, source_error: float, alpha: float) -> int:
    """Smallest number of "no" answers among ``asked`` lookups that gives ``fail``
    under ``independent_errors=True``."""
    for k in range(asked + 1):
        if binomial_tail(k, asked, source_error) <= alpha:
            return k
    return asked + 1


def robust_fail_threshold(n_ids: int, source_error: float, alpha: float) -> int:
    """Smallest number of "no" answers, among all lookups, that fails the key under
    the default test whatever the uniform part found (its all-lookups count)."""
    for k in range(n_ids + 1):
        if 2.0 * independent_trials_tail(k, n_ids, source_error) <= alpha:
            return k
    return n_ids + 1


def plan_budget(
    n_ids: int,
    detect_share: float = 0.10,
    source_error: float = 0.05,
    alpha: float = 0.05,
    power: float = 0.95,
    verify_share: float | None = None,
    reps: int = 4000,
    seed: int = 0,
    independent_errors: bool = False,
) -> int | None:
    """Smallest expected budget meeting the target, planned as if the AI knew nothing.

    Default target: a key with ``detect_share`` of IDs mislinked fails with probability
    >= ``power``. With ``verify_share`` set instead: a key with no damage is verified
    below ``verify_share`` with probability >= ``power``. Planning uses a purely uniform
    sample and a source wrong at exactly ``source_error``, so the plan does not rest on
    the AI; a useful AI only makes the same budget go further. Returns None if even
    asking every ID does not reach the target.
    """
    rng = np.random.default_rng(seed)
    damaged = 0 if verify_share is not None else max(1, int(round(detect_share * n_ids)))
    y = np.zeros(n_ids)
    y[:damaged] = 1.0

    def achieved(budget: int) -> float:
        q = budget / n_ids
        hits = 0
        for _ in range(reps):
            asked = rng.random(n_ids) < q
            m = int(asked.sum())
            flip = rng.random(n_ids) < source_error
            no = int((asked & (np.where(flip, 1.0 - y, y) == 1.0)).sum())
            if verify_share is None:
                fp = fail_p_value(
                    no,
                    no,
                    n_ids,
                    q,
                    source_error,
                    asked=m,
                    independent_errors=independent_errors,
                    targeted=False,
                )
                hits += m > 0 and fp <= alpha
            else:
                hits += m > 0 and _verified_bound(no, m, alpha, source_error) < verify_share
        return hits / reps

    lo, hi = 1, n_ids
    if achieved(hi) < power:
        return None
    while lo < hi:
        mid = (lo + hi) // 2
        if achieved(mid) >= power:
            hi = mid
        else:
            lo = mid + 1
    return lo
