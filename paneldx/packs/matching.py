"""Which column plays which role, by the user's say-so or by name and type.

Three ways a role finds its column, in this order:

1. The user mapped it (`pack_map={"dob": "birth_date"}`, `--pack-map dob=birth_date`).
   A mapped column is still type-checked; a mapping that does not fit is an
   error, not a silent skip.
2. Exactly one column's normalised name is one of the role's names or patterns
   *and* its values have the role's type. Two such columns is an ambiguity, and
   the role stays unmatched until the user says which: a guess here would
   become a verdict.
3. Nothing. The role's rules are listed as not run.

A role is never matched to the period column, and never to a key column
unless the role can be a key (a country code can; a birth date cannot).
"""

from __future__ import annotations

import re
import unicodedata
import warnings
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from fnmatch import fnmatchcase

import pandas as pd

from .codes import registry
from .rules import CATEGORY, CODE, DATE, IDENTIFIER, NUMBER, YEAR, Pack, Role

MAPPED = "mapped"
BY_NAME = "name"

# Share of sampled non-missing values that must have the role's type.
TYPE_SHARE = 0.90
SAMPLE = 500
MAX_CATEGORIES = 20
YEAR_RANGE = (1800, 2100)


@dataclass(frozen=True)
class Match:
    """What became of one role: its column, how it was found, or why not."""

    role: str
    column: str | None
    how: str = ""
    candidates: tuple[str, ...] = ()
    note: str = ""

    @property
    def matched(self) -> bool:
        return self.column is not None


def normalise_name(name: object) -> str:
    """Lower case, accents removed, runs of anything else replaced by `_`."""
    text = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode()
    return re.sub(r"[^0-9a-z]+", "_", text.lower()).strip("_")


def named_like(column: object, role: Role) -> bool:
    name = normalise_name(column)
    return name in role.names or any(fnmatchcase(name, p) for p in role.patterns)


def _sample(series: pd.Series) -> pd.Series:
    present = series.dropna()
    return present.sample(SAMPLE, random_state=0) if len(present) > SAMPLE else present


def wall_clock(stamps: pd.Series) -> pd.Series:
    """Datetimes without a time zone, so every date rule compares like with like.

    Registry events are calendar dates with no zone. A column in one zone keeps
    its own wall-clock time (the date as recorded); a column whose values carry
    different offsets has no single wall clock and is read in UTC.
    """
    if isinstance(stamps.dtype, pd.DatetimeTZDtype):
        naive: pd.Series = stamps.dt.tz_localize(None)
        return naive
    return stamps


def _text_dates(text: pd.Series) -> pd.Series:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            parsed = pd.to_datetime(text, errors="coerce")
        except ValueError:  # pandas 3 refuses mixed offsets outright
            parsed = None
        if parsed is None or parsed.dtype == object:  # older pandas: mixed offsets
            parsed = pd.to_datetime(text, errors="coerce", utc=True)
    return wall_clock(parsed)


def parse_dates(values: pd.Series) -> pd.Series:
    """Naive datetimes from strings or datetimes, NaT where a value is not a date."""
    if pd.api.types.is_datetime64_any_dtype(values):
        return wall_clock(pd.to_datetime(values))
    if pd.api.types.is_numeric_dtype(values) or pd.api.types.is_bool_dtype(values):
        return pd.Series(pd.NaT, index=values.index, dtype="datetime64[ns]")
    return _text_dates(values.astype("string"))


def _is_year(sample: pd.Series) -> bool:
    if not pd.api.types.is_numeric_dtype(sample) or pd.api.types.is_bool_dtype(sample):
        return False
    numbers = pd.to_numeric(sample, errors="coerce").dropna()
    if numbers.empty:
        return False
    low, high = YEAR_RANGE
    ok = (numbers == numbers.round()) & numbers.between(low, high)
    return bool(ok.mean() >= TYPE_SHARE)


def _share_check(share: float, why: str) -> tuple[bool, str]:
    return (True, "") if share >= TYPE_SHARE else (False, why)


def _fits_number(sample: pd.Series, role: Role) -> tuple[bool, str]:
    numeric = pd.api.types.is_numeric_dtype(sample) and not pd.api.types.is_bool_dtype(sample)
    return (True, "") if numeric else (False, "not numeric")


def _fits_year(sample: pd.Series, role: Role) -> tuple[bool, str]:
    if _is_year(sample):
        return True, ""
    share = float(parse_dates(sample).notna().mean())
    return _share_check(share, f"not years between {YEAR_RANGE[0]} and {YEAR_RANGE[1]} or dates")


def _fits_date(sample: pd.Series, role: Role) -> tuple[bool, str]:
    share = float(parse_dates(sample).notna().mean())
    return _share_check(share, f"only {share:.0%} parse as dates")


def _fits_category(sample: pd.Series, role: Role) -> tuple[bool, str]:
    n = int(sample.astype("string").str.strip().str.lower().nunique())
    return (True, "") if n <= MAX_CATEGORIES else (False, f"{n} distinct values")


