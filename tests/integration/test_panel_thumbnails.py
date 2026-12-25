import os
import threading
from collections.abc import Callable
from pathlib import Path
from time import monotonic, sleep

import pytest

from astromosaic.core import Tile
from astromosaic.core.job import JobContext
from astromosaic.pipeline.masking import DETECTION_EDGE
from astromosaic.pipeline.smoke import write_smoke_panel
from astromosaic.storage.project import (
    FileReference,
    MosaicProject,
    ProjectPanel,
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

    settings = QSettings(str(tmp_path / "panel-thumbnails.ini"), QSettings.Format.IniFormat)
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


def _saved_project(tmp_path: Path, count: int = 2) -> Path:
    panels = []
    for index in range(count):
        fits = tmp_path / f"panel-{index}.fits"
        write_smoke_panel(fits)
        panels.append(ProjectPanel(FileReference.capture(fits)))
    project_path = tmp_path / "panels.astromosaic"
    save_project(project_path, MosaicProject(panels=tuple(panels)))
    return project_path


def test_reopened_unmasked_panels_show_previews(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    project_path = _saved_project(tmp_path, count=2)
    window = _window(app, tmp_path)
    try:
        window._open_from_desktop(project_path)
        _until(
            app,
            lambda: (
                window.job is None
                and window._inspection_job is None
                and window._thumbnail_job is None
            ),
        )
        assert [row.preview is not None for row in window.panels.properties.rows] == [True, True]
    finally:
        window.close()
        window.deleteLater()


def test_panel_previews_arrive_one_by_one(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app = _app(monkeypatch)
    from astromosaic.ui import mosaic_job

    project_path = _saved_project(tmp_path, count=2)
    original = mosaic_job._panel_thumbnail
    release = threading.Event()
    second_started = threading.Event()

    def delayed(
        panel: ProjectPanel, edge: int, budget: int, context: JobContext
    ) -> tuple[Tile, tuple[int, int]]:
        if panel.source.path.name == "panel-1.fits":
            second_started.set()
            assert release.wait(timeout=10)
        return original(panel, edge, budget, context)

    monkeypatch.setattr(mosaic_job, "_panel_thumbnail", delayed)
    window = _window(app, tmp_path)
    try:
        window._open_from_desktop(project_path)
        _until(
            app,
            lambda: (
                second_started.is_set()
                and len(window.panels.properties.rows) == 2
                and window.panels.properties.rows[0].preview is not None
            ),
        )
        assert window.panels.properties.rows[1].preview is None
        assert window._thumbnail_job is not None
        assert window.thumbnail_status.isVisible()
        assert window.thumbnail_status.text() == "Building panel list previews… 1 / 2"
        release.set()
        _until(
            app,
            lambda: (
                window.job is None
                and window._inspection_job is None
                and window._thumbnail_job is None
            ),
        )
        assert [row.preview is not None for row in window.panels.properties.rows] == [True, True]
        assert window.thumbnail_status.isHidden()
    finally:
        release.set()
        window.close()
        window.deleteLater()


def test_unreadable_panel_skipped_while_next_gets_preview(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    from astromosaic.ui import mosaic_job

    project_path = _saved_project(tmp_path, count=2)
    original = mosaic_job._panel_thumbnail

    def fail_first(
        panel: ProjectPanel, edge: int, budget: int, context: JobContext
    ) -> tuple[Tile, tuple[int, int]]:
        if panel.source.path.name == "panel-0.fits":
            raise ValueError("unreadable panel")
        return original(panel, edge, budget, context)

    monkeypatch.setattr(mosaic_job, "_panel_thumbnail", fail_first)
    window = _window(app, tmp_path)
    try:
        window._open_from_desktop(project_path)
        _until(
            app,
            lambda: (
                window.job is None
                and window._inspection_job is None
                and window._thumbnail_job is None
            ),
        )
        assert window.panels.properties.rows[0].preview is None
        assert window.panels.properties.rows[1].preview is not None
    finally:
        window.close()
        window.deleteLater()


def test_close_while_thumbnail_waits_ends_cleanly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    from astromosaic.ui import mosaic_job

    project_path = _saved_project(tmp_path, count=2)
    original = mosaic_job._panel_thumbnail
    release = threading.Event()
    second_started = threading.Event()

    def delayed(
        panel: ProjectPanel, edge: int, budget: int, context: JobContext
    ) -> tuple[Tile, tuple[int, int]]:
        if panel.source.path.name == "panel-1.fits":
            second_started.set()
            assert release.wait(timeout=10)
        return original(panel, edge, budget, context)

    monkeypatch.setattr(mosaic_job, "_panel_thumbnail", delayed)
    window = _window(app, tmp_path)
    try:
        window._open_from_desktop(project_path)
        _until(app, lambda: second_started.is_set() and window._thumbnail_job is not None)
        window.close()
        release.set()
        _until(app, lambda: window.isHidden() and window._thumbnail_job is None)
        assert window.isHidden()
    finally:
        release.set()
        window.close()
        window.deleteLater()


@pytest.mark.parametrize("cancel", [False, True])
def test_added_panels_are_read_by_the_foreground_check(
    cancel: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    from PySide6.QtWidgets import QFileDialog

    from astromosaic.ui import mosaic_job

    files = [tmp_path / f"added-{index}.fits" for index in range(2)]
    for file in files:
        write_smoke_panel(file)
    monkeypatch.setattr(
        QFileDialog, "getOpenFileNames", lambda *_args, **_kwargs: ([str(f) for f in files], "")
    )
    window = _window(app, tmp_path)
    original = mosaic_job._panel_thumbnail
    reads: list[str] = []

    def counted(
        panel: ProjectPanel, edge: int, budget: int, context: JobContext
    ) -> tuple[Tile, tuple[int, int]]:
        if cancel and window.job is not None and not reads:
            window.job.cancel()
        if edge == DETECTION_EDGE:
            reads.append(panel.source.path.name)
        return original(panel, edge, budget, context)

    monkeypatch.setattr(mosaic_job, "_panel_thumbnail", counted)
    try:
        window.add_button.click()
        _until(
            app,
            lambda: (
                len(window.panels.properties.rows) == 2
                and window.job is None
                and window._inspection_job is None
                and window._thumbnail_job is None
            ),
        )
        # A cancelled check leaves the pictures to the background job.
        assert [row.preview is not None for row in window.panels.properties.rows] == [True, True]
        if not cancel:
            assert sorted(reads) == ["added-0.fits", "added-1.fits"]
    finally:
        monkeypatch.setattr(window, "_confirm_discard", lambda: True)
        window.close()
        window.deleteLater()
