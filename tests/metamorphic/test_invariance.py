"""Metamorphic tests: transformations that must not change the answer.

The question paneldx asks - does this key link the same entity across periods? -
is a question about which rows belong together. It does not depend on the order
the rows are stored in, what the columns are called or in what order they sit,
which arbitrary labels the entities carry, the units a measurement is recorded
in, or where the period count starts. So each test here transforms a panel in
one of those ways and asks for the *same* verdict as the untransformed panel.

No expected value below is read off the implementation. The oracle is always
the tool's own answer on the untransformed panel, or, for planted damage, an
ordering that follows from what the verdicts mean (`direction` below). Each
relation runs on several panels - the shared factory, the small synthetic
panels the unit and regression tests already use, and planted corruptions from
the validation harness - so that every status the key check can return is
exercised, not only `pass`.

Cases that fail a relation and are a genuine defect are kept, marked
`xfail(strict=True)` with the reason, so they report again the moment they
change.
"""

from __future__ import annotations

import functools
from collections.abc import Callable
from typing import Any

import numpy as np
import pandas as pd
import pytest

from paneldx import detect_breaks, discover_keys, target_leakage, validate_key
from paneldx.keys import KeyReport
from paneldx.status import CHECKED_AGAINST, FAIL, INCONCLUSIVE, PASS, WARN
from paneldx.verify import DAMAGE_REASONS
from tests.factories import make_panel
from tests.regression.test_raw_file_false_positive import panel_with_identifier_columns
from tests.unit.test_break_procedures import panel as break_panel
from tests.unit.test_entity_continuity import panel as persistence_panel
from validation.harness import corruptions as C

KEY, TIME = "uid", "period"
Frame = tuple[pd.DataFrame, str, str]  # (panel, key column, time column)


# --- panels ------------------------------------------------------------------


def _corrupt(df: pd.DataFrame, name: str, level: float) -> tuple[pd.DataFrame, str]:
    done = C.CORRUPTIONS[name](df, [KEY], TIME, level, C.rng_for("metamorphic", name, level, 0))
    return done.df, done.key[0]


def _clean_factory() -> pd.DataFrame:
    frame: pd.DataFrame = make_panel(n_entities=120, n_periods=4, seed=1)
    return frame


def _clean_persistence() -> pd.DataFrame:
    # Nothing constant and nothing only rising: support comes from persistence.
    frame: pd.DataFrame = persistence_panel(n=150, t=6, seed=2)
    return frame


def _clean_identifiers() -> pd.DataFrame:
    # Carries a row index, an account number and an age: the columns that
    # reproduce a correct key's order and must not be read as a row numbering.
    frame: pd.DataFrame = panel_with_identifier_columns(n=60, t=5, seed=0)
    return frame


BUILDERS: dict[str, Callable[[], tuple[pd.DataFrame, str]]] = {
    # Correct keys.
    "factory": lambda: (_clean_factory(), KEY),
    "persistence": lambda: (_clean_persistence(), KEY),
    "identifier_columns": lambda: (_clean_identifiers(), KEY),
    # Planted damage, one panel per kind of verdict it leads to.
    "partial_30": lambda: _corrupt(_clean_factory(), "partial_corruption", 0.3),
    "shuffled": lambda: _corrupt(_clean_factory(), "within_period_shuffle", 1.0),
    "late_12": lambda: _corrupt(_clean_persistence(), "late_window_damage", 0.12),
    "late_30": lambda: _corrupt(_clean_persistence(), "late_window_damage", 0.3),
    "positional": lambda: _corrupt(_clean_factory(), "positional_rekey", 1.0),
    "duplicated": lambda: _corrupt(_clean_factory(), "duplicate_entity_periods", 0.1),
}
CORRECT_KEYS = ("factory", "persistence", "identifier_columns")
ALL_PANELS = tuple(BUILDERS)


