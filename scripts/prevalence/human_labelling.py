"""Human reference labels for prevalence half A: the blind packet, and its scoring.

    python -m scripts.prevalence.human_labelling build --data <half-A panels> --out <dir>
    python -m scripts.prevalence.human_labelling periods --data <half-A panels>
    python -m scripts.prevalence.human_labelling score --packet <dir> \\
        --labeller 1=<returned file> --labeller 2=<returned file> \\
        [--labeller 1=<second csv> ...] [--consensus <adjudicated file>] --out <dir>

Amendment A2 (validation/prevalence/deviations_A.md) fixes the design
before any human label exists. `build` writes one packet per labeller and a
coordinator folder that is never sent:

- Rows are the verdict-free rows of verification/queue.csv, with the same
  information the AI reviewers of deviation D1 had (documentation links,
  column notes, five IDs with their first and last period and number of
  periods). The periods are put in time order here. D1 took the minimum and
  maximum of the raw column, which for dates stored as text such as
  "06/14/1982" is alphabetical order, not time order.
- No verdict, no AI label, no queue position. Rows get new IDs (K001..,
  L01..) and a new order (seed 20261212). The order spreads every verdict
  stratum evenly, so the labelled rows of any complete block of 20 are a
  stratified random subsample of the queue. The labellers never see the
  strata.
- The coordinator folder maps row IDs back to queue positions and records the
  SHA-256 of every input and output.

`score` reads the returned sheets (xlsx or csv) and reports, as A2 fixes:
agreement between the two labellers before any discussion, agreement of each
labeller and of the consensus with the AI labels, and the corrected
prevalence under the consensus labels with the frozen estimator and A1's
supplementary analyses. Without --consensus it writes the disagreement sheet
the labellers adjudicate.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import shutil
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from scripts.prevalence import amendment_a1, run_half
from scripts.prevalence.verification import (
    CODED,
    KEY_LABELS,
    LEAK_LABELS,
    agreement,
    stratum_shares,
    wilson,
)

ROOT = Path(__file__).resolve().parents[2]
RUN = ROOT / "validation" / "results" / "prevalence" / "half_a" / "v0.7.0"
VERIFICATION = RUN / "verification"
INSTRUCTIONS = ROOT / "validation" / "prevalence" / "human_labelling_instructions.md"
COORDINATOR = ROOT / "validation" / "prevalence" / "human_labelling_coordinator.md"
SEED = 20261212
BLOCK = 20
LABELLERS = ("1", "2")
LOOKUP = ("yes", "no")

KEY_FIELDS = [
    "row_id", "block", "title", "url", "publisher_api", "file_in_dataset",
    "id_column", "time_column", "periods_note",
    "id_1", "id_2", "id_3", "id_4", "id_5",
    "label", "evidence", "sources_checked", "ids_lookup_possible", "minutes", "notes",
]  # fmt: skip
LEAK_FIELDS = [
    "row_id", "block", "title", "url", "publisher_api", "file_in_dataset",
    "id_column", "time_column", "target", "columns_to_read",
    "label", "evidence", "sources_checked", "minutes", "notes",
]  # fmt: skip
ANSWER_FIELDS = ("label", "evidence", "sources_checked", "ids_lookup_possible", "minutes", "notes")


# --------------------------------------------------------------------------
# Periods in time order
# --------------------------------------------------------------------------

_MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
_YEAR = re.compile(r"^(\d{4})$")
_QUARTER = re.compile(r"^(\d{4})\s*[-/ ]*\s*q([1-4])$", re.I)
_MONTH_NAME = re.compile(
    r"^(\d{4})\s*[-/ ]*\s*(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?$", re.I
)
_TWO_PARTS = re.compile(r"^(\d{4})\s*[-/]\s*(\d{2}|\d{4})$")


def _second_year(first: int, second: str) -> int:
    """'2015-16' -> 2016, '1999-02' -> 2002, '2015/2016' -> 2016."""
    if len(second) == 4:
        return int(second)
    year = first // 100 * 100 + int(second)
    return year + 100 if year < first else year


def period_numbers(distinct: pd.Series) -> tuple[dict[str, float], list[str]]:
    """Text periods on one scale, year * 100 + month, and the kinds found.

    A whole year counts as month 0, a quarter as its last month, a span
    ('2016/17', '2001-03') as month 13 of its first year, a numbered month
    ('2002-04') as that month. Spans and numbered months are told apart by the
    column: the two-part values are spans only if all of them span the same
    positive number of years.
    """
    two = {v: _TWO_PARTS.match(v) for v in distinct}
    pairs = [(int(m[1]), m[2]) for m in two.values() if m]
    widths = {_second_year(a, b) - a for a, b in pairs}
    spans = len(widths) == 1 and min(widths) >= 1  # one width: spans ('2001-03', '2015-16')
    out: dict[str, float] = {}
    kinds: set[str] = set()
    for v in distinct:
        found = _one_period(v, two[v], spans)
        if found is not None:
            out[v] = found[0]
            kinds.add(found[1])
    return out, sorted(kinds)


def _one_period(value: str, two: re.Match | None, spans: bool) -> tuple[float, str] | None:
    """One text period on the year * 100 + month scale, and its kind; None if unread."""
    if m := _YEAR.match(value):
        return int(m[1]) * 100, "year"
    if m := _QUARTER.match(value):
        return int(m[1]) * 100 + 3 * int(m[2]), "quarter"
    if m := _MONTH_NAME.match(value):
        return int(m[1]) * 100 + _MONTHS.index(m[2].lower()) + 1, "month"
    if two is None:
        return None
    if spans:
        return int(two[1]) * 100 + 13, "year span"
    if len(two[2]) == 2 and 1 <= int(two[2]) <= 12:
        return int(two[1]) * 100 + int(two[2]), "month"
    return None


_DATE_FORMATS = (
    "%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%Y/%m/%d", "%m/%d/%Y", "%d/%m/%Y", "%m-%d-%Y",
    "%d-%m-%Y", "%m/%d/%Y %H:%M", "%m/%d/%Y %I:%M:%S %p", "%B %d %Y", "%b-%y", "%b %Y",
    "%B %Y", "%Y%m%d", "%d.%m.%Y",
)  # fmt: skip
PARSED_SHARE = 0.95


def time_order(values: pd.Series) -> tuple[pd.Series, str]:
    """A sortable key per value, and how the order was established.

    Numbers and typed dates keep their order. Text is read with the first rule
    that fits at least 95% of the distinct values: years, quarters, month names
    and spans on one scale (``period_numbers``), then one explicit date format,
    then pandas' mixed parser. Text that fits none keeps its alphabetical order, and the note says
    so. Values no rule reads get no key and are left out of first and last.
    """
    if pd.api.types.is_numeric_dtype(values) or pd.api.types.is_datetime64_any_dtype(values):
        return values, "time column is typed; periods in its own order"
    text = values.astype(object).map(lambda v: None if pd.isna(v) else str(v).strip())
    distinct = pd.Series(text.dropna().unique(), dtype=object)
    if distinct.empty:
        return text, "time column is empty"
    numbers, kinds = period_numbers(distinct)
    if len(numbers) >= PARSED_SHARE * len(distinct):
        keys = text.map(numbers).astype(float)
        return keys, f"time column is text ({', '.join(kinds)}); periods put in time order"
    for fmt in _DATE_FORMATS:
        parsed = pd.to_datetime(distinct, format=fmt, errors="coerce")
        if parsed.notna().mean() >= PARSED_SHARE:
            note = f"time column is text (dates, {fmt}); periods put in time order"
            if fmt in ("%m/%d/%Y", "%m-%d-%Y") and _day_first_too(distinct, fmt):
                note += "; month and day could be either way round, month first assumed"
            return text.map(dict(zip(distinct, parsed, strict=True))), note
    parsed = pd.to_datetime(distinct, format="mixed", errors="coerce", utc=True)
    if parsed.notna().mean() >= PARSED_SHARE:
        lookup = dict(zip(distinct, parsed, strict=True))
        return text.map(
            lookup
        ), "time column is text (mixed date formats); periods put in time order"
    return text, "time column is text in no date form found; periods in alphabetical order"


def _day_first_too(distinct: pd.Series, fmt: str) -> bool:
    swapped = fmt.replace("%m", "%_").replace("%d", "%m").replace("%_", "%d")
    return bool(pd.to_datetime(distinct, format=swapped, errors="coerce").notna().all())


def id_periods(frame: pd.DataFrame, key: list[str], time_col: str, ids: list[str]):
    """Each listed ID's first and last period in time order, and its number of periods."""
    order, note = time_order(frame[time_col])
    label = pd.Series(
        [" | ".join(map(str, t)) for t in frame[key].itertuples(index=False)], index=frame.index
    )
    out = {}
    for ident in ids:
        rows = frame.index[label == ident]
        keys = order.loc[rows]
        known = keys.notna()
        raw = frame.loc[rows, time_col][known.to_numpy()]
        if raw.empty:
            out[ident] = {"first": "", "last": "", "n_periods": 0}
            continue
        ranked = keys[known].sort_values(kind="stable")
        out[ident] = {
            "first": str(raw.loc[ranked.index[0]]),
            "last": str(raw.loc[ranked.index[-1]]),
            "n_periods": int(raw.nunique()),
        }
    return out, note


