"""Render a standalone HTML audit report."""

from __future__ import annotations

import json
import math
from collections.abc import Iterable
from html import escape

import numpy as np

from .audit import AuditResult
from .fingerprints import RANK_LOCK
from .keys import KeyReport

_CSS = """
:root {
  --bg: #ffffff; --panel: #f7f8fa; --border: #e3e6ea;
  --fg: #14171a; --muted: #5b6570;
  --fail: #c0392b; --warn: #a86612; --pass: #1f7a4d; --inconclusive: #44559e;
  --fail-bg: #fdeceb; --warn-bg: #fdf4e3; --pass-bg: #e9f6ef;
  --inconclusive-bg: #eceffb;
  --mono: ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas, monospace;
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #14171a; --panel: #1c2024; --border: #2b3138;
    --fg: #e8eaed; --muted: #99a2ad;
    --fail: #ff8a80; --warn: #ffc46b; --pass: #78d9a6; --inconclusive: #9fb1f5;
    --fail-bg: #2e1b1a; --warn-bg: #2d2416; --pass-bg: #14291f;
    --inconclusive-bg: #1b2138;
  }
}
* { box-sizing: border-box; }
body {
  margin: 0; padding: 2.5rem 1.5rem; background: var(--bg); color: var(--fg);
  font: 15px/1.6 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
}
.wrap { max-width: 860px; margin: 0 auto; }
h1 { font-size: 1.5rem; margin: 0 0 .25rem; letter-spacing: -.01em; }
h2 { font-size: 1rem; margin: 2.5rem 0 .75rem; text-transform: uppercase;
     letter-spacing: .06em; color: var(--muted); font-weight: 600; }
.sub { color: var(--muted); margin: 0 0 2rem; font-size: .9rem; }
.sub code { font-family: var(--mono); font-size: .85em; }

.banner { border-radius: 10px; padding: 1rem 1.25rem; margin-bottom: 2rem;
          border: 1px solid; font-weight: 600; }
.banner.fail { background: var(--fail-bg); border-color: var(--fail); color: var(--fail); }
.banner.warn { background: var(--warn-bg); border-color: var(--warn); color: var(--warn); }
.banner.pass { background: var(--pass-bg); border-color: var(--pass); color: var(--pass); }
.banner.inconclusive { background: var(--inconclusive-bg);
                       border-color: var(--inconclusive); color: var(--inconclusive); }

.finding { display: flex; gap: .9rem; padding: .9rem 0; border-top: 1px solid var(--border); }
.finding:last-child { border-bottom: 1px solid var(--border); }
.chip { flex: none; font-size: .7rem; font-weight: 700; letter-spacing: .06em;
        padding: .18rem .5rem; border-radius: 4px; height: fit-content; margin-top: .15rem; }
.chip.fail { background: var(--fail-bg); color: var(--fail); }
.chip.warn { background: var(--warn-bg); color: var(--warn); }
.chip.pass { background: var(--pass-bg); color: var(--pass); }
.chip.inconclusive { background: var(--inconclusive-bg); color: var(--inconclusive); }
.finding-head { font-weight: 600; }
.finding-detail { color: var(--muted); font-size: .9rem; margin-top: .15rem; }

.card { background: var(--panel); border: 1px solid var(--border);
        border-radius: 10px; padding: 1.1rem 1.25rem; margin-bottom: .9rem; }
.card h3 { margin: 0 0 .75rem; font-size: .95rem; font-family: var(--mono); }
table { width: 100%; border-collapse: collapse; font-size: .88rem; }
td, th { padding: .3rem 0; vertical-align: top; }
th { color: var(--muted); width: 45%; padding-right: 1rem;
     text-align: left; font-weight: 400; }
td.num { font-family: var(--mono); }
.cols { font-family: var(--mono); font-size: .82rem; color: var(--muted);
        word-break: break-word; }
.scroll { overflow-x: auto; }
footer { margin-top: 3rem; padding-top: 1rem; border-top: 1px solid var(--border);
         color: var(--muted); font-size: .82rem; }
"""

