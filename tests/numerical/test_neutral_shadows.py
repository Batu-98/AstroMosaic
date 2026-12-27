"""Neutral shadows: the fade, the display, the exports and the OpenGL viewer."""

from __future__ import annotations

import os
from argparse import ArgumentParser
from pathlib import Path

import numpy as np
import pytest
import tifffile
from astropy.io import fits
from numpy.typing import NDArray
from photo_reference import write_photo_panels

from astromosaic.cli.project import add_tone_options, resolve_tone
from astromosaic.core import Region, Tile
from astromosaic.display import (
    DisplayFrame,
    TonedPicture,
    neutral_frame,
    normalize_preview,
    normalize_tile,
    stretch_rgba,
)
from astromosaic.io.decode_cache import CACHE_ENV
from astromosaic.photometry.photo import (
    LUMINANCE,
    SHADOW_FADE,
    PhotoTone,
    encode_photo_tile,
    neutralize_shadows,
    shadow_level,
)
from astromosaic.pipeline.mosaic import (
    PhotoExport,
    PreviewFrame,
    RenderSpec,
    preview_mosaic,
    render_mosaic,
)

SPEC = RenderSpec((150.0, 2.0), (1536, 900), 20.0)  # its preview takes every third pixel
CAST = np.array((2.4, 0.5, 1.2))  # purple, as an offset looks after the white balance


def _dark_panels(folder: Path) -> list[Path]:
    """Two color panels whose lower half is a dark, purple ground."""
    paths = write_photo_panels(folder, SPEC)
    for path in paths:
        with tifffile.TiffFile(path) as source:
            page = source.pages[0]
            assert isinstance(page, tifffile.TiffPage)
            pixels, profile = page.asarray().astype(np.float64), page.iccprofile
            description = page.description
        half = pixels.shape[0] // 2
        pixels[half:] = (0.16 * pixels[half:].mean(axis=-1, keepdims=True) * CAST).clip(0, 65535)
        tifffile.imwrite(
            path, np.rint(pixels).astype(np.uint16), photometric="rgb", metadata=None,
            iccprofile=profile, description=description,
        )
    return paths


@pytest.fixture(scope="module")
def panels(tmp_path_factory: pytest.TempPathFactory) -> list[Path]:
    return _dark_panels(tmp_path_factory.mktemp("panels"))


@pytest.fixture(scope="module")
def preview(panels: list[Path]) -> PreviewFrame:
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv(CACHE_ENV, "off")  # sample the files, as the export does
        return preview_mosaic(panels, SPEC, allow_visual=True)


def _chroma(pixels: NDArray[np.generic]) -> NDArray[np.float64]:
    values = pixels.astype(np.float64)
    return values.max(axis=-1) - values.min(axis=-1)


def test_only_dark_pixels_fade_to_their_luminance() -> None:
    level = 0.02
    light = np.linspace(-0.2, 1.5, 500) * level
    pixels = (light[:, None] * CAST / CAST.mean()).astype(np.float32)
    faded = pixels.copy()
    neutralize_shadows(faded, level)
    low, high = (share * level for share in SHADOW_FADE)
    np.testing.assert_array_equal(faded[light > 1.001 * high], pixels[light > 1.001 * high])
    assert _chroma(faded[light < 0.999 * low]).max() < 1e-8
    np.testing.assert_allclose(faded @ LUMINANCE, pixels @ LUMINANCE, atol=1e-8)
    kept = _chroma(faded)[light > low] / _chroma(pixels)[light > low]
    assert (np.diff(kept) > -1e-4).all()  # no step or reversal on the way to full color


def test_the_red_light_of_a_fire_is_not_a_shadow() -> None:
    """Its luminance is below the fade's upper end; its channels are not."""
    pixels = np.array([[1.4, 0.05, 0.05]], np.float32)
    assert float((pixels @ LUMINANCE)[0]) < SHADOW_FADE[1]
    kept = pixels.copy()
    neutralize_shadows(kept, 1.0)
    np.testing.assert_array_equal(kept, pixels)


