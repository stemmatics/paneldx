"""Kaggle job: one shard of prevalence half A (validation/prevalence/plan_draft.md).

`validation/kaggle/prevalence/make_kernels.py` writes one copy of this file per shard with
the constants below filled in, beside a `kernel-metadata.json` (private, no
internet, two dataset sources: the code and the half-A bundle).

The job finds the code (a `git archive` zip, or the directory Kaggle unpacked
it into), puts it on PYTHONPATH, records the package versions Kaggle provides,
and runs

    python -m scripts.prevalence.run_half run --half A --shard K --shards N \
        --data <bundle> --out /kaggle/working/prevalence

run_half refuses to start unless the code matches validation/prevalence/
freeze_A.json, and checks every panel file's SHA-256 against the registry.
Download /kaggle/working/prevalence/ from every job into one directory and run
`python -m scripts.prevalence.run_half merge --out <dir>`.
"""

from __future__ import annotations

import importlib
import json
import os
import platform
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

SHARD = "__SHARD__"  # e.g. "2/4", one-based
CODE_DATASET = "__CODE_DATASET__"
DATA_DATASET = "__DATA_DATASET__"
INPUT = Path("/kaggle/input")
OUT = Path("/kaggle/working/prevalence")
ENTRY = "run_half.py"


def _mounted(slug: str) -> list[Path]:
    named = [p for p in INPUT.rglob(slug) if p.is_dir()]
    return named or [INPUT]


def _tree(base: Path) -> list[Path]:
    return [p.parents[2] for p in base.rglob(ENTRY) if p.parent.name == "prevalence"]


def code_root() -> Path:
    for base in _mounted(CODE_DATASET):
        if found := _tree(base):
            return found[0]
    archives = sorted({a for b in _mounted(CODE_DATASET) for a in b.rglob("paneldx-code-*.zip")})
    if len(archives) != 1:
        raise SystemExit(f"expected one code zip for {CODE_DATASET}, found {archives}")
    target = Path(tempfile.mkdtemp(prefix="paneldx-code-"))
    with zipfile.ZipFile(archives[0]) as archive:
        archive.extractall(target)
    if not (found := _tree(target)):
        raise SystemExit(f"{archives[0].name} holds no scripts/prevalence/{ENTRY}")
    return found[0]


PACKED = "half_a_bundle.tgz.bin"  # an extension Kaggle does not unpack on upload


def _unpacked() -> list[Path]:
    """The bundle uploaded as one gzipped tar, unpacked here (Kaggle's own unpacking
    of 278 long-named folders failed on 2026-12-08)."""
    packed = sorted({a for b in _mounted(DATA_DATASET) for a in b.rglob(PACKED)})
    if len(packed) != 1:
        return []
    import tarfile

    target = Path(tempfile.mkdtemp(prefix="paneldx-half-a-"))
    with tarfile.open(packed[0], "r:gz") as archive:
        archive.extractall(target, filter="data")
    return sorted({p.parent for p in target.rglob("half_a_bundle.json")})


def data_dir() -> Path:
    found = sorted(
        {p.parent for b in _mounted(DATA_DATASET) for p in b.rglob("half_a_bundle.json")}
    )
    found = found or _unpacked()
    if len(found) != 1:
        raise SystemExit(f"expected one half_a_bundle.json for {DATA_DATASET}, found {found}")
    return found[0]


def environment() -> dict:
    versions = {}
    for name in ("pandas", "numpy", "scipy", "sklearn", "pyarrow", "openpyxl"):
        try:
            versions[name] = importlib.import_module(name).__version__
        except Exception as error:
            versions[name] = f"unavailable: {type(error).__name__}"
    return {"python": sys.version, "platform": platform.platform(), "packages": versions}


def main() -> int:
    root = code_root()
    shard, shards = (int(x) for x in SHARD.split("/"))
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"environment_shard{shard - 1}.json").write_text(json.dumps(environment(), indent=1))
    env = {**os.environ, "PYTHONPATH": str(root)}
    command = [
        sys.executable, "-m", "scripts.prevalence.run_half", "run", "--half", "A",
        "--shard", str(shard - 1), "--shards", str(shards),
        "--data", str(data_dir()), "--out", str(OUT),
    ]  # fmt: skip
    print(" ".join(command), flush=True)
    return subprocess.run(command, cwd=root, env=env, check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main())