def text_period_audit(data: Path) -> dict:
    """Eligible half-A panels whose text periods sort differently as text and in time.

    paneldx orders a time column by its raw values (paneldx/periods.py), so a
    text column of such dates was analysed out of time order. D1's packets took
    each ID's first and last period the same way.
    """
    lines = (RUN / "outcomes.jsonl").read_text().splitlines()
    records = [json.loads(line) for line in lines if line.strip()]
    candidates = {c["id"]: c for c in run_half.half_candidates("A")}
    tally: dict[str, int] = {}
    misordered = []
    for record in (r for r in records if r.get("eligible")):
        candidate = candidates[record["id"]]
        frame = run_half.eligibility(candidate, data)[1]
        if frame is None:
            kind = "unreadable"
        else:
            kind = _ordering(frame[candidate["time_column"]].dropna())
        tally[kind] = tally.get(kind, 0) + 1
        if kind == "text, alphabetical differs from time order":
            key = record.get("key", {})
            misordered.append(
                {"id": record["id"], "verdict": key.get("counted_as"), "reason": key.get("reason")}
            )
    return {
        "eligible": sum(tally.values()),
        "time_columns": dict(sorted(tally.items())),
        "misordered": misordered,
        "misordered_by_verdict": _count(m["verdict"] for m in misordered),
        "misordered_by_reason": _count(m["reason"] for m in misordered),
    }


