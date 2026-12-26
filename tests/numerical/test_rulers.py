"""Ruler ticks and the horizon line of the sky preview (R4c)."""

import numpy as np
import pytest

from astromosaic.core import Region
from astromosaic.pipeline.framing import SkyPose
from astromosaic.pipeline.mosaic import RenderSpec
from astromosaic.pipeline.rulers import (
    Guide,
    angle_profile,
    degree_step,
    degree_ticks,
    grid_center,
    horizon_line,
    pixel_step,
    pixel_ticks,
)
from astromosaic.pipeline.sky_pose import ViewAngles, pose_from_angles


def _angle(spec: RenderSpec, point: tuple[float, float]) -> float:
    cx, cy = grid_center(spec)
    sky = spec.output_geometry().forward(np.array([cx, point[0]]), np.array([cy, point[1]])).icrs
    vectors = np.asarray(sky.cartesian.xyz.value).T
    return float(np.degrees(np.arccos(np.clip(vectors[0] @ vectors[1], -1, 1))))


def test_steps_are_round_numbers() -> None:
    assert pixel_step(37) == 50 and pixel_step(0.3) == pytest.approx(0.5) and pixel_step(100) == 100
    assert degree_step(3) == 5 and degree_step(12) == 15 and degree_step(500) == 90
    np.testing.assert_allclose(pixel_ticks(-12, 31, 10), [-10, 0, 10, 20, 30])
    with pytest.raises(ValueError):
        pixel_step(0)


@pytest.mark.parametrize("projection", ["TAN", "ZEA", "CAR", "PANINI"])
def test_degree_ticks_sit_at_their_angle_within_a_pixel(projection: str) -> None:
    spec = RenderSpec(
        (80.0, 20.0), (1201, 801), 180.0, 10.0, crop=Region(100, 50, 900, 700), projection=projection  # type: ignore[arg-type]
    )
    for axis in ("x", "y"):
        coords, angles = angle_profile(spec, axis)
        ticks = degree_ticks(coords, angles, 5.0)
        assert len(ticks) >= 4 and any(value == 0 for _, value in ticks)
        cx, cy = grid_center(spec)
        scale = spec.scale_arcsec / 3600
        for position, value in ticks:
            point = (position, cy) if axis == "x" else (cx, position)
            assert _angle(spec, point) == pytest.approx(abs(value), abs=scale)
            offset = position - cx if axis == "x" else cy - position  # up is positive
            assert np.sign(offset) == np.sign(value) or value == 0


def test_grid_center_follows_the_crop() -> None:
    spec = RenderSpec((80.0, 20.0), (101, 81), 60.0, 0.0, crop=Region(20, 10, 50, 40))
    assert grid_center(spec) == pytest.approx((30.0, 30.0))


@pytest.mark.parametrize("projection", ["TAN", "CAR", "STG"])
def test_the_level_horizon_is_the_middle_row_at_pitch_zero(projection: str) -> None:
    level = SkyPose((70.0, 25.0), 17.0)
    spec = RenderSpec(level.center, (801, 501), 300.0, level.roll, projection=projection)  # type: ignore[arg-type]
    line = horizon_line(spec, level)
    finite = line[np.isfinite(line).all(axis=1)]
    assert len(finite) > 50
    np.testing.assert_allclose(finite[:, 1], 250.0, atol=1e-6)
    # Pitched up by 10 degrees the horizon drops below the center.
    up = pose_from_angles(level, ViewAngles(0.0, 10.0, 0.0), projection)  # type: ignore[arg-type]
    raised = RenderSpec(up.center, (801, 501), 300.0, up.roll, projection=projection)  # type: ignore[arg-type]
    middle = horizon_line(raised, level)
    finite = middle[np.isfinite(middle).all(axis=1)]
    near = finite[np.argmin(np.abs(finite[:, 0] - 400))]
    assert near[1] > 250 + 0.9 * 10 * 3600 / 300


@pytest.mark.parametrize("projection", ["TAN", "ZEA", "CAR", "MER"])
def test_the_horizon_shows_just_outside_a_cropped_picture(projection: str) -> None:
    """A panorama cropped to its panels often ends a little above the horizon."""
    level = SkyPose((70.0, 25.0), 17.0)
    spec = RenderSpec(
        level.center, (801, 501), 300.0, level.roll, Region(0, 0, 801, 240), projection=projection  # type: ignore[arg-type]
    )
    line = horizon_line(spec, level)
    finite = line[np.isfinite(line).all(axis=1)]
    assert len(finite) > 50
    np.testing.assert_allclose(finite[:, 1], 250.0, atol=1e-6)  # ten pixels below the picture


def test_guides_need_an_axis_and_a_finite_position() -> None:
    assert Guide("vertical", 12.5).position == 12.5
    with pytest.raises(ValueError):
        Guide("diagonal", 1.0)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        Guide("horizontal", float("nan"))
