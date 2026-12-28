"""Build the one input directory E1 reads (validation/results/experiments/e1/plan.json).

    python -m scripts.build_e1_bundle \
        --data tests/validation/data \
        --heldout2 tests/validation/data/heldout2_bundle \
        --wb-classification <path>/wb_country_classification.json \
        --out tests/validation/data/e1_bundle

Copies, and changes nothing in, every file E1 needs: the three development and
calibration panels, the FRED, TBOT and PWT 5.6 extract files they are compared
with (from ``--data/real_source``), the three held_out_2 panels with their two
official extracts, and the World Bank country classification used for clusters.
Each file's SHA-256 must equal the one registered in a committed file
(`validation.harness.e1_bundle.registered_files`); a mismatch stops the build.
``bundle.json`` records every file's SHA-256 and size. The directory can then be
uploaded as a private Kaggle dataset: the runner verifies it again and needs no
network.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

from validation.harness.e1_bundle import (
    BUNDLE_FILE,
    DEV_FILES,
    FORMAT,
    SOURCES_DIR,
    WB_CLASSIFICATION,
    registered_files,
    sha256_file,
)


def source_of(name: str, data: Path, heldout2: Path, wb: Path) -> Path:
    """Where a bundle file comes from in the caches the validation runs used."""
    if name == WB_CLASSIFICATION:
        return wb
    if name in DEV_FILES.values() or name.startswith(f"{SOURCES_DIR}/"):
        return data / name
    return heldout2 / name


def build(data: Path, heldout2: Path, wb: Path, out: Path) -> dict:
    expected = registered_files()
    problems = []
    for name, sha in expected.items():
        src = source_of(name, data, heldout2, wb)
        if not src.exists():
            problems.append(f"{name}: {src} does not exist")
        elif sha256_file(src) != sha:
            problems.append(f"{name}: {src} does not match its registered sha256")
    if problems:
        raise SystemExit("not building the E1 bundle:\n  " + "\n  ".join(problems))
    files = {}
    for name, sha in expected.items():
        target = out / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source_of(name, data, heldout2, wb), target)
        files[name] = {"sha256": sha, "bytes": target.stat().st_size}
    record = {
        "format": FORMAT,
        "version": 1,
        "files": files,
        "note": "every sha256 is the one registered in a committed file; see "
        "validation/harness/e1_bundle.py",
    }
    (out / BUNDLE_FILE).write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    return record


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", type=Path, default=Path("tests/validation/data"))
    ap.add_argument("--heldout2", type=Path, default=Path("tests/validation/data/heldout2_bundle"))
    ap.add_argument("--wb-classification", type=Path, required=True)
    ap.add_argument("--out", type=Path, default=Path("tests/validation/data/e1_bundle"))
    a = ap.parse_args(argv)
    record = build(a.data, a.heldout2, a.wb_classification, a.out)
    print(f"wrote {a.out / BUNDLE_FILE}: {len(record['files'])} files")
    return 0


if __name__ == "__main__":
    sys.exit(main())