def spread(names: tuple[str, ...] | list[str], per_panel: int) -> list[tuple[str, int]]:
    """(panel, seed) cases with a different seed for every case.

    Each relation then runs under as many distinct random transformations as it
    has cases, rather than the same few seeds repeated on every panel.
    """
    return [(name, i * per_panel + j) for i, name in enumerate(names) for j in range(per_panel)]


@functools.cache
def _panel(name: str) -> tuple[pd.DataFrame, str]:
    return BUILDERS[name]()


def panel(name: str) -> Frame:
    """A fresh copy, so no transformation can leak into the cached original."""
    df, key = _panel(name)
    return df.copy(), key, TIME


Verdict = tuple[str, str, str]


def verdict(report: KeyReport) -> Verdict:
    return report.status, report.reason, report.verification.outcome


@functools.cache
def baseline(name: str) -> Verdict:
    df, key, time = panel(name)
    return verdict(validate_key(df, key, time))


def check(frame: Frame) -> Verdict:
    df, key, time = frame
    return verdict(validate_key(df, key, time))


def measures(df: pd.DataFrame, key: str, time: str) -> list[str]:
    return [c for c in df.columns if c not in (key, time) and pd.api.types.is_numeric_dtype(df[c])]


# --- transformations ------------------------------------------------------------


def shuffle_rows(frame: Frame, seed: int) -> Frame:
    df, key, time = frame
    return df.sample(frac=1.0, random_state=seed).reset_index(drop=True), key, time


def rename_columns(frame: Frame, seed: int) -> Frame:
    """Every column, key and period included, to a new name in a random order.

    The new names sort differently from the old ones, so a result that leaned
    on alphabetical order of names would show up here.
    """
    df, key, time = frame
    order = np.random.default_rng(seed).permutation(len(df.columns))
    names = {c: f"field {j:02d}" for c, j in zip(df.columns, order, strict=True)}
    return df.rename(columns=names), names[key], names[time]


def permute_columns(frame: Frame, seed: int) -> Frame:
    df, key, time = frame
    order = np.random.default_rng(seed).permutation(len(df.columns))
    return df[[df.columns[j] for j in order]], key, time


def relabel(frame: Frame, seed: int, kind: str) -> Frame:
    """A random bijection of the entity labels, to integers or to strings."""
    df, key, time = frame
    rng = np.random.default_rng(seed)
    ids = pd.unique(df[key].dropna())
    if kind == "int":
        new = rng.choice(10_000_000, size=len(ids), replace=False)
    else:
        new = np.array([f"ID-{v:07x}" for v in rng.choice(2**28, size=len(ids), replace=False)])
    mapping = dict(zip(ids, new, strict=True))
    out = df.copy()
    out[key] = out[key].map(mapping)
    return out, key, time


def rescale(frame: Frame, seed: int) -> Frame:
    """Every numeric measure times its own positive constant, 1e-3 to 1e3."""
    df, key, time = frame
    rng = np.random.default_rng(seed)
    out = df.copy()
    for column in measures(df, key, time):
        out[column] = out[column] * float(10 ** rng.uniform(-3, 3))
    return out, key, time


def shift(frame: Frame, seed: int) -> Frame:
    """Every numeric measure plus its own positive constant, 1 to 1e4.

    Positive, so a non-negative column stays non-negative; a shift that takes a
    counter below zero is a separate, documented case (see the xfail below).
    """
    df, key, time = frame
    rng = np.random.default_rng(seed)
    out = df.copy()
    for column in measures(df, key, time):
        out[column] = out[column] + float(10 ** rng.uniform(0, 4))
    return out, key, time


def shift_periods(frame: Frame, offset: int) -> Frame:
    df, key, time = frame
    out = df.copy()
    out[time] = out[time] + offset
    return out, key, time


# --- the panel set is not vacuous ---------------------------------------------------


def test_the_panels_cover_every_status():
    """An invariance shown only on `pass` panels would say little; these span all four."""
    statuses = {baseline(name)[0] for name in ALL_PANELS}

    assert statuses == {PASS, WARN, FAIL, INCONCLUSIVE}


# --- 1. row order -------------------------------------------------------------


