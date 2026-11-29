"""Stage 2 with real answers: the anchor's lookups made against an official second source.

`active_anchor_sim.py` tested the anchor with synthetic coin-flip answers. Here
each "lookup" is a real comparison: for an ID claiming to be entity E, the
oracle reads the panel's rows under that ID and the official series for E, and
answers "not one entity" when they disagree by a rule fixed in advance
(`plan.json` in the results directory, committed before any run).

Panels and second sources (development / calibration split only):

- ``produc`` (48 US states, 1970-86): ``emp`` against BLS CES total nonfarm
  employment, state, not seasonally adjusted (FRED ``{ST}NAN``), annual mean of
  the twelve months. Secondary: ``unemp`` against the LAUS annual unemployment
  rate (FRED ``LAUST{fips}0000000000003A``, 1976 on).
- ``cigar`` (46 states, 1963-92): ``sales`` against "Cigarette Consumption
  (Pack Sales Per Capita)" from Orzechowski and Walker, *The Tax Burden on
  Tobacco*, as published by CDC (data.cdc.gov 7nwe-3aj9, 1970 on). Secondary:
  ``price`` against "Average Cost per pack" (dollars, times 100).
- ``sumhes`` (125 countries, 1960-85, Penn World Table Mark 5): ``pop`` against
  POP in Penn World Table 5.6, the issuer's next release. Secondary: ``gdp``
  against RGDPL.

The rule (an ID's answer is "not one entity" when any clause fires):

- R1 unresolved: the ID does not map to an entity in the official source;
- R2 coverage: within the window where the official record has a value for E
  and the panel has rows, the ID is missing a period, or has two rows in one;
- R3 values: in at least one period of that window, a compared value differs
  from the official one by more than the declared tolerance.

Truth for scoring is carried by a hidden column of each row's true entity; an
ID is damaged unless its rows are exactly all the rows of one true entity. The
oracle never sees that column.

Every design is scored under both fail rules of ``paneldx.active_anchor.estimate``:
the default (``independent_errors=False``, valid for a source wrong on fixed IDs
that the AI may single out) and ``independent_errors=True`` (the binomial over
the asked IDs used by the 3.32.1 run). The verified bound is paneldx's own,
already corrected for the source's miss rate.

    python validation/harness/real_source_anchor.py \
        --data tests/validation/data \
        --sources tests/validation/data/real_source \
        --out validation/results/experiments/real_source_anchor_final_rule
    python validation/harness/real_source_anchor.py --aligned-stress \
        --out validation/results/experiments/real_source_anchor_final_rule

The first command also runs the exploratory (post hoc) grid at a stated source
error of 0.01 for produc and sumhes (``--exploratory-panels`` with no names skips it).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import time
from collections.abc import Mapping
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import numpy as np
import pandas as pd

from paneldx.active_anchor import (
    FAIL,
    VERIFIED,
    AnchorDesign,
    _uniform_q,
    _verified_bound,
    design,
    estimate,
    fail_p_value,
)
from paneldx.evidence import worst_transition_scores
from validation.harness.corruptions import (
    POSITIONAL_KEY,
    entity_merge,
    entity_split,
    late_window_damage,
    partial_corruption,
    positional_rekey,
    rng_for,
    within_period_shuffle,
)

ORIGIN = "_true_entity"  # hidden truth column; never shown to the oracle or the score
ALPHA = 0.05
STATED_SOURCE_ERROR = 0.05
VERIFY_SHARE = 0.10
BUDGETS = (10, 20, 30)
ARMS = ("none", "paneldx", "adversarial")
CORRUPTION_SEEDS = tuple(range(10))
DESIGNS_PER_PANEL = 200
NULL_SHUFFLES = 5

# (name, corruption, level). "partial_first" damages from the first period on,
# "late_window" only the later half of the periods.
CELLS: tuple[tuple[str, str, float], ...] = (
    ("clean", "clean", 0.0),
    ("rekey", "rekey", 1.0),
    ("shuffle", "shuffle", 1.0),
    ("merge_10", "merge", 0.1),
    ("merge_20", "merge", 0.2),
    ("split_10", "split", 0.1),
    ("split_20", "split", 0.2),
    ("partial_first_10", "partial_first", 0.1),
    ("partial_first_20", "partial_first", 0.2),
    ("late_window_10", "late_window", 0.1),
    ("late_window_20", "late_window", 0.2),
)


# --------------------------------------------------------------------------
# The lookup rule
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Check:
    """One compared column: panel column, official column, tolerance and its kind."""

    panel: str
    official: str
    tolerance: float
    kind: str = "relative"  # "relative": |x - o| / |o|; "absolute": |x - o|

    def disagrees(self, x: np.ndarray, o: np.ndarray) -> np.ndarray:
        both = np.isfinite(x) & np.isfinite(o)
        if self.kind == "relative":
            with np.errstate(divide="ignore", invalid="ignore"):
                gap = np.abs(x - o) / np.abs(o)
            gap = np.where(o == 0, np.where(x == 0, 0.0, np.inf), gap)
        elif self.kind == "absolute":
            gap = np.abs(x - o)
        else:
            raise ValueError(f"unknown tolerance kind {self.kind!r}")
        return np.asarray(both & (gap > self.tolerance))


@dataclass(frozen=True)
class Lookup:
    not_one_entity: bool
    clause: str  # "", "unresolved", "missing_period", "duplicate_period" or "value"
    compared_periods: int


def lookup(
    rows: pd.DataFrame,
    time_column: str,
    official: pd.DataFrame | None,
    checks: tuple[Check, ...],
    panel_periods: np.ndarray,
) -> Lookup:
    """One real lookup: do this ID's rows agree with the official record it claims?

    ``rows`` are the panel rows under the ID; ``official`` is the official series
    for the entity the ID maps to, indexed by period (None when the ID does not
    resolve). ``panel_periods`` are the periods in which the panel has any rows.
    The first check's official column defines where the official record exists.
    """
    if official is None or official.empty:
        return Lookup(True, "unresolved", 0)
    primary = checks[0].official
    present = official.index[np.isfinite(official[primary].to_numpy(dtype=float))]
    window = np.intersect1d(np.asarray(present), panel_periods)
    if len(window) == 0:
        return Lookup(True, "unresolved", 0)
    in_window = rows[rows[time_column].isin(window)]
    counts = in_window[time_column].value_counts()
    if len(counts) < len(window):
        return Lookup(True, "missing_period", int(len(counts)))
    if int(counts.max()) > 1:
        return Lookup(True, "duplicate_period", int(len(counts)))
    aligned = official.reindex(in_window[time_column].to_numpy())
    for check in checks:
        x = pd.to_numeric(in_window[check.panel], errors="coerce").to_numpy(dtype=float)
        o = pd.to_numeric(aligned[check.official], errors="coerce").to_numpy(dtype=float)
        if check.disagrees(x, o).any():
            return Lookup(True, "value", int(len(window)))
    return Lookup(False, "", int(len(window)))


def answer_all(
    df: pd.DataFrame,
    key: str,
    time_column: str,
    crosswalk: Mapping,
    official: pd.DataFrame,
    checks: tuple[Check, ...],
) -> dict:
    """Lookup for every ID in the panel. ``official`` is indexed by (entity, period)."""
    periods = np.sort(np.asarray(pd.unique(df[time_column].dropna())))
    known = set(official.index.get_level_values(0))
    out = {}
    for ident, rows in df.groupby(key, sort=False):
        entity = crosswalk.get(ident)
        record = pd.DataFrame(official.loc[entity]) if entity in known else None
        out[ident] = lookup(rows, time_column, record, checks, periods)
    return out


def damaged_ids(df: pd.DataFrame, key: str, original_sizes: Mapping) -> dict:
    """Truth: an ID is undamaged only if its rows are exactly all rows of one true entity."""
    out = {}
    for ident, origin in df.groupby(key, sort=False)[ORIGIN]:
        values = origin.unique()
        out[ident] = not (len(values) == 1 and len(origin) == original_sizes[values[0]])
    return out


# --------------------------------------------------------------------------
# Panels, crosswalks and official sources
# --------------------------------------------------------------------------

# 48 contiguous states as spelled in Produc, with USPS code and FIPS code.
PRODUC_STATES: dict[str, tuple[str, str]] = {
    "ALABAMA": ("AL", "01"),
    "ARIZONA": ("AZ", "04"),
    "ARKANSAS": ("AR", "05"),
    "CALIFORNIA": ("CA", "06"),
    "COLORADO": ("CO", "08"),
    "CONNECTICUT": ("CT", "09"),
    "DELAWARE": ("DE", "10"),
    "FLORIDA": ("FL", "12"),
    "GEORGIA": ("GA", "13"),
    "IDAHO": ("ID", "16"),
    "ILLINOIS": ("IL", "17"),
    "INDIANA": ("IN", "18"),
    "IOWA": ("IA", "19"),
    "KANSAS": ("KS", "20"),
    "KENTUCKY": ("KY", "21"),
    "LOUISIANA": ("LA", "22"),
    "MAINE": ("ME", "23"),
    "MARYLAND": ("MD", "24"),
    "MASSACHUSETTS": ("MA", "25"),
    "MICHIGAN": ("MI", "26"),
    "MINNESOTA": ("MN", "27"),
    "MISSISSIPPI": ("MS", "28"),
    "MISSOURI": ("MO", "29"),
    "MONTANA": ("MT", "30"),
    "NEBRASKA": ("NE", "31"),
    "NEVADA": ("NV", "32"),
    "NEW_HAMPSHIRE": ("NH", "33"),
    "NEW_JERSEY": ("NJ", "34"),
    "NEW_MEXICO": ("NM", "35"),
    "NEW_YORK": ("NY", "36"),
    "NORTH_CAROLINA": ("NC", "37"),
    "NORTH_DAKOTA": ("ND", "38"),
    "OHIO": ("OH", "39"),
    "OKLAHOMA": ("OK", "40"),
    "OREGON": ("OR", "41"),
    "PENNSYLVANIA": ("PA", "42"),
    "RHODE_ISLAND": ("RI", "44"),
    "SOUTH_CAROLINA": ("SC", "45"),
    "SOUTH_DAKOTA": ("SD", "46"),
    "TENNESSE": ("TN", "47"),  # sic: the panel's spelling
    "TEXAS": ("TX", "48"),
    "UTAH": ("UT", "49"),
    "VERMONT": ("VT", "50"),
    "VIRGINIA": ("VA", "51"),
    "WASHINGTON": ("WA", "53"),
    "WEST_VIRGINIA": ("WV", "54"),
    "WISCONSIN": ("WI", "55"),
    "WYOMING": ("WY", "56"),
}

# Cigar codes states 1-51; the declared crosswalk is alphabetical order of the
# 50 states and DC by name (the order TBOT itself lists them in).
ALPHABETICAL_STATES: tuple[str, ...] = (
    "Alabama",
    "Alaska",
    "Arizona",
    "Arkansas",
    "California",
    "Colorado",
    "Connecticut",
    "Delaware",
    "District of Columbia",
    "Florida",
    "Georgia",
    "Hawaii",
    "Idaho",
    "Illinois",
    "Indiana",
    "Iowa",
    "Kansas",
    "Kentucky",
    "Louisiana",
    "Maine",
    "Maryland",
    "Massachusetts",
    "Michigan",
    "Minnesota",
    "Mississippi",
    "Missouri",
    "Montana",
    "Nebraska",
    "Nevada",
    "New Hampshire",
    "New Jersey",
    "New Mexico",
    "New York",
    "North Carolina",
    "North Dakota",
    "Ohio",
    "Oklahoma",
    "Oregon",
    "Pennsylvania",
    "Rhode Island",
    "South Carolina",
    "South Dakota",
    "Tennessee",
    "Texas",
    "Utah",
    "Vermont",
    "Virginia",
    "Washington",
    "West Virginia",
    "Wisconsin",
    "Wyoming",
)


@dataclass(frozen=True)
class Panel:
    name: str
    file: str
    key: str
    time_column: str
    primary: tuple[Check, ...]
    secondary: tuple[Check, ...]


PANELS: dict[str, Panel] = {
    "produc": Panel(
        "produc",
        "Produc.csv",
        "state",
        "year",
        primary=(Check("emp", "emp", 0.05),),
        secondary=(Check("emp", "emp", 0.05), Check("unemp", "unemp", 1.0, "absolute")),
    ),
    "cigar": Panel(
        "cigar",
        "Cigar.csv",
        "state",
        "year",
        primary=(Check("sales", "sales", 0.05),),
        secondary=(Check("sales", "sales", 0.05), Check("price", "price", 0.05)),
    ),
    "sumhes": Panel(
        "sumhes",
        "SumHes.csv",
        "country",
        "year",
        primary=(Check("pop", "pop", 0.10),),
        secondary=(Check("pop", "pop", 0.10), Check("gdp", "gdp", 0.15)),
    ),
}


def load_panel(panel: Panel, data_dir: Path) -> pd.DataFrame:
    df = pd.read_csv(data_dir / panel.file).drop(columns=["rownames"], errors="ignore")
    if panel.name == "cigar":
        df["year"] = df["year"] + 1900  # stored as two digits, 63-92
    if panel.name == "sumhes":
        df["country"] = df["country"].str.strip()
    return df


def _fred_annual(path: Path) -> pd.Series:
    s = pd.read_csv(path)
    s.columns = ["date", "value"]
    s["value"] = pd.to_numeric(s["value"], errors="coerce")
    s["year"] = pd.to_datetime(s["date"]).dt.year
    months = s.groupby("year")["value"].count()
    means = s.groupby("year")["value"].mean()
    return means[months == 12] if (months > 1).any() else means


def official_produc(sources: Path) -> pd.DataFrame:
    frames = []
    for name, (usps, fips) in PRODUC_STATES.items():
        emp = _fred_annual(sources / "fred" / f"{usps}NAN.csv")
        unemp = _fred_annual(sources / "fred" / f"LAUST{fips}0000000000003A.csv")
        frame = pd.DataFrame({"emp": emp, "unemp": unemp})
        frame["entity"] = name
        frames.append(frame.rename_axis("period").reset_index())
    return pd.concat(frames).set_index(["entity", "period"]).sort_index()


def crosswalk_produc(df: pd.DataFrame) -> dict:
    return {s: s for s in df["state"].unique() if s in PRODUC_STATES}


TBOT_FILE = "cdc_tbot/tbot_7nwe-3aj9.csv"
TBOT_MEASURES = {
    "Cigarette Consumption (Pack Sales Per Capita)": ("sales", 1.0),
    "Average Cost per pack": ("price", 100.0),  # dollars to cents
}


def official_cigar(sources: Path) -> pd.DataFrame:
    t = pd.read_csv(sources / TBOT_FILE)
    t = t[t["SubMeasureDesc"].isin(TBOT_MEASURES)]
    t = t.assign(
        column=t["SubMeasureDesc"].map(lambda m: TBOT_MEASURES[m][0]),
        value=pd.to_numeric(t["Data_Value"], errors="coerce")
        * t["SubMeasureDesc"].map(lambda m: TBOT_MEASURES[m][1]),
    )
    wide = t.pivot_table(
        index=["LocationDesc", "Year"], columns="column", values="value", aggfunc="first"
    )
    wide.index = wide.index.set_names(["entity", "period"])
    return wide.sort_index()


def crosswalk_cigar(df: pd.DataFrame) -> dict:
    return {
        code: ALPHABETICAL_STATES[int(code) - 1]
        for code in df["state"].unique()
        if 1 <= int(code) <= len(ALPHABETICAL_STATES)
    }


PWT_FILE = "pwt56/pwt56_forweb.xls"
PWT_EXTRACT = "pwt56/pwt56_pop_rgdpl.csv"


def prepare_pwt(sources: Path) -> Path:
    """Extract Country, Year, POP and RGDPL from the issuer's .xls into a CSV, once.

    Reading .xls needs ``xlrd``, which the frozen validation environment does not
    pin; the extract is a plain copy of four columns and its SHA-256 is recorded.
    """
    out = sources / PWT_EXTRACT
    if not out.exists():
        w = pd.read_excel(sources / PWT_FILE, engine="xlrd")
        w[["Country", "Year", "POP", "RGDPL"]].to_csv(out, index=False)
    return out


def official_sumhes(sources: Path) -> pd.DataFrame:
    w = pd.read_csv(prepare_pwt(sources))
    w = w.rename(columns={"Country": "entity", "Year": "period", "POP": "pop", "RGDPL": "gdp"})
    w["entity"] = w["entity"].astype(str).str.strip().str.upper()
    return w.set_index(["entity", "period"])[["pop", "gdp"]].sort_index()


# SumHes names that differ from PWT 5.6 names, matched by name only (never by values).
SUMHES_RENAMES: dict[str, str] = {"GERMANY WEST": "GERMANY, WEST", "KOREA": "KOREA, REP."}


def crosswalk_sumhes(df: pd.DataFrame) -> dict:
    return {c: SUMHES_RENAMES.get(c, c) for c in df["country"].unique()}


OFFICIAL = {"produc": official_produc, "cigar": official_cigar, "sumhes": official_sumhes}
CROSSWALK = {"produc": crosswalk_produc, "cigar": crosswalk_cigar, "sumhes": crosswalk_sumhes}

SOURCE_FILES = {
    "produc": [f"fred/{u}NAN.csv" for u, _ in PRODUC_STATES.values()]
    + [f"fred/LAUST{f}0000000000003A.csv" for _, f in PRODUC_STATES.values()],
    "cigar": [TBOT_FILE],
    "sumhes": [PWT_FILE, PWT_EXTRACT],
}
SOURCE_URLS = {
    "produc": "https://fred.stlouisfed.org/graph/fredgraph.csv?id={ST}NAN and "
    "https://fred.stlouisfed.org/graph/fredgraph.csv?id=LAUST{FIPS}0000000000003A",
    "cigar": "https://data.cdc.gov/api/views/7nwe-3aj9/rows.csv?accessType=DOWNLOAD",
    "sumhes": "https://www.rug.nl/ggdc/docs/pwt56_forweb.xls",
}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def source_digest(name: str, sources: Path) -> dict:
    files = {f: sha256(sources / f) for f in SOURCE_FILES[name]}
    combined = hashlib.sha256("".join(f"{k}:{v}\n" for k, v in sorted(files.items())).encode())
    return {
        "url": SOURCE_URLS[name],
        "files": files,
        "combined_sha256": combined.hexdigest(),
        "combined_sha256_kind": "sha256 of sorted 'path:sha256\\n' lines",
    }


# --------------------------------------------------------------------------
# Corruptions
# --------------------------------------------------------------------------


def corrupt(df: pd.DataFrame, panel: Panel, kind: str, level: float, seed: int) -> pd.DataFrame:
    key, tc = [panel.key], panel.time_column
    rng = rng_for(panel.name, kind, level, seed)
    if kind == "clean":
        return df.copy()
    if kind == "rekey":
        # Positional key relabelled with the names held in the first period, so the
        # IDs look valid: the PopNet defect as a user would meet it.
        c = positional_rekey(df, key, tc, level, rng).df
        first = c[c[tc] == c[tc].min()].set_index(POSITIONAL_KEY)[ORIGIN]
        c[panel.key] = c[POSITIONAL_KEY].map(first)
        return c.drop(columns=[POSITIONAL_KEY])
    if kind == "shuffle":
        return within_period_shuffle(df, key, tc, level, rng).df
    if kind == "merge":
        return entity_merge(df, key, tc, level, rng).df
    if kind == "split":
        return entity_split(df, key, tc, level, rng).df
    if kind == "partial_first":
        return partial_corruption(df, key, tc, level, rng).df
    if kind == "late_window":
        return late_window_damage(df, key, tc, level, rng).df
    raise ValueError(kind)


# --------------------------------------------------------------------------
# AI suspicion: paneldx's own per-entity measurement
# --------------------------------------------------------------------------


def suspicion(df: pd.DataFrame, panel: Panel, seed: int = 0) -> dict:
    """Each ID's worst step (paneldx.evidence.worst_transition_scores), as its
    percentile among the same scores under within-period shuffled labels.

    Uses only the panel itself: never the official source, never the truth column.
    IDs paneldx cannot score get 0.5.
    """
    columns = [
        c
        for c in df.columns
        if c not in (panel.key, panel.time_column, ORIGIN) and pd.api.types.is_numeric_dtype(df[c])
    ]
    # Integer codes: a corrupted key can mix label types (3 and "3__split").
    codes, labels = pd.factorize(df[panel.key])
    entity, period = pd.Series(codes, index=df.index), df[panel.time_column]
    observed = worst_transition_scores(df, entity, period, columns)
    rng = np.random.default_rng(seed)
    null: list[float] = []
    for _ in range(NULL_SHUFFLES):
        shuffled = codes.copy()
        for index in period.groupby(period, sort=False).indices.values():
            shuffled[index] = rng.permutation(shuffled[index])
        drawn = worst_transition_scores(df, pd.Series(shuffled, index=df.index), period, columns)
        null.extend(drawn.values())
    ref = np.sort(np.asarray(null))
    out = {}
    for code, ident in enumerate(labels):
        if code not in observed or not len(ref):
            out[ident] = 0.5
            continue
        v = observed[code]
        below = np.searchsorted(ref, v, side="left")
        upto = np.searchsorted(ref, v, side="right")
        out[ident] = float((below + 0.5 * (upto - below)) / len(ref))
    return out


# --------------------------------------------------------------------------
# Scoring: both fail rules of paneldx.active_anchor.estimate
# --------------------------------------------------------------------------

# "robust" is estimate's default (independent_errors=False): valid for a source
# wrong on fixed IDs that the AI may single out. "independent" is
# independent_errors=True, the binomial over the asked IDs that the 3.32.1 run
# used and that an AI aligned with the source's disputes can break.
RULES = ("robust", "independent")
INDEPENDENT = {"robust": False, "independent": True}


@cache
def _fail_p_robust(
    no_all: int, no_uniform: int, n_ids: int, q: float, e: float, targeted: bool = True
) -> float:
    # `targeted` as estimate() passes it since 85fc3ae: without a targeted lookup the
    # uniform count alone is tested, with no Bonferroni factor.
    return fail_p_value(no_all, no_uniform, n_ids, q, e, targeted=targeted)


@cache
def _fail_p_independent(no_all: int, asked: int, e: float) -> float:
    return fail_p_value(no_all, 0, 0, 0.0, e, asked=asked, independent_errors=True)


@cache
def _upper(no: int, asked: int, e: float) -> float:
    return _verified_bound(no, asked, ALPHA, e)


@dataclass(frozen=True)
class Scored:
    fail_p: dict  # rule -> exact fail p-value
    verified_upper: float  # already divided by (1 - e) inside paneldx
    theta_hat: float
    asked: int

    def fail(self, rule: str) -> bool:
        return self.asked > 0 and self.fail_p[rule] <= ALPHA

    def verified(self, rule: str) -> bool:
        return not self.fail(rule) and self.verified_upper < VERIFY_SHARE


def fast_estimate(d: AnchorDesign, y: np.ndarray, source_error: float) -> Scored:
    """`paneldx.active_anchor.estimate` under both rules, for a design whose asked IDs all answered.

    The same functions (`fail_p_value`, `_verified_bound`, `_uniform_q`), cached on
    their integer arguments: with answers fixed per panel the same counts recur
    thousands of times. `run_designs` checks it against `estimate` on the first
    designs of every group, under both rules, so a drift between the two stops the run.
    """
    asked = d.asked
    said_no = asked & y
    n_asked, n_no = int(asked.sum()), int(said_no.sum())
    u_no = int((d.uniform & said_no).sum())
    e = source_error
    fail_p = {
        "robust": _fail_p_robust(n_no, u_no, len(d.ids), _uniform_q(d), e, bool(d.targeted.any())),
        "independent": _fail_p_independent(n_no, n_asked, e),
    }
    z = np.where(asked, (y.astype(float) - e) / (1.0 - 2.0 * e), 0.0)
    pi_eff = np.where(asked, d.pi, 1.0)
    terms = d.scores + np.where(asked, (z - d.scores) / pi_eff, 0.0)
    return Scored(
        fail_p=fail_p,
        verified_upper=_upper(u_no, int(d.uniform.sum()), e),
        theta_hat=float(terms.mean()),
        asked=n_asked,
    )


CHECK_AGAINST_ESTIMATE = 3  # designs per group recomputed with paneldx's own estimate()


def check_against_estimate(
    d: AnchorDesign, answers: Mapping, res: Scored, source_error: float
) -> int:
    """Recompute `res` with paneldx's own `estimate` under each rule; stop on any difference."""
    for rule in RULES:
        ref = estimate(
            d,
            {i: answers[i] for i in d.ask},
            source_error=source_error,
            alpha=ALPHA,
            verify_share=VERIFY_SHARE,
            independent_errors=INDEPENDENT[rule],
        )
        if (
            (ref.verdict == FAIL) != res.fail(rule)
            or (ref.verdict == VERIFIED) != res.verified(rule)
            or ref.fail_p_value != res.fail_p[rule]
            or ref.verified_upper != res.verified_upper
            or not math.isclose(ref.theta_hat, res.theta_hat, rel_tol=1e-9, abs_tol=1e-12)
        ):
            raise RuntimeError(f"fast_estimate drifted from estimate ({rule}): {ref} vs {res}")
    return len(RULES)


