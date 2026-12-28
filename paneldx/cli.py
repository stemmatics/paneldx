"""Command line entry point.

    paneldx audit data.csv --time quarter
    paneldx audit panel.xlsx --time t --key patient_id --target risk --html out.html
    paneldx audit visits.csv --time year --key patient_id --pack hospital --pack-map dob=birth_date
    paneldx packs hospital

Exits 1 when the audit finds a defect that invalidates within-entity analysis,
and 2 when the evidence was insufficient to reach any verdict at all.
"""

from __future__ import annotations

import argparse
import dataclasses
import sys
from collections.abc import Callable
from pathlib import Path

import pandas as pd

from .audit import audit
from .keys import validate_key
from .optional import MissingDependency, install_hint
from .packs import AUTO, PACKS, get_pack, parse_pack_map
from .policy import DEFAULT_KEY_POLICY, KeyValidationPolicy
from .report import to_html, to_json
from .status import FAIL, INCONCLUSIVE, PASS, WARN

_LOADERS: dict[str, Callable[[Path], pd.DataFrame]] = {
    ".csv": pd.read_csv,
    ".tsv": lambda p: pd.read_csv(p, sep="\t"),
    ".parquet": pd.read_parquet,
    ".feather": pd.read_feather,
    ".json": pd.read_json,
}
_EXCEL = {".xlsx"}
_PARQUET = {".parquet", ".feather"}

# Exhaustive on purpose: an unknown status must crash in development, not
# silently exit 0 from a gate.
_EXIT = {PASS: 0, WARN: 0, FAIL: 1, INCONCLUSIVE: 2}


def _sheet(value: str) -> str | int:
    """`--sheet 0` means the first sheet, not a sheet named "0"."""
    try:
        return int(value)
    except ValueError:
        return value


def _period_step(value: str) -> int | float | str:
    """`--period-step 3` is a numeric step; `--period-step QS` is a frequency."""
    for convert in (int, float):
        try:
            return convert(value)
        except ValueError:
            continue
    return value


def _load(path: Path, sheet: str | int | None) -> pd.DataFrame:
    suffix = path.suffix.lower()
    if suffix in _EXCEL:
        return pd.read_excel(path, sheet_name=sheet if sheet is not None else 0)
    loader = _LOADERS.get(suffix)
    if loader is None:
        raise SystemExit(
            f"paneldx: don't know how to read {suffix or 'a file with no extension'!r}. "
            f"Supported: {', '.join(sorted(set(_LOADERS) | _EXCEL))}"
        )
    return loader(path)


def _add_audit_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("data", type=Path, help="CSV, TSV, Excel, Parquet, Feather or JSON")
    p.add_argument("--time", required=True, metavar="COL", help="column holding the period")
    p.add_argument(
        "--key", nargs="+", metavar="COL", help="entity key to validate (omit to search for one)"
    )
    p.add_argument(
        "--target", metavar="COL", help="target column, to test for leakage and persistence"
    )
    p.add_argument(
        "--invariant",
        nargs="+",
        metavar="COL",
        help="columns that must not change within one entity, such as a birth "
        "date. A key that changes one is reported as contradicted.",
    )
    p.add_argument(
        "--monotone",
        nargs="+",
        metavar="COL",
        help="columns that must never fall within one entity, such as a lifetime "
        "total. A key under which one falls is reported as contradicted.",
    )
    p.add_argument(
        "--html", type=Path, metavar="PATH", help="also write a standalone HTML report here"
    )
    p.add_argument(
        "--sheet", type=_sheet, default=None, help="Excel sheet name or zero-based index"
    )
    p.add_argument(
        "--max-columns",
        type=int,
        default=2,
        metavar="N",
        help="largest key combination to search (default 2)",
    )
    p.add_argument(
        "--top-k",
        type=int,
        default=3,
        metavar="N",
        help="how many key candidates to report (default 3)",
    )
    p.add_argument(
        "--period-step",
        type=_period_step,
        default=None,
        metavar="STEP",
        help="cadence of the period column for the persistence "
        "baseline: a number for numeric periods (default 1) or "
        "a pandas frequency such as QS, MS or 7D for dates",
    )
    _add_audit_options(p)


