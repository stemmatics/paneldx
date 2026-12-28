"""Evaluate Gate A, all eight criteria, from a recorded development run.

    python -m validation.harness.gate_a validation/results/development/v0.6.0-gateA2

Reads the run's cases and summary, compares against the v0.5.0 recorded run and
against the first 0.6.0 run that failed criterion 4 as written, and writes
`gate_a.md` beside the run. Every number in that file comes from a committed
result; nothing here recomputes a verdict.

The criteria are the ones protocol 3.7.0 records, as amended by 3.12.0.
Criterion 4 as first written stays on record as failed and is not evaluated
here; 4a, 4b, 4c and 6 replaced it.

Every criterion reports what it could assess and what it could not, in that
order. A fit that declines to answer, a panel the engine never measured, a
corruption that moved nothing: each of those removes a case from a criterion's
population, and a rate over a population that abstention has quietly reduced is
not a result. Criterion 6 turned green once by exactly that route - the panel
the tool fails hardest on stopped being eligible, and nothing detected
improved - which is why the counts are printed rather than kept.
"""

from __future__ import annotations

import collections
import csv
import gzip
import json
import sys
from collections import defaultdict
from itertools import pairwise
from pathlib import Path

import numpy as np

from validation.harness import metrics
from validation.manifest import ROOT

V050 = ROOT / "validation" / "results" / "development" / "v0.5.0"
# The bar for criterion 4d: the worst unsafe acceptance any beyond-doubt
# procedure reached on the ten panels v0.5.0 saw. Established from those panels
# before the three newer ones were measured, so it is a bar the method already
# cleared somewhere rather than a line drawn around a result.
NEW_PANEL_BAR = 0.010


def _anchored_message(key: str, held: list[dict], rows, baseline, run):
    """The same criterion measured on the anchored cases, or None."""
    if not held:
        return None
    summary_free = {
        "1": lambda: criterion_1(held),
        "3": lambda: criterion_3(held),
        "4b": lambda: criterion_4b(held),
        "5": lambda: criterion_5(held),
        "6": lambda: criterion_6(held),
        "4a": lambda: criterion_4a(held, baseline, shared_panels(run)),
        "4d": lambda: criterion_4d(_without_baseline(held, shared_panels(run))),
    }
    if key not in summary_free:
        return None
    try:
        return summary_free[key]()[1]
    except (KeyError, ZeroDivisionError, IndexError):
        return None


def _with_anchor(key, result, held, rows, baseline, run):
    """Attach both readings to a criterion without changing its verdict.

    Three numbers, because two of them answer different questions. The
    all-cases figure is what the gate judges. The like-for-like pair share a
    denominator: dropping cases moves a rate on its own, and 4d's entity_merge
    moves 0.200 to 0.300 purely by losing a panel that abstains on everything.
    """
    passed, message = result
    anchored_here = _anchored_message(key, held, rows, baseline, run)
    if anchored_here is None:
        return result
    same_cases = [r for r in rows if _used_anchor(r)]
    alone_here = _anchored_message(key, same_cases, rows, baseline, run)

    tail: list[str] = []
    if alone_here is not None:
        tail += _block(f"**unanchored, the same {len(held)} of {len(rows)} cases:**", alone_here)
    tail += _block(f"**anchored, those same {len(held)} cases:**", anchored_here)
    if isinstance(message, list):
        return passed, [*message, *tail]
    return passed, " <br> ".join([message, *tail])


def _block(heading: str, body) -> list[str]:
    """One labelled reading, as a line or as its own table."""
    if isinstance(body, list):
        return ["", heading, "", *body]
    return [f"{heading} {body}"]


def _used_anchor(row: dict) -> bool:
    """Offered labels are not evidence that an external reference was usable."""
    return bool(
        row.get("anchored_status") and row.get("anchor_reference_source") == "confirmed_entities"
    )


