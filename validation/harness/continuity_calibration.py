"""Choose the entity-continuity thresholds, under a grid frozen in advance.

    python -m validation.harness.continuity_calibration

The grid, the metrics and the selection rule live in
validation/protocol/calibration_grid_0.6.0b.json and were written before this
ran. It supersedes the 3.6.0 run on calibration_grid_0.6.0.json, whose count
statistic is deprecated; that result stays on record.

Measurement happens once per case under a policy that judges nothing, and each
grid point then re-reads that measurement, which is what makes 27 points
affordable.

This is a separate module from `calibration.py`. That one reproduces the 0.5.0
calibration, whose grid varied thresholds 0.6.0 removed; the two are not
comparable and merging them would suggest they were.
"""

from __future__ import annotations

import json
import sys
from dataclasses import asdict, dataclass
from itertools import product

import numpy as np
import pandas as pd

from paneldx import KeyValidationPolicy, validate_key
from paneldx.classify import key_status
from validation.harness import metrics
from validation.harness.cases import BROKEN_KEY, EXPECTATION, KEY_CORRECT, NO_EFFECT, levels_for
from validation.harness.corruptions import CORRUPTIONS, DETERMINISTIC, rng_for
from validation.manifest import GATED_ROLES, ROOT, load_manifest

GRID = ROOT / "validation" / "protocol" / "calibration_grid_0.6.0b.json"
PROTOCOL = ROOT / "validation" / "protocol" / "protocol.json"
OUT = ROOT / "validation" / "results" / "calibration" / "v0.6.0b"


@dataclass
class Reading:
    """One measured case, in the form every grid point re-reads."""

    dataset_id: str
    family_id: str
    corruption: str
    level: float | int | None
    seed: int
    expectation: str
    settled: str | None
    settled_reason: str | None
    discontinuous_share: float
    contaminated_fraction: float
    contaminated_low: float
    contaminated_identifiable: bool
    persistence_margin: float
    evidence_frac: float
    evidence: float
    n_usable_cols: int
    corroborated: bool


class _Contamination:
    """The three numbers the verdict rules read, rebuilt from a Reading."""

    def __init__(self, reading: Reading):
        self.fraction = reading.contaminated_fraction
        self.low = reading.contaminated_low
        self.identifiable = reading.contaminated_identifiable
        self._margin = reading.persistence_margin

    @property
    def measured(self) -> bool:
        return bool(np.isfinite(self.fraction))

    @property
    def persistence_margin(self) -> float:
        return self._margin


class _Report:
    """The fields `key_status` reads, rebuilt from a Reading."""

    def __init__(self, reading: Reading):
        self.discontinuous_share = reading.discontinuous_share
        self.contamination = _Contamination(reading)
        self.evidence_frac = reading.evidence_frac
        self.evidence = reading.evidence
        self.n_usable_cols = reading.n_usable_cols
        self.invariant_cols = ["x"] if reading.corroborated else []
        self.monotone_cols: list[str] = []


def verdict_under(reading: Reading, policy: KeyValidationPolicy) -> tuple[str, str | None]:
    """A case settled before measurement keeps its verdict; the rest re-read."""
    if reading.settled is not None:
        return reading.settled, reading.settled_reason
    status, reason = key_status(_Report(reading), policy)
    return str(status), str(reason)


def _read_case(frame, key, time_column, dataset, corruption, level, seed, policy) -> Reading:
    report = validate_key(frame, key, time_column, policy=policy)
    return Reading(
        dataset_id=dataset["id"],
        family_id=dataset["family_id"],
        corruption=corruption,
        level=level,
        seed=seed,
        expectation=EXPECTATION.get(corruption, KEY_CORRECT)
        if corruption != "none"
        else KEY_CORRECT,
        settled=None if report.was_measured else report.status,
        settled_reason=None if report.was_measured else report.reason,
        discontinuous_share=report.discontinuous_share,
        contaminated_fraction=report.contamination.fraction,
        contaminated_low=report.contamination.low,
        contaminated_identifiable=report.contamination.identifiable,
        persistence_margin=report.contamination.persistence_margin,
        evidence_frac=report.evidence_frac,
        evidence=report.evidence,
        n_usable_cols=report.n_usable_cols,
        corroborated=bool(report.invariant_cols or report.monotone_cols),
    )


