"""Amendment A1 to prevalence half A (2026-12-11): duplicates, primary-only counts, estimate.

    python -m scripts.prevalence.amendment_a1
    python -m scripts.prevalence.amendment_a1 --data tests/validation/data/prevalence

Written after the run, from the 0.7.0 publication review. It reads only what
the run saved (outcomes.jsonl, the verification labels and strata) and the
registry's recorded file hashes. It re-runs no panel, changes no committed
result, and opens no half-B file: half-B duplicates are found from the
SHA-256 the registry recorded at download.

It reports, beside the registered figures and without replacing them:

1. **Duplicates.** Registry entries whose panel files are byte-identical,
   and which half each is in. With --data it also compares the eligible
   half-A panels by content (column names and row order ignored).
2. **Primary-only counts.** The one error of the run was raised in the
   descriptive pack arm after the primary key check had finished. The
   registered count (plan section 3) puts that record with inconclusive; the
   primary-only count uses its primary verdict.
3. **Deduplicated counts.** Each set of byte-identical eligible half-A
   entries counted once.
4. **The corrected prevalence under each population**, with the frozen
   estimator (scripts/prevalence/verification.py, freeze decision 6), and two
   supplementary analyses the plan did not register: a finite-population
   interval that treats the fully reviewed strata as census and does not
   collapse at zero (Jeffreys prior per stratum, unjudged rows predicted from
   the judged ones), and a table of the estimate when a stated share of the
   `cannot tell` rows is broken.

Every figure here rests on the AI-made labels of deviations D1 and D2, with no
human check. No interval here includes label error.
"""

from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import json
from pathlib import Path

import numpy as np

from scripts.prevalence.verification import (
    KEY_LABELS,
    bootstrap,
    point,
    stratum_shares,
    wilson,
)

ROOT = Path(__file__).resolve().parents[2]
REGISTRY = ROOT / "validation" / "prevalence"
RUN = ROOT / "validation" / "results" / "prevalence" / "half_a" / "v0.7.0"
OUT = RUN / "amendment_a1"
VERDICTS = ("fail", "warn", "pass", "inconclusive")
SEED = 20261211
DRAWS = 20_000
UNCLEAR_BROKEN_SHARES = (0.0, 0.05, 0.10, 0.25, 0.50, 1.0)


# --------------------------------------------------------------------------
# Duplicates
# --------------------------------------------------------------------------


def panel_sha256(candidate: dict) -> str | None:
    for f in candidate.get("files") or []:
        if f.get("name") == candidate["panel_file"]:
            digest = f.get("sha256")
            return str(digest) if digest else None
    return None


def byte_duplicates(candidates: list[dict], split: dict[str, str], records: dict) -> list[dict]:
    """Groups of registry entries whose panel files have the same recorded SHA-256."""
    groups: dict[str, list[dict]] = collections.defaultdict(list)
    for candidate in candidates:
        digest = panel_sha256(candidate)
        if digest:
            groups[digest].append(candidate)
    out = []
    for digest, members in sorted(groups.items()):
        if len(members) < 2:
            continue
        entries = []
        for candidate in sorted(members, key=lambda c: c["id"]):
            half = split.get(candidate["id"])
            entry = {"id": candidate["id"], "half": half, "family_id": candidate.get("family_id")}
            if half == "A":
                record = records.get(candidate["id"], {})
                entry["eligible"] = bool(record.get("eligible"))
                entry["key_status"] = (record.get("key") or {}).get("status")
            entries.append(entry)
        out.append({"sha256": digest, "entries": entries, "kind": duplicate_kind(entries)})
    return out


def duplicate_kind(entries: list[dict]) -> str:
    halves = {e["half"] for e in entries}
    analysed_a = [e for e in entries if e["half"] == "A" and e.get("eligible")]
    if halves == {"B"}:
        return "within_B"
    if "B" in halves:
        return "A_analysed_with_B_copy" if analysed_a else "A_ineligible_with_B_copy"
    return "within_A_both_analysed" if len(analysed_a) > 1 else "within_A"


