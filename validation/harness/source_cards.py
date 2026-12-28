"""The first source cards: the eight (panel, second source, lookup rule) pairs 0.6.0 measured.

Every count comes from a committed file; nothing is re-measured here.

- **False alarms** (correct key answered "not one entity") are the clean-key
  counts published in the committed results: 3.32.2's re-run of the real-source
  anchor test (``real_source_anchor_final_rule/results.json``, development and
  calibration panels) and the locked final test (``held_out_2/v0.6.0/stage2/
  results.json``, opened and spent at 3.33.1).
- **Misses** (planted mislink answered "one entity") are counted per corruption
  cell from ``validation/results/lookup_regression/answers_0.6.0.json``, the per-ID
  answers recomputed from the 0.6.0 code before the lookup moved into the
  package. For the rules the committed runs scored (produc, cigar and sumhes
  primary; the three held_out_2 panels) the fixture's per-seed miss rates are
  checked to reproduce the committed ``oracle_miss_rate`` of every cell, and its
  clean-key answers the committed false-alarm IDs, before a card is written.
  The two secondary rules' misses come from the same cells and seeds but were
  not in a committed run; their cards say so.

    python -m validation.harness.source_cards            # write the cards
    python -m validation.harness.source_cards --check    # compare with the committed cards

Development cards, not evidence of accuracy (protocol section 3). The miss
counts pool ten corruption seeds of one panel, so the same IDs recur and the
Clopper-Pearson bound treats correlated draws as independent.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from paneldx.lookup import WINDOW_FROM_FIRST, WINDOW_PANEL, LookupRule
from paneldx.sources import SourceCard, card_payload, make_card
from validation.harness import real_source_anchor as rsa
from validation.harness.heldout2_sources import SPECS
from validation.harness.lookup_regression import FIXTURE

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "validation" / "results" / "source_cards"
REAL_SOURCE_RESULTS = (
    ROOT / "validation" / "results" / "experiments" / "real_source_anchor_final_rule"
) / "results.json"
HELD_OUT_2_RESULTS = (
    ROOT / "validation" / "results" / "held_out_2" / "v0.6.0" / "stage2" / "results.json"
)
HELD_OUT_2_PLAN = ROOT / "validation" / "results" / "held_out_2" / "plan.json"
MANIFEST = ROOT / "validation" / "manifests" / "datasets.json"
REAL_SOURCE_COMMIT = "3390d97"  # results.json of real_source_anchor_final_rule
HELD_OUT_2_COMMIT = "ec1ed8f"  # 3.33.1, the locked final test as found

DEV = "development"
CAL = "calibration"
SPENT = "held_out_2: opened and spent at 3.33.1 (the locked final test)"


@dataclass(frozen=True)
class Pair:
    card_id: str
    panel: str
    rule_label: str  # "primary" / "secondary" (real source) or "registered" (held_out_2)
    panel_issuer: str
    source: str
    variable: str
    rule: LookupRule
    split: str
    notes: str
    committed_misses: bool  # whether a committed run scored this rule on corrupted panels


def _rule(checks, window: str, name: str) -> LookupRule:
    return LookupRule(tuple(checks), window=window, name=name)


PRODUC_ISSUER = "Munnell (1990) US state production panel, plm::Produc (48 states, 1970-86)"
CIGAR_ISSUER = "Baltagi and Levin cigarette panel, plm::Cigar (46 states, 1963-92)"
SUMHES_ISSUER = "Summers and Heston, Penn World Table Mark 5, plm::SumHes (125 countries, 1960-85)"

PAIRS: tuple[Pair, ...] = (
    Pair(
        "produc:bls-ces:emp:r3",
        "produc",
        "primary",
        PRODUC_ISSUER,
        "BLS CES total nonfarm employment, state, not seasonally adjusted (FRED {ST}NAN), "
        "annual mean of twelve months",
        "emp",
        _rule(rsa.PANELS["produc"].primary, WINDOW_PANEL, "r3-3.32.1-primary"),
        DEV,
        "Registered primary rule of 3.32.1.",
        True,
    ),
    Pair(
        "produc:bls-ces+laus:emp+unemp:r3",
        "produc",
        "secondary",
        PRODUC_ISSUER,
        "BLS CES employment as above, plus the LAUS annual unemployment rate "
        "(FRED LAUST{fips}0000000000003A, 1976 on)",
        "emp, unemp",
        _rule(rsa.PANELS["produc"].secondary, WINDOW_PANEL, "r3-3.32.1-secondary"),
        DEV,
        "Secondary rule of 3.32.1: the two clean-key disputes are LAUS unemployment "
        "(Delaware, West Virginia). Misses computed for this card from the 3.32.1 cells "
        "and seeds; no committed run scored this rule on corrupted panels.",
        False,
    ),
    Pair(
        "cigar:cdc-tbot:sales:r3",
        "cigar",
        "primary",
        CIGAR_ISSUER,
        "Orzechowski and Walker, The Tax Burden on Tobacco, via CDC (data.cdc.gov 7nwe-3aj9): "
        "cigarette consumption, pack sales per capita, 1970 on",
        "sales",
        _rule(rsa.PANELS["cigar"].primary, WINDOW_PANEL, "r3-3.32.1-primary"),
        CAL,
        "Registered primary rule of 3.32.1; the measured 3/46 is above the 0.05 that was stated.",
        True,
    ),
    Pair(
        "cigar:cdc-tbot:sales+price:r3",
        "cigar",
        "secondary",
        CIGAR_ISSUER,
        "TBOT via CDC as above, plus 'Average Cost per pack' (dollars x 100)",
        "sales, price",
        _rule(rsa.PANELS["cigar"].secondary, WINDOW_PANEL, "r3-3.32.1-secondary"),
        CAL,
        "Secondary rule of 3.32.1: price disputes every state. Baltagi's price is not TBOT's "
        "average cost per pack (a definitional difference, not a linkage signal), so this "
        "instrument cannot decide anything and the anchor refuses it. Misses computed for "
        "this card; no committed run scored this rule on corrupted panels.",
        False,
    ),
    Pair(
        "sumhes:pwt56:pop:r3",
        "sumhes",
        "primary",
        SUMHES_ISSUER,
        "Penn World Table 5.6 (the issuer's next release), POP",
        "pop",
        _rule(rsa.PANELS["sumhes"].primary, WINDOW_PANEL, "r3-3.32.1-primary"),
        CAL,
        "Registered primary rule of 3.32.1. The rekey cell's miss rate (0.288) dominates the "
        "worst-cell miss bound: relabelled IDs keep many rows of their own country.",
        True,
    ),
    Pair(
        "wdi_population:unwpp2024:population:r3",
        "wdi_population",
        "registered",
        "World Bank WDI SP.POP.TOTL, 217 economies, 1990-2022 (lastupdated 2026-11-11)",
        "UN World Population Prospects 2024, total population at 1 July, estimates 1950-2023",
        "population",
        _rule(SPECS["wdi_population"].checks, WINDOW_FROM_FIRST, "r3-3.33.0"),
        SPENT,
        "Stated e was 0.05 (from documentation); measured 17/217 = 0.078 is exact on these "
        "217 IDs. C1 flagged correlated disputes (shared years), so Clopper-Pearson, which "
        "treats IDs as independent, may understate the rate on new IDs; E1 tests the "
        "cluster bootstrap.",
        True,
    ),
    Pair(
        "imf_weo:unwpp2024:population:r3",
        "imf_weo",
        "registered",
        "IMF World Economic Outlook October 2026 via DataMapper, LP, 197 economies, 1980-2024",
        "UN World Population Prospects 2024, total population at 1 July, estimates 1950-2023",
        "population",
        _rule(SPECS["imf_weo"].checks, WINDOW_FROM_FIRST, "r3-3.33.0"),
        SPENT,
        "Stated e was 0.10 (from documentation); measured 42/197 = 0.213 is exact on these "
        "197 IDs (40 value, 2 missing_period).",
        True,
    ),
    Pair(
        "bea_state_income:census:population:r3",
        "bea_state_income",
        "registered",
        "BEA SAINC1 state population, 50 states and DC, 1950-2025 (release of 2026-09-30)",
        "US Census Bureau midyear state population estimates: intercensal 1971-2019, "
        "Vintage 2025 for 2020-2025",
        "population",
        _rule(SPECS["bea_state_income"].checks, WINDOW_FROM_FIRST, "r3-3.33.0"),
        SPENT,
        "No clean-key dispute, yet 0/51 cannot certify a rate below 0.086 at 99% "
        "(0.057 at 95%): a small calibration sample cannot certify a small e.",
        True,
    ),
)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load(path: Path) -> dict:
    return dict(json.loads(path.read_text(encoding="utf-8")))


def _committed_panel(pair: Pair, real: dict, held: dict) -> tuple[dict, dict]:
    """(the committed panel entry, its clean-key source_error record) for a pair."""
    if pair.rule_label == "registered":
        p = next(x for x in held["panels"] if x["panel"] == pair.panel)
        return p, p["source_error"]
    p = next(x for x in real["panels"] if x["panel"] == pair.panel)
    return p, p["source_error"][pair.rule_label]


def _units(fixture: dict, pair: Pair) -> dict[str, list[dict]]:
    """Fixture units of one pair, by cell, in seed order."""
    out: dict[str, list[dict]] = {}
    prefix = f"{pair.panel}|{pair.rule_label}|"
    for name, unit in fixture["units"].items():
        if name.startswith(prefix):
            _, _, cell, seed = name.split("|")
            out.setdefault(cell, []).append({**unit, "seed": int(seed)})
    for units in out.values():
        units.sort(key=lambda u: u["seed"])
    return out


def _check_against_committed(pair: Pair, units: dict, panel: dict, record: dict) -> None:
    """Stop unless the fixture reproduces the committed clean disputes and miss rates."""
    clean = units["clean"][0]
    no_ids = sorted(str(r[0]) for r in clean["answers"] if r[1])
    if no_ids != sorted(record["no_ids"]) or clean["ids"] != record["ids"]:
        raise RuntimeError(f"{pair.card_id}: fixture clean disputes differ from committed results")
    if not pair.committed_misses:
        return
    for cell, cell_units in units.items():
        if cell == "clean":
            continue
        row = next(r for r in panel["rows"] if r["cell"] == cell and r["arm"] == "none")
        ours, theirs = _miss_rate(cell_units), row["oracle_miss_rate"]
        if (ours is None) != (theirs is None) or (
            ours is not None and not math.isclose(ours, theirs, abs_tol=1e-12)
        ):
            raise RuntimeError(f"{pair.card_id} {cell}: miss rate {ours} vs committed {theirs}")


def _miss_rate(cell_units: list[dict]) -> float | None:
    """3.32.1's oracle_miss_rate: one minus the mean over seeds of the share of damaged
    IDs answered 'not one entity'."""
    sens = [(u["damaged"] - u["misses"]) / u["damaged"] for u in cell_units if u["damaged"]]
    return 1.0 - float(np.mean(sens)) if sens else None


def _data(pair: Pair, panel_entry: dict, manifest: dict, plan: dict) -> dict:
    """Vintages and SHA-256s of the panel and the second source."""
    entry = next(d for d in manifest["datasets"] if d["id"] == pair.panel)
    out: dict = {"panel_file": entry["file"], "panel_sha256": entry["sha256"]}
    if pair.rule_label == "registered":
        official = SPECS[pair.panel].official_file
        out["source_extract"] = official
        out["source_extract_sha256"] = plan["bundle"]["files_sha256"][official]
        files = plan["second_source_files"]
        if official.startswith("official_unwpp"):
            out["source_raw_sha256"] = {k: v["sha256"] for k, v in files["unwpp"].items()}
            out["source_vintage"] = next(iter(files["unwpp"].values()))["vintage"]
        else:
            out["source_raw_sha256"] = files["census"]["sha256"]
            out["source_vintage"] = "Census intercensal 1971-2019 and Vintage 2025"
        out["source_downloaded"] = files["downloaded"]
    else:
        src = panel_entry["source"]
        out["source_url"] = src["url"]
        out["source_combined_sha256"] = src["combined_sha256"]
        out["source_combined_sha256_kind"] = src["combined_sha256_kind"]
    return out


def build_cards(fixture_path: Path = FIXTURE) -> list[SourceCard]:
    real, held = _load(REAL_SOURCE_RESULTS), _load(HELD_OUT_2_RESULTS)
    fixture, manifest, plan = _load(fixture_path), _load(MANIFEST), _load(HELD_OUT_2_PLAN)
    cards = []
    for pair in PAIRS:
        panel, record = _committed_panel(pair, real, held)
        units = _units(fixture, pair)
        _check_against_committed(pair, units, panel, record)
        cells = {
            cell: {
                "n": sum(u["damaged"] for u in us),
                "misses": sum(u["misses"] for u in us),
            }
            for cell, us in units.items()
            if cell != "clean"
        }
        held_out = pair.rule_label == "registered"
        results = HELD_OUT_2_RESULTS if held_out else REAL_SOURCE_RESULTS
        cards.append(
            make_card(
                card_id=f"{pair.card_id}-{pair.rule.rule_hash()[:8]}",
                panel=pair.panel,
                panel_issuer=pair.panel_issuer,
                source=pair.source,
                variable=pair.variable,
                rule=pair.rule,
                split=pair.split,
                false_alarm_ids=record["no_ids"],
                n_ids=record["ids"],
                miss_by_cell=cells,
                data=_data(pair, panel, manifest, plan),
                measured_from={
                    "false_alarms": str(results.relative_to(ROOT)),
                    "false_alarms_sha256": sha256_file(results),
                    "false_alarms_commit": HELD_OUT_2_COMMIT if held_out else REAL_SOURCE_COMMIT,
                    "misses": str(fixture_path.relative_to(ROOT)),
                    "misses_sha256": sha256_file(fixture_path),
                    "misses_in_committed_run": pair.committed_misses,
                },
                notes=pair.notes,
            )
        )
    return cards


def card_file(card: SourceCard) -> str:
    return card.card_id.replace(":", "__").replace("+", "_") + ".json"


def table(cards: list[SourceCard]) -> str:
    """The cards as a Markdown table, with 95% and 99% bounds."""
    out = [
        "| card | split | false alarms | 95% UCB | 99% UCB | misses (all cells) | worst-cell "
        "miss UCB 95% | 99% |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for c in cards:
        fa95, miss95 = c.bounds(0.05)
        out.append(
            f"| {c.card_id} | {c.split.split(':')[0]} | {c.false_alarms}/{c.n_ids} | "
            f"{fa95:.3f} | {c.false_alarm_ucb:.3f} | {c.misses}/{c.n_damaged} | "
            f"{miss95:.3f} | {c.miss_ucb:.3f} |"
        )
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="compare with the committed cards")
    ap.add_argument("--out", type=Path, default=OUT)
    a = ap.parse_args(argv)
    cards = build_cards()
    texts = {card_file(c): json.dumps(card_payload(c), indent=1) + "\n" for c in cards}
    if a.check:
        stale = [
            n for n, t in texts.items() if not (a.out / n).exists() or (a.out / n).read_text() != t
        ]
        print("\n".join(f"differs: {n}" for n in stale) or f"{len(texts)} cards match")
        return 1 if stale else 0
    a.out.mkdir(parents=True, exist_ok=True)
    for name, text in texts.items():
        (a.out / name).write_text(text, encoding="utf-8")
    print(table(cards))
    return 0


if __name__ == "__main__":
    sys.exit(main())
