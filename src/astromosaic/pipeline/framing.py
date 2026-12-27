"""Fit a bounded ICRS preview grid to the selected sky footprints."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from math import atan2, cos, degrees, hypot, isqrt, sin
from pathlib import Path
from typing import TYPE_CHECKING, Literal

import numpy as np
from astropy.coordinates import SkyCoord
from numpy.typing import NDArray

from astromosaic.core import Region
from astromosaic.core.job import JobContext
from astromosaic.geometry import (
    CYLINDRICAL_PROJECTIONS,
    SkyProjection,
    sky_output_geometry,
)
from astromosaic.geometry.camera_sky import SkyGeometry, pixel_scale_arcsec
from astromosaic.geometry.footprint import MAX_FOOTPRINT_COORDINATE
from astromosaic.geometry.panini import PaniniPlane

if TYPE_CHECKING:
    from astromosaic.pipeline.mosaic import RenderSpec


type FrameLock = Literal["center", "projection", "size", "scale", "crop"]
FRAME_LOCKS: frozenset[FrameLock] = frozenset(("center", "projection", "size", "scale", "crop"))
_ROTATION_STEPS = tuple(range(-45, 46, 3))
# The stereographic scale grows as sec^2 of half the distance; 160 degrees is about 33 times.
_MAX_STG_DISTANCE_DEG = 160.0
# A common pan axis needs detector axes spread by several degrees and close to one plane.
_MIN_AXIS_SPREAD = 0.02
_MAX_AXIS_FLATNESS = 0.2
_SEAM_WINDOW_DEG = 15
# A Panini grid shows at most 150 degrees to each side and 75 degrees up or down.
_PANINI_MAX_LON_DEG = 150.0
_PANINI_MAX_LAT_DEG = 75.0
_LEVEL_SAMPLES = 9
_FULL_TURN_GAP_DEG = 15.0
# A gnomonic picture is drawn 1.7 times larger here than at its center.
_MAX_NATURAL_RADIUS_DEG = 40.0
# A gnomonic plane reaches 90 degrees; Auto Frame changes to ZEA from here.
MAX_TAN_DISTANCE_DEG = 75.0
# Within this distance of the antipode a ZEA grid has no usable direction.
_MAX_ZEA_DISTANCE_DEG = 170.0
_SHOWN_SAMPLES = 200  # places along each side of a shown picture
_LEAST_LEFT_OUT = 0.005  # a smaller part outside the grid is only its edge
# Auto Frame leaves out what a Mercator or Panini grid draws larger than this many times the
# scale at its center. Mercator reaches 3 at a latitude of about 70 degrees.
DEFAULT_STRETCH_LIMIT = 3.0
MIN_STRETCH_LIMIT, MAX_STRETCH_LIMIT = 1.5, 20.0


@dataclass(frozen=True, slots=True)
class FramingFit:
    grid: RenderSpec
    suggested_crop: Region
    suggested_rotation: float | None


def _footprint(geometry: SkyGeometry, region: Region, edge: int) -> SkyCoord:
    x = np.linspace(region.x - 0.5, region.x + region.width - 0.5, edge)
    y = np.linspace(region.y - 0.5, region.y + region.height - 0.5, edge)
    grid_x, grid_y = np.meshgrid(x, y)
    sky = geometry.forward(grid_x.ravel(), grid_y.ravel()).icrs
    return sky[np.isfinite(sky.ra.deg) & np.isfinite(sky.dec.deg)]


def _detector_axes(
    geometry: SkyGeometry, region: Region
) -> tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.float64]] | None:
    """Unit view direction and the sky directions of the detector x and y axes at the center."""
    cx, cy = region.x + (region.width - 1) / 2, region.y + (region.height - 1) / 2
    step = max(1.0, 0.01 * min(region.width, region.height))
    sky = geometry.forward(np.array([cx, cx + step, cx]), np.array([cy, cy, cy + step])).icrs
    vectors = np.asarray(sky.cartesian.xyz.value, dtype=np.float64).T
    if not np.isfinite(vectors).all():
        return None
    view = vectors[0]
    axes = []
    for point in vectors[1:]:
        tangent = point - view - np.dot(point - view, view) * view
        norm = np.linalg.norm(tangent)
        if norm <= 0:
            return None
        axes.append(tangent / norm)
    return view, axes[0], axes[1]


def _pan_axis(
    views: NDArray[np.float64], x_axes: NDArray[np.float64], y_axes: NDArray[np.float64]
) -> NDArray[np.float64] | None:
    """The axis the panels were panned about, pointing toward the mean view, if determined.

    On a level panoramic head the detector rows of every panel stay perpendicular to the pan
    axis, or the columns do in portrait orientation. On an equatorial mount the axis is the
    celestial pole. The axis is undetermined when the panels do not spread around it.
    """
    best: tuple[float, NDArray[np.float64]] | None = None
    for axes in (x_axes, y_axes):
        values, vectors = np.linalg.eigh(axes.T @ axes)
        if values[1] < _MIN_AXIS_SPREAD * len(axes):
            continue
        flatness = float(values[0] / values[1])
        if flatness <= _MAX_AXIS_FLATNESS and (best is None or flatness < best[0]):
            best = (flatness, vectors[:, 0])
    if best is None:
        return None
    axis = best[1] / np.linalg.norm(best[1])
    return -axis if np.dot(axis, views.sum(axis=0)) < 0 else axis


def _cylinder_frame(
    axis: NDArray[np.float64], points: NDArray[np.float64]
) -> tuple[tuple[float, float], float]:
    """Center and roll that put the pole on the axis and the seam in the widest coverage gap."""
    helper = np.eye(3)[int(np.argmin(np.abs(axis)))]
    u = np.cross(axis, helper)
    u /= np.linalg.norm(u)
    v = np.cross(axis, u)
    # Weight by the circle of latitude so the parts near the poles barely count.
    heights = np.clip(points @ axis, -1.0, 1.0)
    azimuths = np.arctan2(points @ v, points @ u)
    bins = np.floor(np.degrees(azimuths) % 360).astype(np.int64) % 360
    density = np.bincount(bins, weights=np.sqrt(1 - heights**2), minlength=360)
    half = _SEAM_WINDOW_DEG // 2
    wrapped = np.concatenate((density[-half:], density, density[:half]))
    density = np.convolve(wrapped, np.ones(2 * half + 1), mode="valid")
    quiet = density <= density.min() + 1e-9 * density.max()
    # The seam goes in the middle of the longest quiet run, counted around the circle.
    doubled = np.concatenate((quiet, quiet))
    best_start, best_length, run_start = 0, 0, None
    for index, flag in enumerate(doubled):
        if flag and run_start is None:
            run_start = index
        if run_start is not None and (not flag or index == len(doubled) - 1):
            length = index - run_start + (1 if flag else 0)
            if length > best_length:
                best_start, best_length = run_start, min(length, 360)
            run_start = None
    middle = np.radians(best_start + best_length / 2) + np.pi
    center = np.cos(middle) * u + np.sin(middle) * v
    ra = atan2(float(center[1]), float(center[0]))
    dec = atan2(float(center[2]), hypot(float(center[0]), float(center[1])))
    east = np.array([-sin(ra), cos(ra), 0.0])
    north = np.array([-sin(dec) * cos(ra), -sin(dec) * sin(ra), cos(dec)])
    native_y = np.cross(axis, center)
    roll = degrees(atan2(-float(native_y @ north), float(native_y @ east)))
    return (degrees(ra) % 360, degrees(dec)), roll


@dataclass(frozen=True, slots=True)
class SkyPose:
    """A sky grid center (ICRS degrees) and roll (degrees, as RenderSpec.rotation_deg)."""

    center: tuple[float, float]
    roll: float


def _level_roll(center: NDArray[np.float64], axis: NDArray[np.float64]) -> float:
    ra = atan2(float(center[1]), float(center[0]))
    dec = atan2(float(center[2]), hypot(float(center[0]), float(center[1])))
    east = np.array([-sin(ra), cos(ra), 0.0])
    north = np.array([-sin(dec) * cos(ra), -sin(dec) * sin(ra), cos(dec)])
    native_y = np.cross(axis, center)
    return degrees(atan2(-float(native_y @ north), float(native_y @ east)))


def _center(vector: NDArray[np.float64]) -> tuple[float, float]:
    x, y, z = (float(value) for value in vector)
    return degrees(atan2(y, x)) % 360, degrees(atan2(z, hypot(x, y)))


def upright_pose(view: NDArray[np.float64], up: NDArray[np.float64]) -> SkyPose | None:
    """The pose on the horizon of ``up`` below or above ``view``; None when they are parallel."""
    horizon = view - (view @ up) * up
    norm = np.linalg.norm(horizon)
    if norm <= 1e-6:
        return None
    horizon = horizon / norm
    return SkyPose(_center(horizon), _level_roll(horizon, up))


def level_pose(
    panels: Sequence[tuple[Path, SkyGeometry, Region]], context: JobContext
) -> SkyPose | None:
    """The panorama's level pose, or None without a usable footprint."""
    direction = np.zeros(3)
    axes = []
    for _, geometry, region in panels:
        context.check_cancelled()
        sky = _footprint(geometry, region, _LEVEL_SAMPLES)
        if sky.size:
            direction += np.asarray(sky.cartesian.xyz.value, dtype=np.float64).mean(axis=1)
        if (found := _detector_axes(geometry, region)) is not None:
            axes.append(found)
    norm = np.linalg.norm(direction)
    if norm <= 1e-9:
        return None
    direction /= norm
    if axes and len(axes) == len(panels):
        views, x_axes, y_axes = (np.array(column) for column in zip(*axes, strict=True))
        if (axis := _pan_axis(views, x_axes, y_axes)) is not None:
            if (pose := upright_pose(direction, axis)) is not None:
                return pose
    return SkyPose(_center(direction), 0.0)


