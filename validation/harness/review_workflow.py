"""The confirmation workflow, end to end, as a customer would actually use it.

Declared in protocol 3.24.0, blocked and unblocked in 3.24.1. Every earlier
measurement of review mode handed the tool a set of entities already known to be
untouched, which is not the workflow and flattered every number it produced.
Here the tool chooses what to ask, ground truth answers it, and the answers go
out to a file and come back through the real loading path with its checksum
check.

Two quantities are reported and never merged:

  direct human discovery   a pair the tool chose was labelled `different`
  additional model detection  the model's own assessment changed, judged only on
                              reasons the model reached itself

`reviewed_pair_mismatch` is never counted as model detection. It is the tool
repeating what the reviewer just told it, and counting it would let a human
finding a broken pair look like an algorithm learning something.
"""

from __future__ import annotations

import argparse
import json
import platform
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from itertools import pairwise
from pathlib import Path

import numpy as np
import pandas as pd

from paneldx import __version__ as paneldx_version
from paneldx import validate_key
from paneldx.review import (
    Review,
    label,
    load_review,
    pairs_to_review,
    review_candidates,
    save_review,
    sha256_of,
)
from validation.harness.cases import load_panel
from validation.harness.corruptions import CORRUPTIONS, rng_for
from validation.manifest import ROOT, load_manifest

# Budgets are nested: the first 10 of the 20, the first 20 of the 50. The pairs
# are chosen once from the unanchored report, so a larger budget only ever adds
# questions and the three readings are comparable.
BUDGETS = (10, 20, 50)
LARGEST = max(BUDGETS)
# Reasons the model did not reach on its own. Excluded from model detection.
REVIEW_REASONS = ("reviewed_pair_mismatch", "reviewed_history_mismatch")

PLAN: dict[str, tuple[float, ...]] = {
    "none": (0.0,),
    "partial_corruption": (0.1, 0.3),
    "late_window_damage": (0.1, 0.3),
    "entity_merge": (0.05, 0.1),
    "entity_split": (0.05, 0.1),
}
SMOKE = {"none": (0.0,), "partial_corruption": (0.3,), "entity_merge": (0.1,)}


@dataclass
class Case:
    """One panel, one corruption, one budget, both readings."""

    dataset_id: str
    corruption: str
    level: float
    seed: int
    budget: int
    damaged: bool
    # what the tool asked for and what it got
    pairs_requested: int = 0
    pairs_offered: int = 0
    short_of_budget: bool = False
    same_pairs: int = 0
    different_pairs: int = 0
    skipped_pairs: int = 0
    # the two readings, never merged
    unanchored_status: str = ""
    unanchored_reason: str = ""
    anchored_status: str = ""
    anchored_reason: str = ""
    direct_human_discovery: bool = False
    model_detected_unanchored: bool = False
    model_detected_anchored: bool = False
    additional_model_detection: bool = False
    false_warning: bool = False
    false_rejection: bool = False
    not_verified: bool = False
    # Where the questions came from, and what each source found. Ranked and
    # random are compared because a review confined to what the model already
    # suspects can only confirm the model's own suspicions.
    from_flagged: int = 0
    from_ranked: int = 0
    from_random: int = 0
    found_by_flagged: int = 0
    found_by_ranked: int = 0
    found_by_random: int = 0
    entities_unreviewable: int = 0
    review_refusal: str = ""
    seconds: float = 0.0
    note: str = ""


def truth_for(pair_rows: pd.DataFrame, base: pd.DataFrame, key: list[str]) -> str:
    """Whether these two rows really are one entity, by exact row provenance.

    The corruptions used here relabel rows without moving or dropping them, so
    row *i* of the damaged frame is row *i* of the original. A merge puts two
    entities under one label and a split puts one under two; only the original
    labels of these two particular rows settle it, which is why nothing here
    consults the damaged labels.
    """
    positions = list(pair_rows.index)
    if len(positions) != 2:
        return "skip"
    first, second = (base.loc[p, key].tolist() for p in positions)
    return "same" if first == second else "different"


def answers_for(
    frame: pd.DataFrame, base: pd.DataFrame, key: list[str], time_col: str, entities, n: int
) -> tuple[list[tuple], int]:
    """The pairs the tool chose, each with its source and ground truth's answer.

    Candidates no longer come only from flagged entities. Where the model found
    nothing there used to be nothing to ask, which made review depend on the
    detector it exists to rescue.
    """
    candidates, unreviewable = review_candidates(frame, tuple(key), time_col, entities, n=n)
    source_of = dict(candidates)
    chosen = pairs_to_review(frame, tuple(key), time_col, [e for e, _ in candidates], n=n)
    out = []
    for entity, rows in chosen:
        periods = tuple(rows[time_col].tolist())
        out.append((entity, periods, truth_for(rows, base, key), source_of.get(str(entity), "")))
    return out, len(unreviewable)


