from collections.abc import Iterable
from typing import Literal

Status = Literal["pass", "warn", "fail", "inconclusive"]

PASS: Status = "pass"
WARN: Status = "warn"
FAIL: Status = "fail"
INCONCLUSIVE: Status = "inconclusive"

PRIORITY = {
    FAIL: 0,
    INCONCLUSIVE: 1,
    WARN: 2,
    PASS: 3,
}

# Why a key received its status. Fixed strings rather than prose: a caller
# should be able to branch on the reason without matching on wording, and a
# changed verdict should be traceable to a named cause.
Reason = Literal[
    "supported",
    "weak_support",
    "insufficient_evidence",
    "duplicate_entity_period",
    "declared_invariant_broken",
    "declared_monotone_broken",
    "positional_key_detected",
    "positional_key_suspected",
    "persistence_only",
    "entity_discontinuity",
    "partial_discontinuity",
    "no_within_entity_continuity",
    "reviewed_pair_mismatch",
    "reviewed_history_mismatch",
    "entity_split_suspected",
    "no_linkage_information",
    "anchor_mislinked",
    "anchor_verified",
    "pack_rule_broken",
    "pack_rule_violated",
    "entity_break_suspected",
]

SUPPORTED: Reason = "supported"
WEAK_SUPPORT: Reason = "weak_support"
INSUFFICIENT_EVIDENCE: Reason = "insufficient_evidence"
DUPLICATE_ENTITY_PERIOD: Reason = "duplicate_entity_period"
DECLARED_INVARIANT_BROKEN: Reason = "declared_invariant_broken"
DECLARED_MONOTONE_BROKEN: Reason = "declared_monotone_broken"
# Not produced from 0.7.1. Through 0.7.0 a key whose labels reproduced a
# column's order in every period failed with this reason; a correct key
# numbered once in the order of a column its entities never cross does that
# too, so it is now `positional_key_suspected`. Kept so reports written by
# earlier versions still read.
POSITIONAL_KEY_DETECTED: Reason = "positional_key_detected"
# paneldx/fingerprints.py and paneldx/rank_lock.py. The labels reproduce a
# column's order in every period, or every judged ID keeps one within-period
# rank on it, as a row numbering does. `warn`, never `fail`: a correct key
# whose entities never cross on that column (sizes under a common trend) does
# both, and neither fingerprint can tell the two apart. A renumbered key still
# fails when the measurement on the other columns contradicts it.
POSITIONAL_KEY_SUSPECTED: Reason = "positional_key_suspected"
PERSISTENCE_ONLY: Reason = "persistence_only"
ENTITY_DISCONTINUITY: Reason = "entity_discontinuity"
PARTIAL_DISCONTINUITY: Reason = "partial_discontinuity"
# A person looked at two rows under this key and said they are different things.
# `warn`, not `fail`: it is user-supplied judgement rather than an
# automatically established structural contradiction, and the report says so in
# words. The stronger claim - that a whole sequence is not one entity, from a
# trusted external source - is a contradiction and fails.
REVIEWED_PAIR_MISMATCH: Reason = "reviewed_pair_mismatch"
# Protocol 3.30.0. An entity leaves at period t and another arrives at t+1
# whose first row continues the leaver's last row, more often than random
# leaver-arriver pairs would. `warn`, never `fail`: a customer leaving and a
# different one joining looks the same, so this names the pairs and asks.
ENTITY_SPLIT_SUSPECTED: Reason = "entity_split_suspected"
# Protocol 3.30.1. The panel holds no information about linkage: a correctly
# keyed panel of noise looks the same as a fully shuffled key. `inconclusive`,
# never a damage verdict.
NO_LINKAGE_INFORMATION: Reason = "no_linkage_information"
# A reviewer, checking against the source, found that a whole sequence under
# one ID is not one entity: a contradiction, so `fail`.
REVIEWED_HISTORY_MISMATCH: Reason = "reviewed_history_mismatch"
NO_WITHIN_ENTITY_CONTINUITY: Reason = "no_within_entity_continuity"
# Stage 2 anchor (paneldx/anchor.py). The user looked IDs up in the system that
# issued them. `anchor_mislinked`: more of those lookups said "not one entity"
# than a correct key gives, at the stated source error, with probability alpha
# or less - an exact test, so it fails the key. `anchor_verified`: the uniform
# part of the lookups bounds the mislinked share below the claim, and the
# measurement on its own could not decide; the lookups decide instead.
ANCHOR_MISLINKED: Reason = "anchor_mislinked"
ANCHOR_VERIFIED: Reason = "anchor_verified"
# Domain packs (paneldx/packs, docs/domain-packs.md), only when one was asked
# for. `pack_rule_broken`: a curated rule whose natural violation rate was
# measured on development data broke at more than twice that rate's upper
# bound, by a binomial test - a contradiction, so the key fails.
# `pack_rule_violated`: a rule broke above its warning line but either has no
# measured natural rate yet or did not clear the contradiction line - evidence
# suggesting damage, never `fail`.
PACK_RULE_BROKEN: Reason = "pack_rule_broken"
PACK_RULE_VIOLATED: Reason = "pack_rule_violated"
# paneldx/breaks.py. One or more IDs look like a different entity from one date
# on: a recycled code, a merger or split that kept its code. `warn`, never
# `fail`: a real entity can change abruptly, and no natural false-alarm rate on
# panels with documented breaks has been measured (the rule for when it could
# fail is in validation/results/experiments/break_detector/plan.json).
ENTITY_BREAK_SUSPECTED: Reason = "entity_break_suspected"

