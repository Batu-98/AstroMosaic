"""The user's ground layer offset relative to the automatic placement (SG S4b)."""

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from astromosaic.alignment.ground_offset import (
    GroundOffset,
    apply_offset,
    ev_gain,
    level_frame,
    offset_matrix,
)
from astromosaic.alignment.ground_placement import GroundLayerPlacement

FloatArray = np.ndarray


def _placement() -> GroundLayerPlacement:
    rotations = {
        index: tuple(Rotation.from_euler("yx", [yaw, 2.0], degrees=True).as_rotvec())
        for index, yaw in enumerate((-20.0, 0.0, 20.0))
    }
    return GroundLayerPlacement(rotations, {0: 1}, frozenset(), 0.4)  # type: ignore[arg-type]


def _angle(a: FloatArray, b: FloatArray) -> float:
    return float(np.degrees(np.arccos(np.clip(np.dot(a, b), -1.0, 1.0))))


def test_zero_offset_returns_the_same_placement() -> None:
    placement = _placement()
    assert GroundOffset().is_zero
    assert apply_offset(placement, GroundOffset()) is placement


def test_yaw_only_turns_the_view_direction_by_that_angle() -> None:
    placement = _placement()
    moved = apply_offset(placement, GroundOffset(yaw=1.25))
    for index, vector in placement.rotations.items():
        before = Rotation.from_rotvec(vector).as_matrix()[:, 2]
        after = Rotation.from_rotvec(moved.rotations[index]).as_matrix()[:, 2]
        # Each camera's view turns about the vertical: by 1.25 deg on the horizon.
        assert abs(_angle(before, after) - 1.25 * np.cos(np.radians(2.0))) < 1e-3
    assert moved.references == placement.references and moved.drift_deg == placement.drift_deg


def test_signs_move_the_ground_right_up_and_counterclockwise() -> None:
    forward = np.array([0.0, 0.0, 1.0])  # level frame: x right, y down, z forward
    right = offset_matrix(GroundOffset(yaw=5.0)) @ forward
    up = offset_matrix(GroundOffset(pitch=5.0)) @ forward
    turned = offset_matrix(GroundOffset(roll=5.0)) @ np.array([1.0, 0.0, 0.0])
    assert right[0] > 0 and abs(right[1]) < 1e-12
    assert up[1] < 0 and abs(up[0]) < 1e-12
    assert turned[1] < 0  # the right edge rises: counterclockwise on screen


def test_level_frame_puts_the_pan_axis_up() -> None:
    tilt = Rotation.from_euler("x", 25.0, degrees=True).as_matrix()  # the head leans
    cameras = [tilt @ Rotation.from_euler("y", yaw, degrees=True).as_matrix()
               for yaw in (-40.0, -20.0, 0.0, 20.0, 40.0)]
    frame = level_frame(cameras)
    np.testing.assert_allclose(frame.T @ frame, np.eye(3), atol=1e-12)
    np.testing.assert_allclose(frame[:, 1], tilt[:, 1], atol=1e-9)  # down = pan axis down
    yawed = frame @ offset_matrix(GroundOffset(yaw=7.0)) @ frame.T
    # A yaw about the pan axis maps every camera onto the same circle (no tilt).
    for camera in cameras:
        assert abs(float((yawed @ camera[:, 2]) @ tilt[:, 1])) < 1e-9


def test_roll_180_and_yaw_360_normalize() -> None:
    offset = GroundOffset(yaw=360.0, pitch=0.0, roll=-180.0).normalized()
    assert offset.yaw == 0.0 and offset.roll == 180.0
    matrix = offset_matrix(GroundOffset(yaw=360.0, roll=180.0))
    np.testing.assert_allclose(matrix @ matrix.T, np.eye(3), atol=1e-12)
    np.testing.assert_allclose(matrix, offset_matrix(offset), atol=1e-12)
    placement = _placement()
    first = apply_offset(placement, GroundOffset(yaw=360.0, roll=180.0))
    second = apply_offset(placement, GroundOffset(yaw=360.0, roll=180.0))
    assert first.rotations == second.rotations


def test_ev_gain_is_a_power_of_two() -> None:
    assert ev_gain(1.0) == 2.0 and ev_gain(-1.0) == 0.5 and ev_gain(0.0) == 1.0


def test_dragged_and_typed_offsets_agree() -> None:
    steps = np.full(50, 0.037)
    dragged = GroundOffset()
    for step in steps:  # a drag adds its increments one axis at a time
        dragged = dragged.turned(yaw=float(step))
    for step in steps:
        dragged = dragged.turned(pitch=float(-step))
    typed = GroundOffset(yaw=float(steps.sum()), pitch=float(-steps.sum()))
    assert abs(dragged.yaw - typed.yaw) < 1e-6 and abs(dragged.pitch - typed.pitch) < 1e-6
    difference = offset_matrix(dragged) @ offset_matrix(typed).T
    angle = np.degrees(np.arccos(np.clip((np.trace(difference) - 1) / 2, -1.0, 1.0)))
    assert angle < 1e-6


def test_offset_values_must_be_finite() -> None:
    with pytest.raises(ValueError):
        GroundOffset(yaw=float("nan"))
