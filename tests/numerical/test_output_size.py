from contextlib import AbstractContextManager
from pathlib import Path

import pytest
from astropy.io import fits
from astropy.wcs import WCS

from astromosaic.io.fits_export import FitsPhotoWriter, open_fits_mosaic, open_fits_photo
from astromosaic.io.output_format import OutputFormatName, PhotoEncoding, PhotoOptions
from astromosaic.io.output_size import minimum_output_bytes, photo_output_limit, raster_bytes
from astromosaic.io.raster import RasterMosaicWriter
from astromosaic.io.tiff_export import open_tiff_mosaic
from astromosaic.io.xisf_export import open_xisf_mosaic

WIDTH, HEIGHT = 700, 500
SUFFIX = {"TIFF": ".tif", "FITS": ".fits", "XISF": ".xisf"}


def _open(
    name: OutputFormatName, path: Path, channels: int, limit: int, layers: bool,
    photo: PhotoEncoding | None,
) -> AbstractContextManager[RasterMosaicWriter | FitsPhotoWriter]:
    wcs = WCS(naxis=2)
    wcs.wcs.ctype = ["RA---TAN", "DEC--TAN"]
    header = wcs.to_header()
    if name == "FITS" and photo is not None:
        return open_fits_photo(path, WIDTH, HEIGHT, header, limit, photo, layers=layers)
    if name == "FITS":
        return open_fits_mosaic(
            path, WIDTH, HEIGHT, header, limit, channels=channels, layers=layers
        )
    if name == "XISF":
        return open_xisf_mosaic(path, WIDTH, HEIGHT, channels, header, limit, layers=layers)
    return open_tiff_mosaic(
        path, WIDTH, HEIGHT, channels, header, limit, layers=layers, photo=photo
    )


@pytest.mark.parametrize(
    ("name", "channels", "layers", "photo"),
    [
        ("TIFF", 1, False, None),
        ("TIFF", 3, True, None),
        ("TIFF", 3, False, PhotoOptions()),
        ("TIFF", 3, False, PhotoOptions(8, False)),
        ("TIFF", 3, False, PhotoOptions(32)),
        ("FITS", 3, False, PhotoOptions()),
        ("FITS", 3, True, PhotoOptions(16)),
        ("FITS", 3, True, None),
        ("FITS", 1, False, None),
        ("FITS", 1, True, None),
        ("XISF", 1, True, None),
        ("XISF", 3, False, None),
    ],
)
def test_the_minimum_is_just_below_the_written_file(
    tmp_path: Path, name: OutputFormatName, channels: int, layers: bool,
    photo: PhotoOptions | None,
) -> None:
    path = tmp_path / f"mosaic{SUFFIX[name]}"
    encoding = photo.resolve(name) if photo is not None else None
    least = minimum_output_bytes(name, WIDTH, HEIGHT, channels, layers=layers, photo=encoding)
    with (
        pytest.raises(ValueError, match="output byte limit"),
        _open(name, path, channels, least - 1, layers, encoding),
    ):
        pass
    assert not path.exists()
    # The writer accepts a limit that leaves room for headers and padding.
    with _open(name, path, channels, least + 64 * 1024, layers, encoding):
        pass
    assert least < path.stat().st_size <= least + 64 * 1024


def test_only_a_fits_photo_has_layer_rasters() -> None:
    tiff = PhotoOptions().resolve("TIFF")
    with pytest.raises(ValueError):
        minimum_output_bytes("XISF", 10, 10, 3, photo=tiff)
    with pytest.raises(ValueError):
        minimum_output_bytes("TIFF", 10, 10, 3, photo=tiff, layers=True)


def test_a_compressed_photo_has_an_estimate_but_no_minimum() -> None:
    png = PhotoOptions().resolve("PNG")
    assert minimum_output_bytes("PNG", 10, 10, 3, photo=png) == 0
    assert raster_bytes("PNG", 10, 10, 3, photo=png) == 800


@pytest.mark.parametrize(
    ("options", "name", "layers"),
    [
        (PhotoOptions(8), "TIFF", False),
        (PhotoOptions(), "TIFF", False),
        (PhotoOptions(32), "TIFF", False),
        (PhotoOptions(16, False), "TIFF", False),
        (PhotoOptions(), "FITS", True),
        (PhotoOptions(16), "FITS", False),
    ],
)
def test_the_limit_accepts_the_same_grids_in_every_encoding(
    options: PhotoOptions, name: OutputFormatName, layers: bool
) -> None:
    default = PhotoOptions().resolve("TIFF")
    limit = minimum_output_bytes("TIFF", 1000, 700, 3, photo=default)
    encoding = options.resolve(name)
    needed = minimum_output_bytes(name, 1000, 700, 3, photo=encoding, layers=layers)
    assert needed <= photo_output_limit(limit, encoding, layers=layers) <= max(limit, needed)


def test_the_light_of_halpha_counts_toward_the_size(tmp_path: Path) -> None:
    encoding = PhotoOptions(16).resolve("FITS")
    path = tmp_path / "photo.fits"
    least = minimum_output_bytes("FITS", WIDTH, HEIGHT, 3, halpha=True, photo=encoding)
    plain = minimum_output_bytes("FITS", WIDTH, HEIGHT, 3, photo=encoding)
    assert least == plain + 4 * WIDTH * HEIGHT
    with (
        pytest.raises(ValueError, match="output byte limit"),
        open_fits_photo(path, WIDTH, HEIGHT, fits.Header(), least - 1, encoding, halpha=True),
    ):
        pass
    with open_fits_photo(
        path, WIDTH, HEIGHT, fits.Header(), least + 64 * 1024, encoding, halpha=True
    ):
        pass
    assert least < path.stat().st_size <= least + 64 * 1024
    limit = photo_output_limit(1000, encoding, halpha=True)
    assert limit == 1000 * least // (8 * WIDTH * HEIGHT) > photo_output_limit(1000, encoding)
