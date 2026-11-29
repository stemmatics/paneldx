"""A person labels the entities the estimate is least sure about.

The one thing the mixture cannot do is tell a fidgety-but-real entity from a
swapped one on a heterogeneous panel: both take large steps between periods.
Twenty human answers can. The reviewer sees each flagged entity's two adjacent
rows side by side and says whether they are the same thing.

The answers are written next to the data, bound to it by its SHA-256, and read
back by `validate_key(..., review=path)`. A review never changes a verdict
silently: the report carries both the unreviewed and the reviewed estimate.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

SUFFIX = ".paneldx-review.json"
ANSWERS = ("same", "different", "skip")

# Above this share of confirmed-real among the reviewed, the flagged set was
# restless rather than mislinked, and the estimate is re-fitted with those
# entities held in the real component.
CONFIRMED_REAL_SHARE = 0.80


class ReviewMismatch(ValueError):
    """The review file was made from a different file than the one given."""


@dataclass(frozen=True)
class Label:
    """One answer: was this entity the same thing in these two periods?"""

    entity: str
    periods: tuple[str, str]
    answer: str
    timestamp: str
    # What the answer covers. "pair" means these two rows and nothing else;
    # "history" means an external source establishes the whole sequence. Only a
    # history may hold an entity in the real component or feed a reference. A
    # pair that cleared a whole history was unsafe for damage beginning later:
    # periods one and two can match while period twenty on is mislinked, and the
    # answer silently cleared them all.
    scope: str = "pair"


@dataclass
class Review:
    """Every answer given for one data file."""

    data_sha256: str
    key: tuple[str, ...]
    time_col: str
    labels: list[Label] = field(default_factory=list)

    @property
    def confirmed_real(self) -> list[str]:
        """Entities whose whole history an external source established.

        Deliberately not every `same` answer. A reviewer shown one pair of rows
        can speak for that pair, and treating it as covering the whole entity is
        how a key damaged from period twenty gets cleared by a look at periods
        one and two.
        """
        return [
            label.entity
            for label in self.labels
            if label.answer == "same" and label.scope == "history"
        ]

    @property
    def confirmed_pairs(self) -> list[tuple[str, tuple[str, str]]]:
        """Transitions judged genuine, each speaking only for itself."""
        return [
            (label.entity, label.periods)
            for label in self.labels
            if label.answer == "same" and label.scope == "pair"
        ]

    @property
    def confirmed_different(self) -> list[str]:
        """Entities a trusted external source established are not one entity.

        History scope only. A reviewer looking at two rows and saying they are
        different has found one broken transition, which is evidence about that
        transition; establishing that a whole sequence is not one entity is a
        different and stronger claim.
        """
        return [
            label.entity
            for label in self.labels
            if label.answer == "different" and label.scope == "history"
        ]

    @property
    def mismatched_pairs(self) -> list[tuple[str, tuple[str, str]]]:
        """Transitions a reviewer judged to be two different entities."""
        return [
            (label.entity, label.periods)
            for label in self.labels
            if label.answer == "different" and label.scope == "pair"
        ]

    @property
    def skipped(self) -> int:
        return sum(1 for label in self.labels if label.answer == "skip")

    def counts(self) -> dict[str, int]:
        """Answers by scope, for a report that must state them separately."""
        return {
            "same_pairs": len(self.confirmed_pairs),
            "different_pairs": len(self.mismatched_pairs),
            "same_histories": len(self.confirmed_real),
            "different_histories": len(self.confirmed_different),
            "skipped": self.skipped,
        }

    @property
    def answered(self) -> int:
        return sum(label.answer != "skip" for label in self.labels)

    @property
    def mostly_real(self) -> bool:
        """Whether enough of the reviewed entities turned out to be genuine."""
        if not self.answered:
            return False
        return len(self.confirmed_real) / self.answered >= CONFIRMED_REAL_SHARE


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def review_path_for(data_path: Path) -> Path:
    return data_path.with_name(data_path.name + SUFFIX)


def save_review(review: Review, path: Path) -> None:
    payload = {
        "data_sha256": review.data_sha256,
        "key": list(review.key),
        "time_col": review.time_col,
        "labels": [{**asdict(label), "periods": list(label.periods)} for label in review.labels],
    }
    path.write_text(json.dumps(payload, indent=2) + "\n")


def load_review(path: Path, data_path: Path | None = None) -> Review:
    """Read a review, refusing one made from a different file.

    A review is a set of judgements about specific rows. Applied to a file
    whose rows have changed it would clear entities nobody looked at, so the
    checksum has to match before a single label is used.
    """
    payload = json.loads(Path(path).read_text())
    if data_path is not None:
        actual = sha256_of(Path(data_path))
        if actual != payload["data_sha256"]:
            raise ReviewMismatch(
                f"{Path(path).name} was made from a file with SHA-256 "
                f"{payload['data_sha256'][:12]}..., but {Path(data_path).name} has "
                f"{actual[:12]}...; the rows it judged may not be the rows here"
            )
    return Review(
        data_sha256=payload["data_sha256"],
        key=tuple(payload["key"]),
        time_col=payload["time_col"],
        labels=[
            Label(
                entity=str(item["entity"]),
                periods=(str(item["periods"][0]), str(item["periods"][1])),
                answer=item["answer"],
                timestamp=item["timestamp"],
                # Older reviews carry no scope and are read as pair answers: a
                # file written before the two were distinguished cannot be
                # assumed to have meant the stronger one.
                scope=item.get("scope", "pair"),
            )
            for item in payload["labels"]
        ],
    )


SCOPES = ("pair", "history")


def label(
    entity: object, periods: tuple[object, object], answer: str, scope: str = "pair"
) -> Label:
    """One answer about one pair of rows.

    `scope` defaults to "pair", the weaker and safer reading: this answer covers
    these two rows. "history" is a stronger claim - that an external source
    establishes the whole sequence - and only it may hold an entity in the real
    component. The default is the weak one on purpose, so a caller that has not
    thought about the difference cannot accidentally make the strong claim.
    """
    if answer not in ANSWERS:
        raise ValueError(f"answer must be one of {ANSWERS}, not {answer!r}")
    if scope not in SCOPES:
        raise ValueError(f"scope must be one of {SCOPES}, not {scope!r}")
    return Label(
        entity=str(entity),
        periods=(str(periods[0]), str(periods[1])),
        answer=answer,
        timestamp=datetime.now(UTC).isoformat(timespec="seconds"),
        scope=scope,
    )


# How much of a review budget is spent on entities the ranking did not choose.
# Small, because a random question is usually a wasted one; not zero, because a
# review confined to what the model already suspects can only ever confirm the
# model's own suspicions, and there is no way to learn that from inside it.
RANDOM_SHARE = 0.2

FLAGGED, RANKED, RANDOM = "flagged", "ranked", "random"


def review_candidates(
    frame: pd.DataFrame,
    key: tuple[str, ...],
    time_col: str,
    flagged,
    n: int = 20,
    columns: list[str] | None = None,
    random_state: int = 0,
    random_share: float = RANDOM_SHARE,
) -> tuple[list[tuple[object, str]], list[object]]:
    """Entities worth asking about, and where each one came from.

    Review used to draw only on entities the estimate had flagged, which made it
    depend on the detector it exists to rescue: where the model found nothing,
    there was nothing to ask. Measured on the workflow run of protocol 3.24.0,
    192 of 351 cases offered no questions at all.

    Three sources, in order. Flagged entities first, because the model's own
    suspicions are the best guesses available. Then the least convincing
    transitions anywhere in the panel by raw continuity score, flagged or not,
    which is what lets review start when nothing crossed the threshold. Then a
    small random share, so the questions are not wholly confined to what the
    model already believes.

    Returns the candidates with their source, and separately the entities that
    have no adjacent transition to review at all - stated rather than dropped.
    """
    labels = _labels(frame, key)
    scores = _transition_scores(frame, labels, key, time_col, columns)
    reviewable = set(scores)
    unreviewable = [e for e in dict.fromkeys(labels.tolist()) if e not in reviewable]
    by_worst = sorted(scores, key=lambda e: scores[e], reverse=True)

    keep_random = int(n * random_share)
    picked = _fill(
        [(str(e), FLAGGED) for e in flagged] + [(e, RANKED) for e in by_worst],
        reviewable,
        n - keep_random,
    )
    if keep_random:
        rng = np.random.default_rng(random_state)
        spare = [e for e in by_worst if e not in {c for c, _ in picked}]
        shuffled: list = list(rng.permutation(np.array(spare, dtype=object))) if spare else []
        drawn = _fill([(e, RANDOM) for e in shuffled], reviewable, n - len(picked))
        picked = _interleave(picked, drawn, n)
    return picked, unreviewable


def _interleave(ranked: list, drawn: list, n: int) -> list:
    """Spread the random picks through the order rather than appending them.

    Budgets are prefixes of one list: a reviewer with twenty questions answers
    the first twenty of the fifty selected. Appended random picks sat past
    position forty, so no ordinary budget ever reached them and the share was in
    the code but absent from every run.
    """
    if not drawn:
        return ranked[:n]
    stride = max(2, len(ranked) // len(drawn) + 1)
    out: list = []
    spare = list(drawn)
    for position, item in enumerate(ranked, start=1):
        out.append(item)
        if spare and position % stride == 0:
            out.append(spare.pop(0))
    return (out + spare)[:n]


def _labels(frame: pd.DataFrame, key: tuple[str, ...]) -> pd.Series:
    if len(key) > 1:
        return frame[list(key)].astype(str).agg("|".join, axis=1)
    return frame[key[0]].astype(str)


def _fill(offers, reviewable: set, room: int) -> list[tuple[object, str]]:
    """Take offers in order, skipping repeats and entities with nothing to review."""
    out: list[tuple[object, str]] = []
    taken: set = set()
    for entity, source in offers:
        if len(out) >= room:
            break
        if entity in taken or entity not in reviewable:
            continue
        taken.add(entity)
        out.append((entity, source))
    return out


def _transition_scores(frame, labels, key, time_col, columns) -> dict:
    """Each entity's least convincing step, as a score. Absent when unmeasurable."""
    from .evidence import worst_transition_scores

    if columns is None:
        skip = set(key) | {time_col}
        columns = [
            c for c in frame.columns if c not in skip and pd.api.types.is_numeric_dtype(frame[c])
        ]
    if not columns:
        return {}
    try:
        found = worst_transition_scores(frame, labels, frame[time_col], list(columns))
    except (ValueError, TypeError, KeyError):
        return {}
    return {str(entity): score for entity, score in found.items()}


