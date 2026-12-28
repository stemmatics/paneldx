"""Exploratory: competing file-only methods on the natural-experiment breaks.

POST HOC, NOT PREREGISTERED. The natural-experiment study (validation/natural/)
was run once on 2026-12-08 and found that paneldx's Stage 1 named none of the
23 primary breaks. This script asks a question the plan did not: do generic,
file-only methods that a data team might use instead do any better on the same
registered breaks, scored with the same windows? The methods and their
thresholds below were written down before this script was first run on the
panels and were not tuned afterwards; they are standard textbook choices, not
choices fitted to these cases.

Methods (none of them uses an outside source):

- ``constraints``: the declared-constraint check of schema tools such as Great
  Expectations or pandera: the key is non-missing and (key, period) is unique.
  It returns a panel verdict and names no ID.
- ``gap``: an ID is flagged at every gap in its own run of periods (a period on
  the panel's axis between its first and last period where it has no row).
- ``jump``: per ID and numeric column, the one-step changes of asinh(value)
  between consecutive rows, as modified z-scores against that ID's own changes
  (Iglewicz and Hoaglin 1993: 0.6745 (x - median) / MAD). A step's score is the
  median of |z| over the columns; it is flagged at 3.5, their suggested cut.
  ``jump_max`` takes the maximum over columns instead (a sensitivity variant).
- ``qlr``: per ID and numeric column, a level-shift test on asinh(value) with a
  linear trend: F for adding a step dummy at each candidate break, 15% trimming,
  sup over candidates (Quandt likelihood ratio; Andrews 1993). A candidate's
  score is the median of F over the columns; flagged at 8.68, the asymptotic
  5% value usually tabulated for one restriction and 15% trimming (Andrews
  1993, 2003; written down from that table before the run, not re-checked
  against it). That table assumes no trend among the regressors. With the
  trend, the cut rejects about 9% of intact series even with independent
  errors (``qlr_null``, recorded in the results), and the autocorrelated
  residuals of real series raise that further. ``qlr_max`` takes the maximum
  over columns.

Scoring copies validation/natural/criteria.md section 8 with the method's own
flag in place of paneldx's: an ID is named when a flagged step lies within the
case's change window (``natural.at_change``, one period of slack); an entry is
named when any of its IDs is. ``queued`` mirrors the review queue (``paneldx
review``, default 20 IDs): the 20 IDs with the highest score in the panel, each
shown at its highest-scoring step, and the entry is queued at its change when
that step is in the window. ``other`` counts the unregistered IDs a method flags
anywhere, so that a method that flags everything is visible as such.

    python -m scripts.natural_baselines --data <natural bundle dir> --out <dir>
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import warnings
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from paneldx import __version__ as paneldx_version
from paneldx.periods import period_axis
from validation.harness import natural

PRIMARY = natural.PRIMARY
QUEUE_N = 20  # paneldx review's default --n, as in natural.review_queue
JUMP_CUT = 3.5  # Iglewicz and Hoaglin (1993)
MAD_SCALE = 0.6745
MIN_STEPS = 5  # an ID needs this many steps for its own spread to mean anything
QLR_CUT = 8.68  # Andrews (1993) 5%, q = 1, 15% trimming, via Stock and Watson Table 14.5
QLR_TRIM = 0.15
QLR_MIN_ROWS = 10
QLR_NULL_LENGTHS = (34, 71)  # the annual panels' lengths: QCEW 1990-2023, COW 1946-2016
QLR_NULL_DRAWS = 5000
QLR_NULL_SEED = 20261212
METHODS = ("constraints", "gap", "jump", "jump_max", "qlr", "qlr_max")


# --------------------------------------------------------------------------
# Per-ID step scores: a frame of (id, before, after, score) rows
# --------------------------------------------------------------------------


def value_columns(frame: pd.DataFrame, key: str, time_col: str) -> list[str]:
    """Every numeric column but the key and the period."""
    return [
        c for c in frame.columns
        if c not in (key, time_col) and pd.api.types.is_numeric_dtype(frame[c])
    ]  # fmt: skip


def constraints(frame: pd.DataFrame, key: str, time_col: str) -> dict:
    """The schema-tool check: non-missing key and period, (key, period) unique."""
    missing = int(frame[key].isna().sum() + frame[time_col].isna().sum())
    duplicated = int(frame.duplicated([key, time_col]).sum())
    return {
        "missing_key_or_period": missing,
        "duplicate_key_period_rows": duplicated,
        "verdict": "pass" if missing == 0 and duplicated == 0 else "fail",
    }


def gap_steps(frame: pd.DataFrame, key: str, time_col: str, axis: np.ndarray) -> pd.DataFrame:
    """One row per gap: the ID's last period before it and first after, score 1."""
    rows = []
    for ident, periods in frame.groupby(key, sort=True)[time_col]:
        observed = np.sort(periods.unique())
        positions = np.searchsorted(axis, observed)
        for i in np.flatnonzero(np.diff(positions) > 1):
            rows.append((ident, observed[i], observed[i + 1], 1.0))
    return pd.DataFrame(rows, columns=["id", "before", "after", "score"])


