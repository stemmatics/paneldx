"""Dated registries of code changes: country codes, county FIPS, tickers.

A code is not an entity. "SD" named a larger Sudan before 9 July 2011 than
after; "CS" named Czechoslovakia until 1993 and Serbia and Montenegro from
2003; ticker "GM" named one company until 2009 and a different one from 2010.
A panel keyed by such a code links rows that are not the same unit across the
date, and no amount of within-file evidence can see it, because nothing in the
file is wrong. A registry can.

Each event is dated by when it took effect. Registries here are short on
purpose: every entry carries its source, and an entry nobody can check is worse
than a missing one. A user can pass their own events (`extra_events`) - for
tickers, the CRSP stocknames history is the natural source.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from .rules import Source

SPLIT = "split"  # one code becomes several; the old one may continue
MERGE = "merge"  # several become one
RENAME = "rename"  # one code replaced by another for the same unit
REUSE = "reuse"  # a retired code later assigned to a different unit
KINDS = (SPLIT, MERGE, RENAME, REUSE)


@dataclass(frozen=True)
class CodeEvent:
    """One dated change. `before` codes stop or change meaning on `date`."""

    kind: str
    date: str  # ISO date the change took effect
    before: tuple[str, ...]
    after: tuple[str, ...]
    note: str
    source: Source
    # True when the day is known only to the month or year.
    approximate: bool = False

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise ValueError(f"unknown code event kind {self.kind!r}")

    @property
    def retired(self) -> tuple[str, ...]:
        """Codes in use before the event and not after it."""
        return tuple(c for c in self.before if c not in self.after)

    @property
    def continuing(self) -> tuple[str, ...]:
        """Codes in use on both sides whose meaning changed."""
        return tuple(c for c in self.before if c in self.after)

    @property
    def new(self) -> tuple[str, ...]:
        return tuple(c for c in self.after if c not in self.before)


@dataclass(frozen=True)
class Registry:
    """The events of one code system, and what its codes look like."""

    name: str
    title: str
    pattern: str  # a value of this system matches this, after `normalise`
    events: tuple[CodeEvent, ...]
    source: Source
    zero_pad: int = 0

    def normalise(self, value: object) -> str:
        text = str(value).strip().upper()
        if self.zero_pad and text.isdigit():
            text = text.zfill(self.zero_pad)
        if self.zero_pad and re.fullmatch(r"\d+\.0", text):
            text = text[:-2].zfill(self.zero_pad)
        return text

    def matches(self, value: object) -> bool:
        return re.fullmatch(self.pattern, self.normalise(value)) is not None

    def with_events(self, extra: Sequence[CodeEvent]) -> Registry:
        return Registry(
            self.name,
            self.title,
            self.pattern,
            (*self.events, *extra),
            self.source,
            self.zero_pad,
        )


_ISO = Source(
    "ISO 3166 Maintenance Agency, ISO 3166-1 newsletters and ISO 3166-3 (codes for "
    "formerly used names of countries); listing in Wikipedia, 'ISO 3166-3'",
    "https://www.iso.org/iso-3166-country-codes.html",
    "dates are when the change took effect politically; the ISO newsletter can follow "
    "by weeks or months, which annual panels cannot see",
)
_CENSUS = Source(
    "U.S. Census Bureau, Substantial Changes to Counties and County Equivalent "
    "Entities: 1970-Present",
    "https://www.census.gov/programs-surveys/geography/technical-documentation/county-changes.html",
)
_CT = Source(
    "U.S. Census Bureau, Change to County-Equivalents in the State of Connecticut, "
    "Federal Register document 2022-12063, 6 June 2022",
    "https://www.federalregister.gov/documents/2022/06/06/2022-12063",
)
_CRSP = Source(
    "Center for Research in Security Prices, US Stock Databases Data Descriptions "
    "Guide: tickers are reassigned, PERMNO is the permanent security identifier",
)

_SU = "AM/ARM AZ/AZE EE/EST GE/GEO KG/KGZ KZ/KAZ LT/LTU LV/LVA MD/MDA RU/RUS TJ/TJK TM/TKM UZ/UZB"

# kind, effective date, codes before, codes after (each "alpha2/alpha3"), note.
_ISO_HISTORY = (
    (RENAME, "1989-06-18", "BU/BUR", "MM/MMR", "Burma renamed Myanmar"),
    (MERGE, "1990-05-22", "YD/YMD YE/YEM", "YE/YEM",
     "Yemeni unification: South Yemen merged into Yemen"),
    (MERGE, "1990-10-03", "DD/DDR DE/DEU", "DE/DEU",
     "German reunification: the German Democratic Republic merged into Germany"),
    (SPLIT, "1991-12-26", "SU/SUN", _SU,
     "dissolution of the USSR (Belarus and Ukraine held codes of their own already)"),
    (SPLIT, "1993-01-01", "CS/CSK", "CZ/CZE SK/SVK",
     "dissolution of Czechoslovakia into Czechia and Slovakia"),
    (RENAME, "1997-05-17", "ZR/ZAR", "CD/COD",
     "Zaire renamed the Democratic Republic of the Congo"),
    (RENAME, "2002-05-20", "TP/TMP", "TL/TLS", "East Timor became Timor-Leste on independence"),
    (RENAME, "2003-02-04", "YU/YUG", "CS/SCG",
     "Federal Republic of Yugoslavia renamed Serbia and Montenegro"),
    (SPLIT, "2006-06-03", "CS/SCG", "RS/SRB ME/MNE",
     "Serbia and Montenegro split into Serbia and Montenegro"),
    (SPLIT, "2010-10-10", "AN/ANT", "CW/CUW SX/SXM BQ/BES",
     "dissolution of the Netherlands Antilles into Curacao, Sint Maarten and "
     "Bonaire, Sint Eustatius and Saba"),
    (SPLIT, "2011-07-09", "SD/SDN", "SD/SDN SS/SSD",
     "South Sudan seceded; Sudan kept its code for a smaller territory"),
)  # fmt: skip

# Alpha-2 only: Czechoslovakia's CS came back for Serbia and Montenegro.
_CS_REUSED = CodeEvent(
    REUSE,
    "2003-02-04",
    ("CS",),
    ("CS",),
    "alpha-2 CS reused: Czechoslovakia to 1993, Serbia and Montenegro from 2003 "
    "(ISO 3166-3 CSHH and CSXX)",
    _ISO,
)


def _iso(alpha3: bool) -> tuple[CodeEvent, ...]:
    """The same history in either alpha system; only the codes differ."""

    def codes(pairs: str) -> tuple[str, ...]:
        return tuple(pair.split("/")[int(alpha3)] for pair in pairs.split())

    events = tuple(
        CodeEvent(kind, date, codes(before), codes(after), note, _ISO)
        for kind, date, before, after, note in _ISO_HISTORY
    )
    return events if alpha3 else (*events, _CS_REUSED)


_CT_OLD = ("09001", "09003", "09005", "09007", "09009", "09011", "09013", "09015")
_CT_NEW = ("09110", "09120", "09130", "09140", "09150", "09160", "09170", "09180", "09190")

_FIPS = (
    CodeEvent(
        RENAME, "1997-07-22", ("12025",), ("12086",),
        "Dade County, FL renamed Miami-Dade County", _CENSUS,
    ),
    CodeEvent(
        MERGE, "2001-07-01", ("51560", "51005"), ("51005",),
        "Clifton Forge city, VA added to Alleghany County", _CENSUS,
    ),
    CodeEvent(
        SPLIT, "2001-11-15", ("08001", "08013", "08059", "08123"),
        ("08001", "08013", "08059", "08123", "08014"),
        "Broomfield County, CO created from parts of Adams, Boulder, Jefferson and Weld", _CENSUS,
    ),
    CodeEvent(
        SPLIT, "2007-06-20", ("02232",), ("02230", "02105"),
        "Skagway-Hoonah-Angoon, AK split into Skagway and Hoonah-Angoon", _CENSUS,
    ),
    CodeEvent(
        RENAME, "2008-05-19", ("02201",), ("02198",),
        "Prince of Wales-Outer Ketchikan, AK became Prince of Wales-Hyder", _CENSUS,
    ),
    CodeEvent(
        SPLIT, "2008-06-01", ("02280",), ("02275", "02195"),
        "Wrangell-Petersburg, AK split into Wrangell and Petersburg", _CENSUS,
    ),
    CodeEvent(
        MERGE, "2013-07-01", ("51515", "51019"), ("51019",),
        "Bedford city, VA added to Bedford County", _CENSUS,
    ),
    CodeEvent(
        RENAME, "2015-05-01", ("46113",), ("46102",),
        "Shannon County, SD renamed Oglala Lakota County", _CENSUS,
    ),
    CodeEvent(
        RENAME, "2015-07-01", ("02270",), ("02158",),
        "Wade Hampton Census Area, AK renamed Kusilvak Census Area", _CENSUS,
    ),
    CodeEvent(
        SPLIT, "2019-01-02", ("02261",), ("02063", "02066"),
        "Valdez-Cordova, AK split into Chugach and Copper River", _CENSUS,
    ),
    CodeEvent(
        SPLIT, "2022-06-06", _CT_OLD, _CT_NEW,
        "Connecticut's eight counties replaced by nine planning regions as county "
        "equivalents (Census products from the 2022 ACS)", _CT,
    ),
)  # fmt: skip

# Illustrative, not a ticker history: three well-documented reassignments of
# one-letter and two-letter NYSE symbols. Pass the CRSP stocknames history as
# `extra_events` for anything real.
_TICKERS = (
    CodeEvent(
        REUSE, "1998-12-01", ("C",), ("C",),
        "C: Chrysler Corporation until its 1998 merger into DaimlerChrysler; "
        "Citigroup from late 1998",
        Source(
            "Anderson GT, 'On Wall St., alphabet is up for grabs', CNN/Money, 3 February "
            "2005 (archived copy); Citigroup company history",
            "https://web.archive.org/web/20050331093926/http://money.cnn.com/2005/02/03/markets/ticker_symbols/",
        ),
        approximate=True,
    ),
    CodeEvent(
        REUSE, "2005-12-01", ("T",), ("T",),
        "T: AT&T Corp. until its acquisition by SBC Communications; AT&T Inc. "
        "(formerly SBC) from December 2005",
        Source(
            "Anderson GT, 'On Wall St., alphabet is up for grabs', CNN/Money, 3 February "
            "2005 (archived copy); AT&T Inc. filings, SEC EDGAR",
            "https://web.archive.org/web/20050331093926/http://money.cnn.com/2005/02/03/markets/ticker_symbols/",
        ),
        approximate=True,
    ),
    CodeEvent(
        REUSE, "2010-11-18", ("GM",), ("GM",),
        "GM: General Motors Corporation (SEC CIK 40730, later Motors Liquidation "
        "Company) until 2009; General Motors Company (CIK 1467858) from its 2010 IPO",
        Source("SEC EDGAR company filings for CIK 40730 and CIK 1467858",
               "https://www.sec.gov/edgar/search/"),
    ),
)  # fmt: skip

REGISTRIES: dict[str, Registry] = {
    "iso3166_alpha2": Registry(
        "iso3166_alpha2", "ISO 3166-1 alpha-2 country codes", r"[A-Z]{2}", _iso(False), _ISO
    ),
    "iso3166_alpha3": Registry(
        "iso3166_alpha3", "ISO 3166-1 alpha-3 country codes", r"[A-Z]{3}", _iso(True), _ISO
    ),
    "us_county_fips": Registry(
        "us_county_fips", "US county FIPS codes", r"\d{5}", _FIPS, _CENSUS, zero_pad=5
    ),
    "us_ticker": Registry(
        "us_ticker", "US exchange ticker symbols", r"[A-Z][A-Z0-9.\-]{0,9}", _TICKERS, _CRSP
    ),
}


def registry(name: str) -> Registry:
    try:
        return REGISTRIES[name]
    except KeyError:
        raise KeyError(f"no code registry named {name!r}; known: {sorted(REGISTRIES)}") from None
