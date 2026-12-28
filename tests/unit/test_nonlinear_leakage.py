"""Non-linear target reconstruction (`nonlinear_leakage`, the `ml` extra)."""

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("sklearn")

from paneldx import audit, nonlinear_leakage, target_leakage
from paneldx.cli import main
from paneldx.optional import MissingDependency
from tests.factories import make_panel

FEATURES = ["revenue", "cost", "noise"]


def panel(n_entities=1000, n_periods=6, seed=0):
    rng = np.random.default_rng(seed)
    entity = np.repeat(np.arange(n_entities), n_periods)
    return pd.DataFrame(
        {
            "id": entity,
            "t": np.tile(np.arange(n_periods), n_entities),
            "revenue": rng.lognormal(3, 1, len(entity)),
            "cost": rng.lognormal(2.5, 1, len(entity)),
            "noise": rng.normal(size=len(entity)),
            "trait": rng.normal(size=n_entities)[entity],
        }
    )


def test_a_margin_fails_where_the_linear_screen_passes():
    df = panel()
    df["margin"] = (df.revenue - df.cost) / df.revenue
    linear = target_leakage(df, "margin", FEATURES)
    report = nonlinear_leakage(df, "margin", FEATURES, key="id")
    assert linear.status == "pass"
    assert report.status == "fail", report
    assert report.split == "entity"
    assert {name for name, _ in report.top_contributors[:2]} == {"revenue", "cost"}
    assert "linear screen does not see it" in report.verdict


@pytest.mark.parametrize(
    "make",
    [
        lambda df: (df.revenue > df.revenue.median()).astype(float),
        lambda df: df.revenue * df.noise,
        lambda df: np.log(df.cost) + df.noise**2,
    ],
    ids=["threshold", "interaction", "log_square"],
)
def test_other_row_level_forms_are_flagged(make):
    df = panel()
    df["y"] = make(df)
    assert nonlinear_leakage(df, "y", FEATURES, key="id").status in ("fail", "warn")


def test_an_independent_target_passes():
    df = panel()
    df["y"] = np.random.default_rng(9).normal(size=len(df))
    report = nonlinear_leakage(df, "y", FEATURES, key="id")
    assert report.status == "pass"
    assert report.r2 < 0.2


def test_holding_out_entities_stops_a_model_remembering_them():
    """A target fixed within each entity, with a trait that names the entity."""
    df = panel()
    df["y"] = np.random.default_rng(3).normal(size=df.id.nunique())[df.id]
    grouped = nonlinear_leakage(df, "y", [*FEATURES, "trait"], key="id")
    assert grouped.status == "pass", grouped


def test_without_a_key_a_leak_can_warn_but_not_fail():
    df = panel()
    df["margin"] = (df.revenue - df.cost) / df.revenue
    report = nonlinear_leakage(df, "margin", FEATURES)
    assert report.split == "row"
    assert report.status == "warn"
    assert "pass the key" in report.verdict


def test_a_small_panel_is_inconclusive():
    df = panel(n_entities=400, n_periods=10)
    df["margin"] = (df.revenue - df.cost) / df.revenue
    report = nonlinear_leakage(df, "margin", FEATURES, key="id")
    assert report.status == "inconclusive"
    assert "at least" in report.verdict


def test_too_few_entities_is_inconclusive():
    df = panel(n_entities=60, n_periods=100)
    df["margin"] = (df.revenue - df.cost) / df.revenue
    report = nonlinear_leakage(df, "margin", FEATURES, key="id")
    assert report.status == "inconclusive"
    assert "entities" in report.verdict


def test_a_non_numeric_target_is_inconclusive():
    df = panel()
    df["label"] = np.where(df.revenue > 20, "high", "low")
    assert nonlinear_leakage(df, "label", FEATURES, key="id").status == "inconclusive"


def test_a_missing_key_column_raises():
    df = panel()
    df["y"] = df.revenue * df.cost
    with pytest.raises(KeyError, match="ghost"):
        nonlinear_leakage(df, "y", FEATURES, key="ghost")


def test_the_key_is_never_a_feature():
    df = panel()
    df["y"] = df["id"] * 2.0
    report = nonlinear_leakage(df, "y", ["id", *FEATURES], key="id")
    assert report.n_features == len(FEATURES)
    assert report.status == "pass"


def test_large_panels_are_subsampled_by_entity():
    from dataclasses import replace

    from paneldx.policy import DEFAULT_TRAP_POLICY

    df = panel(n_entities=2000, n_periods=6)
    df["margin"] = (df.revenue - df.cost) / df.revenue
    policy = replace(DEFAULT_TRAP_POLICY, nonlinear_sample_rows=6_000)
    report = nonlinear_leakage(df, "margin", FEATURES, key="id", policy=policy)
    assert report.n_rows == 6_000
    assert report.n_entities == 1000
    assert report.status == "fail"


def test_the_same_seed_gives_the_same_report():
    df = panel()
    df["margin"] = (df.revenue - df.cost) / df.revenue
    first = nonlinear_leakage(df, "margin", FEATURES, key="id", random_state=4)
    second = nonlinear_leakage(df, "margin", FEATURES, key="id", random_state=4)
    assert first.r2 == second.r2
    assert first.top_contributors == second.top_contributors


