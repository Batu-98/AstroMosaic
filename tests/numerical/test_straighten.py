"""Shift of the projection center and the Straighten solve (R4c)."""

from dataclasses import replace
from math import cos, radians, sin

import numpy as np
import pytest
from astropy.io import fits
from astropy.wcs import WCS
from numpy.typing import NDArray
from scipy.spatial.transform import Rotation

from astromosaic.core import Region
from astromosaic.core.job import DEFAULT_JOB_CONTEXT
from astromosaic.geometry import SKY_PROJECTIONS, SkyProjection
from astromosaic.geometry.analytic_warp import ViewFrame
from astromosaic.geometry.camera import LensIntrinsics, PanelCamera
from astromosaic.geometry.camera_sky import CameraGeometry
from astromosaic.pipeline.framing import (
    SkyPose,
    fit_preview_grid,
    relative_frame_locks,
    upright_pose,
)
from astromosaic.pipeline.mosaic import RenderSpec, preview_mosaic, render_mosaic
from astromosaic.pipeline.straighten import (
    LineKind,
    StraightenLine,
    keeping_view,
    line_from_output,
    output_lines,
    reindexed_lines,
    straighten,
)

UP = np.array([0.3, -0.5, 0.8]) / np.linalg.norm([0.3, -0.5, 0.8])
EAST = np.cross([0.0, 0.0, 1.0], UP) / np.linalg.norm(np.cross([0.0, 0.0, 1.0], UP))
NORTH = np.cross(UP, EAST)


def _direction(azimuth: float, altitude: float) -> NDArray[np.float64]:
    a, h = radians(azimuth), radians(altitude)
    return np.asarray(cos(h) * (cos(a) * NORTH + sin(a) * EAST) + sin(h) * UP)


def _cameras() -> dict[int, PanelCamera]:
    """Five level panels 25 degrees apart, 20 degrees up."""
    cameras = {}
    for index, azimuth in enumerate(range(-50, 51, 25)):
        view = _direction(azimuth, 20.0)
        right = np.cross(view, UP)
        right /= np.linalg.norm(right)
        matrix = np.column_stack((right, np.cross(view, right), view))
        rotation = Rotation.from_matrix(matrix).as_rotvec()
        cameras[index] = PanelCamera(
            LensIntrinsics(1200, 1600, 1000.0), tuple(map(float, rotation))  # type: ignore[arg-type]
        )
    return cameras


def _line(kind: LineKind, first: tuple[float, float], second: tuple[float, float]) -> StraightenLine:
    ends = []
    for azimuth, altitude in (first, second):
        panel = int(np.clip(round((azimuth + 50) / 25), 0, 4))
        x, y, valid = _cameras()[panel].vectors_to_pixels(_direction(azimuth, altitude))
        assert valid[0]
        ends.append((panel, float(x[0]), float(y[0])))
    return StraightenLine(kind, ends[0], ends[1])


def _tilted(projection: SkyProjection, pitch: float = 3.0, roll: float = 3.0) -> RenderSpec:
    """A grid that faces the horizon with the wrong up direction."""
    level = upright_pose(_direction(5.0, 0.0), UP)
    assert level is not None
    spec = RenderSpec(level.center, (3001, 3001), 200.0, level.roll, projection=projection)
    frame = ViewFrame.from_geometry(spec.output_geometry(), projection, 200.0)
    turn = Rotation.from_euler("xz", [pitch, roll], degrees=True).as_matrix()
    center, angle = frame.rotated(frame.matrix @ turn @ frame.matrix.T).pose()
    return replace(spec, center=center, rotation_deg=angle)


def _up_error(grid: RenderSpec, pose: SkyPose) -> float:
    spec = replace(grid, center=pose.center, rotation_deg=pose.roll)
    frame = ViewFrame.from_geometry(spec.output_geometry(), spec.projection, spec.scale_arcsec)
    return float(np.degrees(np.arccos(np.clip(-frame.matrix[:, 1] @ UP, -1, 1))))


VERTICALS = (_line("vertical", (-40, 2), (-40, 35)), _line("vertical", (30, 0), (30, 25)))
MIXED = (_line("vertical", (-45, 2), (-45, 30)), _line("horizontal", (0, 0), (50, 0)))


@pytest.mark.parametrize("projection", SKY_PROJECTIONS)
@pytest.mark.parametrize("lines", [VERTICALS, MIXED])
def test_two_lines_recover_pitch_and_roll(
    projection: SkyProjection, lines: tuple[StraightenLine, ...]
) -> None:
    grid = _tilted(projection)
    result = straighten(lines, _cameras(), grid)
    assert result.pitch_solved
    assert _up_error(grid, result.pose) < 0.05
    if projection not in ("ZEA", "STG"):  # these bend verticals beside the center
        assert all(tilt is not None and abs(tilt) < 0.05 for tilt in result.after)


def test_the_result_does_not_depend_on_the_projection_of_the_drawing() -> None:
    poses = [straighten(MIXED, _cameras(), _tilted(name)).pose for name in ("TAN", "MER", "PANINI")]
    for pose in poses[1:]:
        assert pose.center == pytest.approx(poses[0].center, abs=0.01)
        assert pose.roll == pytest.approx(poses[0].roll, abs=0.01)


@pytest.mark.parametrize("projection", ["TAN", "ZEA", "CAR", "PANINI"])
def test_one_line_becomes_upright_and_a_flat_view_keeps_its_center(
    projection: SkyProjection,
) -> None:
    grid = _tilted(projection, pitch=12.0)
    result = straighten(VERTICALS[1:], _cameras(), grid)
    assert not result.pitch_solved
    assert result.before[0] is not None and abs(result.before[0]) > 1
    assert result.after[0] is not None and abs(result.after[0]) < 0.05
    if projection in ("TAN", "ZEA"):
        assert result.pose.center == pytest.approx(grid.center, abs=1e-9)


