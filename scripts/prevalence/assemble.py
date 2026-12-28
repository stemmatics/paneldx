"""Assembling a supplement into the prevalence registry (criteria S1.4 to S1.9, S2.4, S2.5).

A supplement's collector writes one outcome record per dataset examined. This
module turns them into registry entries, exclusion records, the supplement's
half of the split and its training-data exclusions, in processing order
(A10). Assembling a supplement again replaces its previous assembly; earlier
supplements and registry 1.0.0 are never changed.
"""

from __future__ import annotations

import gzip
import json
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from scripts.prevalence import rules

PREVALENCE = Path(__file__).resolve().parents[2] / "validation" / "prevalence"
SUPPLEMENTS = ("S1", "S2", "S3", "S4")
RESERVE_REASONS = ("same_family_duplicate", "quota_reached")


@dataclass
class Spec:
    """What differs between supplements."""

    tag: str
    discovery_key: str
    total: int
    per_owner: int
    order: Callable[[dict], Any]
    family_keys: Callable[[dict], list[str]]
    entry: Callable[[dict, dict], dict]
    excluded: Callable[[dict], dict]
    exclusion: Callable[[dict, str], dict]
    version: str = "1.1.0"
    owners_before: Callable[[], Counter] | None = None  # an owner cap across supplements (S3.3)
    keep: Callable[[list[dict]], list[dict]] | None = None  # outcomes assembly may use (S3.4)


def load(name: str) -> dict:
    """A registry file; `excluded.json` is stored gzipped because of its size."""
    packed = PREVALENCE / f"{name}.gz"
    text = gzip.decompress(packed.read_bytes()) if packed.exists() else None
    data: dict = json.loads(text or (PREVALENCE / name).read_bytes())
    return data


def write(name: str, data: dict) -> None:
    text = json.dumps(data, indent=1, ensure_ascii=False) + "\n"
    packed = PREVALENCE / f"{name}.gz"
    if packed.exists():
        packed.write_bytes(gzip.compress(text.encode(), mtime=0))
    else:
        (PREVALENCE / name).write_text(text)


def earlier(item: dict, tag: str) -> bool:
    """Registry 1.0.0, or a supplement assembled before `tag`."""
    supplement = item.get("supplement")
    return supplement is None or SUPPLEMENTS.index(supplement) < SUPPLEMENTS.index(tag)


def without(items: list[dict], tag: str) -> list[dict]:
    return [x for x in items if x.get("supplement") != tag]


def existing_families(tag: str) -> set[str]:
    old = [*load("candidates.json")["candidates"], *load("excluded.json")["datasets"]]
    return {x["family_id"] for x in old if x.get("family_id") and earlier(x, tag)}


COPY_ROW_HASHES = 5


def earlier_fingerprints(tag: str) -> list[dict]:
    """File fingerprints of registry 1.0.0 and earlier supplements (prevalence list)."""
    data = load("llm_training_exclusion.json")
    return [f for d in data["datasets"] if earlier(d, tag) for f in d.get("files", [])]


def copies(fp: dict | None, earlier_fps: list[dict]) -> bool:
    """The copy rule of S1.4, on stored fingerprints: digest, column set, shared rows."""
    if not fp:
        return False
    rows = set(fp.get("row_hashes", []))
    for other in earlier_fps:
        if fp["sha256"] == other.get("sha256"):
            return True
        if fp["n_columns"] >= 5 and fp["column_set_sha256"] == other.get("column_set_sha256"):
            return True
        if len(rows & set(other.get("row_hashes", []))) >= COPY_ROW_HASHES:
            return True
    return False


def decide(outcomes: list[dict], families: set[str], spec: Spec) -> None:
    """Copies, families, then caps, in processing order: sets each eligible outcome's reason.

    An owner cap applies only where the source names the owner: OpenML's API names
    no uploader (criteria S1.10).
    """
    seen: set[str] = set()
    per_owner: Counter = spec.owners_before() if spec.owners_before else Counter()
    earlier_fps = earlier_fingerprints(spec.tag)
    registered = 0
    for out in sorted(outcomes, key=spec.order):
        if out["reason"] is not None:
            continue
        keys = spec.family_keys(out)
        if copies(out.get("fingerprint"), earlier_fps) or any(
            k in families or k in seen for k in keys
        ):
            out["reason"] = "same_family_duplicate"
            continue
        seen.update(keys)
        owner = out.get("uploader", "unknown")
        capped = owner != "unknown" and per_owner[owner] >= spec.per_owner
        if registered >= spec.total or capped:
            out["reason"] = "quota_reached"
            continue
        per_owner[owner] += 1
        registered += 1
        out["reason"] = "registered"


