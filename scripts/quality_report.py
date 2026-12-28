"""Measure the size, documentation and branching of paneldx, and its tests.

    python -m scripts.quality_report                 # writes the default report
    python -m scripts.quality_report --out PATH      # writes it elsewhere
    python -m scripts.quality_report --out -         # prints it

Counts, for paneldx/: lines of code (non-blank, not a comment, not a docstring),
comment lines and docstring lines; lines in docs/ and README.md; each
function's cyclomatic complexity; and, for tests/, the number of test functions
and their lines of code. Standard library only.

Cyclomatic complexity here is 1 plus one for each `if` (including `elif` and a
conditional expression), `for`, `while`, `except` clause, `with` statement,
`if` clause inside a comprehension and `case` of a `match`, plus one for each
extra operand of `and`/`or`. A nested function is measured on its own and not
added to the function that contains it. scripts/check_complexity.py, the CI
gate, counts slightly differently (it also counts `assert` and every
comprehension, and includes nested functions), so its numbers can be higher.
"""

from __future__ import annotations

import argparse
import ast
import io
import json
import statistics
import sys
import tokenize
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "validation" / "results" / "quality" / "code_metrics.md"
TOP = 15
BANDS = ((1, 5), (6, 10), (11, 20), (21, None))


@dataclass
class Lines:
    """How the lines of a set of Python files divide up."""

    files: int = 0
    code: int = 0
    comment: int = 0
    docstring: int = 0
    blank: int = 0

    def add(self, other: Lines) -> None:
        self.files += other.files
        self.code += other.code
        self.comment += other.comment
        self.docstring += other.docstring
        self.blank += other.blank

    @property
    def total(self) -> int:
        return self.code + self.comment + self.docstring + self.blank


@dataclass(frozen=True)
class Function:
    name: str
    path: str
    line: int
    length: int
    complexity: int


@dataclass
class Metrics:
    package: Lines
    tests: Lines
    docs_lines: int
    docs_nonblank: int
    docs_files: int
    functions: list[Function] = field(default_factory=list)
    test_functions: int = 0


# --- lines -------------------------------------------------------------------


def docstring_lines(tree: ast.AST) -> set[int]:
    """Line numbers taken by module, class and function docstrings."""
    taken: set[int] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        body = node.body
        first = body[0] if body else None
        if (
            isinstance(first, ast.Expr)
            and isinstance(first.value, ast.Constant)
            and isinstance(first.value.value, str)
        ):
            taken.update(range(first.lineno, (first.end_lineno or first.lineno) + 1))
    return taken


def comment_only_lines(source: str) -> set[int]:
    """Lines whose only token is a comment."""
    comments: set[int] = set()
    code: set[int] = set()
    skip = {tokenize.NL, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT, tokenize.ENCODING}
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type == tokenize.COMMENT:
            comments.add(token.start[0])
        elif token.type not in skip and token.type != tokenize.ENDMARKER:
            code.update(range(token.start[0], token.end[0] + 1))
    return comments - code


def count_lines(source: str) -> Lines:
    docs = docstring_lines(ast.parse(source))
    comments = comment_only_lines(source)
    lines = Lines(files=1)
    for number, text in enumerate(source.splitlines(), start=1):
        if number in docs:
            lines.docstring += 1
        elif not text.strip():
            lines.blank += 1
        elif number in comments:
            lines.comment += 1
        else:
            lines.code += 1
    return lines


# --- complexity --------------------------------------------------------------

_ONE_EACH = (
    ast.If,
    ast.IfExp,
    ast.For,
    ast.AsyncFor,
    ast.While,
    ast.ExceptHandler,
    ast.With,
    ast.AsyncWith,
    ast.match_case,
)
_SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


