"""Check camera RAW panels through the command line and saved projects."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
import tifffile
from raw_dng import write_dng

from astromosaic.cli import main
from astromosaic.io.decode_cache import CACHE_ENV
from astromosaic.storage.project import load_project


@pytest.fixture(autouse=True)
def _own_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(CACHE_ENV, str(tmp_path / "cache"))


def _raw(path: Path, model: str = "NIKON D5300") -> Path:
    write_dng(path, np.full((64, 96), 900, np.uint16), model=model)
    return path


def _tiff(path: Path) -> Path:
    tifffile.imwrite(path, np.full((64, 96, 3), 900, np.uint16), photometric="rgb")
    return path


def test_inspect_reports_camera_raw(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["inspect", str(_raw(tmp_path / "a.dng"))]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["camera_raw"] is True and report["camera_tested"] is True
    assert report["camera_model"] == "NIKON D5300"
    assert report["optics"]["focal_length_mm"] == 24
    assert (report["width"], report["height"]) == (96, 64)
    assert not (tmp_path / "cache").exists()  # inspecting develops nothing
    assert main(["inspect", str(_tiff(tmp_path / "a.tif"))]) == 0
    assert "camera_raw" not in json.loads(capsys.readouterr().out)


def test_create_refuses_an_unusable_raw_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    output = tmp_path / "p.astromosaic"
    good, bad = _raw(tmp_path / "good.dng"), _raw(tmp_path / "bad.dng", model="Unknown")
    assert main(["project", "create", str(good), str(bad), "-o", str(output)]) != 0
    assert "bad.dng" in capsys.readouterr().err
    assert not output.exists()


def test_raw_project_keeps_the_manifest_version(tmp_path: Path) -> None:
    versions = []
    for panel in (_raw(tmp_path / "a.dng"), _tiff(tmp_path / "a.tif")):
        output = tmp_path / f"{panel.suffix[1:]}.astromosaic"
        assert main(["project", "create", str(panel), "-o", str(output)]) == 0
        versions.append(json.loads(output.read_text("utf-8"))["version"])
        assert load_project(output).panels[0].source.path == panel
    assert versions[0] == versions[1]