def _ordering(values: pd.Series) -> str:
    keys, note = time_order(values)
    if "typed" in note:
        return "typed"
    if "alphabetical" in note:
        return "text, no time order found"
    pairs = pd.DataFrame({"text": values.astype(str).str.strip(), "key": keys})
    pairs = pairs.dropna().drop_duplicates("text").sort_values("text")
    if pairs["key"].is_monotonic_increasing:
        return "text, alphabetical is time order"
    return "text, alphabetical differs from time order"


# --------------------------------------------------------------------------
# Order: new IDs, every stratum spread evenly
# --------------------------------------------------------------------------


def spread_order(strata: dict[str, str], positions: list[str], seed: int) -> list[str]:
    """Positions in an order where each stratum is spread evenly and at random.

    Within a stratum of n rows, the i-th row (in a random order) gets the rank
    (i + u) / n with u uniform on [0, 1); all rows are then sorted by rank.
    Any prefix therefore holds about its share of every stratum.
    """
    rng = np.random.default_rng(seed)
    ranked: list[tuple[float, str]] = []
    for stratum in sorted({strata[p] for p in positions}):
        members = [p for p in positions if strata[p] == stratum]
        members = [members[i] for i in rng.permutation(len(members))]
        n = len(members)
        ranked += [((i + rng.random()) / n, p) for i, p in enumerate(members)]
    return [p for _, p in sorted(ranked)]


# --------------------------------------------------------------------------
# Build
# --------------------------------------------------------------------------


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def column_notes(candidate: dict) -> str:
    keep = ("description", "label", "type", "unit")
    lines = []
    for column in candidate.get("columns", [])[:60]:
        extra = "; ".join(str(column[k]) for k in keep if column.get(k))
        lines.append(f"{column.get('name')}: {extra}" if extra else str(column.get("name")))
    return "\n".join(lines)


