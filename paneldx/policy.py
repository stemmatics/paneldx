"""Thresholds and evidence requirements.

These defaults were chosen while developing the rules on synthetic panels and
remain provisional. See docs/limitations.md for what that does and does not
license.

`minimum_null_gap` was the one calibrated threshold, fitted on the calibration
split in 0.5.0. It is gone in 0.6.0: it was a crude stand-in for asking whether
a column beats the shuffled reference, and `alpha` now asks that question of
every column directly, with a permutation test. The calibration it came from is
recorded as superseded in validation/protocol/protocol.json rather than deleted.
"""

from dataclasses import dataclass

from .evidence import ALPHA


@dataclass(frozen=True)
class KeyValidationPolicy:
    invariant_violation_rate: float = 0.02
    monotone_violation_rate: float = 0.05
    duplicate_cell_rate: float = 0.01
    # Merge-shaped duplicates (protocol 3.30.0). A merge duplicates whole
    # histories, so its duplicate cells cluster in a few entities across many
    # periods; a data-entry slip duplicates one cell. When at least this many
    # entities each carry conflicting rows - two different rows in one period,
    # not a copied row (3.30.7) - in at least `merge_periods` periods, the
    # key fails whatever the overall rate - the 1% tolerance above exists for
    # scattered duplicates and a merge at 0.994% was slipping under it.
    merge_entities: int = 2
    merge_periods: int = 3
    # No-linkage check (protocol 3.30.0): each assigned transition is ranked
    # against this many random rows from the destination period. Under random
    # assignment the assigned row is the closest 1 time in (alternatives + 1).
    linkage_alternatives: int = 20
    # A column supports the key when its adjusted p reaches this. Corrected
    # across the panel's usable columns; see paneldx/evidence.py.
    alpha: float = ALPHA
    pass_supported_fraction: float = 0.40
    # One column reaching significance out of three is a thin basis for a
    # verdict, and the multiplicity correction alone does not express that.
    pass_minimum_supported_columns: int = 2
    warn_supported_fraction: float = 0.15
    minimum_usable_columns: int = 3
    # Share of entities whose history is indistinguishable from a stranger's.
    # Calibrated 2026-09-06 on the calibration split, under the 27-point grid
    # frozen in validation/protocol/calibration_grid_0.6.0.json. 0.25 scored
    # lower unsafe acceptance but rejected a correct key, and zero false
    # rejection is a hard constraint rather than a tie-break. The warn line is
    # *not* identified by that grid: `warn` counts as unsafe acceptance, so
    # every value from 0.10 to 0.20 scored identically. It stays at the
    # developed value and is recorded as unfitted.
    fail_discontinuous_share: float = 0.30
    warn_discontinuous_share: float = 0.15
    # The mixture estimate that replaces the count above. `fail` needs the
    # interval's *lower* end past the line, so a point estimate alone never
    # contradicts a key; `warn` needs the point estimate past its line and the
    # lower end clear of zero. Calibrated 2026-09-06 on the calibration split
    # under calibration_grid_0.6.0b.json (2,076 cases, 27 points). The fail
    # line is *not* identified by that grid - 0.30, 0.35 and 0.40 scored
    # identically - and stays at its provisional value. The warn line won from
    # the grid's lower edge; it is not extended after the fact.
    #
    # Superseded by protocol 3.16.0: no verdict reads these two lines, or the
    # two count-based lines above, any more. A contamination verdict comes only
    # from the rise above a reference (`contamination_rise_warn`, below). They
    # stay so the frozen calibration grids still name real fields, and are
    # slated for removal in 0.7.
    fail_contaminated_low: float = 0.35
    warn_contaminated_fraction: float = 0.06
    # No longer consulted. The warn rule reads the point estimate alone; the
    # lower bound is a price worth paying at `fail` and not at `warn`, where
    # the two errors are of different sizes. Kept until the protocol amendment
    # that records the change, so the frozen grid still names something real.
    warn_contaminated_low: float = 0.05
    # --- the rise above the panel's own reference ---
    #
    # A contamination verdict comes from the *rise* above a reference level,
    # never from the level itself. A panel whose clean floor is 0.34 is not
    # a third broken; a panel that rose 0.34 from its own earlier self has
    # changed. Only the second is evidence.
    #
    # Derived from clean panels alone, and written down before the damaged
    # results were consulted. On the eligible panels of the recorded
    # v0.6.0-gateA3 run, an undamaged key gave rises of -0.02, -0.00, -0.00,
    # -0.01, +0.00, +0.01, +0.04 and +0.04: a band 0.06 wide, largest value
    # +0.04. (parity's +0.06 is not counted - 17 entities, it fails the
    # eligibility rule and can never be judged this way.)
    #
    # The threshold is the largest clean rise plus the width of that band:
    # 0.04 + 0.06 = 0.10. The margin is the band rather than a fraction of it
    # because one recorded run is one draw of this noise, and a threshold set
    # at the largest value seen would be crossed by about half of a second
    # run's largest value. A margin the width of the observed spread puts the
    # line clear of the noise instead of on its edge.
    #
    # One line for every panel. It is not varied by shape. Retail reads about
    # half of the damage actually present and is therefore less sensitive at
    # this line; that is published as a measured limit of the method, not
    # patched over with a panel-specific number.
    contamination_rise_warn: float = 0.10
    # Where the flagged entities sit between a stranger's persistence (0) and
    # the rest of the panel's (1). Below this line they are strangers and the
    # estimate drives the verdict; above it they are restless and it does not.
    # At 0 the estimate never drives a verdict at all. This was the decisive
    # axis: unsafe acceptance 0.705 at 0, 0.597 at 0.25, 0.471 at 0.5, with no
    # false rejection at any of them, so the calibration chose 0.5. The cost is
    # named: a synthetic panel with half its entities at rho 0.3 sits at 0.33
    # on a correct key and is now read as strangers; the calibration split holds
    # no such panel to penalise that, and human review is its remedy.
    stranger_persistence_margin: float = 0.5
    # Above this the panel has no continuity anywhere, so the measure carries no
    # information about the key. When the real and shuffled distributions
    # coincide the share is 0.75 by construction, being one minus the quartile
    # the reference is taken at, and a correctly keyed panel of noise sits
    # there just as a fully scrambled key does. Such a panel is `inconclusive`.
    # Calibrated with the two above; 0.70 left fewer cases inconclusive at the
    # same unsafe acceptance.
    no_continuity_share: float = 0.70
    minimum_entities: int = 20
    minimum_periods_per_entity: int = 2
    minimum_steps: int = 20
    # The measurement's budget, in entity-period cells. A panel is big in two
    # independent ways and capping only entities leaves half the shapes
    # unhandled: 370 electricity meters read every quarter hour for four years
    # is 13 million rows under any entity cap. Spent on entities first, then on
    # whatever periods remain, and the report says what was used.
    sample_cells: int = 200_000
    sample_entities: int = 5_000
    # Periods kept per entity however tight the budget: fewer than this cannot
    # say whether one entity is steady.
    sample_minimum_periods: int = 30
    # The single-ID break scan (paneldx/breaks.py). When on, IDs whose history
    # looks like a different entity from one date on turn a `pass`, an
    # `inconclusive` or a warn that names no damage into
    # `warn / entity_break_suspected`. Never `fail`. Off: the preregistered rule
    # in validation/results/experiments/break_detector/ turns it on only if a
    # random switch is found at least half the time, and it was found 3.6%.
    break_scan: bool = False
    # IDs are flagged at this Benjamini-Hochberg q-value.
    break_alpha: float = 0.01
    # What the scan covers inside validate_key: the measurement's own budget,
    # whole IDs and blocks of periods (paneldx.sampling). A full scan of
    # 50,000 IDs x 20 periods took 102 s and 0.8 GB; the report says how many
    # IDs were scanned whenever it sampled.
    break_sample_cells: int = 200_000
    break_sample_entities: int = 5_000