def jump_steps(frame: pd.DataFrame, key: str, time_col: str, how: str) -> pd.DataFrame:
    """Every step's robust z-score of the asinh change, combined over columns by ``how``."""
    columns = value_columns(frame, key, time_col)
    ordered = frame.sort_values([key, time_col])
    values = ordered[columns].astype(float).transform(np.arcsinh)
    steps = values.groupby(ordered[key].to_numpy()).diff()
    ids = ordered[key].to_numpy()
    grouped = steps.groupby(ids)
    centre = grouped.transform("median")
    spread = (steps - centre).abs().groupby(ids).transform("median")
    count = grouped.transform("count")
    z = (MAD_SCALE * (steps - centre) / spread.where(spread > 0)).abs()
    z = z.where(count >= MIN_STEPS)
    score = z.median(axis=1) if how == "median" else z.max(axis=1)
    before = ordered[time_col].groupby(ids).shift(1)
    out = pd.DataFrame(
        {"id": ids, "before": before.to_numpy(), "after": ordered[time_col].to_numpy(),
         "score": score.to_numpy()}
    ).dropna(subset=["score", "before"])  # fmt: skip
    out["before"] = out["before"].astype(ordered[time_col].dtype)
    return out.reset_index(drop=True)


def qlr_column(position: np.ndarray, y: np.ndarray) -> np.ndarray:
    """F for a step dummy at each candidate start (NaN outside the trimmed range)."""
    n = len(y)
    out = np.full(n, np.nan)
    lo, hi = math.ceil(QLR_TRIM * n), math.floor((1 - QLR_TRIM) * n)
    if n < QLR_MIN_ROWS or hi <= lo:
        return out
    x = np.column_stack([np.ones(n), position.astype(float)])
    project = x @ np.linalg.pinv(x)
    resid = y - project @ y
    total = float(resid @ resid)
    if total <= 1e-12 * max(1.0, float(y @ y)):
        return out
    starts = np.arange(lo, hi + 1)
    dummies = (np.arange(n)[:, None] >= starts[None, :]).astype(float)
    tilde = dummies - project @ dummies
    norm = np.einsum("ij,ij->j", tilde, tilde)
    reduction = (tilde.T @ resid) ** 2 / np.where(norm > 0, norm, np.nan)
    remaining = np.maximum(total - reduction, 1e-300)
    out[starts] = reduction / (remaining / (n - 3))
    return out


def qlr_steps(
    frame: pd.DataFrame, key: str, time_col: str, axis: np.ndarray, how: str
) -> pd.DataFrame:
    """Each ID's candidate breaks, scored by F combined over columns by ``how``."""
    columns = value_columns(frame, key, time_col)
    parts = []
    for ident, rows in frame.sort_values([key, time_col]).groupby(key, sort=True):
        periods = rows[time_col].to_numpy()
        position = np.searchsorted(axis, periods)
        per_column = []
        for column in columns:
            y = np.arcsinh(rows[column].to_numpy(dtype=float))
            keep = np.isfinite(y)
            f = np.full(len(y), np.nan)
            f[keep] = qlr_column(position[keep], y[keep])
            per_column.append(f)
        stacked = np.vstack(per_column)
        if np.isnan(stacked).all():
            continue
        with np.errstate(all="ignore"), warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)  # all-NaN candidate columns
            score = np.nanmedian(stacked, axis=0) if how == "median" else np.nanmax(stacked, axis=0)
        for i in np.flatnonzero(np.isfinite(score)):
            if i > 0:
                parts.append((ident, periods[i - 1], periods[i], float(score[i])))
    return pd.DataFrame(parts, columns=["id", "before", "after", "score"])


def qlr_null(lengths=QLR_NULL_LENGTHS, draws=QLR_NULL_DRAWS, seed=QLR_NULL_SEED) -> dict:
    """The sup-F test's calibration on intact series: trend plus independent normal errors."""
    rng = np.random.default_rng(seed)
    out = {}
    for n in lengths:
        position = np.arange(n)
        sup = np.array([np.nanmax(qlr_column(position, rng.normal(size=n))) for _ in range(draws)])
        out[str(n)] = {
            "quantile_95": round(float(np.quantile(sup, 0.95)), 2),
            "share_above_cut": round(float((sup >= QLR_CUT).mean()), 3),
        }
    return {"draws": draws, "seed": seed, "lengths": out}


