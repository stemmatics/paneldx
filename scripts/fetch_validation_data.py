"""Download and verify the public validation panels.

    python -m scripts.fetch_validation_data              # development + calibration
    python -m scripts.fetch_validation_data --check      # verify only, never fetch
    python -m scripts.fetch_validation_data --dataset produc
    python -m scripts.fetch_validation_data --role held_out --include-held-out

The files are not committed; run this once before `pytest tests/validation`.

Every public panel carries a sha256, verified twice: on the bytes that arrive,
before they are given a name inside the repository, and again on any file
already on disk. Restricted datasets are never fetched, and held-out panels are
not selected without --include-held-out.

The manifest schema and its checks live in validation/manifest.py.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any
from urllib.error import URLError
from urllib.request import urlopen

from validation.manifest import (
    CHUNK,
    DEFAULT_FETCH_ROLES,
    MANIFEST,
    ROOT,
    ManifestError,
    load_manifest,
    select,
    sha256_file,
)

# A validation panel is a small CSV. Anything larger is a mirror serving
# something other than the panel this manifest describes, unless the manifest
# itself records a larger raw archive, in which case the limit is that size
# plus a margin (see `download_limit`).
MAX_DOWNLOAD_BYTES = 64 * 1024 * 1024


def download_limit(dataset: dict[str, Any]) -> int:
    """The largest response accepted for `dataset`: 64 MB, or 10% above its recorded size."""
    recorded = max(int(dataset.get("bytes") or 0), int(dataset.get("raw_bytes") or 0))
    return max(MAX_DOWNLOAD_BYTES, recorded + recorded // 10)


def download(url: str, destination: Path, limit: int = MAX_DOWNLOAD_BYTES) -> None:
    """Stream `url` into `destination`, refusing an implausibly large response."""
    if not url.startswith("https://"):  # already enforced by check_manifest
        raise ValueError(f"refusing a non-https URL: {url!r}")

    total = 0
    with urlopen(url) as response, destination.open("wb") as handle:
        while True:
            chunk = response.read(CHUNK)
            if not chunk:
                break
            total += len(chunk)
            if total > limit:
                raise ValueError(f"response exceeded {limit} bytes")
            handle.write(chunk)


def _mismatch(name: str, expected: str, actual: str, source: str) -> list[str]:
    return [
        f"error   {name}: sha256 mismatch ({source})",
        f"        expected {expected}",
        f"        actual   {actual}",
        "        Delete the file to re-fetch, or update the manifest only if the",
        "        upstream change has been reviewed and the protocol amended.",
    ]


def _fetch(dataset: dict[str, Any], data_dir: Path, name: str, expected: str) -> tuple[bool, list]:
    """Download into a temporary file and name it only once it verifies."""
    lines = [f"fetch   {dataset['source_url']}"]
    data_dir.mkdir(parents=True, exist_ok=True)
    handle, temp_name = tempfile.mkstemp(dir=str(data_dir), prefix=f".{name}.", suffix=".part")
    os.close(handle)
    temp = Path(temp_name)
    try:
        try:
            download(dataset["source_url"], temp, download_limit(dataset))
        except (URLError, OSError, ValueError) as error:
            return False, [
                *lines,
                f"error   {name}: download failed",
                f"        {dataset['source_url']}",
                f"        {type(error).__name__}: {error}",
            ]

        actual = sha256_file(temp)
        if actual != expected:
            return False, [*lines, *_mismatch(name, expected, actual, "freshly downloaded file")]

        temp.chmod(0o644)  # mkstemp creates 0600; these are public datasets
        shutil.move(str(temp), str(data_dir / name))
        return True, [*lines, f"ok      {name} (downloaded and verified)"]
    finally:
        if temp.exists():
            temp.unlink()


def process(dataset: dict[str, Any], data_dir: Path, check_only: bool) -> tuple[bool, list[str]]:
    """Verify, and if allowed fetch, one dataset. Returns (ok, lines to print)."""
    name, expected = dataset["file"], dataset["sha256"]
    target = data_dir / name

    if target.exists():
        actual = sha256_file(target)
        if actual != expected:
            return False, _mismatch(name, expected, actual, "file already on disk")
        return True, [f"ok      {name} (verified on disk)"]

    if check_only:
        return False, [
            f"error   {name}: missing",
            "        run python -m scripts.fetch_validation_data to fetch it",
        ]
    if "prepare" in dataset:
        return _fetch_and_prepare(dataset, data_dir, name, expected)
    return _fetch(dataset, data_dir, name, expected)


def _fetch_and_prepare(
    dataset: dict[str, Any], data_dir: Path, name: str, expected: str
) -> tuple[bool, list]:
    """Download the raw archive, verify it, prepare the panel, verify that too.

    Two checksums on purpose. The raw one catches an upstream change before
    the preparation runs; the prepared one catches a change in the preparation
    itself, which is the one a reviewer regenerating the file would hit.
    """
    raw_name = f"{dataset['id']}.raw{Path(dataset['raw_url']).suffix or '.bin'}"
    raw_target = data_dir / raw_name
    lines: list[str] = []
    if not raw_target.exists():
        raw_spec = {**dataset, "source_url": dataset["raw_url"]}
        ok, fetched = _fetch(raw_spec, data_dir, raw_name, dataset["raw_sha256"])
        lines += fetched
        if not ok:
            return False, lines
    else:
        actual = sha256_file(raw_target)
        if actual != dataset["raw_sha256"]:
            return False, [
                *lines,
                *_mismatch(raw_name, dataset["raw_sha256"], actual, "raw archive"),
            ]
        lines.append(f"ok      {raw_name} (raw archive verified on disk)")

    lines.append(f"prepare {dataset['prepare']}")
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            dataset["prepare"],
            "--raw",
            str(raw_target),
            "--out",
            str(data_dir / name),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return False, [
            *lines,
            f"error   {name}: preparation failed",
            *result.stderr.splitlines()[-5:],
        ]
    actual = sha256_file(data_dir / name)
    if actual != expected:
        (data_dir / name).unlink(missing_ok=True)
        return False, [*lines, *_mismatch(name, expected, actual, "freshly prepared file")]
    return True, [*lines, f"ok      {name} (prepared and verified)"]


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--check",
        action="store_true",
        help="verify the manifest and the files already present; never download",
    )
    parser.add_argument(
        "--dataset", action="append", metavar="ID", help="restrict to one dataset id; repeatable"
    )
    parser.add_argument(
        "--role",
        action="append",
        metavar="SPLIT",
        help=f"restrict to one split; repeatable. Default: {', '.join(DEFAULT_FETCH_ROLES)}",
    )
    parser.add_argument(
        "--include-large",
        action="store_true",
        help="also fetch datasets whose raw archive exceeds 100 MB when selecting "
        "by role; naming one with --dataset always fetches it",
    )
    parser.add_argument(
        "--include-external",
        action="store_true",
        help="allow external (cross-domain) panels; the MIMIC-IV demo panel was "
        "evaluated once, in the held-out run of protocol 3.30.4",
    )
    parser.add_argument(
        "--include-held-out",
        action="store_true",
        help="required before anything in the held-out split may be selected",
    )
    parser.add_argument("--manifest", type=Path, default=MANIFEST, help=argparse.SUPPRESS)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)

    try:
        manifest = load_manifest(args.manifest)
        datasets = select(
            manifest["datasets"],
            args.dataset,
            args.role,
            args.include_held_out,
            args.include_external,
            args.include_large,
        )
    except ManifestError as error:
        print(f"error   {error}")
        return 1

    data_dir = ROOT / manifest["download_directory"]
    failed = False
    for dataset in datasets:
        if dataset["access"] != "public":
            print(f"skip    {dataset['id']}: {dataset['access']} data are never downloaded")
            continue
        ok, lines = process(dataset, data_dir, args.check)
        for line in lines:
            print(line)
        failed = failed or not ok
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
