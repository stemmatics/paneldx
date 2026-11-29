"""The comparison table: three tools beside paneldx, on identical cases.

paneldx's column is read from the recorded publication run and never re-run
here, so the comparison cannot be tuned in either direction. The clean row is
printed first and matters most: a tool that flags the undamaged file carries no
information about the key when it flags a damaged one.
"""

from __future__ import annotations

import csv
import gzip
import sys
from pathlib import Path

import pandas as pd

from paneldx.verify import DAMAGE_REASONS

ROOT = Path(__file__).resolve().parents[2]
# The recorded run paneldx's column is read from. The default is the 3.29.0
# publication run; an after-run passes its own recorded benchmark as the second
# argument, so the column is still a recorded run and never a re-run inside
# this comparison.
PANELDX_RUN = ROOT / "validation/results/development/v0.6.0-publication/cases.csv.gz"
ORDER = [
    "none",
    "positional_rekey",
    "within_period_shuffle",
    "partial_corruption",
    "late_window_damage",
    "entity_merge",
    "entity_split",
    "duplicate_entity_periods",
    "missing_entity_keys",
    "missing_time_values",
    "period_gaps",
    "panel_attrition",
]
BREAKS_KEY = {
    "positional_rekey",
    "within_period_shuffle",
    "partial_corruption",
    "entity_merge",
    "entity_split",
    "late_window_damage",
    "duplicate_entity_periods",
}


# What a paneldx verdict claims, under the contract of protocol 3.23.0 - which
# predates this comparison. `warn / persistence_only` is `not_verified`: the key
# held up and nothing corroborated it. It is not a claim of damage, and scoring
# it as one would report the tool saying "I cannot vouch for this" as a false
# alarm. Both readings are printed: the generous one that counts any warn, for
# symmetry with how the other tools are scored, and the tool's own claim.
# Linkage non-significance is not damage. Reserved split warnings are
# damage_suspected under the verification contract, so both count as claims.
CLAIMS_DAMAGE = {
    # every fail reason
    "entity_discontinuity",
    "duplicate_entity_period",
    "positional_key_detected",
    "declared_invariant_broken",
    "declared_monotone_broken",
    "reviewed_history_mismatch",
    # and the warn reasons the verification contract calls damage_suspected,
    # read from the contract so this list cannot drift from it (3.30.8)
    *DAMAGE_REASONS,
}


def paneldx_flags(plan: dict, paneldx_run: Path = PANELDX_RUN) -> pd.DataFrame:
    """paneldx's recorded verdict, seed 0, at the same corruption and level."""
    with gzip.open(paneldx_run, "rt") as handle:
        rows = list(csv.DictReader(handle))
    out = []
    for r in rows:
        if r["seed"] not in ("", "0"):
            continue
        name = r["corruption"]
        level = plan.get(name)
        if name not in plan:
            continue
        if level is not None and abs(float(r["level"] or 0) - level) > 1e-9:
            continue
        out.append(
            {
                "dataset_id": r["dataset_id"],
                "corruption": name,
                "paneldx_flagged": r["status"] in ("warn", "fail"),
                "paneldx_claims_damage": r["status"] == "fail"
                or (r["status"] == "warn" and r["reason"] in CLAIMS_DAMAGE),
                "paneldx_status": r["status"],
                "paneldx_reason": r["reason"],
            }
        )
    return pd.DataFrame(out)


def _rates_table(d: pd.DataFrame, px: pd.DataFrame) -> list[str]:
    piv = d.pivot_table(
        index="corruption", columns=["tool", "setting"], values="flagged", aggfunc="mean"
    )
    piv = piv.reindex(ORDER)
    pxr = px.groupby("corruption").paneldx_flagged.mean().reindex(ORDER)
    pxc = px.groupby("corruption").paneldx_claims_damage.mean().reindex(ORDER)
    cols = list(piv.columns)
    head = (
        "| corruption | key broken? | "
        + " | ".join(f"{col[0]} {col[1]}" for col in cols)
        + " | paneldx, any warn | **paneldx, claims damage** |"
    )
    lines = ["## Share of panels flagged", "", head, "|---|---|" + "---|" * (len(cols) + 2)]
    for name in ORDER:
        if name not in piv.index:
            continue
        cells = [("-" if pd.isna(piv.loc[name, c]) else f"{piv.loc[name, c]:.0%}") for c in cols]
        pxv, pcv = pxr.get(name), pxc.get(name)
        pxs = (
            ("-" if pd.isna(pxv) else f"{pxv:.0%}")
            + " | "
            + ("-" if pd.isna(pcv) else f"**{pcv:.0%}**")
        )
        broken = "yes" if name in BREAKS_KEY else ("clean" if name == "none" else "no, key correct")
        lines.append(f"| `{name}` | {broken} | " + " | ".join(cells) + f" | {pxs} |")
    lines += [
        "",
        "Two paneldx columns. *Any warn* counts `warn` the way the other tools' failing "
        "checks are counted - the generous, symmetric reading. *Claims damage* is what the "
        "verdict actually asserts under protocol 3.23.0: `fail`, or `warn` with a reason that "
        "names damage. A `warn / persistence_only` is `not_verified` - the key held up and "
        "nothing corroborated it - and is not a claim of damage.",
        "",
    ]
    return lines


