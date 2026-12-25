from contextlib import AbstractContextManager
from pathlib import Path

import pytest
from astropy.wcs import WCS

from astromosaic.io.fits_export import open_fits_mosaic
from astromosaic.io.output_size import OutputFormatName, minimum_output_bytes
from astromosaic.io.raster import RasterMosaicWriter
from astromosaic.io.tiff_export import open_tiff_mosaic
from astromosaic.io.xisf_export import open_xisf_mosaic

WIDTH, HEIGHT = 700, 500
SUFFIX = {"TIFF": ".tif", "FITS": ".fits", "XISF": ".xisf"}


def _open(
    name: OutputFormatName, path: Path, channels: int, limit: int, layers: bool, photo: bool
) -> AbstractContextManager[RasterMosaicWriter]:
    wcs = WCS(naxis=2)
    wcs.wcs.ctype = ["RA---TAN", "DEC--TAN"]
    header = wcs.to_header()
    if name == "FITS":
        return open_fits_mosaic(path, WIDTH, HEIGHT, header, limit, layers=layers)
    if name == "XISF":
        return open_xisf_mosaic(path, WIDTH, HEIGHT, channels, header, limit, layers=layers)
    return open_tiff_mosaic(
        path, WIDTH, HEIGHT, channels, header, limit, layers=layers, photo=photo
    )


@pytest.mark.parametrize(
    ("name", "channels", "layers", "photo"),
    [
        ("TIFF", 1, False, False),
        ("TIFF", 3, True, False),
        ("TIFF", 3, False, True),
        ("FITS", 1, False, False),
        ("FITS", 1, True, False),
        ("XISF", 1, True, False),
        ("XISF", 3, False, False),
    ],
)
def test_the_minimum_is_just_below_the_written_file(
    tmp_path: Path, name: OutputFormatName, channels: int, layers: bool, photo: bool
) -> None:
    path = tmp_path / f"mosaic{SUFFIX[name]}"
    least = minimum_output_bytes(name, WIDTH, HEIGHT, channels, layers=layers, photo=photo)
    with (
        pytest.raises(ValueError, match="output byte limit"),
        _open(name, path, channels, least - 1, layers, photo),
    ):
        pass
    assert not path.exists()
    # The writer accepts a limit that leaves room for headers and padding.
    with _open(name, path, channels, least + 64 * 1024, layers, photo):
        pass
    assert least < path.stat().st_size <= least + 64 * 1024


def test_a_photo_is_a_tiff_without_a_layer_raster() -> None:
    with pytest.raises(ValueError):
        minimum_output_bytes("XISF", 10, 10, 3, photo=True)
    with pytest.raises(ValueError):
        minimum_output_bytes("TIFF", 10, 10, 3, photo=True, layers=True)
