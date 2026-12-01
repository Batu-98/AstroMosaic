"""Check the GPU viewer scene that photo previews prepare (R4a)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from mosaic_reference import CENTER, SCALE_ARCSEC, write_reference_panels
from photo_reference import write_photo_panels

from astromosaic.io.decode_cache import CACHE_ENV
from astromosaic.pipeline.mosaic import PreviewFrame, RenderSpec, preview_mosaic

SPEC = RenderSpec(CENTER, (1500, 900), SCALE_ARCSEC)


def test_photo_preview_prepares_panels_on_the_overview_raster(tmp_path: Path) -> None:
    paths = write_photo_panels(tmp_path, SPEC)
    preview = preview_mosaic(paths, SPEC, allow_visual=True, gpu_scene=True)
    scene = preview.gpu_scene
    assert preview.visual_only and scene is not None
    tile = preview.tile
    assert scene.raster_size == (tile.region.width, tile.region.height)
    assert scene.output_size == SPEC.size and len(scene.panels) == 2
    for panel in scene.panels:
        # About three output pixels per raster pixel selects the 2x pyramid level.
        assert panel.factor == 2 and panel.source_size == (900, 640)
        assert panel.pixels.shape == (320, 450, 3) and panel.valid.all()
        region = panel.grid.region
        assert 0 < region.width < scene.raster_size[0]
    assert scene.nbytes > 0
    assert preview_mosaic(paths, SPEC, allow_visual=True).gpu_scene is None


def test_linear_previews_read_cached_levels_and_get_a_scene(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    science = write_reference_panels(tmp_path)
    spec = RenderSpec(CENTER, (12, 10), SCALE_ARCSEC)
    preview = preview_mosaic(
        science, spec, assume_surface_brightness=True, allow_visual=True, gpu_scene=True
    )
    scene = preview.gpu_scene
    assert not preview.visual_only and scene is not None
    assert {panel.pixels.ndim for panel in scene.panels} == {2}
    # Level 0 of a linear panel keeps the FITS samples and the bad-pixel mask.
    first = scene.panels[0]
    assert first.factor == 1 and not first.valid.all()
    assert np.isnan(first.pixels[~first.valid]).all()
    # The scientific CLI preview and previews without the cache keep the CPU display.
    assert preview_mosaic(
        science, spec, assume_surface_brightness=True, gpu_scene=True
    ).gpu_scene is None
    monkeypatch.setenv(CACHE_ENV, "off")
    photo = write_photo_panels(tmp_path, SPEC)
    assert preview_mosaic(photo, SPEC, allow_visual=True, gpu_scene=True).gpu_scene is None


def test_scene_reaches_the_first_proxy(tmp_path: Path) -> None:
    paths = write_photo_panels(tmp_path, SPEC)
    proxies: list[PreviewFrame] = []
    preview = preview_mosaic(
        paths,
        SPEC,
        allow_visual=True,
        gpu_scene=True,
        on_proxy=proxies.append,
        adaptive_edge=1024,
    )
    assert len(proxies) >= 2 and preview.gpu_scene is not None
    # The coarse proxy shows first, then returns with the scene once its grids are built;
    # every later frame shares that scene.
    assert proxies[0].gpu_scene is None
    assert proxies[1].tile is proxies[0].tile
    assert all(proxy.gpu_scene is preview.gpu_scene for proxy in proxies[1:])
    assert max(preview.gpu_scene.raster_size) == 1024
    assert max(proxies[0].tile.region.width, proxies[0].tile.region.height) < 1024
