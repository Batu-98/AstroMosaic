"""R6b desktop editors: control points between two panels and lens groups, with undo."""

import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from composition_scene import scene_project  # noqa: E402


@pytest.fixture
def app(monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    if "QT_QPA_PLATFORM" not in os.environ:
        monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    application = QApplication.instance()
    if not isinstance(application, QApplication):
        application = QApplication([])
    application.setQuitOnLastWindowClosed(False)
    return application


def _window(app, tmp_path: Path):  # type: ignore[no-untyped-def]
    from PySide6.QtCore import QSettings

    from astromosaic.ui.project_window import ProjectWindow

    settings = QSettings(str(tmp_path / "workspace.ini"), QSettings.Format.IniFormat)
    window = ProjectWindow(use_gpu=False, preferences=settings)
    window.show()
    return window


def _wait_idle(app, window, seconds: float = 30.0) -> None:  # type: ignore[no-untyped-def]
    deadline = time.monotonic() + seconds
    while window.job is not None and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    app.processEvents()
    assert window.job is None


def _close(app, window) -> None:  # type: ignore[no-untyped-def]
    window._saved = window.project
    for name in ("job", "_inspection_job", "_thumbnail_job", "_detail_job", "_scene_detail_job"):
        job = getattr(window, name, None)
        if job is not None:
            job.cancel()
            assert job.wait(15_000)
    app.processEvents()
    window.close()


def test_control_points_are_picked_saved_and_undone(  # type: ignore[no-untyped-def]
    app, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    del monkeypatch
    from astromosaic.ui.control_points_dialog import ControlPointsView

    window = _window(app, tmp_path)
    try:
        window._set_project(scene_project(tmp_path), None)
        _wait_idle(app, window)
        window.panels.selectRow(0)
        assert window.control_points_action.isEnabled()

        window.control_points_action.trigger()
        _wait_idle(app, window)

        view = window.active_control_points
        assert isinstance(view, ControlPointsView)
        assert view.left.source_size == view.right.source_size
        view.right.picked.emit(30.0, 40.0)  # either side may come first
        view.left.picked.emit(10.0, 20.0)
        view.left.picked.emit(50.0, 60.0)
        view.right.picked.emit(70.0, 80.0)
        view._undo()
        view._redo()
        view.apply_button.click()
        app.processEvents()
        assert window.active_control_points is None

        pairs = window.project.control_pairs
        assert [(p.layer, p.left, p.right) for p in pairs] == [("sky", 0, 1)]
        assert pairs[0].points == ((10.0, 20.0, 30.0, 40.0), (50.0, 60.0, 70.0, 80.0))
        window.undo_action.trigger()
        assert window.project.control_pairs == ()
        window.redo_action.trigger()
        assert window.project.control_pairs == pairs
    finally:
        _close(app, window)


def test_lens_groups_are_saved_and_undone(  # type: ignore[no-untyped-def]
    app, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from astromosaic.ui.control_points_dialog import LensGroupsDialog

    window = _window(app, tmp_path)
    try:
        window._set_project(scene_project(tmp_path), None)
        _wait_idle(app, window)
        window.panels.selectRow(0)

        def name_first(self) -> int:  # type: ignore[no-untyped-def]
            self.table.item(0, 1).setText(" wide ")
            return 1

        monkeypatch.setattr(LensGroupsDialog, "exec", name_first)
        window.lens_groups_action.trigger()
        assert window.project.panels[0].lens_group == "wide"
        assert all(panel.lens_group is None for panel in window.project.panels[1:])
        window.undo_action.trigger()
        assert window.project.panels[0].lens_group is None
    finally:
        _close(app, window)


def test_control_points_redo_does_not_overflow_max_points(  # type: ignore[no-untyped-def]
    app,
) -> None:
    import numpy as np
    from PySide6.QtWidgets import QWidget

    from astromosaic.alignment.control_points import MAX_POINTS, ControlPoint
    from astromosaic.display import DisplayFrame
    from astromosaic.ui.control_points_dialog import ControlPointsView

    frame = DisplayFrame(
        output_size=(16, 16),
        rgba=np.zeros((16, 16, 4), np.float32),
        has_coverage=True,
    )
    initial: list[ControlPoint] = [
        (float(i), float(i), float(i + 1), float(i + 1)) for i in range(MAX_POINTS - 1)
    ]
    parent = QWidget()
    dialog = ControlPointsView(("Left", "Right"), "sky", (frame, frame), initial, parent=parent)
    try:
        assert not dialog.undo_action.isEnabled()
        assert not dialog.redo_action.isEnabled()

        dialog._pick(0, 10.0, 10.0)
        dialog._pick(1, 12.0, 12.0)
        assert len(dialog.points) == MAX_POINTS
        assert dialog.undo_action.isEnabled()
        assert not dialog.redo_action.isEnabled()

        dialog._undo()
        assert len(dialog.points) == MAX_POINTS - 1
        assert not dialog.undo_action.isEnabled()
        assert dialog.redo_action.isEnabled()

        dialog._pick(0, 1.0, 1.0)
        dialog._redo()
        assert len(dialog.points) == MAX_POINTS
        assert dialog._pending is None
        assert dialog.undo_action.isEnabled()
        assert not dialog.redo_action.isEnabled()

        dialog._pick(1, 2.0, 2.0)
        assert len(dialog.points) == MAX_POINTS
        assert dialog._pending is None
    finally:
        dialog.deleteLater()
        parent.deleteLater()


def test_control_points_reversed_order_canvases_and_canonical_pair(  # type: ignore[no-untyped-def]
    app, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    del monkeypatch
    from astromosaic.ui.control_points_dialog import ControlPointsView

    window = _window(app, tmp_path)
    try:
        window._set_project(scene_project(tmp_path), None)
        _wait_idle(app, window)
        window.panels.selectRow(2)
        window.control_points_action.trigger()
        _wait_idle(app, window)

        view = window.active_control_points
        assert isinstance(view, ControlPointsView)
        assert view.first_index == 2
        assert view.second_index == 1
        assert view.other_box is not None
        assert view.other_box.currentData() == 1
        assert view.left.accessibleName() == "Control points in p2.fits"
        assert view.right.accessibleName() == "Control points in p1.fits"

        view.left.picked.emit(11.0, 22.0)
        view.right.picked.emit(33.0, 44.0)
        view.apply_button.click()
        app.processEvents()
        assert window.active_control_points is None

        pairs = window.project.control_pairs
        assert [(p.layer, p.left, p.right) for p in pairs] == [("sky", 1, 2)]
        assert pairs[0].points == ((33.0, 44.0, 11.0, 22.0),)

        window.panels.selectRow(2)
        window.control_points_action.trigger()
        _wait_idle(app, window)
        reopened = window.active_control_points
        assert isinstance(reopened, ControlPointsView)
        assert reopened.points == ((11.0, 22.0, 33.0, 44.0),)
    finally:
        _close(app, window)


def test_control_points_pair_switch_prompts_on_unsaved_edits(  # type: ignore[no-untyped-def]
    app, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from PySide6.QtWidgets import QMessageBox

    from astromosaic.ui.control_points_dialog import ControlPointsView

    buttons = QMessageBox.StandardButton
    prompts: list[str] = []
    answer = buttons.Cancel

    def fake_question(
        parent: object, title: str, text: str, offered: object, default: object
    ) -> QMessageBox.StandardButton:
        del parent, text, offered, default
        prompts.append(title)
        return answer

    monkeypatch.setattr(QMessageBox, "question", fake_question)

    window = _window(app, tmp_path)
    try:
        window._set_project(scene_project(tmp_path), None)
        _wait_idle(app, window)
        window.panels.selectRow(0)
        window.control_points_action.trigger()
        _wait_idle(app, window)

        view = window.active_control_points
        assert isinstance(view, ControlPointsView)
        assert view.other_box is not None
        assert view.layer_box is not None

        # Switching with no unsaved edits does not prompt.
        view.other_box.setCurrentIndex(view.other_box.findData(2))
        _wait_idle(app, window)
        assert prompts == []
        view = window.active_control_points
        assert isinstance(view, ControlPointsView)
        assert view.second_index == 2

        # Add an unsaved point pair and cancel the switch.
        view.left.picked.emit(10.0, 20.0)
        view.right.picked.emit(30.0, 40.0)
        assert view.other_box is not None
        assert view.layer_box is not None
        answer = buttons.Cancel
        view.layer_box.setCurrentIndex(view.layer_box.findData("ground"))
        app.processEvents()
        assert len(prompts) == 1
        assert window.active_control_points is view
        assert window.job is None
        assert view.other_box.currentData() == 2
        assert view.layer_box.currentData() == "sky"
        assert view.points == ((10.0, 20.0, 30.0, 40.0),)
        assert window.project.control_pairs == ()

        # Discard switches without saving the unsaved points.
        answer = buttons.Discard
        view.other_box.setCurrentIndex(view.other_box.findData(1))
        _wait_idle(app, window)
        assert len(prompts) == 2
        view = window.active_control_points
        assert isinstance(view, ControlPointsView)
        assert view.second_index == 1
        assert view.points == ()
        assert window.project.control_pairs == ()

        # Apply saves the current pair's points before switching.
        view.left.picked.emit(15.0, 25.0)
        view.right.picked.emit(35.0, 45.0)
        assert view.layer_box is not None
        answer = buttons.Apply
        view.layer_box.setCurrentIndex(view.layer_box.findData("ground"))
        _wait_idle(app, window)
        assert len(prompts) == 3
        view = window.active_control_points
        assert isinstance(view, ControlPointsView)
        assert view.first_index == 0
        assert view.second_index == 1
        assert view.layer == "ground"
        assert view.points == ()
        pairs = window.project.control_pairs
        assert [(p.layer, p.left, p.right) for p in pairs] == [("sky", 0, 1)]
        assert pairs[0].points == ((15.0, 25.0, 35.0, 45.0),)
    finally:
        _close(app, window)