def method_steps(method: str, frame, key, time_col, axis) -> pd.DataFrame:
    if method == "gap":
        return gap_steps(frame, key, time_col, axis)
    if method.startswith("jump"):
        return jump_steps(frame, key, time_col, "max" if method.endswith("_max") else "median")
    return qlr_steps(frame, key, time_col, axis, "max" if method.endswith("_max") else "median")


def cut(method: str) -> float:
    return {"gap": 1.0, "jump": JUMP_CUT, "qlr": QLR_CUT}[method.split("_")[0]]


# --------------------------------------------------------------------------
# Scoring against the registered windows
# --------------------------------------------------------------------------


def placebo_share(flagged: pd.DataFrame, changes: list[dict], axis, scored: int) -> float:
    """Share of the panel's unregistered IDs that the method names in this entry's window."""
    pairs = flagged[["before", "after"]].drop_duplicates()
    inside = {
        (a, b) for a, b in zip(pairs["before"], pairs["after"], strict=True)
        if natural.at_change((a, b), changes, axis)
    }  # fmt: skip
    if not inside or scored == 0:
        return 0.0
    hit = [(a, b) in inside for a, b in zip(flagged["before"], flagged["after"], strict=True)]
    return flagged.loc[hit, "id"].nunique() / scored


def score_panel(steps: pd.DataFrame, method: str, registered: dict, axis, ids_in_panel: int):
    """Per registered ID: named at its change, flagged anywhere, queued at its change."""
    flagged = steps[steps["score"] >= cut(method)]
    unregistered = flagged[~flagged["id"].isin(list(registered))]
    if method == "gap":  # every ID can have a gap; each registered ID is in its panel
        scored = ids_in_panel - len(registered)
    else:
        present = set(steps["id"])
        scored = len(present - set(registered))
    best = steps.sort_values("score", ascending=False, kind="stable").drop_duplicates("id")
    queue = {row.id: (row.before, row.after) for row in best.head(QUEUE_N).itertuples()}
    ids = {}
    for ident, entry in registered.items():
        mine = flagged[flagged["id"] == ident]
        at = [
            [natural._plain(a), natural._plain(b)]
            for a, b in zip(mine["before"], mine["after"], strict=True)
            if natural.at_change((a, b), entry["changes"], axis)
        ]
        top = best[best["id"] == ident]
        ids[ident] = {
            "entry": entry["id"],
            "group": entry["group"],
            "named": bool(at),
            "placebo_share": placebo_share(unregistered, entry["changes"], axis, scored),
            "flagged_steps_at_change": at,
            "flagged_anywhere": int(len(mine)),
            "queued_at_change": ident in queue
            and natural.at_change(queue[ident], entry["changes"], axis),
            "max_score": None if top.empty else float(top["score"].iloc[0]),
            "max_step": None if top.empty
            else [natural._plain(top["before"].iloc[0]), natural._plain(top["after"].iloc[0])],
        }  # fmt: skip
    return {
        "ids": ids,
        "scored_unregistered_ids": scored,
        "other_flagged": int(unregistered["id"].nunique()),
        "flagged_ids_total": int(flagged["id"].nunique()),
    }


def run(data_dir: Path) -> dict:
    registry = natural.load_cases()
    bundle = natural.verify_bundle(data_dir, registry)
    panels: dict = {}
    for panel in natural.PANELS:
        spec = registry["panels"][panel]
        key, time_col = spec["key"], spec["time"]
        frame = natural.read_panel(data_dir, spec)
        axis = period_axis(frame[time_col])
        registered = natural.registered_ids(registry, panel)
        entry: dict = {
            "rows": len(frame),
            "ids": int(frame[key].nunique()),
            "value_columns": value_columns(frame, key, time_col),
            "constraints": constraints(frame, key, time_col),
            "methods": {},
        }
        for method in METHODS[1:]:
            steps = method_steps(method, frame, key, time_col, axis)
            entry["methods"][method] = score_panel(steps, method, registered, axis, entry["ids"])
        panels[panel] = entry
    return {
        "status": "EXPLORATORY, POST HOC: not in the natural-experiment plan; see the docstring",
        "generated": datetime.now(UTC).isoformat(timespec="seconds"),
        "paneldx_version": paneldx_version,
        "script_sha256": natural.sha256_file(Path(__file__)),
        "environment": natural.environment(),
        "bundle": bundle,
        "settings": {
            "queue_n": QUEUE_N,
            "jump_cut": JUMP_CUT,
            "min_steps": MIN_STEPS,
            "qlr_cut": QLR_CUT,
            "qlr_trim": QLR_TRIM,
            "qlr_min_rows": QLR_MIN_ROWS,
            "window_slack": natural.WINDOW_SLACK,
        },  # fmt: skip
        "qlr_null": qlr_null(),
        "panels": panels,
        "summary": summarise(panels, registry),
    }


