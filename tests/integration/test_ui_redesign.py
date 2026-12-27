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
    from PySide6.QtCore import QSettings, Qt

    from astromosaic.ui.appearance import theme_tokens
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

        # Preview inspector shows summary badges, visual projection cards, and histogram
        window.navigation.setCurrentRow(1)
        app.processEvents()
        # Both Panels and Preview tabs remain side-by-side without horizontal scrolling
        assert window.navigation.horizontalScrollBar().maximum() == 0
        assert window.navigation.visualItemRect(window.navigation.item(0)).left() >= 0
        assert (
            window.navigation.visualItemRect(window.navigation.item(1)).left()
            >= window.navigation.visualItemRect(window.navigation.item(0)).right()
        )
        assert window.preview_settings.projection_section.summary_badge.text() == "Natural"
        window.preview_settings.projection_cards._picked("CAR")
        assert window.project.render.projection == "CAR"
        assert window.preview_settings.projection_section.summary_badge.text() == "Flat map"
        assert window.preview_settings.display_section.isVisibleTo(window.preview_settings)
        assert window.viewport.floating_bar.isVisibleTo(window.viewport)
        assert not window.viewport._display_bar.isVisibleTo(window.viewport)

        # Overlays popover stays synced with overlay checkboxes
        window.viewport.grid_box.setChecked(True)
        grid_action = next(
            a for a in window.viewport.overlays_menu.actions() if a.text() == "Grid"
        )
        assert grid_action.isChecked()
        grid_action.setChecked(False)
        assert not window.viewport.grid_box.isChecked()

        # Inline Panel Inspector sits in a full-height right dock beside Command Panel
        window.navigation.setCurrentRow(0)
        window.panels.selectRow(0)
        app.processEvents()
        assert window.dockWidgetArea(window.panel_inspector_dock) == (
            Qt.DockWidgetArea.RightDockWidgetArea
        )
        assert window.corner(Qt.Corner.BottomRightCorner) == Qt.DockWidgetArea.RightDockWidgetArea
        assert window.panel_inspector_dock.isVisible()
        assert window.panel_inspector.isVisible()
        window.panel_inspector.weight_box.setValue(2.5)
        window.panel_inspector._commit_weight()
        assert window.project.panels[0].weight == 2.5
        window.undo_action.trigger()
        assert window.project.panels[0].weight == 1.0

        # Switching to Preview hides the Panels right dock automatically
        window.navigation.setCurrentRow(1)
        app.processEvents()
        assert not window.panel_inspector_dock.isVisible()
        window.navigation.setCurrentRow(0)
        app.processEvents()
        assert window.panel_inspector_dock.isVisible()

        # Top-right theme switch toggles Dark <-> Light and syncs with QSettings & menu
        assert window.theme_switch.isChecked()
        window.theme_switch.click()
        app.processEvents()
        assert not window.theme_switch.isChecked()
        assert prefs.value("appearance/theme") == "Light"
        assert not theme_tokens().dark
        window.theme_switch.click()
        app.processEvents()
        assert window.theme_switch.isChecked()
        assert prefs.value("appearance/theme") == "Dark"
        assert theme_tokens().dark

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


