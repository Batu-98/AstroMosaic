"""`project set-ground-offset`: the user's ground offset from the command line (S4b)."""

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from astropy.io import fits
from composition_scene import scene_project

from astromosaic.alignment.ground_offset import GroundOffset
from astromosaic.cli import main
from astromosaic.core.job import JobContext
from astromosaic.storage.project import load_project, render_project_layer, save_project


def _run(capsys: pytest.CaptureFixture[str], *arguments: str) -> tuple[int, dict[str, Any]]:
    status = main(["project", *arguments, "--json"])
    lines = [line for line in capsys.readouterr().out.splitlines() if line.startswith("{")]
    return status, json.loads(lines[-1])


ZERO = GroundOffset()


def _saved(tmp_path: Path, offset: GroundOffset = ZERO) -> Path:
    path = tmp_path / "scene.astromosaic"
    save_project(path, replace(scene_project(tmp_path), ground_offset=offset))
    return path


def test_set_ground_offset_saves_a_copy_with_the_values(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = _saved(tmp_path, GroundOffset(roll=0.5))
    copy = tmp_path / "offset.astromosaic"
    status, report = _run(
        capsys, "set-ground-offset", str(source), "-o", str(copy), "--yaw", "1.25", "--ev", "-0.5"
    )
    assert status == 0, report
    assert report["ground_offset"] == {"yaw": 1.25, "pitch": 0.0, "roll": 0.5, "ev": -0.5}
    assert load_project(copy).ground_offset == GroundOffset(yaw=1.25, roll=0.5, ev=-0.5)
    assert load_project(source).ground_offset == GroundOffset(roll=0.5)


def test_reset_restores_automatic(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    source = _saved(tmp_path, GroundOffset(yaw=2.0, pitch=-1.0, roll=0.5, ev=1.0))
    copy = tmp_path / "reset.astromosaic"
    status, report = _run(capsys, "set-ground-offset", str(source), "-o", str(copy), "--reset")
    assert status == 0, report
    assert load_project(copy).ground_offset == GroundOffset()
    assert json.loads(copy.read_text(encoding="utf-8"))["version"] == 17


def test_refused_in_simple_mode_with_a_clear_message(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "simple.astromosaic"
    save_project(source, replace(scene_project(tmp_path), workflow="simple", ground_solution=None))
    copy = tmp_path / "copy.astromosaic"
    status, report = _run(capsys, "set-ground-offset", str(source), "-o", str(copy), "--yaw", "1")
    assert status != 0
    assert "Sky + Ground" in str(report["message"])
    assert not copy.exists()


def test_refused_without_a_current_ground_solution(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "stale.astromosaic"
    save_project(source, replace(scene_project(tmp_path), ground_solution=None))
    copy = tmp_path / "copy.astromosaic"
    status, report = _run(capsys, "set-ground-offset", str(source), "-o", str(copy), "--yaw", "1")
    assert status != 0
    assert "Align" in str(report["message"])
    assert not copy.exists()


def test_cli_export_matches_render_with_the_same_offset(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = _saved(tmp_path)
    copy = tmp_path / "offset.astromosaic"
    arguments = ["--yaw", "0.5", "--pitch", "-0.75", "--roll", "1", "--ev", "0.25"]
    status, _ = _run(capsys, "set-ground-offset", str(source), "-o", str(copy), *arguments)
    assert status == 0
    exported = tmp_path / "cli.fits"
    status, report = _run(
        capsys, "export", str(copy), "-o", str(exported), "--layer", "composition"
    )
    assert status == 0, report
    assert report["ground_offset"] == {"yaw": 0.5, "pitch": -0.75, "roll": 1.0, "ev": 0.25}
    offset = GroundOffset(yaw=0.5, pitch=-0.75, roll=1.0, ev=0.25)
    direct = tmp_path / "direct.fits"
    project = replace(load_project(source), ground_offset=offset)
    render_project_layer(project, "composition", direct, JobContext())
    first = np.asarray(fits.getdata(exported, 0), dtype=np.float32)
    second = np.asarray(fits.getdata(direct, 0), dtype=np.float32)
    assert first.tobytes() == second.tobytes()


def test_exposure_beyond_the_limit_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = _saved(tmp_path)
    copy = tmp_path / "copy.astromosaic"
    status, report = _run(capsys, "set-ground-offset", str(source), "-o", str(copy), "--ev", "1100")
    assert status != 0
    assert "EV" in str(report["message"])
    assert not copy.exists()
