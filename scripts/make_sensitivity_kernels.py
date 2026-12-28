"""Write one Kaggle kernel folder per shard of the threshold sensitivity study.

    python -m scripts.make_sensitivity_kernels --user <kaggle-user> \
        --code-dataset <user>/paneldx-code-<commit> \
        --data-dataset <user>/paneldx-sensitivity-bundle --shards 15 --out <dir>

Each folder holds `run_shard.py` (the template in validation/kaggle/sensitivity
with its shard filled in) and `kernel-metadata.json` (the template beside it):
private, no internet, no GPU, the code and the data bundle as its only sources.
Push each with `kaggle kernels push -p <folder>`; download each job's
/kaggle/working/sensitivity/shards/*.json.gz into one directory and run
`python -m validation.harness.sensitivity --merge --shards-dir <dir> --out <dir>`.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from validation.manifest import ROOT

FOLDER = ROOT / "validation" / "kaggle" / "sensitivity"
MARKERS = (
    "__USER__",
    "__K__",
    "__N__",
    "__SHARD__",
    "__CODE_DATASET__",
    "__DATA_DATASET__",
    "__WORKERS__",
)


def fill(text: str, values: dict[str, str]) -> str:
    for marker, value in values.items():
        text = text.replace(marker, value)
    left = sorted(m for m in MARKERS if m in text)
    if left:
        raise ValueError(f"template markers left unfilled: {left}")
    return text


def markers(user: str, shard: int, shards: int, code: str, data: str, workers: int) -> dict:
    return {
        "__USER__": user,
        "__K__": str(shard),
        "__N__": str(shards),
        "__SHARD__": f"{shard}/{shards}",
        "__CODE_DATASET__": code.split("/")[-1],
        "__DATA_DATASET__": data.split("/")[-1],
        "__WORKERS__": str(workers),
    }


def write_kernel(folder: Path, values: dict[str, str]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    meta = json.loads(fill((FOLDER / "kernel-metadata.json").read_text(), values))
    (folder / "kernel-metadata.json").write_text(json.dumps(meta, indent=1) + "\n")
    (folder / "run_shard.py").write_text(fill((FOLDER / "run_shard.py").read_text(), values))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--user", required=True)
    parser.add_argument("--code-dataset", required=True, help="<user>/<slug> of the code zip")
    parser.add_argument("--data-dataset", required=True, help="<user>/<slug> of the bundle")
    parser.add_argument("--shards", type=int, default=15)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    for shard in range(1, args.shards + 1):
        folder = args.out / f"shard-{shard}-of-{args.shards}"
        values = markers(
            args.user, shard, args.shards, args.code_dataset, args.data_dataset, args.workers
        )
        write_kernel(folder, values)
        print(folder)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
