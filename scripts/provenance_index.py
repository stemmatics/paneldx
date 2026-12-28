"""Index the provenance of every experiment result, from git history alone.

    python -m scripts.provenance_index            # writes validation/results/provenance.json
    python -m scripts.provenance_index --check    # exit 1 if the committed index is stale

Some experiment directories record their code digest and environment; others,
written before that was the rule, do not (pre-release review of 0.7.0). This
index never invents what was not recorded. For each directory it gives what git
can prove: the commit that first added results there and the last that changed
them, and the tree hashes of `paneldx/` and `validation/harness/` at those
commits, which identify the exact code. Whether the directory itself records a
code digest and an environment is reported beside it, as found.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPERIMENTS = ROOT / "validation" / "results" / "experiments"
OUT = ROOT / "validation" / "results" / "provenance.json"
CODE_KEYS = ('"code_sha256"', '"code_digest"', '"git_commit"', '"commit"', '"code_files"')
ENV_KEYS = ('"environment"', '"numpy"', '"pandas"', '"python"')


def git(*args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(ROOT), *args], capture_output=True, text=True, check=True
    ).stdout.strip()


def _tree(commit: str, path: str) -> str | None:
    try:
        return git("rev-parse", f"{commit}:{path}")
    except subprocess.CalledProcessError:
        return None


def _records(directory: Path, keys: tuple[str, ...]) -> bool:
    for path in directory.rglob("*"):
        if path.suffix in (".json", ".md") and path.is_file():
            text = path.read_text(errors="replace")
            if any(k in text for k in keys):
                return True
    return False


def entry(directory: Path) -> dict | None:
    rel = str(directory.relative_to(ROOT))
    commits = git("log", "--format=%H", "--", rel).split()
    if not commits:
        return None  # not committed yet
    first, last = commits[-1], commits[0]
    return {
        "directory": rel,
        "first_commit": first,
        "last_commit": last,
        "paneldx_tree_at_first": _tree(first, "paneldx"),
        "harness_tree_at_first": _tree(first, "validation/harness"),
        "paneldx_tree_at_last": _tree(last, "paneldx"),
        "records_code_digest": _records(directory, CODE_KEYS),
        "records_environment": _records(directory, ENV_KEYS),
    }


def build() -> dict:
    entries = [e for d in sorted(EXPERIMENTS.iterdir()) if d.is_dir() if (e := entry(d))]
    missing = [e["directory"] for e in entries if not e["records_environment"]]
    return {
        "purpose": "provenance of each experiment directory, from git history; nothing inferred",
        "note": (
            "Tree hashes identify the exact code at a commit (git rev-parse <commit>:paneldx). "
            "Where a directory does not record its environment, the dependency versions it "
            "ran under are not known and are not reconstructed here."
        ),
        "experiments": entries,
        "without_recorded_environment": missing,
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--check", action="store_true", help="exit 1 if the committed index is stale")
    args = p.parse_args(argv)
    text = json.dumps(build(), indent=1) + "\n"
    if args.check:
        current = OUT.read_text() if OUT.exists() else ""
        if current != text:
            print(f"{OUT.relative_to(ROOT)} is stale; run python -m scripts.provenance_index")
            return 1
        return 0
    OUT.write_text(text)
    print(f"wrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
