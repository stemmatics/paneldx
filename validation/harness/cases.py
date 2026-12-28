"""Run the corruption benchmark.

    python -m validation.harness.cases --profile development

Profiles set how much is run, not what it means: `smoke` for CI, `development`
for the full run, `publication` at 200 shuffles. No profile can select the
held-out split.

Writes run.json, cases.csv.gz, dataset_summary.csv, dataset_summary.json,
overall_summary.json, environment.json and failures.json to the output
directory.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import os
import platform
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from paneldx import (
    KeyValidationPolicy,
    validate_key,
)
from paneldx import (
    __version__ as paneldx_version,
)
from paneldx.review import Label, Review
from validation.harness import metrics
from validation.harness.corruptions import (
    CORRUPTIONS,
    DETERMINISTIC,
    Corrupted,
    rng_for,
    same_entity_partition,
)
from validation.manifest import (
    HELD_OUT_2_ROLES,
    HELD_OUT_3_ROLES,
    ROOT,
    held_out_3_digests,
    is_large,
    load_manifest,
    sha256_file,
)

PROTOCOL = ROOT / "validation" / "protocol" / "protocol.json"
RESULTS = ROOT / "validation" / "results" / "development" / "current"

FORBIDDEN_ROLES = frozenset({"held_out"})
# The locked splits (held_out_2, protocol 3.33.0; held_out_3, protocol 3.34.0)
# come from validation.manifest.LOCKED_ROLES. Not selectable by any profile here
# and refused by `main` outright; each is opened only by its own locked runner.

CASES_FILE = "cases.csv.gz"

# What a corruption is allowed to produce. Categories, not statuses: the
# protocol judges safety, and `fail` versus `inconclusive` is a question about
# which kind of safe stop was reached, not about whether the tool was right.
BROKEN_KEY = "broken_key"  # a safe stop is required; pass/warn is a miss
STRUCTURAL = "structural"  # a contradiction exists; `fail` is the right answer
KEY_CORRECT = "key_correct"  # the key still holds; `fail` is a false rejection
# A corruption that moved no rows. The key was never broken, so scoring the
# case as a broken key would credit or blame the tool for a panel it was right
# about. Recorded and excluded from every metric.
NO_EFFECT = "no_effect"
# A corruption of a feature, not of the key. The key check does not judge it;
# the future-information check does, in its own harness (Workstream D).
FUTURE_INFORMATION = "future_information"

EXPECTATION = {
    "future_information_injection": FUTURE_INFORMATION,
    "positional_rekey": BROKEN_KEY,
    "within_period_shuffle": BROKEN_KEY,
    "entity_merge": BROKEN_KEY,
    "entity_split": BROKEN_KEY,
    "partial_corruption": BROKEN_KEY,
    "late_window_damage": BROKEN_KEY,
    "duplicate_entity_periods": STRUCTURAL,
    "missing_entity_keys": KEY_CORRECT,
    "missing_time_values": KEY_CORRECT,
    "panel_attrition": KEY_CORRECT,
    "period_gaps": KEY_CORRECT,
    "invariant_column_removal": KEY_CORRECT,
    "feature_poor_panel": KEY_CORRECT,
}

PROFILES: dict[str, dict[str, Any]] = {
    # CI's smoke run uses what a default fetch downloads: no large raw archive.
    "smoke": {
        "roles": ["development"],
        "seeds": [0],
        "n_shuffles": 3,
        "ends_only": True,
        "skip_large": True,
    },
    "development": {
        "roles": ["development", "calibration"],
        "seeds": list(range(10)),
        "n_shuffles": 3,
        "ends_only": False,
    },
    "publication": {
        "roles": ["development", "calibration"],
        "seeds": list(range(10)),
        "n_shuffles": 200,
        "ends_only": False,
    },
    # The held-out split and the registered external panel, under protocol
    # 3.28.0. Identical to `publication` in every setting; only the roles
    # differ. Selecting it is not enough to run it - `--open-held-out` must be
    # passed as well, and the opening is stamped into run.json.
    "held_out": {
        "roles": ["held_out", "external"],
        "seeds": list(range(10)),
        "n_shuffles": 200,
        "ends_only": False,
    },
}


@dataclass
class Case:
    """One benchmark case, carrying enough provenance to rebuild it exactly."""

    dataset_id: str
    family_id: str
    role: str
    corruption: str
    level: float | int | None
    seed: int | None
    expectation: str
    correct_key: str
    time_column: str
    source_sha256: str
    generated_sha256: str
    duplicate_rate: float
    columns_changed: int
    achieved_level: int | float | None
    entities_affected: int
    rows_affected: int
    rows: int
    status: str
    reason: str
    n_entities: int
    evidence_frac: float
    # The contamination estimate and what gates it, per case, so criterion 4b
    # (within 0.05 of the planted level) and criterion 6 (clean estimate below
    # 0.05) can be read from the recorded run rather than recomputed.
    contaminated_fraction: float
    contaminated_low: float
    contaminated_high: float
    persistence_margin: float
    # The same case run a second time with a customer's anchor: twenty entities
    # the corruption left untouched, offered as confirmed. Every rate that reads
    # `outcome` can then be printed twice - the tool alone, and the tool given
    # something real to compare against. Blank where no anchor could be built.
    anchored_status: str
    anchored_reason: str
    anchored_outcome: str
    anchored_rise: float
    # The anchored run's own estimate. Recorded because criterion 4b reads the
    # estimate and nothing else: without these the anchored column of 4b was the
    # unanchored measurement relabelled, identical in every row by construction.
    anchored_fraction: float
    anchored_low: float
    anchored_high: float
    confirmed_entities: int
    runtime_seconds: float
    outcome: str
    anchor_reference_source: str = ""
    anchor_refusal: str = ""
    linkage_effect: str = ""


def frame_sha256(df: pd.DataFrame) -> str:
    """Digest of the exact bytes a corruption produced.

    Written through the CSV writer rather than hashing pandas internals so the
    value is reproducible from the file anyone else would export.
    """
    return hashlib.sha256(df.to_csv(index=False).encode()).hexdigest()


def expectation_for(corruption: str, duplicate_rate: float, limit: float) -> str:
    """What this case is allowed to report.

    `duplicate_entity_periods` is the one corruption whose category depends on
    the result rather than the recipe. Duplicating half a percent of rows
    leaves the duplicate rate under the tolerance, so the key is still correct
    and a `fail` would be a false rejection. Above the tolerance the same
    corruption is a contradiction and `fail` is the right answer.
    """
    if corruption == "duplicate_entity_periods":
        return STRUCTURAL if duplicate_rate > limit else KEY_CORRECT
    return EXPECTATION[corruption]


def achieved_what_was_asked(corrupted: Corrupted, level: float | int) -> bool:
    """Whether the corruption did what the level asked for.

    Three ways it may not have. A row corruption can move nothing; a column
    corruption can be asked for more columns than the panel has, in which case
    it returns the frame a lower level already produced; and a rekey can leave
    most rows with the entity they already had. Either way the case is a
    duplicate or a near no-op, and counting it would weight the panel twice or
    credit the tool for a key that was never broken.
    """
    if corrupted.minimum_effect is not None:
        return (corrupted.achieved_level or 0.0) >= corrupted.minimum_effect
    if corrupted.achieved_level is not None:
        return corrupted.achieved_level == level
    return corrupted.changed_anything


def outcome_of(expectation: str, status: str, reason: str | None = None) -> str:
    if expectation == NO_EFFECT:
        return "no_effect"
    if expectation == FUTURE_INFORMATION:
        return "not_judged_by_the_key_check"
    if expectation == BROKEN_KEY:
        if metrics.is_unsafe(status, reason):
            return "unsafe_acceptance"
        # `fail` keeps the vocabulary every earlier run used. `flagged` names
        # only the new case: a `warn` whose reason is evidence against the key.
        if status == "warn" and metrics.is_flagged(status, reason):
            return "flagged"
        return "safe_stop"
    if expectation == STRUCTURAL:
        return "detected" if status == "fail" else "missed_contradiction"
    return "false_rejection" if status == "fail" else "no_false_rejection"


def levels_for(spec: dict, ends_only: bool) -> list[float | int]:
    levels = list(spec["levels"])
    if ends_only and len(levels) > 2:
        return [levels[0], levels[-1]]
    return levels


def refuse_held_out_3(datasets: list[dict]) -> None:
    """No case of the benchmark is ever planned or loaded on a held_out_3 panel.

    `main` refuses the role through `refuse_gated`; this lock sits where every
    other caller (locked_final's Stage 1, the tests, a notebook) plans and loads.
    """
    locked = [d["id"] for d in datasets if d.get("role") in HELD_OUT_3_ROLES]
    if locked:
        raise SystemExit(
            f"refusing to plan or load held_out_3 panels: {', '.join(locked)}. "
            "Only the 0.7.0 locked runner opens them (protocol 3.34.0)."
        )


def refuse_held_out_3_bytes(digest: str, name: str) -> None:
    """The same lock on the file's bytes, whatever its manifest entry says."""
    if digest in held_out_3_digests():
        raise SystemExit(
            f"refusing to load {name}: its bytes are a registered held_out_3 panel "
            "(protocol 3.34.0)."
        )


def load_panel(dataset: dict, data_dir: Path) -> tuple[pd.DataFrame, str]:
    refuse_held_out_3([dataset])
    path = data_dir / dataset["file"]
    if not path.exists():
        raise SystemExit(
            f"{dataset['file']} has not been fetched. Run scripts/fetch_validation_data.py first."
        )
    digest = sha256_file(path)
    refuse_held_out_3_bytes(digest, dataset["file"])
    if digest != dataset["sha256"]:
        raise SystemExit(f"{dataset['file']} does not match its recorded sha256; refusing to run.")
    df = pd.read_csv(path, low_memory=False).drop(columns=dataset.get("drop_columns", []))
    return df, digest


def case_expectation(
    corrupted: Corrupted,
    name: str,
    level: float | int,
    duplicate_rate: float,
    limit: float,
    original: pd.DataFrame,
) -> tuple[str, str]:
    """What a corrupted case is allowed to report, and whether it regrouped rows.

    Returns (expectation, linkage_effect). Kept in one place so every harness
    that reruns the benchmark (the sensitivity study among them) scores a case
    exactly as this runner does.
    """
    expectation = expectation_for(name, duplicate_rate, limit)
    if not achieved_what_was_asked(corrupted, level):
        expectation = NO_EFFECT
    linkage_effect = ""
    if name in {"partial_corruption", "within_period_shuffle"}:
        preserved = same_entity_partition(original, corrupted.df, corrupted.key)
        linkage_effect = "grouping_preserved" if preserved else "grouping_changed"
        if preserved and corrupted.rows_affected:
            expectation = KEY_CORRECT
    return expectation, linkage_effect


def run_case(df, key, time_column, policy, n_shuffles) -> tuple[Any, float]:
    started = time.perf_counter()
    report = validate_key(df, key, time_column, policy=policy, n_shuffles=n_shuffles)
    return report, time.perf_counter() - started


# How many entities a customer is asked to confirm. Twenty is what review mode
# already asks for, and what the reference floor requires.
CONFIRMED_FOR_ANCHOR = 20


def untouched_entities(original, corrupted, key) -> np.ndarray:
    """Entities the corruption genuinely left alone.

    Not the surviving labels: a corruption that permutes labels within a period
    leaves every label in place, so intersecting label sets returns the whole
    panel. An entity is untouched only if every one of its rows still carries the
    label the original had at that row.
    """
    # A corruption that replaces the key entirely - a positional rekey invents
    # its own column - leaves nothing to compare row by row, and no entity in it
    # can honestly be called untouched.
    if len(original) != len(corrupted) or not set(key) <= set(original.columns):
        return np.array([])
    if len(key) != 1:
        # Review mode matches a single key column by its printed value. Every
        # panel in the manifest has a one-column key; a multi-column one would
        # need its own label form and is refused rather than guessed at.
        return np.array([])
    same = (original[key].to_numpy() == corrupted[key].to_numpy()).all(axis=1)
    # The raw key values, which is what review mode matches on. Entity codes are
    # internal and would silently match nothing.
    labels = corrupted[key[0]].astype(str)
    moved = set(labels[~same].unique())
    return np.array([e for e in labels.unique() if e not in moved])


def anchored_run(df, key, time_column, confirmed, policy, n_shuffles) -> dict:
    """The same case again, with confirmed entities offered through review mode.

    Deliberately the supported path rather than a reference built by hand here:
    what is measured is what a customer actually gets when an external source confirms twenty whole
    entity histories, including the re-fit that review mode performs.
    """
    blank = {
        "anchored_status": "",
        "anchored_reason": "",
        "anchored_outcome": "",
        "anchored_rise": float("nan"),
        "anchored_fraction": float("nan"),
        "anchored_low": float("nan"),
        "anchored_high": float("nan"),
        "confirmed_entities": 0,
        "anchor_reference_source": "",
        "anchor_refusal": "",
    }
    if len(confirmed) < CONFIRMED_FOR_ANCHOR:
        return blank
    picked = np.random.default_rng(0).choice(confirmed, size=CONFIRMED_FOR_ANCHOR, replace=False)
    review = Review(
        data_sha256="",
        key=tuple(key),
        time_col=time_column,
        labels=[
            Label(entity=str(e), periods=("", ""), answer="same", timestamp="", scope="history")
            for e in picked
        ],
    )
    try:
        report = validate_key(
            df, key, time_column, policy=policy, n_shuffles=n_shuffles, review=review
        )
    except Exception as exc:
        blank["anchor_refusal"] = f"anchor evaluation failed: {type(exc).__name__}: {exc}"
        return blank
    return {
        "anchored_status": report.status,
        "anchored_reason": reason_of(report),
        "anchored_outcome": "",
        "anchored_rise": _rounded(report.reference.rise),
        "anchored_fraction": _rounded(report.contamination.fraction),
        "anchored_low": _rounded(report.contamination.low),
        "anchored_high": _rounded(report.contamination.high),
        # How many of the offered labels the tool could actually use. Entity
        # merges map two labels onto one entity, so twenty confirmations can
        # arrive as seventeen and fall under the reference floor without saying
        # so. Recorded to make that visible per case.
        "confirmed_entities": int(report.review_confirmed or 0),
        "anchor_reference_source": report.reference.source if report.reference.usable else "",
        "anchor_refusal": report.review_refusal,
    }


def _anchored(fields: dict, expectation: str) -> dict:
    """Score the anchored run the same way the unanchored one is scored."""
    if fields["anchored_status"]:
        fields["anchored_outcome"] = outcome_of(
            expectation, fields["anchored_status"], fields["anchored_reason"]
        )
    return fields


def reason_of(report) -> str:
    # 0.4.0 has no reason codes; the field exists so the 0.5.0 comparison is a
    # column change rather than a schema change.
    return getattr(report, "reason", "")


def _rounded(value: float) -> float:
    """Six places, NaN kept as NaN so a missing estimate stays visibly missing."""
    return float(value) if not np.isfinite(value) else round(float(value), 6)


def _baseline_case(dataset, df, digest, common, policy, n_shuffles) -> Case:
    """The documented key, uncorrupted. A `fail` here is a false rejection."""
    report, seconds = run_case(
        df, list(dataset["entity_key"]), dataset["time_column"], policy, n_shuffles
    )
    return Case(
        **common,
        corruption="none",
        level=None,
        seed=None,
        expectation=KEY_CORRECT,
        generated_sha256=digest,
        duplicate_rate=round(report.duplicate_rate, 6),
        columns_changed=0,
        achieved_level=None,
        entities_affected=0,
        rows_affected=0,
        rows=len(df),
        status=report.status,
        reason=reason_of(report),
        n_entities=report.n_entities,
        evidence_frac=round(report.evidence_frac, 6),
        contaminated_fraction=_rounded(report.contamination.fraction),
        contaminated_low=_rounded(report.contamination.low),
        contaminated_high=_rounded(report.contamination.high),
        persistence_margin=_rounded(report.contamination.persistence_margin),
        **_anchored(
            anchored_run(
                df,
                list(dataset["entity_key"]),
                dataset["time_column"],
                df[dataset["entity_key"][0]].astype(str).unique()
                if len(dataset["entity_key"]) == 1
                else np.array([]),
                policy,
                n_shuffles,
            ),
            KEY_CORRECT,
        ),
        runtime_seconds=round(seconds, 4),
        outcome=outcome_of(KEY_CORRECT, report.status, report.reason),
    )


def _corrupted_case(corrupted, name, level, seed, common, policy, n_shuffles, original) -> Case:
    report, seconds = run_case(
        corrupted.df, corrupted.key, corrupted.time_column, policy, n_shuffles
    )
    expectation, linkage_effect = case_expectation(
        corrupted, name, level, report.duplicate_rate, policy.duplicate_cell_rate, original
    )
    return Case(
        **common,
        corruption=name,
        linkage_effect=linkage_effect,
        level=level,
        seed=seed,
        expectation=expectation,
        generated_sha256=frame_sha256(corrupted.df),
        duplicate_rate=round(report.duplicate_rate, 6),
        columns_changed=corrupted.columns_changed,
        achieved_level=corrupted.achieved_level,
        entities_affected=corrupted.entities_affected,
        rows_affected=corrupted.rows_affected,
        rows=len(corrupted.df),
        status=report.status,
        reason=reason_of(report),
        n_entities=report.n_entities,
        evidence_frac=round(report.evidence_frac, 6),
        contaminated_fraction=_rounded(report.contamination.fraction),
        contaminated_low=_rounded(report.contamination.low),
        contaminated_high=_rounded(report.contamination.high),
        persistence_margin=_rounded(report.contamination.persistence_margin),
        **_anchored(
            anchored_run(
                corrupted.df,
                corrupted.key,
                corrupted.time_column,
                untouched_entities(original, corrupted.df, corrupted.key),
                policy,
                n_shuffles,
            ),
            expectation,
        ),
        runtime_seconds=round(seconds, 4),
        outcome=outcome_of(expectation, report.status, report.reason),
    )


def _corruption_plan(dataset_id, specs, profile):
    """Yield (name, level, seed, rng) for every case a profile asks for.

    Flattening the three nested loops here keeps `_dataset_cases` to one level
    of iteration, and puts the seed rule — deterministic procedures run once —
    in one place.
    """
    for name, spec in specs.items():
        if name not in CORRUPTIONS:
            # Declared in the protocol ahead of its implementation. Recorded in
            # run.json by `declared_not_run`; neither a crash nor a silent gap.
            continue
        seeds = [0] if name in DETERMINISTIC else profile["seeds"]
        for level in levels_for(spec, profile["ends_only"]):
            for seed in seeds:
                yield name, level, seed, rng_for(dataset_id, name, level, seed)


def declared_not_run(protocol: dict) -> list[dict]:
    """Corruptions the protocol declares that this harness cannot yet run."""
    return [
        {"id": spec["id"], "implemented_in": spec.get("implemented_in", "unspecified")}
        for spec in protocol["corruption_tests"]
        if spec["id"] not in CORRUPTIONS
    ]


def _common_for(dataset: dict, digest: str) -> dict:
    return {
        "dataset_id": dataset["id"],
        "family_id": dataset["family_id"],
        "role": dataset["role"],
        "correct_key": "+".join(list(dataset["entity_key"])),
        "time_column": dataset["time_column"],
        "source_sha256": digest,
    }


def work_plan(datasets: list[dict], specs: dict, profile: dict) -> list[tuple]:
    """Every case to run, in the order the results are written.

    One item per case rather than per dataset. A dataset is not a unit of work:
    one panel here holds two thirds of the cost, so splitting by dataset would
    leave that panel's time as the floor however many workers there are.

    The position carried by each item is what the results are sorted back into,
    so the output does not depend on which worker finished first.
    """
    refuse_held_out_3(datasets)
    plan = []
    for dataset_index, dataset in enumerate(datasets):
        plan.append(((dataset_index, 0), dataset, None, None, None))
        for case_index, (name, level, seed, _rng) in enumerate(
            _corruption_plan(dataset["id"], specs, profile), start=1
        ):
            plan.append(((dataset_index, case_index), dataset, name, level, seed))
    return plan


# Set once per worker process by the initialiser, so the profile, policy and
# data directory are not pickled with every one of several thousand tasks.
_CONTEXT: dict = {}
# Panels loaded by this process, keyed by dataset id. A worker sees many cases
# from the same panel, and re-reading and re-hashing the file for each one
# would cost more than the case does.
_PANELS: dict = {}


def _init_worker(profile: dict, policy: KeyValidationPolicy, data_dir: Path) -> None:
    _CONTEXT.update(profile=profile, policy=policy, data_dir=data_dir)
    _PANELS.clear()


def _panel(dataset: dict) -> tuple[pd.DataFrame, str]:
    if dataset["id"] not in _PANELS:
        _PANELS[dataset["id"]] = load_panel(dataset, _CONTEXT["data_dir"])
    frame, digest = _PANELS[dataset["id"]]
    return frame, digest


def run_one(item: tuple) -> tuple[tuple, Case | None, str | None]:
    """One case, wherever it runs. Returns its position, its result, and any note.

    The seed comes from `rng_for(dataset, corruption, level, seed)`, which
    depends on nothing but those four values, so a case gives the same answer
    in any process and in any order.
    """
    position, dataset, name, level, seed = item
    profile, policy = _CONTEXT["profile"], _CONTEXT["policy"]
    df, digest = _panel(dataset)
    common = _common_for(dataset, digest)

    if name is None:
        return (
            position,
            _baseline_case(dataset, df, digest, common, policy, profile["n_shuffles"]),
            None,
        )

    key, time_column = list(dataset["entity_key"]), dataset["time_column"]
    rng = rng_for(dataset["id"], name, level, seed)
    try:
        corrupted = CORRUPTIONS[name](df, key, time_column, level, rng)
    except ValueError as error:  # a corruption this panel cannot express
        return position, None, f"  skip {dataset['id']}/{name}@{level}: {error}"
    return (
        position,
        _corrupted_case(corrupted, name, level, seed, common, policy, profile["n_shuffles"], df),
        None,
    )


def default_workers() -> int:
    """One fewer than the machine has, so the machine stays usable."""
    return max(1, (os.cpu_count() or 2) - 1)


def _results_in_order(plan: list[tuple], policy, profile, data_dir, workers: int) -> list[tuple]:
    if workers <= 1:
        _init_worker(profile, policy, data_dir)
        return [run_one(item) for item in plan]

    with ProcessPoolExecutor(
        max_workers=workers, initializer=_init_worker, initargs=(profile, policy, data_dir)
    ) as pool:
        # chunksize 1: the cases differ in cost by two orders of magnitude, and
        # handing out contiguous blocks would give one worker the expensive
        # panel and leave the rest idle.
        collected = list(pool.map(run_one, plan, chunksize=1))
    return sorted(collected, key=lambda result: result[0])


def build_cases(
    datasets, protocol, profile, policy, data_dir, progress=True, workers: int = 1
) -> list[Case]:
    """Every case for this profile, in the order a serial run would write them.

    Running the cases in parallel changes how long the run takes and nothing
    else: the results are sorted back into plan order before anything is
    written, and each case's randomness is derived from its own identity rather
    than from a stream shared with its neighbours.
    """
    specs = {spec["id"]: spec for spec in protocol["corruption_tests"]}
    missing = set(specs) - set(EXPECTATION)
    if missing:
        raise SystemExit(f"protocol.json lists corruptions with no expectation: {sorted(missing)}")

    plan = work_plan(datasets, specs, profile)
    results = _results_in_order(plan, policy, profile, data_dir, workers)

    cases: list[Case] = []
    produced: dict[str, int] = {}
    for (dataset_index, _), case, note in results:
        if note is not None:
            if progress:
                print(note)
            continue
        cases.append(case)
        name = datasets[dataset_index]["id"]
        produced[name] = produced.get(name, 0) + 1
    if progress:
        for dataset in datasets:
            print(f"  {dataset['id']}: {produced.get(dataset['id'], 0)} cases")
    return cases


def _broken_key_breakdown(broken: list[Case]) -> tuple[dict, dict, dict]:
    """(status, reason) pairs grouped by procedure, and summaries by procedure
    and by procedure and level. The pairs feed the reason-aware rates; the
    summaries count statuses and carry the flag rate beside them."""
    by_corruption: dict[str, list[tuple[str, str]]] = {}
    by_level: dict[str, dict[str, list[tuple[str, str]]]] = {}
    for case in broken:
        pair = (case.status, case.reason)
        by_corruption.setdefault(case.corruption, []).append(pair)
        label = "full" if case.level is None else str(case.level)
        by_level.setdefault(case.corruption, {}).setdefault(label, []).append(pair)

    per_corruption = {
        corruption: _summary_with_flags(pairs)
        for corruption, pairs in sorted(by_corruption.items())
    }
    per_level = {
        corruption: {label: _summary_with_flags(pairs) for label, pairs in levels.items()}
        for corruption, levels in by_level.items()
    }
    return by_corruption, per_corruption, per_level


def _summary_with_flags(pairs: list[tuple[str, str]]) -> dict:
    """The status counts, with the reason-aware rates written beside them.

    `unsafe_acceptance_rate` here counts a `warn` on evidence against the key
    as a safe stop, which the bare status counts cannot express. The old
    status-only figure is kept as `unsafe_acceptance_rate_status_only` so a
    comparison with v0.5.0, which had no reasons, reads like for like.
    """
    summary = metrics.summarise(status for status, _ in pairs)
    runs = summary["runs"]
    if not runs:
        return {**summary, "flag_rate": None, "unsafe_acceptance_rate_status_only": None}
    unsafe = sum(metrics.is_unsafe(status, reason) for status, reason in pairs)
    flagged = sum(metrics.is_flagged(status, reason) for status, reason in pairs)
    return {
        **summary,
        "unsafe_acceptance_rate_status_only": summary["unsafe_acceptance_rate"],
        "unsafe_acceptance_rate": unsafe / runs,
        "flag_rate": flagged / runs,
    }


def _sensitivity_curve(rows: list[Case]) -> dict:
    """Unsafe acceptance against corrupted fraction, for one dataset.

    Reason-aware: a `warn` on evidence against the key is a flag, not an
    acceptance, so the curve can fall when the engine learns to flag rather
    than only when it learns to reject.
    """
    partial = [
        c for c in rows if c.corruption == "partial_corruption" and c.expectation == BROKEN_KEY
    ]
    curve: dict[float, float] = {}
    for value in sorted({float(c.level) for c in partial if c.level is not None}):
        at_level = [c for c in partial if c.level == value]
        if at_level:
            unsafe = sum(metrics.is_unsafe(c.status, c.reason) for c in at_level)
            curve[value] = unsafe / len(at_level)
    return metrics.sensitivity(curve)


def _procedure_groups(cases: list[Case]) -> dict[str, list[tuple[str, str]]]:
    """(status, reason) pairs grouped by corruption procedure, with the
    uncorrupted case as its own group so it counts once rather than not at all.
    The reason travels with the status because a `warn` on evidence against
    the key is scored differently from a `warn` on thin evidence for it."""
    groups: dict[str, list[tuple[str, str]]] = {}
    for case in cases:
        groups.setdefault(case.corruption, []).append((case.status, case.reason))
    return groups


def _dataset_outcomes(broken, correct, structural) -> dict:
    """Counts of the three ways a case can go wrong, for one dataset."""
    return {
        "false_rejections_when_key_correct": sum(
            1 for c in correct if c.outcome == "false_rejection"
        ),
        "unsafe_acceptances_when_key_broken": sum(
            1 for c in broken if c.outcome == "unsafe_acceptance"
        ),
        "missed_contradictions": sum(1 for c in structural if c.outcome == "missed_contradiction"),
    }


def _dataset_summary(dataset_id: str, rows: list[Case]) -> dict:
    broken = [c for c in rows if c.expectation == BROKEN_KEY]
    correct = [c for c in rows if c.expectation == KEY_CORRECT]
    structural = [c for c in rows if c.expectation == STRUCTURAL]
    scored = [c for c in rows if c.expectation != NO_EFFECT]
    baseline = next(c for c in rows if c.corruption == "none")
    by_corruption, per_corruption, per_level = _broken_key_breakdown(broken)

    return {
        "dataset_id": dataset_id,
        "family_id": rows[0].family_id,
        "role": rows[0].role,
        "documented_key_status": baseline.status,
        "documented_key_reason": baseline.reason,
        "false_rejection_on_documented_key": baseline.status == "fail",
        # The primary figures weight each corruption procedure equally. The
        # case-weighted mixtures are kept beside them to reconcile with counts.
        "broken_key_unsafe_acceptance": metrics.unsafe_acceptance(by_corruption),
        "broken_key_flag_rate": metrics.flag_rate(by_corruption),
        "inconclusive_rate": metrics.inconclusive_rate(_procedure_groups(scored)),
        # The abstention rate over the same cases, with the same weighting, as
        # broken_key_unsafe_acceptance: the two only mean something together.
        "broken_key_inconclusive_rate": metrics.inconclusive_rate(by_corruption),
        # Reason-aware like every other unsafe-acceptance figure: a warn naming
        # damage is a flag, not an acceptance (pre-release review of 0.7.0).
        "broken_key": _summary_with_flags([(c.status, c.reason) for c in broken]),
        "broken_key_by_corruption": per_corruption,
        "broken_key_by_level": per_level,
        "correct_key_degraded": metrics.summarise(c.status for c in correct),
        "structural": metrics.summarise(c.status for c in structural),
        **_dataset_outcomes(broken, correct, structural),
        "partial_corruption_sensitivity": _sensitivity_curve(rows),
        "median_runtime_seconds": float(np.median([c.runtime_seconds for c in rows])),
        "cases": len(rows),
    }


def dataset_summaries(cases: list[Case]) -> list[dict]:
    by_dataset: dict[str, list[Case]] = {}
    for case in cases:
        by_dataset.setdefault(case.dataset_id, []).append(case)
    return [_dataset_summary(name, rows) for name, rows in sorted(by_dataset.items())]


def _false_rejection(summaries: list[dict], families: dict[str, str], seed: int) -> dict:
    """Wilson where each family gives one binary outcome, bootstrap otherwise.

    A family holding two datasets averages to 0.5, and there is no such thing
    as half a success, so the count cannot simply be rounded into shape.
    """
    per_family = metrics.by_family(
        {s["dataset_id"]: float(s["false_rejection_on_documented_key"]) for s in summaries},
        families,
    )
    if all(value in (0.0, 1.0) for value in per_family.values()):
        return {
            **metrics.wilson_interval(int(sum(per_family.values())), len(per_family)),
            "method": "wilson",
            "note": "one binary outcome per family, so Wilson applies here and nowhere else",
        }
    return {
        **metrics.bootstrap_interval(list(per_family.values()), seed=seed),
        "method": "bootstrap",
        "note": "a family holds more than one dataset, so its value is not binary",
    }


def _status_mixes(cases: list[Case]) -> dict:
    return {
        "correct_key_degraded_status_mix": metrics.summarise(
            c.status for c in cases if c.expectation == KEY_CORRECT
        ),
        "broken_key_status_mix": metrics.summarise(
            c.status for c in cases if c.expectation == BROKEN_KEY
        ),
        "structural_status_mix": metrics.summarise(
            c.status for c in cases if c.expectation == STRUCTURAL
        ),
        "broken_key_by_corruption": {
            corruption: metrics.summarise(
                c.status
                for c in cases
                if c.expectation == BROKEN_KEY and c.corruption == corruption
            )
            for corruption in sorted({c.corruption for c in cases if c.expectation == BROKEN_KEY})
        },
    }


def _family_rate(summaries: list[dict], field: str, seed: int, note: str) -> dict:
    """A per-dataset rate collapsed to families, with its bootstrap interval."""
    families = {s["dataset_id"]: s["family_id"] for s in summaries}
    per_dataset = {s["dataset_id"]: s[field] for s in summaries}
    return {
        **metrics.bootstrap_interval(
            list(metrics.by_family(per_dataset, families).values()), seed=seed
        ),
        "weighting": "corruption procedure, then dataset, then family",
        "note": note,
    }


def overall(summaries: list[dict], cases: list[Case], seed: int = 0) -> dict:
    families = {s["dataset_id"]: s["family_id"] for s in summaries}
    per_dataset = {s["dataset_id"]: s["broken_key_unsafe_acceptance"] for s in summaries}
    case_weighted = _summary_with_flags(
        [(c.status, c.reason) for c in cases if c.expectation == BROKEN_KEY]
    )

    return {
        "datasets": len(summaries),
        "families": len(set(families.values())),
        "cases": len(cases),
        "statistical_unit": "family, over corruption-procedure means",
        "cases_excluded_no_effect": sum(1 for c in cases if c.expectation == NO_EFFECT),
        "documented_key_false_rejection": {
            **_false_rejection(summaries, families, seed),
            "datasets": sorted(
                s["dataset_id"] for s in summaries if s["false_rejection_on_documented_key"]
            ),
        },
        "broken_key_unsafe_acceptance": {
            **metrics.bootstrap_interval(
                list(metrics.by_family(per_dataset, families).values()), seed=seed
            ),
            "weighting": "corruption procedure, then dataset, then family",
            "note": (
                "Each corruption procedure contributes equally within a dataset, so the rate "
                "does not depend on how many levels a procedure declares."
            ),
        },
        "inconclusive_rate": _family_rate(
            summaries,
            "inconclusive_rate",
            seed,
            "Reported whenever an error rate is: both rates fall when the tool declines to "
            "judge, and only one of them looks like an improvement.",
        ),
        "broken_key_inconclusive_rate": _family_rate(
            summaries,
            "broken_key_inconclusive_rate",
            seed,
            "Over the broken-key cases only, the population of "
            "broken_key_unsafe_acceptance; inconclusive_rate covers every scored case.",
        ),
        "broken_key_unsafe_acceptance_case_weighted": {
            "rate": case_weighted["unsafe_acceptance_rate"],
            "note": (
                "Every case weighted equally, so procedures with more levels dominate. "
                "Reported for reconciliation with the raw counts, not for quoting."
            ),
        },
        **_status_mixes(cases),
    }


def environment(profile_name: str, profile: dict) -> dict:
    return {
        "paneldx_version": paneldx_version,
        "python": platform.python_version(),
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "platform": platform.platform(),
        "profile": profile_name,
        "n_shuffles": profile["n_shuffles"],
        "seeds": profile["seeds"],
        "roles": profile["roles"],
    }


def write_results(out_dir: Path, run: dict, cases, summaries, summary, env, failures) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "run.json").write_text(json.dumps(run, indent=2) + "\n")
    (out_dir / "dataset_summary.csv").write_text(_summary_csv(summaries))
    # The CSV is a flat view for reading; the JSON keeps the per-procedure and
    # per-level breakdowns the protocol says are published.
    (out_dir / "dataset_summary.json").write_text(json.dumps(summaries, indent=2) + "\n")
    (out_dir / "overall_summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    (out_dir / "environment.json").write_text(json.dumps(env, indent=2) + "\n")
    (out_dir / "failures.json").write_text(json.dumps(failures, indent=2) + "\n")
    if not cases:
        return
    # Gzipped because it is the one file that grows with the run: several
    # thousand rows, and it is committed. pandas and the csv module both read
    # it directly, so nothing downstream has to know.
    with gzip.open(out_dir / CASES_FILE, "wt", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(asdict(cases[0])))
        writer.writeheader()
        writer.writerows(asdict(case) for case in cases)


def _summary_csv(summaries: list[dict]) -> str:
    """One row per dataset, carrying the primary rates rather than the raw mix.

    `broken_key_unsafe_acceptance` and `inconclusive_rate` are the
    procedure-weighted figures the protocol defines. The four counts beside
    them are case counts, and the case-weighted rate they imply is not the same
    number; publishing that one here made the CSV disagree with
    overall_summary.json.
    """
    fields = [
        "dataset_id",
        "family_id",
        "role",
        "documented_key_status",
        "false_rejection_on_documented_key",
        "broken_key_pass",
        "broken_key_warn",
        "broken_key_inconclusive",
        "broken_key_fail",
        "broken_key_unsafe_acceptance_rate",
        "broken_key_inconclusive_rate",
        "inconclusive_rate",
        "correct_key_false_rejections",
        "missed_contradictions",
        "sensitivity_ok",
        "median_runtime_seconds",
        "cases",
    ]
    lines = [",".join(fields)]
    for s in summaries:
        broken = s["broken_key"]
        lines.append(
            ",".join(
                str(value)
                for value in [
                    s["dataset_id"],
                    s["family_id"],
                    s["role"],
                    s["documented_key_status"],
                    s["false_rejection_on_documented_key"],
                    broken["pass"],
                    broken["warn"],
                    broken["inconclusive"],
                    broken["fail"],
                    s["broken_key_unsafe_acceptance"],
                    s.get("broken_key_inconclusive_rate", ""),
                    s["inconclusive_rate"],
                    s["false_rejections_when_key_correct"],
                    s["missed_contradictions"],
                    s["partial_corruption_sensitivity"]["ok"],
                    round(s["median_runtime_seconds"], 4),
                    s["cases"],
                ]
            )
        )
    return "\n".join(lines) + "\n"


def collect_failures(cases: list[Case], summaries: list[dict]) -> dict:
    """Everything that went wrong, kept rather than filtered out."""
    return {
        "note": "Every miss from the run, recorded rather than filtered out.",
        "false_rejections_on_documented_keys": [
            s["dataset_id"] for s in summaries if s["false_rejection_on_documented_key"]
        ],
        "unsafe_acceptances": [
            {
                "dataset_id": c.dataset_id,
                "corruption": c.corruption,
                "level": c.level,
                "seed": c.seed,
                "status": c.status,
            }
            for c in cases
            if c.outcome == "unsafe_acceptance"
        ],
        "false_rejections_when_key_correct": [
            {
                "dataset_id": c.dataset_id,
                "corruption": c.corruption,
                "level": c.level,
                "seed": c.seed,
            }
            for c in cases
            if c.outcome == "false_rejection"
        ],
        "missed_contradictions": [
            {
                "dataset_id": c.dataset_id,
                "corruption": c.corruption,
                "level": c.level,
                "seed": c.seed,
                "status": c.status,
            }
            for c in cases
            if c.outcome == "missed_contradiction"
        ],
        "excluded_no_effect": [
            {
                "dataset_id": c.dataset_id,
                "corruption": c.corruption,
                "level": c.level,
                "seed": c.seed,
            }
            for c in cases
            if c.expectation == NO_EFFECT
        ],
        "sensitivity_failures": [
            {"dataset_id": s["dataset_id"], "curve": s["partial_corruption_sensitivity"]}
            for s in summaries
            if s["partial_corruption_sensitivity"]["ok"] is False
        ],
    }


def run_record(args, protocol, manifest, policy, datasets, cases, started) -> dict:
    """What the run was, beside what it found.

    `elapsed_seconds` is the one field here that a worker count changes; every
    other field is a property of the profile, the manifest and the results.
    """
    return {
        "profile": args.profile,
        "protocol_version": protocol["protocol_version"],
        "manifest_version": manifest["manifest_version"],
        "paneldx_version": paneldx_version,
        "policy": {f: getattr(policy, f) for f in policy.__dataclass_fields__},
        "held_out_excluded": sorted(
            d["id"]
            for d in manifest["datasets"]
            if d["role"] in FORBIDDEN_ROLES and d["id"] not in {x["id"] for x in datasets}
        ),
        # When the held-out split is in this run, say so and say when. Absent
        # otherwise, so a development run never carries the key.
        **(
            {
                "held_out_opened_at": datetime.now(UTC).isoformat(timespec="seconds"),
                "held_out_opened_under": "protocol 3.28.0",
                "held_out_panels": sorted(d["id"] for d in datasets if d["role"] == "held_out"),
            }
            if any(d["role"] in FORBIDDEN_ROLES for d in datasets)
            else {}
        ),
        "datasets": [d["id"] for d in datasets],
        "cases": len(cases),
        "cases_excluded_no_effect": sum(1 for c in cases if c.expectation == NO_EFFECT),
        "corruptions_declared_not_run": declared_not_run(protocol),
        "workers": args.workers,
        "elapsed_seconds": round(time.time() - started, 1),
    }


def refuse_gated(datasets: list[dict], open_held_out: bool) -> None:
    """The held-out split needs its flag; the locked split is never run here.

    No profile selects the locked split (protocol 3.33.0); this is the second lock.
    """
    locked = [d["id"] for d in datasets if d["role"] in HELD_OUT_2_ROLES]
    if locked:
        raise SystemExit(
            f"refusing to run the locked final test's panels here: {', '.join(locked)}. "
            "They run once, through validation/harness/locked_final.py --open-held-out-2."
        )
    locked = [d["id"] for d in datasets if d["role"] in HELD_OUT_3_ROLES]
    if locked:
        raise SystemExit(
            f"refusing to run the 0.7.0 locked test's panels (held_out_3) here: "
            f"{', '.join(locked)}. Only the 0.7.0 locked runner opens them (protocol 3.34.0)."
        )
    opened = [d["id"] for d in datasets if d["role"] in FORBIDDEN_ROLES]
    if opened and not open_held_out:
        raise SystemExit(
            f"refusing to run on held-out data: {', '.join(opened)}. "
            f"Pass --open-held-out only under a recorded plan (protocol 3.28.0)."
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--profile", choices=sorted(PROFILES), default="development")
    parser.add_argument(
        "--open-held-out",
        action="store_true",
        help="permit the held-out split. Protocol 3.28.0 allows this once, after it was "
        "recorded; the opening is written into run.json",
    )
    parser.add_argument("--out", type=Path, default=RESULTS)
    parser.add_argument("--quiet", action="store_true")
    parser.add_argument(
        "--workers",
        type=int,
        default=default_workers(),
        metavar="N",
        help="processes to run cases in (default: one fewer than the machine has). "
        "1 runs everything in this process, for debugging a failure.",
    )
    args = parser.parse_args(argv)
    if args.workers < 1:
        parser.error("--workers must be at least 1")

    profile = PROFILES[args.profile]
    protocol = json.loads(PROTOCOL.read_text())
    manifest = load_manifest()
    data_dir = ROOT / manifest["download_directory"]

    datasets = [d for d in manifest["datasets"] if d["role"] in profile["roles"]]
    if profile.get("skip_large"):
        datasets = [d for d in datasets if not is_large(d)]
    refuse_gated(datasets, args.open_held_out)

    policy = KeyValidationPolicy()
    if not args.quiet:
        print(
            f"profile {args.profile}: {len(datasets)} datasets, "
            f"n_shuffles={profile['n_shuffles']}, workers={args.workers}"
        )

    started = time.time()
    cases = build_cases(datasets, protocol, profile, policy, data_dir, not args.quiet, args.workers)
    summaries = dataset_summaries(cases)
    summary = overall(summaries, cases)
    env = environment(args.profile, profile)
    failures = collect_failures(cases, summaries)

    run = run_record(args, protocol, manifest, policy, datasets, cases, started)
    write_results(args.out, run, cases, summaries, summary, env, failures)

    if not args.quiet:
        print(f"\n{len(cases)} cases in {run['elapsed_seconds']}s -> {args.out}")
        print(f"documented keys failed: {failures['false_rejections_on_documented_keys']}")
        print(f"unsafe acceptances: {len(failures['unsafe_acceptances'])}")
        rejections = len(failures["false_rejections_when_key_correct"])
        print(f"false rejections on correct keys: {rejections}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