def _add_audit_options(p: argparse.ArgumentParser) -> None:
    """The switches that change how the audit runs rather than what it reads."""
    p.add_argument(
        "--allow-weak-key",
        action="store_true",
        help="run the persistence check (and counter detection, with --counters) "
        "under a weakly supported key as well as a supported one",
    )
    p.add_argument(
        "--review",
        type=Path,
        default=None,
        metavar="PATH",
        help="answers from `paneldx review` for this file; the estimate is "
        "re-fitted around what was confirmed, and both estimates are reported",
    )
    p.add_argument(
        "--anchor",
        type=Path,
        default=None,
        metavar="DESIGN",
        help="design from `paneldx anchor` for this file and key; the lookups are "
        "scored with exact tests and can fail the key or verify it",
    )
    p.add_argument(
        "--anchor-answers",
        type=Path,
        default=None,
        metavar="CSV",
        help="the filled lookup sheet (default: the sheet written beside the design)",
    )
    p.add_argument(
        "--source-error",
        type=float,
        default=None,
        metavar="E",
        help="how often a lookup may answer wrongly, at most; can only be raised "
        "above the value recorded in the design",
    )
    _add_pack_options(p)
    p.add_argument("--json", type=Path, metavar="PATH", help="also write the audit as JSON here")
    p.add_argument(
        "--breaks",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="scan every ID for one date at which it becomes a different entity "
        "(a recycled code, a merger or split that kept its code); a suspected break "
        "is a warning, never a failure (default: the policy's break_scan)",
    )
    _add_opt_in_checks(p)
    p.add_argument("--quiet", action="store_true", help="print findings only")


def _add_opt_in_checks(p: argparse.ArgumentParser) -> None:
    """Checks that run only when asked for."""
    p.add_argument(
        "--nonlinear",
        action="store_true",
        help="also screen --target for non-linear reconstruction (products, "
        "ratios, thresholds) with tree models; needs the ml extra",
    )
    p.add_argument(
        "--counters",
        action="store_true",
        help="also look for cumulative counters (running totals) among the columns "
        "and warn about any found; off by default because it also flags row "
        "numbers and steadily rising columns such as age or population",
    )


def _add_pack_options(p: argparse.ArgumentParser) -> None:
    """Domain packs: none unless asked for (docs/domain-packs.md)."""
    p.add_argument(
        "--pack",
        nargs="+",
        choices=sorted(PACKS),
        metavar="NAME",
        help=f"apply domain packs ({', '.join(PACKS)}); `paneldx packs` lists their rules",
    )
    p.add_argument(
        "--auto-pack",
        action="store_true",
        help="apply the packs this file confidently looks like; without it a "
        "suggestion is printed and nothing is applied",
    )
    p.add_argument(
        "--pack-map",
        nargs="+",
        metavar="COL=ROLE",
        help="say which column plays which pack role, e.g. dob=birth_date or "
        "dob=hospital.birth_date, where the names do not match",
    )


def _read(args: argparse.Namespace) -> pd.DataFrame:
    if not args.data.exists():
        raise SystemExit(f"paneldx: no such file: {args.data}")
    try:
        return _load(args.data, args.sheet)
    except SystemExit:
        raise
    except ImportError as exc:
        extra = "parquet" if args.data.suffix.lower() in _PARQUET else "excel"
        raise SystemExit(
            f"paneldx: reading {args.data.suffix!r} files needs an optional "
            f"dependency that is not installed ({exc.name}). "
            f"Install it with: {install_hint(extra)}"
        ) from exc
    except Exception as exc:
        raise SystemExit(f"paneldx: could not read {args.data.name}: {exc}") from exc


def _review_for(args: argparse.Namespace):
    """The review file, checked against the data it claims to describe."""
    if args.review is None:
        return None
    from .review import ReviewMismatch, load_review

    try:
        return load_review(args.review, data_path=args.data)
    except FileNotFoundError:
        raise SystemExit(f"paneldx: no such review file: {args.review}") from None
    except ReviewMismatch as exc:
        raise SystemExit(f"paneldx: refusing the review: {exc}") from None


def _anchor_for(args: argparse.Namespace):
    """The anchor design and its answers, checked against the data file."""
    if args.anchor is None:
        if args.anchor_answers is not None or args.source_error is not None:
            raise SystemExit("paneldx: --anchor-answers and --source-error need --anchor")
        return None
    from .anchor import AnchorMismatch, load_anchor

    if args.key is None:
        raise SystemExit("paneldx: --anchor needs the --key it was drawn for")
    try:
        anchor = load_anchor(
            args.anchor,
            data_path=args.data,
            answers=args.anchor_answers,
            source_error=args.source_error,
        )
    except FileNotFoundError as exc:
        raise SystemExit(f"paneldx: no such file: {exc.filename}") from None
    except AnchorMismatch as exc:
        raise SystemExit(f"paneldx: refusing the anchor: {exc}") from None
    except (KeyError, ValueError) as exc:
        raise SystemExit(f"paneldx: could not use the anchor: {exc}") from None
    if not anchor.answers:
        print(
            f"note: no answers found for {args.anchor.name}; every lookup counts as "
            f"unanswered, which can never fail or verify the key"
        )
    return anchor


