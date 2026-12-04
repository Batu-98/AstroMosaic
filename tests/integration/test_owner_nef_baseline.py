"""Check the isolated NEF development used for the R0 baseline."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
import tifffile

from tools import prepare_nightscape_test_panels as nightscape
from tools import prepare_owner_nef_baseline as baseline


class _FakeRaw:
    def __init__(self, path: str, calls: list[dict[str, Any]]) -> None:
        self.seed = len(Path(path).read_bytes())
        self.calls = calls
        self.daylight_whitebalance = [2.0, 1.0, 1.5, 0.0]
        self.white_level = 16383
        self.sizes = SimpleNamespace(flip=6)

    def __enter__(self) -> _FakeRaw:
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def postprocess(self, **params: Any) -> np.ndarray:
        self.calls.append(params)
        values = np.arange(5 * 7 * 3, dtype=np.uint16).reshape(5, 7, 3)
        return values + np.uint16(self.seed)


@pytest.fixture
def fake_rawpy(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []
    module = SimpleNamespace(
        imread=lambda path: _FakeRaw(path, calls),
        DemosaicAlgorithm=SimpleNamespace(AHD="AHD"),
        ColorSpace=SimpleNamespace(sRGB="sRGB"),
        __version__="test",
        libraw_version="test",
    )
    monkeypatch.setitem(sys.modules, "rawpy", module)
    monkeypatch.setattr(
        nightscape,
        "_camera_metadata",
        lambda path: ("NIKON D5300", 24.0, 10.0, 6400, "2026:11:01 22:00:00"),
    )
    return calls


def _sources(root: Path) -> None:
    root.mkdir()
    (root / "DSC_0002.NEF").write_bytes(b"bb")
    (root / "dsc_0001.nef").write_bytes(b"a")
    (root / "notes.txt").write_text("ignored")


def test_develops_linear_tiffs_and_records_hashes(tmp_path: Path, fake_rawpy: list[dict[str, object]]) -> None:
    source, destination = tmp_path / "nef", tmp_path / "out"
    _sources(source)

    baseline.prepare(source, destination, set_name="panaroma1", expected=2)

    report = json.loads((destination / "preparation.json").read_text("utf-8"))
    assert [panel["source"] for panel in report["panels"]] == ["dsc_0001.nef", "DSC_0002.NEF"]
    assert report["white_balance"] == [2.0, 1.0, 1.5, 1.0]
    assert all(panel["raw_flip"] == 6 for panel in report["panels"])
    assert "gps" not in json.dumps(report).lower()
    for params in fake_rawpy:
        assert params["gamma"] == (1, 1)
        assert params["no_auto_bright"] is True
        assert params["user_flip"] == 0
        assert params["output_bps"] == 16
    with tifffile.TiffFile(destination / "linear" / "DSC_0002.tiff") as tiff:
        page = tiff.pages[0]
        assert isinstance(page, tifffile.TiffPage)
        assert page.shape == (5, 7, 3) and page.dtype == np.uint16
        assert "FOCALLEN" in page.description
        assert int(page.asarray()[0, 0, 0]) == 2
    assert (source / "dsc_0001.nef").read_bytes() == b"a"


def test_refuses_unexpected_count_without_output(tmp_path: Path, fake_rawpy: list[dict[str, object]]) -> None:
    source, destination = tmp_path / "nef", tmp_path / "out"
    _sources(source)

    with pytest.raises(ValueError, match="Expected 23 RAW files, found 2"):
        baseline.prepare(source, destination, set_name="panaroma1", expected=23)

    assert not destination.exists()


def test_refuses_existing_destination(tmp_path: Path, fake_rawpy: list[dict[str, object]]) -> None:
    source, destination = tmp_path / "nef", tmp_path / "out"
    _sources(source)
    destination.mkdir()

    with pytest.raises(FileExistsError):
        baseline.prepare(source, destination, set_name="panaroma1", expected=None)


def test_lists_sony_arw_files(tmp_path: Path) -> None:
    (tmp_path / "DSC07217.ARW").write_bytes(b"b")
    (tmp_path / "DSC07211.arw").write_bytes(b"a")
    (tmp_path / "DSC07211.jpg").write_bytes(b"j")

    assert baseline.raw_files(tmp_path) == ["DSC07211.arw", "DSC07217.ARW"]
