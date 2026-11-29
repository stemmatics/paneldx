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
)
from .review import sha256_of

SUFFIX = ".paneldx-anchor.json"
SHEET_SUFFIX = ".paneldx-anchor.csv"
FORMAT = "paneldx-anchor"
FORMAT_VERSION = 1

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

    def score(self) -> AnchorResult:
        """The exact tests and the estimate, on the answers held."""
        return estimate(
            self.design,
            self.answers,
            source_error=self.source_error,
            alpha=self.alpha,
            verify_share=self.verify_share,
            independent_errors=self.independent_errors,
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
    """Per-ID suspicion from paneldx's own contamination fit, or None and why not.

    The fit gives each scored entity a posterior probability of belonging to
    the stranger component; it is the same number the fit flags at 0.5. IDs it
    did not score (seen too few times, or outside a sample) get the fitted
    share, which is what the fit says about an entity it has no data on.

    None - a uniform design - when the fit did not run, could not separate the
    two components, or flagged nobody: in each case it has no suspects to
    target, and spending half the budget on its noise would only shrink the
    uniform part the `verified` claim rests on.
    """
    estimate_ = report.contamination
    if not estimate_.measured:
        return None, "uniform: paneldx's contamination fit did not run or could not separate"
    if not estimate_.flagged_count:
        return None, "uniform: paneldx's contamination fit flagged no entity"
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
    source_error: float = DEFAULT_SOURCE_ERROR,
    alpha: float = DEFAULT_ALPHA,
    verify_share: float = DEFAULT_VERIFY_SHARE,
    data_sha256: str = "",
    independent_errors: bool = False,
) -> Anchor:
    """Draw which IDs to look up. Keep the result: the answers are scored against it.

    `scores` is a suspicion per ID in [0, 1], as a sequence in `population`
    order or a mapping from ID to score (missing IDs get 0). Without scores the
    whole budget is a uniform random sample. `budget` is the expected number of
    lookups and is capped at the number of IDs.
    """
    key = (key,) if isinstance(key, str) else tuple(key)
    _check_settings(source_error, alpha, verify_share)
    ids, per_id = _ids_and_scores(df, key, time_col, scores)
    size = min(float(budget), len(ids))
    needed = robust_fail_threshold(len(ids), source_error, alpha)
    if per_id is not None and not independent_errors and size <= needed:
        # Under the default test the AI's lookups fail a key only by finding more
        # mislinked IDs than the source may dispute; when that takes every lookup
        # in the budget or more, they would only take lookups from the uniform part.
        uniform_share = 1.0
        score_note = (
            f"uniform: with {len(ids)} IDs and a source that may err {source_error:.0%} of "
            f"the time, a key fails on targeted lookups only after {needed} 'different' "
            f"answers, as many as the budget of {size:g} or more; every lookup is drawn uniformly"
        )
        per_id, score_source = None, NO_SCORES
    drawn = design(ids, per_id, budget=size, uniform_share=uniform_share, seed=seed, aim=aim)
    if per_id is None:
        score_source, score_note = NO_SCORES, score_note or "uniform: no suspicion scores"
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
    )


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
    claim = anchor.verify_share * (1.0 - anchor.source_error)
    n = max(1, int(math.log(anchor.alpha) / math.log1p(-claim)) - 1)
    while chernoff_upper(0, n, anchor.alpha) / (1.0 - anchor.source_error) >= anchor.verify_share:
        n += 1
    return n


def fails_with(anchor: Anchor) -> int:
    """Fewest `different` answers among this draw's lookups that fail the key.

    Under the default test this is the all-lookups count, which needs no help
    from the uniform part; a few uniform "no" answers can fail it sooner.
    """
    if anchor.independent_errors:
        return fail_threshold(int(anchor.design.asked.sum()), anchor.source_error, anchor.alpha)
    return robust_fail_threshold(len(anchor.design.ids), anchor.source_error, anchor.alpha)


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
        "version": FORMAT_VERSION,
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
) -> Anchor:
    """Read a design and its answers, refusing one made from a different file.

    `answers` is a filled sheet or a mapping from ID to `True` (not one entity)
    / `False` (one entity). Without it the sheet named in the design is read
    from beside the design file, if it is there. The scoring settings default to
    those recorded at the draw and may only be made stricter.
    """
    path = Path(path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("format") != FORMAT:
        raise ValueError(f"{path.name} is not a paneldx anchor design")
    if data_path is not None:
        _check_hash(path, payload["data_sha256"], Path(data_path))
    recorded = (payload["source_error"], payload["alpha"], payload["verify_share"])
    settings = (
        _stricter("source_error", recorded[0], source_error, larger_is_stricter=True),
        _stricter("alpha", recorded[1], alpha, larger_is_stricter=False),
        _stricter("verify_share", recorded[2], verify_share, larger_is_stricter=False),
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
    )
    if answers is None and anchor.sheet:
        beside = path.with_name(anchor.sheet)
        answers = beside if beside.exists() else None
    if answers is None:
        return anchor
    given = answers if isinstance(answers, Mapping) else read_answers(Path(answers))
    return anchor.with_answers(given)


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
