"""Stage 2 as active inference: the guarantees, each tested where it could break.

The claims the paper makes rest on four properties: a correct key does not fail
more often than alpha *whatever the AI scored*, a key with damage at the claim
line is not verified more often than alpha, the estimate is unbiased whatever the
AI scored, and missing answers cannot produce a verdict. Every test below plants
the case that would break one of them, including an adversarial AI.
"""

import numpy as np
import pytest

from paneldx.active_anchor import (
    FAIL,
    INCONCLUSIVE,
    VERIFIED,
    binomial_tail,
    chernoff_upper,
    design,
    estimate,
    fail_p_value,
    fail_threshold,
    independent_trials_tail,
    plan_budget,
)

N = 400


def answers_for(d, truth, error, rng):
    """Simulated lookups: the truth, flipped at random with probability ``error``."""
    out = {}
    for i in np.flatnonzero(d.asked):
        flip = rng.random() < error
        out[d.ids[i]] = bool(truth[i]) != flip
    return out


def truth_with(share, seed=0):
    rng = np.random.default_rng(seed)
    y = np.zeros(N, dtype=bool)
    y[rng.choice(N, int(round(share * N)), replace=False)] = True
    return y


def ai_scores(truth, quality, seed=0):
    """quality > 0: suspicion follows the truth; < 0: it points at the clean IDs."""
    rng = np.random.default_rng(seed)
    logit = quality * (truth.astype(float) * 2 - 1) + rng.normal(0, 1, len(truth))
    return 1 / (1 + np.exp(-logit))


def test_binomial_tail_matches_known_values():
    assert binomial_tail(0, 10, 0.3) == 1.0
    assert binomial_tail(11, 10, 0.3) == 0.0
    assert binomial_tail(10, 10, 0.5) == pytest.approx(0.5**10)
    assert binomial_tail(1, 20, 0.05) == pytest.approx(1 - 0.95**20)


def test_chernoff_upper_is_above_the_observed_share_and_tightens_with_n():
    assert chernoff_upper(3, 30, 0.05) > 0.1
    assert chernoff_upper(30, 300, 0.05) < chernoff_upper(3, 30, 0.05)
    assert chernoff_upper(0, 0, 0.05) == 1.0


def test_fail_threshold_for_a_perfect_source_is_one_no_answer():
    assert fail_threshold(30, 0.0, 0.05) == 1
    assert fail_threshold(30, 0.05, 0.05) >= 4


def test_design_spends_the_budget_and_keeps_every_id_askable():
    y = truth_with(0.1)
    d = design(range(N), ai_scores(y, 2.0), budget=40, seed=1)
    assert 0.9 * 40 <= d.expected_budget <= 40 + 1e-9  # an ID drawn by both parts is asked once
    assert (d.pi > 0).all() and (d.pi <= 1).all()
    assert len(d.ask) == int(d.asked.sum())


def test_without_scores_the_whole_budget_is_uniform():
    d = design(range(N), None, budget=30, seed=2)
    assert d.uniform_share == 1.0
    assert not d.targeted.any()
    assert np.allclose(d.pi, 30 / N)


@pytest.mark.parametrize("quality", [3.0, 0.0, -3.0])
def test_a_correct_key_fails_at_most_alpha_whatever_the_ai_scored(quality):
    rng = np.random.default_rng(3)
    clean = np.zeros(N, dtype=bool)
    fails = 0
    reps = 1500
    for r in range(reps):
        scores = ai_scores(
            truth_with(0.2, seed=r), quality, seed=r
        )  # the AI suspects IDs at random
        d = design(range(N), scores, budget=30, seed=r)
        res = estimate(d, answers_for(d, clean, 0.05, rng), source_error=0.05, alpha=0.05)
        fails += res.verdict == FAIL
    assert fails / reps <= 0.05 + 3 * np.sqrt(0.05 * 0.95 / reps)


def test_a_source_better_than_stated_only_makes_failing_a_correct_key_rarer():
    rng = np.random.default_rng(4)
    clean = np.zeros(N, dtype=bool)
    fails = sum(
        estimate(
            d := design(range(N), None, budget=30, seed=r),
            answers_for(d, clean, 0.0, rng),
            source_error=0.05,
        ).verdict
        == FAIL
        for r in range(500)
    )
    assert fails == 0


