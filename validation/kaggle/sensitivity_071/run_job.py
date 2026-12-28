"""Kaggle job: the spent panels through paneldx 0.7.1.

Plan: validation/results/experiments/sensitivity_071/plan.md. One private job,
no internet, four datasets: the code (two `git archive` tars, named .bin so that
Kaggle does not unpack them), the packed half-A bundle and the two locked
tests' bundles. Download /kaggle/working/ and run
`python scripts/sensitivity_071.py report --work <dir>`.
"""

from __future__ import annotations

import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

COMMITS = {"v070": "__COMMIT_V070__", "v071": "__COMMIT_V071__"}
INPUT = Path("/kaggle/input")
OUT = Path("/kaggle/working/sensitivity_071")


def only(pattern: str) -> Path:
    found = sorted(INPUT.rglob(pattern))
    if len(found) != 1:
        raise SystemExit(f"expected one {pattern}, found {found}")
    return found[0]


def unpack(pattern: str) -> Path:
    target = Path(tempfile.mkdtemp(prefix="sensitivity-071-"))
    with tarfile.open(only(pattern), "r:gz") as archive:
        archive.extractall(target, filter="data")
    return target


def main() -> int:
    code = {name: unpack(f"paneldx_{name}.tgz.bin") for name in COMMITS}
    half_a = next(unpack("half_a_bundle.tgz.bin").rglob("half_a_bundle.json")).parent
    command = [
        sys.executable, str(code["v070"] / "scripts/sensitivity_071.py"), "run",
        "--v070", str(code["v070"]), "--v071", str(code["v071"]),
        "--commit-v070", COMMITS["v070"], "--commit-v071", COMMITS["v071"],
        "--half-a", str(half_a),
        "--held-out-2", str(only("imf_weo.csv").parent),
        "--held-out-3", str(only("nces_ccd_wa.csv").parent),
        "--work", str(OUT), "--workers", "4",
    ]  # fmt: skip
    print(" ".join(command), flush=True)
    return subprocess.run(command, check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main())
