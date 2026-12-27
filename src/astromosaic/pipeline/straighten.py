"""Straighten the panorama from lines marked in the picture (R4c).

A line runs along a feature that is vertical in the scene (a trunk, a wall) or level (a sea
horizon, a roof edge). Its ends are kept in panel pixels, so it survives every change of the
projection and the framing. The solve finds the scene's up direction, not a set of screen
angles, so the result does not depend on the projection the lines were drawn in:

- the plane through a vertical line and the camera contains the up direction;
- both ends of a level line have the same altitude.

The yaw stays as it is, because no line determines it. Lines that lie in one direction of
view cannot tell a pitch from a roll. A cylindrical grid then takes the smallest turn of its
axis, and a grid with a flat or zenithal plane only rolls about its center.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from math import atan2, degrees, hypot, isfinite, radians
from typing import Any, Literal

import numpy as np
from astropy.coordinates import SkyCoord
from numpy.typing import NDArray
from scipy.optimize import least_squares

from astromosaic.geometry import CYLINDRICAL_PROJECTIONS, PanelGeometry
from astromosaic.geometry.analytic_warp import ViewFrame
from astromosaic.geometry.camera import PanelCamera
from astromosaic.pipeline.framing import SkyPose, upright_pose
from astromosaic.pipeline.mosaic import MAX_SHIFT_PX, RenderSpec

type LineKind = Literal["vertical", "horizontal"]
type LinePoint = tuple[int, float, float]  # panel index and source pixel
type Vector = NDArray[np.float64]

MAX_LINES = 32
# Weight of the present up direction: a line is good to about 0.1 degrees and the present
# direction to about 20, so it only decides what the lines leave open.
_PRIOR_WEIGHT = 0.005
# Below this second singular value (two trunks about 4 degrees apart) the lines do not
# determine the pitch of a flat view.
_MIN_PITCH_RESPONSE = 0.05


@dataclass(frozen=True, slots=True)
class StraightenLine:
    kind: LineKind
    start: LinePoint
    end: LinePoint

    def __post_init__(self) -> None:
        if self.kind not in ("vertical", "horizontal"):
            raise ValueError("A straighten line is vertical or horizontal.")
        if not all(isfinite(value) for value in (*self.start[1:], *self.end[1:])):
            raise ValueError("A straighten line needs finite ends.")
        if self.start == self.end:
            raise ValueError("A straighten line needs two different ends.")

    def validate(self, panels: int) -> None:
        if not all(0 <= point[0] < panels for point in (self.start, self.end)):
            raise ValueError("A straighten line names a panel outside the project.")

    def to_json(self) -> dict[str, object]:
        return {"kind": self.kind, "start": list(self.start), "end": list(self.end)}

    @classmethod
    def from_json(cls, value: object) -> StraightenLine:
        if not isinstance(value, dict):
            raise ValueError("Expected a straighten line object.")
        record: dict[str, Any] = value
        ends: list[LinePoint] = []
        for name in ("start", "end"):
            point = record[name]
            if (
                not isinstance(point, list)
                or len(point) != 3
                or any(isinstance(item, bool) or not isinstance(item, int | float) for item in point)
                or not isinstance(point[0], int)
            ):
                raise ValueError("A straighten line end is a panel index and a pixel.")
            ends.append((point[0], float(point[1]), float(point[2])))
        return cls(record["kind"], ends[0], ends[1])


@dataclass(frozen=True, slots=True)
class StraightenResult:
    pose: SkyPose
    # Angle of each line from upright or level in the output, in degrees; None where a line
    # has no place in the grid or its panel is not aligned.
    before: tuple[float | None, ...]
    after: tuple[float | None, ...]
    pitch_solved: bool  # False when the lines only fixed the roll


def reindexed_lines(
    lines: Sequence[StraightenLine], kept: Sequence[int]
) -> tuple[StraightenLine, ...]:
    """Lines renumbered for a panel list reduced or reordered to ``kept`` (old indices)."""
    position = {old: new for new, old in enumerate(kept)}
    return tuple(
        replace(
            line,
            start=(position[line.start[0]], *line.start[1:]),
            end=(position[line.end[0]], *line.end[1:]),
        )
        for line in lines
        if line.start[0] in position and line.end[0] in position
    )


def _directions(
    line: StraightenLine, cameras: Mapping[int, PanelCamera]
) -> tuple[Vector, Vector] | None:
    ends = []
    for panel, x, y in (line.start, line.end):
        if panel not in cameras:
            return None
        vectors, valid = cameras[panel].pixels_to_vectors(np.array([x]), np.array([y]))
        if not valid[0]:
            return None
        ends.append(np.asarray(vectors[0], dtype=np.float64))
    return (ends[0], ends[1]) if np.linalg.norm(ends[0] - ends[1]) > 1e-9 else None


def _output_pixels(geometry: PanelGeometry, directions: Sequence[Vector]) -> NDArray[np.float64]:
    x, y, z = np.array(directions).T
    sky = SkyCoord(x=x, y=y, z=z, representation_type="cartesian", frame="icrs")
    return np.asarray(geometry.inverse(sky), dtype=np.float64)


def output_lines(
    lines: Sequence[StraightenLine], cameras: Mapping[int, PanelCamera], grid: RenderSpec
) -> list[tuple[tuple[float, float], tuple[float, float]] | None]:
    """Each line's ends in output pixels of the grid's crop, to draw them over a preview."""
    found = [_directions(line, cameras) for line in lines]
    placed = [ends for ends in found if ends is not None]
    if not placed:
        return [None] * len(lines)
    pixels = _output_pixels(grid.output_geometry(), [end for ends in placed for end in ends])
    rows = iter(pixels.reshape(-1, 2, 2))
    result: list[tuple[tuple[float, float], tuple[float, float]] | None] = []
    for ends in found:
        pair = None if ends is None else next(rows)
        if pair is None or not np.isfinite(pair).all():
            result.append(None)
        else:
            (x0, y0), (x1, y1) = pair.tolist()
            result.append(((x0, y0), (x1, y1)))
    return result


def line_from_output(
    grid: RenderSpec,
    cameras: Mapping[int, PanelCamera],
    first: tuple[float, float],
    second: tuple[float, float],
) -> StraightenLine | None:
    """A line drawn between two output pixels, or None where no aligned panel shows an end.

    It counts as vertical when it is nearer to a column than to a row. One panel holds both
    ends when it can; a long horizon may start and end in different panels.
    """
    sky = grid.output_geometry().forward(
        np.array([first[0], second[0]]), np.array([first[1], second[1]])
    )
    vectors = np.asarray(sky.icrs.cartesian.xyz.value, dtype=np.float64).T
    if not np.isfinite(vectors).all():
        return None
    # Distance from the panel center in half frames; above 1 the end is outside the panel.
    places: dict[int, tuple[NDArray[np.float64], NDArray[np.float64]]] = {}
    for index, camera in cameras.items():
        x, y, valid = camera.vectors_to_pixels(vectors)
        width, height = camera.intrinsics.width, camera.intrinsics.height
        off = np.maximum(np.abs((2 * x + 1) / width - 1), np.abs((2 * y + 1) / height - 1))
        places[index] = np.column_stack((x, y)), np.where(valid, off, np.inf)
    if not places:
        return None
    shared = min(places, key=lambda index: float(places[index][1].max()))
    chosen = [shared, shared]
    if places[shared][1].max() > 1:
        chosen = [min(places, key=lambda index: float(places[index][1][end])) for end in (0, 1)]
    if any(places[panel][1][end] > 1 for end, panel in enumerate(chosen)):
        return None
    start, stop = (
        (panel, float(places[panel][0][end, 0]), float(places[panel][0][end, 1]))
        for end, panel in enumerate(chosen)
    )
    if start == stop:
        return None
    dx, dy = second[0] - first[0], second[1] - first[1]
    return StraightenLine("vertical" if abs(dy) >= abs(dx) else "horizontal", start, stop)


def line_tilts(
    lines: Sequence[StraightenLine], cameras: Mapping[int, PanelCamera], grid: RenderSpec
) -> tuple[float | None, ...]:
    """Signed angle in degrees of each line from its column or row in the output."""
    tilts: list[float | None] = []
    for line, ends in zip(lines, output_lines(lines, cameras, grid), strict=True):
        if ends is None:
            tilts.append(None)
            continue
        dx, dy = ends[1][0] - ends[0][0], ends[1][1] - ends[0][1]
        angle = degrees(atan2(dy, dx)) - (90.0 if line.kind == "vertical" else 0.0)
        tilts.append((angle + 90.0) % 180.0 - 90.0)
    return tuple(tilts)


def _up_rows(
    lines: Sequence[StraightenLine], cameras: Mapping[int, PanelCamera], up: Vector
) -> NDArray[np.float64]:
    """One row per usable line; its product with the true up direction is zero.

    With the right scale the product is the sine of the line's tilt, so the lines weigh alike
    at every altitude.
    """
    rows = []
    for line in lines:
        if (ends := _directions(line, cameras)) is None:
            continue
        first, second = ends
        if line.kind == "vertical":
            row = np.cross(first, second)
            middle = (first + second) / np.linalg.norm(first + second)
            level = max(float(np.sqrt(max(0.0, 1.0 - float(middle @ up) ** 2))), 0.1)
            rows.append(row / np.linalg.norm(row) / level)
        else:
            row = first - second
            rows.append(row / np.linalg.norm(row))
    return np.array(rows, dtype=np.float64).reshape(-1, 3)


def _tangent(up: Vector) -> tuple[Vector, Vector]:
    helper = np.eye(3)[int(np.argmin(np.abs(up)))]
    east = np.cross(helper, up)
    east /= np.linalg.norm(east)
    return east, np.cross(up, east)


def _solve_up(rows: NDArray[np.float64], up: Vector) -> Vector:
    east, north = _tangent(up)

    def direction(turn: NDArray[np.float64]) -> Vector:
        angle = hypot(float(turn[0]), float(turn[1]))
        if angle < 1e-15:
            return up
        axis = (turn[0] * east + turn[1] * north) / angle
        return np.asarray(np.cos(angle) * up + np.sin(angle) * axis, dtype=np.float64)

    fit = least_squares(
        lambda turn: np.append(rows @ direction(turn), _PRIOR_WEIGHT * turn), np.zeros(2),
        xtol=1e-14, ftol=1e-14, gtol=1e-14,
    )
    return direction(fit.x)


def _rms(tilts: Sequence[float | None]) -> float:
    values = [tilt for tilt in tilts if tilt is not None]
    return float(np.sqrt(np.mean(np.square(values)))) if values else float("inf")


def straighten(
    lines: Sequence[StraightenLine],
    cameras: Mapping[int, PanelCamera],
    grid: RenderSpec,
    level: SkyPose | None = None,
) -> StraightenResult:
    """The pose of ``grid`` that makes the marked lines upright and level.

    ``level`` is the panorama's level pose: its up direction fills in what the lines leave
    open in a flat or zenithal grid. A cylindrical grid starts from its own axis.
    """
    frame = ViewFrame.from_geometry(grid.output_geometry(), grid.projection, grid.scale_arcsec)
    cylindrical = grid.projection in CYLINDRICAL_PROJECTIONS
    up = -frame.matrix[:, 1]
    if not cylindrical and level is not None:
        spec = RenderSpec(level.center, (3, 3), 3600.0, level.roll)
        up = -ViewFrame.from_geometry(spec.output_geometry(), "TAN", 3600.0).matrix[:, 1]
    rows = _up_rows(lines, cameras, up)
    if not len(rows):
        raise ValueError("Draw at least one line on an aligned panel.")
    before = line_tilts(lines, cameras, grid)
    response = np.linalg.svd(rows @ np.column_stack(_tangent(up)), compute_uv=False)
    pitch_solved = len(response) > 1 and float(response[1]) >= _MIN_PITCH_RESPONSE
    if cylindrical or pitch_solved:
        solved = up
        for _ in range(3):  # the weights follow the altitude
            solved = _solve_up(_up_rows(lines, cameras, solved), up)
        pose = upright_pose(frame.matrix[:, 2], solved)
        if pose is None:
            raise ValueError("The view looks straight up or down. Move it before straightening.")
    else:
        values = [radians(2 * tilt) for tilt in before if tilt is not None]
        if not values:
            raise ValueError("The lines have no place in this projection.")
        turn = degrees(atan2(sum(np.sin(values)), sum(np.cos(values)))) / 2
        # A positive roll turns the x axis toward north; the smaller tilt tells which way.
        poses = [
            SkyPose(grid.center, (grid.rotation_deg + sign * turn + 180) % 360 - 180)
            for sign in (1, -1)
        ]
        pose = min(
            poses,
            key=lambda item: _rms(
                line_tilts(lines, cameras, replace(grid, rotation_deg=item.roll))
            ),
        )
    turned = replace(grid, center=pose.center, rotation_deg=pose.roll)
    return StraightenResult(pose, before, line_tilts(lines, cameras, turned), pitch_solved)


def keeping_view(old: RenderSpec, new: RenderSpec) -> RenderSpec:
    """``new`` with a shift that shows the center of ``old`` where ``old`` showed it.

    A straightened flat view looks at the horizon. In a grid of a fixed size the shift brings
    the framed part of the sky back without tilting the plane again.
    """
    frame = ViewFrame.from_geometry(old.output_geometry(), old.projection, old.scale_arcsec)
    x, y = _output_pixels(new.output_geometry(), [frame.matrix[:, 2]])[0].tolist()
    shift = (new.shift[0] + frame.center[0] - x, new.shift[1] + frame.center[1] - y)
    if not all(isfinite(value) and abs(value) <= MAX_SHIFT_PX for value in shift):
        return new
    moved = (round(shift[0], 1), round(shift[1], 1))
    return replace(new, shift=moved)
