"""Ruler ticks, guides and the horizon line of the sky preview (R4c).

Positions are output pixel coordinates of the shown raster (the grid's crop; pixel centers
at integers). Degree ticks measure the angle from the grid center along the central row or
column, so they are exact on those lines and a guide for the rest of the view.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import floor, log10
from typing import Literal

import numpy as np
from astropy.coordinates import SkyCoord
from numpy.typing import NDArray

from astromosaic.geometry.analytic_warp import ViewFrame
from astromosaic.pipeline.framing import SkyPose
from astromosaic.pipeline.mosaic import RenderSpec

type GuideAxis = Literal["horizontal", "vertical"]
type RulerAxis = Literal["x", "y"]

_DEGREE_STEPS = (0.1, 0.2, 0.5, 1.0, 2.0, 5.0, 10.0, 15.0, 30.0, 45.0, 90.0)
_PROFILE_SAMPLES = 1024
_HORIZON_SAMPLES = 721


@dataclass(frozen=True, slots=True)
class Guide:
    """A guide line at an output pixel position of the full (uncropped) sky grid."""

    axis: GuideAxis
    position: float

    def __post_init__(self) -> None:
        if self.axis not in ("horizontal", "vertical") or not np.isfinite(self.position):
            raise ValueError("A guide needs an axis and a finite position.")


def pixel_step(min_step: float) -> float:
    """The smallest 1, 2 or 5 times a power of ten that is at least ``min_step``."""
    if not min_step > 0:
        raise ValueError("The minimum step must be positive.")
    power = 10.0 ** floor(log10(min_step))
    for factor in (1.0, 2.0, 5.0, 10.0):
        if factor * power >= min_step * (1 - 1e-12):
            return factor * power
    return 10.0 * power


def degree_step(min_step: float) -> float:
    """The smallest usual angle step that is at least ``min_step`` degrees."""
    return next((step for step in _DEGREE_STEPS if step >= min_step), _DEGREE_STEPS[-1])


def pixel_ticks(low: float, high: float, step: float) -> NDArray[np.float64]:
    """Multiples of ``step`` from ``low`` to ``high``."""
    first, last = np.ceil(low / step), np.floor(high / step)
    return np.arange(first, last + 1) * step


def grid_center(spec: RenderSpec) -> tuple[float, float]:
    """The output pixel of the grid center in the shown raster."""
    frame = ViewFrame.from_geometry(spec.output_geometry(), spec.projection, spec.scale_arcsec)
    return frame.center


def angle_profile(
    spec: RenderSpec, axis: RulerAxis
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """Output coordinates along the central row (x) or column (y) and their signed angle
    in degrees from the grid center (right and up positive); NaN where the grid has no sky."""
    region = spec.output_region()
    cx, cy = grid_center(spec)
    length = region.width if axis == "x" else region.height
    coords = np.linspace(-0.5, length - 0.5, _PROFILE_SAMPLES)
    x, y = (coords, np.full_like(coords, cy)) if axis == "x" else (np.full_like(coords, cx), coords)
    geometry = spec.output_geometry()
    points = geometry.forward(np.append(x, cx), np.append(y, cy)).icrs
    vectors = np.asarray(points.cartesian.xyz.value, dtype=np.float64).T
    center = vectors[-1]
    cosine = np.clip(vectors[:-1] @ center, -1.0, 1.0)
    # Right and up are positive; rows run down.
    sign = np.sign(coords - cx) if axis == "x" else np.sign(cy - coords)
    angles = np.degrees(np.arccos(cosine)) * sign
    return coords, np.where(np.isfinite(angles), angles, np.nan)


def degree_ticks(
    coords: NDArray[np.float64], angles: NDArray[np.float64], step: float
) -> list[tuple[float, float]]:
    """(output coordinate, degrees) of each multiple of ``step`` along a profile."""
    valid = np.isfinite(angles)
    if valid.sum() < 2:
        return []
    coords, angles = coords[valid], angles[valid]
    order = np.argsort(angles)
    coords, angles = coords[order], angles[order]
    values = pixel_ticks(float(angles[0]), float(angles[-1]), step)
    places = np.interp(values, angles, coords)
    return [
        (place, round(value, 6)) for place, value in zip(places.tolist(), values.tolist(), strict=True)
    ]


def horizon_line(spec: RenderSpec, level: SkyPose) -> NDArray[np.float64]:
    """Output pixels along the level pose's horizon (NaN rows where it leaves the grid).

    A crop does not cut the line: a panorama cropped to its panels often ends just above
    the horizon, and the line then shows in the margin beside the picture.
    """
    up_spec = RenderSpec(level.center, (3, 3), 3600.0, level.roll, projection=spec.projection)
    frame = ViewFrame.from_geometry(up_spec.output_geometry(), spec.projection, 3600.0)
    up = -frame.matrix[:, 1]
    forward = frame.matrix[:, 2]
    side = np.cross(up, forward)
    angles = np.linspace(-np.pi, np.pi, _HORIZON_SAMPLES)
    directions = np.outer(np.cos(angles), forward) + np.outer(np.sin(angles), side)
    sky = SkyCoord(
        x=directions[:, 0], y=directions[:, 1], z=directions[:, 2],
        representation_type="cartesian", frame="icrs",
    )
    pixels = np.asarray(spec.output_geometry().inverse(sky), dtype=np.float64)
    region = spec.output_region()
    width, height = spec.size
    column, row = pixels[:, 0] + region.x, pixels[:, 1] + region.y
    outside = (
        (column < -0.5) | (column > width - 0.5) | (row < -0.5) | (row > height - 0.5)
    )
    pixels[outside] = np.nan
    # A jump across the grid (a cylindrical seam) breaks the line.
    jumps = np.hypot(*np.diff(pixels, axis=0).T) > 0.25 * max(width, height)
    pixels[1:][jumps] = np.nan
    return pixels
