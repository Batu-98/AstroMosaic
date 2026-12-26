"""The composition preview of a Sky + Ground project carries the two-layer GPU scene (S4a)."""

from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from composition_scene import scene_project

from astromosaic.core import Region
from astromosaic.core.job import JobContext
from astromosaic.display import normalize_preview, stretch_rgba
from astromosaic.io import SharedReads
from astromosaic.photometry.photo_settings import PhotoProfile
from astromosaic.pipeline import mosaic
from astromosaic.pipeline.composition import LayerView
from astromosaic.storage.project import Layer, preview_project_layer


def test_composition_preview_carries_a_two_layer_scene(tmp_path: Path) -> None:
    project = scene_project(tmp_path)
    frame = preview_project_layer(project, "composition", JobContext(), gpu_scene=True)
    assert frame.gpu_scene is not None
    assert {panel.layer for panel in frame.gpu_scene.panels} == {0, 1}
    assert frame.tile.valid.any()


def test_ground_layer_preview_keeps_the_cpu_frame(tmp_path: Path) -> None:
    project = scene_project(tmp_path)
    frame = preview_project_layer(project, "ground", JobContext(), gpu_scene=True)
    assert frame.gpu_scene is None and frame.tile.valid.any()


def test_composition_preview_without_the_flag_has_no_scene(tmp_path: Path) -> None:
    frame = preview_project_layer(scene_project(tmp_path), "composition", JobContext())
    assert frame.gpu_scene is None


@pytest.mark.parametrize("raw", [False, True])
@pytest.mark.parametrize("view", ["composite", "sky", "alpha"])
def test_cpu_preview_is_the_picture_prepared_beside_the_scene(
    tmp_path: Path, raw: bool, view: LayerView
) -> None:
    project = scene_project(tmp_path, drift_deg=0.5, raw=raw)
    with_scene, alone = (
        preview_project_layer(
            project, "composition", JobContext(), view=view, adaptive_edge=128, gpu_scene=scene
        )
        for scene in (True, False)
    )
    assert alone.gpu_scene is None
    np.testing.assert_array_equal(alone.tile.valid, with_scene.tile.valid)
    np.testing.assert_array_equal(alone.tile.pixels, with_scene.tile.pixels)
    assert alone.tone_levels == with_scene.tone_levels


@pytest.mark.parametrize("layer", ["composition", "ground"])
def test_cpu_preview_reads_reduced_levels_instead_of_whole_panels(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, layer: Layer
) -> None:
    project = scene_project(tmp_path)
    # The panels are small, so a small picture stands for the overview of a large project.
    monkeypatch.setattr(mosaic, "_PREVIEW_EDGE", 96)
    preview_project_layer(project, layer, JobContext())  # prepares the cache entries
    shared: list[Region] = []
    original = SharedReads.read

    def counted(self: SharedReads, region: Region, **options: Any) -> Any:
        shared.append(region)
        return original(self, region, **options)

    monkeypatch.setattr(SharedReads, "read", counted)
    assert preview_project_layer(project, layer, JobContext()).tile.valid.any()
    assert not shared


@pytest.mark.parametrize("source", ["linear", "photo", "raw"])
def test_detail_window_has_the_brightness_of_the_overview(tmp_path: Path, source: str) -> None:
    project = scene_project(tmp_path, photo=source == "photo", raw=source == "raw")
    if source == "photo":  # the user's own profile for TIFFs without one
        settings = replace(project.photo_settings, profile=PhotoProfile("srgb"))
        project = replace(project, photo_settings=settings)
    overview = preview_project_layer(project, "composition", JobContext(), adaptive_edge=1024)
    width, height = overview.output_size
    assert overview.tile.valid.shape == (height, width)  # one overview pixel per output pixel
    window = Region(width // 2 - 60, height // 2 - 60, 120, 120)

    detail = preview_project_layer(project, "composition", JobContext(), window=window)

    shown = overview.tile.pixels[window.slices]
    np.testing.assert_allclose(detail.tile.pixels, shown, rtol=1e-3, atol=1e-3)


@pytest.mark.parametrize("layer, view", [("composition", "composite"), ("composition", "sky"), ("ground", "composite")])
@pytest.mark.parametrize("source", ["linear", "photo", "raw"])
def test_detail_window_is_shown_in_the_colors_of_the_overview(
    tmp_path: Path, source: str, layer: Layer, view: LayerView
) -> None:
    """The viewer draws the detail over the overview, so a different tone shows as a box."""
    project = scene_project(tmp_path, photo=source == "photo", raw=source == "raw")
    if source == "photo":  # the user's own profile for TIFFs without one
        settings = replace(project.photo_settings, profile=PhotoProfile("srgb"))
        project = replace(project, photo_settings=settings)
    overview = preview_project_layer(project, layer, JobContext(), adaptive_edge=1024, view=view)
    rows, columns = np.nonzero(overview.tile.valid)
    height, width = overview.tile.valid.shape
    left, top = int(np.median(columns)) - 40, int(np.median(rows)) - 40
    window = Region(max(0, min(left, width - 80)), max(0, min(top, height - 80)), 80, 80)
    detail = preview_project_layer(project, layer, JobContext(), window=window, view=view)
    whole = normalize_preview(overview)

    # As PreviewDetailJob does: the detail takes the black and white points of the overview.
    patch = normalize_preview(detail, levels=whole.tone_levels)

    both = overview.tile.valid[window.slices] & detail.tile.valid
    assert both.any()
    for preserve_tone in (False, True):
        shown = stretch_rgba(whole, 0.25, preserve_tone=preserve_tone)[window.slices][both]
        drawn = stretch_rgba(patch, 0.25, preserve_tone=preserve_tone)[both]
        assert np.abs(drawn.astype(int) - shown.astype(int)).max() <= 2
