"""E1: source-card transfer, the cost of an honest source error, and R3 against the shape rule.

Implements `validation/results/experiments/e1/plan.json` and nothing else. It
refuses to run when the code differs from the code SHA-256 recorded there, or
when the input directory differs from the registered files (`e1_bundle`).

    # the plan only: units, shards, plan hash, code hash; reads no data
    python -m validation.harness.e1_source_cards --plan-only --shards 4

    # one shard (a Kaggle job), or everything at once with --shard 1/1
    python -m validation.harness.e1_source_cards --shard 2/4 --data-dir <bundle> \
        --out <dir> --workers 4

    # combine the shard outputs: results.json, gates.json, results.md, cards/
    python -m validation.harness.e1_source_cards --merge --out <dir>

Two phases.

- **Phase 1 (lookups, cards, transfer)** runs in full in every shard; it is
  deterministic, and the merge refuses shards whose phase-1 digests differ. For
  each of the six panels, every cell and seed of 3.33.0's grid is corrupted once
  and looked up under both rules (R3 and shape-1). R3's answers must reproduce
  the 0.6.0 fixture (`lookup_regression`) and its cards the committed R3 cards;
  either difference stops the run. Then F2's cards, and the transfer test (Q1):
  200 ID halvings and 200 cluster halvings per panel, Clopper-Pearson and the
  cluster bootstrap, at 95% and 99%.
- **Phase 2 (Q2, the Stage 2 grid)**, sharded by corrupted panel: 3.33.0's arms,
  budgets, paths, designs and seeds, once per arm of e (`stated`, development
  panels only; `R3_card`; `F2_card`), with the false-alarm and miss rates given
  apart. The first designs of every group are re-scored with
  `paneldx.active_anchor.estimate` / `Anchor.score()`; a difference stops the run.

Gates E1-a to E1-f are evaluated mechanically at the merge.

The shape rule is not part of paneldx: E1 failed it (gate E1-e) and it was
removed from ``paneldx.lookup`` before 0.7.0. Its code is in
``validation.harness.e1_shape``, which builds the same rule and rule hashes.
The shards ran at commit b7e32ce, and the runner refuses any other code (the
code SHA-256 in plan.json), so re-running a shard means checking out b7e32ce;
``--plan-only``, the rule-hash check and ``--merge`` work on later code.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import os
import sys
import time
from collections.abc import Callable, Mapping
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import cache
from pathlib import Path

import numpy as np
import pandas as pd

from paneldx.active_anchor import AnchorDesign, _uniform_q, design, estimate
from paneldx.anchor import draw_anchor
from paneldx.lookup import WINDOW_FROM_FIRST, WINDOW_PANEL, Check, LookupRule
from paneldx.sources import (
    SourceCard,
    card_payload,
    clopper_pearson_upper,
    cluster_bootstrap_upper,
    load_card,
    make_card,
)
from validation.harness import locked_final as lf
from validation.harness import lookup_regression as lr
from validation.harness import real_source_anchor as rsa
from validation.harness.e1_bundle import SOURCES_DIR, WB_CLASSIFICATION, verify_bundle
from validation.harness.e1_shape import Shape, ShapeRule, answer_all
from validation.harness.heldout2_sources import IMF_TO_WPP, SPECS, STATES

ROOT = Path(__file__).resolve().parents[2]
PLAN = ROOT / "validation/results/experiments/e1/plan.json"
OUT = ROOT / "validation/results/experiments/e1"
CARDS = ROOT / "validation/results/source_cards"
HELD_OUT_2_RESULTS = ROOT / "validation/results/held_out_2/v0.6.0/stage2/results.json"
EXPERIMENT = "E1"

DEV = ("produc", "cigar", "sumhes")
HELD = ("wdi_population", "imf_weo", "bea_state_income")
PANELS = (*DEV, *HELD)  # the order is panel_ordinal in the halving seeds
RULES_E1 = ("R3", "F2")
E_ARMS = ("stated", "R3_card", "F2_card")
E_ARM_RULE = {"stated": "R3", "R3_card": "R3", "F2_card": "F2"}
DELTA = 0.01
TRANSFER_DELTAS = (0.05, 0.01)
HALVINGS = 200
E1_SEED = 20261130
SCHEMES = ("id", "cluster")
METHODS = ("clopper-pearson", "cluster-bootstrap")
BOOTSTRAP_DRAWS = 10_000
ALPHA, VERIFY_SHARE = rsa.ALPHA, rsa.VERIFY_SHARE
CELLS, BUDGETS, RULES = rsa.CELLS, rsa.BUDGETS, rsa.RULES
CHECK_FIRST = 3  # designs per group re-scored with paneldx's own estimate / Anchor.score
F2_FALSE_ALARM_LIMIT = 29  # E1-d: wdi + imf pooled, R3 gave 17 + 42 = 59
MISS_RISE_LIMIT = 0.02  # E1-e
SKIPPED = "not run for this panel (stated: development panels only; or a card bound >= 0.5)"


def exceed_limit(delta: float, halvings: int = HALVINGS) -> float:
    """E1-b: the nominal exceedance share plus two Monte Carlo standard errors."""
    return delta + 2.0 * math.sqrt(delta * (1.0 - delta) / halvings)


# --------------------------------------------------------------------------
# Panels, rules and clusters
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Setup:
    """One panel: its truth column, official record, crosswalk, checks and corruption."""

    name: str
    key: str
    time_column: str
    panel: rsa.Panel
    base: pd.DataFrame
    sizes: dict
    official: pd.DataFrame
    crosswalk: dict
    window: str
    checks: tuple[Check, ...]
    stated_e: float
    corrupter: Callable[[str, float, int], pd.DataFrame] = field(repr=False)
    fixture_label: str = "primary"

    def rule(self, which: str) -> LookupRule:
        return make_rule(self.name, self.checks, self.window, which)

    def corrupt(self, kind: str, level: float, seed: int) -> pd.DataFrame:
        df = self.corrupter(kind, level, seed)
        df[self.key] = df[self.key].astype(object)
        return df

    def lookups(self, df: pd.DataFrame, which: str) -> dict:
        visible = df.drop(columns=[rsa.ORIGIN])
        cw = {i: self.crosswalk.get(i) for i in visible[self.key].unique()}
        return answer_all(visible, self.key, self.time_column, cw, self.official, self.rule(which))


# The rule name is part of rule_hash. R3 carries the names of the committed
# cards' rules (validation/results/source_cards/), so its hashes are the ones the
# cards and plan.json record; F2 is "shape-1" with Shape() defaults, as in plan.json
# (b7e32ce's LookupRule(..., shape=Shape()), now e1_shape.ShapeRule: same hash).
R3_NAMES = {**dict.fromkeys(DEV, "r3-3.32.1-primary"), **dict.fromkeys(HELD, "r3-3.33.0")}
F2_NAME = "shape-1"
PLAN_RULE_KEYS = {"R3": "R3", "F2": "F2_shape_1"}


def make_rule(panel: str, checks: tuple[Check, ...], window: str, which: str) -> LookupRule:
    if which == "R3":
        return LookupRule(tuple(checks), window, R3_NAMES[panel])
    return ShapeRule(tuple(checks), window, F2_NAME, Shape())


def rule_for(panel: str, which: str) -> LookupRule:
    """A panel's registered rule, built without reading any data."""
    if panel in DEV:
        return make_rule(panel, rsa.PANELS[panel].primary, WINDOW_PANEL, which)
    return make_rule(panel, SPECS[panel].checks, WINDOW_FROM_FIRST, which)


