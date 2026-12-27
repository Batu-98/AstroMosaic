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


def test_sky_projection_choices_and_preview_cards(monkeypatch: pytest.MonkeyPatch) -> None:
    _app(monkeypatch)
    from PySide6.QtWidgets import QToolButton

    from astromosaic.ui.preview_settings_panel import PreviewSettingsPanel
    from astromosaic.ui.widgets import SKY_PROJECTION_CHOICES

    codes = [choice.code for choice in SKY_PROJECTION_CHOICES]
    assert codes == ["TAN", "ZEA", "STG", "CAR", "CEA", "MER", "PANINI"]
    names = [choice.name for choice in SKY_PROJECTION_CHOICES]
    assert len(set(names)) == len(names)
    assert SKY_PROJECTION_CHOICES[0].label == "Natural (TAN)"
    assert SKY_PROJECTION_CHOICES[-1].label == "Panini"

    panel = PreviewSettingsPanel()
    try:
        cards = panel.projection_cards
        tiles = cards.findChildren(QToolButton)
        assert [tile.text() for tile in tiles] == names
        assert all(
            choice.label in tile.toolTip() and choice.label in tile.accessibleName()
            for choice, tile in zip(SKY_PROJECTION_CHOICES, tiles, strict=True)
        )
        tiles[5].click()
        assert cards.projection == "MER"
        cards.set_suggested("ZEA")
        assert [tile.accessibleName().endswith("suggested") for tile in tiles] == [
            code == "ZEA" for code in codes
        ]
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
