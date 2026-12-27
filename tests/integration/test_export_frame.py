"""Offscreen UI and CLI tests for the Export Frame overlay and stretch limit."""

import os
from argparse import ArgumentParser
from typing import cast

import numpy as np
import pytest

from astromosaic.cli.render_options import add_render_options, project_render_options
from astromosaic.core import Region
from astromosaic.display import DisplayFrame
from astromosaic.pipeline.framing import DEFAULT_STRETCH_LIMIT
from astromosaic.pipeline.mosaic import RenderSpec
from astromosaic.storage.project import MosaicProject


def test_export_frame_overlay_toggles_and_hides_when_cropped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QApplication

    from astromosaic.ui.sky_viewport import SkyViewport

    if "QT_QPA_PLATFORM" not in os.environ:
        monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = cast(QApplication | None, QApplication.instance()) or QApplication([])
    app.setQuitOnLastWindowClosed(False)
    viewport = SkyViewport(use_gpu=False)
    viewport.resize(400, 320)
    rgba = np.full((200, 300, 4), 0.25, dtype=np.float32)
    rgba[..., 3] = 1.0
    rgba.setflags(write=False)
    try:
        assert viewport.frame_box.isChecked()
        viewport.show()
        viewport.set_frame(DisplayFrame((300, 200), rgba, True))
        app.processEvents()
        canvas = viewport.canvas
        rect = viewport.image_rect()
        edge_x = round(rect.left() + 1)
        edge_y = round(rect.center().y())

        shown = canvas.grab().toImage()
        viewport.frame_box.setChecked(False)
        hidden = canvas.grab().toImage()
        assert shown.pixelColor(edge_x, edge_y) != hidden.pixelColor(edge_x, edge_y)

        viewport.frame_box.setChecked(True)
        # The window sets the whole picture as the crop of a finished sky preview.
        viewport.set_crop(Region(0, 0, 300, 200))
        assert canvas.grab().toImage() == shown
        viewport.set_crop(Region(10, 10, 200, 100), editing=True)
        labeled = canvas.grab().toImage()
        viewport.frame_box.setChecked(False)
        assert canvas.grab().toImage() != labeled  # the size of the draft
        viewport.frame_box.setChecked(True)
        viewport.set_crop(Region(10, 10, 100, 100))
        cropped_on = canvas.grab().toImage()
        viewport.frame_box.setChecked(False)
        cropped_off = canvas.grab().toImage()
        assert cropped_on == cropped_off
    finally:
        viewport.close()
        viewport.deleteLater()
        app.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_project_settings_stretch_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QApplication, QWidget

    from astromosaic.ui.project_settings import ProjectSettings

    if "QT_QPA_PLATFORM" not in os.environ:
        monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = cast(QApplication | None, QApplication.instance()) or QApplication([])
    app.setQuitOnLastWindowClosed(False)
    parent = QWidget()
    project = MosaicProject(
        render=RenderSpec((0.0, 0.0), (100, 100), 10.0, stretch_limit=3.14159),
        auto_frame_preview=True,
    )
    dialog = ProjectSettings(project, parent)
    try:
        assert dialog.stretch_limit.isEnabled()
        assert dialog.settings().render.stretch_limit == 3.14159

        dialog.auto_frame.setChecked(False)
        assert not dialog.stretch_limit.isEnabled()
        dialog.auto_frame.setChecked(True)
        assert dialog.stretch_limit.isEnabled()

        dialog.stretch_limit.setValue(6.5)
        assert dialog.settings().render.stretch_limit == 6.5

        dialog.auto_frame.setChecked(False)
        dialog.stretch_limit.setValue(5.0)
        assert dialog.settings().render.stretch_limit == 5.0
    finally:
        dialog.close()
        dialog.deleteLater()
        parent.deleteLater()
        app.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_cli_parser_passes_stretch_limit() -> None:
    parser = ArgumentParser()
    add_render_options(parser, grid_required=False)

    default_spec, _, _ = project_render_options(parser.parse_args([]))
    assert default_spec.stretch_limit == DEFAULT_STRETCH_LIMIT

    custom_spec, _, _ = project_render_options(parser.parse_args(["--stretch-limit", "5.5"]))
    assert custom_spec.stretch_limit == 5.5
