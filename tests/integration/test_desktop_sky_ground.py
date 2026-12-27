"""Desktop Sky + Ground mode: panel roles, mask states and the mode banner (S1)."""

import os
from collections.abc import Callable
from pathlib import Path
from time import monotonic, sleep
from typing import Any

import numpy as np
import pytest
import tifffile
from scipy.ndimage import gaussian_filter

from astromosaic.core.masks import ForegroundSuggestion, SourceMask
from astromosaic.storage.project import FileReference, MosaicProject, ProjectPanel

_WIDTH, _HEIGHT = 384, 250


def _write_scene(path: Path, *, ground: bool, seed: int = 21) -> Path:
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:_HEIGHT, 0:_WIDTH]
    sky = 1000 + rng.normal(0, 25, (_HEIGHT, _WIDTH))
    stars = rng.random((_HEIGHT, _WIDTH)) < 0.01
    sky[stars] += rng.uniform(200, 3000, int(stars.sum()))
    if ground:
        below = y > 150 + 10 * np.sin(x / 25)
        sky[below] = 150 + gaussian_filter(rng.normal(0, 8, (_HEIGHT, _WIDTH)), 0.5)[below]
    pixels = np.repeat((sky / 4000)[..., None], 3, axis=2).astype(np.float32)
    tifffile.imwrite(path, pixels, photometric="rgb")
    return path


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
    secondary = next((s for s in app.screens() if s != app.primaryScreen()), None)
    if secondary is not None:
        window.move(secondary.availableGeometry().center() - window.rect().center())
    window.show()
    return window


def _until(window, condition: Callable[[], bool], seconds: float = 15) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtTest import QTest

    deadline = monotonic() + seconds
    while not condition() and monotonic() < deadline:
        QTest.qWait(1)
        sleep(0.012)  # qWait holds the GIL; job threads run meanwhile
    assert condition(), window.status.text()


