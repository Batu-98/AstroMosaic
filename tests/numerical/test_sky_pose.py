"""Yaw, pitch and roll of the sky grid relative to the level pose (R4c)."""

from math import cos, radians, sin
from pathlib import Path

import numpy as np
import pytest
from numpy.typing import NDArray
from scipy.spatial.transform import Rotation

from astromosaic.core import Region
from astromosaic.core.job import DEFAULT_JOB_CONTEXT
from astromosaic.geometry.camera import LensIntrinsics, PanelCamera
from astromosaic.geometry.camera_sky import CameraGeometry
from astromosaic.pipeline.framing import SkyPose, level_pose
from astromosaic.pipeline.mosaic import RenderSpec
from astromosaic.pipeline.sky_pose import ViewAngles, pose_from_angles, view_angles


def _unit(ra: NDArray[np.float64], dec: NDArray[np.float64]) -> NDArray[np.float64]:
    ra, dec = np.radians(ra), np.radians(dec)
    return np.stack((np.cos(dec) * np.cos(ra), np.cos(dec) * np.sin(ra), np.sin(dec)), axis=-1)

def _camera(direction: tuple[float, float], focal_px: float = 400.0) -> CameraGeometry:
    ra, dec = map(radians, direction)
    forward = np.array([cos(dec) * cos(ra), cos(dec) * sin(ra), sin(dec)])
    east = np.array([-sin(ra), cos(ra), 0.0])
    up = np.cross(forward, east)
    # Columns: camera x (right), y (down) and z (forward) in ICRS.
    matrix = np.column_stack((-east, -up, forward))
    rotation = tuple(float(value) for value in Rotation.from_matrix(matrix).as_rotvec())
    intrinsics = LensIntrinsics(800, 600, focal_px)
    return CameraGeometry(PanelCamera(intrinsics, rotation), anchored=True)  # type: ignore[arg-type]

def _pan_head_camera(
    axis: NDArray[np.float64], azimuth: float, altitude: float, *, portrait: bool = False
) -> CameraGeometry:
    u = np.cross(axis, (1.0, 0.0, 0.0))
    u /= np.linalg.norm(u)
    v = np.cross(axis, u)
    az, alt = radians(azimuth), radians(altitude)
    forward = cos(alt) * (cos(az) * u + sin(az) * v) + sin(alt) * axis
    right = np.cross(forward, axis)
    right /= np.linalg.norm(right)
    down = np.cross(forward, right)
    if portrait:
        right, down = down, -right
    matrix = np.column_stack((right, down, forward))
    rotation = tuple(float(value) for value in Rotation.from_matrix(matrix).as_rotvec())
    intrinsics = LensIntrinsics(800, 600, 500.0)
    return CameraGeometry(PanelCamera(intrinsics, rotation), anchored=True)  # type: ignore[arg-type]


_LEVEL = SkyPose((75.0, 20.0), 12.0)


def _direction(pose: SkyPose, projection: str, point: tuple[float, float]) -> np.ndarray:
    spec = RenderSpec(pose.center, (201, 201), 360.0, pose.roll, projection=projection)  # type: ignore[arg-type]
    sky = spec.output_geometry().forward(np.array([point[0]]), np.array([point[1]])).icrs
    return np.asarray(sky.cartesian.xyz.value, dtype=np.float64).reshape(3)


@pytest.mark.parametrize("projection", ["TAN", "STG", "CAR", "PANINI"])
@pytest.mark.parametrize("angles", [(0, 0, 0), (35, -12, 7), (-150, 40, -95), (10, 0, 180)])
def test_angles_round_trip(projection: str, angles: tuple[float, float, float]) -> None:
    pose = pose_from_angles(_LEVEL, ViewAngles(*angles), projection)  # type: ignore[arg-type]
    back = view_angles(_LEVEL, pose, projection)  # type: ignore[arg-type]
    expected = np.array(angles, dtype=float)
    expected[2] = (expected[2] + 180) % 360 - 180
    got = np.array([back.yaw, back.pitch, (back.roll + 180) % 360 - 180])
    if abs(expected[2]) == 180:
        got[2], expected[2] = abs(got[2]), 180
    np.testing.assert_allclose(got, expected, atol=1e-7)


