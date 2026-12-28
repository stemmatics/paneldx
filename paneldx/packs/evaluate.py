"""Run a pack's rules on a panel under a key, and say what each one found.

Every rule is counted the same way: how many units it could check (entities,
steps between consecutive observations, or rows), how many broke it, and which
entities those were. The count becomes an outcome by the lines in
docs/domain-packs.md:

- `held`: the rate is at or below the warning line.
- `warning`: above the warning line - the larger of the policy's tolerance for
  a declared column, twice the rate the rule's source states for its own
  population, and the measured natural rate's upper bound.
- `contradiction`: above twice the measured natural rate's upper bound (and the
  tolerance), with a binomial test against that bound at the policy's alpha.
  Only a rule whose natural rate was measured on development data can reach
  it; until then the most a rule can say is `warning`.
- `too_few`: fewer units than the policy needs to read a rate at all.
- `not_run`: a role was not matched, or the periods cannot be read as dates.
- `flagged`: a code-change registry found a documented change in the span.

Nothing here decides a verdict; `paneldx.keys` reads these outcomes.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from ..active_anchor import binomial_tail
from .codes import REUSE, CodeEvent, Registry, registry
from .matching import Match, match_pack, parse_dates, resolve_map
from .rules import (
    CATEGORY,
    CODE,
    DATE,
    ENTITY,
    IDENTIFIER,
    ROW,
    TIME,
    YEAR,
    CodeChange,
    DeltaLimit,
    Invariant,
    Monotone,
    Ordering,
    Pack,
    Role,
    Rule,
)

HELD = "held"
WARNING = "warning"
CONTRADICTION = "contradiction"
TOO_FEW = "too_few"
NOT_RUN = "not_run"
FLAGGED = "flagged"

EXPLICIT = "explicit"
AUTOMATIC = "auto"

ENTITIES = "entities"
STEPS = "steps"
ROWS = "rows"
CODES = "codes"

_EXAMPLES = 10
_DAY = pd.Timedelta(days=1)


@dataclass
class RuleResult:
    """What one rule found."""

    rule: str
    kind: str
    description: str
    source: str
    columns: dict[str, str]
    key_dependent: bool
    outcome: str
    unit: str = ENTITIES
    checked: int = 0
    violations: int = 0
    warn_line: float = float("nan")
    contradiction_line: float | None = None
    p_value: float | None = None
    natural: str = "not measured on development data"
    examples: list[str] = field(default_factory=list)
    note: str = ""

    @property
    def rate(self) -> float:
        return self.violations / self.checked if self.checked else float("nan")

    def summary(self) -> str:
        """One line for the text report."""
        if self.outcome == NOT_RUN:
            return f"not run - {self.note}"
        if self.outcome == FLAGGED:
            return f"{self.violations} of {self.checked} codes touched by a documented change"
        counted = f"{self.violations:,} of {self.checked:,} {self.unit} ({self.rate:.1%})"
        if self.outcome == TOO_FEW:
            return f"{counted}; too few {self.unit} to read a rate"
        line = f"warning line {self.warn_line:.1%}"
        if self.contradiction_line is not None:
            line += f", contradiction line {self.contradiction_line:.1%}"
        return f"{counted}; {self.outcome} ({line}; natural rate {self.natural})"

    def to_dict(self) -> dict:
        def finite(value):
            return None if value is None or not np.isfinite(value) else float(value)

        return {
            "rule": self.rule,
            "kind": self.kind,
            "description": self.description,
            "source": self.source,
            "columns": dict(self.columns),
            "key_dependent": self.key_dependent,
            "outcome": self.outcome,
            "unit": self.unit,
            "checked": self.checked,
            "violations": self.violations,
            "rate": finite(self.rate),
            "warn_line": finite(self.warn_line),
            "contradiction_line": finite(self.contradiction_line),
            "p_value": finite(self.p_value),
            "natural_rate": self.natural,
            "examples": list(self.examples),
            "note": self.note or None,
        }


@dataclass
class PackRun:
    """One pack applied to one key: what matched, and what each rule found."""

    pack: str
    version: str
    title: str
    applied: str
    matches: dict[str, Match]
    results: list[RuleResult]

    def to_dict(self) -> dict:
        return {
            "pack": self.pack,
            "version": self.version,
            "title": self.title,
            "applied": self.applied,
            "roles": {
                role: {
                    "column": m.column,
                    "how": m.how or None,
                    "candidates": list(m.candidates),
                    "note": m.note or None,
                }
                for role, m in self.matches.items()
            },
            "rules": [r.to_dict() for r in self.results],
        }


@dataclass
class PackReport:
    """Every pack that ran on a key."""

    runs: list[PackRun] = field(default_factory=list)

    def _results(self, outcome: str, key_dependent: bool) -> list[RuleResult]:
        return [
            r
            for run in self.runs
            for r in run.results
            if r.outcome == outcome and r.key_dependent == key_dependent
        ]

    @property
    def contradictions(self) -> list[RuleResult]:
        return self._results(CONTRADICTION, True)

    @property
    def warnings(self) -> list[RuleResult]:
        """Key-dependent rules over their warning line."""
        return self._results(WARNING, True)

    @property
    def data_quality(self) -> list[RuleResult]:
        """Row-level rules over their warning line. They say nothing about the key."""
        return self._results(WARNING, False)

    @property
    def code_changes(self) -> list[RuleResult]:
        return self._results(FLAGGED, False)

    def to_dict(self) -> dict:
        return {"runs": [run.to_dict() for run in self.runs]}


# --- the panel, prepared once ---------------------------------------------


@dataclass
class _Panel:
    work: pd.DataFrame
    entity: np.ndarray
    labels: np.ndarray
    order: np.ndarray
    position: np.ndarray
    start: pd.Series | None
    end: pd.Series | None
    time_note: str


def _year_bounds(years: pd.Series) -> tuple[pd.Series, pd.Series]:
    whole = pd.to_numeric(years, errors="coerce").round()
    start = pd.to_datetime(whole.astype("Int64").astype("string") + "-01-01", errors="coerce")
    end = start + pd.offsets.YearEnd(0) + pd.Timedelta(hours=23, minutes=59, seconds=59)
    return start, end


def _period_bounds(time: pd.Series) -> tuple[pd.Series | None, pd.Series | None, str]:
    """Each row's period as a start and an end date, or why it cannot be."""
    if pd.api.types.is_datetime64_any_dtype(time):
        stamps = pd.to_datetime(time)
        return stamps, stamps, ""
    numeric = pd.to_numeric(time, errors="coerce")
    whole = numeric.notna().all() and (numeric == numeric.round()).all()
    if whole and numeric.between(1800, 2100).all():
        start, end = _year_bounds(numeric)
        return start, end, ""
    if pd.api.types.is_numeric_dtype(time):
        return None, None, "the period column holds numbers that are not years"
    parsed = parse_dates(time)
    if parsed.notna().mean() >= 0.9:
        return parsed, parsed, ""
    return None, None, "the period column cannot be read as dates"


