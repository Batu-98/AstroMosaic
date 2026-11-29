"""Exercise the read-only Panel Links view and its desktop job."""

from __future__ import annotations

import os
from math import ceil
from pathlib import Path
from time import monotonic, sleep

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from astromosaic.alignment.features import COVERAGE_CELL, StarList
from astromosaic.alignment.graph import PanelFeatures, PanelGraph, graph_components
from astromosaic.alignment.links import PairLink
from astromosaic.geometry.camera import LensIntrinsics
from astromosaic.pipeline.smoke import write_smoke_panel
from astromosaic.storage.project import FileReference, MosaicProject, ProjectPanel


def _graph() -> PanelGraph:
    lens = LensIntrinsics(600, 400, 300.0)
    coverage = np.ones((ceil(400 / COVERAGE_CELL), ceil(600 / COVERAGE_CELL)), dtype=bool)
    empty = np.empty(0)
    stars = StarList(600, 400, empty, empty, empty, empty, empty, empty, coverage, 240000)
    panels = tuple(PanelFeatures(index, "detected", stars, lens) for index in range(3)) + (
        PanelFeatures(3, "missing focal length or pixel size"),
    )
    # Panel 2 is 40 degrees right of panel 1 (camera y axis points down).
    turn = Rotation.from_euler("y", -np.radians(40)).as_rotvec()
    links = (
        PairLink(
            0, 1, True, "linked", inliers=320, expected_chance=3.1, rotation_vector=tuple(turn)
        ),
        PairLink(0, 2, False, "12 inliers, 30 needed", inliers=12, expected_chance=4.0),
        PairLink(1, 2, False, "no matching asterisms"),
    )
    return PanelGraph(panels, links, graph_components(links), 1.0, 0.5, skipped_pairs=0)


def cell(dialog, row: int, column: int) -> str:  # type: ignore[no-untyped-def]
    item = dialog.table.item(row, column)
    assert item is not None
    return str(item.text())


def _app(monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    if "QT_QPA_PLATFORM" not in os.environ:
        monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance()
    if not isinstance(app, QApplication):
        app = QApplication([])
    return app


def test_panel_links_dialog_lists_links_and_lays_out_groups(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app(monkeypatch)
    from astromosaic.ui.panel_links import PanelLinksDialog, panel_directions

    graph = _graph()
    directions = panel_directions(graph)
    assert set(directions) == {0, 1}
    assert directions[0][1:] == pytest.approx((0.0, 0.0), abs=1e-9)
    assert directions[1][1] == pytest.approx(40.0) and directions[1][2] == pytest.approx(
        0.0, abs=1e-9
    )

    dialog = PanelLinksDialog(graph)
    secondary = next((screen for screen in app.screens() if screen != app.primaryScreen()), None)
    if secondary is not None:
        dialog.move(secondary.availableGeometry().center() - dialog.rect().center())
    dialog.show()
    try:
        app.processEvents()
        summary = dialog.summary.text()
        assert "3 of 4 panels with stars" in summary
        assert "1 of 3 tried pairs linked" in summary
        assert "1 linked group(s): 1, 2" in summary
        assert "unlinked panels: 3" in summary
        assert "not measured: 4 (missing focal length or pixel size)" in summary
        assert dialog.table.rowCount() == 3
        assert cell(dialog, 0, 0) == "1–2" and cell(dialog, 0, 1) == "Linked"
        assert cell(dialog, 0, 7) == "40.0°"
        assert cell(dialog, 1, 1) == "12 inliers, 30 needed"
        positions = dialog.view.node_positions()
        assert set(positions) == {0, 1, 2}
        # Panel 2 is drawn to the right of panel 1 at the same height; panel 3 sits below.
        assert positions[1].x() > positions[0].x()
        assert positions[1].y() == pytest.approx(positions[0].y())
        assert positions[2].y() > positions[0].y()
        dialog.view.grab()  # paints without errors
    finally:
        dialog.close()
        dialog.deleteLater()


def test_panel_links_action_runs_in_the_background(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    from PySide6.QtCore import QSettings

    from astromosaic.ui import mosaic_job
    from astromosaic.ui.panel_links import PanelLinksDialog
    from astromosaic.ui.project_window import ProjectWindow

    calls = []

    def fake_graph(project, budget, context):  # type: ignore[no-untyped-def]
        calls.append(len(project.panels))
        context.check_cancelled()
        return _graph()

    monkeypatch.setattr(mosaic_job, "build_panel_graph", fake_graph)
    shown: list[str] = []

    def record(dialog: PanelLinksDialog) -> int:
        shown.append(dialog.summary.text())
        return 0

    monkeypatch.setattr(PanelLinksDialog, "exec", record)
    preferences = QSettings(str(tmp_path / "workspace.ini"), QSettings.Format.IniFormat)
    preferences.setValue("view/liveSkyPreview", False)
    window = ProjectWindow(use_gpu=False, preferences=preferences)
    secondary = next((screen for screen in app.screens() if screen != app.primaryScreen()), None)
    if secondary is not None:
        window.move(secondary.availableGeometry().center() - window.rect().center())
    window.show()

    def idle() -> None:
        deadline = monotonic() + 20
        while window.job is not None or window._inspection_job is not None:
            assert monotonic() < deadline, window.status.text()
            app.processEvents()
            sleep(0.005)
        app.processEvents()

    try:
        sources = []
        for name in ("a.fits", "b.fits"):
            source = tmp_path / name
            write_smoke_panel(source)
            sources.append(ProjectPanel(FileReference.capture(source)))
        window._set_project(MosaicProject((sources[0],)), None)
        idle()
        assert not window.panel_links_action.isEnabled()  # one sky panel cannot link
        window._set_project(MosaicProject(tuple(sources)), None)
        idle()
        assert window.panel_links_action.isEnabled()
        window.panel_links_action.trigger()
        idle()
        assert calls == [2]
        assert len(shown) == 1 and "1 of 3 tried pairs linked" in shown[0]
        assert "Linked 1 of 3 tried panel pairs into 1 group(s)." in window.status.text()
    finally:
        window.close()
        window.deleteLater()
        app.processEvents()
