"""paneldx.sources: Clopper-Pearson bounds, source cards, refusal of a stated e below them."""

import json
import math
from pathlib import Path

import numpy as np
import pytest

from paneldx.active_anchor import binomial_tail
from paneldx.lookup import Check, LookupRule
from paneldx.sources import (
    CardUse,
    SourceCardError,
    card_sha256,
    check_stated,
    clopper_pearson_upper,
    cluster_bootstrap_upper,
    finite_population_upper,
    load_card,
    make_card,
    rates_from_card,
    save_card,
)

RULE = LookupRule((Check("population", "population", 0.05),), window="from_first")
CARDS = Path(__file__).resolve().parents[2] / "validation" / "results" / "source_cards"


def card(fa=17, n=217, cells=None, **kw):
    return make_card(
        card_id="test:src:pop:r3",
        panel="test",
        panel_issuer="issuer",
        source="source 2024",
        variable="population",
        rule=RULE,
        split="development",
        false_alarm_ids=[f"id{i}" for i in range(fa)],
        n_ids=n,
        miss_by_cell=cells if cells is not None else {"shuffle": {"n": 500, "misses": 2}},
        **kw,
    )


def test_clopper_pearson_closed_forms_and_published_values():
    assert clopper_pearson_upper(0, 51, 0.05) == pytest.approx(1 - 0.05 ** (1 / 51), abs=1e-12)
    assert clopper_pearson_upper(0, 51, 0.05) == pytest.approx(0.057, abs=5e-4)
    assert clopper_pearson_upper(17, 217, 0.05) == pytest.approx(0.115, abs=5e-4)
    assert clopper_pearson_upper(42, 197, 0.05) == pytest.approx(0.267, abs=5e-4)
    assert clopper_pearson_upper(0, 125, 0.05) == pytest.approx(0.024, abs=5e-4)
    assert clopper_pearson_upper(46, 46, 0.01) == 1.0
    assert clopper_pearson_upper(0, 0, 0.01) == 1.0


@pytest.mark.parametrize(("k", "n"), [(0, 10), (3, 46), (17, 217), (99, 100)])
def test_the_bound_is_exact_and_never_below_it(k, n):
    u = clopper_pearson_upper(k, n, 0.01)
    # P(X <= k | p = u) is delta, from above: the bound is not optimistic.
    cdf = 1 - binomial_tail(k + 1, n, u)
    assert cdf <= 0.01 + 1e-9
    assert 1 - binomial_tail(k + 1, n, u - 1e-6) > 0.01
    assert u >= k / n


def test_bounds_grow_with_confidence_and_count():
    assert clopper_pearson_upper(3, 46, 0.01) > clopper_pearson_upper(3, 46, 0.05)
    assert clopper_pearson_upper(4, 46, 0.05) > clopper_pearson_upper(3, 46, 0.05)
    with pytest.raises(ValueError):
        clopper_pearson_upper(5, 4)
    with pytest.raises(ValueError):
        clopper_pearson_upper(1, 4, delta=0)


def test_cluster_bootstrap_widens_when_errors_cluster():
    flags = [True] * 10 + [False] * 90
    spread = [i % 10 for i in range(100)]  # one flag in each of ten clusters
    together = [0] * 10 + [1 + i % 9 for i in range(90)]  # all flags in one cluster
    a = cluster_bootstrap_upper(flags, spread, delta=0.05, seed=1)
    b = cluster_bootstrap_upper(flags, together, delta=0.05, seed=1)
    assert b > a
    assert cluster_bootstrap_upper([False] * 20, list(range(20))) == 0.0
    with pytest.raises(ValueError):
        cluster_bootstrap_upper([True], [1, 2])


def test_a_card_records_counts_bounds_and_the_rule():
    c = card(cells={"shuffle": {"n": 500, "misses": 2}, "rekey": {"n": 40, "misses": 4}})
    assert (c.false_alarms, c.n_ids, c.n_damaged, c.misses) == (17, 217, 540, 6)
    assert c.false_alarm_ucb == clopper_pearson_upper(17, 217, 0.01)
    # The miss bound is the worst cell's, not the pooled one.
    assert c.miss_ucb == clopper_pearson_upper(4, 40, 0.01)
    assert c.rule_hash == RULE.rule_hash()
    assert c.false_alarm_rate == pytest.approx(17 / 217)
    assert c.usable()


def test_cards_round_trip_and_tampering_is_refused(tmp_path):
    c = card()
    path = tmp_path / "c.json"
    save_card(c, path)
    assert load_card(path) == c
    assert card_sha256(load_card(path)) == card_sha256(c)
    payload = json.loads(path.read_text())
    payload["false_alarm_ucb"] = 0.05
    path.write_text(json.dumps(payload))
    with pytest.raises(SourceCardError, match="does not follow"):
        load_card(path)
    payload["format"] = "something"
    path.write_text(json.dumps(payload))
    with pytest.raises(SourceCardError, match="not a paneldx source card"):
        load_card(path)


