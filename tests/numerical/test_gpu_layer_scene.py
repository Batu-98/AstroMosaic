"""Native checks of the ground layer adjust on the GPU (S4b): the drag's uniforms."""

from __future__ import annotations

import os
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from numpy.typing import NDArray
from scipy.ndimage import binary_erosion

pytest.importorskip("PySide6")
if os.environ.get("ASTROMOSAIC_TEST_OPENGL") != "1":
    pytest.skip(
        "Set ASTROMOSAIC_TEST_OPENGL=1 on a native desktop with OpenGL 3.3.",
        allow_module_level=True,
    )

from composition_scene import scene_project  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from astromosaic.alignment.ground_offset import GroundOffset, ev_gain, offset_matrix  # noqa: E402
from astromosaic.core.job import JobContext  # noqa: E402
from astromosaic.geometry.analytic_warp import ViewFrame  # noqa: E402
from astromosaic.pipeline.gpu_scene import GpuScene  # noqa: E402
from astromosaic.pipeline.mosaic import PreviewFrame  # noqa: E402
from astromosaic.storage.project import (  # noqa: E402
    MosaicProject,
    ground_level_frame,
    preview_project_layer,
)
from astromosaic.ui.gpu_mosaic import (  # noqa: E402
    GpuMosaicCompositor,
    GpuMosaicUnavailable,
    offscreen_compositor,
)

OFFSET = GroundOffset(yaw=1.5, pitch=-1.0, roll=2.0, ev=0.75)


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


def _preview(project: MosaicProject) -> PreviewFrame:
    preview = preview_project_layer(project, "composition", JobContext(), gpu_scene=True)
    assert preview.gpu_scene is not None and preview.fitted_grid is not None
    return preview


def _scene(project: MosaicProject) -> GpuScene:
    scene = _preview(project).gpu_scene
    assert scene is not None
    return scene


def _ground(
    compositor: GpuMosaicCompositor,
    project: MosaicProject,
    scene: GpuScene,
    adjust: tuple[NDArray[np.float64], float] | None,
) -> NDArray[np.float32]:
    """The ground view of ``scene`` drawn through the analytic chain of the preview grid."""
    spec = _preview(project).fitted_grid
    assert spec is not None
    view = ViewFrame.from_geometry(spec.output_geometry(), spec.projection, spec.scale_arcsec)
    compositor.set_panels(scene.panels)
    compositor.set_analytic_view(view, scene.raster_scale)
    if adjust is None:
        compositor.set_ground_adjust(None)
    else:
        compositor.set_ground_adjust(*adjust)
    try:
        return compositor.render(scene.raster_size, (0.0, 0.0), (1.0, 1.0), view="ground")
    finally:
        compositor.set_analytic_view(None)
        compositor.set_ground_adjust(None)


def _adjust(project: MosaicProject, offset: GroundOffset) -> tuple[NDArray[np.float64], float]:
    level = ground_level_frame(project)
    assert level is not None
    return level @ offset_matrix(offset) @ level.T, ev_gain(offset.ev)


def _differing(a: NDArray[np.float32], b: NDArray[np.float32]) -> tuple[int, int]:
    """Interior ground pixels of both images, and how many differ by more than 1e-3."""
    inside = binary_erosion((a[..., 3] > 0) & (b[..., 3] > 0), iterations=2)
    scale = max(float(np.abs(a[..., :3][inside]).max()), 1e-6)
    off = np.abs(a[..., :3] - b[..., :3]).max(axis=-1)[inside] > 1e-3 * scale
    return int(inside.sum()), int(off.sum())


def test_scene_carries_the_offset_it_was_built_with(tmp_path: Path) -> None:
    project = replace(scene_project(tmp_path), ground_offset=OFFSET)
    scene = _scene(project)
    assert scene.ground_offset == OFFSET
    level = ground_level_frame(project)
    assert level is not None and scene.ground_level is not None
    np.testing.assert_allclose(scene.ground_level, level)


