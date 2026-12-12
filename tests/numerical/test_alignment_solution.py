"""Check that the R3 alignment solution persists in manifest version 11."""

from __future__ import annotations

import json
import os
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from astromosaic.alignment.anchors import AnchorCheck, FrameAnchoring
from astromosaic.alignment.bundle import AdjustedComponent, EdgeResidual
from astromosaic.alignment.solution import AlignmentSolution, solution_from_adjustment
from astromosaic.geometry.camera import LensIntrinsics
from astromosaic.storage.project import (
    FileReference,
    MosaicProject,
    ProjectPanel,
    load_project,
    save_project,
)

LENS = LensIntrinsics(6000, 4000, 6022.6, k1=-0.08, k2=0.022, cx=30.0, cy=-36.0)


def _project(tmp_path: Path, count: int = 3) -> MosaicProject:
    panels = []
    for index in range(count):
        path = tmp_path / f"panel-{index + 1}.tif"
        path.write_bytes(bytes([index]) * 64)
        panels.append(ProjectPanel(FileReference.capture(path)))
    return MosaicProject(tuple(panels))


def _component() -> AdjustedComponent:
    poses = {
        0: np.eye(3),
        1: Rotation.from_euler("y", 40, degrees=True).as_matrix(),
    }
    edge = EdgeResidual(0, 1, 500, 480, 3.0, 30.0, 0.3, 0.8, True)
    return AdjustedComponent(
        (0, 1), 0, poses, LENS, ("focal", "k1", "k2", "cx", "cy"), (edge,),
        500, 480, 0.3, 0.8, 3.0, 30.0, 2.4, True, 30, 1.0,
    )  # fmt: skip


def test_alignment_solution_round_trips_in_manifest_version_11(tmp_path: Path) -> None:
    project = _project(tmp_path)
    solution = solution_from_adjustment(3, [_component()], project.alignment_sources_key(), "0.1")
    assert [panel.status for panel in solution.panels] == ["unanchored", "unanchored", "unplaced"]
    assert solution.frame_panels(0) == (0, 1)
    project = replace(project, alignment=solution)
    manifest = tmp_path / "aligned.astromosaic"
    save_project(manifest, project)

    data = json.loads(manifest.read_text(encoding="utf-8"))
    assert data["version"] == 11 and data["alignment"]["frames"][0]["status"] == "unanchored"
    loaded = load_project(manifest)
    assert loaded == project
    assert loaded.current_alignment() == solution

    # The saved cameras transfer pixels between the panels exactly as the poses do.
    first, second = solution.camera(0), solution.camera(1)
    assert first is not None and second is not None and solution.camera(2) is None
    x, y = np.array([5500.0, 5800.0]), np.array([1000.0, 3000.0])
    vectors, valid = first.pixels_to_vectors(x, y)
    tx, ty, mapped = second.vectors_to_pixels(vectors)
    rays, _ = LENS.pixels_to_rays(x, y)
    ex, ey, _ = LENS.rays_to_pixels(rays @ (_component().poses[1].T @ np.eye(3)).T)
    assert valid.all() and mapped.all()
    assert np.allclose(tx, ex, atol=1e-6) and np.allclose(ty, ey, atol=1e-6)


def test_stale_alignment_is_ignored_and_not_saved(tmp_path: Path) -> None:
    project = _project(tmp_path)
    solution = solution_from_adjustment(3, [_component()], project.alignment_sources_key(), "0.1")
    project = replace(project, alignment=solution)

    # Reordering panels makes the solution stale.
    reordered = replace(project, panels=project.panels[::-1])
    assert reordered.current_alignment() is None
    # So does a changed source file.
    path = project.panels[0].source.path
    stat = path.stat()
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 10**9))
    changed = replace(
        project,
        panels=(ProjectPanel(FileReference.capture(path)), *project.panels[1:]),
    )
    assert changed.current_alignment() is None
    # A removed panel no longer matches the panel count.
    assert replace(project, panels=project.panels[:2]).current_alignment() is None

    manifest = tmp_path / "stale.astromosaic"
    save_project(manifest, changed)
    data = json.loads(manifest.read_text(encoding="utf-8"))
    assert data["version"] < 11 and "alignment" not in data
    assert load_project(manifest).alignment is None


def test_swapping_identical_looking_panels_makes_alignment_stale(tmp_path: Path) -> None:
    # Equal sizes and timestamps: only the file names tell the panels apart.
    paths = [tmp_path / name for name in ("a.tif", "b.tif")]
    for path in paths:
        path.write_bytes(b"\x00" * 64)
        os.utime(path, ns=(1_700_000_000 * 10**9, 1_700_000_000 * 10**9))
    project = MosaicProject(tuple(ProjectPanel(FileReference.capture(p)) for p in paths))
    solution = solution_from_adjustment(2, [_component()], project.alignment_sources_key(), "0.1")
    project = replace(project, alignment=solution)
    assert project.current_alignment() is solution
    assert replace(project, panels=project.panels[::-1]).current_alignment() is None


def test_alignment_section_is_rejected_before_version_11(tmp_path: Path) -> None:
    project = _project(tmp_path)
    solution = solution_from_adjustment(3, [_component()], project.alignment_sources_key(), "0.1")
    manifest = tmp_path / "aligned.astromosaic"
    save_project(manifest, replace(project, alignment=solution))
    data = json.loads(manifest.read_text(encoding="utf-8"))
    data["version"] = 10
    manifest.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="version 11"):
        load_project(manifest)


def test_alignment_solution_rejects_inconsistent_records(tmp_path: Path) -> None:
    project = _project(tmp_path)
    solution = solution_from_adjustment(3, [_component()], project.alignment_sources_key(), "0.1")
    data = solution.to_json()
    with pytest.raises(ValueError, match="every panel"):
        AlignmentSolution.from_json(data, 4)
    broken = json.loads(json.dumps(data))
    broken["panels"][2]["rotation_vector"] = [0.0, 0.0, 0.0]
    with pytest.raises(ValueError, match="frame and a rotation"):
        AlignmentSolution.from_json(broken, 3)
    broken = json.loads(json.dumps(data))
    broken["frames"][0]["reference"] = 2
    with pytest.raises(ValueError, match="reference panel"):
        AlignmentSolution.from_json(broken, 3)
    assert AlignmentSolution.from_json(json.loads(json.dumps(data)), 3) == solution


def test_pattern_anchor_round_trips_in_manifest_version_20(tmp_path: Path) -> None:
    project = _project(tmp_path)
    base = solution_from_adjustment(3, [_component()], project.alignment_sources_key(), "0.1")
    pattern = base.with_anchoring(
        0, FrameAnchoring(np.eye(3), (AnchorCheck(0, "wide-pattern", True, 1.2),))
    )
    manifest = tmp_path / "pattern.astromosaic"
    save_project(manifest, replace(project, alignment=pattern))
    data = json.loads(manifest.read_text(encoding="utf-8"))
    assert data["version"] == 20
    assert load_project(manifest).current_alignment() == pattern

    crop = base.with_anchoring(
        0, FrameAnchoring(np.eye(3), (AnchorCheck(0, "astap-crop", True, 1.2),))
    )
    crop_manifest = tmp_path / "crop.astromosaic"
    save_project(crop_manifest, replace(project, alignment=crop))
    assert json.loads(crop_manifest.read_text(encoding="utf-8"))["version"] < 20

    data["version"] = 19
    manifest.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="version 20"):
        load_project(manifest)
