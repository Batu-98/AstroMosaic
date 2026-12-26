"""A GPU scene names the native pixels of its panels, so the viewer reads close views itself."""

import pickle
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from composition_scene import scene_project

from astromosaic.core import Region
from astromosaic.core.job import JobContext
from astromosaic.pipeline import mosaic
from astromosaic.pipeline.gpu_scene import GpuScene, open_scene, without_pixels
from astromosaic.pipeline.native_pixels import NativePixels
from astromosaic.storage import project as project_module
from astromosaic.storage.project import preview_project_layer


def _scene(project: Any) -> GpuScene:
    scene = preview_project_layer(project, "composition", JobContext(), gpu_scene=True).gpu_scene
    assert scene is not None
    return scene


@pytest.mark.parametrize("raw", [False, True])
def test_native_pages_equal_what_the_render_reads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, raw: bool
) -> None:
    checked = []
    build = project_module._gpu_scene

    def compared(sky: Any, *args: Any, ground: Any = None, **kwargs: Any) -> GpuScene | None:
        scene = build(sky, *args, ground=ground, **kwargs)
        assert scene is not None and ground is not None
        sources = {
            panel.source.key: panel.source for owner in (sky, ground) for panel in owner.panels
        }
        for panel in scene.panels:
            native = pickle.loads(pickle.dumps(panel.native))
            assert isinstance(native, NativePixels) and native.factor == 1
            width, height = native.size
            assert native.size == panel.source_size and native.channels == (3 if raw else 1)
            for region in (
                Region(0, 0, width, height),
                Region(width // 3, height // 4, width // 2, height // 2),
            ):
                expected = sources[panel.cache_key].read_tile(region)
                pixels, valid = native.read(region)
                np.testing.assert_array_equal(valid, expected.valid)
                np.testing.assert_allclose(
                    pixels[valid], expected.pixels[valid], rtol=1e-6, atol=1e-7
                )
                checked.append(int(valid.sum()))
        return scene

    monkeypatch.setattr(project_module, "_gpu_scene", compared)
    _scene(scene_project(tmp_path, drift_deg=0.5, raw=raw))
    assert len(checked) >= 4 and sum(checked)


def test_native_pixels_travel_with_a_scene_sent_without_pixels(tmp_path: Path) -> None:
    from astromosaic.io.decode_cache import default_decode_cache

    scene = _scene(scene_project(tmp_path))
    sent = pickle.dumps(without_pixels(scene))
    assert len(sent) < sum(panel.nbytes for panel in scene.panels)
    cache = default_decode_cache()
    assert cache is not None
    received = open_scene(pickle.loads(sent), cache.root)
    region = Region(0, 0, 40, 30)
    for mine, theirs in zip(scene.panels, received.panels, strict=True):
        assert mine.native is not None and theirs.native is not None
        np.testing.assert_array_equal(theirs.native.read(region)[1], mine.native.read(region)[1])


def test_a_changed_or_missing_file_is_an_error_not_other_pixels(tmp_path: Path) -> None:
    native = _scene(scene_project(tmp_path)).panels[0].native
    assert native is not None
    region = Region(0, 0, 40, 30)
    native.read(region)
    data = native.path.read_bytes()
    native.path.write_bytes(data + b"\0")
    with pytest.raises(OSError, match="changed"):
        native.read(region)
    native.path.unlink()
    with pytest.raises(OSError):
        native.read(region)


def test_panels_without_stored_content_have_no_native_pixels(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(mosaic, "_KEEP_PANEL_CONTENT", False)
    scene = _scene(scene_project(tmp_path, drift_deg=0.5))
    assert all(panel.native is None for panel in scene.panels)
