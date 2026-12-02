"""Float32 model of the viewer's analytic camera-model warp (R4b).

The GPU viewer will evaluate this chain per output pixel while the center, roll or
projection is dragged: output pixel → plane position relative to the grid center → direction
in the view frame through the projection inverse → panel camera ray through one 3×3 matrix →
lens projection and radial distortion → source pixel. Dragging changes only the view frame,
so a frame needs no CPU work beyond composing one matrix per panel.

This module mirrors the shader line for line in float32 NumPy, so the shader can be checked
against it and it can be checked against the float64 renderer. The view frame is local to
the grid center: ``x`` along increasing output columns, ``y`` along increasing rows and
``z`` toward the center, so float32 positions stay small near the view.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from math import atan2, degrees, hypot

import numpy as np
from numpy.typing import NDArray

from astromosaic.geometry import PanelGeometry
from astromosaic.geometry.camera import LensIntrinsics, PanelCamera
from astromosaic.geometry.panini import PaniniPlane

type FloatArray = NDArray[np.floating]

# Shader projection codes.
PROJECTION_CODES = {"TAN": 0, "ZEA": 1, "STG": 2, "CAR": 3, "CEA": 4, "MER": 5, "PANINI": 6}
LENS_CODES = {"rectilinear": 0, "equidistant": 1, "equisolid": 2, "stereographic": 3}


@dataclass(frozen=True, slots=True)
class ViewFrame:
    """The output grid as the shader sees it."""

    projection: str
    # Columns: sky directions of the local x, y and z axes (ICRS unit vectors).
    matrix: NDArray[np.float64]
    center: tuple[float, float]  # output pixel of the grid center
    step: float  # radians per output pixel
    panini_distance: float = 1.0

    @classmethod
    def from_geometry(
        cls, geometry: PanelGeometry, projection: str, scale_arcsec: float
    ) -> ViewFrame:
        """Read the view frame from the float64 output geometry at its center."""
        if projection not in PROJECTION_CODES:
            raise ValueError(f"No analytic warp for the {projection} projection.")
        cx, cy = (float(value) - 1 for value in geometry.wcs.wcs.crpix)
        sky = geometry.forward(
            np.array([cx, cx + 1, cx - 1, cx, cx]), np.array([cy, cy, cy, cy + 1, cy - 1])
        ).icrs
        vectors = np.asarray(sky.cartesian.xyz.value, dtype=np.float64).T
        center = vectors[0]
        x_axis = vectors[1] - vectors[2]
        x_axis -= (x_axis @ center) * center
        x_axis /= np.linalg.norm(x_axis)
        y_axis = vectors[3] - vectors[4]
        y_axis -= (y_axis @ center) * center + (y_axis @ x_axis) * x_axis
        y_axis /= np.linalg.norm(y_axis)
        distance = geometry.panini.distance if geometry.panini is not None else 1.0
        return cls(
            projection,
            np.column_stack((x_axis, y_axis, center)),
            (cx, cy),
            float(np.radians(scale_arcsec / 3600)),
            distance,
        )

    def rotated(self, rotation: NDArray[np.float64]) -> ViewFrame:
        """The same grid with the sky turned by ``rotation`` (an ICRS rotation matrix)."""
        return replace(self, matrix=rotation @ self.matrix)

    def pose(self) -> tuple[tuple[float, float], float]:
        """ICRS center and roll angle in degrees whose output grid has this view frame.

        The roll is measured like `RenderSpec.rotation_deg`: the angle of the frame's x
        axis from the x axis of the unrolled grid at the same center.
        """
        x_axis, y_axis, center = self.matrix.T
        ra = degrees(atan2(float(center[1]), float(center[0]))) % 360
        dec = degrees(atan2(float(center[2]), hypot(float(center[0]), float(center[1]))))
        unrolled = _unrolled_axes(center)
        angle = degrees(atan2(float(x_axis @ unrolled[1]), float(x_axis @ unrolled[0])))
        return (ra, dec), angle

    def panel_matrix(self, camera: PanelCamera) -> NDArray[np.float32]:
        """The one matrix the shader needs per panel: view-frame direction to camera ray."""
        matrix = camera.matrix.T @ self.matrix
        if camera.mirrored:
            matrix = np.diag([1.0, -1.0, 1.0]) @ matrix
        return matrix.astype(np.float32)


def _unrolled_axes(center: NDArray[np.float64]) -> tuple[NDArray[np.float64], ...]:
    """Directions of the output x and y axes at ``center`` for a roll of zero.

    Columns grow toward the west (east to the left) and rows toward the north, as the
    output WCS defines them with a negative ``CDELT1`` and a positive ``CDELT2``.
    """
    ra = atan2(float(center[1]), float(center[0]))
    east = np.array([-np.sin(ra), np.cos(ra), 0.0])
    north = np.cross(center, east)
    return -east, north


def rotation_between(
    start: NDArray[np.float64], end: NDArray[np.float64]
) -> NDArray[np.float64]:
    """The smallest rotation taking unit vector ``start`` to unit vector ``end``."""
    axis = np.cross(start, end)
    sine, cosine = float(np.linalg.norm(axis)), float(start @ end)
    if sine < 1e-15:
        return np.eye(3)
    axis /= sine
    cross = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
    rotation = np.eye(3) + sine * cross + (1 - cosine) * cross @ cross
    return np.asarray(rotation, dtype=np.float64)


def view_directions(
    frame: ViewFrame, x: FloatArray, y: FloatArray
) -> tuple[NDArray[np.float32], NDArray[np.bool_]]:
    """Directions in the view frame of output pixels, in float32 as in the shader."""
    f32 = np.float32
    u = (np.asarray(x, f32) - f32(frame.center[0])) * f32(frame.step)
    v = (np.asarray(y, f32) - f32(frame.center[1])) * f32(frame.step)
    valid = np.ones(u.shape, dtype=bool)
    with np.errstate(invalid="ignore", divide="ignore", over="ignore"):
        match frame.projection:
            case "TAN":
                direction = np.stack((u, v, np.ones_like(u)), axis=-1)
            case "ZEA" | "STG":
                rho = np.hypot(u, v)
                if frame.projection == "ZEA":
                    valid = rho <= f32(2)
                    theta = f32(2) * np.arcsin(np.minimum(rho / f32(2), f32(1)))
                else:
                    theta = f32(2) * np.arctan(rho / f32(2))
                ratio = np.where(rho > 0, np.sin(theta) / np.where(rho > 0, rho, f32(1)), f32(1))
                direction = np.stack((u * ratio, v * ratio, np.cos(theta)), axis=-1)
            case _:
                lon, lat = u, v
                if frame.projection == "CEA":
                    valid = np.abs(v) <= f32(1)
                    lat = np.arcsin(np.clip(v, f32(-1), f32(1)))
                elif frame.projection == "MER":
                    lat = f32(2) * np.arctan(np.exp(v)) - f32(np.pi / 2)
                elif frame.projection == "PANINI":
                    # The closed-form inverse of geometry.panini, in float32.
                    d = f32(frame.panini_distance)
                    k = (u / (d + f32(1))) ** 2
                    discriminant = k * k * d * d - (k + f32(1)) * (k * d * d - f32(1))
                    valid = discriminant >= 0
                    cos_lon = (-k * d + np.sqrt(np.maximum(discriminant, f32(0)))) / (k + f32(1))
                    scale = (d + f32(1)) / (d + cos_lon)
                    lon = np.arctan2(u, scale * cos_lon)
                    lat = np.arctan(v / scale)
                    limit = PaniniPlane(frame.panini_distance).max_longitude
                    valid &= np.abs(lon) < f32(limit)
                valid &= (np.abs(lon) < f32(np.pi)) & (np.abs(lat) <= f32(np.pi / 2))
                cos_lat = np.cos(lat)
                direction = np.stack(
                    (cos_lat * np.sin(lon), np.sin(lat), cos_lat * np.cos(lon)), axis=-1
                )
    direction = direction.astype(f32)
    valid &= np.isfinite(direction).all(axis=-1)
    return direction, valid


def lens_pixels(
    intrinsics: LensIntrinsics, rays: NDArray[np.float32]
) -> tuple[NDArray[np.float32], NDArray[np.float32], NDArray[np.bool_]]:
    """Project camera rays to source pixels in float32, as the shader does."""
    f32 = np.float32
    # Rays behind a fisheye or past a rectilinear field overflow; they are invalid anyway.
    with np.errstate(invalid="ignore", divide="ignore", over="ignore"):
        planar = np.hypot(rays[..., 0], rays[..., 1])
        theta = np.arctan2(planar, rays[..., 2])
        match intrinsics.projection:
            case "rectilinear":
                radius = np.tan(theta)
            case "equidistant":
                radius = theta
            case "equisolid":
                radius = f32(2) * np.sin(theta / f32(2))
            case _:
                radius = f32(2) * np.tan(theta / f32(2))
        # Past the monotonic radius the distortion folds back, as in the float64 model.
        limit = f32(min(intrinsics._monotonic_limit, 3e38))
        valid = (theta < f32(intrinsics.field_limit)) & (radius < limit)
        s = radius * radius
        distorted = radius * (
            f32(1) + s * (f32(intrinsics.k1) + s * (f32(intrinsics.k2) + s * f32(intrinsics.k3)))
        )
        scale = np.where(planar > 0, distorted / np.where(planar > 0, planar, f32(1)), f32(0))
        px, py = intrinsics.principal_point
        focal = f32(intrinsics.focal_px)
        x = f32(px) + focal * rays[..., 0] * scale
        y = f32(py) + focal * rays[..., 1] * scale
    return x.astype(f32), y.astype(f32), valid


def analytic_source_pixels(
    frame: ViewFrame, camera: PanelCamera, x: FloatArray, y: FloatArray
) -> tuple[NDArray[np.float32], NDArray[np.float32], NDArray[np.bool_]]:
    """Source pixels of output pixels through the float32 analytic chain."""
    direction, valid = view_directions(frame, x, y)
    rays = direction @ frame.panel_matrix(camera).T
    sx, sy, in_lens = lens_pixels(camera.intrinsics, rays)
    return sx, sy, valid & in_lens
