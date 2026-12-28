"""The registration rules of validation/prevalence/criteria.md, as code.

Sections 5 (name rules) and 6 (project use and reservations), amendments A1,
A2, A11 and A13, supplement S1, and the split rule of plan_draft.md 2.2. Each
function decides from names, types, metadata text or identifiers only: nothing
here reads a value of any column.

Registry 1.0.0 was collected by code that was not committed (criteria S1.9).
These functions are written from the criteria text; where the text leaves a
reading open, the reading taken is stated beside the rule.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from collections.abc import Iterable, Sequence
from typing import Any

SEED = 20261129

# --- Section 5: normalisation and never-columns (with A1) -------------------


def normalise(name: object) -> str:
    text = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


NEVER_EXACT = frozenset(
    {
        "rownames", "index", "x", "row_id", "record_id", "obs", "observation",
        "transaction_id", "order_id", "trip_id", "event_id", "incident_id",
        "match_id", "game_id", "ticket_id", "uuid",
    }
)  # fmt: skip
NEVER_PREFIX = ("unnamed_", "invoice")
# A1: record-keeping timestamps (as a `_`-separated token) and birth dates.
A1_TOKENS = (
    "modified", "created", "updated", "uploaded", "published", "scraped",
    "retrieved", "crawled", "last_update", "last_updated", "load_date", "timestamp",
)  # fmt: skip
A1_BIRTH = frozenset(
    {"dob", "date_of_birth", "birth_date", "birthday", "birth_year", "year_of_birth"}
)


def never(name: str) -> bool:
    """Never an entity or time column (section 5 and A1); `name` is normalised."""
    if not name or name in NEVER_EXACT or name in A1_BIRTH or name.endswith("_at"):
        return True
    if name.startswith(NEVER_PREFIX):
        return True
    padded = f"_{name}_"
    return any(f"_{token}_" in padded for token in A1_TOKENS)


# --- Section 5: time column -------------------------------------------------

TIME_EXACT = frozenset(
    {
        "year", "yr", "yearid", "year_id", "fiscal_year", "fy", "survey_year",
        "school_year", "academic_year", "season", "time_period", "period", "date",
        "time", "month", "year_month", "yearmonth", "quarter", "year_quarter",
        "week", "wave", "round", "visit", "day", "annee", "mois", "jahr", "ano",
        "anio", "datum", "fecha", "trimestre",
    }
)  # fmt: skip
TIME_SUFFIX = ("_year", "_date", "_month", "_period", "_time", "_quarter", "_week", "_season")
TIME_PREFIX = ("year_", "date_")


def time_rule(name: str, is_datetime: bool) -> int | None:
    """The section 5 time rule a normalised name meets (1, 2, 3), or None."""
    if name in TIME_EXACT:
        return 1
    if name.endswith(TIME_SUFFIX) or name.startswith(TIME_PREFIX):
        return 2
    return 3 if is_datetime else None


# --- Section 5: entity column -----------------------------------------------

ENTITY_EXACT = frozenset(
    {
        "id", "entity", "entity_id", "unit", "unit_id", "country", "country_code",
        "countrycode", "country_name", "iso3", "iso_code", "iso", "iso3c", "iso_a3",
        "ccode", "cowcode", "geo", "ref_area", "state", "state_code", "state_name",
        "statefip", "stfips", "fips", "county", "county_fips", "county_name",
        "region", "province", "district", "municipality", "city", "commune",
        "code_commune", "code_insee", "departement", "code_departement", "firm",
        "firm_id", "company", "company_id", "gvkey", "permno", "cik", "ticker",
        "symbol", "stock", "bank", "team", "team_id", "teamid", "club", "player",
        "player_id", "playerid", "athlete", "driver", "driverid", "school",
        "school_id", "patient", "patient_id", "subject", "subject_id", "person_id",
        "pid", "individual", "household", "hhid", "station", "station_id", "site",
        "site_id", "sensor_id", "store", "store_id", "product_id", "item_id", "sku",
        "hospital", "provider_id", "agency", "airport", "airline", "route", "name",
    }
)  # fmt: skip


def entity_rule(name: str) -> int | None:
    """The section 5 entity rule a normalised name meets (1, 2), or None.

    Reading taken for rule 2: any stem before `_id`, `_code` or `_fips`
    qualifies; a bare `*id` suffix qualifies only when its stem is a rule-1
    word (`countryid`, `stateid`), as the criteria's examples show.
    """
    if name in ENTITY_EXACT:
        return 1
    for suffix in ("_id", "_code", "_fips"):
        if name.endswith(suffix) and len(name) > len(suffix):
            return 2
    if name.endswith("id") and name[:-2] in ENTITY_EXACT:
        return 2
    return None


def choose(columns: Sequence[tuple[str, bool]]) -> tuple[dict | None, dict | None]:
    """(time, entity) chosen by section 5 from (raw name, is_datetime) pairs.

    First match wins, by rule then by column order; the entity is never the
    chosen time column. Each choice records its basis and the alternatives.
    """
    usable = [(raw, normalise(raw), dt) for raw, dt in columns if not never(normalise(raw))]
    timed = [(time_rule(n, dt), i, raw) for i, (raw, n, dt) in enumerate(usable)]
    timed = sorted(t for t in timed if t[0] is not None)
    if not timed:
        return None, None
    time: dict[str, Any] = {"column": timed[0][2], "basis": f"name_rule:{timed[0][0]}"}
    time["alternatives"] = [raw for _, _, raw in timed[1:]]
    named = [(entity_rule(n), i, raw) for i, (raw, n, _) in enumerate(usable)]
    named = sorted(e for e in named if e[0] is not None and e[2] != time["column"])
    if not named:
        return time, None
    entity: dict[str, Any] = {"column": named[0][2], "basis": f"name_rule:{named[0][0]}"}
    entity["alternatives"] = [raw for _, _, raw in named[1:]]
    return time, entity


# --- Criterion 4.5 as S1 applies it -----------------------------------------

SYNTHETIC_WORDS = re.compile(
    r"\b(artificial|synthetic|simulated|simulation|generated|generator)\b", re.IGNORECASE
)


def synthetic(name: str, text: str) -> bool:
    lowered = name.lower()
    if lowered.startswith(("bng(", "fri_c")) or "friedman" in lowered:
        return True
    return bool(SYNTHETIC_WORDS.search(text))


# --- Section 6, A2, A11: project use and reservations, by name --------------

# Item names of the plm, AER and wooldridge panels the project uses. Matched
# on the dataset's own normalised name only: several are ordinary words.
PROJECT_USED_NAMES = frozenset(
    {
        "grunfeld", "empluk", "produc", "gasoline", "cigar", "crime", "laborsupply",
        "parity", "snmesp", "sumhes", "males", "usseatbelts", "municipalities",
        "airfare", "jtrain", "murder", "guns", "fatalities", "fatality", "wages",
        "ricefarms", "cigarettessw", "cigarette",
    }
)  # fmt: skip
# Upstream series, matched in name, description and tags (section 6 rule 1).
PROJECT_USED_SERIES = (
    r"penn world table", r"\bpwt\b", r"\bpsid\b", r"panel study of income dynamics",
    r"\bnlsy", r"national longitudinal survey of youth", r"\bfars\b",
    r"fatality analysis reporting", r"uniform crime report",
    r"world development indicators", r"\bwdi\b", r"world economic outlook",
    r"bureau of economic analysis", r"census bureau population estimates",
    r"world population prospects", r"beijing multi-?site air", r"online retail ii",
    r"electricityloaddiagrams", r"\bmimic", r"popnet", r"local area unemployment",
    r"\blaus\b", r"tax burden on tobacco", r"current employment statistics",
)  # fmt: skip
RESERVED_HELD_OUT_3 = (
    r"common core of data", r"\bnces\b", r"\bfdic\b", r"bankfind", r"call reports?\b",
    r"\bffiec\b", r"\bipeds\b", r"nursing homes?\b", r"faostat",
    r"production,? supply and distribution", r"\busda fas\b", r"\bnuts-?2\b",
    r"\bncua\b", r"statistics of income", r"\birs soi\b", r"\beicu\b",
    r"general social survey", r"\bgss\b", r"\bospi\b",
)  # fmt: skip
RESERVED_NATURAL = (
    r"correlates of war", r"national material capabilities", r"\bqcew\b",
    r"quarterly census of employment and wages", r"reg sho", r"short sale volume",
    r"data expo 2009", r"airline on-?time", r"on-?time performance",
)  # fmt: skip


def _any(patterns: Iterable[str], text: str) -> bool:
    return any(re.search(p, text, re.IGNORECASE) for p in patterns)


def reserved(name: str, text: str) -> str | None:
    """The section 6 / A2 / A11 reason that names this dataset, or None."""
    if normalise(name) in PROJECT_USED_NAMES or _any(PROJECT_USED_SERIES, text):
        return "project_used"
    if _any(RESERVED_HELD_OUT_3, text):
        return "reserved_held_out_3"
    if _any(RESERVED_NATURAL, text):
        return "reserved_natural_experiments"
    return None


# --- Section 7 licence wording ----------------------------------------------

OPEN_LICENCE = re.compile(
    r"\b(cc0|cczero|cc[- ]?by|creative commons|odbl|open data commons|pddl|public domain|"
    r"mit|apache|gpl)\b",
    re.IGNORECASE,
)


def licence(name: str | None, source: str) -> dict:
    """The licence as stated, with `unclear` unless it names an open licence.

    A bare "Public" (OpenML's default) is unclear, as registry 1.0.0 recorded it.
    """
    stated = (name or "").strip()
    return {
        "name": stated or "unknown",
        "unclear": not OPEN_LICENCE.search(stated),
        "source": source,
    }


# --- Section 8 / A13: domain --------------------------------------------------

DOMAIN_ORDER = (
    "sports", "health", "education", "transport", "environment", "business", "economics",
)  # fmt: skip


def domain(text: str, rules: dict[str, str]) -> str:
    for label in DOMAIN_ORDER:
        if label in rules and re.search(rules[label], text, re.IGNORECASE):
            return label
    return "other"


# --- plan_draft.md 2.2: the split -------------------------------------------


def _digest(text: str) -> int:
    return int(hashlib.sha256(text.encode()).hexdigest(), 16)


def split(strata: dict[str, list[str]], seed: int = SEED) -> dict[str, str]:
    """Half of every candidate id, by the rule of plan_draft.md section 2.2."""
    halves: dict[str, str] = {}
    for stratum, ids in strata.items():
        ordered = sorted(ids, key=lambda i: hashlib.sha256(f"{seed}:{i}".encode()).hexdigest())
        first = "A" if _digest(f"{seed}:{stratum}") % 2 == 0 else "B"
        second = "B" if first == "A" else "A"
        for position, ident in enumerate(ordered):
            halves[ident] = first if position % 2 == 0 else second
    return halves


# --- Supplement S2.2: a target the page names ----------------------------------

FORWARD_CUES = (
    ("target",),
    ("label",),
    ("outcome",),
    ("dependent", "variable"),
    ("response", "variable"),
)
BACK_CUES = FORWARD_CUES
NAMED_COLUMN = frozenset({"target", "label", "outcome"})
WINDOW = 6


def tokens(text: object) -> list[str]:
    return [t for t in normalise(text).split("_") if t]


def _is_cue_word(token: str) -> bool:
    return token.startswith(("predict", "forecast"))


def _cue_spans(
    words: list[str], cues: Sequence[tuple[str, ...]], verbs: bool
) -> list[tuple[int, int]]:
    spans = []
    for i, word in enumerate(words):
        if verbs and _is_cue_word(word):
            spans.append((i, i + 1))
        for cue in cues:
            if tuple(words[i : i + len(cue)]) == cue:
                spans.append((i, i + len(cue)))
    return spans


def page_has_cue(text: str) -> bool:
    """S2.2 rule 1: the page text contains a target cue."""
    return bool(_cue_spans(tokens(text), FORWARD_CUES, verbs=True))


def _occurrences(words: list[str], phrase: list[str]) -> list[int]:
    n = len(phrase)
    return [i for i in range(len(words) - n + 1) if words[i : i + n] == phrase]


def _named_by_text(words: list[str], phrase: list[str]) -> bool:
    forward = _cue_spans(words, FORWARD_CUES, verbs=True)
    back = _cue_spans(words, BACK_CUES, verbs=False)
    for start in _occurrences(words, phrase):
        if any(end <= start < end + WINDOW for _, end in forward):
            return True
        after = start + len(phrase)
        if any(after <= cue_start < after + WINDOW for cue_start, _ in back):
            return True
    return False


def named_targets(text: str, columns: Sequence[str], keys: Iterable[str]) -> list[tuple[str, str]]:
    """S2.2 rule 2: (column, basis) for every column the page names as the target."""
    words = tokens(text)
    excluded = set(keys)
    found = []
    for column in columns:
        phrase = tokens(column)
        if column in excluded or never(normalise(column)) or not phrase:
            continue
        if len(phrase) == 1 and len(phrase[0]) <= 2:
            continue
        if normalise(column) in NAMED_COLUMN:
            found.append((column, "page:column_name"))
        elif _named_by_text(words, phrase):
            found.append((column, "page:named"))
    return found
