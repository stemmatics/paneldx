#!/usr/bin/env bash
#
# Everything CI runs, in CI's order, on this machine.
#
# This script is the executable half of REPRODUCE.md. A reviewer who wants to
# check a claim in validation/protocol/protocol.md should be able to run one
# command and watch every gate the project applies to itself, rather than
# reading .github/workflows/ci.yml and translating it by hand. Each step below
# names the question it answers, because a green tick is only worth what the
# check behind it asked.
#
#   ./scripts/run_ci_locally.sh          run everything
#   ./scripts/run_ci_locally.sh --list   print the steps and stop
#
# Two deliberate differences from CI, both stated rather than hidden:
#
#   * CI runs the tests on Python 3.11, 3.12 and 3.13, and installs the
#     declared dependency floors in a separate job. This runs whatever
#     interpreter you point it at, once. It cannot tell you the lower bounds
#     still hold.
#   * The build, base-install and security jobs are not here. They test how the
#     package installs and what it depends on, not whether its results are
#     right, and they need a clean virtualenv and the network to be meaningful.
#
# Everything that bears on a recorded result is here.
#
# Steps continue after a failure instead of stopping at the first one. A
# reviewer wants to know which gates fail, not just the earliest, and the
# summary at the end is the point of running it. The exit code is 1 if any
# step failed.
#
# Needs the network for two steps: fetching the validation panels, and letting
# pre-commit clone its hook repositories the first time.

set -u -o pipefail

cd "$(dirname "$0")/.."

# The project virtualenv if it is there, otherwise whatever python3 is on PATH.
# CI installs into the job's own environment and calls `python`, so the two
# agree; this only spares you having to activate the venv first.
if [ -z "${PYTHON:-}" ]; then
  if [ -x .venv/bin/python ]; then PYTHON=.venv/bin/python; else PYTHON=python3; fi
fi
"$PYTHON" -c 'import sys; sys.version_info >= (3, 11) or sys.exit(
    "paneldx needs Python 3.11+, but %s is %d.%d" % (sys.executable, *sys.version_info[:2]))' || exit 1

# The smoke benchmark writes here, and the held-out check reads it back.
BENCHMARK_OUT=$(mktemp -d)
trap 'rm -rf -- "$BENCHMARK_OUT"' EXIT

names=(); blurbs=(); results=(); seconds=()

# step <name> <what it proves> <command...>
step() {
  local name=$1 blurb=$2; shift 2
  names+=("$name"); blurbs+=("$blurb")

  if [ "${LIST_ONLY:-0}" = 1 ]; then return 0; fi

  printf '\n\033[1m=== %s ===\033[0m\n%s\n\n' "$name" "$blurb"
  local started; started=$(date +%s)
  if "$@"; then results+=("pass"); else results+=("FAIL"); fi
  seconds+=("$(( $(date +%s) - started ))")
}

[ "${1:-}" = "--list" ] && LIST_ONLY=1

# ---------------------------------------------------------------- lint job ---

step "ruff check" \
  "Lint. Also the check that caught the duplicated test helper (F811) that had
shadowed a fixture and broken two unrelated tests." \
  "$PYTHON" -m ruff check .

step "ruff format --check" \
  "Formatting, checked rather than applied, so CI never rewrites your files." \
  "$PYTHON" -m ruff format --check .

step "complexity" \
  "The god_function thresholds in .slopconfig.yaml. A newly over-complex
function fails; the ones already reviewed and accepted do not." \
  "$PYTHON" -m scripts.check_complexity

step "README links" \
  "Every README link must work outside GitHub. PyPI renders the README
standalone, and a released description cannot be edited afterwards." \
  "$PYTHON" -m scripts.check_readme_links

step "release metadata" \
  "Version, classifiers and metadata agree with each other before a release
can be cut from them." \
  "$PYTHON" -m scripts.check_release_metadata

step "pre-commit hooks" \
  "File hygiene, the two size limits and the private-key scan. Locally these
run through core.hooksPath, which a fresh clone does not have and which
--no-verify steps around; CI is where they cannot be skipped." \
  "$PYTHON" -m pre_commit run --all-files --show-diff-on-failure

