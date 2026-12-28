"""Every numeric default that can change a verdict is in validation/thresholds.json.

The registry says, for each one, why it has its value: derived, set by a recorded
experiment, a convention, an engineering budget, or not justified at all. These
tests keep the registry and the code in step, so a new threshold cannot appear
without an entry, an entry cannot outlive its threshold, and a value cannot move
without the registry moving with it.
"""

from __future__ import annotations

import ast
import dataclasses
import importlib
import inspect
import json
import re
from pathlib import Path
from typing import Any

import pytest

from paneldx import policy
from paneldx.breaks import BreakSettings
from paneldx.packs.rules import Pack

ROOT = Path(__file__).resolve().parents[2]
REGISTRY = ROOT / "validation" / "thresholds.json"
PACKAGE = ROOT / "paneldx"

BASES = {"derivation", "experiment", "convention", "engineering", "unjustified"}

# Settings classes whose every field is a threshold. Every dataclass defined in
# paneldx.policy is added automatically.
SETTINGS = {"BreakSettings": BreakSettings}
# Fields of other dataclasses that act as thresholds; the rest of those classes
# describe one rule or one result.
EXTRA_FIELDS = {"Pack": (Pack, "min_signature")}

CONSTANT_NAME = re.compile(r"^_*[A-Z][A-Z0-9_]*$")
# Keyword defaults that are a seed, not a setting.
SEED_PARAMETERS = {"random_state", "seed"}

# Thresholds with no recorded justification. Adding one here is a decision a
# reviewer should see in the diff; removing one means its evidence was found or
# the threshold is gone. Keep sorted.
EXPECTED_UNJUSTIFIED = [
    "BreakSettings.id_calibration",
    "BreakSettings.macro_minimum_ids",
    "BreakSettings.max_gap",
    "BreakSettings.minimum_reference",
    "BreakSettings.minimum_side",
    "BreakSettings.null_quantile",
    "BreakSettings.score_cap",
    "BreakSettings.studentize_prior",
    "BreakSettings.window",
    "KeyValidationPolicy.duplicate_cell_rate",
    "KeyValidationPolicy.fail_contaminated_low",
    "KeyValidationPolicy.invariant_violation_rate",
    "KeyValidationPolicy.minimum_steps",
    "KeyValidationPolicy.minimum_usable_columns",
    "KeyValidationPolicy.monotone_violation_rate",
    "KeyValidationPolicy.pass_minimum_supported_columns",
    "KeyValidationPolicy.pass_supported_fraction",
    "KeyValidationPolicy.warn_contaminated_low",
    "KeyValidationPolicy.warn_discontinuous_share",
    "KeyValidationPolicy.warn_supported_fraction",
    "Pack.min_signature",
    "TrapPolicy.counter_decrease_rate",
    "TrapPolicy.deterministic_r2",
    "TrapPolicy.minimum_pairs",
    "TrapPolicy.minimum_steps",
    "TrapPolicy.moderate_persistence_r2",
    "TrapPolicy.nonlinear_minimum_entities",
    "TrapPolicy.reconstructible_r2",
    "TrapPolicy.rows_per_feature",
    "TrapPolicy.strong_persistence_r2",
    "paneldx.active_anchor.DEFAULT_UNIFORM_SHARE",
    "paneldx.active_anchor.estimate(source_error)",
    "paneldx.active_anchor.estimate(verify_share)",
    "paneldx.anchor.DEFAULT_SOURCE_ERROR",
    "paneldx.anchor.DEFAULT_VERIFY_SHARE",
    "paneldx.breaks._ID_CALIBRATION_TOP",
    "paneldx.breaks._TAIL_99_MINIMUM",
    "paneldx.breaks._TAIL_TOP",
    "paneldx.breaks._TAIL_TOP_DATES",
    "paneldx.breaks.empirical_null_p(level)",
    "paneldx.evidence.IDENTIFIABLE_SCALE",
    "paneldx.evidence.MAX_DISTINCT_FRACTION",
    "paneldx.evidence.MIN_SCALE",
    "paneldx.evidence.NO_COMPARISON_SHARE",
    "paneldx.evidence.REFERENCE_MINIMUM_ENTITIES",
    "paneldx.fingerprints.IDENTIFIER_SHARE",
    "paneldx.fingerprints.MINIMUM_PERIODS",
    "paneldx.fingerprints.RANK_CORRELATION_THRESHOLD",
    "paneldx.keys.NEAR_FLAT_SHARE",
    "paneldx.keys.ROW_INDEX_FILL",
    "paneldx.keys.discover_keys(n_shuffles)",
    "paneldx.keys.validate_key(n_shuffles)",
    "paneldx.packs.matching.MAX_CATEGORIES",
    "paneldx.packs.matching.TYPE_SHARE",
    "paneldx.packs.matching.YEAR_RANGE",
    "paneldx.review.CONFIRMED_REAL_SHARE",
    "paneldx.review.RANDOM_SHARE",
]