def packet_row(row: dict, candidate: dict, frame: pd.DataFrame | None) -> dict:
    """One labeller row: what the protocol needs, nothing paneldx or a reviewer decided."""
    out = {
        "title": row["title"],
        "url": row["url"],
        "publisher_api": candidate.get("api_ref") or "",
        "file_in_dataset": candidate.get("panel_file") or "",
        "id_column": " + ".join(run_half.as_list(json.loads(row["entity_column"]))),
        "time_column": row["time_column"],
        "column_notes": column_notes(candidate),
    }
    if row["kind"] == "leakage":
        out["target"] = row["target"]
        out["columns_to_read"] = ", ".join(json.loads(row["columns_to_read"]))
        return out
    ids = json.loads(row["ids_to_look_up"])
    if frame is None:
        out["periods_note"] = "the file could not be read; periods not given"
        periods = {i: {"first": "", "last": "", "n_periods": 0} for i in ids}
    else:
        key = run_half.as_list(json.loads(row["entity_column"]))
        periods, out["periods_note"] = id_periods(frame, key, row["time_column"], ids)
    for n, ident in enumerate(ids, start=1):
        p = periods[ident]
        out[f"id_{n}"] = f"{ident}  ({p['first']} .. {p['last']}; {p['n_periods']} periods)"
    return out


def build_rows(data: Path, seed: int = SEED) -> tuple[list[dict], list[dict], dict[str, str]]:
    with (VERIFICATION / "queue.csv").open() as handle:
        queue = {r["position"]: r for r in csv.DictReader(handle)}
    strata = json.loads((VERIFICATION / "strata.json").read_text())
    candidates = {c["id"]: c for c in run_half.half_candidates("A")}
    frames: dict[str, pd.DataFrame | None] = {}
    rows: dict[str, list[dict]] = {"key": [], "leakage": []}
    key_map: dict[str, str] = {}
    for kind, prefix, width in (("key", "K", 3), ("leakage", "L", 2)):
        positions = [p for p, r in queue.items() if r["kind"] == kind]
        for n, position in enumerate(spread_order(strata, positions, seed), start=1):
            row = queue[position]
            candidate = candidates[row["dataset"]]
            if candidate["id"] not in frames:
                frames[candidate["id"]] = run_half.eligibility(candidate, data)[1]
            row_id = f"{prefix}{n:0{width}d}"
            key_map[row_id] = position
            rows[kind].append(
                {"row_id": row_id, "block": (n - 1) // BLOCK + 1,
                 **packet_row(row, candidate, frames[candidate["id"]])}
            )  # fmt: skip
    return rows["key"], rows["leakage"], key_map


def write_csv(path: Path, fields: list[str], rows: list[dict]) -> None:
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def write_xlsx(path: Path, key_rows: list[dict], leak_rows: list[dict]) -> bool:
    """The labeller's workbook, with drop-down lists for the answers; False without openpyxl."""
    try:
        from openpyxl import Workbook
    except ImportError:
        return False
    book = Workbook()
    sheets = (
        ("Key rows", KEY_FIELDS, key_rows, KEY_LABELS),
        ("Leakage rows", LEAK_FIELDS, leak_rows, LEAK_LABELS),
    )
    for index, (name, fields, rows, labels) in enumerate(sheets):
        sheet = book.active if index == 0 else book.create_sheet()
        sheet.title = name
        _fill_sheet(sheet, fields, rows, {"label": labels, "ids_lookup_possible": LOOKUP})
    notes = book.create_sheet("Column notes")
    notes.append(["row_id", "column_notes"])
    for row in key_rows + leak_rows:
        notes.append([row["row_id"], row["column_notes"]])
    book.save(path)
    return True


