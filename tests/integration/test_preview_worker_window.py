"""The desktop window runs its preview work in the preview process."""

from __future__ import annotations

import ctypes
import os
import sys
from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path
from time import monotonic, sleep
from typing import Any, cast

import pytest
from composition_scene import scene_project
from preview_entries import calibration_error, cannot_start

from astromosaic.core import Region
from astromosaic.core.job import JobContext
from astromosaic.pipeline.gpu_scene import GpuDetail
from astromosaic.storage.project import MosaicProject, preview_project_layer

pytest.importorskip("PySide6")

from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from astromosaic.ui import mosaic_job
from astromosaic.ui.mosaic_job import PreviewDetailJob, PreviewJob, SceneDetailJob
from astromosaic.ui.preview_client import WORKER_ENV, PreviewClient
from astromosaic.ui.project_window import ProjectWindow

LOST_MESSAGE = "The preview process stopped. Previews run in the window."


@pytest.fixture(autouse=True)
def _worker_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(WORKER_ENV, raising=False)


@pytest.fixture
def app(monkeypatch: pytest.MonkeyPatch) -> QApplication:
    if "QT_QPA_PLATFORM" not in os.environ:
        monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = cast(QApplication | None, QApplication.instance()) or QApplication([])
    app.setQuitOnLastWindowClosed(False)
    return app


def alive(pid: int) -> bool:
    if sys.platform != "win32":
        try:
            os.kill(pid, 0)
        except OSError:
            return False
        return True
    kernel = ctypes.WinDLL("kernel32")
    kernel.OpenProcess.restype = ctypes.c_void_p
    handle = kernel.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
    if not handle:
        return False
    try:
        return bool(kernel.WaitForSingleObject(ctypes.c_void_p(handle), 0) == 0x102)
    finally:
        kernel.CloseHandle(ctypes.c_void_p(handle))


def until(check: Callable[[], object], seconds: float = 30.0) -> None:
    deadline = monotonic() + seconds
    while not check():
        assert monotonic() < deadline, "timed out"
        QTest.qWait(1)
        sleep(0.002)


def _close_window(window: ProjectWindow) -> None:
    window._preview_client.close()
    if window.job is not None:
        window.job.cancel()
    window.close()
    if window.isVisible():
        until(lambda: not window.isVisible(), seconds=15.0)


@pytest.fixture
def make_window(
    app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Callable[[], ProjectWindow]]:
    windows: list[ProjectWindow] = []

    def create() -> ProjectWindow:
        settings = QSettings(
            str(tmp_path / f"workspace-{len(windows)}.ini"), QSettings.Format.IniFormat
        )
        window = ProjectWindow(use_gpu=False, preferences=settings)
        monkeypatch.setattr(window, "_confirm_discard", lambda: True)
        windows.append(window)
        return window

    yield create
    for window in windows:
        _close_window(window)


def _idle(window: ProjectWindow) -> None:
    until(
        lambda: (
            window.job is None
            and window._inspection_job is None
            and window._detail_job is None
            and window._scene_detail_job is None
            and window._thumbnail_job is None
        )
    )


def _load_composition(window: ProjectWindow, project: MosaicProject) -> None:
    window._set_project(project, None)
    _idle(window)
    index = window.layer_box.findData("composition")
    assert index >= 0
    window.layer_box.setCurrentIndex(index)


def test_the_worker_starts_after_the_window_is_shown(
    make_window: Callable[[], ProjectWindow],
) -> None:
    window = make_window()
    assert window._preview_client.pid is None
    assert window._preview_client._process is None
    window.show()
    until(lambda: window._preview_client.pid is not None)