def _panel(df: pd.DataFrame, key: Sequence[str], time_col: str) -> _Panel:
    work = df.dropna(subset=[*key, time_col]).reset_index(drop=True)
    entity = work.groupby(list(key), sort=False, dropna=False).ngroup().to_numpy()
    labels = (
        work[list(key)].astype("string").agg("|".join, axis=1)
        if len(key) > 1
        else work[key[0]].astype("string")
    ).to_numpy()
    ordered = pd.Index(np.sort(pd.unique(work[time_col].to_numpy())))
    position = ordered.get_indexer(pd.Index(work[time_col].to_numpy()))
    order = np.lexsort((np.arange(len(work)), position, entity))
    start, end, note = _period_bounds(work[time_col])
    return _Panel(work, entity, labels, order, position, start, end, note)


def _label(panel: _Panel, codes: np.ndarray) -> list[str]:
    first = pd.Series(panel.labels).groupby(panel.entity).first()
    return [str(first[c]) for c in codes[:_EXAMPLES]]


# --- values ------------------------------------------------------------------


def _identifier_text(value: object) -> str:
    """40730, 40730.0 and " 40730" are one identifier."""
    if isinstance(value, float | np.floating) and float(value).is_integer():
        return str(int(value))
    return str(value).strip()


def _canonical(values: pd.Series, role: Role) -> pd.Series:
    """One spelling per value, so a change of format is not read as a change."""
    if role.kind == DATE:
        return pd.Series(parse_dates(values).dt.normalize(), index=values.index)
    if role.kind == CODE:
        return values.map(registry(role.registry).normalise, na_action="ignore")
    if role.kind == IDENTIFIER:
        return values.map(_identifier_text, na_action="ignore")
    if role.kind == CATEGORY:
        lowered = values.astype("string").str.strip().str.lower()
        return lowered.replace(dict(role.canon)) if role.canon else lowered
    if role.kind == YEAR and not pd.api.types.is_numeric_dtype(values):
        return pd.Series(parse_dates(values).dt.year, index=values.index)
    return pd.to_numeric(values, errors="coerce")