def anchored(rows: list[dict]) -> list[dict]:
    """The same cases as the tool saw them with a customer's anchor.

    Only cases that actually carried one. A case with no anchor is dropped
    rather than counted as unchanged, so the anchored column is never flattered
    by cases that had no chance to differ.

    The estimate is swapped as well as the verdict. Criterion 4b reads only the
    estimate columns, so leaving them at their unanchored values made its
    anchored column a relabelled copy of the unanchored one - identical in every
    row by construction, which is not a measurement.
    """
    swap = {
        "status": "anchored_status",
        "reason": "anchored_reason",
        "outcome": "anchored_outcome",
        "contaminated_fraction": "anchored_fraction",
        "contaminated_low": "anchored_low",
        "contaminated_high": "anchored_high",
    }
    out = []
    for row in rows:
        if not _used_anchor(row):
            continue
        swapped = dict(row)
        for field, source in swap.items():
            if row.get(source) not in (None, ""):
                swapped[field] = row[source]
        out.append(swapped)
    return out


def both(rows: list[dict], measure) -> str:
    """One line carrying the tool alone and the tool with an anchor."""
    alone = measure(rows)
    with_anchor = anchored(rows)
    if not with_anchor:
        return f"{alone} | anchored: no case recorded a usable confirmed-history reference"
    return (
        f"{alone} | anchored ({len(with_anchor)} of {len(rows)} cases had one): "
        f"{measure(with_anchor)}"
    )


def mark(ok: bool) -> str:
    return "pass" if ok else "**FAIL**"


FIRST = ROOT / "validation" / "results" / "development" / "v0.6.0-gateA"

# 4a: keys broken beyond doubt. Level None means every level of the procedure.
BEYOND_DOUBT: dict[str, list[float] | None] = {
    "positional_rekey": None,
    "within_period_shuffle": None,
    "partial_corruption": [0.5],
    "entity_merge": [0.05, 0.1],
}
# 4b: lightly damaged keys, measured rather than compared.
LIGHTLY_DAMAGED: dict[str, list[float]] = {
    "partial_corruption": [0.01, 0.02, 0.05, 0.1, 0.2],
    "entity_merge": [0.01],
}
TOLERANCE = 0.05
MINIMUM_ENTITIES = 20
CLEAN_ESTIMATE = 0.05
FLAG_SHARE = 0.80
# Below this planted level the interval is not asked to cover the truth. The
# estimator's own stated limit is that damage this small is not detectable, and
# a bootstrap that returns [0, 0] cannot cover 0.01 however right it is.
COVERAGE_FLOOR = 0.05


def judgeable(row: dict) -> bool:
    """Whether the tool could reach a verdict on this panel at all.

    A panel below the entity floor abstains on every case by construction. Its
    cases cannot go wrong because they are never answered, so pooling them into
    a rate drags that rate toward zero for a reason that has nothing to do with
    how well the tool works.
    """
    return int(float(row["n_entities"])) >= MINIMUM_ENTITIES


def _rates(rows: list[dict]) -> dict[str, float | None]:
    """The four rates, weighted by corruption procedure as the protocol says."""
    scored = [r for r in rows if r["expectation"] != "no_effect"]
    broken: dict[str, list] = defaultdict(list)
    correct: dict[str, list] = defaultdict(list)
    every: dict[str, list] = defaultdict(list)
    for row in scored:
        pair = (row["status"], row["reason"])
        every[row["corruption"]].append(pair)
        if row["expectation"] == "broken_key":
            broken[row["corruption"]].append(pair)
        elif row["expectation"] == "key_correct":
            correct[row["corruption"]].append(pair)
    return {
        "unsafe": metrics.unsafe_acceptance(broken),
        "flagged": metrics.flag_rate(broken),
        "inconclusive": metrics.inconclusive_rate(every),
        "false_rejection": metrics.mean_of_group_means(correct, lambda item: item[0] == "fail"),
        "cases": len(scored),
    }


def split_rates(rows: list[dict]) -> tuple[dict, dict]:
    """The four rates for panels the tool can judge, and for those it cannot.

    Never added together. On the v0.6.0 manifest four of thirteen panels sit
    below the entity floor and carry 31% of every corrupted case; pooling them
    moved unsafe acceptance from 0.178 to roughly a third of that, which is a
    statement about the manifest rather than about the tool.
    """
    return (
        _rates([r for r in rows if judgeable(r)]),
        _rates([r for r in rows if not judgeable(r)]),
    )


