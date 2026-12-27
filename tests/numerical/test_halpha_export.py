"""H-alpha in photo files: every format, one or several processes, and the values around it."""

import logging
import os
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import tifffile
from astropy.io import fits
from composition_scene import scene_project
from halpha_scene import CLOUD_LIGHT, halpha_project, picture, prepared
from numpy.typing import NDArray

from astromosaic.core import Region, Tile
from astromosaic.core.job import JobContext
from astromosaic.core.resources import WORKERS_ENV
from astromosaic.io.output_format import PhotoOptions
from astromosaic.photometry.halpha import HalphaTone
from astromosaic.photometry.halpha_settings import HalphaSettings
from astromosaic.photometry.photo import PhotoTone, encode_photo_tile
from astromosaic.photometry.photo_settings import PhotoProfile, PhotoSettings
from astromosaic.pipeline import export_processes
from astromosaic.pipeline.halpha import HalphaReport
from astromosaic.storage.project import (
    FileReference,
    MosaicProject,
    render_project_composition_photo,
    render_project_photo,
)

_TONE = PhotoTone(0.25)
_BLEND = HalphaTone(strength=100, threshold=1.0, gain=20.0, noise=0.001)


@pytest.fixture(scope="module")
def scene(tmp_path_factory: pytest.TempPathFactory) -> MosaicProject:
    project: MosaicProject = halpha_project(tmp_path_factory.mktemp("halpha_export"))
    return project


def _with(project: MosaicProject, strength: int) -> MosaicProject:
    return replace(project, halpha=HalphaSettings(strength))


def _tile(red: float, light: float = 0.05, weight: float = 1.0) -> tuple[Tile, NDArray[np.float32]]:
    pixels = np.full((2, 2, 3), 0.1, dtype=np.float32)
    pixels[..., 0] = red
    layer = np.full((2, 2, 2), weight, dtype=np.float32)
    layer[..., 0] = light
    return Tile(Region(0, 0, 2, 2), pixels, np.ones((2, 2), dtype=np.bool_)), layer


def _encoded(tone: PhotoTone | None, red: float, light: float = 0.05) -> NDArray[np.float32]:
    tile, layer = _tile(red, light)
    encode_photo_tile(tile, tone, 32, layer)
    return np.asarray(tile.pixels[0, 0])


# One tile ------------------------------------------------------------------------------------


def test_tile_takes_the_light_before_the_tone_curve() -> None:
    levels = (0.05, 0.3)
    tone = PhotoTone(0.25, levels)
    red = 0.3 - 0.2 * np.exp(-20 * (0.05 - 0.001))  # toward the white level
    by_hand, _ = _tile(red)
    encode_photo_tile(by_hand, tone, 32)
    seen = _encoded(replace(tone, halpha=_BLEND), 0.1)
    np.testing.assert_allclose(seen, by_hand.pixels[0, 0], rtol=1e-5)
    np.testing.assert_array_equal(seen[1:], _encoded(tone, 0.1)[1:])


@pytest.mark.parametrize("levels", [None, (0.0, 0.2)])
def test_preserve_tone_uses_white_one(levels: tuple[float, float] | None) -> None:
    tone = PhotoTone(None, levels, halpha=_BLEND)  # without a curve the levels do not apply
    assert _encoded(tone, 0.1, light=10.0)[0] == pytest.approx(1.0, abs=1e-6)
    assert _encoded(tone, 0.5, light=10.0)[0] > 0.99


def test_tile_without_layer_or_tone_stays() -> None:
    tile, layer = _tile(0.1)
    encode_photo_tile(tile, PhotoTone(None, halpha=_BLEND), 32)
    plain = _encoded(None, 0.1)
    np.testing.assert_array_equal(tile.pixels[0, 0], plain)
    np.testing.assert_array_equal(_encoded(PhotoTone(None), 0.1), plain)
    assert (layer[..., 0] == np.float32(0.05)).all()


# Files ---------------------------------------------------------------------------------------


