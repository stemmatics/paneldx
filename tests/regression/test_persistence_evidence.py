"""The panel 0.5.x could not judge at all.

Through 0.5.x a key earned support only from invariants and counters, so a
panel whose columns all vary in time offered nothing and the verdict was
`inconclusive` — for seven cases in ten on the corruption benchmark. Persistence
evidence is what changes that, and these are the cases it has to get right.
"""

import numpy as np
import pandas as pd
import pytest

from paneldx import audit, validate_key


def panel_without_invariants(n=1_000, t=6, rho=0.9, seed=0, n_columns=4):
    """Nothing constant, nothing only rising, no near-identifier."""
    rng = np.random.default_rng(seed)
    series = [rng.normal(0, 1, n) for _ in range(n_columns)]
    frames = []
    for period in range(t):
        columns = {"uid": np.arange(n), "period": period}
        for i, values in enumerate(series):
            series[i] = rho * values + np.sqrt(1 - rho**2) * rng.normal(0, 1, n)
            columns[f"measure_{i}"] = series[i]
        frames.append(pd.DataFrame(columns))
    return pd.concat(frames, ignore_index=True)


def renumbered(df, sort_column="measure_0"):
    out = df.sort_values(["period", sort_column], ascending=[True, False]).reset_index(drop=True)
    out["row_id"] = out.groupby("period").cumcount()
    return out.drop(columns=["uid"])


def test_a_correct_key_is_supported_with_no_invariant_column():
    """Through 0.5.x this panel was `inconclusive`: nothing was constant, so
    nothing could support the key. It is `warn` rather than `pass` because
    persistence alone cannot separate a correct key from a partly corrupted
    one — see `corroborated` in paneldx/classify.py."""
    report = validate_key(panel_without_invariants(), "uid", "period")

    assert report.status == "warn"
    assert report.reason == "persistence_only"
    assert not report.invariant_cols
    assert not report.monotone_cols
    assert report.evidence_frac == 1.0


def test_an_invariant_column_lifts_the_same_panel_to_pass():
    """What the cap costs, and what lifts it: one column that can be broken."""
    df = panel_without_invariants()
    df["region"] = (df["uid"] % 5).astype(str)

    report = validate_key(df, "uid", "period")

    assert report.status == "pass"
    assert report.reason == "supported"
    assert report.invariant_cols == ["region"]


def test_the_same_panel_renumbered_is_flagged():
    report = validate_key(renumbered(panel_without_invariants()), "row_id", "period")

    assert report.status == "warn"
    assert report.reason == "positional_key_suspected"
    assert report.fingerprint.column == "measure_0"


def test_a_panel_with_no_persistence_abstains_rather_than_rejecting():
    """A shortage of evidence is a statement about the data, not about the key.
    This panel is correctly keyed; it simply carries nothing that says so, and
    the report says which of those two it is."""
    report = validate_key(panel_without_invariants(rho=0.0), "uid", "period")

    assert report.status == "inconclusive"
    assert report.reason == "no_within_entity_continuity"
    assert "no column in this panel keeps its shape" in report.verdict
    assert report.fingerprint is None


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_the_verdict_does_not_depend_on_the_seed(seed):
    correct = validate_key(panel_without_invariants(seed=seed), "uid", "period")
    rekeyed = validate_key(renumbered(panel_without_invariants(seed=seed)), "row_id", "period")

    assert correct.status == "warn"
    assert (rekeyed.status, rekeyed.reason) == ("warn", "positional_key_suspected")


def test_row_order_does_not_change_the_verdict():
    df = panel_without_invariants()
    shuffled = df.sample(frac=1.0, random_state=5).reset_index(drop=True)

    assert validate_key(shuffled, "uid", "period").status == "warn"


def test_the_audit_names_the_sort_column():
    result = audit(renumbered(panel_without_invariants()), "period", key="row_id")

    finding = next(f for f in result.findings if f.code == "key_positional_suspected")
    assert "measure_0" in finding.detail
    assert result.worst == "warn"