class Outcome:
    """What a criterion found, and what it could not look at.

    The two never travel apart. `assessed` and `total` give the rate; `declined`
    counts the cases abstention removed from the population and `why` says what
    removed them. A criterion with cases it could not assess cannot pass while
    they outnumber the ones it assessed and failed - otherwise abstaining more
    carefully is a way to turn a criterion green.
    """

    def __init__(self, hits: int, assessed: int, declined: int = 0, why: str = "", note: str = ""):
        self.hits, self.assessed, self.declined, self.why, self.note = (
            hits,
            assessed,
            declined,
            why,
            note,
        )

    @property
    def failures(self) -> int:
        return self.assessed - self.hits

    @property
    def outnumbered(self) -> bool:
        """Whether more cases abstained than were assessed and failed."""
        return self.declined > self.failures

    def line(self, rate: str) -> str:
        parts = [rate]
        if self.declined:
            parts.append(f"{self.declined} not assessable: {self.why}")
        if self.note:
            parts.append(self.note)
        return "; ".join(parts)


def load_cases(run: Path) -> list[dict]:
    with gzip.open(run / "cases.csv.gz", "rt") as handle:
        return list(csv.DictReader(handle))


def _float(value: object) -> float:
    """A number, or NaN for anything a run did not record."""
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return float("nan")


def _level(row: dict) -> float | None:
    return None if row["level"] in ("", "None") else float(row["level"])


def criterion_1(rows: list[dict]) -> tuple[bool, str]:
    """Population shrinks: a panel with no invariant column to remove is
    recorded NO_EFFECT and drops out. Gate A2 assessed 9 of 13 panels."""
    asked = [r for r in rows if r["corruption"] == "invariant_column_removal"]
    kept = [r for r in asked if r["expectation"] == "key_correct"]
    declined = len(asked) - len(kept)
    if not kept:
        return False, "no assessable invariant_column_removal cases"
    share = sum(r["status"] == "inconclusive" for r in kept) / len(kept)
    outcome = Outcome(
        hits=sum(r["status"] != "inconclusive" for r in kept),
        assessed=len(kept),
        declined=declined,
        why="the panel had no invariant column to remove",
    )
    return share <= 0.20, outcome.line(f"{share:.1%} inconclusive over {len(kept)} assessable")


def criterion_2(summary: dict, rows: list[dict]) -> tuple[bool, str]:
    """False rejection on **undamaged** panels, with the real rate beside it.

    The criterion only ever tested the one uncorrupted case per panel, and was
    worded as though it covered documented keys generally. It does not. A key
    stays correct under every corruption that damages something other than the
    key - missing values, dropped columns, added gaps - and those cases are
    key-correct too. Counting only the undamaged ones understates the rate by
    an order of magnitude, and the sentence went into sales conversations and a
    paper, so it says what it measures now.

    Population cannot shrink: every panel has one uncorrupted case, and an
    abstention on it is still a case that was not a false rejection.
    """
    fr = summary["documented_key_false_rejection"]
    correct = [r for r in rows if r["expectation"] == "key_correct" and judgeable(r)]
    rejected = [r for r in correct if r["status"] == "fail"]
    rate = len(rejected) / len(correct) if correct else float("nan")
    worst = collections.Counter(r["dataset_id"] for r in rejected).most_common(1)
    concentration = f", {worst[0][1]} of them on {worst[0][0]}" if worst and len(rejected) else ""
    return fr["successes"] == 0, (
        f"{fr['successes']} of {fr['n']} undamaged panels rejected, none not assessable. "
        f"Beside it, every key-correct case on judgeable panels: "
        f"**{len(rejected)} of {len(correct)} = {rate:.3f}**{concentration}. "
        f"Raw files asserted in tests/validation/test_raw_panels.py"
    )