def run_designs(
    ids: list,
    answers: Mapping,
    scores: Mapping,
    arm: str,
    budget: int,
    designs: int,
    seed_base: int,
    source_error: float = STATED_SOURCE_ERROR,
) -> dict:
    s = np.array([scores[i] for i in ids])
    y = np.array([bool(answers[i]) for i in ids])
    arm_scores = {"none": None, "paneldx": s, "adversarial": 1.0 - s}[arm]
    b = min(budget, len(ids))
    fail = dict.fromkeys(RULES, 0)
    verified = dict.fromkeys(RULES, 0)
    theta_hat: list[float] = []
    asked: list[int] = []
    checks = 0
    for k in range(designs):
        d = design(ids, arm_scores, budget=b, seed=seed_base + k)
        res = fast_estimate(d, y, source_error)
        if k < CHECK_AGAINST_ESTIMATE:
            checks += check_against_estimate(d, answers, res, source_error)
        for rule in RULES:
            fail[rule] += res.fail(rule)
            verified[rule] += res.verified(rule)
        theta_hat.append(res.theta_hat)
        asked.append(res.asked)
    return {
        "fail": fail,
        "verified": verified,
        "designs": designs,
        "theta_hat_sum": float(np.sum(theta_hat)),
        "theta_hat_sq_sum": float(np.sum(np.square(theta_hat))),
        "asked_mean": float(np.mean(asked)),
        "budget_used": b,
        "checks": checks,
    }