# The detector is installed beside the interpreter (pip install
# ai-slop-detector==3.8.9, the version CI pins), or else found on PATH.
SLOP=$(dirname "$PYTHON")/ai-slop-detector
[ -x "$SLOP" ] || SLOP=ai-slop-detector

step "AI code-quality gate" \
  "The weighted deficit score of ai-slop-detector 3.8.9 must stay under 2.5,
with .slopconfig.yaml's reviewed exceptions. CI pins the same version." \
  "$SLOP" --project . --no-history --config .slopconfig.yaml --fail-threshold 2.5 --no-color

# ----------------------------------------------------------- typecheck job ---

step "mypy" \
  "Types across paneldx/, scripts/ and validation/ — the file list is in
pyproject.toml. CI runs this on 3.11, the minimum supported version, so newer
stubs are not read as an older Python." \
  "$PYTHON" -m mypy

# ---------------------------------------------------------------- test job ---

step "unit and regression tests" \
  "The library's own behaviour on synthetic data with known answers. No
network and no downloaded panels, so a slow mirror can never redden a code
change. CI additionally enforces the coverage floor from pyproject.toml." \
  "$PYTHON" -m pytest -q tests/unit tests/regression

step "metamorphic tests" \
  "Relabel, reorder, rescale: transformations that change no entity must not
change a verdict. CI runs these in the test job after the unit tests." \
  "$PYTHON" -m pytest -q tests/metamorphic

# ----------------------------------------------------- validation-data job ---

step "fetch and verify the public panels" \
  "Downloads each panel and checks it against the sha256 in
validation/manifests/datasets.json. A mirror serving different bytes is a
result this protocol did not agree to, so a mismatch is a failure, not a
warning. Needs the network." \
  "$PYTHON" -m scripts.fetch_validation_data

step "validation setup is reproducible as recorded" \
  "The protocol document, protocol.json and the dataset manifest all claim the
same version; recorded results carry their provenance; the held-out split is
registered and unevaluated." \
  "$PYTHON" -m scripts.check_validation_setup

step "validation tests" \
  "The public panels themselves: the tool's answers on real data, against what
the protocol says it should find." \
  "$PYTHON" -m pytest -q tests/validation

step "corruption benchmark (smoke profile)" \
  "Proves the harness runs end to end. The smoke profile, not the development
one: the committed runs in validation/results/ are made deliberately when
behaviour changes, and take about twenty minutes." \
  "$PYTHON" -m validation.harness.cases --profile smoke --out "$BENCHMARK_OUT"

step "held-out split was excluded" \
  "The one check that protects the honesty of everything above. Six datasets
are registered and must stay unevaluated until 0.7.x. This reads the run back
and fails if any of them was measured." \
  "$PYTHON" - "$BENCHMARK_OUT" <<'PY'
import json, pathlib, sys

run = json.loads((pathlib.Path(sys.argv[1]) / "run.json").read_text())
assert run["held_out_excluded"], "the run recorded no held-out exclusions"
for dataset in run["datasets"]:
    assert dataset not in run["held_out_excluded"], dataset
print(f"held out, excluded from this run: {', '.join(run['held_out_excluded'])}")
PY

# ------------------------------------------------------------------ report ---

if [ "${LIST_ONLY:-0}" = 1 ]; then
  printf '%s runs these steps, in this order:\n\n' "$0"
  for i in "${!names[@]}"; do printf '  %2d. %s\n' "$((i + 1))" "${names[$i]}"; done
  exit 0
fi

printf '\n\033[1m=== summary ===\033[0m\n\n'
failed=0
for i in "${!names[@]}"; do
  [ "${results[$i]}" = "FAIL" ] && failed=$((failed + 1))
  printf '  %-4s %-46s %4ss\n' "${results[$i]}" "${names[$i]}" "${seconds[$i]}"
done

printf '\n  %d of %d steps passed' "$((${#names[@]} - failed))" "${#names[@]}"
if [ "$failed" -gt 0 ]; then printf ', %d failed\n' "$failed"; exit 1; fi
printf '\n'
