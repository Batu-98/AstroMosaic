import os
from pathlib import Path

import numpy as np
import pytest
from astropy.io import fits

from astromosaic.storage.project import FileReference, MosaicProject, ProjectPanel, load_project


def test_workspace_reflows_across_full_hd_display_scales(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QItemSelectionModel, QSettings, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from astromosaic.ui.project_window import ProjectWindow

    if "QT_QPA_PLATFORM" not in os.environ:
        monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    settings = QSettings(str(tmp_path / "workspace.ini"), QSettings.Format.IniFormat)
    window = ProjectWindow(use_gpu=False, preferences=settings)
    if len(app.screens()) > 1:
        window.setScreen(app.screens()[1])
        window.move(app.screens()[1].availableGeometry().topLeft())
    window.show()
    window.activateWindow()
    app.processEvents()
    navigation = window.navigation
    try:
        assert window.panels.isVisible() and not window.viewport.isVisible()
        assert window.command_toggle.isVisible() and not window.command_panel.isVisible()
        assert navigation.selectedItems()[0].text() == "Panels"
        navigation.selectionModel().select(
            navigation.model().index(1, 0), QItemSelectionModel.SelectionFlag.ClearAndSelect
        )
        assert navigation.currentRow() == 1 and window.viewport.isVisible()
        navigation.setCurrentRow(0)
        for width, height in ((630, 650), (800, 650), (1280, 648), (1536, 800), (1920, 1008)):
            if app.platformName() == "windows" and window.screen().devicePixelRatio() > 1 and width >= 1280:
                continue
            window.resize(width, height)
            navigation.setFocus()
            QTest.keyClick(navigation, Qt.Key.Key_Down)
            assert window.viewport.isVisible() and navigation.selectedItems()[0].text() == "Preview"
            assert not window.panels.isVisible()
            window.command_toggle.click()
            app.processEvents()
            assert window.command_panel.entry.isVisibleTo(window)
            assert window.size().toTuple() == (width, height)
            expanded = window.viewport.canvas.height()
            window.command_panel.entry.setText("draft")
            window.command_toggle.click()
            app.processEvents()
            if width == 1920:
                assert window.viewport.canvas.height() >= expanded + 100

            QTest.keyClick(navigation, Qt.Key.Key_F,
                           Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
            app.processEvents()
            assert window.focus_mode_action.isChecked() and window.exit_focus_button.isVisible()
            assert not window.command_toggle.isVisible()
            if width == 1920:
                assert window.viewport.canvas.width() >= 0.9 * window.centralWidget().width()
            window.command_panel_action.trigger()
            assert not window.focus_mode_action.isChecked()
            assert window.command_panel.entry.isVisible()
            assert window.command_panel.entry.text() == "draft"
            window.command_toggle.click()
            item = navigation.item(0)
            QTest.mouseClick(navigation.viewport(), Qt.MouseButton.LeftButton,
                             pos=navigation.visualItemRect(item).center())
            assert window.panels.isVisible() and navigation.selectedItems()[0].text() == "Panels"
    finally:
        window.close()


def test_workspace_control_states_have_distinct_shapes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QSettings
    from PySide6.QtGui import QAction, QImage, QPalette
    from PySide6.QtWidgets import QApplication

    from astromosaic.ui.panel_table import panel_row
    from astromosaic.ui.project_window import ProjectWindow

    if "QT_QPA_PLATFORM" not in os.environ:
        monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance()
    if not isinstance(app, QApplication):
        app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    preferences = QSettings(str(tmp_path / "appearance.ini"), QSettings.Format.IniFormat)
    window = ProjectWindow(use_gpu=False, preferences=preferences)
    secondary = next((screen for screen in app.screens() if screen != app.primaryScreen()), None)
    if secondary is not None:
        window.move(secondary.availableGeometry().center() - window.rect().center())
    window.show()

    def pixel(image: QImage, x: int, y: int) -> str:
        scale = image.devicePixelRatio()
        return image.pixelColor(int((x + 0.5) * scale), int((y + 0.5) * scale)).name()

    try:
        table = window.panels
        rows = []
        for index in range(2):
            source = tmp_path / f"panel-{index}.fits"
            fits.writeto(source, np.ones((8, 12), dtype=np.float32))
            panel = ProjectPanel(FileReference.capture(source))
            rows.append(panel_row(panel, None, None, None))
        table.properties.refresh(rows)
        table.selectRow(0)
        assert window.add_button.isEnabled() and not window.preview_button.isEnabled()
        themes = {a.text(): a for a in window.findChildren(QAction) if a.text() in {"Dark", "Light"}}
        for theme in ("Dark", "Light"):
            themes[theme].trigger()
            app.processEvents()
            palette = app.palette()
            accent = palette.color(QPalette.ColorRole.Accent).name()
            enabled = window.add_button.grab().toImage()
            disabled = window.preview_button.grab().toImage()
            assert len({pixel(enabled, x, 0) for x in range(10, 40)}) == 1
            assert len({pixel(disabled, x, 0) for x in range(10, 40)}) > 1

            cells = table.viewport().grab().toImage()
            for column in ("Panel", "WCS"):  # both stay in view beside the thumbnail column
                selected = table.visualRect(table.cell(0, column))
                unselected = table.visualRect(table.cell(1, column))
                assert pixel(cells, selected.center().x(), selected.top()) == accent
                assert pixel(cells, selected.center().x(), selected.bottom()) == accent
                assert pixel(cells, unselected.center().x(), unselected.top()) != accent

            navigation = window.navigation
            assert navigation.accessibleName() == "Workspace views"
            assert navigation.item(0).isSelected() and not navigation.item(1).isSelected()
            nav_image = navigation.viewport().grab().toImage()
            selected = navigation.visualItemRect(navigation.item(0))
            unselected = navigation.visualItemRect(navigation.item(1))
            assert pixel(nav_image, selected.left() + 1, selected.center().y()) == accent
            assert pixel(nav_image, unselected.left() + 1, unselected.center().y()) != accent
    finally:
        window.close()


@pytest.mark.parametrize("system_font_size", (9, 14))
def test_panel_grid_edits_and_appearance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, system_font_size: int
) -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QSettings, Qt
    from PySide6.QtGui import QAction, QFont, QFontDatabase, QPalette
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QLineEdit, QMenu

    from astromosaic.pipeline.mask_preview import PREVIEW_SIZE
    from astromosaic.ui.panel_table import COLUMNS
    from astromosaic.ui.project_window import ProjectWindow

    if "QT_QPA_PLATFORM" not in os.environ:
        monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance()
    if not isinstance(app, QApplication):
        app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    system_font = QFontDatabase.systemFont

    def font_at_size(role: QFontDatabase.SystemFont) -> QFont:
        font = system_font(role)
        font.setPointSize(system_font_size)
        return font

    monkeypatch.setattr(QFontDatabase, "systemFont", font_at_size)
    settings = QSettings(str(tmp_path / "appearance.ini"), QSettings.Format.IniFormat)
    window = ProjectWindow(use_gpu=False, preferences=settings)
    source = tmp_path / "science.fits"
    fits.writeto(
        source,
        np.ones((8, 12), dtype=np.float32),
        fits.Header({"FOCALLEN": 380, "INSTRUME": "Nikon Z 6II", "FILTER": "R"}),
    )
    project = MosaicProject((ProjectPanel(FileReference.capture(source)),))
    manifest = tmp_path / "test.astromosaic"
    window._set_project(project, manifest)

    try:
        secondary = next((screen for screen in app.screens() if screen != app.primaryScreen()), None)
        if secondary is not None:
            window.move(secondary.availableGeometry().center() - window.rect().center())
        window.show()
        window.activateWindow()
        assert window._inspection_job is not None and window._inspection_job.wait(5000)
        assert window._thumbnail_job is not None and window._thumbnail_job.wait(5000)
        app.processEvents()
        table = window.panels
        window.resize(800, 650)
        app.processEvents()
        assert table.font().pointSizeF() == app.font().pointSizeF() == system_font_size
        assert window.align_button.font().pointSizeF() == system_font_size
        more_menu = window.plate_solve_action.parent()
        assert isinstance(more_menu, QMenu)
        assert more_menu.font().pointSizeF() == system_font_size
        assert table.rowHeight(0) >= table.fontMetrics().height() + 8
        assert table.properties.rows[0].preview is not None
        assert table.rowHeight(0) >= PREVIEW_SIZE[1] + 4  # the row holds the panel picture
        if system_font_size == 9:
            assert table.viewport().height() >= table.rowHeight(0)
        else:
            # The wrapped status text takes most of this small window; the row's text still fits.
            assert table.viewport().height() >= table.fontMetrics().height() + 8
        critical_columns = (
            "Panel",
            "Status",
            "Role",
            "Mask",
            "Sky",
            "WCS",
            "Solve result",
            "Alignment",
            "Enhancement",
            "Weight",
            "Band",
        )
        assert COLUMNS[: len(critical_columns)] == critical_columns
        header = table.horizontalHeader()
        for name in critical_columns:
            column = table.cell(0, name).column()
            assert not table.isColumnHidden(column)
            assert table.columnWidth(column) >= header.sectionSizeHint(column)
        window.resize(1140, 780)
        app.processEvents()
        table.setCurrentIndex(table.cell(0, "Size (px)"))
        table.setFocus()
        QTest.keyClick(table, Qt.Key.Key_Tab)
        assert app.focusWidget() is window.command_toggle
        QTest.keyClick(window.command_toggle, Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier)
        assert app.focusWidget() is table
        table.setCurrentIndex(table.cell(0, "Panel"))
        QTest.keyClick(table, Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier)
        previous = app.focusWidget()
        assert previous is window.wcs_filter
        QTest.keyClick(previous, Qt.Key.Key_Tab)
        assert app.focusWidget() is table
        QTest.keyClick(table, Qt.Key.Key_Right)
        assert table.currentIndex() == table.cell(0, "Status")
        assert table.cell(0, "WCS").data() == "Missing"
        assert table.cell(0, "Camera").data() == "Nikon Z 6II"
        pitch = table.cell(0, "Pixel size (µm)")
        assert pitch.data() == "5.94" and not table.isColumnHidden(pitch.column())
        assert "camera catalog" in pitch.data(Qt.ItemDataRole.ToolTipRole)
        assert table.properties.setData(pitch, "4.25")
        assert pitch.data() == "4.25"
        assert window.project.panels[0].optics.pixel_size_x_um == 4.25
        assert window.project.panels[0].optics.pixel_size_y_um == 4.25
        assert table.properties.setData(pitch, "")
        assert pitch.data() == "5.94"
        assert table.cell(0, "Size (px)").data() == "12 × 8"
        window.table_view.setCurrentText("Optics")
        focal = table.cell(0, "Focal length (mm)")
        assert focal.data() == "380" and not table.isColumnHidden(focal.column())
        assert table.isColumnHidden(table.cell(0, "Weight").column())
        table.setCurrentIndex(focal)
        QTest.keyClick(table, Qt.Key.Key_F2)
        edit = table.findChild(QLineEdit)
        assert edit is not None
        edit.selectAll()
        QTest.keyClicks(edit, "500")
        QTest.keyClick(edit, Qt.Key.Key_Return)
        app.processEvents()
        assert focal.data() == "500" and window.project.panels[0].optics.focal_length_mm == 500
        assert table.cell(0, "Embedded focal (mm)").data() == "380"
        assert table.properties.setData(focal, "")
        assert focal.data() == "380" and window.project.panels[0].optics.focal_length_mm is None
        window.table_view.setCurrentText("All properties")
        assert all(not table.isColumnHidden(i) for i in range(len(COLUMNS)))
        assert table.cell(0, "Source path").data() == str(source)
        assert not table.properties.setData(table.cell(0, "Weight"), "0")
        assert "positive" in window.status.text()
        assert table.properties.setData(table.cell(0, "Weight"), "1.5")
        assert table.properties.setData(table.cell(0, "Band"), "Ha")
        assert table.properties.setData(pitch, "4.25")
        sky = table.cell(0, "Sky")
        table.setCurrentIndex(sky)
        QTest.keyClick(table, Qt.Key.Key_Space)
        assert sky.data(Qt.ItemDataRole.CheckStateRole) == Qt.CheckState.Unchecked
        assert window._save()
        panel = load_project(manifest).panels[0]
        assert (panel.include_sky, panel.weight, panel.band_override) == (False, 1.5, "Ha")
        assert panel.optics.pixel_size_x_um == panel.optics.pixel_size_y_um == 4.25

        dark = app.palette().color(QPalette.ColorRole.Window)
        assert dark.lightness() < 128
        light_action = next(a for a in window.findChildren(QAction) if a.text() == "Light")
        light_action.trigger()
        assert app.palette().color(QPalette.ColorRole.Window).lightness() > 128
        assert table.viewport().palette().color(QPalette.ColorRole.Base).lightness() > 128
        assert window.panel_heading.palette().color(QPalette.ColorRole.WindowText).lightness() < 128
        assert settings.value("appearance/theme") == "Light"
        assert window.project == window._saved
        reopened = ProjectWindow(use_gpu=False, preferences=settings)
        try:
            assert next(
                a for a in reopened.findChildren(QAction) if a.text() == "Light"
            ).isChecked()
            next(a for a in reopened.findChildren(QAction) if a.text() == "Dark").trigger()
            assert app.palette().color(QPalette.ColorRole.Window) == dark
        finally:
            reopened.close()
    finally:
        window._saved = window.project
        window.close()


def test_solve_failed_status_tooltip_shows_detail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    from astromosaic.storage.project import PanelSolveOutcome
    from astromosaic.ui.panel_table import PanelTable, panel_row

    if "QT_QPA_PLATFORM" not in os.environ:
        monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance()
    if not isinstance(app, QApplication):
        app = QApplication([])
    app.setQuitOnLastWindowClosed(False)

    source = tmp_path / "failed.fits"
    fits.writeto(source, np.ones((8, 12), dtype=np.float32))
    panel = ProjectPanel(FileReference.capture(source))
    outcome = PanelSolveOutcome(0, status="failed", error="No stars found in image.")
    failed_row = panel_row(panel, None, outcome, None, status="Solve failed")
    waiting_row = panel_row(panel, None, None, None, status="Waiting to solve")

    table = PanelTable()
    try:
        table.properties.refresh([failed_row, waiting_row])
        failed_tooltip = table.cell(0, "Status").data(Qt.ItemDataRole.ToolTipRole)
        assert isinstance(failed_tooltip, str)
        assert "No stars found in image." in failed_tooltip
        assert failed_tooltip == failed_row.detail
        assert table.cell(1, "Status").data(Qt.ItemDataRole.ToolTipRole) == "Waiting to solve"
    finally:
        table.deleteLater()


def test_panel_list_scrolls_after_thumbnails_make_the_rows_taller(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Rows that fitted as text must stay reachable once the pictures arrive, without a resize."""
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    from astromosaic.pipeline.mask_preview import PREVIEW_SIZE
    from astromosaic.ui.panel_table import PanelTable, panel_row

    if "QT_QPA_PLATFORM" not in os.environ:
        monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    source = tmp_path / "science.fits"
    fits.writeto(source, np.ones((8, 12), dtype=np.float32))
    row = panel_row(ProjectPanel(FileReference.capture(source)), None, None, None)
    table = PanelTable()
    try:
        table.properties.refresh([row] * 10)
        table.resize(1200, 10 * table.rowHeight(0) + 100)
        table.show()
        app.processEvents()
        assert table.verticalScrollBar().maximum() == 0
        width, height = PREVIEW_SIZE
        table.properties.set_preview(0, (bytes(4 * width * height), width, height))
        app.processEvents()
        assert table.verticalHeader().length() > table.viewport().height()
        assert table.verticalScrollBar().isVisible()
        table.verticalScrollBar().setValue(table.verticalScrollBar().maximum())
        assert table.visualRect(table.cell(9, "Panel")).bottom() <= table.viewport().height()
    finally:
        table.close()
        table.deleteLater()