@dataclass(frozen=True, slots=True)
class SkyField:
    """How much of the sky the panels cover, measured around the axis they were panned about."""

    width_deg: float
    height_deg: float
    radius_deg: float  # from the middle of the panels to their farthest corner
    row: bool  # panned along the horizon, so that a cylinder keeps it level
    overhead: bool  # the axis itself, the zenith of a level row, is covered


def measure_field(
    panels: Sequence[tuple[Path, SkyGeometry, Region]], context: JobContext
) -> SkyField | None:
    """The size of the panorama, or None without a usable footprint."""
    samples, axes = [], []
    for _, geometry, region in panels:
        context.check_cancelled()
        sky = _footprint(geometry, region, _LEVEL_SAMPLES)
        if sky.size:
            samples.append(np.asarray(sky.cartesian.xyz.value, dtype=np.float64).T)
        if (found := _detector_axes(geometry, region)) is not None:
            axes.append(found)
    if not samples:
        return None
    points = np.concatenate(samples)
    middle = sum(part.mean(axis=0) for part in samples)
    norm = np.linalg.norm(middle)
    # Panels all around the sky have no middle; every direction is as far as another.
    radius = (
        180.0 if norm <= 1e-6 * len(samples)
        else float(np.degrees(np.arccos(np.clip(points @ (middle / norm), -1, 1)).max()))
    )
    axis = None
    if axes and len(axes) == len(panels):
        views, x_axes, y_axes = (np.array(column) for column in zip(*axes, strict=True))
        axis = _pan_axis(views, x_axes, y_axes)
        down = y_axes.sum(axis=0)
        if axis is not None and abs(axis @ down) < np.cos(np.radians(45)) * np.linalg.norm(down):
            axis = None  # tilted up and down; a cylinder would lay the picture on its side
    if axis is None:
        return SkyField(min(2 * radius, 360.0), min(2 * radius, 180.0), radius, False, False)
    helper = np.eye(3)[int(np.argmin(np.abs(axis)))]
    east = np.cross(axis, helper)
    east /= np.linalg.norm(east)
    turns = np.sort(np.degrees(np.arctan2(points @ np.cross(axis, east), points @ east)))
    gap = float(np.diff(turns, append=turns[0] + 360).max())
    heights = np.degrees(np.arcsin(np.clip(points @ axis, -1, 1)))
    top, bottom = float(heights.max()), float(heights.min())
    overhead = False
    for sign in (1, -1):
        pole = SkyCoord(*_center(sign * axis), unit="deg", frame="icrs").reshape((1,))
        if any(_covers(geometry, region, pole) for _, geometry, region in panels):
            overhead = True
            top, bottom = (90.0, bottom) if sign > 0 else (top, -90.0)
    # The samples of a full turn lie a part of a panel apart, which is no gap in it.
    width = 360.0 if gap < _FULL_TURN_GAP_DEG else 360.0 - gap
    return SkyField(width, top - bottom, radius, True, overhead)


