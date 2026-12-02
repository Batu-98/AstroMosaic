"""Q-052: sky grids store rows top-down like photos; FITS exports keep the bottom-up order."""

import io
from pathlib import Path

import numpy as np
import pytest
from astropy.coordinates import ICRS
from astropy.io import fits
from astropy.wcs import WCS

from astromosaic.core import Region, Tile
from astromosaic.geometry import PanelGeometry, sky_output_wcs
from astromosaic.io.fits_export import flip_rows_header, open_fits_mosaic
from astromosaic.io.raster import RasterMosaicWriter
from astromosaic.pipeline.mosaic import RenderSpec
from astromosaic.storage.project import MosaicProject, load_project, save_project

_PROJECTIONS = ("TAN", "ZEA", "STG", "CAR", "CEA", "MER")


def _sky(geometry: PanelGeometry, x: float, y: float) -> tuple[float, float]:
    sky = geometry.forward(np.array([x]), np.array([y])).icrs
    return float(sky.ra.deg[0]), float(sky.dec.deg[0])


@pytest.mark.parametrize("projection", (*_PROJECTIONS, "PANINI"))
def test_row_zero_is_north_and_east_is_left(projection: str) -> None:
    spec = RenderSpec((40.0, 20.0), (101, 81), 360.0, 0.0, projection=projection)  # type: ignore[arg-type]
    geometry = spec.output_geometry()
    top, bottom = _sky(geometry, 50, 0), _sky(geometry, 50, 80)
    left, right = _sky(geometry, 0, 40), _sky(geometry, 100, 40)
    assert top[1] > 20.0 > bottom[1]
    assert left[0] > 40.0 > right[0]


@pytest.mark.parametrize("projection", _PROJECTIONS)
def test_a_positive_roll_turns_the_x_axis_toward_north(projection: str) -> None:
    for roll in (30.0, -30.0):
        spec = RenderSpec((40.0, 20.0), (101, 81), 360.0, roll, projection=projection)  # type: ignore[arg-type]
        geometry = spec.output_geometry()
        start, end = _sky(geometry, 40, 40), _sky(geometry, 60, 40)
        assert np.sign(end[1] - start[1]) == np.sign(roll)
        # Columns still run from east to west.
        assert end[0] < start[0]


@pytest.mark.parametrize("projection", _PROJECTIONS)
def test_flipped_header_describes_the_reversed_rows(projection: str) -> None:
    size, crop = (90, 70), Region(5, 8, 60, 40)
    wcs = sky_output_wcs((40.0, 20.0), size, 300.0, 25.0, crop, projection=projection)  # type: ignore[arg-type]
    flipped = WCS(flip_rows_header(wcs.to_header(), crop.height))
    assert flipped.wcs.cdelt[1] > 0 or flipped.wcs.cd[1, 1] != 0
    x = np.array([0.0, 17.0, 59.0, 30.5])
    y = np.array([0.0, 3.0, 39.0, 20.25])
    original = PanelGeometry(wcs, ICRS()).forward(x, y)
    reversed_rows = PanelGeometry(flipped, ICRS()).forward(x, crop.height - 1 - y)
    assert original.separation(reversed_rows).arcsec.max() < 1e-6


def test_bottom_up_writer_reverses_full_and_partial_rows() -> None:
    width, height = 6, 5
    stream = io.BytesIO(bytes(width * height))
    writer = RasterMosaicWriter(stream, width, 0, None, "u1", bottom_up_height=height)
    image = np.arange(width * height, dtype=np.uint8).reshape(height, width)
    writer._write_rectangle(
        0, Region(0, 0, width, 2), memoryview(np.ascontiguousarray(image[:2])).cast("B"), width
    )
    writer._write_rectangle(
        0, Region(2, 2, 3, 3), memoryview(np.ascontiguousarray(image[2:, 2:5])).cast("B"), 3
    )
    stored = np.frombuffer(stream.getvalue(), np.uint8).reshape(height, width)[::-1]
    assert (stored[:2] == image[:2]).all()
    assert (stored[2:, 2:5] == image[2:, 2:5]).all()
    assert (stored[2:, :2] == 0).all() and (stored[2:, 5:] == 0).all()


def test_fits_export_is_north_up_in_fits_order(tmp_path: Path) -> None:
    width, height = 8, 6
    wcs = sky_output_wcs(
        (40.0, 20.0), (width, height), 360.0, 10.0, Region(0, 0, width, height), projection="TAN"
    )
    pixels = np.arange(width * height, dtype=np.float32).reshape(height, width)
    path = tmp_path / "north.fits"
    with open_fits_mosaic(path, width, height, wcs.to_header(), 1 << 30) as writer:
        writer.write(Tile(Region(0, 0, width, 3), pixels[:3], np.ones((3, width), bool)))
        writer.write(Tile(Region(0, 3, width, 3), pixels[3:], np.ones((3, width), bool)))
    with fits.open(path) as hdus:
        data = np.asarray(hdus[0].data)
        coverage = np.asarray(hdus["COVERAGE"].data)
        stored = WCS(hdus[0].header)
    assert (data[::-1] == pixels).all() and coverage.all()
    # FITS row 0 is the south edge, and the header keeps the familiar positive CDELT2.
    assert stored.wcs.cdelt[1] > 0
    grid = PanelGeometry(wcs, ICRS()).forward(np.array([3.0]), np.array([0.0]))
    fits_row = PanelGeometry(stored, ICRS()).forward(np.array([3.0]), np.array([height - 1.0]))
    assert grid.separation(fits_row).arcsec.max() < 1e-6


def test_older_manifest_crops_keep_their_sky(tmp_path: Path) -> None:
    crop = Region(10, 20, 100, 50)
    project = MosaicProject(render=RenderSpec((10.0, 0.0), (300, 200), 90.0, 0.0, crop))
    path = tmp_path / "crop.astromosaic"
    save_project(path, project)
    data = path.read_text(encoding="utf-8")
    assert '"version": 13' in data
    assert load_project(path) == project
    path.write_text(data.replace('"version": 13', '"version": 12'), encoding="utf-8")
    assert load_project(path).render.crop == Region(10, 200 - 20 - 50, 100, 50)
