"""The single-ID break scan (paneldx/breaks.py) and how it reaches a verdict.

A switch to another entity at one date is found, at that date, with the columns
that moved. The changes a real entity can show - a single column rescaled, a
shift shared by every ID, a shock that recovers, a gap - are not called breaks.
A suspected break is a warning that names damage, never a failure.
"""

from __future__ import annotations

import dataclasses
import json
import math

import numpy as np
import pandas as pd
import pytest

from paneldx import audit, validate_key
from paneldx import breaks as B
from paneldx.anchor import population, suspicion_from
from paneldx.policy import DEFAULT_KEY_POLICY
from paneldx.report import to_html, to_json
from paneldx.verify import DAMAGE_REASONS
from validation.harness import corruptions as C

SCAN = dataclasses.replace(DEFAULT_KEY_POLICY, break_scan=True)


def firms(n: int = 60, periods: int = 20, seed: int = 0) -> pd.DataFrame:
    """Firms whose size drifts slowly, with three size columns and a rate."""
    rng = np.random.default_rng(seed)
    size = rng.normal(5, 1, n)
    mix = rng.normal(0, 0.5, n)
    rate = rng.normal(0.1, 0.03, n)
    frames = []
    for t in range(periods):
        size = size + rng.normal(0, 0.05, n)
        mix = mix + rng.normal(0, 0.025, n)
        noise = lambda s: rng.normal(0, s, n)
        frames.append(
            pd.DataFrame(
                {
                    "firm": np.arange(n),
                    "year": 2000 + t,
                    "sales": np.exp(size + noise(0.05)),
                    "staff": np.exp(size - 2 + mix + noise(0.05)),
                    "assets": np.exp(size + 1 - mix + noise(0.05)),
                    "margin": rate + noise(0.01),
                }
            )
        )
    return pd.concat(frames, ignore_index=True)


def switched(seed: int = 0, when: str = "middle"):
    out = C.single_id_break(
        firms(seed=seed), ["firm"], "year", 1, np.random.default_rng(seed), when=when
    )
    (event,) = out.events
    return out.df, str(event.entity[0]), event.period


# --- numerical pieces --------------------------------------------------------


def test_normal_quantile_and_tail_agree_with_known_values():
    p = np.array([1e-10, 0.001, 0.025, 0.5, 0.975, 0.999])
    expected = [-6.361340902, -3.090232306, -1.959963985, 0.0, 1.959963985, 3.090232306]
    np.testing.assert_allclose(B.normal_quantile(p), expected, atol=1e-7)
    np.testing.assert_allclose(B.normal_upper_tail(np.array([1.959963985])), [0.025], atol=1e-9)


def test_chi_square_tail_and_the_stored_quantile_table():
    np.testing.assert_allclose(
        B.chi_square_upper_tail(np.array([3.841458821, 6.634896601]), 1), [0.05, 0.01], atol=1e-8
    )
    np.testing.assert_allclose(B.chi_square_upper_tail(np.array([11.07049769]), 5), [0.05])
    for i in range(0, len(B._DF_GRID), 12):
        df = B._DF_GRID[i]
        assert B._MEDIAN_TABLE[i] == pytest.approx(B.chi_square_quantile(0.5, df), rel=1e-6)
        assert B._UPPER_90_TABLE[i] == pytest.approx(B.chi_square_quantile(0.9, df), rel=1e-6)


def test_benjamini_hochberg_matches_the_step_up_rule():
    p = np.array([0.01, 0.04, 0.03, 0.2])
    np.testing.assert_allclose(B.benjamini_hochberg(p), [0.04, 0.16 / 3, 0.16 / 3, 0.2])


def test_the_percentile_pareto_fit_recovers_its_parameters_and_floors_the_shape():
    shape, scale = 0.3, 2.0
    excess = lambda c: scale * (c**-shape - 1) / shape
    fitted = B.pareto_from_percentiles(excess(0.5), excess(0.1))
    assert fitted == pytest.approx((shape, scale), rel=1e-6)
    # A ratio below the exponential's is a bounded tail: floored at shape 0.
    assert B.pareto_from_percentiles(1.0, 2.0)[0] == 0.0