def _covers(geometry: SkyGeometry, region: Region, place: SkyCoord) -> bool:
    """Whether the panel shows ``place``; a flat model may also map the sky behind it."""
    pixels = geometry.inverse(place)
    if not np.isfinite(pixels).all():
        return False
    x, y = pixels[0]
    if not (region.x <= x < region.x + region.width and region.y <= y < region.y + region.height):
        return False
    return bool(geometry.forward(pixels[:, 0], pixels[:, 1]).icrs.separation(place).deg[0] < 1)


def recommend_projection(field: SkyField) -> SkyProjection:
    """The projection that suits a panorama of this size best."""
    if field.radius_deg <= _MAX_NATURAL_RADIUS_DEG:
        return "TAN"
    if field.row and not field.overhead:
        return "MER"
    return "ZEA"


def panini_width(distance: float, stretch_limit: float) -> float:
    """Degrees along the horizon that a Panini grid shows within the stretch limit."""
    plane = PaniniPlane(distance)
    half = min(np.radians(_PANINI_MAX_LON_DEG), 0.99 * plane.max_longitude)
    longitudes = np.linspace(0, half, 301)
    x, y, _ = plane.forward(longitudes, np.zeros_like(longitudes))
    shown = longitudes[plane.stretch(x, y) <= stretch_limit]
    return float(2 * np.degrees(shown.max()))


