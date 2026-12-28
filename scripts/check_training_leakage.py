"""Refuse LLM training data that derives from a dataset excluded from training.

    python -m scripts.check_training_leakage check --jsonl train.jsonl
    python -m scripts.check_training_leakage check --files source1.csv source2.parquet
    python -m scripts.check_training_leakage fingerprint FILE [FILE ...]

`check` exits 1 when any training example or source file derives from an
excluded dataset or family, 0 when nothing does, and 2 on unusable input. It
reads every `validation/**/llm_training_exclusion.json` unless `--exclusion` is
given (repeatable). An example or file is caught by any of:

- **reference**: an excluded dataset id, family id, source reference (URL,
  Kaggle `owner/slug`, DOI, API ref) or SHA-256 appearing in any string;
- **file hash**: a source file whose SHA-256 is excluded;
- **column set**: a header (a delimited line, the keys of a record, a file's
  columns) whose normalised column-name set hashes to an excluded one;
- **row hash**: a row whose normalised cells hash to one of an excluded file's
  sketch. Cells are normalised and sorted before hashing, so renaming or
  reordering columns does not hide a copied row.

The row sketch is the 64 smallest row hashes of each file (a bottom-k sketch).
It survives row reordering and subsetting, and catches a copy holding a sizable
share of a file's rows with high probability; an excerpt of a few rows under
renamed columns can still slip through, which is why the reference and column
checks run beside it.

`fingerprint` prints, as JSON, the per-file record an exclusion list stores,
so every list is built with exactly the normalisation `check` applies.

Exclusion file schema (`paneldx-llm-training-exclusion/1`)::

    {"schema": "paneldx-llm-training-exclusion/1",
     "family_ids": ["..."],
     "datasets": [{"id": "...", "family_id": "...", "refs": ["..."],
                   "files": [{"name": "...", "sha256": "...",
                              "column_set_sha256": "...", "row_hashes": ["..."]}]}]}

Only `id` and `family_id` are required per dataset.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import heapq
import json
import math
import re
import sys
import unicodedata
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = "paneldx-llm-training-exclusion/1"
SKETCH_SIZE = 64
ROW_HASH_HEX = 16
# A row must carry this much to be hashed: below it, ordinary rows such as
# "1,2,3" would collide across unrelated files.
MIN_ROW_CELLS = 3
MIN_ROW_CHARS = 10
# Short ids or families would match ordinary words; they are still matched,
# but only as whole tokens.
DELIMITERS = (",", "\t", "|", ";")
INDEX_COLUMNS = re.compile(r"^(rownames|index|unnamed_\d*|)$")
TABULAR_SEPARATORS = {".csv": ",", ".tsv": "\t", ".tab": "\t"}


# --------------------------------------------------------------------------
# Normalisation and hashing
# --------------------------------------------------------------------------


def normalise_name(name: object) -> str:
    """Lower case, accents removed, non-alphanumeric runs to `_`."""
    text = unicodedata.normalize("NFKD", str(name))
    text = "".join(ch for ch in text if not unicodedata.combining(ch)).lower()
    return re.sub(r"[^a-z0-9]+", "_", text).strip("_")


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def kept_columns(names: Iterable[object]) -> list[str]:
    """Normalised names, without row-index columns that copies tend to drop."""
    return [n for n in (normalise_name(x) for x in names) if not INDEX_COLUMNS.match(n)]


def column_set_hash(names: Iterable[object]) -> str | None:
    """SHA-256 of the sorted, normalised column-name set; None below 3 names."""
    kept = sorted(set(kept_columns(names)))
    if len(kept) < MIN_ROW_CELLS:
        return None
    return _sha256_text("\n".join(kept))


def normalise_cell(value: object) -> str:
    """One canonical string per value: numbers by value, text case-folded."""
    if value is None:
        return ""
    text = str(value).strip().strip("\"'").strip()
    if not text or text.lower() in {"nan", "na", "null", "none", "nat"}:
        return ""
    try:
        number = float(text.replace(",", "")) if re.fullmatch(r"[-+0-9.,eE]+", text) else None
    except ValueError:
        number = None
    if number is not None and math.isfinite(number):
        if number.is_integer() and abs(number) < 1e15:
            return str(int(number))
        return format(number, ".10g")
    return re.sub(r"\s+", " ", text.lower())


def row_hash(cells: Iterable[object]) -> str | None:
    """Order-insensitive hash of a row's non-empty cells, or None if too thin."""
    kept = sorted(c for c in (normalise_cell(v) for v in cells) if c)
    if len(kept) < MIN_ROW_CELLS or sum(len(c) for c in kept) < MIN_ROW_CHARS:
        return None
    return _sha256_text("\x1f".join(kept))[:ROW_HASH_HEX]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


