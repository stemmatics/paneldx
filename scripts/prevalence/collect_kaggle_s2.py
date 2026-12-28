"""Supplement S2 of the prevalence registry: Kaggle panels whose page names a target.

Applies validation/prevalence/criteria.md (sections 3 to 7, the amendments, S1
where S2 refers to it, and S2) mechanically, through the Kaggle CLI:

    python -m scripts.prevalence.collect_kaggle_s2 examine --work <dir> --data <dir>
    python -m scripts.prevalence.collect_kaggle_s2 assemble --work <dir> --data <dir>

Never runs paneldx. Reads a downloaded file only for its schema, the three
counts of criteria section 1 and the hashed fingerprint; no value is printed.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

from scripts.prevalence import assemble as assembly
from scripts.prevalence import collect_openml_s1 as s1
from scripts.prevalence import rules

QUERIES = (
    "sales forecasting", "store sales", "demand forecasting", "energy consumption prediction",
    "building energy", "air quality prediction", "crop yield prediction", "student performance",
    "house prices by year", "customer churn", "patient readmission", "traffic prediction",
    "regression time series", "panel regression", "predict by country", "forecasting by region",
)  # fmt: skip
PAGES = range(1, 6)
TABULAR = (".csv", ".tsv", ".tab", ".txt", ".xlsx", ".xls", ".parquet")
MAX_FILES = 5
SEEN = [
    "kaggle list row (title, size, lastUpdated, votes, downloads)",
    "kaggle metadata (title, subtitle, description, keywords, licence)",
    "kaggle file listing (names, sizes)",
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
# The Kaggle CLI
# --------------------------------------------------------------------------


LAST_ERROR = threading.local()  # the CLI's own message for the last failure, per worker


def cli(args: list[str], tries: int = 2) -> str | None:
    """Run `kaggle ...`; one retry of a failure (A15).

    A call refused for the rate limit (HTTP 429) is waited out and called again,
    not counted as a failure (S3.5; S2.7 records what happens otherwise).
    """
    attempt = waits = 0
    while attempt < tries:
        result = subprocess.run(["kaggle", *args], capture_output=True, text=True, check=False)
        if result.returncode == 0:
            return result.stdout
        LAST_ERROR.message = (result.stderr or result.stdout).strip()[-300:]
        if _rate_limited(LAST_ERROR.message) and waits < RATE_LIMIT_WAITS:
            waits += 1
            RATE_LIMITED.append(time.strftime("%Y-%m-%dT%H:%M:%S"))
            time.sleep(RATE_LIMIT_PAUSE)
            continue
        attempt += 1
        time.sleep(3 * attempt)
    return None


RATE_LIMIT_PAUSE = 60
RATE_LIMIT_WAITS = 60
RATE_LIMITED: list[str] = []  # when each 429 was waited out, for the pass record


def _rate_limited(message: str) -> bool:
    return "429" in message or "too many requests" in message.lower()


def _csv_rows(text: str) -> list[dict]:
    lines = [line for line in text.splitlines() if line and not line.startswith("Warning")]
    return list(csv.DictReader(io.StringIO("\n".join(lines))))


def examined_in_1_0_0() -> set[str]:
    old = [
        *assembly.load("candidates.json")["candidates"],
        *assembly.load("excluded.json")["datasets"],
    ]
    return {
        x["url"].split("/datasets/", 1)[1].strip("/")
        for x in old
        if x.get("source") == "kaggle" and "/datasets/" in str(x.get("url"))
    }


def s2_prefix() -> tuple[list[dict], dict]:
    """S2.1: fixed queries, pages 1 to 5, query order then rank, first place kept."""
    order: dict[str, dict] = {}
    failed = []
    for query in QUERIES:
        for page in PAGES:
            text = cli(
                [
                    "datasets",
                    "list",
                    "--search",
                    query,
                    "--sort-by",
                    "votes",
                    "-p",
                    str(page),
                    "--csv",
                ]
            )
            if text is None:
                failed.append(f"{query} p{page}")
                continue
            for row in _csv_rows(text):
                order.setdefault(row["ref"], {"ref": row["ref"], "query": query, "page": page,
                                              "lastUpdated": row.get("lastUpdated")})  # fmt: skip
    skipped = examined_in_1_0_0()
    listed = list(order.values())
    chosen = [r | {"position": i} for i, r in enumerate(listed) if r["ref"] not in skipped]
    record = {
        "api": "kaggle CLI: datasets list --search Q --sort-by votes -p 1..5 --csv; "
        "datasets metadata; datasets files; datasets download -f",
        "queries": list(QUERIES),
        "listed_unique": len(listed),
        "examined_in_1_0_0": len(listed) - len(chosen),
        "examined_prefix": f"all {len(chosen)} listed datasets not examined in 1.0.0",
        "failed_pages": failed,
    }
    return chosen, record


# --------------------------------------------------------------------------
# One dataset
# --------------------------------------------------------------------------


def metadata(ref: str) -> dict | None:
    with tempfile.TemporaryDirectory() as tmp:
        if cli(["datasets", "metadata", ref, "-p", tmp]) is None:
            return None
        info: dict = json.loads((Path(tmp) / "dataset-metadata.json").read_text())["info"]
        return info


def listing(ref: str) -> list[dict] | None:
    text = cli(["datasets", "files", ref, "--csv", "--page-size", "200"])
    if text is None:
        return None
    # A dataset with no files prints a message, not a table: no rows.
    return [row for row in _csv_rows(text) if row.get("name")]


def page_text(info: dict) -> str:
    return " ".join(str(info.get(k) or "") for k in ("title", "subtitle", "description"))


def _owner_and_licence(ref: str, info: dict) -> tuple[str, dict]:
    raw = str(info.get("licenses") or "")
    names = [part.split("'")[0] for part in raw.split("'name': '")[1:]]
    return ref.split("/")[0], rules.licence(", ".join(names), "kaggle metadata")


def page_reason(ref: str, info: dict) -> str | None:
    """Criterion 4.5, section 6 by name, and the S2.2 screen: no download needed."""
    text = page_text(info)
    if rules.synthetic(str(info.get("title", "")), text):
        return "synthetic"
    reserved = rules.reserved(ref.split("/")[-1], text)
    if reserved:
        return reserved
    return None if rules.page_has_cue(text) else "no_named_target"


def _saved_as(folder: Path, name: str) -> Path | None:
    """Where the CLI put a file: under its name decoded, plain or zipped, in its subfolder."""
    from urllib.parse import unquote

    base = Path(name).name
    found = {unquote(p.name): p for p in folder.rglob("*") if p.is_file()}
    return found.get(base) or found.get(f"{base}.zip")


def _unzip_one(archive_path: Path, target: Path) -> Path | None:
    """A7: unpack the single member of a wrapping zip, refusing unsafe paths."""
    with zipfile.ZipFile(archive_path) as archive:
        members = [m for m in archive.namelist() if not m.endswith("/")]
        unsafe = (
            len(members) != 1 or Path(members[0]).is_absolute() or ".." in Path(members[0]).parts
        )
        if not unsafe:
            target.write_bytes(archive.read(members[0]))
    archive_path.unlink()
    return None if unsafe else target


def fetch(ref: str, name: str, folder: Path) -> Path | None:
    """Download one file under its own name."""
    folder.mkdir(parents=True, exist_ok=True)
    if cli(["datasets", "download", ref, "-f", name, "-p", str(folder), "-q"]) is None:
        return None
    saved = _saved_as(folder, name)
    target = folder / Path(name).name
    if saved is None:
        return None
    zipped = saved.suffix == ".zip" and not name.lower().endswith(".zip")
    # Moved aside first, out of any subfolder: a file kept in a folder of its own
    # name (`city_day.csv/city_day.csv`) would otherwise land on that folder.
    aside = folder / f".{saved.name}.part"
    saved.rename(aside)
    _remove_empty_dirs(folder)
    if zipped:
        return _unzip_one(aside, target)
    aside.rename(target)
    return target


def _remove_empty_dirs(folder: Path) -> None:
    for sub in sorted((d for d in folder.rglob("*") if d.is_dir()), reverse=True):
        if not any(sub.iterdir()):
            sub.rmdir()


def read_frame(path: Path) -> pd.DataFrame:
    suffix = path.suffix.lower()
    if suffix == ".parquet":
        return pd.read_parquet(path)
    if suffix in (".xlsx", ".xls"):
        return pd.read_excel(path)
    sep = {".tsv": "\t", ".tab": "\t"}.get(suffix)
    # As scripts/check_training_leakage.py reads files: bad bytes replaced, bad lines skipped.
    return pd.read_csv(
        path,
        sep=sep,
        engine="python" if sep is None else "c",
        on_bad_lines="skip",
        encoding_errors="replace",
    )


def file_decision(frame: pd.DataFrame, text: str) -> dict:
    """Section 5, S2.2 rules 2 and 3, S1.2 rules 2 to 5, on one file's schema and counts."""
    columns = [str(c) for c in frame.columns]
    frame.columns = columns
    is_dt = {c: pd.api.types.is_datetime64_any_dtype(frame[c]) for c in columns}
    time_col, entity = rules.choose([(c, is_dt[c]) for c in columns])
    if time_col is None:
        return {"reason": "no_time_column"}
    if entity is None:
        return {"reason": "no_entity_column"}
    keys = {time_col["column"], entity["column"]}
    named = rules.named_targets(text, columns, keys)
    if len(named) != 1:
        return {"reason": "multiple_named_targets" if named else "no_named_target"}
    target, basis = named[0]
    numeric = {c for c in columns if pd.api.types.is_numeric_dtype(frame[c])}
    if target not in numeric:
        return {"reason": "target_not_numeric"}
    if not numeric - keys - {target}:
        return {"reason": "no_numeric_feature"}
    record = {
        "rows": len(frame),
        "columns": len(columns),
        "entities": int(frame[entity["column"]].nunique(dropna=True)),
        "periods": int(frame[time_col["column"]].nunique(dropna=True)),
    }
    return {
        "reason": s1.size_reason(record),
        "target": {"column": target, "basis": basis},
        "time": time_col,
        "entity": entity,
        "set_aside": [],
        "counts": record,
        "columns": [{"name": c, "dtype": str(frame[c].dtype)} for c in columns],
    }


