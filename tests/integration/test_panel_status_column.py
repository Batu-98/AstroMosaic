"""Tests for the R6a panel table Status column."""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path
from time import monotonic, sleep

import numpy as np
import pytest
import tifffile
from astropy.io import fits

from astromosaic.core import Region
from astromosaic.geometry import tan_output_wcs
from astromosaic.storage.project import FileReference, MosaicProject, ProjectPanel


@pytest.fixture
def app(monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    if "QT_QPA_PLATFORM" not in os.environ:
        monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    application = QApplication.instance()
    if not isinstance(application, QApplication):
        application = QApplication([])
    application.setQuitOnLastWindowClosed(False)
    return application


def _window(app, tmp_path: Path):  # type: ignore[no-untyped-def]
    from PySide6.QtCore import QSettings

    from astromosaic.ui.project_window import ProjectWindow

    settings = QSettings(str(tmp_path / "workspace.ini"), QSettings.Format.IniFormat)
    settings.setValue("view/liveSkyPreview", False)
    window = ProjectWindow(use_gpu=False, preferences=settings)
    secondary = next((s for s in app.screens() if s != app.primaryScreen()), None)
    if secondary is not None:
        window.move(secondary.availableGeometry().center() - window.rect().center())
    window.show()
    return window


def _until(window, condition: Callable[[], bool], seconds: float = 15) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtTest import QTest

    deadline = monotonic() + seconds
    while not condition() and monotonic() < deadline:
        QTest.qWait(1)
        sleep(0.012)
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
    if focal is not None:
        header["FOCALLEN"] = focal
    if pixel is not None:
        header["XPIXSZ"] = pixel
        header["YPIXSZ"] = pixel
    fits.writeto(path, np.full((size[1], size[0]), 5.0, dtype=np.float32), header)
    return path


def _write_ground_tiff(path: Path) -> Path:
    pixels = np.full((32, 48, 3), 0.25, dtype=np.float32)
    tifffile.imwrite(path, pixels, photometric="rgb")
    return path


def test_status_column_is_second_in_overview(app, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    from astromosaic.ui.panel_table import COLUMNS, VIEWS, PanelTable

    assert VIEWS["Overview"][:2] == ("Panel", "Status")
    assert COLUMNS[:2] == ("Panel", "Status")
    table = PanelTable()
    visible = [name for index, name in enumerate(COLUMNS) if not table.isColumnHidden(index)]
    assert visible[:2] == ["Panel", "Status"]


def test_status_column_texts(app, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    wcs_panel = ProjectPanel(
        FileReference.capture(_write_sky_fits(tmp_path / "wcs.fits", wcs=True))
    )
    missing_focal = ProjectPanel(
        FileReference.capture(_write_sky_fits(tmp_path / "nofocal.fits", focal=None, pixel=4.5))
    )
    ground_panel = ProjectPanel(
        FileReference.capture(_write_ground_tiff(tmp_path / "ground.tiff"))
    ).with_role("ground")
    skipped_panel = ProjectPanel(
        FileReference.capture(_write_sky_fits(tmp_path / "skipped.fits", focal=14.0, pixel=4.5))
    )

    window = _window(app, tmp_path)
    try:
        window._set_project(
            MosaicProject(
                (wcs_panel, missing_focal, ground_panel, skipped_panel),
                workflow="sky-ground",
            ),
            None,
        )
        _until(window, lambda: window._inspection_job is None)
        window._auto_solve_paths = {panel.source.path for panel in window.project.panels}
        window._skipped_solves.add(skipped_panel.source.path)
        window._refresh()

        assert window.panels.cell(0, "Status").data() == "WCS in file"
        assert window.panels.cell(1, "Status").data() == "Needs focal length"
        assert window.panels.cell(2, "Status").data() == "Ground panel"
        assert window.panels.cell(3, "Status").data() == "Not solved"
    finally:
        window._saved = window.project
        window.close()


def test_status_updates_after_optics_change(app, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    panel = ProjectPanel(
        FileReference.capture(_write_sky_fits(tmp_path / "nofocal.fits", focal=None, pixel=4.5))
    )
    window = _window(app, tmp_path)
    try:
        window._set_project(MosaicProject((panel,)), None)
        _until(window, lambda: window._inspection_job is None)
        window._auto_solve_paths = {panel.source.path}
        window._refresh()
        assert window.panels.cell(0, "Status").data() == "Needs focal length"

        focal_cell = window.panels.cell(0, "Focal length (mm)")
        assert window.panels.properties.setData(focal_cell, "14")
        assert window.panels.cell(0, "Status").data() == "Waiting to solve"
    finally:
        window._saved = window.project
        window.close()


def test_status_column_with_fits_sky_mask(app: object, tmp_path: Path) -> None:
    mask_path = _write_sky_fits(tmp_path / "sky_mask.fits", focal=None, pixel=None)
    panel = ProjectPanel(
        FileReference.capture(_write_sky_fits(tmp_path / "sky.fits", focal=14.0, pixel=4.5)),
        sky_mask=FileReference.capture(mask_path),
    )
    window = _window(app, tmp_path)
    try:
        window._set_project(MosaicProject((panel,), workflow="sky-ground"), None)
        _until(window, lambda: window._inspection_job is None)
        window._auto_solve_paths = {panel.source.path}
        window._refresh()

        assert window.panels.cell(0, "Status").data() == "Waiting to solve"
        assert window.panels.cell(0, "Sky mask").data() == "FITS attached"
    finally:
        window._saved = window.project
        window.close()