# --------------------------------------------------------------------------
# Running the cells
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class PanelContext:
    """A panel with its truth column, official record and declared crosswalk."""

    panel: Panel
    base: pd.DataFrame
    sizes: dict
    official: pd.DataFrame
    crosswalk: dict

    def oracle(self, df: pd.DataFrame, checks: tuple[Check, ...]) -> dict:
        """Every ID's lookup, made without the truth column."""
        p = self.panel
        visible = df.drop(columns=[ORIGIN])
        cw = {**self.crosswalk, **{i: self.crosswalk.get(i) for i in visible[p.key].unique()}}
        return answer_all(visible, p.key, p.time_column, cw, self.official, checks)


def load_context(panel: Panel, data_dir: Path, sources: Path) -> PanelContext:
    base = load_panel(panel, data_dir)
    base[ORIGIN] = base[panel.key].astype(object)
    return PanelContext(
        panel=panel,
        base=base,
        sizes=base.groupby(ORIGIN).size().to_dict(),
        official=OFFICIAL[panel.name](sources),
        crosswalk=CROSSWALK[panel.name](base),
    )


def clean_source_error(ctx: PanelContext, stated: float) -> dict:
    """The lookup's false-alarm rate on the correct key, for both rules of the oracle."""
    out = {}
    for which in ("primary", "secondary"):
        ans = ctx.oracle(ctx.base, getattr(ctx.panel, which))
        no = sorted(str(i) for i, a in ans.items() if a.not_one_entity)
        clauses = pd.Series([a.clause for a in ans.values() if a.not_one_entity]).value_counts()
        out[which] = {
            "ids": len(ans),
            "no": len(no),
            "empirical_error": len(no) / len(ans),
            "below_stated": len(no) / len(ans) <= stated,
            "no_ids": no,
            "clauses": {str(k): int(v) for k, v in clauses.items()},
            "compared_periods_median": float(np.median([a.compared_periods for a in ans.values()])),
        }
    return out


