"""Develop an owner NEF or ARW set to linear RGB TIFFs for the R0 baseline.

The current application cannot read camera RAW. This tool runs outside the
application with an isolated RawPy install and applies the same conversion as
the public nightscape preparation: AHD demosaicing, one daylight white balance
and white level for the whole set, linear sRGB primaries, no gamma, no
automatic brightening and the original detector orientation. Originals are
hashed before and after decoding. GPS and other location metadata are not read.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from astromosaic.io.atomic import atomic_binary_file
from tools.prepare_nightscape_test_panels import decoder_versions, develop_series

_RAW_SUFFIXES = frozenset((".nef", ".arw"))


def raw_files(source: Path) -> list[str]:
    """Return the RAW file names in ``source``, sorted by name."""
    if not source.is_dir():
        raise ValueError(f"The RAW source folder does not exist: {source}")
    names = sorted(
        (
            path.name
            for path in source.iterdir()
            if path.is_file() and path.suffix.lower() in _RAW_SUFFIXES
        ),
        key=str.lower,
    )
    stems = [Path(name).stem.lower() for name in names]
    if len(set(stems)) != len(stems):
        raise ValueError("Two RAW files would develop to the same TIFF name.")
    return names


def prepare(source: Path, destination: Path, *, set_name: str, expected: int | None) -> None:
    files = raw_files(source)
    if not files:
        raise ValueError(f"No camera RAW files found in {source}")
    if expected is not None and len(files) != expected:
        raise ValueError(f"Expected {expected} RAW files, found {len(files)}.")
    destination.mkdir(parents=True)
    series = develop_series(source, files, destination / "linear")
    report = dict(
        purpose="R0 baseline derivatives; not an application import path",
        set_name=set_name,
        **decoder_versions(),
        demosaic="AHD",
        white_balance_source=f"daylight white balance of {files[0]}",
        orientation="detector (LibRaw flip not applied; see raw_flip)",
        profile_assignment="linear-srgb",
        panel_count=len(files),
        **series,
    )
    with atomic_binary_file(destination / "preparation.json") as stream:
        stream.write((json.dumps(report, indent=2, allow_nan=False) + "\n").encode("utf-8"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Folder containing the NEF or ARW files.")
    parser.add_argument("destination", type=Path, help="New folder for the linear TIFFs.")
    parser.add_argument("--set-name", default="panaroma1", help="Name recorded in the report.")
    parser.add_argument("--expect", type=int, help="Required number of RAW files.")
    args = parser.parse_args()
    prepare(args.source, args.destination, set_name=args.set_name, expected=args.expect)


if __name__ == "__main__":
    main()
