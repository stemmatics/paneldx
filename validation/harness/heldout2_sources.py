"""The second sources of the locked final test (`held_out_2`), and how a lookup reads them.

Three panels, each checked against an official source from a different issuer:

- ``wdi_population`` (World Bank WDI, economies only) against UN World Population
  Prospects 2024, total population at 1 July, estimates 1950-2023;
- ``imf_weo`` (IMF World Economic Outlook, October 2026, via the DataMapper API)
  against the same UN WPP 2024 estimates;
- ``bea_state_income`` (BEA SAINC1, 50 states and DC) against Census Bureau
  midyear state population estimates (intercensal series 1971-2019, Vintage 2025
  for 2020-2025).

The lookup rule is the 3.32.1 rule of ``real_source_anchor`` (R1 unresolved, R2
coverage, R3 values), with one generalisation fixed before any run: the R2
window starts at the ID's own first period, because two of these panels are
unbalanced (an economy enters the IMF panel when the IMF starts reporting it).
On a balanced panel the two windows coincide for every undamaged ID.

Tolerances and crosswalks are written from the issuers' documentation only; no
panel value was compared with any source value before they were fixed.

Parsing functions here turn the issuers' raw files into the small "official"
extracts the locked run reads (``build_heldout2_bundle`` writes them); the
run itself never needs the raw files or a network.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from validation.harness.real_source_anchor import Check, Lookup, lookup

# --------------------------------------------------------------------------
# Lookup: the 3.32.1 rule, window from the ID's first period
# --------------------------------------------------------------------------


def lookup_from_first(
    rows: pd.DataFrame,
    time_column: str,
    official: pd.DataFrame | None,
    checks: tuple[Check, ...],
    panel_periods: np.ndarray,
) -> Lookup:
    """``real_source_anchor.lookup`` with the R2 window starting at the ID's first period.

    An economy the issuer starts reporting in 2002 is not "missing" 1980-2001.
    A split's early fragment still ends before the panel does, so R2 still fires
    on it; a merge still has two rows in a period.
    """
    if rows.empty:
        return Lookup(True, "unresolved", 0)
    start = rows[time_column].min()
    return lookup(rows, time_column, official, checks, panel_periods[panel_periods >= start])


def answer_all_from_first(
    df: pd.DataFrame,
    key: str,
    time_column: str,
    crosswalk: Mapping,
    official: pd.DataFrame,
    checks: tuple[Check, ...],
) -> dict:
    """Every ID's lookup. ``official`` is indexed by (entity, period)."""
    periods = np.sort(np.asarray(pd.unique(df[time_column].dropna())))
    known = set(official.index.get_level_values(0))
    out = {}
    for ident, rows in df.groupby(key, sort=False):
        entity = crosswalk.get(ident)
        record = pd.DataFrame(official.loc[entity]) if entity in known else None
        out[ident] = lookup_from_first(rows, time_column, record, checks, periods)
    return out


# --------------------------------------------------------------------------
# The three panels: key, period, compared column, tolerance, stated error
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class SourceSpec:
    """One held_out_2 panel and the second source its lookups read."""

    panel: str  # manifest id
    file: str  # prepared panel file in the bundle
    key: str
    time_column: str
    checks: tuple[Check, ...]
    official_file: str  # extract in the bundle
    stated_source_error: float
    tolerance_basis: str
    source_error_basis: str


WPP_FILE = "official_unwpp_population.csv"
CENSUS_FILE = "official_census_state_population.csv"

