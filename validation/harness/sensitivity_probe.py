"""Changing one threshold inside a worker, and seeing whether a run read it.

Two jobs for validation/harness/sensitivity.py, kept apart because both touch
interpreter state rather than data.

**Patching a module constant.** A policy field is changed with
`dataclasses.replace` and passed in; nothing global moves. A module constant
(`paneldx.evidence.MIN_SCALE`) has no such door, so it is monkeypatched, and a
plain `setattr` on its module is not enough: Python binds a name in three other
places that a later `setattr` does not reach.

  * `from .evidence import MIN_SCALE` in another module copies the binding;
  * `def f(x, share=NEAR_FLAT_SHARE)` evaluates the default once, at import;
  * a class body or a module-level expression (`X = MINIMUM_STEPS + 1`)
    evaluates once, at import, into something else.

`bindings` finds all of them from the source, `patched` rewrites the first two
and restores them in a `finally`, and the third ("captured") is reported rather
than patched: what it fed is a different registered threshold, which the study
varies on its own. Every binding is checked against the registered value before
it is changed and again after it is restored, so a patch that leaked from a
previous task, or a binding this module failed to find, stops the run instead of
contaminating it.

The patch is process-local and lasts one task. Pool workers run one task at a
time, the parent process never patches, and the start method does not matter:
a forked worker inherits unpatched modules because the parent never patched.

**Reach.** A threshold no case reads cannot change a verdict, and an
"insensitive" result for it would be empty. `Reach` records, for the baseline
task only, which thresholds were read: policy fields through a recording
subclass of the policy (exact), module constants through a line tracer on the
statements that name them, and constants used as defaults through entry to the
function whose default they are. The last two are line-level, so they are an
upper bound on reads: a statement that ran may have short-circuited past the
name.
"""

from __future__ import annotations

import ast
import contextlib
import dataclasses
import functools
import importlib
import inspect
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from types import CodeType, FrameType, ModuleType
from typing import Any

import paneldx

PACKAGE = Path(paneldx.__file__).resolve().parent


# --------------------------------------------------------------------------
# Where a module constant is bound
# --------------------------------------------------------------------------


@dataclass
class Bindings:
    """Every place `module.name` is bound, read or captured in paneldx."""

    module: str
    name: str
    # (module, local name) pairs: the defining module and every `from` import.
    globals: list[tuple[str, str]] = field(default_factory=list)
    # (module, qualified function name, parameter) for a default that names it.
    defaults: list[tuple[str, str, str]] = field(default_factory=list)
    # (path, first line, last line) of every statement that reads it at run time.
    statements: list[tuple[str, int, int]] = field(default_factory=list)
    # "module:line" of every class-body or module-level expression that read it
    # once at import, other than its own definition.
    captured: list[str] = field(default_factory=list)


def module_files() -> dict[str, Path]:
    """paneldx module name -> source path."""
    out = {}
    for path in sorted(PACKAGE.rglob("*.py")):
        parts = list(path.relative_to(PACKAGE).with_suffix("").parts)
        if parts[-1] == "__init__":
            parts = parts[:-1]
        out[".".join(["paneldx", *parts])] = path
    return out


@functools.cache
def _tree(path: Path) -> ast.Module:
    return ast.parse(path.read_text())


def _from_imports(tree: ast.Module, module: str, is_package: bool) -> dict[str, tuple[str, str]]:
    """local name -> (source module, source name) for every relative `from` import."""
    package = module.split(".") if is_package else module.split(".")[:-1]
    out = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level:
            base = package[: len(package) - (node.level - 1)]
            source = ".".join(base + ([node.module] if node.module else []))
            for alias in node.names:
                out[alias.asname or alias.name] = (source, alias.name)
    return out


def _parents(tree: ast.AST) -> dict[ast.AST, ast.AST]:
    return {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}


_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


def _kind_at(current: ast.AST, parent: ast.AST) -> str | None:
    """How `parent` evaluates its child `current`, if that settles it."""
    if isinstance(parent, ast.arguments):
        return "default"
    if isinstance(parent, _FUNCTIONS):
        evaluated_at_definition = current in parent.decorator_list or current is parent.returns
        return "import" if evaluated_at_definition else "body"
    if isinstance(parent, ast.Lambda):
        return "body"
    return None


