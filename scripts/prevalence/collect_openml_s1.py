"""Supplement S1 of the prevalence registry: declared-target panels from OpenML.

Applies validation/prevalence/criteria.md (sections 4 to 7, the amendments, and
S1) mechanically. Three stages, each re-runnable:

    # metadata, schema, downloads, the three counts and hashes; one JSON per dataset
    python -m scripts.prevalence.collect_openml_s1 examine --work <dir> --data <dir>
    # families, caps, entries, exclusions, split and training-data exclusions
    python -m scripts.prevalence.collect_openml_s1 assemble --work <dir>
    # the declared target of registry 1.0.0's OpenML and UCI candidates (S1.8)
    python -m scripts.prevalence.collect_openml_s1 targets

Never runs paneldx, and never prints, stores or computes anything from the
values of a column beyond what criteria section 1 allows: row and column
counts, distinct counts of the chosen entity and time columns, SHA-256, and the
hashed fingerprint of scripts/check_training_leakage.py.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq
import requests

from scripts import check_training_leakage as leak
from scripts.prevalence import assemble as assembly
from scripts.prevalence import rules

ROOT = Path(__file__).resolve().parents[2]
PREVALENCE = ROOT / "validation" / "prevalence"
API = "https://openml.org/api/v1/json"
UCI_API = "https://archive.ics.uci.edu/api/dataset"
MAX_DOWNLOAD = 200 * 1024**2
MAX_FILE = 2 * 1024**3
DOWNLOAD_CAP = 4 * 1024**3
MIN_ROWS, MIN_ENTITIES = 5_000, 50  # TrapPolicy.nonlinear_minimum_rows / _entities
SEEN = [
    "OpenML list entry (name, version, instance and feature counts)",
    "OpenML feature names, types and flags (is_target, is_row_identifier, is_ignore)",
    "OpenML dataset description (licence, description, tags, uploader)",
    "column names",
    "column dtypes",
    "row count",
    "column count",
    "distinct count of inferred entity column",
    "distinct count of inferred time column",
    "file sha256",
    "hashed fingerprint (column-set hash, bottom-64 row-hash sketch; values not viewed)",
]


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------


def get_json(url: str, tries: int = 2) -> Any:
    """GET with one retry of a transient failure (A15)."""
    for attempt in range(tries):
        try:
            response = requests.get(url, timeout=60)
            if response.status_code == 200:
                return response.json()
        except (requests.RequestException, ValueError):
            pass
        time.sleep(2 * (attempt + 1))
    return None


def content_length(url: str) -> int | None:
    try:
        response = requests.head(url, timeout=60, allow_redirects=True)
        value = response.headers.get("content-length")
        return int(value) if value else None
    except requests.RequestException:
        return None


def download(url: str, target: Path) -> str | None:
    """Stream a file to disk; its SHA-256, or None on failure."""
    target.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    try:
        with requests.get(url, timeout=300, stream=True) as response:
            response.raise_for_status()
            with target.open("wb") as handle:
                for chunk in response.iter_content(1 << 20):
                    handle.write(chunk)
                    digest.update(chunk)
    except requests.RequestException:
        target.unlink(missing_ok=True)
        return None
    return digest.hexdigest()


# --------------------------------------------------------------------------
# The S1 prefix (S1.1)
# --------------------------------------------------------------------------


def _quality(entry: dict, name: str) -> float | None:
    for item in entry.get("quality", []):
        if item.get("name") == name:
            return float(item["value"])
    return None


def examined_in_1_0_0() -> set[int]:
    """OpenML dids registry 1.0.0 examined: registered or excluded."""
    registered = json.loads((PREVALENCE / "candidates.json").read_text())["candidates"]
    excluded = assembly.load("excluded.json")["datasets"]
    return {
        int(x["id"].split("__")[1])
        for x in [*registered, *excluded]
        if x.get("source") == "openml" and x.get("supplement") is None
    }


def s1_prefix() -> tuple[list[dict], dict]:
    """Active datasets above 1.0.0's examined prefix with at least 5,000 rows."""
    listing = get_json(f"{API}/data/list/status/active/limit/10000/offset/0")
    if listing is None:
        raise SystemExit("OpenML listing unavailable")
    active = sorted(listing["data"]["dataset"], key=lambda d: int(d["did"]))
    boundary = max(examined_in_1_0_0())
    above = [d for d in active if int(d["did"]) > boundary]
    chosen = [d for d in above if (_quality(d, "NumberOfInstances") or 0) >= MIN_ROWS]
    record = {
        "api": f"{API}/data/list/status/active/limit/10000; data/{{did}}; data/features/{{did}}",
        "order": "did",
        "active": len(active),
        "boundary_did": boundary,
        "above_boundary": len(above),
        "examined_prefix": f"all {len(chosen)} active datasets above did {boundary} "
        f"listing NumberOfInstances >= {MIN_ROWS}",
    }
    return chosen, record


