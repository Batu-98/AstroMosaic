"""Native checks of the R4a GPU compositor against the CPU warp and visual sampling."""

from __future__ import annotations

import os
from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import Path
from threading import Event, Timer
from time import monotonic, sleep
from typing import TYPE_CHECKING, Literal

import numpy as np
import pytest
from mosaic_reference import CENTER, SCALE_ARCSEC
from numpy.typing import NDArray
from photo_reference import write_photo_panels
from scipy.ndimage import binary_dilation, binary_erosion, maximum_filter, minimum_filter
from scipy.signal import fftconvolve
from warp_reference import (
    _geometry,
    _output,
    _wide_sip_panel,
    detail_scene,
    exact_cell_center,
)

from astromosaic.core import Region, Tile
from astromosaic.geometry import PanelGeometry, sky_output_wcs
from astromosaic.geometry.node_grid import PanelNodeGrid
from astromosaic.geometry.warp import TileWarp
from astromosaic.photometry import PanelCorrection, SkyWeight, TonalTerms
from astromosaic.pipeline.feather import feather_weight
from astromosaic.pipeline.gpu_scene import GpuLevel, build_detail, detail_request
from astromosaic.pipeline.mosaic import SCENE_NODE_SPACING, RenderSpec, preview_mosaic
from astromosaic.resampling import sample_visual, source_window

pytest.importorskip("PySide6")

if os.environ.get("ASTROMOSAIC_TEST_OPENGL") != "1":
    pytest.skip(
        "Set ASTROMOSAIC_TEST_OPENGL=1 on a native desktop with OpenGL 3.3.",
        allow_module_level=True,
    )

from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from astromosaic.ui.gpu_mosaic import (  # noqa: E402
    GpuMosaicCompositor,
    GpuMosaicUnavailable,
    GpuPanel,
    offscreen_compositor,
)

if TYPE_CHECKING:
    from astromosaic.display import DisplayFrame
    from astromosaic.ui.preview_gl import OpenGLPreview
    from astromosaic.ui.sky_viewport import SkyViewport

COORDINATE_TOLERANCE = 0.05  # source pixels (R4a acceptance)


@pytest.fixture(scope="module")
def compositor() -> Iterator[GpuMosaicCompositor]:
    if QGuiApplication.instance() is None:
        QApplication([])
    if QGuiApplication.platformName() in {"minimal", "offscreen"}:
        pytest.skip("The Qt platform has no OpenGL.")
    try:
        with offscreen_compositor() as opened:
            yield opened
    except GpuMosaicUnavailable as error:
        pytest.skip(str(error))


