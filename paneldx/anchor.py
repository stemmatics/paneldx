"""The Stage 2 anchor as a workflow: a design file, a lookup sheet, a verdict.

`paneldx.active_anchor` holds the statistics: which IDs to look up, and how to
score the yes/no answers with exact tests. This module makes that usable on a
real file, in the same shape as `paneldx review`:

1. `draw_anchor` picks the IDs and `save_anchor` writes the design next to the
   data, bound to it by SHA-256 and to the key and period columns. The design
   holds every ID's suspicion score and inclusion probability, because the
   answers are scored against exactly those numbers.
2. `write_sheet` writes the IDs to look up as a CSV with an empty `answer`
   column. The user looks each one up in the system that issued it.
3. `load_anchor` reads the design and the filled sheet back, refusing a design
   made from a different file, and `validate_key(..., anchor=...)` applies it.

The population is every ID with at least two rows (complete key and period).
An ID with a single row cannot hold two entities' rows, so asking about it
would spend a lookup on a question with only one possible answer.

Settings that decide the verdict - the source error, alpha and the verified
claim - are written into the design when it is drawn, before any answer is
seen. They can be made stricter afterwards, never looser: choosing a smaller
source error after reading the answers would make a `fail` easier to reach
than the test's stated error rate allows.

The source error can be given as two rates, a false-alarm rate (for the fail
test) and a miss rate (for the verified bound), or taken from a source card
(`paneldx.sources`) that measured both; a stated rate below a card's bound is
refused. A design that uses neither is written exactly as before (format 1);
one that does is format 2, which records both rates and the card.
"""

from __future__ import annotations

import csv
import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from .active_anchor import (
    DEFAULT_UNIFORM_SHARE,
    AnchorDesign,
    AnchorResult,
    chernoff_upper,
    design,
    estimate,
    fail_threshold,
    robust_fail_threshold,
    split_rates,
)
from .review import sha256_of
from .sources import CardUse, SourceCard, card_reference, rates_from_card

SUFFIX = ".paneldx-anchor.json"
SHEET_SUFFIX = ".paneldx-anchor.csv"
FORMAT = "paneldx-anchor"
# 1: one source error. 2: adds the false-alarm and miss rates and the source card.
# A design with neither is still written as format 1, byte for byte as before.
FORMAT_VERSION = 2

DEFAULT_BUDGET = 30
DEFAULT_SOURCE_ERROR = 0.05
DEFAULT_ALPHA = 0.05
DEFAULT_VERIFY_SHARE = 0.10

# Where the suspicion scores came from. Recorded in the design file, because
# the scores decide which IDs were asked and a reader is owed that.
SCORES_FILE = "scores_file"
CONTAMINATION_FIT = "paneldx_contamination"
NO_SCORES = "none"

# Answers as people write them. `True` means the rows are NOT one entity, which
# is what active_anchor.estimate counts.
_NOT_ONE = frozenset({"different", "no", "n", "d"})
_ONE = frozenset({"same", "yes", "y", "s"})
_UNANSWERED = frozenset({"", "skip", "?", "k"})


class AnchorMismatch(ValueError):
    """The anchor was drawn from a different file, key or period column."""