def test_zero_strength_gives_the_same_file(scene: MosaicProject, tmp_path: Path) -> None:
    (tmp_path / "plain").mkdir()
    plain = halpha_project(tmp_path / "plain", halpha=())
    for panel, copy in zip(scene.panels, plain.panels, strict=False):  # a file names the times
        times = panel.source.path.stat().st_mtime_ns
        os.utime(copy.source.path, ns=(times, times))
    captured = tuple(
        replace(panel, source=FileReference.capture(panel.source.path)) for panel in plain.panels
    )
    changed = replace(plain, panels=captured)
    assert plain.alignment is not None
    key = changed.alignment_sources_key()
    plain = replace(changed, alignment=replace(plain.alignment, sources_key=key))
    digests = []
    for name, project in (("zero", _with(scene, 0)), ("unmarked", plain)):
        result = render_project_photo(project, tmp_path / f"{name}.tif", JobContext(), tone=_TONE)
        assert result.halpha is None
        digests.append(sha256((tmp_path / f"{name}.tif").read_bytes()).hexdigest())
    assert digests[0] == digests[1]


def test_levels_ignore_halpha_and_only_red_changes(scene: MosaicProject, tmp_path: Path) -> None:
    pictures, headers = [], []
    for strength in (0, 100):
        path = tmp_path / f"{strength}.fits"
        result = render_project_photo(_with(scene, strength), path, JobContext(), tone=_TONE)
        with fits.open(path) as file:
            headers.append(file[0].header)
            pictures.append(file["DISPLAY"].data.astype(np.int32))
    assert result.halpha is not None and result.halpha.tone is not None
    assert replace(result.halpha, tone=None) == HalphaReport((3,), ())
    for key in ("PHOTOBLK", "PHOTOWHT", "PHOTOMID"):
        assert headers[0][key] == headers[1][key]
    assert "HASTREN" not in headers[0]
    assert (headers[1]["HASTREN"], headers[1]["HATHRESH"], headers[1]["HAPANELS"]) == (100, 1, "3")
    before, after = pictures
    np.testing.assert_array_equal(before[1:], after[1:])
    assert (after[0] >= before[0]).all() and (after[0] - before[0]).max() > 500


def test_linear_fits_cube_has_no_halpha(scene: MosaicProject, tmp_path: Path) -> None:
    files = {}
    for strength in (0, 60):
        path = tmp_path / f"{strength}.fits"
        options = PhotoOptions(bit_depth=32)
        render_project_photo(
            _with(scene, strength), path, JobContext(), tone=_TONE, options=options
        )
        with fits.open(path) as file:
            files[strength] = {hdu.name: np.array(hdu.data) for hdu in file}
    np.testing.assert_array_equal(files[0]["PRIMARY"], files[60]["PRIMARY"])
    np.testing.assert_array_equal(files[0]["COVERAGE"], files[60]["COVERAGE"])
    assert "HALPHA" not in files[0]
    # The extension holds the light that reaches the picture, row 0 at the bottom as the cube.
    with prepared(scene) as mosaic:
        _, layer = picture(mosaic)
    expected = (layer[..., 0] * layer[..., 1])[::-1]
    np.testing.assert_allclose(files[60]["HALPHA"], expected, atol=1e-6)
    assert files[60]["HALPHA"].max() > 0.8 * CLOUD_LIGHT


@pytest.mark.parametrize("suffix", [".tif", ".fits", ".png"])
def test_processes_and_threads_agree(
    scene: MosaicProject, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture, suffix: str,
) -> None:  # fmt: skip
    monkeypatch.setenv(WORKERS_ENV, "12")
    monkeypatch.setattr(export_processes, "MIN_PIXELS", 1)
    monkeypatch.setattr(export_processes, "available_memory_bytes", lambda: None)
    used, original = [], export_processes.process_tiles

    def counted(*values: object) -> object:
        used.append(True)
        return original(*values)  # type: ignore[arg-type]

    monkeypatch.setattr(export_processes, "process_tiles", counted)
    project = _with(scene, 55)
    digests = []
    with caplog.at_level(logging.WARNING):
        for name, context in (("one", JobContext()), ("more", JobContext(split_export=True))):
            path = tmp_path / f"{name}{suffix}"
            render_project_photo(project, path, context, tone=_TONE)
            digests.append(sha256(path.read_bytes()).hexdigest())
    assert digests[0] == digests[1]
    assert used == [True] and not caplog.records


