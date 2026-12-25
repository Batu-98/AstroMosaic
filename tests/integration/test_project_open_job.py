import os
import threading
from collections.abc import Callable
from itertools import pairwise
from pathlib import Path
from time import monotonic, sleep

import pytest

from astromosaic.pipeline.smoke import write_smoke_panel
from astromosaic.storage.project import (
    FileReference,
    MosaicProject,
    ProjectPanel,
    load_project,
    save_project,
)


def _app(monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    if "QT_QPA_PLATFORM" not in os.environ:
        monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance()
    if not isinstance(app, QApplication):
        app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    return app


def _window(app, tmp_path: Path):  # type: ignore[no-untyped-def]
    from PySide6.QtCore import QSettings

    from astromosaic.ui.project_window import ProjectWindow

    settings = QSettings(str(tmp_path / "open-job.ini"), QSettings.Format.IniFormat)
    settings.setValue("view/liveSkyPreview", False)
    window = ProjectWindow(use_gpu=False, preferences=settings)
    secondary = next((s for s in app.screens() if s != app.primaryScreen()), None)
    window.show_workspace(secondary)
    return window


def _until(app, condition: Callable[[], bool]) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtTest import QTest

    deadline = monotonic() + 15
    while not condition():
        assert monotonic() < deadline
        QTest.qWait(1)
        sleep(0.01)
    app.processEvents()


def _saved_project(tmp_path: Path, name: str) -> Path:
    fits = tmp_path / f"{name}.fits"
    write_smoke_panel(fits)
    project_path = tmp_path / f"{name}.astromosaic"
    project = MosaicProject(panels=(ProjectPanel(FileReference.capture(fits)),))
    save_project(project_path, project)
    return project_path


def _slow_load(monkeypatch: pytest.MonkeyPatch) -> None:
    from astromosaic.ui import mosaic_job

    original = load_project

    def delayed(path: Path) -> MosaicProject:
        sleep(0.4)
        return original(path)

    monkeypatch.setattr(mosaic_job, "load_project", delayed)


def test_open_project_stays_responsive(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app = _app(monkeypatch)
    from PySide6.QtCore import QTimer

    project_path = _saved_project(tmp_path, "Slow")
    _slow_load(monkeypatch)
    window = _window(app, tmp_path)
    try:
        ticks = [monotonic()]
        timer = QTimer(window)
        timer.setInterval(10)
        timer.timeout.connect(lambda: ticks.append(monotonic()))
        timer.start()
        window._open_from_desktop(project_path)
        _until(app, lambda: window.job is None and window._inspection_job is None)
        timer.stop()
        ticks.append(monotonic())
        max_gap = max(b - a for a, b in pairwise(ticks))
        assert max_gap < 0.2
        assert window.project_path == project_path
        assert window._recent_projects[0] == project_path
        assert window.panels.properties.rows[0].linked
    finally:
        window.close()
        window.deleteLater()


def test_cancel_open_keeps_current_project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app = _app(monkeypatch)
    current_path = _saved_project(tmp_path, "Current")
    other_path = _saved_project(tmp_path, "Other")
    window = _window(app, tmp_path)
    try:
        window._open_project(current_path)
        before_project = window.project
        before_path = window.project_path
        before_recents = window._recent_projects
        _slow_load(monkeypatch)
        window._open_from_desktop(other_path)
        # Nothing can be saved while a file loads, so the loaded content stays current.
        assert not any(action.isEnabled() for action in window._file_actions)
        window._cancel()
        _until(app, lambda: window.job is None and window._inspection_job is None)
        assert window.project is before_project
        assert window.project_path == before_path
        assert window._recent_projects == before_recents
    finally:
        window.close()
        window.deleteLater()


def test_reference_status_stays_off_main_thread(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    project_path = _saved_project(tmp_path, "Threaded")
    window = _window(app, tmp_path)
    original_status = FileReference.status
    on_main: list[bool] = []

    def tracking_status(self: FileReference) -> str:
        on_main.append(threading.current_thread() is threading.main_thread())
        return original_status(self)

    monkeypatch.setattr(FileReference, "status", tracking_status)
    try:
        window._open_from_desktop(project_path)
        _until(app, lambda: window.job is None and window._inspection_job is None)
        assert on_main
        assert not any(on_main)
    finally:
        window.close()
        window.deleteLater()


def test_open_missing_file_reports_once_and_keeps_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    existing = _saved_project(tmp_path, "Existing")
    missing = tmp_path / "Missing.astromosaic"
    window = _window(app, tmp_path)
    errors: list[str] = []
    monkeypatch.setattr(window, "_error", lambda title, _error: errors.append(title))
    try:
        window._open_project(existing)
        before = window.project
        window._open_from_desktop(missing)
        _until(app, lambda: window.job is None and window._inspection_job is None)
        assert errors == ["Open failed"]
        assert window.project is before
        assert window.project_path == existing
    finally:
        window.close()
        window.deleteLater()


def test_recent_check_keeps_path_added_during_job(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    first = _saved_project(tmp_path, "First")
    second = _saved_project(tmp_path, "Second")
    deleted = _saved_project(tmp_path, "Deleted")
    added = _saved_project(tmp_path, "Added")
    deleted.unlink()
    window = _window(app, tmp_path)
    reports: list[str] = []
    original_report = window._report_operation

    def report(message: str, *args: object, **kwargs: object) -> None:
        reports.append(message)
        original_report(message, *args, **kwargs)

    monkeypatch.setattr(window, "_report_operation", report)
    try:
        window._set_recent((first, deleted, second))
        window._remove_unavailable_recents()
        window._set_recent((added, first, deleted, second))
        _until(app, lambda: window.job is None)
        assert window._recent_projects == (added, first, second)
        assert [text for text in reports if text.startswith(("Removed", "Could not"))] == [
            "Removed 1 unavailable recent project(s)."
        ]
    finally:
        window.close()
        window.deleteLater()
