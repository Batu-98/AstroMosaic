"""Celestial geometry for the CPU FITS reference renderer."""

from dataclasses import dataclass
from math import asin, atan2, cos, degrees, isfinite, radians, sin
from threading import RLock
from typing import TYPE_CHECKING, Literal, Self, cast

import numpy as np
from astropy.coordinates import ICRS, BaseCoordinateFrame, SkyCoord
from astropy.io import fits
from astropy.wcs import WCS, NoConvergence
from astropy.wcs.utils import wcs_to_celestial_frame
from numpy.typing import NDArray

from astromosaic.core import Region
from astromosaic.geometry.panini import PaniniPlane

if TYPE_CHECKING:
    from astromosaic.geometry.camera_sky import SkyGeometry

ROUND_TRIP_TOLERANCE = 1e-4  # pixels
_INVERSE_TOLERANCE = 1e-8  # pixels
# FITS header rounding can move a nominal rim point slightly inside the ZEA disk.
_ZEA_MIN_NATIVE_LATITUDE = -90.0 + 1e-4  # degrees
SkyProjection = Literal["TAN", "ZEA", "STG", "CAR", "CEA", "MER", "PANINI"]
SKY_PROJECTIONS: tuple[SkyProjection, ...] = ("TAN", "ZEA", "STG", "CAR", "CEA", "MER", "PANINI")
# Equirectangular, Lambert cylindrical equal-area and Mercator, and Panini, which views the
# same native cylinder. Their roll turns the sphere about the grid center, so the native pole
# is the FITS reference point (PV1_2 = 90).
CYLINDRICAL_PROJECTIONS = frozenset({"CAR", "CEA", "MER", "PANINI"})
# Projections without a FITS WCS. Their plane maps to a CAR native frame in NumPy.
NON_FITS_PROJECTIONS = frozenset({"PANINI"})
# Render workers share WCS objects, which astropy does not guarantee to be thread-safe.
WCS_LOCK = RLock()


