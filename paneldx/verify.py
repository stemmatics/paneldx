"""What a verdict rests on, separately from what the verdict is.

A key can pass every check the tool can run and still be wrong from its first
period. The continuity measure compares an entity with its own past, so a panel
that was mislinked before the data starts looks perfectly consistent: the wrong
rows agree with the wrong rows, forever. Protocols 3.21.1 and 3.22.1 measured
the size of that hole. With the correct answer handed over free and no search
performed, day-one damage separated on 6 of 13 panels at 10% and 8 of 13 at 20%,
and on the most customer-shaped panel in the benchmark it separated at neither.

So `pass` on its own is not a claim that the key is right. This module says what
the pass rests on, and refuses the word "verified" where nothing independent
was available to check against.
"""

from __future__ import annotations

from dataclasses import dataclass

from .active_anchor import FAIL as _ANCHOR_FAIL
from .active_anchor import VERIFIED as _ANCHOR_VERIFIED
from .status import (
    ANCHOR_LOOKUPS,
    CHECKED_AGAINST,
    CHECKS_DID_NOT_RUN,
    CONTRADICTED,
    DAMAGE_SUSPECTED,
    ENTITY_BREAK_SUSPECTED,
    ENTITY_SPLIT_SUSPECTED,
    FAIL,
    INCONCLUSIVE,
    INDEPENDENT_SOURCES,
    NOT_VERIFIED,
    PACK_RULE_VIOLATED,
    PARTIAL_DISCONTINUITY,
    POSITIONAL_KEY_SUSPECTED,
    REVIEWED_PAIR_MISMATCH,
    WARN,
)

# The warn reasons that assert damage rather than a shortage of corroboration.
# A warn with one of these is `damage_suspected`; any other warn is
# `not_verified`. The benchmark harness scores from this same tuple, so the
# two can never disagree about what counts as a flag.
DAMAGE_REASONS: tuple[str, ...] = (
    PARTIAL_DISCONTINUITY,
    REVIEWED_PAIR_MISMATCH,
    ENTITY_SPLIT_SUSPECTED,
    # Only reachable when a domain pack was asked for; the benchmark runs none.
    PACK_RULE_VIOLATED,
    # A single-ID break: damage suspected in named IDs at named dates.
    ENTITY_BREAK_SUSPECTED,
    # Every ID keeps its rank on a column, as a hashed row numbering does.
    POSITIONAL_KEY_SUSPECTED,
)

SOURCE_WORDS = {
    "confirmed_entities": "the entities you confirmed",
    "previous_run": "a trusted level stored from a previous run",
    ANCHOR_LOOKUPS: "anchor lookups in the issuing system",
}


def source_words(checked_against: str) -> str:
    """The sources a verdict was checked against, in words.

    More than one source is joined with `+` in `checked_against`, for example a
    confirmed-entity reference and anchor lookups on the same key.
    """
    parts = [part for part in checked_against.split("+") if part]
    return " and ".join(SOURCE_WORDS.get(part, part) for part in parts)


@dataclass(frozen=True)
class Verification:
    """What the verdict rests on, and what it does not establish."""

    outcome: str
    checked_against: str = ""
    # Set when confirmations were offered but too few survived to be used. Never
    # silently ignored: a fallback the caller cannot see is the defect this
    # field exists to prevent.
    refused: str = ""

    @property
    def independent(self) -> bool:
        return self.outcome == CHECKED_AGAINST

    def sentence(self) -> str:
        """One line, in the words a reader needs rather than a code."""
        if self.outcome == CONTRADICTED:
            return "contradicted by the data"
        if self.outcome == DAMAGE_SUSPECTED:
            return "evidence suggesting damage"
        if self.outcome == CHECKS_DID_NOT_RUN:
            return "the checks could not run"
        if self.outcome == CHECKED_AGAINST:
            return f"checked against {source_words(self.checked_against)}"
        return (
            "not verified - no decisive contradiction was found, but nothing here "
            "can rule out damage that was present from the first period"
        )


def verification_of(
    status: str, reference, review_refusal: str = "", reason: str = "", anchor: str = ""
) -> Verification:
    """Map a status and its reference onto what was actually established.

    The mapping is the one recorded in protocol 3.23.0. Only the sources named
    in INDEPENDENT_SOURCES count: a within-file split cannot see damage that was
    there before the file starts, so it never turns a pass into a verification.

    `warn` is split by its reason, because the tool uses one status for two
    different findings. `partial_discontinuity` is evidence suggesting damage
    and maps as the contract says. `persistence_only` and `weak_support` are not
    that at all - they mean the key held up but nothing corroborated it, which
    is the same position as an unreferenced pass. Calling those "damage
    suspected" would report a clean file as suspicious, which is the opposite of
    the error this work exists to fix.
    """
    # What it was compared with is recorded whatever the verdict. A `warn` built
    # on confirmed entities was still checked against them, and a reader is owed
    # that either way.
    usable = getattr(reference, "usable", False)
    source = getattr(reference, "source", "") if usable else ""
    independent = source if source in INDEPENDENT_SOURCES else ""
    # Anchor lookups count as a source when they reached a verdict either way:
    # a `fail` was checked against them as much as a `verified` was. An
    # inconclusive anchor established nothing and is not named here; the report
    # still carries it with its reason.
    if anchor in (_ANCHOR_FAIL, _ANCHOR_VERIFIED):
        independent = "+".join(part for part in (independent, ANCHOR_LOOKUPS) if part)
    if status == FAIL:
        return Verification(CONTRADICTED, independent, review_refusal)
    if status == WARN and reason in DAMAGE_REASONS:
        # A reviewed mismatch is evidence suggesting damage too - a person looked
        # at the rows and said they are different things. It is human evidence
        # rather than the model's own, which is a distinction the benchmark keeps
        # separately; here it is still damage suspected.
        return Verification(DAMAGE_SUSPECTED, independent, review_refusal)
    if status == INCONCLUSIVE:
        return Verification(CHECKS_DID_NOT_RUN, independent, review_refusal)
    if independent:
        return Verification(CHECKED_AGAINST, independent, review_refusal)
    return Verification(NOT_VERIFIED, "", review_refusal)
