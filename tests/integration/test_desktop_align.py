"""Exercise the desktop Align action and the panel table's alignment status."""

from __future__ import annotations

import os
from dataclasses import replace
from pathlib import Path
from time import monotonic, sleep

import pytest

from astromosaic.alignment.solution import AlignmentSolution, PanelPlacement, SolvedFrame
from astromosaic.astrometry import star_catalog
from astromosaic.astrometry.star_catalog import CATALOG_ENV
from astromosaic.geometry.camera import LensIntrinsics
from astromosaic.pipeline.smoke import write_smoke_panel
from astromosaic.storage.project import FileReference, MosaicProject, ProjectPanel


def _app(monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    if "QT_QPA_PLATFORM" not in os.environ:
        monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance()
    if not isinstance(app, QApplication):
        app = QApplication([])
    return app


def _solution(project: MosaicProject) -> AlignmentSolution:
    frame = SolvedFrame(0, "unanchored", LensIntrinsics(64, 48, 100.0), (), 10, 10, 0.4, 0.8)
    placements = (
        PanelPlacement("unanchored", 0, (0.0, 0.0, 0.0), 0.4, 0.8),
        PanelPlacement("unanchored", 0, (0.0, 0.2, 0.0), 0.4, 0.8),
        PanelPlacement("unplaced"),
    )
    return AlignmentSolution(project.alignment_sources_key(), (frame,), placements, "0.1")


def test_align_action_saves_the_solution_and_shows_each_panel_status(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    from PySide6.QtCore import QSettings

    from astromosaic.pipeline.alignment import AlignOptions, AlignResult
    from astromosaic.ui import mosaic_job, plate_solve_settings, project_window
    from astromosaic.ui.project_window import ProjectWindow

    sources = []
    for name in ("a.fits", "b.fits", "c.fits"):
        path = tmp_path / name
        write_smoke_panel(path)
        sources.append(ProjectPanel(FileReference.capture(path)))
    project = MosaicProject(tuple(sources))
    calls: list[AlignOptions] = []

    def fake_align(project, options, budget, context):  # type: ignore[no-untyped-def]
        calls.append(options)
        context.check_cancelled()
        return AlignResult(None, _solution(project), {})  # type: ignore[arg-type]

    monkeypatch.setattr(mosaic_job, "align_project", fake_align)
    astap = tmp_path / "astap_cli.exe"
    settings = replace(
        plate_solve_settings.load_plate_solve_settings(), astap=astap, astap_catalog=tmp_path
    )
    monkeypatch.setattr(project_window, "load_plate_solve_settings", lambda: settings)
    star_folder = tmp_path / "wide-catalog"
    monkeypatch.setattr(project_window, "load_star_catalog_folder", lambda: star_folder)
    monkeypatch.delenv(CATALOG_ENV, raising=False)
    monkeypatch.setattr(star_catalog, "default_catalog_dirs", list)
    preview_calls: list[int] = []
    monkeypatch.setattr(ProjectWindow, "_start_preview", lambda self: preview_calls.append(1))
    preferences = QSettings(str(tmp_path / "workspace.ini"), QSettings.Format.IniFormat)
    preferences.setValue("view/liveSkyPreview", False)
    window = ProjectWindow(use_gpu=False, preferences=preferences)
    secondary = next((screen for screen in app.screens() if screen != app.primaryScreen()), None)
    if secondary is not None:
        window.move(secondary.availableGeometry().center() - window.rect().center())
    window.show()

    def idle() -> None:
        deadline = monotonic() + 20
        while window.job is not None or window._inspection_job is not None:
            assert monotonic() < deadline, window.status.text()
            app.processEvents()
            sleep(0.005)
        app.processEvents()

    def statuses() -> list[object]:
        table = window.panels
        return [table.properties.data(table.cell(row, "Alignment")) for row in range(len(sources))]

    try:
        window._set_project(MosaicProject((sources[0],)), None)
        idle()
        assert not window.align_button.isEnabled()  # one sky panel cannot be aligned
        window._set_project(project, None)
        idle()
        assert window.align_button.isEnabled() and window.align_sky_action.isEnabled()
        assert statuses() == ["—", "—", "—"]

        window.align_button.click()
        idle()
        assert preview_calls == [1]
        assert len(calls) == 1
        assert calls[0].astap == astap and calls[0].astap_catalog == tmp_path
        assert calls[0].star_catalog == star_folder
        assert window.project.current_alignment() == _solution(project)
        assert statuses() == ["Unanchored", "Unanchored", "Unplaced"]
        assert "Placed 2 of 3 panel(s) in 1 frame(s)" in window.status.text()
        assert "not anchored on the sky" in window.status.text()

        # Removing a panel leaves the saved solution outdated.
        changed = replace(window.project, panels=window.project.panels[:2])
        window._commit_project(changed, "Remove Panel")
        window._refresh()
        idle()
        table = window.panels
        assert [table.properties.data(table.cell(row, "Alignment")) for row in range(2)] == [
            "Outdated",
            "Outdated",
        ]
        window._saved = window.project  # close without the unsaved-changes prompt
    finally:
        idle()
        window.close()
        window.deleteLater()
        app.processEvents()


def test_align_status_without_astap_omits_warning_when_catalog_ready(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    from PySide6.QtCore import QSettings

    from astromosaic.pipeline.alignment import AlignResult
    from astromosaic.ui import mosaic_job, plate_solve_settings, project_window
    from astromosaic.ui.project_window import ProjectWindow

    catalog = tmp_path / "catalog"
    catalog.mkdir()
    (catalog / "manifest.json").write_text("{}", encoding="utf-8")
    monkeypatch.delenv(CATALOG_ENV, raising=False)
    monkeypatch.setattr(star_catalog, "default_catalog_dirs", list)
    monkeypatch.setattr(project_window, "load_star_catalog_folder", lambda: catalog)

    sources = []
    for name in ("a.fits", "b.fits"):
        path = tmp_path / name
        write_smoke_panel(path)
        sources.append(ProjectPanel(FileReference.capture(path)))
    project = MosaicProject(tuple(sources))

    def fake_align(project, options, budget, context):  # type: ignore[no-untyped-def]
        context.check_cancelled()
        return AlignResult(None, _solution(project), {})  # type: ignore[arg-type]

    monkeypatch.setattr(mosaic_job, "align_project", fake_align)
    settings = replace(
        plate_solve_settings.load_plate_solve_settings(), astap=None, astap_catalog=None
    )
    monkeypatch.setattr(project_window, "load_plate_solve_settings", lambda: settings)
    monkeypatch.setattr(ProjectWindow, "_start_preview", lambda self: None)
    preferences = QSettings(str(tmp_path / "workspace.ini"), QSettings.Format.IniFormat)
    preferences.setValue("view/liveSkyPreview", False)
    window = ProjectWindow(use_gpu=False, preferences=preferences)
    secondary = next((screen for screen in app.screens() if screen != app.primaryScreen()), None)
    if secondary is not None:
        window.move(secondary.availableGeometry().center() - window.rect().center())
    window.show()

    def idle() -> None:
        deadline = monotonic() + 20
        while window.job is not None or window._inspection_job is not None:
            assert monotonic() < deadline, window.status.text()
            app.processEvents()
            sleep(0.005)
        app.processEvents()

    try:
        window._set_project(project, None)
        idle()
        window.align_button.click()
        launch_status = window.status.text()
        assert "Aligning sky panels" in launch_status
        assert "without ASTAP" not in launch_status
        idle()
        window._saved = window.project
    finally:
        idle()
        window.close()
        window.deleteLater()
        app.processEvents()
