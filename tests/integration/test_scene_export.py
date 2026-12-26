"""A photo export that takes its tiles from a scene renderer, with the CPU as its check."""

from collections.abc import Iterator, Sequence
from pathlib import Path

import numpy as np
import pytest
import tifffile
from composition_scene import scene_project
from numpy.typing import NDArray

from astromosaic.core import Region, Tile
from astromosaic.core.job import JobContext, MosaicCancelled
from astromosaic.photometry.photo import PhotoTone
from astromosaic.pipeline import scene_render
from astromosaic.pipeline.composition import LayerView
from astromosaic.pipeline.gpu_scene import GpuScene
from astromosaic.pipeline.mosaic import MosaicResult
from astromosaic.storage.project import MosaicProject, render_project_composition_photo


class _Picture:
    """Draws tiles from a finished export, optionally with a fault."""

    name = "Test renderer"

    def __init__(self, codes: NDArray[np.uint16], *, fail_after: int | None = None) -> None:
        encoded = codes[..., :3].astype(np.float64) / 65535
        self.valid = codes[..., 3] > 0
        self.linear = np.where(
            encoded <= 0.04045, encoded / 12.92, ((encoded + 0.055) / 1.055) ** 2.4
        ).astype(np.float32)
        self.fail_after = fail_after
        self.gain = 1.0
        self.shown: list[Region] = []
        self.view: LayerView | None = None
        self.closed = False

    def tiles(
        self, scene: GpuScene, regions: Sequence[Region], view: LayerView, context: JobContext,
        memory_bytes: int,
    ) -> Iterator[Tile]:
        self.view = view
        assert all(panel.native is not None for panel in scene.panels)
        try:
            for region in regions:
                if self.fail_after is not None and len(self.shown) >= self.fail_after:
                    raise RuntimeError("The device was lost.")
                self.shown.append(region)
                pixels = self.linear[region.slices] * np.float32(self.gain)
                yield Tile(region, pixels, self.valid[region.slices].copy())
        finally:
            self.closed = True


def _export(
    project: MosaicProject, path: Path, renderer: _Picture | None,
    context: JobContext | None = None, tone: PhotoTone | None = None,
) -> tuple[MosaicResult, NDArray[np.uint16]]:
    result = render_project_composition_photo(
        project, path, context or JobContext(), tone=tone, renderer=renderer
    )
    return result, tifffile.imread(path)