def test_damage_at_the_claim_line_is_verified_at_most_alpha():
    rng = np.random.default_rng(5)
    y = truth_with(0.10)
    verified = 0
    reps = 1000
    for r in range(reps):
        d = design(range(N), ai_scores(y, -3.0, seed=r), budget=200, seed=r)  # adversarial AI
        res = estimate(d, answers_for(d, y, 0.0, rng), source_error=0.0, verify_share=0.10)
        verified += res.verdict == VERIFIED
    assert verified / reps <= 0.05 + 3 * np.sqrt(0.05 * 0.95 / reps)


def test_a_source_that_only_misses_damage_cannot_verify_more_than_alpha():
    """An asymmetric source: it never raises a false alarm and misses real damage
    at the stated rate e, like a system that confirms whatever ID it is shown. The
    share of "no" answers is then theta(1 - e), below theta, and a bound on that
    share alone is not a bound on theta. At theta on the claim line, `verified`
    must still come out at most alpha of the time."""
    rng = np.random.default_rng(8)
    e, reps = 0.30, 2000
    y = truth_with(0.10)
    verified = uncorrected = 0
    for r in range(reps):
        d = design(range(N), None, budget=N, seed=r)
        answers = {}
        for i in np.flatnonzero(d.asked):
            answers[d.ids[i]] = bool(y[i]) and rng.random() >= e  # misses only
        res = estimate(d, answers, source_error=e, verify_share=0.10)
        verified += res.verdict == VERIFIED
        uncorrected += chernoff_upper(res.uniform_no, res.uniform_asked, 0.05) < 0.10
    limit = 0.05 + 3 * np.sqrt(0.05 * 0.95 / reps)
    assert verified / reps <= limit
    assert uncorrected / reps > limit  # the bound before the correction: this case has teeth


def test_the_verified_bound_allows_for_misses():
    d = design(range(N), None, budget=100, seed=1)
    answers = {d.ids[i]: False for i in np.flatnonzero(d.asked)}
    exact = estimate(d, answers, source_error=0.0)
    erring = estimate(d, answers, source_error=0.10)
    assert erring.verified_upper == pytest.approx(min(1.0, exact.verified_upper / 0.9))


def test_a_clean_key_with_a_reliable_source_is_verified_with_enough_lookups():
    rng = np.random.default_rng(6)
    clean = np.zeros(N, dtype=bool)
    d = design(range(N), None, budget=100, seed=6)
    res = estimate(d, answers_for(d, clean, 0.0, rng), source_error=0.0, verify_share=0.10)
    assert res.verdict == VERIFIED


@pytest.mark.parametrize("quality", [3.0, 0.0, -3.0])
def test_the_estimate_is_unbiased_whatever_the_ai_scored(quality):
    rng = np.random.default_rng(7)
    y = truth_with(0.15)
    estimates = []
    for r in range(800):
        d = design(range(N), ai_scores(y, quality, seed=r), budget=40, seed=r)
        estimates.append(estimate(d, answers_for(d, y, 0.05, rng), source_error=0.05).theta_hat)
    se = np.std(estimates) / np.sqrt(len(estimates))
    assert abs(np.mean(estimates) - 0.15) < 4 * se + 1e-3


def test_estimation_optimal_sampling_detects_less_than_detection_sampling():
    """Recorded because it surprised us: the active-inference rule asks where the AI is unsure."""
    rng = np.random.default_rng(11)
    y = truth_with(0.05)
    detect = est = 0
    for r in range(400):
        d_det = design(range(N), ai_scores(y, 3.0, seed=r), budget=20, seed=r, aim="detect")
        d_est = design(range(N), ai_scores(y, 3.0, seed=r), budget=20, seed=r, aim="estimate")
        detect += (
            estimate(d_det, answers_for(d_det, y, 0.05, rng), source_error=0.05).verdict == FAIL
        )
        est += estimate(d_est, answers_for(d_est, y, 0.05, rng), source_error=0.05).verdict == FAIL
    assert detect > est


def test_a_good_ai_finds_damage_that_a_uniform_sample_of_the_same_size_misses():
    rng = np.random.default_rng(8)
    y = truth_with(0.05)
    good = uniform = 0
    for r in range(400):
        d_ai = design(range(N), ai_scores(y, 3.0, seed=r), budget=20, seed=r)
        d_u = design(range(N), None, budget=20, seed=r)
        kw = {"source_error": 0.05, "independent_errors": True}
        good += estimate(d_ai, answers_for(d_ai, y, 0.05, rng), **kw).verdict == FAIL
        uniform += estimate(d_u, answers_for(d_u, y, 0.05, rng), **kw).verdict == FAIL
    assert good > uniform


def _disputed_answers(d, disputed):
    """A register wrong on fixed IDs: "no" exactly for those, on a correct key."""
    return {d.ids[i]: bool(disputed[i]) for i in np.flatnonzero(d.asked)}


