"""Regression tests for repository quality-gate helpers.

The validation-data manifest and downloader have their own suite in
tests/unit/test_validation_manifest.py.
"""

from __future__ import annotations

from scripts import audit_dependencies


class FakeMetadata(dict):
    def get_all(self, key: str):
        return self.get(key)


class FakeDistribution:
    def __init__(self, name: str, version: str, requires: list[str], extras: tuple[str, ...] = ()):
        self.metadata = FakeMetadata({"Name": name, "Provides-Extra": list(extras)})
        self.version = version
        self.requires = requires


def test_shipped_closure_excludes_dev_dependencies(monkeypatch):
    distributions = {
        "paneldx": FakeDistribution(
            "paneldx",
            "0.4.0",
            [
                "numpy>=1.21",
                "openpyxl; extra == 'excel'",
                "pyarrow>=23; extra == 'parquet'",
                "pytest; extra == 'dev'",
            ],
            extras=("excel", "parquet", "dev"),
        ),
        "numpy": FakeDistribution("numpy", "2.0.0", []),
        "openpyxl": FakeDistribution("openpyxl", "3.1.5", []),
        "pyarrow": FakeDistribution("pyarrow", "23.0.1", []),
        "pytest": FakeDistribution("pytest", "9.0.0", []),
    }

    monkeypatch.setattr(audit_dependencies.metadata, "distribution", distributions.__getitem__)

    assert audit_dependencies.shipped_closure("paneldx") == {
        "numpy": "2.0.0",
        "openpyxl": "3.1.5",
        "pyarrow": "23.0.1",
    }


def test_the_repository_has_no_unsuppressed_complexity_violations():
    """The same gate CI runs, so a new over-complex function fails here first."""
    from scripts import check_complexity

    assert check_complexity.main([]) == 0


def test_the_complexity_gate_reads_its_thresholds_from_the_config(tmp_path):
    from scripts import check_complexity

    config = tmp_path / ".slopconfig.yaml"
    config.write_text(
        "patterns:\n"
        "  god_function:\n"
        "    complexity_threshold: 5\n"
        "    lines_threshold: 10\n"
        "  god_function_suppressions:\n"
        "    - a/b.py::c\n"
    )

    assert check_complexity.read_config(config) == (5, 10, {"a/b.py::c"})


def test_the_complexity_gate_needs_thresholds(tmp_path):
    import pytest

    from scripts import check_complexity

    config = tmp_path / ".slopconfig.yaml"
    config.write_text("patterns: {}\n")

    with pytest.raises(SystemExit, match="declares no god_function thresholds"):
        check_complexity.read_config(config)


# two helpers with one name


def _duplicate_top_level_names(path):
    """Names defined twice at the top level of one module, in definition order.

    Python keeps the last definition silently, so the first one stops existing
    and every call in the file goes to the second. In a test file that means a
    fixture can be replaced by an unrelated one further down and the tests that
    used it change meaning rather than fail.
    """
    import ast

    tree = ast.parse(path.read_text(), filename=str(path))
    seen, repeated = set(), []
    for node in tree.body:
        if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            continue
        if node.name in seen and node.name not in repeated:
            repeated.append(node.name)
        seen.add(node.name)
    return repeated


def test_no_test_module_defines_the_same_helper_twice():
    """Caught in review, not by the suite: a helper added at the bottom of
    test_corruptions.py shadowed a fixture of the same name near the top, and
    two unrelated tests started running against the wrong panel. They failed
    loudly that time. They might not next time."""
    from validation.manifest import ROOT

    offenders = {}
    for path in sorted((ROOT / "tests").rglob("*.py")):
        repeated = _duplicate_top_level_names(path)
        if repeated:
            offenders[str(path.relative_to(ROOT))] = repeated

    assert not offenders, f"defined twice at module level: {offenders}"


def test_the_check_finds_a_duplicate_when_there_is_one(tmp_path):
    """The guard needs its own guard: a check that can never fail is not one."""
    module = tmp_path / "test_example.py"
    module.write_text("def panel():\n    return 1\n\n\ndef panel():\n    return 2\n")

    assert _duplicate_top_level_names(module) == ["panel"]


def test_the_check_allows_a_name_used_once(tmp_path):
    module = tmp_path / "test_example.py"
    module.write_text("def panel():\n    return 1\n\n\ndef other():\n    return 2\n")

    assert _duplicate_top_level_names(module) == []
