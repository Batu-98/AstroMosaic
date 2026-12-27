"""The H-alpha mark, the blend's controls and what the desktop window says about them."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path
from time import monotonic, sleep
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

import numpy as np
import pytest
from halpha_scene import halpha_project

from astromosaic.alignment.solution import PanelPlacement
from astromosaic.core.job import JobContext
from astromosaic.photometry.halpha_settings import HalphaSettings
from astromosaic.storage.project import (
    MosaicProject,
    load_project,
    render_project_photo,
    save_project,
)
from astromosaic.ui.export_review import ExportRequest

if TYPE_CHECKING:
    from astromosaic.ui.project_window import ProjectWindow

NOT_ALIGNED = "Not aligned with the color panels"


@pytest.fixture
def app(monkeypatch: pytest.MonkeyPatch) -> Any:
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    application = QApplication.instance() or QApplication([])
    assert isinstance(application, QApplication)
    application.setQuitOnLastWindowClosed(False)
    return application


def _until(condition: Callable[[], bool]) -> None:
    from PySide6.QtTest import QTest

    deadline = monotonic() + 30
    while not condition():
        assert monotonic() < deadline
        QTest.qWait(1)
        sleep(0.01)  # qWait holds the GIL; job threads run meanwhile


@pytest.fixture
def window(app: Any, tmp_path: Path) -> Iterator[ProjectWindow]:
    from PySide6.QtCore import QSettings

    from astromosaic.ui.project_window import ProjectWindow

    preferences = QSettings(str(tmp_path / "workspace.ini"), QSettings.Format.IniFormat)
    preferences.setValue("view/liveSkyPreview", False)
    result = ProjectWindow(use_gpu=False, preferences=preferences)
    result.show()
    yield result
    _until(lambda: result.job is None and result._inspection_job is None)
    result._saved = result.project
    result.close()
    _until(lambda: not result.isVisible())
    result.deleteLater()
    app.processEvents()


def _role(window: ProjectWindow, row: int) -> str:
    return str(window.panels.properties.rows[row].values["Role"])


def _count_jobs(window: ProjectWindow, monkeypatch: pytest.MonkeyPatch) -> list[object]:
    started: list[object] = []
    launch = window._launch_job

    def launched(job: Any, text: str) -> None:
        started.append(job)
        launch(job, text)

    monkeypatch.setattr(window, "_launch_job", launched)
    return started


def _show(window: ProjectWindow, project: MosaicProject) -> None:
    window._set_project(project, None)
    window.layer_box.setCurrentIndex(window.layer_box.findText("Sky"))
    _until(lambda: window._inspection_job is None)
    window._start_preview()
    _until(lambda: window.job is None and window.viewport.frame is not None)


@pytest.fixture(scope="module")
def scene(tmp_path_factory: pytest.TempPathFactory) -> MosaicProject:
    """Two color panels, an H-alpha panel and a marked one that the alignment lacks."""
    project: MosaicProject = halpha_project(
        tmp_path_factory.mktemp("halpha_ui"), halpha=(3.0, -3.0)
    )
    assert project.alignment is not None
    placed = (*project.alignment.panels[:3], PanelPlacement("unplaced"))
    return replace(project, alignment=replace(project.alignment, panels=placed))


def test_the_mark_is_one_undo_step(window: ProjectWindow, scene: MosaicProject) -> None:
    unmarked = replace(scene, panels=tuple(panel.with_halpha(False) for panel in scene.panels))
    window._set_project(unmarked, None)
    _until(lambda: window._inspection_job is None)
    inspector, section = window.panel_inspector, window.preview_settings.halpha_section
    window.panels.selectRow(0)
    assert inspector.halpha_hint.isHidden() and section.isHidden()
    window.panels.selectRow(2)
    assert inspector.halpha_hint.text() == "Looks like an H-alpha frame"
    assert not inspector.halpha_hint.isHidden() and not inspector.halpha.isChecked()
    assert _role(window, 2) == "Sky (manual)"

    inspector.halpha.click()
    assert window.project.halpha_indices() == (2,)
    assert _role(window, 2) == "H-alpha" and inspector.halpha_hint.isHidden()
    assert not section.isHidden()
    assert window._inspection_job is None  # the file is the same
    window.undo_action.trigger()
    assert window.project.panels == unmarked.panels
    assert not inspector.halpha.isChecked() and section.isHidden()


def test_strength_and_threshold_need_no_new_preview(
    window: ProjectWindow, scene: MosaicProject, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _show(window, scene)
    started = _count_jobs(window, monkeypatch)
    panel, viewport = window.preview_settings, window.viewport
    before, revision = window.project, window._revision

    def red() -> float:
        frame = viewport.toned_frame
        assert frame is not None
        return float(frame.rgba[..., 0].sum())

    slider = panel.halpha_fields.sliders["strength"]
    slider.setSliderDown(True)
    shown = [red()]
    for value in (60, 80, 100):
        slider.setValue(value)
        shown.append(red())
        assert window.project is before
    assert shown == sorted(set(shown))  # every step shows more light
    window._refresh(0)  # a job that ends now must not move the slider
    assert slider.value() == 100 and red() == shown[-1]
    slider.setSliderDown(False)
    assert window.project.halpha == HalphaSettings(100)
    assert window.undo_action.text() == "&Undo Change H-alpha"
    from PySide6.QtWidgets import QDoubleSpinBox

    threshold = panel.halpha_fields.boxes["threshold"]
    assert isinstance(threshold, QDoubleSpinBox)
    threshold.setValue(2.5)
    assert window.project.halpha == HalphaSettings(100, 2.5)
    assert panel.halpha_fields.sliders["threshold"].value() == 5
    assert red() < shown[-1]

    window.undo_action.trigger()
    window.undo_action.trigger()
    assert window.project is before and slider.value() == 50 and red() == shown[0]
    window.redo_action.trigger()
    assert not started and window._revision == revision

    # The export has the strength of the project now, although the preview is older.
    window._export_photo_to(tmp_path / "out.tif")
    _until(lambda: window.job is None)
    assert len(started) == 1
    expected = tmp_path / "expected.tif"
    render_project_photo(window.project, expected, JobContext(), tone=viewport.photo_tone())
    assert (tmp_path / "out.tif").read_bytes() == expected.read_bytes()


def test_only_halpha_is_for_viewing(
    window: ProjectWindow, scene: MosaicProject, tmp_path: Path
) -> None:
    _show(window, scene)
    panel, viewport = window.preview_settings, window.viewport
    before, written = window.project, viewport.toned_frame
    assert written is not None and viewport.frame is not None

    def shown() -> np.ndarray:
        assert viewport.frame is not None
        return viewport._toned(viewport.frame, only=viewport._halpha[1]).rgba

    panel.halpha_only.click()
    picture = shown()
    np.testing.assert_array_equal(picture[..., 0], picture[..., 1])
    assert picture[..., 0].max() > 0.05
    assert viewport.toned_frame is not None  # what the export review shows
    np.testing.assert_array_equal(viewport.toned_frame.rgba, written.rgba)
    assert window.project is before
    path = tmp_path / "saved.astromosaic"
    save_project(path, window.project)
    assert load_project(path).halpha == HalphaSettings()
    panel.halpha_only.click()
    np.testing.assert_array_equal(shown(), written.rgba)

    panel.halpha_only.click()
    unmarked = tuple(item.with_halpha(False) for item in window.project.panels)
    window._commit_project(replace(window.project, panels=unmarked), "Other")
    window._refresh(0)
    assert not panel.halpha_only.isChecked() and not viewport._halpha[1]


def test_star_light_starts_a_preview(
    window: ProjectWindow, scene: MosaicProject, monkeypatch: pytest.MonkeyPatch
) -> None:
    _show(window, scene)
    started = _count_jobs(window, monkeypatch)
    slider = window.preview_settings.halpha_fields.sliders["star_light"]
    slider.setSliderDown(True)
    slider.setValue(30)
    assert window.project.halpha.star_light == 0
    slider.setSliderDown(False)
    assert window.project.halpha.star_light == 30
    assert window.undo_action.text() == "&Undo Change H-alpha"
    _until(lambda: bool(started) and window.job is None)
    assert len(started) == 1


def test_a_left_out_panel_shows_its_reason(window: ProjectWindow, scene: MosaicProject) -> None:
    window._set_project(scene, None)
    assert _role(window, 3) == "H-alpha"  # not known yet
    _show(window, scene)
    assert (_role(window, 2), _role(window, 3)) == ("H-alpha", "H-alpha (left out)")
    assert f"Left out of H-alpha: {NOT_ALIGNED}." in window.panels.properties.rows[3].detail
    note = window.preview_settings.halpha_note.text()
    assert note == f"From panel 3.\nPanel 4 left out: {NOT_ALIGNED}."
    window._commit_project(replace(window.project, alignment=None), "Other")
    window._refresh(0)
    assert _role(window, 3) == "H-alpha"


def test_the_export_review_names_the_blend(scene: MosaicProject) -> None:
    project = replace(scene, halpha=HalphaSettings(55))
    assert project.render is not None
    review = ExportRequest(project, "sky", None, project.render).review(JobContext())
    assert ("H-alpha", "55 % · 2 panels") in review.fields
    plain = replace(project, panels=tuple(panel.with_halpha(False) for panel in project.panels))
    review = ExportRequest(plain, "sky", None, project.render).review(JobContext())
    assert "H-alpha" not in dict(review.fields)


def test_a_panel_that_leaves_the_sky_loses_the_mark(
    window: ProjectWindow, scene: MosaicProject
) -> None:
    from PySide6.QtCore import Qt

    from astromosaic.ui.panel_table import COLUMNS

    window._set_project(scene, None)
    _until(lambda: window._inspection_job is None)
    window.panels.selectRow(2)
    window.panel_inspector.include_sky.click()
    changed = window.project.panels[2]
    assert (changed.include_sky, changed.halpha) == (False, False)
    assert not window.panel_inspector.halpha.isChecked()
    model = window.panels.properties
    cell = model.index(3, COLUMNS.index("Sky"))
    assert model.setData(cell, Qt.CheckState.Unchecked, Qt.ItemDataRole.CheckStateRole)
    assert window.project.halpha_indices() == ()


def test_another_project_starts_without_the_state_of_the_last_one(
    window: ProjectWindow, scene: MosaicProject
) -> None:
    _show(window, scene)
    window.preview_settings.halpha_only.click()
    assert window.viewport._halpha[1] and _role(window, 3) == "H-alpha (left out)"
    window._set_project(scene, None)
    assert not window.preview_settings.halpha_only.isChecked()
    assert not window.viewport._halpha[1]
    assert _role(window, 3) == "H-alpha"


def test_the_star_light_drag_paints_nothing(window: ProjectWindow, scene: MosaicProject) -> None:
    _show(window, scene)
    moved: list[object] = []
    window.preview_settings.halpha_moved.connect(lambda *values: moved.append(values))
    sliders = window.preview_settings.halpha_fields.sliders
    sliders["star_light"].setSliderDown(True)
    sliders["star_light"].setValue(10)
    assert not moved
    sliders["star_light"].setValue(0)
    sliders["star_light"].setSliderDown(False)
    sliders["strength"].setSliderDown(True)
    sliders["strength"].setValue(10)
    assert len(moved) == 1
    sliders["strength"].setSliderDown(False)


@pytest.mark.parametrize(
    ("layer", "band", "named"),
    [("sky", "C", False), ("ground", None, False), ("composition", None, True)],
)
def test_the_export_review_names_only_a_blend_of_the_file(
    scene: MosaicProject, monkeypatch: pytest.MonkeyPatch, layer: Any, band: str | None, named: bool
) -> None:
    from astromosaic.ui import export_review

    layout = SimpleNamespace(width=100, height=80, channels=3)
    monkeypatch.setattr(export_review, "inspect_project_export", lambda *_: layout)
    review = ExportRequest(scene, layer, band, scene.render).review(JobContext())
    assert ("H-alpha" in dict(review.fields)) == named


def test_the_window_paints_the_overlap_over_the_light(
    window: ProjectWindow, scene: MosaicProject
) -> None:
    _show(window, scene)
    viewport = window.viewport
    plain = viewport._frame
    assert plain is not None and plain.preserved_rgba is not None
    viewport.set_halpha(HalphaSettings(100))
    blended = viewport.toned_frame
    assert blended is not None and (blended.rgba[..., 0] > plain.rgba[..., 0]).any()
    viewport.set_halpha(HalphaSettings(100), only=True)
    assert viewport.toned_frame is not None  # what an export writes, never the light alone
    np.testing.assert_array_equal(viewport.toned_frame.rgba, blended.rgba)
    viewport.set_halpha(HalphaSettings(100))
    common = blended.rgba[..., 0] > plain.rgba[..., 0]
    viewport._frame = replace(plain, common_coverage=common)
    viewport._highlight_common = True
    marked = viewport.toned_frame
    assert marked is not None and marked.preserved_rgba is not None
    for pixels in (marked.rgba, marked.preserved_rgba):
        assert len(np.unique(pixels[common, :3], axis=0)) == 1


def test_only_marked_panels_ask_for_a_color_panel(
    window: ProjectWindow, scene: MosaicProject
) -> None:
    marked = tuple(panel.with_halpha(True) for panel in scene.panels)
    window._set_project(replace(scene, panels=marked), None)
    _until(lambda: window._inspection_job is None)
    message = "Add at least one color panel: every sky panel is marked as H-alpha."
    assert window.grid_summary.text() == message
    assert window.preview_settings.halpha_note.text() == message
    assert not window.preview_button.isEnabled()
