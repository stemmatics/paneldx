"""The source error split in two: false alarms for the fail test, misses for the verified bound.

The defaults keep every 0.6.0 number: equal rates score bit for bit as a single
source error, and a design with neither rate nor card is written exactly as before.
"""

import dataclasses
import json

import numpy as np
import pandas as pd
import pytest

from paneldx.active_anchor import design, estimate
from paneldx.anchor import (
    draw_anchor,
    fails_with,
    load_anchor,
    save_anchor,
    verifiable_with,
)
from paneldx.cli import main
from paneldx.lookup import Check, LookupRule
from paneldx.sources import CardUse, SourceCardError, make_card, save_card

IDS = [f"id{i:03d}" for i in range(200)]


def scored(seed, e=0.05, **kw):
    d = design(IDS, np.linspace(0, 1, len(IDS)), budget=40, seed=seed)
    rng = np.random.default_rng(seed)
    answers = {i: bool(rng.random() < 0.15) for i in d.ask}
    return d, answers


@pytest.mark.parametrize("seed", range(25))
@pytest.mark.parametrize("independent", [False, True])
@pytest.mark.parametrize("e", [0.0, 0.01, 0.05, 0.115, 0.27])
def test_equal_rates_score_bit_for_bit_as_one_source_error(seed, independent, e):
    d, answers = scored(seed)
    old = estimate(d, answers, source_error=e, independent_errors=independent)
    new = estimate(d, answers, source_error=0.3, independent_errors=independent,
                   false_alarm=e, miss=e)  # fmt: skip
    for f in ("verdict", "theta_hat", "approx_interval", "fail_p_value", "verified_upper",
              "reason", "source_error"):  # fmt: skip
        assert getattr(new, f) == getattr(old, f), f
    assert (old.false_alarm, old.miss) == (e, e)
    assert not old.rates_apart


def test_the_fail_test_uses_only_false_alarms_and_verified_only_misses():
    d, answers = scored(3)
    base = estimate(d, answers, false_alarm=0.05, miss=0.05)
    more_miss = estimate(d, answers, false_alarm=0.05, miss=0.3)
    more_fa = estimate(d, answers, false_alarm=0.3, miss=0.05)
    assert more_miss.fail_p_value == base.fail_p_value
    assert more_miss.verified_upper > base.verified_upper
    assert more_fa.verified_upper == base.verified_upper
    assert more_fa.fail_p_value >= base.fail_p_value
    assert more_fa.rates_apart and more_fa.source_error == 0.3
    with pytest.raises(ValueError, match="miss"):
        estimate(d, answers, miss=0.5)
    with pytest.raises(ValueError, match="source_error"):
        estimate(d, answers, source_error=0.6)


def panel(n_ids=60, periods=4):
    return pd.DataFrame(
        {
            "id": np.repeat([f"e{i:02d}" for i in range(n_ids)], periods),
            "t": np.tile(np.arange(periods), n_ids),
        }
    )


def test_a_design_without_split_or_card_is_written_as_before(tmp_path):
    a = draw_anchor(panel(), "id", "t", budget=20, seed=7, data_sha256="x")
    assert (a.false_alarm, a.miss, a.source_card) == (None, None, None)
    save_anchor(a, tmp_path / "a.json")
    payload = json.loads((tmp_path / "a.json").read_text())
    assert payload["version"] == 1
    assert not {"false_alarm", "miss", "source_card"} & set(payload)
    back = load_anchor(tmp_path / "a.json")
    assert (back.false_alarm, back.miss) == (None, None)
    assert back.score() == a.score()


def test_split_rates_are_saved_and_only_made_stricter(tmp_path):
    a = draw_anchor(panel(), "id", "t", budget=20, seed=7, false_alarm=0.02, miss=0.1)
    assert (a.false_alarm_rate, a.miss_rate, a.source_error) == (0.02, 0.1, 0.1)
    save_anchor(a, tmp_path / "a.json")
    payload = json.loads((tmp_path / "a.json").read_text())
    assert (payload["version"], payload["false_alarm"], payload["miss"]) == (2, 0.02, 0.1)
    back = load_anchor(tmp_path / "a.json")
    assert (back.false_alarm_rate, back.miss_rate) == (0.02, 0.1)
    assert load_anchor(tmp_path / "a.json", false_alarm=0.03).false_alarm_rate == 0.03
    with pytest.raises(ValueError, match="stricter"):
        load_anchor(tmp_path / "a.json", miss=0.05)
    with pytest.raises(ValueError, match="stricter"):
        load_anchor(tmp_path / "a.json", source_error=0.05)  # below the recorded miss rate
    both = load_anchor(tmp_path / "a.json", source_error=0.2)
    assert (both.false_alarm_rate, both.miss_rate) == (0.2, 0.2)
    payload["version"] = 9
    (tmp_path / "b.json").write_text(json.dumps(payload))
    with pytest.raises(ValueError, match="format 9"):
        load_anchor(tmp_path / "b.json")


