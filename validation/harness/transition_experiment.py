"""The transition-level separability experiment, exactly as protocol 3.26.0 declares.

Nothing here is tuned. Features, datasets, damage levels, controls, seeds and
every gate were recorded before the first case ran, and the run reports against
them. Row provenance is used in one place only - after the fit, to score it.
"""

from __future__ import annotations

import argparse
import json
import platform
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import rankdata  # type: ignore[import-untyped]

from paneldx import __version__ as paneldx_version
from paneldx.keys import _usable_columns, entity_key
from paneldx.transitions import fit_transition_mixture, stranger_features, transition_features
from validation.harness.cases import load_panel
from validation.harness.corruptions import CORRUPTIONS, rng_for
from validation.manifest import ROOT, load_manifest

DAMAGE = (0.0, 0.1, 0.2, 0.5)
# The key stays correct under these. Any damage reported is a false positive.
CONTROLS = {
    "missing_entity_keys": 0.1,
    "missing_time_values": 0.1,
    "period_gaps": 0.1,
    "panel_attrition": 0.1,
}
SEEDS = (1, 2, 3, 4, 5)
CUSTOMER_PANELS = ("online_retail_ii", "electricity_load")
# A transition is called wrong when its posterior of being a stranger passes this.
CALL = 0.5


@dataclass
class Case:
    dataset_id: str
    condition: str  # "damage" or "control"
    corruption: str
    level: float
    seed: int
    transitions: int = 0
    unmeasurable: int = 0
    strangers: int = 0
    converged: bool = False
    estimated_share: float = float("nan")
    called_wrong_share: float = float("nan")
    truly_wrong_share: float = float("nan")
    auroc: float = float("nan")
    seconds: float = 0.0
    note: str = ""


def auroc(score: np.ndarray, truth: np.ndarray) -> float:
    pos, neg = score[truth], score[~truth]
    if not len(pos) or not len(neg):
        return float("nan")
    ranks = np.asarray(rankdata(np.concatenate([pos, neg])))
    hits = float(ranks[: len(pos)].sum() - len(pos) * (len(pos) + 1) / 2)
    return hits / (len(pos) * len(neg))


def run_one(dataset, base, corruption, level, seed, condition) -> Case:
    key, tc = list(dataset["entity_key"]), dataset["time_column"]
    started = time.perf_counter()
    if corruption == "none":
        frame = base
    else:
        frame = CORRUPTIONS[corruption](
            base, key, tc, level, rng_for(dataset["id"], corruption, level, seed)
        ).df
    frame = frame.dropna(subset=[*key, tc]).reset_index(drop=True)
    case = Case(dataset["id"], condition, corruption, level, seed)
    cols = list(_usable_columns(frame, tuple(key), tc))
    if not cols:
        case.note = "no usable columns"
        return case

    ent = entity_key(frame, key)
    tx = transition_features(frame, ent, frame[tc], cols, random_state=seed)
    strangers = stranger_features(
        frame, ent, frame[tc], cols, n=max(len(tx), 200), random_state=seed
    )
    case.transitions, case.unmeasurable, case.strangers = len(tx), tx.unmeasurable, len(strangers)
    fit = fit_transition_mixture(tx.features, strangers)
    case.converged = fit.converged
    if not fit.measured:
        case.note = fit.note or "fit did not complete"
        case.seconds = round(time.perf_counter() - started, 2)
        return case
    case.estimated_share = float(fit.stranger_share)
    case.called_wrong_share = float((fit.posterior > CALL).mean())

    # Provenance, only now, and only where rows were not moved or dropped.
    if condition == "damage" and len(frame) == len(base):
        truth = (base.loc[tx.from_row, key].to_numpy() != base.loc[tx.to_row, key].to_numpy()).any(
            axis=1
        )
        case.truly_wrong_share = float(truth.mean())
        case.auroc = auroc(fit.posterior, truth)
    case.seconds = round(time.perf_counter() - started, 2)
    return case


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args(argv)

    manifest = load_manifest()
    data_dir = ROOT / manifest["download_directory"]
    panels = [d for d in manifest["datasets"] if d["role"] == "development"]
    seeds = SEEDS[:1] if args.smoke else SEEDS

    started = time.perf_counter()
    cases: list[Case] = []
    failures: list[str] = []
    for dataset in panels:
        try:
            base, _ = load_panel(dataset, data_dir)
            base = base.reset_index(drop=True)
            for seed in seeds:
                for level in DAMAGE:
                    name = "none" if level == 0 else "partial_corruption"
                    cases.append(run_one(dataset, base, name, level, seed, "damage"))
                for name, level in CONTROLS.items():
                    cases.append(run_one(dataset, base, name, level, seed, "control"))
        except Exception as exc:
            failures.append(f"{dataset['id']}: {type(exc).__name__}: {exc}")
        print(f"  {dataset['id']}: {len(cases)} cases so far", flush=True)

    args.out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame([asdict(c) for c in cases]).to_csv(args.out / "cases.csv", index=False)
    (args.out / "run.json").write_text(
        json.dumps(_provenance(args, panels, seeds, cases, failures, started), indent=2) + "\n"
    )
    print(f"\n{len(cases)} cases in {(time.perf_counter() - started) / 60:.1f} min -> {args.out}")
    for line in failures:
        print(f"  FAILURE {line}")
    return 0


def _provenance(args, panels, seeds, cases, failures, started) -> dict:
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
        "damage": list(DAMAGE),
        "controls": CONTROLS,
        "seeds": list(seeds),
        "cases": len(cases),
        "elapsed_seconds": round(time.perf_counter() - started, 1),
        "failures": failures,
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
