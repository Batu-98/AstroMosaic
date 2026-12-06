"""Drag the ground layer in the viewer (S4b of Sky + Ground).

The drag changes the stored offset directly (`GroundOffset`), so a drag and typed values
give the same result. Moving keeps the ground point grabbed at the press under the
pointer: the offset turn ``T = Ry(yaw) · Rx(pitch) · Rz(-roll)`` acts in the level frame
``F`` (`level_frame`), so the new yaw and pitch solve ``Ry · Rx · u = v`` with
``u = Rz(-roll) · Tₛᵀ · Fᵀ · d`` (the grabbed ground at its automatic place) and
``v = Fᵀ · d'`` (the pointer). Rolling adds the angle the pointer sweeps around the grid
center. Positions are output pixel coordinates of the preview grid (pixel centers at
integers). A locked move follows only the larger of the pointer's horizontal and vertical
travel and changes yaw alone or pitch alone.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from math import atan2, cos, degrees, radians, sin

import numpy as np
from numpy.typing import NDArray

from astromosaic.alignment.ground_offset import GroundOffset, offset_matrix
from astromosaic.geometry import PanelGeometry
from astromosaic.geometry.analytic_warp import PROJECTION_CODES, ViewFrame
from astromosaic.pipeline.mosaic import RenderSpec
from astromosaic.pipeline.sky_drag import DragMode, yaw_pitch_angles

FloatArray = NDArray[np.float64]


def _direction(geometry: PanelGeometry, point: tuple[float, float]) -> FloatArray | None:
    sky = geometry.forward(np.array([point[0]]), np.array([point[1]])).icrs
    vector = np.asarray(sky.cartesian.xyz.value, dtype=np.float64).reshape(3)
    return vector / np.linalg.norm(vector) if np.isfinite(vector).all() else None


def _rz(angle: float) -> FloatArray:
    return np.array([[cos(angle), -sin(angle), 0.0], [sin(angle), cos(angle), 0.0], [0, 0, 1.0]])


def _rx(angle: float) -> FloatArray:
    return np.array(
        [[1.0, 0.0, 0.0], [0.0, cos(angle), -sin(angle)], [0.0, sin(angle), cos(angle)]]
    )


def _ry(angle: float) -> FloatArray:
    return np.array(
        [[cos(angle), 0.0, sin(angle)], [0.0, 1.0, 0.0], [-sin(angle), 0.0, cos(angle)]]
    )


@dataclass(slots=True)
class GroundDrag:
    start: GroundOffset
    mode: DragMode
    spec: RenderSpec
    level: FloatArray  # the level frame F: columns right, down and forward in the sky frame
    geometry: PanelGeometry
    view: ViewFrame  # the undragged grid, which the viewer draws through while dragging
    grabbed: FloatArray | None  # level-frame direction of the grabbed ground at automatic
    angle: float  # pointer angle around the grid center at the press, when rolling
    press: tuple[float, float]
    last: GroundOffset = field(init=False)

    def __post_init__(self) -> None:
        self.last = self.start

    @classmethod
    def begin(
        cls,
        offset: GroundOffset,
        mode: DragMode,
        point: tuple[float, float],
        spec: RenderSpec,
        level: FloatArray,
    ) -> GroundDrag | None:
        """Start a drag at ``point``, or None where the press has no sky position."""
        if spec.projection not in PROJECTION_CODES:
            return None
        geometry = spec.output_geometry()
        view = ViewFrame.from_geometry(geometry, spec.projection, spec.scale_arcsec)
        level = np.asarray(level, dtype=np.float64)
        if mode == "move":
            shown = _direction(geometry, point)
            if shown is None:
                return None
            grabbed = offset_matrix(offset).T @ level.T @ shown
            return cls(offset, mode, spec, level, geometry, view, grabbed, 0.0, point)
        dx, dy = point[0] - view.center[0], point[1] - view.center[1]
        if dx == dy == 0:
            return None
        return cls(offset, mode, spec, level, geometry, view, None, atan2(dy, dx), point)

    def locked(self, point: tuple[float, float]) -> tuple[float, float]:
        """``point`` kept on the press row or column, whichever it has moved less from."""
        dx, dy = point[0] - self.press[0], point[1] - self.press[1]
        return (point[0], self.press[1]) if abs(dx) >= abs(dy) else (self.press[0], point[1])

    def update(self, point: tuple[float, float], *, lock: bool = False) -> GroundOffset:
        """The offset with the drag carried to ``point``; ``lock`` changes one angle only."""
        if self.mode == "roll":
            dx, dy = point[0] - self.view.center[0], point[1] - self.view.center[1]
            if dx == dy == 0:
                return self.last
            # Screen rows run down, so a counterclockwise sweep lowers the pointer angle.
            swept = degrees(self.angle - atan2(dy, dx))
            self.last = replace(self.start, roll=self.start.roll + swept)
            return self.last
        assert self.grabbed is not None
        horizontal = abs(point[0] - self.press[0]) >= abs(point[1] - self.press[1])
        under = _direction(self.geometry, self.locked(point) if lock else point)
        if under is None:
            return self.last
        target = self.level.T @ under
        source = _rz(radians(-self.start.roll)) @ self.grabbed
        if lock and horizontal:  # yaw alone: turn the pitched ground about the down axis
            turned = _rx(radians(self.start.pitch)) @ source
            yaw = atan2(target[0], target[2]) - atan2(turned[0], turned[2])
            angles: tuple[float, float] | None = (yaw, radians(self.start.pitch))
        elif lock:  # pitch alone: undo the yaw, then turn about the right axis
            wanted = _ry(radians(-self.start.yaw)) @ target
            pitch = atan2(wanted[2], wanted[1]) - atan2(source[2], source[1])
            angles = (radians(self.start.yaw), pitch)
        else:
            angles = yaw_pitch_angles(source, target)
        if angles is None:
            return self.last
        yaw, pitch = (degrees(value) for value in angles)
        if lock and horizontal:
            self.last = replace(self.start, yaw=_near(yaw, self.start.yaw))
        elif lock:
            self.last = replace(self.start, pitch=_near(pitch, self.start.pitch))
        else:
            self.last = replace(
                self.start, yaw=_near(yaw, self.start.yaw), pitch=_near(pitch, self.start.pitch)
            )
        return self.last

    def finish(self) -> GroundOffset:
        """The offset at the last update, with every angle in (-180, 180]."""
        return self.last.normalized()


def _near(angle: float, reference: float) -> float:
    """``angle`` plus whole turns, as close as possible to ``reference``."""
    return reference + (angle - reference + 180.0) % 360.0 - 180.0