# --------------------------------------------------------------------------
# Reading tables
# --------------------------------------------------------------------------


def read_chunks(path: Path, chunksize: int = 200_000) -> Iterator[pd.DataFrame]:
    """The file as string frames, in chunks where the format allows it."""
    suffix = path.suffix.lower()
    if suffix == ".parquet":
        yield pd.read_parquet(path).astype(str)
    elif suffix in {".xlsx", ".xls"}:
        yield pd.read_excel(path, dtype=str, keep_default_na=False)
    elif suffix == ".json":
        yield pd.read_json(path, dtype=False).astype(str)
    else:
        sep = TABULAR_SEPARATORS.get(suffix)
        yield from pd.read_csv(
            path,
            sep=sep,
            engine="python" if sep is None else "c",
            dtype=str,
            keep_default_na=False,
            chunksize=chunksize,
            on_bad_lines="skip",
            encoding_errors="replace",
        )


MISSING = ["nan", "na", "null", "none", "nat"]


def normalise_column(values: pd.Series) -> pd.Series:
    """`normalise_cell` applied to a whole column at once; identical results, faster."""
    text = values.astype(str).str.strip().str.strip("\"'").str.strip()
    out = text.str.lower().str.replace(r"\s+", " ", regex=True)
    out[(text == "") | text.str.lower().isin(MISSING) | values.isna()] = ""
    numeric = text.str.fullmatch(r"[-+0-9.,eE]+").fillna(False).astype(bool)
    number = pd.to_numeric(text[numeric].str.replace(",", "", regex=False), errors="coerce")
    number = number[np.isfinite(number)]
    whole = (number == np.floor(number)) & (number.abs() < 1e15)
    out[number[whole].index] = number[whole].astype("int64").astype(str)
    out[number[~whole].index] = number[~whole].map(lambda x: format(x, ".10g"))
    return out


def _frame_row_hashes(frame: pd.DataFrame) -> Iterator[str]:
    keep = [c for c in frame.columns if not INDEX_COLUMNS.match(normalise_name(c))]
    if not keep:
        return
    cells = frame[keep].reset_index(drop=True)
    normalised = pd.concat(
        [normalise_column(cells.iloc[:, i]) for i in range(cells.shape[1])], axis=1
    )
    for row in normalised.to_numpy(dtype=object):
        kept = sorted(c for c in row if c)
        if len(kept) < MIN_ROW_CELLS or sum(len(c) for c in kept) < MIN_ROW_CHARS:
            continue
        yield _sha256_text("\x1f".join(kept))[:ROW_HASH_HEX]


def table_fingerprint(path: Path) -> tuple[list[str], set[str]]:
    """Column names and every row hash of a tabular file."""
    columns: list[str] = []
    hashes: set[str] = set()
    for frame in read_chunks(path):
        columns = columns or [str(c) for c in frame.columns]
        hashes.update(_frame_row_hashes(frame))
    return columns, hashes


def fingerprint(path: Path, k: int = SKETCH_SIZE) -> dict[str, Any]:
    """The record an exclusion list stores for one file."""
    columns, hashes = table_fingerprint(path)
    return {
        "name": path.name,
        "bytes": path.stat().st_size,
        "sha256": sha256_file(path),
        "column_set_sha256": column_set_hash(columns),
        "n_columns": len(columns),
        "row_hash_k": k,
        "row_hashes": heapq.nsmallest(k, hashes),
    }