def test_studio_widgets_icons_histogram_and_export_preview(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _app(monkeypatch)
    from astromosaic.display import DisplayFrame
    from astromosaic.ui.export_review import TIFF, ExportDescription, ExportReview
    from astromosaic.ui.icons import ui_icon
    from astromosaic.ui.widgets import StretchHistogram, ToggleSwitch

    assert not ui_icon("align").isNull()
    assert not ui_icon("brand").isNull()

    toggle = ToggleSwitch("Auto Frame")
    toggle.setChecked(True)
    assert toggle.isChecked()
    toggle.deleteLater()

    rgba = np.full((16, 24, 4), 0.35, dtype=np.float32)
    rgba[..., 3] = 1.0
    frame = DisplayFrame((24, 16), rgba, True)
    hist = StretchHistogram()
    hist.set_frame(frame)
    assert hist._has_data
    hist.set_frame(None)
    assert not hist._has_data
    hist.deleteLater()

    desc = ExportDescription((("Intent", "sRGB photo"),), (TIFF,), True, False, layer="sky")
    dialog = ExportReview(desc, preview_frame=frame)
    try:
        assert dialog.output == TIFF
        assert len(dialog._format_buttons) == 1
        assert dialog._format_buttons[0].isChecked()
    finally:
        dialog.deleteLater()


def test_panel_inspector_non_square_pixels_keep_pitch_on_focal_edit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _app(monkeypatch)
    from astromosaic.astrometry.hints import PanelOptics
    from astromosaic.ui.panel_inspector import PanelInspector

    (tmp_path / "nonsquare.fits").write_bytes(b"x")
    panel = ProjectPanel(
        FileReference.capture(tmp_path / "nonsquare.fits"),
        optics=PanelOptics(24.0, 4.0, 5.0),
    )
    inspector = PanelInspector()
    edited: list[tuple[int, ProjectPanel]] = []
    inspector.panel_edited.connect(lambda idx, updated: edited.append((idx, updated)))
    try:
        inspector.set_panel(0, panel, None)
        assert "×" in inspector.pixel_edit.text()

        inspector.focal_edit.setText("35")
        inspector._commit_optics()

        assert len(edited) == 1
        assert edited[0][0] == 0
        assert edited[0][1].optics == PanelOptics(35.0, 4.0, 5.0)
        assert not inspector.focal_edit.property("invalid")
        assert not inspector.pixel_edit.property("invalid")
    finally:
        inspector.deleteLater()


def test_panel_inspector_invalid_focal_does_not_emit_and_restores(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _app(monkeypatch)
    from astromosaic.astrometry.hints import PanelOptics
    from astromosaic.ui.panel_inspector import PanelInspector

    (tmp_path / "panel.fits").write_bytes(b"x")
    panel = ProjectPanel(
        FileReference.capture(tmp_path / "panel.fits"),
        optics=PanelOptics(24.0, 4.5, 4.5),
    )
    inspector = PanelInspector()
    edited: list[tuple[int, ProjectPanel]] = []
    inspector.panel_edited.connect(lambda idx, updated: edited.append((idx, updated)))
    try:
        inspector.set_panel(0, panel, None)
        expected_focal = inspector.focal_edit.text()

        for bad_value in ("abc", "0", "-5"):
            inspector.focal_edit.setText(bad_value)
            inspector._commit_optics()

            assert edited == []
            assert inspector.focal_edit.text() == expected_focal
            assert inspector.focal_edit.property("invalid") is True
            assert inspector.focal_edit.toolTip()
    finally:
        inspector.deleteLater()


def test_panel_context_menu_includes_control_points(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _app(monkeypatch)
    from PySide6.QtCore import QSettings

    from astromosaic.ui.project_window import ProjectWindow

    prefs = QSettings(str(tmp_path / "workspace.ini"), QSettings.Format.IniFormat)
    window = ProjectWindow(use_gpu=False, preferences=prefs)
    try:
        actions = window._panel_context_menu.actions()
        assert window.control_points_action in actions
        cp_index = actions.index(window.control_points_action)
        role_index = next(i for i, action in enumerate(actions) if action.text() == "Role")
        assert cp_index == role_index + 1
        assert actions[cp_index + 1].isSeparator()
    finally:
        window.close()
        window.deleteLater()


def test_preview_settings_mirror_viewport_display_controls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    from dataclasses import replace

    from PySide6.QtCore import QSettings

    from astromosaic.display import DisplayFrame
    from astromosaic.ui.preview_settings_panel import PreviewSettingsPanel
    from astromosaic.ui.sky_viewport import SkyViewport

    prefs = QSettings(str(tmp_path / "workspace.ini"), QSettings.Format.IniFormat)
    viewport = SkyViewport(use_gpu=False)
    panel = PreviewSettingsPanel(prefs)
    try:
        viewport.set_display_bar_visible(False)
        viewport.show()
        panel.show()
        panel.bind_viewport(viewport)
        rgba = np.zeros((16, 24, 4), dtype=np.float32)
        rgba[..., 3] = 1.0
        rgba.setflags(write=False)
        frame = DisplayFrame((24, 16), rgba, True)
        viewport.set_frame(frame)
        app.processEvents()
        # A linear frame has no tone choice and the stretch is live.
        assert not panel.display_tone.isVisibleTo(panel)
        assert panel.stretch_slider.isEnabled()

        # A photo frame offers the tone choice in the panel even with the viewport bar hidden.
        bright = rgba.copy()
        bright[..., :3] = 0.25  # bright enough that the photo opens in Preserve Tone
        bright.setflags(write=False)
        viewport.set_frame(replace(frame, photo_levels=(0.0, 0.5), preserved_rgba=bright))
        app.processEvents()
        assert panel.display_tone.isVisibleTo(panel)
        assert panel.display_tone.currentIndex() == 1
        assert not panel.stretch_slider.isEnabled()
        assert panel.display_section.summary_badge.text() == "Preserve"

        # Edits flow both ways through the viewport's interface.
        panel.display_tone.setCurrentIndex(0)
        assert viewport.display_controls().tone_index == 0
        assert panel.stretch_slider.isEnabled()
        viewport.set_midtones(viewport.display_controls().midtones + 5)
        assert panel.stretch_slider.value() == viewport.display_controls().midtones
        panel.display_scale.setCurrentIndex(0)
        assert viewport.display_controls().scale_index == 0
    finally:
        panel.close()
        viewport.close()
        panel.deleteLater()
        viewport.deleteLater()
        app.processEvents()


def test_display_controls_live_in_the_side_panel_while_it_is_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    from PySide6.QtCore import QSettings

    from astromosaic.ui.project_window import ProjectWindow

    settings = QSettings(str(tmp_path / "controls.ini"), QSettings.Format.IniFormat)
    window = ProjectWindow(use_gpu=False, preferences=settings)
    try:
        bar, panel = window.viewport._display_bar, window.preview_settings
        window.preview_settings_action.setChecked(True)
        assert bar.isHidden() and not panel.isHidden()
        assert panel.isAncestorOf(panel.stretch_slider)
        assert panel.isAncestorOf(panel.display_tone)
        window.preview_settings_action.setChecked(False)
        assert not bar.isHidden() and panel.isHidden()
        assert bar.isAncestorOf(window.viewport.midtones)
        assert bar.isAncestorOf(window.viewport.tone_box)
    finally:
        window.close()
        window.deleteLater()
        app.processEvents()


def test_neutral_shadows_switch_reaches_the_picture_and_the_export(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    from PySide6.QtCore import QSettings

    from astromosaic.core import Region, Tile
    from astromosaic.display import neutral_frame, normalize_tile
    from astromosaic.photometry.photo import PhotoTone
    from astromosaic.ui.preview_settings_panel import PreviewSettingsPanel
    from astromosaic.ui.sky_viewport import SkyViewport

    pixels = np.full((16, 24, 3), 0.25, dtype=np.float32)
    pixels[8:] = (0.03, 0.005, 0.015)
    tile = Tile(Region(0, 0, 24, 16), pixels, np.ones((16, 24), np.bool_))
    frame = normalize_tile(tile, (24, 16), photo=True)
    prefs = QSettings(str(tmp_path / "workspace.ini"), QSettings.Format.IniFormat)
    viewport = SkyViewport(use_gpu=False)
    panel = PreviewSettingsPanel(prefs)
    asked: list[bool] = []
    try:
        panel.bind_viewport(viewport)
        assert panel.neutral_shadows.isHidden()  # nothing to tone yet
        viewport.set_frame(frame)
        viewport.view_changed.connect(lambda: asked.append(True))
        assert not panel.neutral_shadows.isHidden() and panel.neutral_shadows.isChecked()  # default
        panel.neutral_shadows.setChecked(False)
        asked.clear()
        assert viewport.toned_frame is frame and viewport.photo_tone() is None

        panel.neutral_shadows.setChecked(True)
        toned = viewport.toned_frame
        assert viewport.neutral_box.isChecked() and asked
        assert toned is not None and toned is viewport.toned_frame  # computed once
        np.testing.assert_array_equal(toned.rgba, neutral_frame(frame).rgba)
        assert viewport.frame is frame
        level = frame.shadow_level
        assert viewport.photo_tone() == PhotoTone(None, frame.photo_levels, True, level)
        viewport.set_tone_index(0)
        assert viewport.photo_tone() == PhotoTone(0.25, frame.photo_levels, True, level)

        viewport.set_neutral_shadows(False)
        assert not panel.neutral_shadows.isChecked()
        assert viewport.toned_frame is frame
        assert viewport.photo_tone() == PhotoTone(0.25, frame.photo_levels)
    finally:
        panel.close()
        viewport.close()
        panel.deleteLater()
        viewport.deleteLater()
        app.processEvents()