_LABEL = {"fail": "FAIL", "warn": "WARN", "pass": "PASS", "inconclusive": "INCONCLUSIVE"}
# Which check each finding code belongs to. The banner reports one status per
# check rather than a single overall word, so a reader can see which check
# failed without reading the findings first.
_CHECK = {
    "key_supported": "Entity key",
    "key_not_verified": "Entity key",
    "key_checked_against": "Entity key",
    "key_weak": "Entity key",
    "key_break_suspected": "Entity key",
    "key_inconclusive": "Entity key",
    "key_contradicted": "Entity key",
    "key_pack_violation": "Entity key",
    "pack_data_quality": "Domain packs",
    "pack_code_change": "Domain packs",
    "key_positional": "Entity key",
    "key_missing": "Entity key",
    "discovery_inconclusive": "Entity key",
    "leakage": "Target reconstruction",
    "leakage_suspect": "Target reconstruction",
    "leakage_inconclusive": "Target reconstruction",
    "leakage_clean": "Target reconstruction",
    "nonlinear_leakage": "Non-linear reconstruction",
    "nonlinear_leakage_suspect": "Non-linear reconstruction",
    "nonlinear_leakage_inconclusive": "Non-linear reconstruction",
    "nonlinear_leakage_clean": "Non-linear reconstruction",
    "baseline": "Persistence baseline",
    "baseline_inconclusive": "Persistence baseline",
    "counters": "Cumulative counters",
    "counters_inconclusive": "Cumulative counters",
}


def _banner(findings) -> str:
    """One status per check, worst first.

    `result.worst` is still what drives the exit code; this is for the reader,
    who otherwise learns only that something failed.
    """
    seen: dict[str, str] = {}
    for finding in findings:
        check = _CHECK.get(finding.code, "Other checks")
        if check not in seen:
            seen[check] = finding.status
    if not seen:
        return "Nothing to report."
    return " &middot; ".join(f"{check}: {_LABEL[status]}" for check, status in seen.items())


def _num(value: float, digits: int = 3) -> str:
    """Format a finite measurement."""
    return f"{value:.{digits}f}" if math.isfinite(value) else "not available"


def _rows(pairs: Iterable[tuple[str, str]]) -> str:
    return "".join(
        f"<tr><th scope='row'>{escape(k)}</th><td class='num'>{escape(str(v))}</td></tr>"
        for k, v in pairs
    )


_MEASUREMENT_NOTE = {
    "declared_invariant_broken": "the key was already contradicted by the declared invariant",
    "positional_key_detected": "the key was already identified as a row numbering",
    "declared_monotone_broken": "the key was already contradicted by the declared counter",
    "duplicate_entity_period": "the key already repeats within a period",
    "too_few_entities": "there are too few entities to judge",
    "too_few_periods": "there are too few periods to judge",
    "too_few_transitions": "there are too few within-entity transitions to judge",
    "no_usable_columns": "no column outside the key and period carries evidence",
    "no_complete_rows": "no row carries both a complete key and a period",
}