# --------------------------------------------------------------------------
# Examining one dataset
# --------------------------------------------------------------------------


def _flag(feature: dict, name: str) -> bool:
    return str(feature.get(name, "false")).lower() == "true"


def declared_target(description: dict, features: list[dict]) -> tuple[str | None, str]:
    """(target, basis) by S1.2 rule 1, or (None, exclusion reason)."""
    flagged = [f["name"] for f in features if _flag(f, "is_target")]
    if len(flagged) == 1:
        return flagged[0], "declared:is_target"
    if len(flagged) > 1:
        return None, "multiple_declared_targets"
    default = [t for t in str(description.get("default_target_attribute") or "").split(",") if t]
    if len(default) == 1:
        return default[0], "declared:default_target_attribute"
    return None, "multiple_declared_targets" if default else "no_declared_target"


def set_aside(description: dict, features: list[dict]) -> set[str]:
    """Columns the publisher flags as row identifier or ignore: never used."""
    names = {f["name"] for f in features if _flag(f, "is_row_identifier") or _flag(f, "is_ignore")}
    for key in ("row_id_attribute", "ignore_attribute"):
        value = description.get(key) or []
        names.update([value] if isinstance(value, str) else value)
    return names


def schema_decision(description: dict, features: list[dict]) -> dict:
    """Every S1.2 rule decidable from metadata and schema, in criteria order."""
    target, basis = declared_target(description, features)
    if target is None:
        return {"reason": basis}
    aside = set_aside(description, features)
    usable = [f for f in features if f["name"] not in aside]
    time_col, entity = rules.choose([(f["name"], f.get("data_type") == "date") for f in usable])
    if time_col is None:
        return {"reason": "no_time_column"}
    if entity is None:
        return {"reason": "no_entity_column"}
    types = {f["name"]: f.get("data_type") for f in usable}
    keys = {time_col["column"], entity["column"]}
    if target in keys:
        return {"reason": "target_is_key"}
    if types.get(target) != "numeric":
        return {"reason": "target_not_numeric"}
    numeric = [n for n, t in types.items() if t == "numeric" and n not in keys | {target}]
    if not numeric:
        return {"reason": "no_numeric_feature"}
    return {
        "reason": None,
        "target": {"column": target, "basis": basis},
        "time": time_col,
        "entity": entity,
        "set_aside": sorted(aside),
        "n_numeric_features": len(numeric),
    }


def metadata_text(description: dict) -> str:
    tags = description.get("tag") or []
    tags = [tags] if isinstance(tags, str) else tags
    return " ".join(
        [str(description.get("name", "")), str(description.get("description", "")), *map(str, tags)]
    )


def counts(path: Path, entity: str, time_col: str) -> tuple[dict, list[dict]]:
    """The three allowed counts, the column count, and the schema's dtypes."""
    table = pq.read_table(path, columns=[entity, time_col])
    frame = table.to_pandas()
    schema = pq.read_schema(path).empty_table().to_pandas()
    record = {
        "rows": int(table.num_rows),
        "columns": int(len(schema.columns)),
        "entities": int(frame[entity].nunique(dropna=True)),
        "periods": int(frame[time_col].nunique(dropna=True)),
    }
    dtypes = [{"name": str(c), "dtype": str(schema[c].dtype)} for c in schema.columns]
    return record, dtypes


