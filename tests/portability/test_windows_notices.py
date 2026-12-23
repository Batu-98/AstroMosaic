"""Check the third-party notices that the Windows packages need for camera RAW import."""

from __future__ import annotations

import importlib.util
import sys
from importlib.metadata import distribution
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any
from unittest.mock import patch

import pytest

PACKAGING = Path(__file__).resolve().parents[2] / "packaging"


@pytest.fixture(scope="module")
def notices() -> ModuleType:
    # Only the build environment has PyInstaller; these tests do not read an archive.
    readers: Any = ModuleType("PyInstaller.archive.readers")
    readers.CArchiveReader = None
    stubs = {name: ModuleType(name) for name in ("PyInstaller", "PyInstaller.archive")}
    spec = importlib.util.spec_from_file_location(
        "write_windows_notices", PACKAGING / "write-windows-notices.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {**stubs, readers.__name__: readers}):
        spec.loader.exec_module(module)
    return module


def test_libraw_is_named_with_its_source_and_license(notices: Any, tmp_path: Path) -> None:
    rawpy = distribution("rawpy")
    text = "\n".join(notices.libraw_section([rawpy]))
    libraw, commit = notices.LIBRAW_SOURCES[rawpy.version]
    for part in (f"LibRaw {libraw}", "LGPL-2.1", "raw_r.dll", commit, "Independent JPEG Group"):
        assert part in text
    notices.copy_wheel_notices(rawpy, tmp_path / "rawpy")
    copied = {path.name for path in (tmp_path / "rawpy").rglob("*") if path.is_file()}
    assert "LICENSE.LibRaw" in copied
    for name in ("LibRaw-", "zlib-", "libjpeg-turbo-", "jasper-", "lcms2-"):
        assert any(file.startswith(name) for file in copied), name


def test_libraw_version_matches_the_wheel(notices: Any) -> None:
    import rawpy

    recorded = notices.LIBRAW_SOURCES[distribution("rawpy").version][0]
    assert ".".join(map(str, rawpy.libraw_version)) == recorded


def test_a_new_rawpy_version_needs_its_notices_first(notices: Any) -> None:
    assert notices.libraw_section([]) == []
    with pytest.raises(ValueError, match=r"rawpy 99\.0"):
        notices.libraw_section([SimpleNamespace(name="rawpy", version="99.0")])


def test_openmp_runtime_is_listed_as_microsoft_software(notices: Any) -> None:
    path = "_internal/rawpy/vcomp140.dll"
    assert notices.microsoft_runtime_files([path, "_internal/rawpy/raw_r.dll"]) == [path]
