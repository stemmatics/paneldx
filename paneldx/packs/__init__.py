"""Domain packs: curated rules for recognised kinds of panel.

    validate_key(df, "patient_id", "year", packs="hospital")
    validate_key(df, "patient_id", "year", packs="hospital", pack_map={"dob": "birth_date"})
    suggest_packs(df, "patient_id", "year")   # printed, never applied unasked

No pack runs unless asked for. A pack is chosen explicitly (`packs="hospital"`,
`--pack hospital`) or, when the caller says so (`packs="auto"`, `--auto-pack`),
from the confident suggestions. docs/domain-packs.md has the design.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import pandas as pd

from . import education_hr, finance, geography, hospital, lab
from .codes import REGISTRIES, CodeEvent, Registry
from .evaluate import (
    AUTOMATIC,
    CONTRADICTION,
    EXPLICIT,
    FLAGGED,
    HELD,
    NOT_RUN,
    TOO_FEW,
    WARNING,
    PackReport,
    PackRun,
    RuleResult,
    run_packs,
)
from .matching import Match, match_pack, parse_pack_map
from .rules import (
    CodeChange,
    DeltaLimit,
    Invariant,
    Monotone,
    NaturalRate,
    Ordering,
    Pack,
    Role,
    Rule,
    Source,
)

PACKS: dict[str, Pack] = {
    p.name: p for p in (hospital.PACK, lab.PACK, finance.PACK, geography.PACK, education_hr.PACK)
}

AUTO = "auto"

PackSpec = str | Pack | Sequence[str | Pack] | None


def get_pack(name: str) -> Pack:
    try:
        return PACKS[name]
    except KeyError:
        raise ValueError(f"no domain pack named {name!r}; known: {', '.join(PACKS)}") from None


# Kinds of panel named before the packs were built (the natural-experiment
# study, validation/natural/plan.json), bound to the shipped pack whose
# documented scope covers them (docs/domain-packs.md), or to none. Decided from
# the packs' scope alone, never from a panel's values. A kind with no pack is
# recorded by the caller as having none, not skipped silently.
PANEL_KINDS: dict[str, str | None] = {
    # ISO 3166-1 country codes against the dated ISO 3166-3 registry. A panel
    # coded otherwise (Correlates of War codes) matches no role, and the pack
    # run records that.
    "country_year": "geography",
    # US county FIPS against the Census Bureau's county changes.
    "us_county_year": "geography",
    # Ticker reassignments from a dated registry; CIK and PERMNO invariants.
    "exchange_ticker": "finance",
    # No shipped pack covers airport codes.
    "airport_code": None,
}


def validate_key_kwargs(name: str) -> dict[str, str] | None:
    """The extra `validate_key` arguments that apply the pack for a pack name or panel kind.

    A pack name gives that pack; a kind in `PANEL_KINDS` gives the pack bound to
    it, or None when no shipped pack covers it. An unknown name is an error.
    """
    if name in PACKS:
        return {"packs": name}
    if name in PANEL_KINDS:
        pack = PANEL_KINDS[name]
        return {"packs": pack} if pack is not None else None
    known = ", ".join([*PACKS, *PANEL_KINDS])
    raise ValueError(f"no domain pack or panel kind named {name!r}; known: {known}")


@dataclass(frozen=True)
class Suggestion:
    """A pack whose signature roles were found by name and type."""

    pack: str
    matched: dict[str, str]
    confident: bool

    def sentence(self) -> str:
        found = ", ".join(f"{col} -> {role}" for role, col in self.matched.items())
        return f"{self.pack} ({found})"


def suggest_packs(df: pd.DataFrame, key: str | Sequence[str], time_col: str) -> list[Suggestion]:
    """Packs whose signature roles this frame appears to hold, best first.

    Confident only when at least the pack's `min_signature` signature roles
    matched by name and type, and each to exactly one column. Never applied
    here: a caller prints these, and applies them only when asked.
    """
    key = [key] if isinstance(key, str) else list(key)
    out = []
    for pack in PACKS.values():
        matches = match_pack(df, pack, key, time_col)
        found = {r: str(matches[r].column) for r in pack.signature if matches[r].matched}
        if found:
            out.append(Suggestion(pack.name, found, len(found) >= pack.min_signature))
    return sorted(out, key=lambda s: (not s.confident, -len(s.matched), s.pack))


def resolve_packs(
    packs: PackSpec, df: pd.DataFrame, key: Sequence[str], time_col: str
) -> tuple[list[Pack], str]:
    """The packs to run and how they were chosen (`explicit` or `auto`)."""
    if packs is None:
        return [], EXPLICIT
    if isinstance(packs, str) and packs == AUTO:
        chosen = [get_pack(s.pack) for s in suggest_packs(df, key, time_col) if s.confident]
        return chosen, AUTOMATIC
    items = [packs] if isinstance(packs, str | Pack) else list(packs)
    out = [p if isinstance(p, Pack) else get_pack(p) for p in items]
    names = [p.name for p in out]
    if len(set(names)) != len(names):
        raise ValueError(f"a pack was named twice: {names}")
    return out, EXPLICIT


__all__ = [
    "AUTO",
    "CONTRADICTION",
    "FLAGGED",
    "HELD",
    "NOT_RUN",
    "PACKS",
    "PANEL_KINDS",
    "REGISTRIES",
    "TOO_FEW",
    "WARNING",
    "CodeChange",
    "CodeEvent",
    "DeltaLimit",
    "Invariant",
    "Match",
    "Monotone",
    "NaturalRate",
    "Ordering",
    "Pack",
    "PackReport",
    "PackRun",
    "PackSpec",
    "Registry",
    "Role",
    "Rule",
    "RuleResult",
    "Source",
    "Suggestion",
    "get_pack",
    "parse_pack_map",
    "resolve_packs",
    "run_packs",
    "suggest_packs",
    "validate_key_kwargs",
]