def criterion_4d(new_only: list[dict]) -> tuple[bool, list[str]]:
    """The panels with no v0.5.0 baseline, held to the shared ten's worst.

    4a compares against v0.5.0, which only ever saw ten panels, so the three
    newer ones were governed by no criterion at all. The bar is 0.010, the worst
    unsafe-acceptance any beyond-doubt procedure reached on the shared ten - a
    number established before these panels' results were seen, so it is not a
    line drawn around the answer.
    """
    if not new_only:
        return True, ["| 4d | no panels without a v0.5.0 baseline | n/a |"]
    panels = sorted({r["dataset_id"] for r in new_only})
    lines = [
        "",
        f"**4d - panels with no v0.5.0 baseline** ({', '.join(panels)}), bar {NEW_PANEL_BAR:.3f}:",
        "",
        "| Procedure (levels) | unsafe acceptance | cases | not assessable | |",
        "|---|---|---|---|---|",
    ]
    ok = True
    for name, levels in BEYOND_DOUBT.items():
        kept = [
            r
            for r in new_only
            if r["corruption"] == name
            and r["expectation"] == "broken_key"
            and (levels is None or _level(r) in levels)
        ]
        rate = _unsafe_rate(kept)
        which = "all levels" if levels is None else ", ".join(str(v) for v in levels)
        if rate is None:
            lines.append(f"| `{name}` ({which}) | - | 0 | 0 | no cases |")
            continue
        passed = rate <= NEW_PANEL_BAR
        ok &= passed
        lines.append(f"| `{name}` ({which}) | {rate:.3f} | {len(kept)} | 0 | {mark(passed)} |")
    return ok, lines


def criterion_3(rows: list[dict]) -> tuple[bool, str]:
    asked = [r for r in rows if r["corruption"] == "positional_rekey"]
    rekeys = [r for r in asked if r["expectation"] != "no_effect"]
    caught = sum(r["reason"] == "positional_key_detected" for r in rekeys)
    outcome = Outcome(
        hits=caught,
        assessed=len(rekeys),
        declined=len(asked) - len(rekeys),
        why="the rekey moved fewer than half the rows",
    )
    return bool(rekeys) and caught == len(rekeys), outcome.line(
        f"{caught} of {len(rekeys)} assessable caught"
    )


def _unsafe_rate(rows: list[dict]) -> float | None:
    if not rows:
        return None
    return sum(metrics.is_unsafe(r["status"], r["reason"]) for r in rows) / len(rows)


def shared_panels(run: Path) -> set[str]:
    """Panels both this run and v0.5.0 measured.

    A rate over one set of panels is not comparable with a rate over another.
    v0.5.0 saw ten panels; the 0.6.0 manifest has thirteen, and the three new
    ones are not neutral - one sits below the entity floor and abstains, two
    are large and hard. Which way the mixture nets out is unknown, and a
    criterion that reads "no higher than v0.5.0" cannot be scored across it.
    """
    try:
        old = set(json.loads((V050 / "run.json").read_text())["datasets"])
        now = set(json.loads((run / "run.json").read_text())["datasets"])
    except (FileNotFoundError, KeyError):
        return set()
    return old & now


def criterion_4a(rows: list[dict], baseline: dict, shared: set[str]) -> tuple[bool, list[str]]:
    """Beyond-doubt procedures: no higher than v0.5.0, on the panels both saw.

    Panels only this run measured are reported on their own line and never
    added to the comparison, because v0.5.0 never saw them.
    """
    lines, ok = [], True
    old = baseline["broken_key_by_corruption"]
    comparable = [r for r in rows if r["dataset_id"] in shared]
    new_only = [r for r in rows if r["dataset_id"] not in shared]
    for name, levels in BEYOND_DOUBT.items():
        passed, line = _compare_procedure(comparable, old, name, levels)
        ok &= passed
        lines.append(line)
    lines.extend(_new_panel_lines(new_only, shared))
    return ok, lines


def _baseline_rate(entry: dict) -> float | None:
    """The baseline's per-procedure rate. v0.5.0 had no reasons, so its file's
    `unsafe_acceptance_rate` is pass-or-warn; files from 0.7.1 name it so."""
    rate = entry.get("unsafe_acceptance_rate", entry.get("pass_or_warn_rate"))
    return None if rate is None else float(rate)


