"""Quarter turns between the pixels of a panel's file and the orientation of its lens group.

A lens group holds landscape and portrait frames of one lens. The frames in the minority are
read as if their file were turned, so links, adjustment and catalog matching see one image
size. ``turns`` counts counterclockwise quarter turns, as ``np.rot90`` does.
"""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

import numpy as np
from numpy.typing import NDArray
from scipy.spatial.transform import Rotation

from astromosaic.geometry.camera import LensIntrinsics, PanelCamera

if TYPE_CHECKING:
    # Star detection is heavy, and loading a project needs only the cameras.
    from astromosaic.alignment.features import StarList

FloatArray = NDArray[np.float64]


def turn_points(
    x: FloatArray, y: FloatArray, width: int, height: int, turns: int
) -> tuple[FloatArray, FloatArray]:
    """Where pixels of a ``width`` x ``height`` image lie after the turns."""
    for _ in range(turns % 4):
        x, y = y, width - 1 - x
        width, height = height, width
    return x, y


def turned_stars(stars: StarList, turns: int) -> StarList:
    """The stars as detected in the turned image.

    Coverage cells start at the top left corner, so a turn can move them by less than a cell.
    """
    if turns % 4 == 0:
        return stars
    x, y = turn_points(stars.x, stars.y, stars.width, stars.height, turns)
    width, height = (stars.height, stars.width) if turns % 2 else (stars.width, stars.height)
    return replace(
        stars,
        width=width,
        height=height,
        x=np.ascontiguousarray(x),
        y=np.ascontiguousarray(y),
        coverage=np.ascontiguousarray(np.rot90(stars.coverage, turns)),
    )


def turned_lens(lens: LensIntrinsics, turns: int) -> LensIntrinsics:
    """The lens of the file's pixels, given the lens of the turned ones."""
    for _ in range(turns % 4):
        lens = replace(lens, width=lens.height, height=lens.width, cx=-lens.cy, cy=lens.cx)
    return lens


def turned_camera(camera: PanelCamera, turns: int) -> PanelCamera:
    """The camera of the file's pixels, given the camera of the turned ones."""
    if turns % 4 == 0:
        return camera
    # One turn takes a file ray (a, b, c) to (b, -a, c); a mirrored camera turns the other way.
    angle = np.pi / 2 * (turns % 4) * (1 if camera.mirrored else -1)
    matrix = camera.matrix @ Rotation.from_rotvec((0.0, 0.0, angle)).as_matrix()
    vector = Rotation.from_matrix(matrix).as_rotvec()
    return PanelCamera(
        turned_lens(camera.intrinsics, turns),
        (float(vector[0]), float(vector[1]), float(vector[2])),
        camera.mirrored,
    )