def _sized(files: list[dict]) -> list[dict]:
    tabular = sorted(
        (f for f in files if f["name"].lower().endswith(TABULAR)), key=lambda f: f["name"]
    )
    return tabular[:MAX_FILES]


def try_file(
    ref: str, f: dict, folder: Path, text: str, budget: dict, cap: int = s1.DOWNLOAD_CAP
) -> dict:
    size = int(f.get("size") or 0)
    if size >= s1.MAX_FILE:
        return {"file": f["name"], "reason": "too_large"}
    if size >= s1.MAX_DOWNLOAD:
        return {"file": f["name"], "reason": "schema_unavailable_over_200mb"}
    with budget["lock"]:
        if budget["used"] + size > cap:
            return {"file": f["name"], "reason": "download_cap_reached"}
        budget["used"] += size
    path = fetch(ref, f["name"], folder)
    if path is None:
        _release(budget, size)
        return {"file": f["name"], "reason": "download_failed"}
    try:
        decision = file_decision(read_frame(path), text)
    except Exception:  # any reader failure is the recorded outcome
        decision = {"reason": "unreadable"}
    decision["file"] = f["name"]
    decision["path"] = path
    if decision["reason"] is not None:
        path.unlink(missing_ok=True)
        _release(budget, size)
    return decision