REASONS: tuple[Reason, ...] = (
    SUPPORTED,
    WEAK_SUPPORT,
    INSUFFICIENT_EVIDENCE,
    DUPLICATE_ENTITY_PERIOD,
    DECLARED_INVARIANT_BROKEN,
    DECLARED_MONOTONE_BROKEN,
    POSITIONAL_KEY_DETECTED,
    POSITIONAL_KEY_SUSPECTED,
    PERSISTENCE_ONLY,
    ENTITY_DISCONTINUITY,
    PARTIAL_DISCONTINUITY,
    NO_WITHIN_ENTITY_CONTINUITY,
    ANCHOR_MISLINKED,
    ANCHOR_VERIFIED,
    PACK_RULE_BROKEN,
    PACK_RULE_VIOLATED,
    ENTITY_BREAK_SUSPECTED,
    REVIEWED_PAIR_MISMATCH,
    REVIEWED_HISTORY_MISMATCH,
    ENTITY_SPLIT_SUSPECTED,
    NO_LINKAGE_INFORMATION,
)

# Whether the shuffled-reference measurement ran, and if not, why not. A key
# settled by a structural contradiction is never measured, so its evidence
# fields keep their defaults and must not be reported as measurements.
MEASURED = "complete"
SKIPPED_CONTRADICTION = "skipped_contradiction"
SKIPPED_INSUFFICIENT = "skipped_insufficient"
NOT_MEASURED = "not_started"

MEASUREMENT_STATES = (MEASURED, SKIPPED_CONTRADICTION, SKIPPED_INSUFFICIENT, NOT_MEASURED)

# `fail` means a contradiction was found, never that evidence was missing.
CONTRADICTION_REASONS = frozenset(
    {
        DUPLICATE_ENTITY_PERIOD,
        DECLARED_INVARIANT_BROKEN,
        DECLARED_MONOTONE_BROKEN,
        POSITIONAL_KEY_DETECTED,
        ENTITY_DISCONTINUITY,
        ANCHOR_MISLINKED,
        PACK_RULE_BROKEN,
        REVIEWED_HISTORY_MISMATCH,
    }
)


def worst(statuses: Iterable[Status]) -> Status:
    return min(statuses, key=PRIORITY.__getitem__, default=INCONCLUSIVE)


# --- verification: what the verdict actually rests on -----------------------
#
# Added beside `status` rather than replacing it, so callers reading the four
# statuses keep working. The headline wording changes immediately regardless.
#
# `not_verified` is the one that matters. It means Paneldx found no decisive
# contradiction, but the available evidence cannot rule out damage that existed
# from the beginning. It must never be worded as fine, valid, correct or
# verified.
CONTRADICTED = "contradicted"
DAMAGE_SUSPECTED = "damage_suspected"
CHECKS_DID_NOT_RUN = "checks_did_not_run"
NOT_VERIFIED = "not_verified"
CHECKED_AGAINST = "checked_against"

Verification = str

# Reference sources that count as independent. The within-file split does not
# appear here on purpose: protocols 3.21.1 and 3.22.1 measured that it cannot
# see damage present from the first period, so no rise between an early and a
# late window means "no deterioration detected", never "key verified".
#
# `anchor_lookups` is a uniform random sample of IDs looked up in the system
# that issued them, scored by an exact finite-sample bound (paneldx/anchor.py).
# It is independent of the file: the issuing system says what each ID refers
# to whatever the file's rows look like, so damage present from the first period
# is as visible to it as damage that began later.
ANCHOR_LOOKUPS = "anchor_lookups"
INDEPENDENT_SOURCES = ("confirmed_entities", "previous_run", ANCHOR_LOOKUPS)
