"""Desktop Straighten tool, SkyViewport line mode, and ProjectSettings shift/lock (R4c)."""

import os
from pathlib import Path
from typing import cast

import numpy as np
import pytest
from composition_scene import scene_project

from astromosaic.core.job import JobContext
from astromosaic.display import DisplayFrame
from astromosaic.pipeline.framing import SkyPose
from astromosaic.pipeline.mosaic import RenderSpec
from astromosaic.storage.placement import sky_framing
from astromosaic.storage.project import MosaicProject

pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtGui import QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from astromosaic.ui.preview_state import PreviewResult
from astromosaic.ui.project_settings import ProjectSettings
from astromosaic.ui.project_window import ProjectWindow
from astromosaic.ui.sky_viewport import SkyViewport


@pytest.fixture
def app(monkeypatch: pytest.MonkeyPatch) -> QApplication:
    if "QT_QPA_PLATFORM" not in os.environ:
        monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    instance = cast(QApplication | None, QApplication.instance()) or QApplication([])
    instance.setQuitOnLastWindowClosed(False)
    return instance


def _frame(size: tuple[int, int] = (300, 200)) -> DisplayFrame:
    rgba = np.full((size[1], size[0], 4), 0.2, dtype=np.float32)
    rgba[..., 3] = 1.0
    rgba.setflags(write=False)
    return DisplayFrame(size, rgba, True)


def test_sky_viewport_line_mode_draw_escape_and_painting(app: QApplication) -> None:
    viewport = SkyViewport(use_gpu=False)
    viewport.resize(420, 300)
    drawn: list[tuple[tuple[float, float], tuple[float, float]]] = []
    cancelled: list[bool] = []
    viewport.line_drawn.connect(lambda first, second: drawn.append((first, second)))
    viewport.line_tool_cancelled.connect(lambda: cancelled.append(True))
    try:
        viewport.show()
        viewport.set_frame(_frame((300, 200)))
        app.processEvents()
        canvas = viewport.canvas
        rect = viewport.image_rect()
        viewport.set_lines([(((20.0, 20.0), (20.0, 180.0)), "vertical")])
        plain_image = canvas.grab().toImage()

        viewport.set_line_tool(True)
        assert viewport.line_tool
        assert canvas.cursor().shape() == Qt.CursorShape.CrossCursor
        active_image = canvas.grab().toImage()
        assert active_image != plain_image

        start = QPoint(round(rect.x() + rect.width() * 0.25), round(rect.y() + rect.height() * 0.2))
        end = QPoint(round(rect.x() + rect.width() * 0.25), round(rect.y() + rect.height() * 0.8))
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
        QTest.mouseMove(canvas, end)
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, end)
        assert len(drawn) == 1
        expected_start = (
            (start.x() - rect.x()) * 300 / rect.width() - 0.5,
            (start.y() - rect.y()) * 200 / rect.height() - 0.5,
        )
        expected_end = (
            (end.x() - rect.x()) * 300 / rect.width() - 0.5,
            (end.y() - rect.y()) * 200 / rect.height() - 0.5,
        )
        assert drawn[0][0] == pytest.approx(expected_start, abs=1.0)
        assert drawn[0][1] == pytest.approx(expected_end, abs=1.0)

        # Esc cancels a line being drawn first, then cancels the tool on the next press.
        surface = viewport._surface
        surface.setFocus()
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
        QTest.mouseMove(canvas, end)
        QTest.keyPress(surface, Qt.Key.Key_Escape)
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, end)
        assert len(drawn) == 1
        assert cancelled == []
        QTest.keyPress(surface, Qt.Key.Key_Escape)
        assert cancelled == [True]

        # Painting skips lines while a sky drag view is shown.
        viewport.set_sky_grid(RenderSpec((0.0, 0.0), (300, 200), 360.0, 0.0))
        painter_image = plain_image.copy()
        painter = QPainter(painter_image)
        viewport._line_drag = None
        viewport._sky_view = object()  # type: ignore[assignment]
        viewport._paint_lines(painter, rect)
        painter.end()
        assert painter_image == plain_image

        viewport.set_line_tool(False)
        assert not viewport.line_tool
        assert canvas.cursor().shape() != Qt.CursorShape.CrossCursor
    finally:
        viewport.close()


def test_project_settings_shift_and_center_lock(app: QApplication) -> None:
    parent = QWidget()
    spec = RenderSpec((10.0, 20.0), (400, 300), 360.0, 0.0, shift=(12.34, -5.67))
    project = MosaicProject(render=spec, auto_frame_preview=True)
    level = SkyPose((10.0, 20.0), 0.0)
    try:
        dialog = ProjectSettings(project, parent, preview_grid=spec, level=level)
        assert not dialog.shift_x.isEnabled()
        assert not dialog.shift_y.isEnabled()
        kept = dialog.settings()
        assert kept.render.shift == (12.34, -5.67)
        assert "center" not in kept.frame_locks

        dialog.auto_frame.setChecked(False)
        assert dialog.shift_x.isEnabled()
        assert dialog.shift_y.isEnabled()
        dialog.shift_x.setValue(45.5)
        dialog.shift_y.setValue(-20.0)
        dialog.view_angles["roll"].setValue(3.5)
        updated = dialog.settings()
        assert not updated.auto_frame_preview
        assert updated.render.shift == (45.5, -20.0)
        assert "center" in updated.frame_locks
        dialog.deleteLater()
    finally:
        parent.close()


def test_straighten_tool_commits_one_undo_step_and_restores_old_render(
    app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = scene_project(tmp_path)
    framing = sky_framing(project, JobContext())
    settings = QSettings(str(tmp_path / "workspace.ini"), QSettings.Format.IniFormat)
    window = ProjectWindow(use_gpu=False, preferences=settings)
    window.live_preview_action.setChecked(False)
    monkeypatch.setattr(window, "_preview", lambda: None)
    try:
        window._set_project(project, None)
        window.layer_box.setCurrentIndex(window.layer_box.findText("Sky"))
        selection = window._preview_selection()
        state = window._preview_state
        size = framing.grid.output_region()
        overview = state.complete(
            state.start(selection),
            selection,
            PreviewResult(
                _frame((size.width, size.height)),
                fitted_grid=framing.grid if framing.fitted else None,
                level=framing.level,
            ),
        )
        assert overview is not None
        window._update_preview_view()
        window._layer_controls()
        assert window.straighten_button.isEnabled()

        old_render = window.project.render
        window.straighten_button.click()
        assert window.viewport.line_tool
        assert not window.straighten_controls.isHidden()
        assert not window.apply_straighten_button.isEnabled()
        assert not window.edit_crop_button.isEnabled()

        w, h = size.width, size.height
        window.viewport.line_drawn.emit((w * 0.35, h * 0.25), (w * 0.38, h * 0.75))
        window.viewport.line_drawn.emit((w * 0.25, h * 0.50), (w * 0.75, h * 0.53))
        assert window.apply_straighten_button.isEnabled()
        assert window.project.straighten_lines == ()  # draft does not commit

        window.apply_straighten_button.click()
        assert not window.viewport.line_tool
        assert len(window.project.straighten_lines) == 2
        assert window.project.render != old_render
        assert window.undo_action.text() == "&Undo Straighten"

        window.undo_action.trigger()
        assert window.project.render == old_render
        assert window.project.straighten_lines == ()
        window._saved = window.project
    finally:
        window.close()
        window.deleteLater()
        app.processEvents()
