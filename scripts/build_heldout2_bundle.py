"""Build the one input directory the locked final test (protocol 3.33.0) reads.

    python -m scripts.build_heldout2_bundle \
        --raw-panels tests/validation/data/heldout_candidates \
        --raw-sources tests/validation/data/heldout2_sources \
        --out tests/validation/data/heldout2_bundle

The directory holds the three prepared `held_out_2` panels, the two official
second-source extracts the lookups read, and `bundle.json`: the SHA-256 and size
of every file in it, and the URL, SHA-256 and vintage of every raw file it was
built from. `validation/harness/locked_final.py` re-verifies every hash before it
does anything and refuses on a mismatch, so the directory can be uploaded as a
private Kaggle dataset and run offline.

Building the bundle reads the raw files and writes extracts; it compares
nothing and runs nothing. The panels' hashes must equal the ones registered in
`validation/manifests/datasets.json`.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from scripts.prepare_heldout2 import csv_bytes, prepare_all, sha256_bytes
from validation.harness.heldout2_sources import (
    CENSUS_FILE,
    CENSUS_RAW,
    WPP_FILE,
    WPP_RAW,
    census_extract,
    wpp_extract,
)

BUNDLE_FILE = "bundle.json"
FORMAT = "paneldx-heldout2-bundle"
SOURCE_VINTAGES = {
    "unwpp": "UN World Population Prospects 2024 (released July 2024), Medium variant; "
    "estimates 1950-2023",
    "census": "Census Bureau PEP: 1970s and 1980s intercensal tables (st7080ts, st8090ts), "
    "1990-1999 intercensal (stch-icen, 2003), 2000-2009 intercensal (st-est00int), "
    "2010-2019 intercensal (sc-est2020int), 2020-2025 Vintage 2025 (NST-EST2025)",
}


def _inputs(directory: Path, urls: dict[str, str]) -> dict:
    out = {}
    for name, url in urls.items():
        data = (directory / name).read_bytes()
        out[name] = {"url": url, "sha256": sha256_bytes(data), "bytes": len(data)}
    return out


def file_table(directory: Path) -> dict:
    """SHA-256 and size of every file in the bundle but bundle.json, sorted by name."""
    table = {}
    for path in sorted(directory.iterdir()):
        if path.is_file() and path.name != BUNDLE_FILE:
            data = path.read_bytes()
            table[path.name] = {"sha256": sha256_bytes(data), "bytes": len(data)}
    return table


def build(raw_panels: Path, raw_sources: Path, out: Path) -> dict:
    prepared = prepare_all(raw_panels, out)
    (out / WPP_FILE).write_bytes(
        csv_bytes(wpp_extract(raw_sources / "unwpp" / next(iter(WPP_RAW))))
    )
    (out / CENSUS_FILE).write_bytes(csv_bytes(census_extract(raw_sources / "census")))
    record = {
        "format": FORMAT,
        "version": 1,
        "files": file_table(out),
        "panels": {
            p: {k: v for k, v in i.items() if k != "ids"} for p, i in prepared["panels"].items()
        },
        "panel_inputs": prepared["inputs"],
        "source_inputs": {
            "unwpp": _inputs(raw_sources / "unwpp", WPP_RAW),
            "census": _inputs(raw_sources / "census", CENSUS_RAW),
        },
        "source_vintages": SOURCE_VINTAGES,
        "downloaded": "2026-11-29",
    }
    (out / BUNDLE_FILE).write_text(json.dumps(record, indent=1) + "\n")
    return record


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--raw-panels", type=Path, required=True)
    parser.add_argument("--raw-sources", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    record = build(args.raw_panels, args.raw_sources, args.out)
    for name, info in record["files"].items():
        print(f"{info['sha256']}  {info['bytes']:>9}  {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
