"""GLSL analytic warp against the float64 camera-model renderer (R4b shader parity)."""

import os
from collections.abc import Iterator
from dataclasses import replace

import numpy as np
import pytest

pytest.importorskip("PySide6")

if os.environ.get("ASTROMOSAIC_TEST_OPENGL") != "1":
    pytest.skip(
        "Set ASTROMOSAIC_TEST_OPENGL=1 on a native desktop with OpenGL 3.3.",
        allow_module_level=True,
    )

from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402
from test_analytic_warp import _LENSES, _camera  # noqa: E402

from astromosaic.core import Region  # noqa: E402
from astromosaic.geometry import TileSky  # noqa: E402
from astromosaic.geometry.analytic_warp import ViewFrame, analytic_source_pixels  # noqa: E402
from astromosaic.geometry.camera import LensIntrinsics  # noqa: E402
from astromosaic.geometry.node_grid import PanelNodeGrid  # noqa: E402
from astromosaic.pipeline.gpu_scene import PanelWarp  # noqa: E402
from astromosaic.pipeline.mosaic import RenderSpec  # noqa: E402
from astromosaic.ui.analytic_shader import AnalyticCoordinates  # noqa: E402
from astromosaic.ui.gpu_mosaic import (  # noqa: E402
    GpuMosaicCompositor,
    GpuMosaicUnavailable,
    GpuPanel,
    offscreen_compositor,
)

COORDINATE_TOLERANCE = 0.05  # source pixels (R4b acceptance)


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


@pytest.fixture(scope="module")
def coordinates(compositor: GpuMosaicCompositor) -> Iterator[AnalyticCoordinates]:
    compositor.make_current()
    renderer = AnalyticCoordinates(compositor.context)
    yield renderer
    compositor.make_current()
    renderer.release()


@pytest.mark.parametrize("projection", ["TAN", "ZEA", "STG", "CAR", "CEA", "MER", "PANINI"])
@pytest.mark.parametrize("lens", _LENSES, ids=["rectilinear", "equisolid"])
def test_shader_matches_the_float64_renderer(
    coordinates: AnalyticCoordinates, projection: str, lens: LensIntrinsics
) -> None:
    spec = RenderSpec(
        (130.0, 35.0),
        (1801, 1201),
        90.0,
        23.0,
        projection=projection,  # type: ignore[arg-type]
    )
    target = spec.output_geometry()
    frame = ViewFrame.from_geometry(target, projection, spec.scale_arcsec)
    step = 7.0
    size = (int(spec.size[0] // step) + 1, int(spec.size[1] // step) + 1)
    rows, columns = np.indices(size[::-1], dtype=np.float64) * step
    x, y = columns.ravel(), rows.ravel()
    worst, mirror_gap, compared = 0.0, 0.0, 0
    for direction, twist in (((130.0, 35.0), 10.0), ((150.0, 45.0), -30.0), ((112.0, 22.0), 75.0)):
        camera = _camera(direction, twist, lens)
        sx, sy, usable = (
            value.ravel()
            for value in coordinates.render(frame, camera.camera, size, (0.0, 0.0), (step, step))
        )
        ex, ey, ok = TileSky.from_pixels(target, x, y).in_panel(camera)
        ok &= (ex >= 0) & (ex <= lens.width - 1) & (ey >= 0) & (ey <= lens.height - 1)
        inside = usable & (sx >= 0) & (sx <= lens.width - 1) & (sy >= 0) & (sy <= lens.height - 1)
        edge = np.minimum.reduce([ex, ey, lens.width - 1 - ex, lens.height - 1 - ey])
        assert not (ok & ~inside & (edge > 0.05)).any()
        both = ok & inside
        compared += int(both.sum())
        worst = max(worst, float(np.hypot(sx[both] - ex[both], sy[both] - ey[both]).max()))
        mx, my, _ = analytic_source_pixels(frame, camera.camera, x, y)
        mirror_gap = max(
            mirror_gap, float(np.hypot(sx[both] - mx[both], sy[both] - my[both]).max())
        )
    print(f"{projection} {lens.projection}: shader {worst:.4f} px, mirror {mirror_gap:.4f} px")
    assert compared > 1000
    assert worst < COORDINATE_TOLERANCE


@pytest.mark.parametrize("projection", ["STG", "CAR", "PANINI"])
def test_compositor_draws_the_analytic_view_and_follows_a_roll(
    compositor: GpuMosaicCompositor, projection: str
) -> None:
    lens = _LENSES[0]
    spec = RenderSpec(
        (130.0, 35.0),
        (1801, 1201),
        90.0,
        23.0,
        projection=projection,  # type: ignore[arg-type]
    )
    target = spec.output_geometry()
    raster = Region(0, 0, 450, 300)
    scale = (spec.size[0] / raster.width, spec.size[1] / raster.height)
    camera, shift = _camera((140.0, 40.0), 20.0, lens), (0.3, -0.2)
    grid = PanelNodeGrid.build(target, camera, raster, scale, shift=shift)
    shape = (-(-lens.height // 16), -(-lens.width // 16))
    panel = GpuPanel(
        np.zeros((*shape, 3), np.float32),
        np.ones(shape, np.bool_),
        16,
        (lens.width, lens.height),
        grid,
        warp=PanelWarp(camera, shift),
    )
    compositor.make_current()
    compositor.set_panels([panel])
    size = (raster.width, raster.height)

    def draw() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        drawn = compositor.render(size, (0.0, 0.0), mode="coordinates").reshape(-1, 4)
        return drawn[:, 0], drawn[:, 1], drawn[:, 2] == 1.0

    try:
        gx, gy, grid_mapped = draw()
        compositor.set_analytic_view(
            ViewFrame.from_geometry(target, projection, spec.scale_arcsec), scale
        )
        ax, ay, analytic_mapped = draw()
        inside = (ax >= 0) & (ax <= lens.width - 1) & (ay >= 0) & (ay <= lens.height - 1)
        both = grid_mapped & analytic_mapped & inside
        assert both.sum() > 10_000
        assert float(np.hypot(ax[both] - gx[both], ay[both] - gy[both]).max()) < 0.05
        # A roll changes only the view frame: the next draw follows it without new grids.
        rolled = replace(spec, rotation_deg=spec.rotation_deg + 12.0)
        rolled_target = rolled.output_geometry()
        compositor.set_analytic_view(
            ViewFrame.from_geometry(rolled_target, projection, rolled.scale_arcsec), scale
        )
        rx, ry, rolled_mapped = draw()
        rows, columns = np.indices((raster.height, raster.width), dtype=np.float64)
        x = (columns.ravel() + 0.5) * scale[0] - 0.5
        y = (rows.ravel() + 0.5) * scale[1] - 0.5
        ex, ey, ok = TileSky.from_pixels(rolled_target, x, y).in_panel(camera, shift)
        ok &= (ex >= 0) & (ex <= lens.width - 1) & (ey >= 0) & (ey <= lens.height - 1)
        both = ok & rolled_mapped
        assert both.sum() > 10_000 and not (ok & ~rolled_mapped).any()
        assert float(np.hypot(rx[both] - ex[both], ry[both] - ey[both]).max()) < 0.05
    finally:
        compositor.set_analytic_view(None)
