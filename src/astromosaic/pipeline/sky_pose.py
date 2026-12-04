"""Yaw, pitch and roll of the sky grid relative to the panorama's level pose (R4c).

The level pose faces the middle of the panels on the horizon of their pan axis, with the
horizon level; without a determined pan axis it faces the mean panel direction with north
up. Angles in degrees turn the view from that pose: yaw about the grid's vertical (positive
to the right), then pitch about its horizontal (positive up), then roll about the view
direction (with the sign of the grid rotation).
"""

from __future__ import annotations

from dataclasses import dataclass
from math import asin, atan2, cos, degrees, radians, sin

import numpy as np
from numpy.typing import NDArray

from astromosaic.geometry import SkyProjection
from astromosaic.geometry.analytic_warp import ViewFrame
from astromosaic.pipeline.framing import SkyPose
from astromosaic.pipeline.mosaic import RenderSpec


@dataclass(frozen=True, slots=True)
class ViewAngles:
    yaw: float
    pitch: float
    roll: float


def _matrix(pose: SkyPose, projection: SkyProjection) -> NDArray[np.float64]:
    spec = RenderSpec(pose.center, (3, 3), 3600.0, pose.roll, projection=projection)
    matrix = ViewFrame.from_geometry(spec.output_geometry(), projection, 3600.0).matrix
    return np.asarray(matrix, dtype=np.float64)


def _turn(angles: ViewAngles) -> NDArray[np.float64]:
    # The grid rotation turns the local axes the other way round the view direction.
    yaw, pitch, roll = (radians(value) for value in (angles.yaw, angles.pitch, -angles.roll))
    ry = np.array([[cos(yaw), 0.0, sin(yaw)], [0.0, 1.0, 0.0], [-sin(yaw), 0.0, cos(yaw)]])
    rx = np.array([[1.0, 0.0, 0.0], [0.0, cos(pitch), -sin(pitch)], [0.0, sin(pitch), cos(pitch)]])
    rz = np.array([[cos(roll), -sin(roll), 0.0], [sin(roll), cos(roll), 0.0], [0.0, 0.0, 1.0]])
    return np.asarray(ry @ rx @ rz, dtype=np.float64)


def view_angles(level: SkyPose, pose: SkyPose, projection: SkyProjection) -> ViewAngles:
    """The yaw, pitch and roll that turn the level pose into ``pose``."""
    local = _matrix(level, projection).T @ _matrix(pose, projection)
    yaw = atan2(float(local[0, 2]), float(local[2, 2]))
    pitch = asin(max(-1.0, min(1.0, float(-local[1, 2]))))
    base = _turn(ViewAngles(degrees(yaw), degrees(pitch), 0.0))
    rest = base.T @ local
    roll = -atan2(float(rest[1, 0]), float(rest[0, 0]))
    return ViewAngles(degrees(yaw), degrees(pitch), degrees(roll))


def pose_from_angles(level: SkyPose, angles: ViewAngles, projection: SkyProjection) -> SkyPose:
    """The grid center and roll reached by turning the level pose by ``angles``."""
    frame = ViewFrame(projection, _matrix(level, projection) @ _turn(angles), (0.0, 0.0), 1.0)
    center, roll = frame.pose()
    return SkyPose(center, (roll + 180) % 360 - 180)