def _scope(node: ast.AST, parents: dict[ast.AST, ast.AST]) -> tuple[str, list[str], ast.stmt]:
    """How a reference is evaluated, and where.

    Returns ('default' | 'body' | 'import'), the qualified name of the
    function or class the reference sits in (for a default: the function whose
    default it is), and the statement holding it. A default of a function
    nested in another is evaluated on every call of the outer one, which reads
    the module global then, so it counts as 'body'.
    """
    kind: str | None = None
    names: list[str] = []
    functions_above = 0
    statement: ast.stmt | None = None
    current = node
    while current in parents:
        parent = parents[current]
        if statement is None and isinstance(current, ast.stmt):
            statement = current
        if kind is None:
            kind = _kind_at(current, parent)
        if isinstance(parent, (*_FUNCTIONS, ast.ClassDef)):
            names.insert(0, parent.name)
            functions_above += isinstance(parent, _FUNCTIONS)
        current = parent
    if kind == "default" and functions_above > 1:
        kind = "body"
    if statement is None:
        raise ValueError("a reference outside any statement")
    return kind or "import", names, statement


def _is_reference(
    node: ast.Name | ast.Attribute, aliases: set[str], module_aliases: set[str], name: str
) -> bool:
    if isinstance(node, ast.Name):
        return isinstance(node.ctx, ast.Load) and node.id in aliases
    return (
        node.attr == name and isinstance(node.value, ast.Name) and node.value.id in module_aliases
    )


def _references(
    tree: ast.Module, aliases: set[str], module_aliases: set[str], name: str
) -> Iterator[ast.Name | ast.Attribute]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Name | ast.Attribute) and _is_reference(
            node, aliases, module_aliases, name
        ):
            yield node


def _default_parameter(function: ast.AST | None, node: ast.AST) -> str | None:
    """The parameter whose default expression contains `node`."""
    if not isinstance(function, ast.FunctionDef | ast.AsyncFunctionDef):
        return None
    args = function.args
    positional = args.posonlyargs + args.args
    pairs = list(
        zip(positional[len(positional) - len(args.defaults) :], args.defaults, strict=True)
    )
    pairs += [(a, d) for a, d in zip(args.kwonlyargs, args.kw_defaults, strict=True) if d]
    for arg, default in pairs:
        if any(inner is node for inner in ast.walk(default)):
            return arg.arg
    return None


def _function_node(
    tree: ast.Module, qualname: list[str]
) -> ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef | None:
    body: list[ast.stmt] = tree.body
    found: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef | None = None
    for part in qualname:
        found = next(
            (
                n
                for n in body
                if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef)
                and n.name == part
            ),
            None,
        )
        if found is None:
            return None
        body = found.body
    return found


def _record(
    found: Bindings,
    module: str,
    path: Path,
    tree: ast.Module,
    node: ast.Name | ast.Attribute,
    parents: dict[ast.AST, ast.AST],
) -> None:
    kind, qualname, statement = _scope(node, parents)
    if kind == "default":
        parameter = _default_parameter(_function_node(tree, qualname), node)
        if parameter is None:
            raise ValueError(f"{module}:{node.lineno}: a default with no parameter")
        found.defaults.append((module, ".".join(qualname), parameter))
    elif kind == "body":
        end = statement.end_lineno or statement.lineno
        found.statements.append((str(path), statement.lineno, end))
    else:
        found.captured.append(f"{module}:{node.lineno}")


def bindings(module: str, name: str) -> Bindings:
    """Every binding and read of `module.name` across the paneldx source."""
    files = module_files()
    if module not in files:
        raise ValueError(f"{module} is not a paneldx module")
    found = Bindings(module=module, name=name, globals=[(module, name)])
    for other, path in files.items():
        tree = _tree(path)
        imports = _from_imports(tree, other, path.name == "__init__.py")
        aliases = {local for local, src in imports.items() if src == (module, name)}
        if other == module:
            aliases.add(name)
        elif aliases:
            found.globals += [(other, alias) for alias in sorted(aliases)]
        module_aliases = {local for local, src in imports.items() if ".".join(src) == module}
        parents = _parents(tree)
        for node in _references(tree, aliases, module_aliases, name):
            _record(found, other, path, tree, node, parents)
    return found


# --------------------------------------------------------------------------
# Patching
# --------------------------------------------------------------------------


def _function(module: str, qualname: str) -> Callable[..., Any]:
    target: Any = importlib.import_module(module)
    for part in qualname.split("."):
        target = getattr(target, part)
    function: Callable[..., Any] = inspect.unwrap(target)
    return function


def _read_default(function: Callable[..., Any], parameter: str) -> Any:
    return inspect.signature(function).parameters[parameter].default


def _write_default(function: Callable[..., Any], parameter: str, value: Any) -> None:
    code = function.__code__
    kwdefaults = function.__kwdefaults__
    if kwdefaults is not None and parameter in kwdefaults:
        function.__kwdefaults__ = {**kwdefaults, parameter: value}
        return
    positional = code.co_varnames[: code.co_argcount]
    defaults = list(function.__defaults__ or ())
    index = positional.index(parameter) - (len(positional) - len(defaults))
    if index < 0:
        raise ValueError(f"{function.__qualname__}({parameter}) has no default to patch")
    defaults[index] = value
    function.__defaults__ = tuple(defaults)