def _instants(panel: _Panel, role: Role | None, column: str | None, side: str) -> pd.Series:
    """A role (or the period) as datetimes; years read leniently by side."""
    if role is None:
        bounds = panel.start if side == "earlier" else panel.end
        assert bounds is not None
        return bounds
    assert column is not None
    values = panel.work[column]
    if role.kind == YEAR and pd.api.types.is_numeric_dtype(values):
        start, end = _year_bounds(values)
        return start if side == "earlier" else end
    return parse_dates(values)


# --- one counter per rule kind -----------------------------------------------


@dataclass
class _Tally:
    unit: str
    checked: int = 0
    violators: np.ndarray = field(default_factory=lambda: np.array([], dtype=int))
    violations: int = 0
    examples: list[str] = field(default_factory=list)
    note: str = ""


def _invariant(panel: _Panel, roles: dict, columns: dict, rule: Invariant) -> _Tally:
    values = _canonical(panel.work[columns[rule.role]], roles[rule.role])
    grouped = pd.Series(values.to_numpy(), index=panel.entity).groupby(level=0)
    seen, distinct = grouped.count(), grouped.nunique()
    checked = seen[seen >= 2].index
    broken = distinct.loc[checked][distinct.loc[checked] > 1].index.to_numpy()
    return _Tally(ENTITIES, len(checked), broken, len(broken))


def _steps(panel: _Panel, values: np.ndarray, distinct_periods: bool) -> tuple[np.ndarray, ...]:
    """Consecutive observations of one entity: (first rows, second rows)."""
    ent = panel.entity[panel.order]
    same = ent[1:] == ent[:-1]
    if distinct_periods:
        pos = panel.position[panel.order]
        same &= pos[1:] != pos[:-1]
    v = values[panel.order]
    same &= np.isfinite(v[1:]) & np.isfinite(v[:-1])
    first, second = panel.order[:-1][same], panel.order[1:][same]
    return first, second


def _monotone(panel: _Panel, roles: dict, columns: dict, rule: Monotone) -> _Tally:
    values = pd.to_numeric(panel.work[columns[rule.role]], errors="coerce").to_numpy(float)
    first, second = _steps(panel, values, distinct_periods=True)
    falls = values[second] < values[first]
    broken = np.unique(panel.entity[first[falls]])
    return _Tally(STEPS, len(first), broken, int(falls.sum()))


def _decimal_years(stamps: pd.Series) -> np.ndarray:
    """Calendar years as numbers: 2011-01-01 is 2011.0, mid-2011 about 2011.5.

    Elapsed time is measured in these rather than in days over 365.25, so two
    annual periods are exactly one year apart and a rule with a tolerance of
    one year is not broken by the quarter day in between.
    """
    year = stamps.dt.year.to_numpy(float)
    length = np.where(stamps.dt.is_leap_year.to_numpy(), 366.0, 365.0)
    day = stamps.dt.day_of_year.to_numpy(float) - 1
    out: np.ndarray = year + day / length
    return out