def test_an_ai_aligned_with_a_sources_fixed_disputes_cannot_fail_a_correct_key():
    # 5% of IDs disputed by the source, every time; the AI points exactly at them.
    disputed = np.zeros(N, dtype=bool)
    disputed[: N // 20] = True
    scores = disputed.astype(float)
    robust = independent = 0
    for r in range(300):
        d = design(range(N), scores, budget=20, seed=r)
        answers = _disputed_answers(d, disputed)
        robust += estimate(d, answers, source_error=0.05).verdict == FAIL
        independent += (
            estimate(d, answers, source_error=0.05, independent_errors=True).verdict == FAIL
        )
    assert robust / 300 <= 0.05
    assert independent / 300 > 0.5  # the assumption-dependent test is what breaks


def test_the_robust_test_still_fails_a_badly_damaged_key_with_a_good_source():
    rng = np.random.default_rng(11)
    y = truth_with(0.20)
    fails = 0
    for r in range(200):
        d = design(range(N), ai_scores(y, 3.0, seed=r), budget=30, seed=r)
        fails += estimate(d, answers_for(d, y, 0.0, rng), source_error=0.01).verdict == FAIL
    assert fails / 200 > 0.9


def test_independent_trials_tail_bounds_fixed_and_mixed_error_probabilities():
    rng = np.random.default_rng(12)
    n, e = 60, 0.05
    for _ in range(20):
        p = rng.dirichlet(np.ones(n)) * n * e  # mean exactly e, some ids far above it
        p = np.clip(p, 0, 1)
        sims = (rng.random((20000, n)) < p).sum(axis=1)
        for k in range(1, 12):
            bound = independent_trials_tail(k, n, e)
            assert (sims >= k).mean() <= bound + 0.01


def test_no_answers_give_no_verdict():
    d = design(range(N), None, budget=30, seed=9)
    res = estimate(d, {}, source_error=0.05)
    assert res.verdict == INCONCLUSIVE
    assert res.answered == 0


def test_answers_for_ids_that_were_not_drawn_are_ignored():
    d = design(range(N), None, budget=30, seed=10)
    not_drawn = [d.ids[i] for i in np.flatnonzero(~d.asked)]
    res = estimate(d, {k: True for k in not_drawn}, source_error=0.0)
    assert res.no_answers == 0
    assert res.verdict == INCONCLUSIVE


def test_ids_must_be_unique_and_budget_positive():
    with pytest.raises(ValueError):
        design([1, 1, 2], None, budget=1)
    with pytest.raises(ValueError):
        design(range(10), None, budget=0)


def test_the_plan_needs_fewer_lookups_for_heavier_damage_and_a_better_source():
    heavy = plan_budget(N, detect_share=0.30, source_error=0.0, reps=600)
    light = plan_budget(N, detect_share=0.10, source_error=0.0, reps=600)
    noisy = plan_budget(N, detect_share=0.10, source_error=0.05, reps=600)
    assert heavy is not None and light is not None and noisy is not None
    assert heavy < light < noisy


def test_a_design_without_a_seed_draws_a_fresh_one_and_records_it():
    a, b = design(range(N), None, budget=30), design(range(N), None, budget=30)
    assert a.seed != b.seed
    again = design(range(N), None, budget=30, seed=a.seed)
    assert np.array_equal(again.uniform, a.uniform)


def test_the_level_is_fixed_by_the_design_not_by_an_empty_aimed_draw():
    # Aimed lookups were designed but none came up: the factor must stay, or a
    # score that foresees the answers would choose the test's level.
    scores = np.full(N, 0.1)
    empty = next(
        d
        for d in (design(range(N), scores, budget=4, seed=s) for s in range(500))
        if not d.targeted.any() and d.uniform.sum() >= 2
    )
    different = dict.fromkeys(empty.ask, True)
    k = len(different)
    got = estimate(empty, different, source_error=0.01).fail_p_value
    assert got == fail_p_value(k, k, N, empty.q, 0.01, targeted=True)
    assert got > fail_p_value(k, k, N, empty.q, 0.01, targeted=False)


def test_no_bonferroni_factor_when_no_lookup_was_targeted():
    # The same counts: with targeted lookups the p-value is doubled, without it is not.
    with_ai = fail_p_value(3, 3, 400, 0.05, 0.05, targeted=True)
    uniform = fail_p_value(3, 3, 400, 0.05, 0.05, targeted=False)
    assert uniform == pytest.approx(with_ai / 2)
