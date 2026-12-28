"""Development benchmark for the non-linear leakage screen (`nonlinear_leakage`).

Sets the two lines in `TrapPolicy` (`nonlinear_deterministic_r2`,
`nonlinear_reconstructible_r2`) and the minimum panel size, and records what
the check does on data it was not tuned on. Development data only: no held-out
or locked panel is read.

The selection rule, fixed before the run:

- **Fail line.** The highest value on a 0.005 grid at which every planted
  deterministic leak form, at every panel size at or above the minimum, scores
  at or above the line in at least 95% of seeds, and at which a legitimate
  target with 95% shared signal scores at or above it in at most 5% of seeds.
  If no value satisfies both, the check offers no `fail`.
- **Warning line.** The lowest value on the grid at which a legitimate target
  with 90% shared signal scores at or above it in at most 5% of seeds.
- **Minimum rows.** The smallest panel size in the grid at which the fail rule
  holds; smaller panels are `inconclusive`.

Five experiments, each written to `results.csv` with an `experiment` column:

1. `leak`: deterministic row-level leaks a straight line cannot represent
   (products, ratios, margins, thresholds, buckets, logs, exponentials,
   saturation, piecewise formulas, a maximum, a three-way interaction, and a
   linear sum for reference), at several panel sizes, scored by the tree
   check, a straight line on the same split, the shipped linear screen, and a
   random forest as a second model family.
2. `legit`: the same forms with independent row-level noise, at signal shares
   0.5, 0.8, 0.9 and 0.95: strong relationships that are not reconstructions.
3. `entity_stable`: a target fixed within each entity, with entity-fixed
   features that identify the entity. Holding out entities must not flag it.
4. `correct_key`: a leak planted into a panel whose key is correct, run
   through `audit`. The key's verdict must be the same with and without the
   leak; only the leakage findings may change.
5. `real`: every numeric column of each development panel as the target, the
   others as features, keyed by the documented key. Descriptive: a flag here
   is a column the others reconstruct, which the summary names, and is checked
   by hand against how the source built its columns.

Run: python -m validation.harness.nonlinear_leakage_dev --data DIR --out DIR
"""

from __future__ import annotations

import argparse
import json
import platform
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from paneldx import audit, nonlinear_leakage, target_leakage
from paneldx.classify import nonlinear_leakage_status
from paneldx.nonlinear import _split, normal_scores
from paneldx.policy import DEFAULT_TRAP_POLICY
from validation.manifest import ROOT, load_manifest

SIZES = [(50, 10), (100, 10), (200, 10), (500, 10), (2000, 10)]
SEEDS = range(5)
SHARES = (0.5, 0.8, 0.9, 0.95)
# Measures every size, including those the shipped check calls inconclusive,
# so the minimum can be chosen; statuses use the shipped policy.
MEASURE = replace(DEFAULT_TRAP_POLICY, nonlinear_minimum_rows=0, nonlinear_minimum_entities=10)
GRID = np.round(np.arange(0.80, 1.0001, 0.005), 3)


def _features(n_entities: int, n_periods: int, rng: np.random.Generator) -> pd.DataFrame:
    """Five measures with entity effects, drift and skew, and one fixed trait."""
    entity = np.repeat(np.arange(n_entities), n_periods)
    period = np.tile(np.arange(n_periods), n_entities)
    level = rng.normal(size=(n_entities, 5))[entity]
    x = level + 0.7 * rng.normal(size=(len(entity), 5))
    return pd.DataFrame(
        {
            "id": entity,
            "t": period,
            "a": x[:, 0],
            "b": x[:, 1],
            "c": np.exp(x[:, 2] / 2),
            "d": np.abs(x[:, 3]) + 0.5,
            "e": x[:, 4] + 0.05 * period,
            "trait": rng.normal(size=n_entities)[entity],
        }
    )


FORMS: dict[str, Callable[[pd.DataFrame], np.ndarray]] = {
    "linear_sum": lambda f: (f.a + 2 * f.b).to_numpy(),
    "product": lambda f: (f.a * f.b).to_numpy(),
    "ratio": lambda f: (f.c / f.d).to_numpy(),
    "margin": lambda f: ((f.c - f.d) / f.c).to_numpy(),
    "threshold": lambda f: (f.a > 0.3).astype(float).to_numpy(),
    "bucket": lambda f: np.digitize(f.b, [-1, 0, 1]).astype(float),
    "log_square": lambda f: (np.log(f.c) + f.b**2).to_numpy(),
    "exponential": lambda f: np.exp(f.a.to_numpy()),
    "saturation": lambda f: (1 / (1 + np.exp(-3 * f.a))).to_numpy(),
    "piecewise": lambda f: np.where(f.a > 0, 2 * f.b, f.c).astype(float),
    "maximum": lambda f: np.maximum(f.a.to_numpy(), f.b.to_numpy()),
    "interaction3": lambda f: (f.a * f.b * f.d).to_numpy(),
}
LEGIT_FORMS = ("product", "ratio", "threshold", "exponential", "piecewise")
FEATURES = ["a", "b", "c", "d", "e", "trait"]


