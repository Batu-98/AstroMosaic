"""Preview jobs as plain requests, and scenes that can leave their process."""

from __future__ import annotations

import pickle
import shutil
from collections.abc import Mapping
from dataclasses import fields, is_dataclass, replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from astropy.coordinates import BaseCoordinateFrame
from astropy.wcs import WCS
from composition_scene import scene_project
from mosaic_reference import CENTER, SCALE_ARCSEC
from photo_reference import write_photo_panels
from warp_reference import detail_scene, exact_cell_center

from astromosaic.core import Region
from astromosaic.core.job import JobContext, MosaicCancelled
from astromosaic.io.decode_cache import default_decode_cache
from astromosaic.pipeline.gpu_scene import (
    GpuDetail,
    GpuScene,
    build_detail,
    open_scene,
    without_pixels,
)
from astromosaic.pipeline.mosaic import (
    PreviewFrame,
    RenderSpec,
    SkyCalibrationError,
    preview_mosaic,
)
from astromosaic.pipeline.preview_request import (
    DetailRequest,
    GridsRequest,
    LayerRequest,
    run_request,
)
from astromosaic.storage.project import (
    FileReference,
    MosaicProject,
    ProjectPanel,
    preview_project,
    preview_project_layer,
)

SPEC = RenderSpec(CENTER, (1500, 900), SCALE_ARCSEC)
JOB = JobContext()


def assert_same(first: Any, second: Any, where: str = "value") -> None:
    """Compare two objects field by field, arrays bit by bit."""
    assert type(first) is type(second), where
    if isinstance(first, np.ndarray):
        assert first.dtype == second.dtype and first.shape == second.shape, where
        assert np.array_equal(first, second, equal_nan=first.dtype.kind == "f"), where
    elif isinstance(first, WCS):
        x, y = np.meshgrid(np.linspace(0, 1400, 15), np.linspace(0, 800, 9))
        worlds = (first.pixel_to_world_values(x, y), second.pixel_to_world_values(x, y))
        for a, b in zip(*worlds, strict=True):  # a WCS travels as a FITS header
            np.testing.assert_allclose(a, b, rtol=0, atol=1e-10, err_msg=where)
    elif isinstance(first, BaseCoordinateFrame):
        assert first.is_equivalent_frame(second), where
    elif is_dataclass(first) and not isinstance(first, type):
        for field in fields(first):
            name = f"{where}.{field.name}"
            assert_same(getattr(first, field.name), getattr(second, field.name), name)
    elif isinstance(first, Mapping):
        assert list(first) == list(second), where
        for key in first:
            assert_same(first[key], second[key], f"{where}[{key!r}]")
    elif isinstance(first, (tuple, list)):
        assert len(first) == len(second), where
        for index, (a, b) in enumerate(zip(first, second, strict=True)):
            assert_same(a, b, f"{where}[{index}]")
    else:
        assert first == second, where


def _layer(project: MosaicProject, **changes: Any) -> LayerRequest:
    request = LayerRequest(
        project,
        "composition",
        band=None,
        view="composite",
        adaptive_edge=None,
        resolution_scale=100,
        grid=None,
        inspect_crop=False,
        gpu_scene=False,
        proxies=False,
    )
    return replace(request, **changes)


@pytest.fixture(scope="module")
def composition(tmp_path_factory: pytest.TempPathFactory) -> tuple[MosaicProject, PreviewFrame]:
    project = scene_project(
        tmp_path_factory.mktemp("composition"), raw=True, ground_gain=(1.0, 1.25, 1.0)
    )
    return project, preview_project_layer(project, "composition", JOB, gpu_scene=True)


@pytest.fixture(scope="module")
def sky(tmp_path_factory: pytest.TempPathFactory) -> PreviewFrame:
    """A preview of panels with a FITS WCS."""
    paths = write_photo_panels(tmp_path_factory.mktemp("sky"), SPEC)
    return preview_mosaic(paths, SPEC, allow_visual=True, gpu_scene=True, include_outlines=True)


def _sky_project(folder: Path) -> MosaicProject:
    paths = write_photo_panels(folder, SPEC)
    panels = tuple(ProjectPanel(FileReference.capture(path)) for path in paths)
    return MosaicProject(panels, render=SPEC, auto_frame_preview=False)


def _scene(frame: PreviewFrame) -> GpuScene:
    assert frame.gpu_scene is not None
    return frame.gpu_scene


def _root() -> Path:
    cache = default_decode_cache()
    assert cache is not None
    return cache.root


def test_everything_that_is_sent_survives(
    composition: tuple[MosaicProject, PreviewFrame], sky: PreviewFrame
) -> None:
    project, frame = composition
    assert frame.layers is not None and frame.profile is not None and frame.steps.counts
    assert sky.outlines and sky.photo is not None
    corrections = [panel.correction for panel in _scene(frame).panels]
    assert any(item is not None and item.tonal is not None for item in corrections)
    window = Region(200, 200, 300, 200)
    sent = (
        _layer(project, grid=SPEC, view="ground", proxies=True),
        DetailRequest(project, "composition", None, "composite", SPEC, window),
        GridsRequest("scene", window, 2, without_pixels(_scene(sky))),
        frame,
        sky,
        build_detail(_scene(sky), window, 1),
    )
    for value in sent:
        assert_same(value, pickle.loads(pickle.dumps(value)), type(value).__name__)