def test_thresholds_use_their_own_rate():
    a = draw_anchor(panel(), "id", "t", budget=20, seed=7)
    looser_miss = dataclasses.replace(a, false_alarm=0.05, miss=0.3)
    assert fails_with(looser_miss) == fails_with(a)
    assert verifiable_with(looser_miss) > verifiable_with(a)


def source_card(tmp_path, fa=3, n=200):
    c = make_card(
        card_id="t:src:v:r3",
        panel="t",
        panel_issuer="i",
        source="s",
        variable="v",
        rule=LookupRule((Check("v", "v", 0.05),)),
        split="development",
        false_alarm_ids=[f"x{i}" for i in range(fa)],
        n_ids=n,
        miss_by_cell={"shuffle": {"n": 400, "misses": 1}},
    )
    path = tmp_path / "card.json"
    save_card(c, path)
    return c, path


def test_draw_anchor_takes_its_rates_from_a_card_and_refuses_lower_ones(tmp_path):
    c, path = source_card(tmp_path)
    use = CardUse(population=c.panel, rule_hash=c.rule_hash)
    a = draw_anchor(
        panel(), "id", "t", budget=20, seed=7, source_card=c, source_card_path=path,
        source_card_use=use,
    )  # fmt: skip
    assert a.source_card["used_on"] == {"population": c.panel, "rule_hash": c.rule_hash}
    assert (a.false_alarm_rate, a.miss_rate) == (c.false_alarm_ucb, c.miss_ucb)
    assert a.source_card["card_id"] == c.card_id and a.source_card["file"] == "card.json"
    save_anchor(a, tmp_path / "a.json")
    assert load_anchor(tmp_path / "a.json").source_card == a.source_card
    with pytest.raises(SourceCardError, match="below what source card"):
        draw_anchor(
            panel(), "id", "t", budget=20, seed=7, source_card=c, source_error=0.01,
            source_card_use=use,
        )  # fmt: skip
    stricter = draw_anchor(
        panel(), "id", "t", budget=20, seed=7, source_card=c, source_error=0.2,
        source_card_use=use,
    )  # fmt: skip
    with pytest.raises(SourceCardError, match="say where it is used"):
        draw_anchor(panel(), "id", "t", budget=20, seed=7, source_card=c)
    assert (stricter.false_alarm_rate, stricter.miss_rate) == (0.2, 0.2)


def test_cli_anchor_with_a_source_card(tmp_path, capsys):
    data = tmp_path / "p.csv"
    panel().to_csv(data, index=False)
    c, card = source_card(tmp_path)
    out = tmp_path / "p.csv.paneldx-anchor.json"
    args = ["anchor", str(data), "--key", "id", "--time", "t", "--budget", "15", "--seed", "3",
            "--card-population", c.panel, "--card-rule-hash", c.rule_hash]  # fmt: skip
    with pytest.raises(SystemExit, match="refusing the source error"):
        main([*args[:-4], "--source-card", str(card)])
    with pytest.raises(SystemExit, match="refusing the source error"):
        main([*args, "--source-card", str(card), "--source-error", "0.01"])
    assert not out.exists()
    assert main([*args, "--source-card", str(card)]) == 0
    assert "source error from card t:src:v:r3" in capsys.readouterr().out
    payload = json.loads(out.read_text())
    assert payload["version"] == 2 and payload["source_card"]["card_id"] == "t:src:v:r3"


def test_cli_anchor_without_a_card_still_defaults_to_five_percent(tmp_path):
    data = tmp_path / "p.csv"
    panel().to_csv(data, index=False)
    main(["anchor", str(data), "--key", "id", "--time", "t", "--budget", "15", "--seed", "3"])
    payload = json.loads((tmp_path / "p.csv.paneldx-anchor.json").read_text())
    assert (payload["version"], payload["source_error"]) == (1, 0.05)


def test_cli_refuses_a_card_that_cannot_decide(tmp_path):
    data = tmp_path / "p.csv"
    panel().to_csv(data, index=False)
    c, card = source_card(tmp_path, fa=46, n=46)
    with pytest.raises(SystemExit, match="cannot fail or verify"):
        main(["anchor", str(data), "--key", "id", "--time", "t", "--source-card", str(card),
              "--card-population", c.panel, "--card-rule-hash", c.rule_hash])  # fmt: skip
