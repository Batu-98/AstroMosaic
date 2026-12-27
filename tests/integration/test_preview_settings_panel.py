"""Tests for the PreviewSettingsPanel, Mosaic Settings migration, and debounced refresh."""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from time import monotonic, sleep

import numpy as np
import pytest
from astropy.io import fits
from composition_scene import scene_project

from astromosaic.alignment.ground_offset import GroundOffset
from astromosaic.alignment.solution import AnchorCheck
from astromosaic.core import Region
from astromosaic.geometry import tan_output_wcs
from astromosaic.photometry.photo_settings import PhotoProfile, PhotoSettings
from astromosaic.pipeline.mosaic import RenderSpec
from astromosaic.storage.project import FileReference, Layer, MosaicProject, ProjectPanel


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


def _window(app, tmp_path: Path):  # type: ignore[no-untyped-def]
    from PySide6.QtCore import QSettings

    from astromosaic.ui.project_window import ProjectWindow

    preferences = QSettings(str(tmp_path / "workspace.ini"), QSettings.Format.IniFormat)
    preferences.setValue("view/liveSkyPreview", False)
    window = ProjectWindow(use_gpu=False, preferences=preferences)
    secondary = next((s for s in app.screens() if s != app.primaryScreen()), None)
    if secondary is not None:
        window.move(secondary.availableGeometry().center() - window.rect().center())
    window.show()
    return window


def _close(app, window) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtCore import QEvent

    window._saved = window.project
    window.close()
    # A running job defers the close; deleting the window before it ends aborts the process.
    deadline = monotonic() + 15
    while window.isVisible() and monotonic() < deadline:
        app.processEvents()
        sleep(0.01)
    assert not window.isVisible(), window.status.text()
    window.deleteLater()
    app.processEvents()
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()


def _until(window, condition: Callable[[], bool], seconds: float = 15) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtTest import QTest

    deadline = monotonic() + seconds
    while not condition() and monotonic() < deadline:
        QTest.qWait(1)
        sleep(0.01)
    assert condition(), window.status.text()


def _write_wcs_fits(path: Path) -> Path:
    size = (32, 24)
    header = tan_output_wcs((10.0, 20.0), size, 2.0, 0.0, Region(0, 0, *size)).to_header()
    fits.writeto(path, np.full((size[1], size[0]), 5.0, dtype=np.float32), header)
    return path