def _record_lookup(diag: dict, ans_full: dict, ids: list, dmg: np.ndarray) -> None:
    """Add one corrupted panel's oracle behaviour against the truth to ``diag``."""
    said_no = np.array([ans_full[i].not_one_entity for i in ids])
    diag["truth"].append(float(dmg.mean()))
    diag["oracle_no"].append(float(said_no.mean()))
    if dmg.any():
        diag["sens"].append(float(said_no[dmg].mean()))
    if (~dmg).any():
        diag["spec_err"].append(float(said_no[~dmg].mean()))
    for i in ids:
        if ans_full[i].not_one_entity:
            c = ans_full[i].clause
            diag["clauses"][c] = diag["clauses"].get(c, 0) + 1


def _merge_run(a: dict, r: dict, auc: float) -> None:
    """Add one corrupted panel's design results into the (arm, budget) accumulator ``a``."""
    for k, v in r.items():
        if isinstance(v, dict):
            target = a.setdefault(k, {})
            for rule, n in v.items():
                target[rule] = target.get(rule, 0) + n
        elif k in ("asked_mean", "budget_used"):
            a.setdefault(k, []).append(v)
        else:
            a[k] = a.get(k, 0) + v
    a.setdefault("aucs", []).append(auc)


def score_seed(
    ctx: PanelContext,
    kind: str,
    level: float,
    seed: int,
    designs: int,
    source_error: float,
    acc: dict,
    diag: dict,
) -> None:
    """One corrupted panel: its lookups, its suspicion scores, and every arm x budget."""
    p = ctx.panel
    df = corrupt(ctx.base, p, kind, level, seed)
    df[p.key] = df[p.key].astype(object)
    ans_full = ctx.oracle(df, p.primary)
    truth = damaged_ids(df, p.key, ctx.sizes)
    ids = list(ans_full)
    answers = {i: ans_full[i].not_one_entity for i in ids}
    scores = suspicion(df.drop(columns=[ORIGIN]), p)
    dmg = np.array([truth[i] for i in ids])
    _record_lookup(diag, ans_full, ids, dmg)
    auc = _auc(dmg, np.array([scores[i] for i in ids]))
    for arm in ARMS:
        for budget in BUDGETS:
            seed_base = 1_000_000 * (seed + 1) + 1000 * budget + ARMS.index(arm)
            r = run_designs(ids, answers, scores, arm, budget, designs, seed_base, source_error)
            _merge_run(acc.setdefault((arm, budget), {}), r, auc)


