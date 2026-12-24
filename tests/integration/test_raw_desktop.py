import os
from argparse import Namespace
from pathlib import Path
from threading import current_thread, main_thread
from time import monotonic, sleep
from typing import Any

import numpy as np
import pytest
import tifffile
from raw_dng import write_dng

from astromosaic.io import RAW_SUFFIXES
from astromosaic.io.decode_cache import CACHE_ENV
from astromosaic.photometry.photo_settings import PhotoProfile
from astromosaic.storage.project import FileReference, MosaicProject, ProjectPanel


@pytest.fixture(autouse=True)
def _raw_decode_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(CACHE_ENV, str(tmp_path / "decode-cache"))


def _make_window(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication

    from astromosaic.ui.project_window import ProjectWindow

    if "QT_QPA_PLATFORM" not in os.environ:
        monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    app.setQuitOnLastWindowClosed(False)
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = ProjectWindow(use_gpu=False, preferences=settings)
    secondary = next((screen for screen in app.screens() if screen != app.primaryScreen()), None)
    window.show_workspace(secondary)

    def idle() -> None:
        deadline = monotonic() + 15
        while window.job is not None or window._inspection_job is not None:
            app.processEvents()
            assert monotonic() < deadline, window.status.text()
            sleep(0.005)

    return app, window, idle


def test_file_dialog_and_drop_accept_raw(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
    from PySide6.QtGui import QDropEvent

    from astromosaic.ui.project_settings import PANEL_FILES, RAW_SUFFIX_ORDER
    from astromosaic.ui.project_window import _PANEL_SUFFIXES

    expected_filter = (
        "Image panels (*.fits *.fit *.fts *.tif *.tiff *.xisf "
        "*.nef *.arw *.cr2 *.cr3 *.dng *.raf *.orf *.rw2 *.pef);;All files (*)"
    )
    assert set(RAW_SUFFIX_ORDER) == RAW_SUFFIXES
    assert PANEL_FILES == expected_filter
    assert _PANEL_SUFFIXES >= RAW_SUFFIXES

    _app, window, idle = _make_window(tmp_path, monkeypatch)
    try:
        good = tmp_path / "good.dng"
        write_dng(good, np.full((64, 96), 900, np.uint16))
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(good))])
        event = QDropEvent(
            QPointF(50, 90),
            Qt.DropAction.CopyAction,
            mime,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        window.dropEvent(event)
        assert event.isAccepted()
        idle()
        assert [panel.source.path for panel in window.project.panels] == [good]
    finally:
        window._saved = window.project
        window.close()


def test_adding_an_unusable_raw_file_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QFileDialog

    from astromosaic.ui.project_settings import PANEL_FILES

    _app, window, idle = _make_window(tmp_path, monkeypatch)
    try:
        good = tmp_path / "good.dng"
        bad = tmp_path / "bad.dng"
        write_dng(good, np.full((64, 96), 900, np.uint16))
        write_dng(bad, np.full((64, 96), 900, np.uint16), model="Unknown")
        before = window.project
        revision = window._revision

        for selection in ([str(bad)], [str(good), str(bad)]):
            monkeypatch.setattr(
                QFileDialog,
                "getOpenFileNames",
                lambda *_args, paths=selection, **_kwargs: (paths, PANEL_FILES),
            )
            window._add()
            idle()
            message = window.status.text()
            assert "bad.dng" in message
            assert "drop" not in message.casefold()
            assert window.project is before
            assert window._revision == revision

        window._session_command(Namespace(action="add", paths=[Path("bad.dng")]), tmp_path)
        idle()
        assert "bad.dng" in window.status.text()
        assert window.project is before
        window._session_command(Namespace(action="add", paths=[Path("good.dng")]), tmp_path)
        idle()
        assert [panel.source.path for panel in window.project.panels] == [good]
    finally:
        window._saved = window.project
        window.close()


def test_relinking_to_an_unusable_raw_file_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QFileDialog

    from astromosaic.ui.project_settings import PANEL_FILES

    _app, window, idle = _make_window(tmp_path, monkeypatch)
    try:
        moved = tmp_path / "moved.dng"
        bad = tmp_path / "bad.dng"
        write_dng(bad, np.full((64, 96), 900, np.uint16), model="Unknown")
        # The saved reference matches the file, so only the RAW check can refuse it.
        reference = FileReference(moved, FileReference.capture(bad).fingerprint)
        project = MosaicProject((ProjectPanel(reference),))
        window._set_project(project, None)
        idle()
        window.panels.selectRow(0)
        before = window.project
        revision = window._revision

        errors: list[tuple[str, str]] = []
        monkeypatch.setattr(
            window, "_error", lambda title, error: errors.append((title, str(error)))
        )
        monkeypatch.setattr(
            QFileDialog,
            "getOpenFileName",
            lambda *_args, **_kwargs: (str(bad), PANEL_FILES),
        )
        window._relink()
        idle()
        assert not errors
        assert "Relink failed" in window.status.text() and "bad.dng" in window.status.text()
        assert window.project is before
        assert window._revision == revision
        assert window.project.panels[0].source.path == moved
    finally:
        window._saved = window.project
        window.close()


def test_raw_relink_reads_the_file_in_the_background(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QFileDialog

    from astromosaic.io import raw as raw_io

    _app, window, idle = _make_window(tmp_path, monkeypatch)
    try:
        source = tmp_path / "moved.dng"
        other = tmp_path / "other.dng"
        write_dng(source, np.full((64, 96), 900, np.uint16))
        write_dng(other, np.full((64, 98), 900, np.uint16))
        old = tmp_path / "old.dng"
        reference = FileReference(old, FileReference.capture(source).fingerprint)
        window._set_project(MosaicProject((ProjectPanel(reference),)), None)
        idle()
        window.panels.selectRow(0)
        threads: list[bool] = []
        open_file = raw_io._open

        def record(path: Path) -> Any:
            threads.append(current_thread() is main_thread())
            return open_file(path)

        monkeypatch.setattr(raw_io, "_open", record)
        errors: list[str] = []
        monkeypatch.setattr(window, "_error", lambda title, error: errors.append(str(error)))
        chosen = [other, source]
        monkeypatch.setattr(
            QFileDialog,
            "getOpenFileName",
            lambda *_args, **_kwargs: (str(chosen.pop(0)), ""),
        )
        window._relink()  # another file: refused at once, without reading it
        assert len(errors) == 1 and "differs" in errors[0]
        assert window.job is None and not threads

        window._relink()
        assert window.job is not None
        window._relink_panel(0, source)  # a second request waits for the first one
        assert "Finish or cancel" in window.status.text()
        checking = window.job
        window._add_paths((source,))
        assert window.job is checking and len(window.project.panels) == 1
        idle()
        assert window.project.panels[0].source.path == source
        assert window.undo_action.isEnabled()
        assert threads and not any(threads)

        window._undo()
        idle()
        window._relink_panel(0, source)
        assert window.job is not None
        window._cancel()
        idle()
        assert window.project.panels[0].source.path == old
    finally:
        window._saved = window.project
        window.close()


def test_raw_panel_profile_is_fixed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication, QPushButton, QWidget

    from astromosaic.ui.project_settings import PanelSettings

    if "QT_QPA_PLATFORM" not in os.environ:
        monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    parent = QWidget()

    raw_path = tmp_path / "frame.dng"
    tif_path = tmp_path / "frame.tif"
    write_dng(raw_path, np.full((64, 96), 900, np.uint16))
    tifffile.imwrite(tif_path, np.full((32, 48), 100, np.uint16))

    for saved in (None, PhotoProfile("srgb")):
        panel = ProjectPanel(FileReference.capture(raw_path), photo_profile=saved)
        dialog = PanelSettings(panel, parent)
        try:
            profile = dialog.photo_profile
            browse = next(
                button
                for button in dialog.findChildren(QPushButton)
                if button.accessibleName() == "Browse for ICC file"
            )
            assert profile.mode.count() == 1
            assert profile.mode.itemText(0) == "Camera RAW (linear)"
            assert not profile.mode.isEnabled()
            assert not profile.path.isEnabled()
            assert not browse.isEnabled()
            assert dialog.settings().photo_profile == saved
        finally:
            dialog.close()

    tif_panel = ProjectPanel(FileReference.capture(tif_path))
    tif_dialog = PanelSettings(tif_panel, parent)
    try:
        profile = tif_dialog.photo_profile
        browse = next(
            button
            for button in tif_dialog.findChildren(QPushButton)
            if button.accessibleName() == "Browse for ICC file"
        )
        assert profile.mode.count() > 1
        assert profile.mode.isEnabled()
        profile.mode.setCurrentIndex(profile.mode.findData("icc"))
        assert profile.path.isEnabled()
        assert browse.isEnabled()
    finally:
        tif_dialog.close()