def _forest_r2(frame: pd.DataFrame, target: str, seed: int) -> float:
    """A random forest on the same entity split: a second model family."""
    from sklearn.ensemble import RandomForestRegressor

    y = normal_scores(frame[target].to_numpy(dtype="float64"))
    X = frame[FEATURES].to_numpy(dtype="float64")
    held = _split(len(y), frame["id"].to_numpy(), seed)
    model = RandomForestRegressor(n_estimators=200, n_jobs=-1, random_state=seed)
    model.fit(X[~held], y[~held])
    pred = model.predict(X[held])
    yt = y[held]
    return float(1 - ((yt - pred) ** 2).sum() / ((yt - yt.mean()) ** 2).sum())


def _row(experiment: str, form: str, size: tuple[int, int], seed: int, frame, **extra) -> dict:
    report = nonlinear_leakage(frame, "y", FEATURES, key="id", random_state=seed, policy=MEASURE)
    if len(frame) < DEFAULT_TRAP_POLICY.nonlinear_minimum_rows:
        status = "inconclusive"
    else:
        status = nonlinear_leakage_status(report.r2, DEFAULT_TRAP_POLICY, grouped=True)
    shipped_linear = target_leakage(frame, "y", FEATURES, random_state=seed)
    return {
        "experiment": experiment,
        "form": form,
        "n_entities": size[0],
        "n_periods": size[1],
        "rows": len(frame),
        "seed": seed,
        "tree_r2": report.r2,
        "tree_status": status,
        "line_same_split_r2": report.linear_r2,
        "shipped_linear_r2": shipped_linear.r2,
        "shipped_linear_status": shipped_linear.status,
        "top_contributor": report.top_contributors[0][0] if report.top_contributors else "",
        **extra,
    }


def leak_and_legit(rows: list[dict]) -> None:
    for size in SIZES:
        for seed in SEEDS:
            rng = np.random.default_rng(1000 * size[0] + seed)
            base = _features(*size, rng)
            for form, make in FORMS.items():
                frame = base.assign(y=make(base))
                extra = {}
                if size[0] * size[1] >= 1000 and seed < 3:
                    extra["forest_r2"] = _forest_r2(frame, "y", seed)
                rows.append(_row("leak", form, size, seed, frame, **extra))
            for form in LEGIT_FORMS:
                signal = FORMS[form](base)
                signal = (signal - signal.mean()) / signal.std()
                noise = rng.normal(size=len(signal))
                for share in SHARES:
                    frame = base.assign(y=np.sqrt(share) * signal + np.sqrt(1 - share) * noise)
                    rows.append(_row("legit", form, size, seed, frame, signal_share=share))
            frame = base.assign(y=rng.normal(size=size[0])[base["id"].to_numpy()])
            rows.append(_row("entity_stable", "entity_effect", size, seed, frame))


def correct_key(rows: list[dict]) -> None:
    """A planted leak in a correctly keyed panel, through `audit`."""
    from tests.factories import make_panel

    for seed in SEEDS:
        panel = make_panel(n_entities=1100, n_periods=5, seed=seed)
        clean_target = np.random.default_rng(seed).normal(size=len(panel))
        leaked = (panel["total_spend"] / panel["total_visits"]).to_numpy()
        for label, target in (("no_leak", clean_target), ("ratio_leak", leaked)):
            frame = panel.assign(y=target)
            result = audit(frame, "period", key="uid", target="y", nonlinear=True)
            key = result.chosen
            rows.append(
                {
                    "experiment": "correct_key",
                    "form": label,
                    "rows": len(frame),
                    "seed": seed,
                    "key_status": key.status if key else "",
                    "key_reason": key.reason if key else "",
                    "tree_r2": result.nonlinear_leakage.r2 if result.nonlinear_leakage else None,
                    "tree_status": result.nonlinear_leakage.status
                    if result.nonlinear_leakage
                    else "",
                    "shipped_linear_status": result.leakage.status if result.leakage else "",
                    "findings": ";".join(f.code for f in result.findings),
                }
            )