def test_calibration_error_keeps_its_requirement() -> None:
    error = pickle.loads(pickle.dumps(SkyCalibrationError("filter", "Expected a common FILTER.")))
    assert type(error) is SkyCalibrationError
    assert error.requirement == "filter" and str(error) == "Expected a common FILTER."


def test_a_scene_without_pixels_is_small(
    composition: tuple[MosaicProject, PreviewFrame], sky: PreviewFrame
) -> None:
    for frame in (composition[1], sky):
        scene = _scene(frame)
        bare = without_pixels(scene)
        assert len(pickle.dumps(bare)) < 2 * 1024**2
        assert len(bare.panels) == len(scene.panels)
        assert all(not p.pixels.size and not p.valid.size and not p.finer for p in bare.panels)
        assert [p.cache_key for p in bare.panels] == [p.cache_key for p in scene.panels]
        assert all(p.cache_key for p in bare.panels)


def test_a_scene_opened_from_the_cache_is_equal(tmp_path: Path) -> None:
    # On a wide grid the overview draws a coarse level, so the finer ones are listed too.
    paths = write_photo_panels(tmp_path, SPEC)
    wide = replace(SPEC, size=(4500, 2700))
    frame = preview_mosaic(paths, wide, allow_visual=True, gpu_scene=True, adaptive_edge=512)
    scene = _scene(frame)
    assert all(panel.finer for panel in scene.panels)
    opened = open_scene(pickle.loads(pickle.dumps(without_pixels(scene))), _root())
    assert_same(scene, opened)
    for first, second in zip(scene.panels, opened.panels, strict=True):
        for a, b in zip(first.finer, second.finer, strict=True):
            assert np.array_equal(a.pixels, b.pixels, equal_nan=True)
            assert np.array_equal(a.valid, b.valid)


def test_a_missing_cache_entry_is_an_os_error(sky: PreviewFrame, tmp_path: Path) -> None:
    bare = without_pixels(_scene(sky))
    with pytest.raises(OSError, match="decode cache"):
        open_scene(bare, tmp_path)
    key = bare.panels[0].cache_key
    for panel in bare.panels:
        shutil.copytree(_root() / panel.cache_key, tmp_path / panel.cache_key)
    (tmp_path / key / "level2.pixels.npy").unlink()
    with pytest.raises(OSError):
        open_scene(bare, tmp_path)


def test_grids_from_a_scene_without_pixels_are_equal() -> None:
    scene, _ = detail_scene()
    x, y = exact_cell_center(scene)
    window = Region(x - 160, y - 100, 320, 200)
    expected = build_detail(scene, window, 1)
    assert any(grid is not None for grid in expected.grids)
    bare = without_pixels(scene)
    answer = run_request(GridsRequest("id", window, 1, bare), JOB)
    assert isinstance(answer, GpuDetail) and answer.scene is bare
    assert (answer.step, answer.window) == (expected.step, expected.window)
    assert_same(expected.grids, answer.grids)


def test_grids_need_a_scene() -> None:
    with pytest.raises(ValueError, match="scene"):
        run_request(GridsRequest("id", Region(0, 0, 8, 8), 1, None), JOB)


def _assert_same_frame(expected: PreviewFrame, answer: object) -> None:
    assert isinstance(answer, PreviewFrame)
    # Times and the origin of reused steps differ between two runs.
    assert_same(
        replace(expected, profile=None, steps=answer.steps, peak_reserved_bytes=0),
        replace(answer, profile=None, peak_reserved_bytes=0),
    )


def test_requests_equal_the_direct_calls(
    composition: tuple[MosaicProject, PreviewFrame], tmp_path: Path
) -> None:
    project, frame = composition
    _assert_same_frame(frame, run_request(_layer(project, gpu_scene=True), JOB))

    ground = preview_project_layer(project, "ground", JOB, view="ground", adaptive_edge=128)
    asked = _layer(project, layer="ground", view="ground", adaptive_edge=128)
    _assert_same_frame(ground, run_request(asked, JOB))

    window = Region(20, 20, 60, 40)
    detail = preview_project_layer(project, "composition", JOB, window=window, view="sky")
    asked_detail = DetailRequest(project, "composition", None, "sky", project.render, window)
    _assert_same_frame(detail, run_request(asked_detail, JOB))

    alone = _sky_project(tmp_path)
    crop = replace(SPEC, crop=Region(100, 100, 600, 400))
    direct = preview_project(
        alone,
        JOB,
        allow_visual=True,
        adaptive_edge=512,
        grid=crop,
        inspect_crop=True,
        gpu_scene=True,
    )
    asked = _layer(
        alone, layer="sky", adaptive_edge=512, grid=crop, inspect_crop=True, gpu_scene=True
    )
    _assert_same_frame(direct, run_request(asked, JOB))

    direct = preview_project(alone, JOB, allow_visual=True, grid=SPEC, window=window)
    asked_detail = DetailRequest(alone, "sky", None, "composite", SPEC, window)
    _assert_same_frame(direct, run_request(asked_detail, JOB))


def test_pictures_are_sent_only_when_asked(
    composition: tuple[MosaicProject, PreviewFrame],
) -> None:
    project, _ = composition
    pictures: list[PreviewFrame] = []
    run_request(_layer(project), JOB, pictures.append)
    assert not pictures
    run_request(_layer(project, proxies=True), JOB, pictures.append)
    assert pictures


def test_a_cancelled_request_ends(composition: tuple[MosaicProject, PreviewFrame]) -> None:
    with pytest.raises(MosaicCancelled):
        run_request(_layer(composition[0]), JobContext(is_cancelled=lambda: True))
