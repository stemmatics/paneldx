"""Securities: permanent identifiers that must not move, tickers that do.

A ticker is a code an exchange lends out, not a security. Tickers are changed
on corporate actions and reassigned after delisting, which is why CRSP keys its
files by PERMNO. A panel keyed by ticker therefore links different securities
across a reassignment, much as changing establishment identifiers break the
links Jarmin and Miranda (2002) rebuild for business registers. Under a ticker key, a permanent
identifier (CIK, PERMNO, PERMCO, GVKEY) that changes within an entity is that
reassignment showing through; the registry names a few documented ones.
"""

from __future__ import annotations

from .rules import CODE, DATE, IDENTIFIER, CodeChange, Invariant, Pack, Role
from .sources import COMPUSTAT_GVKEY, CRSP_IDS, DEFINITIONAL, JARMIN_MIRANDA_2002, SEC_CIK

ROLES = (
    Role(
        "ticker",
        CODE,
        ("ticker", "symbol", "tic", "ticker_symbol", "stock_symbol"),
        may_be_key=True,
        registry="us_ticker",
        description="exchange ticker symbol",
    ),
    Role("cik", IDENTIFIER, ("cik", "cik_code", "central_index_key"), description="SEC filer id"),
    Role("permno", IDENTIFIER, ("permno",), description="CRSP permanent security number"),
    Role("permco", IDENTIFIER, ("permco",), description="CRSP permanent company number"),
    Role("gvkey", IDENTIFIER, ("gvkey",), description="Compustat company key"),
    Role(
        "listing_date",
        DATE,
        ("ipo_date", "listing_date", "first_trade_date", "list_date", "first_listed"),
        description="date the security was first listed",
    ),
)

RULES = (
    Invariant(
        id="finance.cik_invariant",
        description="one SEC filer (CIK) per security",
        source=SEC_CIK,
        role="cik",
    ),
    Invariant(
        id="finance.permno_invariant",
        description="one CRSP PERMNO per entity",
        source=CRSP_IDS,
        role="permno",
    ),
    Invariant(
        id="finance.permco_invariant",
        description="one CRSP PERMCO per entity",
        source=CRSP_IDS,
        role="permco",
    ),
    Invariant(
        id="finance.gvkey_invariant",
        description="one Compustat GVKEY per entity",
        source=COMPUSTAT_GVKEY,
        role="gvkey",
    ),
    Invariant(
        id="finance.listing_date_invariant",
        description="one first-listing date per security",
        source=DEFINITIONAL,
        role="listing_date",
    ),
    CodeChange(
        id="finance.ticker_reassigned",
        description="tickers reassigned to a different security inside the panel's span",
        source=JARMIN_MIRANDA_2002,
        role="ticker",
        registry="us_ticker",
    ),
)

PACK = Pack(
    name="finance",
    version="1",
    title="Securities and company panels",
    roles=ROLES,
    rules=RULES,
    signature=("ticker", "cik", "permno", "permco", "gvkey"),
    min_signature=2,
    sources=(CRSP_IDS, SEC_CIK, JARMIN_MIRANDA_2002),
)