@pytest.fixture(autouse=True)
def _any_size(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(scene_render, "MIN_PIXELS", 0)


@pytest.fixture
def scene(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[MosaicProject, _Picture]:
    monkeypatch.setattr(scene_render, "TILE", 128)
    project = scene_project(tmp_path, raw=True)
    result, expected = _export(project, tmp_path / "cpu.tif", None)
    assert result.backend == "cpu"
    return project, _Picture(expected)


def test_an_export_takes_checked_tiles_from_the_renderer(
    scene: tuple[MosaicProject, _Picture], tmp_path: Path
) -> None:
    project, picture = scene
    result, pixels = _export(project, tmp_path / "gpu.tif", picture)
    np.testing.assert_array_equal(pixels, tifffile.imread(tmp_path / "cpu.tif"))
    assert result.backend == "gpu" and picture.view == "composite" and picture.closed
    # A renderer does not tell which pixels the horizon gap fill supplied.
    assert result.layers is not None and result.layers.ground_panels == 3
    assert result.layers.max_gap_px is None and result.layers.filled_px is None
    for name, drawn_by in (("cpu", "CPU two-layer"), ("gpu", "Test renderer two-layer")):
        with tifffile.TiffFile(tmp_path / f"{name}.tif") as file:
            assert f"{drawn_by} composition, view composite." in str(file.pages[0].description)
    width, height = result.width, result.height
    drawn = np.zeros((height, width), dtype=int)
    for region in picture.shown[-(-(-width // 128) * -(-height // 128)):]:
        drawn[region.slices] += 1
    assert (drawn == 1).all()


@pytest.mark.parametrize("tiles", (0, 5, 9, 11))
def test_the_cpu_goes_on_where_the_renderer_fails(
    scene: tuple[MosaicProject, _Picture], tmp_path: Path, tiles: int
) -> None:
    project, picture = scene
    picture.fail_after = tiles
    result, pixels = _export(project, tmp_path / "gpu.tif", picture)
    np.testing.assert_array_equal(pixels, tifffile.imread(tmp_path / "cpu.tif"))
    assert result.backend == ("cpu" if tiles <= 5 else "gpu+cpu") and picture.closed
    assert len(picture.shown) == tiles


def test_a_renderer_with_other_pixels_is_not_used(
    scene: tuple[MosaicProject, _Picture], tmp_path: Path
) -> None:
    project, picture = scene
    picture.gain = 1.1
    result, pixels = _export(project, tmp_path / "gpu.tif", picture)
    np.testing.assert_array_equal(pixels, tifffile.imread(tmp_path / "cpu.tif"))
    assert result.backend == "cpu" and picture.closed
    assert all(region.width <= scene_render.PROBE for region in picture.shown)


def test_the_check_sees_the_picture_as_the_file_will_show_it(
    scene: tuple[MosaicProject, _Picture], tmp_path: Path
) -> None:
    """A slightly brighter picture passes as it is, and is visible after a stretch."""
    project, picture = scene
    picture.gain = 1.005
    assert _export(project, tmp_path / "plain.tif", picture)[0].backend == "gpu"
    bright = float(np.median(picture.linear[picture.valid]))
    tone = PhotoTone(0.25, (0.9 * bright, 1.1 * bright))
    assert _export(project, tmp_path / "toned.tif", picture, tone=tone)[0].backend == "cpu"
    picture.gain = 1.0
    assert _export(project, tmp_path / "equal.tif", picture, tone=tone)[0].backend == "gpu"


def test_a_small_export_stays_on_the_cpu(
    scene: tuple[MosaicProject, _Picture], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Building and checking a scene costs more than the renderer saves there."""
    project, picture = scene
    monkeypatch.setattr(scene_render, "MIN_PIXELS", picture.valid.size + 1)
    result, _ = _export(project, tmp_path / "gpu.tif", picture)
    assert result.backend == "cpu" and not picture.shown
    assert result.layers is not None and result.layers.filled_px is not None
    monkeypatch.setattr(scene_render, "MIN_PIXELS", picture.valid.size)
    result, _ = _export(project, tmp_path / "gpu2.tif", picture)
    assert result.backend == "gpu"


def test_non_finite_tiles_come_from_the_cpu(
    scene: tuple[MosaicProject, _Picture], tmp_path: Path
) -> None:
    project, picture = scene
    unseen = picture.valid.copy()
    for probe in scene_render._probes(unseen.shape[1], unseen.shape[0]):
        unseen[probe.slices] = False
    row, column = np.argwhere(unseen)[-1]
    picture.linear[row, column] = np.inf
    result, pixels = _export(project, tmp_path / "gpu.tif", picture)
    np.testing.assert_array_equal(pixels, tifffile.imread(tmp_path / "cpu.tif"))
    assert result.backend == "gpu+cpu"


def test_cancelling_leaves_no_file(scene: tuple[MosaicProject, _Picture], tmp_path: Path) -> None:
    project, picture = scene
    context = JobContext(is_cancelled=lambda: len(picture.shown) > 8)
    with pytest.raises(MosaicCancelled):
        _export(project, tmp_path / "gpu.tif", picture, context)
    assert picture.closed
    assert not [path for path in tmp_path.iterdir() if "gpu" in path.name or path.name[0] == "."]


def test_a_scene_that_cannot_be_built_leaves_the_export_to_the_cpu(
    scene: tuple[MosaicProject, _Picture], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_: object, **__: object) -> None:
        raise OSError("The cache drive is full.")

    project, picture = scene
    monkeypatch.setattr(scene_render, "_gpu_scene", broken)
    result, _ = _export(project, tmp_path / "gpu.tif", picture)
    assert result.backend == "cpu" and not picture.shown


def test_panels_without_native_pixels_stay_on_the_cpu(tmp_path: Path) -> None:
    project = scene_project(tmp_path, raw=True)
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("ASTROMOSAIC_DECODE_CACHE", "off")
        _, expected = _export(project, tmp_path / "cpu.tif", None)
        picture = _Picture(expected)
        result, _ = _export(project, tmp_path / "gpu.tif", picture)
    assert result.backend == "cpu" and not picture.shown
