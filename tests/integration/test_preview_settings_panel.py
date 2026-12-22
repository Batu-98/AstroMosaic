"""Tests for the PreviewSettingsPanel, Mosaic Settings migration, and debounced refresh."""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from time import monotonic, sleep

import numpy as np
import pytest
from astropy.io import fits

from astromosaic.alignment.ground_offset import GroundOffset
from astromosaic.core import Region
from astromosaic.geometry import tan_output_wcs
from astromosaic.photometry.photo_settings import PhotoProfile, PhotoSettings
from astromosaic.pipeline.mosaic import RenderSpec
from astromosaic.storage.project import FileReference, MosaicProject, ProjectPanel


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

    preferences = QSettings(str(tmp_path / "workspace.ini"), QSettings.Format.IniFormat)
    preferences.setValue("view/liveSkyPreview", False)
    window = ProjectWindow(use_gpu=False, preferences=preferences)
    secondary = next((s for s in app.screens() if s != app.primaryScreen()), None)
    if secondary is not None:
        window.move(secondary.availableGeometry().center() - window.rect().center())
    window.show()
    return window


def _close(app, window) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtCore import QEvent

    window._saved = window.project
    window.close()
    # A running job defers the close; deleting the window before it ends aborts the process.
    deadline = monotonic() + 15
    while window.isVisible() and monotonic() < deadline:
        app.processEvents()
        sleep(0.01)
    assert not window.isVisible(), window.status.text()
    window.deleteLater()
    app.processEvents()
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()


def _until(window, condition: Callable[[], bool], seconds: float = 15) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtTest import QTest

    deadline = monotonic() + seconds
    while not condition() and monotonic() < deadline:
        QTest.qWait(1)
        sleep(0.01)
    assert condition(), window.status.text()


def _write_wcs_fits(path: Path) -> Path:
    size = (32, 24)
    header = tan_output_wcs((10.0, 20.0), size, 2.0, 0.0, Region(0, 0, *size)).to_header()
    fits.writeto(path, np.full((size[1], size[0]), 5.0, dtype=np.float32), header)
    return path


