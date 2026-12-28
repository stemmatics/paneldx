"""Every per-ID lookup answer of 0.6.0, recorded once and re-checked after code moves.

The real-source anchor test (3.32.1/3.32.2, ``real_source_anchor``) and the
locked final test (3.33.0, ``locked_final`` with ``heldout2_sources``) answered
"one entity" / "not one entity" for every ID of every corrupted panel they
scored. This module recomputes those answers - same panels, same second
sources, same corruption cells and seeds - and either writes them as a fixture
or compares them with one.

The fixture (``FIXTURE``) was written from release/0.6.0 (ec1ed8f) *before* the
lookup rule moved into ``paneldx.lookup``. The lookup functions of
``real_source_anchor`` (``Check``, ``Lookup``, ``lookup``, ``answer_all``) are
unchanged from 85fc3ae to ec1ed8f, so for produc, cigar and sumhes the fixture
is also 85fc3ae's answer. It holds, per (panel, rule, cell, seed) unit, the
SHA-256 of the canonical per-ID answer list (ID, answer, clause, compared
periods, damaged), and the counts the source cards are built from: IDs, "no"
answers, damaged IDs, misses (damaged IDs answered "one entity") and false
alarms (undamaged IDs answered "not one entity"). The clean-key unit also
keeps the full answer list.

    # recompute and compare with the fixture (needs the cached raw data)
    python -m validation.harness.lookup_regression --check
    # write the fixture (done once, before the refactor)
    python -m validation.harness.lookup_regression --write

The raw data are gitignored. ``--data``, ``--sources`` and ``--bundle`` point at
them; ``PANELDX_VALIDATION_DATA`` sets the parent of all three.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from collections.abc import Iterator
from pathlib import Path

import numpy as np

from validation.harness import real_source_anchor as rsa

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "validation" / "results" / "lookup_regression" / "answers_0.6.0.json"
GENERATED_FROM = "release/0.6.0 at ec1ed8f (lookup functions identical to 85fc3ae)"
REAL_SOURCE_RULES = ("primary", "secondary")
HELD_OUT_2 = ("wdi_population", "imf_weo", "bea_state_income")


def default_dirs() -> tuple[Path, Path, Path]:
    """Panels, real-source raw files and the held_out_2 bundle (all gitignored)."""
    base = Path(os.environ.get("PANELDX_VALIDATION_DATA", ROOT / "tests" / "validation" / "data"))
    return base, base / "real_source", base / "heldout2_bundle"


def seeds_for(kind: str) -> tuple[int, ...]:
    return (0,) if kind in ("clean", "rekey") else rsa.CORRUPTION_SEEDS


def unit_record(ans: dict, truth: dict, keep_answers: bool) -> dict:
    """Digest and counts of one corrupted panel's lookups (``ans``: ID -> Lookup)."""
    rows = [
        [
            str(i),
            int(bool(a.not_one_entity)),
            a.clause,
            int(a.compared_periods),
            int(bool(truth[i])),
        ]
        for i, a in ans.items()
    ]
    said_no = np.array([r[1] for r in rows], dtype=bool)
    dmg = np.array([r[4] for r in rows], dtype=bool)
    blob = json.dumps(rows, separators=(",", ":"), ensure_ascii=True).encode()
    out = {
        "sha256": hashlib.sha256(blob).hexdigest(),
        "ids": len(rows),
        "no": int(said_no.sum()),
        "damaged": int(dmg.sum()),
        "misses": int((dmg & ~said_no).sum()),
        "false_alarms": int((~dmg & said_no).sum()),
    }
    if keep_answers:
        out["answers"] = rows
    return out


def real_source_units(data_dir: Path, sources: Path) -> Iterator[tuple[str, dict]]:
    """produc, cigar and sumhes under both rules, every cell and seed of 3.32.1."""
    for name, panel in rsa.PANELS.items():
        ctx = rsa.load_context(panel, data_dir, sources)
        for which in REAL_SOURCE_RULES:
            checks = getattr(panel, which)
            for cell, kind, level in rsa.CELLS:
                for seed in seeds_for(kind):
                    df = rsa.corrupt(ctx.base, panel, kind, level, seed)
                    df[panel.key] = df[panel.key].astype(object)
                    ans = ctx.oracle(df, checks)
                    truth = rsa.damaged_ids(df, panel.key, ctx.sizes)
                    unit = f"{name}|{which}|{cell}|{seed}"
                    yield unit, unit_record(ans, truth, kind == "clean")


def heldout2_units(bundle: Path) -> Iterator[tuple[str, dict]]:
    """wdi_population, imf_weo and bea_state_income, every cell and seed of 3.33.0."""
    from validation.harness import locked_final as lf
    from validation.harness.heldout2_sources import SPECS

    for name in HELD_OUT_2:
        ctx = lf.load_context(SPECS[name], bundle)
        key = ctx.spec.key
        for cell, kind, level in lf.CELLS:
            for seed in seeds_for(kind):
                df = lf.corrupt(ctx, kind, level, seed)
                df[key] = df[key].astype(object)
                ans = ctx.oracle(df)
                truth = rsa.damaged_ids(df, key, ctx.sizes)
                unit = f"{name}|registered|{cell}|{seed}"
                yield unit, unit_record(ans, truth, kind == "clean")


def compute(data_dir: Path, sources: Path, bundle: Path) -> dict:
    units = dict(real_source_units(data_dir, sources))
    units.update(heldout2_units(bundle))
    return units


def compare(expected: dict, actual: dict) -> list[str]:
    """Every unit whose answers differ, or that one side lacks."""
    problems = [f"{u}: missing from the recomputation" for u in expected if u not in actual]
    problems += [f"{u}: not in the fixture" for u in actual if u not in expected]
    for u in expected:
        if u not in actual:
            continue
        e, a = expected[u], actual[u]
        if e["sha256"] != a["sha256"]:
            problems.append(f"{u}: answers differ ({e['sha256'][:12]} vs {a['sha256'][:12]})")
    return problems


def main(argv: list[str] | None = None) -> int:
    data_dir, sources, bundle = default_dirs()
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true", help="write the fixture")
    mode.add_argument("--check", action="store_true", help="compare with the fixture")
    ap.add_argument("--data", type=Path, default=data_dir)
    ap.add_argument("--sources", type=Path, default=sources)
    ap.add_argument("--bundle", type=Path, default=bundle)
    ap.add_argument("--fixture", type=Path, default=FIXTURE)
    a = ap.parse_args(argv)
    units = compute(a.data, a.sources, a.bundle)
    if a.write:
        a.fixture.parent.mkdir(parents=True, exist_ok=True)
        payload = {"generated_from": GENERATED_FROM, "units": units}
        a.fixture.write_text(json.dumps(payload, indent=1, sort_keys=True) + "\n")
        print(f"wrote {len(units)} units to {a.fixture}")
        return 0
    expected = json.loads(a.fixture.read_text())["units"]
    problems = compare(expected, units)
    for p in problems:
        print(p)
    print(f"{len(units)} units recomputed, {len(problems)} differ from {a.fixture.name}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