def size_reason(record: dict) -> str | None:
    """Criterion 4.2, then S1.2 rule 5."""
    if record["entities"] < 20:
        return "too_few_entities"
    if record["periods"] < 4:
        return "too_few_periods"
    if record["rows"] < MIN_ROWS:
        return "too_few_rows_for_leakage"
    if record["entities"] < MIN_ENTITIES:
        return "too_few_entities_for_leakage"
    return None


# --------------------------------------------------------------------------
# Copies of registered, used or reserved data (S1.4)
# --------------------------------------------------------------------------

COPY_ROW_HASHES = 5  # shared sampled rows that make a file a copy


def _reason_for(path: Path) -> str:
    if path.parent.name == "prevalence":
        return "same_family_duplicate"
    if path.parent.name == "held_out_3":
        return "reserved_held_out_3"
    return "project_used"


def exclusion_indexes(tag: str = "S1") -> list[tuple[str, leak.ExclusionIndex]]:
    """One index per exclusion list, with this supplement and later ones left out."""
    indexes = []
    for path in leak.default_exclusion_files(ROOT):
        data = json.loads(path.read_text())
        index = leak.ExclusionIndex()
        for record in data.get("datasets", []):
            if assembly.earlier(record, tag):
                index.add_dataset(record)
        indexes.append((_reason_for(path), index))
    return indexes


def other_digests() -> dict[str, str]:
    """SHA-256 of the manifest's files and of the natural-experiments registry."""
    import re
    import subprocess

    found = {}
    manifest = json.loads((ROOT / "validation" / "manifests" / "datasets.json").read_text())
    for dataset in manifest["datasets"]:
        if dataset.get("sha256"):
            found[dataset["sha256"]] = "project_used"
    natural = subprocess.run(
        ["git", "-C", str(ROOT), "show", "5354931:validation/natural/cases.json"],
        capture_output=True, text=True, check=False,
    ).stdout  # fmt: skip
    for digest in re.findall(r"\b[0-9a-f]{64}\b", natural):
        found.setdefault(digest, "reserved_natural_experiments")
    return found


def copy_reason(fp: dict, hashes: set[str], context: dict) -> str | None:
    digests: dict[str, str] = context["digests"]
    if fp["sha256"] in digests:
        return digests[fp["sha256"]]
    indexes: list[tuple[str, leak.ExclusionIndex]] = context["indexes"]
    for reason, index in indexes:
        if fp["sha256"] in index.file_sha256:
            return reason
        if fp["n_columns"] >= 5 and fp["column_set_sha256"] in index.column_sets:
            return reason
        if len(hashes & index.row_hashes.keys()) >= COPY_ROW_HASHES:
            return reason
    return None


def fingerprint(path: Path) -> tuple[dict, set[str]]:
    """The exclusion record of a file, and all its row hashes, in one read."""
    import heapq

    columns, hashes = leak.table_fingerprint(path)
    record = {
        "name": path.name,
        "bytes": path.stat().st_size,
        "sha256": leak.sha256_file(path),
        "column_set_sha256": leak.column_set_hash(columns),
        "n_columns": len(columns),
        "row_hash_k": leak.SKETCH_SIZE,
        "row_hashes": heapq.nsmallest(leak.SKETCH_SIZE, hashes),
    }
    return record, hashes


# --------------------------------------------------------------------------
# Examining one dataset
# --------------------------------------------------------------------------