def _panel_rows(d: dict, frame: pd.DataFrame) -> list[dict]:
    """Every numeric column of one development panel as the target."""
    key = d["entity_key"]
    key = [key] if isinstance(key, str) else list(key)
    skip = set(key) | {d["time_column"]}
    numeric = [
        c for c in frame.columns if c not in skip and pd.api.types.is_numeric_dtype(frame[c])
    ]
    out = []
    for target in numeric:
        features = [c for c in numeric if c != target]
        report = nonlinear_leakage(frame, target, features, key=key)
        linear = target_leakage(frame, target, features)
        out.append(
            {
                "experiment": "real",
                "form": f"{d['id']}:{target}",
                "rows": report.n_rows,
                "tree_r2": report.r2,
                "tree_status": report.status,
                "line_same_split_r2": report.linear_r2,
                "shipped_linear_r2": linear.r2,
                "shipped_linear_status": linear.status,
                "top_contributor": ", ".join(
                    f"{n} ({v:.2f})" for n, v in report.top_contributors[:3]
                ),
                "note": "" if report.status != "inconclusive" else report.verdict,
            }
        )
    return out


def real_panels(rows: list[dict], data: Path) -> None:
    for d in load_manifest()["datasets"]:
        if d["role"] != "development":
            continue
        path = data / d["file"]
        if not path.exists():
            rows.append({"experiment": "real", "form": d["id"], "note": "file not found"})
            continue
        frame = pd.read_csv(path)
        frame = frame.drop(columns=[c for c in d.get("drop_columns") or [] if c in frame])
        rows.extend(_panel_rows(d, frame))


def _fail_line_by_size(results: pd.DataFrame) -> dict[int, float | None]:
    """At each size, the highest line meeting the fail rule, or None."""
    leak = results[(results.experiment == "leak") & (results.form != "linear_sum")]
    legit = results[results.experiment == "legit"]
    out: dict[int, float | None] = {}
    for rows in sorted(results[results.experiment == "leak"].rows.unique()):
        lk = leak[leak.rows == rows]
        lg = legit[(legit.rows == rows) & (legit.signal_share == 0.95)]
        caught = lk.groupby("form").tree_r2
        ok = [
            float(line)
            for line in GRID
            if caught.apply(lambda r, line=line: (r >= line).mean()).min() >= 0.95
            and (lg.tree_r2 >= line).mean() <= 0.05
        ]
        out[int(rows)] = max(ok) if ok else None
    return out


def select_lines(results: pd.DataFrame) -> dict[str, Any]:
    """Apply the selection rule in the module docstring."""
    by_size = _fail_line_by_size(results)
    choice: dict[str, Any] = {"grid": [float(g) for g in GRID], "fail_line_by_rows": by_size}
    eligible = [rows for rows, line in by_size.items() if line is not None]
    choice["minimum_rows"] = min(eligible) if eligible else None
    choice["fail_line"] = None
    if eligible:
        # One line must hold at every size at or above the minimum: the lowest.
        lines = [line for rows, line in by_size.items() if rows >= choice["minimum_rows"]]
        if None not in lines:
            choice["fail_line"] = min(line for line in lines if line is not None)
    legit90 = results[(results.experiment == "legit") & (results.signal_share == 0.9)]
    if choice["minimum_rows"]:
        legit90 = legit90[legit90.rows >= choice["minimum_rows"]]
    warn_ok = [float(line) for line in GRID if (legit90.tree_r2 >= line).mean() <= 0.05]
    choice["warn_line"] = min(warn_ok) if warn_ok else None
    return choice


def _md(frame: pd.DataFrame, index: bool = True) -> str:
    """A markdown table, without the optional `tabulate` dependency."""
    if index:
        frame = frame.reset_index()

    def cell(v: object) -> str:
        if isinstance(v, float):
            return "" if np.isnan(v) else f"{v:.3f}"
        return str(v)

    head = "| " + " | ".join(map(str, frame.columns)) + " |"
    rule = "|" + "---|" * len(frame.columns)
    body = ["| " + " | ".join(cell(v) for v in row) + " |" for row in frame.itertuples(False)]
    return "\n".join([head, rule, *body])


def _flag_share(statuses: pd.Series) -> float:
    return float(statuses.isin(["fail", "warn"]).mean())