def test_the_fade_leaves_pixels_without_a_value() -> None:
    pixels = np.array([[np.nan, 0.1, 0.1], [0.002, 0.0, 0.001]], np.float32)
    neutralize_shadows(pixels, 1.0)
    assert np.isnan(pixels[0, 0]) and pixels[0, 1] == np.float32(0.1)
    assert _chroma(pixels[1:]).max() < 1e-9


def test_the_level_needs_color_and_light() -> None:
    assert shadow_level(np.ones(5)) is None
    assert shadow_level(np.zeros((5, 3))) is None
    assert shadow_level(np.full((5, 3), 0.5)) == pytest.approx(0.5)
    with pytest.raises(ValueError, match="shadow level"):
        PhotoTone(0.3, None, True, 0.0)


def test_mono_tiles_keep_their_values() -> None:
    region = Region(0, 0, 4, 1)
    tiles = [
        Tile(region, np.linspace(0, 1, 4, dtype=np.float32)[None], np.ones((1, 4), np.bool_))
        for _ in range(2)
    ]
    encode_photo_tile(tiles[0], PhotoTone(0.3, (0.0, 1.0)))
    encode_photo_tile(tiles[1], PhotoTone(0.3, (0.0, 1.0), True))
    np.testing.assert_array_equal(tiles[0].pixels, tiles[1].pixels)


@pytest.mark.parametrize("midtones", (0.3, None))
def test_an_export_matches_the_preview(
    panels: list[Path], preview: PreviewFrame, tmp_path: Path, midtones: float | None
) -> None:
    """In both tones; the levels that the export measures itself are the preview's."""
    path = tmp_path / "photo.tif"
    render_mosaic(
        panels, path, SPEC, photo=PhotoExport(PhotoTone(midtones, neutral_shadows=True))
    )
    exported = tifffile.imread(path)[1::3, 1::3, :3]
    frame = normalize_preview(preview)
    assert frame.size == (512, 300) and frame.shadow_level is not None
    covered = preview.tile.valid

    def shown(frame: DisplayFrame) -> NDArray[np.uint8]:
        return stretch_rgba(frame, midtones or 0.5, preserve_tone=midtones is None)[..., :3]

    toned = shown(neutral_frame(frame))
    apart = np.abs(toned[covered] - np.rint(exported[covered] / 257)).max(axis=-1)
    # A sample on the hard edge of the ground may be rounded to the next row, with any tone.
    assert np.percentile(apart, 99.9) <= 1 and apart.max() < 16
    plain = shown(frame)
    light = preview.tile.pixels.mean(axis=-1)
    dark = covered & (light < SHADOW_FADE[0] * frame.shadow_level)
    assert dark.sum() > 10000
    assert np.median(_chroma(plain[dark])) > 20 and _chroma(toned[dark]).max() <= 1
    bright = covered & (light > SHADOW_FADE[1] * frame.shadow_level)
    np.testing.assert_array_equal(toned[bright], plain[bright])


def test_the_linear_fits_picture_keeps_its_color(panels: list[Path], tmp_path: Path) -> None:
    images = []
    for name, neutral in (("off", False), ("on", True)):
        path = tmp_path / f"{name}.fits"
        render_mosaic(panels, path, SPEC, photo=PhotoExport(PhotoTone(0.3, None, neutral)))
        with fits.open(path) as hdus:
            images.append([np.array(hdus[name].data) for name in ("PRIMARY", "DISPLAY")])
            assert ("PHOTOSHD" in fits.getheader(path)) == neutral
    np.testing.assert_array_equal(images[0][0], images[1][0])
    assert (images[0][1] != images[1][1]).any()


def test_a_detail_window_uses_the_level_of_the_whole_picture(preview: PreviewFrame) -> None:
    whole = normalize_preview(preview)
    region = Region(200, 170, 80, 50)  # ground only
    tile = Tile(region, preview.tile.pixels[region.slices], preview.tile.valid[region.slices])
    part = normalize_tile(
        tile, whole.output_size, photo=True, levels=whole.tone_levels, shadows=whole.shadow_level
    )
    expected = stretch_rgba(neutral_frame(whole), 0.3)[region.slices]
    np.testing.assert_array_equal(stretch_rgba(neutral_frame(part), 0.3), expected)
    assert (expected[..., 3] == 255).sum() > 1000
    codes = TonedPicture(neutral_frame(part)).rgba(0.3).astype(int)
    assert np.abs(codes - expected).max() <= 1