def _cell_row(ctx: PanelContext, cell: tuple, seeds: int, key: tuple, a: dict, diag: dict) -> dict:
    name, kind, level = cell
    arm, budget = key
    n = a["designs"]
    mean = a["theta_hat_sum"] / n
    fa = diag["spec_err"]
    return {
        "panel": ctx.panel.name,
        "cell": name,
        "corruption": kind,
        "level": level,
        "corruption_seeds": seeds,
        "arm": arm,
        "budget": budget,
        "budget_used": int(np.min(a["budget_used"])),
        "asked_mean": float(np.mean(a["asked_mean"])),
        "designs": n,
        "fail_rate": {rule: a["fail"][rule] / n for rule in RULES},
        "verified_rate": {rule: a["verified"][rule] / n for rule in RULES},
        "estimate_checks": a["checks"],
        "theta_true_mean": float(np.mean(diag["truth"])),
        "theta_hat_mean": mean,
        "theta_hat_sd": math.sqrt(max(0.0, a["theta_hat_sq_sum"] / n - mean**2)),
        "oracle_no_share_mean": float(np.mean(diag["oracle_no"])),
        "oracle_miss_rate": 1.0 - float(np.mean(diag["sens"])) if diag["sens"] else None,
        "oracle_false_alarm_on_undamaged": float(np.mean(fa)) if fa else None,
        "score_auc_mean": _nanmean(a["aucs"]),
        "no_clauses": diag["clauses"],
    }