def _header(choice: dict[str, Any]) -> list[str]:
    policy = DEFAULT_TRAP_POLICY
    fail, warn = policy.nonlinear_deterministic_r2, policy.nonlinear_reconstructible_r2
    return [
        "# Non-linear leakage screen: development benchmark",
        "",
        "Development data only. Selection rule and experiments: "
        "`validation/harness/nonlinear_leakage_dev.py`.",
        "",
        "## Lines the rule selects",
        "",
        f"- fail line by panel size: {choice['fail_line_by_rows']}",
        f"- minimum rows: {choice['minimum_rows']}; fail line: {choice['fail_line']}; "
        f"warning line: {choice['warn_line']}",
        f"- shipped policy: fail {fail}, warn {warn}, minimum rows {policy.nonlinear_minimum_rows}",
        "",
    ]


def _leak_section(results: pd.DataFrame, floor: int) -> list[str]:
    leak = results[(results.experiment == "leak") & (results.rows >= floor)]
    table = leak.groupby("form").agg(
        tree_fail=("tree_status", lambda s: (s == "fail").mean()),
        tree_flag=("tree_status", _flag_share),
        linear_flag=("shipped_linear_status", _flag_share),
        tree_r2_min=("tree_r2", "min"),
        forest_r2_min=("forest_r2", "min"),
    )
    small = results[(results.experiment == "leak") & (results.rows < floor)]
    return [
        "## 1. Planted leaks (share of seeds caught)",
        "",
        _md(table),
        "",
        f"Below {floor:,} rows every case is `inconclusive`: "
        f"{(small.tree_status == 'inconclusive').mean():.0%} of {len(small)}.",
        "",
    ]


def _legit_section(results: pd.DataFrame, floor: int) -> list[str]:
    legit = results[(results.experiment == "legit") & (results.rows >= floor)]
    table = legit.groupby("signal_share").agg(
        fail=("tree_status", lambda s: (s == "fail").mean()),
        warn_or_fail=("tree_status", _flag_share),
        tree_r2_median=("tree_r2", "median"),
        n=("tree_r2", "size"),
    )
    stable = results[(results.experiment == "entity_stable") & (results.rows >= floor)]
    return [
        "## 2. Legitimate relationships (share flagged)",
        "",
        _md(table),
        "",
        "## 3. Target fixed within each entity",
        "",
        f"Flagged: {_flag_share(stable.tree_status):.0%} of {len(stable)}; "
        f"largest held-out R2 {stable.tree_r2.max():.3f}.",
        "",
    ]


def _key_and_real_sections(results: pd.DataFrame) -> list[str]:
    ck = results[results.experiment == "correct_key"]
    columns = ["form", "seed", "key_status", "key_reason", "tree_status", "shipped_linear_status"]
    real = results[results.experiment == "real"]
    flagged = real[real.tree_status.isin(["fail", "warn"])]
    shown = ["form", "tree_status", "tree_r2", "shipped_linear_status", "top_contributor"]
    return [
        "## 4. Leak planted in a correctly keyed panel (audit)",
        "",
        _md(ck[columns], index=False),
        "",
        "## 5. Development panels: every numeric column as the target",
        "",
        f"{len(real)} targets; {len(flagged)} flagged; "
        f"{(real.tree_status == 'inconclusive').sum()} inconclusive (too few rows).",
        "",
        _md(flagged[shown], index=False) if len(flagged) else "None flagged.",
        "",
    ]


def summarise(results: pd.DataFrame, choice: dict[str, Any]) -> str:
    floor = DEFAULT_TRAP_POLICY.nonlinear_minimum_rows
    return "\n".join(
        _header(choice)
        + _leak_section(results, floor)
        + _legit_section(results, floor)
        + _key_and_real_sections(results)
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, default=ROOT / "tests" / "validation" / "data")
    parser.add_argument(
        "--out",
        type=Path,
        default=ROOT / "validation" / "results" / "development" / "nonlinear_leakage",
    )
    args = parser.parse_args()
    started = time.time()
    rows: list[dict] = []
    leak_and_legit(rows)
    correct_key(rows)
    real_panels(rows, args.data)
    results = pd.DataFrame(rows)
    choice = select_lines(results)
    args.out.mkdir(parents=True, exist_ok=True)
    results.to_csv(args.out / "results.csv", index=False, float_format="%.6g")
    (args.out / "summary.md").write_text(summarise(results, choice) + "\n")
    import sklearn

    record = {
        "selection": choice,
        "policy": {
            k: v for k, v in vars(replace(DEFAULT_TRAP_POLICY)).items() if k.startswith("nonlinear")
        },
        "seconds": round(time.time() - started, 1),
        "python": platform.python_version(),
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "scikit_learn": sklearn.__version__,
    }
    (args.out / "run.json").write_text(json.dumps(record, indent=2) + "\n")
    print(json.dumps(record, indent=2))


if __name__ == "__main__":
    main()
