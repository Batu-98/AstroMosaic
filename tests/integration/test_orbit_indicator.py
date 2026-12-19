"""Offscreen widget tests for OrbitIndicator."""

from __future__ import annotations

import os

import pytest


def test_orbit_indicator_animates_and_paints(monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from astromosaic.ui.widgets import OrbitIndicator

    if "QT_QPA_PLATFORM" not in os.environ:
        monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance()
    if not isinstance(app, QApplication):
        app = QApplication([])
    app.setQuitOnLastWindowClosed(False)

    indicator = OrbitIndicator()
    try:
        assert not indicator.is_animating()
        indicator.show()
        app.processEvents()
        assert indicator.is_animating()
        QTest.qWait(120)
        first = indicator.grab().toImage()
        colors = {first.pixel(x, y) for y in range(first.height()) for x in range(first.width())}
        assert len(colors) > 2  # background plus a drawn star, ring and planet
        QTest.qWait(400)
        assert indicator.grab().toImage() != first  # the planet moved
        indicator.hide()
        app.processEvents()
        assert not indicator.is_animating()
    finally:
        indicator.deleteLater()
        app.processEvents()