@dataclass(frozen=True)
class Anchor:
    """A drawn anchor design, its answers so far, and the settings that score them."""

    design: AnchorDesign
    data_sha256: str
    key: tuple[str, ...]
    time_col: str
    answers: Mapping[str, bool] = field(default_factory=dict)
    source_error: float = DEFAULT_SOURCE_ERROR
    alpha: float = DEFAULT_ALPHA
    verify_share: float = DEFAULT_VERIFY_SHARE
    aim: str = "detect"
    budget: float = DEFAULT_BUDGET
    score_source: str = NO_SCORES
    score_note: str = ""
    sheet: str | None = None
    created: str = ""
    # Declared at the draw, before any answer: the source's errors are random
    # slips, independent of which IDs were asked. Enables the more powerful fail
    # test; an AI aligned with a source's fixed disputes can break it.
    independent_errors: bool = False
    # The two rates apart (None: both are source_error), and the source card
    # they came from (`paneldx.sources.card_reference`), if any.
    false_alarm: float | None = None
    miss: float | None = None
    source_card: Mapping | None = None

    @property
    def false_alarm_rate(self) -> float:
        """The rate the fail test assumes for a false alarm on a correct ID."""
        return self.source_error if self.false_alarm is None else self.false_alarm

    @property
    def miss_rate(self) -> float:
        """The rate the verified bound assumes for a miss on a mislinked ID."""
        return self.source_error if self.miss is None else self.miss

    @property
    def split(self) -> bool:
        """Whether the design carries the two rates (or a card): format 2."""
        return self.false_alarm is not None or self.miss is not None or bool(self.source_card)

    def score(self) -> AnchorResult:
        """The exact tests and the estimate, on the answers held."""
        return estimate(
            self.design,
            self.answers,
            source_error=self.source_error,
            alpha=self.alpha,
            verify_share=self.verify_share,
            independent_errors=self.independent_errors,
            false_alarm=self.false_alarm_rate,
            miss=self.miss_rate,
        )

    def with_answers(self, answers: Mapping) -> Anchor:
        """The same design with these answers, checked against what was drawn."""
        return replace(self, answers=_checked_answers(self.design, answers))

    @property
    def to_ask(self) -> list[str]:
        return [str(i) for i in self.design.ask]


def id_labels(frame: pd.DataFrame, key: Sequence[str]) -> pd.Series:
    """Each row's ID as text, compound keys joined with `|`, as review uses."""
    if len(key) > 1:
        return frame[list(key)].astype(str).agg("|".join, axis=1)
    return frame[key[0]].astype(str)


def population(df: pd.DataFrame, key: Sequence[str], time_col: str) -> list[str]:
    """Every ID with at least two rows that carry a complete key and period, sorted."""
    work = df.dropna(subset=[*key, time_col])
    if work.empty:
        return []
    counts = id_labels(work, key).value_counts()
    return sorted(str(i) for i in counts.index[counts >= 2])


def suspicion_from(report, ids: Sequence[str]) -> tuple[list[float] | None, str]:
    """Per-ID suspicion from paneldx's own fits, or None and why not.

    Two sources, each used only when it named suspects. The contamination fit
    gives each scored entity a posterior probability of belonging to the
    stranger component (the number it flags at 0.5); IDs it did not score carry
    the fitted share. The single-ID break scan (paneldx/breaks.py) gives each
    scanned ID 1 - q, so an ID it flagged scores at least 1 - alpha; IDs it did
    not scan carry 0. An ID's suspicion is the larger of the two.

    None - a uniform design - when neither named anybody: with no suspect there
    is nothing to target, and spending half the budget on noise would only
    shrink the uniform part the `verified` claim rests on.
    """
    contamination, note_c = _contamination_scores(report, ids)
    breaks, note_b = _break_scores(report, ids)
    if contamination is None and breaks is None:
        return None, f"uniform: {note_c}; {note_b}"
    parts = [part for part in (contamination, breaks) if part is not None]
    scores = [max(values) for values in zip(*parts, strict=True)]
    notes = [n for n, part in ((note_c, contamination), (note_b, breaks)) if part is not None]
    return scores, "; ".join(notes) + (" (the larger of the two per ID)" if len(parts) > 1 else "")


