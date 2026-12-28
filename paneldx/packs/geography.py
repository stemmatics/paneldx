"""Places: country and county codes that split, merge, rename and come back.

Nothing in a country-year file is wrong when Sudan's row for 2012 describes a
smaller country than its row for 2010. The key is right by the source's own
definition; the unit changed under it. Only a dated registry can say so, and
the finding is a note for the analyst rather than a verdict on the key.
"""

from __future__ import annotations

from .codes import REGISTRIES
from .rules import CODE, CodeChange, Pack, Role

_COUNTRY = ("country_code", "countrycode", "ccode", "iso", "iso_code", "country_iso")

ROLES = (
    Role(
        "iso2",
        CODE,
        ("iso2", "iso_2", "iso_a2", "iso2c", "alpha2", "alpha_2", "iso_alpha2", *_COUNTRY),
        may_be_key=True,
        registry="iso3166_alpha2",
        description="ISO 3166-1 alpha-2 country code",
    ),
    Role(
        "iso3",
        CODE,
        ("iso3", "iso_3", "iso_a3", "iso3c", "alpha3", "alpha_3", "iso_alpha3", *_COUNTRY),
        may_be_key=True,
        registry="iso3166_alpha3",
        description="ISO 3166-1 alpha-3 country code",
    ),
    Role(
        "county_fips",
        CODE,
        ("fips", "county_fips", "fips_code", "countyfips", "cty_fips", "fips5", "stcou", "geoid"),
        may_be_key=True,
        registry="us_county_fips",
        description="five-digit US county FIPS code",
    ),
)

RULES = tuple(
    CodeChange(
        id=f"geography.{role.name}_changes",
        description=f"{REGISTRIES[role.registry].title} changed inside the panel's span",
        source=REGISTRIES[role.registry].source,
        role=role.name,
        registry=role.registry,
    )
    for role in ROLES
)

PACK = Pack(
    name="geography",
    version="1",
    title="Country and county panels",
    roles=ROLES,
    rules=RULES,
    signature=("iso2", "iso3", "county_fips"),
    min_signature=1,
    sources=tuple(REGISTRIES[r].source for r in ("iso3166_alpha2", "us_county_fips")),
)
