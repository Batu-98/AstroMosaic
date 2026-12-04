"""Record or check the nightscape regression set manifest.

``record`` hashes the local regression files and writes
``tests/fixtures/regression_set.json``. ``check`` verifies the local files
against that manifest. Source images are only read for hashing. File names and
hashes are recorded; pixel data, EXIF and GPS are not.
"""

from __future__ import annotations

import argparse
import json
from hashlib import file_digest
from pathlib import Path
from typing import Any

from astromosaic.io.atomic import atomic_binary_file

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "tests/fixtures/regression_set.json"
SCHEMA_VERSION = 1

# Each set: name -> (purpose, base folder, glob patterns relative to the base folder).
SETS: dict[str, tuple[str, str, tuple[str, ...]]] = {
    "test1": (
        "Primary gate: two masked 50 mm RGB TIFF panels; Panel 2 must be placed without its own blind solve.",
        "tests",
        ("test1.astromosaic",),
    ),
    "pano16-denoise": (
        "Master test set: pano16 denoised in PixInsight; linear 16-bit TIFFs with an sRGB ICC tag.",
        "data/pano16_denoise",
        ("*.tiff",),
    ),
    "pano16": (
        "Raw source of the master set: five Sony A7R 24 mm ARW panels in one row.",
        "data/pano16",
        ("*.arw", "*.ARW"),
    ),
    "panaroma1": (
        "Reserve set: owner 23-panel Nikon D5300 24 mm NEF set in three rows; camera RAW, multi-anchor placement, sky-only row.",
        "data/panaroma1/nef-raw-files",
        ("*.nef", "*.NEF"),
    ),
    "public-dead-tree-20mm": (
        "Public Nikon Z 6 20 mm linear TIFFs; short focal length and strong distortion.",
        "data/public-test-data/nightscape-images/linear/dead-tree",
        ("*.tiff",),
    ),
    "public-milky-way-tree-35mm": (
        "Public Nikon D750 35 mm linear TIFFs; wide-field control.",
        "data/public-test-data/nightscape-images/linear/milky-way-tree",
        ("*.tiff",),
    ),
}


def _digest(path: Path) -> str:
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def _relative(path: Path, base: Path) -> str:
    try:
        return path.resolve().relative_to(base.resolve()).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def _files(base: Path, patterns: tuple[str, ...]) -> list[Path]:
    found: dict[str, Path] = {}
    for pattern in patterns:
        for path in base.glob(pattern):
            if path.is_file():
                found.setdefault(path.name.lower(), path)
    return sorted(found.values(), key=lambda path: path.name.lower())


def _project_files(project: Path) -> list[Path]:
    """Return the project file and the panel sources, masks and sidecars it references."""
    from astromosaic.storage.project import load_project

    loaded = load_project(project)
    paths = [project]
    for panel in loaded.panels:
        for reference in (panel.source, panel.sky_mask, panel.wcs_sidecar):
            if reference is not None and reference.path not in paths:
                paths.append(reference.path)
    return paths


def build(root: Path = ROOT) -> dict[str, Any]:
    sets: list[dict[str, Any]] = []
    for name, (purpose, folder, patterns) in SETS.items():
        base = root / folder
        files = _files(base, patterns) if base.is_dir() else []
        if files and files[0].suffix == ".astromosaic":
            files = _project_files(files[0])
        sets.append(
            dict(
                name=name,
                purpose=purpose,
                folder=folder,
                status="recorded" if files else "missing",
                files=[
                    dict(
                        name=_relative(path, base),
                        size_bytes=path.stat().st_size,
                        sha256=_digest(path),
                    )
                    for path in files
                ],
            )
        )
    return dict(schema_version=SCHEMA_VERSION, sets=sets)


def record(root: Path = ROOT, manifest: Path = MANIFEST) -> dict[str, Any]:
    data = build(root)
    with atomic_binary_file(manifest) as stream:
        stream.write((json.dumps(data, indent=2) + "\n").encode("utf-8"))
    return data


def check(root: Path = ROOT, manifest: Path = MANIFEST) -> list[str]:
    """Return a list of problems; an empty list means every recorded file matches."""
    expected = json.loads(manifest.read_text("utf-8"))
    if expected.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("Unsupported regression manifest version.")
    problems = []
    for entry in expected["sets"]:
        for item in entry["files"]:
            path = root / entry["folder"] / item["name"]
            if not path.is_file():
                problems.append(f"{entry['name']}: missing {item['name']}")
            elif _digest(path) != item["sha256"]:
                problems.append(f"{entry['name']}: SHA-256 mismatch for {item['name']}")
    return problems


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("record", "check"))
    args = parser.parse_args()
    if args.command == "record":
        for entry in record()["sets"]:
            print(f"{entry['name']}: {entry['status']}, {len(entry['files'])} files")
        return
    problems = check()
    for problem in problems:
        print(problem)
    raise SystemExit(1 if problems else 0)


if __name__ == "__main__":
    main()
