"""Focused checks for the redesigned desktop theme, layout, and progressive disclosure."""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pytest
from astropy.io import fits

from astromosaic.core import Region
from astromosaic.geometry import tan_output_wcs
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


def test_astronomy_dark_and_light_theme_tokens(monkeypatch: pytest.MonkeyPatch) -> None:
    _app(monkeypatch)
    from astromosaic.ui.appearance import DARK_TOKENS, LIGHT_TOKENS, apply_theme, theme_tokens

    apply_theme("Dark")
    assert theme_tokens() == DARK_TOKENS
    assert theme_tokens().bg == "#0f1117"
    assert theme_tokens().surface == "#161b22"

    apply_theme("Light")
    assert theme_tokens() == LIGHT_TOKENS
    assert not theme_tokens().dark

    apply_theme("Dark")


def test_collapsible_section_persists_state_and_summary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _app(monkeypatch)
    from PySide6.QtCore import QSettings

    from astromosaic.ui.widgets import CollapsibleSection

    prefs = QSettings(str(tmp_path / "ui.ini"), QSettings.Format.IniFormat)
    section = CollapsibleSection(
        "Advanced",
        settings_key="test/advanced",
        preferences=prefs,
        default_expanded=False,
    )
    try:
        assert not section.is_expanded()
        assert not section.body.isVisibleTo(section)
        section.set_summary("Auto")
        assert section.summary_badge.text() == "Auto"
        section.set_expanded(True)
        assert section.is_expanded()
        assert section.body.isVisibleTo(section)
    finally:
        section.deleteLater()

    reopened = CollapsibleSection(
        "Advanced",
        settings_key="test/advanced",
        preferences=prefs,
        default_expanded=False,
    )
    try:
        assert reopened.is_expanded()
    finally:
        reopened.deleteLater()


def test_empty_state_stepper_and_preview_inspector(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    from PySide6.QtCore import QSettings

    from astromosaic.ui.project_settings import PanelSettings, ProjectSettings
    from astromosaic.ui.project_window import ProjectWindow

    prefs = QSettings(str(tmp_path / "workspace.ini"), QSettings.Format.IniFormat)
    prefs.setValue("view/liveSkyPreview", False)
    window = ProjectWindow(use_gpu=False, preferences=prefs)
    try:
        window.show()
        app.processEvents()
        # Empty project shows onboarding card and hides duplicate inspector footer buttons
        assert window.empty_card.isVisible()
        assert not window.preview_settings._footer.isVisibleTo(window.preview_settings)
        assert window._stepper._steps[0].property("stepState") == "active"

        # Adding a panel hides the empty-state onboarding card
        panel_path = tmp_path / "sky.fits"
        size = (32, 24)
        header = tan_output_wcs((10.0, 20.0), size, 2.0, 0.0, Region(0, 0, *size)).to_header()
        fits.writeto(panel_path, np.full((size[1], size[0]), 5.0, dtype=np.float32), header)
        panel = ProjectPanel(FileReference.capture(panel_path))
        window._set_project(MosaicProject((panel,)), None)
        app.processEvents()
        assert not window.empty_card.isVisible()
        assert "1 panel" in window._sidebar_summary.panels_label.text()

        # Preview inspector shows summary badges and instant pending feedback on change
        window.navigation.setCurrentRow(1)
        assert window.preview_settings.projection_section.summary_badge.text() == "TAN"
        window.preview_settings.projection.setCurrentIndex(
            window.preview_settings.projection.findData("CAR")
        )
        assert window.preview_settings.projection_section.summary_badge.text() == "CAR"

        # Dialogs use progressive disclosure for advanced sections
        mosaic_dialog = ProjectSettings(window.project, window)
        try:
            assert not mosaic_dialog.advanced_section.is_expanded()
        finally:
            mosaic_dialog.deleteLater()

        panel_dialog = PanelSettings(panel, window)
        try:
            assert panel_dialog.attachments_section.is_expanded()
            panel_dialog.attachments_section.set_expanded(False)
            assert not panel_dialog.attachments_section.is_expanded()
        finally:
            panel_dialog.deleteLater()
    finally:
        window._saved = window.project
        window.close()
        window.deleteLater()
        app.processEvents()