def counted_once(duplicates: list[dict]) -> list[str]:
    """Half-A analysed entries dropped so each byte-identical file counts once.

    The entry kept is the first by registry id; the others are listed here.
    """
    dropped = []
    for group in duplicates:
        analysed = sorted(
            e["id"] for e in group["entries"] if e["half"] == "A" and e.get("eligible")
        )
        dropped.extend(analysed[1:])
    return dropped


def b_copies_of_analysed_a(duplicates: list[dict]) -> list[str]:
    """Half-B entries byte-identical to a panel half A analysed: no longer unseen."""
    return sorted(
        e["id"]
        for group in duplicates
        if group["kind"] == "A_analysed_with_B_copy"
        for e in group["entries"]
        if e["half"] == "B"
    )


def b_copies_of_any_a(duplicates: list[dict]) -> list[str]:
    """Half-B entries byte-identical to any half-A entry, analysed or not."""
    return sorted(
        e["id"]
        for group in duplicates
        if group["kind"].startswith("A_")
        for e in group["entries"]
        if e["half"] == "B"
    )


def content_duplicates(ids: list[str], candidates: dict, data: Path) -> list[list[str]]:
    """Eligible half-A panels with the same content, column names and row order ignored."""
    import pandas as pd

    from scripts.prevalence.run_half import panel_path, read_panel

    groups: dict[tuple, list[str]] = collections.defaultdict(list)
    for candidate_id in ids:
        path, _ = panel_path(candidates[candidate_id], data)
        if path is None:
            continue
        frame = read_panel(path)
        frame.columns = [str(c).strip().lower() for c in frame.columns]
        frame = frame[sorted(frame.columns)].astype(str)
        rows = sorted(pd.util.hash_pandas_object(frame, index=False).tolist())
        digest = hashlib.sha256(str(rows).encode()).hexdigest()
        groups[(frame.shape, digest)].append(candidate_id)
    return [sorted(v) for v in groups.values() if len(v) > 1]


# --------------------------------------------------------------------------
# Counts and estimates
# --------------------------------------------------------------------------


def verdict_of(record: dict, primary_only: bool) -> str | None:
    """The verdict a record is counted under; None when it has none."""
    if not record.get("eligible") or "key" not in record:
        return None
    if record.get("error") and not primary_only:
        return None
    return str(record["key"]["counted_as"])


def population(records: list[dict], primary_only: bool, dropped: set[str]) -> dict:
    eligible = [r for r in records if r.get("eligible") and r["id"] not in dropped]
    counted = collections.Counter(verdict_of(r, primary_only) for r in eligible)
    with_verdict = sum(counted[v] for v in VERDICTS)
    fails = counted["fail"]
    return {
        "eligible": len(eligible),
        "with_verdict": with_verdict,
        "error_counted_as_inconclusive": len(eligible) - with_verdict,
        "counts": {v: counted[v] for v in VERDICTS},
        "fail_over_eligible": {
            "value": fails / len(eligible),
            "wilson95": wilson(fails, len(eligible)),
        },
        "stratum_sizes": {v: counted[v] for v in VERDICTS},
    }


def labelled_by_stratum(
    labels_csv: Path, strata: dict[str, str], dropped: set[str]
) -> dict[str, list[str]]:
    labelled: dict[str, list[str]] = {}
    with labels_csv.open() as handle:
        for row in csv.DictReader(handle):
            if row["kind"] != "key" or row["dataset"] in dropped:
                continue
            if row["label"] not in KEY_LABELS:
                raise SystemExit(f"row {row['position']}: label {row['label']!r}")
            labelled.setdefault(strata[row["position"]], []).append(row["label"])
    return labelled


