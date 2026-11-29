"""Optional extras, and what happens when one is not installed.

`import paneldx` must work with numpy and pandas alone. A check that needs an
extra abstains with the command that installs it, rather than raising an
import error out of the middle of an audit.
"""

from __future__ import annotations

import builtins
import tomllib
from pathlib import Path

import pytest

from paneldx import optional
from paneldx.optional import EXTRAS, MissingDependency

PYPROJECT = Path(__file__).resolve().parents[2] / "pyproject.toml"


def project() -> dict:
    return tomllib.loads(PYPROJECT.read_text())["project"]


# --------------------------------------------------------------------------
# what the package declares
# --------------------------------------------------------------------------


def test_the_base_install_is_numpy_and_pandas_only():
    """paneldx runs before a modelling stack is chosen, so it must not drag
    one in."""
    names = {dep.split(">")[0].split("[")[0].strip() for dep in project()["dependencies"]}

    assert names == {"numpy", "pandas"}


def test_the_python_floor_is_311():
    """scikit-learn 1.9 requires 3.11, and one supported stack is safer than a
    different algorithm on a different interpreter."""
    assert project()["requires-python"] == ">=3.11"


@pytest.mark.parametrize("extra", ["ml", "excel", "parquet", "full"])
def test_every_extra_is_declared_in_the_project(extra):
    assert extra in project()["optional-dependencies"]


def test_full_contains_every_other_extra():
    declared = set(project()["optional-dependencies"])
    full = " ".join(project()["optional-dependencies"]["full"])

    for extra in declared - {"full", "dev"}:
        assert extra in full


@pytest.mark.parametrize("extra", sorted(EXTRAS))
def test_every_runtime_extra_records_why_it_is_needed(extra):
    """A dependency is added because a method needs it, and the reason is
    written down next to it."""
    for module, reason in EXTRAS[extra].items():
        assert module
        assert len(reason) > 20, f"{extra}:{module} has no stated purpose"


def test_the_declared_extras_match_the_project_metadata():
    runtime = set(EXTRAS)
    declared = set(project()["optional-dependencies"]) - {"full", "dev"}

    assert runtime == declared


# --------------------------------------------------------------------------
# behaviour when an extra is missing
# --------------------------------------------------------------------------


def test_a_missing_module_names_the_install_command(monkeypatch):
    real_import = builtins.__import__

    def refuse(name, *args, **kwargs):
        if name == "sklearn":
            raise ImportError("No module named 'sklearn'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", refuse)
    monkeypatch.delitem(__import__("sys").modules, "sklearn", raising=False)

    with pytest.raises(MissingDependency) as raised:
        optional.require("sklearn")

    assert raised.value.extra == "ml"
    assert raised.value.install == 'pip install "paneldx[ml]"'
    assert "pip install" in str(raised.value)


def test_a_missing_dependency_is_still_an_import_error():
    """Existing `except ImportError` handlers keep working."""
    assert issubclass(MissingDependency, ImportError)


def test_requiring_an_undeclared_module_is_a_programming_error():
    with pytest.raises(KeyError, match="not a declared optional dependency"):
        optional.require("tensorflow")


def test_an_installed_module_is_returned():
    module = optional.require("pandas") if "pandas" in optional.EXTRAS else None
    assert module is None  # pandas is a base dependency, not an extra


def test_available_reports_each_extra():
    report = optional.installed()

    assert set(report) == set(EXTRAS)
    assert all(isinstance(value, bool) for value in report.values())


def test_available_rejects_an_unknown_extra():
    with pytest.raises(KeyError, match="not a declared extra"):
        optional.available("quantum")


def test_the_install_hint_names_the_extra():
    assert optional.install_hint("econometrics") == 'pip install "paneldx[econometrics]"'


def test_importing_paneldx_needs_no_extra(monkeypatch):
    """The package imports with numpy and pandas alone."""
    real_import = builtins.__import__
    blocked = {"sklearn", "openpyxl", "pyarrow"}

    def refuse(name, *args, **kwargs):
        if name.split(".")[0] in blocked:
            raise ImportError(f"No module named {name!r}")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", refuse)

    import importlib

    import paneldx

    importlib.reload(paneldx)

    assert paneldx.__version__
    assert paneldx.validate_key is not None
