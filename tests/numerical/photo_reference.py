"""Overlapping sRGB TIFF panels for the GPU scene checks."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import tifffile

import astromosaic.io
from astromosaic.pipeline.mosaic import RenderSpec

SRGB_ICC = (Path(astromosaic.io.__file__).parent / "sRGB2014.icc").read_bytes()
PANEL_SIZE = (900, 640)


def write_photo_panels(folder: Path, spec: RenderSpec) -> list[Path]:
    """Two smooth sRGB panels, offset and rotated, that overlap near the grid center."""
    paths = []
    width, height = PANEL_SIZE
    row, col = np.indices((height, width), dtype=np.float64)
    for index, (dx, dy, angle) in enumerate(((-260.0, -40.0, 4.0), (230.0, 50.0, -3.0))):
        header = spec.output_wcs().to_header()
        header["CRPIX1"] = width / 2 + 0.5 - dx
        header["CRPIX2"] = height / 2 + 0.5 - dy
        cos, sin = np.cos(np.radians(angle)), np.sin(np.radians(angle))
        scale = spec.scale_arcsec / 3600
        header["PC1_1"], header["PC1_2"] = cos, -sin
        header["PC2_1"], header["PC2_2"] = sin, cos
        header["CDELT1"], header["CDELT2"] = -scale, scale
        header["FILTER"] = "RGB"
        planes = [
            0.45 + 0.3 * np.sin(col / 53 + k + index) * np.cos(row / 41 - k) for k in range(3)
        ]
        pixels = np.rint(65535 * np.clip(np.stack(planes, axis=-1), 0, 1)).astype(np.uint16)
        path = folder / f"photo-{index + 1}.tiff"
        tifffile.imwrite(
            path,
            pixels,
            photometric="rgb",
            metadata=None,
            iccprofile=SRGB_ICC,
            description="AstroMosaic TIFF 1\n" + header.tostring(sep="\n", padding=False),
        )
        paths.append(path)
    return paths
