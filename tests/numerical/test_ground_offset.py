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
    pan_axis,
    pans_horizon,
)
from astromosaic.alignment.ground_placement import GroundLayerPlacement

FloatArray = np.ndarray


def _placement() -> GroundLayerPlacement:
    rotations = {
        index: tuple(Rotation.from_euler("yx", [yaw, 2.0], degrees=True).as_rotvec())
        for index, yaw in enumerate((-20.0, 0.0, 20.0))
    }
    return GroundLayerPlacement(rotations, {0: 1}, frozenset(), 0.4)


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
    cameras = [
        tilt @ Rotation.from_euler("y", yaw, degrees=True).as_matrix()
        for yaw in (-40.0, -20.0, 0.0, 20.0, 40.0)
    ]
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


def test_scaled_correction_scales_the_corrected_values() -> None:
    from astromosaic.photometry import PanelCorrection, TonalTerms

    rng = np.random.default_rng(3)
    values = rng.random((50, 3)).astype(np.float64) + 0.5
    x, y = rng.random(50) * 100, rng.random(50) * 80
    tonal = TonalTerms(
        gain=(1.1, 0.9, 1.0),
        offset=(0.01, -0.02, 0.0),
        gradient=((0.01, 0.0, 0.0),) * 5,
        vignetting=((0.1, 0.1, 0.1), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0)),
        center=(50.0, 40.0),
        radius=60.0,
    )
    for correction, samples in (
        (PanelCorrection(gain=1.3, background=(0.2, 0.01, -0.03)), values[:, 0].copy()),
        (PanelCorrection(gain=0.8, background=(0.1, 0.0, 0.0), tonal=tonal), values),
    ):
        plain, scaled = samples.copy(), samples.copy()
        correction.apply(plain, x, y, 100, 80)
        correction.scaled(2.0).apply(scaled, x, y, 100, 80)
        assert np.allclose(scaled, 2.0 * plain, rtol=1e-12, atol=1e-12)
    assert PanelCorrection().scaled(1.0) == PanelCorrection()


def test_level_frame_ignores_nearly_parallel_image_axes() -> None:
    """Panning about image down with a little tilt: the down axes barely spread, the x axes do."""
    cameras = [
        np.asarray(Rotation.from_euler("yx", [np.radians(yaw), np.radians(tilt)]).as_matrix())
        for yaw, tilt in ((-10.0, 0.0), (0.0, 0.42), (10.0, 0.83))
    ]
    frame = level_frame(cameras)
    image_down = np.mean([camera[:, 1] for camera in cameras], axis=0)
    assert float(frame[:, 1] @ image_down / np.linalg.norm(image_down)) > 0.999


def test_normalized_keeps_angles_in_range_exactly() -> None:
    offset = GroundOffset(yaw=0.8, pitch=-0.3, roll=179.99, ev=0.4)
    assert offset.normalized() == offset
    assert GroundOffset(yaw=-180.0).normalized().yaw == 180.0
    assert GroundOffset(yaw=360.8).normalized().yaw == pytest.approx(0.8, abs=1e-12)


@pytest.mark.parametrize("ev", [16.5, -16.5, 1100.0])
def test_exposure_beyond_the_limit_is_refused(ev: float) -> None:
    with pytest.raises(ValueError, match="EV"):
        GroundOffset(ev=ev)


def test_exposure_at_the_limit_is_kept() -> None:
    assert GroundOffset(ev=16.0).ev == 16.0 and GroundOffset(ev=-16.0).ev == -16.0


def test_pans_horizon_tells_a_horizon_row_from_a_vertical_panorama() -> None:
    tilt = Rotation.from_euler("x", 25.0, degrees=True).as_matrix()
    row = [tilt @ Rotation.from_euler("y", yaw, degrees=True).as_matrix() for yaw in (-40, 0, 40)]
    column = [Rotation.from_euler("x", pitch, degrees=True).as_matrix() for pitch in (-30, 0, 30)]
    np.testing.assert_allclose(abs(pan_axis(row) @ tilt[:, 1]), 1.0, atol=1e-9)
    assert pans_horizon(row)
    assert not pans_horizon(column)  # a tilt about the image rows lies on its side in MER
    assert pan_axis(row[:1]) is None and not pans_horizon(row[:1])