def _contamination_scores(report, ids) -> tuple[list[float] | None, str]:
    estimate_ = report.contamination
    if not estimate_.measured:
        return None, "paneldx's contamination fit did not run or could not separate"
    if not estimate_.flagged_count:
        return None, "paneldx's contamination fit flagged no entity"
    prior = float(estimate_.fraction)
    probabilities = estimate_.stranger_probability
    scores = []
    for i in ids:
        value = probabilities.get(i, prior)
        scores.append(float(value) if math.isfinite(value) else prior)
    scored = sum(1 for i in ids if i in probabilities)
    note = (
        f"paneldx's contamination fit: each entity's probability of belonging to the "
        f"stranger component, for {scored:,} of {len(ids):,} IDs"
    )
    if scored < len(ids):
        note += f"; the other IDs were not scored and carry the fitted share {prior:.1%}"
    return scores, note


def _break_scores(report, ids) -> tuple[list[float] | None, str]:
    scan = getattr(report, "breaks", None)
    if scan is None:
        return None, "the break scan did not run"
    if not scan.suspected:
        return None, "the break scan flagged no ID"
    suspicion = scan.suspicion()
    named = ", ".join(f.entity for f in scan.flagged[:5])
    more = ", ..." if len(scan.flagged) > 5 else ""
    note = (
        f"paneldx's break scan: 1 - q for {len(suspicion):,} scanned IDs, "
        f"{len(scan.flagged)} flagged ({named}{more})"
    )
    return [suspicion.get(i, 0.0) for i in ids], note


def read_scores(path: Path, ids: Sequence[str]) -> tuple[list[float], str]:
    """Suspicion scores from a CSV with columns `id` and `score` in [0, 1].

    IDs absent from the file get 0. An ID the panel does not contain, or a
    score outside [0, 1], is refused rather than guessed at.
    """
    known = set(ids)
    given: dict[str, float] = {}
    for row in _rows(path, ("id", "score")):
        name = row["id"].strip()
        if name not in known:
            raise ValueError(f"{path.name}: ID {name!r} has no two rows under this key")
        try:
            value = float(row["score"])
        except ValueError:
            raise ValueError(f"{path.name}: score for {name!r} is not a number") from None
        if not (math.isfinite(value) and 0.0 <= value <= 1.0):
            raise ValueError(f"{path.name}: score for {name!r} must be in [0, 1], got {value}")
        given[name] = value
    missing = len(known) - len(given)
    note = f"from {path.name}: {len(given):,} of {len(known):,} IDs scored"
    if missing:
        note += f", the other {missing:,} given 0"
    return [given.get(i, 0.0) for i in ids], note


def draw_anchor(
    df: pd.DataFrame,
    key: str | Sequence[str],
    time_col: str,
    *,
    scores: Sequence[float] | Mapping[str, float] | None = None,
    score_source: str | None = None,
    score_note: str = "",
    budget: float = DEFAULT_BUDGET,
    seed: int | None = None,
    uniform_share: float = DEFAULT_UNIFORM_SHARE,
    aim: str = "detect",
    source_error: float | None = None,
    alpha: float = DEFAULT_ALPHA,
    verify_share: float = DEFAULT_VERIFY_SHARE,
    data_sha256: str = "",
    independent_errors: bool = False,
    false_alarm: float | None = None,
    miss: float | None = None,
    source_card: SourceCard | None = None,
    source_card_path: str | Path | None = None,
    source_card_use: CardUse | None = None,
) -> Anchor:
    """Draw which IDs to look up. Keep the result: the answers are scored against it.

    `scores`: suspicion per ID in [0, 1]; none is a uniform sample. `source_error`
    (default 0.05) bounds false alarms and misses, `false_alarm` and `miss` set
    either apart. A `source_card` sets each to its bound (a lower stated rate
    raises `SourceCardError`) where `source_card_use` says it was measured."""
    key = (key,) if isinstance(key, str) else tuple(key)
    source_error, false_alarm, miss, card_ref = _resolve_rates(
        source_error, false_alarm, miss, source_card, source_card_path, source_card_use
    )
    _check_settings(source_error, alpha, verify_share)
    ids, per_id = _ids_and_scores(df, key, time_col, scores)
    size = min(float(budget), len(ids))
    fa = source_error if false_alarm is None else false_alarm
    note = "" if per_id is None or independent_errors else _all_uniform_note(ids, size, fa, alpha)
    uniform_share, per_id, score_source, score_note = _uniform_if(
        note, uniform_share, per_id, score_source, score_note
    )
    drawn = design(ids, per_id, budget=size, uniform_share=uniform_share, seed=seed, aim=aim)
    return Anchor(
        design=drawn,
        data_sha256=data_sha256,
        key=key,
        time_col=time_col,
        source_error=source_error,
        alpha=alpha,
        verify_share=verify_share,
        aim=aim,
        budget=size,
        score_source=score_source or SCORES_FILE,
        score_note=score_note,
        created=datetime.now(UTC).isoformat(timespec="seconds"),
        independent_errors=independent_errors,
        false_alarm=false_alarm,
        miss=miss,
        source_card=card_ref,
    )


