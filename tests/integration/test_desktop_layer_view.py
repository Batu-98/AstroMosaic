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


def test_composition_of_an_aligned_project_can_be_previewed_and_exported(  # type: ignore[no-untyped-def]
    app, tmp_path: Path
) -> None:
    window = _window(app, tmp_path)
    try:
        project = scene_project(tmp_path)
        window._set_project(project, None)
        _composition(window)
        # The 2D-path hint must not block a Sky + Ground composition.
        assert "Align Foreground" not in window.grid_summary.text()
        assert window.preview_button.isEnabled()
        assert window.start_button.isEnabled()
        window._set_project(replace(project, ground_solution=None), None)
        _composition(window)
        assert "Align" in window.grid_summary.text()
        assert not window.preview_button.isEnabled()
        assert not window.start_button.isEnabled()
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


def test_switching_view_with_a_layered_scene_keeps_the_frame(  # type: ignore[no-untyped-def]
    app, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from astromosaic.core.job import JobContext
    from astromosaic.display import normalize_preview
    from astromosaic.storage.project import preview_project_layer
    from astromosaic.ui.sky_viewport import SkyViewport

    window = _window(app, tmp_path)
    try:
        project = scene_project(tmp_path)
        window._set_project(project, None)
        _composition(window)
        preview = preview_project_layer(project, "composition", JobContext(), gpu_scene=True)
        frame = normalize_preview(preview)
        assert frame.gpu_scene is not None
        monkeypatch.setattr(SkyViewport, "gpu_scene_enabled", property(lambda self: True))
        started: list[object] = []
        monkeypatch.setattr(window, "_start_preview", lambda: started.append(True))
        window.viewport.set_frame(frame)
        window.layer_view_bar.select("ground")
        # The scene holds both layers: the view switch is a shader uniform, not a new job.
        assert window.viewport.frame is frame and not started
        assert window.viewport.layer_view == "ground"
        window.layer_view_bar.select("sky")
        assert window.viewport.frame is frame
    finally:
        window._saved = window.project
        window.close()


def test_switching_view_without_a_scene_clears_the_cpu_frame(app, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    from astromosaic.core.job import JobContext
    from astromosaic.display import normalize_preview
    from astromosaic.storage.project import preview_project_layer

    window = _window(app, tmp_path)
    try:
        project = scene_project(tmp_path)
        window._set_project(project, None)
        _composition(window)
        frame = normalize_preview(preview_project_layer(project, "composition", JobContext()))
        window.viewport.set_frame(frame)
        window.layer_view_bar.select("ground")
        assert window.viewport.frame is None  # the CPU frame shows one view; rebuild it
    finally:
        window._saved = window.project
        window.close()


def test_losing_the_layered_scene_after_a_view_switch_rebuilds_the_cpu_frame(  # type: ignore[no-untyped-def]
    app, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from astromosaic.core.job import JobContext
    from astromosaic.display import normalize_preview
    from astromosaic.storage.project import preview_project_layer
    from astromosaic.ui.sky_viewport import SkyViewport

    window = _window(app, tmp_path)
    try:
        project = scene_project(tmp_path)
        window._set_project(project, None)
        _composition(window)
        preview = preview_project_layer(project, "composition", JobContext(), gpu_scene=True)
        frame = normalize_preview(preview)
        scene = {"on": True}
        monkeypatch.setattr(SkyViewport, "gpu_scene_enabled", property(lambda self: scene["on"]))
        started: list[object] = []
        monkeypatch.setattr(window, "_start_preview", lambda: started.append(True))
        window.viewport.set_frame(frame)
        window.layer_view_bar.select("ground")
        assert window.viewport.frame is frame
        # The GPU falls back: the CPU frame still shows the composite, not the ground view.
        scene["on"] = False
        window.viewport.layered_scene_lost.emit()
        assert window.viewport.frame is frame and window.viewport.held == "old"
        assert started
        assert window.layer_view_bar.report_label.text() == ""
    finally:
        window._saved = window.project
        window.close()


def test_losing_the_scene_without_a_view_switch_keeps_the_frame(  # type: ignore[no-untyped-def]
    app, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from astromosaic.core.job import JobContext
    from astromosaic.display import normalize_preview
    from astromosaic.storage.project import preview_project_layer
    from astromosaic.ui.sky_viewport import SkyViewport

    window = _window(app, tmp_path)
    try:
        project = scene_project(tmp_path)
        window._set_project(project, None)
        _composition(window)
        preview = preview_project_layer(project, "composition", JobContext(), gpu_scene=True)
        frame = normalize_preview(preview)
        monkeypatch.setattr(SkyViewport, "gpu_scene_enabled", property(lambda self: False))
        window.viewport.set_frame(frame)
        window.viewport.layered_scene_lost.emit()
        assert window.viewport.frame is frame  # the CPU frame already shows the composite
    finally:
        window._saved = window.project
        window.close()


def test_a_failed_gpu_scene_reports_the_loss(app) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtCore import QRectF

    from astromosaic.ui.preview_gl import OpenGLPreview

    view = OpenGLPreview(QRectF)
    lost: list[str] = []
    view.scene_lost.connect(lost.append)
    try:
        view._disable_scene("shader failed")
        assert lost == ["shader failed"] and view.scene_reason == "shader failed"
    finally:
        view.deleteLater()


def test_gpu_scene_preview_reports_the_same_composition_statistics(tmp_path: Path) -> None:
    from astromosaic.core.job import JobContext
    from astromosaic.storage.project import preview_project_layer

    project = scene_project(tmp_path)
    cpu = preview_project_layer(project, "composition", JobContext(), resolution_scale=100)
    gpu = preview_project_layer(
        project, "composition", JobContext(), resolution_scale=100, gpu_scene=True
    )
    assert gpu.gpu_scene is not None and 1 in gpu.gpu_scene.layers
    assert cpu.layers is not None and cpu.layers.filled_px > 0
    assert gpu.layers == cpu.layers


@pytest.mark.parametrize("layer", ["composition", "ground"])
def test_grid_and_horizon_show_in_the_layers_without_a_gpu_scene(  # type: ignore[no-untyped-def]
    app, tmp_path: Path, layer: str
) -> None:
    from astromosaic.core.job import JobContext
    from astromosaic.display import normalize_preview
    from astromosaic.storage.project import preview_project_layer
    from astromosaic.ui.preview_state import PreviewResult

    window = _window(app, tmp_path)
    try:
        project = scene_project(tmp_path)
        window._set_project(project, None)
        window.layer_box.setCurrentIndex(window.layer_box.findData(layer))
        preview = preview_project_layer(project, layer, JobContext())  # type: ignore[arg-type]
        selection, state = window._preview_selection(), window._preview_state
        result = PreviewResult(
            normalize_preview(preview), visual_only=preview.visual_only,
            fitted_grid=preview.fitted_grid, level=preview.level,
        )
        assert state.complete(state.start(selection), selection, result) is not None
        window._update_preview_view()
        viewport = window.viewport
        window.show()
        app.processEvents()
        for box in (viewport.grid_box, viewport.horizon_box):
            assert box.isEnabled()
            viewport.canvas.grab()  # the first one can carry a pending resize
            plain = viewport.canvas.grab().toImage()
            box.setChecked(True)
            assert viewport.canvas.grab().toImage() != plain, box.text()
            box.setChecked(False)
        assert not viewport.can_drag_sky
    finally:
        window._saved = window.project
        window.close()