SPECS: dict[str, SourceSpec] = {
    "wdi_population": SourceSpec(
        panel="wdi_population",
        file="wdi_population.csv",
        key="country",
        time_column="year",
        checks=(Check("population", "population", 0.05),),
        official_file=WPP_FILE,
        stated_source_error=0.05,
        tolerance_basis=(
            "WDI SP.POP.TOTL documents its sources as (1) UN WPP 2024, (2) national "
            "statistical offices' census reports, (3) Eurostat, and others: the same UN "
            "estimates for most economies. Where WDI uses a national or Eurostat figure "
            "(1 January rather than 1 July, a newer census) the documented differences are "
            "a few percent. 5% relative."
        ),
        source_error_basis=(
            "paneldx's shipped default (0.05). Nothing in the documentation suggests the "
            "lookup disputes more than one economy in twenty: the two series share their "
            "main input."
        ),
    ),
    "imf_weo": SourceSpec(
        panel="imf_weo",
        file="imf_weo.csv",
        key="country",
        time_column="year",
        checks=(Check("population", "population", 0.10),),
        official_file=WPP_FILE,
        stated_source_error=0.10,
        tolerance_basis=(
            "Different issuers: WEO population comes from national authorities through "
            "IMF country desks, UN WPP from the UN's own census-based reconstruction. "
            "Vintage and census-round revisions of several percent are documented for "
            "developing economies; the same 10% relative tolerance as the 3.32.1 "
            "country-population check (sumhes vs PWT 5.6)."
        ),
        source_error_basis=(
            "0.10, above the shipped default, because the two issuers document different "
            "territorial definitions for several economies (Sudan before and after South "
            "Sudan's 2011 secession, Serbia and Kosovo, Cyprus, Moldova, Ukraine after "
            "2014, Tanzania, the West Bank and Gaza) and different treatment of "
            "displacement and migration in conflict years (e.g. Syria, Lebanon, "
            "Venezuela, Ukraine 2022-). About ten of 197 economies are exposed; 0.10 "
            "bounds that with margin."
        ),
    ),
    "bea_state_income": SourceSpec(
        panel="bea_state_income",
        file="bea_state_income.csv",
        key="state",
        time_column="year",
        checks=(Check("population", "population", 0.03),),
        official_file=CENSUS_FILE,
        stated_source_error=0.05,
        tolerance_basis=(
            "BEA's SAINC1 footnote 1: 'U.S. Census Bureau midyear population estimates'. "
            "The lookup reads the same series, so differences come only from vintage "
            "(BEA's September 2026 release against the Census intercensal files and "
            "Vintage 2025) and rounding (older BEA years are rounded to thousands, under "
            "0.4% for the smallest state). Postcensal-to-intercensal state revisions are "
            "documented at one to two percent, rarely more. 3% relative."
        ),
        source_error_basis=(
            "paneldx's shipped default (0.05): at most two of 51 states disputed. The "
            "series are the same issuer's, so a higher rate would mean a vintage mismatch "
            "this plan did not foresee, which G1 reports."
        ),
    ),
}


# --------------------------------------------------------------------------
# Crosswalks: fixed tables, by documentation only
# --------------------------------------------------------------------------

# IMF DataMapper codes that differ from ISO 3166 alpha-3 as UN WPP uses it.
IMF_TO_WPP: dict[str, str] = {"UVK": "XKX", "WBG": "PSE"}
# World Bank "CHI" (Channel Islands) is published by UN WPP as Guernsey + Jersey.
CHANNEL_ISLANDS = ("GGY", "JEY")

# The 50 states and DC: BEA GeoName (footnote markers removed) -> (USPS, FIPS).
STATES: dict[str, tuple[str, int]] = {
    "Alabama": ("AL", 1),
    "Alaska": ("AK", 2),
    "Arizona": ("AZ", 4),
    "Arkansas": ("AR", 5),
    "California": ("CA", 6),
    "Colorado": ("CO", 8),
    "Connecticut": ("CT", 9),
    "Delaware": ("DE", 10),
    "District of Columbia": ("DC", 11),
    "Florida": ("FL", 12),
    "Georgia": ("GA", 13),
    "Hawaii": ("HI", 15),
    "Idaho": ("ID", 16),
    "Illinois": ("IL", 17),
    "Indiana": ("IN", 18),
    "Iowa": ("IA", 19),
    "Kansas": ("KS", 20),
    "Kentucky": ("KY", 21),
    "Louisiana": ("LA", 22),
    "Maine": ("ME", 23),
    "Maryland": ("MD", 24),
    "Massachusetts": ("MA", 25),
    "Michigan": ("MI", 26),
    "Minnesota": ("MN", 27),
    "Mississippi": ("MS", 28),
    "Missouri": ("MO", 29),
    "Montana": ("MT", 30),
    "Nebraska": ("NE", 31),
    "Nevada": ("NV", 32),
    "New Hampshire": ("NH", 33),
    "New Jersey": ("NJ", 34),
    "New Mexico": ("NM", 35),
    "New York": ("NY", 36),
    "North Carolina": ("NC", 37),
    "North Dakota": ("ND", 38),
    "Ohio": ("OH", 39),
    "Oklahoma": ("OK", 40),
    "Oregon": ("OR", 41),
    "Pennsylvania": ("PA", 42),
    "Rhode Island": ("RI", 44),
    "South Carolina": ("SC", 45),
    "South Dakota": ("SD", 46),
    "Tennessee": ("TN", 47),
    "Texas": ("TX", 48),
    "Utah": ("UT", 49),
    "Vermont": ("VT", 50),
    "Virginia": ("VA", 51),
    "Washington": ("WA", 53),
    "West Virginia": ("WV", 54),
    "Wisconsin": ("WI", 55),
    "Wyoming": ("WY", 56),
}
FIPS_TO_USPS: dict[int, str] = {fips: usps for usps, fips in STATES.values()}