@pytest.mark.parametrize(("name", "seed"), spread(ALL_PANELS, 2))
def test_row_order_does_not_change_the_verdict(name, seed):
    assert check(shuffle_rows(panel(name), seed)) == baseline(name)


@pytest.mark.parametrize("seed", range(100, 103))
@pytest.mark.parametrize("name", ["factory", "late_12"])
def test_row_order_does_not_change_the_verdict_more_seeds(name, seed):
    """More seeds on a pass and on the measured-damage panel, whose verdict rests
    on a bootstrapped rise and so is the one most exposed to row order."""
    assert check(shuffle_rows(panel(name), seed)) == baseline(name)


def _site_panel() -> pd.DataFrame:
    """Two keys that both identify the entity: `uid` and (`site`, `local`)."""
    df = _clean_factory()
    df["site"] = df[KEY] % 6
    df["local"] = df[KEY] // 6
    return df


def ranking(reports: list[KeyReport], names: dict[str, str] | None = None) -> list:
    back = {new: old for old, new in (names or {}).items()}
    return [
        (frozenset(back.get(c, c) for c in r.key), r.status, r.reason, r.n_entities)
        for r in reports
    ]


@functools.cache
def _site_ranking() -> list:
    return ranking(discover_keys(_site_panel(), TIME, top_k=10))


def test_the_ranking_panel_has_more_than_one_key():
    assert len(_site_ranking()) >= 2


@pytest.mark.parametrize("seed", range(3))
def test_row_order_does_not_change_the_key_ranking(seed):
    df = _site_panel().sample(frac=1.0, random_state=seed).reset_index(drop=True)

    assert ranking(discover_keys(df, TIME, top_k=10)) == _site_ranking()


# --- 2. column names ---------------------------------------------------------------


@pytest.mark.parametrize(("name", "seed"), spread(ALL_PANELS, 1))
def test_renaming_every_column_does_not_change_the_verdict(name, seed):
    assert check(rename_columns(panel(name), seed)) == baseline(name)


@pytest.mark.parametrize("seed", range(2))
def test_renaming_every_column_does_not_change_the_key_ranking(seed):
    df = _site_panel()
    order = np.random.default_rng(seed).permutation(len(df.columns))
    names = {c: f"field {j:02d}" for c, j in zip(df.columns, order, strict=True)}
    found = discover_keys(df.rename(columns=names), names[TIME], top_k=10)

    assert ranking(found, names) == _site_ranking()


# --- 3. column order -----------------------------------------------------------------


@pytest.mark.parametrize(("name", "seed"), spread(ALL_PANELS, 1))
def test_column_order_does_not_change_the_verdict(name, seed):
    assert check(permute_columns(panel(name), seed)) == baseline(name)


@pytest.mark.parametrize("seed", range(3))
def test_column_order_does_not_change_the_key_ranking(seed):
    df = _site_panel()
    order = np.random.default_rng(seed).permutation(len(df.columns))

    assert ranking(discover_keys(df[df.columns[order]], TIME, top_k=10)) == _site_ranking()


# --- 4. entity labels --------------------------------------------------------------
#
# Relabelling keeps the partition of rows into entities, so for a correct key it
# cannot change the verdict. In particular it must never fire the positional
# fingerprint: a random relabel does not reproduce any column's order.


@pytest.mark.parametrize("kind", ["int", "str"])
@pytest.mark.parametrize(("name", "seed"), spread(CORRECT_KEYS, 2))
def test_relabelling_a_correct_key_does_not_change_the_verdict(name, kind, seed):
    df, key, time = relabel(panel(name), seed, kind)
    report = validate_key(df, key, time)

    assert report.fingerprint is None
    assert verdict(report) == baseline(name)


@pytest.mark.parametrize(
    ("name", "seed"), spread(["partial_30", "shuffled", "late_12", "late_30", "duplicated"], 1)
)
def test_relabelling_a_damaged_key_does_not_change_the_verdict(name, seed):
    """The damage is in the partition, which a relabel keeps, so the finding stays."""
    assert check(relabel(panel(name), seed, kind="str")) == baseline(name)


