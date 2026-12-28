"""The post hoc finite-population reading of E1-b (not registered)."""

from __future__ import annotations

import math

import pytest

from scripts import e1_posthoc_finite_population as fp


def test_cigar_exceeds_exactly_when_all_three_disputes_fall_in_the_other_half():
    # 3 disputes among 46 IDs, 23 drawn: B exceeds A's bound only at X = 0.
    expected = math.comb(43, 23) / math.comb(46, 23)
    assert fp.exact_rate(46, 3, "clopper-pearson") == pytest.approx(expected)
    assert expected == pytest.approx(0.116667, abs=1e-6)


@pytest.mark.parametrize(
    ("n_ids", "disputes"), [(46, 3), (217, 17), (217, 8), (197, 42), (197, 20)]
)
def test_the_finite_bound_exceeds_at_most_delta_under_id_halving(n_ids, disputes):
    assert fp.exact_rate(n_ids, disputes, "finite") <= fp.DELTA


def test_the_finite_bound_is_the_largest_total_not_rejected():
    # 0 of 23 seen among 46: P(X = 0 | K) >= 0.05 holds up to some K; nothing past it.
    upper = fp.finite_upper(46, 23, 0, 0.05)
    k = round(upper * 23)
    assert fp.hypergeometric_pmf(46, k, 23)[0] >= 0.05
    assert fp.hypergeometric_pmf(46, k + 1, 23)[0] < 0.05


def test_bisection_gives_the_largest_total_not_rejected():
    for population, drawn, seen in [(46, 23, 0), (217, 108, 5), (326, 60, 6)]:
        upper = fp.finite_upper(population, drawn, seen, 0.01)
        k = round(upper * (population - drawn)) + seen
        assert fp.hypergeometric_pmf(population, k, drawn)[: seen + 1].sum() >= 0.01
        assert fp.hypergeometric_pmf(population, k + 1, drawn)[: seen + 1].sum() < 0.01