def _release(budget: dict, size: int) -> None:
    """The cap counts what is kept on disk (section 7, A12): a deleted file gives its bytes back."""
    with budget["lock"]:
        budget["used"] -= size


def _describe(out: dict, ref: str, info: dict, item: dict) -> None:
    """What the registry records from the page: owner, licence, title, domain text."""
    out["uploader"], out["licence"] = _owner_and_licence(ref, info)
    out["name"] = info.get("title")
    out["domain_text"] = " ".join(str(info.get(k) or "") for k in ("title", "subtitle", "keywords"))
    out["version"] = {"lastUpdated": item.get("lastUpdated")}


def examine_one(item: dict, data_root: Path, context: dict) -> dict:
    ref = item["ref"]
    out = {"id": "kaggle__" + ref.replace("/", "__"), "ref": ref, "position": item["position"],
           "query": item["query"], "family_id": f"kaggle:{ref}"}  # fmt: skip
    info = metadata(ref)
    files = listing(ref)
    if info is None or files is None:
        failure = "metadata_unavailable" if info is None else "file_listing_unavailable"
        return out | {"reason": failure, "cli_error": getattr(LAST_ERROR, "message", "")}
    _describe(out, ref, info, item)
    reason = page_reason(ref, info)
    tried: list[dict] = []
    if reason is None:
        reason, tried = _first_qualifying(
            ref, files, data_root / out["id"], page_text(info), context
        )
    out["files_tried"] = [{"file": t["file"], "reason": t["reason"]} for t in tried]
    if tried and tried[-1]["reason"] is None:
        reason = _finish(out, tried[-1], data_root, context)
    out["reason"] = reason
    out["examined_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    return out


def _first_qualifying(ref: str, files: list, folder: Path, text: str, context: dict) -> tuple:
    tried = []
    for f in _sized(files):
        result = try_file(ref, f, folder, text, context["budget"])
        tried.append(result)
        if result["reason"] is None:
            return None, tried
    return (tried[0]["reason"] if tried else "no_tabular_file"), tried


def _finish(out: dict, winner: dict, data_root: Path, context: dict) -> str | None:
    path: Path = winner["path"]
    out["decision"] = {k: winner[k] for k in ("target", "time", "entity", "set_aside")}
    out["counts"], out["columns"] = winner["counts"], winner["columns"]
    fp, hashes = s1.fingerprint(path)
    out["fingerprint"] = fp
    out["files"] = [{
        "name": path.name, "bytes": path.stat().st_size, "sha256": fp["sha256"],
        "downloaded": True, "local_path": s1._local_path(path, data_root),
    }]  # fmt: skip
    return s1.copy_reason(fp, hashes, context)


def examine(work: Path, data_root: Path, workers: int, pace: float = 0.0) -> None:
    work.mkdir(parents=True, exist_ok=True)
    saved = work / "prefix.json"
    if saved.exists():  # the prefix is listed once; a resume reuses it (rank order can shift)
        chosen = json.loads(saved.read_text())
    else:
        chosen, record = s2_prefix()
        saved.write_text(json.dumps(chosen, indent=1) + "\n")
        (work / "discovery.json").write_text(json.dumps(record, indent=1) + "\n")
    dirs = [data_root / ("kaggle__" + c["ref"].replace("/", "__")) for c in chosen]
    used = sum(p.stat().st_size for d in dirs if d.exists() for p in d.rglob("*") if p.is_file())
    context = {
        "indexes": s1.exclusion_indexes("S2"),
        "digests": s1.other_digests(),
        "budget": {"used": used, "lock": threading.Lock()},
    }
    todo = [c for c in chosen if not (work / f"{c['position']:05d}.json").exists()]
    print(f"S2 prefix {len(chosen)}; to examine {len(todo)}", flush=True)

    def one(item: dict) -> None:
        time.sleep(pace)  # Kaggle rate-limits metadata calls; a pause keeps the retry valid
        try:
            result = examine_one(item, data_root, context)
        except Exception as error:  # recorded per dataset; the pass goes on
            result = {"id": "kaggle__" + item["ref"].replace("/", "__"), "ref": item["ref"],
                      "position": item["position"], "query": item["query"],
                      "family_id": f"kaggle:{item['ref']}",
                      "reason": f"examine_error:{type(error).__name__}"}  # fmt: skip
        (work / f"{item['position']:05d}.json").write_text(
            json.dumps(result, indent=1, default=str) + "\n"
        )

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for n, _ in enumerate(pool.map(one, todo), 1):
            if n % 50 == 0:
                print(f"examined {n}/{len(todo)}", flush=True)


# --------------------------------------------------------------------------
# Assembly (S2.4, S2.5)
# --------------------------------------------------------------------------


def entry(out: dict, domain_rules: dict) -> dict:
    decision = out["decision"]
    flags = ["licence_unclear"] if out["licence"]["unclear"] else []
    return {
        "id": out["id"], "title": out["name"], "source_type": "kaggle", "source": "kaggle",
        "portal": f"kaggle:{out['uploader']}", "url": f"https://www.kaggle.com/datasets/{out['ref']}",
        "api_ref": f"kaggle datasets download {out['ref']}", "version": out["version"],
        "licence": out["licence"], "domain": rules.domain(out["domain_text"], domain_rules),
        "family_id": out["family_id"], "files": out["files"], "panel_file": out["files"][0]["name"],
        "entity_column": decision["entity"]["column"],
        "entity_column_basis": decision["entity"]["basis"],
        "time_column": decision["time"]["column"], "time_column_basis": decision["time"]["basis"],
        "target_column": decision["target"]["column"],
        "target_column_basis": decision["target"]["basis"],
        "set_aside_columns": decision["set_aside"], "counts": out["counts"],
        "columns": out["columns"][:60], "uploader": out["uploader"],
        "discovered_by": {"query": out["query"], "date": out["examined_at"][:10]},
        "flags": flags, "seen": SEEN, "supplement": "S2",
    }  # fmt: skip


def excluded_record(out: dict) -> dict:
    return {
        "id": out["id"], "title": out.get("name"), "source_type": "kaggle", "source": "kaggle",
        "url": f"https://www.kaggle.com/datasets/{out['ref']}", "family_id": out.get("family_id"),
        "reason": out["reason"], "licence": (out.get("licence") or {}).get("name"),
        "supplement": "S2",
    }  # fmt: skip


def exclusion_entry(out: dict, role: str) -> dict:
    ref = out["ref"]
    return {
        "id": out["id"], "family_id": out["family_id"], "role": role,
        "refs": [f"https://www.kaggle.com/datasets/{ref}", f"kaggle datasets download {ref}", ref],
        "files": [out["fingerprint"]] if out.get("fingerprint") else [], "supplement": "S2",
    }  # fmt: skip


def family_keys(out: dict) -> list[str]:
    """Rule 3 of section 6: the same normalised column set of five or more is one family."""
    keys = [out["family_id"]]
    fp = out.get("fingerprint") or {}
    if fp.get("n_columns", 0) >= 5 and fp.get("column_set_sha256"):
        keys.append(f"columns:{fp['column_set_sha256']}")
    return keys


def spec() -> assembly.Spec:
    return assembly.Spec(
        tag="S2", discovery_key="kaggle_s2", total=150, per_owner=3,
        order=lambda o: o["position"], family_keys=family_keys, entry=entry,
        excluded=excluded_record, exclusion=exclusion_entry,
    )  # fmt: skip


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("stage", choices=("examine", "assemble"))
    p.add_argument("--work", type=Path, required=True)
    p.add_argument(
        "--data", type=Path, default=s1.ROOT / "tests" / "validation" / "data" / "prevalence"
    )
    p.add_argument("--workers", type=int, default=3)
    p.add_argument("--pace", type=float, default=0.0, help="seconds to pause before each dataset")
    args = p.parse_args(argv)
    if args.stage == "examine":
        examine(args.work, args.data, args.workers, args.pace)
    else:
        print(json.dumps(assembly.run(spec(), args.work, args.data), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