def _uniform_if(note: str, share: float, per_id, source, text: str):
    """The draw's (uniform share, scores, score source, note): all uniform when
    `note` says targeting cannot help, or when there are no scores at all."""
    if note:
        share, per_id, source, text = 1.0, None, NO_SCORES, note
    if per_id is None:
        source, text = NO_SCORES, text or "uniform: no suspicion scores"
    return share, per_id, source, text


def _all_uniform_note(ids: Sequence, size: float, false_alarm: float, alpha: float) -> str:
    """Why every lookup is drawn uniformly, or "" when targeting can help.

    Under the default test the AI's lookups fail a key only by finding more
    mislinked IDs than the source may dispute; when that takes every lookup in
    the budget or more, they would only take lookups from the uniform part.
    """
    needed = robust_fail_threshold(len(ids), false_alarm, alpha)
    if size > needed:
        return ""
    return (
        f"uniform: with {len(ids)} IDs and a source that may err {false_alarm:.0%} of "
        f"the time, a key fails on targeted lookups only after {needed} 'different' "
        f"answers, as many as the budget of {size:g} or more; every lookup is drawn uniformly"
    )


def _resolve_rates(
    source_error: float | None,
    false_alarm: float | None,
    miss: float | None,
    card: SourceCard | None,
    card_path: str | Path | None,
    card_use: CardUse | None = None,
) -> tuple[float, float | None, float | None, dict | None]:
    """(source_error, false_alarm, miss, card reference) for a new design.

    With no card and no rate given apart: (source_error or the default, None,
    None, None), a format-1 design scored exactly as before.
    """
    if card is not None:
        fa, m = rates_from_card(card, source_error, false_alarm, miss, use=card_use)
        return max(fa, m), fa, m, card_reference(card, card_path, card_use)
    stated = DEFAULT_SOURCE_ERROR if source_error is None else source_error
    if false_alarm is None and miss is None:
        return stated, None, None, None
    fa, m = split_rates(stated, false_alarm, miss)
    return max(fa, m), fa, m, None


def _ids_and_scores(df, key, time_col, scores) -> tuple[list[str], list[float] | None]:
    """The population, and the scores in its order (None for a uniform design)."""
    missing = [c for c in (*key, time_col) if c not in df.columns]
    if missing:
        raise KeyError(f"columns not in frame: {missing}")
    ids = population(df, key, time_col)
    if not ids:
        raise ValueError("no ID has two or more rows; there is nothing to look up")
    if scores is None:
        return ids, None
    if isinstance(scores, Mapping):
        return ids, [float(scores.get(i, 0.0)) for i in ids]
    return ids, [float(v) for v in scores]


def verifiable_with(anchor: Anchor) -> int:
    """Fewest uniformly drawn lookups, all answered `same`, that reach `verified`."""
    # With no "no" answer the bound is (1 - alpha ** (1 / n)) / (1 - e); start
    # just below the closed form and step up past rounding in the bisection.
    # e is the miss rate: the verified bound allows for misses only.
    e = anchor.miss_rate
    claim = anchor.verify_share * (1.0 - e)
    n = max(1, int(math.log(anchor.alpha) / math.log1p(-claim)) - 1)
    while chernoff_upper(0, n, anchor.alpha) / (1.0 - e) >= anchor.verify_share:
        n += 1
    return n