def _base(entry: dict, description: dict) -> dict:
    did = int(entry["did"])
    return {
        "did": did,
        "id": f"openml__{did}",
        "name": description.get("name", entry.get("name")),
        "version": {
            "version": str(description.get("version", entry.get("version"))),
            "upload_date": description.get("upload_date"),
            "md5_checksum": description.get("md5_checksum"),
        },
        "uploader": str(description.get("uploader") or entry.get("uploader") or "unknown"),
        "licence": rules.licence(description.get("licence"), "OpenML dataset description"),
        "family_id": f"openml:{description.get('name', entry.get('name'))}",
        "listing_rows": int(_quality(entry, "NumberOfInstances") or 0),
        "parquet_url": description.get("parquet_url"),
    }


def _metadata_reason(description: dict, features: list[dict]) -> tuple[str | None, dict]:
    text = metadata_text(description)
    if rules.synthetic(str(description.get("name", "")), text):
        return "synthetic", {}
    reserved = rules.reserved(str(description.get("name", "")), text)
    if reserved:
        return reserved, {}
    decision = schema_decision(description, features)
    return decision["reason"], decision


def _fetch_file(out: dict, data_root: Path, budget: dict) -> str | None:
    """Download the parquet file, or decide it is registered by URL."""
    url = out["parquet_url"]
    if not url:
        return "no_tabular_file"
    size = content_length(url)
    if size is not None and size >= MAX_FILE:
        return "too_large"
    with budget["lock"]:
        fits = size is not None and size < MAX_DOWNLOAD and budget["used"] + size <= DOWNLOAD_CAP
        if fits:
            budget["used"] += size
    if not fits:
        out["files"] = [{"name": Path(url).name, "bytes": size, "downloaded": False, "url": url}]
        out["flags"] = ["registered_by_url", "counts_not_verified"]
        return None
    target = data_root / out["id"] / f"openml_{out['did']}.parquet"
    digest = download(url, target)
    if digest is None:
        return "download_failed"
    out["files"] = [
        {
            "name": target.name, "bytes": target.stat().st_size, "sha256": digest,
            "downloaded": True, "local_path": _local_path(target, data_root),
            "url": url,
        }
    ]  # fmt: skip
    return None


def _local_path(target: Path, data_root: Path) -> str:
    """The path as registry 1.0.0 records it: from the checkout holding the data.

    Spelled out, not taken from data_root's parents: on Kaggle (S3.7) the data sits
    in /kaggle/working/s3_data, which has too few parents (S3.8).
    """
    return str(Path("tests/validation/data/prevalence") / target.relative_to(data_root))


def _measure(out: dict, decision: dict, data_root: Path, context: dict) -> str | None:
    """The allowed counts, criterion 4.2, S1.2 rule 5, and the copy check."""
    path = data_root / out["id"] / out["files"][0]["name"]
    try:
        record, dtypes = counts(path, decision["entity"]["column"], decision["time"]["column"])
    except (KeyError, ValueError, OSError):
        return "unreadable"
    out["counts"], out["columns"] = record, dtypes
    reason = size_reason(record)
    if reason:
        return reason
    fp, hashes = fingerprint(path)
    out["fingerprint"] = fp
    return copy_reason(fp, hashes, context)


