"""Optional dependencies, and what to say when one is missing.

The base install is numpy and pandas. paneldx is run before a modelling stack
is chosen, so anything that needs scikit-learn is an extra, imported only when
the caller asks for it. No 0.6.0 check uses scikit-learn: the `ml` extra is
reserved for the non-linear target reconstruction planned for 0.7.0.

A missing extra is not a crash. `import paneldx` always works, and the check
that needed the extra abstains with the command that would install it, which is
the same abstention the protocol requires for too little data.
"""

from __future__ import annotations

from importlib import import_module
from types import ModuleType

# extra name -> the modules it provides, and why paneldx needs them.
EXTRAS: dict[str, dict[str, str]] = {
    "ml": {
        "sklearn": "reserved for the non-linear target reconstruction and the "
        "entity-grouped and forward-time splitters planned for 0.7.0; no 0.6.0 "
        "check uses it",
    },
    "excel": {"openpyxl": "reading .xlsx panels from the CLI"},
    "parquet": {"pyarrow": "reading Parquet and Feather panels from the CLI"},
}

_PROVIDER = {module: extra for extra, modules in EXTRAS.items() for module in modules}


class MissingDependency(ImportError):
    """An optional dependency is needed for this check and is not installed.

    Subclasses ImportError so an existing `except ImportError` still catches
    it, and carries the extra so a caller can report the install command
    rather than a traceback.
    """

    def __init__(self, module: str, extra: str):
        self.module = module
        self.extra = extra
        self.install = f'pip install "paneldx[{extra}]"'
        super().__init__(
            f"{module} is needed for this check and is not installed. "
            f"Install it with: {self.install}"
        )


def require(module: str) -> ModuleType:
    """Import an optional module, or raise `MissingDependency`."""
    extra = _PROVIDER.get(module)
    if extra is None:
        raise KeyError(f"{module!r} is not a declared optional dependency")
    try:
        return import_module(module)
    except ImportError as error:
        raise MissingDependency(module, extra) from error


def available(extra: str) -> bool:
    """Whether every module an extra provides can be imported."""
    if extra not in EXTRAS:
        raise KeyError(f"{extra!r} is not a declared extra; known: {', '.join(sorted(EXTRAS))}")
    for module in EXTRAS[extra]:
        try:
            import_module(module)
        except ImportError:
            return False
    return True


def installed() -> dict[str, bool]:
    """Which extras are usable in this environment."""
    return {extra: available(extra) for extra in sorted(EXTRAS)}


def install_hint(extra: str) -> str:
    return f'pip install "paneldx[{extra}]"'