def _permissive(grid) -> KeyValidationPolicy:
    """A policy that measures and decides nothing.

    The continuity thresholds are pushed out of range rather than left at their
    defaults, so a permissive measurement cannot settle a case the grid is
    supposed to decide.
    """
    return KeyValidationPolicy(
        minimum_entities=1,
        minimum_usable_columns=1,
        # Never reached: the readings are re-scored, and a permissive
        # measurement must not settle anything the grid should decide.
        fail_discontinuous_share=1.01,
        warn_discontinuous_share=1.01,
        fail_contaminated_low=1.01,
        warn_contaminated_fraction=1.01,
    )


def _worth_scoring(corrupted) -> bool:
    """Whether the corruption did enough to be a case at all."""
    if corrupted.minimum_effect is not None:
        return bool((corrupted.achieved_level or 0.0) >= corrupted.minimum_effect)
    return bool(corrupted.changed_anything)


def _dataset_readings(dataset, specs, grid, data_dir, policy) -> list[Reading]:
    frame = pd.read_csv(data_dir / dataset["file"]).drop(columns=dataset.get("drop_columns", []))
    key = dataset["entity_key"]
    key = key if isinstance(key, list) else [key]
    time_column = dataset["time_column"]

    out = [_read_case(frame, key, time_column, dataset, "none", None, 0, policy)]
    for name, spec in specs.items():
        if name not in CORRUPTIONS:
            continue
        seeds = [0] if name in DETERMINISTIC else grid["seeds"]
        for level in levels_for(spec, ends_only=False):
            for seed in seeds:
                rng = rng_for(dataset["id"], name, level, seed)
                corrupted = CORRUPTIONS[name](frame, key, time_column, level, rng)
                if not _worth_scoring(corrupted):
                    continue
                out.append(
                    _read_case(
                        corrupted.df,
                        corrupted.key,
                        corrupted.time_column,
                        dataset,
                        name,
                        level,
                        seed,
                        policy,
                    )
                )
    return out


def collect(datasets, protocol, grid, data_dir, progress=True) -> list[Reading]:
    """One measurement per case, under a policy that judges nothing."""
    policy = _permissive(grid)
    specs = {spec["id"]: spec for spec in protocol["corruption_tests"]}

    out: list[Reading] = []
    for dataset in datasets:
        out.extend(_dataset_readings(dataset, specs, grid, data_dir, policy))
        if progress:
            print(f"  measured {dataset['id']}")
    return out


def _family_mean(pairs, families, predicate, scorer) -> float | None:
    """Averaged within a dataset, then within a family, as the protocol says."""
    by_dataset: dict[str, list[float]] = {}
    for reading, (status, reason) in pairs:
        if predicate(reading):
            by_dataset.setdefault(reading.dataset_id, []).append(float(scorer(status, reason)))
    if not by_dataset:
        return None
    by_family: dict[str, list[float]] = {}
    for dataset_id, values in by_dataset.items():
        by_family.setdefault(families[dataset_id], []).append(float(np.mean(values)))
    return float(np.mean([np.mean(v) for v in by_family.values()]))


def score(readings: list[Reading], thresholds: dict, families: dict) -> dict:
    policy = KeyValidationPolicy(
        fail_contaminated_low=thresholds["fail_contaminated_low"],
        warn_contaminated_fraction=thresholds["warn_contaminated_fraction"],
        stranger_persistence_margin=thresholds["stranger_persistence_margin"],
    )
    pairs = [(r, verdict_under(r, policy)) for r in readings if r.expectation != NO_EFFECT]

    def broken(reading: Reading) -> bool:
        return reading.expectation == BROKEN_KEY

    rejected = [float(status == "fail") for r, (status, _) in pairs if r.expectation == KEY_CORRECT]
    inconclusive = [float(status == "inconclusive") for _, (status, _) in pairs]
    return {
        **thresholds,
        "unsafe_acceptance": _family_mean(pairs, families, broken, metrics.is_unsafe),
        "flag_rate": _family_mean(pairs, families, broken, metrics.is_flagged),
        "false_rejection": float(np.mean(rejected)) if rejected else 0.0,
        "inconclusive": float(np.mean(inconclusive)),
    }