def crosswalk(panel: str, ids) -> dict:
    """Panel ID -> official entity, by fixed table. IDs outside it are unresolved (R1)."""
    if panel == "bea_state_income":
        return {i: STATES[i][0] for i in ids if i in STATES}
    if panel == "imf_weo":
        return {i: IMF_TO_WPP.get(i, i) for i in ids}
    if panel == "wdi_population":
        return {i: i for i in ids}
    raise ValueError(f"no crosswalk for {panel!r}")


# --------------------------------------------------------------------------
# Official records, as the locked run reads them from the bundle
# --------------------------------------------------------------------------

# UN WPP 2024: PopTotal is thousands at 1 July; 1950-2023 are estimates and
# 2024 on are projections, which are not an official record of the past.
WPP_LAST_ESTIMATE_YEAR = 2023
# Panel units: WDI persons, IMF millions.
WPP_SCALE = {"wdi_population": 1000.0, "imf_weo": 1.0 / 1000.0}


def official_wpp(extract: pd.DataFrame, panel: str) -> pd.DataFrame:
    """UN WPP estimates in the panel's units, indexed by (entity, period).

    ``extract`` has columns iso3, year, pop_thousands. For WDI, the Channel
    Islands are added as Guernsey + Jersey in the years both are published.
    """
    w = extract[extract["year"] <= WPP_LAST_ESTIMATE_YEAR]
    w = w.assign(population=w["pop_thousands"].astype(float) * WPP_SCALE[panel])
    frame = w.rename(columns={"iso3": "entity", "year": "period"})[
        ["entity", "period", "population"]
    ]
    if panel == "wdi_population":
        parts = frame[frame["entity"].isin(CHANNEL_ISLANDS)]
        both = parts.groupby("period")["population"].agg(["sum", "count"])
        both = both[both["count"] == len(CHANNEL_ISLANDS)]
        chi = pd.DataFrame({"entity": "CHI", "period": both.index, "population": both["sum"]})
        frame = pd.concat([frame, chi], ignore_index=True)
    return frame.set_index(["entity", "period"]).sort_index()


def official_census(extract: pd.DataFrame) -> pd.DataFrame:
    """Census midyear state population, indexed by (USPS, year)."""
    frame = extract.rename(columns={"usps": "entity", "year": "period"})
    return frame.set_index(["entity", "period"])[["population"]].astype(float).sort_index()


def official_for(panel: str, data_dir: Path) -> pd.DataFrame:
    spec = SPECS[panel]
    extract = pd.read_csv(data_dir / spec.official_file)
    if spec.official_file == CENSUS_FILE:
        return official_census(extract)
    return official_wpp(extract, panel)


# --------------------------------------------------------------------------
# Raw files -> official extracts (run by build_heldout2_bundle, never by the test)
# --------------------------------------------------------------------------


def wpp_extract(raw: Path) -> pd.DataFrame:
    """Country/Area rows of the Medium variant: iso3, year, pop_thousands, all years."""
    w = pd.read_csv(
        raw,
        usecols=["ISO3_code", "LocTypeName", "Variant", "Time", "PopTotal"],
        low_memory=False,
    )
    w = w[(w["LocTypeName"] == "Country/Area") & (w["Variant"] == "Medium")]
    w = w.dropna(subset=["ISO3_code"])
    out = w.rename(columns={"ISO3_code": "iso3", "Time": "year", "PopTotal": "pop_thousands"})
    out = out[["iso3", "year", "pop_thousands"]].astype({"year": int})
    return out.sort_values(["iso3", "year"]).reset_index(drop=True)


def _decade_table(text: str) -> pd.DataFrame:
    """A 1970s/1980s Census time-series table: July estimates ('7/YY' columns) only.

    April census counts ('4/1/70', '4/80cen') are left out: BEA publishes midyear
    figures, and a census count is not one.
    """
    columns: list[str] = []
    rows: list[tuple[str, int, int]] = []
    for line in text.splitlines():
        tokens = line.split()
        dated = [t for t in tokens if "/" in t]
        if len(dated) >= 3:  # a column header; prose lines carry at most two dates
            columns = dated
        else:
            rows.extend(_july_values(tokens, columns))
    return pd.DataFrame(rows, columns=["usps", "year", "population"])


def _july_values(tokens: list[str], columns: list[str]) -> list[tuple[str, int, int]]:
    """(USPS, year, persons) for each '7/YY' column of one state's line; [] for any other line."""
    abbr = [t for t in tokens if t.isalpha() and len(t) == 2 and t.isupper()]
    numbers = [t for t in tokens if t.isdigit()]
    if len(abbr) != 1 or not columns or len(numbers) < len(columns):
        return []
    pairs = zip(columns, numbers[-len(columns) :], strict=True)
    return [
        (abbr[0], 1900 + int(label[2:]), int(value))
        for label, value in pairs
        if label.startswith("7/") and label[2:].isdigit()
    ]