def _compare_procedure(rows, old: dict, name: str, levels) -> tuple[bool, str]:
    """One procedure's rate against v0.5.0's, on the panels both runs saw."""
    asked = [r for r in rows if r["corruption"] == name and (levels is None or _level(r) in levels)]
    kept = [r for r in asked if r["expectation"] == "broken_key"]
    now = _unsafe_rate(kept)
    was = _baseline_rate(old.get(name, {}))
    which = "all levels" if levels is None else ", ".join(str(v) for v in levels)
    if now is None or was is None:
        return True, f"| `{name}` ({which}) | - | - | no comparable cases | - |"
    passed = now <= was + 1e-9
    declined = len(asked) - len(kept)
    note = f"{len(kept)} assessable" + (f", {declined} not" if declined else "")
    return passed, (
        f"| `{name}` ({which}) | {was:.3f} | {now:.3f} | {note} | "
        f"{'ok' if passed else '**worse**'} |"
    )


def _without_baseline(rows: list[dict], shared: set[str]) -> list[dict]:
    """Cases on panels v0.5.0 never measured, which 4a cannot score."""
    return [r for r in rows if r["dataset_id"] not in shared]


def _new_panel_lines(new_only: list[dict], shared: set[str]) -> list[str]:
    """Panels v0.5.0 never saw, reported apart and never added in."""
    if not new_only:
        return []
    panels = sorted({r["dataset_id"] for r in new_only})
    lines = ["", f"Not comparable with v0.5.0, which never saw {', '.join(panels)}:", ""]
    lines += ["| Procedure (levels) | this run | |", "|---|---|---|"]
    for name, levels in BEYOND_DOUBT.items():
        kept = [
            r
            for r in new_only
            if r["corruption"] == name
            and r["expectation"] == "broken_key"
            and (levels is None or _level(r) in levels)
        ]
        rate = _unsafe_rate(kept)
        which = "all levels" if levels is None else ", ".join(str(v) for v in levels)
        shown = "-" if rate is None else f"{rate:.3f}"
        lines.append(f"| `{name}` ({which}) | {shown} | {len(kept)} cases, not scored |")
    return lines


def _clean_estimate(rows: list[dict], panel: str) -> float:
    """The panel's own reading on its uncorrupted key, or NaN."""
    for row in rows:
        if row["dataset_id"] == panel and row["corruption"] == "none":
            return _float(row.get("contaminated_fraction"))
    return float("nan")


def _panel_verdict(cases: list[dict], level: float, baseline: float) -> tuple[int, int, int]:
    """Cases that hit the band, cases assessed, and cases that declined.

    Three amendments to how this reads, all recorded in protocol 3.12.0.

    A fit that could not identify two groups has no estimate, so it is neither
    inside the band nor outside it. It declines, and is counted apart rather
    than scored as a miss.

    Below 5% planted damage the interval is not asked to cover the truth. The
    method's own stated limit is that damage that small is not detectable, and
    a bootstrap returning [0, 0] cannot cover 0.01 however right the point
    estimate is.

    On a panel whose clean key already reads above 5%, the band is measured on
    the rise above that panel's own baseline. Absolute agreement assumes a zero
    baseline and a heterogeneous panel does not have one.
    """
    floored = baseline if np.isfinite(baseline) and baseline > CLEAN_ESTIMATE else 0.0
    hits = assessed = declined = 0
    for case in cases:
        estimate = _float(case.get("contaminated_fraction"))
        if not np.isfinite(estimate):
            declined += 1
            continue
        assessed += 1
        within = abs((estimate - floored) - level) <= TOLERANCE
        if level < COVERAGE_FLOOR:
            hits += within
            continue
        low = _float(case.get("contaminated_low")) - floored
        high = _float(case.get("contaminated_high")) - floored
        hits += bool(within and low <= level <= high)
    return hits, assessed, declined


def _lightly_damaged_cases(rows: list[dict], name: str, level: float) -> dict[str, list[dict]]:
    by_panel: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        if (
            r["corruption"] == name
            and r["expectation"] == "broken_key"
            and _level(r) == level
            and int(float(r["n_entities"])) >= MINIMUM_ENTITIES
        ):
            by_panel[r["dataset_id"]].append(r)
    return by_panel