def finite_population(
    sizes: dict[str, int], labelled: dict[str, list[str]], draws: int = DRAWS, seed: int = SEED
) -> dict:
    """Prevalence over the whole population, judged rows observed, the rest predicted.

    Per stratum, the broken share among judged rows gets a Jeffreys
    Beta(b + 1/2, i + 1/2) posterior; every row of the stratum not judged
    (never sampled, or `cannot tell`) is broken with that probability. A fully
    reviewed stratum therefore carries uncertainty only for its `cannot tell`
    rows, and a stratum with no broken label still has a positive upper end.
    Assumes, as the frozen estimator does, that `cannot tell` rows are like the
    judged rows of their stratum.
    """
    rng = np.random.default_rng(seed)
    total = sum(sizes.values())
    broken_total = np.zeros(draws)
    for verdict, size in sizes.items():
        broken, intact, _ = stratum_shares(labelled.get(verdict, []))
        unjudged = size - broken - intact
        share = rng.beta(broken + 0.5, intact + 0.5, size=draws)
        broken_total += broken + rng.binomial(unjudged, share)
    prevalence = broken_total / total
    low, high = np.quantile(prevalence, [0.025, 0.975])
    return {
        "mean": float(prevalence.mean()),
        "interval95": [float(low), float(high)],
        "draws": draws,
        "seed": seed,
    }


def unclear_broken_table(sizes: dict[str, int], labelled: dict[str, list[str]]) -> list[dict]:
    """The point estimate if a share r of every stratum's `cannot tell` rows is broken."""
    total = sum(sizes.values())
    rows = []
    for share in UNCLEAR_BROKEN_SHARES:
        value = 0.0
        for verdict, size in sizes.items():
            broken, intact, unclear = stratum_shares(labelled.get(verdict, []))
            sampled = broken + intact + unclear
            if sampled:
                value += size / total * (broken + share * unclear) / sampled
        rows.append({"cannot_tell_broken_share": share, "prevalence": value})
    return rows


def estimates(sizes: dict[str, int], labelled: dict[str, list[str]]) -> dict:
    total = sum(sizes.values())
    weights = {v: sizes[v] / total for v in VERDICTS}
    return {
        "frozen_estimator": {
            "corrected": point(weights, labelled, None),
            "bootstrap95": bootstrap(weights, labelled),
            "cannot_tell_as_broken": point(weights, labelled, "broken"),
            "cannot_tell_as_not_broken": point(weights, labelled, "not broken"),
        },
        "finite_population_jeffreys": finite_population(sizes, labelled),
        "cannot_tell_broken_share": unclear_broken_table(sizes, labelled),
    }


# --------------------------------------------------------------------------
# The amendment
# --------------------------------------------------------------------------


def amend(run: Path = RUN, registry: Path = REGISTRY, data: Path | None = None) -> dict:
    candidates = json.loads((registry / "candidates.json").read_text())["candidates"]
    split = json.loads((registry / "split.json").read_text())["assignments"]
    lines = (run / "outcomes.jsonl").read_text().splitlines()
    records = [json.loads(line) for line in lines if line.strip()]
    by_id = {r["id"]: r for r in records}
    strata = json.loads((run / "verification" / "strata.json").read_text())

    duplicates = byte_duplicates(candidates, split, by_id)
    dropped = set(counted_once(duplicates))
    result: dict = {
        "amendment": "A1",
        "written": "2026-12-11",
        "labels": "AI reviewers only (deviations D1, D2); no human check; no interval "
        "here includes label error",
        "duplicates": {
            "byte_identical_groups": duplicates,
            "half_a_counted_once_drops": sorted(dropped),
            "half_b_copies_of_analysed_a": b_copies_of_analysed_a(duplicates),
            "half_b_copies_of_any_a": b_copies_of_any_a(duplicates),
        },
        "populations": {},
    }
    if data is not None:
        eligible = [r["id"] for r in records if r.get("eligible")]
        by_candidate = {c["id"]: c for c in candidates}
        result["duplicates"]["half_a_content_identical"] = content_duplicates(
            eligible, by_candidate, data
        )

    for name, primary_only, drop in (
        ("registered", False, set()),
        ("primary_only", True, set()),
        ("registered_counted_once", False, dropped),
        ("primary_only_counted_once", True, dropped),
    ):
        counts = population(records, primary_only, drop)
        labelled = labelled_by_stratum(run / "verification" / "labels.csv", strata, drop)
        counts["estimates"] = estimates(counts["stratum_sizes"], labelled)
        result["populations"][name] = counts
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, help="half-A panels, for the content comparison")
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args(argv)
    result = amend(data=args.data)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "amendment.json").write_text(json.dumps(result, indent=1) + "\n")
    print(f"wrote {args.out / 'amendment.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