def check_rule_hashes(plan: Path = PLAN) -> dict:
    """Every panel's R3 and F2 rule hash must be the one plan.json registered."""
    registered = json.loads(plan.read_text(encoding="utf-8"))["lookup_rules"]
    problems = []
    out: dict = {}
    for panel in PANELS:
        for which, key in PLAN_RULE_KEYS.items():
            ours = rule_for(panel, which).rule_hash()
            theirs = registered[key]["rule_hash"][panel]
            out.setdefault(panel, {})[which] = ours
            if ours != theirs:
                problems.append(f"{panel} {which}: {ours[:12]} is not the registered {theirs[:12]}")
    if problems:
        raise SystemExit(
            "refusing to run, rule hashes differ from plan.json:\n  " + "\n  ".join(problems)
        )
    return out


def load_setup(name: str, bundle: Path) -> Setup:
    if name in DEV:
        ctx = rsa.load_context(rsa.PANELS[name], bundle, bundle / SOURCES_DIR)
        p = ctx.panel
        return Setup(
            name, p.key, p.time_column, p, ctx.base, ctx.sizes, ctx.official, ctx.crosswalk,
            WINDOW_PANEL, p.primary, rsa.STATED_SOURCE_ERROR,
            lambda kind, level, seed: rsa.corrupt(ctx.base, p, kind, level, seed),
        )  # fmt: skip
    hctx = lf.load_context(SPECS[name], bundle)
    s = hctx.spec
    return Setup(
        name, s.key, s.time_column, hctx.panel, hctx.base, hctx.sizes, hctx.official,
        hctx.crosswalk, WINDOW_FROM_FIRST, s.checks, s.stated_source_error,
        lambda kind, level, seed: lf.corrupt(hctx, kind, level, seed), "registered",
    )  # fmt: skip


# US Census Bureau divisions (Census Regions and Divisions of the United States).
DIVISIONS: dict[str, tuple[str, ...]] = {
    "new_england": ("CT", "ME", "MA", "NH", "RI", "VT"),
    "middle_atlantic": ("NJ", "NY", "PA"),
    "east_north_central": ("IL", "IN", "MI", "OH", "WI"),
    "west_north_central": ("IA", "KS", "MN", "MO", "NE", "ND", "SD"),
    "south_atlantic": ("DE", "DC", "FL", "GA", "MD", "NC", "SC", "VA", "WV"),
    "east_south_central": ("AL", "KY", "MS", "TN"),
    "west_south_central": ("AR", "LA", "OK", "TX"),
    "mountain": ("AZ", "CO", "ID", "MT", "NV", "NM", "UT", "WY"),
    "pacific": ("AK", "CA", "HI", "OR", "WA"),
}
DIVISION_OF = {usps: d for d, states in DIVISIONS.items() for usps in states}
UNCLASSIFIED = "unclassified"

