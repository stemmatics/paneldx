"""What an LLM training-data generator must refuse (protocol 3.34.0; 0.7 plan section 4).

Every generator of LLM training or prompt-tuning data (tasks J, R and S of the
0.7 plan) calls `refuse_datasets` on the manifest entries it is about to read
and `refuse_file` or `refuse_frame` on every file or frame it serialises. They
refuse:

- any dataset whose role is `held_out_3`, the 0.7.0 locked split;
- any dataset id or family named in an `llm_training_exclusion.json` under
  validation/ (held_out_3 writes validation/held_out_3/llm_training_exclusion.json);
- any file whose SHA-256 is listed there;
- any frame sharing rows with a listed file, by the row fingerprints below.

Row fingerprints survive column renames and reordering. The rule is the
prevalence registry's (scripts/check_training_leakage.py on
exp/prevalence-registry), copied exactly so either tool can check the other's
lists: every cell is read as a string, stripped (of whitespace, then quotes,
then whitespace); nan/na/null/none/nat and empty cells are dropped; a cell made
only of `[-+0-9.,eE]` that parses (commas removed) to a finite float is written
as an integer when integral and under 1e15, else with 10 significant digits;
any other cell is lower-cased with whitespace runs collapsed. Index-like
columns (rownames, index, unnamed_N) are dropped. A row with fewer than 3
non-empty cells, or under 10 characters in all, has no fingerprint; otherwise
its sorted cells are joined with U+001F, hashed with SHA-256 and cut to 16 hex
characters. A file is summarised by its 64 smallest fingerprints (a bottom-k
sketch), so a frame that reproduces many rows of a listed file shares some of
them with near certainty while the list stays small. Column sets are the
SHA-256 of the sorted, normalised names joined with newlines.

The exclusion file's schema is "paneldx-llm-training-exclusion/1".
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import pandas as pd

from validation.manifest import HELD_OUT_3_ROLES, ROOT, sha256_file

SCHEMA = "paneldx-llm-training-exclusion/1"
EXCLUSION_NAME = "llm_training_exclusion.json"
SKETCH_SIZE = 64
SEPARATOR = "\x1f"
NULLS = frozenset({"nan", "na", "null", "none", "nat"})
NUMERIC = re.compile(r"[-+0-9.,eE]+")
INDEX_NAME = re.compile(r"(rownames|index|unnamed_\d*|)")
MIN_CELLS = 3
MIN_LENGTH = 10


class TrainingLeak(SystemExit):
    """Raised when a generator is about to read data it must never train on."""


def _cell(value: Any) -> str:
    text = "" if value is None else str(value)
    text = text.strip().strip("\"'").strip()
    if not text or text.lower() in NULLS:
        return ""
    if NUMERIC.fullmatch(text):
        try:
            number = float(text.replace(",", ""))
        except ValueError:
            number = math.nan
        if math.isfinite(number):
            if number.is_integer() and abs(number) < 1e15:
                return str(int(number))
            return format(number, ".10g")
    return re.sub(r"\s+", " ", text.lower())


def _name(column: Any) -> str:
    text = unicodedata.normalize("NFKD", str(column))
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", "_", text).strip("_")


def _kept_columns(frame: pd.DataFrame) -> list[Any]:
    return [c for c in frame.columns if not INDEX_NAME.fullmatch(_name(c))]


def row_hash(cells: Iterable[Any]) -> str | None:
    """A row's fingerprint, or None for a row too thin to fingerprint."""
    kept = sorted(c for c in (_cell(v) for v in cells) if c)
    if len(kept) < MIN_CELLS or sum(map(len, kept)) < MIN_LENGTH:
        return None
    return hashlib.sha256(SEPARATOR.join(kept).encode()).hexdigest()[:16]


def row_hashes(frame: pd.DataFrame) -> set[str]:
    """Every row's fingerprint (cells read as strings; index-like columns dropped)."""
    view = frame[_kept_columns(frame)].astype(str)
    hashes = (row_hash(row) for row in view.itertuples(index=False, name=None))
    return {h for h in hashes if h is not None}


def sketch(frame: pd.DataFrame, size: int = SKETCH_SIZE) -> list[str]:
    """The `size` smallest row fingerprints: what an exclusion file records."""
    return sorted(row_hashes(frame))[:size]


def column_set_sha256(columns: Iterable[Any]) -> str | None:
    names = sorted({n for n in map(_name, columns) if not INDEX_NAME.fullmatch(n)})
    if len(names) < MIN_CELLS:
        return None
    return hashlib.sha256("\n".join(names).encode()).hexdigest()


def fingerprint(path: Path) -> dict[str, Any]:
    """One file's entry for an exclusion file (read with every cell as a string)."""
    frame = pd.read_csv(path, dtype=str, keep_default_na=False)
    return {
        "name": Path(path).name,
        "sha256": sha256_file(Path(path)),
        "column_set_sha256": column_set_sha256(frame.columns),
        "row_hashes": sketch(frame),
    }


def exclusion_files(root: Path = ROOT / "validation") -> list[Path]:
    return sorted(root.rglob(EXCLUSION_NAME))


def load_exclusions(paths: Iterable[Path] | None = None) -> dict[str, set[str]]:
    """Merge every exclusion file into sets of ids, families, digests and row hashes."""
    merged: dict[str, set[str]] = {"ids": set(), "families": set(), "sha256": set(), "rows": set()}
    for path in exclusion_files() if paths is None else paths:
        data = json.loads(Path(path).read_text())
        if data.get("schema") != SCHEMA:
            raise ValueError(f"{path}: schema must be {SCHEMA!r}, got {data.get('schema')!r}")
        merged["families"].update(data.get("family_ids", []))
        for dataset in data.get("datasets", []):
            merged["ids"].add(dataset["id"])
            merged["families"].add(dataset["family_id"])
            for item in dataset.get("files", []):
                if "sha256" in item:
                    merged["sha256"].add(item["sha256"])
                merged["rows"].update(item.get("row_hashes", []))
    return merged


def refuse_datasets(
    datasets: Iterable[dict], exclusions: dict[str, set[str]] | None = None
) -> None:
    """Refuse manifest entries a training-data generator must not read."""
    found = load_exclusions() if exclusions is None else exclusions
    bad = sorted(
        d["id"]
        for d in datasets
        if d.get("role") in HELD_OUT_3_ROLES
        or d.get("id") in found["ids"]
        or d.get("family_id") in found["families"]
        or d.get("sha256") in found["sha256"]
    )
    if bad:
        raise TrainingLeak(
            f"refusing to generate LLM training data from {', '.join(bad)}: "
            "held_out_3 or listed in an llm_training_exclusion.json (protocol 3.34.0)."
        )


def refuse_file(path: Path, exclusions: dict[str, set[str]] | None = None) -> None:
    """Refuse a file listed by its bytes."""
    found = load_exclusions() if exclusions is None else exclusions
    if sha256_file(Path(path)) in found["sha256"]:
        raise TrainingLeak(
            f"refusing to generate LLM training data from {Path(path).name}: its bytes are "
            "listed in an llm_training_exclusion.json (protocol 3.34.0)."
        )


def refuse_frame(frame: pd.DataFrame, exclusions: dict[str, set[str]] | None = None) -> None:
    """Refuse a frame that shares any fingerprinted row with a listed file."""
    found = load_exclusions() if exclusions is None else exclusions
    shared = row_hashes(frame) & found["rows"]
    if shared:
        raise TrainingLeak(
            f"refusing to generate LLM training data from this frame: {len(shared)} of its rows "
            "match rows of a file listed in an llm_training_exclusion.json (protocol 3.34.0)."
        )