def _delta(panel: _Panel, roles: dict, columns: dict, rule: DeltaLimit) -> _Tally:
    if rule.needs_dates and panel.start is None:
        return _Tally(STEPS, note=panel.time_note)
    values = pd.to_numeric(panel.work[columns[rule.role]], errors="coerce").to_numpy(float)
    first, second = _steps(panel, values, distinct_periods=False)
    change = values[second] - values[first]
    keep = np.ones(len(first), dtype=bool)
    years = np.zeros(len(first))
    if panel.start is not None and rule.needs_dates:
        stamps = panel.start.to_numpy()
        days = (stamps[second] - stamps[first]) / np.timedelta64(1, "D")
        decimal = _decimal_years(panel.start)
        years = decimal[second] - decimal[first]
        if rule.window_days is not None:
            keep &= days <= rule.window_days
    if rule.relative:
        keep &= values[first] != 0
        change = np.divide(change, np.abs(values[first]), where=keep, out=np.zeros_like(change))
    deviation = change - rule.expected_per_year * years
    outside = keep & ((deviation < rule.low - 1e-9) | (deviation > rule.high + 1e-9))
    broken = np.unique(panel.entity[first[outside]])
    return _Tally(STEPS, int(keep.sum()), broken, int(outside.sum()))


def _ordering(panel: _Panel, roles: dict, columns: dict, rule: Ordering) -> _Tally:
    if TIME in (rule.earlier, rule.later) and panel.start is None:
        return _Tally(ROWS if rule.scope == ROW else ENTITIES, note=panel.time_note)
    early = _instants(panel, roles.get(rule.earlier), columns.get(rule.earlier), "earlier")
    late = _instants(panel, roles.get(rule.later), columns.get(rule.later), "later")
    slack = pd.Timedelta(days=rule.tolerance_days)
    frame = pd.DataFrame({"e": early.to_numpy(), "l": late.to_numpy(), "ent": panel.entity})
    if rule.scope == ROW:
        both = frame.dropna(subset=["e", "l"])
        bad = both[both["e"] > both["l"] + slack]
        return _Tally(ROWS, len(both), np.unique(bad["ent"]), len(bad))
    if rule.scope == ENTITY:
        span = frame.groupby("ent").agg(e=("e", "max"), l=("l", "min")).dropna()
        bad = span[span["e"] > span["l"] + slack]
        return _Tally(ENTITIES, len(span), bad.index.to_numpy(), len(bad))
    # Sequence: one record per distinct (earlier, later), ordered by `later`.
    stays = frame.dropna(subset=["e", "l"]).drop_duplicates().sort_values(["ent", "l", "e"])
    previous = stays.groupby("ent")["e"].shift()
    paired = previous.notna()
    bad = stays[paired & (stays["l"] < previous - slack)]
    return _Tally(STEPS, int(paired.sum()), np.unique(bad["ent"]), len(bad))


Span = dict[str, tuple[pd.Timestamp, pd.Timestamp]]


def _code_changes(panel: _Panel, roles: dict, columns: dict, rule: CodeChange) -> _Tally:
    if panel.start is None:
        return _Tally(CODES, note=panel.time_note)
    codes: Registry = registry(rule.registry)
    values = panel.work[columns[rule.role]].map(codes.normalise, na_action="ignore")
    frame = pd.DataFrame({"code": values.to_numpy(), "t": panel.start.to_numpy()}).dropna()
    bounds = frame.groupby("code")["t"].agg(["min", "max"])
    span: Span = {
        str(code): (pd.Timestamp(row["min"]), pd.Timestamp(row["max"]))
        for code, row in bounds.iterrows()
    }
    flags = [flag for event in codes.events for flag in _event_flags(event, span)]
    touched = sorted({code for code, _ in flags})
    examples = [text for _, text in flags][:_EXAMPLES]
    return _Tally(CODES, len(span), np.array([], dtype=int), len(touched), examples)


def _across(span: Span, code: str, when: pd.Timestamp) -> bool:
    """Whether the code is observed both before and from `when`."""
    return code in span and span[code][0] < when <= span[code][1]


def _changed_meaning(event: CodeEvent, span: Span, when: pd.Timestamp) -> list[tuple[str, str]]:
    codes = event.before if event.kind == REUSE else event.continuing
    verb = "is reused" if event.kind == REUSE else "continues but changes meaning"
    return [
        (code, f"{code} {verb} on {event.date}: {event.note}")
        for code in codes
        if _across(span, code, when)
    ]


