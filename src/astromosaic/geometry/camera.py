"""Panel camera model: lens projection, radial distortion and a rotation to ICRS.

R3 places sky panels with one rotation per panel and shared lens intrinsics
([reorientation plan, Section 5.1](../../../docs/core_base_update.md#51-camera-model)).

Conventions:

- Pixels are zero-based with integer values at pixel centers, matching
  ``WCS.all_pix2world(..., 0)``.
- The camera frame is right-handed: +x along increasing image columns, +y along
  increasing image rows and +z along the optical axis toward the scene.
- A mirrored panel (for example rows stored bottom-up) flips the camera y axis,
  because a rotation alone cannot represent the parity change.
- Distortion acts on the ideal projected radius ``r`` in focal-length units:
  ``r_d = r * (1 + k1 r^2 + k2 r^4 + k3 r^6)``. Positions where ``r_d`` stops
  increasing with ``r`` are outside the model's domain and are reported invalid.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from math import isfinite, pi
from typing import Literal

import numpy as np
from astropy.wcs import WCS
from numpy.typing import NDArray
from scipy.spatial.transform import Rotation

from astromosaic.geometry import WCS_LOCK

LensProjection = Literal["rectilinear", "equidistant", "equisolid", "stereographic"]
LENS_PROJECTIONS: tuple[LensProjection, ...] = (
    "rectilinear",
    "equidistant",
    "equisolid",
    "stereographic",
)

_NEWTON_STEPS = 30
_NEWTON_TOLERANCE = 1e-13  # focal-length units
# A ray this close to 90 degrees has an unbounded rectilinear radius.
_RECTILINEAR_LIMIT = pi / 2 - 1e-6
_FISHEYE_LIMIT = pi - 1e-6

FloatArray = NDArray[np.float64]
BoolArray = NDArray[np.bool_]


def _monotonic_radius(k1: float, k2: float, k3: float) -> float:
    """Return the smallest ideal radius where the distorted radius stops increasing."""
    # d(r_d)/dr = 1 + 3 k1 s + 5 k2 s^2 + 7 k3 s^3 with s = r^2.
    coefficients = np.array([7 * k3, 5 * k2, 3 * k1, 1.0])
    nonzero = np.flatnonzero(coefficients)
    if nonzero.size == 0 or nonzero[0] == coefficients.size - 1:
        return float("inf")
    roots = np.roots(coefficients[nonzero[0] :])
    real = roots[np.abs(roots.imag) <= 1e-12 * np.maximum(1.0, np.abs(roots.real))].real
    positive = real[real > 0]
    return float(np.sqrt(positive.min())) if positive.size else float("inf")


@dataclass(frozen=True, slots=True)
class LensIntrinsics:
    """Intrinsic parameters shared by the panels of one lens group."""

    width: int
    height: int
    focal_px: float
    projection: LensProjection = "rectilinear"
    k1: float = 0.0
    k2: float = 0.0
    k3: float = 0.0
    # Principal point offset from the image center, in pixels.
    cx: float = 0.0
    cy: float = 0.0
    _monotonic_limit: float = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if self.width < 1 or self.height < 1:
            raise ValueError("The image size must be positive.")
        if not (isfinite(self.focal_px) and self.focal_px > 0):
            raise ValueError("The focal length in pixels must be positive and finite.")
        if self.projection not in LENS_PROJECTIONS:
            raise ValueError(f"Unknown lens projection: {self.projection!r}.")
        values = (self.k1, self.k2, self.k3, self.cx, self.cy)
        if not all(isfinite(value) for value in values):
            raise ValueError("Distortion and principal point values must be finite.")
        object.__setattr__(self, "_monotonic_limit", _monotonic_radius(self.k1, self.k2, self.k3))

    @property
    def principal_point(self) -> tuple[float, float]:
        return (self.width - 1) / 2 + self.cx, (self.height - 1) / 2 + self.cy

    @property
    def field_limit(self) -> float:
        """Largest supported angle from the optical axis, in radians."""
        return _RECTILINEAR_LIMIT if self.projection == "rectilinear" else _FISHEYE_LIMIT

    def _ideal_radius(self, theta: FloatArray) -> FloatArray:
        match self.projection:
            case "rectilinear":
                return np.tan(theta)
            case "equidistant":
                return theta.copy()
            case "equisolid":
                return 2 * np.sin(theta / 2)
            case "stereographic":
                return 2 * np.tan(theta / 2)

    def _field_angle(self, radius: FloatArray) -> tuple[FloatArray, BoolArray]:
        match self.projection:
            case "rectilinear":
                theta = np.arctan(radius)
            case "equidistant":
                theta = radius.copy()
            case "equisolid":
                theta = 2 * np.arcsin(np.clip(radius / 2, 0.0, 1.0))
                return theta, (radius <= 2) & (theta < self.field_limit)
            case "stereographic":
                theta = 2 * np.arctan(radius / 2)
        return theta, theta < self.field_limit

    def _distort(self, radius: FloatArray) -> FloatArray:
        s = radius * radius
        return radius * (1 + s * (self.k1 + s * (self.k2 + s * self.k3)))

    def _undistort(self, distorted: FloatArray) -> tuple[FloatArray, BoolArray]:
        radius = distorted.copy()
        if self.k1 == self.k2 == self.k3 == 0:
            return radius, np.ones(radius.shape, dtype=bool)
        # Keep Newton on the increasing branch so it cannot settle on a folded root.
        upper = np.nextafter(self._monotonic_limit, 0.0)
        radius = np.minimum(radius, upper)
        for _ in range(_NEWTON_STEPS):
            s = radius * radius
            slope = 1 + s * (3 * self.k1 + s * (5 * self.k2 + s * 7 * self.k3))
            step = (self._distort(radius) - distorted) / np.where(slope > 0, slope, np.nan)
            radius = np.clip(radius - step, 0.0, upper)
            if not np.any(np.abs(step) > _NEWTON_TOLERANCE):
                break
        residual = np.abs(self._distort(radius) - distorted)
        valid = (
            np.isfinite(radius)
            & (radius >= 0)
            & (radius < self._monotonic_limit)
            & (residual <= 1e-10 * np.maximum(1.0, distorted))
        )
        return radius, valid

    def pixels_to_rays(self, x: FloatArray, y: FloatArray) -> tuple[FloatArray, BoolArray]:
        """Return unit camera-frame rays of shape ``(N, 3)`` and their validity."""
        px, py = self.principal_point
        a = (np.asarray(x, dtype=np.float64).ravel() - px) / self.focal_px
        b = (np.asarray(y, dtype=np.float64).ravel() - py) / self.focal_px
        distorted = np.hypot(a, b)
        radius, valid = self._undistort(distorted)
        theta, in_field = self._field_angle(np.where(valid, radius, 0.0))
        valid &= in_field
        with np.errstate(invalid="ignore", divide="ignore"):
            scale = np.where(distorted > 0, np.sin(theta) / distorted, 0.0)
        rays = np.column_stack((a * scale, b * scale, np.cos(theta)))
        rays[~valid] = np.nan
        return rays, valid

    def rays_to_pixels(self, rays: FloatArray) -> tuple[FloatArray, FloatArray, BoolArray]:
        """Project camera-frame rays of shape ``(N, 3)``; they need not be unit length."""
        rays = np.asarray(rays, dtype=np.float64).reshape(-1, 3)
        planar = np.hypot(rays[:, 0], rays[:, 1])
        theta = np.arctan2(planar, rays[:, 2])
        valid = np.isfinite(theta) & (theta < self.field_limit)
        radius = self._ideal_radius(np.where(valid, theta, 0.0))
        valid &= radius < self._monotonic_limit
        distorted = self._distort(radius)
        with np.errstate(invalid="ignore", divide="ignore"):
            scale = np.where(planar > 0, distorted / planar, 0.0)
        px, py = self.principal_point
        x = px + self.focal_px * rays[:, 0] * scale
        y = py + self.focal_px * rays[:, 1] * scale
        x[~valid] = np.nan
        y[~valid] = np.nan
        return x, y, valid


def unit_vectors(ra_deg: FloatArray, dec_deg: FloatArray) -> FloatArray:
    ra = np.radians(np.asarray(ra_deg, dtype=np.float64).ravel())
    dec = np.radians(np.asarray(dec_deg, dtype=np.float64).ravel())
    cos_dec = np.cos(dec)
    return np.column_stack((cos_dec * np.cos(ra), cos_dec * np.sin(ra), np.sin(dec)))


def spherical(vectors: FloatArray) -> tuple[FloatArray, FloatArray]:
    """Return ICRS right ascension in [0, 360) and declination, in degrees."""
    vectors = np.asarray(vectors, dtype=np.float64).reshape(-1, 3)
    ra = np.degrees(np.arctan2(vectors[:, 1], vectors[:, 0])) % 360.0
    dec = np.degrees(np.arctan2(vectors[:, 2], np.hypot(vectors[:, 0], vectors[:, 1])))
    return ra, dec


def angular_distance(first: FloatArray, second: FloatArray) -> FloatArray:
    """Angle in radians between corresponding rows of two vector arrays."""
    cross = np.linalg.norm(np.cross(first, second), axis=-1)
    dot: FloatArray = np.einsum("ij,ij->i", first, second)
    return np.arctan2(cross, dot)


@dataclass(frozen=True, slots=True)
class PanelCamera:
    """One panel's camera: lens intrinsics, camera-to-ICRS rotation and parity."""

    intrinsics: LensIntrinsics
    rotation_vector: tuple[float, float, float]
    mirrored: bool = False

    def __post_init__(self) -> None:
        if len(self.rotation_vector) != 3 or not all(isfinite(v) for v in self.rotation_vector):
            raise ValueError("The rotation vector must have three finite values.")

    @property
    def matrix(self) -> FloatArray:
        """Rotation matrix taking camera-frame rays to ICRS unit vectors."""
        return np.asarray(Rotation.from_rotvec(self.rotation_vector).as_matrix(), dtype=np.float64)

    def _parity(self, rays: FloatArray) -> FloatArray:
        if self.mirrored:
            rays = rays.copy()
            rays[:, 1] = -rays[:, 1]
        return rays

    def pixels_to_vectors(self, x: FloatArray, y: FloatArray) -> tuple[FloatArray, BoolArray]:
        rays, valid = self.intrinsics.pixels_to_rays(x, y)
        return self._parity(rays) @ self.matrix.T, valid

    def vectors_to_pixels(self, vectors: FloatArray) -> tuple[FloatArray, FloatArray, BoolArray]:
        rays = np.asarray(vectors, dtype=np.float64).reshape(-1, 3) @ self.matrix
        return self.intrinsics.rays_to_pixels(self._parity(rays))

    def pixels_to_sky(
        self, x: FloatArray, y: FloatArray
    ) -> tuple[FloatArray, FloatArray, BoolArray]:
        vectors, valid = self.pixels_to_vectors(x, y)
        ra, dec = spherical(vectors)
        return ra, dec, valid

    def sky_to_pixels(
        self, ra_deg: FloatArray, dec_deg: FloatArray
    ) -> tuple[FloatArray, FloatArray, BoolArray]:
        return self.vectors_to_pixels(unit_vectors(ra_deg, dec_deg))