def branches(node: ast.AST) -> int:
    """Branch points under `node`, not entering nested functions or classes."""
    count = 0
    for child in ast.iter_child_nodes(node):
        if isinstance(child, _SCOPES):
            continue
        if isinstance(child, _ONE_EACH):
            count += 1
        elif isinstance(child, ast.BoolOp):
            count += len(child.values) - 1
        elif isinstance(child, ast.comprehension):
            count += len(child.ifs)
        count += branches(child)
    return count


def functions_in(tree: ast.AST, path: str) -> list[Function]:
    """Every function and method, each with its qualified name."""
    found: list[Function] = []

    def visit(node: ast.AST, prefix: str) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef):
                name = f"{prefix}{child.name}"
                length = (child.end_lineno or child.lineno) - child.lineno + 1
                found.append(Function(name, path, child.lineno, length, 1 + branches(child)))
                visit(child, f"{name}.")
            elif isinstance(child, ast.ClassDef):
                visit(child, f"{prefix}{child.name}.")
            else:
                visit(child, prefix)

    visit(tree, "")
    return found


def count_test_functions(tree: ast.AST) -> int:
    """Functions pytest collects: `test_*` at module level or in a `Test*` class."""
    count = 0
    for node in getattr(tree, "body", []):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            count += node.name.startswith("test")
        elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
            count += count_test_functions(node)
    return count


# --- gathering ----------------------------------------------------------------


def python_files(folder: Path) -> list[Path]:
    return sorted(p for p in folder.rglob("*.py") if "__pycache__" not in p.parts)


def measure(root: Path = ROOT) -> Metrics:
    package, tests = Lines(), Lines()
    functions: list[Function] = []
    for path in python_files(root / "paneldx"):
        source = path.read_text(encoding="utf-8")
        package.add(count_lines(source))
        functions += functions_in(ast.parse(source), str(path.relative_to(root)))
    test_functions = 0
    for path in python_files(root / "tests"):
        source = path.read_text(encoding="utf-8")
        tests.add(count_lines(source))
        if path.name.startswith("test_"):
            test_functions += count_test_functions(ast.parse(source))
    docs = [*sorted((root / "docs").rglob("*.md")), root / "README.md"]
    text = [line for path in docs for line in path.read_text(encoding="utf-8").splitlines()]
    return Metrics(
        package=package,
        tests=tests,
        docs_lines=len(text),
        docs_nonblank=sum(1 for line in text if line.strip()),
        docs_files=len(docs),
        functions=functions,
        test_functions=test_functions,
    )


# --- the report ---------------------------------------------------------------


def per_100(part: int, whole: int) -> str:
    return f"{100 * part / whole:.1f}" if whole else "n/a"


def band_label(low: int, high: int | None) -> str:
    return f"{low} or more" if high is None else f"{low}-{high}"


def in_band(value: int, low: int, high: int | None) -> bool:
    return value >= low and (high is None or value <= high)


def size_table(m: Metrics) -> list[str]:
    p, t = m.package, m.tests
    return [
        "| | files | code | comment | docstring | blank | total |",
        "|---|---:|---:|---:|---:|---:|---:|",
        f"| `paneldx/` | {p.files} | {p.code} | {p.comment} | {p.docstring} | {p.blank} "
        f"| {p.total} |",
        f"| `tests/` | {t.files} | {t.code} | {t.comment} | {t.docstring} | {t.blank} "
        f"| {t.total} |",
        "",
        f"`docs/*.md` and `README.md`: {m.docs_files} files, {m.docs_lines} lines, "
        f"{m.docs_nonblank} of them non-blank.",
    ]


def complexity_tables(functions: list[Function]) -> list[str]:
    scores = [f.complexity for f in functions]
    rows = [
        "| complexity | functions | share |",
        "|---|---:|---:|",
    ]
    for low, high in BANDS:
        n = sum(1 for s in scores if in_band(s, low, high))
        rows.append(f"| {band_label(low, high)} | {n} | {per_100(n, len(scores))}% |")
    rows += ["", f"Top {TOP} by complexity:", ""]
    rows += ["| # | function | file:line | complexity | lines |", "|---:|---|---|---:|---:|"]
    ranked = sorted(functions, key=lambda f: (-f.complexity, f.path, f.line))[:TOP]
    for rank, f in enumerate(ranked, start=1):
        rows.append(f"| {rank} | `{f.name}` | `{f.path}:{f.line}` | {f.complexity} | {f.length} |")
    return rows