def _blank(factor: int, size: tuple[int, int]) -> tuple[NDArray[np.float32], NDArray[np.bool_]]:
    shape = (-(-size[1] // factor), -(-size[0] // factor))
    return np.zeros((*shape, 3), np.float32), np.ones(shape, np.bool_)


def _check_coordinates(
    compositor: GpuMosaicCompositor,
    target: PanelGeometry,
    panel: PanelGeometry,
    source_size: tuple[int, int],
    region: Region,
    scale: tuple[float, float] = (1.0, 1.0),
    shift: tuple[float, float] = (0.0, 0.0),
) -> int:
    grid = PanelNodeGrid.build(target, panel, region, scale, shift=shift)
    pixels, valid = _blank(16, source_size)
    compositor.set_panels([GpuPanel(pixels, valid, 16, source_size, grid)])
    drawn = compositor.render(
        (region.width, region.height), (region.x, region.y), mode="coordinates"
    ).reshape(-1, 4)
    warp = TileWarp.from_region(target, region, scale, always=True)
    assert warp is not None
    x, y, usable = warp.in_panel(panel, shift)
    mapped = drawn[:, 2] == 1.0
    np.testing.assert_array_equal(mapped, usable)
    error = np.hypot(drawn[mapped, 0] - x[usable], drawn[mapped, 1] - y[usable])
    assert float(error.max(initial=0.0)) <= COORDINATE_TOLERANCE
    return int(mapped.sum())


def test_gpu_coordinates_match_cpu_warp_on_reduced_and_detail_views(
    compositor: GpuMosaicCompositor,
) -> None:
    panel = _wide_sip_panel()
    size = (9600, 6400)
    target = _output(panel, "ZEA", size)
    # A reduced overview of the whole grid, then a 1:1 detail window.
    assert (
        _check_coordinates(
            compositor, target, panel, (6000, 4000), Region(0, 0, 400, 267), (24.0, 6400 / 267)
        )
        > 50_000
    )
    assert (
        _check_coordinates(
            compositor, target, panel, (6000, 4000), Region(4100, 3050, 320, 200), shift=(0.3, -0.2)
        )
        == 320 * 200
    )


def test_a_close_view_reaches_the_first_output_pixels(compositor: GpuMosaicCompositor) -> None:
    """The output begins half a raster pixel before the first position of the node grid."""
    panel = _wide_sip_panel()
    target = _output(panel, "ZEA", (1600, 1600))
    region, scale = Region(0, 0, 100, 100), (16.0, 16.0)
    grid = PanelNodeGrid.build(target, panel, region, scale, spacing=SCENE_NODE_SPACING)
    assert not len(grid.overrides)  # a detail grid would serve those
    pixels, valid = _blank(16, (6000, 4000))
    compositor.set_panels([GpuPanel(pixels, valid, 16, (6000, 4000), grid)])
    warp = TileWarp.from_region(target, Region(0, 0, 1600, 1600), always=True)
    assert warp is not None
    checked = 0
    for x, y in ((0, 0), (800, 0), (0, 800), (1576, 1576)):
        origin = ((x + 0.5) / 16 - 0.5, (y + 0.5) / 16 - 0.5)
        drawn = compositor.render((24, 24), origin, (1 / 16, 1 / 16), mode="coordinates")
        columns, rows = np.meshgrid(np.arange(x, x + 24.0), np.arange(y, y + 24.0))
        true_x, true_y, usable = warp.exact(panel, columns.ravel(), rows.ravel(), (0.0, 0.0))
        drawn = drawn.reshape(-1, 4)
        inside = usable & (true_x > 0) & (true_x < 5999) & (true_y > 0) & (true_y < 3999)
        checked += int(inside.sum())
        assert (drawn[inside, 2] == 1).all()
        error = np.hypot(drawn[inside, 0] - true_x[inside], drawn[inside, 1] - true_y[inside])
        assert float(error.max(initial=0.0)) <= COORDINATE_TOLERANCE
    assert checked == 4 * 24 * 24


def test_gpu_coordinates_follow_domain_edge_overrides(compositor: GpuMosaicCompositor) -> None:
    region = Region(0, 0, 256, 256)
    target = _geometry(
        sky_output_wcs((10.0, 40.0), (256, 256), 4100.0, 0.0, region, projection="ZEA")
    )
    panel = _geometry(
        sky_output_wcs((10.0, 40.0), (256, 256), 4300.0, 31.0, region, projection="ZEA")
    )
    grid = PanelNodeGrid.build(target, panel, region)
    assert len(grid.overrides) and (grid.cells < 0).any()
    assert _check_coordinates(compositor, target, panel, (256, 256), region) > 20_000


@dataclass(frozen=True)
class _Panel:
    geometry: PanelGeometry
    pixels: NDArray[np.float32]  # level 0
    valid: NDArray[np.bool_]
    weight: float
    correction: PanelCorrection | None


def _panel(
    center: tuple[float, float],
    rotation: float,
    size: tuple[int, int],
    channels: int,
    weight: float,
    correction: PanelCorrection | None,
    hole: bool,
) -> _Panel:
    region = Region(0, 0, *size)
    geometry = _geometry(sky_output_wcs(center, size, 31.0, rotation, region, projection="TAN"))
    y, x = np.mgrid[0 : size[1], 0 : size[0]].astype(np.float64)
    planes = [0.4 + 0.2 * np.sin(x / 37 + k) * np.cos(y / 29 - k) for k in range(channels)]
    pixels = np.stack(planes, axis=-1).astype(np.float32)
    valid = np.ones(size[::-1], np.bool_)
    if hole:
        valid &= np.hypot(x - 0.4 * size[0], y - 0.5 * size[1]) > 23
    pixels = pixels if channels == 3 else pixels[..., 0]
    return _Panel(geometry, pixels, valid, weight, correction)


def _level(panel: _Panel, factor: int) -> tuple[NDArray[np.float32], NDArray[np.bool_]]:
    if factor == 1:
        return panel.pixels, panel.valid
    height, width = (s // factor for s in panel.valid.shape)
    blocks = panel.valid[: height * factor, : width * factor].reshape(height, factor, width, factor)
    valid = blocks.all(axis=(1, 3))
    data = panel.pixels[: height * factor, : width * factor]
    data = data.reshape(height, factor, width, factor, *data.shape[2:]).mean(axis=(1, 3))
    return data.astype(np.float32), valid


def _cpu(
    target: PanelGeometry,
    panels: list[_Panel],
    factor: int,
    region: Region,
    scale: tuple[float, float],
    feather: float = 0.0,
) -> tuple[NDArray[np.float64], NDArray[np.bool_], NDArray[np.bool_]]:
    """Blend as the CPU visual preview; also return the band along each panel's edge."""
    warp = TileWarp.from_region(target, region, scale, always=True)
    assert warp is not None
    count = region.width * region.height
    numerator, denominator = np.zeros((count, 3)), np.zeros(count)
    edges = np.zeros((region.height, region.width), np.bool_)
    for panel in panels:
        px, py, usable = warp.in_panel(panel.geometry)
        pixels, valid = _level(panel, factor)
        offset = (factor - 1) / 2
        window = source_window(
            (px - offset) / factor, (py - offset) / factor, usable, valid.shape[1], valid.shape[0]
        )
        if window is None:
            continue
        rows, columns = window.region.slices
        tile = Tile(window.region, pixels[rows, columns].copy(), valid[rows, columns].copy())
        sampled = sample_visual(tile, window)
        assert sampled is not None
        indices, samples = sampled
        values = samples.astype(np.float64).reshape(indices.size, -1)
        if panel.correction is not None:
            height, width = panel.valid.shape
            panel.correction.apply(values, px[indices, None], py[indices, None], width, height)
        height, width = panel.valid.shape
        weight = panel.weight * feather_weight(px[indices], py[indices], width, height, feather)
        numerator[indices] += weight[:, None] * values
        denominator[indices] += weight
        mask = np.zeros(count, np.bool_)
        mask[indices] = True
        mask = mask.reshape(edges.shape)
        edges |= (binary_dilation(mask) & ~mask) | (mask & binary_dilation(~mask))
    covered = denominator > 0
    numerator[covered] /= denominator[covered, None]
    shape = (region.height, region.width)
    return numerator.reshape(*shape, 3), covered.reshape(shape), edges


_TONAL_TERMS = TonalTerms(
    gain=(1.1, 0.9, 1.05),
    offset=(0.01, -0.02, 0.005),
    gradient=(
        (0.02, 0.01, -0.01),
        (-0.01, 0.02, 0.0),
        (0.005, 0.0, 0.0),
        (0.0, 0.004, 0.0),
        (0.0, 0.0, -0.006),
    ),
    vignetting=((-0.3, -0.35, -0.2), (-0.1, -0.05, -0.12), (0.02, 0.01, 0.03)),
    center=(121.0, 101.0),
    radius=float(np.hypot(240, 210) / 2),
)
_TONAL = PanelCorrection(tonal=_TONAL_TERMS)
# A foreground over the lower left of the panel: the offsets and gradients fade out there.
_SKY_GRID = np.clip(
    255 * (np.add.outer(np.arange(27) / 26, np.arange(30) / 29) - 0.5), 0, 255
).astype(np.uint8)
_TONAL_SKY = PanelCorrection(tonal=replace(_TONAL_TERMS, sky=SkyWeight(_SKY_GRID, 8)))


@pytest.mark.parametrize("feather", [0.0, 40.0])
@pytest.mark.parametrize("tonal", ["none", "terms", "sky"])
@pytest.mark.parametrize("factor", [1, 2])
@pytest.mark.parametrize("channels", [3, 1])
def test_gpu_blend_matches_cpu_visual_path(
    compositor: GpuMosaicCompositor, factor: int, channels: int, tonal: str, feather: float
) -> None:
    size = (420, 300)
    region = Region(0, 0, *size)
    target = _geometry(sky_output_wcs((150.0, 20.0), size, 31.0, 0.0, region, projection="TAN"))
    panels = [
        _panel((149.96, 20.01), 7.0, (256, 200), channels, 1.0, None, hole=True),
        _panel(
            (150.05, 19.99),
            -4.0,
            (240, 210),
            channels,
            2.0,
            {"terms": _TONAL, "sky": _TONAL_SKY}.get(
                tonal, PanelCorrection(gain=1.1, background=(0.01, 0.02, -0.015))
            ),
            hole=False,
        ),
    ]
    gpu_panels = []
    for panel in panels:
        pixels, valid = _level(panel, factor)
        grid = PanelNodeGrid.build(target, panel.geometry, region)
        height, width = panel.valid.shape
        gpu_panels.append(
            GpuPanel(
                pixels,
                valid,
                factor,
                (width, height),
                grid,
                panel.weight,
                panel.correction,
                feather=feather,
            )
        )
    compositor.set_panels(gpu_panels)
    assert compositor.texture_bytes > 0
    drawn = compositor.render(size, (0, 0))
    covered = drawn[..., 3] > 0
    expected, expected_covered, edges = _cpu(target, panels, factor, region, (1.0, 1.0), feather)

    # Coverage agrees except along a one-pixel band at each panel's edge, where
    # OpenCV's 1/32 px position rounding can add or drop a sample.
    assert not ((covered != expected_covered) & ~edges).any()
    assert expected_covered.sum() > 0.4 * expected_covered.size

    # Inside those bands the same panels contribute, so the blends agree.
    both = covered & expected_covered & ~edges
    values = drawn[..., :3][both] / drawn[..., 3][both, None]
    reference = expected[both]
    if channels == 1:
        values, reference = values[:, :1], reference[:, :1]
    # sample_visual rounds positions to 1/32 px; the data change by < 0.011 per px.
    assert float(np.abs(values - reference).max()) < 5e-4


def test_gpu_scene_matches_the_cpu_photo_preview(
    compositor: GpuMosaicCompositor, tmp_path: Path
) -> None:
    spec = RenderSpec(CENTER, (1500, 900), SCALE_ARCSEC)
    preview = preview_mosaic(
        write_photo_panels(tmp_path, spec), spec, allow_visual=True, gpu_scene=True
    )
    scene = preview.gpu_scene
    assert scene is not None
    compositor.set_panels(scene.panels)
    drawn = compositor.render(scene.raster_size, (0.0, 0.0))
    covered = drawn[..., 3] > 0
    tile = preview.tile
    edges = binary_dilation(tile.valid) ^ binary_erosion(tile.valid)
    assert not ((covered != tile.valid) & ~edges).any()
    inside = covered & binary_erosion(tile.valid, iterations=3)
    values = drawn[..., :3][inside] / drawn[..., 3][inside, None]
    # Seams are excluded above; elsewhere the same level and correction are sampled.
    error = np.abs(values - tile.pixels[inside])
    assert float(np.percentile(error, 99)) < 2e-3


def _matches_cpu(viewport: SkyViewport, view: OpenGLPreview, frame: DisplayFrame) -> int:
    """Compare interior screen pixels with the CPU stretch of the frame; count the checks."""
    from astromosaic.display import stretch_rgba
    from astromosaic.ui.preview_gl import BACKGROUND_RGB

    for _ in range(5):
        QApplication.processEvents()
    image = view.grabFramebuffer()
    rect = viewport.image_rect()
    expected = stretch_rgba(frame, viewport.midtones.value() / 100, preserve_tone=True)
    ratio = image.width() / view.width()
    width, height = frame.size
    checked = 0
    inside = binary_erosion(frame.rgba[..., 3] > 0, iterations=2)
    for row in range(4, height - 4, 23):
        for col in range(4, width - 4, 29):
            if not inside[row, col]:
                continue
            x = (rect.x() + rect.width() * (col + 0.5) / width) * ratio
            y = (rect.y() + rect.height() * (row + 0.5) / height) * ratio
            if not (0 <= x < image.width() and 0 <= y < image.height()):
                continue
            color = image.pixelColor(int(x), int(y))
            actual = (color.red(), color.green(), color.blue())
            assert actual != BACKGROUND_RGB
            # The GPU samples the panels at the screen pixel, not the frame's center.
            np.testing.assert_allclose(actual, expected[row, col, :3], atol=6, rtol=0)
            checked += 1
    return checked


def test_desktop_viewport_composites_the_scene_and_falls_back(
    compositor: GpuMosaicCompositor, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from PySide6.QtCore import QPointF

    from astromosaic.display import normalize_preview
    from astromosaic.ui import preview_gl
    from astromosaic.ui.sky_viewport import SkyViewport

    if not isinstance(QGuiApplication.instance(), QApplication):
        pytest.skip("Widgets need a QApplication.")
    spec = RenderSpec(CENTER, (1500, 900), SCALE_ARCSEC)
    preview = preview_mosaic(
        write_photo_panels(tmp_path, spec), spec, allow_visual=True, gpu_scene=True
    )
    frame = normalize_preview(preview)
    assert frame.gpu_scene is not None
    viewport = SkyViewport(use_gpu=True)
    viewport.set_neutral_shadows(False)  # the CPU reference below keeps the shadows
    viewport.resize(900, 640)
    screens = QGuiApplication.screens()
    if len(screens) > 1:
        viewport.move(screens[1].availableGeometry().topLeft())

    def check_against_cpu(view: OpenGLPreview) -> int:
        return _matches_cpu(viewport, view, frame)

    try:
        viewport.show()
        # The plain OpenGL display of the CPU frame is the reference.
        viewport.set_frame(replace(frame, gpu_scene=None))
        viewport.tone_box.setCurrentIndex(1)
        plain_view = viewport.gpu_view
        assert plain_view is not None and check_against_cpu(plain_view) > 100
        assert not plain_view.scene_active
        viewport.set_frame(frame)
        viewport.tone_box.setCurrentIndex(1)
        view = viewport.gpu_view
        assert view is not None
        assert check_against_cpu(view) > 100
        assert view.scene_active and view.texture_bytes > 0
        QApplication.processEvents()  # the readout follows the paint through a queued signal
        resources = view.gpu_resources
        assert resources is not None and resources.texture_bytes == view.texture_bytes
        assert resources.panels == len(frame.gpu_scene.panels) and resources.base_bytes > 0
        readout = viewport._backend.text()
        assert "GPU mosaic" in readout and "MiB /" in readout
        assert resources.renderer and resources.renderer in viewport._backend.toolTip()

        # Zoom and pan only change uniforms; time repaints including GPU work.
        view.measure_frames = True
        center = QPointF(view.width() / 2, view.height() / 2)
        for step in range(60):
            viewport._zoom_at(0.25 if step < 30 else -0.25, center)
            view.update()
            QApplication.processEvents()
        times = np.array(view.frame_seconds)
        assert times.size >= 50
        assert float(np.percentile(times, 95)) < 0.033, times
        viewport.fit()
        assert check_against_cpu(view) > 100

        viewport.set_frame(None)
        assert view.texture_bytes == 0 and view.gpu_resources is None

        # A compositor failure keeps the CPU frame on OpenGL.
        def unavailable(*args: object, **kwargs: object) -> None:
            raise GpuMosaicUnavailable("forced failure")

        monkeypatch.setattr(preview_gl, "GpuMosaicCompositor", unavailable)
        viewport.set_frame(frame)
        assert check_against_cpu(view) > 100
        assert not view.scene_active and view.scene_reason == "forced failure"
        assert viewport.backend == "OpenGL" and not viewport.gpu_scene_enabled
    finally:
        viewport.close()
        viewport.release_opengl()
        viewport.deleteLater()


@pytest.mark.parametrize("failure", ["allocation", "render"])
def test_desktop_viewport_falls_back_on_gpu_failures(
    compositor: GpuMosaicCompositor,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure: Literal["allocation", "render"],
) -> None:
    """A texture allocation or render failure shows the CPU frame and frees GPU memory."""
    from astromosaic.display import normalize_preview
    from astromosaic.ui.sky_viewport import SkyViewport

    if not isinstance(QGuiApplication.instance(), QApplication):
        pytest.skip("Widgets need a QApplication.")
    spec = RenderSpec(CENTER, (1500, 900), SCALE_ARCSEC)
    preview = preview_mosaic(
        write_photo_panels(tmp_path, spec), spec, allow_visual=True, gpu_scene=True
    )
    frame = normalize_preview(preview)
    assert frame.gpu_scene is not None
    calls = {"count": 0}
    if failure == "allocation":
        texture = GpuMosaicCompositor._texture

        def fail_late(self: GpuMosaicCompositor, *args: object) -> object:
            calls["count"] += 1
            if calls["count"] > 4:  # after the first panel's geometry and base level
                raise GpuMosaicUnavailable("OpenGL could not allocate a mosaic texture.")
            return texture(self, *args)  # type: ignore[arg-type]

        monkeypatch.setattr(GpuMosaicCompositor, "_texture", fail_late)
    else:

        def fail_render(self: GpuMosaicCompositor, *args: object) -> None:
            calls["count"] += 1
            raise GpuMosaicUnavailable("OpenGL mosaic render failed (0x0505).")

        monkeypatch.setattr(GpuMosaicCompositor, "accumulate", fail_render)
    viewport = SkyViewport(use_gpu=True)
    viewport.set_neutral_shadows(False)  # the CPU reference below keeps the shadows
    viewport.resize(900, 640)
    screens = QGuiApplication.screens()
    if len(screens) > 1:
        viewport.move(screens[1].availableGeometry().topLeft())
    try:
        viewport.show()
        viewport.set_frame(frame)
        viewport.tone_box.setCurrentIndex(1)
        view = viewport.gpu_view
        assert view is not None
        assert _matches_cpu(viewport, view, frame) > 100
        assert calls["count"] > 0
        assert not view.scene_active and view.texture_bytes == 0
        assert view.gpu_resources is None and view.scene_reason
        assert viewport.backend == "OpenGL" and not viewport.gpu_scene_enabled
        # Later frames keep the CPU display without retrying the failed compositor.
        before = calls["count"]
        viewport.set_frame(replace(frame))
        assert _matches_cpu(viewport, view, frame) > 100
        assert calls["count"] == before and not view.scene_active
    finally:
        viewport.close()
        viewport.release_opengl()
        viewport.deleteLater()


def test_software_renderers_are_rejected() -> None:
    from astromosaic.ui.gpu_mosaic import software_renderer

    for name in ("llvmpipe (LLVM 15.0.7, 256 bits)", "GDI Generic", "Google SwiftShader"):
        assert software_renderer(name)
    for name in ("NVIDIA GeForce RTX 4070/PCIe/SSE2", "AMD Radeon RX 7800 XT", "Intel(R) Arc(TM)"):
        assert not software_renderer(name)


def _paged_scene(
    factor: int,
) -> tuple[PanelGeometry, Region, list[_Panel], list[GpuPanel], list[GpuPanel]]:
    """The two-panel blend as (base at ``factor`` with level 0 paged) and (level 0 only)."""
    size = (420, 300)
    region = Region(0, 0, *size)
    target = _geometry(sky_output_wcs((150.0, 20.0), size, 31.0, 0.0, region, projection="TAN"))
    panels = [
        _panel((149.96, 20.01), 7.0, (256, 200), 3, 1.0, None, hole=True),
        _panel(
            (150.05, 19.99),
            -4.0,
            (240, 210),
            3,
            2.0,
            PanelCorrection(gain=1.1, background=(0.01, 0.02, -0.015)),
            hole=False,
        ),
    ]
    paged, direct = [], []
    for panel in panels:
        grid = PanelNodeGrid.build(target, panel.geometry, region)
        height, width = panel.valid.shape
        coarse, coarse_valid = _level(panel, factor)
        common = ((width, height), grid, panel.weight, panel.correction, 1.0)
        finer = (GpuLevel(1, panel.pixels, panel.valid),)
        paged.append(GpuPanel(coarse, coarse_valid, factor, *common, finer))
        direct.append(GpuPanel(panel.pixels, panel.valid, 1, *common))
    return target, region, panels, paged, direct


def test_paged_level_draws_exactly_like_one_texture(
    compositor: GpuMosaicCompositor, monkeypatch: pytest.MonkeyPatch
) -> None:
    from astromosaic.ui import gpu_mosaic

    _, region, _, paged, direct = _paged_scene(4)
    size = (region.width, region.height)
    compositor.make_current()
    context = compositor.context
    small = GpuMosaicCompositor(context, page_size=64)
    try:
        small.set_panels(direct)
        reference = small.render(size, (0.0, 0.0))
        # One page per draw: the view refines from the base level over several frames.
        monkeypatch.setattr(gpu_mosaic, "UPLOAD_SECONDS", 0.0)
        small.set_panels(paged)
        first = small.render(size, (0.0, 0.0))
        assert not small.complete and small.drawn_factors == (4, 4)
        # Pages are read on the loader thread and uploaded one per draw.
        deadline = monotonic() + 30
        while not small.complete:
            drawn = small.render(size, (0.0, 0.0))
            assert monotonic() < deadline
            sleep(0.001)
        assert small.drawn_factors == (1, 1) and small.page_count > 2
        # Page ownership adds every sample once: the paged level equals one texture.
        np.testing.assert_array_equal(drawn, reference)
        assert not np.array_equal(first, reference)

        # Zoomed out to the base level, no pages are needed and the base draws again.
        overview = small.render((105, 75), (1.5, 1.5), (4.0, 4.0))
        assert small.complete and small.drawn_factors == (4, 4)
        assert np.isfinite(overview).all()
    finally:
        small.release()


def test_texture_budget_keeps_the_base_level_and_releases_pages(
    compositor: GpuMosaicCompositor,
) -> None:
    _, region, _, paged, _ = _paged_scene(4)
    size = (region.width, region.height)
    compositor.make_current()
    context = compositor.context
    probe = GpuMosaicCompositor(context, page_size=64)
    probe.set_panels(paged)
    resident = probe.texture_bytes
    probe.release()
    # Room for the base levels and grids plus one page: the view stays on the base level
    # without asking for another frame.
    tight = GpuMosaicCompositor(context, page_size=64, texture_budget=resident + 64 * 64 * 13)
    try:
        tight.set_panels(paged)
        tight.render(size, (0.0, 0.0), refine=True)
        assert tight.complete and 4 in tight.drawn_factors
        assert tight.texture_bytes <= tight.texture_budget
        resources = tight.resources()
        assert resources.texture_bytes == tight.texture_bytes
        assert resources.budget == tight.texture_budget and resources.pages == tight.page_count
        assert resources.base_bytes + resources.geometry_bytes == resident
        # Switching scenes releases every page.
        for _ in range(20):
            tight.set_panels(paged)
            tight.render(size, (0.0, 0.0), refine=True)
        tight.set_panels(paged)
        assert tight.page_count == 0 and tight.texture_bytes == resident
    finally:
        tight.release()


def test_default_budget_is_90_percent_of_dedicated_video_memory(
    compositor: GpuMosaicCompositor,
) -> None:
    from astromosaic.ui.gpu_mosaic import DEFAULT_TEXTURE_BUDGET

    memory = compositor.video_memory
    if memory is None:
        assert compositor.texture_budget == DEFAULT_TEXTURE_BUDGET
        assert compositor.budget_for(0.5) == DEFAULT_TEXTURE_BUDGET
    else:
        assert compositor.texture_budget == int(memory * 0.9)
        assert compositor.budget_for(0.5) == int(memory * 0.5)
        assert compositor.budget_for(2.0) == int(memory * 0.95)  # clamped to the range
        assert compositor.budget_for(0.0) == int(memory * 0.1)


def test_lower_vram_share_releases_pages_now(compositor: GpuMosaicCompositor) -> None:
    _, region, _, paged, _ = _paged_scene(4)
    size = (region.width, region.height)
    compositor.make_current()
    pages = GpuMosaicCompositor(compositor.context, page_size=64, texture_budget=1 << 40)
    try:
        pages.set_panels(paged)
        resident = pages.texture_bytes
        for _ in range(20):
            pages.render(size, (0.0, 0.0), refine=True)
        assert pages.page_count > 0
        pages.video_memory = 10 * resident  # a known memory size for the share
        pages.set_vram_share(0.1)
        assert pages.texture_budget == resident
        assert pages.page_count == 0 and pages.texture_bytes == resident
    finally:
        pages.release()


def test_detail_grids_make_close_views_exact(compositor: GpuMosaicCompositor) -> None:
    scene, panel = detail_scene(levels=True)
    assert scene.target is not None
    x, y = exact_cell_center(scene)
    visible = Region(x - 160, y - 100, 320, 200)
    sx, sy = scene.raster_scale

    def view(region: Region, mode: Literal["color", "coordinates"]) -> NDArray[np.float32]:
        # Framebuffer pixel (i, j) shows output pixel (region.x + i, region.y + j).
        origin = ((region.x + 0.5) / sx - 0.5, (region.y + 0.5) / sy - 0.5)
        size = (region.width, region.height)
        return compositor.render(size, origin, (1 / sx, 1 / sy), mode=mode).reshape(-1, 4)

    def exact(region: Region) -> tuple[NDArray[np.float64], ...]:
        warp = TileWarp.from_region(scene.target, region, always=True)  # type: ignore[arg-type]
        assert warp is not None
        return warp.in_panel(panel)

    compositor.set_panels(scene.panels)
    ex, ey, usable = exact(visible)
    # The overview grid holds one source position per raster pixel in exact cells.
    coarse = view(visible, "coordinates")
    mapped = (coarse[:, 2] == 1.0) & usable
    assert np.hypot(coarse[mapped, 0] - ex[mapped], coarse[mapped, 1] - ey[mapped]).max() > 1.0

    request = detail_request(scene, visible, 1.0)
    assert request is not None
    detail = build_detail(scene, *request)
    before = compositor.texture_bytes
    compositor.set_detail(detail)
    assert compositor.detail is detail and compositor.texture_bytes > before
    assert compositor.resources().detail_bytes == compositor.texture_bytes - before
    fine = view(visible, "coordinates")
    mapped = fine[:, 2] == 1.0
    np.testing.assert_array_equal(mapped, usable)
    error = np.hypot(fine[mapped, 0] - ex[mapped], fine[mapped, 1] - ey[mapped])
    assert float(error.max()) <= COORDINATE_TOLERANCE

    # A wider view crosses the detail window: each pixel is drawn once, without gaps.
    wide = Region(x - 1200, y - 700, 2400, 1400)
    alpha = view(wide, "color")[:, 3].reshape(wide.height, wide.width)
    assert set(np.unique(alpha).tolist()) <= {0.0, 1.0}
    wx, wy, mapped = exact(wide)
    width, height = scene.panels[0].source_size
    covered = mapped & (wx > 0) & (wx < width - 1) & (wy > 0) & (wy < height - 1)
    # Away from the level-16 support band at the detector edge.
    interior = binary_erosion(covered.reshape(wide.height, wide.width), iterations=40)
    rows, columns = np.indices(interior.shape)
    window = detail.window  # detail raster indices are output pixels at step 1
    inside = (
        (columns + wide.x >= window.x)
        & (columns + wide.x < window.x + window.width)
        & (rows + wide.y >= window.y)
        & (rows + wide.y < window.y + window.height)
    )
    assert (interior & inside).sum() > 50_000 and (interior & ~inside).sum() > 50_000
    assert (alpha[interior] == 1.0).all()

    compositor.set_panels(scene.panels)
    assert compositor.detail is None and compositor.texture_bytes == before
    assert compositor.resources().detail_bytes == 0


# --- the two-layer compositor of a Sky + Ground project (S3) -------------------------------

_LAYER_SIZE = (420, 300)


def _layer_panels(
    target: PanelGeometry,
) -> tuple[list[_Panel], list[_Panel], list[GpuPanel]]:
    """Two sky panels and one ground panel whose valid part is the lower half."""
    region = Region(0, 0, *_LAYER_SIZE)
    sky = [
        _panel((149.96, 20.01), 7.0, (256, 200), 3, 1.0, None, hole=True),
        _panel((150.05, 19.99), -4.0, (240, 210), 3, 2.0, None, hole=False),
    ]
    ground = _panel((150.0, 19.93), 2.0, (300, 220), 3, 1.0, PanelCorrection(gain=0.8), False)
    rows = np.arange(ground.valid.shape[0])[:, None]
    ground = replace(ground, valid=ground.valid & (rows > 90))
    gpu = []
    for layer, panel in [(0, sky[0]), (0, sky[1]), (1, ground)]:
        pixels, valid = _level(panel, 1)
        grid = PanelNodeGrid.build(target, panel.geometry, region)
        height, width = panel.valid.shape
        gpu.append(
            GpuPanel(
                pixels,
                valid,
                1,
                (width, height),
                grid,
                panel.weight,
                panel.correction,
                layer=layer,
            )
        )
    return sky, [ground], gpu


def _layer_target() -> PanelGeometry:
    region = Region(0, 0, *_LAYER_SIZE)
    return _geometry(
        sky_output_wcs((150.0, 20.0), _LAYER_SIZE, 31.0, 0.0, region, projection="TAN")
    )


def _cpu_layers(
    target: PanelGeometry, sky: list[_Panel], ground: list[_Panel]
) -> tuple[NDArray[np.float64], NDArray[np.bool_], NDArray[np.float64], NDArray[np.bool_]]:
    region = Region(0, 0, *_LAYER_SIZE)
    above, above_valid, _ = _cpu(target, sky, 1, region, (1.0, 1.0))
    below, below_valid, _ = _cpu(target, ground, 1, region, (1.0, 1.0))
    return above, above_valid, below, below_valid


def test_gpu_composite_matches_cpu_composite(compositor: GpuMosaicCompositor) -> None:
    from astromosaic.pipeline.composition import ground_alpha

    target = _layer_target()
    sky, ground, gpu = _layer_panels(target)
    compositor.set_panels(gpu)
    drawn = compositor.render(_LAYER_SIZE, (0, 0), view="composite")
    above, above_valid, below, below_valid = _cpu_layers(target, sky, ground)
    alpha = ground_alpha(below_valid).astype(np.float64)[..., None]
    both = above_valid & below_valid
    expected = np.where(
        both[..., None],
        alpha * below + (1 - alpha) * above,
        np.where(below_valid[..., None], below, above),
    )
    covered = above_valid | below_valid
    # Edge pixels may differ by the sampler's 1/32 px rounding; compare the interior.
    edges = binary_dilation(covered) ^ binary_erosion(covered)
    edges |= binary_dilation(below_valid) ^ binary_erosion(below_valid)
    interior = covered & ~binary_dilation(edges, iterations=2)
    assert interior.sum() > 0.3 * covered.size
    assert both.sum() > 500
    values = drawn[..., :3][interior]
    reference = expected[interior]
    assert float(np.abs(values - reference).mean()) <= 1e-3 * float(np.ptp(reference))
    assert (drawn[..., 3][interior] > 0).all()


def _close(actual: NDArray[np.floating], expected: NDArray[np.floating]) -> bool:
    """Equal but for the sampler's 1/32 px rounding at a few seam pixels."""
    return bool(np.percentile(np.abs(actual - expected), 99.9) < 5e-4)


def test_view_switch_returns_each_layer_alone(compositor: GpuMosaicCompositor) -> None:
    target = _layer_target()
    sky, ground, gpu = _layer_panels(target)
    compositor.set_panels(gpu)
    above, above_valid, below, below_valid = _cpu_layers(target, sky, ground)
    inside = binary_erosion(above_valid, iterations=3)
    only_sky = compositor.render(_LAYER_SIZE, (0, 0), view="sky")
    assert _close(only_sky[..., :3][inside], above[inside])
    assert (only_sky[..., 3][~binary_dilation(above_valid)] == 0).all()
    inside = binary_erosion(below_valid, iterations=3)
    only_ground = compositor.render(_LAYER_SIZE, (0, 0), view="ground")
    assert _close(only_ground[..., :3][inside], below[inside])
    assert (only_ground[..., 3][~binary_dilation(below_valid)] == 0).all()
    alpha = compositor.render(_LAYER_SIZE, (0, 0), view="alpha")
    assert alpha[..., 0].min() >= 0.0 and alpha[..., 0].max() <= 1.0 + 1e-6
    assert alpha[..., 0][binary_erosion(below_valid, iterations=8)].min() > 0.999
    half = compositor.render(_LAYER_SIZE, (0, 0), view="horizon-check")
    overlap = binary_erosion(above_valid & below_valid, iterations=3)
    assert overlap.any()
    assert _close(half[..., :3][overlap], 0.5 * (above + below)[overlap])


def _star_panel(center: tuple[float, float], size: tuple[int, int]) -> _Panel:
    region = Region(0, 0, *size)
    geometry = _geometry(sky_output_wcs(center, size, 31.0, 0.0, region, projection="TAN"))
    y, x = np.mgrid[0 : size[1], 0 : size[0]].astype(np.float64)
    pixels = np.full((*size[::-1], 3), 0.05, np.float64)
    for sx, sy in (
        (0.31 * size[0] + 0.37, 0.42 * size[1] + 0.21),
        (0.66 * size[0] + 0.8, 0.5 * size[1] + 0.6),
    ):
        star = np.exp(-((x - sx) ** 2 + (y - sy) ** 2) / (2 * 1.6**2))
        pixels += 0.9 * star[..., None]
    return _Panel(geometry, pixels.astype(np.float32), np.ones(size[::-1], np.bool_), 1.0, None)


def _centroid(image: NDArray[np.floating], x: int, y: int, half: int = 6) -> tuple[float, float]:
    window = image[y - half : y + half + 1, x - half : x + half + 1]
    window = window - np.median(window)
    window = np.clip(window, 0.0, None)
    rows, columns = np.mgrid[-half : half + 1, -half : half + 1]
    total = float(window.sum())
    return (
        x + float((window * columns).sum()) / total,
        y + float((window * rows).sum()) / total,
    )


@pytest.mark.parametrize("projection", ["TAN", "ZEA", "CAR"])
def test_star_centroids_agree_within_0_05_px_in_tan_zea_and_car(
    compositor: GpuMosaicCompositor, projection: str
) -> None:
    size = (420, 300)
    region = Region(0, 0, *size)
    target = _geometry(
        sky_output_wcs((150.0, 20.0), size, 31.0, 0.0, region, projection=projection)  # type: ignore[arg-type]
    )
    panel = _star_panel((150.02, 19.99), (300, 220))
    grid = PanelNodeGrid.build(target, panel.geometry, region)
    height, width = panel.valid.shape
    compositor.set_panels(
        [GpuPanel(panel.pixels, panel.valid, 1, (width, height), grid, 1.0, None, layer=1)]
    )
    drawn = compositor.render(size, (0, 0), view="ground")
    expected, covered, _ = _cpu(target, [panel], 1, region, (1.0, 1.0))
    actual = drawn[..., :3].mean(axis=2)
    reference = expected.mean(axis=2)
    assert covered.sum() > 5000
    peaks = 0
    for _ in range(2):
        row, column = np.unravel_index(int(np.argmax(reference)), reference.shape)
        if 8 <= row < size[1] - 8 and 8 <= column < size[0] - 8:
            dx = _centroid(actual, int(column), int(row))
            ex = _centroid(reference, int(column), int(row))
            assert np.hypot(dx[0] - ex[0], dx[1] - ex[1]) <= 0.05
            peaks += 1
        reference = reference.copy()
        reference[max(row - 10, 0) : row + 11, max(column - 10, 0) : column + 11] = 0.0
    assert peaks >= 1


def _screen_agreement(
    viewport: SkyViewport, view: OpenGLPreview, frame: DisplayFrame
) -> tuple[int, int]:
    """Interior frame pixels checked, and how many lie outside the 3x3 CPU RGB range plus 6."""
    from astromosaic.display import stretch_rgba

    for _ in range(5):
        QApplication.processEvents()
    image = view.grabFramebuffer()
    rect = viewport.image_rect()
    expected = stretch_rgba(frame, viewport.midtones.value() / 100, preserve_tone=True)
    rgb = expected[..., :3].astype(int)
    low = minimum_filter(rgb, size=(3, 3, 1)) - 6
    high = maximum_filter(rgb, size=(3, 3, 1)) + 6
    ratio = image.width() / view.width()
    width, height = frame.size
    inside = binary_erosion(frame.rgba[..., 3] > 0, iterations=3)
    checked = off = 0
    for row, col in zip(*np.nonzero(inside), strict=True):
        if col % 3:
            continue
        x = (rect.x() + rect.width() * (col + 0.5) / width) * ratio
        y = (rect.y() + rect.height() * (row + 0.5) / height) * ratio
        color = image.pixelColor(int(x), int(y))
        actual = np.array((color.red(), color.green(), color.blue()))
        checked += 1
        off += int(np.any((actual < low[row, col]) | (actual > high[row, col])))
    return checked, off


@pytest.mark.parametrize("view", ["composite", "sky", "ground", "horizon-check"])
def test_viewport_paints_each_layer_view_of_a_layered_scene(
    compositor: GpuMosaicCompositor, tmp_path: Path, view: str
) -> None:
    from composition_scene import scene_project

    from astromosaic.core.job import JobContext
    from astromosaic.display import normalize_preview
    from astromosaic.storage.project import preview_project_layer
    from astromosaic.ui.sky_viewport import SkyViewport

    if not isinstance(QGuiApplication.instance(), QApplication):
        pytest.skip("Widgets need a QApplication.")
    project = scene_project(tmp_path)
    preview = preview_project_layer(
        project, "composition", JobContext(), gpu_scene=True, view=view  # type: ignore[arg-type]
    )
    frame = normalize_preview(preview)
    assert frame.gpu_scene is not None and 1 in frame.gpu_scene.layers
    viewport = SkyViewport(use_gpu=True)
    viewport.resize(900, 640)
    screens = QGuiApplication.screens()
    if len(screens) > 1:
        viewport.move(screens[1].availableGeometry().topLeft())
    try:
        viewport.show()
        viewport.set_layer_view(view)  # type: ignore[arg-type]
        viewport.set_frame(frame)
        gl = viewport.gpu_view
        assert gl is not None
        checked, off = _screen_agreement(viewport, gl, frame)
        # The ridge is a full black-to-white step, and the GPU level and the screen sampling may
        # each move it by a fraction of a raster pixel, so a pixel must stay within the CPU
        # values around it.
        assert checked > 300 and off <= 5, (checked, off)
        assert gl.scene_active
    finally:
        viewport.close()
        viewport.release_opengl()
        viewport.deleteLater()


# --- pan and zoom without evaluating the node grids again (Q-081) --------------------------


def _edge_panels() -> tuple[GpuPanel, GpuPanel]:
    """A panel across the edge of a ZEA domain, as (paged level 0) and (level 0 only)."""
    region = Region(0, 0, 256, 256)
    target = _geometry(
        sky_output_wcs((10.0, 40.0), (256, 256), 4100.0, 0.0, region, projection="ZEA")
    )
    panel = _geometry(
        sky_output_wcs((10.0, 40.0), (256, 256), 4300.0, 31.0, region, projection="ZEA")
    )
    grid = PanelNodeGrid.build(target, panel, region)
    assert len(grid.overrides) and (grid.cells < 0).any()
    rng = np.random.default_rng(81)
    pixels = rng.uniform(0.1, 0.9, (256, 256, 3)).astype(np.float32)
    valid = np.ones((256, 256), np.bool_)
    coarse = pixels.reshape(64, 4, 64, 4, 3).mean(axis=(1, 3)).astype(np.float32)
    common = ((256, 256), grid, 1.0, None, 1.0)
    paged = GpuPanel(coarse, valid[::4, ::4], 4, *common, (GpuLevel(1, pixels, valid),))
    return paged, GpuPanel(pixels, valid, 1, *common)


def test_every_view_of_a_domain_edge_draws_all_its_pages(
    compositor: GpuMosaicCompositor,
) -> None:
    paged, direct = _edge_panels()
    compositor.make_current()
    small = GpuMosaicCompositor(compositor.context, page_size=32)
    rng = np.random.default_rng(7)
    views = [((0.0, 0.0), (1.0, 1.0)), ((0.0, 255.0), (1.0, -1.0))]
    for zoom in (1.0, 1.7, 4.0, 11.0):
        for x, y in rng.uniform(-20, 240, (6, 2)):
            views.append(((float(x), float(y)), (1 / zoom, 1 / zoom)))
    try:
        drawn = []
        for panel in (direct, paged):
            small.set_panels([panel])
            drawn.append(
                [small.render((200, 160), *view, refine=True) for view in views]
            )
        covered = 0
        for reference, actual in zip(*drawn, strict=True):
            np.testing.assert_array_equal(actual, reference)
            covered += int((reference[..., 3] > 0).sum())
        assert covered > 100_000
    finally:
        small.release()


def test_panning_does_not_evaluate_the_node_grids(
    compositor: GpuMosaicCompositor, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, _, _, paged, _ = _paged_scene(4)
    compositor.set_panels(paged)

    def evaluated(*_: object) -> None:
        raise AssertionError("A pan evaluated a node grid.")

    monkeypatch.setattr(PanelNodeGrid, "evaluate", evaluated)
    for shift in range(0, 60, 10):
        compositor.render((300, 200), (float(shift), 5.0), refine=True)
        assert compositor.drawn_factors == (1, 1)


@pytest.mark.parametrize("sigma", [0.1, 1.5, 6.9, 20.0])
def test_blend_edge_matches_a_two_dimensional_gaussian(
    compositor: GpuMosaicCompositor, sigma: float
) -> None:
    _, _, gpu = _layer_panels(_layer_target())
    compositor.set_panels(gpu)
    ground = compositor.render(_LAYER_SIZE, (0, 0), view="ground")[..., 3] > 0
    alpha = compositor.render(_LAYER_SIZE, (0, 0), view="alpha", alpha_sigma=sigma)[..., 0]
    radius = int(3.0 * sigma + 0.5)
    offsets = np.arange(-radius, radius + 1)
    row = np.exp(-0.5 * (offsets / sigma) ** 2)
    kernel = np.outer(row, row)
    padded = np.pad(ground.astype(np.float64), radius, mode="edge")
    expected = fftconvolve(padded, kernel / kernel.sum(), mode="valid")
    assert 0.05 < ground.mean() < 0.95
    np.testing.assert_allclose(alpha, expected, atol=2e-6)


@pytest.mark.parametrize("overlay", ["grid", "horizon", "guide", "highlight"])
def test_overlays_are_drawn_over_the_gpu_picture_without_a_close_view(
    compositor: GpuMosaicCompositor, tmp_path: Path, overlay: str
) -> None:
    from composition_scene import scene_project

    from astromosaic.core.job import JobContext
    from astromosaic.display import normalize_preview
    from astromosaic.pipeline.rulers import Guide
    from astromosaic.storage.project import preview_project_layer
    from astromosaic.ui.sky_viewport import SkyViewport

    if not isinstance(QGuiApplication.instance(), QApplication):
        pytest.skip("Widgets need a QApplication.")
    preview = preview_project_layer(
        scene_project(tmp_path), "composition", JobContext(), gpu_scene=True
    )
    frame = normalize_preview(preview)
    assert preview.fitted_grid is not None and preview.level is not None
    assert frame.common_coverage is not None and frame.common_coverage.any()
    viewport = SkyViewport(use_gpu=True)
    viewport.resize(900, 640)
    screens = QGuiApplication.screens()
    if len(screens) > 1:
        viewport.move(screens[1].availableGeometry().topLeft())
    try:
        viewport.show()
        viewport.set_frame(frame)
        viewport.set_sky_grid(preview.fitted_grid, preview.level)
        gl = viewport.gpu_view
        assert gl is not None and not viewport.details
        plain = gl.grabFramebuffer()
        if overlay == "grid":
            viewport.grid_box.setChecked(True)
        elif overlay == "horizon":
            viewport.horizon_box.setChecked(True)
        elif overlay == "guide":
            viewport.set_guides((Guide("horizontal", frame.output_size[1] / 2),))
        else:
            viewport.set_frame(frame, highlight_common=True)
        assert gl.grabFramebuffer() != plain
        assert gl.scene_active and not viewport.details
    finally:
        viewport.close()
        viewport.release_opengl()
        viewport.deleteLater()


class _Native:
    """Level-0 pixels as a scene names them; the test decides when and whether a read works."""

    factor = 1

    def __init__(self, panel: GpuPanel) -> None:
        self.pixels, self.valid = panel.finer[0].pixels, panel.finer[0].valid
        self.size = (self.valid.shape[1], self.valid.shape[0])
        self.channels = 3 if self.pixels.ndim == 3 else 1
        self.gate = Event()
        self.gate.set()
        self.error: Exception | None = None
        self.reads: list[Region] = []

    def read(self, region: Region) -> tuple[NDArray[np.float32], NDArray[np.bool_]]:
        self.gate.wait(30)
        self.reads.append(region)
        if self.error is not None:
            raise self.error
        return self.pixels[region.slices].copy(), self.valid[region.slices].copy()


def _native_scene() -> tuple[Region, list[GpuPanel], list[GpuPanel], list[_Native]]:
    """Panels with a base level of 4, a stored level of 2 and native pixels, and the truth."""
    _, region, _, paged, direct = _paged_scene(4)
    natives = [_Native(panel) for panel in paged]
    panels = []
    for panel, native in zip(paged, natives, strict=True):
        half = GpuLevel(2, native.pixels[::2, ::2].copy(), native.valid[::2, ::2].copy())
        panels.append(replace(panel, finer=(half,), native=native))  # type: ignore[arg-type]
    return region, panels, direct, natives


@pytest.fixture
def small(compositor: GpuMosaicCompositor) -> Iterator[GpuMosaicCompositor]:
    compositor.make_current()
    opened = GpuMosaicCompositor(compositor.context, page_size=64)
    yield opened
    opened.release()


def _settle(
    compositor: GpuMosaicCompositor, size: tuple[int, int], *view: tuple[float, float]
) -> NDArray[np.float32]:
    deadline = monotonic() + 30
    while True:
        drawn = compositor.render(size, *view)
        if compositor.complete:
            return drawn
        assert monotonic() < deadline
        sleep(0.001)


def test_close_views_draw_native_pixels(small: GpuMosaicCompositor) -> None:
    region, panels, direct, natives = _native_scene()
    size = (region.width, region.height)
    small.set_panels(direct)
    reference = small.render(size, (0.0, 0.0))
    small.set_panels(panels)
    np.testing.assert_array_equal(_settle(small, size, (0.0, 0.0)), reference)
    assert small.drawn_factors == (1, 1) and all(native.reads for native in natives)
    # Two source pixels per screen pixel need no native pixels.
    _settle(small, (size[0] // 2, size[1] // 2), (0.5, 0.5), (2.0, 2.0))
    assert small.drawn_factors == (2, 2)


def test_waiting_panels_show_their_finest_complete_level(small: GpuMosaicCompositor) -> None:
    region, panels, _, natives = _native_scene()
    size = (region.width, region.height)
    small.set_panels(panels)
    for native in natives:
        native.gate.clear()
    _settle(small, (size[0] // 2, size[1] // 2), (0.5, 0.5), (2.0, 2.0))
    small.render(size, (0.0, 0.0))
    assert not small.complete and small.drawn_factors == (2, 2)  # not the base level of 4
    assert small.waiting  # only the loader can bring the next page: no need to draw again
    ready = Event()
    small.page_ready = ready.set
    for native in natives:
        native.gate.set()
    assert ready.wait(30)
    _settle(small, size, (0.0, 0.0))
    assert small.drawn_factors == (1, 1)


def test_an_unreadable_native_page_turns_off_that_panels_level_only(
    small: GpuMosaicCompositor,
) -> None:
    region, panels, _, natives = _native_scene()
    size = (region.width, region.height)
    small.set_panels(panels)
    assert small.native_complete
    natives[0].error = OSError("the file is gone")
    _settle(small, size, (0.0, 0.0))
    assert small.drawn_factors == (2, 1) and not small.native_complete
    reads = len(natives[0].reads)
    _settle(small, size, (1.0, 0.0))
    assert len(natives[0].reads) == reads  # not tried again for every frame


def test_a_level_that_does_not_fit_gives_way_to_the_next(small: GpuMosaicCompositor) -> None:
    region, panels, _, natives = _native_scene()
    size = (region.width, region.height)
    small.set_panels(panels)
    base = small.texture_bytes
    pixels = sum(panel.finer[0].valid.size for panel in panels)
    small.texture_budget = base + int(pixels * 13 * 1.5)  # level 2 fits, native does not
    _settle(small, size, (0.0, 0.0))
    assert small.drawn_factors == (2, 2) and small.texture_bytes <= small.texture_budget
    assert not any(native.reads for native in natives)
    _settle(small, (64, 64), (0.0, 0.0))  # a smaller part of the picture fits
    assert set(small.drawn_factors) == {1}


def test_pages_of_a_view_left_behind_do_not_hold_the_queue(
    small: GpuMosaicCompositor, monkeypatch: pytest.MonkeyPatch
) -> None:
    from astromosaic.ui import gpu_mosaic

    monkeypatch.setattr(gpu_mosaic, "MAX_PENDING_PAGES", 1)
    _, panels, _, natives = _native_scene()
    natives[0].gate.clear()
    Timer(0.2, natives[0].gate.set).start()  # the read is still running when the view moves
    small.set_panels(panels[:1])
    small.render((48, 48), (120.0, 80.0))
    assert not small.complete
    _settle(small, (48, 48), (220.0, 170.0))
    assert small.drawn_factors == (1,)


# --- one image path and the separate tone step in the viewport ------------------------------


@pytest.fixture
def close_view(
    compositor: GpuMosaicCompositor, tmp_path: Path
) -> Iterator[tuple[SkyViewport, OpenGLPreview, DisplayFrame]]:
    """A viewport with a small layered scene, fitted; its output is far finer than the frame."""
    from composition_scene import scene_project

    from astromosaic.core.job import JobContext
    from astromosaic.display import normalize_preview
    from astromosaic.storage.project import preview_project_layer
    from astromosaic.ui.sky_viewport import SkyViewport

    if not isinstance(QGuiApplication.instance(), QApplication):
        pytest.skip("Widgets need a QApplication.")
    preview = preview_project_layer(
        scene_project(tmp_path), "composition", JobContext(), adaptive_edge=128, gpu_scene=True
    )
    frame = normalize_preview(preview)
    assert frame.gpu_scene is not None
    viewport = SkyViewport(use_gpu=True)
    viewport.resize(500, 400)
    screens = QGuiApplication.screens()
    if len(screens) > 1:
        viewport.move(screens[1].availableGeometry().topLeft())
    try:
        viewport.show()
        viewport.set_frame(frame)
        gl = viewport.gpu_view
        assert gl is not None
        yield viewport, gl, frame
    finally:
        viewport.close()
        viewport.release_opengl()
        viewport.deleteLater()


def _painted(gl: OpenGLPreview) -> GpuMosaicCompositor:
    """Paint until every page of the view is drawn."""
    deadline = monotonic() + 30
    while True:
        gl.grabFramebuffer()
        compositor = gl._compositor
        assert compositor is not None and monotonic() < deadline
        if compositor.complete:
            QApplication.processEvents()
            return compositor
        QApplication.processEvents()
        sleep(0.002)


def test_a_close_view_draws_native_pixels_without_a_cpu_patch(
    close_view: tuple[SkyViewport, OpenGLPreview, DisplayFrame],
) -> None:
    viewport, gl, _ = close_view
    viewport.actual_size()
    assert viewport.is_close_view() and viewport.visible_detail() is None
    assert set(_painted(gl).drawn_factors) == {1}
    assert viewport.is_close_view() and viewport.visible_detail() is None
    assert "native samples" in viewport._backend.text()
    viewport.set_frame(None)
    assert not viewport.is_close_view()


def test_failed_native_pages_bring_the_cpu_patch_back(
    close_view: tuple[SkyViewport, OpenGLPreview, DisplayFrame],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from astromosaic.pipeline.native_pixels import NativePixels

    def gone(*_: object) -> None:
        raise OSError("the file is gone")

    monkeypatch.setattr(NativePixels, "read", gone)
    viewport, gl, _ = close_view
    viewport.actual_size()
    changes: list[bool] = []
    viewport.view_changed.connect(lambda: changes.append(True))
    compositor = _painted(gl)
    assert gl.scene_active and 1 not in compositor.drawn_factors
    assert changes and viewport.visible_detail() is not None


def test_a_stretch_change_runs_only_the_tone_step(
    close_view: tuple[SkyViewport, OpenGLPreview, DisplayFrame],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    viewport, gl, _ = close_view
    viewport.tone_box.setCurrentIndex(1)
    viewport.actual_size()
    compositor = _painted(gl)
    before = gl.grabFramebuffer()
    draws: list[bool] = []
    draw = compositor.accumulate

    def counted(*args: object, **kwargs: object) -> None:
        draws.append(True)
        draw(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(compositor, "accumulate", counted)
    viewport.midtones.setValue(max(5, viewport.midtones.value() // 2))
    stretched = gl.grabFramebuffer()
    assert stretched != before and not draws
    gl._blended = None  # draw the same view from the start
    assert gl.grabFramebuffer() == stretched and draws
    draws.clear()
    viewport.set_layer_view("sky")
    gl.grabFramebuffer()
    assert draws
    draws.clear()
    viewport.fit()
    gl.grabFramebuffer()
    assert draws
