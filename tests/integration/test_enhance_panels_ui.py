"""Offscreen UI tests for Enhance Panels dialog, EnhanceJob and panel badges."""

from __future__ import annotations

import os
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import pytest
from astropy.io import fits

from astromosaic.pipeline.enhancement import (
    CACHE_ENV,
    BxtSettings,
    EnhancementSettings,
    NxtSettings,
    ProjectEnhancement,
)
from astromosaic.storage.project import FileReference, MosaicProject, ProjectPanel

if TYPE_CHECKING:
    from PySide6.QtWidgets import QApplication

    from astromosaic.ui.enhance_panels import EnhancePanelsDialog
    from astromosaic.ui.project_window import ProjectWindow

_FAKE_CLI = Path(__file__).resolve().parents[1] / "fixtures" / "fake_rc_astro.py"


def _app(monkeypatch: pytest.MonkeyPatch) -> QApplication:
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    if "QT_QPA_PLATFORM" not in os.environ:
        monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance()
    if not isinstance(app, QApplication):
        app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    return app


def _write_fits(path: Path) -> FileReference:
    data = np.full((16, 16), 0.25, dtype=np.float32)
    fits.PrimaryHDU(data).writeto(path, overwrite=True)
    return FileReference.capture(path)


def _two_panel_project(tmp_path: Path, *, enabled: bool = False) -> MosaicProject:
    panels = (
        ProjectPanel(_write_fits(tmp_path / "panel1.fits")),
        ProjectPanel(_write_fits(tmp_path / "panel2.fits")),
    )
    return MosaicProject(
        panels=panels,
        enhancement=ProjectEnhancement(enabled=enabled),
    )


def _wait_until(app: QApplication, predicate: object, *, message: str) -> None:
    from PySide6.QtTest import QTest

    assert callable(predicate)
    for _ in range(250):
        app.processEvents()
        if predicate():
            return
        QTest.qWait(20)
    raise AssertionError(message)


def _close_window(window: ProjectWindow, app: QApplication) -> None:
    if not window.close():
        _wait_until(
            app,
            lambda: (
                window.job is None
                and window._inspection_job is None
                and window._enhancement_status_job is None
            ),
            message="Timed out waiting for ProjectWindow background jobs to stop.",
        )
        window.close()
    window.deleteLater()
    app.processEvents()


def test_enhance_panels_dialog_settings_validation_and_run_hint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    monkeypatch.setenv(CACHE_ENV, str(tmp_path / "cache"))

    from PySide6.QtCore import Qt

    from astromosaic.ui.enhance_panels import EnhancePanelsDialog

    project = _two_panel_project(tmp_path, enabled=False)
    hint = "Install the RC Astro CLI, then use Settings > RC Astro… to check it."
    dialog: EnhancePanelsDialog = EnhancePanelsDialog(
        project, can_run=False, run_hint=hint
    )
    dialog.show()
    try:
        _wait_until(
            app,
            lambda: dialog._job is None,
            message="Timed out waiting for EnhancePanelsDialog panel check.",
        )
        assert not dialog.run_button.isEnabled()
        assert dialog.run_hint_label.text() == hint

        dialog.enabled_check.setChecked(True)
        dialog.bxt_enabled.setChecked(False)
        dialog.nxt_enabled.setChecked(False)
        dialog.accept()
        assert dialog.result() == 0
        assert dialog.error_label.isVisible()
        assert dialog.error_label.text() == "Enable at least one product."

        dialog.bxt_enabled.setChecked(True)
        dialog.bxt_correct_only.setChecked(False)
        dialog.sharpen_stars.setValue(0.4)
        dialog.adjust_star_halos.setValue(0.2)
        dialog.sharpen_nonstellar.setValue(0.6)
        dialog.auto_nonstellar_radius.setChecked(False)
        dialog.sky_only.setChecked(False)

        dialog.nxt_enabled.setChecked(True)
        dialog.denoise.setValue(0.8)
        dialog.separate_color.setChecked(True)
        dialog.denoise_color.setValue(0.5)
        dialog.iterations.setValue(3)

        item = dialog.panel_list.item(1)
        assert item is not None
        item.setCheckState(Qt.CheckState.Unchecked)

        dialog._accept_apply()
        assert dialog.result() == 1
        assert not dialog.run_requested

        updated = dialog.result_project()
        assert updated.enhancement.enabled is True
        assert updated.enhancement.settings == EnhancementSettings(
            bxt=BxtSettings(
                correct_only=False,
                sharpen_stars=0.4,
                adjust_star_halos=0.2,
                sharpen_nonstellar=0.6,
                auto_nonstellar_radius=False,
                sky_only=False,
            ),
            nxt=NxtSettings(
                denoise=0.8,
                denoise_color=0.5,
                iterations=3,
            ),
        )
        assert updated.panels[0].enhance is True
        assert updated.panels[1].enhance is False
    finally:
        dialog.close()
        dialog.deleteLater()
        app.processEvents()