def fails_with(anchor: Anchor) -> int:
    """Fewest `different` answers among this draw's lookups that fail the key.

    Under the default test this is the all-lookups count, which needs no help
    from the uniform part; a few uniform "no" answers can fail it sooner.
    """
    e = anchor.false_alarm_rate  # the fail test allows for false alarms only
    if anchor.independent_errors:
        return fail_threshold(int(anchor.design.asked.sum()), e, anchor.alpha)
    return robust_fail_threshold(len(anchor.design.ids), e, anchor.alpha)


def anchor_path_for(data_path: Path) -> Path:
    return data_path.with_name(data_path.name + SUFFIX)


def sheet_path_for(design_path: Path) -> Path:
    name = design_path.name
    if name.endswith(SUFFIX):
        return design_path.with_name(name[: -len(SUFFIX)] + SHEET_SUFFIX)
    return design_path.with_suffix(".csv")


def save_anchor(anchor: Anchor, path: Path, sheet: Path | None = None) -> None:
    """Write the design. `sheet` is recorded so `load_anchor` can find the answers."""
    d = anchor.design
    payload = {
        "format": FORMAT,
        "version": FORMAT_VERSION if anchor.split else 1,
        "data_sha256": anchor.data_sha256,
        "key": list(anchor.key),
        "time_col": anchor.time_col,
        "created": anchor.created,
        "seed": d.seed,
        "budget": anchor.budget,
        "aim": anchor.aim,
        "uniform_share": d.uniform_share,
        "q": d.q,
        "independent_errors": anchor.independent_errors,
        "source_error": anchor.source_error,
        "alpha": anchor.alpha,
        "verify_share": anchor.verify_share,
        "score_source": anchor.score_source,
        "score_note": anchor.score_note,
        "sheet": sheet.name if sheet is not None else anchor.sheet,
        "ids": [str(i) for i in d.ids],
        "scores": [float(v) for v in d.scores],
        "pi": [float(v) for v in d.pi],
        "uniform": [bool(v) for v in d.uniform],
        "targeted": [bool(v) for v in d.targeted],
    }
    if anchor.split:
        payload["false_alarm"] = anchor.false_alarm_rate
        payload["miss"] = anchor.miss_rate
        payload["source_card"] = dict(anchor.source_card) if anchor.source_card else None
    Path(path).write_text(json.dumps(payload, indent=1) + "\n", encoding="utf-8")


def write_sheet(anchor: Anchor, path: Path) -> None:
    """The IDs to look up, most suspicious first, each with an empty answer."""
    with Path(path).open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["id", "answer"])
        for name in anchor.to_ask:
            writer.writerow([name, ""])


def read_answers(path: Path) -> dict[str, bool]:
    """A filled lookup sheet. `True` means the ID's rows are not one entity.

    same / yes / y: one entity. different / no / n: not one entity. Blank or
    skip: unanswered, which counts against whichever claim is being made.
    """
    answers: dict[str, bool] = {}
    for row in _rows(path, ("id", "answer")):
        name = row["id"].strip()
        raw = (row.get("answer") or "").strip().lower()
        if raw in _UNANSWERED:
            continue
        if raw in _NOT_ONE:
            value = True
        elif raw in _ONE:
            value = False
        else:
            raise ValueError(
                f"{Path(path).name}: answer {row.get('answer')!r} for ID {name!r} is not "
                f"one of same / different / skip (or yes / no / blank)"
            )
        if answers.get(name, value) != value:
            raise ValueError(f"{Path(path).name}: ID {name!r} is answered both ways")
        answers[name] = value
    return answers