def _fits_code(sample: pd.Series, role: Role) -> tuple[bool, str]:
    codes = registry(role.registry)
    share = float(pd.Series([codes.matches(v) for v in sample.unique()]).mean())
    return _share_check(share, f"not {codes.title}")


def _fits_identifier(sample: pd.Series, role: Role) -> tuple[bool, str]:
    if pd.api.types.is_bool_dtype(sample):
        return False, "boolean"
    if pd.api.types.is_numeric_dtype(sample):
        whole = bool((sample == sample.round()).all())
        return (True, "") if whole else (False, "fractional numbers")
    return True, ""


_FITS = {
    IDENTIFIER: _fits_identifier,
    NUMBER: _fits_number,
    YEAR: _fits_year,
    DATE: _fits_date,
    CATEGORY: _fits_category,
    CODE: _fits_code,
}


def fits(series: pd.Series, role: Role) -> tuple[bool, str]:
    """Whether the column's values have the role's type, and if not, why."""
    sample = _sample(series)
    if sample.empty:
        return False, "no values"
    return _FITS[role.kind](sample, role)


def _eligible(df: pd.DataFrame, role: Role, key: Sequence[str], time_col: str) -> list[str]:
    blocked = {time_col} | (set() if role.may_be_key else set(key))
    return [c for c in df.columns if c not in blocked]


def _by_name(df, role: Role, columns: Iterable[str]) -> Match:
    named = [c for c in columns if named_like(c, role)]
    if not named:
        return Match(role.name, None, note="no column with a matching name")
    typed = [c for c in named if fits(df[c], role)[0]]
    if len(typed) == 1:
        return Match(role.name, typed[0], BY_NAME, tuple(named))
    if len(typed) > 1:
        return Match(
            role.name,
            None,
            candidates=tuple(typed),
            note=f"ambiguous: {', '.join(map(str, typed))} all fit; map one with --pack-map",
        )
    why = "; ".join(f"{c}: {fits(df[c], role)[1]}" for c in named)
    return Match(role.name, None, candidates=tuple(named), note=f"named like it but {why}")


def _mapped(df, role: Role, column: str, key: Sequence[str], time_col: str) -> Match:
    if column == time_col:
        raise ValueError(f"{column!r} is the period column and cannot play {role.name!r}")
    if column in key and not role.may_be_key:
        raise ValueError(f"{column!r} is part of the key and cannot play {role.name!r}")
    ok, why = fits(df[column], role)
    if not ok:
        raise ValueError(f"{column!r} was mapped to {role.name!r} but its values do not fit: {why}")
    return Match(role.name, column, MAPPED)


def match_pack(
    df: pd.DataFrame,
    pack: Pack,
    key: Sequence[str],
    time_col: str,
    mapping: Mapping[str, str] | None = None,
) -> dict[str, Match]:
    """Every role of `pack`, matched to a column or not, with the reason.

    `mapping` is role -> column for this pack, already resolved.
    """
    mapping = dict(mapping or {})
    taken = set(mapping.values())
    out: dict[str, Match] = {}
    for role in pack.roles:
        if role.name in mapping:
            out[role.name] = _mapped(df, role, mapping[role.name], key, time_col)
            continue
        columns = [c for c in _eligible(df, role, key, time_col) if c not in taken]
        out[role.name] = _by_name(df, role, columns)
    return out


def _packs_with(target: str, packs: Sequence[Pack]) -> tuple[str, list[Pack]]:
    """The role a map entry names, and the selected packs that have it."""
    pack_name, _, role = target.rpartition(".")
    hits = [
        p
        for p in packs
        if (not pack_name or p.name == pack_name) and role in {r.name for r in p.roles}
    ]
    if not hits:
        known = sorted({f"{p.name}.{r.name}" for p in packs for r in p.roles})
        raise ValueError(f"no selected pack has a role {target!r}; known roles: {known}")
    return role, hits


def resolve_map(
    pack_map: Mapping[str, str] | None, packs: Sequence[Pack], columns: Iterable[object]
) -> dict[str, dict[str, str]]:
    """Turn the user's column -> role map into pack -> {role: column}.

    A role may be qualified (`hospital.birth_date`) or bare (`birth_date`, which
    applies to every selected pack that has that role). A role no selected pack
    knows is an error: a typo would otherwise quietly leave a rule unrun.
    """
    present = set(columns)
    out: dict[str, dict[str, str]] = {pack.name: {} for pack in packs}
    for column, target in (pack_map or {}).items():
        if column not in present:
            raise KeyError(f"--pack-map names a column not in the frame: {column!r}")
        role, hits = _packs_with(target, packs)
        for pack in hits:
            out[pack.name][role] = column
    return out


def parse_pack_map(items: Sequence[str] | None) -> dict[str, str]:
    """`["dob=birth_date", ...]` from the command line, as a dict."""
    out: dict[str, str] = {}
    for item in items or ():
        column, sep, role = item.partition("=")
        if not sep or not column or not role:
            raise ValueError(f"--pack-map takes COLUMN=ROLE, got {item!r}")
        out[column] = role
    return out
