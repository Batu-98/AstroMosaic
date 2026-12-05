"""Star-shaped and wide peaks of a mask thumbnail, measured on the source pixels."""

import numpy as np
import pytest
from astropy.io.fits import Header

from astromosaic.core import PanelDescriptor, Region, SourceFingerprint, Tile
from astromosaic.core.job import JobContext, MosaicCancelled
from astromosaic.pipeline.peak_shape import glint_peaks, wide_peaks

_WIDTH, _HEIGHT = 1920, 1250  # a 384 x 250 mask grid of 5-pixel cells
_COLUMNS, _ROWS = 384, 250


class _ArraySource:
    def __init__(self, pixels: np.ndarray) -> None:
        self.pixels = pixels.astype(np.float32)
        self.descriptor = PanelDescriptor(
            fingerprint=SourceFingerprint(1, 1),
            width=pixels.shape[1],
            height=pixels.shape[0],
            channel_layout="mono",
            filter_name=None,
            unit=None,
            bitpix=-32,
            bscale=1.0,
            bzero=0.0,
            wcs_provenance=None,
            blank=None,
            mask_provenance=(),
        )
        self.header = Header()
        self.sky_mask_fingerprint = None
        self.photo_metadata = None

    def tile_bytes(self, region: Region) -> int:
        return region.width * region.height * 5

    def read_tile(self, region: Region, *, halo: int = 0) -> Tile:
        actual = region.with_halo(self.descriptor.width, self.descriptor.height, halo)
        rows, columns = actual.slices
        pixels = self.pixels[rows, columns].copy()
        return Tile(actual, pixels, np.ones(pixels.shape, dtype=np.bool_))


def _add_spots(
    image: np.ndarray,
    rng: np.random.Generator,
    count: int,
    sigma: float,
    area: tuple[int, int, int, int],
) -> np.ndarray:
    """Gaussian spots inside ``area`` (x0, y0, x1, y1); returns their mask-grid cells."""
    x0, y0, x1, y1 = area
    x = rng.uniform(x0 + 12, x1 - 12, count)
    y = rng.uniform(y0 + 12, y1 - 12, count)
    flux = rng.uniform(3000, 12000, count)
    yy, xx = np.mgrid[-12:13, -12:13]
    for sx, sy, f in zip(x, y, flux, strict=True):
        cx, cy = int(sx), int(sy)
        spot = np.exp(-((xx + cx - sx) ** 2 + (yy + cy - sy) ** 2) / (2 * sigma**2))
        image[cy - 12 : cy + 13, cx - 12 : cx + 13] += f / (2 * np.pi * sigma**2) * spot
    cells = np.zeros((_ROWS, _COLUMNS), dtype=np.bool_)
    cells[(y * _ROWS / _HEIGHT).astype(int), (x * _COLUMNS / _WIDTH).astype(int)] = True
    return cells


def _scene() -> tuple[_ArraySource, np.ndarray, np.ndarray]:
    rng = np.random.default_rng(4242)
    image = 1000 + rng.normal(0, 6, (_HEIGHT, _WIDTH))
    stars = _add_spots(image, rng, 1500, 1.2, (0, 0, _WIDTH, 700))
    glints = _add_spots(image, rng, 500, 3.5, (0, 750, 900, _HEIGHT))
    return _ArraySource(image), stars, glints


def test_wide_peaks_are_the_glints_and_not_the_stars() -> None:
    source, stars, glints = _scene()
    wide = wide_peaks(source, stars | glints, 64 * 1024**2, JobContext())
    assert wide.shape == stars.shape
    assert np.mean(wide[glints]) > 0.9
    assert np.mean(wide[stars]) < 0.1  # a few stars blend with a neighbor
    assert not np.any(wide & ~(stars | glints))


def test_coarse_cells_give_no_wide_peaks() -> None:
    source = _ArraySource(np.full((500, 768), 1000.0))  # two pixels per cell
    peaks = np.zeros((250, 384), dtype=np.bool_)
    peaks[::7, ::5] = True
    assert not wide_peaks(source, peaks, 64 * 1024**2, JobContext()).any()


def test_wide_peaks_can_be_cancelled() -> None:
    source, stars, glints = _scene()
    with pytest.raises(MosaicCancelled):
        wide_peaks(source, stars | glints, 64 * 1024**2, JobContext(lambda: True))


def test_a_lone_wide_peak_among_stars_is_not_a_glint() -> None:
    # Lit foliage leaves a cluster of glints; a single wide peak in the sky, such as a
    # sky patch between dark branches, must not empty a sparse star window.
    rng = np.random.default_rng(5)
    image = 1000 + rng.normal(0, 6, (_HEIGHT, _WIDTH))
    stars = _add_spots(image, rng, 1500, 1.2, (0, 0, _WIDTH, _HEIGHT))
    lone = _add_spots(image, rng, 1, 3.5, (900, 600, 940, 640))
    wide = wide_peaks(_ArraySource(image), stars | lone, 64 * 1024**2, JobContext())
    assert not wide[lone].any()


def test_glint_peaks_say_whether_glints_could_be_looked_for() -> None:
    source, stars, glints = _scene()
    found, checked = glint_peaks(source, stars | glints, 64 * 1024**2, JobContext())
    assert checked and found.any()
    # Too few measurable peaks to know the typical star: no glints, and the caller is told.
    few = np.zeros(stars.shape, dtype=np.bool_)
    few[np.argwhere(stars)[:5, 0], np.argwhere(stars)[:5, 1]] = True
    none, checked = glint_peaks(source, few, 64 * 1024**2, JobContext())
    assert not checked and not none.any()
