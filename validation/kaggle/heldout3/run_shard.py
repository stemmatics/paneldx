"""Kaggle job: one shard of the 0.7.0 locked test (held_out_3, protocol 3.35.0).

The plan is validation/held_out_3/plan.json. One copy of this file is written per
shard with the four constants below filled in, beside a `kernel-metadata.json`
(private, no internet, two dataset sources: the code and the data bundle).

The job finds the code (a `git archive` zip, or the directory Kaggle unpacked
it into), extracts it to a temporary directory, puts it on PYTHONPATH and runs

    python -m validation.harness.locked_070 --open-held-out-3 --shard K/N \
        --data-dir <bundle> --out /kaggle/working/held_out_3 --workers 4

locked_070 verifies the bundle against bundle.json and the manifest, and refuses
to run unless code, plan and bundle match validation/held_out_3/freeze.json. Download
/kaggle/working/held_out_3/shards/ from every job and merge locally with --merge.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

SHARD = "__SHARD__"  # e.g. "2/20"
CODE_DATASET = "__CODE_DATASET__"  # slug of the code dataset under /kaggle/input
DATA_DATASET = "__DATA_DATASET__"  # slug of the bundle dataset under /kaggle/input
WORKERS = "__WORKERS__"
DEADLINE_HOURS = "11"  # protocol 3.35.1: end before Kaggle's 12-hour limit
INPUT = Path("/kaggle/input")
OUT = Path("/kaggle/working/held_out_3")
ENTRY = Path("validation/harness/locked_070.py")


def _mounted(slug: str) -> list[Path]:
    """Where Kaggle mounted a dataset. The layout has changed over time
    (/kaggle/input/<slug>, /kaggle/input/datasets/<user>/<slug>, ...), so search
    for a directory of that name anywhere under /kaggle/input, else use all of it."""
    named = [p for p in INPUT.rglob(slug) if p.is_dir()]
    return named or [INPUT]


def code_root() -> Path:
    """The repository tree: an unpacked directory if Kaggle unpacked the zip, else the zip."""
    for base in _mounted(CODE_DATASET):
        found = [p.parents[2] for p in base.rglob(ENTRY.name) if p.parent.name == "harness"]
        if found:
            return found[0]
    archives = sorted(
        {a for base in _mounted(CODE_DATASET) for a in base.rglob("paneldx-code-*.zip")}
    )
    if len(archives) != 1:
        listing = sorted(str(p) for p in INPUT.rglob("*"))[:60]
        raise SystemExit(f"expected one code zip for {CODE_DATASET}, found {archives}; {listing}")
    target = Path(tempfile.mkdtemp(prefix="paneldx-code-"))
    with zipfile.ZipFile(archives[0]) as archive:
        archive.extractall(target)
    found = [p.parents[2] for p in target.rglob(ENTRY.name) if p.parent.name == "harness"]
    if not found:
        raise SystemExit(f"{archives[0].name} holds no {ENTRY}")
    return found[0]


def data_dir() -> Path:
    found = sorted({p.parent for base in _mounted(DATA_DATASET) for p in base.rglob("bundle.json")})
    if len(found) != 1:
        raise SystemExit(f"expected one bundle.json for {DATA_DATASET}, found {found}")
    return found[0]


def main() -> int:
    root = code_root()
    env = {**os.environ, "PYTHONPATH": str(root)}
    command = [
        sys.executable, "-m", "validation.harness.locked_070", "--open-held-out-3",
        "--shard", SHARD, "--data-dir", str(data_dir()), "--out", str(OUT),
        "--workers", WORKERS, "--deadline-hours", DEADLINE_HOURS,
    ]  # fmt: skip
    print(" ".join(command), flush=True)
    return subprocess.run(command, cwd=root, env=env, check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main())
