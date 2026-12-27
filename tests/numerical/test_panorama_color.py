"""Auto color, temperature and tint: the measurement, the curve, the display and the exports."""

from __future__ import annotations

import json
import os
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import tifffile
from astropy.io import fits
from composition_scene import rotvec, scene_project
from numpy.typing import NDArray
from photo_reference import write_photo_panels

from astromosaic.alignment.anchors import AnchorCheck
from astromosaic.cli import main as cli_main
from astromosaic.core import Region, Tile
from astromosaic.core.job import JobContext
from astromosaic.core.step_counts import step_counts
from astromosaic.display import (
    TonedPicture,
    neutral_frame,
    normalize_preview,
    normalize_tile,
    stretch_rgba,
)
from astromosaic.io.decode_cache import CACHE_ENV, CacheLevel
from astromosaic.photometry.photo import (
    NEUTRAL_COLOR,
    PhotoColor,
    PhotoTone,
    color_curve,
    encode_photo_tile,
    encode_srgb,
)
from astromosaic.photometry.photo_settings import PhotoSettings
from astromosaic.photometry.star_color import MIN_STARS, SUN_COLOR, StarColor, star_color
from astromosaic.pipeline import mosaic
from astromosaic.pipeline.auto_color import (
    NO_CATALOG,
    NOT_ALIGNED,
    NOT_STANDARD,
    _decode,
    _encode,
    _light,
)
from astromosaic.pipeline.mosaic import PhotoExport, RenderSpec, preview_mosaic, render_mosaic
from astromosaic.storage.project import (
    FileReference,
    MosaicProject,
    ProjectPanel,
    load_project,
    preview_project_layer,
    render_project_composition_photo,
    save_project,
)

SPEC = RenderSpec((150.0, 2.0), (1536, 900), 20.0)  # its preview takes every third pixel
WARM = PhotoColor(60, -40)
GAINS = (1.0, 1.5, 1.25)
MEASURED = StarColor(GAINS, 500, 0.58, 0.26, 0.01, 0.01)
JOB = JobContext()


def _stars(count: int = 2000) -> tuple[NDArray[Any], NDArray[Any], NDArray[Any], NDArray[Any]]:
    """Light of catalog stars that a camera with equal channels would record."""
    random = np.random.default_rng(4)
    magnitude = random.uniform(4.5, 7.5, count)
    color = random.uniform(-0.2, 1.9, count)
    light = 10 ** (-0.4 * (magnitude - 6.0))
    red, blue = 2 ** (0.4 * (color - SUN_COLOR)), 2 ** (-0.5 * (color - SUN_COLOR))
    flux = light[:, None] * np.stack((red, np.ones(count), blue), axis=1)
    return flux, magnitude, color, np.arange(count)


def test_the_measurement_finds_a_known_cast() -> None:
    flux, magnitude, color, star = _stars()
    plain = star_color(flux, magnitude, color, star)
    cast = star_color(flux * (2.0, 1.0, 0.5), magnitude, color, star)
    assert plain.gains is not None and cast.gains is not None
    assert cast.red_stops - plain.red_stops == pytest.approx(1.0, abs=1e-9)
    assert cast.blue_stops - plain.blue_stops == pytest.approx(-1.0, abs=1e-9)
    # The two halves of the stars stand for a line, which bends a little here.
    assert abs(plain.red_stops) < 0.03 and abs(plain.blue_stops) < 0.03
    assert min(cast.gains) == 1.0
    neutral = np.array(cast.gains) * (2.0, 1.0, 0.5) / plain.gains
    np.testing.assert_allclose(neutral / neutral[1], 1.0, atol=1e-9)
    # A star seen in two panels counts once, and a wrong star does not count.
    twice = star_color(
        *(np.concatenate((value, value)) for value in (flux, magnitude, color, star))
    )
    assert twice.stars == plain.stars and twice.red_stops == pytest.approx(plain.red_stops)
    flux[::50, 0] *= 40
    assert star_color(flux, magnitude, color, star).red_stops == pytest.approx(
        plain.red_stops, abs=0.03
    )


