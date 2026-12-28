"""Supplement S3 of the prevalence registry: a larger Kaggle pass under S2's rules.

Applies validation/prevalence/criteria.md S3 (and, through it, S2) mechanically:

    python -m scripts.prevalence.collect_kaggle_s3 list     --work <dir>
    python -m scripts.prevalence.collect_kaggle_s3 examine  --work <dir> --data <dir> \
        [--until-eligible N]
    python -m scripts.prevalence.collect_kaggle_s3 retry    --work <dir> --data <dir>
    python -m scripts.prevalence.collect_kaggle_s3 status   --work <dir>
    python -m scripts.prevalence.collect_kaggle_s3 assemble --work <dir> --data <dir>

Never runs paneldx. What is read from a dataset is S2's list (`SEEN`).
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from scripts.prevalence import assemble as assembly
from scripts.prevalence import collect_kaggle_s2 as s2
from scripts.prevalence import collect_openml_s1 as s1

TAG = "S3"
QUERIES = (
    "weekly sales", "monthly sales", "sales prediction", "retail sales", "product demand",
    "item demand forecasting", "inventory demand", "restaurant visitors", "bike sharing demand",
    "taxi demand", "hotel bookings", "airline passengers", "flight delays prediction",
    "e-commerce sales", "supermarket sales", "price prediction", "stock price prediction",
    "cryptocurrency price prediction", "commodity prices", "real estate prices", "rent prices",
    "insurance claims", "loan default", "electricity load forecasting", "electricity consumption",
    "power consumption", "solar power generation", "wind power forecasting", "household energy",
    "smart meter", "gas consumption", "water consumption", "pm2.5", "pollution by city",
    "weather prediction", "rainfall prediction", "temperature forecasting", "river flow",
    "co2 emissions by country", "wildfire", "covid cases by country", "covid-19 forecasting",
    "hospital admissions", "disease incidence", "life expectancy", "mortality by country",
    "dengue", "influenza", "gdp prediction", "gdp by country", "inflation by country",
    "unemployment rate", "economic indicators", "world development indicators",
    "exports by country", "poverty", "income by state", "happiness score", "tourism arrivals",
    "school performance", "test scores by school", "university rankings", "crime by city",
    "crime prediction", "election results by county", "population by country", "migration",
    "agricultural production", "rice yield", "wheat production", "food prices", "traffic volume",
    "road accidents", "public transport ridership", "parking occupancy",
    "player statistics by season", "nba player stats", "football match prediction",
    "longitudinal data", "panel data", "time series prediction", "multivariate time series",
    "forecasting dataset", "time series by country", "time series by city",
    "monthly data by state", "yearly data by district", "target variable", "regression dataset",
)  # fmt: skip
PAGES = range(1, 11)
TOTAL = 100
PER_OWNER = 3
DOWNLOAD_CAP = 8 * 1024**3
TRANSIENT = ("metadata_unavailable", "file_listing_unavailable", "download_failed")


# --------------------------------------------------------------------------
# The prefix (S3.1)
# --------------------------------------------------------------------------


def examined_before() -> set[str]:
    """Kaggle refs examined in registry 1.0.0 or S2, registered or excluded."""
    old = [*assembly.load("candidates.json")["candidates"],
           *assembly.load("excluded.json")["datasets"]]  # fmt: skip
    return {
        x["url"].split("/datasets/", 1)[1].strip("/")
        for x in old
        if x.get("source") == "kaggle"
        and "/datasets/" in str(x.get("url"))
        and x.get("supplement") in (None, "S2")
    }


def list_prefix(work: Path, pace: float) -> None:
    saved = work / "prefix.json"
    if saved.exists():
        print("prefix already listed; a resume reuses it", flush=True)
        return
    work.mkdir(parents=True, exist_ok=True)
    order: dict[str, dict] = {}
    failed = []
    for query in QUERIES:
        for page in PAGES:
            time.sleep(pace)
            text = s2.cli(["datasets", "list", "--search", query, "--sort-by", "votes",
                           "-p", str(page), "--csv"])  # fmt: skip
            if text is None:
                failed.append(f"{query} p{page}")
                continue
            rows = s2._csv_rows(text)
            for row in rows:
                order.setdefault(row["ref"], {"ref": row["ref"], "query": query, "page": page,
                                              "lastUpdated": row.get("lastUpdated")})  # fmt: skip
        print(f"listed {query!r}: {len(order)} unique so far", flush=True)
    skipped = examined_before()
    listed = list(order.values())
    chosen = [r | {"position": i} for i, r in enumerate(listed) if r["ref"] not in skipped]
    saved.write_text(json.dumps(chosen, indent=1) + "\n")
    record = {
        "api": "kaggle CLI: datasets list --search Q --sort-by votes -p 1..10 --csv; "
        "datasets metadata; datasets files; datasets download -f",
        "queries": list(QUERIES),
        "listed_unique": len(listed),
        "examined_before": len(listed) - len(chosen),
        "examined_prefix": f"{len(chosen)} listed datasets not examined in 1.0.0 or S2",
        "failed_pages": failed,
        "rate_limit_waits": len(s2.RATE_LIMITED),
        "listed_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    (work / "discovery.json").write_text(json.dumps(record, indent=1) + "\n")
    print(f"prefix {len(chosen)} (listed {len(listed)}, failed pages {len(failed)})", flush=True)


# --------------------------------------------------------------------------
# One dataset (S3.2: the page screen before the file listing)
# --------------------------------------------------------------------------


def examine_one(item: dict, data_root: Path, context: dict) -> dict:
    ref = item["ref"]
    out = {"id": "kaggle__" + ref.replace("/", "__"), "ref": ref, "position": item["position"],
           "query": item["query"], "family_id": f"kaggle:{ref}"}  # fmt: skip
    info = s2.metadata(ref)
    if info is None:
        return out | {"reason": "metadata_unavailable",
                      "cli_error": getattr(s2.LAST_ERROR, "message", "")}  # fmt: skip
    s2._describe(out, ref, info, item)
    reason = s2.page_reason(ref, info)
    tried: list[dict] = []
    if reason is None:
        files = s2.listing(ref)
        if files is None:
            return out | {"reason": "file_listing_unavailable",
                          "cli_error": getattr(s2.LAST_ERROR, "message", "")}  # fmt: skip
        reason, tried = _first_qualifying(ref, files, data_root / out["id"], s2.page_text(info),
                                          context)  # fmt: skip
    out["files_tried"] = [{"file": t["file"], "reason": t["reason"]} for t in tried]
    if tried and tried[-1]["reason"] is None:
        reason = s2._finish(out, tried[-1], data_root, context)
    out["reason"] = reason
    out["examined_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    return out


def _first_qualifying(ref: str, files: list, folder: Path, text: str, context: dict) -> tuple:
    tried = []
    for f in s2._sized(files):
        result = s2.try_file(ref, f, folder, text, context["budget"], cap=DOWNLOAD_CAP)
        tried.append(result)
        if result["reason"] is None:
            return None, tried
    return (tried[0]["reason"] if tried else "no_tabular_file"), tried


# --------------------------------------------------------------------------
# The pass (S3.4, S3.5)
# --------------------------------------------------------------------------


def _record_path(work: Path, position: int) -> Path:
    return work / f"{position:05d}.json"


def contiguous(work: Path, chosen: list[dict]) -> list[dict]:
    """The longest run of positions, from the first, with every dataset examined."""
    run = []
    for c in chosen:
        path = _record_path(work, c["position"])
        if not path.exists():
            break
        run.append(json.loads(path.read_text()))
    return run


def _eligible(records: list[dict]) -> int:
    return sum(r.get("reason") is None for r in records)


def _folder(data_root: Path, item: dict) -> Path:
    return data_root / ("kaggle__" + str(item["ref"]).replace("/", "__"))


def _drop_partials(work: Path, data_root: Path, chosen: list[dict]) -> None:
    """S3.5: a partial download with no outcome is deleted unread."""
    for c in chosen:
        folder = _folder(data_root, c)
        if folder.exists() and not _record_path(work, c["position"]).exists():
            shutil.rmtree(folder)
            print(f"deleted unread partial download {folder.name}", flush=True)


def _examine_context(data_root: Path, chosen: list[dict]) -> dict:
    dirs = [_folder(data_root, c) for c in chosen]
    used = sum(p.stat().st_size for d in dirs if d.exists() for p in d.rglob("*") if p.is_file())
    return {
        "indexes": s1.exclusion_indexes(TAG),
        "digests": s1.other_digests(),
        "budget": {"used": used, "lock": threading.Lock()},
    }


def _error_record(item: dict, error: Exception) -> dict:
    """Recorded per dataset; the pass goes on."""
    return {"id": "kaggle__" + item["ref"].replace("/", "__"), "ref": item["ref"],
            "position": item["position"], "query": item["query"],
            "family_id": f"kaggle:{item['ref']}",
            "reason": f"examine_error:{type(error).__name__}"}  # fmt: skip


def _log_pass(work: Path, chosen: list[dict], reason: str, until: int | None) -> None:
    run = contiguous(work, chosen)
    note = {
        "stopped_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "reason": reason,
        "until_eligible": until,
        "contiguous": len(run),
        "eligible_in_contiguous": _eligible(run),
        "rate_limit_waits": len(s2.RATE_LIMITED),
    }
    with (work / "passes.jsonl").open("a") as log:
        log.write(json.dumps(note) + "\n")
    print(json.dumps(note), flush=True)


def _todo(work: Path, chosen: list[dict], only: set[int] | None) -> list[dict]:
    todo = [c for c in chosen if not _record_path(work, c["position"]).exists()]
    return todo if only is None else [c for c in todo if c["position"] in only]


def examine(
    work: Path,
    data_root: Path,
    workers: int,
    pace: float,
    until: int | None,
    only: set[int] | None = None,
    deadline: float | None = None,
) -> None:
    chosen = json.loads((work / "prefix.json").read_text())
    _drop_partials(work, data_root, chosen)
    context = _examine_context(data_root, chosen)
    todo = _todo(work, chosen, only)
    print(f"S3 prefix {len(chosen)}; to examine {len(todo)}; stop at {until} eligible", flush=True)
    stop = threading.Event()
    timed_out = threading.Event()
    done = {"n": 0}
    lock = threading.Lock()

    def one(item: dict) -> None:
        if stop.is_set():
            return
        if deadline is not None and time.time() > deadline:  # a session limit (S3.4)
            stop.set()
            timed_out.set()
            return
        time.sleep(pace)
        try:
            result = examine_one(item, data_root, context)
        except Exception as error:
            result = _error_record(item, error)
        _record_path(work, item["position"]).write_text(
            json.dumps(result, indent=1, default=str) + "\n"
        )
        with lock:
            done["n"] += 1
            report = done["n"] % 100 == 0
        if report:
            run = contiguous(work, chosen)
            print(f"{time.strftime('%H:%M')} examined {done['n']}/{len(todo)}; contiguous "
                  f"{len(run)}, eligible {_eligible(run)}; 429 waits {len(s2.RATE_LIMITED)}",
                  flush=True)  # fmt: skip
            if until is not None and _eligible(run) >= until:
                stop.set()

    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(one, todo))
    reason = _stop_reason(timed_out.is_set(), stop.is_set(), only is not None)
    _log_pass(work, chosen, reason, until)


def _stop_reason(timed_out: bool, stopped: bool, retrying: bool) -> str:
    if timed_out:
        return "session time limit"
    if stopped:
        return "eligible target reached"
    return "A15 retry" if retrying else "prefix examined"


def retry(work: Path, data_root: Path) -> None:
    """A15: one retry of transient failures in the contiguous run; first outcomes kept."""
    chosen = json.loads((work / "prefix.json").read_text())
    first = work / "first_outcomes"
    first.mkdir(exist_ok=True)
    again = [r for r in contiguous(work, chosen)
             if str(r.get("reason", "")).startswith(TRANSIENT)
             and not (first / f"{r['position']:05d}.json").exists()]  # fmt: skip
    for r in again:
        path = _record_path(work, r["position"])
        shutil.copy(path, first / path.name)
        path.unlink()
    print(f"A15 retry of {len(again)} datasets", flush=True)
    examine(work, data_root, workers=1, pace=2.0, until=None,
            only={r["position"] for r in again})  # fmt: skip


def status(work: Path) -> None:
    chosen = json.loads((work / "prefix.json").read_text())
    run = contiguous(work, chosen)
    examined = sum(_record_path(work, c["position"]).exists() for c in chosen)
    reasons = Counter((r.get("reason") or "ELIGIBLE").split(":")[0] for r in run)
    print(json.dumps({"prefix": len(chosen), "examined": examined, "contiguous": len(run),
                      "outcomes": dict(reasons.most_common())}, indent=1))  # fmt: skip


# --------------------------------------------------------------------------
# Assembly (S3.3, S3.4, S3.6)
# --------------------------------------------------------------------------


def entry(out: dict, domain_rules: dict) -> dict:
    return s2.entry(out, domain_rules) | {"supplement": TAG}


def excluded_record(out: dict) -> dict:
    return s2.excluded_record(out) | {"supplement": TAG}


def exclusion_entry(out: dict, role: str) -> dict:
    return s2.exclusion_entry(out, role) | {"supplement": TAG}


def owners_before() -> Counter:
    """S3.3: an owner's S2 candidates count toward the cap of 3."""
    return Counter(
        c["uploader"]
        for c in assembly.load("candidates.json")["candidates"]
        if c.get("supplement") == "S2"
    )


