"""The user's offset of the ground layer from its automatic placement (S4 of Sky + Ground).

The automatic placement ``G`` puts each ground camera in the sky frame. The user may turn
the whole ground layer a little further and change its exposure. The offset is stored
relative to the automatic placement, so a new alignment keeps the user's correction.

The turn is expressed in the panorama's *level frame*, derived from the sky cameras alone:
x right, y down along the pan axis, z toward the middle of the panels on the horizon.
``T = Ry(yaw) · Rx(pitch) · Rz(-roll)`` in that frame (the same form as the R4c view angles):
a positive yaw moves the ground right, a positive pitch moves it up and a positive roll
turns it counterclockwise. In the sky frame the turn is ``ΔG = F · T · Fᵀ`` and every
ground camera becomes ``ΔG · R``. The frame does not depend on the render pose, so turning
the panorama keeps the ground where the user put it.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from math import cos, isfinite, radians, sin

import numpy as np
from numpy.typing import NDArray
from scipy.spatial.transform import Rotation

from astromosaic.alignment.ground_placement import GroundLayerPlacement

FloatArray = NDArray[np.float64]

_MIN_SPREAD = 1e-6  # squared sine of the detector axes' spread that fixes a pan axis
MAX_GROUND_EV = 16.0  # the exposure change allowed either way, as for a panel's photo EV


def _wrap(degrees: float) -> float:
    """The angle in (-180, 180]; an angle already in range is kept exactly."""
    if -180.0 < degrees <= 180.0:
        return degrees + 0.0  # + 0.0 turns -0.0 into 0.0
    wrapped = (degrees + 180.0) % 360.0 - 180.0
    return 180.0 if wrapped == -180.0 else wrapped + 0.0  # + 0.0 turns -0.0 into 0.0


@dataclass(frozen=True, slots=True)
class GroundOffset:
    """Yaw, pitch and roll in degrees and an exposure change in EV, all relative to automatic."""

    yaw: float = 0.0
    pitch: float = 0.0
    roll: float = 0.0
    ev: float = 0.0

    def __post_init__(self) -> None:
        if not all(isfinite(value) for value in (self.yaw, self.pitch, self.roll, self.ev)):
            raise ValueError("The ground offset needs finite angles and exposure.")
        if abs(self.ev) > MAX_GROUND_EV:
            raise ValueError(
                f"The ground exposure change must be within ±{MAX_GROUND_EV:g} EV."
            )

    @property
    def is_zero(self) -> bool:
        return self.yaw == self.pitch == self.roll == self.ev == 0.0

    @property
    def turns(self) -> bool:
        """Whether the offset moves the ground (any angle not zero)."""
        return not (self.yaw == self.pitch == self.roll == 0.0)

    def normalized(self) -> GroundOffset:
        """The same turn with every angle in (-180, 180]."""
        return replace(self, yaw=_wrap(self.yaw), pitch=_wrap(self.pitch), roll=_wrap(self.roll))

    def turned(self, *, yaw: float = 0.0, pitch: float = 0.0, roll: float = 0.0) -> GroundOffset:
        """This offset with the given angles added, as a drag adds its increments."""
        return replace(self, yaw=self.yaw + yaw, pitch=self.pitch + pitch, roll=self.roll + roll)


def offset_matrix(offset: GroundOffset) -> FloatArray:
    """The turn ``T`` of ``offset`` in the level frame (x right, y down, z forward)."""
    yaw, pitch, roll = radians(offset.yaw), radians(offset.pitch), radians(-offset.roll)
    ry = np.array([[cos(yaw), 0.0, sin(yaw)], [0.0, 1.0, 0.0], [-sin(yaw), 0.0, cos(yaw)]])
    rx = np.array([[1.0, 0.0, 0.0], [0.0, cos(pitch), -sin(pitch)], [0.0, sin(pitch), cos(pitch)]])
    rz = np.array([[cos(roll), -sin(roll), 0.0], [sin(roll), cos(roll), 0.0], [0.0, 0.0, 1.0]])
    return np.asarray(ry @ rx @ rz, dtype=np.float64)


def _unit(vector: FloatArray) -> FloatArray | None:
    norm = float(np.linalg.norm(vector))
    return vector / norm if norm > 1e-12 else None


def level_frame(cameras: Sequence[FloatArray]) -> FloatArray:
    """The level frame of the sky cameras: columns right, down and forward in the sky frame.

    Down is the pan axis when the cameras spread around one (the detector rows or columns
    stay perpendicular to it on a panoramic head), signed like the images' down; otherwise
    the mean image down. Forward is the mean view projected onto the horizon. Without a
    usable direction the sky frame itself is returned.
    """
    if not cameras:
        return np.eye(3)
    matrices = np.asarray(cameras, dtype=np.float64)
    views, x_axes, y_axes = matrices[:, :, 2], matrices[:, :, 0], matrices[:, :, 1]
    image_down = _unit(y_axes.sum(axis=0))
    forward = _unit(views.sum(axis=0))
    if image_down is None or forward is None:
        return np.eye(3)
    down = image_down
    best: tuple[float, FloatArray] | None = None
    for axes in (x_axes, y_axes):
        # Axes perpendicular to the pan axis spread in a plane around it; nearly parallel
        # axes (the ones along the pan axis) are also flat but barely spread, so the set
        # with the wider spread decides.
        values, vectors = np.linalg.eigh(axes.T @ axes)
        if values[1] < _MIN_SPREAD * len(axes) or values[0] > 1e-3 * values[1]:
            continue
        spread = float(values[1])
        if best is None or spread > best[0]:
            best = (spread, vectors[:, 0])
    if best is not None:
        axis = best[1] / np.linalg.norm(best[1])
        down = axis if float(axis @ image_down) >= 0 else -axis
    level = _unit(forward - float(forward @ down) * down)
    if level is None:
        return np.eye(3)
    right = np.cross(down, level)
    return np.column_stack((right, down, level))


def apply_offset(
    placement: GroundLayerPlacement, offset: GroundOffset, frame: FloatArray | None = None
) -> GroundLayerPlacement:
    """The placement with every ground camera turned by the offset in ``frame``.

    ``frame`` is the level frame (`level_frame`); None turns about the sky frame's axes.
    A zero turn returns ``placement`` itself, so the automatic placement stays bit-exact.
    """
    if not offset.turns:
        return placement
    turn = offset_matrix(offset)
    if frame is not None:
        turn = frame @ turn @ frame.T
    rotations = {}
    for index, vector in placement.rotations.items():
        matrix = turn @ Rotation.from_rotvec(vector).as_matrix()
        values = Rotation.from_matrix(matrix).as_rotvec()
        rotations[index] = (float(values[0]), float(values[1]), float(values[2]))
    return replace(placement, rotations=rotations)


def ev_gain(ev: float) -> float:
    """The linear brightness factor of an exposure change in EV."""
    return float(2.0**ev)