def _rotation_extents(
    points: NDArray[np.float64], lower: NDArray[np.float64], upper: NDArray[np.float64]
) -> None:
    for index, delta in enumerate(_ROTATION_STEPS):
        theta = np.deg2rad(delta)
        cos, sin = np.cos(theta), np.sin(theta)
        # Rows run south, so a roll by delta turns pixel positions by -delta in (x, -y).
        rotated = points @ np.array([[cos, sin], [-sin, cos]])
        lower[index] = np.minimum(lower[index], rotated.min(axis=0))
        upper[index] = np.maximum(upper[index], rotated.max(axis=0))


def _coverage_crop(
    lower: NDArray[np.float64],
    upper: NDArray[np.float64],
    size: tuple[int, int],
    shift: tuple[float, float],
) -> Region:
    width, height = size
    origin = (np.asarray(size, np.float64) - 1) / 2 + shift
    left, top = map(int, np.maximum(np.floor(lower + origin), 0))
    right, bottom = map(int, np.minimum(np.ceil(upper + origin) + 1, size))
    if right <= left or bottom <= top:
        return Region(0, 0, width, height)
    return Region(left, top, right - left, bottom - top)


def _within_stretch(
    pixels: NDArray[np.float64], spec: RenderSpec, projection: SkyProjection, scale_arcsec: float
) -> NDArray[np.bool_]:
    """Which pixel positions about the grid center keep to the stretch limit."""
    plane = np.radians(pixels * scale_arcsec / 3600)
    if projection == "MER":
        with np.errstate(over="ignore"):
            return np.asarray(np.cosh(plane[:, 1]) <= spec.stretch_limit)
    if projection == "PANINI":
        stretch = PaniniPlane(spec.panini_distance).stretch(plane[:, 0], plane[:, 1])
        return np.asarray(stretch <= spec.stretch_limit)
    return np.ones(len(pixels), dtype=bool)


def _panini_limit(distance: float, scale_arcsec: float) -> NDArray[np.float64]:
    """Half the largest Panini grid; the plane diverges toward the seam and the poles."""
    panini = PaniniPlane(distance)
    max_lon = min(np.radians(_PANINI_MAX_LON_DEG), 0.99 * panini.max_longitude)
    edge_x, _, _ = panini.forward(np.array([max_lon]), np.zeros(1))
    _, edge_y, _ = panini.forward(np.zeros(1), np.radians([_PANINI_MAX_LAT_DEG]))
    return np.floor(np.degrees([edge_x[0], edge_y[0]]) * 3600 / scale_arcsec)


