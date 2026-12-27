"""The GPU export preference: off by default, and an export that ends whatever the GPU does."""

from collections.abc import Callable
from pathlib import Path
from time import monotonic, sleep
from typing import TYPE_CHECKING, Any

import pytest
from composition_scene import scene_project
from test_gpu_settings import _app

from astromosaic.pipeline import scene_render

if TYPE_CHECKING:
    from astromosaic.ui.project_window import ProjectWindow


def _window(tmp_path: Path, *, use_gpu: bool = True) -> "ProjectWindow":
    from PySide6.QtCore import QSettings

    from astromosaic.ui.project_window import ProjectWindow

    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    return ProjectWindow(use_gpu=use_gpu, preferences=settings)


def _close(window: "ProjectWindow") -> None:
    window._saved = window.project
    window.close()
    window.deleteLater()


def _until(condition: Callable[[], bool], seconds: float = 90) -> None:
    from PySide6.QtWidgets import QApplication

    end = monotonic() + seconds
    while not condition():
        assert monotonic() < end, "The window did not finish in time."
        QApplication.processEvents()
        sleep(0.01)  # QTest.qWait would hold the interpreter lock against the job's thread


def test_the_export_preference_is_off_and_persists(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    from PySide6.QtWidgets import QCheckBox, QDialog

    for use_gpu, before, after, accept in (
        (True, False, True, False),
        (True, False, True, True),
        (False, True, False, True),  # --cpu-preview leaves the saved choice intact
        (True, True, False, True),
        (True, False, False, True),
    ):
        window = _window(tmp_path, use_gpu=use_gpu)
        seen: list[tuple[bool, bool]] = []

        def choose(
            dialog: QDialog, value: bool = after, ok: bool = accept,
            seen: list[tuple[bool, bool]] = seen,
        ) -> int:
            box = dialog.findChild(QCheckBox, "gpuExport")
            if box is not None:  # an exception in a slot would not reach the test
                seen.append((box.isChecked(), box.isEnabled()))
                box.setChecked(value)
            return int(QDialog.DialogCode.Accepted if ok else QDialog.DialogCode.Rejected)

        with monkeypatch.context() as patch:
            patch.setattr(QDialog, "exec", choose)
            window.gpu_settings_action.trigger()
        assert seen == [(before, use_gpu)]
        window._preferences.sync()
        _close(window)
        app.processEvents()


@pytest.mark.parametrize(("chosen", "allowed"), ((False, True), (True, False), (True, True)))
def test_an_export_uses_the_renderer_only_when_chosen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, chosen: bool, allowed: bool
) -> None:
    _app(monkeypatch)
    from astromosaic.ui import gpu_export, project_window

    class Broken:
        """A graphics card that never works; the export must not depend on it."""

        name = "OpenGL"
        made: list["Broken"] = []

        def __init__(self, vram_share: float) -> None:
            self.closed = self.asked = False
            Broken.made.append(self)

        def tiles(self, *_: Any) -> Any:
            self.asked = True
            raise RuntimeError("No graphics driver.")

        def close(self) -> None:
            self.closed = True

    monkeypatch.setattr(scene_render, "MIN_PIXELS", 0)
    monkeypatch.setattr(gpu_export, "OpenGLExportRenderer", Broken)
    window = _window(tmp_path, use_gpu=allowed)
    try:
        window.viewport.set_gpu_enabled(False)
        window._use_gpu_preview = False
        window._preferences.setValue(project_window._GPU_EXPORT_SETTING, chosen)
        window._set_project(scene_project(tmp_path, raw=True), None)
        window.layer_box.setCurrentIndex(window.layer_box.findText("Composition"))
        window._start_preview()
        _until(lambda: window.job is None and window.viewport.frame is not None)
        lines: list[str] = []
        monkeypatch.setattr(window.command_panel, "append_summary", lines.append)
        window._export_photo_to(tmp_path / "out.tif")
        _until(lambda: window.job is None)
        assert (tmp_path / "out.tif").exists(), window.status.text()
        used = chosen and allowed
        assert len(Broken.made) == int(used)
        assert all(item.asked and item.closed for item in Broken.made)
        assert any("drawn on the CPU" in line for line in lines) == used
    finally:
        _close(window)


def test_the_partitioned_cpu_export_is_off_and_persists(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    from astromosaic.core.job import JobContext
    from astromosaic.ui import mosaic_job
    from astromosaic.ui.mosaic_job import MosaicJob

    for before in (False, True, False):
        window = _window(tmp_path)
        jobs: list[MosaicJob] = []

        def launch(job: MosaicJob, _message: str, jobs: list[MosaicJob] = jobs) -> None:
            jobs.append(job)

        monkeypatch.setattr(window, "_launch_job", launch)
        assert window.split_export_action.isChecked() == before
        window._export_to(tmp_path / "out.tif", "sky", None)
        window.split_export_action.trigger()
        window._export_to(tmp_path / "out.tif", "sky", None)
        assert [job.split_export for job in jobs] == [before, not before]
        seen: list[bool] = []
        monkeypatch.setattr(
            mosaic_job, "render_project", lambda _p, _d, c, seen=seen: seen.append(c.split_export)
        )
        for job in jobs:
            job.perform(JobContext())
        assert seen == [before, not before]
        window._preferences.sync()
        _close(window)
        app.processEvents()