@dataclass(frozen=True)
class TrapPolicy:
    counter_decrease_rate: float = 0.05
    minimum_steps: int = 20
    deterministic_r2: float = 0.99
    reconstructible_r2: float = 0.90
    rows_per_feature: int = 4
    strong_persistence_r2: float = 0.95
    moderate_persistence_r2: float = 0.70
    minimum_pairs: int = 20
    # Non-linear reconstruction (`nonlinear_leakage`, the `ml` extra). Held-out
    # R² of gradient-boosted trees on the target's rank scale, whole entities
    # held out. All three set by the rule written into
    # validation/harness/nonlinear_leakage_dev.py before it ran, re-run on the
    # corrected screen (results in
    # validation/results/development/nonlinear_leakage_split_first; 0.945 before
    # the held-out rows were kept out of the target's scale): the fail line is the
    # highest at which every planted leak form is caught in 95% of seeds while
    # a target with 95% shared signal reaches it in at most 5%; the warning
    # line the lowest that a target with 90% shared signal reaches in at most
    # 5% of seeds.
    nonlinear_deterministic_r2: float = 0.95
    nonlinear_reconstructible_r2: float = 0.86
    # The smallest benchmark size at which the fail rule holds. Below it a
    # product of two columns scored as low as 0.70 and a three-way interaction
    # 0.72, inside the range of strong legitimate relationships.
    nonlinear_minimum_rows: int = 5_000
    # Entities in each half of the split.
    nonlinear_minimum_entities: int = 50
    # Rows fitted at most; larger panels are subsampled by entity.
    nonlinear_sample_rows: int = 100_000


DEFAULT_KEY_POLICY = KeyValidationPolicy()
DEFAULT_TRAP_POLICY = TrapPolicy()