def test_preview_detail_and_grids_run_in_the_worker(
    make_window: Callable[[], ProjectWindow],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("run_request must not be called in the window")

    monkeypatch.setattr(mosaic_job, "run_request", fail)
    project = scene_project(tmp_path, raw=True)
    window = make_window()
    window.show()
    _load_composition(window, project)
    window.preview_button.click()
    _idle(window)
    assert window.viewport.frame is not None
    assert window._preview_state.frame is not None
    assert "failed" not in window.status.text().lower()

    overview = window._preview_state.current(window._preview_selection())
    assert overview is not None
    region = Region(0, 0, 64, 64)
    detail_job = PreviewDetailJob(overview, window, region, client=window._preview_client)
    detail = detail_job.perform(JobContext())
    assert detail.size == (region.width, region.height)

    scene = preview_project_layer(project, "composition", JobContext(), gpu_scene=True).gpu_scene
    assert scene is not None
    grids_job = SceneDetailJob(scene, region, 1, window, client=window._preview_client)
    grids = grids_job.perform(JobContext())
    assert isinstance(grids, GpuDetail)


def test_a_new_preview_cancels_detail_and_grids(
    make_window: Callable[[], ProjectWindow],
    tmp_path: Path,
) -> None:
    class _StandIn:
        def __init__(self) -> None:
            self.cancelled = False

        def cancel(self) -> None:
            self.cancelled = True

    project = scene_project(tmp_path, raw=True)
    window = make_window()
    window.show()
    _load_composition(window, project)
    detail = _StandIn()
    grids = _StandIn()
    window._detail_job = cast(Any, detail)
    window._scene_detail_job = cast(Any, grids)
    try:
        window._preview()
        assert detail.cancelled and grids.cancelled
    finally:
        job, window.job = window.job, None
        if job is not None:
            job.deleteLater()
        window._detail_job = None
        window._scene_detail_job = None


def test_an_unavailable_worker_falls_back(
    make_window: Callable[[], ProjectWindow],
    tmp_path: Path,
) -> None:
    project = scene_project(tmp_path, raw=True)
    window = make_window()
    window._preview_client = PreviewClient(cannot_start)
    window.show()
    _load_composition(window, project)
    window.preview_button.click()
    _idle(window)
    assert window.viewport.frame is not None
    assert not window._preview_client.available
    assert window.command_panel.output.toPlainText().count(LOST_MESSAGE) == 1

    window.preview_button.click()
    _idle(window)
    assert window.viewport.frame is not None
    assert window.command_panel.output.toPlainText().count(LOST_MESSAGE) == 1


def test_off_starts_no_process(
    make_window: Callable[[], ProjectWindow],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(WORKER_ENV, "off")
    project = scene_project(tmp_path, raw=True)
    window = make_window()
    window.show()
    _load_composition(window, project)
    window.preview_button.click()
    _idle(window)
    assert window.viewport.frame is not None
    assert window._preview_client.pid is None


def test_closing_during_a_preview_leaves_no_process(
    make_window: Callable[[], ProjectWindow],
    tmp_path: Path,
) -> None:
    project = scene_project(tmp_path, raw=True)
    window = make_window()
    window.show()
    until(lambda: window._preview_client.pid is not None)
    pid = window._preview_client.pid
    assert pid is not None
    _load_composition(window, project)
    window.preview_button.click()
    assert window.job is not None
    window.close()
    until(lambda: not window.isVisible(), seconds=15.0)
    assert not alive(pid)


def test_declining_to_close_keeps_the_worker_usable(
    make_window: Callable[[], ProjectWindow],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = scene_project(tmp_path, raw=True)
    window = make_window()
    window.show()
    until(lambda: window._preview_client.pid is not None)
    pid = window._preview_client.pid
    assert pid is not None
    answers = iter((False,))
    monkeypatch.setattr(window, "_confirm_discard", lambda: next(answers, True))
    window.close()
    assert window.isVisible()
    assert window._preview_client.available
    _load_composition(window, project)
    window.preview_button.click()
    _idle(window)
    assert window.viewport.frame is not None
    assert window._preview_client.pid == pid


def test_calibration_request_still_opens(
    make_window: Callable[[], ProjectWindow],
    tmp_path: Path,
) -> None:
    project = scene_project(tmp_path, raw=True)
    window = make_window()
    window._preview_client = PreviewClient(calibration_error)
    window.show()
    _load_composition(window, project)
    finished: list[PreviewJob] = []
    window._preview()
    job = window.job
    assert isinstance(job, PreviewJob)
    job.finished.connect(lambda: finished.append(job))
    _idle(window)
    assert finished and finished[0].calibration_requirement == "filter"


def test_a_cpu_close_view_fills_with_tiles_and_keeps_them(
    make_window: Callable[[], ProjectWindow],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    windows: list[Region] = []
    perform = PreviewDetailJob.perform

    def recorded(job: PreviewDetailJob, context: JobContext) -> Any:
        windows.append(job.window)
        return perform(job, context)

    monkeypatch.setattr(PreviewDetailJob, "perform", recorded)
    project = scene_project(tmp_path)
    width, height = project.render.size
    render = replace(
        project.render, size=(8 * width, 8 * height), scale_arcsec=project.render.scale_arcsec / 8
    )
    window = make_window()
    window.resize(1500, 1000)
    window.show()
    _load_composition(window, replace(project, render=render))
    window.preview_button.click()
    _idle(window)
    view = window.viewport
    assert view.frame is not None and view.frame.size != view.frame.output_size

    def settled() -> bool:
        return (
            window._detail_job is None
            and not window._detail_timer.isActive()
            and view.visible_detail() is None
        )

    view.actual_size()
    until(settled)
    visible = view._visible_output()
    assert visible is not None and view.details
    covered = sum(tile.width * tile.height for tile in view.details)
    assert covered >= visible.width * visible.height
    assert "native samples" in view._backend.text()

    asked = len(windows)
    view.midtones.setValue(view.midtones.value() + 5)
    view.fit()
    until(settled)
    assert "native samples" not in view._backend.text()
    view.actual_size()
    until(settled)
    assert len(windows) == asked  # the tiles were still in memory

    window.preview_button.click()
    _idle(window)
    assert not view.is_close_view() or view._visible_output() is not None