def _measurement_rows(rep: KeyReport) -> list[tuple[str, str]]:
    """The measured evidence, or one line saying why there is none.

    A key settled by a contradiction is never measured, so its evidence fields
    hold defaults. Printing them would read as "explained 0 of 0 columns",
    which is a measurement that did not happen.
    """
    if not rep.was_measured:
        why = _MEASUREMENT_NOTE.get(rep.blocked_by or "", "the check stopped before measuring")
        return [("measurement", f"skipped - {why}")]
    rows = [
        (
            "columns supporting",
            f"{rep.evidence:.0f} of {rep.n_usable_cols} ({rep.evidence_frac:.0%})",
        ),
        ("entities without continuity", _contamination_cell(rep.contamination)),
        (
            "invariance breach",
            f"{_num(rep.invariance_violation)} (shuffled {_num(rep.null_invariance_violation)})",
        ),
        (
            "monotonicity breach",
            f"{_num(rep.monotonicity_violation)} "
            f"(shuffled {_num(rep.null_monotonicity_violation)})",
        ),
    ]
    if rep.fingerprint is not None and rep.fingerprint.evidence == RANK_LOCK:
        rows.append(("every ID keeps its rank of", rep.fingerprint.column))
    elif rep.fingerprint is not None:
        rows.append(("reproduces the order of", rep.fingerprint.column))
    if rep.reviewed is not None:
        rows.append(
            (
                "before review",
                f"{rep.reviewed.fraction:.0%} "
                f"(95% interval {rep.reviewed.low:.0%}-{rep.reviewed.high:.0%}); "
                f"{rep.review_confirmed} of {rep.review_answered} reviewed confirmed real",
            )
        )
    if rep.contamination.entities:
        shown = ", ".join(str(item) for item in rep.contamination.entities[:10])
        more = len(rep.contamination.entities) - 10
        rows.append(("most likely mislinked", shown + (f" and {more} more" if more > 0 else "")))
    if rep.contamination.entities_too_short:
        # A real finding for the reader, not an aside: an entity seen once
        # cannot have its links checked, and knowing how many of those there
        # are says something about the data no verdict does.
        total = rep.contamination.entities_too_short + rep.contamination.scored_count
        rows.append(
            (
                "entities seen too few times to check",
                f"{rep.contamination.entities_too_short:,} of {total:,}",
            )
        )
    rows.extend(_sample_rows(rep.sample))
    return rows


_CONTAMINATION_NOTE = {
    "contamination_not_identifiable": (
        "not estimated - the fit could not separate mislinked entities from the rest"
    ),
    "not_measured": "not estimated",
}


def _contamination_cell(estimate) -> str:
    """The share of mislinked entities, or why there is no share to give.

    Never a number from a fit that failed. A failed fit returns whatever the
    search started from, and 0.00 or 0.50 printed in this row reads as a
    measurement rather than as its absence.
    """
    if not estimate.measured:
        return _CONTAMINATION_NOTE.get(estimate.status, "not estimated")
    return f"{estimate.fraction:.0%} (95% interval {estimate.low:.0%}-{estimate.high:.0%})"


def _sample_rows(sample) -> list[tuple[str, str]]:
    """What the measurement ran on, when it did not run on everything.

    Said plainly: a rate measured on part of a panel is not the rate on the
    whole one, and a reader should not have to assume either way. The windows
    are named so the same answer can be reproduced.
    """
    if not sample.sampled:
        return []
    rows = [("measured on", sample.describe())]
    if sample.windows:
        spans = ", ".join(f"{first}..{last}" for first, last in sample.windows[:4])
        more = len(sample.windows) - 4
        rows.append(("period windows", spans + (f" and {more} more" if more > 0 else "")))
    return rows


def _declared_rows(rep: KeyReport) -> list[tuple[str, str]]:
    """What the caller declared, and by how much the key broke it."""
    rows = []
    for column, rate in sorted(rep.declared_violations.items()):
        affected = rep.declared_violation_entities.get(column)
        count = f" ({affected:,} affected)" if affected is not None else ""
        rows.append((f"declared column broken: {column}", f"{rate:.1%}{count}"))
    return rows


def _linkage_rows(rep: KeyReport) -> list[tuple[str, str]]:
    """Linkage against random assignment, and the split check as a measurement."""
    rows: list[tuple[str, str]] = []
    link = rep.linkage
    if link.measured:
        rows.append(
            (
                "linkage vs random",
                f"next row closest of {link.alternatives + 1} in {link.share:.0%} of transitions "
                f"(chance {link.chance:.0%}, p={link.p:.3f})",
            )
        )
    sp = rep.split
    if sp.measured and sp.suspected:
        rows.append(
            (
                "split check (not a verdict)",
                f"leavers matched by arrivers in {sp.periods_flagged} of {sp.periods_tested} "
                f"periods; {len(sp.pairs)} pairs named. On churny panels this is what ordinary "
                f"turnover looks like too",
            )
        )
    return rows