# Was a strict xfail: the only check that caught a positional rekey read the
# label values (does the key reproduce a column's order?), so the same rows
# mapped through a random bijection came back pass/supported. Fixed in 0.7.0 by
# the label-free rank lock (paneldx/rank_lock.py,
# validation/results/experiments/rank_lock/): every ID keeps its within-period
# rank of the sort column, whatever it is called.
#
# The relation now holds at the level of "flagged", not of the exact verdict.
# A rank lock alone is suspicion (warn / positional_key_suspected): a correct
# key whose entities never cross on a column keeps every rank too, and failing
# it rejected correct keys (pre-release review, 0.7.0). The label order still
# fails, because the labels themselves reproduce the order.
FLAGGED = {("fail", "contradicted"), ("warn", "damage_suspected")}


def stopped(v: Verdict) -> tuple[str, str]:
    """(status, verification outcome): what a positional key must still read."""
    return v[0], v[2]


@pytest.mark.parametrize("kind", ["int", "str"])
def test_relabelling_a_positional_key_keeps_it_flagged(kind):
    assert stopped(baseline("positional")) == ("warn", "damage_suspected")  # 0.7.1
    assert stopped(check(relabel(panel("positional"), seed=0, kind=kind))) in FLAGGED


@pytest.mark.parametrize("seed", range(1, 4))
def test_relabelling_a_positional_key_is_caught_without_the_labels(seed):
    """More bijections, and the report says which evidence caught it."""
    df, key, time = relabel(panel("positional"), seed=seed, kind="str")
    report = validate_key(df, key, time)

    assert stopped(verdict(report)) in FLAGGED
    assert report.fingerprint.evidence == "rank_lock"


# --- 5. units -------------------------------------------------------------------------


@pytest.mark.parametrize(("name", "seed"), spread([*CORRECT_KEYS, "late_30"], 2))
def test_rescaling_measures_does_not_change_the_verdict(name, seed):
    assert check(rescale(panel(name), seed)) == baseline(name)


@pytest.mark.parametrize(("name", "seed"), spread([*CORRECT_KEYS, "late_30"], 2))
def test_shifting_measures_does_not_change_the_verdict(name, seed):
    assert check(shift(panel(name), seed)) == baseline(name)


# Was a strict xfail: identifier_like used an absolute tolerance. Fixed in 0.7.0.
def test_rescaling_a_row_index_does_not_change_the_verdict():
    df, key, time = panel("identifier_columns")
    df["rownames"] = df["rownames"] * (1e7 / 7)

    assert check((df, key, time)) == baseline("identifier_columns")


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Documented design, recorded so it is visible: counter discovery requires a "
        "non-negative column (paneldx.keys._monotonicity_rates, traps._score_counter). "
        "Shifting the counters below zero removes the only corroboration on a panel "
        "without invariant columns, and pass/supported becomes warn/persistence_only."
    ),
)
def test_shifting_a_counter_below_zero_does_not_change_the_verdict():
    df = _clean_factory().drop(columns=["birth_year", "region"])
    clean = check((df, KEY, TIME))
    moved = df.assign(total_visits=df["total_visits"] - 1e7, total_spend=df["total_spend"] - 1e7)

    assert check((moved, KEY, TIME)) == clean


# --- 6. period encoding -----------------------------------------------------------------


@pytest.mark.parametrize(("name", "seed"), spread(ALL_PANELS, 1))
def test_shifting_the_period_numbers_does_not_change_the_verdict(name, seed):
    """+2000 (years), a negative start, and a large offset, in turn across panels."""
    offset = (2000, -37, 1_000_000)[seed % 3]
    assert check(shift_periods(panel(name), offset)) == baseline(name)


