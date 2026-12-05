"""Layer views of a Sky + Ground project in the desktop preview (S3)."""

import os
import sys
from dataclasses import replace
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from composition_scene import scene_project  # noqa: E402

from astromosaic.pipeline.mosaic import LayerReport  # noqa: E402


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
    window = ProjectWindow(use_gpu=False, preferences=settings)
    window.show()
    return window


def _composition(window) -> None:  # type: ignore[no-untyped-def]
    window.layer_box.setCurrentIndex(window.layer_box.findText("Composition"))


def test_view_switch_is_disabled_without_a_ground_solution(app, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    window = _window(app, tmp_path)
    try:
        project = scene_project(tmp_path)
        window._set_project(replace(project, ground_solution=None), None)
        _composition(window)
        assert not window.layer_view_bar.isHidden()
        assert not window.layer_view_bar.isEnabled()
        window._set_project(project, None)
        _composition(window)
        assert window.layer_view_bar.isEnabled()
    finally:
        window._saved = window.project
        window.close()


def test_switching_the_view_requests_that_layer(app, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    window = _window(app, tmp_path)
    try:
        window._set_project(scene_project(tmp_path), None)
        _composition(window)
        assert window._preview_selection().view == "composite"
        window.layer_view_bar.select("ground")
        assert window._preview_selection().view == "ground"
        window.layer_view_bar.select("horizon-check")
        assert window._preview_selection().view == "horizon-check"
    finally:
        window._saved = window.project
        window.close()


def test_export_ignores_the_preview_view(app, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    window = _window(app, tmp_path)
    try:
        window._set_project(scene_project(tmp_path), None)
        _composition(window)
        window.layer_view_bar.select("ground")
        request = window._export_request(photo=False)
        assert request is not None
        assert request.layer == "composition" and not hasattr(request, "view")
    finally:
        window._saved = window.project
        window.close()


def test_gap_report_label_shows_the_widest_gap_and_filled_area(app) -> None:  # type: ignore[no-untyped-def]
    from astromosaic.ui.layer_view import LayerViewBar

    bar = LayerViewBar()
    bar.set_report(None)
    assert bar.report_label.text() == ""
    bar.set_report(LayerReport(5, max_gap_px=14, filled_px=2300))
    text = bar.report_label.text()
    assert "14 px" in text and "2,300" in text
    bar.set_report(LayerReport(5, left_out=(2,)))
    assert "panel 3" in bar.report_label.text()


def test_preview_reports_the_gap_fill(tmp_path: Path) -> None:
    from astromosaic.core.job import JobContext
    from astromosaic.storage.project import preview_project_layer

    frame = preview_project_layer(
        scene_project(tmp_path), "composition", JobContext(), resolution_scale=100
    )
    assert frame.layers is not None and frame.layers.ground_panels == 3
    assert frame.layers.filled_px > 0 and frame.layers.max_gap_px > 0