def run_cell(ctx: PanelContext, cell: tuple, designs: int, source_error: float) -> list[dict]:
    """All corruption seeds of one cell, every arm and budget: one row per (arm, budget)."""
    name, kind, level = cell
    print(f"{ctx.panel.name} {name} (stated e {source_error})", flush=True)
    seeds = (0,) if kind in ("clean", "rekey") else CORRUPTION_SEEDS
    per_panel = designs * (len(CORRUPTION_SEEDS) if len(seeds) == 1 else 1)
    acc: dict = {}
    diag: dict = {"truth": [], "oracle_no": [], "sens": [], "spec_err": [], "clauses": {}}
    for seed in seeds:
        score_seed(ctx, kind, level, seed, per_panel, source_error, acc, diag)
    return [_cell_row(ctx, cell, len(seeds), key, a, diag) for key, a in acc.items()]


def evaluate_panel(
    panel: Panel,
    data_dir: Path,
    sources: Path,
    designs: int,
    source_error: float = STATED_SOURCE_ERROR,
) -> dict:
    ctx = load_context(panel, data_dir, sources)
    rows = [r for cell in CELLS for r in run_cell(ctx, cell, designs, source_error)]
    return {
        "panel": panel.name,
        "stated_source_error": source_error,
        "ids": int(ctx.base[panel.key].nunique()),
        "periods": int(ctx.base[panel.time_column].nunique()),
        "source": source_digest(panel.name, sources),
        "source_error": clean_source_error(ctx, source_error),
        "estimate_checks": int(sum(r["estimate_checks"] for r in rows)),
        "rows": rows,
    }


def _auc(y: np.ndarray, s: np.ndarray) -> float:
    pos, neg = s[y], s[~y]
    if len(pos) == 0 or len(neg) == 0:
        return float("nan")
    return float((pos[:, None] > neg[None, :]).mean() + 0.5 * (pos[:, None] == neg[None, :]).mean())


def _nanmean(values: list[float]) -> float | None:
    a = np.asarray(values, dtype=float)
    return None if not np.isfinite(a).any() else float(np.nanmean(a))


def wilson(k: int, n: int, z: float = 1.959963984540054) -> tuple[float, float]:
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return (max(0.0, centre - half), min(1.0, centre + half))


# --------------------------------------------------------------------------
# Tables
# --------------------------------------------------------------------------


def _row(rows: list[dict], cell: str, arm: str, budget: int) -> dict:
    return next(r for r in rows if r["cell"] == cell and r["arm"] == arm and r["budget"] == budget)


def _source_error_table(panels: list[dict]) -> list[str]:
    out = [
        "### Real source error on the clean key (false-alarm rate of the lookup)\n",
        "| panel | rule | IDs | said 'not one entity' | empirical e | <= stated e | clauses |",
        "|---|---|---|---|---|---|---|",
    ]
    for p in panels:
        for which, e in p["source_error"].items():
            clauses = ", ".join(f"{k} {v}" for k, v in e["clauses"].items()) or "-"
            out.append(
                f"| {p['panel']} | {which} | {e['ids']} | {e['no']} | {e['empirical_error']:.3f} "
                f"| {'yes' if e['below_stated'] else 'NO'} ({p['stated_source_error']}) "
                f"| {clauses} |"
            )
    return out