def _confirmation_rows(rep: KeyReport) -> list[tuple[str, str]]:
    """Confirmations that were offered and could not be used, shown as a row.

    Never omitted when it happened. A reader who supplied twenty entities and
    sees no mention of them has been told the tool used something it did not.
    """
    refusal = getattr(rep, "review_refusal", "")
    return [("confirmations refused", refusal)] if refusal else []


def _anchor_rows(rep: KeyReport) -> list[tuple[str, str]]:
    """Anchor lookups and their exact tests, when an anchor was given.

    The interval on the estimate is asymptotic, so it is labelled approximate
    and the row says it drives nothing; the two exact tests are what decide.
    """
    result = rep.anchor
    if result is None:
        return []
    low, high = result.approx_interval
    return [
        ("anchor", f"{result.verdict} - {result.reason}"),
        (
            "anchor lookups",
            f"{result.asked} asked, {result.answered} answered, {result.no_answers} not one entity",
        ),
        (
            "anchor fail test (exact)",
            f"p = {result.fail_p_value:.3g}; fails at {result.alpha:g} or less, "
            + (
                f"for a source raising a false alarm at most {result.false_alarm:.0%} of the "
                f"time (misses up to {result.miss:.0%} are allowed for in the bound below)"
                if result.rates_apart
                else f"for a source wrong at most {result.source_error:.0%} of the time"
            ),
        ),
        (
            "anchor upper bound (exact)",
            f"{result.verified_upper:.1%} of IDs mislinked at {1 - result.alpha:.0%} "
            f"confidence, from {result.uniform_asked} uniform lookups "
            f"({result.uniform_no} not same or unanswered); verified below "
            f"{result.verify_share:.0%}",
        ),
        (
            "anchor estimate (approximate)",
            f"{result.theta_hat:.1%} mislinked, approximate 95% interval "
            f"{low:.1%}-{high:.1%}; reported, not used for the verdict",
        ),
    ]


def _pack_rows(rep: KeyReport) -> list[tuple[str, str]]:
    """Each pack that ran: what it matched, and every rule that ran.

    Rules whose columns were not found are counted rather than listed; the JSON
    report lists them all with the reason.
    """
    packs = rep.packs
    if packs is None:
        return []
    rows = []
    for run in packs.runs:
        matched = ", ".join(f"{m.column} as {role}" for role, m in run.matches.items() if m.matched)
        rows.append(
            (
                f"pack {run.pack} v{run.version}",
                f"{'asked for' if run.applied == 'explicit' else 'applied by --auto-pack'}; "
                f"matched {matched or 'no column'}",
            )
        )
        ran = [r for r in run.results if r.outcome != "not_run"]
        for result in ran:
            shown = f"; e.g. {', '.join(result.examples[:5])}" if result.examples else ""
            rows.append((f"  {result.rule}", result.summary() + shown))
        if len(ran) < len(run.results):
            rows.append(("  not run", f"{len(run.results) - len(ran)} rule(s): columns not found"))
    return rows


def _break_rows(rep: KeyReport) -> list[tuple[str, str]]:
    """The single-ID break scan: one row per suspected ID, with its date."""
    scan = rep.breaks
    if scan is None:
        return []
    if not scan.measured:
        return [("break scan", f"not run - {scan.reason}")]
    rows = [
        (
            "break scan",
            f"{len(scan.flagged)} of {scan.ids_scanned:,} IDs suspected at q <= {scan.alpha:g}"
            + (f"; {scan.sample}" if scan.sample else ""),
        )
    ]
    for item in scan.flagged[:20]:
        moved = ", ".join(f"{c.column} {c.before:.4g} → {c.after:.4g}" for c in item.columns[:3])
        rows.append(
            (f"break: {item.entity}", f"from {item.period}: {moved} (q = {item.q_value:.2g})")
        )
    return rows