def _registry() -> dict[str, Any]:
    return json.loads(REGISTRY.read_text(encoding="utf-8"))


def _entries() -> list[dict[str, Any]]:
    return list(_registry()["thresholds"])


def _excluded() -> list[dict[str, Any]]:
    return list(_registry()["not_thresholds"])


# ---------------------------------------------------------------- what the code has


def _field_classes() -> dict[str, type]:
    classes = {
        name: cls
        for name, cls in inspect.getmembers(policy, inspect.isclass)
        if dataclasses.is_dataclass(cls) and cls.__module__ == policy.__name__
    }
    return {**classes, **SETTINGS}


def _module_name(path: Path) -> str:
    parts = path.relative_to(ROOT).with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def _is_number(value: object) -> bool:
    return type(value) in (int, float)


def _literal_number(node: ast.expr) -> bool:
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        node = node.operand
    return isinstance(node, ast.Constant) and _is_number(node.value)


def _functions(tree: ast.Module) -> list[tuple[str, ast.FunctionDef]]:
    found: list[tuple[str, ast.FunctionDef]] = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            found.append((node.name, node))
        elif isinstance(node, ast.ClassDef):
            found += [
                (f"{node.name}.{item.name}", item)
                for item in node.body
                if isinstance(item, ast.FunctionDef)
            ]
    return found


def code_thresholds() -> dict[str, object]:
    """Every name the registry must account for, with its current value."""
    found: dict[str, object] = {}
    for class_name, cls in _field_classes().items():
        for field in dataclasses.fields(cls):
            found[f"{class_name}.{field.name}"] = field.default
    for label, (cls, field_name) in EXTRA_FIELDS.items():
        defaults = {f.name: f.default for f in dataclasses.fields(cls)}
        found[f"{label}.{field_name}"] = defaults[field_name]

    for path in sorted(PACKAGE.rglob("*.py")):
        module_name = _module_name(path)
        module = importlib.import_module(module_name)
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.Assign):
                targets = node.targets
            elif isinstance(node, ast.AnnAssign):
                targets = [node.target]
            else:
                continue
            for target in targets:
                if isinstance(target, ast.Name) and CONSTANT_NAME.match(target.id):
                    value = getattr(module, target.id)
                    if _is_number(value):
                        found[f"{module_name}.{target.id}"] = value
        for qualname, function in _functions(tree):
            args = function.args
            positional = args.posonlyargs + args.args
            pairs = list(
                zip(positional[len(positional) - len(args.defaults) :], args.defaults, strict=True)
            )
            pairs += [
                (arg, default)
                for arg, default in zip(args.kwonlyargs, args.kw_defaults, strict=True)
                if default is not None
            ]
            for arg, default in pairs:
                if arg.arg not in SEED_PARAMETERS and _literal_number(default):
                    found[f"{module_name}.{qualname}({arg.arg})"] = _resolve(
                        f"{module_name}.{qualname}({arg.arg})"
                    )
    return found


# --------------------------------------------------------- what a registry name means


def _import_path(dotted: str) -> object:
    """The object a dotted path names: the longest importable module, then attributes."""
    parts = dotted.split(".")
    for cut in range(len(parts), 0, -1):
        try:
            obj: object = importlib.import_module(".".join(parts[:cut]))
        except ModuleNotFoundError:
            continue
        for attribute in parts[cut:]:
            obj = getattr(obj, attribute)
        return obj
    raise LookupError(dotted)


def _resolve(name: str) -> object:
    """Current value of a registry name; raises if the name no longer exists."""
    if name.endswith(")"):
        target, parameter = name[:-1].split("(")
        signature = inspect.signature(_import_path(target))  # type: ignore[arg-type]
        default = signature.parameters[parameter].default
        if default is inspect.Parameter.empty:
            raise LookupError(f"{name} has no default")
        return default
    head, _, field_name = name.partition(".")
    classes = {**_field_classes(), **{k: v[0] for k, v in EXTRA_FIELDS.items()}}
    if head in classes:
        defaults = {f.name: f.default for f in dataclasses.fields(classes[head])}
        if field_name not in defaults:
            raise LookupError(name)
        return defaults[field_name]
    return _import_path(name)


def _comparable(value: object) -> object:
    return list(value) if isinstance(value, tuple) else value