def _fill_sheet(sheet, fields: list[str], rows: list[dict], choices: dict) -> None:
    """Rows, a bold frozen header, shaded answer columns, and drop-downs for the choices."""
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation

    sheet.append(fields)
    for row in rows:
        sheet.append([row.get(f, "") for f in fields])
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    sheet.freeze_panes = "B2"
    last = len(rows) + 1
    shade = PatternFill("solid", fgColor="FFF4CC")
    letters = {f: sheet.cell(row=1, column=i + 1).column_letter for i, f in enumerate(fields)}
    for field in (f for f in ANSWER_FIELDS if f in fields):
        letter = letters[field]
        for (cell,) in sheet[f"{letter}2:{letter}{last}"]:
            cell.fill = shade
            cell.alignment = Alignment(wrap_text=True, vertical="top")
        sheet.column_dimensions[letter].width = 40 if field == "evidence" else 18
    for field, options in choices.items():
        if field in fields:
            rule = DataValidation(type="list", formula1='"' + ",".join(options) + '"')
            rule.add(f"{letters[field]}2:{letters[field]}{last}")
            sheet.add_data_validation(rule)


def build(data: Path, out: Path, seed: int = SEED) -> dict:
    key_rows, leak_rows, key_map = build_rows(data, seed)
    packet, coordinator = out / "packet", out / "coordinator"
    packet.mkdir(parents=True, exist_ok=True)
    coordinator.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(INSTRUCTIONS, packet / "INSTRUCTIONS.md")
    written = [packet / "INSTRUCTIONS.md"]
    for labeller in LABELLERS:
        stem = packet / f"labeller_{labeller}"
        write_csv(stem.with_name(stem.name + "_key_rows.csv"), KEY_FIELDS, key_rows)
        write_csv(stem.with_name(stem.name + "_leakage_rows.csv"), LEAK_FIELDS, leak_rows)
        written += [stem.with_name(stem.name + s) for s in ("_key_rows.csv", "_leakage_rows.csv")]
        if write_xlsx(stem.with_suffix(".xlsx"), key_rows, leak_rows):
            written.append(stem.with_suffix(".xlsx"))
    write_csv(packet / "column_notes.csv", ["row_id", "column_notes"], key_rows + leak_rows)
    written.append(packet / "column_notes.csv")
    (coordinator / "key.json").write_text(json.dumps(key_map, indent=1) + "\n")
    shutil.copyfile(COORDINATOR, coordinator / "COORDINATOR.md")
    notes = {r["row_id"]: r["periods_note"] for r in key_rows}
    manifest = {
        "amendment": "A2",
        "built": datetime.now(UTC).isoformat(timespec="seconds"),
        "seed": seed,
        "block": BLOCK,
        "key_rows": len(key_rows),
        "leakage_rows": len(leak_rows),
        "inputs": {name: sha256(VERIFICATION / name) for name in ("queue.csv", "strata.json")},
        "instructions_sha256": sha256(INSTRUCTIONS),
        "code_sha256": sha256(Path(__file__)),
        "periods_notes": dict(sorted(_count(notes.values()).items())),
        "packet_files": {p.name: sha256(p) for p in written if p.suffix != ".xlsx"},
    }
    (coordinator / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")
    return manifest


def _count(values) -> dict[str, int]:
    out: dict[str, int] = {}
    for v in values:
        out[v] = out.get(v, 0) + 1
    return out


# --------------------------------------------------------------------------
# Score
# --------------------------------------------------------------------------


def read_returned(path: Path) -> dict[str, dict]:
    """row_id -> answers, from a returned workbook (both sheets) or csv."""
    rows: list[dict] = []
    if path.suffix == ".xlsx":
        from openpyxl import load_workbook

        book = load_workbook(path, read_only=True, data_only=True)
        for name in ("Key rows", "Leakage rows"):
            values = list(book[name].iter_rows(values_only=True))
            header = [str(h) for h in values[0]]
            rows += [dict(zip(header, v, strict=False)) for v in values[1:]]
    else:
        with path.open() as handle:
            rows = list(csv.DictReader(handle))
    out: dict[str, dict] = {}
    for row in rows:
        if not row.get("row_id"):
            continue
        row_id = str(row["row_id"]).strip()
        if row_id in out:
            raise SystemExit(f"{path.name}: row {row_id} appears more than once")
        answers = {f: "" if row.get(f) is None else str(row.get(f)).strip() for f in ANSWER_FIELDS}
        answers["label"] = answers["label"].lower()
        out[row_id] = answers
    return out


def read_labeller(paths: Path | list[Path], who: str, key_map: dict[str, str]) -> dict[str, dict]:
    """One labeller's answers from every file they returned (a workbook, or the two CSVs).

    A row in two files, or a row the packet does not hold, stops the scoring: either
    means the files are not this packet's return, and silently keeping one of them
    would score a different subsample.
    """
    out: dict[str, dict] = {}
    for path in [paths] if isinstance(paths, Path) else paths:
        got = read_returned(path)
        twice = sorted(set(got) & set(out))
        if twice:
            raise SystemExit(f"labeller {who}: rows {', '.join(twice[:5])} are in two files")
        out.update(got)
    unknown = sorted(set(out) - set(key_map))
    if unknown:
        raise SystemExit(
            f"labeller {who}: rows {', '.join(unknown[:5])} are not in this packet's key"
        )
    return out


def check_labels(returned: dict[str, dict], who: str) -> None:
    for row_id, answers in returned.items():
        label = answers["label"]
        allowed = KEY_LABELS if row_id.startswith("K") else LEAK_LABELS
        if label and label not in allowed:
            raise SystemExit(f"labeller {who}, {row_id}: label {label!r} is not one of {allowed}")


def complete_blocks(returned: dict[str, dict], key_map: dict[str, str]) -> set[str]:
    """Row IDs in blocks every row of which this labeller labelled (A2: partial blocks drop)."""
    blocks: dict[tuple[str, int], list[str]] = {}
    for row_id in sorted(key_map):
        prefix, number = row_id[0], int(row_id[1:])
        blocks.setdefault((prefix, (number - 1) // BLOCK), []).append(row_id)
    done: set[str] = set()
    for members in blocks.values():
        if all(returned.get(r, {}).get("label") for r in members):
            done.update(members)
    return done


def coded_pairs(first: dict, second: dict, rows: list[str]) -> list[tuple[str, str]]:
    return [(CODED.get(first[r], "cannot tell"), CODED.get(second[r], "cannot tell")) for r in rows]


def compare(first: dict[str, str], second: dict[str, str], rows: list[str]) -> dict:
    """Agreement on all rows, on key rows, and where both decided, as verification.agree."""
    keys = [r for r in rows if r.startswith("K")]
    pairs = dict(zip(rows, coded_pairs(first, second, rows), strict=True))
    decided = [r for r in rows if "cannot tell" not in pairs[r]]
    return {
        "rows": len(rows),
        "all_rows": agreement([pairs[r] for r in rows]),
        "key_rows": agreement([pairs[r] for r in keys]),
        "both_decided": agreement([pairs[r] for r in decided]),
        "table": {
            f"{a} / {b}": sum(pairs[r] == (a, b) for r in rows)
            for a in ("yes", "no", "cannot tell")
            for b in ("yes", "no", "cannot tell")
        },
    }


def ai_labels(key_map: dict[str, str]) -> dict[str, str]:
    with (VERIFICATION / "labels.csv").open() as handle:
        by_position = {r["position"]: r["label"] for r in csv.DictReader(handle)}
    return {row_id: by_position[position] for row_id, position in key_map.items()}


def human_estimate(labels: dict[str, str], key_map: dict[str, str]) -> dict:
    """The corrected prevalence under these labels: frozen estimator plus A1's analyses."""
    strata = json.loads((VERIFICATION / "strata.json").read_text())
    lines = (RUN / "outcomes.jsonl").read_text().splitlines()
    records = [json.loads(line) for line in lines if line.strip()]
    sizes = amendment_a1.population(records, False, set())["stratum_sizes"]
    labelled: dict[str, list[str]] = {}
    for row_id, label in labels.items():
        if row_id.startswith("K"):
            labelled.setdefault(strata[key_map[row_id]], []).append(label)
    result = amendment_a1.estimates(sizes, labelled)
    result["labelled_per_stratum"] = {v: len(ls) for v, ls in sorted(labelled.items())}
    return result


# A2 section 5: what the returned labels may be used for, by how many complete
# blocks of key rows both labellers returned. Section 5 counts 20-row blocks
# ("at least 3 complete blocks (60 rows)"), so the short last block (K161-K173)
# is scored when complete but does not count towards the three.
AUDIT_BLOCKS = 3
PILOT, AUDIT, FULL = "pilot", "audit", "full"


def analysis_status(both: list[str], key_map: dict[str, str]) -> dict:
    """Pilot, audit or full (A2 section 5), from the key rows both labellers completed."""
    key_rows = sorted(r for r in key_map if r.startswith("K"))
    done = {r for r in both if r.startswith("K")}
    blocks = sum(
        len(key_rows[i : i + BLOCK]) == BLOCK and all(r in done for r in key_rows[i : i + BLOCK])
        for i in range(0, len(key_rows), BLOCK)
    )
    if key_rows and done == set(key_rows):
        status, use = FULL, "the consensus estimate is the human-labelled corrected prevalence"
    elif blocks >= AUDIT_BLOCKS:
        status, use = AUDIT, "a human audit of the AI labels; the AI estimate stays the headline"
    else:
        status, use = PILOT, "a pilot: agreement only, no estimate, PPV, miss rate or leakage rate"
    return {
        "status": status,
        "complete_key_blocks_by_both": blocks,
        "key_rows_by_both": len(done),
        "key_rows": len(key_rows),
        "use": use,
    }


def verdict_rates(labels: dict[str, str], key_map: dict[str, str]) -> dict:
    """PPV of `fail` and the miss rate among passes (plan section 5), as verification.estimate."""
    strata = json.loads((VERIFICATION / "strata.json").read_text())
    out = {}
    for verdict, name in (("fail", "ppv_fail"), ("pass", "miss_rate_pass")):
        got = [
            lab for r, lab in labels.items() if r.startswith("K") and strata[key_map[r]] == verdict
        ]
        broken, intact, unclear = stratum_shares(got)
        out[name] = {
            "broken": broken,
            "judged": broken + intact,
            "cannot_tell": unclear,
            "wilson95": wilson(broken, broken + intact),
        }
    return out


def leakage_rates(labels: dict[str, str], key_map: dict[str, str]) -> dict:
    """Leakage rows by plan section 5.1's measures, per screen stratum; always underpowered."""
    strata = json.loads((VERIFICATION / "strata.json").read_text())
    by_stratum: dict[str, list[str]] = {}
    for r, lab in labels.items():
        if r.startswith("L"):
            by_stratum.setdefault(strata[key_map[r]], []).append(lab)
    out: dict = {"underpowered": True}
    for stratum, got in sorted(by_stratum.items()):
        leak, legit = got.count("leak"), got.count("legitimate")
        out[stratum] = {
            "leak": leak,
            "legitimate": legit,
            "cannot tell": len(got) - leak - legit,
            "leak_share_of_judged": leak / (leak + legit) if leak + legit else None,
            "wilson95": wilson(leak, leak + legit),
        }
    return out


def labelled_summary(labels: dict[str, str], key_map: dict[str, str], source: str) -> dict:
    """Every rate the labels support (A2 section 4, items 3, 4 and 6), named by their source."""
    keys = {r: lab for r, lab in labels.items() if r.startswith("K")}
    return {
        "label_source": source,
        "estimate": human_estimate(keys, key_map) if keys else None,
        **verdict_rates(labels, key_map),
        "leakage": leakage_rates(labels, key_map),
    }


def disagreements(first: dict, second: dict, rows: list[str], answers: dict) -> list[dict]:
    pairs = dict(zip(rows, coded_pairs(first, second, rows), strict=True))
    return [
        {
            "row_id": r,
            "label_1": first[r],
            "evidence_1": answers["1"][r]["evidence"],
            "label_2": second[r],
            "evidence_2": answers["2"][r]["evidence"],
            "consensus_label": "",
            "consensus_evidence": "",
        }  # fmt: skip
        for r in rows
        if pairs[r][0] != pairs[r][1]
    ]


def score(
    packet: Path, returned: Mapping[str, Path | list[Path]], consensus: Path | None, out: Path
) -> dict:
    key_map = json.loads((packet / "coordinator" / "key.json").read_text())
    answers = {who: read_labeller(paths, who, key_map) for who, paths in returned.items()}
    for who, got in answers.items():
        check_labels(got, who)
    both = sorted(complete_blocks(answers["1"], key_map) & complete_blocks(answers["2"], key_map))
    first = {r: answers["1"][r]["label"] for r in both}
    second = {r: answers["2"][r]["label"] for r in both}
    ai = ai_labels(key_map)
    result: dict = {
        "amendment": "A2",
        "scored": datetime.now(UTC).isoformat(timespec="seconds"),
        "analysis": analysis_status(both, key_map),
        "rows_labelled_by_both_in_complete_blocks": len(both),
        "of_rows": len(key_map),
        "human_1_vs_human_2_before_discussion": compare(first, second, both),
        "human_1_vs_ai": compare(first, ai, both),
        "human_2_vs_ai": compare(second, ai, both),
        "minutes_per_row_median": {who: _median_minutes(answers[who], both) for who in LABELLERS},
    }
    rated = result["analysis"]["status"] != PILOT  # a pilot reports agreement only (A2 section 5)
    if rated:
        result["labeller_1"] = labelled_summary(first, key_map, "human 1, before discussion")
        result["labeller_2"] = labelled_summary(second, key_map, "human 2, before discussion")
        result["ai_same_rows"] = labelled_summary(
            {r: ai[r] for r in both}, key_map, "AI reviewer (D1), on the same rows"
        )
    out.mkdir(parents=True, exist_ok=True)
    if consensus is None:
        rows = disagreements(first, second, both, answers)
        fields = list(rows[0]) if rows else ["row_id"]
        write_csv(out / "disagreements.csv", fields, rows)
        result["disagreements_to_adjudicate"] = len(rows)
    else:
        agreed = _consensus(first, second, both, consensus)
        result["consensus_vs_ai"] = compare(agreed, ai, both)
        if rated:
            result["consensus"] = labelled_summary(agreed, key_map, "human consensus")
    (out / "human_labels_score.json").write_text(json.dumps(result, indent=1) + "\n")
    return result


def _median_minutes(answers: dict[str, dict], rows: list[str]) -> float | None:
    values = pd.to_numeric(
        pd.Series([answers[r]["minutes"] for r in rows], dtype=object), errors="coerce"
    )
    return None if values.dropna().empty else float(values.median())


def _consensus(first: dict, second: dict, rows: list[str], path: Path) -> dict[str, str]:
    """Agreed rows keep their label; adjudicated rows take the consensus, else `cannot tell`."""
    with path.open() as handle:
        decided = {
            r["row_id"]: r["consensus_label"].strip().lower() for r in csv.DictReader(handle)
        }
    out = {}
    for r in rows:
        if CODED.get(first[r], "cannot tell") == CODED.get(second[r], "cannot tell"):
            out[r] = first[r]
            continue
        label = decided.get(r, "")
        allowed = KEY_LABELS if r.startswith("K") else LEAK_LABELS
        out[r] = label if label in allowed else "cannot tell"
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="stage", required=True)
    b = sub.add_parser("build")
    b.add_argument("--data", type=Path, required=True, help="the half-A panels")
    b.add_argument("--out", type=Path, required=True)
    t = sub.add_parser("periods")
    t.add_argument("--data", type=Path, required=True, help="the half-A panels")
    t.add_argument("--out", type=Path, default=RUN / "amendment_a2")
    s = sub.add_parser("score")
    s.add_argument("--packet", type=Path, required=True)
    s.add_argument(
        "--labeller",
        action="append",
        required=True,
        help="1=<file> and 2=<file>; repeat for a labeller who returned the two CSVs",
    )
    s.add_argument("--consensus", type=Path)
    s.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.stage == "build":
        manifest = build(args.data, args.out)
        print(json.dumps(manifest["periods_notes"], indent=1))
        print(f"{manifest['key_rows']} key rows, {manifest['leakage_rows']} leakage rows")
        return 0
    if args.stage == "periods":
        audit = text_period_audit(args.data)
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / "text_periods.json").write_text(json.dumps(audit, indent=1) + "\n")
        print(json.dumps(audit["time_columns"], indent=1))
        return 0
    paths: dict[str, list[Path]] = {}
    for item in args.labeller:
        who, _, file = item.partition("=")
        paths.setdefault(who, []).append(Path(file))
    if sorted(paths) != list(LABELLERS):
        raise SystemExit("give --labeller 1=<file> and --labeller 2=<file>")
    result = score(args.packet, paths, args.consensus, args.out)
    print(json.dumps(result["human_1_vs_human_2_before_discussion"]["key_rows"], indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