# SumHes country names -> ISO3, written from the names only. Former states with
# no single successor code are None (cluster "unclassified").
SUMHES_ISO3: dict[str, str | None] = {
    "ALGERIA": "DZA", "ANGOLA": "AGO", "ARGENTINA": "ARG", "AUSTRALIA": "AUS",
    "AUSTRIA": "AUT", "BANGLADESH": "BGD", "BARBADOS": "BRB", "BELGIUM": "BEL",
    "BENIN": "BEN", "BOLIVIA": "BOL", "BOTSWANA": "BWA", "BRAZIL": "BRA",
    "BURKINA FASO": "BFA", "BURUNDI": "BDI", "CAMEROON": "CMR", "CANADA": "CAN",
    "CAPE VERDE IS.": "CPV", "CENTRAL AFR.R.": "CAF", "CHAD": "TCD", "CHILE": "CHL",
    "CHINA": "CHN", "COLOMBIA": "COL", "COMOROS": "COM", "CONGO": "COG",
    "COSTA RICA": "CRI", "CYPRUS": "CYP", "CZECHOSLOVAKIA": None, "DENMARK": "DNK",
    "DOMINICAN REP.": "DOM", "ECUADOR": "ECU", "EGYPT": "EGY", "EL SALVADOR": "SLV",
    "ETHIOPIA": "ETH", "FIJI": "FJI", "FINLAND": "FIN", "FRANCE": "FRA", "GABON": "GAB",
    "GAMBIA": "GMB", "GERMANY WEST": "DEU", "GHANA": "GHA", "GREECE": "GRC",
    "GUATEMALA": "GTM", "GUINEA": "GIN", "GUINEA-BISS": "GNB", "GUYANA": "GUY",
    "HAITI": "HTI", "HONDURAS": "HND", "HONG KONG": "HKG", "ICELAND": "ISL",
    "INDIA": "IND", "INDONESIA": "IDN", "IRAN": "IRN", "IRAQ": "IRQ", "IRELAND": "IRL",
    "ISRAEL": "ISR", "ITALY": "ITA", "IVORY COAST": "CIV", "JAMAICA": "JAM",
    "JAPAN": "JPN", "JORDAN": "JOR", "KENYA": "KEN", "KOREA": "KOR", "LESOTHO": "LSO",
    "LIBERIA": "LBR", "LUXEMBOURG": "LUX", "MADAGASCAR": "MDG", "MALAWI": "MWI",
    "MALAYSIA": "MYS", "MALI": "MLI", "MALTA": "MLT", "MAURITANIA": "MRT",
    "MAURITIUS": "MUS", "MEXICO": "MEX", "MOROCCO": "MAR", "MOZAMBIQUE": "MOZ",
    "MYANMAR": "MMR", "NAMIBIA": "NAM", "NEPAL": "NPL", "NETHERLANDS": "NLD",
    "NEW ZEALAND": "NZL", "NICARAGUA": "NIC", "NIGER": "NER", "NIGERIA": "NGA",
    "NORWAY": "NOR", "PAKISTAN": "PAK", "PANAMA": "PAN", "PAPUA N.GUINEA": "PNG",
    "PARAGUAY": "PRY", "PERU": "PER", "PHILIPPINES": "PHL", "PORTUGAL": "PRT",
    "PUERTO RICO": "PRI", "REUNION": "REU", "ROMANIA": "ROU", "RWANDA": "RWA",
    "SAUDI ARABIA": "SAU", "SENEGAL": "SEN", "SEYCHELLES": "SYC", "SINGAPORE": "SGP",
    "SOMALIA": "SOM", "SOUTH AFRICA": "ZAF", "SPAIN": "ESP", "SRI LANKA": "LKA",
    "SURINAME": "SUR", "SWAZILAND": "SWZ", "SWEDEN": "SWE", "SWITZERLAND": "CHE",
    "SYRIA": "SYR", "TAIWAN": "TWN", "TANZANIA": "TZA", "THAILAND": "THA", "TOGO": "TGO",
    "TRINIDAD&TOBAGO": "TTO", "TUNISIA": "TUN", "TURKEY": "TUR", "U.K.": "GBR",
    "U.S.A.": "USA", "U.S.S.R.": None, "UGANDA": "UGA", "URUGUAY": "URY",
    "VENEZUELA": "VEN", "YUGOSLAVIA": None, "ZAIRE": "COD", "ZAMBIA": "ZMB",
    "ZIMBABWE": "ZWE",
}  # fmt: skip


def wb_regions(classification: list) -> dict[str, str]:
    """ISO3 -> World Bank region id, economies only (aggregates dropped)."""
    rows = classification[1] if len(classification) > 1 else []
    return {
        r["id"]: r["region"]["id"]
        for r in rows
        if r.get("region", {}).get("value", "").strip() != "Aggregates"
    }


def state_usps(panel: str, ident) -> str | None:
    if panel == "produc":
        produc = rsa.PRODUC_STATES.get(ident)
        return None if produc is None else str(produc[0])
    if panel == "cigar":
        code = int(ident)
        if 1 <= code <= len(rsa.ALPHABETICAL_STATES):
            return str(STATES[rsa.ALPHABETICAL_STATES[code - 1]][0])
        return None
    found = STATES.get(ident)
    return None if found is None else str(found[0])


def country_iso3(panel: str, ident) -> str | None:
    if panel == "sumhes":
        return SUMHES_ISO3.get(str(ident).strip())
    if panel == "imf_weo":
        return str(IMF_TO_WPP.get(ident, ident))
    return str(ident)


def cluster_of(panel: str, ident, regions: Mapping[str, str]) -> str:
    """The declared cluster of an ID: Census division for states, World Bank region else."""
    if panel in ("produc", "cigar", "bea_state_income"):
        return DIVISION_OF.get(state_usps(panel, ident) or "", UNCLASSIFIED)
    iso3 = country_iso3(panel, ident)
    return regions.get(iso3 or "", UNCLASSIFIED)


# --------------------------------------------------------------------------
# Phase 1: lookups under both rules, cards and transfer
# --------------------------------------------------------------------------


def seeds_for(kind: str) -> tuple[int, ...]:
    return lr.seeds_for(kind)


def measure_panel(
    setup: Setup, fixture: dict | None, rules: tuple[str, ...] = RULES_E1
) -> tuple[dict, dict]:
    """Every cell and seed under ``rules``: (summary, store of answers for phase 2).

    With ``fixture`` (the 0.6.0 units), R3's per-unit digest must equal it.
    """
    store: dict = {}
    summary: dict = {r: {"clean": {}, "cells": {}} for r in rules}
    for cell, kind, level in CELLS:
        for seed in seeds_for(kind):
            df = setup.corrupt(kind, level, seed)
            truth = rsa.damaged_ids(df, setup.key, setup.sizes)
            for which in rules:
                ans = setup.lookups(df, which)
                if which == "R3" and fixture is not None:
                    _check_fixture(setup, fixture, cell, seed, ans, truth)
                store[(which, cell, seed)] = {i: bool(a.not_one_entity) for i, a in ans.items()}
                _summarise(summary[which], cell, seed, ans, truth)
    return summary, store


def _check_fixture(setup: Setup, fixture: dict, cell: str, seed: int, ans, truth) -> None:
    unit = f"{setup.name}|{setup.fixture_label}|{cell}|{seed}"
    ours = lr.unit_record(ans, truth, keep_answers=False)["sha256"]
    if fixture[unit]["sha256"] != ours:
        raise RuntimeError(f"{unit}: R3 answers differ from the 0.6.0 fixture; refusing to run")


def _summarise(target: dict, cell: str, seed: int, ans: dict, truth: dict) -> None:
    if cell == "clean":
        target["clean"] = {
            str(i): {"no": bool(a.not_one_entity), "clause": a.clause} for i, a in ans.items()
        }
    dmg = [i for i in ans if truth[i]]
    misses = sum(1 for i in dmg if not ans[i].not_one_entity)
    undamaged = [i for i in ans if not truth[i]]
    target["cells"].setdefault(cell, []).append(
        {
            "seed": seed,
            "ids": len(ans),
            "damaged": len(dmg),
            "misses": misses,
            "false_alarms": sum(1 for i in undamaged if ans[i].not_one_entity),
            "undamaged": len(undamaged),
        }
    )


