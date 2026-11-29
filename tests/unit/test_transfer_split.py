"""Candidate safeguards: no group leakage and no matching through tied alternatives."""

import numpy as np
import pytest

# The harness fits a scikit-learn model; it is an optional extra (`paneldx[ml]`).
pytest.importorskip("sklearn")

from validation.harness import transfer_split


def test_duplicate_alternatives_never_form_unique_pairs():
    values = np.zeros((3, 2))
    assert transfer_split.unique_pairs(values, values) == []


def test_separated_continuations_are_mutual_unique_pairs():
    a = np.array([[0, 0], [10, 10], [20, 20]])
    b = a + 0.01
    assert transfer_split.unique_pairs(a, b) == [(0, 0), (1, 1), (2, 2)]


def test_nested_training_never_sees_the_predicted_family(monkeypatch):
    class Guard:
        def fit(self, x, y):
            self.families = {r[0] for r in x}
            return self

        def predict_proba(self, x):
            assert self.families.isdisjoint({r[0] for r in x})
            return np.tile([0.8, 0.2], (len(x), 1))

    monkeypatch.setattr(transfer_split, "model", Guard)
    rows = [
        dict(family=str(g), features=[g], changed=True, corruption=c)
        for g in range(3)
        for c in ["none", "partial_corruption", "entity_split"]
    ]
    result = transfer_split.fit_predict(rows)
    assert not any(r["transfer_flag"] for r in result)