@dataclass(frozen=True, slots=True)
class RotationFit:
    matrix: FloatArray
    rms_rad: float
    max_rad: float
    proper: bool


def fit_rotation(
    camera_rays: FloatArray,
    sky_vectors: FloatArray,
    weights: FloatArray | None = None,
    *,
    allow_reflection: bool = False,
) -> RotationFit:
    """Fit the matrix that best takes camera rays to sky vectors (Kabsch / Wahba).

    Without ``allow_reflection`` the result is a proper rotation; with it, the
    determinant follows the data, which reveals a mirrored panel.
    """
    rays = np.asarray(camera_rays, dtype=np.float64).reshape(-1, 3)
    sky = np.asarray(sky_vectors, dtype=np.float64).reshape(-1, 3)
    if rays.shape != sky.shape or rays.shape[0] < 3:
        raise ValueError("Expected at least three matching camera rays and sky vectors.")
    keep = np.isfinite(rays).all(axis=1) & np.isfinite(sky).all(axis=1)
    w = np.ones(rays.shape[0]) if weights is None else np.asarray(weights, dtype=np.float64)
    keep &= np.isfinite(w) & (w > 0)
    if np.count_nonzero(keep) < 3:
        raise ValueError("Fewer than three usable correspondences remain.")
    rays, sky, w = rays[keep], sky[keep], w[keep]
    rays = rays / np.linalg.norm(rays, axis=1, keepdims=True)
    sky = sky / np.linalg.norm(sky, axis=1, keepdims=True)

    u, _, vt = np.linalg.svd((rays * w[:, None]).T @ sky)
    sign = 1.0 if allow_reflection else float(np.sign(np.linalg.det(vt.T @ u.T)) or 1.0)
    matrix = vt.T @ np.diag([1.0, 1.0, sign]) @ u.T
    residual = angular_distance(rays @ matrix.T, sky)
    return RotationFit(
        matrix,
        float(np.sqrt(np.average(residual**2, weights=w))),
        float(residual.max()),
        bool(np.linalg.det(matrix) > 0),
    )