def miss_rate(cell_units: list[dict]) -> float | None:
    """3.32.1's oracle_miss_rate: one minus the mean over seeds of the caught share."""
    sens = [(u["damaged"] - u["misses"]) / u["damaged"] for u in cell_units if u["damaged"]]
    return 1.0 - float(np.mean(sens)) if sens else None


def card_of(setup: Setup, which: str, summary: dict) -> SourceCard:
    clean = summary["clean"]
    cells = {
        cell: {"n": sum(u["damaged"] for u in us), "misses": sum(u["misses"] for u in us)}
        for cell, us in summary["cells"].items()
        if cell != "clean"
    }
    rule = setup.rule(which)
    return make_card(
        card_id=f"{setup.name}:{which.lower()}-{rule.rule_hash()[:8]}",
        panel=setup.name,
        panel_issuer="as in the R3 card of validation/results/source_cards/",
        source="as in the R3 card of validation/results/source_cards/",
        variable=", ".join(c.panel for c in setup.checks),
        rule=rule,
        split="development" if setup.name in DEV else "held_out_2 (spent at 3.33.1)",
        false_alarm_ids=[i for i, v in clean.items() if v["no"]],
        n_ids=len(clean),
        miss_by_cell=cells,
        delta=DELTA,
        measured_from={"experiment": EXPERIMENT, "plan": "validation/results/experiments/e1"},
    )


def check_committed_r3(card: SourceCard) -> None:
    """The R3 card measured here must give the committed card's bounds."""
    for path in CARDS.glob("*.json"):
        committed = load_card(path)
        if committed.rule_hash == card.rule_hash:
            same = (committed.false_alarms, committed.n_ids, committed.miss_by_cell) == (
                card.false_alarms,
                card.n_ids,
                card.miss_by_cell,
            )
            if not same:
                raise RuntimeError(f"{card.card_id}: differs from committed card {path.name}")
            return
    raise RuntimeError(f"{card.card_id}: no committed R3 card with rule hash {card.rule_hash}")


# ---- Q1: transfer ---------------------------------------------------------