def _packs_for(args: argparse.Namespace):
    """The packs asked for, and the column-to-role map, checked for conflicts."""
    if args.pack and args.auto_pack:
        raise SystemExit("paneldx: --pack and --auto-pack choose packs two ways; use one")
    packs = AUTO if args.auto_pack else args.pack
    if args.pack_map and packs is None:
        raise SystemExit("paneldx: --pack-map needs --pack or --auto-pack")
    try:
        return packs, parse_pack_map(args.pack_map)
    except ValueError as exc:
        raise SystemExit(f"paneldx: {exc}") from None


def _audit(df: pd.DataFrame, args: argparse.Namespace):
    review = _review_for(args)
    anchor = _anchor_for(args)
    packs, pack_map = _packs_for(args)
    try:
        return audit(
            df,
            args.time,
            key=args.key,
            target=args.target,
            invariant_cols=args.invariant,
            monotone_cols=args.monotone,
            max_columns=args.max_columns,
            top_k=args.top_k,
            period_step=args.period_step,
            allow_weak_key=args.allow_weak_key,
            review=review,
            anchor=anchor,
            packs=packs,
            pack_map=pack_map or None,
            source=args.data.name,
            key_policy=_policy_for(args.breaks),
            nonlinear=args.nonlinear,
            counters=args.counters,
        )
    except MissingDependency as exc:
        raise SystemExit(f"paneldx: --nonlinear needs scikit-learn. {exc.install}") from exc
    except (KeyError, TypeError, ValueError) as exc:
        # Expected input errors become one clear CLI line, not a traceback.
        msg = exc.args[0] if exc.args else exc
        raise SystemExit(f"paneldx: {msg}") from exc


def _policy_for(breaks: bool | None) -> KeyValidationPolicy:
    """The default policy, with the break scan switched as asked."""
    if breaks is None:
        return DEFAULT_KEY_POLICY
    return dataclasses.replace(DEFAULT_KEY_POLICY, break_scan=breaks)


def _render(result, args: argparse.Namespace) -> None:
    print(
        f"\n{args.data.name}: {result.n_rows:,} rows x {result.n_columns} columns, "
        f"{result.n_periods} periods of '{result.time_col}'\n"
    )
    _pack_note(result, args)
    for finding in result.findings:
        print(f"  [{finding.status.upper()}]  {finding.headline}")
        print(f"          {finding.detail}\n")

    if args.quiet:
        return
    sections = [result.chosen, result.leakage, result.nonlinear_leakage, result.baseline]
    if result.counters is not None and result.counters.counters:
        sections.insert(1, result.counters)
    for section in [s for s in sections if s is not None]:
        print("-" * 62)
        print(section)


def _pack_note(result, args: argparse.Namespace) -> None:
    """Say which packs fit, and that a suggestion was not applied."""
    confident = [s for s in result.pack_suggestions if s.confident]
    chosen = result.chosen.packs if result.chosen is not None else None
    if args.auto_pack and chosen is not None and not chosen.runs:
        print("  note: --auto-pack found no pack this file confidently fits; none applied\n")
    if args.pack or args.auto_pack or not confident:
        return
    names = " ".join(s.pack for s in confident)
    print(
        "  note: this file looks like "
        + "; ".join(s.sentence() for s in confident)
        + f". Not applied. Run again with --pack {names}, or --auto-pack, to apply.\n"
    )


def _write_json(result, args: argparse.Namespace) -> None:
    try:
        args.json.write_text(to_json(result), encoding="utf-8")
    except OSError as exc:
        raise SystemExit(f"paneldx: could not write report: {exc}") from exc
    print(f"\nJSON written to {args.json}")


def _write_html(result, args: argparse.Namespace) -> None:
    try:
        args.html.write_text(to_html(result, title=f"paneldx: {args.data.name}"), encoding="utf-8")
    except OSError as exc:
        raise SystemExit(f"paneldx: could not write report: {exc}") from exc
    print(f"\nreport written to {args.html}")


