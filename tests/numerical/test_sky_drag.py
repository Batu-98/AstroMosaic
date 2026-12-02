"""Viewer drags of the sky grid's center and roll."""

from math import atan2, cos, hypot, sin

import numpy as np
import pytest

from astromosaic.core import Region
from astromosaic.geometry.analytic_warp import ViewFrame
from astromosaic.pipeline.mosaic import RenderSpec
from astromosaic.pipeline.sky_drag import SkyDrag


def _direction(spec: RenderSpec, point: tuple[float, float]) -> np.ndarray:
    sky = spec.output_geometry().forward(np.array([point[0]]), np.array([point[1]])).icrs
    return np.asarray(sky.cartesian.xyz.value, dtype=np.float64).reshape(3)


def _angle_deg(first: np.ndarray, second: np.ndarray) -> float:
    return float(np.degrees(np.arctan2(np.linalg.norm(np.cross(first, second)), first @ second)))


@pytest.mark.parametrize("projection", ["TAN", "STG", "CAR", "MER", "PANINI"])
def test_view_frame_pose_returns_the_grid_center_and_roll(projection: str) -> None:
    for center, roll in (((130.0, 35.0), 23.0), ((10.0, -60.0), -140.0), ((200.0, 0.0), 90.0)):
        spec = RenderSpec(
            center, (301, 201), 90.0, roll, crop=Region(20, 10, 200, 150), projection=projection
        )  # type: ignore[arg-type]
        pose = ViewFrame.from_geometry(spec.output_geometry(), projection, 90.0).pose()
        np.testing.assert_allclose([*pose[0], pose[1]], [*center, roll], atol=1e-7)


@pytest.mark.parametrize("projection", ["TAN", "STG", "CAR", "PANINI"])
def test_moving_keeps_the_grabbed_sky_under_the_pointer(projection: str) -> None:
    spec = RenderSpec((130.0, 35.0), (801, 601), 120.0, 15.0, projection=projection)  # type: ignore[arg-type]
    press, pointer = (300.0, 240.0), (520.0, 410.0)
    drag = SkyDrag.begin(spec, "move", press)
    assert drag is not None
    grabbed = _direction(spec, press)
    moved = drag.finish(drag.update(pointer))
    assert moved.size == spec.size and moved.projection == spec.projection
    assert _angle_deg(_direction(moved, pointer), grabbed) * 3600 < 1e-3
    # The view frame used while dragging is the frame of the finished grid.
    frame = drag.update(pointer)
    finished = ViewFrame.from_geometry(moved.output_geometry(), projection, spec.scale_arcsec)
    np.testing.assert_allclose(frame.matrix, finished.matrix, atol=1e-9)


@pytest.mark.parametrize("projection", ["TAN", "STG"])
def test_rolling_turns_the_sky_with_the_pointer_about_the_center(projection: str) -> None:
    spec = RenderSpec((130.0, 35.0), (801, 601), 120.0, 15.0, projection=projection)  # type: ignore[arg-type]
    center = (400.0, 300.0)
    press, pointer = (600.0, 300.0), (400.0 + 150 * cos(1.0), 300.0 + 150 * sin(1.0))
    drag = SkyDrag.begin(spec, "roll", press)
    assert drag is not None
    rolled = drag.finish(drag.update(pointer))
    # The sky grabbed at the press appears at the press turned by the swept angle.
    turn = atan2(pointer[1] - center[1], pointer[0] - center[0])
    radius = hypot(press[0] - center[0], press[1] - center[1])
    target = (center[0] + radius * cos(turn), center[1] + radius * sin(turn))
    assert _angle_deg(_direction(rolled, target), _direction(spec, press)) * 3600 < 1e-3
    assert rolled.center == pytest.approx(spec.center)


def test_drag_needs_a_sky_position_under_the_press() -> None:
    spec = RenderSpec((130.0, 35.0), (801, 601), 1800.0, 0.0, projection="ZEA")
    assert SkyDrag.begin(spec, "move", (0.0, 0.0)) is None  # outside the ZEA disk
    assert SkyDrag.begin(spec, "roll", (400.0, 300.0)) is None  # at the center


def test_a_drag_along_a_row_turns_a_cylindrical_grid_about_its_pole() -> None:
    spec = RenderSpec((130.0, 35.0), (801, 601), 360.0, 15.0, projection="CAR")
    drag = SkyDrag.begin(spec, "move", (250.0, 150.0))
    assert drag is not None
    frame = drag.update((560.0, 150.0))
    # The y axis at the center of a cylindrical grid is its native pole: the horizon stays.
    np.testing.assert_allclose(frame.matrix[:, 1], drag.start.matrix[:, 1], atol=1e-12)
    moved = drag.finish(frame)
    assert _angle_deg(_direction(moved, (560.0, 150.0)), _direction(spec, (250.0, 150.0))) < 1e-6