def _stch_year(path: Path) -> pd.DataFrame:
    """One 1990s intercensal county-characteristics file summed to states.

    Fields: two-digit year, five-digit county FIPS, age group, race-sex, origin, population.
    """
    t = pd.read_csv(path, sep=r"\s+", header=None, names=["yy", "fips", "a", "rs", "o", "pop"])
    t["state"] = t["fips"].astype(int) // 1000
    s = t.groupby(["yy", "state"])["pop"].sum().reset_index()
    return pd.DataFrame(
        {"fips": s["state"], "year": 1900 + s["yy"].astype(int), "population": s["pop"]}
    )


def _wide_estimates(frame: pd.DataFrame, years: range) -> pd.DataFrame:
    """STATE + POPESTIMATE<year> columns to long (fips, year, population)."""
    cols = {f"POPESTIMATE{y}": y for y in years}
    long = frame[["STATE", *cols]].melt(id_vars="STATE", var_name="col", value_name="population")
    long["year"] = long["col"].map(cols)
    return long.rename(columns={"STATE": "fips"})[["fips", "year", "population"]]


def census_extract(raw_dir: Path) -> pd.DataFrame:
    """usps, year, population for 1971-79, 1981-2025 from the Census files listed in CENSUS_RAW."""
    parts = [
        _decade_table((raw_dir / "st7080ts.txt").read_text()),
        _decade_table((raw_dir / "st8090ts.txt").read_text()),
    ]
    fips_parts = [_stch_year(raw_dir / f"stch-icen{y}.txt") for y in range(1990, 2000)]
    e00 = pd.read_csv(raw_dir / "st-est00int-alldata.csv")
    e00 = e00[(e00[["SEX", "ORIGIN", "RACE", "AGEGRP"]] == 0).all(axis=1) & (e00["STATE"] > 0)]
    fips_parts.append(_wide_estimates(e00, range(2000, 2010)))
    e10 = pd.read_csv(raw_dir / "sc-est2020int-alldata6.csv")
    e10 = e10[(e10["SEX"] == 0) & (e10["ORIGIN"] == 0)]
    e10 = e10.groupby("STATE")[[f"POPESTIMATE{y}" for y in range(2010, 2020)]].sum()
    fips_parts.append(_wide_estimates(e10.reset_index(), range(2010, 2020)))
    v25 = pd.read_csv(raw_dir / "NST-EST2025-ALLDATA.csv")
    fips_parts.append(_wide_estimates(v25[v25["SUMLEV"] == 40], range(2020, 2026)))
    by_fips = pd.concat(fips_parts, ignore_index=True)
    by_fips = by_fips[by_fips["fips"].isin(FIPS_TO_USPS)]
    parts.append(
        by_fips.assign(usps=by_fips["fips"].map(FIPS_TO_USPS))[["usps", "year", "population"]]
    )
    out = pd.concat(parts, ignore_index=True).astype({"year": int, "population": "int64"})
    out = out[out["usps"].isin(FIPS_TO_USPS.values())]
    if out.duplicated(["usps", "year"]).any():
        raise ValueError("a state-year appears in two Census files")
    return out.sort_values(["usps", "year"]).reset_index(drop=True)


CENSUS_BASE = "https://www2.census.gov/programs-surveys/popest"
CENSUS_RAW: dict[str, str] = {
    "st7080ts.txt": f"{CENSUS_BASE}/tables/1980-1990/state/asrh/st7080ts.txt",
    "st8090ts.txt": f"{CENSUS_BASE}/tables/1980-1990/state/asrh/st8090ts.txt",
    **{
        f"stch-icen{y}.txt": f"{CENSUS_BASE}/tables/1990-2000/intercensal/st-co/stch-icen{y}.txt"
        for y in range(1990, 2000)
    },
    "st-est00int-alldata.csv": (
        f"{CENSUS_BASE}/datasets/2000-2010/intercensal/state/st-est00int-alldata.csv"
    ),
    "sc-est2020int-alldata6.csv": (
        f"{CENSUS_BASE}/datasets/2010-2020/intercensal/state/asrh/sc-est2020int-alldata6.csv"
    ),
    "NST-EST2025-ALLDATA.csv": (
        f"{CENSUS_BASE}/datasets/2020-2025/state/totals/NST-EST2025-ALLDATA.csv"
    ),
}
WPP_RAW = {
    "WPP2024_TotalPopulationBySex.csv.gz": (
        "https://population.un.org/wpp/assets/Excel%20Files/1_Indicator%20(Standard)/"
        "CSV_FILES/WPP2024_TotalPopulationBySex.csv.gz"
    )
}


def read_json(path: Path):
    return json.loads(Path(path).read_text(encoding="utf-8"))