def _run_audit(args: argparse.Namespace) -> int:
    result = _audit(_read(args), args)
    _render(result, args)
    if args.html:
        _write_html(result, args)
    if args.json:
        _write_json(result, args)
    return _EXIT[result.worst]


def _run_packs(args: argparse.Namespace) -> int:
    """List the packs, or one pack's roles and rules with their sources."""
    if not args.name:
        for pack in PACKS.values():
            print(f"{pack.name:<14} v{pack.version}  {pack.title} ({len(pack.rules)} rules)")
        return 0
    try:
        pack = get_pack(args.name)
    except ValueError as exc:
        raise SystemExit(f"paneldx: {exc}") from None
    print(f"{pack.name} v{pack.version}: {pack.title}\n\nroles (column names it recognises):")
    for role in pack.roles:
        print(f"  {role.name:<16} {role.kind:<9} {', '.join(role.names[:6])}")
    print("\nrules:")
    for rule in pack.rules:
        natural = rule.natural.describe() if rule.natural else "not measured yet (warns only)"
        print(f"  {rule.id}\n      {rule.description}\n      natural rate: {natural}")
        print(f"      source: {rule.source}")
    return 0


def _add_review_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("data", type=Path, help="CSV, TSV, Parquet, Feather or Excel file")
    p.add_argument("--key", required=True, nargs="+", metavar="COL", help="the entity key")
    p.add_argument("--time", required=True, metavar="COL", help="column holding the period")
    p.add_argument("--sheet", default=None, help="Excel sheet name or index")
    p.add_argument("--n", type=int, default=20, help="how many entities to review (default 20)")
    p.add_argument(
        "--out",
        type=Path,
        default=None,
        help="where to write the answers (default: next to the data, <file>.paneldx-review.json)",
    )


# Replaced in tests. Kept as a module attribute rather than a parameter so the
# command line stays a command line.
ask = input


def _answer(prompt: str) -> str:
    """One of same / different / skip, however the reviewer typed it."""
    while True:
        raw = ask(prompt).strip().lower()
        if raw in ("y", "yes", "same", "s"):
            return "same"
        if raw in ("n", "no", "different", "d"):
            return "different"
        if raw in ("", "skip", "k", "?"):
            return "skip"
        print("  answer y, n or skip")


def _run_review(args: argparse.Namespace) -> int:
    """Show a person the entities the estimate is least sure about."""
    from .review import (
        Review,
        label,
        pairs_to_review,
        review_candidates,
        review_path_for,
        save_review,
        sha256_of,
    )

    df = _read(args)
    key = tuple(args.key)
    report = validate_key(df, key, args.time)
    # Not only the entities the estimate flagged. Drawing candidates solely from
    # them made review depend on the detector it exists to rescue: where the
    # model found nothing there was nothing to ask, on 192 of 351 benchmark
    # cases. Flagged entities come first, then the least convincing transitions
    # anywhere in the panel, then a small random share.
    candidates, unreviewable = review_candidates(
        df, key, args.time, report.contamination.entities, n=args.n
    )
    if not candidates:
        print("nothing to review: no entity in this panel has two adjacent periods")
        return 0
    if unreviewable:
        print(f"{len(unreviewable)} entities have no adjacent transition and cannot be reviewed.")

    pairs = pairs_to_review(df, key, args.time, [e for e, _ in candidates], n=args.n)
    print(
        f"{len(pairs)} entities to review, {len(report.contamination.entities)} of them "
        f"flagged by the estimate and the rest chosen by how little their values hold "
        f"together. Each shows the "
        f"entity's least convincing transition, every column. Answer y if they are "
        f"the same entity, n if not, or press return to skip.\n"
        f"An answer covers these two rows only.\n"
    )
    review = Review(data_sha256=sha256_of(args.data), key=key, time_col=args.time)
    for position, (entity, rows) in enumerate(pairs, start=1):
        periods = tuple(rows[args.time].tolist())
        print(f"[{position}/{len(pairs)}] {' + '.join(key)} = {entity}")
        print(rows.T.to_string(header=False))
        review.labels.append(label(entity, periods, _answer("same entity? [y/n/skip] ")))
        print()

    out = args.out or review_path_for(args.data)
    save_review(review, out)
    confirmed, answered = len(review.confirmed_real), review.answered
    print(f"wrote {out}")
    print(f"{confirmed} of {answered} answered were the same entity.")
    if review.mostly_real:
        print("Most flagged entities are real; pass this file to validate_key(review=...) or")
        print("`paneldx audit ... --review` to re-fit the estimate around what you confirmed.")
    else:
        print("Most flagged entities were not the same entity; the estimate stands.")
    return 0


