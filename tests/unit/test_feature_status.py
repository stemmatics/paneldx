"""The validation state of every user-facing capability, checked against the code.

`validation/feature_status.json` registers every public name (`paneldx.__all__`
and the public submodules it lists), every CLI subcommand and option, and every
verdict reason, with a status (`validated`, `development`, `experimental`), a
default (`on` or `off`) and the evidence behind the status. These tests hold the
register and the code to each other:

- nothing user-facing is missing from it, and nothing in it is missing from the
  code;
- every evidence path exists;
- every recorded default is what the code actually does: keyword, dataclass and
  argparse defaults are read from the code, and whether a function or class
  runs by default is observed by tracing the default invocations;
- an `experimental` capability is off by default. Where it is not, the case is
  a known finding, marked xfail(strict=True) with its reason, so it shows in
  every run and fails loudly once the code or the register changes. A
  `development` capability whose own preregistered default-on criterion failed
  stays a finding the same way until its default changes.
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import dataclasses
import hashlib
import importlib
import inspect
import io
import json
import sys
import typing
from collections.abc import Callable, Iterator
from pathlib import Path
from types import CodeType
from typing import Any

import numpy as np
import pandas as pd
import pytest

import paneldx
from paneldx import cli, status
from tests.factories import make_panel

ROOT = Path(__file__).resolve().parents[2]
REGISTER = ROOT / "validation" / "feature_status.json"
STATUSES = ("validated", "development", "experimental")
DEFAULTS = ("on", "off")
UNSET = (None, False)
# Subcommands a user runs as the standard path; the others are asked for by name.
STANDARD_COMMANDS = {"audit"}
# Modules that only read or word a reason. A reason named nowhere else is never
# assigned by any code path.
REASON_READERS = {"status.py", "describe.py", "verify.py", "report.py"}

# Experimental capabilities that run by default. Each is a finding: the
# behaviour is left as it is and the case is reported here rather than fixed.
_PACK_MAP = (
    "`paneldx audit` parses the (absent) --pack-map on every run; with no map it "
    "returns {} and nothing else happens. Recorded for completeness."
)
KNOWN_ON_BY_DEFAULT = {
    "api:paneldx.packs.parse_pack_map": _PACK_MAP,
}


def _load_register() -> dict[str, Any]:
    register: dict[str, Any] = json.loads(REGISTER.read_text(encoding="utf-8"))
    return register


REGISTRY = _load_register()
CAPABILITIES: list[dict[str, Any]] = REGISTRY["capabilities"]
BY_ID = {cap["id"]: cap for cap in CAPABILITIES}


def _ids(predicate: Callable[[dict[str, Any]], bool]) -> list[str]:
    return [cap["id"] for cap in CAPABILITIES if predicate(cap)]


def _resolve(target: str) -> Any:
    """`package.module:attribute` to the object it names."""
    module, _, name = target.partition(":")
    obj: Any = importlib.import_module(module)
    for part in name.split("."):
        obj = getattr(obj, part)
    return obj


# --- what the code exposes ---------------------------------------------------


def _public_names(module_name: str) -> set[str]:
    """`__all__` where the module declares it, else every function and class it
    defines whose name does not start with an underscore."""
    module = importlib.import_module(module_name)
    if hasattr(module, "__all__"):
        return set(module.__all__)
    return {
        name
        for name, obj in vars(module).items()
        if not name.startswith("_")
        and (inspect.isfunction(obj) or inspect.isclass(obj))
        and getattr(obj, "__module__", None) == module_name
    }


class _ParserBuilt(Exception):
    def __init__(self, parser: argparse.ArgumentParser):
        super().__init__("parser built")
        self.parser = parser


def _cli_parser(monkeypatch: pytest.MonkeyPatch) -> argparse.ArgumentParser:
    """The parser `paneldx.cli.main` builds, caught before it parses anything."""

    def capture(self: argparse.ArgumentParser, *args: object, **kwargs: object) -> None:
        raise _ParserBuilt(self)

    with monkeypatch.context() as patch:
        patch.setattr(argparse.ArgumentParser, "parse_args", capture)
        with pytest.raises(_ParserBuilt) as built:
            cli.main([])
    return built.value.parser


def _subcommands(parser: argparse.ArgumentParser) -> dict[str, argparse.ArgumentParser]:
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            return dict(action.choices)
    raise AssertionError("paneldx.cli.main defines no subcommands")


def _options(sub: argparse.ArgumentParser) -> dict[str, argparse.Action]:
    """Each option by its first long name, help excluded."""
    return {
        next(o for o in action.option_strings if o.startswith("--")): action
        for action in sub._actions
        if action.option_strings and not isinstance(action, argparse._HelpAction)
    }


# --- what runs by default ------------------------------------------------------


def _traced(run: Callable[[], object]) -> set[CodeType]:
    """Every Python code object entered while `run` runs."""
    seen: set[CodeType] = set()

    def profiler(frame: Any, event: str, arg: object) -> None:
        if event == "call":
            seen.add(frame.f_code)

    previous = sys.getprofile()
    sys.setprofile(profiler)
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            run()
    finally:
        sys.setprofile(previous)
    return seen


def _damaged(df: pd.DataFrame) -> pd.DataFrame:
    """A fifth of the IDs relabelled among themselves from period 4 on."""
    rng = np.random.default_rng(7)
    out = df.copy()
    ids = out["uid"].unique()
    moved = rng.choice(ids, size=len(ids) // 5, replace=False)
    relabel = dict(zip(moved, rng.permutation(moved), strict=True))
    late = out["period"] >= 4
    out.loc[late, "uid"] = out.loc[late, "uid"].map(lambda u: relabel.get(u, u))
    return out


@pytest.fixture(scope="module")
def default_runs(tmp_path_factory: pytest.TempPathFactory) -> dict[str, set[CodeType]]:
    """Code entered by the standard path, and by each opt-in subcommand run with
    only its required arguments.

    `standard`: `audit()` with and without a key, `validate_key()` on a clean and
    a damaged panel, and `paneldx audit` with and without --key. `anchor` and
    `review`: the subcommand alone. Code that runs there without being part of
    the subcommand itself runs without the user asking for it.
    """
    tmp = tmp_path_factory.mktemp("feature_status")
    clean = make_panel(n_entities=120, n_periods=8)
    damaged = _damaged(clean)
    data = tmp / "panel.csv"
    clean.to_csv(data, index=False)
    bad = tmp / "damaged.csv"
    damaged.to_csv(bad, index=False)

    def standard() -> None:
        paneldx.audit(clean, "period")
        paneldx.audit(clean, "period", key="uid")
        paneldx.validate_key(clean, "uid", "period")
        paneldx.validate_key(damaged, "uid", "period")
        cli.main(["audit", str(data), "--time", "period"])
        cli.main(["audit", str(bad), "--time", "period", "--key", "uid"])

    def anchor() -> None:
        out = tmp / "design.json"
        cli.main(["anchor", str(bad), "--key", "uid", "--time", "period", "--out", str(out)])

    def review() -> None:
        original = cli.ask
        cli.ask = lambda prompt="": ""
        try:
            out = tmp / "review.json"
            args = ["review", str(bad), "--key", "uid", "--time", "period", "--n", "3"]
            cli.main([*args, "--out", str(out)])
        finally:
            cli.ask = original

    return {"standard": _traced(standard), "anchor": _traced(anchor), "review": _traced(review)}


def _code_objects(obj: Any) -> set[CodeType]:
    """The code a function or class runs when used. Empty for plain data."""
    if inspect.isfunction(obj):
        return {inspect.unwrap(obj).__code__}
    if not inspect.isclass(obj):
        return set()
    codes: set[CodeType] = set()
    for value in vars(obj).values():
        parts = [value.fget, value.fset, value.fdel] if isinstance(value, property) else [value]
        for part in parts:
            func = part.__func__ if isinstance(part, staticmethod | classmethod) else part
            if inspect.isfunction(func):
                codes.add(func.__code__)
    return codes


def _runs_by_default(check: dict[str, Any], target: str | None, runs: dict) -> bool:
    targets = check.get("targets") or [target]
    codes = set().union(*(_code_objects(_resolve(t)) for t in targets))
    assert codes, f"{targets} hold no code to trace; register them with `follows`"
    own = check.get("entry_point") or []
    own = [own] if isinstance(own, str) else own
    return any(codes & seen for name, seen in runs.items() if name not in own)


# --- reading a recorded default from the code -----------------------------------


def _parameter_default(check: dict[str, Any]) -> Any:
    parameter = inspect.signature(_resolve(check["target"])).parameters[check["param"]]
    assert parameter.default is not inspect.Parameter.empty, f"{check} has no default"
    return parameter.default


def _field_default(check: dict[str, Any]) -> Any:
    fields = {f.name: f for f in dataclasses.fields(_resolve(check["target"]))}
    return fields[check["field"]].default


def _argparse_default(check: dict[str, Any], parser: argparse.ArgumentParser) -> Any:
    sub = _subcommands(parser)[check["command"]]
    action = _options(sub)[check["option"]]
    assert action.required == check.get("required", False), check
    return action.default


def _emitted(reason: str) -> bool:
    """Whether a module that decides verdicts names the reason or its constant."""
    constant = reason.upper()
    for path in sorted((ROOT / "paneldx").rglob("*.py")):
        if path.name in REASON_READERS and path.parent.name == "paneldx":
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Name) and node.id == constant:
                return True
            if isinstance(node, ast.alias) and node.name == constant:
                return True
            if isinstance(node, ast.Constant) and node.value == reason:
                return True
    return False


def _is_on(cap: dict[str, Any], runs: dict, parser: argparse.ArgumentParser) -> bool:
    """Whether the code runs this capability without the user asking for it."""
    check = cap["default_check"]
    kind = check["type"]
    if kind == "trace":
        return _runs_by_default(check, cap.get("target"), runs)
    if kind == "entry_point":
        return check["command"] in STANDARD_COMMANDS
    if kind == "follows":
        return _is_on(BY_ID[check["capability"]], runs, parser)
    if kind in ("keyword", "dataclass_field", "argparse"):
        read = {
            "keyword": _parameter_default,
            "dataclass_field": _field_default,
            "argparse": lambda c: _argparse_default(c, parser),
        }[kind]
        actual = read(check)
        assert actual == check["value"], f"{cap.get('id', check)}: code default {actual!r}"
        if "only_with" in check:
            # A value read only when something else runs is on exactly when that is.
            gates = check["only_with"]
            return any(_is_on({"default_check": gate}, runs, parser) for gate in gates)
        return bool(check.get("unset_runs")) or actual not in UNSET
    if kind == "reason":
        if not check["gated_by"]:
            return _emitted(cap["name"])
        assert _emitted(cap["name"]), f"{cap['id']} is gated but no code path assigns it"
        return any(_is_on(BY_ID[gate], runs, parser) for gate in check["gated_by"])
    raise AssertionError(f"unknown default_check type {kind!r} on {cap['id']}")


@pytest.fixture(scope="module")
def parser() -> Iterator[argparse.ArgumentParser]:
    with pytest.MonkeyPatch.context() as patch:
        yield _cli_parser(patch)


# --- the register is complete and nothing in it is stale ------------------------


def test_the_register_is_well_formed():
    assert set(REGISTRY["status_definitions"]) == set(STATUSES)
    assert len(BY_ID) == len(CAPABILITIES), "duplicate capability ids"
    for cap in CAPABILITIES:
        assert cap["status"] in STATUSES, cap["id"]
        assert cap["default"] in DEFAULTS, cap["id"]
        assert cap["kind"] in ("api", "option", "policy", "cli", "reason", "behaviour"), cap["id"]
        assert cap["feature"] in REGISTRY["features"], cap["id"]
        assert isinstance(cap["evidence"], list), cap["id"]


def test_every_top_level_name_is_registered():
    registered = {cap["target"] for cap in CAPABILITIES if cap["kind"] == "api"}
    missing = [n for n in paneldx.__all__ if f"paneldx:{n}" not in registered]
    assert not missing, f"public names with no status: {missing}"


@pytest.mark.parametrize("module", REGISTRY["public_modules"])
def test_every_public_submodule_name_is_registered(module):
    registered = [_resolve(cap["target"]) for cap in CAPABILITIES if cap["kind"] == "api"]
    targets = {cap["target"] for cap in CAPABILITIES if cap["kind"] == "api"}
    missing = []
    for name in sorted(_public_names(module)):
        obj = getattr(importlib.import_module(module), name)
        named = f"{module}:{name}" in targets
        same_object = (inspect.isfunction(obj) or inspect.isclass(obj)) and any(
            obj is other for other in registered
        )
        if not (named or same_object):
            missing.append(name)
    assert not missing, f"{module}: public names with no status: {missing}"


def test_every_registered_name_exists():
    for cap in CAPABILITIES:
        if cap.get("target"):
            _resolve(cap["target"])
        check = cap["default_check"]
        for target in [check.get("target"), *check.get("targets", [])]:
            if target:
                _resolve(target)
        for ref in [check.get("capability"), *check.get("gated_by", [])]:
            if ref:
                assert ref in BY_ID, f"{cap['id']} refers to unregistered {ref}"


def test_every_cli_subcommand_and_option_is_registered_and_exists(parser):
    subs = _subcommands(parser)
    in_code = {f"cli:{name}" for name in subs} | {
        f"cli:{name} {option}" for name, sub in subs.items() for option in _options(sub)
    }
    registered = set(_ids(lambda c: c["kind"] == "cli"))
    assert in_code - registered == set(), "CLI options with no status"
    assert registered - in_code == set(), "registered CLI options the CLI does not have"


def test_every_verdict_reason_is_registered_and_exists():
    in_code = set(typing.get_args(status.Reason))
    registered = {cap["name"] for cap in CAPABILITIES if cap["kind"] == "reason"}
    assert in_code - registered == set(), "reasons with no status"
    assert registered - in_code == set(), "registered reasons status.Reason does not have"


def test_every_evidence_path_exists():
    missing = [
        (cap["id"], path)
        for cap in CAPABILITIES
        for path in cap["evidence"]
        if not (ROOT / path).exists()
    ]
    missing += [
        (name, path)
        for name, feature in REGISTRY["features"].items()
        for path in feature["evidence"]
        if not (ROOT / path).exists()
    ]
    assert not missing, f"evidence that is not in the repository: {missing}"


def test_status_is_backed_by_committed_results():
    """`validated` needs a committed result file and the protocol amendment or
    preregistered plan it ran under; `development` a result file or the protocol
    amendment that records the measurement."""
    for cap in CAPABILITIES:
        results = [p for p in cap["evidence"] if p.startswith("validation/results/")]
        protocol = [p for p in cap["evidence"] if p.endswith(("protocol.md", "plan.json"))]
        if cap["status"] == "validated":
            assert results, f"{cap['id']} is validated with no committed result"
            assert protocol, f"{cap['id']} is validated with no protocol or plan"
        if cap["status"] == "development":
            assert results or protocol, f"{cap['id']} is development with no record"


def test_a_capability_has_the_status_of_its_feature():
    for cap in CAPABILITIES:
        assert cap["status"] == REGISTRY["features"][cap["feature"]]["status"], cap["id"]


# --- defaults are what the code does ----------------------------------------------


@pytest.mark.parametrize("cap_id", sorted(BY_ID))
def test_the_recorded_default_is_what_the_code_does(cap_id, default_runs, parser):
    cap = BY_ID[cap_id]
    actual = "on" if _is_on(cap, default_runs, parser) else "off"
    assert actual == cap["default"], f"{cap_id}: registered {cap['default']}, code {actual}"


def _experimental_params() -> list[Any]:
    """Every experimental capability, and every known finding whatever its status."""
    params = []
    for cap_id in _ids(lambda c: c["status"] == "experimental" or c["id"] in KNOWN_ON_BY_DEFAULT):
        reason = KNOWN_ON_BY_DEFAULT.get(cap_id)
        marks = [pytest.mark.xfail(strict=True, reason=reason)] if reason else []
        params.append(pytest.param(cap_id, marks=marks, id=cap_id))
    return params


@pytest.mark.parametrize("cap_id", _experimental_params())
def test_an_experimental_capability_is_off_by_default(cap_id, default_runs, parser):
    cap = BY_ID[cap_id]
    assert not _is_on(cap, default_runs, parser), f"{cap_id} runs without being asked for"
    assert cap["default"] == "off"


def test_every_known_finding_is_registered_as_one():
    for cap_id in KNOWN_ON_BY_DEFAULT:
        cap = BY_ID[cap_id]
        assert cap["status"] in ("experimental", "development"), cap_id
        assert cap["default"] == "on", cap_id
        assert cap.get("finding"), f"{cap_id} carries no finding text in the register"
    flagged = set(_ids(lambda c: bool(c.get("finding"))))
    assert flagged == set(KNOWN_ON_BY_DEFAULT)


def test_the_break_scan_is_the_code_its_evaluation_froze():
    """`development` for the break scan rests on one frozen file; the hash says
    whether the shipped file is still that one."""
    freeze = ROOT / "validation/results/experiments/break_detector/freeze.json"
    expected = json.loads(freeze.read_text(encoding="utf-8"))["breaks_py_sha256"]
    shipped = hashlib.sha256((ROOT / "paneldx/breaks.py").read_bytes()).hexdigest()
    assert shipped == expected