def test_a_failed_measurement_says_why() -> None:
    flux, magnitude, color, star = _stars(MIN_STARS - 1)
    result = star_color(flux, magnitude, color, star)
    assert result.gains is None and result.reason is not None
    assert str(MIN_STARS - 1) in result.reason and result.reason in result.line()
    for value in (result, MEASURED):
        assert _decode(_encode(value)) == value


def test_star_light_stands_above_its_background() -> None:
    pixels = np.full((40, 60, 3), (0.2, 0.1, 0.3), np.float32)
    pixels[20, 30] += (0.4, 0.2, 0.1)
    valid = np.ones((40, 60), np.bool_)
    valid[8, 10] = False
    level = CacheLevel(4, pixels, valid)
    x = np.array([121.5, 41.5, 2.0, np.nan])
    y = np.array([81.5, 33.5, 80.0, 80.0])  # a star, an invalid pixel, the edge, no place
    flux, ok = _light(level, x, y)
    np.testing.assert_array_equal(ok, (True, False, False, False))
    np.testing.assert_allclose(flux[0], (0.4, 0.2, 0.1), atol=1e-6)


@pytest.mark.parametrize("midtones", (0.05, 0.3, 0.95, None))
def test_the_color_keeps_black_white_and_the_order_of_tones(midtones: float | None) -> None:
    ramp = np.repeat(np.linspace(0, 1, 4097, dtype=np.float32)[:, None], 3, axis=1)
    for color in (WARM, PhotoColor(100, 100), PhotoColor(-100, -100)):
        curve = color_curve(ramp, midtones, color)
        np.testing.assert_array_equal(curve[0], 0)
        np.testing.assert_allclose(curve[-1], 1, atol=1e-6)
        assert (np.diff(curve, axis=0) > -1e-6).all()
    warm = color_curve(ramp, midtones, PhotoColor(60, 0))[1:-1]
    assert (warm[:, 0] >= warm[:, 1]).all() and (warm[:, 1] >= warm[:, 2]).all()
    back = color_curve(color_curve(ramp, None, WARM), None, WARM.opposite)
    np.testing.assert_allclose(back, ramp, atol=1e-5)
    # Zero is the old curve itself, not a curve that comes close.
    plain = ramp if midtones is None else color_curve(ramp, midtones, NEUTRAL_COLOR)
    np.testing.assert_array_equal(color_curve(ramp.copy(), midtones, PhotoColor(0, 0)), plain)


def test_the_values_have_limits() -> None:
    for bad in ((101, 0), (0, -101), (True, 0), (0.5, 0)):
        with pytest.raises(ValueError, match="photo colors"):
            PhotoColor(*bad)
    with pytest.raises(ValueError, match="gains"):
        PhotoTone(None, gains=(1.0, 0.0, 1.0))


@pytest.mark.parametrize("midtones", (0.3, None))
def test_gains_come_before_the_levels(midtones: float | None) -> None:
    random = np.random.default_rng(1)
    pixels = random.uniform(-0.1, 1.4, (20, 30, 3)).astype(np.float32)
    region, valid = Region(0, 0, 30, 20), np.ones((20, 30), np.bool_)
    levels = (0.02, 1.1)
    tile = Tile(region, pixels.copy(), valid)
    encode_photo_tile(tile, PhotoTone(midtones, levels, gains=GAINS, color=WARM), 32)
    expected = pixels * np.array(GAINS, np.float32)
    if midtones is not None:
        expected = ((expected.astype(np.float64) - levels[0]) / (levels[1] - levels[0])).astype(
            np.float32
        )
    expected = color_curve(expected.clip(0, 1), midtones, WARM)
    encode_srgb(expected)
    np.testing.assert_allclose(tile.pixels, expected, atol=1e-6)