def pairs_to_review(
    frame: pd.DataFrame,
    key: tuple[str, ...],
    time_col: str,
    entities: list,
    n: int = 20,
    columns: list[str] | None = None,
) -> list[tuple[object, pd.DataFrame]]:
    """Up to `n` of the given entities, each with the pair worth asking about.

    The entities come from `review_candidates`, which no longer draws them only
    from what the estimate flagged.

    Each entity is shown its **least convincing transition** - the adjacent pair
    whose values move most - with every column included, so the reviewer judges
    what the data says rather than a summary of it.

    It used to be the entity's first two periods, which is the wrong question
    for damage that begins later. Periods one and two of an entity mislinked
    from period twenty match perfectly, so a `same` there told the tool nothing
    while sounding like it had told it everything.

    Entities with fewer than two rows cannot be judged and are passed over.
    """
    labels = (
        frame[list(key)].astype(str).agg("|".join, axis=1)
        if len(key) > 1
        else frame[key[0]].astype(str)
    )
    worst = _worst_transitions(frame, labels, key, time_col, columns)

    out: list[tuple[object, pd.DataFrame]] = []
    for entity in entities:
        rows = frame.loc[labels == str(entity)].sort_values(time_col)
        if len(rows) < 2:
            continue
        pair = worst.get(str(entity))
        chosen = rows[rows[time_col].isin(pair)].head(2) if pair is not None else rows.head(2)
        out.append((entity, chosen if len(chosen) == 2 else rows.head(2)))
        if len(out) >= n:
            break
    return out


def _worst_transitions(frame, labels, key, time_col, columns):
    """Each entity's least convincing step, or nothing when it cannot be measured."""
    from .evidence import worst_transition

    if columns is None:
        skip = set(key) | {time_col}
        columns = [
            c for c in frame.columns if c not in skip and pd.api.types.is_numeric_dtype(frame[c])
        ]
    if not columns:
        return {}
    try:
        found = worst_transition(frame, labels, frame[time_col], list(columns))
    except (ValueError, TypeError, KeyError):
        # A panel the step measure cannot read is still reviewed, on its first
        # two periods, rather than not reviewed at all.
        return {}
    return {str(entity): pair for entity, pair in found.items()}