def _row_index_rows(rep: KeyReport) -> list[tuple[str, str]]:
    """Row identifiers the check set aside, or nothing when there were none."""
    if not rep.row_index_columns:
        return []
    return [("set aside as row identifiers", ", ".join(str(c) for c in rep.row_index_columns))]


def _key_card(rep: KeyReport, *, primary: bool) -> str:
    title = " + ".join(rep.key)
    pairs = [
        ("verdict", rep.verdict),
        ("reason", rep.reason),
        # What the verdict rests on, named. A pass with nothing independent
        # behind it is `not verified`, and a reader has to be able to see that
        # without reading the sentence closely.
        ("verification", rep.verification.outcome),
        ("checked against", rep.verification.checked_against or "nothing independent"),
        *_anchor_rows(rep),
        *_pack_rows(rep),
        *_break_rows(rep),
        *_linkage_rows(rep),
        *_confirmation_rows(rep),
        *_declared_rows(rep),
        *_measurement_rows(rep),
        *_row_index_rows(rep),
        ("entities", f"{rep.n_entities:,}"),
        ("row coverage", f"{rep.coverage:.1%}"),
        ("duplicate cells", f"{rep.duplicate_rate:.2%}"),
    ]
    extra = ""
    if primary:
        if rep.invariant_cols:
            extra += (
                f"<p class='cols'><strong>invariants:</strong> "
                f"{escape(', '.join(rep.invariant_cols))}</p>"
            )
        if rep.monotone_cols:
            extra += (
                f"<p class='cols'><strong>counters:</strong> "
                f"{escape(', '.join(rep.monotone_cols))}</p>"
            )
    return (
        f"<div class='card'><h3>{escape(title)}</h3>"
        f"<div class='scroll'><table>{_rows(pairs)}</table></div>{extra}</div>"
    )