def review_of(answers, digest: str, key: list[str], time_col: str) -> Review:
    """A review file's worth of pair answers. Pair scope: a reviewer saw two rows."""
    review = Review(data_sha256=digest, key=tuple(key), time_col=time_col)
    for entity, periods, answer, _source in answers:
        review.labels.append(label(entity, periods, answer, scope="pair"))
    return review


def _detected(report) -> bool:
    """Damage the model found by itself.

    Two exclusions, and both matter. `warn / persistence_only` is not detection:
    it means nothing corroborated the key, which is the same position as an
    unreferenced pass and would otherwise be counted as a hit on every panel
    with no invariant column. And the two reviewed-mismatch reasons are the tool
    repeating what the reviewer just told it, which is human discovery rather
    than model detection and is reported on its own line.
    """
    return (
        report.verification.outcome in ("contradicted", "damage_suspected")
        and report.reason not in REVIEW_REASONS
    )


def _by_source(taken, source: str) -> tuple[int, int]:
    """How many questions came from this source, and how many found damage."""
    mine = [a for a in taken if a[3] == source]
    return len(mine), sum(1 for a in mine if a[2] == "different")


def run_case(dataset, base, corruption, level, seed, budget, answers, unanchored, work: Path):
    """One budget against one damaged frame, through the real review file."""
    key, time_col = list(dataset["entity_key"]), dataset["time_column"]
    damaged = corruption != "none"
    started = time.perf_counter()
    frame = unanchored["frame"]

    taken = answers["pairs"][:budget]
    digest = sha256_of(work / "data.csv")
    path = work / f"review-{budget}.json"
    save_review(review_of(taken, digest, key, time_col), path)
    # Read it back the way a customer's run would, checksum check included.
    loaded = load_review(path, work / "data.csv")

    report = validate_key(frame, key, time_col, review=loaded)
    counts = report.review_counts or {}
    un = unanchored["report"]
    model_before = _detected(un)
    model_after = _detected(report)
    return Case(
        dataset_id=dataset["id"],
        corruption=corruption,
        level=level,
        seed=seed,
        budget=budget,
        damaged=damaged,
        pairs_requested=budget,
        pairs_offered=len(taken),
        short_of_budget=len(taken) < budget,
        same_pairs=counts.get("same_pairs", 0),
        different_pairs=counts.get("different_pairs", 0),
        skipped_pairs=counts.get("skipped", 0),
        unanchored_status=un.status,
        unanchored_reason=un.reason,
        anchored_status=report.status,
        anchored_reason=report.reason,
        direct_human_discovery=any(a[2] == "different" for a in taken),
        model_detected_unanchored=model_before,
        model_detected_anchored=model_after,
        additional_model_detection=model_after and not model_before,
        false_warning=(not damaged) and report.status == "warn",
        false_rejection=(not damaged) and report.status == "fail",
        not_verified=report.verification.outcome == "not_verified",
        from_flagged=_by_source(taken, "flagged")[0],
        from_ranked=_by_source(taken, "ranked")[0],
        from_random=_by_source(taken, "random")[0],
        found_by_flagged=_by_source(taken, "flagged")[1],
        found_by_ranked=_by_source(taken, "ranked")[1],
        found_by_random=_by_source(taken, "random")[1],
        entities_unreviewable=answers["unreviewable"],
        review_refusal=report.review_refusal,
        seconds=round(time.perf_counter() - started, 3),
    )


def _check_nested(work: Path) -> None:
    """The budgets must nest: 10 the first 10 of 20, 20 the first 20 of 50.

    Asserted here rather than trusted, because the three readings are only
    comparable if a larger budget adds questions and changes none.
    """
    written = {}
    for budget in BUDGETS:
        path = work / f"review-{budget}.json"
        if not path.exists():
            return
        written[budget] = [
            (item["entity"], tuple(item["periods"]), item["answer"])
            for item in json.loads(path.read_text())["labels"]
        ]
    for small, large in pairwise(BUDGETS):
        head = written[large][: len(written[small])]
        if written[small] != head:
            raise AssertionError(f"budget {small} is not a prefix of {large} in {work}")