@pytest.mark.parametrize("color", (PhotoColor(100, -100), PhotoColor(-100, 100), NEUTRAL_COLOR))
def test_samples_off_the_range_become_black_or_white(color: PhotoColor) -> None:
    """The curve of the weakest channel has a pole at 2.47, which must not be reached."""
    light = np.array((-0.5, 0.0, 1.0, 2.47, 3.0, 10.0), np.float32)
    pixels = np.repeat(np.tile(light, 40)[None, :, None], 3, axis=2)
    valid = np.ones(pixels.shape[:2], np.bool_)
    expected = np.repeat(np.tile(np.where(light < 1, 0, 255), 40)[None, :, None], 3, axis=2)
    tile = Tile(Region(0, 0, 240, 1), pixels.copy(), valid)
    encode_photo_tile(tile, PhotoTone(None, color=color), 8)
    np.testing.assert_array_equal(tile.pixels, expected)
    frame = normalize_tile(Tile(Region(0, 0, 240, 1), pixels, valid), (240, 1), photo=True)
    shown = stretch_rgba(frame, 0.5, preserve_tone=True, color=color)
    np.testing.assert_array_equal(shown[..., :3], expected)
    shown = TonedPicture(frame).rgba(0.5, preserve_tone=True, color=color)
    np.testing.assert_array_equal(shown[..., :3], expected)


@pytest.fixture(scope="module")
def panels(tmp_path_factory: pytest.TempPathFactory) -> list[Path]:
    return write_photo_panels(tmp_path_factory.mktemp("panels"), SPEC)


