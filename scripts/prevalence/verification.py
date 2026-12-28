"""Human verification of one half: draw the samples, build the blind queue, estimate.

validation/prevalence/plan_draft.md sections 5 and 5.1, with the 0.7.0 freeze
decisions (validation/freeze_0.7.0_draft.md 1.6, 1.7 and section 4):

    python -m scripts.prevalence.verification draw     --run <run dir> --data <bundle> --out <dir>
    python -m scripts.prevalence.verification estimate --run <run dir> --out <dir>
    python -m scripts.prevalence.verification agree    --out <dir>

`draw` writes `queue.csv` (what the reviewer sees: no verdict, shuffled) and
`strata.json` (which queue row came from which sample; not opened until every
label is entered). `estimate` reads `labels.csv` (the queue with the reviewer's
labels) and computes the two-phase prevalence with its stratified bootstrap.
`agree` compares `labels.csv` with `audit_labels.csv`, a second reviewer's
labels of the audit rows, and writes `audit_agreement.json`.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
from pathlib import Path

from scripts.prevalence import run_half

SEED = 20261129
KEY_SAMPLES = {"fail": 60, "warn": 40, "pass": 60, "inconclusive": 40}
LEAKAGE_SAMPLES = {"flagged": 30, "unflagged": 30}
LOOKUPS = 5
BOOTSTRAP = 10_000
KEY_LABELS = ("broken", "not broken", "cannot tell")
LEAK_LABELS = ("leak", "legitimate", "cannot tell")


def outcomes(run: Path) -> list[dict]:
    lines = (run / "outcomes.jsonl").read_text().splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def with_verdict(records: list[dict]) -> list[dict]:
    return [r for r in records if r.get("eligible") and not r.get("error") and "key" in r]


def draw(pool: list[dict], n: int, label: str) -> list[dict]:
    """Uniform without replacement, in an order fixed by the seed and the ids."""
    ordered = sorted(pool, key=lambda r: r["id"])
    rng = random.Random(f"{SEED}:{label}")
    return rng.sample(ordered, min(n, len(ordered)))


def key_samples(records: list[dict]) -> dict[str, list[dict]]:
    judged = with_verdict(records)
    return {
        verdict: draw([r for r in judged if r["key"]["counted_as"] == verdict], n, f"key:{verdict}")
        for verdict, n in KEY_SAMPLES.items()
    }


def leakage_flagged(record: dict) -> bool:
    screens = (record.get("leakage") or {}, record.get("nonlinear_leakage") or {})
    return any(s.get("status") in ("fail", "warn") for s in screens)


def leakage_samples(records: list[dict]) -> dict[str, list[dict]]:
    pool = [r for r in with_verdict(records) if r.get("leakage_eligible")]
    flagged = [r for r in pool if leakage_flagged(r)]
    unflagged = [r for r in pool if not leakage_flagged(r)]
    return {
        "flagged": draw(flagged, LEAKAGE_SAMPLES["flagged"], "leak:flagged"),
        "unflagged": draw(unflagged, LEAKAGE_SAMPLES["unflagged"], "leak:unflagged"),
    }


def lookup_ids(candidate: dict, data: Path) -> list[str]:
    """Five IDs present in at least two periods, drawn with the seed (section 1.6, step 2)."""
    _, frame = run_half.eligibility(candidate, data)
    key = run_half.as_list(candidate["entity_column"])
    periods = frame.groupby(key, dropna=True)[candidate["time_column"]].nunique()
    ids = sorted(" | ".join(map(str, k if isinstance(k, tuple) else (k,)))
                 for k in periods[periods >= 2].index)  # fmt: skip
    rng = random.Random(f"{SEED}:ids:{candidate['id']}")
    return rng.sample(ids, min(LOOKUPS, len(ids)))


def contributors(candidate: dict, record: dict, data: Path) -> list[str]:
    """Flagged: the screens' named contributors. Unflagged: the five largest |r| with the target."""
    named = []
    for screen in (record.get("leakage") or {}, record.get("nonlinear_leakage") or {}):
        named += [c for c in screen.get("top_contributors", []) if c not in named]
    if leakage_flagged(record):
        return named[:5]
    _, frame = run_half.eligibility(candidate, data)
    leakage = candidate["_leakage"]
    features = run_half.features_for(
        frame, run_half.as_list(candidate["entity_column"]), candidate["time_column"], leakage
    )
    corr = frame.loc[:, features].corrwith(frame[leakage["target"]]).abs().dropna()
    return list(corr.sort_values(ascending=False).index[:5])


