"""What a domain pack is made of: roles, rules, sources and natural rates.

A pack is a fixed, versioned set of rules about one kind of panel - patients,
laboratory results, securities, places, employees and students - written down
before any panel is evaluated with it. Each rule names the *roles* it reads
("birth_date", "death_date", "sodium") rather than columns, and each role says
how to recognise its column. Nothing here looks at data; `matching` and
`evaluate` do.

Plain dataclasses rather than YAML: the base install is numpy and pandas only,
and a pack has to be importable, typed and reviewable like any other code.
See docs/domain-packs.md for how rules map to verdicts.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# The panel's own period column, usable as a role in an ordering. As the
# earlier side of a comparison it is read at the start of its period and as
# the later side at the end, so an annual panel is never faulted for an event
# that happened partway through the year it is labelled with.
TIME = "@time"

# What a role's column must look like before it is accepted.
DATE = "date"
YEAR = "year"
NUMBER = "number"
CATEGORY = "category"
CODE = "code"
# An identifier from another system (a CIK, a PERMNO): many values, compared
# as text, so 40730 and 40730.0 are one value.
IDENTIFIER = "identifier"
KINDS = (DATE, YEAR, NUMBER, CATEGORY, CODE, IDENTIFIER)

# How an ordering is read. Only `entity` and `sequence` compare rows of one
# entity with each other, so only they can say anything about the key; a `row`
# ordering is about one record and is reported as data quality.
ROW = "row"
ENTITY = "entity"
SEQUENCE = "sequence"


@dataclass(frozen=True)
class Source:
    """Where a rule or a registry entry comes from."""

    citation: str
    url: str = ""
    note: str = ""

    def __str__(self) -> str:
        return self.citation + (f" <{self.url}>" if self.url else "")


@dataclass(frozen=True)
class NaturalRate:
    """How often the rule is broken on development panels whose key is right.

    Measured, never assumed: `rate` is the observed share, `upper` its one-sided
    95% upper bound, over `n` checked units of `measured_on`. Without one a rule
    can warn but never contradict a key (docs/domain-packs.md).
    """

    rate: float
    upper: float
    n: int
    measured_on: tuple[str, ...]
    method: str

    def describe(self) -> str:
        on = ", ".join(self.measured_on)
        return f"{self.rate:.2%} (upper {self.upper:.2%}, n={self.n:,}) on {on}"


@dataclass(frozen=True)
class Role:
    """A column a pack knows how to recognise.

    `names` are normalised column names matched exactly; `patterns` are
    fnmatch patterns on the normalised name. `canon` maps normalised spellings
    of a category onto one value, so "M" and "male" are not read as a change.
    """

    name: str
    kind: str
    names: tuple[str, ...]
    patterns: tuple[str, ...] = ()
    # A code role can be the key itself: a country panel is keyed by its code.
    may_be_key: bool = False
    # Code roles: the registry their values belong to (paneldx.packs.codes).
    registry: str = ""
    canon: tuple[tuple[str, str], ...] = ()
    description: str = ""

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise ValueError(f"role {self.name!r}: unknown kind {self.kind!r}")


@dataclass(frozen=True, kw_only=True)
class Rule:
    """Common to every rule: a stable id, a sentence, a source and a rate."""

    id: str
    description: str
    source: Source
    # Measured on development data, or None until it has been.
    natural: NaturalRate | None = None
    # A violation rate stated by the source itself, for the population it was
    # derived on (a p5/p95 delta-check limit is broken 10% of the time there by
    # construction). It raises the warning line; it never licenses a fail.
    expected_rate: float = 0.0
    kind: str = field(init=False, default="rule")

    @property
    def roles(self) -> tuple[str, ...]:
        raise NotImplementedError

    @property
    def key_dependent(self) -> bool:
        """Whether a wrong key can break this rule."""
        return True


@dataclass(frozen=True, kw_only=True)
class Invariant(Rule):
    """The role holds one value within an entity."""

    role: str
    kind: str = field(init=False, default="invariant")

    @property
    def roles(self) -> tuple[str, ...]:
        return (self.role,)


@dataclass(frozen=True, kw_only=True)
class Monotone(Rule):
    """The role never falls from one observation of an entity to the next."""

    role: str
    kind: str = field(init=False, default="monotone")

    @property
    def roles(self) -> tuple[str, ...]:
        return (self.role,)


@dataclass(frozen=True, kw_only=True)
class Ordering(Rule):
    """`earlier` is never after `later`, within `tolerance_days`.

    - `row`: in each row. Says nothing about the key.
    - `entity`: across an entity's rows - its latest `earlier` is not after its
      first `later` (no admission after the death date).
    - `sequence`: consecutive records of an entity, ordered by `later` - each
      `later` is not before the previous record's `earlier` (a stay does not
      begin before the previous one ended).
    """

    earlier: str
    later: str
    scope: str = ENTITY
    tolerance_days: float = 0.0
    kind: str = field(init=False, default="ordering")

    def __post_init__(self) -> None:
        if self.scope not in (ROW, ENTITY, SEQUENCE):
            raise ValueError(f"rule {self.id!r}: unknown scope {self.scope!r}")

    @property
    def roles(self) -> tuple[str, ...]:
        return tuple(r for r in (self.earlier, self.later) if r != TIME)

    @property
    def key_dependent(self) -> bool:
        return self.scope != ROW


@dataclass(frozen=True, kw_only=True)
class DeltaLimit(Rule):
    """The change between consecutive observations stays inside [low, high].

    The change is `later - earlier`, or that over `|earlier|` when `relative`,
    less `expected_per_year` times the years elapsed (age advances by one a
    year). `window_days` limits the check to observations at most that far
    apart, as published delta-check limits are derived over a window.
    """

    role: str
    low: float
    high: float
    relative: bool = False
    expected_per_year: float = 0.0
    window_days: float | None = None
    kind: str = field(init=False, default="delta")

    def __post_init__(self) -> None:
        if self.low > self.high:
            raise ValueError(f"rule {self.id!r}: low is above high")

    @property
    def roles(self) -> tuple[str, ...]:
        return (self.role,)

    @property
    def needs_dates(self) -> bool:
        return self.expected_per_year != 0.0 or self.window_days is not None


@dataclass(frozen=True, kw_only=True)
class CodeChange(Rule):
    """Codes in the role are checked against a dated registry of changes.

    Reports codes that were split, merged, renamed or reused inside the span
    the panel covers. A documented change is not a linkage error, so this never
    moves the key's verdict; it is listed as a finding for the analyst.
    """

    role: str
    registry: str
    kind: str = field(init=False, default="code_change")

    @property
    def roles(self) -> tuple[str, ...]:
        return (self.role,)

    @property
    def key_dependent(self) -> bool:
        return False


@dataclass(frozen=True)
class Pack:
    """A named, versioned set of roles and rules.

    `signature` names the roles whose presence makes the pack worth suggesting;
    at least `min_signature` of them must match, by name and type, before it is
    suggested, and a suggestion is never applied without being asked for.
    """

    name: str
    version: str
    title: str
    roles: tuple[Role, ...]
    rules: tuple[Rule, ...]
    signature: tuple[str, ...]
    min_signature: int = 2
    sources: tuple[Source, ...] = ()

    def __post_init__(self) -> None:
        known = {role.name for role in self.roles}
        for rule in self.rules:
            missing = [r for r in rule.roles if r not in known]
            if missing:
                raise ValueError(f"pack {self.name!r}: rule {rule.id!r} reads unknown {missing}")
        unknown = [r for r in self.signature if r not in known]
        if unknown:
            raise ValueError(f"pack {self.name!r}: signature names unknown roles {unknown}")

    def role(self, name: str) -> Role:
        for role in self.roles:
            if role.name == name:
                return role
        raise KeyError(f"pack {self.name!r} has no role {name!r}")