def load_anchor(
    path: str | Path,
    *,
    data_path: str | Path | None = None,
    answers: str | Path | Mapping | None = None,
    source_error: float | None = None,
    alpha: float | None = None,
    verify_share: float | None = None,
    false_alarm: float | None = None,
    miss: float | None = None,
) -> Anchor:
    """Read a design and its answers, refusing one made from a different file.

    `answers` is a filled sheet or a mapping from ID to `True` (not one entity)
    / `False` (one entity). Without it the sheet named in the design is read
    from beside the design file, if it is there. The scoring settings default to
    those recorded at the draw and may only be made stricter; `source_error`
    then applies to both the false-alarm and the miss rate.
    """
    path = Path(path)
    payload = _read_design(path)
    if data_path is not None:
        _check_hash(path, payload["data_sha256"], Path(data_path))
    se, fa, m = _recorded_rates(payload, source_error, false_alarm, miss)
    settings = (
        se,
        _stricter("alpha", payload["alpha"], alpha, larger_is_stricter=False),
        _stricter("verify_share", payload["verify_share"], verify_share, larger_is_stricter=False),
    )
    _check_settings(*settings)
    anchor = Anchor(
        design=_design_of(payload),
        data_sha256=payload["data_sha256"],
        key=tuple(payload["key"]),
        time_col=payload["time_col"],
        source_error=settings[0],
        alpha=settings[1],
        verify_share=settings[2],
        aim=payload.get("aim", "detect"),
        budget=float(payload.get("budget", DEFAULT_BUDGET)),
        score_source=payload.get("score_source", NO_SCORES),
        score_note=payload.get("score_note", ""),
        sheet=payload.get("sheet"),
        created=payload.get("created", ""),
        independent_errors=bool(payload.get("independent_errors", False)),
        false_alarm=fa,
        miss=m,
        source_card=payload.get("source_card"),
    )
    if answers is None and anchor.sheet:
        beside = path.with_name(anchor.sheet)
        answers = beside if beside.exists() else None
    if answers is None:
        return anchor
    given = answers if isinstance(answers, Mapping) else read_answers(Path(answers))
    return anchor.with_answers(given)