def test_the_command_line_has_it_on_in_both_tones() -> None:
    parser = ArgumentParser()
    add_tone_options(parser)

    def tone(*arguments: str) -> tuple[str, PhotoTone | None]:
        return resolve_tone(parser.parse_args(arguments))

    assert tone("--no-neutral-shadows") == ("preserve", None)
    assert tone("--midtones", "40", "--no-neutral-shadows") == ("preview", PhotoTone(0.4))
    assert tone() == tone("--neutral-shadows") == ("preserve", PhotoTone(None, neutral_shadows=True))
    assert tone("--tone", "preview") == (
        "preview", PhotoTone(0.25, neutral_shadows=True)
    )


@pytest.mark.skipif(
    os.environ.get("ASTROMOSAIC_TEST_OPENGL") != "1",
    reason="Set ASTROMOSAIC_TEST_OPENGL=1 on a native desktop with OpenGL 3.3.",
)
@pytest.mark.parametrize("scene", (True, False))
def test_opengl_shows_the_colors_of_the_cpu(panels: list[Path], scene: bool) -> None:
    """The scene fades in its shader; a frame without a scene brings faded pixels."""
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QApplication

    from astromosaic.ui.sky_viewport import SkyViewport

    app = QGuiApplication.instance() or QApplication([])
    if not isinstance(app, QApplication) or app.platformName() in {"minimal", "offscreen"}:
        pytest.skip("Widgets need a QApplication with OpenGL.")
    frame = normalize_preview(preview_mosaic(panels, SPEC, allow_visual=True, gpu_scene=scene))
    toned = neutral_frame(frame)
    height, width = frame.rgba.shape[:2]
    rows, columns = np.mgrid[8 : height - 8 : 11, 8 : width - 8 : 13].reshape(2, -1)
    inside = [
        frame.rgba[y - 6 : y + 7, x - 6 : x + 7, 3].all()
        for y, x in zip(rows, columns, strict=True)
    ]
    rows, columns = rows[inside], columns[inside]
    viewport = SkyViewport(use_gpu=True)
    viewport.resize(900, 640)
    if len(screens := QGuiApplication.screens()) > 1:
        viewport.move(screens[1].availableGeometry().topLeft())
    try:
        viewport.show()
        viewport.set_frame(frame)
        viewport.set_neutral_shadows(True)
        view = viewport.gpu_view
        assert view is not None
        for index, preserve in enumerate((False, True)):
            viewport.set_tone_index(index)
            for _ in range(5):
                app.processEvents()
            image = view.grabFramebuffer()
            rect, ratio = viewport.image_rect(), image.width() / view.width()
            points = [
                image.pixelColor(
                    int((rect.x() + rect.width() * (x + 0.5) / width) * ratio),
                    int((rect.y() + rect.height() * (y + 0.5) / height) * ratio),
                )
                for y, x in zip(rows, columns, strict=True)
            ]
            colors = [(point.red(), point.green(), point.blue()) for point in points]
            midtones = viewport.midtones.value() / 100
            expected = stretch_rgba(toned, midtones, preserve_tone=preserve)[rows, columns, :3]
            plain = stretch_rgba(frame, midtones, preserve_tone=preserve)[rows, columns, :3]
            apart = np.abs(np.array(colors) - expected.astype(int)).max(axis=-1)
            assert len(apart) > 300 and np.percentile(apart, 98) <= 6
            assert (np.abs(plain.astype(int) - expected).max(axis=-1) > 12).sum() > 50
        assert view.scene_active == scene
    finally:
        viewport.close()
        viewport.release_opengl()
        viewport.deleteLater()
        app.processEvents()