def summarise(registered: list[dict], outcomes: list[dict]) -> dict:
    return {
        "registered": len(registered),
        "by_domain": dict(Counter(e["domain"] for e in registered)),
        "licence_unclear": sum(e["licence"]["unclear"] for e in registered),
        "registered_by_url": sum("registered_by_url" in e["flags"] for e in registered),
        "outcomes": dict(Counter(o["reason"] for o in outcomes)),
    }


def write_registry(
    spec: Spec, registered: list[dict], outcomes: list[dict], discovery: dict
) -> None:
    candidates = load("candidates.json")
    candidates["candidates"] = without(candidates["candidates"], spec.tag) + registered
    candidates["registry_version"] = spec.version
    candidates["discovery"]["sources"][spec.discovery_key] = discovery | {
        "n_examined": len(outcomes),
        "n_registered": len(registered),
        "criteria": f"criteria.md, supplement {spec.tag}",
    }
    candidates["summary"][f"supplement_{spec.tag}"] = summarise(registered, outcomes)
    write("candidates.json", candidates)

    excluded = load("excluded.json")
    records = [spec.excluded(o) for o in outcomes if o["reason"] != "registered"]
    excluded["datasets"] = without(excluded["datasets"], spec.tag) + records
    excluded["summary"][f"supplement_{spec.tag}"] = {"excluded": len(records)}
    write("excluded.json", excluded)


def write_split(spec: Spec, registered: list[dict]) -> dict[str, str]:
    split = load("split.json")
    strata: dict[str, list[str]] = defaultdict(list)
    for e in registered:
        strata[f"{spec.tag}:{e['source_type']}|{e['domain']}"].append(e["id"])
    halves = rules.split(dict(strata), split["seed"])
    prefix = f"{spec.tag}:"
    split["strata"] = {k: v for k, v in split["strata"].items() if not k.startswith(prefix)}
    for stratum, ids in strata.items():
        split["strata"][stratum] = {
            "n": len(ids),
            "A": sum(halves[i] == "A" for i in ids),
            "B": sum(halves[i] == "B" for i in ids),
        }
    kept = {
        c["id"] for c in load("candidates.json")["candidates"] if c.get("supplement") != spec.tag
    }
    split["assignments"] = {k: v for k, v in split["assignments"].items() if k in kept} | halves
    split["counts"] = {h: sum(v == h for v in split["assignments"].values()) for h in ("A", "B")}
    split.setdefault("supplements", {})[spec.tag] = {
        "rule": f"plan_draft.md 2.2 applied to {spec.tag} alone; "
        f"strata '{spec.tag}:<source_type>|<domain>'",
        "counts": {h: sum(v == h for v in halves.values()) for h in ("A", "B")},
    }
    write("split.json", split)
    return halves


def write_exclusions(spec: Spec, outcomes: list[dict]) -> None:
    data = load("llm_training_exclusion.json")
    entries = [
        spec.exclusion(o, "registered" if o["reason"] == "registered" else "reserve")
        for o in outcomes
        if o["reason"] == "registered" or (o["reason"] in RESERVE_REASONS and o.get("fingerprint"))
    ]
    data["datasets"] = without(data["datasets"], spec.tag) + entries
    data["family_ids"] = sorted(set(data["family_ids"]) | {e["family_id"] for e in entries})
    write("llm_training_exclusion.json", data)


def delete_unregistered(outcomes: list[dict], data_root: Path) -> int:
    """A12: files of datasets neither registered nor kept as reserves are deleted."""
    removed = 0
    for out in outcomes:
        folder = data_root / out["id"]
        if out["reason"] in ("registered", *RESERVE_REASONS) or not folder.exists():
            continue
        for path in sorted(folder.rglob("*"), reverse=True):
            if path.is_file():
                path.unlink()
                removed += 1
            else:
                path.rmdir()
        folder.rmdir()
    return removed


def run(spec: Spec, work: Path, data_root: Path) -> dict:
    records = [json.loads(p.read_text()) for p in sorted(work.glob("*.json"))]
    outcomes = [o for o in records if isinstance(o, dict) and "reason" in o]
    if spec.keep:
        outcomes = spec.keep(outcomes)
    discovery = (
        json.loads((work / "discovery.json").read_text())
        if (work / "discovery.json").exists()
        else {}
    )
    decide(outcomes, existing_families(spec.tag), spec)
    domain_rules = load("candidates.json")["domain_rules"]
    registered = [spec.entry(o, domain_rules) for o in sorted(outcomes, key=spec.order)
                  if o["reason"] == "registered"]  # fmt: skip
    write_registry(spec, registered, outcomes, discovery)
    halves = write_split(spec, registered)
    write_exclusions(spec, outcomes)
    removed = delete_unregistered(outcomes, data_root)
    return summarise(registered, outcomes) | {
        "halves": {h: sum(v == h for v in halves.values()) for h in ("A", "B")},
        "files_deleted": removed,
    }
