"""`project set-placement`: view yaw, pitch, roll and shift from the command line (R4c)."""

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from composition_scene import scene_project

from astromosaic.cli import main
from astromosaic.core.job import JobContext
from astromosaic.storage.placement import sky_framing
from astromosaic.storage.project import load_project, save_project


def _run(capsys: pytest.CaptureFixture[str], *arguments: str) -> tuple[int, dict[str, Any]]:
    status = main(["project", *arguments, "--json"])
    lines = [line for line in capsys.readouterr().out.splitlines() if line.startswith("{")]
    return status, json.loads(lines[-1])


def _saved(tmp_path: Path, *, aligned: bool = True) -> Path:
    project = scene_project(tmp_path)
    if not aligned:
        project = replace(project, alignment=None, ground_solution=None)
    path = tmp_path / ("aligned.astromosaic" if aligned else "unaligned.astromosaic")
    save_project(path, project)
    return path


def test_set_placement_saves_angles_and_shift(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = _saved(tmp_path)
    copy = tmp_path / "placed.astromosaic"
    status, report = _run(
        capsys,
        "set-placement",
        str(source),
        "-o",
        str(copy),
        "--yaw",
        "5",
        "--pitch",
        "2",
        "--roll",
        "-1",
        "--shift-x",
        "12",
        "--shift-y",
        "-34.5",
    )
    assert status == 0, report
    saved = load_project(copy)
    framing = sky_framing(saved, JobContext())
    region = framing.grid.output_region()
    assert report["placement"] == {
        "yaw": pytest.approx(framing.angles.yaw),
        "pitch": pytest.approx(framing.angles.pitch),
        "roll": pytest.approx(framing.angles.roll),
        "shift_x": framing.grid.shift[0],
        "shift_y": framing.grid.shift[1],
        "auto_frame": saved.auto_frame_preview,
        "width": region.width,
        "height": region.height,
    }
    assert saved.render.shift == (12.0, -34.5)
    assert not saved.auto_frame_preview
    assert "center" in saved.frame_locks
    assert load_project(source).render.shift == (0.0, 0.0)


def test_reset_restores_auto_frame_view(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = _saved(tmp_path)
    placed = tmp_path / "placed.astromosaic"
    status, _ = _run(
        capsys, "set-placement", str(source), "-o", str(placed), "--roll", "2", "--shift-x", "10"
    )
    assert status == 0
    reset = tmp_path / "reset.astromosaic"
    status, report = _run(capsys, "set-placement", str(placed), "-o", str(reset), "--reset")
    assert status == 0, report
    saved = load_project(reset)
    assert saved.auto_frame_preview
    assert saved.render.rotation_deg == 0.0
    assert saved.render.shift == (0.0, 0.0)
    assert "center" not in saved.frame_locks
    assert report["placement"]["auto_frame"] is True


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["--reset", "--yaw", "1"],
        ["--reset", "--shift-x", "10"],
        ["--yaw", "nan"],
        ["--shift-y", "inf"],
    ],
)
def test_set_placement_rejects_invalid_options(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], args: list[str]
) -> None:
    source = _saved(tmp_path)
    copy = tmp_path / "copy.astromosaic"
    status, report = _run(capsys, "set-placement", str(source), "-o", str(copy), *args)
    assert status != 0
    assert report["status"] == "error"
    assert not copy.exists()


def test_set_placement_refused_without_alignment(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = _saved(tmp_path, aligned=False)
    copy = tmp_path / "copy.astromosaic"
    status, report = _run(capsys, "set-placement", str(source), "-o", str(copy), "--yaw", "1")
    assert status != 0
    assert "Align" in str(report["message"])
    assert not copy.exists()
