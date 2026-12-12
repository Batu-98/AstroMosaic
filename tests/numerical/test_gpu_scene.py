"""Check the GPU viewer scene that photo previews prepare (R4a)."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import pytest
from composition_scene import scene_project
from mosaic_reference import CENTER, SCALE_ARCSEC, write_reference_panels
from photo_reference import write_photo_panels

from astromosaic.core.job import JobContext
from astromosaic.io.decode_cache import CACHE_ENV
from astromosaic.pipeline.gpu_scene import ALPHA_SIGMA_PX
from astromosaic.pipeline.mosaic import (
    PreviewFrame,
    RenderSpec,
    _gpu_scene,
    _prepare_mosaic,
    _PreparedMosaic,
    preview_mosaic,
)
from astromosaic.storage.project import _verified_ground_inputs, _verified_inputs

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
    # The cache holds no full-resolution level, so a close scene starts at the 2x level;
    # invalid samples stay NaN.
    first = scene.panels[0]
    assert first.factor == 2 and first.finer == ()
    assert np.isnan(first.pixels[~first.valid]).all()
    # The scientific CLI preview and previews without the cache keep the CPU display.
    assert (
        preview_mosaic(science, spec, assume_surface_brightness=True, gpu_scene=True).gpu_scene
        is None
    )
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


# --- the two-layer scene of a Sky + Ground project (S3) ------------------------------------


@contextmanager
def _layer_scene_sets(
    tmp_path: Path,
) -> Iterator[tuple[_PreparedMosaic, _PreparedMosaic]]:
    project = scene_project(tmp_path)
    context = JobContext()
    ground = _verified_ground_inputs(project, context, project.sky_indices())
    assert ground is not None
    with (
        _prepare_mosaic(
            spec=project.render,
            destination=None,
            context=context,
            intent="preview",
            **_verified_inputs(project, context),
        ) as sky,
        _prepare_mosaic(
            spec=sky.spec,
            destination=None,
            context=context,
            intent="preview",
            fixed_grid=True,
            **ground.inputs,
        ) as ground_set,
    ):
        yield sky, ground_set


def _raster(sky: _PreparedMosaic) -> tuple[int, int]:
    return (sky.size[0] // 2, sky.size[1] // 2)


def test_scene_holds_both_layers_with_their_ids(tmp_path: Path) -> None:
    with _layer_scene_sets(tmp_path) as (sky, ground):
        scene = _gpu_scene(sky, _raster(sky), JobContext(), ground=ground)
    assert scene is not None
    assert scene.layers == (0, 0, 0, 1, 1, 1)
    assert scene.alpha_sigma == ALPHA_SIGMA_PX
    assert [p.layer for p in scene.panels] == list(scene.layers)


def test_scene_without_a_ground_set_is_unchanged(tmp_path: Path) -> None:
    with _layer_scene_sets(tmp_path) as (sky, _):
        scene = _gpu_scene(sky, _raster(sky), JobContext())
    assert scene is not None and set(scene.layers) == {0} and len(scene.panels) == 3


def test_scene_bytes_include_ground_panels_and_respect_the_limit(tmp_path: Path) -> None:
    with _layer_scene_sets(tmp_path) as (sky, ground):
        both = _gpu_scene(sky, _raster(sky), JobContext(), ground=ground)
        alone = _gpu_scene(sky, _raster(sky), JobContext())
        assert both is not None and alone is not None and both.nbytes > alone.nbytes
        assert (
            _gpu_scene(sky, _raster(sky), JobContext(), ground=ground, byte_limit=alone.nbytes + 1)
            is None
        )
        assert (
            _gpu_scene(sky, _raster(sky), JobContext(), ground=ground, byte_limit=2 * both.nbytes)
            is not None
        )