def _read_design(path: Path) -> dict:
    """The design file's payload, refused if it is not one this paneldx can read."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("format") != FORMAT:
        raise ValueError(f"{path.name} is not a paneldx anchor design")
    if int(payload.get("version", 1)) > FORMAT_VERSION:
        raise ValueError(
            f"{path.name} is anchor format {payload['version']}; this paneldx reads up to "
            f"{FORMAT_VERSION}"
        )
    return dict(payload)


def _recorded_rates(
    payload: dict,
    source_error: float | None,
    false_alarm: float | None,
    miss: float | None,
) -> tuple[float, float | None, float | None]:
    """(source_error, false_alarm, miss) for a loaded design, each only made stricter.

    A design without the two rates, given none apart, keeps its single source
    error exactly as before.
    """
    recorded_fa, recorded_miss = payload.get("false_alarm"), payload.get("miss")
    base = payload["source_error"]
    if recorded_fa is None and recorded_miss is None and false_alarm is None and miss is None:
        return _stricter("source_error", base, source_error, larger_is_stricter=True), None, None
    fa = _stricter(
        "false_alarm",
        base if recorded_fa is None else recorded_fa,
        source_error if false_alarm is None else false_alarm,
        larger_is_stricter=True,
    )
    m = _stricter(
        "miss",
        base if recorded_miss is None else recorded_miss,
        source_error if miss is None else miss,
        larger_is_stricter=True,
    )
    split_rates(fa, fa, m)  # each in [0, 0.5)
    return max(fa, m), fa, m


def _check_hash(path: Path, recorded: str, data_path: Path) -> None:
    actual = sha256_of(data_path)
    if actual != recorded:
        raise AnchorMismatch(
            f"{path.name} was drawn from a file with SHA-256 {recorded[:12]}..., but "
            f"{data_path.name} has {actual[:12]}...; the IDs it drew may not be the IDs here"
        )


def _design_of(payload: dict) -> AnchorDesign:
    return AnchorDesign(
        ids=tuple(str(i) for i in payload["ids"]),
        scores=np.asarray(payload["scores"], dtype=float),
        pi=np.asarray(payload["pi"], dtype=float),
        uniform=np.asarray(payload["uniform"], dtype=bool),
        targeted=np.asarray(payload["targeted"], dtype=bool),
        seed=int(payload["seed"]),
        uniform_share=float(payload["uniform_share"]),
        q=float(payload.get("q", float("nan"))),
    )


def check_anchor(anchor: Anchor, df: pd.DataFrame, key: Sequence[str], time_col: str) -> None:
    """Refuse an anchor drawn under another key, period column or set of IDs.

    The SHA-256 can only be checked where there is a file; a data frame is
    checked by its IDs instead. The inclusion probabilities belong to one
    population of IDs, and scored against another they mean nothing.
    """
    if tuple(anchor.key) != tuple(key) or anchor.time_col != time_col:
        raise AnchorMismatch(
            f"the anchor was drawn for key {' + '.join(anchor.key)} and period "
            f"{anchor.time_col!r}, not key {' + '.join(key)} and period {time_col!r}"
        )
    here = population(df, key, time_col)
    if here != sorted(anchor.design.ids):
        extra = len(set(here) - set(anchor.design.ids))
        gone = len(set(anchor.design.ids) - set(here))
        raise AnchorMismatch(
            f"the anchor was drawn from {len(anchor.design.ids):,} IDs and this data has "
            f"{len(here):,} ({extra:,} new, {gone:,} missing); the IDs it drew may not be "
            f"the IDs here"
        )


def _checked_answers(drawn: AnchorDesign, answers: Mapping) -> dict[str, bool]:
    """Answers keyed by ID text, refused when they name an ID that was not drawn.

    An answer about an ID outside the draw cannot be used - it would break the
    design the tests rest on - and dropping it without a word would leave the
    user believing it counted.
    """
    asked = {str(drawn.ids[i]) for i in np.flatnonzero(drawn.asked)}
    out = {str(k): bool(v) for k, v in answers.items()}
    stray = sorted(k for k in out if k not in asked)
    if stray:
        shown = ", ".join(stray[:5]) + (f" and {len(stray) - 5} more" if len(stray) > 5 else "")
        raise ValueError(
            f"answers were given for {len(stray)} ID(s) that were not drawn ({shown}); "
            f"only the drawn IDs can be scored, so remove the others"
        )
    return out


def _stricter(
    name: str, recorded: float, given: float | None, *, larger_is_stricter: bool
) -> float:
    if given is None or given == recorded:
        return float(recorded)
    looser = given < recorded if larger_is_stricter else given > recorded
    if looser:
        raise ValueError(
            f"{name} was set to {recorded} when the anchor was drawn and can only be made "
            f"stricter afterwards, not {given}: a setting chosen after reading the answers "
            f"would not keep the test's stated error rate"
        )
    return float(given)


def _check_settings(source_error: float, alpha: float, verify_share: float) -> None:
    if not 0 <= source_error < 0.5:
        raise ValueError("source_error must be in [0, 0.5)")
    if not 0 < alpha < 1:
        raise ValueError("alpha must be in (0, 1)")
    if not 0 < verify_share <= 0.5:
        raise ValueError("verify_share must be in (0, 0.5]")


def _rows(path: Path, required: tuple[str, ...]):
    with Path(path).open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        header = [c.strip().lower() for c in (reader.fieldnames or [])]
        absent = [c for c in required if c not in header]
        if absent:
            raise ValueError(f"{Path(path).name} needs columns {', '.join(required)}")
        reader.fieldnames = header
        for row in reader:
            if (row.get("id") or "").strip():
                yield row
