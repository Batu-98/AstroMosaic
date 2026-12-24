"""Ground contributors for the layered render: rotations, masks and left-out panels (S3)."""

from dataclasses import replace
from pathlib import Path

import numpy as np
from astropy.io import fits
from numpy.typing import NDArray
from scipy.spatial.transform import Rotation

from astromosaic.alignment.ground_solution import GroundPlacement, GroundSolution
from astromosaic.alignment.solution import AlignmentSolution, PanelPlacement, SolvedFrame
from astromosaic.core import Region
from astromosaic.core.job import JobContext
from astromosaic.core.masks import FOREGROUND, MASK_EDGE, SKY, SourceMask, bounded_grid
from astromosaic.geometry.camera import LensIntrinsics
from astromosaic.pipeline.mosaic import _prepare_mosaic
from astromosaic.storage.project import (
    FileReference,
    MosaicProject,
    ProjectPanel,
    _verified_ground_inputs,
)

LENS = LensIntrinsics(480, 320, 500.0)
SIZE = (LENS.width, LENS.height)
FloatArray = NDArray[np.float64]


def _mask() -> SourceMask:
    width, height = bounded_grid(SIZE, MASK_EDGE)
    labels = np.full((height, width), FOREGROUND, dtype=np.uint8)
    labels[:20] = SKY
    return SourceMask(SIZE, labels.tobytes())


def _rotvec(matrix: FloatArray) -> tuple[float, float, float]:
    values = Rotation.from_matrix(matrix).as_rotvec()
    return float(values[0]), float(values[1]), float(values[2])


def _yaw(degrees: float) -> FloatArray:
    return np.asarray(Rotation.from_euler("y", degrees, degrees=True).as_matrix())


def _project(tmp_path: Path, frames: tuple[int, ...] = (0, 0, 0)) -> MosaicProject:
    """A sky panel, two Sky + Ground panels and a Ground panel; ``frames`` set panels 0-2."""
    rng = np.random.default_rng(1)
    panels = []
    for i, role in enumerate(("sky", "sky-ground", "sky-ground", "ground")):
        path = tmp_path / f"p{i}.fits"
        fits.writeto(path, rng.random((320, 480)).astype(np.float32) + 1, overwrite=True)
        panel = ProjectPanel(FileReference.capture(path))
        if role != "sky":
            panel = replace(panel, source_mask=_mask(), mask_state="edited")
        panels.append(panel.with_role(role))  # type: ignore[arg-type]
    project = MosaicProject(tuple(panels), workflow="sky-ground", assume_surface_brightness=True)
    truth = [_yaw(12.0 * i) for i in range(4)]
    frame_list = tuple(
        SolvedFrame(frames.index(number), "unanchored", LENS, (), 0, 0, None, None)
        for number in range(max(frames) + 1)
    )
    placements = tuple(
        PanelPlacement("unanchored", frames[i], _rotvec(truth[i])) for i in range(3)
    ) + (PanelPlacement("unplaced"),)
    alignment = AlignmentSolution(project.alignment_sources_key(), frame_list, placements, "0.0.0")
    project = replace(project, alignment=alignment)
    true_g = np.asarray(Rotation.from_euler("xyz", [0.01, -0.02, 0.005]).as_matrix())
    ground = GroundSolution(
        project.ground_sources_key(),
        (
            GroundPlacement("unplaced", reason="sky panel"),
            *(GroundPlacement("placed", 0, _rotvec(true_g.T @ truth[i]), 30) for i in (1, 2, 3)),
        ),
        (),
        None,
        "test",
    )
    return replace(project, ground_solution=ground)


def test_ground_camera_of_a_sky_ground_panel_matches_its_sky_camera_at_the_reference(
    tmp_path: Path,
) -> None:
    project = _project(tmp_path)
    prepared = _verified_ground_inputs(project, JobContext(), project.sky_indices())
    assert prepared is not None
    alignment = project.current_alignment()
    assert alignment is not None
    frame = alignment.largest_frame(project.sky_indices())
    assert frame is not None
    sky = alignment.render_cameras(frame)
    cameras = prepared.inputs["cameras"]
    assert list(prepared.inputs["paths"]) == [tmp_path / f"p{i}.fits" for i in (1, 2, 3)]
    for local, index in ((0, 1), (1, 2)):
        assert np.allclose(cameras[local].camera.matrix, sky[index].matrix, atol=1e-9)
    assert prepared.left_out == ()