def reading(m: Metrics) -> list[str]:
    p, t = m.package, m.tests
    scores = [f.complexity for f in m.functions]
    over_10 = sum(1 for s in scores if s > 10)
    over_20 = sum(1 for s in scores if s > 20)
    top = max(m.functions, key=lambda f: f.complexity)
    return [
        f"- `paneldx/` has {p.code} lines of code in {p.files} files. For every 100 code "
        f"lines there are {per_100(p.comment, p.code)} comment lines and "
        f"{per_100(p.docstring, p.code)} docstring lines.",
        f"- The user documentation (`docs/` and `README.md`) has {m.docs_nonblank} non-blank "
        f"lines, {per_100(m.docs_nonblank, p.code)} for every 100 lines of package code.",
        f"- There are {len(scores)} functions and methods. The median complexity is "
        f"{statistics.median(scores):g} and the mean {statistics.mean(scores):.1f}. A "
        f"function of complexity n has n linearly independent paths through it, so "
        f"exercising each path on its own takes n test cases.",
        f"- {over_10} functions ({per_100(over_10, len(scores))}%) are above 10 and "
        f"{over_20} above 20. The largest is `{top.name}` in `{top.path}` at "
        f"{top.complexity}, over {top.length} lines.",
        f"- `tests/` has {m.test_functions} test functions (parametrized cases counted "
        f"once) and {t.code} lines of code, {t.code / p.code:.2f} test lines for each "
        f"package line.",
    ]


def status_table(root: Path = ROOT) -> list[str]:
    """Registered capabilities by validation status and default, when registered."""
    register = root / "validation" / "feature_status.json"
    if not register.exists():
        return ["No `validation/feature_status.json`."]
    caps = json.loads(register.read_text(encoding="utf-8"))["capabilities"]
    rows = ["| status | on by default | off by default | total |", "|---|---:|---:|---:|"]
    for status in ("validated", "development", "experimental"):
        on = sum(1 for c in caps if c["status"] == status and c["default"] == "on")
        off = sum(1 for c in caps if c["status"] == status and c["default"] == "off")
        rows.append(f"| {status} | {on} | {off} | {on + off} |")
    return [
        f"From `validation/feature_status.json` ({len(caps)} capabilities: public names, "
        "options, CLI subcommands and flags, verdict reasons). Definitions and evidence "
        "are in that file; tests/unit/test_feature_status.py checks it against the code.",
        "",
        *rows,
    ]


def render(m: Metrics, version: str) -> str:
    lines = [
        "# Code metrics",
        "",
        f"paneldx {version}. Generated by `python -m scripts.quality_report`; how each "
        "number is counted is in that script's docstring. Code lines exclude blank "
        "lines, comment-only lines and docstrings.",
        "",
        "## Reading",
        "",
        *reading(m),
        "",
        "## Size",
        "",
        *size_table(m),
        "",
        "## Cyclomatic complexity of `paneldx/` functions",
        "",
        *complexity_tables(m.functions),
        "",
        "## Capabilities by validation status",
        "",
        *status_table(),
        "",
    ]
    return "\n".join(lines)


def package_version(root: Path = ROOT) -> str:
    tree = ast.parse((root / "paneldx" / "__init__.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "__version__" for t in node.targets
        ):
            return str(ast.literal_eval(node.value))
    return "unknown"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="file to write, or - for stdout")
    args = parser.parse_args(argv)
    text = render(measure(), package_version())
    if args.out == "-":
        sys.stdout.write(text)
        return 0
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