def _add_anchor_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("data", type=Path, help="CSV, TSV, Parquet, Feather or Excel file")
    p.add_argument("--key", required=True, nargs="+", metavar="COL", help="the entity key")
    p.add_argument("--time", required=True, metavar="COL", help="column holding the period")
    p.add_argument("--sheet", type=_sheet, default=None, help="Excel sheet name or index")
    p.add_argument(
        "--budget",
        type=float,
        default=30,
        metavar="N",
        help="expected number of IDs to look up (default 30)",
    )
    p.add_argument(
        "--seed",
        type=int,
        default=None,
        help="random seed for the draw (default: a fresh random seed, recorded in the "
        "design); draw once, before any answer, and never redraw",
    )
    p.add_argument(
        "--scores",
        type=Path,
        default=None,
        metavar="CSV",
        help="suspicion per ID, columns id,score in [0, 1]; default: paneldx's own "
        "contamination fit and single-ID break scan where either flagged anything "
        "(the larger score per ID), otherwise a uniform draw",
    )
    p.add_argument(
        "--uniform-share",
        type=float,
        default=0.5,
        metavar="S",
        help="share of the budget drawn uniformly; the verified claim rests on that "
        "part alone (default 0.5)",
    )
    _add_source_args(p)
    p.add_argument(
        "--out",
        type=Path,
        default=None,
        metavar="PATH",
        help="where to write the design (default: next to the data, "
        "<file>.paneldx-anchor.json); the lookup sheet goes beside it as .csv",
    )


def _add_source_args(p: argparse.ArgumentParser) -> None:
    """How wrong a lookup may be: stated, or taken from a source card."""
    p.add_argument(
        "--source-error",
        type=float,
        default=None,
        metavar="E",
        help="how often a lookup may answer wrongly, at most, fixed now before any "
        "answer is seen (default 0.05, or the bounds of --source-card); refused "
        "when below a given card's measured bound",
    )
    p.add_argument(
        "--source-card",
        type=Path,
        default=None,
        metavar="CARD",
        help="a source card (paneldx.sources) that measured this lookup's false-alarm "
        "and miss rates; the fail test then assumes the card's false-alarm bound and the "
        "verified bound its miss bound",
    )
    p.add_argument(
        "--card-population",
        default=None,
        metavar="NAME",
        help="with --source-card: the population (panel family) these IDs come from; "
        "the card is refused unless it was measured on it",
    )
    p.add_argument(
        "--card-rule-hash",
        default=None,
        metavar="HASH",
        help="with --source-card: the lookup rule hash these lookups follow; the card is "
        "refused unless it was measured under it",
    )
    p.add_argument(
        "--independent-errors",
        action="store_true",
        help="declare that the source's errors are random slips, independent of "
        "which IDs are asked, rather than disputes fixed on particular IDs. A more "
        "powerful fail test, which breaks if the AI (whatever supplied the suspicion "
        "scores) singles out the disputed IDs",
    )


def _draw(args: argparse.Namespace):
    """The anchor for `paneldx anchor`, with its population of IDs."""
    from .anchor import CONTAMINATION_FIT, draw_anchor, population, read_scores, suspicion_from
    from .review import sha256_of

    card = _card_for(args)
    df = _read(args)
    key = tuple(args.key)
    try:
        ids = population(df, key, args.time)
        source = None
        scores: list[float] | None
        if args.scores is not None:
            scores, note = read_scores(args.scores, ids)
        else:
            # The break scan's flags are targeted only under --independent-errors.
            # Under the default fail test they lowered power where the scan alone
            # flagged (validation/results/experiments/anchor_targeting); under
            # independent errors they raised it.
            breaks = True if args.independent_errors else None
            report = validate_key(df, key, args.time, policy=_policy_for(breaks))
            scores, note = suspicion_from(report, ids)
            source = CONTAMINATION_FIT
        return draw_anchor(
            df,
            key,
            args.time,
            scores=scores,
            score_source=source,
            score_note=note,
            budget=args.budget,
            seed=args.seed,
            uniform_share=args.uniform_share,
            source_error=args.source_error,
            data_sha256=sha256_of(args.data),
            independent_errors=args.independent_errors,
            source_card=card,
            source_card_path=args.source_card,
            source_card_use=_card_use(args),
        )
    except FileNotFoundError as exc:
        raise SystemExit(f"paneldx: no such file: {exc.filename}") from None
    except (KeyError, TypeError, ValueError) as exc:
        msg = exc.args[0] if exc.args else exc
        raise SystemExit(f"paneldx: {msg}") from exc