# --- 7. direction: planted damage is never an improvement --------------------------------
#
# Verdicts are not totally ordered, so only the unambiguous comparisons are made.
# From what each verdict claims (paneldx/status.py, paneldx/verify.py):
#
#   3  pass                         - supported and corroborated
#   2  warn, reason not damage      - held up, nothing corroborated it
#                                     (persistence_only, weak_support)
#   1  inconclusive, or warn naming - incomparable with each other: one could not
#      damage (verify.DAMAGE_REASONS) decide, the other suspects damage
#   0  fail                         - contradicted
#
# A mislinked panel must not stand higher than the same panel correctly linked,
# and must not be `checked_against` an independent source unless the clean one is.


def standing(status: str, reason: str) -> int:
    if status == PASS:
        return 3
    if status == WARN and reason not in DAMAGE_REASONS:
        return 2
    if status == FAIL:
        return 0
    return 1


def swap_mid_panel(df: pd.DataFrame, share: float, seed: int) -> pd.DataFrame:
    """From the middle period on, pairs of entities exchange labels.

    Every period still holds each label once, so nothing structural gives the
    swap away: only the histories are wrong.
    """
    rng = np.random.default_rng(seed)
    ids = np.asarray(pd.unique(df[KEY]))
    pairs = max(1, round(share * len(ids) / 2))
    chosen = rng.choice(ids, size=2 * pairs, replace=False)
    swap = dict(zip(chosen[::2], chosen[1::2], strict=True))
    swap |= {b: a for a, b in swap.items()}
    periods = np.sort(np.asarray(pd.unique(df[TIME])))
    late = df[TIME] >= periods[len(periods) // 2]
    out = df.copy()
    out.loc[late, KEY] = out.loc[late, KEY].map(lambda v: swap.get(v, v))
    return out


def assert_not_better(clean: Verdict, damaged: Verdict) -> None:
    assert standing(*damaged[:2]) <= standing(*clean[:2]), (clean, damaged)
    if clean[2] != CHECKED_AGAINST:
        assert damaged[2] != CHECKED_AGAINST, (clean, damaged)


@pytest.mark.parametrize("seed", range(3))
@pytest.mark.parametrize("share", [0.1, 0.5])
@pytest.mark.parametrize("name", ["factory", "persistence"])
def test_swapping_ids_mid_panel_is_never_an_improvement(name, share, seed):
    df, key, time = panel(name)
    swapped = swap_mid_panel(df, share, seed)
    assert not swapped[KEY].equals(df[KEY])

    assert_not_better(baseline(name), check((swapped, key, time)))


CORRUPTIONS = [
    ("partial_corruption", 0.1),
    ("within_period_shuffle", 1.0),
    ("late_window_damage", 0.3),
    ("positional_rekey", 1.0),
    ("entity_merge", 0.1),
    ("duplicate_entity_periods", 0.1),
]


@pytest.mark.parametrize(("corruption", "level"), CORRUPTIONS)
@pytest.mark.parametrize("name", ["factory", "persistence"])
def test_planted_corruption_is_never_an_improvement(name, corruption, level):
    df, _, time = panel(name)
    damaged, key = _corrupt(df, corruption, level)

    assert_not_better(baseline(name), check((damaged, key, time)))


# --- 8. leakage -------------------------------------------------------------------------


@functools.cache
def _leakage_panel() -> pd.DataFrame:
    """Three targets: one rebuilt exactly, one partly, one not at all."""
    df = _clean_factory()
    rng = np.random.default_rng(7)
    df["leaky"] = 3 * df["total_visits"] - 2 * df["total_spend"] + rng.normal(0, 1, len(df))
    df["partial"] = df["birth_year"] + rng.normal(0, 8, len(df))
    return df


LEAKAGE_FEATURES = ["birth_year", "region", "total_visits", "total_spend", "rating"]


@pytest.mark.parametrize("seed", range(5))
@pytest.mark.parametrize("target", ["leaky", "partial", "rating"])
def test_leakage_r2_is_invariant_to_a_positive_affine_target(target, seed):
    df = _leakage_panel()
    features = [f for f in LEAKAGE_FEATURES if f != target]
    before = target_leakage(df, target, features)
    rng = np.random.default_rng(seed)
    scale, offset = float(10 ** rng.uniform(-3, 3)), float(rng.uniform(-1e4, 1e4))
    after = target_leakage(df.assign(**{target: df[target] * scale + offset}), target, features)

    assert np.isfinite(before.r2)
    assert after.r2 == pytest.approx(before.r2, rel=1e-9, abs=1e-9)
    assert after.status == before.status


@pytest.mark.parametrize("seed", range(5))
@pytest.mark.parametrize("target", ["leaky", "partial", "rating"])
def test_leakage_r2_is_invariant_to_feature_order(target, seed):
    df = _leakage_panel()
    features = [f for f in LEAKAGE_FEATURES if f != target]
    before = target_leakage(df, target, features)
    order = list(np.random.default_rng(seed).permutation(features))
    # Both routes: an explicit list in another order, and the frame's own columns
    # in another order with the features left to be inferred.
    named = target_leakage(df, target, order)
    inferred_before = target_leakage(df[[target, *features]], target)
    inferred_after = target_leakage(df[[*order[::-1], target]], target)

    assert named.r2 == pytest.approx(before.r2, rel=1e-9, abs=1e-12)
    assert named.status == before.status
    assert inferred_after.r2 == pytest.approx(inferred_before.r2, rel=1e-9, abs=1e-12)
    assert inferred_after.status == inferred_before.status


def test_the_leakage_targets_span_more_than_one_status():
    df = _leakage_panel()
    statuses = {
        target_leakage(df, t, [f for f in LEAKAGE_FEATURES if f != t]).status
        for t in ("leaky", "partial", "rating")
    }

    assert len(statuses) >= 2


# --- the break scan -------------------------------------------------------------------------
#
# The single-ID break scan names IDs and dates. The same relations apply: the
# flagged (ID, date) pairs, read back in the original labels and periods, must
# not move.

BREAK_SEEDS = range(4)


@functools.cache
def _broken(seed: int) -> pd.DataFrame:
    rng = C.rng_for("metamorphic", "single_id_break", 3, seed)
    clean = break_panel(n_entities=40, n_periods=14, seed=seed)
    return C.BREAK_PROCEDURES["single_id_break"](clean, [KEY], TIME, 3, rng, kind="switch").df


def flagged(df: pd.DataFrame, key: str = KEY, time: str = TIME) -> list[tuple[str, Any]]:
    scan = detect_breaks(df, key, time)
    assert scan.measured
    return sorted((item.entity, item.period) for item in scan.flagged)


@functools.cache
def _break_baseline(seed: int) -> list[tuple[str, Any]]:
    return flagged(_broken(seed))


def test_the_break_scan_flags_something_on_these_panels():
    assert any(_break_baseline(seed) for seed in BREAK_SEEDS)


@pytest.mark.parametrize("seed", BREAK_SEEDS)
def test_break_scan_is_invariant_to_row_order(seed):
    df = _broken(seed).sample(frac=1.0, random_state=seed).reset_index(drop=True)

    assert flagged(df) == _break_baseline(seed)


@pytest.mark.parametrize("seed", BREAK_SEEDS)
def test_break_scan_is_invariant_to_relabelling(seed):
    df, key, time = relabel((_broken(seed), KEY, TIME), seed, "str")
    back = dict(zip(df[key].to_numpy(), _broken(seed)[KEY].astype(str).to_numpy(), strict=True))

    assert sorted((back[e], p) for e, p in flagged(df, key, time)) == _break_baseline(seed)


@pytest.mark.parametrize("seed", BREAK_SEEDS)
def test_break_scan_is_invariant_to_names_order_and_period_numbers(seed):
    df, key, time = permute_columns(rename_columns((_broken(seed), KEY, TIME), seed), seed)
    df, key, time = shift_periods((df, key, time), 2000)

    assert [(e, p - 2000) for e, p in flagged(df, key, time)] == _break_baseline(seed)


@pytest.mark.parametrize("seed", BREAK_SEEDS)
def test_break_scan_is_invariant_to_units(seed):
    df, key, time = rescale((_broken(seed), KEY, TIME), seed)

    assert flagged(df, key, time) == _break_baseline(seed)