def test_huge_values_in_the_top_percent_move_the_tail_only_by_their_ranks():
    # Their size is never read; they only push the percentiles up a few ranks,
    # which makes the null more conservative, by a bounded amount.
    rng = np.random.default_rng(3)
    clean = rng.chisquare(3, 2000)
    spiked = clean.copy()
    spiked[:10] = 1e6  # half of the top 1%: a break's dates
    query = np.array([20.0])
    before = B.empirical_null_p(np.append(query, clean), "pareto")[0]
    after = B.empirical_null_p(np.append(query, spiked), "pareto")[0]
    assert before <= after < 10 * before


@pytest.mark.parametrize("method", ["pareto", "chi_square", "lognormal"])
def test_every_null_gives_p_values_near_their_level_on_its_own_sample(method):
    rng = np.random.default_rng(1)
    sample = rng.chisquare(3, 40000)
    p = B.empirical_null_p(sample, method)
    assert (p <= 0.01).mean() <= 0.02


def test_the_pareto_null_is_calibrated_on_a_heavy_tail():
    sample = np.random.default_rng(2).standard_t(3, 100000) ** 2
    p = B.empirical_null_p(sample, "pareto")
    for level in (0.01, 0.001):
        assert (p <= level).mean() == pytest.approx(level, rel=0.3)


def test_the_joint_statistic_ignores_the_largest_columns():
    scores = np.array([[10.0, 1.0, 1.0], [10.0, 10.0, 0.0]])
    np.testing.assert_allclose(B.joint_statistic(scores, 1), [1.0, 50.0])


# --- the scan ----------------------------------------------------------------


def test_a_clean_panel_flags_nothing():
    scan = B.detect_breaks(firms(), "firm", "year")
    assert scan.measured
    assert scan.ids_scanned == 60
    assert scan.flagged == []


@pytest.mark.parametrize("when", ["early", "middle", "late"])
def test_a_switch_is_found_at_its_date(when):
    df, broken, date = switched(seed=1, when=when)
    scan = B.detect_breaks(df, "firm", "year")
    flagged = {item.entity: item for item in scan.flagged}
    assert broken in flagged
    hit = flagged[broken]
    assert hit.period == date
    assert hit.q_value <= scan.alpha
    assert len(hit.columns) >= 2
    assert set(flagged) == {broken}


def test_changes_a_real_entity_can_show_are_not_breaks():
    base = firms(seed=3)
    rng = np.random.default_rng(3)
    for made in (
        C.column_rescale(base, ["firm"], "year", 3, rng, factor=1000),
        C.column_rescale(base, ["firm"], "year", 3, rng, factor=0.5),
        C.macro_shock(base, ["firm"], "year", 1.0, rng),
        C.transient_shock(base, ["firm"], "year", 3, rng, length=1),
        C.gap_reentry(base, ["firm"], "year", 3, rng, length=2),
        C.trend_change(base, ["firm"], "year", 3, rng, growth=0.05),
    ):
        scan = B.detect_breaks(made.df, "firm", "year")
        touched = {str(e.entity[0]) for e in made.events}
        assert not touched & {f.entity for f in scan.flagged}, made.events[0].kind


def test_the_scan_is_deterministic():
    df, _, _ = switched(seed=4)
    first, second = B.detect_breaks(df, "firm", "year"), B.detect_breaks(df, "firm", "year")
    assert first.p_values == second.p_values
    assert first.flagged == second.flagged


def test_compound_keys_and_text_periods_are_named_as_the_user_wrote_them():
    df, broken, date = switched(seed=1)
    df = df.assign(country="X", year=df["year"].astype(str))
    scan = B.detect_breaks(df, ["country", "firm"], "year")
    assert [f.entity for f in scan.flagged] == [f"X|{broken}"]
    assert scan.flagged[0].period == str(date)