def test_panel_row_stores_enhancement_badge(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _app(monkeypatch)
    from astromosaic.ui.panel_table import panel_row

    panel = ProjectPanel(_write_fits(tmp_path / "panel.fits"))
    row = panel_row(panel, None, None, None, enhancement="Missing")
    assert row.values["Enhancement"] == "Missing"
    assert "Enhancement missing" in row.detail


def test_window_enhance_action_job_and_badges(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    monkeypatch.setenv(CACHE_ENV, str(tmp_path / "cache"))

    import astromosaic.ui.project_window as project_window
    from astromosaic.ui.mosaic_job import EnhanceJob
    from astromosaic.ui.project_window import ProjectWindow
    from astromosaic.ui.rc_astro_settings import RcAstroPreferences

    monkeypatch.setattr(
        project_window,
        "load_rc_astro_preferences",
        lambda: RcAstroPreferences(executable=_FAKE_CLI, device="cpu"),
    )
    monkeypatch.setattr(project_window, "locate_rc_astro", lambda prefs: prefs.executable)

    window = ProjectWindow(use_gpu=False)
    try:
        disabled_project = _two_panel_project(tmp_path, enabled=False)
        window._set_project(disabled_project, None)
        assert window.enhance_panels_action.isEnabled()

        monkeypatch.setattr(project_window, "locate_rc_astro", lambda prefs: None)
        window._set_running()
        assert not window.enhance_panels_action.isEnabled()
        assert (
            window.enhance_panels_action.toolTip()
            == "Install the RC Astro CLI, then use Settings > RC Astro… to check it."
        )

        monkeypatch.setattr(project_window, "locate_rc_astro", lambda prefs: prefs.executable)
        enabled_project = replace(
            disabled_project,
            enhancement=ProjectEnhancement(enabled=True),
        )
        window._set_project(enabled_project, None)
        assert window.enhance_panels_action.isEnabled()

        _wait_until(
            app,
            lambda: window._enhancement_status_job is None,
            message="Timed out waiting for initial EnhancementStatusJob.",
        )
        assert window._enhancement_states == {0: "Missing", 1: "Missing"}

        job = EnhanceJob(window.project, _FAKE_CLI, "cpu", window)
        job.start()
        assert job.wait(15_000)
        assert job.error is None
        assert job.result is not None
        project_with_tools, report = job.result
        assert project_with_tools.enhancement.tools is not None
        assert report.built == (0, 1)

        window._finish_enhance(job)
        job.deleteLater()
        assert window.project.enhancement.tools == project_with_tools.enhancement.tools

        _wait_until(
            app,
            lambda: window._enhancement_status_job is None,
            message="Timed out waiting for post-enhance EnhancementStatusJob.",
        )
        assert window._enhancement_states == {0: "Enhanced", 1: "Enhanced"}
        rows = window.panels.properties.rows
        assert [row.values["Enhancement"] for row in rows] == ["Enhanced", "Enhanced"]
    finally:
        _close_window(window, app)


def test_enhance_panels_dialog_accept_and_close_while_checking(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    monkeypatch.setenv(CACHE_ENV, str(tmp_path / "cache"))

    from PySide6.QtTest import QTest

    from astromosaic.ui.enhance_panels import EnhancePanelsDialog

    project = _two_panel_project(tmp_path, enabled=True)
    accepted_dialog = EnhancePanelsDialog(project, can_run=True, run_hint="")
    accepted_dialog.show()
    accepted_dialog.accept()
    QTest.qWait(300)
    app.processEvents()
    accepted_dialog.deleteLater()
    app.processEvents()

    closed_dialog = EnhancePanelsDialog(project, can_run=True, run_hint="")
    closed_dialog.show()
    closed_dialog.close()
    QTest.qWait(300)
    app.processEvents()
    closed_dialog.deleteLater()
    app.processEvents()


def test_enhance_panels_dialog_run_requires_enabled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    monkeypatch.setenv(CACHE_ENV, str(tmp_path / "cache"))

    from astromosaic.ui.enhance_panels import EnhancePanelsDialog

    project = _two_panel_project(tmp_path, enabled=False)
    dialog = EnhancePanelsDialog(project, can_run=True, run_hint="")
    dialog.show()
    try:
        _wait_until(
            app,
            lambda: dialog._job is None,
            message="Timed out waiting for EnhancePanelsDialog panel check.",
        )
        assert not dialog.enabled_check.isChecked()
        assert not dialog.run_button.isEnabled()

        dialog._accept_run()
        assert not dialog.run_requested
        assert dialog.result() == 0

        dialog.enabled_check.setChecked(True)
        assert dialog.run_button.isEnabled()
    finally:
        dialog.close()
        dialog.deleteLater()
        app.processEvents()


def test_enhance_panels_dialog_displays_current_states(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    monkeypatch.setenv(CACHE_ENV, str(tmp_path / "cache"))

    from astromosaic.ui.enhance_panels import EnhancePanelsDialog

    project = replace(
        _two_panel_project(tmp_path, enabled=True),
        enhancement=ProjectEnhancement(
            enabled=True,
            settings=EnhancementSettings(
                bxt=BxtSettings(sharpen_stars=0.25),
                nxt=None,
            ),
        ),
    )
    dialog = EnhancePanelsDialog(
        project,
        can_run=True,
        run_hint="",
        current_states={0: "Enhanced", 1: "Missing"},
    )
    dialog.show()
    try:
        _wait_until(
            app,
            lambda: dialog._job is None,
            message="Timed out waiting for EnhancePanelsDialog panel check.",
        )
        item0 = dialog.panel_list.item(0)
        item1 = dialog.panel_list.item(1)
        assert item0 is not None and item0.text() == "panel1.fits — Enhanced"
        assert item1 is not None and item1.text() == "panel2.fits — Missing"
    finally:
        dialog.close()
        dialog.deleteLater()
        app.processEvents()