def _score_level(rows, by_panel: dict[str, list[dict]], level: float) -> tuple[Outcome, list[str]]:
    hits = assessed = declined = 0
    missed = []
    for panel, cases in sorted(by_panel.items()):
        panel_hits, panel_assessed, panel_declined = _panel_verdict(
            cases, level, _clean_estimate(rows, panel)
        )
        hits += panel_hits
        assessed += panel_assessed
        declined += panel_declined
        if panel_assessed and panel_hits < panel_assessed:
            missed.append(f"{panel} ({panel_hits}/{panel_assessed})")
    return Outcome(hits, assessed, declined, "fit not identifiable"), missed


def criterion_4b(rows: list[dict]) -> tuple[bool, list[str]]:
    """Lightly damaged keys: the estimate tracks the damage that was planted."""
    lines, ok = [], True
    for name, levels in LIGHTLY_DAMAGED.items():
        for level in levels:
            by_panel = _lightly_damaged_cases(rows, name, level)
            if not by_panel:
                continue
            outcome, missed = _score_level(rows, by_panel, level)
            hits, assessed = outcome.hits, outcome.assessed
            passed = assessed > 0 and hits == assessed and not outcome.outnumbered
            ok &= passed
            rate = f"{hits} of {assessed} assessable" + (
                "" if not missed else "; missed " + ", ".join(missed)
            )
            lines.append(
                f"| `{name}` {level} | {len(by_panel)} panels | {outcome.line(rate)} | "
                f"{'ok' if passed else '**fail**'} |"
            )
    return ok, lines


def _partial_corruption_by_level(rows: list[dict]) -> tuple[dict[float, list[dict]], int]:
    """Assessable partial_corruption cases per level, and how many were not.

    Held to panels with enough entities to judge, as the criterion says, and to
    corruptions that moved something.
    """
    by_level: dict[float, list[dict]] = defaultdict(list)
    declined = 0
    for row in rows:
        level = _level(row)
        if row["corruption"] != "partial_corruption" or level is None:
            continue
        if int(float(row["n_entities"])) < MINIMUM_ENTITIES or row["expectation"] != "broken_key":
            declined += 1
            continue
        by_level[level].append(row)
    return by_level, declined


def criterion_5(rows: list[dict]) -> tuple[bool, str]:
    """Population shrinks through NO_EFFECT, and is held to panels with enough
    entities to judge, as the criterion says."""
    by_level, declined = _partial_corruption_by_level(rows)
    levels = sorted(by_level)
    rates = [_unsafe_rate(by_level[lvl]) or 0.0 for lvl in levels]
    monotone = all(b <= a + 1e-9 for a, b in pairwise(rates))
    lower = bool(rates) and rates[-1] < rates[0]
    curve = ", ".join(f"{lvl}: {rate:.3f}" for lvl, rate in zip(levels, rates, strict=True))
    assessed = sum(len(by_level[lvl]) for lvl in levels)
    outcome = Outcome(
        hits=assessed if (monotone and lower) else 0,
        assessed=assessed,
        declined=declined,
        why="fewer than 20 entities, or the corruption moved nothing",
    )
    return monotone and lower, outcome.line(curve)


def _criterion_6_population(rows: list[dict]) -> tuple[list[dict], set, set]:
    """The 10%-damage cases, the panels that can be assessed, and those that cannot."""
    clean = {
        r["dataset_id"]: _float(r.get("contaminated_fraction"))
        for r in rows
        if r["corruption"] == "none"
    }
    at_ten = [
        r
        for r in rows
        if r["corruption"] == "partial_corruption"
        and _level(r) == 0.1
        and int(float(r["n_entities"])) >= MINIMUM_ENTITIES
    ]
    panels = {r["dataset_id"] for r in at_ten}
    readable = {d for d in panels if np.isfinite(clean.get(d, float("nan")))}
    return at_ten, {d for d in readable if clean[d] < CLEAN_ESTIMATE}, panels - readable