def to_html(result: AuditResult, *, title: str = "paneldx audit") -> str:
    """Build a self-contained HTML page for `result`."""
    src = result.source or "dataframe"
    sub = (
        f"<code>{escape(src)}</code> &middot; {result.n_rows:,} rows &times; "
        f"{result.n_columns} columns &middot; {result.n_periods} periods "
        f"of <code>{escape(result.time_col)}</code>"
    )
    if result.target:
        sub += f" &middot; target <code>{escape(result.target)}</code>"

    findings = "".join(
        f"<div class='finding'><span class='chip {f.status}'>{_LABEL[f.status]}</span>"
        f"<div><div class='finding-head'>{escape(f.headline)}</div>"
        f"<div class='finding-detail'>{escape(f.detail)}</div></div></div>"
        for f in result.findings
    )

    body = [
        f"<h1>{escape(title)}</h1>",
        f"<p class='sub'>{sub}</p>",
        f"<div class='banner {result.worst}'>{_banner(result.findings)}</div>",
        "<h2>Findings</h2>",
        findings or "<p class='sub'>Nothing to report.</p>",
    ]

    if result.key_reports:
        heading = "Entity key" if result.key_was_supplied else "Entity key candidates"
        body.append(f"<h2>{escape(heading)}</h2>")
        for i, rep in enumerate(result.key_reports):
            body.append(_key_card(rep, primary=(i == 0)))

    if result.counters and result.counters.counters:
        body.append("<h2>Cumulative counters</h2>")
        pairs = [
            (
                c,
                "lag-1 autocorrelation "
                + _num(result.counters.autocorrelation.get(c, float("nan")), 4),
            )
            for c in result.counters.counters
        ]
        body.append(
            "<div class='card'><div class='scroll'><table>"
            + _rows(pairs)
            + "</table></div><p class='cols'>These columns rarely decrease "
            "within an entity. Use per-period changes when the modelling "
            "question concerns new activity.</p></div>"
        )

    if result.leakage is not None:
        lk = result.leakage
        pairs = [
            ("held-out R²", _num(lk.r2, 4)),
            ("numeric features tested", str(lk.n_features)),
            ("verdict", lk.verdict),
        ]
        if lk.top_contributors:
            pairs.append(
                (
                    "largest standardised coefficients",
                    ", ".join(f"{n} ({w:+.2f})" for n, w in lk.top_contributors),
                )
            )
        body.append("<h2>Target leakage</h2>")
        body.append(
            f"<div class='card'><div class='scroll'><table>{_rows(pairs)}</table></div></div>"
        )

    if result.nonlinear_leakage is not None:
        nl = result.nonlinear_leakage
        pairs = [
            ("held-out R² (trees, rank scale)", _num(nl.r2, 4)),
            ("straight line, same split", _num(nl.linear_r2, 4)),
            (
                "held out",
                f"whole entities ({nl.n_entities:,})" if nl.split == "entity" else nl.split or "-",
            ),
            ("rows fitted", f"{nl.n_rows:,}"),
            ("numeric features tested", str(nl.n_features)),
            ("verdict", nl.verdict),
        ]
        if nl.top_contributors:
            pairs.append(
                (
                    "R² lost when shuffled",
                    ", ".join(f"{n} ({w:.2f})" for n, w in nl.top_contributors),
                )
            )
        body.append("<h2>Non-linear target reconstruction</h2>")
        body.append(
            f"<div class='card'><div class='scroll'><table>{_rows(pairs)}</table></div></div>"
        )

    if result.baseline is not None:
        bl = result.baseline
        pairs = [
            ("period step", bl.period_step or "not declared"),
            ("adjacent pairs", f"{bl.n_pairs:,}"),
            ("gapped pairs excluded", f"{bl.n_gapped_pairs:,}"),
            ("duplicate entity-period cells", f"{bl.n_duplicate_cells:,}"),
            ("target lag-1 autocorrelation", _num(bl.target_autocorrelation, 4)),
            ("carry-forward MAE", _num(bl.persistence_mae, 4)),
            ("carry-forward R²", _num(bl.persistence_r2, 4)),
            ("verdict", bl.verdict),
        ]
        body.append("<h2>Persistence baseline</h2>")
        body.append(
            f"<div class='card'><div class='scroll'><table>{_rows(pairs)}"
            "</table></div><p class='cols'>Report every model on this target "
            "against these numbers.</p></div>"
        )

    body.append(
        "<footer>Generated by "
        "<a href='https://github.com/stemmatics/paneldx'>paneldx</a>. "
        "A supported key remains subject to domain validation."
        "</footer>"
    )

    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>{escape(title)}</title><style>{_CSS}</style></head>"
        f"<body><div class='wrap'>{''.join(body)}</div></body></html>"
    )


def to_json(result: AuditResult) -> str:
    """The audit as JSON, with what each verdict rests on.

    Added because a machine-readable result that says `pass` and nothing else
    would repeat, in a form other programs consume, exactly the claim this
    release exists to stop making: that a key nothing contradicted is a key
    known to be right.
    """
    return json.dumps(
        {
            "findings": [
                {
                    "code": f.code,
                    "status": f.status,
                    "headline": f.headline,
                    "detail": f.detail,
                }
                for f in result.findings
            ],
            "keys": [_key_json(rep) for rep in result.key_reports],
        },
        indent=2,
        sort_keys=False,
    )


