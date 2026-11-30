"""Shared synthetic geometry for warp, node grid and GPU compositor checks."""

from __future__ import annotations

from astropy.io import fits
from astropy.wcs import WCS
from astropy.wcs.utils import wcs_to_celestial_frame

from astromosaic.core import Region
from astromosaic.geometry import PanelGeometry, SkyProjection, sky_output_wcs

WIDTH, HEIGHT = 6000, 4000


def _geometry(wcs: WCS) -> PanelGeometry:
    return PanelGeometry(wcs, wcs_to_celestial_frame(wcs))


def _wide_sip_panel() -> PanelGeometry:
    """A rotated 50 x 34 degree TAN-SIP field with strong third-order distortion."""
    scale = 30 / 3600
    header = fits.Header()
    header.update(
        CTYPE1="RA---TAN-SIP",
        CTYPE2="DEC--TAN-SIP",
        CRPIX1=3001.2,
        CRPIX2=2000.7,
        CRVAL1=271.3,
        CRVAL2=-24.6,
        CD1_1=-scale * 0.94,
        CD1_2=-scale * 0.34,
        CD2_1=scale * 0.34,
        CD2_2=-scale * 0.94,
        A_ORDER=3,
        B_ORDER=3,
        A_2_0=2e-6,
        A_1_1=-1.5e-6,
        A_3_0=-2.2e-9,
        A_1_2=-2.0e-9,
        B_0_2=1.8e-6,
        B_1_1=1.2e-6,
        B_0_3=-2.1e-9,
        B_2_1=-2.3e-9,
    )
    return _geometry(WCS(header))


def _output(
    panel: PanelGeometry, projection: SkyProjection, size: tuple[int, int]
) -> PanelGeometry:
    center = panel.wcs.pixel_to_world_values((WIDTH - 1) / 2, (HEIGHT - 1) / 2)
    wcs = sky_output_wcs(
        (float(center[0]), float(center[1])),
        size,
        30.0,
        17.0,
        Region(0, 0, *size),
        projection=projection,
    )
    return _geometry(wcs)
