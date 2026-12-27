"""General Panini projection of a cylindrical native frame, evaluated in NumPy.

FITS WCS has no Panini projection, so the output plane maps to the native longitude and
latitude of a cylindrical frame here, and a CAR WCS carries that frame to the sky. With a
distance of zero the projection is rectilinear; a distance of one is the classic Panini view
that keeps vertical and radial lines straight across wide horizontal fields.

Reference: T. K. Sharpless, B. Postle and D. M. German, "Pannini: A New Projection for
Rendering Wide Angle Perspective Images", Computational Aesthetics 2010.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

type FloatArray = NDArray[np.float64]

# Distances beyond this add little and lose precision near the horizontal edges.
MAX_PANINI_DISTANCE = 4.0


@dataclass(frozen=True, slots=True)
class PaniniPlane:
    """Plane coordinates in radians at the center for native angles in radians."""

    distance: float = 1.0

    def __post_init__(self) -> None:
        if not 0.0 <= self.distance <= MAX_PANINI_DISTANCE:
            raise ValueError(f"The Panini distance must be between 0 and {MAX_PANINI_DISTANCE}.")

    @property
    def max_longitude(self) -> float:
        """Native longitude limit in radians.

        Up to a distance of one the projection diverges there; beyond one the plane folds back.
        """
        d = self.distance
        return float(np.arccos(-d) if d <= 1 else np.arccos(-1 / d))

    def forward(
        self, lon: FloatArray, lat: FloatArray
    ) -> tuple[FloatArray, FloatArray, NDArray[np.bool_]]:
        lon, lat = np.broadcast_arrays(np.asarray(lon, np.float64), np.asarray(lat, np.float64))
        d = self.distance
        denominator = d + np.cos(lon)
        valid = (
            np.isfinite(lon)
            & np.isfinite(lat)
            & (np.abs(lon) < self.max_longitude)
            & (np.abs(lat) < np.pi / 2)
            & (denominator > 1e-12)
        )
        with np.errstate(divide="ignore", invalid="ignore"):
            scale = (d + 1) / denominator
            x = np.where(valid, scale * np.sin(lon), np.nan)
            y = np.where(valid, scale * np.tan(lat), np.nan)
        return x, y, valid

    def inverse(
        self, x: FloatArray, y: FloatArray
    ) -> tuple[FloatArray, FloatArray, NDArray[np.bool_]]:
        x, y = np.broadcast_arrays(np.asarray(x, np.float64), np.asarray(y, np.float64))
        d = self.distance
        # Solve k (d + cos lon) = sin lon for cos lon on the near side of the sphere.
        k = (x / (d + 1)) ** 2
        discriminant = k * k * d * d - (k + 1) * (k * d * d - 1)
        valid = np.isfinite(x) & np.isfinite(y) & (discriminant >= 0)
        with np.errstate(invalid="ignore", divide="ignore"):
            cos_lon = (-k * d + np.sqrt(np.where(valid, discriminant, 0.0))) / (k + 1)
            scale = (d + 1) / (d + cos_lon)
            lon = np.arctan2(x, scale * cos_lon)
            lat = np.arctan(y / scale)
        valid &= np.isfinite(lon) & np.isfinite(lat) & (np.abs(lon) < self.max_longitude)
        return np.where(valid, lon, np.nan), np.where(valid, lat, np.nan), valid

    def stretch(self, x: FloatArray, y: FloatArray) -> FloatArray:
        """The largest local scale at plane positions, 1 at the center; infinite outside."""
        lon, lat, valid = self.inverse(x, y)
        d = self.distance
        with np.errstate(invalid="ignore", divide="ignore", over="ignore"):
            scale = (d + 1) / (d + np.cos(lon))
            slope = scale * np.sin(lon) / (d + np.cos(lon))  # d scale / d lon
            # Plane change per radian on the sky toward the east (a, b) and the north (0, c).
            a = (slope * np.sin(lon) + scale * np.cos(lon)) / np.cos(lat)
            b = slope * np.tan(lat) / np.cos(lat)
            c = scale / np.cos(lat) ** 2
            total = a * a + b * b + c * c
            largest = np.sqrt((total + np.sqrt(np.maximum(total**2 - 4 * (a * c) ** 2, 0))) / 2)
        return np.where(valid, largest, np.inf)