def test_stale_ground_solution_gives_none(tmp_path: Path) -> None:
    project = _project(tmp_path)
    panels = list(project.panels)
    panels[1] = replace(panels[1], source_mask=SourceMask(SIZE, bytes([FOREGROUND]) * 384 * 256))
    stale = replace(project, panels=tuple(panels))
    assert _verified_ground_inputs(stale, JobContext(), stale.sky_indices()) is None


def test_panels_of_other_sky_frames_are_left_out_and_named(tmp_path: Path) -> None:
    project = _project(tmp_path, frames=(0, 0, 1))
    prepared = _verified_ground_inputs(project, JobContext(), project.sky_indices())
    assert prepared is not None
    assert prepared.left_out == (2,)
    assert list(prepared.inputs["paths"]) == [tmp_path / f"p{i}.fits" for i in (1, 3)]


def test_ground_masks_make_only_ground_pixels_valid(tmp_path: Path) -> None:
    project = _project(tmp_path)
    prepared = _verified_ground_inputs(project, JobContext(), project.sky_indices())
    assert prepared is not None
    with _prepare_mosaic(
        spec=project.render, destination=None, context=JobContext(), **prepared.inputs
    ) as mosaic:
        tile = mosaic.panels[0].source.read_tile(Region(0, 0, 480, 320))
    assert not tile.valid[:20].any()
    assert tile.valid[40:].all()


def test_ground_panels_take_the_correction_of_their_sky_twin(tmp_path: Path) -> None:
    from astromosaic.photometry import PanelCorrection
    from astromosaic.storage.project import ground_corrections

    project = _project(tmp_path)
    prepared = _verified_ground_inputs(project, JobContext(), project.sky_indices())
    assert prepared is not None
    alignment = project.current_alignment()
    assert alignment is not None
    frame = alignment.largest_frame(project.sky_indices())
    assert frame is not None
    sky = alignment.render_cameras(frame)
    corrections = {i: PanelCorrection(gain=1.0 + i) for i in sky}
    result = ground_corrections(
        corrections,
        prepared.project_indices,
        prepared.placement.rotations,
        {i: camera.matrix for i, camera in sky.items()},
    )
    # Panels 1 and 2 are in both layers; the Ground-only panel 3 follows its nearest twin.
    assert prepared.project_indices == (1, 2, 3)
    assert [c.gain for c in result if c is not None] == [2.0, 3.0, 3.0]


def test_ground_panels_keep_only_the_gain_and_vignetting_of_the_sky_correction() -> None:
    """Offsets and gradients are fitted on the sky; on the ground they tint and haze it."""
    from astromosaic.photometry import PanelCorrection, TonalTerms
    from astromosaic.storage.project import ground_corrections

    tonal = TonalTerms(
        gain=(1.2, 1.1, 1.0),
        offset=(0.01, 0.02, 0.03),
        gradient=((0.1, 0.0, 0.0),) * 5,
        vignetting=((0.3, 0.2, 0.1), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0)),
        center=(10.0, 20.0),
        radius=50.0,
    )
    sky = {0: PanelCorrection(gain=1.5, background=(0.2, 0.1, 0.05), tonal=tonal)}
    [ground] = ground_corrections(sky, (0,), {0: (0.0, 0.0, 0.0)}, {0: np.eye(3)})
    assert ground is not None and ground.gain == 1.5 and ground.background == (0.0, 0.0, 0.0)
    assert ground.tonal is not None
    assert ground.tonal.gain == tonal.gain and ground.tonal.vignetting == tonal.vignetting
    assert (ground.tonal.center, ground.tonal.radius) == (tonal.center, tonal.radius)
    assert ground.tonal.offset == (0.0, 0.0, 0.0)
    assert not any(any(term) for term in ground.tonal.gradient)