def _key_json(rep: KeyReport) -> dict:
    check = rep.verification
    reference = rep.reference
    return {
        "key": list(rep.key),
        "status": rep.status,
        "reason": rep.reason,
        "verdict": rep.verdict,
        # What it rests on, beside what it says. `not_verified` is a pass with
        # nothing independent behind it, and it must never be read as "fine".
        "verification": check.outcome,
        "checked_against": check.checked_against or None,
        "confirmations_refused": rep.review_refusal or None,
        "reference": {
            "usable": bool(reference.usable),
            "source": reference.source or None,
            "reason": reference.reason or None,
            "rise": _finite(reference.rise),
            "rise_low": _finite(reference.rise_low),
        },
        "anchor": _anchor_json(rep.anchor),
        # Domain packs: None when none was asked for, so 0.6.0 output is unchanged
        # in meaning; every rule is listed, including the ones that did not run.
        "packs": rep.packs.to_dict() if rep.packs is not None else None,
        "pack_before": rep.pack_before or None,
        "breaks": _breaks_json(rep.breaks),
        # Protocol 3.30.2: both exploratory measurements are reported, not verdicts.
        "linkage": {
            "measured": bool(rep.linkage.measured),
            "share_closest": _finite(rep.linkage.share),
            "drives_verdict": False,
            "chance": _finite(rep.linkage.chance),
            "n": rep.linkage.n,
            "p": _finite(rep.linkage.p),
            "reason": rep.linkage.reason or None,
        },
        "split": {
            "measured": bool(rep.split.measured),
            "suspected": bool(rep.split.suspected),
            "periods_tested": rep.split.periods_tested,
            "periods_flagged": rep.split.periods_flagged,
            "pairs": [[str(a), str(b), int(t)] for a, b, t in rep.split.pairs],
            "drives_verdict": False,
            "reason": rep.split.reason or None,
        },
        # The raw measurements stay, so nothing is replaced by the summary above.
        "n_entities": rep.n_entities,
        "evidence_frac": _finite(rep.evidence_frac),
        # Row identifiers set aside before measuring (paneldx.keys.row_index_columns).
        "row_index_columns": [str(c) for c in rep.row_index_columns],
        "contamination": {
            "fraction": _finite(rep.contamination.fraction),
            "low": _finite(rep.contamination.low),
            "high": _finite(rep.contamination.high),
            "status": rep.contamination.status,
        },
    }


def _breaks_json(scan) -> dict | None:
    """The break scan's flagged IDs, dates and evidence, or None when it did not run."""
    if scan is None:
        return None
    return {
        "measured": bool(scan.measured),
        "reason": scan.reason or None,
        "alpha": scan.alpha,
        "ids_scanned": scan.ids_scanned,
        "ids_available": scan.ids_available,
        "sample": scan.sample or None,
        "flagged": [
            {
                "id": item.entity,
                "period": str(item.period),
                "p_value": _finite(item.p_value),
                "q_value": _finite(item.q_value),
                "statistic": _finite(item.statistic),
                "columns": [
                    {
                        "column": c.column,
                        "score": _finite(c.score),
                        "shift": _finite(c.shift),
                        "before": _finite(c.before),
                        "after": _finite(c.after),
                    }
                    for c in item.columns
                ],
            }
            for item in scan.flagged
        ],
    }


def _anchor_json(result) -> dict | None:
    """The anchor's exact tests and its estimate, or None when none was given."""
    if result is None:
        return None
    low, high = result.approx_interval
    out = {
        "verdict": result.verdict,
        "reason": result.reason,
        "asked": result.asked,
        "answered": result.answered,
        "no_answers": result.no_answers,
        "uniform_asked": result.uniform_asked,
        "uniform_no": result.uniform_no,
        "fail_p_value": _finite(result.fail_p_value),
        "verified_upper": _finite(result.verified_upper),
        "theta_hat": _finite(result.theta_hat),
        # Asymptotic, as in the active-inference papers; never used for a verdict.
        "approximate_interval_95": [_finite(low), _finite(high)],
        "alpha": result.alpha,
        "source_error": result.source_error,
        "verify_share": result.verify_share,
    }
    if result.rates_apart:
        # The fail test used the first, the verified bound the second.
        out["false_alarm"] = result.false_alarm
        out["miss"] = result.miss
    return out


def _finite(value) -> float | None:
    """None rather than NaN, which JSON cannot represent."""
    return float(value) if np.isfinite(value) else None