def _card_use(args: argparse.Namespace):
    """Where --source-card is used, from --card-population and --card-rule-hash, or None."""
    from .sources import CardUse

    population = getattr(args, "card_population", None)
    rule_hash = getattr(args, "card_rule_hash", None)
    if population is None or rule_hash is None:
        return None
    return CardUse(population=population, rule_hash=rule_hash)


def _card_for(args: argparse.Namespace):
    """The source card, read and checked against --source-error before anything else runs."""
    if args.source_card is None:
        return None
    from .sources import SourceCardError, load_card, rates_from_card

    try:
        card = load_card(args.source_card)
        rates_from_card(card, args.source_error, use=_card_use(args))
    except FileNotFoundError:
        raise SystemExit(f"paneldx: no such source card: {args.source_card}") from None
    except SourceCardError as exc:
        raise SystemExit(f"paneldx: refusing the source error: {exc}") from None
    except (KeyError, TypeError, ValueError) as exc:
        raise SystemExit(f"paneldx: could not read the source card: {exc}") from None
    return card


def _run_anchor(args: argparse.Namespace) -> int:
    """Draw the IDs to look up, write the design and the lookup sheet."""
    from .anchor import anchor_path_for, save_anchor, sheet_path_for, write_sheet

    anchor = _draw(args)
    out = args.out or anchor_path_for(args.data)
    sheet = sheet_path_for(out)
    try:
        save_anchor(anchor, out, sheet=sheet)
        write_sheet(anchor, sheet)
    except OSError as exc:
        raise SystemExit(f"paneldx: could not write the anchor: {exc}") from exc
    _explain_anchor(anchor, args, out, sheet)
    return 0


def _explain_anchor(anchor, args: argparse.Namespace, out: Path, sheet: Path) -> None:
    """What was written, what to do with it, and what the draw can decide."""
    from .anchor import fails_with, verifiable_with

    asked = len(anchor.to_ask)
    uniform = int(anchor.design.uniform.sum())
    print(f"wrote {out} (the design; keep it, the answers are scored against it)")
    print(
        f"wrote {sheet}: {asked} of {len(anchor.design.ids):,} IDs to look up, "
        f"most suspicious first"
    )
    print(f"suspicion: {anchor.score_note}")
    if anchor.source_card:
        card = anchor.source_card
        print(
            f"source error from card {card['card_id']} ({card['summary']}): false alarms "
            f"up to {anchor.false_alarm_rate:.3f}, misses up to {anchor.miss_rate:.3f}. "
            f"These are {1 - card['delta']:.0%} upper bounds: on IDs the card was not "
            f"measured on, a correct key fails with probability at most "
            f"alpha + {card['delta']:g} = {anchor.alpha + card['delta']:g}"
        )
    print(
        "\nLook each ID up in the system that issued it. In the answer column write "
        "'same' if all its rows here belong to one entity, 'different' if they do not, "
        "or leave it blank if you cannot tell (blank counts against any claim)."
    )
    print(
        f"{fails_with(anchor)} 'different' answers among the {asked} fail the key. "
        f"Verifying it below {anchor.verify_share:.0%} needs at least "
        f"{verifiable_with(anchor)} uniformly drawn lookups, all 'same'; this draw has "
        f"{uniform}."
    )
    command = f"paneldx audit {args.data} --time {args.time} --key {' '.join(anchor.key)}"
    print(f"Then run: {command} --anchor {out}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="paneldx",
        description="Check that a longitudinal dataset is what it claims to be.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    _add_audit_args(sub.add_parser("audit", help="run every check over a panel"))
    _add_review_args(
        sub.add_parser("review", help="label the entities the key check is least sure about")
    )
    _add_anchor_args(
        sub.add_parser("anchor", help="draw IDs to look up in the system that issued them")
    )
    packs = sub.add_parser("packs", help="list the domain packs, or one pack's rules")
    packs.add_argument("name", nargs="?", default=None, help="a pack to describe")

    args = parser.parse_args(argv)
    if args.command == "audit":
        return _run_audit(args)
    if args.command == "review":
        return _run_review(args)
    if args.command == "anchor":
        return _run_anchor(args)
    if args.command == "packs":
        return _run_packs(args)
    parser.error(f"unknown command {args.command!r}")
    return 2


if __name__ == "__main__":
    sys.exit(main())
