import os
from dataclasses import replace
from pathlib import Path
from typing import cast

import numpy as np
import pytest

from astromosaic.core import Region
from astromosaic.display import DisplayFrame, stretch_rgba


@pytest.mark.parametrize("use_gpu", [False, True], ids=["cpu", "opengl"])
def test_sky_viewport_pixels_pan_zoom_and_stretch(
    use_gpu: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("PySide6")
    if use_gpu and os.environ.get("ASTROMOSAIC_TEST_OPENGL") != "1":
        pytest.skip("Set ASTROMOSAIC_TEST_OPENGL=1 on a native desktop with OpenGL 3.2.")

    from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
    from PySide6.QtGui import QImage, QWheelEvent
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from astromosaic.ui.preview_gl import BACKGROUND_RGB, OpenGLPreview
    from astromosaic.ui.sky_viewport import SkyViewport

    if not use_gpu and "QT_QPA_PLATFORM" not in os.environ:
        monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = cast(QApplication | None, QApplication.instance()) or QApplication([])
    if use_gpu and QApplication.platformName() in {"minimal", "offscreen"}:
        pytest.skip(
            "An earlier test started Qt without OpenGL. Run the OpenGL cases alone (-k opengl)."
        )
    app.setQuitOnLastWindowClosed(False)
    viewport = SkyViewport(use_gpu=use_gpu)
    viewport.resize(400, 320)
    rgba = np.array(
        [
            [[0.0, 0.0, 0.0, 1.0], [0.2, 0.5, 0.8, 1.0], [0.0, 0.0, 0.0, 0.0]],
            [[0.9, 0.6, 0.3, 1.0], [0.0, 1.0, 0.25, 1.0], [1.0, 1.0, 1.0, 1.0]],
        ],
        dtype=np.float32,
    )
    rgba.setflags(write=False)
    frame = DisplayFrame((3, 2), rgba, True)

    def screenshot() -> QImage:
        app.processEvents()
        canvas = viewport.canvas
        if isinstance(canvas, OpenGLPreview):
            assert canvas.isValid()
            return canvas.grabFramebuffer()
        return canvas.grab().toImage()

    def check_samples(*, preserve_tone: bool = False) -> None:
        image = screenshot()
        assert not image.isNull()
        rect = viewport.image_rect()
        expected = stretch_rgba(frame, viewport.midtones.value() / 100, preserve_tone=preserve_tone)
        for row, col in np.ndindex(expected.shape[:2]):
            x = rect.x() + rect.width() * (col + 0.5) / 3
            y = rect.y() + rect.height() * (row + 0.5) / 2
            color = image.pixelColor(
                int(x * image.width() / viewport.canvas.width()),
                int(y * image.height() / viewport.canvas.height()),
            )
            truth = expected[row, col, :3] if expected[row, col, 3] else BACKGROUND_RGB
            actual = (color.red(), color.green(), color.blue())
            np.testing.assert_allclose(actual, truth, atol=1, rtol=0)

    try:
        secondary = next((screen for screen in app.screens() if screen != app.primaryScreen()), None)
        if secondary is not None:
            viewport.move(secondary.availableGeometry().center() - viewport.rect().center())
        viewport.show()
        viewport.activateWindow()
        viewport.set_frame(frame)
        viewport.midtones.setValue(50)
        check_samples()
        assert viewport.backend == ("OpenGL" if use_gpu else "CPU")
        image, canvas = screenshot(), viewport.canvas
        assert (image.width(), image.height()) == (
            round(canvas.width() * canvas.devicePixelRatioF()),
            round(canvas.height() * canvas.devicePixelRatioF()),
        )
        original = viewport.image_rect()
        viewport.fit_button.setFocus()
        QTest.keyClick(viewport.fit_button, Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier)
        navigation = app.focusWidget()
        assert navigation is not None and navigation.accessibleName() == "Mosaic preview"
        QTest.keyClick(navigation, Qt.Key.Key_Right)
        QTest.keyClick(navigation, Qt.Key.Key_Down)
        panned = viewport.image_rect()
        assert panned.x() < original.x() and panned.y() < original.y()
        assert panned.size() == original.size()
        QTest.keyClick(navigation, Qt.Key.Key_Equal)
        keyboard_zoom = viewport.image_rect()
        assert keyboard_zoom.width() == pytest.approx(1.2 * panned.width())
        assert keyboard_zoom.center().x() == pytest.approx(
            original.center().x() + 1.2 * (panned.center().x() - original.center().x())
        )
        QTest.keyClick(navigation, Qt.Key.Key_Minus)
        assert viewport.image_rect().width() == pytest.approx(panned.width())
        QTest.keyClick(navigation, Qt.Key.Key_Home)
        assert viewport.image_rect() == original
        viewport.actual_size()
        actual_width = viewport.image_rect().width()
        assert actual_width * canvas.devicePixelRatioF() == pytest.approx(frame.output_size[0])
        QTest.keyClick(navigation, Qt.Key.Key_Minus)
        assert viewport.image_rect().width() == pytest.approx(actual_width / 1.2)
        QTest.keyClick(navigation, Qt.Key.Key_Home)
        assert viewport.image_rect() == original
        viewport.set_crop(Region(0, 0, 3, 2), editing=True)
        QTest.keyClick(navigation, Qt.Key.Key_Right)
        assert viewport.crop == Region(0, 0, 3, 2)
        for _ in range(3):
            QTest.keyClick(navigation, Qt.Key.Key_Left, Qt.KeyboardModifier.ShiftModifier)
        assert viewport.crop == Region(0, 0, 1, 2)
        for _ in range(3):
            QTest.keyClick(navigation, Qt.Key.Key_Right)
        assert viewport.crop == Region(2, 0, 1, 2)
        QTest.keyClick(navigation, Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier)
        assert viewport.crop == Region(2, 0, 1, 2)
        viewport.set_crop(None)
        QTest.keyClick(navigation, Qt.Key.Key_Tab)
        assert app.focusWidget() is viewport.fit_button

        anchor = original.center() + QPointF(30, -20)
        zoom = QWheelEvent(
            anchor,
            canvas.mapToGlobal(anchor),
            QPoint(),
            QPoint(0, 120),
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase,
            False,
        )
        QApplication.sendEvent(canvas, zoom)
        zoomed = viewport.image_rect()
        assert zoomed.width() == pytest.approx(1.2 * original.width())
        assert (anchor.x() - original.x()) / original.width() == pytest.approx(
            (anchor.x() - zoomed.x()) / zoomed.width()
        )
        assert (anchor.y() - original.y()) / original.height() == pytest.approx(
            (anchor.y() - zoomed.y()) / zoomed.height()
        )
        start = anchor.toPoint()
        end = start + QPoint(25, -13)
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=start)
        QTest.mouseMove(canvas, end)
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=end)
        delta = viewport.image_rect().topLeft() - zoomed.topLeft()
        assert (delta.x(), delta.y()) == pytest.approx((25, -13))
        QTest.mouseClick(viewport.fit_button, Qt.MouseButton.LeftButton)
        assert viewport.image_rect() == original

        viewport.midtones.setValue(25)
        assert viewport.frame is frame
        check_samples()
        np.testing.assert_array_equal(frame.rgba, rgba)

        # Native tiles belong to a picture that is smaller than its output.
        viewport.set_frame(replace(frame, output_size=(6, 4), tone_levels=(0.0, 1.0)))
        green = np.zeros((2, 2, 4), dtype=np.float32)
        green[..., (1, 3)] = 1
        viewport.set_detail(Region(2, 0, 2, 2), DisplayFrame((6, 4), green, True))
        image = screenshot()
        center = viewport.image_rect()
        pixel = image.pixelColor(
            int(center.center().x() * image.width() / viewport.canvas.width()),
            int((center.y() + center.height() / 4) * image.height() / viewport.canvas.height()),
        )
        assert (pixel.red(), pixel.green(), pixel.blue()) == (0, 255, 0)
        viewport.clear_detail()

        preserved = rgba.copy()
        preserved[..., :3] *= 0.5
        preserved.setflags(write=False)
        frame = replace(frame, photo_levels=(0.0, 0.5), preserved_rgba=preserved)
        viewport.set_frame(frame)
        assert not viewport.midtones.isEnabled()
        check_samples(preserve_tone=True)
        viewport.tone_box.setCurrentIndex(0)
        assert viewport.midtones.isEnabled()
        check_samples()
        viewport.tone_box.setCurrentIndex(1)

        if use_gpu:

            def fail_upload(*args: object) -> None:
                raise RuntimeError("Test preview texture upload failure.")

            monkeypatch.setattr(OpenGLPreview, "_upload", fail_upload)
            navigation.setFocus()
            viewport.set_frame(replace(frame))
            screenshot()
            app.processEvents()
            assert viewport.backend == "CPU"
            assert app.focusWidget() is navigation
            before = viewport.image_rect()
            QTest.keyClick(navigation, Qt.Key.Key_Plus, Qt.KeyboardModifier.ShiftModifier)
            assert viewport.image_rect().width() == pytest.approx(1.2 * before.width())
            QTest.keyClick(navigation, Qt.Key.Key_Home)
            check_samples(preserve_tone=True)
    finally:
        viewport.close()
        viewport.deleteLater()
        app.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.mark.parametrize("use_gpu", [False, True], ids=["cpu", "opengl"])
