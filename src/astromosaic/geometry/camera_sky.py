"""Panel geometry from the camera model, evaluated in NumPy without a FITS WCS.

`CameraGeometry` offers the `forward` and `inverse` interface of `PanelGeometry`,
so the renderer, warp node grids and footprints use either one. Its frame is the
celestial frame of the alignment: ICRS for an anchored component and, for an
*unanchored* one, a relative frame that only reuses the ICRS axes as a container
([reorientation plan, Section 5.5](../../../docs/core_base_update.md#55-output-projection-and-persistence)).
"""

from __future__ import annotations

from dataclasses import dataclass
from math import degrees

import numpy as np
from astropy.coordinates import ICRS, BaseCoordinateFrame, CartesianRepresentation, SkyCoord
from numpy.typing import NDArray

from astromosaic.geometry import PanelGeometry
from astromosaic.geometry.camera import PanelCamera

FloatArray = NDArray[np.float64]


@dataclass(frozen=True, slots=True)
class CameraGeometry:
    camera: PanelCamera
    anchored: bool = False

    @property
    def frame(self) -> BaseCoordinateFrame:
        return ICRS()

    @property
    def pixel_scale_arcsec(self) -> float:
        """Scale at the principal point, which is where the projection is least stretched."""
        return degrees(1 / self.camera.intrinsics.focal_px) * 3600

    def forward(self, x: FloatArray, y: FloatArray) -> SkyCoord:
        x, y = np.broadcast_arrays(np.asarray(x, np.float64), np.asarray(y, np.float64))
        vectors, valid = self.camera.pixels_to_vectors(x, y)
        vectors[~valid] = np.nan
        xyz = vectors.T.reshape((3, *x.shape))
        return SkyCoord(CartesianRepresentation(xyz, copy=False), frame=ICRS())

    def inverse(self, sky: SkyCoord) -> FloatArray:
        """Return pixel coordinates of shape ``(N, 2)`` with NaN outside the lens model."""
        if not isinstance(sky.frame, ICRS):
            sky = sky.transform_to(ICRS())
        xyz = sky.cartesian.xyz
        vectors = np.asarray(getattr(xyz, "value", xyz), dtype=np.float64).reshape(3, -1).T
        px, py, _ = self.camera.vectors_to_pixels(vectors)
        return np.column_stack((px, py))

    def cache_key(self) -> str:
        return repr((self.camera, self.anchored))


type SkyGeometry = PanelGeometry | CameraGeometry


def geometry_key(geometry: SkyGeometry) -> str:
    """Stable text that identifies a panel geometry in result caches."""
    if isinstance(geometry, CameraGeometry):
        return geometry.cache_key()
    return str(geometry.wcs.to_header(relax=True).tostring())


def pixel_scale_arcsec(geometry: SkyGeometry) -> list[float]:
    """Pixel scales along both axes, in arcseconds."""
    if isinstance(geometry, CameraGeometry):
        return [geometry.pixel_scale_arcsec] * 2
    return [float(item.to_value("arcsec")) for item in geometry.wcs.proj_plane_pixel_scales()]