def examine_one(entry: dict, data_root: Path, context: dict) -> dict:
    did = int(entry["did"])
    description = get_json(f"{API}/data/{did}")
    features = get_json(f"{API}/data/features/{did}")
    if description is None or features is None:
        return {
            "did": did,
            "id": f"openml__{did}",
            "name": entry.get("name"),
            "reason": "api_failed",
        }
    description = description["data_set_description"]
    out = _base(entry, description)
    out["domain_text"] = " ".join([str(out["name"]), *_tags(description)])
    reason, decision = _metadata_reason(description, features["data_features"]["feature"])
    out["decision"] = {k: v for k, v in decision.items() if k != "reason"}
    if reason is None:
        reason = _fetch_file(out, data_root, context["budget"])
    if reason is None and "counts_not_verified" not in out.get("flags", []):
        reason = _measure(out, decision, data_root, context)
    out["reason"] = reason
    out["examined_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    return out


def _tags(description: dict) -> list[str]:
    tags = description.get("tag") or []
    return [tags] if isinstance(tags, str) else [str(t) for t in tags]


def examine(work: Path, data_root: Path, workers: int) -> None:
    import threading

    work.mkdir(parents=True, exist_ok=True)
    chosen, record = s1_prefix()
    (work / "discovery.json").write_text(json.dumps(record, indent=1) + "\n")
    s1_dirs = {f"openml__{int(e['did'])}" for e in chosen}
    used = sum(p.stat().st_size for d in s1_dirs for p in (data_root / d).glob("*") if p.is_file())
    context = {
        "indexes": exclusion_indexes(),
        "digests": other_digests(),
        "budget": {"used": used, "lock": threading.Lock()},
    }
    todo = [e for e in chosen if not (work / f"{int(e['did'])}.json").exists()]
    print(f"S1 prefix {len(chosen)}; to examine {len(todo)}", flush=True)

    def one(entry: dict) -> None:
        result = examine_one(entry, data_root, context)
        (work / f"{result['did']}.json").write_text(json.dumps(result, indent=1) + "\n")

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for n, _ in enumerate(pool.map(one, todo), 1):
            if n % 50 == 0:
                print(f"examined {n}/{len(todo)}", flush=True)


# --------------------------------------------------------------------------
# Assembly (S1.4 to S1.9), through scripts/prevalence/assemble.py
# --------------------------------------------------------------------------


def entry(out: dict, rules_text: dict) -> dict:
    decision = out["decision"]
    flags = list(out.get("flags", []))
    if rules.licence(out["licence"]["name"], out["licence"]["source"])["unclear"]:
        flags.append("licence_unclear")
    return {
        "id": out["id"],
        "title": out["name"],
        "source_type": "research_archive",
        "source": "openml",
        "portal": "openml",
        "url": f"https://www.openml.org/d/{out['did']}",
        "api_ref": f"{API}/data/{out['did']}",
        "version": out["version"],
        "licence": rules.licence(out["licence"]["name"], out["licence"]["source"]),
        "domain": rules.domain(out["domain_text"], rules_text),
        "family_id": out["family_id"],
        "files": out["files"],
        "panel_file": out["files"][0]["name"],
        "entity_column": decision["entity"]["column"],
        "entity_column_basis": decision["entity"]["basis"],
        "time_column": decision["time"]["column"],
        "time_column_basis": decision["time"]["basis"],
        "target_column": decision["target"]["column"],
        "target_column_basis": decision["target"]["basis"],
        "set_aside_columns": decision["set_aside"],
        "counts": out.get("counts", {"rows": out["listing_rows"], "columns": None,
                                     "entities": None, "periods": None}),
        "columns": out.get("columns", [])[:60],
        "uploader": out["uploader"],
        "discovered_by": {"query": "OpenML data/list/status/active, did order (S1)",
                          "date": out["examined_at"][:10]},
        "flags": flags,
        "seen": SEEN,
        "supplement": "S1",
    }  # fmt: skip


def excluded_record(out: dict) -> dict:
    return {
        "id": out["id"],
        "title": out.get("name"),
        "source_type": "research_archive",
        "source": "openml",
        "url": f"https://www.openml.org/d/{out['did']}",
        "family_id": out.get("family_id"),
        "reason": out["reason"],
        "licence": (out.get("licence") or {}).get("name"),
        "supplement": "S1",
    }


def exclusion_entry(out: dict, role: str) -> dict:
    url = f"https://www.openml.org/d/{out['did']}"
    return {
        "id": out["id"],
        "family_id": out["family_id"],
        "role": role,
        "refs": [url, f"{API}/data/{out['did']}", str(out.get("parquet_url") or "")],
        "files": [out["fingerprint"]] if out.get("fingerprint") else [],
        "supplement": "S1",
    }


def spec() -> assembly.Spec:
    return assembly.Spec(
        tag="S1",
        discovery_key="openml_s1",
        total=150,
        per_owner=10,
        order=lambda o: o["did"],
        family_keys=lambda o: [o["family_id"]],
        entry=entry,
        excluded=excluded_record,
        exclusion=exclusion_entry,
    )


def assemble(work: Path, data_root: Path) -> None:
    print(json.dumps(assembly.run(spec(), work, data_root), indent=1))


# --------------------------------------------------------------------------
# Targets of registry 1.0.0's OpenML and UCI candidates (S1.8)
# --------------------------------------------------------------------------


def openml_target(candidate: dict) -> dict:
    did = int(candidate["id"].split("__")[1])
    description = get_json(f"{API}/data/{did}")
    features = get_json(f"{API}/data/features/{did}")
    if description is None or features is None:
        return {"reason": "api_failed"}
    return _target_rules(
        candidate,
        *declared_target(description["data_set_description"], features["data_features"]["feature"]),
        {f["name"]: f.get("data_type") for f in features["data_features"]["feature"]},
        set_aside(description["data_set_description"], features["data_features"]["feature"]),
    )


UCI_NUMERIC = {"Continuous", "Integer"}


def uci_target(candidate: dict) -> dict:
    data = get_json(f"{UCI_API}?id={candidate['id'].split('__')[1]}")
    if data is None:
        return {"reason": "api_failed"}
    variables = data["data"].get("variables") or []
    targets = [v["name"] for v in variables if v.get("role") == "Target"]
    target, basis = (targets[0], "declared:uci_role_target") if len(targets) == 1 else (
        None, "multiple_declared_targets" if targets else "no_declared_target")  # fmt: skip
    types = {
        v["name"]: ("numeric" if v.get("type") in UCI_NUMERIC else v.get("type")) for v in variables
    }
    aside = {v["name"] for v in variables if v.get("role") == "ID"}
    return _target_rules(candidate, target, basis, types, aside)


def _target_rules(candidate: dict, target, basis, types: dict, aside: set) -> dict:
    """S1.2 rules 1 to 4 for an already registered candidate (S1.8)."""
    if target is None:
        return {"reason": basis}
    keys = set(candidate["entity_column"] if isinstance(candidate["entity_column"], list)
               else [candidate["entity_column"]]) | {candidate["time_column"]}  # fmt: skip
    record = {
        "target_column": target,
        "target_column_basis": basis,
        "set_aside_columns": sorted(aside),
    }
    if target in keys:
        return record | {"reason": "target_is_key"}
    if types.get(target) != "numeric":
        return record | {"reason": "target_not_numeric"}
    numeric = [n for n, t in types.items() if t == "numeric" and n not in keys | aside | {target}]
    return record | {"reason": None if numeric else "no_numeric_feature"}


def targets() -> None:
    candidates = [c for c in assembly.load("candidates.json")["candidates"]
                  if c["source"] in ("openml", "uci") and c.get("supplement") is None]  # fmt: skip
    out = {}
    for candidate in candidates:
        decided = (
            openml_target(candidate) if candidate["source"] == "openml" else uci_target(candidate)
        )
        out[candidate["id"]] = decided | {"leakage_eligible": decided["reason"] is None}
    assembly.write("targets.json", {
        "purpose": "criteria.md S1.8: declared targets of registry 1.0.0's OpenML and UCI "
                   "candidates, by S1.2 rules 1 to 4 (metadata only); halves unchanged",
        "created": time.strftime("%Y-%m-%d"),
        "targets": out,
    })  # fmt: skip
    print(json.dumps({k: v["reason"] for k, v in out.items()}, indent=1))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("stage", choices=("examine", "assemble", "targets"))
    p.add_argument("--work", type=Path, default=None)
    p.add_argument(
        "--data", type=Path, default=ROOT / "tests" / "validation" / "data" / "prevalence"
    )
    p.add_argument("--workers", type=int, default=3)
    args = p.parse_args(argv)
    if args.stage == "examine":
        examine(args.work, args.data, args.workers)
    elif args.stage == "assemble":
        assemble(args.work, args.data)
    else:
        targets()
    return 0


if __name__ == "__main__":
    sys.exit(main())