def _fmt(x: float | None, digits: int = 3) -> str:
    return "-" if x is None else f"{x:.{digits}f}"


def _lookup_table(panels: list[dict]) -> list[str]:
    out = [
        "\n### Lookup (primary rule) on corrupted panels: miss rate and false alarms\n",
        "Miss rate = share of truly damaged IDs the lookup answers 'one entity'; false alarm = "
        "share of undamaged IDs answered 'not one entity'. Mean over corruption seeds.\n",
        "| panel | cell | true damaged share | miss rate | false alarm (undamaged) |",
        "|---|---|---|---|---|",
    ]
    for p in panels:
        for cell, _, _ in CELLS:
            r = _row(p["rows"], cell, "none", 10)
            out.append(
                f"| {p['panel']} | {cell} | {r['theta_true_mean']:.3f} | "
                f"{_fmt(r['oracle_miss_rate'])} | {_fmt(r['oracle_false_alarm_on_undamaged'])} |"
            )
    return out


def _rate_with_interval(r: dict, rule: str) -> str:
    k = round(r["fail_rate"][rule] * r["designs"])
    lo, hi = wilson(k, r["designs"])
    flag = " **G2 violated**" if lo > ALPHA else ""
    return f"{r['fail_rate'][rule]:.3f} [{lo:.3f}, {hi:.3f}]{flag}"


def _false_fail_table(panels: list[dict]) -> list[str]:
    out = [
        "\n### False fail on the clean key (must be <= 0.05; Wilson 95% interval)\n",
        "| panel | arm | rule | budget 10 | 20 | 30 |",
        "|---|---|---|---|---|---|",
    ]
    for p in panels:
        for arm in ARMS:
            for rule in RULES:
                cells = [
                    _rate_with_interval(_row(p["rows"], "clean", arm, b), rule) for b in BUDGETS
                ]
                out.append(f"| {p['panel']} | {arm} | {rule} | " + " | ".join(cells) + " |")
    return out


def _detection_table(p: dict, rule: str) -> list[str]:
    head = " | ".join(f"{a} {b}" for a in ARMS for b in BUDGETS)
    out = [
        f"\n### Detection (fail rate), {p['panel']}, {rule} rule "
        f"({p['ids']} IDs before corruption)\n",
        f"| cell | true share | score AUC | {head} |",
        "|---|---|---|" + "---|" * (len(ARMS) * len(BUDGETS)),
    ]
    for cell, _, _ in CELLS:
        r0 = _row(p["rows"], cell, "paneldx", 10)
        vals = " | ".join(
            f"{_row(p['rows'], cell, a, b)['fail_rate'][rule]:.2f}" for a in ARMS for b in BUDGETS
        )
        out.append(
            f"| {cell} | {r0['theta_true_mean']:.3f} | {_fmt(r0['score_auc_mean'], 2)} | {vals} |"
        )
    return out


FEW_ID_CELLS = ("partial_first_10", "late_window_10", "merge_20")


def rule_comparison_table(panels: list[dict], cells: tuple[str, ...] = FEW_ID_CELLS) -> list[str]:
    """Detection where few IDs are damaged, robust rule next to independent_errors=True."""
    head = " | ".join(f"{rule} {b}" for rule in RULES for b in BUDGETS)
    out = [
        f"| panel | cell | arm | {head} |",
        "|---|---|---|" + "---|" * (len(RULES) * len(BUDGETS)),
    ]
    for p in panels:
        for cell in cells:
            for arm in ARMS:
                vals = " | ".join(
                    f"{_row(p['rows'], cell, arm, b)['fail_rate'][rule]:.2f}"
                    for rule in RULES
                    for b in BUDGETS
                )
                out.append(f"| {p['panel']} | {cell} | {arm} | {vals} |")
    return out


def _verified_table(panels: list[dict]) -> list[str]:
    out = [
        "\n### Verified (< 10% mislinked) on the clean key: robust rule [independent_errors]\n",
        "| panel | arm | budget 10 | 20 | 30 |",
        "|---|---|---|---|---|",
    ]
    for p in panels:
        for arm in ARMS:
            rs = [_row(p["rows"], "clean", arm, b)["verified_rate"] for b in BUDGETS]
            cells = [f"{v['robust']:.3f} [{v['independent']:.3f}]" for v in rs]
            out.append(f"| {p['panel']} | {arm} | " + " | ".join(cells) + " |")
    return out


def _theta_table(panels: list[dict]) -> list[str]:
    out = [
        "\n### Estimated vs true damaged share, budget 30 (mean ± sd over designs)\n",
        "| panel | cell | true | none | paneldx | adversarial |",
        "|---|---|---|---|---|---|",
    ]
    for p in panels:
        for cell, _, _ in CELLS:
            rs = [_row(p["rows"], cell, a, 30) for a in ARMS]
            vals = " | ".join(f"{r['theta_hat_mean']:.3f} ± {r['theta_hat_sd']:.3f}" for r in rs)
            out.append(f"| {p['panel']} | {cell} | {rs[0]['theta_true_mean']:.3f} | {vals} |")
    return out


def tables(data: dict) -> str:
    """Markdown tables from results.json (the numbers only; prose is written separately)."""
    panels = data["panels"]
    out = _source_error_table(panels) + _lookup_table(panels) + _false_fail_table(panels)
    out += ["\n### Detection where few IDs are damaged: robust vs independent_errors\n"]
    out += rule_comparison_table(panels)
    for p in panels:
        for rule in RULES:
            out += _detection_table(p, rule)
    out += _verified_table(panels) + _theta_table(panels)
    exploratory = data.get("exploratory")
    if exploratory:
        out += [f"\n## EXPLORATORY (post hoc): {exploratory['label']}\n"]
        ex = exploratory["panels"]
        out += _source_error_table(ex) + _false_fail_table(ex)
        out += ["\n### Detection where few IDs are damaged (exploratory)\n"]
        out += rule_comparison_table(ex)
        for p in ex:
            out += _detection_table(p, "robust")
        out += _verified_table(ex)
    return "\n".join(out) + "\n"


