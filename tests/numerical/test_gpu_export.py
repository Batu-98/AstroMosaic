"""The OpenGL renderer of photo exports against the CPU export."""

import os
from collections.abc import Iterator
from pathlib import Path
from threading import active_count
from typing import Any

import numpy as np
import pytest
import tifffile
from composition_scene import scene_project

from astromosaic.core.job import JobContext, MosaicCancelled
from astromosaic.pipeline import scene_render
from astromosaic.pipeline.native_pixels import NativePixels
from astromosaic.storage.project import render_project_composition_photo

pytest.importorskip("PySide6")
if os.environ.get("ASTROMOSAIC_TEST_OPENGL") != "1":
    pytest.skip("Set ASTROMOSAIC_TEST_OPENGL=1 on a native desktop.", allow_module_level=True)

from PySide6.QtGui import QOffscreenSurface, QSurfaceFormat
from PySide6.QtWidgets import QApplication

from astromosaic.ui.gpu_export import OpenGLExportRenderer
from astromosaic.ui.gpu_mosaic import GpuMosaicCompositor


@pytest.fixture(autouse=True)
def _any_size(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(scene_render, "MIN_PIXELS", 0)


@pytest.fixture
def renderer() -> Iterator[OpenGLExportRenderer]:
    app = QApplication.instance() or QApplication([])
    assert app is not None
    created = OpenGLExportRenderer()
    yield created
    created.close()


@pytest.mark.parametrize("tile", (128, 2048))
@pytest.mark.parametrize("layer", ("composition", "ground"))
def test_an_export_on_the_gpu_matches_the_cpu(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, renderer: OpenGLExportRenderer, tile: int,
    layer: str,
) -> None:
    monkeypatch.setattr(scene_render, "TILE", tile)
    project = scene_project(tmp_path, raw=True)
    pictures = []
    threads = active_count()
    for name, used in (("cpu", None), ("gpu", renderer)):
        path = tmp_path / f"{name}.tif"
        result = render_project_composition_photo(
            project, path, JobContext(), tone=None, layer=layer, renderer=used,  # type: ignore[arg-type]
        )
        assert result.backend == name
        pictures.append(tifffile.imread(path).astype(np.int64))
    cpu, gpu = pictures
    covered = (cpu[..., 3] > 0) & (gpu[..., 3] > 0)
    assert np.count_nonzero((cpu[..., 3] > 0) != (gpu[..., 3] > 0)) < 1e-3 * covered.sum()
    apart = np.abs(cpu - gpu)[covered][:, :3].max(axis=-1)
    assert np.percentile(apart, 99) < 128  # half an 8-bit step
    assert active_count() <= threads + 1


@pytest.mark.parametrize("fault", ("error", "reset"))
def test_a_gpu_fault_in_the_middle_leaves_no_hole(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, renderer: OpenGLExportRenderer, fault: str
) -> None:
    """An OpenGL error does not raise by itself, and a lost context reads back as zeros."""
    monkeypatch.setattr(scene_render, "TILE", 128)
    project = scene_project(tmp_path, raw=True)
    drawn = 0
    render = GpuMosaicCompositor.render

    def failing(self: GpuMosaicCompositor, *args: Any, **kwargs: Any) -> Any:
        nonlocal drawn
        drawn += 1
        if drawn < 9:  # five checked areas and three tiles
            return render(self, *args, **kwargs)
        if fault == "error":
            self.context.functions().glEnable(0x9999)  # no such capability
            return render(self, *args, **kwargs)
        monkeypatch.setattr(GpuMosaicCompositor, "context_is_lost", lambda _: True)
        return np.zeros_like(render(self, *args, **kwargs))

    pictures = []
    for name, used in (("cpu", None), ("gpu", renderer)):
        if used is not None:
            monkeypatch.setattr(GpuMosaicCompositor, "render", failing)
        path = tmp_path / f"{name}.tif"
        result = render_project_composition_photo(
            project, path, JobContext(), tone=None, renderer=used
        )
        pictures.append(tifffile.imread(path)[..., 3] > 0)
    assert result.backend == "gpu+cpu" and drawn == 9
    assert np.count_nonzero(pictures[0] != pictures[1]) < 1e-3 * pictures[0].sum()


def test_a_lost_context_is_noticed(renderer: OpenGLExportRenderer) -> None:
    from astromosaic.ui.gpu_mosaic import offscreen_compositor

    with offscreen_compositor() as compositor:
        option = QSurfaceFormat.FormatOption.ResetNotification
        assert compositor.context.format().testOption(option)
        assert not compositor.context_is_lost()
        compositor.context.doneCurrent()
        surface, compositor.surface = compositor.surface, QOffscreenSurface()  # not created
        assert compositor.context_is_lost()
        compositor.surface = surface
        assert not compositor.context_is_lost()


def test_a_page_that_cannot_be_read_leaves_the_export_to_the_cpu(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, renderer: OpenGLExportRenderer
) -> None:
    def gone(self: NativePixels, region: object) -> None:
        raise OSError("The file is gone.")

    project = scene_project(tmp_path, raw=True)
    monkeypatch.setattr(NativePixels, "read", gone)
    path = tmp_path / "out.tif"
    result = render_project_composition_photo(
        project, path, JobContext(), tone=None, renderer=renderer
    )
    assert result.backend == "cpu" and path.exists()


def test_a_cancelled_export_ends_its_threads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, renderer: OpenGLExportRenderer
) -> None:
    monkeypatch.setattr(scene_render, "TILE", 64)
    project = scene_project(tmp_path, raw=True)
    done: list[int] = []
    threads = active_count()
    context = JobContext(
        is_cancelled=lambda: len(done) > 3, on_progress=lambda *_: done.append(1)
    )
    with pytest.raises(MosaicCancelled):
        render_project_composition_photo(
            project, tmp_path / "out.tif", context, tone=None, renderer=renderer
        )
    assert active_count() <= threads + 1 and not (tmp_path / "out.tif").exists()
