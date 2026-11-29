"""Research comparator: tie handling and direction must not invent evidence."""

import numpy as np
import pytest

from validation.harness.anchor_distribution import permutation_test


def test_tied_identical_scores_do_not_suggest_damage():
    effect, p = permutation_test(np.ones(60), np.arange(60) < 20)
    assert effect == 0
    assert p == 1


def test_confirmed_lower_scores_are_the_tested_direction():
    effect, p = permutation_test(np.arange(60), np.arange(60) < 20)
    assert effect == 1
    assert p <= 0.01
    effect, p = permutation_test(np.arange(60), np.arange(60) >= 40)
    assert effect == 0
    assert p == 1


def test_cdf_statistic_handles_ties_at_group_boundaries():
    scores = np.array([0, 0, 1, 1, 1, 2, 2, 3])
    known = np.array([True, False, True, True, False, False, False, True])
    grid = np.unique(scores)
    expected = max(0, max((scores[known] <= x).mean() - (scores[~known] <= x).mean() for x in grid))
    assert permutation_test(scores, known)[0] == expected


def test_empty_comparison_is_refused():
    with pytest.raises(ValueError, match="nonempty"):
        permutation_test(np.arange(20), np.ones(20, dtype=bool))
