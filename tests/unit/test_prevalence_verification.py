"""The audit agreement of scripts/prevalence/verification.py."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from scripts.prevalence import verification

FIELDS = ["position", "kind", "dataset", "label", "evidence"]


def _write(path: Path, rows: list[dict]) -> None:
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def _row(position: int, kind: str, label: str) -> dict:
    return {"position": position, "kind": kind, "dataset": f"d{position}", "label": label,
            "evidence": "e"}  # fmt: skip


def test_kappa_is_one_for_identical_raters_and_zero_at_chance() -> None:
    assert verification.kappa([("yes", "yes"), ("no", "no")]) == 1.0
    assert verification.kappa([("yes", "yes"), ("yes", "no"), ("no", "yes"), ("no", "no")]) == 0.0
    assert verification.kappa([("no", "no"), ("no", "no")]) is None


def test_agree_codes_both_kinds_and_lists_disagreements(tmp_path: Path) -> None:
    _write(tmp_path / "labels.csv", [
        _row(1, "key", "broken"), _row(2, "key", "not broken"), _row(3, "key", "cannot tell"),
        _row(4, "leakage", "leak"), _row(5, "key", "broken"),
    ])  # fmt: skip
    _write(tmp_path / "audit_labels.csv", [
        _row(1, "key", "broken"), _row(2, "key", "cannot tell"), _row(3, "key", "cannot tell"),
        _row(4, "leakage", "leak"),
    ])  # fmt: skip
    (tmp_path / "audit_positions.json").write_text(json.dumps({"positions": [1, 2, 3, 4]}))
    result = verification.agree(tmp_path)
    assert result["all_rows"]["agree"] == 3
    assert result["key_rows"]["rows"] == 3
    assert result["both_decided"] == verification.agreement([("yes", "yes"), ("yes", "yes")])
    assert [d["position"] for d in result["disagreements"]] == [2]
    assert result["table"]["no / cannot tell"] == 1
    assert json.loads((tmp_path / "audit_agreement.json").read_text()) == json.loads(
        json.dumps(result)
    )


def test_agree_refuses_labels_that_are_not_the_audit_rows(tmp_path: Path) -> None:
    _write(tmp_path / "labels.csv", [_row(1, "key", "broken"), _row(2, "key", "broken")])
    _write(tmp_path / "audit_labels.csv", [_row(2, "key", "broken")])
    (tmp_path / "audit_positions.json").write_text(json.dumps({"positions": [1]}))
    with pytest.raises(SystemExit):
        verification.agree(tmp_path)