# ----------------------------------------------------------------------- evidence


def _slug(heading: str) -> str:
    text = re.sub(r"[^\w\- ]", "", heading.strip().lower())
    return text.replace(" ", "-")


def _evidence_problem(evidence: str) -> str | None:
    path_text, _, section = evidence.partition("#")
    path = ROOT / path_text
    if path_text.startswith("validation/results/") and not (ROOT / "validation/results").is_dir():
        return None  # the sdist leaves recorded results out
    if not path.is_file():
        return f"{path_text} does not exist"
    if not section:
        return None
    if path.suffix == ".md":
        slugs = {
            _slug(match.group(1))
            for match in re.finditer(r"^#{1,6}\s+(.*)$", path.read_text(encoding="utf-8"), re.M)
        }
        return None if section in slugs else f"{path_text} has no heading #{section}"
    if path.suffix == ".json":
        keys = json.loads(path.read_text(encoding="utf-8"))
        return None if section in keys else f"{path_text} has no top-level key {section!r}"
    return f"{path_text}: a section can only name a Markdown heading or a JSON key"


# -------------------------------------------------------------------------- tests


def test_registry_names_are_unique():
    names = [e["name"] for e in _entries()] + [e["name"] for e in _excluded()]
    assert len(names) == len(set(names)), sorted({n for n in names if names.count(n) > 1})


def test_every_threshold_in_the_code_is_registered():
    registered = {e["name"] for e in _entries()} | {e["name"] for e in _excluded()}
    missing = sorted(set(code_thresholds()) - registered)
    assert not missing, (
        "Add these to validation/thresholds.json, with their basis and evidence "
        f"(or to not_thresholds if they cannot change a verdict): {missing}"
    )


def test_every_registered_name_still_exists():
    gone = []
    for entry in _entries() + _excluded():
        try:
            _resolve(entry["name"])
        except (LookupError, AttributeError, KeyError, ValueError, TypeError):
            gone.append(entry["name"])
    assert not gone, f"No longer in the code; remove from validation/thresholds.json: {gone}"


def test_registered_values_match_the_code():
    changed = {}
    for entry in _entries():
        current = _comparable(_resolve(entry["name"]))
        if current != entry["value"] or type(current) is not type(entry["value"]):
            changed[entry["name"]] = (entry["value"], current)
    assert not changed, (
        "Value changed in the code; update the registry and its basis and evidence "
        f"(registered, current): {changed}"
    )


def test_every_basis_is_allowed():
    bad = {e["name"]: e["basis"] for e in _entries() if e["basis"] not in BASES}
    assert not bad, bad
    assert set(_registry()["bases"]) == BASES


def test_evidence_paths_exist():
    problems = {}
    for entry in _entries():
        evidence = entry["evidence"]
        if evidence is None:
            if entry["basis"] != "unjustified":
                problems[entry["name"]] = "only an unjustified threshold may have no evidence"
            continue
        problem = _evidence_problem(evidence)
        if problem:
            problems[entry["name"]] = problem
    assert not problems, problems


def test_every_entry_has_a_note():
    assert all(e["note"].strip() for e in _entries())
    assert all(e["reason"].strip() for e in _excluded())


def test_unjustified_list_is_explicit():
    unjustified = sorted(e["name"] for e in _entries() if e["basis"] == "unjustified")
    assert unjustified == EXPECTED_UNJUSTIFIED, (
        "The unjustified thresholds changed. Added: "
        f"{sorted(set(unjustified) - set(EXPECTED_UNJUSTIFIED))}; removed: "
        f"{sorted(set(EXPECTED_UNJUSTIFIED) - set(unjustified))}"
    )


def test_inactive_entries_are_policy_fields():
    inactive = [e["name"] for e in _entries() if e.get("inactive")]
    assert inactive, "expected the superseded policy fields to be marked inactive"
    assert all(n.startswith("KeyValidationPolicy.") for n in inactive), inactive


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("KeyValidationPolicy.duplicate_cell_rate", 0.01),
        ("paneldx.fingerprints.RANK_CORRELATION_THRESHOLD", 0.98),
        ("paneldx.keys.validate_key(n_shuffles)", 3),
        ("BreakSettings.minimum_periods", 30),
    ],
)
def test_resolver_reads_each_name_form(name, expected):
    assert _resolve(name) == expected


def test_resolver_rejects_a_missing_name():
    with pytest.raises((LookupError, AttributeError)):
        _resolve("paneldx.fingerprints.NO_SUCH_THRESHOLD")
    with pytest.raises(LookupError):
        _resolve("KeyValidationPolicy.no_such_field")
