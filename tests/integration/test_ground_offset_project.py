"""The saved ground offset (S4b): manifest 18, the rendered ground and the edit history."""

import json
from dataclasses import replace
from pathlib import Path

import numpy as np
from astropy.io import fits
from composition_scene import scene_project
from numpy.typing import NDArray

from astromosaic.alignment.ground_offset import GroundOffset
from astromosaic.core.job import JobContext
from astromosaic.storage.project import (
    MosaicProject,
    load_project,
    render_project_layer,
    save_project,
)
from astromosaic.ui.edit_history import EditHistory

DEGREES_PER_PIXEL = 412.0 / 3600.0


def _render(project: MosaicProject, tmp_path: Path, name: str, layer: str) -> NDArray[np.float32]:
    output = tmp_path / f"{name}.fits"
    render_project_layer(project, layer, output, JobContext())  # type: ignore[arg-type]
    return np.asarray(fits.getdata(output, 0), dtype=np.float32)


def _ground_heights(image: NDArray[np.float32]) -> NDArray[np.float64]:
    """The covered rows of every column with ground; the frame's lower edge cuts the ground."""
    covered = np.isfinite(image) & (image != 0)
    return np.asarray(covered.sum(axis=0)[covered.any(axis=0)], dtype=np.float64)


def test_zero_offset_composition_is_byte_identical_to_s3(tmp_path: Path) -> None:
    project = scene_project(tmp_path)
    saved = tmp_path / "s3.astromosaic"
    save_project(saved, project)
    manifest = json.loads(saved.read_text(encoding="utf-8"))
    assert manifest["version"] == 17 and "ground_offset" not in manifest
    reopened = load_project(saved)
    assert reopened.ground_offset == GroundOffset()
    explicit = replace(project, ground_offset=GroundOffset(0.0, 0.0, 0.0, 0.0))
    first = _render(reopened, tmp_path, "reopened", "composition")
    second = _render(explicit, tmp_path, "explicit", "composition")
    assert first.tobytes() == second.tobytes()


def test_offset_round_trips_through_save_and_reopen(tmp_path: Path) -> None:
    offset = GroundOffset(yaw=0.123456789, pitch=-1.5, roll=2.25, ev=-0.7)
    project = replace(scene_project(tmp_path), ground_offset=offset)
    path = tmp_path / "offset.astromosaic"
    save_project(path, project)
    manifest = json.loads(path.read_text(encoding="utf-8"))
    assert manifest["version"] == 18
    reopened = load_project(path).ground_offset
    for name in ("yaw", "pitch", "roll", "ev"):
        assert abs(getattr(reopened, name) - getattr(offset, name)) <= 1e-12


def test_nonzero_offset_moves_the_ridge(tmp_path: Path) -> None:
    project = scene_project(tmp_path)
    before = _ground_heights(_render(project, tmp_path, "zero", "ground"))
    moved = replace(project, ground_offset=GroundOffset(pitch=1.0))
    after = _ground_heights(_render(moved, tmp_path, "pitched", "ground"))
    rise = float(np.median(after) - np.median(before))
    expected = 1.0 / DEGREES_PER_PIXEL  # about 8.7 output pixels
    assert abs(rise - expected) <= 0.25 * expected  # a positive pitch moves the ground up


def test_ev_scales_ground_only_view(tmp_path: Path) -> None:
    project = scene_project(tmp_path)
    plain = _render(project, tmp_path, "plain", "ground")
    brighter = _render(
        replace(project, ground_offset=GroundOffset(ev=1.0)), tmp_path, "ev", "ground"
    )
    covered = np.isfinite(plain) & (plain != 0)
    assert covered.any()
    ratio = float(brighter[covered].mean() / plain[covered].mean())
    assert abs(ratio - 2.0) <= 1e-3


def test_history_undoes_an_offset_edit(tmp_path: Path) -> None:
    saved = replace(scene_project(tmp_path), ground_offset=GroundOffset(yaw=1.0))
    history = EditHistory(saved)
    edited = replace(saved, ground_offset=GroundOffset(yaw=3.0, ev=0.5))
    assert history.commit(edited, "Ground offset")
    assert history.value.ground_offset == GroundOffset(yaw=3.0, ev=0.5)
    assert history.undo() == "Ground offset"
    assert history.value.ground_offset == GroundOffset(yaw=1.0)


def test_hand_edited_offset_is_normalized_on_load(tmp_path: Path) -> None:
    path = tmp_path / "offset.astromosaic"
    save_project(path, replace(scene_project(tmp_path), ground_offset=GroundOffset(yaw=1.0)))
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["ground_offset"] = {"yaw": 360.0, "pitch": -190.0, "roll": 540.0, "ev": 0.5}
    path.write_text(json.dumps(manifest), encoding="utf-8")
    assert load_project(path).ground_offset == GroundOffset(
        yaw=0.0, pitch=170.0, roll=180.0, ev=0.5
    )