@pytest.mark.parametrize("neutral", (False, True))
@pytest.mark.parametrize("midtones", (0.3, None))
def test_an_export_shows_the_color_of_the_preview(
    panels: list[Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    midtones: float | None,
    neutral: bool,
) -> None:
    monkeypatch.setenv(CACHE_ENV, "off")  # sample the files, as the export does
    preview = preview_mosaic(panels, SPEC, allow_visual=True)
    path = tmp_path / "photo.tif"
    tone = PhotoTone(midtones, neutral_shadows=neutral, color=WARM)
    render_mosaic(panels, path, SPEC, photo=PhotoExport(tone))
    exported = tifffile.imread(path)[1::3, 1::3, :3]
    frame = normalize_preview(preview)
    if neutral:
        frame = neutral_frame(frame)
    shown = stretch_rgba(frame, midtones or 0.5, preserve_tone=midtones is None, color=WARM)
    covered = preview.tile.valid
    apart = np.abs(shown[covered][:, :3] - np.rint(exported[covered] / 257)).max(axis=-1)
    assert np.percentile(apart, 99.9) <= 1
    fast = TonedPicture(frame).rgba(midtones or 0.5, preserve_tone=midtones is None, color=WARM)
    assert np.abs(fast[covered].astype(int) - shown[covered]).max() <= 1
    plain = stretch_rgba(frame, midtones or 0.5, preserve_tone=midtones is None)
    change = shown[covered].astype(int) - plain[covered]
    assert np.median(change[:, 0]) > 3 and np.median(change[:, 2]) < 0


def test_the_linear_fits_picture_keeps_its_values(panels: list[Path], tmp_path: Path) -> None:
    images = []
    for name, color in (("off", NEUTRAL_COLOR), ("on", WARM)):
        path = tmp_path / f"{name}.fits"
        render_mosaic(panels, path, SPEC, photo=PhotoExport(PhotoTone(0.3, color=color)))
        with fits.open(path) as hdus:
            images.append([np.array(hdus[name].data) for name in ("PRIMARY", "DISPLAY")])
        header = fits.getheader(path)
        assert ("PHOTOTMP" in header) == ("PHOTOTNT" in header) == (name == "on")
    np.testing.assert_array_equal(images[0][0], images[1][0])
    assert (images[0][1] != images[1][1]).any()


def _on_the_sky(folder: Path) -> MosaicProject:
    """The Sky + Ground scene, with its panels placed on the star catalog."""
    project = scene_project(folder, raw=True)
    solution = project.alignment
    assert solution is not None
    ra, dec = np.radians(project.render.center)
    ahead = np.array((np.cos(dec) * np.cos(ra), np.cos(dec) * np.sin(ra), np.sin(dec)))
    down = np.array((np.sin(dec) * np.cos(ra), np.sin(dec) * np.sin(ra), -np.cos(dec)))
    sky = np.stack((np.cross(down, ahead), down, ahead), axis=1)
    anchor = AnchorCheck(0, "wcs-sidecar", True, 0.0)
    frame = replace(
        solution.frames[0], status="anchored", sky_rotation=rotvec(sky), anchors=(anchor,)
    )
    panels = tuple(replace(panel, status="linked") for panel in solution.panels)
    return replace(project, alignment=replace(solution, frames=(frame,), panels=panels))


@pytest.fixture
def scene(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[MosaicProject, MosaicProject, list[int]]:
    """A RAW Sky + Ground project without and with Auto color, whose stars are made up."""
    calls: list[int] = []

    def measured(*args: object, **options: object) -> StarColor:
        calls.append(1)
        return MEASURED

    monkeypatch.setattr(mosaic, "measure_star_color", measured)
    monkeypatch.setenv(CACHE_ENV, str(tmp_path / "decoded"))
    project = _on_the_sky(tmp_path)
    on = replace(project, photo_settings=replace(project.photo_settings, auto_color=True))
    return project, on, calls


def test_preview_and_exports_share_the_gains(
    scene: tuple[MosaicProject, MosaicProject, list[int]], tmp_path: Path
) -> None:
    project, on, calls = scene
    plain = preview_project_layer(project, "composition", JOB)
    assert plain.star_color is None and not calls
    before = step_counts()
    colored = preview_project_layer(on, "composition", JOB)
    steps = step_counts().since(before)
    assert not [item for item in steps.counts if item[1] == "computed" and "ton" in item[0]], (
        "Auto color must reuse the brightness solution"
    )
    assert colored.star_color == MEASURED and calls
    covered = plain.tile.valid & colored.tile.valid
    np.testing.assert_allclose(
        colored.tile.pixels[covered], plain.tile.pixels[covered] * np.array(GAINS), rtol=1e-5
    )
    frame = normalize_preview(colored)
    assert frame.gains == GAINS

    # No tone at all (Preserve Tone) must still get the gains.
    images = {}
    for name, item in (("off", project), ("on", on)):
        path = tmp_path / f"{name}.fits"
        result = render_project_composition_photo(item, path, JOB, tone=None)
        assert result.star_color == (MEASURED if name == "on" else None)
        with fits.open(path) as hdus:
            images[name] = [np.array(hdus[key].data) for key in ("PRIMARY", "DISPLAY")]
        header = fits.getheader(path)
        if name == "on":
            found = [header[key] for key in ("PHOTOGR", "PHOTOGG", "PHOTOGB")]
            np.testing.assert_allclose(found, GAINS)
        else:
            assert "PHOTOGR" not in header
    np.testing.assert_array_equal(images["off"][0], images["on"][0])
    assert (images["off"][1] != images["on"][1]).any()


@pytest.mark.parametrize("midtones", (0.3, None))
def test_an_export_with_gains_shows_the_preview(
    scene: tuple[MosaicProject, MosaicProject, list[int]],
    tmp_path: Path,
    midtones: float | None,
) -> None:
    """Every pixel of a native preview window against the same pixel of the export."""
    _, on, _ = scene
    on = replace(on, photo_color=WARM)
    overview = preview_project_layer(on, "composition", JOB)
    whole = normalize_preview(overview)
    path = tmp_path / "photo.tif"
    render_project_composition_photo(
        on, path, JOB, tone=PhotoTone(midtones, whole.photo_levels, gains=whole.gains)
    )
    exported = tifffile.imread(path)
    width, height = whole.output_size
    assert exported.shape[:2] == (height, width)
    region = Region(width // 2 - 150, height // 2 - 100, 300, 200)
    native = preview_project_layer(on, "composition", JOB, window=region)
    assert native.star_color == MEASURED and native.tile.valid.shape == (200, 300)
    frame = normalize_tile(native.tile, native.output_size, photo=True, levels=whole.tone_levels)
    shown = stretch_rgba(frame, midtones or 0.5, preserve_tone=midtones is None, color=WARM)
    covered = native.tile.valid & (exported[region.slices][..., 3] > 0)
    assert covered.sum() > 20000
    apart = shown[covered][:, :3] - np.rint(exported[region.slices][covered][:, :3] / 257)
    assert np.percentile(np.abs(apart), 99) <= 1


def test_a_project_color_reaches_an_export_without_a_tone(
    scene: tuple[MosaicProject, MosaicProject, list[int]], tmp_path: Path
) -> None:
    project, _, _ = scene
    paths = [tmp_path / "plain.tif", tmp_path / "warm.tif"]
    render_project_composition_photo(project, paths[0], JOB, tone=None)
    warm = replace(project, photo_color=PhotoColor(80, 0))
    render_project_composition_photo(warm, paths[1], JOB, tone=None)
    first, second = (tifffile.imread(path).astype(int) for path in paths)
    middle = (first[..., 3] > 0) & (first[..., 0] > 5000) & (first[..., 0] < 55000)
    assert middle.sum() > 1000
    assert (second[middle][:, 0] > first[middle][:, 0]).all()
    assert (second[middle][:, 2] < first[middle][:, 2]).all()
    np.testing.assert_allclose(second[middle][:, 1], first[middle][:, 1], atol=1)


def test_the_picture_says_why_it_keeps_its_color(tmp_path: Path) -> None:
    settings = PhotoSettings(auto_color=True)
    loose = replace(scene_project(tmp_path, raw=True), photo_settings=settings)
    result = preview_project_layer(loose, "composition", JOB).star_color
    assert result is not None and result.reason == NOT_ALIGNED
    project = _on_the_sky(tmp_path)
    on = replace(project, photo_settings=settings)
    result = preview_project_layer(on, "composition", JOB).star_color
    assert result is not None and result.gains is None and result.reason == NO_CATALOG
    off = replace(on, photo_settings=replace(settings, brightness="off"))
    result = preview_project_layer(off, "composition", JOB).star_color
    assert result is not None and result.reason == NOT_STANDARD


def _project(folder: Path) -> MosaicProject:
    paths = write_photo_panels(folder, SPEC)
    panels = tuple(ProjectPanel(FileReference.capture(path)) for path in paths)
    return MosaicProject(panels, render=SPEC, auto_frame_preview=False)


def test_a_project_keeps_its_color(tmp_path: Path) -> None:
    project = _project(tmp_path)
    path = tmp_path / "color.astromosaic"
    save_project(path, project)
    old = json.loads(path.read_text("utf-8"))
    assert old["version"] < 23  # an unused setting does not lock out older versions
    for changed in (
        replace(project, photo_color=WARM),
        replace(project, photo_settings=PhotoSettings(auto_color=True)),
    ):
        save_project(path, changed, replace_existing=True)
        data = json.loads(path.read_text("utf-8"))
        assert data["version"] == 23 and load_project(path) == changed
        path.write_text(json.dumps({**data, "version": 22}), "utf-8")
        with pytest.raises(ValueError):
            load_project(path)
        both = replace(changed, render=replace(changed.render, stretch_limit=4.5))
        save_project(path, both, replace_existing=True)
        assert json.loads(path.read_text("utf-8"))["version"] == 24 and load_project(path) == both
    for bad in ({"color": {"temperature": 200}}, {"color": 3}, {"auto_color": "yes"}):
        path.write_text(json.dumps({**data, "photo": {**data["photo"], **bad}}), "utf-8")
        with pytest.raises(ValueError):
            load_project(path)


def test_the_command_line_saves_and_reports_the_color(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source, chosen, kept = (tmp_path / f"{name}.astromosaic" for name in ("a", "b", "c"))
    save_project(source, _project(tmp_path))
    options = ["--auto-color", "--temperature", "30", "--tint", "-5"]
    assert cli_main(["project", "set-photo", str(source), "-o", str(chosen), *options]) == 0
    project = load_project(chosen)
    assert project.photo_settings.auto_color and project.photo_color == PhotoColor(30, -5)
    assert (
        cli_main(
            ["project", "set-photo", str(chosen), "-o", str(kept), "--no-auto-color", "--tint", "0"]
        )
        == 0
    )
    project = load_project(kept)
    assert not project.photo_settings.auto_color and project.photo_color == PhotoColor(30, 0)
    bad = tmp_path / "bad.astromosaic"
    assert cli_main(["project", "set-photo", str(source), "-o", str(bad), "--tint", "101"]) != 0
    assert not bad.exists()


@pytest.mark.skipif(
    os.environ.get("ASTROMOSAIC_TEST_OPENGL") != "1",
    reason="Set ASTROMOSAIC_TEST_OPENGL=1 on a native desktop with OpenGL 3.3.",
)
@pytest.mark.parametrize("scene", (True, False))
def test_opengl_shows_the_colors_of_the_cpu(panels: list[Path], scene: bool) -> None:
    """The scene holds raw light, so its shader applies the gains; other frames have them."""
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QApplication

    from astromosaic.ui.sky_viewport import SkyViewport

    app = QGuiApplication.instance() or QApplication([])
    if not isinstance(app, QApplication) or app.platformName() in {"minimal", "offscreen"}:
        pytest.skip("Widgets need a QApplication with OpenGL.")
    preview = preview_mosaic(panels, SPEC, allow_visual=True, gpu_scene=scene)
    gained = replace(preview.tile, pixels=preview.tile.pixels * np.array(GAINS, np.float32))
    frame = normalize_preview(replace(preview, tile=gained, star_color=MEASURED))
    plain = normalize_preview(preview)
    height, width = frame.rgba.shape[:2]
    rows, columns = np.mgrid[8 : height - 8 : 11, 8 : width - 8 : 13].reshape(2, -1)
    inside = [
        frame.rgba[y - 6 : y + 7, x - 6 : x + 7, 3].all()
        for y, x in zip(rows, columns, strict=True)
    ]
    rows, columns = rows[inside], columns[inside]
    toned = neutral_frame(frame)  # on in a new window
    viewport = SkyViewport(use_gpu=True)
    viewport.resize(900, 640)
    if len(screens := QGuiApplication.screens()) > 1:
        viewport.move(screens[1].availableGeometry().topLeft())
    try:
        viewport.show()
        viewport.set_frame(frame)
        view = viewport.gpu_view
        assert view is not None
        for index, preserve in enumerate((False, True)):
            viewport.set_tone_index(index)
            midtones = viewport.midtones.value() / 100
            for color in (WARM, NEUTRAL_COLOR):
                viewport.set_photo_color(color)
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
                shown = np.array([(p.red(), p.green(), p.blue()) for p in points])
                expected = stretch_rgba(toned, midtones, preserve_tone=preserve, color=color)
                apart = np.abs(shown - expected[rows, columns, :3].astype(int)).max(axis=-1)
                assert len(apart) > 300 and np.percentile(apart, 98) <= 6
        assert view.scene_active == scene
        assert plain.gains is None
    finally:
        viewport.close()
        viewport.release_opengl()
        viewport.deleteLater()
        app.processEvents()
