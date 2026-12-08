"""Desktop acceptance test: a Sky + Ground project from Add to Export in four user actions."""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from time import monotonic, sleep

import pytest

from astromosaic.astrometry.solve import (
    SolveOptions,
    SolverAttempt,
    SolveResult,
    write_solution,
)
from astromosaic.core import Region
from astromosaic.geometry import read_panel_geometry, tan_output_wcs
from astromosaic.pipeline.alignment import AlignResult
from astromosaic.pipeline.ground_align import GroundAlignResult
from astromosaic.pipeline.workflow import PanelFacts, SolveState, panel_facts
from astromosaic.storage.project import (
    FileReference,
    MosaicProject,
    PanelInspection,
    PanelSolveOutcome,
    ProjectPanel,
    open_project_sky_panel,
)


@pytest.fixture(autouse=True)
def _guard_modals(monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QMessageBox

    from astromosaic.ui.solve_info_dialog import SolveInfoDialog

    def unexpected_solve_info(self: object) -> int:
        pytest.fail("SolveInfoDialog opened unexpectedly")
        return 0

    def unexpected_message_box(*args: object, **kwargs: object) -> object:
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
    window.close()
    window.deleteLater()
    app.processEvents()
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()


def _until(  # type: ignore[no-untyped-def]
    window, condition: Callable[[], bool], seconds: float = 15
) -> None:
    from PySide6.QtTest import QTest

    deadline = monotonic() + seconds
    while not condition() and monotonic() < deadline:
        QTest.qWait(1)
        sleep(0.01)
    assert condition(), window.status.text()


def _ready_options(tmp_path: Path) -> SolveOptions:
    astap = tmp_path / "astap_cli.exe"
    astap.touch()
    return SolveOptions(astap=astap, astap_catalog=tmp_path)


def test_sky_ground_project_in_four_actions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from composition_scene import SIZE, scene_project

    app = _app(monkeypatch)
    from PySide6.QtWidgets import QDialog

    from astromosaic.ui import mosaic_job, project_window
    from astromosaic.ui.export_review import ExportReview

    truth = scene_project(tmp_path, photo=True)
    assert truth.alignment is not None
    assert truth.ground_solution is not None
    truth_alignment = truth.alignment
    truth_ground = truth.ground_solution

    monkeypatch.setattr(
        project_window, "load_plate_solve_settings", lambda: _ready_options(tmp_path)
    )
    real_panel_facts = panel_facts

    def known_optics_facts(
        panel: ProjectPanel,
        info: PanelInspection | None,
        solve: SolveState = "none",
    ) -> PanelFacts:
        facts = real_panel_facts(panel, info, solve)
        return replace(facts, focal_mm=14.0, pixel_um=4.0)

    monkeypatch.setattr(project_window, "panel_facts", known_optics_facts)
    monkeypatch.setattr(mosaic_job, "suggest_foreground", lambda thumb: "mixed")
    monkeypatch.setattr(
        mosaic_job,
        "estimate_panel_masks",
        lambda project, indices, context, on_thumbnail=None: ({}, ()),
    )
    monkeypatch.setattr(
        mosaic_job,
        "apply_mask_estimates",
        lambda project, estimates: replace(
            project,
            panels=tuple(
                replace(
                    panel,
                    source_mask=truth_panel.source_mask,
                    mask_state=truth_panel.mask_state,
                    foreground_override=truth_panel.foreground_override,
                )
                for panel, truth_panel in zip(project.panels, truth.panels, strict=True)
            ),
        ),
    )

    solved_batches: list[tuple[int, ...]] = []
    header = tan_output_wcs((10.0, 20.0), SIZE, 412.0, 0, Region(0, 0, *SIZE)).to_header()
    geometry = read_panel_geometry(header, *SIZE)

    def fake_solve(  # type: ignore[no-untyped-def]
        project, indices, options, directory, context, **kwargs
    ):
        solved_batches.append(tuple(indices))
        for index in indices:
            sidecar = tmp_path / f"solved-{index}.wcs.json"
            with open_project_sky_panel(
                project.panels[index], project.render.working_bytes, context
            ) as source:
                write_solution(
                    sidecar,
                    source,
                    SolveResult(
                        geometry,
                        "gaia-dr3",
                        (SolverAttempt("gaia-dr3", "solved", "fixture"),),
                    ),
                    context,
                )
            yield PanelSolveOutcome(
                index, "gaia-dr3", FileReference.capture(sidecar), status="solved"
            )

    monkeypatch.setattr(mosaic_job, "solve_project_panels", fake_solve)
    monkeypatch.setattr(
        mosaic_job,
        "align_project",
        lambda proj, options, budget, context: AlignResult(
            None,  # type: ignore[arg-type]
            replace(truth_alignment, sources_key=proj.alignment_sources_key()),
            {},
        ),
    )
    monkeypatch.setattr(
        mosaic_job,
        "align_ground",
        lambda proj, budget, context: GroundAlignResult(
            replace(truth_ground, sources_key=proj.ground_sources_key()),
            {},
        ),
    )

    window = _window(app, tmp_path)
    actions: list[str] = []
    try:
        # The synthetic TIFFs carry no units or photo profile, so the project declares a common
        # surface-brightness scale up front, as a real camera set declares its photo profile.
        window._set_project(
            MosaicProject(
                (),
                workflow="sky-ground",
                auto_frame_preview=True,
                assume_surface_brightness=True,
            ),
            None,
        )
        _until(window, lambda: window._inspection_job is None)

        actions.append("add")
        window._add_paths(tuple(panel.source.path for panel in truth.panels))
        _until(
            window,
            lambda: (
                len(solved_batches) == 1
                and window.job is None
                and window._inspection_job is None
                and window.align_button.isDefault()
            ),
        )
        assert solved_batches == [(0, 1, 2)]
        assert window.project.workflow == "sky-ground"

        actions.append("align")
        window.align_button.click()
        _until(
            window,
            lambda: (
                window.job is None
                and window._inspection_job is None
                and window.viewport.frame is not None
            ),
            seconds=30,
        )
        assert window.layer_box.currentText() == "Composition"
        assert window.start_button.isEnabled()
        assert not window._layer_chosen

        output = tmp_path / "composition.tif"

        def choose_export(dialog: ExportReview) -> int:
            actions.append("confirm")
            dialog.destination_edit.setText(str(output))
            dialog.accept()
            return int(QDialog.DialogCode.Accepted)

        monkeypatch.setattr(ExportReview, "exec", choose_export)
        actions.append("export")
        window.start_button.click()
        _until(
            window,
            lambda: (
                "confirm" in actions
                and window.job is None
                and window._inspection_job is None
                and window._thumbnail_job is None
            ),
            seconds=30,
        )
        assert output.is_file(), window.status.text()
        assert not list(tmp_path.rglob("*.part"))
        assert actions == ["add", "align", "export", "confirm"]
        assert not window._layer_chosen
        window._saved = window.project
    finally:
        _close(app, window)