def criterion_6(rows: list[dict]) -> tuple[bool, str]:
    """Panels clean below 0.05: at least 80% of 10% cases flagged.

    Eligibility is itself an abstention, and it caught us out. A panel whose
    clean fit cannot be identified has no clean estimate, so it silently left
    the population - and the panel it removed was the one the tool fails
    hardest on, which turned this criterion green without a single detection
    improving. The not-assessable count prints beside the rate, and the
    criterion cannot pass while it outnumbers the failures.
    """
    at_ten, eligible, unassessable = _criterion_6_population(rows)
    kept = [r for r in at_ten if r["dataset_id"] in eligible]
    if not kept:
        return False, "no assessable panels"

    flagged = sum(metrics.is_flagged(r["status"], r["reason"]) for r in kept)
    outcome = Outcome(
        hits=flagged,
        assessed=len(kept),
        declined=sum(1 for r in at_ten if r["dataset_id"] in unassessable),
        why=_unassessable_reason(unassessable),
    )
    if outcome.outnumbered:
        outcome.note = "NOT PASSED - not assessable count exceeds the failures"
    share = flagged / len(kept)
    rate = (
        f"{flagged} of {len(kept)} assessable = {share:.1%} "
        f"on {len(eligible)} panels ({', '.join(sorted(eligible))})"
    )
    return share >= FLAG_SHARE and not outcome.outnumbered, outcome.line(rate)


def _unassessable_reason(panels: set) -> str:
    if not panels:
        return ""
    return f"{', '.join(sorted(panels))}, clean fit not identifiable"


def evaluate(run: Path) -> tuple[bool, str]:
    rows = load_cases(run)
    summary = json.loads((run / "overall_summary.json").read_text())
    # The protocol version lives in run.json rather than in the summary.
    record = run / "run.json"
    if "protocol_version" not in summary and record.exists():
        summary["protocol_version"] = json.loads(record.read_text()).get("protocol_version", "?")
    baseline = json.loads((V050 / "overall_summary.json").read_text())
    first = json.loads((FIRST / "overall_summary.json").read_text()) if FIRST.exists() else None

    results = {
        "1": criterion_1(rows),
        "2": criterion_2(summary, rows),
        "3": criterion_3(rows),
        "4a": criterion_4a(rows, baseline, shared_panels(run)),
        "4b": criterion_4b(rows),
        "4d": criterion_4d(_without_baseline(rows, shared_panels(run))),
        "5": criterion_5(rows),
        "6": criterion_6(rows),
    }
    # Every criterion twice: the tool alone, which is what the gate judges, and
    # the tool given a customer's anchor, printed beside it. The anchored figure
    # never changes a pass or a fail - it is there so the gap between what the
    # tool can do unaided and what it can do with twenty confirmed entities is
    # visible on every line rather than argued for in prose.
    held = anchored(rows)
    results = {k: _with_anchor(k, v, held, rows, baseline, run) for k, v in results.items()}
    green = all(value[0] for value in results.values())
    return green, _render(run, summary, baseline, first, results, green, rows)


def _headline_row(name: str, summary: dict) -> str:
    flag = summary.get("broken_key_flag_rate")
    flag_text = f"{flag:.3f}" if isinstance(flag, float) else "-"
    return (
        f"| {name} | {summary['broken_key_unsafe_acceptance']['point']:.3f} | {flag_text} | "
        f"{summary['inconclusive_rate']['point']:.3f} | "
        f"{summary['documented_key_false_rejection']['point']:.3f} |"
    )


def _show(value: float | None) -> str:
    return "-" if value is None else f"{value:.3f}"


def _split_table(rows: list[dict]) -> list[str]:
    """Every rate twice: panels the tool can judge, and panels it cannot.

    Never one number. Four of the thirteen panels sit below the entity floor
    and abstain on every case by construction, and they carry 31% of the
    corrupted cases. Pooled, they drag the headline toward zero for a reason
    that is a property of the manifest rather than of the tool.
    """
    can, cannot = split_rates(rows)
    return [
        "## Every rate, split by whether the tool could judge the panel",
        "",
        "| Population | cases | unsafe acceptance | flag rate | inconclusive | false rejection |",
        "|---|---:|---|---|---|---|",
        f"| panels it can judge (>= {MINIMUM_ENTITIES} entities) | {can['cases']} | "
        f"{_show(can['unsafe'])} | {_show(can['flagged'])} | {_show(can['inconclusive'])} | "
        f"{_show(can['false_rejection'])} |",
        f"| panels it structurally cannot | {cannot['cases']} | {_show(cannot['unsafe'])} | "
        f"{_show(cannot['flagged'])} | {_show(cannot['inconclusive'])} | "
        f"{_show(cannot['false_rejection'])} |",
        "",
        "The two lines are never added. A case on a panel below the entity floor",
        "cannot go wrong, because the tool never answers it.",
        "",
    ]


