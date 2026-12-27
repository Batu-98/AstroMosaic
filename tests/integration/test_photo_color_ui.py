"""Temperature, tint and Auto color in the desktop window."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path
from time import monotonic, sleep
from typing import TYPE_CHECKING, Any

import numpy as np
import pytest
from composition_scene import scene_project

from astromosaic.core import Region, Tile
from astromosaic.display import normalize_tile
from astromosaic.photometry.photo import NEUTRAL_COLOR, PhotoColor
from astromosaic.photometry.photo_settings import PhotoSettings
from astromosaic.photometry.star_color import StarColor
from astromosaic.storage.project import (
    MosaicProject,
    load_project,
    render_project_composition_photo,
    save_project,
)

if TYPE_CHECKING:
    from astromosaic.ui.project_window import ProjectWindow

WARM = PhotoColor(40, -20)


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


def test_a_color_change_needs_no_new_preview(
    window: ProjectWindow, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    window._set_project(scene_project(tmp_path, raw=True), None)
    window.layer_box.setCurrentIndex(window.layer_box.findText("Composition"))
    _until(lambda: window._inspection_job is None)
    window._start_preview()
    _until(lambda: window.job is None and window.viewport.frame is not None)
    started: list[object] = []
    launch = window._launch_job
    monkeypatch.setattr(window, "_start_preview", lambda: started.append("preview"))

    def launched(job: Any, text: str) -> None:
        started.append(job)
        launch(job, text)

    monkeypatch.setattr(window, "_launch_job", launched)
    panel, viewport = window.preview_settings, window.viewport
    assert not panel.color_controls.isHidden() and not panel.reset_color.isEnabled()
    before, revision = window.project, window._revision
    overview = window._preview_state.photo_overview(window._preview_selection())
    assert overview is not None

    # A drag shows every step, and is one undo step.
    slider = panel.color_fields.sliders["temperature"]
    slider.setSliderDown(True)
    for value in (10, 25, 40):
        slider.setValue(value)
        assert viewport.photo_color == PhotoColor(value, 0) and window.project is before
    window._refresh(0)  # a job that ends now must not move the slider
    assert slider.value() == 40
    slider.setSliderDown(False)
    assert window.project.photo_color == PhotoColor(40, 0)
    assert window.undo_action.text() == "&Undo Change Photo Color"
    panel.color_fields.boxes["tint"].setValue(-20)
    assert window.project.photo_color == viewport.photo_color == WARM
    assert panel.reset_color.isEnabled()

    window.undo_action.trigger()
    window.undo_action.trigger()
    assert window.project is before and viewport.photo_color == NEUTRAL_COLOR
    assert slider.value() == 0 and not window.undo_action.text().endswith("Color")
    window.redo_action.trigger()
    window.redo_action.trigger()
    assert viewport.photo_color == WARM and slider.value() == 40
    assert window._preview_state.photo_overview(window._preview_selection()) is overview
    assert viewport.frame is not None and viewport.held is None
    assert window._revision == revision  # a preview that is being built would stay welcome
    assert not started and window._inspection_job is None

    # The export has the color of the project now, although the preview is older than it.
    window._export_photo_to(tmp_path / "out.tif")
    assert len(started) == 1
    _until(lambda: window.job is None)
    from astromosaic.core.job import JobContext

    tone = viewport.photo_tone()
    render_project_composition_photo(
        window.project, tmp_path / "expected.tif", JobContext(), tone=tone
    )
    assert (tmp_path / "out.tif").read_bytes() == (tmp_path / "expected.tif").read_bytes()
    render_project_composition_photo(before, tmp_path / "plain.tif", JobContext(), tone=tone)
    assert (tmp_path / "out.tif").read_bytes() != (tmp_path / "plain.tif").read_bytes()

    panel.reset_color.click()
    assert window.project == before and viewport.photo_color == NEUTRAL_COLOR
    # Another setting is still a reason for a new preview.
    settings = replace(window.project.photo_settings, auto_color=True)
    window._commit_project(replace(window.project, photo_settings=settings), "Other")
    window._refresh(0)
    assert window._preview_state.photo_overview(window._preview_selection()) is None


def test_the_panel_says_what_auto_color_did(app: Any, tmp_path: Path) -> None:
    from PySide6.QtCore import QSettings

    from astromosaic.ui.preview_settings_panel import PreviewSettingsPanel

    pixels = np.full((8, 12, 3), 0.25, np.float32)
    tile = Tile(Region(0, 0, 12, 8), pixels, np.ones((8, 12), np.bool_))
    photo = normalize_tile(tile, (12, 8), photo=True)
    panel = PreviewSettingsPanel(
        QSettings(str(tmp_path / "workspace.ini"), QSettings.Format.IniFormat)
    )
    saved: list[MosaicProject] = []
    panel.changed.connect(saved.append)
    try:
        panel.set_preview_frame(photo)
        assert not panel.color_controls.isHidden() and panel.auto_color_note.isHidden()
        panel.auto_color.setChecked(True)
        assert saved[-1].photo_settings == PhotoSettings(auto_color=True)
        assert not panel.auto_color_note.isHidden()
        assert panel.auto_color_note.text() == "Measured with the next preview."
        result = StarColor((1.0, 1.5, 1.2), 1234)
        panel.set_preview_frame(replace(photo, star_color=result))
        assert panel.auto_color_note.text() == "From 1,234 stars."
        panel.set_preview_frame(
            replace(photo, star_color=StarColor(reason="Star catalog not found"))
        )
        assert panel.auto_color_note.text() == "Star catalog not found."
        panel.set_preview_frame(normalize_tile(tile, (12, 8)))
        assert panel.color_controls.isHidden()  # a scientific preview
    finally:
        panel.close()
        panel.deleteLater()
        app.processEvents()


def test_new_projects_start_with_auto_color_and_old_ones_keep_theirs(
    window: ProjectWindow, tmp_path: Path
) -> None:
    window._new_project()
    assert window.project.photo_settings == PhotoSettings(auto_color=True)
    assert window.project.photo_color == NEUTRAL_COLOR
    assert window.viewport.display_controls().neutral_shadows
    path = tmp_path / "old.astromosaic"
    save_project(path, MosaicProject())
    assert "photo" not in json.loads(path.read_text("utf-8"))
    assert not load_project(path).photo_settings.auto_color