def entry_tiers(panels: dict, method: str) -> dict[str, dict]:
    """Entry id -> named / queued_at_change, true when any of its IDs is."""
    out: dict[str, dict] = {}
    for entry in panels.values():
        for score in entry["methods"][method]["ids"].values():
            tiers = out.setdefault(
                score["entry"], {"named": False, "queued_at_change": False, "miss": 1.0}
            )
            tiers["named"] |= score["named"]
            tiers["queued_at_change"] |= score["queued_at_change"]
            tiers["miss"] *= 1.0 - score["placebo_share"]
    return out


def by_kind(entries: list[dict], tiers: dict) -> dict[str, str]:
    """'named/of' per truth (primary and secondary cases) or kind (controls)."""
    out: dict[str, list[int]] = {}
    for e in entries:
        label = e.get("truth") or e["kind"]
        count = out.setdefault(label, [0, 0])
        count[0] += bool(tiers.get(e["id"], {}).get("named"))
        count[1] += 1
    return {k: f"{n}/{of}" for k, (n, of) in sorted(out.items())}


def summarise(panels: dict, registry: dict) -> dict:
    primary = [c for c in registry["cases"] if c["truth"] in PRIMARY]
    secondary = [c for c in registry["cases"] if c["truth"] not in PRIMARY]
    controls = registry["controls"]
    out: dict = {
        "constraints": {p: e["constraints"]["verdict"] for p, e in panels.items()},
    }
    for method in METHODS[1:]:
        tiers = entry_tiers(panels, method)

        def tally(entries, tier, tiers=tiers):
            return sorted(e["id"] for e in entries if tiers.get(e["id"], {}).get(tier))

        def by_chance(entries, tiers=tiers):
            """Entries a method that names IDs regardless of a break would name at the window."""
            return round(sum(1.0 - tiers.get(e["id"], {}).get("miss", 1.0) for e in entries), 2)

        out[method] = {
            "primary": len(primary),
            "primary_named": tally(primary, "named"),
            "primary_named_by_chance": by_chance(primary),
            "primary_queued_at_change": tally(primary, "queued_at_change"),
            "secondary": len(secondary),
            "secondary_named": tally(secondary, "named"),
            "controls": len(controls),
            "controls_named": tally(controls, "named"),
            "controls_named_by_chance": by_chance(controls),
            "controls_queued_at_change": tally(controls, "queued_at_change"),
            "named_by_kind": by_kind(primary + controls, tiers),
            "other_flagged_share": {
                p: {
                    "flagged": e["methods"][method]["other_flagged"],
                    "scored": e["methods"][method]["scored_unregistered_ids"],
                }
                for p, e in panels.items()
            },
        }
    return out


def table(result: dict) -> str:
    """The Markdown summary table, one row per method."""
    s = result["summary"]
    lines = [
        "| Method | Primary named (of 23) | By chance | Primary queued at change | "
        "Controls named (of 18) | By chance | Controls queued at change | "
        "Unregistered IDs flagged anywhere (cow / qcew / finra / asa) |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
        "| constraints | 0 (names no ID) | 0 | 0 | 0 | 0 | 0 | verdicts: "
        + " / ".join(s["constraints"][p] for p in natural.PANELS)
        + " |",
    ]
    for method in METHODS[1:]:
        m = s[method]
        shares = " / ".join(
            f"{m['other_flagged_share'][p]['flagged']}/{m['other_flagged_share'][p]['scored']}"
            for p in natural.PANELS
        )
        lines.append(
            f"| {method} | {len(m['primary_named'])} | {m['primary_named_by_chance']:.1f} | "
            f"{len(m['primary_queued_at_change'])} | {len(m['controls_named'])} | "
            f"{m['controls_named_by_chance']:.1f} | {len(m['controls_queued_at_change'])} | "
            f"{shares} |"
        )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, required=True, help="the verified natural bundle")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    result = run(args.data)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "results.json").write_text(json.dumps(result, indent=1, default=str) + "\n")
    (args.out / "table.md").write_text(table(result))
    sys.stdout.write(table(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