def _criteria_table(results: dict, inconclusive: float, unsafe: float, mark) -> list[str]:
    c1, c2, c3, c5, c6 = (results[k] for k in ("1", "2", "3", "5", "6"))
    ok_4a, ok_4b = results["4a"][0], results["4b"][0]
    return [
        "| # | Criterion | Measured | |",
        "|---|---|---|---|",
        "| 1 | correct-key inconclusive <= 20% under `invariant_column_removal` | "
        f"{c1[1]} | {mark(c1[0])} |",
        f"| 2 | false rejection 0 on **undamaged** panels | {c2[1]} | {mark(c2[0])} |",
        f"| 3 | every scored rekey caught | {c3[1]} | {mark(c3[0])} |",
        "| 4a | keys broken beyond doubt: unsafe acceptance <= v0.5.0 | see below | "
        f"{mark(ok_4a)} |",
        "| 4b | lightly damaged keys: estimate within +/-0.05, covered | see below | "
        f"{mark(ok_4b)} |",
        f"| 4c | inconclusive rate beside every rate | {inconclusive:.3f}, "
        f"printed beside {unsafe:.3f} | pass |",
        f"| 4d | panels with no v0.5.0 baseline: unsafe acceptance <= {NEW_PANEL_BAR:.3f} | "
        f"see below | {mark(results['4d'][0])} |",
        f"| 5 | `partial_corruption` acceptance falls with damage | {c5[1]} | {mark(c5[0])} |",
        f"| 6 | >= 80% of 10% cases flagged on clean panels | {c6[1]} | {mark(c6[0])} |",
    ]


def _render(
    run: Path,
    summary: dict,
    baseline: dict,
    first: dict | None,
    results: dict,
    green: bool,
    rows: list[dict],
) -> str:
    lines_4a, lines_4b = results["4a"][1], results["4b"][1]
    inconclusive = summary["inconclusive_rate"]["point"]
    unsafe = summary["broken_key_unsafe_acceptance"]["point"]
    try:
        where = str(run.relative_to(ROOT))
    except ValueError:
        where = str(run)
    text = [
        f"# Gate A: `{run.name}`",
        "",
        f"Protocol {summary.get('protocol_version', '?')}. {summary['cases']} cases. "
        f"Every number below comes from `{where}`.",
        "",
        *_criteria_table(results, inconclusive, unsafe, mark),
        "",
        f"**Gate A is {'green' if green else 'not green'}.**",
        "",
        "## 4a - keys broken beyond doubt",
        "",
        "| Procedure (levels) | v0.5.0 | this run | |",
        "|---|---|---|---|",
        *lines_4a,
        "",
        "Unsafe acceptance is reason-aware here: a `warn` whose reason is evidence",
        "against the key is a flag. v0.5.0 had no such reasons and its `warn` counts as",
        "acceptance, so the comparison favours v0.5.0 where it differs.",
        "",
        "## 4b - lightly damaged keys",
        "",
        "| Procedure and level | Panels >= 20 entities | Result | |",
        "|---|---|---|---|",
        *lines_4b,
        "",
        *results["4d"][1],
        "",
        *_split_table(rows),
        "## Headline, with abstention beside every rate (4c)",
        "",
        "| Run | unsafe acceptance | flag rate | inconclusive | false rejection |",
        "|---|---|---|---|---|",
        _headline_row("v0.5.0", baseline),
    ]
    if first is not None:
        text.append(_headline_row("v0.6.0-gateA (criterion 4 as written: failed)", first))
    text += [_headline_row(run.name, summary), ""]
    return "\n".join(text)


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    if len(args) != 1:
        print("usage: python -m validation.harness.gate_a <run directory>", file=sys.stderr)
        return 2
    run = Path(args[0]).resolve()
    green, text = evaluate(run)
    (run / "gate_a.md").write_text(text)
    print(text)
    return 0 if green else 1


if __name__ == "__main__":
    sys.exit(main())
