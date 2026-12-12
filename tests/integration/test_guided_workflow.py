"""Tests for the R6a guided solve chain, SolveInfoDialog wiring and Align highlight."""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from threading import Event
from time import monotonic, sleep

import numpy as np
import pytest
import tifffile
from astropy.io import fits
from scipy.ndimage import gaussian_filter

from astromosaic.alignment.solution import AlignmentSolution, PanelPlacement, SolvedFrame
from astromosaic.astrometry.hints import PanelOptics
from astromosaic.astrometry.solve import SolveOptions, SolverAttempt, SolveResult, write_solution
from astromosaic.core import Region
from astromosaic.geometry import read_panel_geometry, tan_output_wcs
from astromosaic.geometry.camera import LensIntrinsics
from astromosaic.io import open_panel
from astromosaic.pipeline.alignment import AlignResult
from astromosaic.storage.project import (
    FileReference,
    MosaicProject,
    PanelSolveOutcome,
    ProjectPanel,
    save_project,
)


@pytest.fixture(autouse=True)
def _guard_modals(monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QMessageBox

    from astromosaic.ui.solve_info_dialog import SolveInfoDialog

    opened: list[str] = []

    def unexpected_solve_info(self: object) -> int:
        opened.append("SolveInfoDialog")
        pytest.fail("SolveInfoDialog opened unexpectedly")
        return 0

    def unexpected_message_box(*args: object, **kwargs: object) -> object:
        opened.append("QMessageBox")
        pytest.fail("QMessageBox opened unexpectedly")
        return QMessageBox.StandardButton.Cancel

    monkeypatch.setattr(SolveInfoDialog, "exec", unexpected_solve_info)
    monkeypatch.setattr(QMessageBox, "exec", unexpected_message_box)
    monkeypatch.setattr(QMessageBox, "question", unexpected_message_box)
    monkeypatch.setattr(QMessageBox, "warning", unexpected_message_box)
    monkeypatch.setattr(QMessageBox, "critical", unexpected_message_box)
    monkeypatch.setattr(QMessageBox, "information", unexpected_message_box)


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
    # A background job still running when the window is deleted aborts the process.
    for name in ("job", "_inspection_job", "_thumbnail_job", "_detail_job", "_scene_detail_job"):
        job = getattr(window, name, None)
        if job is not None:
            job.cancel()
            assert job.wait(15_000)
    app.processEvents()  # deliver the finished jobs' signals while the window exists
    window.close()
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


def _write_sky_fits(
    path: Path, *, focal: float | None = 14.0, pixel: float | None = 4.5, wcs: bool = False
) -> Path:
    size = (32, 24)
    header = (
        tan_output_wcs((10.0, 20.0), size, 2.0, 0, Region(0, 0, *size)).to_header()
        if wcs
        else fits.Header()
    )
    header["CAMERA"] = "ILCE-7M3"
    if focal is not None:
        header["FOCALLEN"] = focal
    if pixel is not None:
        header["XPIXSZ"] = pixel
        header["YPIXSZ"] = pixel
    fits.writeto(path, np.full((size[1], size[0]), 5.0, dtype=np.float32), header)
    return path


def _write_ground_tiff(path: Path) -> Path:
    width, height = 384, 250
    rng = np.random.default_rng(7)
    y, _x = np.mgrid[0:height, 0:width]
    image = np.full((height, width), 100.0, dtype=np.float32)
    image[y > 40] = 2000.0 + gaussian_filter(rng.normal(0, 10, (height, width)), 0.5)[y > 40]
    pixels = np.repeat((image / 4000)[..., None], 3, axis=2).astype(np.float32)
    tifffile.imwrite(path, pixels, photometric="rgb")
    return path


def _ready_options(tmp_path: Path) -> SolveOptions:
    astap = tmp_path / "astap_cli.exe"
    astap.touch()
    return SolveOptions(astap=astap, astap_catalog=tmp_path)


def test_add_with_known_optics_starts_solve_for_sky_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    from astromosaic.ui import mosaic_job, project_window

    sky_a = _write_sky_fits(tmp_path / "sky_a.fits")
    sky_b = _write_sky_fits(tmp_path / "sky_b.fits")
    ground = _write_ground_tiff(tmp_path / "ground.tiff")
    monkeypatch.setattr(
        project_window, "load_plate_solve_settings", lambda: _ready_options(tmp_path)
    )
    solved_batches: list[tuple[int, ...]] = []

    def fake_solve(project, indices, options, directory, context, **kwargs):  # type: ignore[no-untyped-def]
        solved_batches.append(tuple(indices))
        for index in indices:
            sidecar = tmp_path / f"solved-{index}.wcs.json"
            sidecar.write_text("{}", encoding="utf-8")
            yield PanelSolveOutcome(
                index, "gaia-dr3", FileReference.capture(sidecar), status="solved"
            )

    monkeypatch.setattr(mosaic_job, "solve_project_panels", fake_solve)
    ground_panel = ProjectPanel(FileReference.capture(ground)).with_role("ground")
    window = _window(app, tmp_path)
    try:
        window._set_project(MosaicProject((ground_panel,), workflow="sky-ground"), None)
        _until(window, lambda: window._inspection_job is None)
        window._add_paths((sky_a, sky_b))
        _until(
            window,
            lambda: (
                len(solved_batches) == 1 and window.job is None and window._inspection_job is None
            ),
        )
        assert solved_batches == [(1, 2)]
        assert window.project.panels[0].wcs_sidecar is None
        assert window.align_button.isDefault()
        assert window.align_button.property("primary") is True
        assert window.align_button.toolTip() == "Next step: align the sky panels."
        assert window.status.text() == "Next: Align"
        assert not window.solve_info_link.isVisibleTo(window)
        window._saved = window.project
    finally:
        _close(app, window)


def test_add_with_missing_focal_opens_dialog_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    from PySide6.QtWidgets import QDialog

    from astromosaic.ui import mosaic_job, project_window
    from astromosaic.ui.solve_info_dialog import SolveInfoDialog

    panel_a = _write_sky_fits(tmp_path / "a.fits", focal=None, pixel=4.5)
    panel_b = _write_sky_fits(tmp_path / "b.fits", focal=None, pixel=4.5)
    monkeypatch.setattr(
        project_window, "load_plate_solve_settings", lambda: _ready_options(tmp_path)
    )
    dialog_calls = 0
    solved_batches: list[tuple[int, ...]] = []

    def fake_exec(dialog: SolveInfoDialog) -> int:
        nonlocal dialog_calls
        dialog_calls += 1
        dialog.focal_fields[0].setText("14")
        return int(QDialog.DialogCode.Accepted)

    def fake_solve(project, indices, options, directory, context, **kwargs):  # type: ignore[no-untyped-def]
        solved_batches.append(tuple(indices))
        for index in indices:
            assert project.panels[index].optics.focal_length_mm == 14.0
            sidecar = tmp_path / f"solved-{index}.wcs.json"
            sidecar.write_text("{}", encoding="utf-8")
            yield PanelSolveOutcome(
                index, "gaia-dr3", FileReference.capture(sidecar), status="solved"
            )

    monkeypatch.setattr(SolveInfoDialog, "exec", fake_exec)
    monkeypatch.setattr(mosaic_job, "solve_project_panels", fake_solve)
    window = _window(app, tmp_path)
    try:
        window._add_paths((panel_a, panel_b))
        _until(
            window,
            lambda: (
                len(solved_batches) == 1 and window.job is None and window._inspection_job is None
            ),
        )
        assert dialog_calls == 1
        assert solved_batches == [(0, 1)]
        window._saved = window.project
    finally:
        _close(app, window)


def test_dialog_skip_marks_skipped_and_highlights_align(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    from PySide6.QtWidgets import QDialog

    from astromosaic.ui import mosaic_job, project_window
    from astromosaic.ui.solve_info_dialog import SolveInfoDialog

    panel_a = _write_sky_fits(tmp_path / "a.fits", focal=None, pixel=4.5)
    panel_b = _write_sky_fits(tmp_path / "b.fits", focal=None, pixel=4.5)
    monkeypatch.setattr(
        project_window, "load_plate_solve_settings", lambda: _ready_options(tmp_path)
    )
    solved = False

    def fail_solve(*args, **kwargs):  # type: ignore[no-untyped-def]
        nonlocal solved
        solved = True
        return iter(())

    monkeypatch.setattr(SolveInfoDialog, "exec", lambda self: int(QDialog.DialogCode.Rejected))
    monkeypatch.setattr(mosaic_job, "solve_project_panels", fail_solve)
    window = _window(app, tmp_path)
    try:
        window._add_paths((panel_a, panel_b))
        _until(window, lambda: window.job is None and window._inspection_job is None)
        assert not solved
        assert window._skipped_solves == {panel_a, panel_b}
        assert window.panels.cell(0, "Status").data() == "Not solved"
        assert window.panels.cell(1, "Status").data() == "Not solved"
        assert window.align_button.isDefault()
        assert window.status.text() == "Next: Align"
        assert window.solve_info_link.isVisibleTo(window) == window.solve_info_action.isEnabled()
        assert window.align_button.property("primary") is True
        assert window.align_button.toolTip() == "Next step: align the sky panels."
        assert (
            "Plate solve skipped; Align uses star links and its own anchor solves."
            in window.command_panel.output.toPlainText()
        )
        window._saved = window.project
    finally:
        _close(app, window)


def test_solve_info_link_reopens_dialog(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app = _app(monkeypatch)
    from PySide6.QtWidgets import QDialog

    from astromosaic.ui import mosaic_job, project_window
    from astromosaic.ui.solve_info_dialog import SolveInfoDialog

    panel_a = _write_sky_fits(tmp_path / "a.fits", focal=None, pixel=4.5)
    panel_b = _write_sky_fits(tmp_path / "b.fits", focal=None, pixel=4.5)
    monkeypatch.setattr(
        project_window, "load_plate_solve_settings", lambda: _ready_options(tmp_path)
    )
    dialog_calls = 0
    solved_batches: list[tuple[int, ...]] = []

    def fake_exec(dialog: SolveInfoDialog) -> int:
        nonlocal dialog_calls
        dialog_calls += 1
        if dialog_calls == 2:
            dialog.focal_fields[0].setText("14")
            return int(QDialog.DialogCode.Accepted)
        return int(QDialog.DialogCode.Rejected)

    def fake_solve(project, indices, options, directory, context, **kwargs):  # type: ignore[no-untyped-def]
        solved_batches.append(tuple(indices))
        for index in indices:
            assert project.panels[index].optics.focal_length_mm == 14.0
            sidecar = tmp_path / f"solved-{index}.wcs.json"
            sidecar.write_text("{}", encoding="utf-8")
            yield PanelSolveOutcome(
                index, "gaia-dr3", FileReference.capture(sidecar), status="solved"
            )

    monkeypatch.setattr(SolveInfoDialog, "exec", fake_exec)
    monkeypatch.setattr(mosaic_job, "solve_project_panels", fake_solve)
    window = _window(app, tmp_path)
    try:
        window._add_paths((panel_a, panel_b))
        _until(
            window,
            lambda: dialog_calls == 1 and window.job is None and window._inspection_job is None,
        )
        assert window.solve_info_link.isVisibleTo(window)
        window.solve_info_link.linkActivated.emit("solve-info")
        _until(
            window,
            lambda: (
                len(solved_batches) == 1 and window.job is None and window._inspection_job is None
            ),
        )
        assert dialog_calls == 2
        assert solved_batches == [(0, 1)]
        assert not window.solve_info_link.isVisibleTo(window)
        assert window.status.text() == "Next: Align"
        window._saved = window.project
    finally:
        _close(app, window)


def test_align_highlight_follows_step(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app = _app(monkeypatch)
    panel_a = ProjectPanel(FileReference.capture(_write_sky_fits(tmp_path / "a.fits")))
    panel_b = ProjectPanel(FileReference.capture(_write_sky_fits(tmp_path / "b.fits")))
    window = _window(app, tmp_path)
    try:
        window._set_project(MosaicProject((panel_a,)), None)
        _until(window, lambda: window._inspection_job is None)
        assert not window.align_button.isDefault()
        assert not window.align_button.property("primary")

        window._set_project(MosaicProject((panel_a, panel_b)), None)
        _until(window, lambda: window._inspection_job is None)
        assert window.align_button.isDefault()
        assert window.align_button.property("primary") is True
        assert window.align_button.toolTip() == "Next step: align the sky panels."

        frame = SolvedFrame(0, "unanchored", LensIntrinsics(32, 24, 100.0), (), 10, 10, 0.4, 0.8)
        solution = AlignmentSolution(
            MosaicProject((panel_a, panel_b)).alignment_sources_key(),
            (frame,),
            (
                PanelPlacement("unanchored", 0, (0.0, 0.0, 0.0), 0.4, 0.8),
                PanelPlacement("unanchored", 0, (0.0, 0.2, 0.0), 0.4, 0.8),
            ),
            "0.1",
        )
        window._set_project(MosaicProject((panel_a, panel_b), alignment=solution), None)
        _until(window, lambda: window._inspection_job is None)
        assert not window.align_button.isDefault()
        assert not window.align_button.property("primary")
    finally:
        _close(app, window)


def test_align_success_opens_preview(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app = _app(monkeypatch)
    from astromosaic.ui import mosaic_job, project_window

    panel_a = ProjectPanel(FileReference.capture(_write_sky_fits(tmp_path / "a.fits")))
    panel_b = ProjectPanel(FileReference.capture(_write_sky_fits(tmp_path / "b.fits")))
    project = MosaicProject((panel_a, panel_b))
    frame = SolvedFrame(0, "unanchored", LensIntrinsics(32, 24, 100.0), (), 10, 10, 0.4, 0.8)
    solution = AlignmentSolution(
        project.alignment_sources_key(),
        (frame,),
        (
            PanelPlacement("unanchored", 0, (0.0, 0.0, 0.0), 0.4, 0.8),
            PanelPlacement("unanchored", 0, (0.0, 0.2, 0.0), 0.4, 0.8),
        ),
        "0.1",
    )

    monkeypatch.setattr(
        mosaic_job,
        "align_project",
        lambda proj, options, budget, context: AlignResult(None, solution, {}),  # type: ignore[arg-type]
    )
    monkeypatch.setattr(
        project_window, "load_plate_solve_settings", lambda: _ready_options(tmp_path)
    )
    window = _window(app, tmp_path)
    preview_calls: list[int] = []
    monkeypatch.setattr(
        window, "_start_preview", lambda: preview_calls.append(window.pages.currentIndex())
    )
    try:
        window._set_project(project, None)
        _until(window, lambda: window._inspection_job is None)
        window.align_button.click()
        _until(window, lambda: window.job is None)
        assert preview_calls == [1]
        assert window.navigation.currentRow() == 1
        assert window.pages.currentIndex() == 1
        assert "Build Preview" not in window.status.text()
        window._saved = window.project
    finally:
        _close(app, window)


def test_open_project_starts_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app = _app(monkeypatch)
    from astromosaic.ui import mosaic_job, project_window
    from astromosaic.ui.solve_info_dialog import SolveInfoDialog

    panel_a = ProjectPanel(FileReference.capture(_write_sky_fits(tmp_path / "a.fits", focal=None)))
    panel_b = ProjectPanel(FileReference.capture(_write_sky_fits(tmp_path / "b.fits", focal=None)))
    manifest = tmp_path / "night.astromosaic"
    save_project(manifest, MosaicProject((panel_a, panel_b)))
    monkeypatch.setattr(
        project_window, "load_plate_solve_settings", lambda: _ready_options(tmp_path)
    )
    dialog_opened = False
    solve_started = False

    def fail_dialog(self: SolveInfoDialog) -> int:
        nonlocal dialog_opened
        dialog_opened = True
        return 0

    def fail_solve(*args, **kwargs):  # type: ignore[no-untyped-def]
        nonlocal solve_started
        solve_started = True
        return iter(())

    monkeypatch.setattr(SolveInfoDialog, "exec", fail_dialog)
    monkeypatch.setattr(mosaic_job, "solve_project_panels", fail_solve)
    window = _window(app, tmp_path)
    try:
        window._open_project(manifest)
        _until(window, lambda: window.job is None and window._inspection_job is None)
        assert not dialog_opened
        assert not solve_started
        assert window.align_button.isDefault()
        assert window.align_button.property("primary") is True
    finally:
        _close(app, window)


def test_add_more_panels_solves_only_new(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app = _app(monkeypatch)
    from astromosaic.ui import mosaic_job, project_window

    old_unsolved = ProjectPanel(
        FileReference.capture(_write_sky_fits(tmp_path / "old_unsolved.fits"))
    )
    solved_path = _write_sky_fits(tmp_path / "old_solved.fits")
    sidecar_path = tmp_path / "old_solved.wcs.json"
    header = tan_output_wcs((10.0, 20.0), (32, 24), 2.0, 0, Region(0, 0, 32, 24)).to_header()
    with open_panel(solved_path) as source:
        geometry = read_panel_geometry(header, 32, 24)
        write_solution(
            sidecar_path,
            source,
            SolveResult(geometry, "gaia-dr3", (SolverAttempt("gaia-dr3", "solved", "fixture"),)),
        )
    old_solved = ProjectPanel(
        FileReference.capture(solved_path),
        wcs_sidecar=FileReference.capture(sidecar_path),
    )
    new_path = _write_sky_fits(tmp_path / "new.fits")
    monkeypatch.setattr(
        project_window, "load_plate_solve_settings", lambda: _ready_options(tmp_path)
    )
    solved_batches: list[tuple[int, ...]] = []

    def fake_solve(project, indices, options, directory, context, **kwargs):  # type: ignore[no-untyped-def]
        solved_batches.append(tuple(indices))
        for index in indices:
            sidecar = tmp_path / f"solved-{index}.wcs.json"
            sidecar.write_text("{}", encoding="utf-8")
            yield PanelSolveOutcome(
                index, "gaia-dr3", FileReference.capture(sidecar), status="solved"
            )

    monkeypatch.setattr(mosaic_job, "solve_project_panels", fake_solve)
    window = _window(app, tmp_path)
    try:
        window._set_project(MosaicProject((old_unsolved, old_solved)), None)
        _until(window, lambda: window._inspection_job is None)
        window._add_paths((new_path,))
        _until(
            window,
            lambda: (
                len(solved_batches) == 1 and window.job is None and window._inspection_job is None
            ),
        )
        assert solved_batches == [(2,)]
        window._saved = window.project
    finally:
        _close(app, window)


def test_cancel_auto_solve(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app = _app(monkeypatch)
    from astromosaic.ui import mosaic_job, project_window

    panel_a = _write_sky_fits(tmp_path / "a.fits")
    panel_b = _write_sky_fits(tmp_path / "b.fits")
    monkeypatch.setattr(
        project_window, "load_plate_solve_settings", lambda: _ready_options(tmp_path)
    )
    entered, release = Event(), Event()
    solve_calls = 0

    def fake_solve(project, indices, options, directory, context, **kwargs):  # type: ignore[no-untyped-def]
        nonlocal solve_calls
        solve_calls += 1
        entered.set()
        while not release.wait(0.01):
            context.check_cancelled()
        context.check_cancelled()
        return iter(())

    monkeypatch.setattr(mosaic_job, "solve_project_panels", fake_solve)
    window = _window(app, tmp_path)
    try:
        window._add_paths((panel_a, panel_b))
        _until(window, entered.is_set)
        window.cancel_button.click()
        release.set()
        _until(window, lambda: window.job is None and window._inspection_job is None)
        assert solve_calls == 1
        assert window._solve_outcomes == {}
        assert window.align_button.isEnabled()
        assert window.align_button.isDefault()
        assert window.align_button.property("primary") is True
        window._saved = window.project
    finally:
        release.set()
        _close(app, window)


def test_failed_auto_solve_is_not_restarted_by_edits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    from astromosaic.ui import mosaic_job, project_window

    panel_a = _write_sky_fits(tmp_path / "a.fits")
    panel_b = _write_sky_fits(tmp_path / "b.fits")
    monkeypatch.setattr(
        project_window, "load_plate_solve_settings", lambda: _ready_options(tmp_path)
    )
    solved_batches: list[tuple[int, ...]] = []

    def fake_solve(project, indices, options, directory, context, **kwargs):  # type: ignore[no-untyped-def]
        solved_batches.append(tuple(indices))
        for index in indices:
            yield PanelSolveOutcome(index, "gaia-dr3", None, status="failed")

    monkeypatch.setattr(mosaic_job, "solve_project_panels", fake_solve)
    window = _window(app, tmp_path)
    try:
        window._add_paths((panel_a, panel_b))
        _until(
            window,
            lambda: (
                len(solved_batches) == 1 and window.job is None and window._inspection_job is None
            ),
        )
        edited = replace(window.project.panels[0], optics=PanelOptics(focal_length_mm=20.0))
        window._commit_project(
            replace(window.project, panels=(edited, window.project.panels[1])),
            "Edit Optics",
        )
        window._refresh()
        window._advance_workflow()
        _until(window, lambda: window.job is None and window._inspection_job is None)
        assert solved_batches == [(0, 1)]
        window._saved = window.project
    finally:
        _close(app, window)


def test_skip_follows_panel_after_remove(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app = _app(monkeypatch)
    from PySide6.QtWidgets import QDialog

    from astromosaic.ui import project_window
    from astromosaic.ui.solve_info_dialog import SolveInfoDialog

    panel_a = _write_sky_fits(tmp_path / "a.fits", focal=None, pixel=4.5)
    panel_b = _write_sky_fits(tmp_path / "b.fits", focal=None, pixel=4.5)
    monkeypatch.setattr(
        project_window, "load_plate_solve_settings", lambda: _ready_options(tmp_path)
    )
    monkeypatch.setattr(SolveInfoDialog, "exec", lambda self: int(QDialog.DialogCode.Rejected))
    window = _window(app, tmp_path)
    try:
        window._add_paths((panel_a, panel_b))
        _until(window, lambda: window.job is None and window._inspection_job is None)
        assert window._skipped_solves == {panel_a, panel_b}
        window.panels.selectRow(0)
        window._remove()
        _until(window, lambda: window.job is None and window._inspection_job is None)
        assert len(window.project.panels) == 1
        assert window.project.panels[0].source.path == panel_b
        assert window.panels.cell(0, "Status").data() == "Not solved"
        assert panel_a not in window._skipped_solves
        assert window._skipped_solves == {panel_b}
        window._saved = window.project
    finally:
        _close(app, window)


def test_sky_ground_opens_on_composition(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from composition_scene import scene_project

    app = _app(monkeypatch)
    window = _window(app, tmp_path)
    try:
        window._set_project(scene_project(tmp_path), None)
        _until(window, lambda: window._inspection_job is None)
        assert window._layer() == "composition"
        assert window.layer_box.currentData() == "composition"
        assert window.layer_box.currentText() == "Composition"
    finally:
        _close(app, window)


def test_user_layer_choice_is_kept(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from composition_scene import scene_project

    app = _app(monkeypatch)
    window = _window(app, tmp_path)
    try:
        window._set_project(scene_project(tmp_path), None)
        _until(window, lambda: window._inspection_job is None)
        assert window._layer() == "composition"
        window.layer_box.setCurrentIndex(window.layer_box.findData("sky"))
        assert window._layer_chosen is True
        for _ in range(2):
            window._refresh()
            assert window._layer() == "sky"
            assert window.layer_box.currentData() == "sky"
    finally:
        _close(app, window)


def test_simple_mode_stays_on_sky(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app = _app(monkeypatch)
    panel = ProjectPanel(FileReference.capture(_write_sky_fits(tmp_path / "a.fits")))
    window = _window(app, tmp_path)
    try:
        window._set_project(MosaicProject((panel,), workflow="simple"), None)
        _until(window, lambda: window._inspection_job is None)
        assert window._layer() == "sky"
        assert window.layer_box.currentData() == "sky"
    finally:
        _close(app, window)


def test_no_placed_ground_keeps_sky_layer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from astromosaic.alignment.ground_solution import GroundPlacement, GroundSolution

    app = _app(monkeypatch)
    sky = ProjectPanel(FileReference.capture(_write_sky_fits(tmp_path / "a.fits")))
    ground = ProjectPanel(FileReference.capture(_write_ground_tiff(tmp_path / "g.tiff"))).with_role(
        "ground"
    )
    project = MosaicProject((sky, ground), workflow="sky-ground")
    solution = GroundSolution(
        project.ground_sources_key(),
        (
            GroundPlacement("unplaced", reason="sky panel"),
            GroundPlacement("unplaced", reason="no overlap"),
        ),
        (),
        None,
        "0.0.0",
    )
    project = MosaicProject((sky, ground), workflow="sky-ground", ground_solution=solution)
    window = _window(app, tmp_path)
    try:
        window._set_project(project, None)
        _until(window, lambda: window._inspection_job is None)
        assert window._layer() == "sky"
        assert window.layer_box.currentData() == "sky"
    finally:
        _close(app, window)
