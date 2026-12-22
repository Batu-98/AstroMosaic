"""Guided-filter refinement of the sky/ground labels along a ridge or tree line (S3)."""

from pathlib import Path

import numpy as np
import pytest
from astropy.io import fits
from astropy.io.fits import Header
from numpy.typing import NDArray

from astromosaic.core import PanelDescriptor, Region, SourceFingerprint, Tile
from astromosaic.core.job import JobContext, MosaicCancelled
from astromosaic.core.masks import FOREGROUND, MASK_EDGE, SKY, SourceMask, bounded_grid
from astromosaic.io import PanelSource, open_panel
from astromosaic.io.tiff_metadata import TiffPhotoMetadata
from astromosaic.pipeline.edge_refine import (
    EdgeRefiner,
    guided_labels,
    refine_labels,
    refinement_halo,
    shared_refiners,
)

HEIGHT, WIDTH, CELL = 400, 600, 19
BAND, RADIUS = 2 * CELL, CELL


def _image(ground: NDArray[np.bool_], seed: int = 0) -> NDArray[np.float32]:
    rng = np.random.default_rng(seed)
    return np.asarray(np.where(ground, 30.0, 100.0) + rng.normal(0, 2.0, ground.shape), np.float32)


def _coarse(ground: NDArray[np.bool_]) -> NDArray[np.uint8]:
    """Labels from the cell centers of a CELL-pixel grid, like the editor's saved mask."""
    rows = np.minimum((np.arange(HEIGHT) // CELL) * CELL + CELL // 2, HEIGHT - 1)
    columns = np.minimum((np.arange(WIDTH) // CELL) * CELL + CELL // 2, WIDTH - 1)
    cells = ground[rows[:, None], columns[None, :]]
    return np.where(cells, FOREGROUND, SKY).astype(np.uint8)


def _ridge() -> NDArray[np.bool_]:
    y, x = np.mgrid[0:HEIGHT, 0:WIDTH]
    return np.asarray(y >= 200 + 30 * np.sin(x / 40.0))


def _eps(image: NDArray[np.float32]) -> float:
    return float(1e-3 * np.var(image))


def _first_ground(labels: NDArray[np.uint8]) -> NDArray[np.int64]:
    return np.argmax(labels == FOREGROUND, axis=0).astype(np.int64)


def test_refined_ridge_is_within_two_pixels_of_a_known_ridge() -> None:
    truth = _ridge()
    image = _image(truth)
    coarse = _coarse(truth)
    refined = refine_labels(image, coarse, BAND, RADIUS, _eps(image))
    wanted = _first_ground(np.where(truth, FOREGROUND, SKY).astype(np.uint8))
    before = np.abs(_first_ground(coarse) - wanted)
    after = np.abs(_first_ground(refined) - wanted)
    assert before.max() > 6  # the coarse grid is visibly off
    assert np.mean(after <= 2) >= 0.95


def test_labels_outside_the_band_are_unchanged() -> None:
    truth = _ridge()
    image = _image(truth)
    coarse = _coarse(truth)
    refined = refine_labels(image, coarse, BAND, RADIUS, _eps(image))
    rows = np.arange(HEIGHT)[:, None]
    edge = _first_ground(coarse)[None, :]
    far = np.abs(rows - edge) > BAND + 1
    assert np.array_equal(refined[far], coarse[far])


def test_columns_without_a_boundary_are_unchanged() -> None:
    truth = _ridge()
    truth[:, 304:342] = True  # a trunk of two cells that reaches the top: no sky in its columns
    image = _image(truth)
    coarse = _coarse(truth)
    refined = refine_labels(image, coarse, BAND, RADIUS, _eps(image))
    assert np.array_equal(refined[:, 304:342], coarse[:, 304:342])
    assert not (coarse[:, 304:342] == SKY).any()


def test_result_is_independent_of_tiling() -> None:
    truth = _ridge()
    image = _image(truth)
    coarse = _coarse(truth)
    eps = _eps(image)
    whole = refine_labels(image, coarse, BAND, RADIUS, eps)
    halo = refinement_halo(BAND, RADIUS)
    tiled = np.zeros_like(whole)
    for top in range(0, HEIGHT, 150):
        for left in range(0, WIDTH, 200):
            y0, y1 = max(0, top - halo), min(HEIGHT, top + 150 + halo)
            x0, x1 = max(0, left - halo), min(WIDTH, left + 200 + halo)
            part = refine_labels(image[y0:y1, x0:x1], coarse[y0:y1, x0:x1], BAND, RADIUS, eps)
            tiled[top : top + 150, left : left + 200] = part[
                top - y0 : top - y0 + min(150, HEIGHT - top),
                left - x0 : left - x0 + min(200, WIDTH - left),
            ]
    assert np.mean(whole != tiled) < 1e-5


def test_crown_line_has_less_area_error_after_refinement() -> None:
    y, x = np.mgrid[0:HEIGHT, 0:WIDTH]
    truth = np.asarray(y >= 250 + 22 * np.sin(x / 9.0) + 8 * np.sin(x / 3.1))  # bumpy tree crowns
    image = _image(truth, seed=3)
    coarse = _coarse(truth)
    refined = refine_labels(image, coarse, BAND, RADIUS, _eps(image))
    wanted = np.where(truth, FOREGROUND, SKY)
    assert np.sum(refined != wanted) < 0.6 * np.sum(coarse != wanted)


def test_all_ground_and_all_sky_tiles_come_back_unchanged() -> None:
    for label in (SKY, FOREGROUND):
        labels = np.full((60, 80), label, dtype=np.uint8)
        image = np.full((60, 80), 50.0, dtype=np.float32)
        assert np.array_equal(refine_labels(image, labels, BAND, RADIUS, 1.0), labels)


class _CountingSource:
    """A panel source that counts its tile reads."""

    def __init__(self, source: PanelSource) -> None:
        self._source = source
        self.reads = 0

    @property
    def descriptor(self) -> PanelDescriptor:
        return self._source.descriptor

    @property
    def header(self) -> Header:
        return self._source.header

    @property
    def sky_mask_fingerprint(self) -> SourceFingerprint | str | None:
        return self._source.sky_mask_fingerprint

    @property
    def photo_metadata(self) -> TiffPhotoMetadata | None:
        return self._source.photo_metadata

    def tile_bytes(self, region: Region) -> int:
        return self._source.tile_bytes(region)

    def read_tile(self, region: Region, *, halo: int = 0) -> Tile:
        self.reads += 1
        return self._source.read_tile(region, halo=halo)


def _panel(tmp_path: Path) -> tuple[Path, SourceMask]:
    path = tmp_path / "ridge.fits"
    truth = _ridge()
    fits.writeto(path, _image(truth))
    columns, rows = bounded_grid((WIDTH, HEIGHT), MASK_EDGE)
    labels = np.full((rows, columns), SKY, dtype=np.uint8)
    labels[rows // 2 :] = FOREGROUND
    return path, SourceMask((WIDTH, HEIGHT), labels.tobytes())


def test_panel_settings_stop_when_the_job_is_cancelled(tmp_path: Path) -> None:
    path, mask = _panel(tmp_path)
    cancelled = JobContext(is_cancelled=lambda: True)
    with open_panel(path) as raw:
        source = _CountingSource(raw)
        with pytest.raises(MosaicCancelled):
            EdgeRefiner.for_panel(source, mask, cancelled)
        assert source.reads == 0
        # Without an explicit context the scope's context stops the strip reads.
        with shared_refiners(cancelled), pytest.raises(MosaicCancelled):
            EdgeRefiner.for_panel(source, mask)
        assert source.reads == 0


def test_shared_scope_measures_a_panel_once_with_identical_settings(tmp_path: Path) -> None:
    path, mask = _panel(tmp_path)
    with open_panel(path) as raw:
        alone = EdgeRefiner.for_panel(raw, mask)
    assert alone is not None
    with shared_refiners():
        with open_panel(path) as raw:
            first = _CountingSource(raw)
            assert EdgeRefiner.for_panel(first, mask) == alone
        with open_panel(path) as raw:
            second = _CountingSource(raw)
            assert EdgeRefiner.for_panel(second, mask) == alone
            # Another mask object, even with equal labels, is measured on its own.
            copy = SourceMask(mask.source_size, bytes(mask.labels))
            assert EdgeRefiner.for_panel(second, copy) == alone
    assert first.reads > 0 and second.reads == first.reads
    # Outside the scope nothing is remembered.
    with open_panel(path) as raw:
        third = _CountingSource(raw)
        assert EdgeRefiner.for_panel(third, mask) == alone
    assert third.reads == first.reads


def _offset_labels(truth: NDArray[np.bool_], rows: int) -> NDArray[np.uint8]:
    """Labels whose ground starts ``rows`` pixels above the true ground."""
    grown = truth.copy()
    grown[:-rows] |= truth[rows:]
    return np.where(grown, FOREGROUND, SKY).astype(np.uint8)


def _refined(image: NDArray[np.float32], labels: NDArray[np.uint8]) -> NDArray[np.uint8]:
    return refine_labels(image, labels, BAND, RADIUS, _eps(image))


@pytest.mark.parametrize("noise", [0.5, 12.0])
def test_a_label_edge_well_above_the_ridge_snaps_to_it(noise: float) -> None:
    truth = _ridge()
    rng = np.random.default_rng(5)
    image = np.asarray(np.where(truth, 30.0, 100.0) + rng.normal(0, noise, truth.shape), np.float32)
    refined = _refined(image, _offset_labels(truth, 28))
    wanted = np.where(truth, FOREGROUND, SKY)
    assert np.sum(refined != wanted) < 3 * WIDTH  # the labels start 28 px off in every column


def test_a_label_edge_beside_a_steep_wall_snaps_to_it() -> None:
    _, x = np.mgrid[0:HEIGHT, 0:WIDTH]
    truth = np.asarray(x >= 300)
    truth[350:] = True
    labels = np.where((x >= 275) | truth, FOREGROUND, SKY).astype(np.uint8)
    refined = _refined(_image(truth), labels)
    rows = slice(60, 250)
    assert np.mean(refined[rows, 275:297] == SKY) > 0.98
    assert np.mean(refined[rows, 303:] == FOREGROUND) > 0.98


def test_a_star_between_the_label_edge_and_the_ridge_is_sky() -> None:
    truth = _ridge()
    image = _image(truth)
    top = int(np.argmax(truth[:, 300]))
    y, x = np.mgrid[0:HEIGHT, 0:WIDTH]
    image += np.asarray(900.0 * np.exp(-((y - top + 16) ** 2 + (x - 300) ** 2) / 8.0), np.float32)
    refined = _refined(image, _offset_labels(truth, 28))
    assert np.mean(refined[top - 24 : top - 8, 292:308] == SKY) > 0.97


def test_ground_brighter_than_the_sky_and_lit_rock_stay_ground() -> None:
    truth = _ridge()
    rng = np.random.default_rng(2)
    noise = rng.normal(0, 2.0, truth.shape)
    labels = _offset_labels(truth, 1)
    lit = np.asarray(np.where(truth, 200.0, 100.0) + noise, np.float32)
    assert np.mean(_refined(lit, labels)[truth] == FOREGROUND) > 0.995
    # A lit rim, brighter than the sky, on ground that is dark below it.
    rim = truth & ~np.roll(truth, 30, axis=0)
    rimmed = np.asarray(np.where(rim, 220.0, np.where(truth, 30.0, 100.0)) + noise, np.float32)
    kept = _refined(rimmed, labels)
    assert np.mean(kept[rim] == FOREGROUND) > 0.9


def test_low_contrast_leaves_the_guided_result() -> None:
    truth = _ridge()
    rng = np.random.default_rng(4)
    image = np.asarray(np.where(truth, 95.0, 100.0) + rng.normal(0, 4.0, truth.shape), np.float32)
    labels = _offset_labels(truth, 28)
    guided = guided_labels(image, labels, BAND, RADIUS, _eps(image))
    assert np.array_equal(_refined(image, labels), guided)