def test_overlap_toggle_recolors_the_displayed_detail(
    use_gpu: bool, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    pytest.importorskip("PySide6")
    if use_gpu and os.environ.get("ASTROMOSAIC_TEST_OPENGL") != "1":
        pytest.skip("Set ASTROMOSAIC_TEST_OPENGL=1 on a native desktop with OpenGL 3.2.")

    from PySide6.QtCore import QEvent, QSettings
    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QApplication

    from astromosaic.ui.preview_gl import BACKGROUND_RGB, OpenGLPreview
    from astromosaic.ui.preview_state import PreviewResult
    from astromosaic.ui.project_window import ProjectWindow

    if not use_gpu and "QT_QPA_PLATFORM" not in os.environ:
        monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = cast(QApplication | None, QApplication.instance()) or QApplication([])
    if use_gpu and QApplication.platformName() in {"minimal", "offscreen"}:
        pytest.skip(
            "An earlier test started Qt without OpenGL. Run the OpenGL cases alone (-k opengl)."
        )
    quit_on_close = app.quitOnLastWindowClosed()
    app.setQuitOnLastWindowClosed(False)
    window = ProjectWindow(
        use_gpu=use_gpu,
        preferences=QSettings(str(tmp_path / "preferences.ini"), QSettings.Format.IniFormat),
    )
    viewport = window.viewport
    window.layer_box.setCurrentText("Composition")

    rgba = np.full((2, 4, 4), 0.4, dtype=np.float32)
    rgba[..., 3] = 1
    rgba[0, 3, 3] = 0
    common = np.array([[True, True, False, False], [False] * 4])
    overview = DisplayFrame((8, 4), rgba, True, common_coverage=common, tone_levels=(0.0, 1.0))
    region = Region(2, 0, 6, 2)
    row = np.array([[[0.25, 0.25, 0.25, 1], [0.15, 0.15, 0.15, 1], [0, 0, 0, 0]]], np.float32)
    detail = DisplayFrame(
        overview.output_size,
        row.repeat(2, axis=0).repeat(2, axis=1),
        True,
        common_coverage=common[:1, 1:].repeat(2, axis=0).repeat(2, axis=1),
    )

    def row_colors() -> list[tuple[int, int, int]]:
        app.processEvents()
        canvas = viewport.canvas

        def grab() -> QImage:
            if isinstance(canvas, OpenGLPreview):
                return canvas.grabFramebuffer()
            return canvas.grab().toImage()

        image = grab()
        if image.size() != canvas.size() * image.devicePixelRatio():
            # The first grab after show can carry a pending resize; it is applied by now.
            image = grab()
        assert not image.isNull()
        rect = viewport.image_rect()
        y = int((rect.y() + rect.height() / 4) * image.height() / canvas.height())
        colors = []
        for column in range(4):
            color = image.pixelColor(
                int((rect.x() + rect.width() * (column + 0.5) / 4) * image.width() / canvas.width()),
                y,
            )
            colors.append((color.red(), color.green(), color.blue()))
        return colors

    try:
        secondary = next((screen for screen in app.screens() if screen != app.primaryScreen()), None)
        if secondary is not None:
            window.move(secondary.availableGeometry().center() - window.rect().center())
        window.show()
        selection = window._preview_selection()
        state = window._preview_state
        assert state.complete(state.start(selection), selection, PreviewResult(overview)) is not None
        window._update_preview_view()
        viewport.midtones.setValue(37)
        viewport.set_detail(region, detail)
        before = row_colors()
        rect = viewport.image_rect()
        assert viewport.backend == ("OpenGL" if use_gpu else "CPU")
        assert before[0] != before[1] and before[3] == BACKGROUND_RGB
        assert window.overlap_check.isEnabled()

        window.overlap_check.click()
        highlighted = row_colors()
        assert highlighted[0] != before[0]
        np.testing.assert_allclose(highlighted[1], highlighted[0], atol=1, rtol=0)
        assert highlighted[2:] == before[2:]
        assert viewport.details == (region,) and viewport.image_rect() == rect
        assert "native samples" in viewport._backend.text().casefold()

        window.overlap_check.click()
        assert row_colors() == before
        assert viewport.details == (region,) and viewport.image_rect() == rect
    finally:
        window.close()
        window.deleteLater()
        app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.setQuitOnLastWindowClosed(quit_on_close)


def test_gpu_memory_readout_text() -> None:
    pytest.importorskip("PySide6")
    from astromosaic.ui.gpu_mosaic import GpuResources
    from astromosaic.ui.sky_viewport import format_bytes, resources_text

    assert format_bytes(412 * 1024**2) == "412 MiB"
    assert format_bytes(36944) == "37 KiB"
    assert format_bytes(0) == "0 KiB"
    assert format_bytes(6 * 1024**3) == "6.0 GiB"
    resources = GpuResources("GPU", 6 * 1024**3, 23, 30 * 1024**2, 200 * 1024**2, 9, 1024**2, 0)
    text = resources_text(resources)
    assert text.splitlines()[1] == "Textures: 231 MiB of a 6.0 GiB budget"
    assert "23 panels" in text and "9 pages" in text and "Detail grids" not in text
    assert "Detail grids: 2 MiB" in resources_text(replace(resources, detail_bytes=2 * 1024**2))


def test_plain_drags_move_and_roll_the_panorama_and_other_drags_pan(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from astromosaic.pipeline.mosaic import RenderSpec
    from astromosaic.pipeline.sky_drag import SkyDrag
    from astromosaic.ui.sky_viewport import SkyViewport

    if "QT_QPA_PLATFORM" not in os.environ:
        monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = cast(QApplication | None, QApplication.instance()) or QApplication([])
    app.setQuitOnLastWindowClosed(False)
    # The analytic GPU view is not needed to follow the drag state.
    monkeypatch.setattr(SkyViewport, "can_drag_sky", property(lambda self: True))
    viewport = SkyViewport(use_gpu=False)
    viewport.resize(400, 320)
    spec = RenderSpec((130.0, 35.0), (301, 201), 360.0, 0.0, projection="CAR")
    rgba = np.ones((201, 301, 4), dtype=np.float32)
    rgba.setflags(write=False)
    dragged: list[RenderSpec] = []
    viewport.grid_dragged.connect(dragged.append)
    try:
        viewport.show()
        viewport.set_frame(DisplayFrame((301, 201), rgba, True))
        viewport.set_sky_grid(spec)
        app.processEvents()
        canvas = viewport.canvas
        rect = viewport.image_rect()
        start = rect.center().toPoint() + QPoint(12, -8)
        end = start + QPoint(40, 6)

        def drag(button: Qt.MouseButton, modifier: Qt.KeyboardModifier) -> None:
            QTest.mousePress(canvas, button, modifier, start)
            QTest.mouseMove(canvas, end)
            QTest.mouseRelease(canvas, button, modifier, end)

        drag(Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        assert len(dragged) == 1 and dragged[0].center != spec.center
        assert viewport.image_rect() == rect  # the panorama moved, not the view
        assert not viewport.sky_dragging

        # Shift holds the move to the larger, horizontal travel: the same as a level drag.
        viewport.cancel_sky_drag()
        drag(Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier)
        press, pointer = viewport._output_pixel(start.toPointF()), viewport._output_pixel(end.toPointF())
        expected = SkyDrag.begin(spec, "move", press)
        assert expected is not None
        level = expected.finish(expected.update((pointer[0], press[1])))
        assert dragged[1].center == pytest.approx(level.center, abs=1e-9)
        assert dragged[1].rotation_deg == pytest.approx(level.rotation_deg, abs=1e-9)

        viewport.cancel_sky_drag()
        drag(Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier)
        assert len(dragged) == 3 and dragged[2].rotation_deg != pytest.approx(0.0)

        # A click selects instead of dragging; the middle button and Space+drag pan.
        viewport.cancel_sky_drag()
        QTest.mouseClick(canvas, Qt.MouseButton.LeftButton, pos=start)
        assert len(dragged) == 3
        drag(Qt.MouseButton.MiddleButton, Qt.KeyboardModifier.NoModifier)
        panned = viewport.image_rect()
        assert (panned.x() - rect.x(), panned.y() - rect.y()) == pytest.approx((40, 6))
        surface = viewport._surface
        surface.setFocus()
        QTest.keyPress(surface, Qt.Key.Key_Space)
        drag(Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        QTest.keyRelease(surface, Qt.Key.Key_Space)
        moved = viewport.image_rect()
        assert (moved.x() - panned.x(), moved.y() - panned.y()) == pytest.approx((40, 6))
        assert len(dragged) == 3
    finally:
        viewport.close()


def test_rulers_create_move_and_remove_guides(monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from astromosaic.pipeline.framing import SkyPose
    from astromosaic.pipeline.mosaic import RenderSpec
    from astromosaic.pipeline.rulers import Guide
    from astromosaic.ui.sky_viewport import SkyViewport

    if "QT_QPA_PLATFORM" not in os.environ:
        monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = cast(QApplication | None, QApplication.instance()) or QApplication([])
    app.setQuitOnLastWindowClosed(False)
    viewport = SkyViewport(use_gpu=False)
    viewport.resize(500, 400)
    spec = RenderSpec((130.0, 35.0), (401, 301), 360.0, 0.0, crop=Region(50, 20, 301, 201))
    rgba = np.ones((201, 301, 4), dtype=np.float32)
    rgba.setflags(write=False)
    edits: list[tuple[Guide, ...]] = []
    viewport.guides_changed.connect(edits.append)
    try:
        viewport.show()
        viewport.set_frame(DisplayFrame((301, 201), rgba, True))
        assert viewport.ruler_profile("x") is None  # degrees need the sky grid
        viewport.set_sky_grid(spec, SkyPose(spec.center, 0.0))
        app.processEvents()
        assert viewport.top_ruler.isVisible() and viewport.left_ruler.isVisible()
        coords, angles, per_pixel = viewport.ruler_profile("x")  # type: ignore[misc]
        assert per_pixel == pytest.approx(0.1) and np.nanmax(angles) > 10
        canvas, rect = viewport.canvas, viewport.image_rect()

        def canvas_global(x: float, y: float) -> QPoint:
            return canvas.mapToGlobal(QPoint(round(x), round(y)))

        # Drag from the top ruler to output row 100 of the crop: full-grid row 120.
        ruler = viewport.top_ruler
        y = rect.y() + 100.5 * rect.height() / 201
        target = ruler.mapFromGlobal(canvas_global(rect.center().x(), y))
        QTest.mousePress(ruler, Qt.MouseButton.LeftButton, pos=QPoint(40, 10))
        QTest.mouseMove(ruler, target)
        QTest.mouseRelease(ruler, Qt.MouseButton.LeftButton, pos=target)
        assert len(edits) == 1 and len(edits[0]) == 1
        guide = edits[0][0]
        assert guide.axis == "horizontal" and abs(guide.position - 120) <= 0.6
        # A guide stays put while the panorama is dragged elsewhere; dragging it moves it.
        start = QPoint(round(rect.center().x()), round(y))
        lower = QPoint(start.x(), round(y + 30))
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
        QTest.mouseMove(canvas, lower)
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, lower)
        assert len(edits) == 2 and edits[1][0].position > guide.position + 10
        # Dropping a guide outside the preview removes it.
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, lower)
        QTest.mouseMove(canvas, QPoint(lower.x(), -40))
        QTest.mouseRelease(
            canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(lower.x(), -40)
        )
        assert edits[-1] == () and viewport.guides == ()
        # Grid and horizon overlays paint without errors, and rulers can be hidden.
        viewport.grid_box.setChecked(True)
        viewport.horizon_box.setChecked(True)
        viewport.set_guides((Guide("vertical", 60.0),))
        assert not canvas.grab().toImage().isNull()
        viewport.rulers_box.setChecked(False)
        assert not viewport.top_ruler.isVisible()
    finally:
        viewport.close()


class _LayeredScene:
    """The parts of a layered GPU scene the ground drag reads."""

    layers = (0, 1)
    ground_offset = None
    # Level frame columns right, down and forward for a view toward RA 0, Dec 0.
    ground_level = np.column_stack(((0.0, -1.0, 0.0), (0.0, 0.0, -1.0), (1.0, 0.0, 0.0)))
    panels = ()


def _ground_viewport(monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    from PySide6.QtWidgets import QApplication

    from astromosaic.alignment.ground_offset import GroundOffset
    from astromosaic.pipeline.mosaic import RenderSpec
    from astromosaic.ui.sky_viewport import SkyViewport

    if "QT_QPA_PLATFORM" not in os.environ:
        monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = cast(QApplication | None, QApplication.instance()) or QApplication([])
    app.setQuitOnLastWindowClosed(False)
    # The analytic GPU view is not needed to follow the drag state.
    monkeypatch.setattr(SkyViewport, "can_drag_sky", property(lambda self: True))
    viewport = SkyViewport(use_gpu=False)
    viewport.resize(400, 320)
    spec = RenderSpec((0.0, 0.0), (301, 201), 360.0, 0.0)
    rgba = np.ones((201, 301, 4), dtype=np.float32)
    rgba.setflags(write=False)
    scene = _LayeredScene()
    scene.ground_offset = GroundOffset()  # type: ignore[assignment]
    frame = replace(DisplayFrame((301, 201), rgba, True), gpu_scene=scene)  # type: ignore[arg-type]
    viewport.show()
    viewport.set_frame(frame)
    viewport.set_sky_grid(spec)
    app.processEvents()
    return viewport, spec


def test_target_switch_routes_drag_to_ground_not_view(monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    from astromosaic.alignment.ground_offset import GroundOffset
    from astromosaic.pipeline.ground_drag import GroundDrag

    viewport, spec = _ground_viewport(monkeypatch)
    grids: list[object] = []
    grounds: list[GroundOffset] = []
    viewport.grid_dragged.connect(grids.append)
    viewport.ground_dragged.connect(grounds.append)
    try:
        canvas = viewport.canvas
        start = viewport.image_rect().center().toPoint()
        end = start + QPoint(30, -12)
        viewport.set_drag_target("ground")
        assert viewport.can_drag_ground
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
        QTest.mouseMove(canvas, end)
        assert viewport.ground_dragging
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, end)
        assert grids == [] and len(grounds) == 1
        press = viewport._output_pixel(start.toPointF())
        pointer = viewport._output_pixel(end.toPointF())
        expected = GroundDrag.begin(
            GroundOffset(), "move", press, spec, _LayeredScene.ground_level
        )
        assert expected is not None
        expected.update(pointer)
        assert grounds[0] == expected.finish()
        assert not viewport.ground_dragging
        # The panorama target drags the grid again.
        viewport.set_drag_target("panorama")
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
        QTest.mouseMove(canvas, end)
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, end)
        assert len(grids) == 1 and len(grounds) == 1
    finally:
        viewport.close()


def test_escape_cancels_a_ground_drag(monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    from astromosaic.alignment.ground_offset import GroundOffset

    viewport, _ = _ground_viewport(monkeypatch)
    grounds: list[GroundOffset] = []
    viewport.ground_dragged.connect(grounds.append)
    saved = GroundOffset(yaw=2.0, ev=0.5)
    try:
        viewport.set_ground_offset(saved)
        viewport.set_drag_target("ground")
        canvas = viewport.canvas
        start = viewport.image_rect().center().toPoint()
        QTest.mousePress(canvas, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, start + QPoint(40, 0))
        QTest.mouseMove(canvas, start + QPoint(0, -40))
        assert viewport.ground_dragging
        surface = viewport._surface
        surface.setFocus()
        QTest.keyPress(surface, Qt.Key.Key_Escape)
        assert not viewport.ground_dragging
        QTest.mouseRelease(canvas, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, start)
        assert grounds == []
        assert viewport._ground_offset == saved
    finally:
        viewport.close()


def test_native_detail_finishing_during_a_ground_drag_is_not_shown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A CPU detail rendered before the drag shows the old ground; it must not cover the scene."""
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    from astromosaic.core import Region

    viewport, _ = _ground_viewport(monkeypatch)
    try:
        viewport.set_drag_target("ground")
        canvas = viewport.canvas
        start = viewport.image_rect().center().toPoint()
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
        QTest.mouseMove(canvas, start + QPoint(30, -12))
        assert viewport.ground_dragging
        detail = viewport.frame
        assert detail is not None
        viewport.set_detail(Region(0, 0, 301, 201), detail)  # an in-flight job finishes
        assert not viewport.details
        QTest.mouseRelease(
            canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start + QPoint(30, -12)
        )
    finally:
        viewport.close()


def test_dark_photo_opens_in_preview_tone_until_the_user_picks_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pytest.importorskip("PySide6")
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from astromosaic.display import photo_needs_stretch
    from astromosaic.ui.sky_viewport import SkyViewport

    app = cast(QApplication | None, QApplication.instance()) or QApplication([])

    def photo(level: float) -> DisplayFrame:
        rgba = np.zeros((8, 8, 4), dtype=np.float32)
        rgba[..., 3] = 1.0
        rgba.setflags(write=False)
        preserved = rgba.copy()
        preserved[..., :3] = level
        preserved.setflags(write=False)
        return DisplayFrame((8, 8), rgba, True, photo_levels=(0.0, 1.0), preserved_rgba=preserved)

    # Linear data shown as sRGB: a median of 0.0006 encodes to about 2 of 255.
    dark, bright = photo(0.0006), photo(0.0077)
    assert photo_needs_stretch(dark) and not photo_needs_stretch(bright)
    assert not photo_needs_stretch(DisplayFrame((8, 8), dark.rgba, True))

    viewport = SkyViewport(use_gpu=False)
    try:
        viewport.set_frame(dark)
        assert viewport.tone_box.currentIndex() == 0
        viewport.set_frame(None)
        viewport.set_frame(bright)
        assert viewport.tone_box.currentIndex() == 1
        # A refresh of the shown photo keeps the tone; a user's pick holds for new previews.
        viewport.set_tone_index(0)
        viewport.set_frame(None)
        viewport.set_frame(bright)
        assert viewport.tone_box.currentIndex() == 0
        # A new project picks from the brightness again.
        viewport.reset_tone_choice()
        viewport.set_frame(None)
        viewport.set_frame(bright)
        assert viewport.tone_box.currentIndex() == 1
    finally:
        viewport.close()
        viewport.deleteLater()
        app.processEvents()


@pytest.mark.skipif(
    os.environ.get("ASTROMOSAIC_TEST_OPENGL") != "1",
    reason="Set ASTROMOSAIC_TEST_OPENGL=1 on a native desktop with OpenGL 3.3.",
)
def test_opengl_first_frame_keeps_the_shown_window() -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QMainWindow

    from astromosaic.ui.sky_viewport import SkyViewport

    app = cast(QApplication | None, QApplication.instance()) or QApplication([])
    if QApplication.platformName() in {"minimal", "offscreen"}:
        pytest.skip("An earlier test started Qt without OpenGL.")
    app.setQuitOnLastWindowClosed(False)
    window = QMainWindow()
    viewport = SkyViewport(use_gpu=True)
    window.setCentralWidget(viewport)
    secondary = next((s for s in app.screens() if s != app.primaryScreen()), None)
    if secondary is not None:
        window.move(secondary.availableGeometry().center())
    window.show()
    try:
        QTest.qWait(200)
        before = int(window.winId())
        rgba = np.ones((2, 3, 4), dtype=np.float32)
        rgba.setflags(write=False)
        viewport.set_frame(DisplayFrame((3, 2), rgba, True))
        QTest.qWait(200)
        assert viewport.backend == "OpenGL"
        # Qt recreates the window, which closes and reopens it, for a late first OpenGL widget.
        assert int(window.winId()) == before
    finally:
        viewport.release_opengl()
        window.close()
        window.deleteLater()


def test_viewport_stays_with_the_cpu_when_no_opengl_context_can_be_made(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pytest.importorskip("PySide6")
    if "QT_QPA_PLATFORM" not in os.environ:
        monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from astromosaic.ui import sky_viewport

    app = cast(QApplication | None, QApplication.instance()) or QApplication([])

    class NoContext:
        def create(self) -> bool:
            return False

    monkeypatch.setattr(sky_viewport, "QOpenGLContext", NoContext)
    monkeypatch.setattr(QApplication, "platformName", staticmethod(lambda: "windows"))
    viewport = sky_viewport.SkyViewport(use_gpu=True)
    try:
        rgba = np.ones((2, 3, 4), dtype=np.float32)
        rgba.setflags(write=False)
        viewport.set_frame(DisplayFrame((3, 2), rgba, True))
        app.processEvents()
        assert viewport.gpu_view is None
        assert not viewport.gpu_scene_enabled
        assert viewport.backend == "CPU"
        assert "OpenGL context" in viewport._backend.toolTip()
    finally:
        viewport.deleteLater()