def halving_masks(clusters: list[str], scheme: str, ordinal: int, count: int = HALVINGS) -> list:
    """Boolean masks of half A, one per halving, from the plan's seeds."""
    n = len(clusters)
    labels = sorted(set(clusters))
    masks = []
    for h in range(count):
        rng = np.random.default_rng([E1_SEED, ordinal, SCHEMES.index(scheme), h])
        if scheme == "id":
            mask = np.zeros(n, dtype=bool)
            mask[rng.permutation(n)[: n // 2]] = True
        else:
            mask = _cluster_mask(clusters, labels, rng)
        masks.append(mask)
    return masks


def _cluster_mask(clusters: list[str], labels: list[str], rng) -> np.ndarray:
    """Each cluster to A with probability 1/2, redrawn until both halves hold an ID."""
    if len(labels) < 2:
        raise ValueError("cluster halving needs at least two clusters")
    while True:
        side = dict(zip(labels, rng.random(len(labels)) < 0.5, strict=True))
        mask = np.array([side[c] for c in clusters], dtype=bool)
        if mask.any() and not mask.all():
            return mask


def upper_bound(method: str, flags: np.ndarray, clusters: list[str], delta: float) -> float:
    if method == "clopper-pearson":
        return clopper_pearson_upper(int(flags.sum()), len(flags), delta)
    return cluster_bootstrap_upper(flags, clusters, delta, draws=BOOTSTRAP_DRAWS, seed=0)


def transfer(flags: np.ndarray, clusters: list[str], masks: list) -> dict:
    """Per method and confidence: how often half B's rate exceeds half A's bound."""
    out: dict = {}
    for method in METHODS:
        for delta in TRANSFER_DELTAS:
            exceed = 0
            for mask in masks:
                a_clusters = [c for c, m in zip(clusters, mask, strict=True) if m]
                bound = upper_bound(method, flags[mask], a_clusters, delta)
                exceed += float(flags[~mask].mean()) > bound
            share = exceed / len(masks)
            out[f"{method}|{1 - delta:.2f}"] = {
                "exceed": exceed,
                "halvings": len(masks),
                "share": share,
                "mc_se": math.sqrt(share * (1 - share) / len(masks)),
                "limit": exceed_limit(delta, len(masks)),
                "pass": share <= exceed_limit(delta, len(masks)),
            }
    return out


def panel_transfer(name: str, summary: dict, regions: Mapping[str, str]) -> dict:
    """Q1 for one panel, both rules and both schemes, on the same halvings."""
    ids = sorted(summary["R3"]["clean"])
    clusters = [cluster_of(name, _native(name, i), regions) for i in ids]
    ordinal = PANELS.index(name)
    out: dict = {"clusters": dict(zip(ids, clusters, strict=True)), "results": {}}
    for scheme in SCHEMES:
        masks = halving_masks(clusters, scheme, ordinal)
        for which in RULES_E1:
            flags = np.array([summary[which]["clean"][i]["no"] for i in ids], dtype=bool)
            out["results"][f"{which}|{scheme}"] = transfer(flags, clusters, masks)
    for which in RULES_E1:
        flags = np.array([summary[which]["clean"][i]["no"] for i in ids], dtype=bool)
        out["results"][f"{which}|whole_panel_bootstrap_99"] = cluster_bootstrap_upper(
            flags, clusters, DELTA, draws=BOOTSTRAP_DRAWS, seed=0
        )
    return out


def _native(panel: str, ident: str):
    """Cigar's IDs are integer codes; the summary keys IDs as text."""
    return int(ident) if panel == "cigar" else ident


def measure(bundle: Path) -> tuple[dict, dict]:
    """Phase 1 over the six panels: (summary for the record, answers for phase 2)."""
    regions = wb_regions(json.loads((bundle / WB_CLASSIFICATION).read_text(encoding="utf-8")))
    fixture = json.loads(lr.FIXTURE.read_text(encoding="utf-8"))["units"]
    summary: dict = {}
    store: dict = {}
    for name in PANELS:
        setup = load_setup(name, bundle)
        panel_summary, panel_store = measure_panel(setup, fixture)
        cards = {w: card_of(setup, w, panel_summary[w]) for w in RULES_E1}
        check_committed_r3(cards["R3"])
        summary[name] = {
            "rules": panel_summary,
            "cards": {w: card_payload(c) for w, c in cards.items()},
            "rates": rates_for(setup, cards),
            "transfer": panel_transfer(name, panel_summary, regions),
        }
        store[name] = panel_store
    return summary, store


def rates_for(setup: Setup, cards: Mapping[str, SourceCard]) -> dict:
    """(false alarm, miss) per arm of e; None where the arm does not run, with why."""
    out: dict = {}
    for arm in E_ARMS:
        if arm == "stated":
            out[arm] = [setup.stated_e, setup.stated_e] if setup.name in DEV else None
            continue
        card = cards[E_ARM_RULE[arm]]
        out[arm] = [card.false_alarm_ucb, card.miss_ucb] if card.usable() else None
    return out


def digest(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()


# --------------------------------------------------------------------------
# Phase 2: the Stage 2 grid with the two rates apart
# --------------------------------------------------------------------------


@cache
def _upper(no: int, asked: int, miss: float) -> float:
    return rsa._upper(no, asked, miss)


def fast_estimate_split(d: AnchorDesign, y: np.ndarray, false_alarm: float, miss: float):
    """`rsa.fast_estimate` with the false-alarm and miss rates apart (equal: identical)."""
    asked = d.asked
    said_no = asked & y
    n_asked, n_no = int(asked.sum()), int(said_no.sum())
    u_no = int((d.uniform & said_no).sum())
    targeted = bool(d.targeted.any())
    fail_p = {
        "robust": rsa._fail_p_robust(n_no, u_no, len(d.ids), _uniform_q(d), false_alarm, targeted),
        "independent": rsa._fail_p_independent(n_no, n_asked, false_alarm),
    }
    z = np.where(asked, (y.astype(float) - false_alarm) / (1.0 - (false_alarm + miss)), 0.0)
    pi_eff = np.where(asked, d.pi, 1.0)
    terms = d.scores + np.where(asked, (z - d.scores) / pi_eff, 0.0)
    return rsa.Scored(
        fail_p=fail_p,
        verified_upper=_upper(u_no, int(d.uniform.sum()), miss),
        theta_hat=float(terms.mean()),
        asked=n_asked,
    )


def check_split(d: AnchorDesign, answers: Mapping, res, false_alarm: float, miss: float) -> int:
    """Re-score with paneldx's own estimate under each rule; stop on any difference."""
    for rule in RULES:
        ref = estimate(
            d,
            {i: answers[i] for i in d.ask},
            alpha=ALPHA,
            verify_share=VERIFY_SHARE,
            independent_errors=rule == "independent",
            false_alarm=false_alarm,
            miss=miss,
        )
        if (
            (ref.verdict == rsa.FAIL) != res.fail(rule)
            or (ref.verdict == rsa.VERIFIED) != res.verified(rule)
            or ref.fail_p_value != res.fail_p[rule]
            or ref.verified_upper != res.verified_upper
            or not math.isclose(ref.theta_hat, res.theta_hat, rel_tol=1e-9, abs_tol=1e-12)
        ):
            raise RuntimeError(f"fast_estimate_split drifted from estimate ({rule}): {ref}")
    return len(RULES)


def run_direct(ids, answers, scores, budget, designs, seed_base, rates) -> dict:
    """`design` + the split estimate, under both rules (3.33.0's direct path)."""
    fa, miss = rates
    s = None if scores is None else np.array([scores[i] for i in ids])
    y = np.array([bool(answers[i]) for i in ids])
    b = min(budget, len(ids))
    out: dict = {"fail": dict.fromkeys(RULES, 0), "verified": dict.fromkeys(RULES, 0)}
    theta: list[float] = []
    asked: list[int] = []
    checks = 0
    for k in range(designs):
        d = design(ids, s, budget=b, seed=seed_base + k)
        res = fast_estimate_split(d, y, fa, miss)
        if k < CHECK_FIRST:
            checks += check_split(d, answers, res, fa, miss)
        for rule in RULES:
            out["fail"][rule] += res.fail(rule)
            out["verified"][rule] += res.verified(rule)
        theta.append(res.theta_hat)
        asked.append(res.asked)
    out.update(
        designs=designs,
        theta_hat_sum=float(np.sum(theta)),
        theta_hat_sq_sum=float(np.sum(np.square(theta))),
        asked_mean=float(np.mean(asked)),
        budget_used=b,
        checks=checks,
    )
    return out


def run_shipped(frame, key, tc, answers, scores, budget, designs, seed_base, rates) -> dict:
    """The same seeds through `draw_anchor` with both rates, each fail rule as a user would."""
    fa, miss = rates
    by_text = {str(i): bool(v) for i, v in answers.items()}
    mapping = None if scores is None else {str(i): float(v) for i, v in scores.items()}
    out: dict = {"fail": dict.fromkeys(RULES, 0), "verified": dict.fromkeys(RULES, 0)}
    out.update(all_uniform=dict.fromkeys(RULES, 0), asked=dict.fromkeys(RULES, 0), checks=0)
    for rule in RULES:
        for k in range(designs):
            anchor = draw_anchor(
                frame, key, tc, scores=mapping, budget=budget, seed=seed_base + k,
                false_alarm=fa, miss=miss, alpha=ALPHA, verify_share=VERIFY_SHARE,
                independent_errors=rule == "independent",
            )  # fmt: skip
            d = anchor.design
            res = fast_estimate_split(d, np.array([by_text[i] for i in d.ids]), fa, miss)
            if k < CHECK_FIRST:
                lf._check_shipped(anchor, by_text, res, rule)
                out["checks"] += 1
            out["fail"][rule] += res.fail(rule)
            out["verified"][rule] += res.verified(rule)
            out["all_uniform"][rule] += d.uniform_share == 1.0
            out["asked"][rule] += res.asked
    out["designs"] = designs
    return out


def run_grid_unit(setup: Setup, cell: str, seed: int, phase1: dict, store: dict) -> dict:
    """One corrupted panel: every arm of e x arm x budget x path."""
    _, kind, level = next(c for c in CELLS if c[0] == cell)
    df = setup.corrupt(kind, level, seed)
    truth = rsa.damaged_ids(df, setup.key, setup.sizes)
    paneldx = rsa.suspicion(df.drop(columns=[rsa.ORIGIN]), setup.panel)
    frame = df[[setup.key, setup.time_column]]
    designs = lf.designs_for(kind)
    out: dict = {"e_arms": {}, "skipped": {}}
    for e_arm in E_ARMS:
        rates = phase1["rates"][e_arm]
        if rates is None:
            out["skipped"][e_arm] = SKIPPED
            continue
        which = E_ARM_RULE[e_arm]
        answers = store[(which, cell, seed)]
        ids = list(answers)
        dmg = np.array([truth[i] for i in ids])
        clean = phase1["rules"][which]["clean"]
        disputed = {i for i, v in clean.items() if v["no"]}
        diag: dict = {"truth": [], "oracle_no": [], "sens": [], "spec_err": [], "clauses": {}}
        _record(diag, answers, ids, dmg)
        results = {}
        for arm_index, (arm, scores) in enumerate(lf.arm_scores(ids, paneldx, disputed).items()):
            for budget in BUDGETS:
                seed_base = 1_000_000 * (seed + 1) + 1000 * budget + arm_index
                args = (budget, designs, seed_base, tuple(rates))
                results[f"{arm}|{budget}|direct"] = run_direct(ids, answers, scores, *args)
                results[f"{arm}|{budget}|shipped"] = run_shipped(
                    frame, setup.key, setup.time_column, answers, scores, *args
                )
        out["e_arms"][e_arm] = {"diag": diag, "results": results}
    out["auc"] = rsa._auc(
        np.array([truth[i] for i in paneldx]), np.array([paneldx[i] for i in paneldx])
    )
    return out


def _record(diag: dict, answers: Mapping, ids: list, dmg: np.ndarray) -> None:
    """rsa._record_lookup on plain booleans (clauses are in phase 1's summary)."""
    said_no = np.array([answers[i] for i in ids])
    diag["truth"].append(float(dmg.mean()))
    diag["oracle_no"].append(float(said_no.mean()))
    if dmg.any():
        diag["sens"].append(float(said_no[dmg].mean()))
    if (~dmg).any():
        diag["spec_err"].append(float(said_no[~dmg].mean()))


# --------------------------------------------------------------------------
# Plan, shards and workers
# --------------------------------------------------------------------------


def plan_units() -> list[list]:
    return [
        ["grid", panel, cell, int(seed)]
        for panel in PANELS
        for cell, kind, _ in CELLS
        for seed in seeds_for(kind)
    ]


def code_sha256() -> str:
    return lf.code_sha256()


def recorded_code_sha256(plan: Path = PLAN) -> str | None:
    value = json.loads(plan.read_text(encoding="utf-8")).get("runner", {}).get("code_sha256")
    return None if value is None else str(value)


def check_code(plan: Path = PLAN) -> str:
    """Refuse to run code other than the code the plan recorded."""
    actual, recorded = code_sha256(), recorded_code_sha256(plan)
    if actual != recorded:
        raise SystemExit(
            f"refusing to run: code_sha256 {actual[:12]}... differs from the "
            f"{(recorded or 'none')[:12]}... recorded in {plan.name}"
        )
    return actual


_STATE: dict = {}


def _init(bundle: Path, phase1: dict, store: dict) -> None:
    _STATE.clear()
    _STATE.update(bundle=bundle, phase1=phase1, store=store, setups={})


def _setup(name: str) -> Setup:
    if name not in _STATE["setups"]:
        _STATE["setups"][name] = load_setup(name, _STATE["bundle"])
    setup: Setup = _STATE["setups"][name]
    return setup


def run_unit(task: tuple) -> dict:
    index, unit = task
    started = time.perf_counter()
    _, panel, cell, seed = unit
    out = run_grid_unit(_setup(panel), cell, seed, _STATE["phase1"][panel], _STATE["store"][panel])
    return {"index": index, "unit": unit, "seconds": round(time.perf_counter() - started, 3), **out}


def run_tasks(tasks: list[tuple], bundle: Path, phase1: dict, store: dict, workers: int) -> list:
    if workers <= 1:
        _init(bundle, phase1, store)
        return [run_unit(t) for t in tasks]
    with ProcessPoolExecutor(
        max_workers=workers, initializer=_init, initargs=(bundle, phase1, store)
    ) as pool:
        done = list(pool.map(run_unit, tasks, chunksize=1))
    return sorted(done, key=lambda r: r["index"])


def precheck(args: argparse.Namespace) -> dict:
    """The checks phase 1 makes before computing anything, and nothing else.

    Code hash, bundle, registered rule hashes; then, per panel, R3's answers on
    every cell and seed against the 0.6.0 fixture and R3's card against the
    committed card. No F2 lookup, no transfer, no grid.
    """
    code = check_code(args.plan)
    verify_bundle(args.data_dir)
    hashes = check_rule_hashes(args.plan)
    fixture = json.loads(lr.FIXTURE.read_text(encoding="utf-8"))["units"]
    out: dict = {"code_sha256": code, "rule_hashes": hashes, "panels": {}}
    for name in PANELS:
        setup = load_setup(name, args.data_dir)
        summary, _ = measure_panel(setup, fixture, rules=("R3",))
        card = card_of(setup, "R3", summary["R3"])
        check_committed_r3(card)
        out["panels"][name] = {
            "fixture_units_matched": sum(len(us) for us in summary["R3"]["cells"].values()),
            "card": card.card_id,
            "false_alarms": f"{card.false_alarms}/{card.n_ids}",
            "committed_card_matched": True,
        }
        print(f"{name}: R3 fixture and committed-card checks passed", flush=True)
    return out


def run_shard(args: argparse.Namespace) -> Path:
    code = check_code(args.plan)
    bundle = verify_bundle(args.data_dir)
    check_rule_hashes(args.plan)
    units = plan_units()
    k, n = args.shard
    chosen = lf.shard_indices(len(units), k, n)
    started = time.time()
    print(f"E1 shard {k}/{n}: phase 1 (lookups, cards, transfer) on all six panels", flush=True)
    phase1, store = measure(args.data_dir)
    print(f"phase 2: {len(chosen)} of {len(units)} grid units, workers {args.workers}", flush=True)
    results = run_tasks([(i, units[i]) for i in chosen], args.data_dir, phase1, store, args.workers)
    record = {
        "format": "paneldx-e1-shard",
        "experiment": EXPERIMENT,
        "shard": [k, n],
        "plan_sha256": lf.plan_sha(units),
        "units_in_plan": len(units),
        "code_sha256": code,
        "bundle_files": bundle["files"],
        "phase1_sha256": digest(phase1),
        "phase1": phase1,
        "started": datetime.now(UTC).isoformat(timespec="seconds"),
        "elapsed_seconds": round(time.time() - started, 1),
        "environment": lf.environment(),
        "results": results,
    }
    out: Path = args.out / "shards" / f"shard-{k:02d}-of-{n:02d}.json.gz"
    out.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(out, "wt") as handle:
        json.dump(record, handle)
    print(f"wrote {out} in {record['elapsed_seconds']} s")
    return out


# --------------------------------------------------------------------------
# Merging and gates
# --------------------------------------------------------------------------


def check_shards(shards: list[dict], units: list[list]) -> list[dict]:
    """lf.check_shards, plus one phase-1 digest across all shards."""
    results = lf.check_shards(shards, units)
    if len({s["phase1_sha256"] for s in shards}) > 1:
        raise SystemExit("refusing to merge: shards computed different phase-1 results")
    return results


def grid_rows(results: list[dict]) -> list[dict]:
    """One row per (panel, e arm, cell, arm, budget, path), in 3.33.0's format plus e_arm."""
    groups: dict = {}
    for r in results:
        _, panel, cell, _ = r["unit"]
        for e_arm, part in r["e_arms"].items():
            unit = {"diag": part["diag"], "auc": r["auc"], "results": part["results"]}
            groups.setdefault((panel, e_arm, cell), []).append(unit)
    rows = []
    for (panel, e_arm, cell), units in groups.items():
        for row in lf._cell_rows(panel, cell, units):
            rows.append({"e_arm": e_arm, "rule": E_ARM_RULE[e_arm], **row})
    return rows


def _panel_rows(rows: list[dict], panel: str, e_arm: str) -> dict:
    return {"rows": [r for r in rows if r["panel"] == panel and r["e_arm"] == e_arm]}


def gate_e1a(rows: list[dict]) -> dict:
    out = {}
    for panel in PANELS:
        for e_arm in ("R3_card", "F2_card"):
            sub = _panel_rows(rows, panel, e_arm)
            if sub["rows"]:
                out[f"{panel}|{e_arm}"] = lf.gate_g2(sub)
    return {"cells": out, "pass": all(v["pass"] for v in out.values())}


def gate_e1b(phase1: dict) -> dict:
    """Per panel, rule, scheme and method at 95%; the decision rule of the plan."""
    table: dict = {}
    for panel, entry in phase1.items():
        for which in RULES_E1:
            for scheme in SCHEMES:
                res = entry["transfer"]["results"][f"{which}|{scheme}"]
                for method in METHODS:
                    table[f"{panel}|{which}|{scheme}|{method}"] = res[f"{method}|0.95"]
    return {"cells": table, "decision": transfer_decision(table)}


def transfer_decision(table: dict) -> dict:
    """Clopper-Pearson default unless it fails; then the bootstrap where it passes; else exact."""
    out = {}
    for panel in PANELS:
        for which in RULES_E1:
            ok = {
                m: all(table[f"{panel}|{which}|{s}|{m}"]["pass"] for s in SCHEMES) for m in METHODS
            }
            if ok["clopper-pearson"]:
                out[f"{panel}|{which}"] = "clopper-pearson"
            elif ok["cluster-bootstrap"]:
                out[f"{panel}|{which}"] = "cluster-bootstrap"
            else:
                out[f"{panel}|{which}"] = "exact-population only"
    return out


def gate_e1c(rows: list[dict], committed: dict) -> dict:
    """Reported: G3a/G3b at each card's bound, next to the stated-e values."""
    out = {}
    for panel in PANELS:
        for e_arm in E_ARMS:
            sub = _panel_rows(rows, panel, e_arm)
            if sub["rows"]:
                out[f"{panel}|{e_arm}"] = lf.gate_g3(sub)
        if panel in committed:
            out[f"{panel}|stated (3.33.0, committed)"] = lf.gate_g3(committed[panel])
    return out


def clean_disputes(phase1: dict, panel: str, which: str) -> dict:
    return {i: v["clause"] for i, v in phase1[panel]["rules"][which]["clean"].items() if v["no"]}


def gate_e1d(phase1: dict) -> dict:
    counts = {
        p: {w: len(clean_disputes(phase1, p, w)) for w in RULES_E1}
        for p in ("wdi_population", "imf_weo")
    }
    pooled = sum(c["F2"] for c in counts.values())
    return {
        "counts": counts,
        "F2_pooled": pooled,
        "limit": F2_FALSE_ALARM_LIMIT,
        "pass": pooled <= F2_FALSE_ALARM_LIMIT,
    }


def gate_e1e(phase1: dict) -> dict:
    cells = {}
    for panel in PANELS:
        rules = phase1[panel]["rules"]
        for cell, _, _ in CELLS[1:]:
            r3, f2 = miss_rate(rules["R3"]["cells"][cell]), miss_rate(rules["F2"]["cells"][cell])
            rise = None if r3 is None or f2 is None else f2 - r3
            cells[f"{panel}|{cell}"] = {
                "R3": r3,
                "F2": f2,
                "rise": rise,
                "pass": rise is None or rise <= MISS_RISE_LIMIT + 1e-12,
            }
    return {
        "cells": cells,
        "limit": MISS_RISE_LIMIT,
        "pass": all(c["pass"] for c in cells.values()),
    }


def gate_e1f(phase1: dict) -> dict:
    out = {}
    for panel in PANELS:
        r3, f2 = clean_disputes(phase1, panel, "R3"), clean_disputes(phase1, panel, "F2")
        out[panel] = {i: c for i, c in sorted(f2.items()) if i not in r3}
    return out


def evaluate_gates(phase1: dict, rows: list[dict], committed: dict) -> dict:
    gates = {
        "E1_a_validity": gate_e1a(rows),
        "E1_b_transfer": gate_e1b(phase1),
        "E1_c_cost_reported": gate_e1c(rows, committed),
        "E1_d_shape_false_alarms": gate_e1d(phase1),
        "E1_e_shape_misses": gate_e1e(phase1),
        "E1_f_shape_new_disputes_reported": gate_e1f(phase1),
    }
    gates["drop_rule"] = {
        "shape_1_shipped_as_recommended": gates["E1_d_shape_false_alarms"]["pass"]
        and gates["E1_e_shape_misses"]["pass"],
        "card_bound_method": gates["E1_b_transfer"]["decision"],
    }
    return gates


def committed_stated() -> dict:
    """3.33.0's committed Stage 2 rows of the held_out_2 panels (the stated-e baseline)."""
    if not HELD_OUT_2_RESULTS.exists():
        return {}
    data = json.loads(HELD_OUT_2_RESULTS.read_text(encoding="utf-8"))
    return {p["panel"]: p for p in data["panels"]}


def tables(phase1: dict, gates: dict) -> str:
    """Markdown tables (the numbers only; prose is written by hand)."""
    out = ["# E1 results (tables generated by the runner)\n", "## Cards (99% Clopper-Pearson)\n"]
    out += ["| panel | rule | false alarms | bound | misses | worst-cell miss bound |"]
    out += ["|---|---|---|---|---|---|"]
    for panel, entry in phase1.items():
        for which, c in entry["cards"].items():
            out.append(
                f"| {panel} | {which} | {c['false_alarms']}/{c['n_ids']} | "
                f"{c['false_alarm_ucb']:.3f} | {c['misses']}/{c['n_damaged']} | "
                f"{c['miss_ucb']:.3f} |"
            )
    out += ["\n## E1-b transfer (share of 200 halvings exceeding A's 95% bound)\n"]
    out += [
        "| panel / rule / scheme / method | exceed | share | limit | pass |",
        "|---|---|---|---|---|",
    ]
    for name, r in gates["E1_b_transfer"]["cells"].items():
        out.append(
            f"| {name} | {r['exceed']} | {r['share']:.3f} | {r['limit']:.4f} | "
            f"{'yes' if r['pass'] else 'NO'} |"
        )
    d = gates["E1_d_shape_false_alarms"]
    out += [f"\n## E1-d: F2 pooled false alarms {d['F2_pooled']} (limit {d['limit']})\n"]
    out += ["## E1-e miss rates (R3, F2, rise)\n", "| panel / cell | R3 | F2 | rise | pass |"]
    out += ["|---|---|---|---|---|"]
    for name, c in gates["E1_e_shape_misses"]["cells"].items():
        fmt = rsa._fmt
        rise = "-" if c["rise"] is None else f"{c['rise']:+.3f}"
        verdict = "yes" if c["pass"] else "NO"
        out.append(f"| {name} | {fmt(c['R3'])} | {fmt(c['F2'])} | {rise} | {verdict} |")
    out += ["\n## Drop rule\n", "```", json.dumps(gates["drop_rule"], indent=1), "```"]
    return "\n".join(out) + "\n"


def merge(args: argparse.Namespace) -> dict:
    units = plan_units()
    shards = lf.read_shards(args.shards_dir or args.out / "shards")
    results = check_shards(shards, units)
    phase1 = shards[0]["phase1"]
    rows = grid_rows(results)
    gates = evaluate_gates(phase1, rows, committed_stated())
    meta = {
        "experiment": EXPERIMENT,
        "alpha": ALPHA,
        "verify_share": VERIFY_SHARE,
        "delta": DELTA,
        "halvings": HALVINGS,
        "e_arms": E_ARMS,
        "shards": [s["shard"] for s in shards],
        "environments": [s["environment"] for s in shards],
        "code_sha256": shards[0]["code_sha256"],
        "plan_sha256": lf.plan_sha(units),
        "phase1_sha256": shards[0]["phase1_sha256"],
    }
    args.out.mkdir(parents=True, exist_ok=True)
    payload = {"meta": meta, "phase1": phase1, "rows": rows}
    (args.out / "results.json").write_text(json.dumps(payload, indent=1) + "\n")
    (args.out / "gates.json").write_text(json.dumps(gates, indent=1, default=str) + "\n")
    (args.out / "results.md").write_text(tables(phase1, gates))
    cards_dir = args.out / "cards"
    cards_dir.mkdir(exist_ok=True)
    for panel, entry in phase1.items():
        payload_f2 = entry["cards"]["F2"]
        (cards_dir / f"{panel}__f2.json").write_text(json.dumps(payload_f2, indent=1) + "\n")
    print(json.dumps(gates["drop_rule"]))
    return gates


# --------------------------------------------------------------------------
# Command line
# --------------------------------------------------------------------------


def plan_only(args: argparse.Namespace) -> None:
    units = plan_units()
    summary = {
        "units": len(units),
        "plan_sha256": lf.plan_sha(units),
        "code_sha256": code_sha256(),
        "recorded_code_sha256": recorded_code_sha256(args.plan),
        "shards": {
            k: len(lf.shard_indices(len(units), k, args.shards)) for k in range(1, args.shards + 1)
        },
    }
    print(json.dumps(summary, indent=1))


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--data-dir", type=Path, help="the bundle built by scripts.build_e1_bundle")
    p.add_argument("--out", type=Path, default=OUT)
    p.add_argument("--plan", type=Path, default=PLAN)
    p.add_argument("--shard", type=lf.parse_shard, default=None, help="k/n; default 1/1")
    p.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    p.add_argument("--merge", action="store_true", help="combine shard outputs under --out/shards")
    p.add_argument("--shards-dir", type=Path, default=None)
    p.add_argument("--plan-only", action="store_true", help="print the plan; reads no data")
    p.add_argument(
        "--precheck-only",
        action="store_true",
        help="run only phase 1's pre-computation checks (code, bundle, rule hashes, R3 "
        "answers against the 0.6.0 fixture, R3 cards against the committed cards); "
        "computes no F2 lookup, no transfer and no grid",
    )
    p.add_argument("--shards", type=int, default=4, help="with --plan-only: shard count to show")
    return p


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if args.plan_only:
        plan_only(args)
        return 0
    if args.merge:
        merge(args)
        return 0
    if args.data_dir is None:
        raise SystemExit("--data-dir (the verified E1 bundle) is required")
    if args.precheck_only:
        print(json.dumps(precheck(args), indent=1))
        return 0
    sharded = args.shard is not None
    args.shard = args.shard or (1, 1)
    run_shard(args)
    if not sharded:
        merge(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