def test_a_stated_error_below_the_cards_bound_is_refused():
    c = card()
    with pytest.raises(SourceCardError, match="below what source card"):
        check_stated(c, 0.05)
    with pytest.raises(SourceCardError, match="miss rate"):
        check_stated(c, 0.2, miss=0.001)
    check_stated(c, c.false_alarm_ucb, c.miss_ucb)
    check_stated(c, 0.2, 0.2)


def where(c):
    """Used exactly where it was measured."""
    return CardUse(population=c.panel, rule_hash=c.rule_hash)


def test_rates_default_to_the_cards_bounds_and_stated_rates_must_reach_them():
    c = card()
    assert rates_from_card(c, use=where(c)) == (c.false_alarm_ucb, c.miss_ucb)
    assert rates_from_card(c, source_error=0.3, use=where(c)) == (0.3, 0.3)
    with pytest.raises(SourceCardError):
        rates_from_card(c, source_error=0.1, use=where(c))
    no_miss = card(cells={})
    assert no_miss.miss_ucb is None
    with pytest.raises(SourceCardError, match="no measured miss rate"):
        rates_from_card(no_miss, use=where(no_miss))
    assert rates_from_card(no_miss, miss=0.05, use=where(no_miss))[1] == 0.05


def test_a_card_that_cannot_decide_anything_is_refused():
    useless = card(fa=46, n=46)
    assert not useless.usable()
    with pytest.raises(SourceCardError, match="cannot fail or verify"):
        rates_from_card(useless, source_error=0.49, use=where(useless))


def test_a_card_is_refused_unless_told_where_it_is_used():
    """Review finding (0.7.0): a card was accepted for any population."""
    c = card()
    with pytest.raises(SourceCardError, match="say where it is used"):
        rates_from_card(c)


@pytest.mark.parametrize("field", ["population", "rule_hash"])
def test_a_card_is_refused_on_another_population_or_rule(field):
    c = card()
    elsewhere = CardUse(
        population="another_panel" if field == "population" else c.panel,
        rule_hash="0" * 16 if field == "rule_hash" else c.rule_hash,
    )
    with pytest.raises(SourceCardError, match="do not transfer"):
        rates_from_card(c, use=elsewhere)


def test_the_committed_cards_load_and_rebuild_from_committed_results():
    from validation.harness.source_cards import build_cards, card_file

    files = sorted(CARDS.glob("*.json"))
    assert len(files) == 8
    loaded = {p.name: load_card(p) for p in files}
    for built in build_cards():
        assert loaded[card_file(built)] == built
    wdi = next(c for c in loaded.values() if c.panel == "wdi_population")
    assert (wdi.false_alarms, wdi.n_ids) == (17, 217)
    assert math.isclose(wdi.bounds(0.05)[0], 0.1152, abs_tol=5e-4)
    price = next(c for c in loaded.values() if c.variable == "sales, price")
    assert not price.usable()


def test_miss_counts_cover_every_planted_cell():
    for p in CARDS.glob("*.json"):
        c = load_card(p)
        assert set(c.miss_by_cell) == {
            "rekey",
            "shuffle",
            "merge_10",
            "merge_20",
            "split_10",
            "split_20",
            "partial_first_10",
            "partial_first_20",
            "late_window_10",
            "late_window_20",
        }
        assert c.n_damaged == sum(v["n"] for v in c.miss_by_cell.values())
        assert np.isfinite(c.miss_ucb)


@pytest.mark.parametrize(("population", "n"), [(46, 23), (217, 108), (326, 60)])
def test_the_finite_population_bound_covers_the_ids_not_measured(population, n):
    """Exact: over every random sample, the rest exceeds the bound at most delta of the time."""
    delta = 0.05
    total = math.comb(population, n)
    bounds = [finite_population_upper(k, n, population, delta) for k in range(n + 1)]
    for disputes in range(0, population + 1, 3):
        miss = sum(
            math.comb(disputes, x) * math.comb(population - disputes, n - x)
            for x in range(min(n, disputes) + 1)
            if (disputes - x) / (population - n) > bounds[x] + 1e-12
        )
        assert miss / total <= delta


def test_the_finite_population_bound_matches_the_paper_and_refuses_bad_counts():
    # cigar in E1: the binomial bound was exceeded when all 3 disputes fell in the other half.
    assert clopper_pearson_upper(0, 23, 0.05) < 3 / 23 <= finite_population_upper(0, 23, 46, 0.05)
    assert finite_population_upper(0, 60, 10**6, 0.01) == pytest.approx(
        clopper_pearson_upper(0, 60, 0.01), abs=1e-4
    )
    for bad in ((3, 2, 10), (0, 10, 10), (0, 0, 10)):
        with pytest.raises(ValueError):
            finite_population_upper(*bad)
