"""Focused checks for shared desktop UI widget helpers."""

from __future__ import annotations

import os
from pathlib import Path

import pytest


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


def test_repolish_updates_button_after_property_change(monkeypatch: pytest.MonkeyPatch) -> None:
    _app(monkeypatch)
    from PySide6.QtWidgets import QPushButton

    from astromosaic.ui.widgets import repolish

    button = QPushButton("Action")
    try:
        button.setProperty("primary", True)
        repolish(button)
        assert button.property("primary") is True
    finally:
        button.deleteLater()


def test_sky_projection_choices_order_and_preview_combo(monkeypatch: pytest.MonkeyPatch) -> None:
    _app(monkeypatch)
    from astromosaic.ui.preview_settings_panel import PreviewSettingsPanel
    from astromosaic.ui.widgets import SKY_PROJECTION_CHOICES

    codes = [choice.code for choice in SKY_PROJECTION_CHOICES]
    expected_codes = ["TAN", "ZEA", "STG", "CAR", "CEA", "MER", "PANINI"]
    assert codes == expected_codes
    assert len(set(codes)) == len(codes)

    panel = PreviewSettingsPanel()
    try:
        combo = panel.projection
        assert combo.count() == len(SKY_PROJECTION_CHOICES)
        texts = [combo.itemText(i) for i in range(combo.count())]
        data = [combo.itemData(i) for i in range(combo.count())]
        assert texts == [choice.combo_label for choice in SKY_PROJECTION_CHOICES]
        assert data == expected_codes
    finally:
        panel.deleteLater()


def test_add_path_row_builds_labeled_field_and_browse_button(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _app(monkeypatch)
    from PySide6.QtWidgets import QFormLayout, QLabel, QLineEdit, QPushButton, QWidget

    from astromosaic.ui.widgets import add_path_row

    parent = QWidget()
    try:
        form = QFormLayout(parent)
        sample = tmp_path / "catalog.bin"
        field = add_path_row(parent, form, "Star catalog", sample, "Catalogs (*.bin)")

        assert isinstance(field, QLineEdit)
        assert field.text() == str(sample)
        assert field.accessibleName() == "Star catalog"
        assert form.rowCount() == 1

        label_item = form.itemAt(0, QFormLayout.ItemRole.LabelRole)
        assert label_item is not None
        label_widget = label_item.widget()
        assert isinstance(label_widget, QLabel)
        assert label_widget.text() == "Star catalog"

        browse = parent.findChild(QPushButton)
        assert browse is not None
        assert browse.text() == "Browse…"
        assert browse.accessibleName() == "Browse for star catalog"
    finally:
        parent.deleteLater()