def queue_rows(samples: dict, kind: str, candidates: dict, data: Path) -> list[tuple[str, dict]]:
    rows = []
    for stratum, records in samples.items():
        for record in records:
            c = candidates[record["id"]]
            row = {
                "kind": kind,
                "dataset": c["id"],
                "title": c.get("title", ""),
                "url": c.get("url", ""),
                "entity_column": json.dumps(c["entity_column"]),
                "time_column": c["time_column"],
                "label": "",
                "evidence": "",
                "ids_lookup_possible": "",
            }
            if kind == "key":
                row["ids_to_look_up"] = json.dumps(lookup_ids(c, data))
            else:
                row["target"] = c["_leakage"]["target"]
                row["columns_to_read"] = json.dumps(contributors(c, record, data))
            rows.append((stratum, row))
    return rows


def build_queue(run: Path, data: Path, out: Path) -> dict:
    records = outcomes(run)
    candidates = {c["id"]: c for c in run_half.half_candidates("A")}
    rows = queue_rows(key_samples(records), "key", candidates, data)
    rows += queue_rows(leakage_samples(records), "leakage", candidates, data)
    random.Random(f"{SEED}:queue").shuffle(rows)
    out.mkdir(parents=True, exist_ok=True)
    fields = ["position", "kind", "dataset", "title", "url", "entity_column", "time_column",
              "ids_to_look_up", "target", "columns_to_read", "label", "evidence",
              "ids_lookup_possible"]  # fmt: skip
    with (out / "queue.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for position, (_, row) in enumerate(rows, 1):
            writer.writerow({"position": position, **row})
    strata = {str(position): stratum for position, (stratum, _) in enumerate(rows, 1)}
    (out / "strata.json").write_text(json.dumps(strata, indent=1))
    digest = hashlib.sha256((out / "queue.csv").read_bytes()).hexdigest()
    return {"queue_rows": len(rows), "queue_sha256": digest}


# --------------------------------------------------------------------------
# The two-phase estimate (freeze decision 6)
# --------------------------------------------------------------------------


def stratum_shares(labels: list[str]) -> tuple[int, int, int]:
    broken = sum(1 for label in labels if label == "broken")
    intact = sum(1 for label in labels if label == "not broken")
    unclear = sum(1 for label in labels if label == "cannot tell")
    return broken, intact, unclear


def point(weights: dict[str, float], labelled: dict[str, list[str]], unclear_as: str | None):
    """sum over verdicts of w_v * q_v; `cannot tell` dropped, or counted as one side."""
    total = 0.0
    for verdict, weight in weights.items():
        labels = labelled.get(verdict, [])
        broken, intact, unclear = stratum_shares(labels)
        if unclear_as == "broken":
            broken += unclear
        elif unclear_as == "not broken":
            intact += unclear
        if broken + intact == 0:
            return None  # an unsampled or all-unclear stratum leaves an interval, not a point
        total += weight * broken / (broken + intact)
    return total


def bootstrap(weights, labelled, reps: int = BOOTSTRAP) -> tuple[float, float] | None:
    rng = random.Random(f"{SEED}:bootstrap")
    values = []
    for _ in range(reps):
        resampled = {v: [rng.choice(ls) for _ in ls] for v, ls in labelled.items() if ls}
        value = point(weights, resampled, None)
        if value is not None:
            values.append(value)
    if len(values) < reps // 2:
        return None
    values.sort()
    return values[int(0.025 * len(values))], values[int(0.975 * len(values)) - 1]


def wilson(k: int, n: int, z: float = 1.959964) -> tuple[float, float] | None:
    if n == 0:
        return None
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / (1 + z * z / n)
    return max(0.0, centre - half), min(1.0, centre + half)


def estimate(run: Path, out: Path) -> dict:
    records = with_verdict(outcomes(run))
    strata = json.loads((out / "strata.json").read_text())
    with (out / "labels.csv").open() as handle:
        rows = [r for r in csv.DictReader(handle) if r["kind"] == "key"]
    labelled: dict[str, list[str]] = {}
    for row in rows:
        if row["label"] not in KEY_LABELS:
            raise SystemExit(
                f"row {row['position']}: label {row['label']!r} is not one of {KEY_LABELS}"
            )
        labelled.setdefault(strata[row["position"]], []).append(row["label"])
    n = len(records)
    weights = {v: sum(1 for r in records if r["key"]["counted_as"] == v) / n for v in KEY_SAMPLES}
    result = {
        "eligible_with_verdict": n,
        "weights": weights,
        "per_stratum": {
            v: dict(zip(("broken", "not_broken", "cannot_tell"), stratum_shares(ls), strict=True))
            for v, ls in labelled.items()
        },
        "raw_fail_rate": {
            "value": weights["fail"],
            "wilson95": wilson(round(weights["fail"] * n), n),
        },  # fmt: skip
        "corrected": point(weights, labelled, None),
        "corrected_interval95": bootstrap(weights, labelled),
        "cannot_tell_as_broken": point(weights, labelled, "broken"),
        "cannot_tell_as_not_broken": point(weights, labelled, "not broken"),
    }
    for verdict in ("fail", "pass"):
        b, i, _ = stratum_shares(labelled.get(verdict, []))
        name = "ppv_fail" if verdict == "fail" else "miss_rate_pass"
        result[name] = {"broken": b, "judged": b + i, "wilson95": wilson(b, b + i)}
    (out / "estimate.json").write_text(json.dumps(result, indent=1))
    return result


CODED = {"broken": "yes", "leak": "yes", "not broken": "no", "legitimate": "no"}


def kappa(pairs: list[tuple[str, str]]) -> float | None:
    """Cohen's kappa of two raters' labels; None when chance agreement is total."""
    n = len(pairs)
    observed = sum(a == b for a, b in pairs) / n
    cats = {c for pair in pairs for c in pair}
    chance = sum(
        (sum(a == c for a, _ in pairs) / n) * (sum(b == c for _, b in pairs) / n) for c in cats
    )
    return None if chance == 1 else (observed - chance) / (1 - chance)


def agreement(pairs: list[tuple[str, str]]) -> dict:
    agree = sum(a == b for a, b in pairs)
    return {
        "rows": len(pairs),
        "agree": agree,
        "share": agree / len(pairs) if pairs else None,
        "wilson95": wilson(agree, len(pairs)),
        "kappa": kappa(pairs) if pairs else None,
    }


def _labels_by_position(path: Path) -> dict[str, dict]:
    with path.open() as handle:
        return {r["position"]: r for r in csv.DictReader(handle)}


def _disagreements(
    audit: list[str], first: dict, second: dict, coded: dict[str, tuple[str, str]]
) -> list[dict]:
    return [
        {
            "position": int(p),
            "kind": first[p]["kind"],
            "dataset": first[p]["dataset"],
            "first": first[p]["label"],
            "second": second[p]["label"],
            "first_evidence": first[p]["evidence"],
            "second_evidence": second[p]["evidence"],
        }
        for p in audit
        if coded[p][0] != coded[p][1]
    ]


def agree(out: Path) -> dict:
    first = _labels_by_position(out / "labels.csv")
    second = _labels_by_position(out / "audit_labels.csv")
    audit = [str(p) for p in json.loads((out / "audit_positions.json").read_text())["positions"]]
    if sorted(second) != sorted(audit):
        raise SystemExit("audit_labels.csv must hold exactly the audit positions")
    coded = {
        p: (
            CODED.get(first[p]["label"], "cannot tell"),
            CODED.get(second[p]["label"], "cannot tell"),
        )
        for p in audit
    }
    keys = [p for p in audit if first[p]["kind"] == "key"]
    decided = [p for p in audit if "cannot tell" not in coded[p]]
    result = {
        "audit_rows": len(audit),
        "all_rows": agreement([coded[p] for p in audit]),
        "key_rows": agreement([coded[p] for p in keys]),
        "both_decided": agreement([coded[p] for p in decided]),
        "table": {
            f"{a} / {b}": sum(coded[p] == (a, b) for p in audit)
            for a in ("yes", "no", "cannot tell")
            for b in ("yes", "no", "cannot tell")
        },
        "disagreements": _disagreements(audit, first, second, coded),
    }
    (out / "audit_agreement.json").write_text(json.dumps(result, indent=1))
    return result


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("stage", choices=("draw", "estimate", "agree"))
    p.add_argument("--run", type=Path)
    p.add_argument("--data", type=Path)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args(argv)
    if a.stage != "agree" and a.run is None:
        p.error(f"{a.stage} needs --run")
    if a.stage == "agree":
        result = agree(a.out)
    elif a.stage == "draw":
        result = build_queue(a.run, a.data, a.out)
    else:
        result = estimate(a.run, a.out)
    print(json.dumps(result, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
