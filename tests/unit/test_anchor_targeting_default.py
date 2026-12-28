"""`paneldx anchor` targets break-scan flags only under --independent-errors."""

import dataclasses

import paneldx.cli as cli
from paneldx.policy import DEFAULT_KEY_POLICY
from tests.factories import make_panel


def _policies_used(tmp_path, monkeypatch, extra):
    seen = []
    real = cli.validate_key

    def spy(*args, **kwargs):
        seen.append(kwargs.get("policy", DEFAULT_KEY_POLICY))
        return real(*args, **kwargs)

    monkeypatch.setattr(cli, "validate_key", spy)
    path = tmp_path / "panel.csv"
    make_panel(n_entities=60, n_periods=4).to_csv(path, index=False)
    out = tmp_path / "design"
    cli.main(["anchor", str(path), "--key", "uid", "--time", "period", "--out", str(out), *extra])
    return seen


def test_the_default_anchor_does_not_run_the_break_scan(tmp_path, monkeypatch):
    policies = _policies_used(tmp_path, monkeypatch, [])
    assert policies
    assert not any(p.break_scan for p in policies)


def test_independent_errors_targets_break_flags(tmp_path, monkeypatch):
    policies = _policies_used(tmp_path, monkeypatch, ["--independent-errors"])
    assert any(p.break_scan for p in policies)
    assert dataclasses.replace(DEFAULT_KEY_POLICY, break_scan=True) in policies
