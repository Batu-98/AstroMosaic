"""Finished native labels and gap fill of a panel, computed once and read from the cache."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from test_horizon_gap import (
    BAND,
    BUDGET,
    HEIGHT,
    RIDGE,
    WIDTH,
    _block_mask,
    _CountingSource,
    _mask,
    _noisy,
    _write,
)

from astromosaic.core import Region, Tile
from astromosaic.core.job import JobContext, MosaicCancelled
from astromosaic.core.masks import FOREGROUND, SKY
from astromosaic.io import PanelSource, SharedReads, open_panel, select_content
from astromosaic.io.decode_cache import DecodeCache
from astromosaic.pipeline.edge_refine import EdgeRefiner
from astromosaic.pipeline.horizon_gap import GapFilledSource, GapModel, fit_gap_model
from astromosaic.pipeline.panel_content import PanelContent, panel_content

PIXELS = ("panel", 1)
REGIONS = (
    Region(0, 0, WIDTH, HEIGHT),
    Region(0, 0, 90, 70),
    Region(130, RIDGE - 40, 200, 90),
    Region(WIDTH - 60, RIDGE - 5, 60, 40),
    Region(0, HEIGHT - 50, WIDTH, 50),
)


class _RecordingSource(_CountingSource):
    def __init__(self, inner: PanelSource) -> None:
        super().__init__(inner)
        self.regions: list[Region] = []

    def read_tile(self, region: Region, *, halo: int = 0) -> Tile:
        self.regions.append(region)
        return super().read_tile(region, halo=halo)


@contextmanager
def _panel(tmp_path: Path) -> Iterator[tuple[_RecordingSource, GapModel, EdgeRefiner]]:
    image = _noisy()
    image[RIDGE:] -= 800.0
    image[RIDGE - 12 : RIDGE + 12, 100:160] = np.nan  # unusable pixels at the boundary
    with open_panel(_write(tmp_path, image), max_tile_bytes=BUDGET) as raw:
        model = fit_gap_model(raw, _mask(), BAND, BUDGET, JobContext())
        refiner = EdgeRefiner.for_panel(raw, _mask(), JobContext())
        assert model is not None and refiner is not None
        yield _RecordingSource(raw), model, refiner


def _content(
    cache: DecodeCache,
    source: PanelSource,
    model: GapModel | None,
    refiner: EdgeRefiner | None,
    band: int = BAND,
    build_bytes: int = BUDGET,
    context: JobContext | None = None,
) -> PanelContent:
    return panel_content(
        cache, source, _mask(), refiner, model, band, PIXELS, build_bytes, context or JobContext()
    )


def _filled(
    source: PanelSource, model: GapModel, refiner: EdgeRefiner, content: PanelContent | None
) -> GapFilledSource:
    if content is None:
        return GapFilledSource(source, _mask(), model, BAND, BUDGET, refiner)
    reads = SharedReads(source, _mask(), refiner, content.labels)
    return GapFilledSource(
        source, _mask(), model, BAND, BUDGET, refiner, reads, fill=content.fill
    )


def _same(a: Tile, b: Tile) -> None:
    assert a.region == b.region
    np.testing.assert_array_equal(a.valid, b.valid)
    np.testing.assert_allclose(a.pixels, b.pixels, rtol=0, atol=1e-3)  # of about 1000


@pytest.mark.parametrize("region", REGIONS)
def test_views_with_finished_content_return_what_they_compute(
    tmp_path: Path, region: Region
) -> None:
    with _panel(tmp_path) as (source, model, refiner):
        content = _content(DecodeCache(tmp_path / "cache"), source, model, refiner)
        assert content.labels is not None and content.fill is not None
        computed = _filled(source, model, refiner, None)
        finished = _filled(source, model, refiner, content)
        assert computed.read_tile(region).valid.any() or region.y > RIDGE
        _same(finished.read_tile(region), computed.read_tile(region))
        _same(finished.plain.read_tile(region), computed.plain.read_tile(region))
        _same(finished.ground.read_tile(region), computed.ground.read_tile(region))
        ground = select_content(
            source, _mask(), FOREGROUND, BUDGET, refiner,
            SharedReads(source, _mask(), refiner, content.labels),
        )
        _same(ground.read_tile(region), computed.ground.read_tile(region))


def test_views_with_finished_content_read_only_the_tile(tmp_path: Path) -> None:
    region = Region(130, RIDGE - 40, 200, 90)
    with _panel(tmp_path) as (source, model, refiner):
        content = _content(DecodeCache(tmp_path / "cache"), source, model, refiner)
        finished = _filled(source, model, refiner, content)
        source.regions.clear()
        for view in (finished, finished.plain, finished.ground):
            view.read_tile(region)
        assert source.regions == [region] * 3
        computed = _filled(source, model, refiner, None)
        assert finished.tile_bytes(region) < computed.tile_bytes(region) / 2


def test_finished_content_is_kept_and_named_after_its_inputs(tmp_path: Path) -> None:
    cache = DecodeCache(tmp_path / "cache")
    with _panel(tmp_path) as (source, model, refiner):
        _content(cache, source, model, refiner)
        names = {path.name for path in cache.root.iterdir()}
        assert len(names) == 2
        source.regions.clear()
        _content(cache, source, model, refiner)
        assert not source.regions and {path.name for path in cache.root.iterdir()} == names
        other = replace(refiner, eps=refiner.eps * 2)
        _content(cache, source, model, other)  # other labels, and the fill beside them
        assert len(set(cache.root.iterdir())) == 4
        _content(cache, source, model, refiner, band=BAND + 1)
        assert len(set(cache.root.iterdir())) == 5


def test_a_panel_without_refinement_or_fill_needs_no_content(tmp_path: Path) -> None:
    cache = DecodeCache(tmp_path / "cache")
    with _panel(tmp_path) as (source, model, refiner):
        nothing = _content(cache, source, None, None)
        assert nothing.labels is None and nothing.fill is None
        only_labels = _content(cache, source, None, refiner)
        assert only_labels.labels is not None and only_labels.fill is None
        only_fill = _content(cache, source, model, None)
        assert only_fill.labels is None and only_fill.fill is not None
        region = REGIONS[2]
        computed = GapFilledSource(source, _mask(), model, BAND, BUDGET)
        finished = GapFilledSource(source, _mask(), model, BAND, BUDGET, fill=only_fill.fill)
        _same(finished.read_tile(region), computed.read_tile(region))


def test_the_strip_size_does_not_change_the_content(tmp_path: Path) -> None:
    with _panel(tmp_path) as (source, model, refiner):
        view = _filled(source, model, refiner, None)
        small = 2 * view.tile_bytes(Region(0, 0, WIDTH, 2 * refiner.halo))
        a = _content(DecodeCache(tmp_path / "a"), source, model, refiner, build_bytes=small)
        b = _content(DecodeCache(tmp_path / "b"), source, model, refiner)
        whole = REGIONS[0]
        assert a.labels is not None and b.labels is not None
        np.testing.assert_array_equal(a.labels(whole), b.labels(whole))
        _same(
            _filled(source, model, refiner, a).read_tile(whole),
            _filled(source, model, refiner, b).read_tile(whole),
        )


def test_a_cancelled_or_damaged_build_leaves_nothing_usable(tmp_path: Path) -> None:
    cache = DecodeCache(tmp_path / "cache")
    with _panel(tmp_path) as (source, model, refiner):
        with pytest.raises(MosaicCancelled):
            _content(cache, source, model, refiner, context=JobContext(lambda: True))
        assert not list(cache.root.iterdir()) if cache.root.exists() else True
        content = _content(cache, source, model, refiner)
        expected = _filled(source, model, refiner, content).read_tile(REGIONS[2])
        del content
        for path in cache.root.rglob("*.npy"):
            path.write_bytes(path.read_bytes()[:200])  # cut off by a full disk
        again = _content(cache, source, model, refiner)
        _same(_filled(source, model, refiner, again).read_tile(REGIONS[2]), expected)


def test_an_unwritable_cache_means_computed_views(tmp_path: Path) -> None:
    (tmp_path / "file").write_text("no folder", encoding="utf-8")
    with _panel(tmp_path) as (source, model, refiner):
        content = _content(DecodeCache(tmp_path / "file"), source, model, refiner)
        assert content.labels is None and content.fill is None


def test_a_mask_without_a_near_boundary_still_reads_right(tmp_path: Path) -> None:
    mask = _block_mask(240, 320, 20)
    with open_panel(_write(tmp_path, _noisy()), max_tile_bytes=BUDGET) as raw:
        model = fit_gap_model(raw, mask, BAND, BUDGET, JobContext())
        assert model is not None
        content = panel_content(
            DecodeCache(tmp_path / "cache"), raw, mask, None, model, BAND, PIXELS, BUDGET,
            JobContext(),
        )
        computed = GapFilledSource(raw, mask, model, BAND, BUDGET)
        finished = GapFilledSource(raw, mask, model, BAND, BUDGET, fill=content.fill)
        for region in REGIONS:
            _same(finished.read_tile(region), computed.read_tile(region))
        assert (computed.read_tile(REGIONS[0]).valid).any() and SKY in mask.labels