def current_values(found: Bindings) -> list[Any]:
    """The value at every patchable binding, in a fixed order."""
    values = [getattr(importlib.import_module(m), local) for m, local in found.globals]
    values += [_read_default(_function(m, q), p) for m, q, p in found.defaults]
    return values


def _set_all(found: Bindings, value: Any) -> None:
    for module, local in found.globals:
        setattr(importlib.import_module(module), local, value)
    for module, qualname, parameter in found.defaults:
        _write_default(_function(module, qualname), parameter, value)


def _check(found: Bindings, expected: Any, when: str) -> None:
    values = current_values(found)
    if any(v != expected for v in values):
        raise RuntimeError(
            f"{found.module}.{found.name} {when}: bindings hold {values}, expected {expected!r}. "
            "A patch leaked or a binding was missed; refusing to continue."
        )


@contextlib.contextmanager
def patched(found: Bindings, default: Any, value: Any) -> Iterator[None]:
    """`module.name` set to `value` at every binding, for the body of the block.

    Refuses to start unless every binding holds `default`, and checks after
    restoring that they all do again.
    """
    _check(found, default, "before patching")
    try:
        _set_all(found, value)
        _check(found, value, "after patching")
        yield
    finally:
        _set_all(found, default)
        _check(found, default, "after restoring")


# --------------------------------------------------------------------------
# Reach
# --------------------------------------------------------------------------


def recording_class(cls: type, reads: set[str]) -> type:
    """A subclass of a frozen policy dataclass that notes every field read.

    `dataclasses.replace` and `isinstance` both keep working on it, so the
    engine runs exactly as it would on the plain policy. Only a read made by
    paneldx's own code counts: `replace`, `repr` and `==` read every field
    from inside the dataclasses module, and that is copying, not deciding.
    """
    names = {f.name for f in dataclasses.fields(cls)}
    prefix = cls.__name__
    package = str(PACKAGE)

    def __getattribute__(self: Any, name: str) -> Any:
        if name in names and sys._getframe(1).f_code.co_filename.startswith(package):
            reads.add(f"{prefix}.{name}")
        return object.__getattribute__(self, name)

    return type(f"Recording{prefix}", (cls,), {"__getattribute__": __getattribute__})


@dataclass
class Reach:
    """Which thresholds a block of code read, by line tracing (see module doc)."""

    # threshold -> statements naming it, and functions whose default it is
    statements: dict[str, list[tuple[str, int, int]]]
    entries: dict[str, list[CodeType]]
    reads: set[str] = field(default_factory=set)
    _lines: dict[str, dict[int, set[str]]] = field(default_factory=dict)
    _entry: dict[CodeType, set[str]] = field(default_factory=dict)
    _watch: dict[CodeType, bool] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for threshold, spans in self.statements.items():
            for path, first, last in spans:
                for line in range(first, last + 1):
                    self._lines.setdefault(path, {}).setdefault(line, set()).add(threshold)
        for threshold, codes in self.entries.items():
            for code in codes:
                self._entry.setdefault(code, set()).add(threshold)

    def _watched(self, code: CodeType) -> bool:
        if code not in self._watch:
            lines = self._lines.get(code.co_filename, {})
            self._watch[code] = bool(lines) and any(
                line in lines for _, _, line in code.co_lines() if line is not None
            )
        return self._watch[code]

    def _local(self, frame: FrameType, event: str, arg: Any) -> Callable[..., Any] | None:
        if event == "line":
            self.reads |= self._lines[frame.f_code.co_filename].get(frame.f_lineno, set())
        return self._local

    def _global(self, frame: FrameType, event: str, arg: Any) -> Callable[..., Any] | None:
        code = frame.f_code
        if code in self._entry:
            self.reads |= self._entry[code]
        return self._local if self._watched(code) else None

    @contextlib.contextmanager
    def tracing(self) -> Iterator[None]:
        previous = sys.gettrace()
        sys.settrace(self._global)
        try:
            yield
        finally:
            sys.settrace(previous)


def reach_for(constants: dict[str, Bindings]) -> Reach:
    """A tracer for these module constants (threshold name -> its bindings)."""
    statements = {name: found.statements for name, found in constants.items()}
    entries = {
        name: [_function(m, q).__code__ for m, q, _ in found.defaults]
        for name, found in constants.items()
    }
    return Reach(statements=statements, entries=entries)


def loaded(module: str) -> ModuleType:
    return importlib.import_module(module)