def test_gpu_uniform_matches_cpu_render(compositor: GpuMosaicCompositor, tmp_path: Path) -> None:
    """The zero-offset scene with the adjust draws the ground like a scene built at the offset."""
    project = scene_project(tmp_path)
    moved = replace(project, ground_offset=OFFSET)
    built = _ground(compositor, moved, _scene(moved), None)
    zero = _scene(project)
    adjusted = _ground(compositor, project, zero, _adjust(project, OFFSET))
    checked, off = _differing(built, adjusted)
    assert checked > 500 and off <= 0.005 * checked, (checked, off)
    # Without the adjust the zero-offset scene does not match: the uniform does the work.
    plain = _ground(compositor, project, zero, None)
    _, unmoved = _differing(built, plain)
    assert unmoved > 0.2 * checked


def test_identity_adjust_changes_nothing(compositor: GpuMosaicCompositor, tmp_path: Path) -> None:
    project = scene_project(tmp_path)
    scene = _scene(project)
    plain = _ground(compositor, project, scene, None)
    identity = _ground(compositor, project, scene, (np.eye(3), 1.0))
    assert plain.tobytes() == identity.tobytes()


def _screen_off(viewport, view, frame) -> tuple[int, int]:  # type: ignore[no-untyped-def]
    """Interior pixels of ``frame`` compared with the screen, and how many differ by more than 6."""
    from astromosaic.display import stretch_rgba

    for _ in range(5):
        QApplication.processEvents()
    image = view.grabFramebuffer()
    rect = viewport.image_rect()
    expected = stretch_rgba(frame, viewport.midtones.value() / 100, preserve_tone=True)
    ratio = image.width() / view.width()
    width, height = frame.size
    inside = binary_erosion(frame.rgba[..., 3] > 0, iterations=3)
    checked = off = 0
    for row, col in zip(*np.nonzero(inside), strict=True):
        if col % 2:
            continue
        x = (rect.x() + rect.width() * (col + 0.5) / width) * ratio
        y = (rect.y() + rect.height() * (row + 0.5) / height) * ratio
        color = image.pixelColor(int(x), int(y))
        actual = np.array((color.red(), color.green(), color.blue()))
        checked += 1
        off += int(np.abs(actual - expected[row, col, :3].astype(int)).max() > 6)
    return checked, off


def test_live_ground_offset_on_screen_matches_the_cpu_render(
    compositor: GpuMosaicCompositor, tmp_path: Path
) -> None:
    """A zero-offset scene shown with a live offset agrees with the CPU preview of that offset."""
    from astromosaic.display import normalize_preview
    from astromosaic.ui.sky_viewport import SkyViewport

    if not isinstance(QGuiApplication.instance(), QApplication):
        pytest.skip("Widgets need a QApplication.")
    project = scene_project(tmp_path)
    moved = replace(project, ground_offset=OFFSET)
    shown = _preview(project)
    target = normalize_preview(
        preview_project_layer(moved, "composition", JobContext(), view="ground")
    )
    viewport = SkyViewport(use_gpu=True)
    viewport.resize(900, 640)
    screens = QGuiApplication.screens()
    if len(screens) > 1:
        viewport.move(screens[1].availableGeometry().topLeft())
    try:
        viewport.show()
        viewport.set_layer_view("ground")
        viewport.set_frame(normalize_preview(shown))
        viewport.set_sky_grid(shown.fitted_grid)
        gl = viewport.gpu_view
        assert gl is not None
        checked, stale = _screen_off(viewport, gl, target)
        viewport.set_ground_offset(OFFSET)
        checked, off = _screen_off(viewport, gl, target)
        assert gl.scene_active
        # Panel edges and the ground's own edge are sampled between frame pixel centers.
        assert checked > 150 and off <= 0.02 * checked, (checked, off)
        assert stale > 5 * max(off, 1), (stale, off)  # the live offset did the moving
    finally:
        viewport.close()
        viewport.release_opengl()
        viewport.deleteLater()
