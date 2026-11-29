"""Gate re-check for protocol 3.30.2, on the thirteen development/calibration panels.

Clean key: must never read no_linkage_information. Within-period shuffle (the
harness's own corruption, seed 0): must read warn / no_linkage_information on
every panel where the linkage measurement is reached. Prints one row per panel
and the two counts. Nothing here is a threshold.
"""

import json
import sys
import time
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[4]  # the repository root
sys.path.insert(0, str(ROOT))

from paneldx import validate_key  # noqa: E402
from validation.harness.cases import load_panel  # noqa: E402
from validation.harness.corruptions import rng_for, within_period_shuffle  # noqa: E402

manifest = json.loads((ROOT / "validation/manifests/datasets.json").read_text())
data_dir = ROOT / manifest["download_directory"]
panels = [d for d in manifest["datasets"] if d["role"] in ("development", "calibration")]

print(f"{'panel':22} | {'clean':38} | shuffled")
clean_false_claims = shuffled_caught = shuffled_measured = 0
for d in panels:
    df, _ = load_panel(d, data_dir)
    key, t = list(d["entity_key"]), d["time_column"]
    t0 = time.time()
    clean = validate_key(df, key if len(key) > 1 else key[0], t)
    rng = rng_for(d["id"], "within_period_shuffle", 1.0, 0)
    broken = within_period_shuffle(df, key, t, 1.0, rng)
    shuf = validate_key(broken.df, key if len(key) > 1 else key[0], t)
    c, s = clean.linkage, shuf.linkage

    def cell(r, L):
        share = f"{L.share:.2f}" if L.measured else "n/a"
        p = f"{L.p:.3f}" if L.measured else "n/a"
        return f"{r.status}/{r.reason} share {share} p {p}"

    print(f"{d['id']:22} | {cell(clean, c):38} | {cell(shuf, s)}   ({time.time() - t0:.0f}s)")
    clean_false_claims += clean.reason == "no_linkage_information"
    if s.measured:
        shuffled_measured += 1
        shuffled_caught += shuf.reason == "no_linkage_information"
print()
print(f"clean panels claiming no linkage: {clean_false_claims} of {len(panels)}  (gate: 0)")
print(f"shuffled panels caught: {shuffled_caught} of {shuffled_measured} that reach measurement")