def test_audit_runs_it_only_when_asked():
    df = make_panel(n_entities=1100, n_periods=5)
    df["y"] = df["total_spend"] / df["total_visits"]
    plain = audit(df, "period", key="uid", target="y")
    asked = audit(df, "period", key="uid", target="y", nonlinear=True)
    assert plain.nonlinear_leakage is None
    assert not any(f.code.startswith("nonlinear") for f in plain.findings)
    assert asked.nonlinear_leakage is not None
    assert asked.nonlinear_leakage.split == "entity"
    assert "nonlinear_leakage" in {f.code for f in asked.findings}
    # A leak in the target says nothing about the key.
    assert asked.chosen.status == plain.chosen.status
    assert asked.chosen.reason == plain.chosen.reason


def test_a_missing_scikit_learn_names_the_install_command(monkeypatch):
    import paneldx.nonlinear as module

    def missing(name):
        raise MissingDependency(name, "ml")

    monkeypatch.setattr(module, "require", missing)
    df = panel()
    df["y"] = df.revenue * df.cost
    with pytest.raises(MissingDependency, match=r"paneldx\[ml\]"):
        nonlinear_leakage(df, "y", FEATURES, key="id")


def test_the_cli_flag(tmp_path, capsys):
    df = make_panel(n_entities=1100, n_periods=5)
    df["y"] = df["total_spend"] / df["total_visits"]
    path = tmp_path / "panel.csv"
    df.to_csv(path, index=False)
    code = main(
        ["audit", str(path), "--time", "period", "--key", "uid", "--target", "y", "--nonlinear"]
    )
    out = capsys.readouterr().out
    assert "non-linear model" in out
    assert code != 0


def test_a_sampling_budget_below_the_minimum_is_inconclusive():
    """The size rules judge the rows the model sees, not the rows before sampling."""
    from dataclasses import replace

    from paneldx.policy import DEFAULT_TRAP_POLICY

    df = panel(n_entities=2000, n_periods=6)
    df["margin"] = (df.revenue - df.cost) / df.revenue
    for budget in (50, 4_000):
        policy = replace(DEFAULT_TRAP_POLICY, nonlinear_sample_rows=budget)
        report = nonlinear_leakage(df, "margin", FEATURES, key="id", policy=policy)
        assert report.n_rows < policy.nonlinear_minimum_rows
        assert report.status == "inconclusive"
        assert "complete rows" in report.verdict


def test_a_short_fold_is_inconclusive():
    """An uneven split of whole entities can leave one half short of the minimum."""
    df = panel(n_entities=120, n_periods=6)
    # A few entities hold most rows: whichever half gets them, the other is short.
    big = pd.concat(
        [panel(n_entities=4, n_periods=1500, seed=1).assign(id=lambda d: d.id + 10_000)]
    )
    df = pd.concat([df, big], ignore_index=True)
    df["margin"] = (df.revenue - df.cost) / df.revenue
    report = nonlinear_leakage(df, "margin", FEATURES, key="id")
    assert report.status == "inconclusive"
    assert "half holds" in report.verdict


def test_held_out_targets_do_not_enter_what_the_model_is_trained_on(monkeypatch):
    """Changing every held-out target leaves the training target the model sees unchanged."""
    from sklearn.ensemble import HistGradientBoostingRegressor

    from paneldx.nonlinear import _split, normal_scores, normal_scores_from

    seen = []
    fit = HistGradientBoostingRegressor.fit

    def recording(self, X, y, *args, **kwargs):
        seen.append(np.array(y, copy=True))
        return fit(self, X, y, *args, **kwargs)

    monkeypatch.setattr(HistGradientBoostingRegressor, "fit", recording)
    df = panel(n_entities=1000, n_periods=6)
    df["margin"] = (df.revenue - df.cost) / df.revenue
    held = _split(len(df), df["id"].to_numpy(), seed=0)
    changed = df.copy()
    changed.loc[held, "margin"] = changed.loc[held, "margin"] * 1_000 + 7
    nonlinear_leakage(df, "margin", FEATURES, key="id")
    nonlinear_leakage(changed, "margin", FEATURES, key="id")
    assert len(seen) == 2
    np.testing.assert_array_equal(seen[0], seen[1])

    # On the reference itself the fitted scale is the plain one, and a value
    # between two reference values lands between their scores.
    raw = df["margin"].to_numpy()
    np.testing.assert_allclose(normal_scores_from(raw, raw), normal_scores(raw))
    ordered = np.sort(raw)
    between = normal_scores_from(raw, np.array([(ordered[10] + ordered[11]) / 2]))[0]
    assert (
        normal_scores_from(raw, ordered[[10]])[0]
        < between
        < normal_scores_from(raw, ordered[[11]])[0]
    )


def test_held_out_targets_beyond_the_training_range_are_inconclusive_not_a_pass():
    """Publication review, P2 6: on the training rank scale every held-out target is one value."""
    from paneldx.nonlinear import _split

    df = panel(n_entities=1000, n_periods=6)
    df["square"] = df.revenue**2
    held = _split(len(df), df["id"].to_numpy(), seed=0)
    df.loc[held, "square"] += df["square"].max() + 1.0  # every held-out target above the rest
    report = nonlinear_leakage(df, "square", FEATURES, key="id")
    assert report.status == "inconclusive"
    assert "one value on the training rows' rank scale" in report.verdict
    assert report.top_contributors == []


def test_a_non_finite_r2_is_inconclusive(monkeypatch):
    import paneldx.nonlinear as module

    monkeypatch.setattr(module, "_r2", lambda y, predicted: float("-inf"))
    df = panel(n_entities=1000, n_periods=6)
    df["margin"] = (df.revenue - df.cost) / df.revenue
    report = nonlinear_leakage(df, "margin", FEATURES, key="id")
    assert report.status == "inconclusive"
    assert "not finite" in report.verdict
