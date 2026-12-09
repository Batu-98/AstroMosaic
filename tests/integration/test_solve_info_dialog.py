"""Tests for CameraRow grouping and SolveInfoDialog."""

from __future__ import annotations

import os
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from astropy.io import fits

from astromosaic.astrometry.hints import PanelOptics
from astromosaic.astrometry.solve import SolveOptions
from astromosaic.pipeline.workflow import PanelFacts, WorkflowFacts, workflow_state
from astromosaic.storage.project import FileReference, MosaicProject, ProjectPanel
from astromosaic.ui.solve_info_dialog import CameraRow, SolveInfoDialog, camera_rows


def _app(monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    if "QT_QPA_PLATFORM" not in os.environ:
        monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance()
    if not isinstance(app, QApplication):
        app = QApplication([])
    return app


def _project(tmp_path: Path, count: int) -> MosaicProject:
    panels = []
    for index in range(count):
        path = tmp_path / f"p{index}.fits"
        fits.writeto(path, np.zeros((8, 8), np.float32))
        panels.append(ProjectPanel(FileReference.capture(path)))
    return MosaicProject(tuple(panels))


def _ready_options(tmp_path: Path) -> SolveOptions:
    astap = tmp_path / "astap_cli.exe"
    astap.touch()
    return SolveOptions(astap=astap, astap_catalog=tmp_path)


def test_camera_rows_group_by_camera(tmp_path: Path) -> None:
    project = _project(tmp_path, 4)
    facts = WorkflowFacts(
        (
            PanelFacts("Missing", None, 4.5, True, "ILCE-7M3"),
            PanelFacts("Missing", None, None, False, None),
            PanelFacts("Missing", 14.0, 4.5, False, "ILCE-7M3"),
            PanelFacts("Missing", 50.0, None, False, None),
        ),
        solver_ready=True,
        auto_solve=True,
    )
    state = workflow_state(project, facts)
    rows = camera_rows(state, facts)
    assert rows == (
        CameraRow("ILCE-7M3", (0, 2), 14.0, 4.5, True, missing_focal=(0,), missing_pixel=()),
        CameraRow(None, (1, 3), 50.0, None, False, missing_focal=(1,), missing_pixel=(1, 3)),
    )


def test_dialog_applies_optics_per_camera(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _app(monkeypatch)
    rows = (CameraRow("ILCE-7M3", (0, 2), None, None, False),)
    dialog = SolveInfoDialog(rows, _ready_options(tmp_path))
    try:
        dialog.focal_fields[0].setText("14")
        dialog.pixel_fields[0].setText("4.5")
        assert dialog.solve_button.isEnabled()
        assert dialog.optics() == {
            0: PanelOptics(14.0, 4.5, 4.5),
            2: PanelOptics(14.0, 4.5, 4.5),
        }
        assert dialog.solve_options() is None
    finally:
        dialog.deleteLater()


def test_solve_disabled_until_complete(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _app(monkeypatch)
    rows = (CameraRow("ILCE-7M3", (0,), None, None, False),)
    dialog = SolveInfoDialog(rows, SolveOptions())
    try:
        assert not dialog.solve_button.isEnabled()
        dialog.focal_fields[0].setText("14")
        assert not dialog.solve_button.isEnabled()
        dialog.pixel_fields[0].setText("4.5")
        assert not dialog.solve_button.isEnabled()
        assert dialog.astap is not None and dialog.astap_catalog is not None
        dialog.astap.setText(str(tmp_path / "astap_cli.exe"))
        assert not dialog.solve_button.isEnabled()
        dialog.astap_catalog.setText(str(tmp_path))
        assert dialog.solve_button.isEnabled()

        dialog.focal_fields[0].setText("0")
        assert not dialog.solve_button.isEnabled()
    finally:
        dialog.deleteLater()


def test_solver_fields_only_without_setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _app(monkeypatch)
    rows = (CameraRow("ILCE-7M3", (0,), 14.0, 4.5, False),)

    without_setup = SolveInfoDialog(rows, SolveOptions())
    try:
        assert without_setup.astap is not None
        assert without_setup.astap_catalog is not None
        without_setup.astap.setText(str(tmp_path / "astap_cli.exe"))
        without_setup.astap_catalog.setText(str(tmp_path))
        updated = without_setup.solve_options()
        assert updated is not None
        assert updated.astap == (tmp_path / "astap_cli.exe").absolute()
        assert updated.astap_catalog == tmp_path.absolute()
        assert without_setup.optics() == {}
    finally:
        without_setup.deleteLater()

    with_setup = SolveInfoDialog(rows, replace(_ready_options(tmp_path)))
    try:
        assert with_setup.astap is None
        assert with_setup.astap_catalog is None
        assert with_setup.solve_button.isEnabled()
        assert with_setup.solve_options() is None
    finally:
        with_setup.deleteLater()


def test_estimate_label_shown(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _app(monkeypatch)
    rows = (
        CameraRow("ILCE-7M3", (0,), None, 5.9, True),
        CameraRow("OtherCam", (1,), None, 3.76, False),
    )
    dialog = SolveInfoDialog(rows, _ready_options(tmp_path))
    try:
        assert [label.text() for label in dialog.estimate_labels] == ["(camera catalog estimate)"]
    finally:
        dialog.deleteLater()


def test_dialog_applies_prefilled_optics_to_missing_panels(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _app(monkeypatch)
    rows = (
        CameraRow(
            camera="Cam",
            panels=(0, 1),
            focal_mm=14.0,
            pixel_um=4.5,
            pixel_estimated=False,
            missing_focal=(0,),
            missing_pixel=(),
        ),
    )
    dialog = SolveInfoDialog(rows, _ready_options(tmp_path))
    try:
        assert dialog.solve_button.isEnabled()
        assert dialog.optics() == {0: PanelOptics(14.0, None, None)}

        dialog.focal_fields[0].setText("16")
        assert dialog.optics() == {
            0: PanelOptics(16.0, None, None),
            1: PanelOptics(16.0, None, None),
        }
    finally:
        dialog.deleteLater()
