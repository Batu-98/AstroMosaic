"""The OpenGL renderer of photo exports against the CPU export."""

import os
from collections.abc import Iterator
from pathlib import Path
from threading import active_count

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

from PySide6.QtWidgets import QApplication

from astromosaic.ui.gpu_export import OpenGLExportRenderer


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