def focal_px_from_wcs(wcs: WCS) -> float:
    """Focal length in pixels implied by a WCS's mean pixel scale at its reference point."""
    cd = wcs.celestial.pixel_scale_matrix
    scale = float(np.sqrt(abs(np.linalg.det(cd))))  # degrees per pixel
    if not (isfinite(scale) and scale > 0):
        raise ValueError("The WCS has no usable pixel scale.")
    return float(1 / np.radians(scale))


@dataclass(frozen=True, slots=True)
class WcsPose:
    camera: PanelCamera
    rms_arcsec: float
    max_arcsec: float
    samples: int


def camera_from_wcs(wcs: WCS, intrinsics: LensIntrinsics, *, grid: int = 9) -> WcsPose:
    """Fit a panel rotation and parity that reproduce a solved WCS for given intrinsics.

    The residuals measure how well the lens model matches the WCS over the image,
    not only at its reference point; they are the starting quality of an anchor.
    """
    if grid < 2:
        raise ValueError("Use at least a 2 x 2 sample grid.")
    xs = np.linspace(0, intrinsics.width - 1, grid)
    ys = np.linspace(0, intrinsics.height - 1, grid)
    x, y = (axis.ravel() for axis in np.meshgrid(xs, ys))
    with WCS_LOCK:
        ra, dec = wcs.celestial.all_pix2world(x, y, 0)
    sky = unit_vectors(ra, dec)
    rays, valid = intrinsics.pixels_to_rays(x, y)
    valid &= np.isfinite(sky).all(axis=1)
    if np.count_nonzero(valid) < 3:
        raise ValueError("The lens model and WCS share fewer than three valid samples.")
    fit = fit_rotation(rays[valid], sky[valid], allow_reflection=True)
    mirrored = not fit.proper
    matrix = fit.matrix @ np.diag([1.0, -1.0, 1.0]) if mirrored else fit.matrix
    rotation = Rotation.from_matrix(matrix).as_rotvec()
    camera = PanelCamera(
        intrinsics, (float(rotation[0]), float(rotation[1]), float(rotation[2])), mirrored
    )
    arcsec = 180 / pi * 3600
    return WcsPose(camera, fit.rms_rad * arcsec, fit.max_rad * arcsec, int(np.count_nonzero(valid)))
