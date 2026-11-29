"""Do existing validation tools flag a broken entity key? Protocol 3.29.0.

Runs Great Expectations, pandera and deepchecks on the same corrupted frames
paneldx was scored on - produced by the same corruption code with the same
seeds - in two settings. A, no reference: the tool sees only the file under
test. B, with reference: the tool is given the clean panel to profile or compare
against, which is more than unanchored paneldx receives.

"Flagged" means any check failing, whether or not it names the key. That is the
generous reading. Nothing here writes a custom check that reproduces paneldx's
logic inside another tool: the question is what each tool does.

Runs in its own environment (validation/baselines/requirements.txt) because
deepchecks pins an older scikit-learn than paneldx's validation environment.
The corruption code is imported from the repository so the frames are identical.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import warnings
from dataclasses import asdict, dataclass
from pathlib import Path

import pandas as pd

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from validation.harness.corruptions import CORRUPTIONS, rng_for  # noqa: E402
from validation.manifest import load_manifest  # noqa: E402

SEED = 0
# The development profile's corruptions and levels, one level each to keep the
# baselines' run time in minutes: the heaviest level the profile uses, so each
# tool gets its best chance.
PLAN = {
    "none": None,
    "positional_rekey": 1.0,
    "within_period_shuffle": 1.0,
    "partial_corruption": 0.5,
    "entity_merge": 0.1,
    "entity_split": 0.1,
    "late_window_damage": 0.5,
    "missing_entity_keys": 0.1,
    "missing_time_values": 0.1,
    "period_gaps": 0.2,
    "panel_attrition": 0.2,
    "duplicate_entity_periods": 0.05,
}
# Which corruptions break the key. The others damage data around a key that
# stays correct, so a flag there is a false alarm and is reported as one.
BREAKS_KEY = {
    "positional_rekey",
    "within_period_shuffle",
    "partial_corruption",
    "entity_merge",
    "entity_split",
    "late_window_damage",
    "duplicate_entity_periods",
}


@dataclass
class Result:
    dataset_id: str
    corruption: str
    level: float | None
    breaks_key: bool
    tool: str
    setting: str
    flagged: bool
    failed_checks: str
    checks_run: int
    seconds: float
    error: str = ""


def numeric_columns(frame: pd.DataFrame, key: list[str], time_col: str) -> list[str]:
    return [
        c
        for c in frame.columns
        if c not in (*key, time_col) and pd.api.types.is_numeric_dtype(frame[c])
    ]


# ----------------------------------------------------------------- Great Expectations


def _gx_profile(E, suite, reference, frame, key, time_col, clean) -> None:
    """Setting B: expectations profiled from the clean panel, applied to the frame."""
    shared = [c for c in numeric_columns(reference, key, time_col) if c in frame.columns]
    for column in shared:
        suite.add_expectation(
            E.ExpectColumnValuesToBeOfType(column=column, type_=str(reference[column].dtype))
        )
        null_share = float(reference[column].isna().mean())
        suite.add_expectation(
            E.ExpectColumnValuesToNotBeNull(column=column, mostly=max(0.0, 1.0 - null_share - 0.01))
        )
        n_distinct = int(reference[column].nunique())
        suite.add_expectation(
            E.ExpectColumnUniqueValueCountToBeBetween(
                column=column,
                min_value=max(1, int(n_distinct * 0.5)),
                max_value=int(n_distinct * 1.5) + 1,
            )
        )
    present = [c for c in key if c in clean.columns]
    if present:
        n = int(clean[present].drop_duplicates().shape[0])
        for column in key:
            suite.add_expectation(
                E.ExpectColumnUniqueValueCountToBeBetween(
                    column=column, min_value=max(1, int(n * 0.5)), max_value=int(n * 1.5) + 1
                )
            )


def gx_run(frame, clean, key, time_col, setting) -> tuple[bool, list[str], int]:
    import great_expectations as gx

    context = gx.get_context(mode="ephemeral")
    source = context.data_sources.add_pandas("baseline")
    asset = source.add_dataframe_asset("frame")
    batch_def = asset.add_batch_definition_whole_dataframe("all")
    suite = context.suites.add(gx.ExpectationSuite(name=f"suite-{setting}"))

    E = gx.expectations
    for column in [*key, time_col]:
        suite.add_expectation(E.ExpectColumnValuesToNotBeNull(column=column))
    suite.add_expectation(E.ExpectCompoundColumnsToBeUnique(column_list=[*key, time_col]))
    reference = clean if setting == "B" else frame
    for column in [c for c in numeric_columns(reference, key, time_col) if c in frame.columns]:
        col = pd.to_numeric(reference[column], errors="coerce").dropna()
        if col.empty:
            continue
        suite.add_expectation(
            E.ExpectColumnValuesToBeBetween(
                column=column, min_value=float(col.min()), max_value=float(col.max())
            )
        )
    if setting == "B":
        _gx_profile(E, suite, reference, frame, key, time_col, clean)

    validation = context.validation_definitions.add(
        gx.ValidationDefinition(name=f"v-{setting}", data=batch_def, suite=suite)
    )
    result = validation.run(batch_parameters={"dataframe": frame})
    failed = [r.expectation_config.type for r in result.results if not r.success]
    return not result.success, failed, len(result.results)


# --------------------------------------------------------------------------- pandera


def pandera_run(frame, clean, key, time_col, setting) -> tuple[bool, list[str], int]:
    import pandera.pandas as pa

    checks_run = 0
    failed: list[str] = []
    columns = {c: pa.Column(nullable=False) for c in [*key, time_col]}
    for c in numeric_columns(frame, key, time_col):
        columns[c] = pa.Column(float, coerce=True, nullable=True)
    schema = pa.DataFrameSchema(columns, unique=[*key, time_col], coerce=True)
    checks_run += len(columns) + 1
    try:
        schema.validate(frame, lazy=True)
    except pa.errors.SchemaErrors as exc:
        failed += sorted({str(f) for f in exc.failure_cases["check"].unique()})
    if setting == "B":
        # Infer from the data columns both frames share, for the same reason.
        common = [c for c in clean.columns if c in frame.columns]
        inferred = pa.infer_schema(clean[common])
        checks_run += len(inferred.columns)
        try:
            inferred.validate(frame, lazy=True)
        except pa.errors.SchemaErrors as exc:
            failed += [
                f"inferred:{c}"
                for c in sorted({str(f) for f in exc.failure_cases["check"].unique()})
            ]
    return bool(failed), failed, checks_run


# ------------------------------------------------------------------------- deepchecks


def deepchecks_run(frame, clean, key, time_col, setting) -> tuple[bool, list[str], int]:
    from deepchecks.tabular import Dataset
    from deepchecks.tabular.suites import data_integrity, train_test_validation

    def dataset(df):
        cats = [
            c
            for c in df.columns
            if c not in (*key, time_col) and not pd.api.types.is_numeric_dtype(df[c])
        ]
        return Dataset(df, cat_features=cats, index_name=None, datetime_name=None)

    failed: list[str] = []
    n = 0
    res = data_integrity().run(dataset(frame))
    n += len(res.results)
    failed += [r.get_header() for r in res.get_not_passed_checks()]
    if setting == "B":
        common = [c for c in clean.columns if c in frame.columns]
        res2 = train_test_validation().run(dataset(clean[common]), dataset(frame[common]))
        n += len(res2.results)
        failed += [f"drift:{r.get_header()}" for r in res2.get_not_passed_checks()]
    return bool(failed), failed, n


TOOLS = {"great_expectations": gx_run, "pandera": pandera_run, "deepchecks": deepchecks_run}


def _frames(clean, d):
    """Every condition in PLAN as (name, level, frame, key, time_col)."""
    key, tc = list(d["entity_key"]), d["time_column"]
    for name, level in PLAN.items():
        if name == "none":
            yield name, level, clean, key, tc
            continue
        made = CORRUPTIONS[name](clean, key, tc, level, rng_for(d["id"], name, level, SEED))
        # The frame's own key and time column. A positional rekey replaces the
        # key column, and testing the new frame against the old column name
        # flags "column missing" - a schema mismatch, not a detected bad key.
        yield name, level, made.df, list(made.key), made.time_column


def _run_tool(tool, frame, clean, fkey, ftc, setting, d, name, level) -> Result:
    t0 = time.perf_counter()
    try:
        flagged, failed, n = TOOLS[tool](frame, clean, fkey, ftc, setting)
        return Result(
            d["id"],
            name,
            level,
            name in BREAKS_KEY,
            tool,
            setting,
            flagged,
            "; ".join(failed)[:300],
            n,
            round(time.perf_counter() - t0, 2),
        )
    except Exception as exc:
        return Result(
            d["id"],
            name,
            level,
            name in BREAKS_KEY,
            tool,
            setting,
            False,
            "",
            0,
            round(time.perf_counter() - t0, 2),
            error=f"{type(exc).__name__}: {str(exc)[:200]}",
        )


def _write(args, rows, panels, started) -> None:
    args.out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame([asdict(r) for r in rows]).to_csv(args.out / "results.csv", index=False)
    versions = {}
    for mod in ("great_expectations", "pandera", "deepchecks", "pandas", "numpy", "sklearn"):
        try:
            versions[mod] = __import__(mod).__version__
        except Exception:
            versions[mod] = "n/a"
    (args.out / "run.json").write_text(
        json.dumps(
            {
                "protocol": "3.29.0",
                "seed": SEED,
                "plan": PLAN,
                "versions": versions,
                "panels": [d["id"] for d in panels],
                "results": len(rows),
                "elapsed_seconds": round(time.perf_counter() - started, 1),
            },
            indent=2,
        )
        + "\n"
    )


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--panels", nargs="*", default=None)
    parser.add_argument("--tools", nargs="*", default=list(TOOLS))
    args = parser.parse_args(argv)

    manifest = load_manifest()
    data_dir = ROOT / manifest["download_directory"]
    panels = [d for d in manifest["datasets"] if d["role"] in ("development", "calibration")]
    if args.panels:
        panels = [d for d in panels if d["id"] in args.panels]

    started = time.perf_counter()
    rows: list[Result] = []
    for d in panels:
        path = data_dir / d["file"]
        if not path.exists():
            continue
        clean = pd.read_csv(path).drop(columns=d.get("drop_columns", []))
        for name, level, frame, fkey, ftc in _frames(clean, d):
            for tool in args.tools:
                for setting in ("A", "B"):
                    rows.append(_run_tool(tool, frame, clean, fkey, ftc, setting, d, name, level))
        print(f"  {d['id']}: {len(rows)} results so far", flush=True)

    _write(args, rows, panels, started)
    print(f"\n{len(rows)} results in {(time.perf_counter() - started) / 60:.1f} min -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