def aligned_table(rows: list[dict]) -> str:
    out = [
        "| clean key, disputed IDs | real e | rule | budget 10 | 20 | 30 |",
        "|---|---|---|---|---|---|",
    ]
    for panel, rule_name in dict.fromkeys((r["panel"], r["rule"]) for r in rows):
        rs = [r for r in rows if r["panel"] == panel and r["rule"] == rule_name]
        for rule in RULES:
            cells = []
            for r in rs:
                lo, hi = wilson(round(r["false_fail"][rule] * r["designs"]), r["designs"])
                cells.append(f"{r['false_fail'][rule]:.3f} [{lo:.3f}, {hi:.3f}]")
            out.append(
                f"| {panel}, {rule_name} | {rs[0]['empirical_error']:.3f} | {rule} | "
                + " | ".join(cells)
                + " |"
            )
    return "\n".join(out) + "\n"


# --------------------------------------------------------------------------
# Exploratory runs
# --------------------------------------------------------------------------


def aligned_stress(data: dict, data_dir: Path, designs: int = 2000) -> list[dict]:
    """Exploratory, added after the 3.32.1 results: an AI whose score is 1 exactly on the IDs
    the source disputes on the clean key (and 0 elsewhere). Every lookup answer is the
    clean-key answer recorded in results.json, so no source is re-read. Both rules.
    """
    out = []
    for p in data["panels"]:
        panel = PANELS[p["panel"]]
        ids = list(load_panel(panel, data_dir)[panel.key].unique())
        for rule, e in p["source_error"].items():
            disputed = set(e["no_ids"])
            if not disputed or len(disputed) == len(ids):
                continue
            answers = {i: str(i) in disputed for i in ids}
            scores = {i: float(answers[i]) for i in ids}
            for budget in BUDGETS:
                r = run_designs(
                    ids, answers, scores, "paneldx", budget, designs, 7_000_000 + budget
                )
                out.append(
                    {
                        "panel": panel.name,
                        "rule": rule,
                        "empirical_error": e["empirical_error"],
                        "stated_source_error": STATED_SOURCE_ERROR,
                        "budget": budget,
                        "designs": r["designs"],
                        "false_fail": {k: v / r["designs"] for k, v in r["fail"].items()},
                        "asked_mean": r["asked_mean"],
                        "estimate_checks": r["checks"],
                    }
                )
    return out


# Post hoc: produc and sumhes disputed 0 of 48 and 0 of 125 clean IDs, so a 1%
# bound is plausible for them; cigar (6.5% measured) is not re-run.
EXPLORATORY_SOURCE_ERROR = 0.01
EXPLORATORY_PANELS = ("produc", "sumhes")
EXPLORATORY_LABEL = (
    "stated source_error 0.01 for produc and sumhes only, chosen after seeing their "
    "measured clean error (0 of 48, 0 of 125); same cells, seeds, arms and budgets"
)


def run_all(args: argparse.Namespace) -> dict:
    """The registered grid at the stated 0.05 and the exploratory 0.01 grid, one process each."""
    jobs = [(p, STATED_SOURCE_ERROR) for p in args.panels]
    jobs += [(p, EXPLORATORY_SOURCE_ERROR) for p in args.exploratory_panels]
    with ProcessPoolExecutor(max_workers=len(jobs)) as pool:
        futures = [
            pool.submit(
                evaluate_panel, PANELS[p], Path(args.data), Path(args.sources), args.designs, e
            )
            for p, e in jobs
        ]
        results = [f.result() for f in futures]
    registered = [r for r, (_, e) in zip(results, jobs, strict=True) if e == STATED_SOURCE_ERROR]
    exploratory = [r for r, (_, e) in zip(results, jobs, strict=True) if e != STATED_SOURCE_ERROR]
    data: dict = {"panels": registered}
    if exploratory:
        data["exploratory"] = {
            "label": EXPLORATORY_LABEL,
            "stated_source_error": EXPLORATORY_SOURCE_ERROR,
            "panels": exploratory,
        }
    return data


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="tests/validation/data")
    ap.add_argument("--sources", default="tests/validation/data/real_source")
    ap.add_argument("--out", default="validation/results/experiments/real_source_anchor_final_rule")
    ap.add_argument("--designs", type=int, default=DESIGNS_PER_PANEL)
    ap.add_argument("--panels", nargs="*", default=list(PANELS))
    ap.add_argument("--exploratory-panels", nargs="*", default=list(EXPLORATORY_PANELS))
    ap.add_argument("--tables-only", action="store_true", help="print tables from results.json")
    ap.add_argument(
        "--aligned-stress", action="store_true", help="exploratory: write aligned_stress.json"
    )
    a = ap.parse_args()
    out = Path(a.out)
    if a.aligned_stress:
        rows = aligned_stress(json.loads((out / "results.json").read_text()), Path(a.data))
        (out / "aligned_stress.json").write_text(json.dumps(rows, indent=1) + "\n")
        print(aligned_table(rows))
        return
    if a.tables_only:
        print(tables(json.loads((out / "results.json").read_text())))
        return
    t0 = time.time()
    data = run_all(a)
    out.mkdir(parents=True, exist_ok=True)
    data["meta"] = {
        "alpha": ALPHA,
        "stated_source_error": STATED_SOURCE_ERROR,
        "verify_share": VERIFY_SHARE,
        "budgets": BUDGETS,
        "arms": ARMS,
        "rules": {"robust": "independent_errors=False", "independent": "independent_errors=True"},
        "corruption_seeds": len(CORRUPTION_SEEDS),
        "designs_per_corrupted_panel": a.designs,
        "seconds": round(time.time() - t0, 1),
    }
    (out / "results.json").write_text(json.dumps(data, indent=1) + "\n")
    print(json.dumps(data["meta"]))
    print(tables(data))


if __name__ == "__main__":
    main()