def test_zero_angles_are_the_level_pose() -> None:
    pose = pose_from_angles(_LEVEL, ViewAngles(0, 0, 0), "TAN")
    assert pose.center == pytest.approx(_LEVEL.center) and pose.roll == pytest.approx(_LEVEL.roll)


def test_positive_yaw_turns_right_and_positive_pitch_up() -> None:
    center = _direction(_LEVEL, "TAN", (100, 100))
    right = _direction(_LEVEL, "TAN", (150, 100))
    up = _direction(_LEVEL, "TAN", (100, 50))
    yawed = pose_from_angles(_LEVEL, ViewAngles(5, 0, 0), "TAN")
    pitched = pose_from_angles(_LEVEL, ViewAngles(0, 5, 0), "TAN")
    assert _unit(np.array([yawed.center[0]]), np.array([yawed.center[1]]))[0] @ right > center @ right
    assert _unit(np.array([pitched.center[0]]), np.array([pitched.center[1]]))[0] @ up > center @ up
    rolled = pose_from_angles(_LEVEL, ViewAngles(0, 0, 5), "TAN")
    assert rolled.roll == pytest.approx(_LEVEL.roll + 5)


@pytest.mark.parametrize("portrait", [False, True])
def test_level_pose_faces_the_panels_on_a_level_horizon(portrait: bool) -> None:
    zenith = _unit(np.array([75.0]), np.array([40.0]))[0]
    panels = [
        (Path(f"{row}-{azimuth}.fits"), _pan_head_camera(zenith, azimuth, altitude, portrait=portrait),
         Region(0, 0, 800, 600))
        for row, altitude in enumerate((15.0, 50.0))
        for azimuth in range(-60, 61, 30)
    ]
    level = level_pose(panels, DEFAULT_JOB_CONTEXT)
    assert level is not None
    center = _unit(np.array([level.center[0]]), np.array([level.center[1]]))[0]
    assert abs(float(center @ zenith)) < 1e-9  # on the horizon
    facing = _pan_head_camera(zenith, 0.0, 0.0).camera.pixels_to_vectors(
        np.array([399.5]), np.array([299.5])
    )[0][0]
    assert np.degrees(np.arccos(min(1.0, float(center @ facing)))) < 0.5
    # Screen up at the center is the zenith direction: the horizon is level.
    above = _direction(level, "TAN", (100, 90))
    below = _direction(level, "TAN", (100, 110))
    tangent = above - below
    tangent /= np.linalg.norm(tangent)
    expected = zenith - (zenith @ center) * center
    expected /= np.linalg.norm(expected)
    assert float(tangent @ expected) > 1 - 1e-6
    # A camera panned 30 degrees right and tilted 10 degrees up reads as yaw 30, pitch 10.
    turned = _pan_head_camera(zenith, 30.0, 10.0).camera.pixels_to_vectors(
        np.array([399.5]), np.array([299.5])
    )[0][0]
    ra, dec = np.degrees(np.arctan2(turned[1], turned[0])) % 360, np.degrees(np.arcsin(turned[2]))
    # The pan direction of the test head is not screen-fixed; one of the two yaws matches.
    reached = [pose_from_angles(level, ViewAngles(yaw, 10, 0), "TAN").center for yaw in (30, -30)]
    assert any(center == pytest.approx((ra, dec), abs=1e-6) for center in reached)


def test_level_pose_without_a_pan_axis_faces_the_mean_north_up() -> None:
    panels = [(Path("a.fits"), _camera((40.0, 10.0)), Region(0, 0, 800, 600))]
    level = level_pose(panels, DEFAULT_JOB_CONTEXT)
    assert level is not None and level.roll == 0.0
    assert level.center == pytest.approx((40.0, 10.0), abs=0.05)
    assert cos(radians(level.center[1])) * sin(radians(level.center[0])) == pytest.approx(
        cos(radians(10.0)) * sin(radians(40.0)), abs=1e-3
    )