def grid_points(grid: dict) -> list[dict]:
    fields = sorted(grid["grid"])
    points = []
    for values in product(*(grid["grid"][field] for field in fields)):
        point = dict(zip(fields, values, strict=True))
        if point["warn_contaminated_fraction"] >= point["fail_contaminated_low"]:
            continue
        points.append(point)
    return points


def rank(scores: list[dict], provisional: dict) -> list[dict]:
    """The recorded lexicographic order. False rejection is a hard constraint."""
    allowed = [s for s in scores if s["false_rejection"] == 0.0] or scores
    fields = ("fail_contaminated_low", "warn_contaminated_fraction", "stranger_persistence_margin")
    return sorted(
        allowed,
        key=lambda s: (
            s["unsafe_acceptance"] if s["unsafe_acceptance"] is not None else 1.0,
            -(s["flag_rate"] if s["flag_rate"] is not None else 0.0),
            s["inconclusive"],
            sum(s[f] != provisional[f] for f in fields),
            tuple(s[f] for f in fields),
        ),
    )


READINGS = OUT / "readings.jsonl"


def _cached_readings(datasets, protocol, grid, data_dir) -> list[Reading]:
    """Measure once and keep the readings on disk.

    The measurement is the expensive half. Writing it out means a defect in
    the scoring - which happened - costs a rerun of the scoring, not another
    fifty minutes of measurement, and a reviewer can re-score the same readings
    under a different grid.
    """
    if READINGS.exists():
        rows = [json.loads(line) for line in READINGS.read_text().splitlines() if line.strip()]
        print(f"re-using {len(rows)} readings from {READINGS.relative_to(ROOT)}")
        return [Reading(**row) for row in rows]
    readings = collect(datasets, protocol, grid, data_dir)
    OUT.mkdir(parents=True, exist_ok=True)
    with READINGS.open("w") as handle:
        for reading in readings:
            handle.write(json.dumps(asdict(reading)) + "\n")
    return readings


def main(argv: list[str] | None = None) -> int:
    grid = json.loads(GRID.read_text())
    protocol = json.loads(PROTOCOL.read_text())
    manifest = load_manifest()
    data_dir = ROOT / manifest["download_directory"]

    datasets = [d for d in manifest["datasets"] if d["id"] in grid["datasets"]]
    if {d["id"] for d in datasets} != set(grid["datasets"]):
        print("the frozen calibration datasets are not all registered", file=sys.stderr)
        return 1
    opened = [d["id"] for d in datasets if d["role"] in GATED_ROLES | {"external"}]
    if opened:  # pragma: no cover - the grid names calibration datasets only
        print(f"refusing to open {opened}", file=sys.stderr)
        return 1

    print(f"calibration split: {len(datasets)} datasets, {len(grid_points(grid))} grid points")
    readings = _cached_readings(datasets, protocol, grid, data_dir)
    families = {d["id"]: d["family_id"] for d in datasets}

    scores = [score(readings, point, families) for point in grid_points(grid)]
    ordered = rank(scores, grid["provisional_defaults"])
    chosen = ordered[0]

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "calibration.json").write_text(
        json.dumps(
            {
                "protocol_version": protocol["protocol_version"],
                "grid_frozen_on": grid["frozen_on"],
                "split": "calibration",
                "datasets": sorted(d["id"] for d in datasets),
                "cases_measured": len(readings),
                "selection_order": grid["selection_order"],
                "provisional_defaults": grid["provisional_defaults"],
                "chosen": chosen,
                "runners_up": ordered[1:6],
                "all_points": scores,
            },
            indent=2,
        )
        + "\n"
    )
    print(f"\nchosen: {chosen}")
    print(f"wrote {OUT.relative_to(ROOT)}/calibration.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
