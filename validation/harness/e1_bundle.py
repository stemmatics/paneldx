"""The E1 input directory: which files it holds, their registered SHA-256s, and its check.

E1 (`validation/results/experiments/e1/plan.json`) reads six panels and their
second sources, and one code list for clusters. Every file's SHA-256 is already
registered in a committed file, and this module reads it from there, so neither
the bundle builder nor the runner can choose its own reference:

- produc, cigar and sumhes: ``validation/manifests/datasets.json``;
- the FRED, TBOT and PWT 5.6 extract files: the ``source.files`` records of
  ``real_source_anchor_final_rule/results.json`` (3.32.2);
- the three held_out_2 panels and the two official extracts:
  ``validation/results/held_out_2/plan.json`` (``bundle.files_sha256``);
- the World Bank country classification (clusters of countries): the raw-input
  record of wdi_population in the same plan.

The bundle has the layout the harness loaders expect, so one directory serves
as both their ``data_dir`` and (under ``real_source/``) their ``sources``.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUNDLE_FILE = "bundle.json"
FORMAT = "paneldx-e1-bundle"
SOURCES_DIR = "real_source"
WB_CLASSIFICATION = "wb_country_classification.json"
DEV_FILES = {"produc": "Produc.csv", "cigar": "Cigar.csv", "sumhes": "SumHes.csv"}
REAL_SOURCE_RESULTS = (
    ROOT / "validation/results/experiments/real_source_anchor_final_rule/results.json"
)
HELD_OUT_2_PLAN = ROOT / "validation/results/held_out_2/plan.json"
MANIFEST = ROOT / "validation/manifests/datasets.json"
# Not needed: the PWT .xls (its four-column extract is what the loader reads) and
# held_out_2's prepared.json (preparation notes, read by nothing in E1).
NOT_NEEDED = ("pwt56/pwt56_forweb.xls", "prepared.json")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _json(path: Path) -> dict:
    return dict(json.loads(Path(path).read_text(encoding="utf-8")))


def registered_files() -> dict[str, str]:
    """Bundle-relative path -> registered SHA-256, for every file E1 reads."""
    manifest = {d["id"]: d for d in _json(MANIFEST)["datasets"]}
    out = {DEV_FILES[p]: manifest[p]["sha256"] for p in DEV_FILES}
    for panel in _json(REAL_SOURCE_RESULTS)["panels"]:
        for name, sha in panel["source"]["files"].items():
            if name not in NOT_NEEDED:
                out[f"{SOURCES_DIR}/{name}"] = sha
    plan = _json(HELD_OUT_2_PLAN)
    for name, sha in plan["bundle"]["files_sha256"].items():
        if name not in NOT_NEEDED:
            out[name] = sha
    out[WB_CLASSIFICATION] = plan["panels"]["wdi_population"]["raw_inputs_sha256"][
        WB_CLASSIFICATION
    ]
    return dict(sorted(out.items()))


def verify_bundle(bundle: Path) -> dict:
    """Refuse a directory whose files differ from the registered SHA-256s or from bundle.json.

    Every registered file must be present with its registered hash, bundle.json
    must list exactly those files with the same hashes, and nothing else may be
    listed: a stray file (another split's panel, say) is refused, not ignored.
    """
    path = Path(bundle) / BUNDLE_FILE
    if not path.exists():
        raise SystemExit(f"{bundle} has no {BUNDLE_FILE}; build it with scripts.build_e1_bundle")
    record = _json(path)
    expected = registered_files()
    listed = record.get("files", {})
    problems = [f"{n} is listed but not registered for E1" for n in listed if n not in expected]
    for name, sha in expected.items():
        target = Path(bundle) / name
        if not target.exists():
            problems.append(f"{name} is missing")
        elif sha256_file(target) != sha:
            problems.append(f"{name} does not match its registered sha256")
        elif listed.get(name, {}).get("sha256") != sha:
            problems.append(f"{name} is not recorded in {BUNDLE_FILE} with its registered sha256")
    if record.get("format") != FORMAT:
        problems.append(f"{BUNDLE_FILE} is not an E1 bundle record")
    if problems:
        raise SystemExit("refusing this E1 bundle:\n  " + "\n  ".join(problems))
    return record