def raster_pixels(
    region: Region, scale: tuple[float, float], origin: tuple[int, int] = (0, 0)
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    y, x = np.indices((region.height, region.width), dtype=np.float64)
    # Map raster centers into the output's zero-based, pixel-edge rectangle.
    return (
        (x.ravel() + region.x + 0.5) * scale[0] - 0.5 + origin[0],
        (y.ravel() + region.y + 0.5) * scale[1] - 0.5 + origin[1],
    )


def sky_output_wcs(
    center: tuple[float, float],
    size: tuple[int, int],
    scale_arcsec: float,
    rotation_deg: float,
    crop: Region,
    *,
    projection: SkyProjection,
    shift: tuple[float, float] = (0.0, 0.0),
) -> WCS:
    """The output grid: center, pixel scale and roll, with the grid center at the crop center.

    Zenithal grids (TAN, ZEA, STG) roll the projection plane. Cylindrical grids roll the
    sphere about the center by the same angle, so both agree near the center.

    Rows are stored top-down like photos: columns grow toward the west and rows toward the
    south (``CDELT2 < 0``), so row 0 is the north (or native north) edge, and a viewer or
    TIFF reader that shows row 0 at the top shows the sky as the camera saw it. FITS
    exports reverse the rows to the bottom-up FITS order (`flip_rows_header`).

    ``shift`` moves the projection center, and the picture with it, by output pixels to the
    right and down. It does not tilt the projection plane, so parallel lines stay parallel.
    """
    if projection not in SKY_PROJECTIONS:
        raise ValueError(f"Expected one of {', '.join(SKY_PROJECTIONS)} for the sky projection.")
    ra, dec = center
    scale = scale_arcsec / 3600
    if not (isfinite(ra) and -90 <= dec <= 90 and isfinite(scale) and scale > 0):
        raise ValueError("Expected a finite ICRS center and a positive pixel scale.")
    if not isfinite(rotation_deg):
        raise ValueError("The output rotation must be finite.")

    width, height = size
    angle = radians(rotation_deg % 360)
    wcs = WCS(naxis=2)
    fits_projection = "CAR" if projection in NON_FITS_PROJECTIONS else projection
    wcs.wcs.ctype = [f"RA---{fits_projection}", f"DEC--{fits_projection}"]
    wcs.wcs.radesys = "ICRS"
    wcs.wcs.crpix = [(width + 1) / 2 + shift[0] - crop.x, (height + 1) / 2 + shift[1] - crop.y]
    wcs.wcs.cdelt = [-scale, -scale]
    if projection in CYLINDRICAL_PROJECTIONS:
        pole, lonpole = _cylindrical_pole(ra, dec, angle)
        wcs.wcs.crval = list(pole)
        wcs.wcs.set_pv([(1, 1, 0.0), (1, 2, 90.0)])
        wcs.wcs.lonpole = lonpole
    else:
        wcs.wcs.crval = [ra % 360, dec]
        # The roll with the row axis reversed on both sides, F R(angle) F for F = diag(1, -1),
        # so a positive roll still turns the x axis from west toward north.
        wcs.wcs.pc = [[cos(angle), sin(angle)], [-sin(angle), cos(angle)]]
    wcs.wcs.set()
    return wcs


def sky_output_geometry(
    center: tuple[float, float],
    size: tuple[int, int],
    scale_arcsec: float,
    rotation_deg: float,
    crop: Region,
    *,
    projection: SkyProjection,
    panini_distance: float = 1.0,
    shift: tuple[float, float] = (0.0, 0.0),
) -> "PanelGeometry":
    """The output grid as a geometry, including projections that FITS cannot describe."""
    wcs = sky_output_wcs(
        center, size, scale_arcsec, rotation_deg, crop, projection=projection, shift=shift
    )
    panini = PaniniPlane(panini_distance) if projection == "PANINI" else None
    return PanelGeometry(wcs, ICRS(), panini)


def _cylindrical_pole(
    ra_deg: float, dec_deg: float, roll: float
) -> tuple[tuple[float, float], float]:
    """Celestial position of the native pole and native longitude of the celestial pole.

    The native frame has the grid center at native (0, 0). With no roll, native north at the
    center points to celestial north. Placing the reference point at the native pole keeps the
    rotation well defined for every center and roll; with the reference point at the center,
    LONPOLE has no solution near the equator at a roll of 90 degrees.
    """
    ra, dec = radians(ra_deg), radians(dec_deg)
    center = np.array([cos(dec) * cos(ra), cos(dec) * sin(ra), sin(dec)])
    east = np.array([-sin(ra), cos(ra), 0.0])
    north = np.cross(center, east)
    native_y = cos(roll) * east - sin(roll) * north
    native_pole = np.cross(center, native_y)
    pole_dec = degrees(asin(min(1.0, max(-1.0, float(native_pole[2])))))
    if abs(float(native_pole[2])) > 1 - 1e-15:
        # The native and celestial poles coincide, so only their difference in longitude counts.
        lonpole = 180.0 - ra_deg if native_pole[2] > 0 else ra_deg
        return (0.0, 90.0 if native_pole[2] > 0 else -90.0), lonpole % 360
    pole_ra = degrees(atan2(float(native_pole[1]), float(native_pole[0]))) % 360
    lonpole = degrees(atan2(float(native_y[2]), float(center[2])))
    return (pole_ra, pole_dec), lonpole


def tan_output_wcs(
    center: tuple[float, float],
    size: tuple[int, int],
    scale_arcsec: float,
    rotation_deg: float,
    crop: Region,
) -> WCS:
    return sky_output_wcs(center, size, scale_arcsec, rotation_deg, crop, projection="TAN")


@dataclass(frozen=True, slots=True)
class PanelGeometry:
    """Pixel and sky positions of a panel or output grid.

    With a Panini plane, the WCS is the CAR grid of the same native frame, and the plane
    positions are mapped to and from its native longitude and latitude in NumPy.
    """

    wcs: WCS
    frame: BaseCoordinateFrame
    panini: PaniniPlane | None = None

    @property
    def has_fits_wcs(self) -> bool:
        """Whether the WCS describes the pixel grid itself, as a FITS header can."""
        return self.panini is None

    def _panini_to_car(
        self, x: NDArray[np.float64], y: NDArray[np.float64], *, inverse: bool = False
    ) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
        """Move pixel positions between the Panini plane and the CAR grid of the frame."""
        assert self.panini is not None
        origin = self.wcs.wcs.crpix - 1
        step = np.radians(self.wcs.wcs.cdelt)
        u = (np.asarray(x, np.float64) - origin[0]) * step[0]
        v = (np.asarray(y, np.float64) - origin[1]) * step[1]
        u, v, _ = self.panini.forward(u, v) if inverse else self.panini.inverse(u, v)
        return u / step[0] + origin[0], v / step[1] + origin[1]

    @property
    def _plain_zea(self) -> bool:
        return bool(
            self.wcs.wcs.ctype[self.wcs.wcs.lng][5:] == "ZEA" and not self.wcs.has_distortion
        )

    @property
    def _unbounded_plane(self) -> bool:
        """Whether every plane position maps to the sky (TAN), as for panel WCS."""
        return bool(self.wcs.wcs.ctype[self.wcs.wcs.lng][5:] not in SKY_PROJECTIONS[1:])

    def forward(self, x: NDArray[np.float64], y: NDArray[np.float64]) -> SkyCoord:
        with WCS_LOCK:
            return self._forward(x, y)

    def _forward(self, x: NDArray[np.float64], y: NDArray[np.float64]) -> SkyCoord:
        if self.panini is not None:
            x, y = self._panini_to_car(x, y)
        if self._plain_zea:
            xy = np.stack(np.broadcast_arrays(x, y), axis=-1)
            result = self.wcs.wcs.p2s(xy.reshape(-1, 2), 0)
            usable = (result["stat"] == 0) & (result["theta"] > _ZEA_MIN_NATIVE_LATITUDE)
            result["world"][~usable] = np.nan
            world = result["world"].T.reshape((2, *xy.shape[:-1]))
        else:
            world = self.wcs.all_pix2world(x, y, 0)
        return SkyCoord(
            world[self.wcs.wcs.lng], world[self.wcs.wcs.lat], unit="deg", frame=self.frame
        )

    def inverse(self, sky: SkyCoord) -> NDArray[np.float64]:
        """Return pixel coordinates with NaN for failed or singular inversions."""
        with WCS_LOCK:
            return self._inverse(sky)

    def _inverse(self, sky: SkyCoord) -> NDArray[np.float64]:
        pixels = self._inverse_wcs(sky)
        if self.panini is None:
            return pixels
        x, y = self._panini_to_car(pixels[:, 0], pixels[:, 1], inverse=True)
        return np.stack((x, y), axis=-1)

    def _inverse_wcs(self, sky: SkyCoord) -> NDArray[np.float64]:
        sphere = sky.transform_to(self.frame).spherical
        world = np.empty((sky.size, 2), dtype=np.float64)
        world[:, self.wcs.wcs.lng] = sphere.lon.deg
        world[:, self.wcs.wcs.lat] = sphere.lat.deg
        if self._plain_zea:
            result = self.wcs.wcs.s2p(world, 0)
            usable = (result["stat"] == 0) & (result["theta"] > _ZEA_MIN_NATIVE_LATITUDE)
            pixels = result["pixcrd"]
            pixels[~usable] = np.nan
            return cast(NDArray[np.float64], pixels)
        pixels = cast(NDArray[np.float64], self.wcs.wcs_world2pix(world, 0))
        if not self.wcs.has_distortion:
            return pixels
        # SIP and lookup-table iteration need a finite seed from the core projection.
        # An entirely unprojectable batch would otherwise enter an all-NaN reduction.
        usable = np.isfinite(pixels).all(axis=1)
        if usable.all():
            return self._inverse_distortion(world)
        pixels[~usable] = np.nan
        if usable.any():
            pixels[usable] = self._inverse_distortion(world[usable])
        return pixels

    def _inverse_distortion(self, world: NDArray[np.float64]) -> NDArray[np.float64]:
        try:
            pixels = self.wcs.all_world2pix(world, 0, tolerance=_INVERSE_TOLERANCE)
        except NoConvergence as error:
            pixels = error.best_solution
            if error.divergent is not None:
                pixels[error.divergent] = np.nan
            if error.slow_conv is not None:
                pixels[error.slow_conv] = np.nan
        return cast(NDArray[np.float64], pixels)


def read_panel_geometry(header: fits.Header, width: int, height: int) -> PanelGeometry:
    keywords = ("CTYPE1", "CTYPE2", "CRPIX1", "CRPIX2", "CRVAL1", "CRVAL2")
    has_scale = ("CDELT1" in header and "CDELT2" in header) or any(
        f"CD{i}_{j}" in header for i in (1, 2) for j in (1, 2)
    )
    if not has_scale or not all(key in header for key in keywords):
        raise ValueError("Expected an existing celestial WCS with explicit pointing and scale.")

    wcs = WCS(header)
    if wcs.pixel_n_dim != 2 or wcs.world_n_dim != 2 or not wcs.is_celestial:
        raise ValueError("Expected a two-dimensional celestial WCS.")
    geometry = PanelGeometry(wcs, wcs_to_celestial_frame(wcs))
    points = np.array([[(width - 1) / 2, (height - 1) / 2]], dtype=np.float64)
    if geometry._plain_zea:
        # A crop can contain valid pixels even when its center is outside the disk.
        inside = np.clip(wcs.wcs.crpix - 1, (0, 0), (width - 1, height - 1))
        points = np.vstack((points, inside))
    sky = geometry.forward(*points.T)
    matches = np.isclose(geometry.inverse(sky), points, rtol=0, atol=ROUND_TRIP_TOLERANCE)
    if not matches.all(axis=1).any():
        if geometry._plain_zea:
            raise ValueError("The ZEA WCS does not round-trip at an in-frame reference position.")
        raise ValueError("The celestial WCS does not round-trip at the panel center.")
    return geometry


@dataclass(frozen=True, slots=True)
class TileSky:
    x: NDArray[np.float64]
    y: NDArray[np.float64]
    sky: SkyCoord
    geometry: PanelGeometry

    @classmethod
    def from_output(
        cls, output: PanelGeometry, region: Region, scale: tuple[float, float] = (1.0, 1.0)
    ) -> Self:
        return cls.from_pixels(output, *raster_pixels(region, scale))

    @classmethod
    def from_pixels(
        cls, output: PanelGeometry, x: NDArray[np.float64], y: NDArray[np.float64]
    ) -> Self:
        return cls(x, y, output.forward(x, y), output)

    def in_panel(
        self, geometry: "SkyGeometry", shift: tuple[float, float] = (0.0, 0.0)
    ) -> tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.bool_]]:
        dx, dy = shift
        sky = self.sky if shift == (0.0, 0.0) else self.geometry.forward(self.x - dx, self.y - dy)
        source_x, source_y = geometry.inverse(sky).T
        sky_back = geometry.forward(source_x, source_y)
        check_x, check_y = self.geometry.inverse(sky_back).T
        usable = (
            np.isfinite(source_x)
            & np.isfinite(source_y)
            & (np.abs(check_x + dx - self.x) <= ROUND_TRIP_TOLERANCE)
            & (np.abs(check_y + dy - self.y) <= ROUND_TRIP_TOLERANCE)
        )
        if shift != (0.0, 0.0) and not self.geometry._unbounded_plane:
            # A fitted sample shift must not fill invalid output coordinates.
            usable &= np.isfinite(self.sky.spherical.lat.deg)
        return source_x, source_y, usable
