"""Dragging the ground layer in the viewer (S4b): the drag yields the typed offset."""

from math import atan2, degrees, radians

import numpy as np
from numpy.typing import NDArray
from scipy.spatial.transform import Rotation

from astromosaic.alignment.ground_offset import GroundOffset, offset_matrix
from astromosaic.pipeline.ground_drag import GroundDrag
from astromosaic.pipeline.mosaic import RenderSpec

FloatArray = NDArray[np.float64]
SPEC = RenderSpec((120.0, -10.0), (800, 600), 120.0, rotation_deg=7.0)


def _direction(point: tuple[float, float]) -> FloatArray:
    sky = SPEC.output_geometry().forward(np.array([point[0]]), np.array([point[1]])).icrs
    vector = np.asarray(sky.cartesian.xyz.value, dtype=np.float64).reshape(3)
    return vector / np.linalg.norm(vector)


def _level() -> FloatArray:
    """A level frame looking near the view center, tilted 12° against the grid's rows."""
    forward = _direction((380.0, 320.0))
    below = _direction((380.0, 420.0))
    down = below - float(below @ forward) * forward
    down /= np.linalg.norm(down)
    frame = np.column_stack((np.cross(down, forward), down, forward))
    tilt = Rotation.from_rotvec(np.radians(12.0) * forward).as_matrix()
    return np.asarray(tilt @ frame)


LEVEL = _level()


def _turn(offset: GroundOffset) -> FloatArray:
    return np.asarray(LEVEL @ offset_matrix(offset) @ LEVEL.T)


def _carried(start: GroundOffset, end: GroundOffset, point: tuple[float, float]) -> FloatArray:
    """Where the ground shown at ``point`` under ``start`` appears under ``end``."""
    return np.asarray(_turn(end) @ _turn(start).T @ _direction(point))


def _angle(a: FloatArray, b: FloatArray) -> float:
    return degrees(float(np.arccos(np.clip(a @ b, -1.0, 1.0))))


def test_ground_drag_matches_typed_offset() -> None:
    start = GroundOffset(yaw=3.0, pitch=-2.0, roll=4.0, ev=0.5)
    p0, p1 = (300.0, 350.0), (420.0, 290.0)
    drag = GroundDrag.begin(start, "move", p0, SPEC, LEVEL)
    assert drag is not None
    moved = drag.update(p1)
    assert moved.roll == start.roll and moved.ev == start.ev
    # Typing the returned values moves the grabbed ground point to the pointer.
    assert _angle(_carried(start, moved, p0), _direction(p1)) <= 1e-6
    assert drag.finish() == moved.normalized()


def test_shift_holds_one_axis() -> None:
    start = GroundOffset(yaw=1.0, pitch=2.0)
    drag = GroundDrag.begin(start, "move", (400.0, 300.0), SPEC, LEVEL)
    assert drag is not None
    across = drag.update((520.0, 330.0), lock=True)  # mostly horizontal: yaw alone
    assert across.pitch == start.pitch and across.yaw != start.yaw
    down = drag.update((410.0, 200.0), lock=True)  # mostly vertical: pitch alone
    assert down.yaw == start.yaw and down.pitch != start.pitch
    free = drag.update((520.0, 330.0))
    assert free.yaw != start.yaw and free.pitch != start.pitch


def test_roll_drag_adds_the_swept_angle() -> None:
    start = GroundOffset(roll=-5.0)
    center = (399.5, 299.5)
    p0, p1 = (center[0] + 100.0, center[1]), (center[0], center[1] - 100.0)
    drag = GroundDrag.begin(start, "roll", p0, SPEC, LEVEL)
    assert drag is not None
    rolled = drag.update(p1)
    swept = degrees(atan2(0.0, 100.0) - atan2(-100.0, 0.0))  # pointer turned counterclockwise
    assert abs(rolled.roll - (start.roll + swept)) <= 1e-9
    assert rolled.yaw == start.yaw and rolled.pitch == start.pitch


def test_drag_without_motion_keeps_the_offset() -> None:
    start = GroundOffset(yaw=-7.5, pitch=1.25, roll=radians(30.0))
    drag = GroundDrag.begin(start, "move", (250.0, 180.0), SPEC, LEVEL)
    assert drag is not None
    still = drag.update((250.0, 180.0))
    for name in ("yaw", "pitch", "roll"):
        assert abs(getattr(still, name) - getattr(start, name)) <= 1e-9