def test_role_column_shows_label_and_color(app, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor

    from astromosaic.ui.panel_table import PanelTable, panel_row
    from astromosaic.ui.role_colors import ROLE_COLORS

    source = _write_scene(tmp_path / "a.tiff", ground=False)
    panel = ProjectPanel(FileReference.capture(source)).with_role("ground")
    table = PanelTable()
    table.properties.refresh([panel_row(panel, None, None, None)])
    cell = table.cell(0, "Role")
    assert cell.data() == "Ground (manual)"
    assert cell.data(Qt.ItemDataRole.DecorationRole) == QColor(ROLE_COLORS["ground"])


def test_sky_mask_column_shows_review_state(app, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    from dataclasses import replace

    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor

    from astromosaic.ui.panel_table import PanelTable, panel_row
    from astromosaic.ui.role_colors import REVIEW_COLOR

    source = _write_scene(tmp_path / "a.tiff", ground=True)
    mask = SourceMask((_WIDTH, _HEIGHT), bytes([1]) * (_WIDTH * _HEIGHT))
    panel = replace(
        ProjectPanel(FileReference.capture(source)).with_role("sky-ground"),
        source_mask=mask,
        mask_state="review",
    )
    table = PanelTable()
    table.properties.refresh([panel_row(panel, None, None, None)])
    cell = table.cell(0, "Sky mask")
    assert cell.data() == "Review"
    assert cell.data(Qt.ItemDataRole.DecorationRole) == QColor(REVIEW_COLOR)


def test_new_project_takes_the_detected_mode(app, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    window = _window(app, tmp_path)
    try:
        window._add_paths((_write_scene(tmp_path / "mixed.tiff", ground=True),))
        _until(
            window, lambda: window.job is None and window.project.panels[0].mask_status is not None
        )
        assert window.project.workflow == "sky-ground"
        assert window.project.panels[0].role == "sky-ground"
        assert window.project.panels[0].mask_status in ("auto", "review")
        assert window.mode_box.currentText() == "Sky + Ground"
        window.undo_action.trigger()  # the automatic masks
        assert window.project.panels[0].source_mask is None
        window.undo_action.trigger()  # the add, with the detected mode
        assert window.project.panels == () and window.project.workflow == "simple"
    finally:
        window._saved = window.project
        window.close()


def test_banner_offers_the_mode_for_an_existing_simple_project(app, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    window = _window(app, tmp_path)
    try:
        sky = ProjectPanel(FileReference.capture(_write_scene(tmp_path / "s.tiff", ground=False)))
        window._set_project(MosaicProject((sky,)), None)
        window._add_paths((_write_scene(tmp_path / "mixed.tiff", ground=True),))
        _until(window, lambda: window.job is None and window.project.panels[1].role == "sky-ground")
        assert window.project.workflow == "simple"
        assert window.mode_banner.isVisible()
        assert "Ground found in 1 panel" in window.mode_banner_text.text()
        window.mode_banner_use.click()
        _until(
            window, lambda: window.job is None and window.project.panels[1].mask_status != "missing"
        )
        assert window.project.workflow == "sky-ground"
        assert window.project.panels[1].mask_status in ("auto", "review")
        assert not window.mode_banner.isVisible()
    finally:
        window._saved = window.project
        window.close()


def test_set_role_from_the_context_menu_is_one_undo_step(app, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    window = _window(app, tmp_path)
    try:
        sky = ProjectPanel(FileReference.capture(_write_scene(tmp_path / "s.tiff", ground=False)))
        window._set_project(MosaicProject((sky,)), None)
        window.panels.setCurrentIndex(window.panels.cell(0, "Panel"))
        window.role_actions["ground"].trigger()
        assert window.project.panels[0].role == "ground"
        assert window.undo_action.text() == "&Undo Set Panel Role"
        assert window.panels.cell(0, "Role").data() == "Ground (manual)"
        window.undo_action.trigger()
        assert window.project.panels[0].role == "sky"
    finally:
        window._saved = window.project
        window.close()


def test_preview_outlines_follow_the_role_colors_in_sky_ground_mode(app, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    from dataclasses import replace

    from PySide6.QtGui import QColor

    from astromosaic.ui.role_colors import ROLE_COLORS

    window = _window(app, tmp_path)
    try:
        ground = ProjectPanel(
            FileReference.capture(_write_scene(tmp_path / "g.tiff", ground=True))
        ).with_role("ground")
        window._set_project(MosaicProject((ground,)), None)
        path = ground.source.path
        default = window.viewport.outline_color(path)
        assert default != QColor(ROLE_COLORS["ground"])
        window._set_project(replace(window.project, workflow="sky-ground"), None)
        assert window.viewport.outline_color(path) == QColor(ROLE_COLORS["ground"])
    finally:
        window._saved = window.project
        window.close()


def _with_mask_editor(window, trigger: Callable[[], None], edit: Callable[[object], None]) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtCore import QTimer

    from astromosaic.ui.mask_editor import MaskEditorView

    timer = QTimer()
    completed: list[Exception | None] = []

    def interact() -> None:
        editor = window.active_mask_editor
        if isinstance(editor, MaskEditorView):
            timer.stop()
            try:
                edit(editor)
            except Exception as error:
                completed.append(error)
                editor.reject()
            else:
                completed.append(None)

    timer.timeout.connect(interact)
    timer.start(10)
    try:
        trigger()
        _until(
            window,
            lambda: bool(completed) and window.job is None and window.active_mask_editor is None,
        )
        if completed[0] is not None:
            raise completed[0]
    finally:
        timer.stop()


def _mixed_project_with_auto_mask(app, tmp_path: Path):  # type: ignore[no-untyped-def]
    window = _window(app, tmp_path)
    window._add_paths((_write_scene(tmp_path / "mixed.tiff", ground=True),))
    _until(window, lambda: window.job is None and window.project.panels[0].mask_status is not None)
    assert window.project.panels[0].mask_status in ("auto", "review")
    return window


def test_mask_cell_shows_the_preview_and_opens_the_editor(app, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage
    from PySide6.QtTest import QTest

    window = _mixed_project_with_auto_mask(app, tmp_path)
    try:
        cell = window.panels.cell(0, "Mask")
        image = cell.data(Qt.ItemDataRole.DecorationRole)
        assert isinstance(image, QImage)
        assert (image.width(), image.height()) == (96, 64)
        assert window.panels.rowHeight(0) >= 64
        opened: list[str] = []

        def close(dialog) -> None:  # type: ignore[no-untyped-def]
            opened.append(dialog.title_text)
            dialog.reject()

        def double_click() -> None:
            window.panels.scrollTo(cell)
            center = window.panels.visualRect(cell).center()
            # A real double-click presses first; the view only reports a pressed cell.
            QTest.mouseClick(window.panels.viewport(), Qt.MouseButton.LeftButton, pos=center)
            QTest.mouseDClick(window.panels.viewport(), Qt.MouseButton.LeftButton, pos=center)

        _with_mask_editor(window, double_click, close)
        assert opened == ["Sky mask — mixed.tiff"]
    finally:
        window._saved = window.project
        window.close()


def test_mask_cell_tints_a_whole_sky_panel_blue_and_a_ground_panel_green(
    app: Any, tmp_path: Path
) -> None:
    from PySide6.QtCore import Qt

    def center_color(window) -> tuple[int, int, int]:  # type: ignore[no-untyped-def]
        image = window.panels.cell(0, "Mask").data(Qt.ItemDataRole.DecorationRole)
        color = image.pixelColor(image.width() // 2, image.height() // 4)
        return color.red(), color.green(), color.blue()

    window = _mixed_project_with_auto_mask(app, tmp_path)
    try:
        window.panels.setCurrentIndex(window.panels.cell(0, "Panel"))
        window._set_role("sky")
        assert window.project.panels[0].source_mask is None
        red, green, blue = center_color(window)
        assert blue > red + 10 and blue > green
        window._set_role("ground")
        red, green, blue = center_color(window)
        assert green > red + 10 and green > blue
    finally:
        window._saved = window.project
        window.close()


def test_applying_an_edit_marks_the_mask_edited(app, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    window = _mixed_project_with_auto_mask(app, tmp_path)
    try:
        before = window.project.panels[0]
        preview = window.panels.cell(0, "Mask").data(1)

        def grow_and_apply(dialog) -> None:  # type: ignore[no-untyped-def]
            dialog.grow_sky_button.click()
            assert dialog.canvas.history.undo_label == "Grow Sky"
            dialog.apply_button.click()

        window.panels.setCurrentIndex(window.panels.cell(0, "Panel"))
        _with_mask_editor(window, window.mask_action.trigger, grow_and_apply)
        after = window.project.panels[0]
        assert after.mask_status == "edited"
        assert after.source_mask is not None and after.source_mask != before.source_mask
        assert window.panels.cell(0, "Mask").data(1) != preview
        window.undo_action.trigger()
        assert window.project.panels[0] == before
    finally:
        window._saved = window.project
        window.close()


def test_accepting_an_unchanged_auto_mask_marks_it_edited(app, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    window = _mixed_project_with_auto_mask(app, tmp_path)
    try:
        window.panels.setCurrentIndex(window.panels.cell(0, "Panel"))
        _with_mask_editor(window, window.mask_action.trigger, lambda d: d.apply_button.click())  # type: ignore[attr-defined]
        assert window.project.panels[0].mask_status == "edited"
    finally:
        window._saved = window.project
        window.close()


def test_mode_switch_names_manual_sky_panels_and_automatic_role_estimates_them(
    app: Any, tmp_path: Path
) -> None:
    window = _window(app, tmp_path)
    try:
        mixed = ProjectPanel(
            FileReference.capture(_write_scene(tmp_path / "mixed.tiff", ground=True))
        ).with_role("sky")  # as `project create` saves panels
        window._set_project(MosaicProject((mixed,)), None)
        window.mode_box.setCurrentIndex(window.mode_box.findText("Sky + Ground"))
        assert window.project.workflow == "sky-ground"
        assert "set to Sky by hand" in window.status.text()
        window.panels.setCurrentIndex(window.panels.cell(0, "Panel"))
        window.automatic_role_action.trigger()
        assert window.undo_action.text() == "&Undo Set Panel Role"
        _until(
            window, lambda: window.job is None and window.project.panels[0].mask_status is not None
        )
        assert window.project.panels[0].role == "sky-ground"
        assert window.project.panels[0].mask_status in ("auto", "review")
    finally:
        window._saved = window.project
        window.close()


def test_reopened_project_shows_mask_thumbnails(app, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    from dataclasses import replace

    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage

    window = _mixed_project_with_auto_mask(app, tmp_path)
    project = window.project
    window._saved = project
    window.close()
    reopened = _window(app, tmp_path)
    try:
        reopened._set_project(replace(project), None)

        def thumbnail() -> object:
            return reopened.panels.cell(0, "Mask").data(Qt.ItemDataRole.DecorationRole)

        _until(reopened, lambda: isinstance(thumbnail(), QImage))
    finally:
        reopened._saved = reopened.project
        reopened.close()


def test_editor_auto_mask_has_only_sky_and_ground(app, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    from astromosaic.core.masks import FOREGROUND, SKY

    window = _mixed_project_with_auto_mask(app, tmp_path)
    try:
        seen: list[set[int]] = []

        def inspect(dialog) -> None:  # type: ignore[no-untyped-def]
            seen.append({int(value) for value in np.unique(dialog.canvas.grid)})
            dialog.reject()

        window.panels.setCurrentIndex(window.panels.cell(0, "Panel"))
        _with_mask_editor(window, window.propose_mask.trigger, inspect)
        assert seen == [{SKY, FOREGROUND}]
    finally:
        window._saved = window.project
        window.close()


def _ground_cells(window) -> list[object]:  # type: ignore[no-untyped-def]
    table = window.panels
    return [
        table.properties.data(table.cell(r, "Ground")) for r in range(len(window.project.panels))
    ]


def _three_panel_project(tmp_path: Path) -> MosaicProject:
    panels = tuple(
        ProjectPanel(
            FileReference.capture(_write_scene(tmp_path / f"p{i}.tiff", ground=True, seed=i))
        )
        for i in range(3)
    )
    return MosaicProject(
        (
            panels[0].with_role("sky"),
            panels[1].with_role("sky-ground"),
            panels[2].with_role("ground"),
        ),
        workflow="sky-ground",
    )


def test_panel_table_shows_ground_states(app, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    from dataclasses import replace

    from astromosaic.alignment.ground_solution import GroundPlacement, GroundSolution

    window = _window(app, tmp_path)
    try:
        project = _three_panel_project(tmp_path)
        window._set_project(project, None)
        assert _ground_cells(window) == ["—", "—", "—"]  # nothing before a ground run
        solution = GroundSolution(
            project.ground_sources_key(),
            (
                GroundPlacement("unplaced", reason="sky panel"),
                GroundPlacement("placed", 0, (0.0, 0.1, 0.0), 30),
                GroundPlacement("unplaced", reason="no overlap"),
            ),
            (),
            None,
            "0.0.0",
        )
        window._set_project(replace(project, ground_solution=solution), None)
        assert _ground_cells(window) == ["—", "Ground placed", "Ground unplaced"]
        # Editing the mask of a ground panel makes the solution stale; there is no silent re-run.
        edited = SourceMask((_WIDTH, _HEIGHT), bytes([2]) * (_WIDTH * _HEIGHT))
        panels = list(window.project.panels)
        panels[1] = replace(panels[1], source_mask=edited, mask_state="edited")
        window._set_project(replace(window.project, panels=tuple(panels)), None)
        assert window.project.current_ground_solution() is None
        assert _ground_cells(window) == ["—", "Ground stale", "Ground stale"]
        assert window.job is None
        tip = window.panels.properties.data(window.panels.cell(1, "Ground"), 3)  # ToolTipRole
        assert "Align" in tip
    finally:
        window._saved = window.project
        window.close()


def test_align_runs_the_ground_stage_in_sky_ground_mode(  # type: ignore[no-untyped-def]
    app, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from dataclasses import replace

    from astromosaic.alignment.ground_solution import GroundPlacement, GroundSolution
    from astromosaic.alignment.solution import AlignmentSolution, PanelPlacement
    from astromosaic.pipeline.alignment import AlignResult
    from astromosaic.pipeline.ground_align import GroundAlignResult
    from astromosaic.ui import mosaic_job
    from astromosaic.ui.project_window import ProjectWindow

    stages: list[str] = []

    def fake_sky(project, options, budget, context):  # type: ignore[no-untyped-def]
        stages.append("sky")
        placements = tuple(PanelPlacement("unplaced") for _ in project.panels)
        solution = AlignmentSolution(project.alignment_sources_key(), (), placements, "0.0.0")
        return AlignResult(None, solution, {})  # type: ignore[arg-type]

    def fake_ground(project, budget, context):  # type: ignore[no-untyped-def]
        stages.append("ground")
        assert project.current_alignment() is not None  # the fresh sky solution
        placements = (
            GroundPlacement("unplaced", reason="sky panel"),
            GroundPlacement("placed", 0, (0.0, 0.1, 0.0), 30),
            GroundPlacement("unplaced", reason="no overlap"),
        )
        solution = GroundSolution(project.ground_sources_key(), placements, (), None, "0.0.0")
        return GroundAlignResult(solution, {})

    monkeypatch.setattr(mosaic_job, "align_project", fake_sky)
    monkeypatch.setattr(mosaic_job, "align_ground", fake_ground)
    preview_calls: list[int] = []
    monkeypatch.setattr(ProjectWindow, "_start_preview", lambda self: preview_calls.append(1))
    window = _window(app, tmp_path)
    try:
        project = _three_panel_project(tmp_path)
        window._set_project(project, None)
        _until(window, lambda: window.job is None and window._inspection_job is None)
        window.align_button.click()
        _until(window, lambda: window.job is None and bool(stages))
        assert preview_calls == [1]
        assert stages == ["sky", "ground"]
        assert window.project.current_ground_solution() is not None
        assert _ground_cells(window) == ["—", "Ground placed", "Ground unplaced"]
        assert "Ground: placed 1 of 2" in window.status.text()

        # A Simple project does not run the ground stage.
        stages.clear()
        window._set_project(replace(project, workflow="simple", ground_solution=None), None)
        _until(window, lambda: window.job is None and window._inspection_job is None)
        window.align_button.click()
        _until(window, lambda: window.job is None and bool(stages))
        assert stages == ["sky"]
    finally:
        window._saved = window.project
        window.close()


def _patched_stages(monkeypatch: pytest.MonkeyPatch, sky_for: Any, ground: Any = None) -> list[str]:
    from astromosaic.pipeline.alignment import AlignResult
    from astromosaic.ui import mosaic_job

    stages: list[str] = []

    def fake_sky(project, options, budget, context):  # type: ignore[no-untyped-def]
        stages.append("sky")
        return AlignResult(None, sky_for(project), {})  # type: ignore[arg-type]

    monkeypatch.setattr(mosaic_job, "align_project", fake_sky)
    if ground is not None:

        def fake_ground(project, budget, context):  # type: ignore[no-untyped-def]
            stages.append("ground")
            return ground(project, budget, context)

        monkeypatch.setattr(mosaic_job, "align_ground", fake_ground)
    return stages


def _unplaced_sky(project):  # type: ignore[no-untyped-def]
    from astromosaic.alignment.solution import AlignmentSolution, PanelPlacement

    placements = tuple(PanelPlacement("unplaced") for _ in project.panels)
    return AlignmentSolution(project.alignment_sources_key(), (), placements, "0.0.0")


def _with_stored_ground(project: MosaicProject) -> MosaicProject:
    from dataclasses import replace

    from astromosaic.alignment.ground_solution import GroundPlacement, GroundSolution

    placements = (
        GroundPlacement("unplaced", reason="sky panel"),
        GroundPlacement("placed", 0, (0.0, 0.1, 0.0), 30),
        GroundPlacement("unplaced", reason="no overlap"),
    )
    solution = GroundSolution(project.ground_sources_key(), placements, (), None, "0.0.0")
    return replace(project, ground_solution=solution)


@pytest.mark.parametrize("error", [ValueError("No panel has a ground label."), OSError("gone")])
def test_failed_ground_stage_keeps_the_sky_result_and_drops_the_older_ground_solution(  # type: ignore[no-untyped-def]
    app, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    def failing(project, budget, context):  # type: ignore[no-untyped-def]
        raise error

    stages = _patched_stages(monkeypatch, _unplaced_sky, failing)
    window = _window(app, tmp_path)
    try:
        project = _with_stored_ground(_three_panel_project(tmp_path))
        window._set_project(project, None)
        _until(window, lambda: window.job is None and window._inspection_job is None)
        window.align_button.click()
        _until(window, lambda: window.job is None and bool(stages))
        assert stages == ["sky", "ground"]
        assert window.project.current_alignment() is not None
        assert window.project.ground_solution is None
        assert _ground_cells(window) == ["—", "—", "—"]
        assert f"Ground not aligned: {error}" in window.status.text()
    finally:
        window._saved = window.project
        window.close()


def test_sky_stage_without_a_solution_skips_the_ground_stage(  # type: ignore[no-untyped-def]
    app, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def never(project, budget, context):  # type: ignore[no-untyped-def]
        raise AssertionError("the ground stage must not run")

    stages = _patched_stages(monkeypatch, lambda project: None, never)
    window = _window(app, tmp_path)
    try:
        project = _with_stored_ground(_three_panel_project(tmp_path))
        window._set_project(project, None)
        _until(window, lambda: window.job is None and window._inspection_job is None)
        window.align_button.click()
        _until(window, lambda: window.job is None and bool(stages))
        assert stages == ["sky"]
        assert window.project.ground_solution == project.ground_solution
        assert "Could not align" in window.status.text()
    finally:
        window._saved = window.project
        window.close()


def test_align_runs_the_real_ground_stage(  # type: ignore[no-untyped-def]
    app, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("cv2")
    from dataclasses import replace

    from test_ground_align import _project as synthetic_ground_project

    aligned, _ = synthetic_ground_project(tmp_path)
    sky = aligned.alignment
    stages = _patched_stages(monkeypatch, lambda project: sky)
    window = _window(app, tmp_path)
    try:
        window._set_project(replace(aligned, alignment=None), None)
        _until(window, lambda: window.job is None and window._inspection_job is None)
        window.align_button.click()
        _until(window, lambda: window.job is None and bool(stages))
        solution = window.project.current_ground_solution()
        assert solution is not None
        assert [p.status for p in solution.panels] == ["unplaced", "placed", "placed", "placed"]
        assert _ground_cells(window) == ["—", "Ground placed", "Ground placed", "Ground placed"]
    finally:
        window._saved = window.project
        window.close()


def test_export_dialog_alpha_option_only_for_composition(app, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    from composition_scene import scene_project

    from astromosaic.core.job import JobContext
    from astromosaic.ui.export_review import ExportRequest, ExportReview

    project = scene_project(tmp_path)
    composition = ExportRequest(project, "composition", None).review(JobContext())
    sky = ExportRequest(project, "sky", None).review(JobContext())
    assert composition.alpha and not sky.alpha
    with_option = ExportReview(composition, None)
    without = ExportReview(sky, None)
    try:
        assert with_option.alpha_box is not None and not with_option.write_alpha
        with_option.alpha_box.setChecked(True)
        assert with_option.write_alpha
        assert without.alpha_box is None and not without.write_alpha
    finally:
        with_option.deleteLater()
        without.deleteLater()


def test_mosaic_job_writes_the_alpha_beside_the_composition(tmp_path: Path) -> None:
    from composition_scene import scene_project

    from astromosaic.core.job import JobContext
    from astromosaic.ui.mosaic_job import MosaicJob

    output, alpha = tmp_path / "c.tif", tmp_path / "c-alpha.tif"
    job = MosaicJob(
        scene_project(tmp_path),
        output,
        None,  # type: ignore[arg-type]
        "composition",
        alpha_destination=alpha,
    )
    job.perform(JobContext())
    assert output.exists() and alpha.exists()


def test_mosaic_job_writes_8bit_png_photo(tmp_path: Path) -> None:
    import struct
    from dataclasses import replace

    from composition_scene import scene_project

    from astromosaic.core.job import JobContext
    from astromosaic.io.output_format import PhotoOptions
    from astromosaic.photometry.photo_settings import PhotoProfile, PhotoSettings
    from astromosaic.ui.mosaic_job import MosaicJob

    project = scene_project(tmp_path, photo=True)
    project = replace(project, photo_settings=PhotoSettings(PhotoProfile("srgb")))
    output = tmp_path / "c.png"
    job = MosaicJob(
        project,
        output,
        None,  # type: ignore[arg-type]
        "composition",
        photo_grid=project.render,
        photo_options=PhotoOptions(bit_depth=8),
    )
    job.perform(JobContext())
    assert output.exists()
    data = output.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    _width, _height, bit_depth, _color_type = struct.unpack(">IIBB", data[16:26])
    assert bit_depth == 8


def test_layers_fields_hold_the_saved_offset(app, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    from dataclasses import replace

    from composition_scene import scene_project

    from astromosaic.alignment.ground_offset import GroundOffset
    from astromosaic.ui.preview_settings_panel import PreviewSettingsPanel

    offset = GroundOffset(yaw=1.5, pitch=-2.0, roll=0.25, ev=0.5)
    panel = PreviewSettingsPanel()
    emitted: list[object] = []
    panel.changed.connect(emitted.append)
    project = replace(scene_project(tmp_path), ground_offset=offset)
    panel.set_project(project)
    try:
        assert panel.ground_controls.isEnabled()
        assert [box.value() for box in panel.ground_angles.values()] == [1.5, -2.0, 0.25]
        assert panel.ground_ev.value() == 0.5
        assert panel.ground_fields.offset(offset) == offset
        panel.ground_angles["yaw"].setValue(-3.25)
        assert emitted[-1].ground_offset == replace(offset, yaw=-3.25)  # type: ignore[attr-defined]
    finally:
        panel.deleteLater()


def test_untouched_layers_fields_keep_the_exact_saved_offset(app, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    """A dragged offset finer than the fields, or an EV beyond them, survives an edit."""
    from dataclasses import replace

    from composition_scene import scene_project

    from astromosaic.alignment.ground_offset import GroundOffset
    from astromosaic.ui.preview_settings_panel import PreviewSettingsPanel

    offset = GroundOffset(yaw=1.2345678, pitch=-0.004321, roll=179.996, ev=9.0)
    panel = PreviewSettingsPanel()
    emitted: list[object] = []
    panel.changed.connect(emitted.append)
    panel.set_project(replace(scene_project(tmp_path), ground_offset=offset))
    try:
        assert panel.ground_fields.offset(offset) == offset
        panel.ground_angles["pitch"].setValue(1.25)
        assert emitted[-1].ground_offset == replace(offset, pitch=1.25)  # type: ignore[attr-defined]
    finally:
        panel.deleteLater()


def test_reset_to_automatic_zeroes_the_fields(app, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    from dataclasses import replace

    from composition_scene import scene_project

    from astromosaic.alignment.ground_offset import GroundOffset
    from astromosaic.ui.preview_settings_panel import PreviewSettingsPanel

    project = replace(scene_project(tmp_path), ground_offset=GroundOffset(2.0, 1.0, -1.0, 1.0))
    panel = PreviewSettingsPanel()
    emitted: list[object] = []
    panel.changed.connect(emitted.append)
    panel.set_project(project)
    try:
        panel.reset_ground.click()
        assert panel.ground_fields.offset(GroundOffset()) == GroundOffset()
        assert emitted[-1].ground_offset.is_zero  # type: ignore[attr-defined]
    finally:
        panel.deleteLater()


def test_layers_group_disabled_without_a_ground_solution(app, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    from dataclasses import replace

    from composition_scene import scene_project

    from astromosaic.ui.preview_settings_panel import PreviewSettingsPanel

    project = scene_project(tmp_path)
    panel = PreviewSettingsPanel()
    try:
        for edited in (
            replace(project, ground_solution=None),
            replace(project, workflow="simple", ground_solution=None),
        ):
            panel.set_project(edited)
            assert not panel.ground_controls.isEnabled()
            assert panel.ground_fields.offset(edited.ground_offset) == edited.ground_offset
    finally:
        panel.deleteLater()


def test_typing_an_offset_creates_one_history_step_and_requests_a_preview(  # type: ignore[no-untyped-def]
    app, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from composition_scene import scene_project

    from astromosaic.alignment.ground_offset import GroundOffset

    window = _window(app, tmp_path)
    try:
        window._set_project(scene_project(tmp_path), None)
        window.layer_box.setCurrentIndex(window.layer_box.findText("Composition"))
        before = window.project
        steps = window._history.steps
        previews: list[int] = []
        monkeypatch.setattr(window, "_start_preview", lambda: previews.append(1))
        window.preview_settings.ground_angles["pitch"].setValue(1.25)
        assert window.project.ground_offset == GroundOffset(pitch=1.25)
        assert window._history.steps == steps + 1
        assert window.undo_action.text() == "&Undo Adjust ground layer"
        _until(window, lambda: bool(previews))
        assert previews == [1]
        window.undo_action.trigger()
        assert window.project == before
    finally:
        window._saved = window.project
        window.close()


def test_ground_drag_release_commits_one_history_step(  # type: ignore[no-untyped-def]
    app, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from composition_scene import scene_project

    from astromosaic.alignment.ground_offset import GroundOffset

    window = _window(app, tmp_path)
    try:
        window._set_project(scene_project(tmp_path), None)
        window.layer_box.setCurrentIndex(window.layer_box.findText("Composition"))
        before = window.project
        steps = window._history.steps
        previews: list[int] = []
        monkeypatch.setattr(window, "_start_preview", lambda: previews.append(1))
        dragged = GroundOffset(yaw=1.5, pitch=-0.5)
        window.viewport.ground_dragged.emit(dragged)
        assert window.project.ground_offset == dragged
        assert window.project.render == before.render
        assert window._history.steps == steps + 1
        assert window.undo_action.text() == "&Undo Adjust ground layer"
        assert previews
        window.undo_action.trigger()
        assert window.project == before
        assert window.viewport._ground_offset == before.ground_offset
    finally:
        window._saved = window.project
        window.close()


def test_drag_target_switch_needs_a_layered_gpu_scene(app, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    from composition_scene import scene_project

    window = _window(app, tmp_path)
    try:
        window._set_project(scene_project(tmp_path), None)
        window.layer_box.setCurrentIndex(window.layer_box.findText("Composition"))
        bar = window.layer_view_bar
        # The CPU preview of these tests has no layered GPU scene: a drag moves the panorama.
        assert bar.drag_target == "panorama"
        assert not bar._target_buttons["ground"].isEnabled()
        bar.select_drag_target("ground")
        bar.set_ground_drag_available(False)
        assert bar.drag_target == "panorama" and window.viewport.drag_target == "panorama"
    finally:
        window._saved = window.project
        window.close()


def test_existing_alpha_file_is_refused_before_the_export_starts(  # type: ignore[no-untyped-def]
    app, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    from composition_scene import scene_project

    from astromosaic.core.job import JobContext
    from astromosaic.ui.export_review import ExportReview

    window = _window(app, tmp_path)
    try:
        window._set_project(scene_project(tmp_path), None)
        window.layer_box.setCurrentIndex(window.layer_box.findText("Composition"))
        request = window._export_request(photo=False)
        assert request is not None
        description = request.review(JobContext())
        assert description.alpha
        taken = tmp_path / "c-alpha.tif"
        taken.write_bytes(b"kept")
        errors: list[str] = []

        def confirm(dialog: ExportReview) -> int:
            assert dialog.alpha_box is not None
            dialog.alpha_box.setChecked(True)
            dialog.destination_edit.setText(str(tmp_path / "c.tif"))
            dialog.accept()
            errors.append(dialog.error_label.text())
            return dialog.result()

        monkeypatch.setattr(ExportReview, "exec", confirm)
        launched: list[object] = []
        monkeypatch.setattr(window, "_launch_job", lambda *a, **k: launched.append(a))
        job = SimpleNamespace(cancellation_requested=False, result=description, request=request)
        window._finish_export_review(job)
        assert not launched
        assert errors and "c-alpha.tif" in errors[0]
        assert taken.read_bytes() == b"kept"
    finally:
        window._saved = window.project
        window.close()


def test_composition_of_srgb_panels_exports_as_a_photo(  # type: ignore[no-untyped-def]
    app, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """sRGB panels have no linear export; the composition must take the photo export."""
    import tifffile
    from composition_scene import scene_project, srgb_icc

    from astromosaic.core.job import JobContext

    write = tifffile.imwrite
    monkeypatch.setattr(tifffile, "imwrite", lambda *a, **k: write(*a, iccprofile=srgb_icc(), **k))
    project = scene_project(tmp_path, photo=True)  # sRGB-tagged panels, as camera TIFFs are
    monkeypatch.setattr(tifffile, "imwrite", write)
    window = _window(app, tmp_path)
    try:
        window._set_project(project, None)
        window.layer_box.setCurrentIndex(window.layer_box.findText("Composition"))
        window._start_preview()
        _until(window, lambda: window.job is None and window.viewport.frame is not None, 60)
        assert window._photo_preview_ready()
        assert window.start_button.text() == "Export Photo Mosaic…"
        request = window._export_request(photo=True)
        assert request is not None and request.layer == "composition"
        description = request.review(JobContext())
        assert description.photo and description.alpha
        destination = tmp_path / "composition.tif"
        window._export_photo_to(destination)
        _until(window, lambda: window.job is None, 120)
        assert destination.exists(), window.status.text()
        assert tifffile.imread(destination).shape[-1] == 4
    finally:
        window._saved = window.project
        window.close()


def test_failed_ground_stage_with_usable_sky_previews_the_sky_layer(  # type: ignore[no-untyped-def]
    app, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from astromosaic.alignment.graph import PanelGraph
    from astromosaic.alignment.solution import AlignmentSolution, PanelPlacement, SolvedFrame
    from astromosaic.astrometry.solve import SolveOptions
    from astromosaic.geometry.camera import LensIntrinsics
    from astromosaic.pipeline.alignment import AlignResult
    from astromosaic.ui import mosaic_job, project_window

    panel_a = ProjectPanel(FileReference.capture(_write_scene(tmp_path / "a.tiff", ground=False)))
    panel_b = ProjectPanel(
        FileReference.capture(_write_scene(tmp_path / "b.tiff", ground=True))
    ).with_role("sky-ground")
    project = MosaicProject((panel_a, panel_b), workflow="sky-ground")
    frame = SolvedFrame(0, "unanchored", LensIntrinsics(384, 250, 500.0), (), 10, 10, 0.4, 0.8)
    solution = AlignmentSolution(
        project.alignment_sources_key(),
        (frame,),
        (
            PanelPlacement("unanchored", 0, (0.0, 0.0, 0.0), 0.4, 0.8),
            PanelPlacement("unanchored", 0, (0.0, 0.2, 0.0), 0.4, 0.8),
        ),
        "0.1",
    )

    def fail_ground(*args: object, **kwargs: object) -> object:
        raise ValueError("no horizon found")

    monkeypatch.setattr(
        mosaic_job,
        "align_project",
        lambda proj, options, budget, context: AlignResult(
            PanelGraph((), (), (), 0.0, 0.0), solution, {}
        ),
    )
    monkeypatch.setattr(mosaic_job, "align_ground", fail_ground)
    monkeypatch.setattr(project_window, "load_plate_solve_settings", lambda: SolveOptions())

    window = _window(app, tmp_path)
    previews: list[str] = []
    monkeypatch.setattr(window, "_start_preview", lambda: previews.append(window._layer()))
    try:
        window._set_project(project, None)
        _until(window, lambda: window._inspection_job is None)
        window.layer_box.setCurrentIndex(window.layer_box.findData("composition"))
        window.align_button.click()
        _until(window, lambda: window.job is None)
        assert window.layer_box.currentData() == "sky"
        assert window.pages.currentIndex() == 1
        assert previews == ["sky"]
    finally:
        window._saved = window.project
        window.close()


def test_align_finishing_while_closing_starts_no_preview(  # type: ignore[no-untyped-def]
    app, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    from astromosaic.alignment.graph import PanelGraph
    from astromosaic.alignment.solution import AlignmentSolution, PanelPlacement, SolvedFrame
    from astromosaic.geometry.camera import LensIntrinsics
    from astromosaic.pipeline.alignment import AlignResult

    panel_a = ProjectPanel(FileReference.capture(_write_scene(tmp_path / "a.tiff", ground=False)))
    panel_b = ProjectPanel(FileReference.capture(_write_scene(tmp_path / "b.tiff", ground=False)))
    project = MosaicProject((panel_a, panel_b))
    frame = SolvedFrame(0, "unanchored", LensIntrinsics(384, 250, 500.0), (), 10, 10, 0.4, 0.8)
    solution = AlignmentSolution(
        project.alignment_sources_key(),
        (frame,),
        (
            PanelPlacement("unanchored", 0, (0.0, 0.0, 0.0), 0.4, 0.8),
            PanelPlacement("unanchored", 0, (0.0, 0.2, 0.0), 0.4, 0.8),
        ),
        "0.1",
    )
    window = _window(app, tmp_path)
    previews: list[int] = []
    monkeypatch.setattr(window, "_start_preview", lambda: previews.append(1))
    try:
        window._set_project(project, None)
        _until(window, lambda: window._inspection_job is None)
        window._close_after_job = True
        job = SimpleNamespace(
            cancellation_requested=False,
            cancelled=False,
            result=AlignResult(PanelGraph((), (), (), 0.0, 0.0), solution, {}),
            ground_result=None,
            ground_error=None,
            error=None,
        )
        window._finish_align(job)
        assert previews == []
        assert window.pages.currentIndex() == 0
    finally:
        window._close_after_job = False
        window._saved = window.project
        window.close()


@pytest.mark.parametrize("path", ["add", "mode switch"])
def test_ground_that_the_quick_check_misses_still_gets_a_mask(
    app: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    from dataclasses import replace

    from astromosaic.ui import mosaic_job

    files = [
        _write_scene(tmp_path / "found.tiff", ground=True),
        _write_scene(tmp_path / "missed.tiff", ground=True, seed=22),
        _write_scene(tmp_path / "sky.tiff", ground=False, seed=23),
    ]
    found: tuple[ForegroundSuggestion, ...] = ("mixed", "sky-only", "sky-only")
    answers = iter(found)
    monkeypatch.setattr(mosaic_job, "suggest_foreground", lambda thumb: next(answers))
    window = _window(app, tmp_path)
    monkeypatch.setattr(window, "_advance_workflow", lambda: None)
    try:
        if path == "add":
            window._add_paths(tuple(files))
        else:
            panels = tuple(
                replace(ProjectPanel(FileReference.capture(file)), foreground_suggestion=answer)
                for file, answer in zip(files, answers, strict=True)
            )
            window._set_project(MosaicProject(panels), None)
            window.mode_box.setCurrentIndex(window.mode_box.findText("Sky + Ground"))
        _until(
            window,
            lambda: (
                window.job is None and any(p.source_mask is not None for p in window.project.panels)
            ),
        )
        assert window.project.workflow == "sky-ground"
        assert [panel.role for panel in window.project.panels] == [
            "sky-ground",
            "sky-ground",
            "sky",
        ]
        assert [panel.source_mask is not None for panel in window.project.panels] == [
            True,
            True,
            False,
        ]
    finally:
        window._saved = window.project
        window.close()


def _renew_mask_project(tmp_path: Path) -> MosaicProject:
    from dataclasses import replace

    from astromosaic.core.masks import MASK_EDGE, SKY, bounded_grid

    width, height = bounded_grid((_WIDTH, _HEIGHT), MASK_EDGE)
    all_sky = SourceMask((_WIDTH, _HEIGHT), bytes([SKY]) * (width * height))
    outdated = replace(
        ProjectPanel(FileReference.capture(_write_scene(tmp_path / "auto.tiff", ground=True))),
        source_mask=all_sky,
        mask_state="auto",
    )
    edited = replace(
        ProjectPanel(
            FileReference.capture(_write_scene(tmp_path / "edited.tiff", ground=True, seed=22))
        ),
        source_mask=all_sky,
        mask_state=None,
    )
    manual_sky = ProjectPanel(
        FileReference.capture(_write_scene(tmp_path / "sky.tiff", ground=True, seed=23))
    ).with_role("sky")
    missed = replace(
        ProjectPanel(
            FileReference.capture(_write_scene(tmp_path / "missed.tiff", ground=True, seed=24))
        ),
        foreground_suggestion="sky-only",
    )
    return MosaicProject((outdated, edited, manual_sky, missed), workflow="sky-ground")


def test_renew_automatic_masks_updates_only_automatic_and_missed_panels(
    app: Any, tmp_path: Path
) -> None:
    from astromosaic.core.masks import FOREGROUND

    project = _renew_mask_project(tmp_path)
    before = project.panels
    window = _window(app, tmp_path)
    try:
        window._set_project(project, None)
        _until(window, lambda: window.job is None and window._inspection_job is None)
        assert window.renew_masks_action.isEnabled()
        window.renew_masks_action.trigger()
        _until(window, lambda: window.job is None and "changed" in window.status.text())
        after = window.project.panels
        assert after[0].source_mask is not None
        assert after[0].source_mask != before[0].source_mask
        assert FOREGROUND in after[0].source_mask.labels
        assert after[1] == before[1]
        assert after[2] == before[2]
        assert after[3].source_mask is not None
        assert after[3].role == "sky-ground"
        status = window.status.text()
        assert "2 changed" in status
        assert "Run Align" in status
        assert "2 panel(s)" in status
        assert window.undo_action.text() == "&Undo Renew Automatic Masks"
        window.undo_action.trigger()
        assert window.project.panels == before
    finally:
        window._saved = window.project
        window.close()


def test_renew_automatic_masks_twice_reports_none_changed_without_history_step(
    app: Any, tmp_path: Path
) -> None:
    project = _renew_mask_project(tmp_path)
    window = _window(app, tmp_path)
    try:
        window._set_project(project, None)
        _until(window, lambda: window.job is None and window._inspection_job is None)
        window.renew_masks_action.trigger()
        _until(window, lambda: window.job is None and "changed" in window.status.text())
        steps = window._history.steps
        window.renew_masks_action.trigger()
        _until(window, lambda: window.job is None and "none changed" in window.status.text())
        assert "none changed" in window.status.text()
        assert window._history.steps == steps
    finally:
        window._saved = window.project
        window.close()


def test_renew_automatic_masks_disabled_when_nothing_to_renew(app: Any, tmp_path: Path) -> None:
    from dataclasses import replace

    from astromosaic.core.masks import MASK_EDGE, SKY, bounded_grid

    width, height = bounded_grid((_WIDTH, _HEIGHT), MASK_EDGE)
    all_sky = SourceMask((_WIDTH, _HEIGHT), bytes([SKY]) * (width * height))
    edited = replace(
        ProjectPanel(FileReference.capture(_write_scene(tmp_path / "edited.tiff", ground=True))),
        source_mask=all_sky,
        mask_state=None,
    )
    manual_sky = ProjectPanel(
        FileReference.capture(_write_scene(tmp_path / "sky.tiff", ground=True, seed=22))
    ).with_role("sky")
    window = _window(app, tmp_path)
    try:
        assert not window.renew_masks_action.isEnabled()
        window._set_project(MosaicProject((edited,), workflow="simple"), None)
        _until(window, lambda: window.job is None and window._inspection_job is None)
        assert not window.renew_masks_action.isEnabled()
        window._set_project(MosaicProject((edited, manual_sky), workflow="sky-ground"), None)
        _until(window, lambda: window.job is None and window._inspection_job is None)
        assert not window.renew_masks_action.isEnabled()
    finally:
        window._saved = window.project
        window.close()


def test_renew_reports_an_unreadable_panel_and_keeps_its_mask(app: Any, tmp_path: Path) -> None:
    project = _renew_mask_project(tmp_path)
    window = _window(app, tmp_path)
    try:
        window._set_project(project, None)
        _until(window, lambda: window.job is None and window._inspection_job is None)
        project.panels[0].source.path.unlink()
        window.renew_masks_action.trigger()
        _until(window, lambda: window.job is None and "failed" in window.status.text())
        assert "Sky masks failed for 1 panel(s)." in window.status.text()
        assert "Renewed the automatic masks of 1 panel(s); 1 changed." in window.status.text()
        assert window.project.panels[0].source_mask == project.panels[0].source_mask
        assert window.project.panels[3].source_mask is not None
    finally:
        window._saved = window.project
        window.close()