def spec(work: Path) -> assembly.Spec:
    chosen = json.loads((work / "prefix.json").read_text())
    positions = {r["position"] for r in contiguous(work, chosen)}
    return assembly.Spec(
        tag=TAG, discovery_key="kaggle_s3", total=TOTAL, per_owner=PER_OWNER,
        order=lambda o: o["position"], family_keys=s2.family_keys, entry=entry,
        excluded=excluded_record, exclusion=exclusion_entry, version="1.2.0",
        owners_before=owners_before,
        keep=lambda outcomes: [o for o in outcomes if o.get("position") in positions],
    )  # fmt: skip


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("stage", choices=("list", "examine", "retry", "status", "assemble"))
    p.add_argument("--work", type=Path, required=True)
    p.add_argument(
        "--data", type=Path, default=s1.ROOT / "tests" / "validation" / "data" / "prevalence"
    )
    p.add_argument("--workers", type=int, default=3)
    p.add_argument("--pace", type=float, default=2.0, help="seconds to pause before each call")
    p.add_argument("--until-eligible", type=int, default=None)
    p.add_argument("--deadline", type=float, default=None, help="epoch seconds; stop cleanly")
    args = p.parse_args(argv)
    if args.stage == "list":
        list_prefix(args.work, args.pace)
    elif args.stage == "examine":
        examine(
            args.work,
            args.data,
            args.workers,
            args.pace,
            args.until_eligible,
            deadline=args.deadline,
        )
    elif args.stage == "retry":
        retry(args.work, args.data)
    elif args.stage == "status":
        status(args.work)
    else:
        print(json.dumps(assembly.run(spec(args.work), args.work, args.data), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
