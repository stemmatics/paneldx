"""The prevalence registry checks itself: split, exclusions, S1 and targets.

Reads only the committed registry files under validation/prevalence/ and the
rules in scripts/prevalence/rules.py. No candidate data is opened.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path

import pytest

from scripts.prevalence import rules

PREVALENCE = Path(__file__).resolve().parents[2] / "validation" / "prevalence"


def _load(name: str) -> dict:
    data: dict = json.loads((PREVALENCE / name).read_text())
    return data


@pytest.fixture(scope="module")
def candidates() -> list[dict]:
    return list(_load("candidates.json")["candidates"])


def _stratum(candidate: dict) -> str:
    """Registry 1.0.0's strata, or `<supplement>:<source_type>|<domain>` (S1.7, S2.5)."""
    base = f"{candidate['source_type']}|{candidate['domain']}"
    supplement = candidate.get("supplement")
    return f"{supplement}:{base}" if supplement else base


def test_split_is_rederived_from_the_registry(candidates):
    """plan_draft.md 2.2: anyone can re-derive every half from candidates.json."""
    strata: dict[str, list[str]] = defaultdict(list)
    for candidate in candidates:
        strata[_stratum(candidate)].append(candidate["id"])
    split = _load("split.json")
    assert rules.split(dict(strata), split["seed"]) == split["assignments"]
    assert set(split["assignments"]) == {c["id"] for c in candidates}


def test_one_candidate_per_family(candidates):
    counts = Counter(c["family_id"] for c in candidates)
    assert [f for f, n in counts.items() if n > 1] == []


def test_every_candidate_is_excluded_from_llm_training(candidates):
    exclusion = _load("llm_training_exclusion.json")
    ids = {d["id"] for d in exclusion["datasets"]}
    families = set(exclusion["family_ids"])
    assert [c["id"] for c in candidates if c["id"] not in ids] == []
    assert [c["id"] for c in candidates if c["family_id"] not in families] == []


def test_s1_candidates_meet_their_registration_rules(candidates):
    """criteria.md S1.2, as far as the registry records it."""
    for c in (c for c in candidates if c.get("supplement") == "S1"):
        assert c["source"] == "openml"
        assert c["target_column_basis"].startswith("declared:")
        assert c["target_column"] not in {c["entity_column"], c["time_column"]}
        assert c["target_column"] not in c["set_aside_columns"]
        if "counts_not_verified" in c["flags"]:
            assert c["counts"]["rows"] >= 5_000
            continue
        assert c["counts"]["rows"] >= 5_000
        assert c["counts"]["entities"] >= 50
        assert c["counts"]["periods"] >= 4


def test_s1_does_not_move_registry_1_0_0(candidates):
    """S1.7: registry 1.0.0's 467 candidates keep their halves (232 A, 235 B)."""
    split = _load("split.json")["assignments"]
    old = [c["id"] for c in candidates if c.get("supplement") is None]
    assert len(old) == 467
    assert Counter(split[i] for i in old) == {"A": 232, "B": 235}


def test_targets_cover_the_1_0_0_openml_and_uci_candidates(candidates):
    targets = _load("targets.json")["targets"]
    expected = {
        c["id"]
        for c in candidates
        if c["source"] in ("openml", "uci") and c.get("supplement") is None
    }
    assert set(targets) == expected
    for record in targets.values():
        assert record["leakage_eligible"] is (record["reason"] is None)


@pytest.mark.parametrize(
    ("columns", "time", "entity"),
    [
        ([("Country", False), ("Year", False), ("gdp", False)], "Year", "Country"),
        ([("store_id", False), ("date", False)], "date", "store_id"),
        ([("countryid", False), ("survey_year", False)], "survey_year", "countryid"),
        # A1: a record-keeping timestamp is never the time column.
        ([("id", False), ("date_modified", False)], None, None),
        # The entity is never the chosen time column.
        ([("year_id", False), ("value", False)], "year_id", None),
    ],
)
def test_name_rules(columns, time, entity):
    chosen_time, chosen_entity = rules.choose(columns)
    assert (chosen_time or {}).get("column") == time
    assert (chosen_entity or {}).get("column") == entity


def test_synthetic_and_reserved():
    assert rules.synthetic("BNG(adult)", "")
    assert rules.synthetic("cpu", "an artificial dataset")
    assert not rules.synthetic("electricity", "half-hourly prices")
    assert rules.reserved("Grunfeld", "") == "project_used"
    assert rules.reserved("x", "from the Penn World Table") == "project_used"
    assert rules.reserved("x", "FDIC call reports") == "reserved_held_out_3"
    assert rules.reserved("x", "Correlates of War") == "reserved_natural_experiments"
    assert rules.reserved("crime_rates_usa", "violent crime by county") is None