def test_smooth_reduced_export_has_the_light(scene: MosaicProject, tmp_path: Path) -> None:
    red = []
    for strength in (0, 100):
        path = tmp_path / f"{strength}.tif"
        options = PhotoOptions(size_percent=50, smooth=True)
        render_project_photo(
            _with(scene, strength), path, JobContext(), tone=_TONE, options=options
        )
        red.append(tifffile.imread(path)[..., 0].astype(np.int32))
    assert (red[1] - red[0]).max() > 500


# Sky + Ground --------------------------------------------------------------------------------


@contextmanager
def _refusing_renderer() -> Iterator[Any]:
    class Renderer:
        name = "test renderer"

        def close(self) -> None:
            pass

        def tiles(self, *_: object, **__: object) -> Iterator[Tile]:
            raise AssertionError("The renderer must not draw a picture with H-alpha.")

    yield Renderer()


def _composition(folder: Path, strength: int) -> MosaicProject:
    project = scene_project(folder, photo=True)
    project = replace(
        project,
        panels=(*project.panels[:2], project.panels[2].with_halpha(True)),
        photo_settings=PhotoSettings(PhotoProfile("linear-srgb"), "off", "off"),
        halpha=HalphaSettings(strength),
    )
    assert project.ground_solution is not None
    key = project.ground_sources_key()
    return replace(project, ground_solution=replace(project.ground_solution, sources_key=key))


def test_gpu_export_falls_back_with_a_reason(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    project = _composition(tmp_path, 60)
    with _refusing_renderer() as renderer, caplog.at_level(logging.WARNING):
        result = render_project_composition_photo(
            project, tmp_path / "out.tif", JobContext(), tone=_TONE, renderer=renderer
        )
    assert result.backend == "cpu"
    assert result.halpha is not None and result.halpha.panels == (3,)
    assert result.cpu_reason is not None and "H-alpha" in result.cpu_reason
    assert not caplog.records  # it was not even tried


def test_ground_pixels_of_a_composition_stay(tmp_path: Path) -> None:
    pictures = []
    for strength in (0, 100):
        path = tmp_path / f"{strength}.fits"
        folder = tmp_path / str(strength)
        folder.mkdir()
        result = render_project_composition_photo(
            _composition(folder, strength), path, JobContext(), tone=PhotoTone(None)
        )
        assert (result.halpha is None) == (strength == 0)
        with fits.open(path) as file:
            pictures.append(file["DISPLAY"].data.astype(np.int32))
            weight = np.array(file["GROUND_WEIGHT"].data)
            assert ("HALPHA" in file) == (strength > 0)
    ground = weight >= 1
    assert ground.any()
    np.testing.assert_array_equal(pictures[0][:, ground], pictures[1][:, ground])
    np.testing.assert_array_equal(pictures[0][1:], pictures[1][1:])


def test_picture_without_a_usable_frame_names_the_reason(
    scene: MosaicProject, tmp_path: Path
) -> None:
    assert scene.alignment is not None
    places = list(scene.alignment.panels)
    places[2] = replace(places[2], status="unplaced", frame=None, rotation_vector=None)
    lost = replace(scene, alignment=replace(scene.alignment, panels=tuple(places)))
    result = render_project_photo(lost, tmp_path / "a.tif", JobContext(), tone=_TONE)
    assert result.halpha is not None and result.halpha.panels == ()
    assert result.halpha.left_out[0][0] == 3
    plain = render_project_photo(_with(scene, 0), tmp_path / "b.tif", JobContext(), tone=_TONE)
    assert plain.halpha is None
    np.testing.assert_array_equal(
        tifffile.imread(tmp_path / "a.tif"), tifffile.imread(tmp_path / "b.tif")
    )
