"""Report whether this checkout can reproduce the validation run.

    python -m scripts.check_validation_setup

Checks the interpreter version, the pinned packages, that protocol.md and
protocol.json agree, that protocol.json agrees with the dataset manifest, and
that every dataset present matches its recorded sha256. Reports every problem
rather than stopping at the first, and exits non-zero on any of them.

It creates and installs nothing: build the environment and fetch the panels
first.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from importlib import metadata
from pathlib import Path

from validation.manifest import (
    GATED_ROLES,
    HELD_OUT_2_ROLES,
    HELD_OUT_3_ROLES,
    LOCKED_ROLES,
    ROOT,
    ManifestError,
    load_manifest,
    select,
    sha256_file,
)

MANIFEST = ROOT / "validation" / "manifests" / "datasets.json"
PROTOCOL = ROOT / "validation" / "protocol" / "protocol.json"
EXPERIMENTS = ROOT / "validation" / "protocol" / "experiments-0.6.0.json"

# Top-level keys of the experiment specification that are not diagnostics.
_SPEC_SECTIONS = frozenset(
    {
        "schema_version",
        "protocol_version",
        "frozen_on",
        "frozen_before_any_result",
        "note",
        "seeds",
        "aggregation",
        "ablations",
        "synthetic_cases",
        "synthetic_leakage_cases",
        "control_cases_that_must_not_be_flagged",
    }
)
RESULTS = ROOT / "validation" / "results"
PROTOCOL_DOCUMENT = ROOT / "validation" / "protocol" / "protocol.md"
REQUIREMENTS = ROOT / "validation" / "requirements.txt"
EXPECTED_RESULTS = ROOT / "tests" / "validation" / "expected_results.json"

PIN_RE = re.compile(r"^(?P<name>[A-Za-z0-9._-]+)==(?P<version>[^\s#]+)")


def read_pins(path: Path) -> dict[str, str]:
    pins = {}
    for line in path.read_text().splitlines():
        match = PIN_RE.match(line.strip())
        if match:
            pins[match["name"].lower().replace("_", "-")] = match["version"]
    return pins


def check_python(protocol: dict) -> list[str]:
    wanted = str(protocol["environment"]["python"])
    running = f"{sys.version_info.major}.{sys.version_info.minor}"
    if running != wanted:
        return [
            f"python {running} is running, but the protocol pins {wanted}. "
            f"Results from another interpreter are not the frozen validation run."
        ]
    return []


def check_packages(pins: dict[str, str]) -> list[str]:
    problems = []
    for name, wanted in sorted(pins.items()):
        try:
            installed = metadata.version(name)
        except metadata.PackageNotFoundError:
            problems.append(f"{name} is pinned at {wanted} but is not installed")
            continue
        if installed != wanted:
            problems.append(f"{name} is pinned at {wanted} but {installed} is installed")
    return problems


def check_documents(protocol: dict) -> list[str]:
    """protocol.md is read by people and protocol.json by tools. If they
    disagree about version, status, freeze date or baseline, one is wrong."""
    try:
        document = PROTOCOL_DOCUMENT.read_text()
    except OSError as error:
        return [f"cannot read {PROTOCOL_DOCUMENT.name}: {error}"]

    problems = []
    version = protocol["protocol_version"]
    if f"Protocol version {version}" not in document:
        problems.append(f"{PROTOCOL_DOCUMENT.name} does not state protocol version {version}")

    status = protocol.get("status")
    frozen_on = protocol.get("frozen_on")
    if status == "frozen":
        if not frozen_on:
            problems.append("protocol.json is frozen but records no frozen_on date")
        elif f"frozen {frozen_on}" not in document:
            problems.append(f"{PROTOCOL_DOCUMENT.name} does not state the freeze date {frozen_on}")
        if "DRAFT" in document:
            problems.append(
                f"protocol.json is frozen but {PROTOCOL_DOCUMENT.name} still says DRAFT"
            )
    elif status == "draft":
        if frozen_on:
            problems.append(f"protocol.json is a draft but records frozen_on {frozen_on!r}")
        if "DRAFT" not in document:
            problems.append(
                f"protocol.json is a draft but {PROTOCOL_DOCUMENT.name} does not say so"
            )
    else:
        problems.append(f"protocol.json status must be 'draft' or 'frozen', got {status!r}")

    release = protocol["baseline"]["release"]
    if f"Baseline: paneldx {release}" not in document:
        problems.append(f"{PROTOCOL_DOCUMENT.name} does not state the baseline release {release}")
    return problems


def _split_membership(protocol: dict, known: dict) -> list[str]:
    """Every split names a known dataset, and every dataset sits in a split."""
    problems = []
    for split, ids in protocol["splits"].items():
        for dataset_id in ids:
            dataset = known.get(dataset_id)
            if dataset is None:
                problems.append(f"protocol split {split!r} names unknown dataset {dataset_id!r}")
            elif dataset["role"] != split:
                problems.append(
                    f"{dataset_id} is in protocol split {split!r} "
                    f"but datasets.json gives it role {dataset['role']!r}"
                )

    placed = {i for ids in protocol["splits"].values() for i in ids}
    problems.extend(
        f"{dataset_id} is in datasets.json but in no protocol split"
        for dataset_id in sorted(set(known) - placed)
        if not _awaiting_its_amendment(known[dataset_id], protocol)
    )
    return problems


def _awaiting_its_amendment(dataset: dict, protocol: dict) -> bool:
    """A locked-split panel registered before protocol.json names its split.

    The panels of a locked test (held_out_2, protocol 3.33.0; held_out_3,
    protocol 3.34.0) are registered with their checksums before the amendment
    that names the split is inserted. Until protocol.json has that split they
    are exempt from this check; once it does, every one of them must be listed
    in it like any other dataset.
    """
    return dataset["role"] in LOCKED_ROLES and dataset["role"] not in protocol["splits"]


def _expectations_match(manifest: dict) -> list[str]:
    """Regression expectations exist for the development split only.

    One for a calibration panel would freeze a verdict the calibration is
    meant to choose; one for a held-out panel would open a split that must
    stay shut.
    """
    expected = json.loads(EXPECTED_RESULTS.read_text())["results"]
    development = {
        d["id"]
        for d in manifest["datasets"]
        if d["access"] == "public" and d["role"] == "development"
    }
    return [
        *(
            f"expected_results.json records {i!r}, which is not a development panel"
            for i in sorted(set(expected) - development)
        ),
        *(
            f"{i} is a development panel with no recorded regression expectation"
            for i in sorted(development - set(expected))
        ),
    ]


def check_protocol(protocol: dict, manifest: dict) -> list[str]:
    known = {dataset["id"]: dataset for dataset in manifest["datasets"]}
    problems = _split_membership(protocol, known)

    if protocol["protocol_version"] != manifest.get("protocol_version"):
        problems.append(
            f"protocol.json is version {protocol['protocol_version']} but datasets.json "
            f"was written for {manifest.get('protocol_version')}"
        )

    problems.extend(_expectations_match(manifest))
    return problems


def _spec_matches_protocol(spec: dict, protocol: dict, name: str) -> list[str]:
    """Versions and schema agree between the two files."""
    problems = []
    if spec.get("protocol_version") != protocol["protocol_version"]:
        problems.append(
            f"{name} is written for protocol {spec.get('protocol_version')}, "
            f"but the protocol is {protocol['protocol_version']}"
        )
    if spec.get("schema_version") != protocol["result_schema"]["schema_version"]:
        problems.append(
            f"{name} declares schema {spec.get('schema_version')}, "
            f"but the protocol's result schema is {protocol['result_schema']['schema_version']}"
        )
    return problems


def _diagnostics_match(spec: dict, protocol: dict, name: str) -> list[str]:
    """Each declared diagnostic is specified, with the primary result the
    protocol names, and nothing else is specified.

    The names come from the protocol rather than a list here, so an amendment
    that renames or replaces a diagnostic cannot slip past this check.
    """
    declared = {k: v for k, v in protocol["diagnostics"].items() if isinstance(v, dict)}
    problems = []
    for diagnostic, definition in declared.items():
        expected = definition["primary_result"]
        found = spec.get(diagnostic, {}).get("primary_result")
        if found != expected:
            problems.append(
                f"{name}: {diagnostic} names {found!r} as primary, "
                f"but the protocol names {expected!r}"
            )
    problems.extend(
        f"{name}: {extra} is specified but the protocol declares no such diagnostic"
        for extra in sorted(set(spec) - set(declared) - _SPEC_SECTIONS)
    )
    return problems


def _permutations_meet_the_floor(spec: dict, protocol: dict, name: str) -> list[str]:
    floor = protocol["permutation_rules"]["permutations"]["runs"]
    problems = []
    for diagnostic, definition in spec.items():
        if not isinstance(definition, dict):
            continue
        runs = definition.get("permutations", {}).get("runs")
        if runs is None:
            continue
        if runs < floor:
            problems.append(
                f"{name}: {diagnostic} runs {runs} permutations, but the protocol floor is {floor}"
            )
        problems.extend(_alpha_is_reachable(definition, diagnostic, runs, name))
    return problems


def _alpha_is_reachable(definition: dict, diagnostic: str, runs: int, name: str) -> list[str]:
    """An alpha below the permutation floor can never be met.

    With `runs` shuffles the smallest p a permutation test can report is
    1/(runs+1). An alpha under that is unreachable however extreme the
    observation, so the diagnostic can never support anything and quietly
    returns nothing instead of failing. Protocol 3.2.0 exists because that had
    happened, and this check is what would have caught it.
    """
    alpha = definition.get("alpha")
    if alpha is None:
        return []
    smallest = 1 / (runs + 1)
    if smallest <= alpha:
        return []
    return [
        f"{name}: {diagnostic} sets alpha {alpha}, but {runs} permutations "
        f"cannot report a p below {smallest:.4f}"
    ]


def check_experiments(protocol: dict, path: Path = EXPERIMENTS) -> list[str]:
    """The experiment specification must agree with the protocol it implements.

    The specification fixes measures, thresholds, seeds and permutation counts
    before any result exists. If it drifts from the protocol, the
    pre-registration stops meaning anything.
    """
    if not path.exists():
        return [f"{path.name} is missing"]
    try:
        spec = json.loads(path.read_text())
    except json.JSONDecodeError as error:
        return [f"{path.name} is not valid JSON: {error}"]

    return [
        *_spec_matches_protocol(spec, protocol, path.name),
        *_diagnostics_match(spec, protocol, path.name),
        *_permutations_meet_the_floor(spec, protocol, path.name),
    ]


def _relative(path: Path) -> str:
    """Repository-relative where possible; a test directory is not inside it."""
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return path.name


def check_result_schema(protocol: dict, results: Path = RESULTS) -> list[str]:
    """Every recorded 0.6.0 result must carry its provenance.

    Results predating the schema are left alone: they are identified by having
    no schema_version at all, and rewriting them would falsify the record.
    """
    schema = protocol["result_schema"]
    required = set(schema["required_fields"])
    problems = []

    for path in sorted(results.rglob("*.json")):
        try:
            payload = json.loads(path.read_text())
        except json.JSONDecodeError as error:
            problems.append(f"{_relative(path)} is not valid JSON: {error}")
            continue
        if not isinstance(payload, dict) or "schema_version" not in payload:
            continue  # written before the schema existed
        missing = sorted(required - set(payload))
        if missing:
            problems.append(f"{_relative(path)} is missing {', '.join(missing)}")
    return problems


def check_data(manifest: dict) -> list[str]:
    """Every dataset that should be present must match its digest.

    Held-out panels are registered rather than fetched, so their absence is the
    expected state and not a problem. The same holds for anything a default
    `fetch_validation_data` run leaves out on purpose (a large raw archive, an
    external panel): absent, it is not required; present, it is verified like
    any other file. The checksum is what makes the registration worth anything.
    """
    problems = []
    data = ROOT / manifest["download_directory"]
    fetched_by_default = {d["id"] for d in select(manifest["datasets"], None, None, False)}
    for dataset in manifest["datasets"]:
        if dataset["access"] != "public":
            continue
        path = data / dataset["file"]
        if not path.exists():
            if dataset["role"] not in GATED_ROLES and dataset["id"] in fetched_by_default:
                problems.append(
                    f"{dataset['file']} has not been fetched (run scripts/fetch_validation_data.py)"
                )
        elif sha256_file(path) != dataset["sha256"]:
            problems.append(f"{dataset['file']} does not match its recorded sha256")
    return problems


def _print_gated(manifest: dict, protocol: dict) -> None:
    roles = {d["id"]: d["role"] for d in manifest["datasets"] if d["role"] in GATED_ROLES}
    held = sorted(i for i, role in roles.items() if role not in LOCKED_ROLES)
    locked = sorted(i for i, role in roles.items() if role in HELD_OUT_2_ROLES)
    locked_3 = sorted(i for i, role in roles.items() if role in HELD_OUT_3_ROLES)
    if held:
        status = protocol.get("held_out_status", "registered and not evaluated")
        print(f"Held out ({status}): {', '.join(held)}.")
    if locked:
        status = protocol.get("held_out_2_status", "registered, not run; protocol 3.33.0")
        print(f"Locked final test ({status}): {', '.join(locked)}.")
    if locked_3:
        status = protocol.get("held_out_3_status", "registered, not run; protocol 3.34.0")
        print(f"0.7.0 locked test, held_out_3 ({status}): {', '.join(locked_3)}.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.parse_args(argv)

    try:
        manifest = load_manifest(MANIFEST)
    except ManifestError as error:
        print(f"FAIL  manifest\n      {error}")
        return 1

    protocol = json.loads(PROTOCOL.read_text())
    pins = read_pins(REQUIREMENTS)

    sections = [
        ("interpreter", check_python(protocol)),
        (f"pinned packages ({len(pins)})", check_packages(pins)),
        ("protocol document and protocol.json agree", check_documents(protocol)),
        ("protocol and manifest agree", check_protocol(protocol, manifest)),
        ("experiment specification agrees", check_experiments(protocol, EXPERIMENTS)),
        (
            "recorded results carry their provenance",
            check_result_schema(protocol, RESULTS),
        ),
        ("dataset checksums", check_data(manifest)),
    ]

    failed = False
    for name, problems in sections:
        if problems:
            failed = True
            print(f"FAIL  {name}")
            for problem in problems:
                print(f"      {problem}")
        else:
            print(f"ok    {name}")

    if failed:
        print("\nThe validation environment is not reproducible as recorded.")
    else:
        print(
            f"\nReady: protocol {protocol['protocol_version']} "
            f"({protocol.get('status', 'unknown')}), baseline "
            f"paneldx {protocol['baseline']['release']}."
        )
        _print_gated(manifest, protocol)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