def test_projection_change_rebuilds_after_pause(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from PySide6.QtTest import QTest

    from astromosaic.ui.project_window import ProjectWindow

    app = _app(monkeypatch)
    previews: list[int] = []
    monkeypatch.setattr(ProjectWindow, "_start_preview", lambda self: previews.append(1))
    panel = ProjectPanel(FileReference.capture(_write_wcs_fits(tmp_path / "sky.fits")))
    window = _window(app, tmp_path)
    try:
        window._set_project(MosaicProject((panel,), auto_frame_preview=True), None)
        _until(window, lambda: window._inspection_job is None)
        window.navigation.setCurrentRow(1)
        box = window.preview_settings.projection
        box.setCurrentIndex(box.findData("CAR"))
        QTest.qWait(50)
        assert previews == []
        QTest.qWait(450)
        assert previews == [1]
        assert window.project.render.projection == "CAR"
        assert window.undo_action.text() == "&Undo Change Projection"
    finally:
        _close(app, window)


def test_fixed_grid_keeps_center_and_scale(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from astromosaic.ui.project_window import ProjectWindow

    app = _app(monkeypatch)
    monkeypatch.setattr(ProjectWindow, "_start_preview", lambda self: None)
    spec = RenderSpec((120.0, -30.0), (4000, 1500), 30.0, 2.5, Region(10, 10, 100, 100))
    panel = ProjectPanel(FileReference.capture(_write_wcs_fits(tmp_path / "sky.fits")))
    window = _window(app, tmp_path)
    try:
        window._set_project(MosaicProject((panel,), render=spec, auto_frame_preview=False), None)
        _until(window, lambda: window._inspection_job is None)
        box = window.preview_settings.projection
        box.setCurrentIndex(box.findData("CAR"))
        updated = window.project
        assert not updated.auto_frame_preview
        assert updated.render.projection == "CAR"
        assert updated.render.center == (120.0, -30.0)
        assert updated.render.scale_arcsec == 30.0
        assert updated.render.size == (4000, 1500)
        assert updated.render.crop is None
    finally:
        _close(app, window)


def test_preference_off_turns_auto_frame_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from astromosaic.ui.project_window import ProjectWindow

    app = _app(monkeypatch)
    monkeypatch.setattr(ProjectWindow, "_start_preview", lambda self: None)
    spec = RenderSpec((120.0, -30.0), (4000, 1500), 30.0, 2.5)
    panel = ProjectPanel(FileReference.capture(_write_wcs_fits(tmp_path / "sky.fits")))
    window = _window(app, tmp_path)
    try:
        window._preferences.setValue("preview/projectionKeepsGrid", False)
        window.preview_settings.set_projection_keeps_grid(False)
        window._set_project(MosaicProject((panel,), render=spec, auto_frame_preview=False), None)
        _until(window, lambda: window._inspection_job is None)
        box = window.preview_settings.projection
        box.setCurrentIndex(box.findData("ZEA"))
        assert window.project.render.projection == "ZEA"
        assert window.project.auto_frame_preview is True
    finally:
        _close(app, window)


def test_auto_frame_on_keeps_auto_frame(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from astromosaic.ui.project_window import ProjectWindow

    app = _app(monkeypatch)
    monkeypatch.setattr(ProjectWindow, "_start_preview", lambda self: None)
    panel = ProjectPanel(FileReference.capture(_write_wcs_fits(tmp_path / "sky.fits")))
    window = _window(app, tmp_path)
    try:
        window._set_project(MosaicProject((panel,), auto_frame_preview=True), None)
        _until(window, lambda: window._inspection_job is None)
        box = window.preview_settings.projection
        box.setCurrentIndex(box.findData("PANINI"))
        assert window.project.render.projection == "PANINI"
        assert window.project.auto_frame_preview is True
        assert window.preview_settings.panini_distance.isVisibleTo(window.preview_settings)
    finally:
        _close(app, window)


def test_light_change_is_undoable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from astromosaic.ui.project_window import ProjectWindow

    app = _app(monkeypatch)
    monkeypatch.setattr(ProjectWindow, "_start_preview", lambda self: None)
    panel = ProjectPanel(FileReference.capture(_write_wcs_fits(tmp_path / "sky.fits")))
    window = _window(app, tmp_path)
    try:
        window._set_project(MosaicProject((panel,)), None)
        _until(window, lambda: window._inspection_job is None)
        exposure = window.preview_settings.photo_exposure
        assert exposure.currentData() == "metadata"
        exposure.setCurrentIndex(exposure.findData("manual"))
        assert window.project.photo_settings.exposure == "manual"
        assert window.undo_action.text() == "&Undo Change Light Settings"
        window.undo_action.trigger()
        assert window.project.photo_settings.exposure == "metadata"
        assert exposure.currentData() == "metadata"
    finally:
        _close(app, window)


def test_ground_section_hidden_in_simple(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app = _app(monkeypatch)
    panel = ProjectPanel(FileReference.capture(_write_wcs_fits(tmp_path / "sky.fits")))
    window = _window(app, tmp_path)
    try:
        window._set_project(MosaicProject((panel,), workflow="simple"), None)
        _until(window, lambda: window._inspection_job is None)
        window.navigation.setCurrentRow(1)
        assert not window.preview_settings.ground_section.isVisible()
        window._set_project(replace(window.project, workflow="sky-ground"), None)
        assert window.preview_settings.ground_section.isVisible()
        assert not window.preview_settings.ground_controls.isEnabled()
    finally:
        _close(app, window)


def test_moved_fields_absent_from_mosaic_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from PySide6.QtWidgets import QWidget

    from astromosaic.ui.project_settings import ProjectSettings

    _app(monkeypatch)
    parent = QWidget()
    dialog = ProjectSettings(MosaicProject(), parent)
    try:
        for attr in (
            "projection",
            "panini_distance",
            "photo_exposure",
            "photo_brightness",
            "photo_vignetting",
            "photo_gradient",
            "ground_layer",
            "ground_angles",
            "ground_ev",
            "reset_ground",
        ):
            assert not hasattr(dialog, attr)
        assert dialog.tabs is not None
        tab_names = [dialog.tabs.tabText(i) for i in range(dialog.tabs.count())]
        assert tab_names == ["Sky Grid", "Photo"]
        assert hasattr(dialog, "projection_keeps_grid")
    finally:
        dialog.deleteLater()
        parent.deleteLater()


def test_mosaic_settings_keeps_moved_values(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from PySide6.QtWidgets import QWidget

    from astromosaic.ui.project_settings import ProjectSettings

    _app(monkeypatch)
    parent = QWidget()
    project = MosaicProject(
        render=RenderSpec(
            (45.0, 12.0), (1000, 800), 5.0, projection="PANINI", panini_distance=0.65
        ),
        photo_settings=PhotoSettings(PhotoProfile("srgb"), "manual", "sky-offset", False, False),
        ground_offset=GroundOffset(1.5, -0.5, 0.25, 0.75),
    )
    dialog = ProjectSettings(project, parent)
    try:
        dialog.scale.setText("6.0")
        updated = dialog.settings()
        assert updated.render.scale_arcsec == 6.0
        assert updated.render.projection == "PANINI"
        assert updated.render.panini_distance == 0.65
        assert updated.photo_settings == project.photo_settings
        assert updated.ground_offset == project.ground_offset
    finally:
        dialog.deleteLater()
        parent.deleteLater()


def test_rapid_changes_start_one_preview(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from PySide6.QtTest import QTest

    from astromosaic.ui.project_window import ProjectWindow

    app = _app(monkeypatch)
    previews: list[int] = []
    monkeypatch.setattr(ProjectWindow, "_start_preview", lambda self: previews.append(1))
    panel = ProjectPanel(FileReference.capture(_write_wcs_fits(tmp_path / "sky.fits")))
    window = _window(app, tmp_path)
    try:
        window._set_project(MosaicProject((panel,), auto_frame_preview=True), None)
        _until(window, lambda: window._inspection_job is None)
        window.navigation.setCurrentRow(1)
        ps = window.preview_settings
        ps.photo_exposure.setCurrentIndex(ps.photo_exposure.findData("manual"))
        QTest.qWait(100)
        ps.photo_brightness.setCurrentIndex(ps.photo_brightness.findData("off"))
        QTest.qWait(100)
        ps.projection.setCurrentIndex(ps.projection.findData("CAR"))
        assert previews == []
        QTest.qWait(500)
        assert previews == [1]
    finally:
        _close(app, window)


def test_mosaic_settings_ok_does_not_lock_projection(monkeypatch: pytest.MonkeyPatch) -> None:
    from PySide6.QtWidgets import QWidget

    from astromosaic.ui.project_settings import ProjectSettings

    _app(monkeypatch)
    parent = QWidget()
    saved_grid = RenderSpec((10.0, 20.0), (1000, 800), 2.0, projection="TAN")
    preview_grid = RenderSpec((10.0, 20.0), (1000, 800), 2.0, projection="ZEA")
    project = MosaicProject(render=saved_grid, auto_frame_preview=True)
    dialog = ProjectSettings(project, parent, preview_grid=preview_grid)
    try:
        updated = dialog.settings()
        assert "projection" not in updated.frame_locks
        assert updated.render.projection == "TAN"
    finally:
        dialog.deleteLater()
        parent.deleteLater()


def test_turning_auto_frame_off_saves_the_visible_projection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PySide6.QtWidgets import QWidget

    from astromosaic.ui.project_settings import ProjectSettings

    _app(monkeypatch)
    parent = QWidget()
    saved_grid = RenderSpec((10.0, 20.0), (1000, 800), 2.0, projection="TAN")
    preview_grid = RenderSpec((11.0, 21.0), (4000, 1200), 30.0, projection="ZEA")
    project = MosaicProject(render=saved_grid, auto_frame_preview=True)
    dialog = ProjectSettings(project, parent, preview_grid=preview_grid)
    try:
        dialog.auto_frame.setChecked(False)
        updated = dialog.settings()
        assert not updated.auto_frame_preview
        assert updated.render.projection == "ZEA"
        assert updated.render.size == (4000, 1200)
        assert updated.render.scale_arcsec == 30.0
    finally:
        dialog.deleteLater()
        parent.deleteLater()


def test_tonal_terms_follow_brightness_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    from astromosaic.ui.preview_settings_panel import PreviewSettingsPanel

    _app(monkeypatch)
    panel = PreviewSettingsPanel()
    try:
        panel.set_project(MosaicProject())
        assert panel.photo_brightness.currentData() == "standard"
        assert panel.photo_vignetting.isEnabled()
        assert panel.photo_gradient.isEnabled()

        for mode in ("off", "sky-offset"):
            panel.photo_brightness.setCurrentIndex(panel.photo_brightness.findData(mode))
            assert not panel.photo_vignetting.isEnabled()
            assert not panel.photo_gradient.isEnabled()

        panel.photo_brightness.setCurrentIndex(panel.photo_brightness.findData("standard"))
        assert panel.photo_vignetting.isEnabled()
        assert panel.photo_gradient.isEnabled()
    finally:
        panel.deleteLater()


def test_tonal_term_toggles_write_photo_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    from astromosaic.ui.preview_settings_panel import PreviewSettingsPanel

    _app(monkeypatch)
    panel = PreviewSettingsPanel()
    emitted: list[MosaicProject] = []
    panel.changed.connect(emitted.append)
    try:
        panel.set_project(MosaicProject())
        assert panel.photo_vignetting.isChecked()
        assert panel.photo_gradient.isChecked()

        panel.photo_vignetting.setChecked(False)
        assert len(emitted) == 1
        assert emitted[-1].photo_settings.vignetting is False
        assert emitted[-1].photo_settings.gradient is True

        panel.photo_gradient.setChecked(False)
        assert len(emitted) == 2
        assert emitted[-1].photo_settings.vignetting is False
        assert emitted[-1].photo_settings.gradient is False

        panel.photo_vignetting.setChecked(True)
        assert len(emitted) == 3
        assert emitted[-1].photo_settings.vignetting is True
        assert emitted[-1].photo_settings.gradient is False
    finally:
        panel.deleteLater()