# --------------------------------------------------------------------------
# The exclusion index
# --------------------------------------------------------------------------


@dataclass
class ExclusionIndex:
    """Everything `check` matches against, each mapped to the dataset it names."""

    file_sha256: dict[str, str] = field(default_factory=dict)
    column_sets: dict[str, str] = field(default_factory=dict)
    row_hashes: dict[str, str] = field(default_factory=dict)
    tokens: dict[str, str] = field(default_factory=dict)
    families: dict[str, str] = field(default_factory=dict)
    sources: list[str] = field(default_factory=list)

    def add_dataset(self, entry: dict[str, Any]) -> None:
        ident, family = str(entry["id"]), str(entry["family_id"])
        self.families[ident] = family
        label = f"{ident} (family {family})"
        for token in (ident, family, *entry.get("refs", [])):
            if token:
                self.tokens[str(token)] = label
        for record in entry.get("files", []):
            self._add_file(record, label)

    def _add_file(self, record: dict[str, Any], label: str) -> None:
        if record.get("sha256"):
            self.file_sha256[record["sha256"]] = label
            self.tokens[record["sha256"]] = label
        if record.get("column_set_sha256"):
            self.column_sets[record["column_set_sha256"]] = label
        for digest in record.get("row_hashes", []):
            self.row_hashes[digest] = label


def load_index(paths: Iterable[Path]) -> ExclusionIndex:
    index = ExclusionIndex()
    for path in paths:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if data.get("schema") != SCHEMA:
            raise ValueError(f"{path}: schema is {data.get('schema')!r}, expected {SCHEMA!r}")
        for entry in data.get("datasets", []):
            index.add_dataset(entry)
        for family in data.get("family_ids", []):
            index.tokens.setdefault(str(family), f"family {family}")
        index.sources.append(str(path))
    return index


def default_exclusion_files(root: Path = ROOT) -> list[Path]:
    return sorted((root / "validation").glob("**/llm_training_exclusion.json"))


# --------------------------------------------------------------------------
# Matching
# --------------------------------------------------------------------------


def _token_pattern(tokens: Iterable[str]) -> re.Pattern[str] | None:
    """One regex for every token; whole-token matching keeps short ids honest."""
    ordered = sorted({t for t in tokens if t}, key=len, reverse=True)
    if not ordered:
        return None
    body = "|".join(re.escape(t) for t in ordered)
    return re.compile(rf"(?<![A-Za-z0-9_])(?:{body})(?![A-Za-z0-9_])", re.IGNORECASE)


def _split_line(line: str) -> list[str]:
    """The cells of a delimited or markdown-table line, best delimiter first."""
    best: list[str] = []
    for delimiter in DELIMITERS:
        if delimiter not in line:
            continue
        cells = next(csv.reader([line], delimiter=delimiter), [])
        cells = [c.strip() for c in cells]
        if len([c for c in cells if c]) > len([c for c in best if c]):
            best = cells
    return best