def test_projection_change_rebuilds_after_pause(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from PySide6.QtTest import QTest

    from astromosaic.ui.project_window import ProjectWindow

    app = _app(monkeypatch)
    previews: list[int] = []
    monkeypatch.setattr(ProjectWindow, "_start_preview", lambda self: previews.append(1))
    panel = ProjectPanel(FileReference.capture(_write_wcs_fits(tmp_path / "sky.fits")))
    window = _window(app, tmp_path)
    try:
        window._set_project(MosaicProject((panel,), auto_frame_preview=True), None)
        _until(window, lambda: window._inspection_job is None)
        window.navigation.setCurrentRow(1)
        cards = window.preview_settings.projection_cards
        cards._picked("CAR")
        QTest.qWait(50)
        assert previews == []
        QTest.qWait(450)
        assert previews == [1]
        assert window.project.render.projection == "CAR"
        assert window.undo_action.text() == "&Undo Change Projection"
    finally:
        _close(app, window)


def test_fixed_grid_keeps_center_and_scale(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from astromosaic.ui.project_window import ProjectWindow

    app = _app(monkeypatch)
    monkeypatch.setattr(ProjectWindow, "_start_preview", lambda self: None)
    spec = RenderSpec((120.0, -30.0), (4000, 1500), 30.0, 2.5, Region(10, 10, 100, 100))
    panel = ProjectPanel(FileReference.capture(_write_wcs_fits(tmp_path / "sky.fits")))
    window = _window(app, tmp_path)
    try:
        window._set_project(MosaicProject((panel,), render=spec, auto_frame_preview=False), None)
        _until(window, lambda: window._inspection_job is None)
        cards = window.preview_settings.projection_cards
        cards._picked("CAR")
        updated = window.project
        assert not updated.auto_frame_preview
        assert updated.render.projection == "CAR"
        assert updated.render.center == (120.0, -30.0)
        assert updated.render.scale_arcsec == 30.0
        assert updated.render.size == (4000, 1500)
        assert updated.render.crop is None
    finally:
        _close(app, window)


def test_preference_off_turns_auto_frame_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from astromosaic.ui.project_window import ProjectWindow

    app = _app(monkeypatch)
    monkeypatch.setattr(ProjectWindow, "_start_preview", lambda self: None)
    spec = RenderSpec((120.0, -30.0), (4000, 1500), 30.0, 2.5)
    panel = ProjectPanel(FileReference.capture(_write_wcs_fits(tmp_path / "sky.fits")))
    window = _window(app, tmp_path)
    try:
        window._preferences.setValue("preview/projectionKeepsGrid", False)
        window.preview_settings.set_projection_keeps_grid(False)
        window._set_project(MosaicProject((panel,), render=spec, auto_frame_preview=False), None)
        _until(window, lambda: window._inspection_job is None)
        cards = window.preview_settings.projection_cards
        cards._picked("ZEA")
        assert window.project.render.projection == "ZEA"
        assert window.project.auto_frame_preview is True
    finally:
        _close(app, window)


def test_auto_frame_on_keeps_auto_frame(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from astromosaic.ui.project_window import ProjectWindow

    app = _app(monkeypatch)
    monkeypatch.setattr(ProjectWindow, "_start_preview", lambda self: None)
    panel = ProjectPanel(FileReference.capture(_write_wcs_fits(tmp_path / "sky.fits")))
    window = _window(app, tmp_path)
    try:
        window._set_project(MosaicProject((panel,), auto_frame_preview=True), None)
        _until(window, lambda: window._inspection_job is None)
        cards = window.preview_settings.projection_cards
        cards._picked("PANINI")
        assert window.project.render.projection == "PANINI"
        assert window.project.auto_frame_preview is True
        assert window.preview_settings.panini_distance.isVisibleTo(window.preview_settings)
    finally:
        _close(app, window)


def test_light_change_is_undoable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from astromosaic.ui.project_window import ProjectWindow

    app = _app(monkeypatch)
    monkeypatch.setattr(ProjectWindow, "_start_preview", lambda self: None)
    panel = ProjectPanel(FileReference.capture(_write_wcs_fits(tmp_path / "sky.fits")))
    window = _window(app, tmp_path)
    try:
        window._set_project(MosaicProject((panel,)), None)
        _until(window, lambda: window._inspection_job is None)
        exposure = window.preview_settings.photo_exposure
        assert exposure.currentData() == "metadata"
        exposure.setCurrentIndex(exposure.findData("manual"))
        assert window.project.photo_settings.exposure == "manual"
        assert window.undo_action.text() == "&Undo Change Light Settings"
        window.undo_action.trigger()
        assert window.project.photo_settings.exposure == "metadata"
        assert exposure.currentData() == "metadata"
    finally:
        _close(app, window)


def test_ground_section_hidden_in_simple(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app = _app(monkeypatch)
    panel = ProjectPanel(FileReference.capture(_write_wcs_fits(tmp_path / "sky.fits")))
    window = _window(app, tmp_path)
    try:
        window._set_project(MosaicProject((panel,), workflow="simple"), None)
        _until(window, lambda: window._inspection_job is None)
        window.navigation.setCurrentRow(1)
        assert not window.preview_settings.ground_section.isVisible()
        window._set_project(replace(window.project, workflow="sky-ground"), None)
        assert window.preview_settings.ground_section.isVisible()
        assert not window.preview_settings.ground_controls.isEnabled()
    finally:
        _close(app, window)


def test_moved_fields_absent_from_mosaic_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from PySide6.QtWidgets import QWidget

    from astromosaic.ui.project_settings import ProjectSettings

    _app(monkeypatch)
    parent = QWidget()
    dialog = ProjectSettings(MosaicProject(), parent)
    try:
        for attr in (
            "projection",
            "panini_distance",
            "photo_exposure",
            "photo_brightness",
            "photo_vignetting",
            "photo_gradient",
            "ground_layer",
            "ground_angles",
            "ground_ev",
            "reset_ground",
        ):
            assert not hasattr(dialog, attr)
        assert dialog.tabs is not None
        tab_names = [dialog.tabs.tabText(i) for i in range(dialog.tabs.count())]
        assert tab_names == ["Sky Grid", "Photo"]
        assert hasattr(dialog, "projection_keeps_grid")
    finally:
        dialog.deleteLater()
        parent.deleteLater()


def test_mosaic_settings_keeps_moved_values(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from PySide6.QtWidgets import QWidget

    from astromosaic.ui.project_settings import ProjectSettings

    _app(monkeypatch)
    parent = QWidget()
    project = MosaicProject(
        render=RenderSpec(
            (45.0, 12.0), (1000, 800), 5.0, projection="PANINI", panini_distance=0.65
        ),
        photo_settings=PhotoSettings(PhotoProfile("srgb"), "manual", "sky-offset", False, False),
        ground_offset=GroundOffset(1.5, -0.5, 0.25, 0.75),
    )
    dialog = ProjectSettings(project, parent)
    try:
        dialog.scale.setText("6.0")
        updated = dialog.settings()
        assert updated.render.scale_arcsec == 6.0
        assert updated.render.projection == "PANINI"
        assert updated.render.panini_distance == 0.65
        assert updated.photo_settings == project.photo_settings
        assert updated.ground_offset == project.ground_offset
    finally:
        dialog.deleteLater()
        parent.deleteLater()


def test_rapid_changes_start_one_preview(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from PySide6.QtTest import QTest

    from astromosaic.ui.project_window import ProjectWindow

    app = _app(monkeypatch)
    previews: list[int] = []
    monkeypatch.setattr(ProjectWindow, "_start_preview", lambda self: previews.append(1))
    panel = ProjectPanel(FileReference.capture(_write_wcs_fits(tmp_path / "sky.fits")))
    window = _window(app, tmp_path)
    try:
        window._set_project(MosaicProject((panel,), auto_frame_preview=True), None)
        _until(window, lambda: window._inspection_job is None)
        window.navigation.setCurrentRow(1)
        ps = window.preview_settings
        ps.photo_exposure.setCurrentIndex(ps.photo_exposure.findData("manual"))
        QTest.qWait(100)
        ps.photo_brightness.setCurrentIndex(ps.photo_brightness.findData("off"))
        QTest.qWait(100)
        ps.projection_cards._picked("CAR")
        assert previews == []
        QTest.qWait(500)
        assert previews == [1]
    finally:
        _close(app, window)


def test_mosaic_settings_ok_does_not_lock_projection(monkeypatch: pytest.MonkeyPatch) -> None:
    from PySide6.QtWidgets import QWidget

    from astromosaic.ui.project_settings import ProjectSettings

    _app(monkeypatch)
    parent = QWidget()
    saved_grid = RenderSpec((10.0, 20.0), (1000, 800), 2.0, projection="TAN")
    preview_grid = RenderSpec((10.0, 20.0), (1000, 800), 2.0, projection="ZEA")
    project = MosaicProject(render=saved_grid, auto_frame_preview=True)
    dialog = ProjectSettings(project, parent, preview_grid=preview_grid)
    try:
        updated = dialog.settings()
        assert "projection" not in updated.frame_locks
        assert updated.render.projection == "TAN"
    finally:
        dialog.deleteLater()
        parent.deleteLater()


def test_turning_auto_frame_off_saves_the_visible_projection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PySide6.QtWidgets import QWidget

    from astromosaic.ui.project_settings import ProjectSettings

    _app(monkeypatch)
    parent = QWidget()
    saved_grid = RenderSpec((10.0, 20.0), (1000, 800), 2.0, projection="TAN")
    preview_grid = RenderSpec((11.0, 21.0), (4000, 1200), 30.0, projection="ZEA")
    project = MosaicProject(render=saved_grid, auto_frame_preview=True)
    dialog = ProjectSettings(project, parent, preview_grid=preview_grid)
    try:
        dialog.auto_frame.setChecked(False)
        updated = dialog.settings()
        assert not updated.auto_frame_preview
        assert updated.render.projection == "ZEA"
        assert updated.render.size == (4000, 1200)
        assert updated.render.scale_arcsec == 30.0
    finally:
        dialog.deleteLater()
        parent.deleteLater()


def test_tonal_terms_follow_brightness_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    from astromosaic.ui.preview_settings_panel import PreviewSettingsPanel

    _app(monkeypatch)
    panel = PreviewSettingsPanel()
    try:
        panel.set_project(MosaicProject())
        assert panel.photo_brightness.currentData() == "standard"
        assert panel.photo_vignetting.isEnabled()
        assert panel.photo_gradient.isEnabled()

        for mode in ("off", "sky-offset"):
            panel.photo_brightness.setCurrentIndex(panel.photo_brightness.findData(mode))
            assert not panel.photo_vignetting.isEnabled()
            assert not panel.photo_gradient.isEnabled()

        panel.photo_brightness.setCurrentIndex(panel.photo_brightness.findData("standard"))
        assert panel.photo_vignetting.isEnabled()
        assert panel.photo_gradient.isEnabled()
    finally:
        panel.deleteLater()


def test_tonal_term_toggles_write_photo_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    from astromosaic.ui.preview_settings_panel import PreviewSettingsPanel

    _app(monkeypatch)
    panel = PreviewSettingsPanel()
    emitted: list[MosaicProject] = []
    panel.changed.connect(emitted.append)
    try:
        panel.set_project(MosaicProject())
        assert panel.photo_vignetting.isChecked()
        assert panel.photo_gradient.isChecked()

        panel.photo_vignetting.setChecked(False)
        assert len(emitted) == 1
        assert emitted[-1].photo_settings.vignetting is False
        assert emitted[-1].photo_settings.gradient is True

        panel.photo_gradient.setChecked(False)
        assert len(emitted) == 2
        assert emitted[-1].photo_settings.vignetting is False
        assert emitted[-1].photo_settings.gradient is False

        panel.photo_vignetting.setChecked(True)
        assert len(emitted) == 3
        assert emitted[-1].photo_settings.vignetting is True
        assert emitted[-1].photo_settings.gradient is False
    finally:
        panel.deleteLater()


def test_a_projection_change_offers_to_fit_a_fixed_grid(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    size = (300, 90)  # 132 x 65 degrees
    header = tan_output_wcs((10.0, 20.0), size, 3072.0, 0.0, Region(0, 0, *size)).to_header()
    path = tmp_path / "wide.fits"
    fits.writeto(path, np.full((size[1], size[0]), 5.0, dtype=np.float32), header)
    panel = ProjectPanel(FileReference.capture(path))
    render = RenderSpec((0.0, 0.0), (10, 10), 1.0, projection="CAR")
    window = _window(app, tmp_path)
    inspector = window.preview_settings

    def choose(projection: str) -> None:
        inspector.projection_cards._picked(projection)

    def offered() -> bool:
        shown = not inspector.refit_button.isHidden()
        assert shown == (not inspector.refit_note.isHidden())
        return shown

    def built() -> None:
        _until(window, lambda: (
            window.job is None
            and not window._settings_preview_timer.isActive()
            and window._preview_state.current(window._preview_selection()) is not None
        ))

    try:
        project = MosaicProject(
            (panel,), render=render, auto_frame_preview=True, assume_surface_brightness=True
        )
        window._set_project(project, None)
        _until(window, lambda: window._inspection_job is None)
        window.layer_box.setCurrentIndex(window.layer_box.findText("Sky"))
        window.preview_button.click()
        built()
        choose("MER")
        assert not offered(), "Auto Frame fits the grid itself"
        built()
        choose("CAR")
        built()
        window.use_preview_grid_button.click()
        fixed = window.project.render
        assert not window.project.auto_frame_preview

        # Two changes in a row compare with the picture before the first one.
        choose("ZEA")
        choose("STG")
        cut = window.project.render
        assert offered() and "outside the grid" in inspector.refit_note.text()
        built()
        assert offered(), "the offer stays with the finished preview"
        inspector.photo_brightness.setCurrentIndex(
            (inspector.photo_brightness.currentIndex() + 1) % inspector.photo_brightness.count()
        )
        assert offered(), "another setting does not end the offer"
        built()

        inspector.refit_button.click()
        fitted = window.project.render
        assert not offered() and not window.project.auto_frame_preview
        assert (fitted.center, fitted.scale_arcsec, fitted.rotation_deg, fitted.projection) == (
            cut.center, cut.scale_arcsec, cut.rotation_deg, "STG"
        )
        assert fitted.output_region().width > fixed.output_region().width
        assert window.project.frame_locks == project.frame_locks
        crop = fitted.output_region()
        assert f"{crop.width:,} × {crop.height:,} px" in inspector.refit_note.text()
        built()
        frame = window.viewport.frame
        assert frame is not None and frame.output_size == (crop.width, crop.height)
        assert not frame.rgba[0, :, 3].any() and not frame.rgba[:, 0, 3].any(), "a full picture"

        assert window.undo_action.text() == "&Undo Fit Grid Size"
        window._undo()
        assert window.project.render == cut and offered()
        window._redo()
        assert window.project.render == fitted and not offered()
        choose("CAR")
        assert not offered(), "the first projection shows it all"
        window._undo()
        window._undo()
        assert offered()
        inspector.set_project(replace(window.project, workflow="sky-ground"))
        assert not offered(), "another view of the panels"
        inspector.set_project(window.project)
        assert offered()
        window._set_project(MosaicProject((panel,), render=cut, auto_frame_preview=False), None)
        assert not offered(), "another project"
        _until(window, lambda: window._inspection_job is None)
    finally:
        _close(app, window)


def test_what_the_fit_offer_compares(tmp_path: Path) -> None:
    pytest.importorskip("PySide6")
    from astromosaic.display import DisplayFrame
    from astromosaic.ui.preview_state import PreviewOverview, PreviewSelection, RefitOffers

    scene = scene_project(tmp_path)
    assert scene.alignment is not None
    anchor = AnchorCheck(0, "astap-crop", True, 0.5)
    frames = tuple(
        replace(frame, status="anchored", sky_rotation=(0.0, 0.0, 0.0), anchors=(anchor,))
        for frame in scene.alignment.frames
    )
    placed = tuple(replace(panel, status="anchored") for panel in scene.alignment.panels)
    render = RenderSpec((0.0, 0.0), (1501, 601), 360.0, projection="CAR")
    fixed = replace(
        scene, render=render, auto_frame_preview=False,
        alignment=replace(scene.alignment, frames=frames, panels=placed),
    )

    def offered(
        project: MosaicProject, layer: Layer = "composition", *, after: MosaicProject | None = None,
        auto_frame: bool = False,
    ) -> bool:
        offers = RefitOffers()
        frame = DisplayFrame((1501, 601), np.ones((60, 150, 4), np.float32), True)
        selection = PreviewSelection(project, layer, None)
        offers.picture(PreviewOverview(selection, frame, render, False, False, None, 0))
        later = after or project
        changed = replace(
            later, render=replace(render, projection="STG"), auto_frame_preview=auto_frame
        )
        return offers.changed(later, changed) is not None

    assert offered(fixed)
    assert not offered(fixed, "sky"), "a fit to the sky alone would cut the ground"
    assert offered(replace(fixed, ground_solution=None), "sky")
    assert not offered(fixed, "ground"), "a fit to the ground alone would cut the sky"
    assert not offered(fixed, auto_frame=True)
    assert not offered(fixed, after=replace(fixed, panels=fixed.panels[:2]))
    assert not offered(fixed, after=replace(fixed, render=replace(render, center=(5.0, 0.0))))
    # Without a place on the sky, every render fits the grid by itself.
    loose = replace(fixed, alignment=scene.alignment)
    assert not offered(loose)
    # Except with a shift, which belongs to the size of its grid.
    # The frame of the color panels decides, also when more H-alpha panels lie in another one.
    apart = replace(
        scene.alignment,
        frames=(frames[0], replace(scene.alignment.frames[0], reference=1)),
        panels=(placed[0], *(replace(p, frame=1) for p in scene.alignment.panels[1:])),
    )
    marked = (fixed.panels[0], *(panel.with_halpha(True) for panel in fixed.panels[1:]))
    assert offered(
        replace(fixed, panels=marked, alignment=apart, ground_solution=None), "sky"
    )
    render = replace(render, shift=(20.0, 0.0))
    assert offered(replace(loose, render=render))


def test_the_panel_suggests_a_projection(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _app(monkeypatch)
    from astromosaic.pipeline.framing import SkyField
    from astromosaic.ui.preview_settings_panel import PreviewSettingsPanel

    panel = PreviewSettingsPanel()
    changes: list[MosaicProject] = []
    panel.changed.connect(changes.append)
    fixed = MosaicProject(
        render=RenderSpec((0.0, 0.0), (400, 200), 720.0, crop=Region(10, 10, 100, 100)),
        auto_frame_preview=False,
    )
    try:
        panel.set_project(fixed)
        assert panel.field_note.isHidden(), "nothing is known before a preview"
        panel.set_field(SkyField(234.0, 62.0, 100.0, True, False))
        text = panel.field_note.text()
        assert "234° × 62°" in text and "Suggested: Panorama (MER)." in text
        assert "Natural cannot show" in text
        panel.projection_cards._picked("TAN")
        assert not changes, "the chosen card again must not drop the crop"
        panel.projection_cards._picked("PANINI")
        assert "beyond the middle 218°" in panel.field_note.text()
        panel.projection_cards._picked("MER")
        assert panel.field_note.text().endswith("Panorama (MER) suits it.")
        assert [change.render.projection for change in changes] == ["PANINI", "MER"]
        panel.set_field(SkyField(360.0, 96.0, 97.0, True, True))
        assert "Suggested: Dome (ZEA)." in panel.field_note.text()
        added = ProjectPanel(FileReference.capture(_write_wcs_fits(tmp_path / "sky.fits")))
        panel.set_project(replace(changes[-1], panels=(added,)))
        assert panel.field_note.isHidden(), "other panels"
    finally:
        panel.deleteLater()


def test_a_preview_measures_the_field(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app = _app(monkeypatch)
    panel = ProjectPanel(FileReference.capture(_write_wcs_fits(tmp_path / "sky.fits")))
    window = _window(app, tmp_path)
    inspector = window.preview_settings
    try:
        window._set_project(MosaicProject((panel,), assume_surface_brightness=True), None)
        _until(window, lambda: window._inspection_job is None)
        window.layer_box.setCurrentIndex(window.layer_box.findText("Sky"))
        window.preview_button.click()
        _until(window, lambda: window.job is None and not inspector.field_note.isHidden())
        assert inspector.field_note.text().endswith("Natural (TAN) suits it.")
        window._set_project(MosaicProject(), None)
        assert inspector.field_note.isHidden()
    finally:
        _close(app, window)
