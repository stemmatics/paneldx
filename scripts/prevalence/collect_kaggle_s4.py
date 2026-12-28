"""Supplement S4 of the prevalence registry: prediction-framed Kaggle searches.

Applies validation/prevalence/criteria.md S4 mechanically. The pass is S3's
(examine, retry, status, assembly), run with S4's tag, searches, pages and caps:

    python -m scripts.prevalence.collect_kaggle_s4 list     --work <dir> --s3-prefix <file>
    python -m scripts.prevalence.collect_kaggle_s4 examine  --work <dir> --data <dir> \
        [--until-eligible N]
    python -m scripts.prevalence.collect_kaggle_s4 retry    --work <dir> --data <dir>
    python -m scripts.prevalence.collect_kaggle_s4 status   --work <dir>
    python -m scripts.prevalence.collect_kaggle_s4 assemble --work <dir> --data <dir>

Never runs paneldx.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

from scripts.prevalence import assemble as assembly
from scripts.prevalence import collect_kaggle_s2 as s2
from scripts.prevalence import collect_kaggle_s3 as s3
from scripts.prevalence import collect_openml_s1 as s1

TAG = "S4"
# S4.2: (query, pages), in this order.
S2_DEEPER = ("forecasting by region", "demand forecasting", "traffic prediction",
             "house prices by year", "air quality prediction", "store sales",
             "panel regression")  # fmt: skip
S3_DEEPER = ("sales prediction", "price prediction", "monthly sales", "product demand",
             "loan default")  # fmt: skip
NEW = (
    "sales forecasting by store", "store item demand forecasting", "demand prediction",
    "sales forecast", "store sales prediction", "retail demand forecasting",
    "forecasting by state", "forecasting by country", "prediction by region",
    "regional sales prediction", "house price prediction", "car price prediction",
    "flight price prediction", "rental price prediction", "crop yield forecasting",
    "yield prediction by district", "air quality forecasting", "pollution prediction",
    "traffic forecasting", "traffic flow prediction", "energy demand forecasting",
    "load forecasting by region", "ride demand prediction", "footfall prediction",
    "occupancy prediction", "web traffic forecasting", "credit default prediction",
    "loan approval prediction", "insurance cost prediction", "claim amount prediction",
    "medical cost prediction", "hospital demand forecasting", "covid prediction by state",
    "cases forecasting", "student grade prediction", "salary prediction", "price forecasting",
    "commodity price forecasting", "agricultural price prediction", "fuel price prediction",
    "electricity price forecasting", "sales by region", "demand by city",
)  # fmt: skip
SEARCHES = (
    [(q, range(6, 11)) for q in S2_DEEPER]
    + [(q, range(11, 16)) for q in S3_DEEPER]
    + [(q, range(1, 11)) for q in NEW]
)
TOTAL = 60
PER_OWNER = 3
UNTIL_ELIGIBLE = 50

# S3's pass runs with S4's tag and caps (entries, exclusion indexes, assembly).
s3.TAG, s3.TOTAL, s3.PER_OWNER = TAG, TOTAL, PER_OWNER


def examined_before(s3_prefix: Path | None) -> set[str]:
    """S4.2: refs examined in 1.0.0 or S2, every ref in S3's prefix, S3 entries."""
    old = [*assembly.load("candidates.json")["candidates"],
           *assembly.load("excluded.json")["datasets"]]  # fmt: skip
    seen = s3.examined_before() | {
        x["url"].split("/datasets/", 1)[1].strip("/")
        for x in old
        if x.get("supplement") == "S3" and "/datasets/" in str(x.get("url"))
    }
    if s3_prefix is not None:
        seen |= {r["ref"] for r in json.loads(s3_prefix.read_text())}
    return seen


def list_prefix(work: Path, pace: float, s3_prefix: Path | None) -> None:
    saved = work / "prefix.json"
    if saved.exists():
        print("prefix already listed; a resume reuses it", flush=True)
        return
    if s3_prefix is None or not s3_prefix.exists():
        raise SystemExit("S4.2 needs S3's prefix (--s3-prefix) to skip S3's datasets")
    work.mkdir(parents=True, exist_ok=True)
    order: dict[str, dict] = {}
    failed = []
    for query, pages in SEARCHES:
        for page in pages:
            time.sleep(pace)
            text = s2.cli(["datasets", "list", "--search", query, "--sort-by", "votes",
                           "-p", str(page), "--csv"])  # fmt: skip
            if text is None:
                failed.append(f"{query} p{page}")
                continue
            for row in s2._csv_rows(text):
                order.setdefault(row["ref"], {"ref": row["ref"], "query": query, "page": page,
                                              "lastUpdated": row.get("lastUpdated")})  # fmt: skip
        print(f"listed {query!r}: {len(order)} unique so far", flush=True)
    skipped = examined_before(s3_prefix)
    listed = list(order.values())
    chosen = [r | {"position": i} for i, r in enumerate(listed) if r["ref"] not in skipped]
    saved.write_text(json.dumps(chosen, indent=1) + "\n")
    record = {
        "api": "kaggle CLI: datasets list --search Q --sort-by votes -p P --csv; "
        "datasets metadata; datasets files; datasets download -f",
        "searches": [[q, list(p)] for q, p in SEARCHES],
        "listed_unique": len(listed),
        "examined_before": len(listed) - len(chosen),
        "examined_prefix": f"{len(chosen)} listed datasets not examined in 1.0.0, S2 or S3",
        "failed_pages": failed,
        "rate_limit_waits": len(s2.RATE_LIMITED),
        "listed_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    (work / "discovery.json").write_text(json.dumps(record, indent=1) + "\n")
    print(f"prefix {len(chosen)} (listed {len(listed)}, failed pages {len(failed)})", flush=True)


def owners_before() -> Counter:
    """S4.3: an owner's S2 and S3 candidates count toward the cap of 3."""
    return Counter(
        c["uploader"]
        for c in assembly.load("candidates.json")["candidates"]
        if c.get("supplement") in ("S2", "S3")
    )


def spec(work: Path) -> assembly.Spec:
    chosen = json.loads((work / "prefix.json").read_text())
    positions = {r["position"] for r in s3.contiguous(work, chosen)}
    return assembly.Spec(
        tag=TAG, discovery_key="kaggle_s4", total=TOTAL, per_owner=PER_OWNER,
        order=lambda o: o["position"], family_keys=s2.family_keys, entry=s3.entry,
        excluded=s3.excluded_record, exclusion=s3.exclusion_entry, version="1.3.0",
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
    p.add_argument("--s3-prefix", type=Path, default=None)
    p.add_argument("--workers", type=int, default=3)
    p.add_argument("--pace", type=float, default=2.0, help="seconds to pause before each call")
    p.add_argument("--until-eligible", type=int, default=UNTIL_ELIGIBLE)
    p.add_argument("--deadline", type=float, default=None, help="epoch seconds; stop cleanly")
    args = p.parse_args(argv)
    if args.stage == "list":
        list_prefix(args.work, args.pace, args.s3_prefix)
    elif args.stage == "examine":
        s3.examine(args.work, args.data, args.workers, args.pace, args.until_eligible,
                   deadline=args.deadline)  # fmt: skip
    elif args.stage == "retry":
        s3.retry(args.work, args.data)
    elif args.stage == "status":
        s3.status(args.work)
    else:
        print(json.dumps(assembly.run(spec(args.work), args.work, args.data), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
