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
        assert not indicator.is_active()
        assert not indicator.is_animating()
        indicator.show()
        app.processEvents()
        assert not indicator.is_animating()
        idle = indicator.grab().toImage()
        idle_colors = {idle.pixel(x, y) for y in range(idle.height()) for x in range(idle.width())}
        assert len(idle_colors) > 1  # background plus static white dot

        indicator.set_active(True)
        assert indicator.is_active()
        assert indicator.is_animating()
        QTest.qWait(120)
        first = indicator.grab().toImage()
        assert any(
            first.pixelColor(x, y).red() >= 200
            and first.pixelColor(x, y).green() >= 200
            and first.pixelColor(x, y).blue() >= 200
            for y in range(first.height())
            for x in range(first.width())
        )
        QTest.qWait(400)
        assert indicator.grab().toImage() != first  # the planet moved

        indicator.hide()
        app.processEvents()
        assert not indicator.is_animating()
        indicator.show()
        app.processEvents()
        assert indicator.is_animating()

        indicator.set_active(False)
        assert not indicator.is_active()
        assert not indicator.is_animating()
    finally:
        indicator.deleteLater()
        app.processEvents()
