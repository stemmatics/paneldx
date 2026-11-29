"""Merge-rule re-check for protocol 3.30.6 and 3.30.7.

duplicate_entity_periods and entity_merge at every declared level, thirteen
development and calibration panels, seed 0. Prints one row per panel with the
verdict and the number of merge-shaped entities, then two counts. The merge
rule's own contribution at 0.5% and 1% is the number of fails with
merged_entities >= 2; fails with merged_entities 0 are the 1% rate tolerance.
"""

import json
import sys
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[4]  # the repository root
sys.path.insert(0, str(ROOT))

from paneldx import validate_key  # noqa: E402
from validation.harness.cases import load_panel  # noqa: E402
from validation.harness.corruptions import (  # noqa: E402
    duplicate_entity_periods,
    entity_merge,
    rng_for,
)

manifest = json.loads((ROOT / "validation/manifests/datasets.json").read_text())
protocol = json.loads((ROOT / "validation/protocol/protocol.json").read_text())
levels = {t["id"]: t["levels"] for t in protocol["corruption_tests"]}
data_dir = ROOT / manifest["download_directory"]
panels = [d for d in manifest["datasets"] if d["role"] in ("development", "calibration")]

fails_low = fails_merge = merge_n = 0
for d in panels:
    df, _ = load_panel(d, data_dir)
    key, t = list(d["entity_key"]), d["time_column"]
    k = key if len(key) > 1 else key[0]
    row = [f"{d['id']:20}"]
    for level in levels["duplicate_entity_periods"]:
        c = duplicate_entity_periods(
            df, key, t, level, rng_for(d["id"], "duplicate_entity_periods", level, 0)
        )
        r = validate_key(c.df, k, t)
        row.append(f"dup{level}:{r.status[:4]}({r.merged_entities})")
        if level <= 0.01 and r.status == "fail":
            fails_low += 1
    for level in levels["entity_merge"]:
        c = entity_merge(df, key, t, level, rng_for(d["id"], "entity_merge", level, 0))
        if not c.changed_anything:
            row.append(f"merge{level}:n/a")
            continue
        r = validate_key(c.df, k, t)
        row.append(f"merge{level}:{r.status[:4]}({r.merged_entities})")
        merge_n += 1
        if r.status == "fail":
            fails_merge += 1
    print(" ".join(row), flush=True)

print(f"\nduplicate_entity_periods at <= 1%: {fails_low} fails (expected 0)")
print(f"entity_merge: {fails_merge} of {merge_n} fail (expected all)")