def run_dataset(dataset, data_dir: Path, work: Path, plan, seeds) -> list[Case]:
    base_raw, _ = load_panel(dataset, data_dir)
    base = base_raw.reset_index(drop=True)
    key, time_col = list(dataset["entity_key"]), dataset["time_column"]
    cases: list[Case] = []
    for corruption, levels in plan.items():
        for level in levels:
            for seed in seeds:
                if corruption == "none":
                    frame = base
                else:
                    made = CORRUPTIONS[corruption](
                        base, key, time_col, level, rng_for(dataset["id"], corruption, level, seed)
                    )
                    frame = made.df
                if len(frame) != len(base):
                    cases.append(
                        Case(
                            dataset_id=dataset["id"],
                            corruption=corruption,
                            level=level,
                            seed=seed,
                            budget=0,
                            damaged=corruption != "none",
                            note="row provenance unavailable: the corruption changed the row set",
                        )
                    )
                    continue
                # One directory per case. A single shared one would leave only
                # the last case's review file on disk, which is no evidence at
                # all - the first version of this check passed on empty lists
                # from a case that had no pairs.
                here = work / f"{dataset['id']}-{corruption}-{level}-{seed}"
                here.mkdir(parents=True, exist_ok=True)
                frame.to_csv(here / "data.csv", index=False, lineterminator="\n")

                # Cached: one unanchored run serves all three budgets.
                report = validate_key(frame, key, time_col)
                unanchored = {"frame": frame, "report": report}
                pairs, unreviewable = answers_for(
                    frame, base, key, time_col, report.contamination.entities, LARGEST
                )
                answers = {"pairs": pairs, "unreviewable": unreviewable}
                for budget in BUDGETS:
                    cases.append(
                        run_case(
                            dataset,
                            base,
                            corruption,
                            level,
                            seed,
                            budget,
                            answers,
                            unanchored,
                            here,
                        )
                    )
                _check_nested(here)
    return cases


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--smoke", action="store_true", help="a short profile for checking")
    parser.add_argument("--seeds", type=int, default=3)
    args = parser.parse_args(argv)

    manifest = load_manifest()
    data_dir = ROOT / manifest["download_directory"]
    # Development and calibration only. The held-out split stays unopened.
    panels = [d for d in manifest["datasets"] if d["role"] in ("development", "calibration")]
    if args.smoke:
        panels = panels[:3]
    plan = SMOKE if args.smoke else PLAN
    seeds = range(1, (1 if args.smoke else args.seeds) + 1)

    work = args.out / "work"
    started = time.perf_counter()
    cases: list[Case] = []
    failures: list[str] = []
    for dataset in panels:
        try:
            cases.extend(run_dataset(dataset, data_dir, work, plan, seeds))
        except Exception as exc:
            failures.append(f"{dataset['id']}: {type(exc).__name__}: {exc}")
        print(f"  {dataset['id']}: {len(cases)} cases so far", flush=True)

    args.out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame([asdict(c) for c in cases]).to_csv(args.out / "cases.csv", index=False)
    (args.out / "run.json").write_text(
        json.dumps(_provenance(args, panels, plan, seeds, cases, failures, started), indent=2)
        + "\n"
    )
    print(f"\n{len(cases)} cases in {(time.perf_counter() - started) / 60:.1f} min -> {args.out}")
    if failures:
        print(f"failures: {len(failures)}")
        for line in failures:
            print(f"  {line}")
    return 0


def _provenance(args, panels, plan, seeds, cases, failures, started) -> dict:
    """Everything needed to say what produced these numbers."""
    return {
        "commit": _commit(),
        "paneldx_version": paneldx_version,
        "protocol_version": json.loads((ROOT / "validation/protocol/protocol.json").read_text())[
            "protocol_version"
        ],
        "python": platform.python_version(),
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "platform": platform.platform(),
        "profile": "smoke" if args.smoke else "full",
        "panels": [d["id"] for d in panels],
        "plan": {k: list(v) for k, v in plan.items()},
        "budgets": list(BUDGETS),
        "seeds": list(seeds),
        "cases": len(cases),
        "elapsed_seconds": round(time.perf_counter() - started, 1),
        "failures": failures,
        # The held-out split is not in `panels` and is not opened here.
        "held_out_opened": False,
    }


def _commit() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True, cwd=ROOT
        ).stdout.strip()
    except Exception:
        return "unknown"


if __name__ == "__main__":
    sys.exit(main())