@dataclass
class Matcher:
    """Finds excluded material in strings, records and files."""

    index: ExclusionIndex
    pattern: re.Pattern[str] | None = None

    def __post_init__(self) -> None:
        self.pattern = _token_pattern(self.index.tokens)
        self._lower = {k.lower(): v for k, v in self.index.tokens.items()}

    def in_text(self, text: str) -> Iterator[str]:
        if self.pattern is not None:
            for match in self.pattern.finditer(text):
                yield f"reference {match.group(0)!r} -> {self._lower[match.group(0).lower()]}"
        for line in text.splitlines():
            cells = _split_line(line)
            if len(cells) >= MIN_ROW_CELLS:
                yield from self.in_cells(cells)

    def in_cells(self, cells: Sequence[object]) -> Iterator[str]:
        header = column_set_hash(cells)
        if header in self.index.column_sets:
            yield f"column set -> {self.index.column_sets[header]}"
        digest = row_hash(cells)
        if digest in self.index.row_hashes:
            yield f"row hash {digest} -> {self.index.row_hashes[digest]}"

    def in_record(self, record: dict[str, Any]) -> Iterator[str]:
        header = column_set_hash(record.keys())
        if header in self.index.column_sets:
            yield f"record keys -> {self.index.column_sets[header]}"
        scalars = [v for v in record.values() if not isinstance(v, dict | list)]
        digest = row_hash(scalars)
        if digest in self.index.row_hashes:
            yield f"record row hash {digest} -> {self.index.row_hashes[digest]}"

    def in_value(self, value: Any) -> Iterator[str]:
        """Walk a parsed JSON value: strings, records and lists of cells."""
        if isinstance(value, str):
            yield from self.in_text(value)
        elif isinstance(value, dict):
            yield from self.in_record(value)
            for item in value.values():
                yield from self.in_value(item)
        elif isinstance(value, list):
            if len(value) >= MIN_ROW_CELLS and all(not isinstance(v, dict | list) for v in value):
                yield from self.in_cells(list(value))
            for item in value:
                yield from self.in_value(item)

    def in_file(self, path: Path) -> Iterator[str]:
        digest = sha256_file(path)
        if digest in self.index.file_sha256:
            yield f"file sha256 -> {self.index.file_sha256[digest]}"
        yield from self.in_text(path.name)
        columns, hashes = table_fingerprint(path)
        header = column_set_hash(columns)
        if header in self.index.column_sets:
            yield f"column set -> {self.index.column_sets[header]}"
        for row in sorted(hashes & self.index.row_hashes.keys()):
            yield f"row hash {row} -> {self.index.row_hashes[row]}"


def check_jsonl(matcher: Matcher, path: Path) -> list[str]:
    """Every hit in a training JSONL, one line per hit, prefixed by its line number."""
    hits: list[str] = []
    with path.open(encoding="utf-8") as handle:
        for number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                example = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path}:{number}: not JSON ({exc.msg})") from exc
            hits.extend(
                f"{path}:{number}: {hit}" for hit in dict.fromkeys(matcher.in_value(example))
            )
    return hits


def check_files(matcher: Matcher, paths: Iterable[Path]) -> list[str]:
    hits: list[str] = []
    for path in paths:
        hits.extend(f"{path}: {hit}" for hit in dict.fromkeys(matcher.in_file(path)))
    return hits


# --------------------------------------------------------------------------
# Command line
# --------------------------------------------------------------------------


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", help="exit 1 if training data derives from an exclusion")
    check.add_argument("--jsonl", type=Path, action="append", default=[])
    check.add_argument("--files", type=Path, nargs="+", default=[])
    check.add_argument("--files-from", type=Path, help="a text file listing source files")
    check.add_argument("--exclusion", type=Path, action="append", default=[])
    check.add_argument("--max-report", type=int, default=50)
    fp = sub.add_parser("fingerprint", help="print the exclusion record of each file")
    fp.add_argument("paths", type=Path, nargs="+")
    fp.add_argument("--k", type=int, default=SKETCH_SIZE)
    return parser


def _run_check(args: argparse.Namespace) -> int:
    files = list(args.files)
    if args.files_from:
        lines = args.files_from.read_text(encoding="utf-8").splitlines()
        files += [Path(line.strip()) for line in lines if line.strip()]
    if not args.jsonl and not files:
        print("nothing to check: give --jsonl and/or --files", file=sys.stderr)
        return 2
    exclusions = args.exclusion or default_exclusion_files()
    if not exclusions:
        print("no exclusion list found", file=sys.stderr)
        return 2
    matcher = Matcher(load_index(exclusions))
    hits = check_files(matcher, files)
    for path in args.jsonl:
        hits += check_jsonl(matcher, path)
    for hit in hits[: args.max_report]:
        print(f"LEAK {hit}")
    if len(hits) > args.max_report:
        print(f"... and {len(hits) - args.max_report} more")
    status = "LEAK" if hits else "clean"
    print(f"{status}: {len(hits)} hit(s) against {len(matcher.index.sources)} exclusion list(s)")
    return 1 if hits else 0


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "fingerprint":
            records = [fingerprint(path, args.k) for path in args.paths]
            print(json.dumps(records, indent=2))
            return 0
        return _run_check(args)
    except (OSError, ValueError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
