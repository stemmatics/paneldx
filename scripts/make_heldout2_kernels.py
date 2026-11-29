"""Write one Kaggle kernel folder per shard of the locked final test (protocol 3.33.0).

    python -m scripts.make_heldout2_kernels --user <kaggle-user> \
        --code-dataset <user>/paneldx-code-<commit> --data-dataset <user>/paneldx-heldout2-bundle \
        --shards 4 --out <dir>

Each folder holds `run_shard.py` (the template in validation/kaggle/heldout2 with
its shard filled in) and `kernel-metadata.json`: private, no internet, no GPU, the
code and the data bundle as its only sources. Push each with
`kaggle kernels push -p <folder>`; download each job's
/kaggle/working/heldout2/shards/*.json.gz into one directory and run
`python -m validation.harness.locked_final --open-held-out-2 --merge --shards-dir <dir>`.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from validation.manifest import ROOT

TEMPLATE = ROOT / "validation" / "kaggle" / "heldout2" / "run_shard.py"


def kernel_metadata(user: str, shard: int, shards: int, code: str, data: str) -> dict:
    return {
        "id": f"{user}/paneldx-heldout2-shard-{shard}-of-{shards}",
        "title": f"paneldx heldout2 shard {shard} of {shards}",
        "code_file": "run_shard.py",
        "language": "python",
        "kernel_type": "script",
        "is_private": True,
        "enable_gpu": False,
        "enable_tpu": False,
        "enable_internet": False,
        "dataset_sources": [code, data],
        "competition_sources": [],
        "kernel_sources": [],
        "model_sources": [],
    }


def render(shard: int, shards: int, code: str, data: str, workers: int) -> str:
    text = TEMPLATE.read_text()
    for marker, value in (
        ("__SHARD__", f"{shard}/{shards}"),
        ("__CODE_DATASET__", code.split("/")[-1]),
        ("__DATA_DATASET__", data.split("/")[-1]),
        ("__WORKERS__", str(workers)),
    ):
        text = text.replace(marker, value)
    return text


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--user", required=True)
    parser.add_argument("--code-dataset", required=True, help="<user>/<slug> of the code zip")
    parser.add_argument("--data-dataset", required=True, help="<user>/<slug> of the bundle")
    parser.add_argument("--shards", type=int, default=4)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    for shard in range(1, args.shards + 1):
        folder = args.out / f"shard-{shard}-of-{args.shards}"
        folder.mkdir(parents=True, exist_ok=True)
        meta = kernel_metadata(args.user, shard, args.shards, args.code_dataset, args.data_dataset)
        (folder / "kernel-metadata.json").write_text(json.dumps(meta, indent=1) + "\n")
        script = render(shard, args.shards, args.code_dataset, args.data_dataset, args.workers)
        (folder / "run_shard.py").write_text(script)
        print(folder)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