def _retired(event: CodeEvent, span: Span, when: pd.Timestamp) -> list[tuple[str, str]]:
    out = []
    heirs = [c for c in event.new if c in span and span[c][1] >= when]
    for code in (c for c in event.retired if c in span):
        first, last = span[code]
        if last > when:
            out.append((code, f"{code} is used after it was retired on {event.date}: {event.note}"))
        if heirs and first < when:
            joined = ", ".join(heirs)
            out.append(
                (code, f"{code} -> {joined} on {event.date} ({event.note}); one unit is split "
                       f"across codes, which the key treats as different entities")
            )  # fmt: skip
    return out


def _event_flags(event: CodeEvent, span: Span) -> list[tuple[str, str]]:
    """What one dated event means for the codes this panel holds."""
    when = pd.Timestamp(event.date)
    return _changed_meaning(event, span, when) + _retired(event, span, when)


_COUNTERS: dict[str, Callable[..., _Tally]] = {
    "invariant": _invariant,
    "monotone": _monotone,
    "delta": _delta,
    "ordering": _ordering,
    "code_change": _code_changes,
}


# --- outcomes -------------------------------------------------------------


def _floor(rule: Rule, policy) -> float:
    if isinstance(rule, Monotone):
        return float(policy.monotone_violation_rate)
    return float(policy.invariant_violation_rate)


def _judge(rule: Rule, tally: _Tally, policy, result: RuleResult) -> None:
    """Turn a count into an outcome by the lines the module docstring states."""
    floor = _floor(rule, policy)
    natural = rule.natural
    result.warn_line = max(floor, 2 * rule.expected_rate, natural.upper if natural else 0.0)
    if natural is not None:
        result.natural = natural.describe()
        result.contradiction_line = max(floor, 2 * natural.upper)
    minimum = policy.minimum_entities if tally.unit == ENTITIES else policy.minimum_steps
    if tally.checked < minimum:
        result.outcome = TOO_FEW
        return
    rate = tally.violations / tally.checked
    if natural is not None and result.contradiction_line is not None:
        result.p_value = binomial_tail(tally.violations, tally.checked, natural.upper)
        if rate > result.contradiction_line and result.p_value < policy.alpha:
            result.outcome = CONTRADICTION
            return
    # Over the line, and by more than chance at that rate: one break among 38
    # entities is 2.6%, over a 2% line, and is what a 2% rate gives half the time.
    over = rate > result.warn_line and (
        binomial_tail(tally.violations, tally.checked, result.warn_line) < policy.alpha
    )
    result.outcome = WARNING if over else HELD


def _run_rule(panel: _Panel, pack: Pack, matches: dict[str, Match], rule: Rule, policy):
    columns = {r: str(matches[r].column) for r in rule.roles if matches[r].matched}
    result = RuleResult(
        rule=rule.id,
        kind=rule.kind,
        description=rule.description,
        source=str(rule.source),
        columns=columns,
        key_dependent=rule.key_dependent,
        outcome=NOT_RUN,
    )
    missing = [r for r in rule.roles if not matches[r].matched]
    if missing:
        result.note = "no column for " + ", ".join(missing)
        return result
    roles = {name: pack.role(name) for name in rule.roles}
    tally = _COUNTERS[rule.kind](panel, roles, columns, rule)
    result.unit, result.checked, result.violations = tally.unit, tally.checked, tally.violations
    result.examples = tally.examples or _label(panel, tally.violators)
    if tally.note:
        result.note = tally.note
        return result
    if isinstance(rule, CodeChange):
        result.outcome = FLAGGED if tally.violations else HELD
        return result
    _judge(rule, tally, policy, result)
    return result


def run_packs(
    df: pd.DataFrame,
    key: Sequence[str],
    time_col: str,
    packs: Sequence[Pack],
    *,
    pack_map=None,
    policy,
    applied: str = EXPLICIT,
) -> PackReport:
    """Apply every pack to `df` under `key`; nothing about the verdict changes here."""
    key = list(key)
    mapping = resolve_map(pack_map, packs, df.columns)
    panel = _panel(df, key, time_col)
    report = PackReport()
    for pack in packs:
        matches = match_pack(df, pack, key, time_col, mapping.get(pack.name))
        results = [_run_rule(panel, pack, matches, rule, policy) for rule in pack.rules]
        report.runs.append(PackRun(pack.name, pack.version, pack.title, applied, matches, results))
    return report