def test_it_says_why_it_could_not_scan():
    one_column = firms()[["firm", "year", "sales"]]
    scan = B.detect_breaks(one_column, "firm", "year")
    assert not scan.measured and "numeric column" in scan.reason
    short = firms(periods=5)
    scan = B.detect_breaks(short, "firm", "year")
    assert not scan.measured and "candidate dates" in scan.reason
    few = firms(n=12)
    scan = B.detect_breaks(few, "firm", "year")
    assert not scan.measured and "at least 20" in scan.reason


def test_suspicion_is_one_minus_q():
    df, broken, _ = switched(seed=1)
    scan = B.detect_breaks(df, "firm", "year")
    suspicion = scan.suspicion()
    assert suspicion[broken] >= 1 - scan.alpha
    assert all(0.0 <= v <= 1.0 for v in suspicion.values())
    assert math.isclose(sum(v >= 1 - scan.alpha for v in suspicion.values()), len(scan.flagged))


# --- the verdict -------------------------------------------------------------


def test_a_suspected_break_is_a_damage_warning_never_a_failure():
    df, broken, date = switched(seed=1)
    report = validate_key(df, "firm", "year", policy=SCAN)
    assert report.status == "warn"
    assert report.reason == "entity_break_suspected"
    assert report.reason in DAMAGE_REASONS
    assert report.verification.outcome == "damage_suspected"
    assert broken in report.verdict and str(date) in report.verdict
    assert "Without the break scan the key read" in report.verdict
    assert report.break_before


def test_the_scan_is_off_unless_the_policy_asks():
    df, _, _ = switched(seed=1)
    report = validate_key(df, "firm", "year")
    assert report.breaks is None
    assert report.reason != "entity_break_suspected"


def test_a_clean_panel_keeps_its_verdict_with_the_scan_on():
    plain = validate_key(firms(), "firm", "year")
    scanned = validate_key(firms(), "firm", "year", policy=SCAN)
    assert (scanned.status, scanned.reason) == (plain.status, plain.reason)
    assert scanned.breaks is not None and scanned.breaks.measured


def test_a_contradiction_keeps_its_own_reason():
    df, _, _ = switched(seed=1)
    doubled = pd.concat([df, df.iloc[:200]], ignore_index=True)
    report = validate_key(doubled, "firm", "year", policy=SCAN)
    assert report.status == "fail"
    assert report.reason == "duplicate_entity_period"


def test_reports_name_the_ids_and_dates():
    df, broken, date = switched(seed=1)
    result = audit(df, "year", key="firm", key_policy=SCAN)
    assert result.findings[0].code == "key_break_suspected"
    payload = json.loads(to_json(result))["keys"][0]["breaks"]
    assert payload["flagged"][0]["id"] == broken
    assert payload["flagged"][0]["period"] == str(date)
    assert payload["flagged"][0]["columns"]
    assert f"break: {broken}" in to_html(result)
    assert "break scan" in str(result.chosen)


def test_the_anchor_targets_the_flagged_ids():
    df, broken, _ = switched(seed=1)
    report = validate_key(df, "firm", "year", policy=SCAN)
    ids = population(df, ["firm"], "year")
    scores, note = suspicion_from(report, ids)
    assert scores is not None
    assert "break scan" in note
    assert scores[ids.index(broken)] == max(scores)


def test_the_cli_switch_turns_the_scan_on(tmp_path, capsys):
    from paneldx.cli import main

    df, broken, _ = switched(seed=1)
    path = tmp_path / "panel.csv"
    df.to_csv(path, index=False)
    main(["audit", str(path), "--time", "year", "--key", "firm", "--breaks"])
    out = capsys.readouterr().out
    assert "Entity break suspected" in out
    assert broken in out


def test_inside_validate_key_the_scan_uses_the_measurements_sampling_budget():
    small = dataclasses.replace(SCAN, break_sample_cells=600, break_sample_entities=30)
    report = validate_key(firms(), "firm", "year", policy=small)
    assert report.breaks is not None and report.breaks.measured
    assert report.breaks.ids_scanned == 30
    assert "30 of 60 entities" in report.breaks.sample