def _none_row(d: pd.DataFrame) -> list[str]:
    lines = ["## Read the `none` row first", ""]
    for (tool, setting), grp in d[d.corruption == "none"].groupby(["tool", "setting"]):
        rate = grp.flagged.mean()
        checks = "; ".join(
            sorted({c for s in grp.failed_checks.dropna() for c in s.split("; ") if c})
        )[:200]
        lines.append(
            f"- **{tool} {setting}** flags the undamaged file on {rate:.0%} of panels"
            + (f" — via `{checks}`" if checks else "")
            + "."
        )
    lines += [
        "",
        "A tool that flags the clean file cannot be credited with detecting damage when it "
        "flags a damaged one by the same check. The preregistered rule counts any failing "
        "check as a flag - that is the generous reading - and this row is what makes it "
        "interpretable.",
    ]
    return lines


def _which_check(d: pd.DataFrame) -> list[str]:
    lines = [
        "",
        "## Which check flagged, where one did",
        "",
        "| corruption | tool | setting | check |",
        "|---|---|---|---|",
    ]
    seen = set()
    for _, r in d[d.flagged].sort_values(["corruption", "tool", "setting"]).iterrows():
        k = (r.corruption, r.tool, r.setting, r.failed_checks)
        if k in seen:
            continue
        seen.add(k)
        lines.append(
            f"| `{r.corruption}` | {r.tool} | {r.setting} | {str(r.failed_checks)[:110]} |"
        )
    return lines


CARE_NOTES = [
    "",
    "## Two rows that need reading with care",
    "",
    "**`entity_merge`, paneldx 92% against 100%.** The one miss is `online_retail_ii`, "
    "where the merge produced duplicate entity-period cells at 0.994% of the panel. "
    "paneldx tolerates 1% because genuinely valid keys contain a few duplicates of their "
    "own; Great Expectations and pandera tolerate none. A zero-tolerance check catches "
    "this merge and also fails a real file with a handful of true duplicates. The line "
    "is not moved after seeing this result; the trade-off is recorded.",
    "",
    "**`entity_split`, deepchecks 85% and pandera B 54% against paneldx 8%.** Neither "
    "tool detects a split. The corruption writes the new labels as `16__split` - a "
    "string in an integer column - and deepchecks flags `Mixed Data Types` and `String "
    "Length Out Of Bounds` while pandera's inferred `int64` dtype fails on the same "
    "strings. A real split, one customer becoming two identifiers of the same format, "
    "triggers none of that. This is a benchmark artefact that flatters the baselines, "
    "and it is recorded as one: no tool in this comparison detects an entity split, "
    "paneldx included. A same-format split and an exit/re-entry detector are deferred "
    "to 0.7.0.",
]


def _errors(d: pd.DataFrame) -> list[str]:
    errors = d[d.error.notna()]
    lines = ["", f"## Tool errors: {len(errors)}", ""]
    if len(errors):
        for (tool, err), grp in errors.groupby(["tool", "error"]):
            lines.append(f"- {tool} ({len(grp)} cases): `{str(err)[:140]}`")
    else:
        lines.append("None.")
    return lines


def main(argv=None) -> int:
    args = argv or sys.argv[1:]
    run = Path(args[0])
    paneldx_run = Path(args[1]) / "cases.csv.gz" if len(args) > 1 else PANELDX_RUN
    d = pd.read_csv(run / "results.csv")
    import json

    plan = json.loads((run / "run.json").read_text())["plan"]
    px = paneldx_flags(plan, paneldx_run)
    lines = ["# Baseline comparison, protocol 3.29.0", ""]
    lines += [
        f"Seed 0, {d.dataset_id.nunique()} panels, {len(d)} tool-runs. "
        f"paneldx's column is the recorded `{paneldx_run.parent.name}` run, not re-run.",
        "",
    ]
    lines += [
        "A = the tool sees only the file under test. B = the tool is also given the clean "
        "panel to profile or compare against, which is more than unanchored paneldx gets.",
        "",
    ]
    lines += _rates_table(d, px) + _none_row(d) + _which_check(d) + CARE_NOTES + _errors(d)
    text = "\n".join(lines) + "\n"
    (run / "comparison.md").write_text(text)
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