def _padded(
    lower: NDArray[np.float64],
    upper: NDArray[np.float64],
    projection: SkyProjection,
    scale_arcsec: float,
    panini_limit: NDArray[np.float64],
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """The bounds with a small margin, inside what the projection can show."""
    padding = 2 + 0.02 * (upper - lower)
    lower, upper = np.floor(lower - padding), np.ceil(upper + padding)
    if projection == "PANINI":
        lower, upper = np.maximum(lower, -panini_limit), np.minimum(upper, panini_limit)
    elif projection in CYLINDRICAL_PROJECTIONS:
        # Longitudes past the seam would show the same sky twice.
        half_turn = np.floor(180 * 3600 / scale_arcsec - 0.5)
        lower[0], upper[0] = max(lower[0], -half_turn), min(upper[0], half_turn)
    return lower, upper


def _centered_size(lower: NDArray[np.float64], upper: NDArray[np.float64]) -> tuple[int, int]:
    """The grid size around its center that holds the bounds."""
    extent = np.maximum(-lower, upper)
    if not np.isfinite(extent).all() or np.any(extent > MAX_FOOTPRINT_COORDINATE):
        raise ValueError(
            "The fitted sky grid is outside supported limits. Choose a grid in Mosaic Settings."
        )
    half_width, half_height = map(int, extent)
    return 2 * half_width + 1, 2 * half_height + 1


@dataclass(frozen=True, slots=True, eq=False)
class ShownSky:
    """Places on the sky, spread evenly over the covered part of a picture."""

    sky: SkyCoord


@dataclass(frozen=True, slots=True)
class GridRefit:
    """A grid that shows again what ``grid`` leaves out of an earlier picture."""

    grid: RenderSpec
    fitted: RenderSpec
    left_out: float  # the part of the picture that only ``fitted`` shows, from 0 to 1


def shown_sky(grid: RenderSpec, covered: NDArray[np.bool_]) -> ShownSky | None:
    """What a picture of ``grid`` shows; ``covered`` marks its covered pixels at any size."""
    rows, columns = (
        np.unique(np.linspace(0, side - 1, min(side, _SHOWN_SAMPLES)).round().astype(np.intp))
        for side in covered.shape
    )
    row, column = np.nonzero(covered[np.ix_(rows, columns)])
    if not row.size:
        return None
    region = grid.output_region()
    x = (columns[column] + 0.5) * region.width / covered.shape[1] - 0.5
    y = (rows[row] + 0.5) * region.height / covered.shape[0] - 0.5
    sky = grid.output_geometry().forward(x, y).icrs
    sky = sky[np.isfinite(sky.ra.deg) & np.isfinite(sky.dec.deg)]
    return ShownSky(sky) if sky.size else None


def refit_grid(grid: RenderSpec, shown: ShownSky) -> GridRefit | None:
    """Fit the size of ``grid`` to ``shown`` when it leaves a part of that out.

    The center, roll, scale and projection stay. As in Auto Frame, the parts that a Mercator
    or Panini grid stretches too much do not count, and a crop frames the picture, so the
    shift returns to zero. None when ``grid`` shows all that a fitted grid would show.
    """
    sky, projection = shown.sky, grid.projection
    reach = {
        "TAN": MAX_TAN_DISTANCE_DEG,
        "STG": _MAX_STG_DISTANCE_DEG,
        "ZEA": _MAX_ZEA_DISTANCE_DEG,
    }.get(projection)
    if reach is not None:
        sky = sky[sky.separation(SkyCoord(*grid.center, unit="deg", frame="icrs")).deg < reach]
        if not sky.size:
            return None
    plane = sky_output_geometry(
        grid.center,
        (1, 1),
        grid.scale_arcsec,
        grid.rotation_deg,
        Region(0, 0, 1, 1),
        projection=projection,
        panini_distance=grid.panini_distance,
    )
    pixels = plane.inverse(sky)
    pixels = pixels[np.isfinite(pixels).all(axis=1)]
    limit = _panini_limit(grid.panini_distance, grid.scale_arcsec)
    if projection == "PANINI":
        pixels = pixels[(np.abs(pixels) <= limit).all(axis=1)]
    pixels = pixels[_within_stretch(pixels, grid, projection, grid.scale_arcsec)]
    if not len(pixels):
        return None
    region = grid.output_region()
    size = np.asarray(grid.size, np.float64)
    places = pixels + (size - 1) / 2 + grid.shift - (region.x, region.y)
    inside = (places >= -0.5) & (places <= np.array((region.width, region.height)) - 0.5)
    left_out = 1 - float(inside.all(axis=1).mean())
    if left_out < _LEAST_LEFT_OUT:
        return None
    lower, upper = _padded(
        pixels.min(axis=0), pixels.max(axis=0), projection, grid.scale_arcsec, limit
    )
    try:
        fitted = _centered_size(lower, upper)
    except ValueError:
        return None  # larger than any grid can be
    crop = _coverage_crop(lower, upper, fitted, (0.0, 0.0))
    return GridRefit(
        grid,
        replace(
            grid,
            size=fitted,
            crop=None if crop == Region(0, 0, *fitted) else crop,
            shift=(0.0, 0.0),
        ),
        left_out,
    )


def relative_frame_locks(
    spec: RenderSpec, locks: frozenset[FrameLock], *, auto_frame: bool
) -> frozenset[FrameLock]:
    """The locks that apply when a grid is fitted in a relative (unanchored) frame.

    A saved sky grid has no meaning there, so one is always fitted. A saved grid keeps its
    scale; an automatic grid fits the panels' native scale too, since its saved scale is
    only the project default, unless the user locked it. A locked center (a sky drag or a
    placement) keeps its center and roll, which refer to the saved alignment's frame. A
    locked crop keeps its grid size. So does a shift, which is measured in that grid.
    """
    kept: frozenset[FrameLock] = frozenset({"center", "scale", "crop"})
    fixed: frozenset[FrameLock] = frozenset()
    if not auto_frame:
        fixed = frozenset({"scale"})
        if any(spec.shift):
            fixed = frozenset({"scale", "size", "crop"})
    return fixed | (locks & kept)


def fit_preview_grid(
    spec: RenderSpec,
    panels: Sequence[tuple[Path, SkyGeometry, Region]],
    context: JobContext,
    *,
    locks: frozenset[FrameLock] = frozenset(),
) -> FramingFit:
    """Estimate the output framing without reading panel pixels or changing the saved grid.

    The grid holds the whole footprint. In Mercator and Panini its crop leaves out the parts
    beyond the stretch limit, so the crop tool can still bring them back.
    """
    edge = min(33, isqrt(spec.working_bytes // 1024))
    if edge < 3:
        raise ValueError("The working byte budget cannot fit the automatic framing samples.")

    direction = np.zeros(3, dtype=np.float64)
    fallback = direction.copy()
    scales: list[float] = []
    detector_axes: list[tuple[NDArray[np.float64], ...]] = []
    samples: list[NDArray[np.float64]] = []
    for path, geometry, region in panels:
        context.check_cancelled()
        sky = _footprint(geometry, region, edge)
        scale = pixel_scale_arcsec(geometry)
        if sky.size == 0 or not all(np.isfinite(item) and item > 0 for item in scale):
            raise ValueError(
                f"{path.name} has no usable sky footprint or pixel scale. Plate solve it again."
            )
        unit_vectors = sky.cartesian.xyz.value
        direction += unit_vectors.mean(axis=1)
        samples.append(np.asarray(unit_vectors, dtype=np.float64).T)
        if (axes := _detector_axes(geometry, region)) is not None:
            detector_axes.append(axes)
        if not scales:
            fallback = unit_vectors[:, sky.size // 2]
        scales.extend(scale)

    if np.linalg.norm(direction) <= 1e-6 * len(panels):
        direction = fallback
    x, y, z = direction
    center = (
        spec.center if "center" in locks
        else (degrees(atan2(y, x)) % 360, degrees(atan2(z, hypot(x, y))))
    )
    scale_arcsec = spec.scale_arcsec if "scale" in locks else float(np.median(scales))
    projection: SkyProjection = spec.projection
    roll = spec.rotation_deg
    if (
        projection in CYLINDRICAL_PROJECTIONS
        and "center" not in locks
        and len(detector_axes) == len(panels)
    ):
        # Default to the horizon axis: the pole on the pan axis, the horizon on the equator.
        views, x_axes, y_axes = (np.array(column) for column in zip(*detector_axes, strict=True))
        if (axis := _pan_axis(views, x_axes, y_axes)) is not None:
            center, roll = _cylinder_frame(axis, np.concatenate(samples))
    pointing = SkyCoord(*center, unit="deg", frame="icrs")

    panini_limit = _panini_limit(spec.panini_distance, scale_arcsec)

    while True:
        retry_with_zea = False
        full_disk = False
        target = sky_output_geometry(
            center,
            (1, 1),
            scale_arcsec,
            roll,
            Region(0, 0, 1, 1),
            projection=projection,
            panini_distance=spec.panini_distance,
        )
        lower = np.full(2, np.inf)
        upper = -lower.copy()
        near_lower, near_upper = lower.copy(), upper.copy()  # within the stretch limit
        rotation_lower = np.full((len(_ROTATION_STEPS), 2), np.inf)
        rotation_upper = -rotation_lower.copy()
        for _, geometry, region in panels:
            context.check_cancelled()
            sky = _footprint(geometry, region, edge)
            separation = sky.separation(pointing).deg
            farthest = np.max(separation)
            if projection == "TAN" and farthest >= MAX_TAN_DISTANCE_DEG and "projection" not in locks:
                retry_with_zea = True
                break
            if projection == "TAN" and farthest >= 90:
                if "size" not in locks:
                    raise ValueError("Unlock the TAN projection or choose ZEA to frame this field.")
                sky = sky[separation < 90]
                if not sky.size:
                    continue
            if projection == "STG" and farthest >= _MAX_STG_DISTANCE_DEG:
                # A chosen center (a sky drag) frames the part within reach instead.
                if not locks & {"size", "center"}:
                    raise ValueError(
                        "The field is too wide for a stereographic grid. "
                        "Choose ZEA or a cylindrical projection."
                    )
                sky = sky[separation < _MAX_STG_DISTANCE_DEG]
                if not sky.size:
                    continue
            if projection == "ZEA" and farthest >= _MAX_ZEA_DISTANCE_DEG:
                # The azimuth at the antipode is indeterminate. Enclose the whole disk.
                radius = 2 * degrees(1) * 3600 / scale_arcsec
                lower, upper = np.full(2, -radius), np.full(2, radius)
                full_disk = True
                break
            pixels = target.inverse(sky)
            pixels = pixels[np.isfinite(pixels).all(axis=1)]
            if projection == "PANINI":
                pixels = pixels[np.abs(pixels[:, 0]) <= panini_limit[0]]
            if not pixels.size:
                continue
            _rotation_extents(pixels, rotation_lower, rotation_upper)
            lower = np.minimum(lower, pixels.min(axis=0))
            upper = np.maximum(upper, pixels.max(axis=0))
            near = pixels[_within_stretch(pixels, spec, projection, scale_arcsec)]
            if near.size:
                near_lower = np.minimum(near_lower, near.min(axis=0))
                near_upper = np.maximum(near_upper, near.max(axis=0))
        if not retry_with_zea:
            break
        projection = "ZEA"

    if not np.isfinite(lower).all():
        if "size" in locks:
            return FramingFit(spec, spec.output_region(), None)
        raise ValueError("The selected projection has no usable sky footprint.")
    rotation = None
    # A cylindrical roll turns the sphere, not the plane, so a plane rotation does not apply.
    if not full_disk and projection not in CYLINDRICAL_PROJECTIONS:
        areas = np.prod(rotation_upper - rotation_lower, axis=1)
        best = int(np.argmin(areas))
        if areas[best] < 0.98 * areas[_ROTATION_STEPS.index(0)]:
            rotation = float((roll + _ROTATION_STEPS[best] + 180) % 360 - 180)
    if full_disk or not np.isfinite(near_lower).all():
        near_lower, near_upper = lower, upper  # nothing lies within the limit
    margin = 2 + 0.02 * (near_upper - near_lower)
    near_lower, near_upper = np.floor(near_lower - margin), np.ceil(near_upper + margin)
    lower, upper = _padded(lower, upper, projection, scale_arcsec, panini_limit)
    if "size" in locks or ("crop" in locks and spec.crop is not None):
        size, shift = spec.size, spec.shift
    else:
        shift = (0.0, 0.0)  # the crop already frames the panels wherever they are
        size = _centered_size(lower, upper)
    suggested = _coverage_crop(
        np.maximum(near_lower, lower), np.minimum(near_upper, upper), size, shift
    )
    crop = spec.crop if "crop" in locks else suggested
    grid = replace(
        spec,
        center=center,
        rotation_deg=roll,
        size=size,
        scale_arcsec=scale_arcsec,
        projection=projection,
        crop=None if crop == Region(0, 0, *size) else crop,
        shift=shift,
    )
    return FramingFit(grid, suggested, rotation)
