"""Drag the sky grid's center and roll in the viewer (R4b).

A drag keeps the grid's size, scale, projection and crop and turns the sky. Moving keeps
the sky point grabbed at the press under the pointer; rolling turns the sky about the grid
center by the angle the pointer sweeps around it. Each update returns the view frame for
the analytic GPU warp, and `finish` turns the last frame into the grid's center and roll.
Positions are output pixel coordinates of the preview grid (pixel centers at integers).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from math import acos, atan2, cos, hypot, isfinite, pi, sin
from typing import Literal

import numpy as np
from numpy.typing import NDArray

from astromosaic.geometry import PanelGeometry
from astromosaic.geometry.analytic_warp import PROJECTION_CODES, ViewFrame, rotation_between
from astromosaic.pipeline.mosaic import RenderSpec

type DragMode = Literal["move", "roll"]


def _direction(geometry: PanelGeometry, point: tuple[float, float]) -> NDArray[np.float64] | None:
    sky = geometry.forward(np.array([point[0]]), np.array([point[1]])).icrs
    vector = np.asarray(sky.cartesian.xyz.value, dtype=np.float64).reshape(3)
    return vector / np.linalg.norm(vector) if np.isfinite(vector).all() else None


def _yaw_pitch(
    source: NDArray[np.float64], target: NDArray[np.float64]
) -> NDArray[np.float64] | None:
    """Pitch about the view's x axis, then yaw about its y axis, taking source to target.

    The yaw axis is the grid's vertical: the native pole of a cylindrical grid. A drag
    along a row therefore turns the sky about the pole and keeps the horizon level, as
    in panorama editors. None when no pitch reaches the target's height.
    """
    a1, b1, c1 = source
    a0, b0, c0 = target
    radius = hypot(b1, c1)
    if radius < 1e-12 or abs(b0) > radius:
        return None
    pitch = acos(max(-1.0, min(1.0, b0 / radius))) - atan2(c1, b1)
    pitch = (pitch + pi) % (2 * pi) - pi
    other = (-acos(max(-1.0, min(1.0, b0 / radius))) - atan2(c1, b1) + pi) % (2 * pi) - pi
    if abs(other) < abs(pitch):
        pitch = other
    rx = np.array([[1.0, 0.0, 0.0], [0.0, cos(pitch), -sin(pitch)], [0.0, sin(pitch), cos(pitch)]])
    a, _, c = rx @ source
    yaw = atan2(a0, c0) - atan2(a, c)
    ry = np.array([[cos(yaw), 0.0, sin(yaw)], [0.0, 1.0, 0.0], [-sin(yaw), 0.0, cos(yaw)]])
    return np.asarray(ry @ rx, dtype=np.float64)


@dataclass(frozen=True, slots=True)
class SkyDrag:
    spec: RenderSpec
    mode: DragMode
    geometry: PanelGeometry
    start: ViewFrame
    grabbed: NDArray[np.float64] | None  # sky direction under the press, when moving
    angle: float  # pointer angle around the grid center at the press, when rolling

    @classmethod
    def begin(cls, spec: RenderSpec, mode: DragMode, point: tuple[float, float]) -> SkyDrag | None:
        """Start a drag at ``point``, or None where the press has no sky position."""
        if spec.projection not in PROJECTION_CODES:
            return None
        geometry = spec.output_geometry()
        frame = ViewFrame.from_geometry(geometry, spec.projection, spec.scale_arcsec)
        if mode == "move":
            grabbed = _direction(geometry, point)
            if grabbed is None:
                return None
            return cls(spec, mode, geometry, frame, grabbed, 0.0)
        dx, dy = point[0] - frame.center[0], point[1] - frame.center[1]
        if dx == dy == 0:
            return None
        return cls(spec, mode, geometry, frame, None, atan2(dy, dx))

    def update(self, point: tuple[float, float]) -> ViewFrame:
        """The view frame with the drag carried to ``point``."""
        if self.mode == "move":
            assert self.grabbed is not None
            under = _direction(self.geometry, point)
            if under is None:
                return self.start
            # The turned sky shows the grabbed point where `under` was.
            local = self.start.matrix
            turn = _yaw_pitch(local.T @ under, local.T @ self.grabbed)
            if turn is None:
                return self.start.rotated(rotation_between(under, self.grabbed))
            return self.start.rotated(local @ turn @ local.T)
        dx, dy = point[0] - self.start.center[0], point[1] - self.start.center[1]
        if dx == dy == 0:
            return self.start
        angle = self.angle - atan2(dy, dx)
        about = np.array(
            [[cos(angle), -sin(angle), 0.0], [sin(angle), cos(angle), 0.0], [0, 0, 1.0]]
        )
        local = self.start.matrix
        return self.start.rotated(local @ about @ local.T)

    def finish(self, frame: ViewFrame) -> RenderSpec:
        """The grid with the center and roll of ``frame``."""
        center, roll = frame.pose()
        if not all(isfinite(value) for value in (*center, roll)):
            return self.spec
        return replace(self.spec, center=center, rotation_deg=(roll + 180) % 360 - 180)
