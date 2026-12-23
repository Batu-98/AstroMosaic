"""Offscreen UI tests for EnhanceTab, EnhanceJob and panel badges."""

from __future__ import annotations

import os
from dataclasses import replace
from pathlib import Path
from time import monotonic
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
from astromosaic.pipeline.project_enhancement import PanelEnhancementState
from astromosaic.storage.project import FileReference, MosaicProject, ProjectPanel

if TYPE_CHECKING:
    from PySide6.QtWidgets import QApplication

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
    # Generous: a wait that gives up deletes a window with a running job, which aborts the process.
    deadline = monotonic() + 60
    while monotonic() < deadline:
        app.processEvents()
        if predicate():
            return
        QTest.qWait(20)
    raise AssertionError(message)


def _close_window(window: ProjectWindow, app: QApplication) -> None:
    if not window.close():
        _wait_until(
            app,
            lambda: not window._background_busy(),
            message="Timed out waiting for ProjectWindow background jobs to stop.",
        )
        window.close()
    window.deleteLater()
    app.processEvents()


def test_enhance_tab_settings_validation_and_run_hint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    monkeypatch.setenv(CACHE_ENV, str(tmp_path / "cache"))

    from PySide6.QtCore import Qt

    from astromosaic.ui.enhance_tab import EnhanceTab

    project = _two_panel_project(tmp_path, enabled=False)
    hint = "Install the RC Astro CLI, then use Settings > RC Astro… to check it."
    tab = EnhanceTab()
    emitted: list[tuple[bool, EnhancementSettings]] = []
    tab.settings_edited.connect(lambda enabled, settings: emitted.append((enabled, settings)))
    tab.set_state(
        project,
        (0, 1),
        {},
        can_edit=True,
        can_run=False,
        run_hint=hint,
    )
    tab.show()
    try:
        assert not tab.run_all_button.isEnabled()
        assert not tab.run_selected_button.isEnabled()
        assert tab.run_hint_label.text() == hint
        assert not tab.selected_check.isEnabled()

        tab.enabled_check.setChecked(True)
        assert len(emitted) == 1
        assert emitted[-1][0] is True
        assert tab.selected_check.isEnabled()
        assert tab.selected_check.checkState() == Qt.CheckState.Checked

        tab.bxt_enabled.setChecked(False)
        tab.nxt_enabled.setChecked(False)
        assert tab.error_label.isVisible()
        assert tab.error_label.text() == "Enable at least one product."
        assert len(emitted) == 2  # turning off bxt emitted; turning off nxt did not

        tab.bxt_enabled.setChecked(True)
        tab.bxt_correct_only.setChecked(False)
        tab.sharpen_stars.setValue(0.4)
        tab.sharpen_stars.editingFinished.emit()
        tab.adjust_star_halos.setValue(0.2)
        tab.adjust_star_halos.editingFinished.emit()
        tab.sharpen_nonstellar.setValue(0.6)
        tab.sharpen_nonstellar.editingFinished.emit()
        tab.auto_nonstellar_radius.setChecked(False)
        tab.sky_only.setChecked(False)

        tab.nxt_enabled.setChecked(True)
        tab.denoise.setValue(0.8)
        tab.denoise.editingFinished.emit()
        tab.separate_color.setChecked(True)
        tab.denoise_color.setValue(0.5)
        tab.denoise_color.editingFinished.emit()
        tab.iterations.setValue(3)
        tab.iterations.editingFinished.emit()

        assert not tab.error_label.isVisible()
        enabled, settings = emitted[-1]
        assert enabled is True
        assert settings == EnhancementSettings(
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
    finally:
        tab.deleteLater()
        app.processEvents()


def test_enhance_tab_tristate_and_status(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app = _app(monkeypatch)
    from PySide6.QtCore import Qt

    from astromosaic.ui.enhance_tab import EnhanceTab

    panels = (
        ProjectPanel(_write_fits(tmp_path / "panel1.fits"), enhance=True),
        ProjectPanel(_write_fits(tmp_path / "panel2.fits"), enhance=False),
    )
    project = MosaicProject(panels=panels, enhancement=ProjectEnhancement(enabled=True))
    tab = EnhanceTab()
    toggled: list[tuple[tuple[int, ...], bool]] = []
    tab.panels_toggled.connect(lambda rows, flag: toggled.append((rows, flag)))
    try:
        tab.set_state(
            project,
            (0, 1),
            {0: "Enhanced", 1: "Missing"},
            can_edit=True,
            can_run=True,
            run_hint="",
        )
        assert tab.selection_label.text() == "2 panels selected"
        assert tab.selected_check.checkState() == Qt.CheckState.PartiallyChecked
        assert tab.status_label.text() == "Enhanced 1 · Off 1"
        assert tab.run_all_button.isEnabled()
        assert tab.run_selected_button.isEnabled()

        tab.selected_check.click()
        assert tab.selected_check.checkState() == Qt.CheckState.Checked
        assert toggled == [((0, 1), True)]

        tab.selected_check.click()
        assert tab.selected_check.checkState() == Qt.CheckState.Unchecked
        assert toggled[-1] == ((0, 1), False)

        tab.set_state(
            project,
            (0, 99),
            {0: "Missing"},
            can_edit=True,
            can_run=True,
            run_hint="",
        )
        assert tab.selection_label.text() == "1 panel selected: panel1.fits"
        assert tab.status_label.text() == "Missing 1"

        tab.set_state(project, (), {}, can_edit=True, can_run=True, run_hint="")
        assert tab.selection_label.text() == "No panel selected"
        assert not tab.selected_check.isEnabled()
        assert tab.run_all_button.isEnabled()
        assert not tab.run_selected_button.isEnabled()
        assert tab.status_label.text() == ""
    finally:
        tab.deleteLater()
        app.processEvents()


def test_panel_row_stores_enhancement_badge(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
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

    from PySide6.QtCore import QItemSelectionModel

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
        assert not hasattr(window, "enhance_panels_action")
        calls: list[int] = []
        monkeypatch.setattr(window, "_rc_astro_settings", lambda: calls.append(1))
        disabled_project = _two_panel_project(tmp_path, enabled=False)
        window._set_project(disabled_project, None)
        assert window.enhance_tab.settings_button.isEnabled()
        window.enhance_tab.settings_button.click()
        assert len(calls) == 1

        enabled_project = replace(
            disabled_project,
            enhancement=ProjectEnhancement(enabled=True),
        )
        window._set_project(enabled_project, None)
        window.inspector_tabs.setCurrentWidget(window.enhance_tab)
        window.panel_inspector_toggle.setChecked(True)

        flags = QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows
        selection = window.panels.selectionModel()
        selection.clearSelection()
        selection.select(window.panels.model().index(0, 0), flags)
        selection.select(window.panels.model().index(1, 0), flags)
        app.processEvents()
        assert window._selected_panel_rows() == (0, 1)

        window._enhance_panels_toggled((0, 1), False)
        assert all(not p.enhance for p in window.project.panels)
        assert window._selected_panel_rows() == (0, 1)

        window._enhance_panels_toggled((0, 1), True)
        assert all(p.enhance for p in window.project.panels)
        assert window._selected_panel_rows() == (0, 1)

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


def test_window_enhance_console_status_and_indicator(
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
        window.show()
        app.processEvents()
        assert window.activity_indicator.isVisible()
        status_layout = window.status.parentWidget().layout()
        assert status_layout is not None
        assert status_layout.itemAt(0).widget() is window.activity_indicator

        window._set_project(_two_panel_project(tmp_path, enabled=True), None)
        _wait_until(
            app,
            lambda: window._enhancement_status_job is None,
            message="Timed out waiting for initial EnhancementStatusJob.",
        )
        _wait_until(
            app,
            lambda: not window._background_busy(),
            message="Timed out waiting for the initial panel jobs.",
        )
        window._update_activity_indicator()
        assert not window.activity_indicator.is_active()

        window._run_enhance()
        assert window.job is not None
        window._update_activity_indicator()
        assert window.activity_indicator.is_active()
        _wait_until(
            app,
            lambda: window.job is None,
            message="Timed out waiting for EnhanceJob.",
        )
        console = window.command_panel.output.toPlainText()
        assert "Enhancing panel 1 (" in console
        assert any(line.startswith("Panel 1 (") and " s" in line for line in console.splitlines())

        _wait_until(
            app,
            lambda: window._enhancement_status_job is None,
            message="Timed out waiting for post-enhance EnhancementStatusJob.",
        )
        _wait_until(
            app,
            lambda: not window._background_busy(),
            message="Timed out waiting for the panel jobs after enhancing.",
        )
        window._update_activity_indicator()
        assert not window.activity_indicator.is_active()
        window._run_enhance()
        _wait_until(
            app,
            lambda: window.job is None,
            message="Timed out waiting for cached EnhanceJob.",
        )
        console_after_reuse = window.command_panel.output.toPlainText()
        assert "reused from cache" in console_after_reuse

        stage = "Panel 1 (x.fits) · BXT: processing"
        fake_job = EnhanceJob(window.project, _FAKE_CLI, "cpu", window)
        window.job = fake_job
        window._job_revision = window._revision
        window.cancel_button.setEnabled(True)
        window._job_stage(stage)
        window._progress(500, 1000)
        assert window.status.text() == stage
        assert window.progress.value() == 50
        window.job = None
        fake_job.deleteLater()
    finally:
        _close_window(window, app)


def test_enhance_tab_disables_all_controls_when_not_editable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    from astromosaic.ui.enhance_tab import EnhanceTab

    panels = (
        ProjectPanel(_write_fits(tmp_path / "panel1.fits"), enhance=True),
        ProjectPanel(_write_fits(tmp_path / "panel2.fits"), enhance=True),
    )
    project = MosaicProject(
        panels=panels,
        enhancement=ProjectEnhancement(
            enabled=True,
            settings=EnhancementSettings(
                bxt=BxtSettings(correct_only=False),
                nxt=NxtSettings(denoise_color=0.5),
            ),
        ),
    )
    tab = EnhanceTab()
    try:
        tab.set_state(project, (0, 1), {}, can_edit=False, can_run=True, run_hint="")
        for control in (
            tab.enabled_check,
            tab.bxt_enabled,
            tab.bxt_correct_only,
            tab.sky_only,
            tab.sharpen_stars,
            tab.adjust_star_halos,
            tab.sharpen_nonstellar,
            tab.auto_nonstellar_radius,
            tab.nxt_enabled,
            tab.denoise,
            tab.separate_color,
            tab.denoise_color,
            tab.iterations,
            tab.selected_check,
            tab.run_all_button,
            tab.run_selected_button,
        ):
            assert not control.isEnabled()
    finally:
        tab.deleteLater()
        app.processEvents()


def test_enhance_tab_run_requires_an_enhanced_panel(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    from astromosaic.ui.enhance_tab import EnhanceTab

    panels = (
        ProjectPanel(_write_fits(tmp_path / "panel1.fits"), enhance=False),
        ProjectPanel(_write_fits(tmp_path / "panel2.fits"), enhance=False),
    )
    project = MosaicProject(panels=panels, enhancement=ProjectEnhancement(enabled=True))
    tab = EnhanceTab()
    emitted: list[object] = []
    tab.run_requested.connect(emitted.append)
    try:
        tab.set_state(project, (0, 1), {}, can_edit=True, can_run=True, run_hint="")
        assert not tab.run_all_button.isEnabled()
        assert not tab.run_selected_button.isEnabled()

        with_one = replace(project, panels=(replace(panels[0], enhance=True), panels[1]))
        tab.set_state(with_one, (0, 1), {}, can_edit=True, can_run=True, run_hint="")
        assert tab.run_all_button.isEnabled()
        assert tab.run_selected_button.isEnabled()
        tab.run_all_button.click()
        tab.run_selected_button.click()
        assert emitted == [None, (0,)]

        tab.set_state(with_one, (1,), {}, can_edit=True, can_run=True, run_hint="")
        assert tab.run_all_button.isEnabled()
        assert not tab.run_selected_button.isEnabled()

        tab.set_state(with_one, (), {}, can_edit=True, can_run=True, run_hint="")
        assert tab.run_all_button.isEnabled()
        assert not tab.run_selected_button.isEnabled()
    finally:
        tab.deleteLater()
        app.processEvents()


def test_enhance_tab_bxt_starts_with_default_sharpen_strengths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    from astromosaic.ui.enhance_tab import EnhanceTab

    project = _two_panel_project(tmp_path, enabled=True)
    tab = EnhanceTab()
    try:
        tab.set_state(project, (0, 1), {}, can_edit=True, can_run=True, run_hint="")
        spins = (tab.sharpen_stars, tab.adjust_star_halos, tab.sharpen_nonstellar)
        assert not tab.bxt_correct_only.isChecked()
        assert all(spin.isEnabled() for spin in spins)
        assert all(spin.value() == 0.25 for spin in spins)

        tab.bxt_correct_only.setChecked(True)
        assert all(not spin.isEnabled() for spin in spins)
    finally:
        tab.deleteLater()
        app.processEvents()


def test_window_enhance_settings_edited_commits_and_adds_undo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    monkeypatch.setenv(CACHE_ENV, str(tmp_path / "cache"))

    import astromosaic.ui.project_window as project_window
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
        window._set_project(_two_panel_project(tmp_path, enabled=False), None)
        assert window._history.undo_label is None

        edited = EnhancementSettings(BxtSettings(), NxtSettings(denoise=0.5))
        window.enhance_tab.settings_edited.emit(True, edited)

        assert window.project.enhancement.enabled is True
        assert window.project.enhancement.settings.nxt is not None
        assert window.project.enhancement.settings.nxt.denoise == 0.5
        assert window._history.undo_label == "Change RC Astro enhancement"
        window._undo()
        assert window.project.enhancement.enabled is False
        assert window._history.undo_label is None
    finally:
        _close_window(window, app)


def test_window_run_enhance_launches_once_when_idle(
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
    launched: list[tuple[object, str]] = []
    try:
        window._set_project(_two_panel_project(tmp_path, enabled=True), None)
        _wait_until(
            app,
            lambda: window._enhancement_status_job is None,
            message="Timed out waiting for EnhancementStatusJob.",
        )
        monkeypatch.setattr(window, "_launch_job", lambda job, msg: launched.append((job, msg)))

        window.enhance_tab.run_requested.emit(None)
        assert len(launched) == 1
        assert isinstance(launched[0][0], EnhanceJob)
        assert launched[0][0].indices is None
        assert launched[0][1] == "Enhancing panels with RC Astro…"

        window.enhance_tab.run_requested.emit((0,))
        assert len(launched) == 2
        assert isinstance(launched[1][0], EnhanceJob)
        assert launched[1][0].indices == (0,)
        assert launched[1][1] == "Enhancing selected panels with RC Astro…"

        monkeypatch.setattr(window, "_is_running", lambda: True)
        window.enhance_tab.run_requested.emit(None)
        window.enhance_tab.run_requested.emit((0,))
        assert len(launched) == 2
        monkeypatch.delattr(window, "_is_running")
    finally:
        for job, _msg in launched:
            if isinstance(job, EnhanceJob):
                job.deleteLater()
        _close_window(window, app)


def test_window_multi_selection_survives_toggle_and_refresh(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    monkeypatch.setenv(CACHE_ENV, str(tmp_path / "cache"))

    from PySide6.QtCore import QItemSelectionModel

    import astromosaic.ui.project_window as project_window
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
        window._set_project(_two_panel_project(tmp_path, enabled=True), None)
        flags = QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows
        selection = window.panels.selectionModel()
        selection.clearSelection()
        selection.select(window.panels.model().index(0, 0), flags)
        selection.select(window.panels.model().index(1, 0), flags)
        app.processEvents()
        assert window._selected_panel_rows() == (0, 1)

        window.enhance_tab.panels_toggled.emit((0, 1), False)
        assert not any(panel.enhance for panel in window.project.panels)
        assert window._selected_panel_rows() == (0, 1)
        window.enhance_tab.panels_toggled.emit((0, 1), True)
        assert all(panel.enhance for panel in window.project.panels)
        assert window._selected_panel_rows() == (0, 1)
        window._refresh(window.panels.currentIndex().row())
        assert window._selected_panel_rows() == (0, 1)
        _wait_until(
            app,
            lambda: window._enhancement_status_job is None,
            message="Timed out waiting for EnhancementStatusJob.",
        )
    finally:
        _close_window(window, app)


def test_window_filename_filter_narrows_enhance_selection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    monkeypatch.setenv(CACHE_ENV, str(tmp_path / "cache"))

    from PySide6.QtCore import QItemSelectionModel

    import astromosaic.ui.project_window as project_window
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
        window._set_project(_two_panel_project(tmp_path, enabled=True), None)
        flags = QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows
        selection = window.panels.selectionModel()
        selection.clearSelection()
        selection.select(window.panels.model().index(0, 0), flags)
        selection.select(window.panels.model().index(1, 0), flags)
        app.processEvents()
        assert window._selected_panel_rows() == (0, 1)

        window.filename_filter.setText("panel1.fits")
        app.processEvents()
        assert 1 not in window._selected_panel_rows()
        assert window.enhance_tab.selection_label.text() == "1 panel selected: panel1.fits"
        _wait_until(
            app,
            lambda: window._enhancement_status_job is None,
            message="Timed out waiting for EnhancementStatusJob.",
        )
    finally:
        _close_window(window, app)


def test_enhance_job_indices_builds_only_requested_panels(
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
        window._set_project(_two_panel_project(tmp_path, enabled=True), None)
        _wait_until(
            app,
            lambda: window._enhancement_status_job is None,
            message="Timed out waiting for initial EnhancementStatusJob.",
        )
        job = EnhanceJob(window.project, _FAKE_CLI, "cpu", window, indices=(0,))
        job.start()
        assert job.wait(15_000)
        assert job.error is None
        assert job.result is not None
        project_with_tools, report = job.result
        assert project_with_tools.enhancement.tools is not None
        assert report.built == (0,)
        assert 1 not in report.built

        window._finish_enhance(job)
        job.deleteLater()
        _wait_until(
            app,
            lambda: window._enhancement_status_job is None,
            message="Timed out waiting for post-enhance EnhancementStatusJob.",
        )
        assert window._enhancement_states == {0: "Enhanced", 1: "Missing"}
    finally:
        _close_window(window, app)


def test_window_activity_indicator_tracks_background_jobs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app(monkeypatch)
    from astromosaic.ui.project_window import ProjectWindow

    window = ProjectWindow(use_gpu=False)
    try:
        assert window.job is None
        window._thumbnail_job = object()  # type: ignore[assignment]
        window._update_activity_indicator()
        assert window.activity_indicator.is_active()
    finally:
        window._thumbnail_job = None
        window._update_activity_indicator()
        assert not window.activity_indicator.is_active()
        _close_window(window, app)


def test_enhance_tab_fits_minimum_width_and_places_switch_in_header(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app(monkeypatch)
    from PySide6.QtCore import QPoint

    from astromosaic.ui.enhance_tab import EnhanceTab

    tab = EnhanceTab()
    tab.show()
    tab.resize(tab.minimumWidth(), 700)
    app.processEvents()
    try:
        viewport = tab._scroll.viewport()
        for widget in (
            tab.run_selected_button,
            tab.adjust_star_halos,
            tab.denoise_color,
            tab.iterations,
        ):
            right_edge = widget.mapTo(viewport, QPoint(widget.width(), 0)).x()
            assert right_edge <= viewport.width()

        assert tab.enabled_check.parentWidget() is tab.rc_astro_section
        assert tab.enabled_check.parentWidget() is not tab.rc_astro_section.body
        assert tab.enabled_check.x() < tab.rc_astro_section.toggle.x()
    finally:
        tab.deleteLater()
        app.processEvents()


def test_enhance_tab_gear_icon_draws_under_theme(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app(monkeypatch)
    from astromosaic.ui.appearance import apply_theme
    from astromosaic.ui.enhance_tab import EnhanceTab

    apply_theme("Dark")
    tab = EnhanceTab()
    tab.show()
    app.processEvents()
    try:
        image = tab.settings_button.grab().toImage()
        colors = {image.pixel(x, y) for y in range(image.height()) for x in range(image.width())}
        assert len(colors) >= 3
    finally:
        tab.deleteLater()
        app.processEvents()


def test_window_filter_hiding_current_keeps_visible_selected_as_current(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    monkeypatch.setenv(CACHE_ENV, str(tmp_path / "cache"))

    from PySide6.QtCore import QItemSelectionModel

    from astromosaic.ui.project_window import ProjectWindow

    window = ProjectWindow(use_gpu=False)
    try:
        project = _two_panel_project(tmp_path, enabled=True)
        window._set_project(project, None)
        selection = window.panels.selectionModel()
        flags = QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows
        selection.clearSelection()
        selection.select(window.panels.model().index(0, 0), flags)
        selection.select(window.panels.model().index(1, 0), flags)
        selection.setCurrentIndex(
            window.panels.model().index(1, 0),
            QItemSelectionModel.SelectionFlag.NoUpdate,
        )
        window._selected_panel = project.panels[1].source.path
        app.processEvents()
        assert window._selected_panel_rows() == (0, 1)
        assert window.panels.currentIndex().row() == 1

        window.filename_filter.setText("panel1.fits")
        app.processEvents()
        assert window._selected_panel_rows() == (0,)
        assert window.panels.currentIndex().row() == 0
        assert window.enhance_tab.selection_label.text() == "1 panel selected: panel1.fits"
    finally:
        _close_window(window, app)


def test_window_refresh_keeps_current_row(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app = _app(monkeypatch)
    monkeypatch.setenv(CACHE_ENV, str(tmp_path / "cache"))

    from PySide6.QtCore import QItemSelectionModel

    from astromosaic.ui.project_window import ProjectWindow

    window = ProjectWindow(use_gpu=False)
    try:
        project = _two_panel_project(tmp_path, enabled=True)
        window._set_project(project, None)
        selection = window.panels.selectionModel()
        flags = QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows
        selection.clearSelection()
        selection.select(window.panels.model().index(0, 0), flags)
        selection.select(window.panels.model().index(1, 0), flags)
        selection.setCurrentIndex(
            window.panels.model().index(1, 0),
            QItemSelectionModel.SelectionFlag.NoUpdate,
        )
        app.processEvents()
        assert window._selected_panel_rows() == (0, 1)
        assert window.panels.currentIndex().row() == 1

        window._refresh(1)
        assert window._selected_panel_rows() == (0, 1)
        assert window.panels.currentIndex().row() == 1
    finally:
        _close_window(window, app)


def test_window_open_same_count_project_does_not_leak_selection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    monkeypatch.setenv(CACHE_ENV, str(tmp_path / "cache"))

    from PySide6.QtCore import QItemSelectionModel

    from astromosaic.ui.project_window import ProjectWindow

    dir_a = tmp_path / "a"
    dir_b = tmp_path / "b"
    dir_a.mkdir()
    dir_b.mkdir()
    project_a = _two_panel_project(dir_a, enabled=True)
    project_b = _two_panel_project(dir_b, enabled=True)

    window = ProjectWindow(use_gpu=False)
    try:
        window._set_project(project_a, None)
        selection = window.panels.selectionModel()
        flags = QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows
        selection.clearSelection()
        selection.select(window.panels.model().index(0, 0), flags)
        selection.select(window.panels.model().index(1, 0), flags)
        app.processEvents()
        assert window._selected_panel_rows() == (0, 1)

        window._set_project(project_b, None)
        assert window._selected_panel_rows() != (0, 1)
    finally:
        _close_window(window, app)


def test_window_run_enhance_empty_tuple_starts_no_job(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    monkeypatch.setenv(CACHE_ENV, str(tmp_path / "cache"))

    import astromosaic.ui.project_window as project_window
    from astromosaic.ui.project_window import ProjectWindow
    from astromosaic.ui.rc_astro_settings import RcAstroPreferences

    monkeypatch.setattr(
        project_window,
        "load_rc_astro_preferences",
        lambda: RcAstroPreferences(executable=_FAKE_CLI, device="cpu"),
    )
    monkeypatch.setattr(project_window, "locate_rc_astro", lambda prefs: prefs.executable)

    window = ProjectWindow(use_gpu=False)
    launched: list[object] = []
    try:
        window._set_project(_two_panel_project(tmp_path, enabled=True), None)
        monkeypatch.setattr(window, "_launch_job", lambda job, _msg: launched.append(job))
        window._run_enhance(())
        assert launched == []
        assert window.status.text() == "No enhanced panel selected."
    finally:
        _close_window(window, app)


def test_window_remove_invalidates_enhancement_status(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    monkeypatch.setenv(CACHE_ENV, str(tmp_path / "cache"))

    from astromosaic.ui.project_window import ProjectWindow

    window = ProjectWindow(use_gpu=False)
    try:
        window._set_project(_two_panel_project(tmp_path, enabled=True), None)
        _wait_until(
            app,
            lambda: window._enhancement_status_job is None,
            message="Timed out waiting for initial EnhancementStatusJob.",
        )
        window._enhancement_states = {0: "Enhanced", 1: "Missing"}
        window.panels.selectRow(0)
        window._remove()
        assert window._enhancement_states == {}
        assert window.panels.properties.rows[0].values["Enhancement"] is None
    finally:
        _close_window(window, app)


def test_window_close_cancelled_restarts_status_and_keeps_activity_timer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    monkeypatch.setenv(CACHE_ENV, str(tmp_path / "cache"))

    import astromosaic.ui.project_window as project_window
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
        window.show()
        window._set_project(_two_panel_project(tmp_path, enabled=True), None)
        _wait_until(
            app,
            lambda: window._inspection_job is None and window._enhancement_status_job is None,
            message="Timed out waiting for initial background jobs.",
        )
        window._enhancement_project = None
        window._enhancement_states.clear()
        allow_close = False
        monkeypatch.setattr(window, "_confirm_discard", lambda: allow_close)

        window._start_enhancement_status(force=True)
        assert window._enhancement_status_job is not None
        assert not window.close()
        _wait_until(
            app,
            lambda: window._enhancement_status_job is None and not window._close_after_job,
            message="Timed out waiting for cancelled close sequence.",
        )
        app.processEvents()
        assert window.isVisible()
        assert window._activity_timer.isActive()
        assert window._enhancement_status_job is not None or bool(window._enhancement_states)

        allow_close = True
    finally:
        _close_window(window, app)


def test_window_finish_enhance_console_warnings_error_and_cancel(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    monkeypatch.setenv(CACHE_ENV, str(tmp_path / "cache"))

    from types import SimpleNamespace

    from astromosaic.ui.project_window import ProjectWindow

    window = ProjectWindow(use_gpu=False)
    try:
        window._set_project(_two_panel_project(tmp_path, enabled=True), None)
        _wait_until(
            app,
            lambda: window._enhancement_status_job is None,
            message="Timed out waiting for initial EnhancementStatusJob.",
        )
        monkeypatch.setattr(window, "_start_enhancement_status", lambda **_kw: None)

        cancelled_job = SimpleNamespace(cancelled=True, cancellation_requested=True)
        window._finish_enhance(cancelled_job)  # type: ignore[arg-type]

        error_job = SimpleNamespace(
            cancelled=False,
            cancellation_requested=False,
            result=None,
            error="boom detail",
        )
        window._finish_enhance(error_job)  # type: ignore[arg-type]

        report = SimpleNamespace(
            built=(),
            reused=(),
            seconds={},
            warnings={0: ("check GPU memory",)},
        )
        warning_job = SimpleNamespace(
            cancelled=False,
            cancellation_requested=False,
            result=(window.project, report),
            error=None,
        )
        window._finish_enhance(warning_job)  # type: ignore[arg-type]

        console = window.command_panel.output.toPlainText()
        assert "Enhancement cancelled." in console
        assert "RC Astro error: boom detail" in console
        assert "RC Astro warning (panel 1): check GPU memory" in console
    finally:
        _close_window(window, app)


def test_window_rc_astro_settings_disabled_while_job_running(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    monkeypatch.setenv(CACHE_ENV, str(tmp_path / "cache"))

    from astromosaic.ui.mosaic_job import EnhanceJob
    from astromosaic.ui.project_window import ProjectWindow

    window = ProjectWindow(use_gpu=False)
    try:
        window._set_project(_two_panel_project(tmp_path, enabled=True), None)
        assert window.rc_astro_settings_action.isEnabled()
        assert window.enhance_tab.settings_button.isEnabled()

        stub_job = EnhanceJob(window.project, _FAKE_CLI, "cpu", window)
        window.job = stub_job
        window._set_running()
        assert not window.rc_astro_settings_action.isEnabled()
        assert not window.enhance_tab.settings_button.isEnabled()

        window.job = None
        window._set_running()
        stub_job.deleteLater()
        assert window.rc_astro_settings_action.isEnabled()
        assert window.enhance_tab.settings_button.isEnabled()
    finally:
        _close_window(window, app)


def test_window_enhance_edits_preserve_current_row(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    monkeypatch.setenv(CACHE_ENV, str(tmp_path / "cache"))

    from PySide6.QtCore import QItemSelectionModel

    import astromosaic.ui.project_window as project_window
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
        window._set_project(_two_panel_project(tmp_path, enabled=True), None)
        flags = QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows
        selection = window.panels.selectionModel()
        selection.clearSelection()
        selection.select(window.panels.model().index(0, 0), flags)
        selection.select(window.panels.model().index(1, 0), flags)
        selection.setCurrentIndex(
            window.panels.model().index(1, 0),
            QItemSelectionModel.SelectionFlag.NoUpdate,
        )
        app.processEvents()
        assert window._selected_panel_rows() == (0, 1)
        assert window.panels.currentIndex().row() == 1

        window.enhance_tab.panels_toggled.emit((0, 1), False)
        assert window._selected_panel_rows() == (0, 1)
        assert window.panels.currentIndex().row() == 1

        window.enhance_tab.panels_toggled.emit((0, 1), True)
        assert window._selected_panel_rows() == (0, 1)
        assert window.panels.currentIndex().row() == 1

        edited = EnhancementSettings(BxtSettings(), NxtSettings(denoise=0.5))
        window.enhance_tab.settings_edited.emit(True, edited)
        assert window._selected_panel_rows() == (0, 1)
        assert window.panels.currentIndex().row() == 1

        _wait_until(
            app,
            lambda: window._enhancement_status_job is None,
            message="Timed out waiting for EnhancementStatusJob.",
        )
    finally:
        _close_window(window, app)


def test_window_filter_clear_does_not_reselect_hidden_row(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    monkeypatch.setenv(CACHE_ENV, str(tmp_path / "cache"))

    from PySide6.QtCore import QItemSelectionModel

    import astromosaic.ui.project_window as project_window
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
        window._set_project(_two_panel_project(tmp_path, enabled=True), None)
        flags = QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows
        selection = window.panels.selectionModel()
        selection.clearSelection()
        selection.select(window.panels.model().index(0, 0), flags)
        selection.select(window.panels.model().index(1, 0), flags)
        selection.setCurrentIndex(
            window.panels.model().index(1, 0),
            QItemSelectionModel.SelectionFlag.NoUpdate,
        )
        app.processEvents()
        assert window._selected_panel_rows() == (0, 1)

        window.filename_filter.setText("panel1.fits")
        app.processEvents()
        assert 1 not in window._selected_panel_rows()

        window._clear_panel_filters()
        app.processEvents()
        assert window._selected_panel_rows() == (0,)
        assert 1 not in window._selected_panel_rows()

        _wait_until(
            app,
            lambda: window._enhancement_status_job is None,
            message="Timed out waiting for EnhancementStatusJob.",
        )
    finally:
        _close_window(window, app)


def test_window_set_project_same_files_clears_multi_selection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    monkeypatch.setenv(CACHE_ENV, str(tmp_path / "cache"))

    from PySide6.QtCore import QItemSelectionModel

    import astromosaic.ui.project_window as project_window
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
        first = _two_panel_project(tmp_path, enabled=True)
        window._set_project(first, None)
        flags = QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows
        selection = window.panels.selectionModel()
        selection.clearSelection()
        selection.select(window.panels.model().index(0, 0), flags)
        selection.select(window.panels.model().index(1, 0), flags)
        app.processEvents()
        assert window._selected_panel_rows() == (0, 1)

        second = replace(first, enhancement=ProjectEnhancement(enabled=False))
        window._set_project(second, None)
        app.processEvents()
        assert len(window._selected_panel_rows()) <= 1
        assert len(window.panels.selectionModel().selectedRows()) <= 1

        _wait_until(
            app,
            lambda: window._enhancement_status_job is None,
            message="Timed out waiting for EnhancementStatusJob.",
        )
    finally:
        _close_window(window, app)


def test_enhance_tab_bxt_note_and_cache_labels(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    from PySide6.QtCore import Qt

    from astromosaic.ui.enhance_tab import EnhanceTab

    panels = (
        ProjectPanel(_write_fits(tmp_path / "p1.fits"), enhance=True),
        ProjectPanel(_write_fits(tmp_path / "p2.fits"), enhance=True),
        ProjectPanel(_write_fits(tmp_path / "p3.fits"), enhance=False),
    )
    project = MosaicProject(panels=panels, enhancement=ProjectEnhancement(enabled=True))
    ground_note = "BlurXTerminator skips ground-only panels."
    linear_note = "BlurXTerminator needs linear data; this panel's samples are stretched."
    details = {
        0: PanelEnhancementState(0, "enhanced", ("nxt",), ground_note, 1_300_000_000),
        1: PanelEnhancementState(1, "missing", ("nxt",), ground_note, 900_000_000),
        2: PanelEnhancementState(2, "off", (), linear_note, 500_000_000),
    }
    tab = EnhanceTab()
    base_min_width = tab.minimumWidth()
    try:
        assert tab.bxt_note_label.textFormat() == Qt.TextFormat.PlainText
        assert tab.cache_label.textFormat() == Qt.TextFormat.PlainText
        assert tab.bxt_note_label.wordWrap()
        assert tab.cache_label.wordWrap()
        assert (
            tab.cache_label.toolTip()
            == "Estimated disk space of the enhanced copies. They can be rebuilt at any time."
        )

        # Without details both labels are hidden.
        tab.set_state(project, (0, 1), {}, can_edit=True, can_run=True, run_hint="")
        assert tab.bxt_note_label.isHidden()
        assert tab.cache_label.isHidden()

        # One selected enhanced panel shows the note text directly; mixed GB/MB cache text.
        tab.set_state(project, (0,), {}, can_edit=True, can_run=True, run_hint="", details=details)
        assert not tab.bxt_note_label.isHidden()
        assert tab.bxt_note_label.text() == ground_note
        assert not tab.cache_label.isHidden()
        assert tab.cache_label.text() == "Cache: about 2.2 GB for 2 panels, 900 MB still to build"
        assert tab.minimumWidth() == base_min_width

        # Several selected panels use the count form and ignore non-enhanced panels.
        tab.set_state(
            project, (0, 1, 2), {}, can_edit=True, can_run=True, run_hint="", details=details
        )
        assert tab.bxt_note_label.text() == f"2 of 3 selected: {ground_note}"

        # The labels wrap instead of widening the tab.
        assert tab.minimumSizeHint().width() <= base_min_width

        # Sizes round up from zero and switch to GB at the rounded gigabyte.
        for size, text in ((2560, "1 MB"), (999_600_000, "1.0 GB")):
            tab.set_state(
                project,
                (0,),
                {},
                can_edit=True,
                can_run=True,
                run_hint="",
                details={0: PanelEnhancementState(0, "enhanced", ("nxt",), None, size)},
            )
            assert tab.cache_label.text() == f"Cache: about {text} for 1 panel"

        # Non-enhanced panel alone hides the BXT note.
        tab.set_state(project, (2,), {}, can_edit=True, can_run=True, run_hint="", details=details)
        assert tab.bxt_note_label.isHidden()

        # Single panel in MB (singular) and enhancement off hides both.
        single_details = {0: PanelEnhancementState(0, "missing", ("bxt",), None, 400_000_000)}
        single_project = replace(project, panels=(panels[0],))
        tab.set_state(
            single_project,
            (0,),
            {},
            can_edit=True,
            can_run=True,
            run_hint="",
            details=single_details,
        )
        assert tab.bxt_note_label.isHidden()
        assert tab.cache_label.text() == "Cache: about 400 MB for 1 panel, 400 MB still to build"

        # Zero sum hides cache label.
        zero_details = {0: PanelEnhancementState(0, "enhanced", ("bxt",), None, 0)}
        tab.set_state(
            single_project,
            (0,),
            {},
            can_edit=True,
            can_run=True,
            run_hint="",
            details=zero_details,
        )
        assert tab.cache_label.isHidden()

        # Enhancement disabled hides both labels.
        disabled = replace(project, enhancement=ProjectEnhancement(enabled=False))
        tab.set_state(
            disabled, (0, 1), {}, can_edit=True, can_run=True, run_hint="", details=details
        )
        assert tab.bxt_note_label.isHidden()
        assert tab.cache_label.isHidden()
    finally:
        tab.deleteLater()
        app.processEvents()


def test_window_enhancement_details_and_cache_label(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    monkeypatch.setenv(CACHE_ENV, str(tmp_path / "cache"))

    from astromosaic.ui.project_window import ProjectWindow

    window = ProjectWindow(use_gpu=False)
    try:
        window._set_project(_two_panel_project(tmp_path, enabled=True), None)
        _wait_until(
            app,
            lambda: window._enhancement_status_job is None,
            message="Timed out waiting for EnhancementStatusJob.",
        )
        assert set(window._enhancement_details) == {0, 1}
        assert not window.enhance_tab.cache_label.isHidden()

        # Removing a panel clears stale details.
        window.panels.selectRow(0)
        window._remove()
        assert window._enhancement_details == {}
        assert window.enhance_tab.cache_label.isHidden()

        # Wait for the re-run after removal, then turn enhancement off.
        _wait_until(
            app,
            lambda: window._enhancement_status_job is None,
            message="Timed out waiting for post-remove EnhancementStatusJob.",
        )
        assert set(window._enhancement_details) == {0}
        window._enhance_settings_edited(False, window.project.enhancement.settings)
        assert window._enhancement_details == {}
        assert window.enhance_tab.cache_label.isHidden()
    finally:
        _close_window(window, app)
