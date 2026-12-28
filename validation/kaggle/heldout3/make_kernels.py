"""Write one Kaggle kernel folder per shard of the held_out_3 run (protocol 3.35.1).

    python -m validation.kaggle.heldout3.make_kernels --user <kaggle-user> \
        --code-dataset <user>/paneldx-code-<commit> \
        --data-dataset <user>/paneldx-heldout3-bundle --shards 20 --out <dir>

Each folder holds `run_shard.py` (validation/kaggle/heldout3/run_shard.py with its
shard filled in) and `kernel-metadata.json`: private, no internet, no GPU, the
code and the bundle as its only sources. Push each with
`kaggle kernels push -p <folder>`; Kaggle runs at most five at a time.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from scripts.make_heldout2_kernels import kernel_metadata
from validation.manifest import ROOT

TEMPLATE = ROOT / "validation" / "kaggle" / "heldout3" / "run_shard.py"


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
    parser.add_argument("--code-dataset", required=True)
    parser.add_argument("--data-dataset", required=True)
    parser.add_argument("--shards", type=int, default=20)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    for shard in range(1, args.shards + 1):
        folder = args.out / f"shard-{shard}-of-{args.shards}"
        folder.mkdir(parents=True, exist_ok=True)
        meta = kernel_metadata(args.user, shard, args.shards, args.code_dataset, args.data_dataset)
        meta["id"] = f"{args.user}/paneldx-heldout3-r2-shard-{shard}-of-{args.shards}"
        meta["title"] = f"paneldx heldout3 r2 shard {shard} of {args.shards}"
        (folder / "kernel-metadata.json").write_text(json.dumps(meta, indent=1) + "\n")
        text = render(shard, args.shards, args.code_dataset, args.data_dataset, args.workers)
        (folder / "run_shard.py").write_text(text)
        print(folder)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