def test_neighboring_trunks_do_not_invent_a_pitch() -> None:
    lines = (VERTICALS[1], _line("vertical", (30.5, 0), (30.7, 25)))  # drawn 0.2 degrees off
    grid = _tilted("TAN")
    result = straighten(lines, _cameras(), grid)
    assert not result.pitch_solved and result.pose.center == pytest.approx(grid.center, abs=1e-9)


@pytest.mark.parametrize("projection", ["TAN", "MER", "PANINI"])
def test_drawn_lines_return_to_their_pixels(projection: SkyProjection) -> None:
    grid = replace(_tilted(projection), crop=Region(200, 100, 2500, 2400), shift=(15.0, -40.0))
    first, second = (900.0, 400.0), (930.0, 1100.0)
    line = line_from_output(grid, _cameras(), first, second)
    assert line is not None and line.kind == "vertical"
    (drawn,) = output_lines([line], _cameras(), grid)
    assert drawn is not None
    np.testing.assert_allclose(drawn, (first, second), atol=1e-6)
    assert StraightenLine.from_json(line.to_json()) == line


def test_lines_follow_removed_panels() -> None:
    lines = reindexed_lines(VERTICALS, [1, 2, 3, 4])
    assert VERTICALS[0].start[0] == 0 and len(lines) == 1
    assert lines[0].start[0] == VERTICALS[1].start[0] - 1


@pytest.mark.parametrize("projection", SKY_PROJECTIONS)
def test_a_shift_is_a_moved_crop(projection: SkyProjection) -> None:
    grid = replace(_tilted(projection), crop=Region(1000, 900, 800, 700))
    moved = replace(grid, crop=Region(970, 940, 800, 700))
    shifted = replace(grid, shift=(30.0, -40.0))
    x, y = np.meshgrid(np.linspace(0, 799, 5), np.linspace(0, 699, 5))
    first = shifted.output_geometry().forward(x, y)
    assert float(first.separation(moved.output_geometry().forward(x, y)).arcsec.max()) < 1e-6
    with pytest.raises(ValueError, match="shift"):
        replace(grid, shift=(float("nan"), 0.0)).output_region()


def test_a_shifted_flat_view_keeps_verticals_parallel_and_shows_the_old_center() -> None:
    old = _tilted("TAN", pitch=15.0)
    pose = straighten(VERTICALS, _cameras(), old).pose
    new = keeping_view(old, replace(old, center=pose.center, rotation_deg=pose.roll))
    assert abs(new.shift[1]) > 100
    middle = np.array([1500.0])
    before = old.output_geometry().forward(middle, middle)
    np.testing.assert_allclose(new.output_geometry().inverse(before), [[1500, 1500]], atol=0.1)
    for ends in output_lines(VERTICALS, _cameras(), new):
        assert ends is not None and abs(ends[0][0] - ends[1][0]) < 0.5


def test_framing_keeps_a_shift_only_with_a_fixed_size() -> None:
    panels = [
        (f"{index}", CameraGeometry(camera), Region(0, 0, 1200, 1600))
        for index, camera in _cameras().items()
    ]
    spec = replace(_tilted("CAR"), shift=(0.0, 200.0))
    free = fit_preview_grid(spec, panels, DEFAULT_JOB_CONTEXT)  # type: ignore[arg-type]
    assert free.grid.shift == (0.0, 0.0)
    locks = relative_frame_locks(spec, frozenset({"center"}), auto_frame=False)
    fixed = fit_preview_grid(spec, panels, DEFAULT_JOB_CONTEXT, locks=locks)  # type: ignore[arg-type]
    assert fixed.grid == spec
    plain = fit_preview_grid(
        replace(spec, shift=(0.0, 0.0)), panels, DEFAULT_JOB_CONTEXT, locks=locks,  # type: ignore[arg-type]
    )
    assert fixed.suggested_crop.y - plain.suggested_crop.y in (0, 200)


def test_a_shifted_tan_export_has_the_grid_of_its_preview(tmp_path) -> None:  # type: ignore[no-untyped-def]
    source = tmp_path / "panel.fits"
    wcs = WCS(naxis=2)
    wcs.wcs.ctype = ["RA---TAN", "DEC--TAN"]
    wcs.wcs.crval, wcs.wcs.crpix, wcs.wcs.cdelt = [80.0, 10.0], [60.5, 60.5], [-0.02, 0.02]
    header = wcs.to_header()
    header["FILTER"] = "L"
    data = np.zeros((120, 120), np.float32)
    data[70, 45] = 1000.0
    fits.writeto(source, data, header)
    spec = RenderSpec((80.0, 10.0), (90, 90), 72.0, shift=(12.0, -9.0))
    output = tmp_path / "shifted.fits"
    render_mosaic([source], output, spec, assume_surface_brightness=True)
    with fits.open(output) as written:
        image, exported = written[0].data, WCS(written[0].header)
    row, column = np.unravel_index(np.nanargmax(image), image.shape)
    star = wcs.pixel_to_world(45, 70)
    assert exported.pixel_to_world(column, row).separation(star).arcsec < 72
    x, y = spec.output_geometry().inverse(star)[0]
    ex, ey = exported.world_to_pixel(star)
    assert abs(float(ex) - x) < 0.05 and abs(image.shape[0] - 1 - float(ey) - y) < 0.05
    frame = preview_mosaic([source], spec, assume_surface_brightness=True)
    assert frame.output_size == (90, 90)
