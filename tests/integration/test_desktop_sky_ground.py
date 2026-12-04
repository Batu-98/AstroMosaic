"""Desktop Sky + Ground mode: panel roles, mask states and the mode banner (S1)."""

import os
from collections.abc import Callable
from pathlib import Path
from time import monotonic, sleep

import numpy as np
import pytest
import tifffile
from scipy.ndimage import gaussian_filter

from astromosaic.core.masks import SourceMask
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
        _until(window, lambda: window.job is None and window.project.panels[0].mask_status is not None)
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
        _until(window, lambda: window.job is None and window.project.panels[1].mask_status != "missing")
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
