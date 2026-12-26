"""The preview process and the window's client: messages, scenes, failures and closing."""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path
from threading import Event, Thread
from typing import Any, cast

import numpy as np
import pytest
import window_that_dies
from composition_scene import scene_project
from preview_entries import (
    cannot_start,
    frame_text,
    real_then_modules,
    slow_detail,
    small_jobs,
)

from astromosaic.core import Region
from astromosaic.core.job import JobContext, MosaicCancelled
from astromosaic.io.decode_cache import CACHE_ENV
from astromosaic.io.partials import partial_path, remove_partials
from astromosaic.pipeline.gpu_scene import GpuDetail, GpuScene
from astromosaic.pipeline.mosaic import PreviewFrame, SkyCalibrationError
from astromosaic.pipeline.preview_request import (
    Answer,
    DetailRequest,
    GridsRequest,
    LayerRequest,
    run_request,
)
from astromosaic.storage.project import MosaicProject
from astromosaic.ui import preview_client
from astromosaic.ui.preview_client import WORKER_ENV, PreviewClient, WorkerUnavailable

JOB = JobContext()
WINDOW = Region(0, 0, 64, 64)


@pytest.fixture(autouse=True)
def _worker_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(WORKER_ENV, raising=False)


@pytest.fixture
def make() -> Iterator[Callable[..., PreviewClient]]:
    clients: list[PreviewClient] = []

    def create(*entry: Any) -> PreviewClient:
        clients.append(PreviewClient(*entry))
        return clients[-1]

    yield create
    for client in clients:
        client.close()


@pytest.fixture(scope="module")
def real() -> Iterator[PreviewClient]:
    """One process for the tests with real previews."""
    with pytest.MonkeyPatch.context() as patch:
        patch.delenv(WORKER_ENV, raising=False)
        client = PreviewClient(real_then_modules)
        yield client
        client.close()


@pytest.fixture(scope="module")
def project(tmp_path_factory: pytest.TempPathFactory) -> MosaicProject:
    return scene_project(tmp_path_factory.mktemp("project"), raw=True)


def small(band: str) -> LayerRequest:
    return LayerRequest(MosaicProject(()), "sky", band, "composite", None, 100, None, *[False] * 3)


def preview(project: MosaicProject, **changes: Any) -> LayerRequest:
    request = LayerRequest(
        project, "composition", None, "composite", None, 100, None, False, True, True
    )
    return replace(request, **changes)


def scene_of(answer: Answer) -> GpuScene:
    assert isinstance(answer, PreviewFrame) and answer.gpu_scene is not None
    return answer.gpu_scene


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


def until(condition: Callable[[], bool], seconds: float = 30.0) -> None:
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.01)


class Background:
    """A job in a thread, as in the window."""

    def __init__(self, client: PreviewClient, request: Any) -> None:
        self.cancelled = Event()
        self.answer: Answer | None = None
        self.error: BaseException | None = None
        self._thread = Thread(target=self._run, args=(client, request))
        self._thread.start()

    def _run(self, client: PreviewClient, request: Any) -> None:
        try:
            self.answer = client.run(request, JobContext(self.cancelled.is_set))
        except BaseException as error:
            self.error = error

    def wait(self, seconds: float) -> None:
        self._thread.join(seconds)

    def finish(self, seconds: float = 60.0) -> None:
        self._thread.join(seconds)
        assert not self._thread.is_alive()


def assert_same_frame(expected: Answer, answer: Answer) -> None:
    assert isinstance(expected, PreviewFrame) and isinstance(answer, PreviewFrame)
    assert expected.tile.region == answer.tile.region
    np.testing.assert_array_equal(expected.tile.pixels, answer.tile.pixels)
    np.testing.assert_array_equal(expected.tile.valid, answer.tile.valid)
    for name in ("output_size", "fitted_grid", "visual_only", "suggested_crop", "outlines"):
        assert getattr(expected, name) == getattr(answer, name), name
    assert expected.tone_levels == answer.tone_levels and expected.layers == answer.layers
    assert (expected.gpu_scene is None) == (answer.gpu_scene is None)
    if expected.gpu_scene is not None and answer.gpu_scene is not None:
        assert len(expected.gpu_scene.panels) == len(answer.gpu_scene.panels)
        for a, b in zip(expected.gpu_scene.panels, answer.gpu_scene.panels, strict=True):
            np.testing.assert_array_equal(a.pixels, b.pixels)
            np.testing.assert_array_equal(a.valid, b.valid)
            np.testing.assert_array_equal(a.grid.nodes, b.grid.nodes)
            assert (a.factor, a.correction, a.weight) == (b.factor, b.correction, b.weight)


# --- real previews ------------------------------------------------------------------------


def test_worker_and_window_results_are_equal(real: PreviewClient, project: MosaicProject) -> None:
    here: list[PreviewFrame] = []
    there: list[PreviewFrame] = []
    request = preview(project, adaptive_edge=1024)
    expected = run_request(request, JOB, here.append)
    answer = real.run(request, JOB, there.append)
    assert len(here) == len(there) >= 1
    for a, b in zip([*here, expected], [*there, answer], strict=True):
        assert_same_frame(a, b)
    detail = DetailRequest(project, "composition", None, "sky", project.render, WINDOW)
    assert_same_frame(run_request(detail, JOB), real.run(detail, JOB))
    scene = scene_of(answer)
    window = Region(0, 0, *scene.output_size)
    grids = real.run(GridsRequest(scene.scene_id, window, 1, scene), JOB)
    direct = run_request(GridsRequest("", window, 1, scene_of(expected)), JOB)
    assert isinstance(grids, GpuDetail) and isinstance(direct, GpuDetail)
    assert grids.scene is scene and (grids.step, grids.window) == (direct.step, direct.window)
    assert len(grids.grids) == len(direct.grids)
    for one, two in zip(direct.grids, grids.grids, strict=True):
        assert (one is None) == (two is None)
        if one is not None and two is not None:
            np.testing.assert_array_equal(one.nodes, two.nodes)
            np.testing.assert_array_equal(one.cells, two.cells)
            np.testing.assert_array_equal(one.overrides, two.overrides)


def test_one_scene_object_per_preview(real: PreviewClient, project: MosaicProject) -> None:
    pictures: list[PreviewFrame] = []
    first = scene_of(real.run(preview(project, adaptive_edge=1024), JOB, pictures.append))
    scenes = [picture.gpu_scene for picture in pictures if picture.gpu_scene is not None]
    assert scenes and all(scene is first for scene in scenes)
    assert first.scene_id
    second = scene_of(real.run(preview(project), JOB))
    assert second is not first and second.scene_id != first.scene_id


def test_a_scene_can_arrive_with_the_result(real: PreviewClient, project: MosaicProject) -> None:
    pictures: list[PreviewFrame] = []
    request = preview(project, proxies=False)
    answer = real.run(request, JOB, pictures.append)
    assert not pictures
    assert_same_frame(run_request(request, JOB), answer)
    assert all(panel.pixels.size for panel in scene_of(answer).panels)


def test_the_worker_does_not_import_the_ui(real: PreviewClient, project: MosaicProject) -> None:
    real.run(preview(project), JOB)
    modules = frame_text(real.run(small("modules"), JOB)).split("\n")
    assert "astromosaic.pipeline.mosaic" in modules
    assert not [name for name in modules if name.startswith(("astromosaic.ui", "PySide6"))]


def test_grids_do_not_wait_for_native_detail(
    make: Callable[..., PreviewClient], project: MosaicProject
) -> None:
    client = make(slow_detail)
    scene = scene_of(client.run(preview(project), JOB))
    slow = Background(client, small("slow"))
    detail = client.run(GridsRequest(scene.scene_id, WINDOW, 1, scene), JOB)
    assert isinstance(detail, GpuDetail) and slow.answer is None and slow.error is None
    slow.cancelled.set()
    slow.finish()
    assert isinstance(slow.error, MosaicCancelled)


def _sent_scenes(monkeypatch: pytest.MonkeyPatch) -> list[bool]:
    """Whether each request for detail grids carried its scene."""
    sent: list[bool] = []
    encode = vars(preview_client)["encode"]

    def watched(message: Any) -> bytes:
        if message[0] == "run" and isinstance(message[2], GridsRequest):
            sent.append(message[2].scene is not None)
        data: bytes = encode(message)
        return data

    monkeypatch.setattr(preview_client, "encode", watched)
    return sent


def test_a_known_scene_is_not_sent_again(
    real: PreviewClient, project: MosaicProject, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent = _sent_scenes(monkeypatch)
    scene = scene_of(real.run(preview(project), JOB))
    for _ in range(2):
        real.run(GridsRequest(scene.scene_id, WINDOW, 1, scene), JOB)
    assert sent == [False, False]


def test_an_older_scene_is_sent_again(
    real: PreviewClient, project: MosaicProject, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent = _sent_scenes(monkeypatch)
    older = scene_of(real.run(preview(project), JOB))
    real.run(preview(project, adaptive_edge=1024), JOB)
    detail = real.run(GridsRequest(older.scene_id, WINDOW, 1, older), JOB)
    assert isinstance(detail, GpuDetail) and detail.scene is older
    assert sent == [False, True]


def test_a_new_worker_gets_the_scene(
    make: Callable[..., PreviewClient], project: MosaicProject, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent = _sent_scenes(monkeypatch)
    scene = scene_of(make().run(preview(project), JOB))
    client = make()
    for _ in range(2):
        detail = client.run(GridsRequest(scene.scene_id, WINDOW, 1, scene), JOB)
        assert isinstance(detail, GpuDetail) and detail.scene is scene
    assert sent == [False, True, False]


def test_a_scene_that_cannot_be_opened_falls_back(
    make: Callable[..., PreviewClient], project: MosaicProject, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = 0
    opened = vars(preview_client)["open_scene"]

    def gone(scene: GpuScene, root: Path) -> GpuScene:
        nonlocal calls
        calls += 1
        if calls in failing:
            raise OSError("gone")
        result: GpuScene = opened(scene, root)
        return result

    monkeypatch.setattr(preview_client, "open_scene", gone)
    client = make()
    failing = {1}
    assert scene_of(client.run(preview(project), JOB)).panels
    assert calls == 2 and client.available
    failing = {3, 4}
    with pytest.raises(WorkerUnavailable):
        client.run(preview(project), JOB)
    assert not client.available


# --- messages and cancellation ------------------------------------------------------------


def test_progress_and_stage_arrive(make: Callable[..., PreviewClient]) -> None:
    stages: list[str] = []
    progress: list[tuple[int, int]] = []
    context = JobContext(
        on_stage=stages.append, on_progress=lambda done, total: progress.append((done, total))
    )
    assert frame_text(make(small_jobs).run(small("progress"), context)) == "counted"
    assert stages == ["counting"]
    assert progress[-1] == (1000, 1000)
    assert 2 <= len(progress) <= 10  # 0.4 s at one message per 50 ms, and the last one


def test_cancel_ends_only_that_job(make: Callable[..., PreviewClient], tmp_path: Path) -> None:
    client = make(small_jobs)
    jobs = [Background(client, small(f"until-cancelled:{tmp_path / name}")) for name in "ab"]
    until(lambda: (tmp_path / "a").exists() and (tmp_path / "b").exists())
    pid = client.pid
    jobs[0].cancelled.set()
    jobs[0].finish()
    assert isinstance(jobs[0].error, MosaicCancelled)
    assert frame_text(client.run(small("echo:still here"), JOB)) == "still here"
    assert jobs[1].error is None and client.pid == pid
    jobs[1].cancelled.set()
    jobs[1].finish()


def test_a_cancelled_job_does_not_start(make: Callable[..., PreviewClient]) -> None:
    with pytest.raises(MosaicCancelled):
        make(small_jobs).run(small("echo:x"), JobContext(is_cancelled=lambda: True))


def test_errors_keep_type_text_and_requirement(make: Callable[..., PreviewClient]) -> None:
    client = make(small_jobs)
    with pytest.raises(SkyCalibrationError, match="^Expected a common FILTER.$") as caught:
        client.run(small("calibration:Expected a common FILTER."), JOB)
    assert caught.value.requirement == "filter"
    with pytest.raises(KeyError, match="nothing"):
        client.run(small("nothing"), JOB)


def test_an_error_that_cannot_be_sent_keeps_its_text(make: Callable[..., PreviewClient]) -> None:
    with pytest.raises(ValueError, match="^cannot travel$"):
        make(small_jobs).run(small("unsendable"), JOB)


# --- lost processes -----------------------------------------------------------------------


def test_a_killed_worker_is_replaced_once(
    make: Callable[..., PreviewClient], tmp_path: Path
) -> None:
    client = make(small_jobs)
    assert frame_text(client.run(small(f"die-once:{tmp_path / 'a'}"), JOB)) == "second try"
    assert client.available
    # A later loss is a new one.
    assert frame_text(client.run(small(f"die-once:{tmp_path / 'b'}"), JOB)) == "second try"


def test_two_jobs_that_lose_one_worker_count_once(
    make: Callable[..., PreviewClient], tmp_path: Path
) -> None:
    client = make(small_jobs)
    jobs = [Background(client, small(f"die-together:{tmp_path}")) for _ in range(2)]
    for job in jobs:
        job.finish()
        assert job.error is None
    assert client.available
    assert {frame_text(job.answer) for job in jobs} == {str(client.pid)}


def test_a_second_death_makes_it_unavailable(make: Callable[..., PreviewClient]) -> None:
    client = make(small_jobs)
    with pytest.raises(WorkerUnavailable):
        client.run(small("die"), JOB)
    assert not client.available and client.pid is None
    with pytest.raises(WorkerUnavailable):
        client.run(small("echo:x"), JOB)


def test_a_worker_that_cannot_start(make: Callable[..., PreviewClient]) -> None:
    client = make(cannot_start)
    client.start()
    with pytest.raises(WorkerUnavailable):
        client.run(small("echo:x"), JOB)
    assert not client.available


def test_a_worker_that_ends_while_idle_is_replaced(make: Callable[..., PreviewClient]) -> None:
    client = make(small_jobs)
    first = frame_text(client.run(small("pid"), JOB))
    process = client._process
    assert process is not None and process._process is not None
    process._process.kill()
    until(process.gone.is_set)
    assert frame_text(client.run(small("pid"), JOB)) != first
    assert client.available


def test_one_death_counts_once_while_its_files_are_removed(
    make: Callable[..., PreviewClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    client = make(small_jobs)
    first = frame_text(client.run(small("pid"), JOB))
    process = client._process
    assert process is not None and process._process is not None
    monkeypatch.setattr(preview_client, "remove_process_partials", lambda pid: time.sleep(1.0))
    process._process.kill()
    process._process.join()
    assert not process.gone.is_set()  # the next job still meets the dead process
    assert frame_text(client.run(small("pid"), JOB)) != first
    assert client.available


def test_files_that_cannot_be_removed_do_not_block_jobs(
    make: Callable[..., PreviewClient], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def refuse(pid: int) -> None:
        raise PermissionError("in use")

    monkeypatch.setattr(preview_client, "CANCEL_SECONDS", 0.5)
    monkeypatch.setattr(preview_client, "remove_process_partials", refuse)
    job = Background(make(small_jobs), small(f"die-once:{tmp_path / 'died'}"))
    job.wait(20.0)
    job.cancelled.set()  # frees a job that would wait for ever
    job.finish()
    assert job.answer is not None and frame_text(job.answer) == "second try"


def test_cancelled_grids_of_an_unknown_scene_end_at_once(
    make: Callable[..., PreviewClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(preview_client, "CANCEL_SECONDS", 3.0)  # then the process is ended
    client = make(small_jobs)
    pid = frame_text(client.run(small("pid"), JOB))
    answers = iter((False,))  # cancelled right after the request is sent
    context = JobContext(lambda: next(answers, True))
    request = GridsRequest("unknown", Region(0, 0, 8, 8), 1, cast(Any, object()))
    with pytest.raises(MosaicCancelled):
        client.run(request, context)
    assert frame_text(client.run(small("pid"), JOB)) == pid


def test_a_stuck_job_starts_no_process_while_closing(
    make: Callable[..., PreviewClient], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(preview_client, "CLOSE_SECONDS", 0.5)
    client = make(small_jobs)
    job = Background(client, small(f"stuck:{tmp_path / 'started'}"))
    until((tmp_path / "started").exists)
    process = client._process
    client.begin_close()
    job.cancelled.set()
    job.finish()
    assert isinstance(job.error, MosaicCancelled)
    assert client._process is process


def test_a_stuck_job_is_ended(
    make: Callable[..., PreviewClient], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(preview_client, "CANCEL_SECONDS", 0.5)
    client = make(small_jobs)
    job = Background(client, small(f"stuck:{tmp_path / 'started'}"))
    until((tmp_path / "started").exists)
    pid = client.pid
    assert pid is not None
    job.cancelled.set()
    job.finish()
    assert isinstance(job.error, MosaicCancelled) and not alive(pid)
    assert client.available
    assert frame_text(client.run(small("echo:next"), JOB)) == "next"


def test_off_is_unavailable(
    make: Callable[..., PreviewClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(WORKER_ENV, "off")
    client = make(small_jobs)
    client.start()
    assert not client.available and client._process is None


# --- closing ------------------------------------------------------------------------------


def test_close_leaves_no_process_and_no_partial(
    make: Callable[..., PreviewClient], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cache = tmp_path / "cache"
    monkeypatch.setenv(CACHE_ENV, str(cache))
    client = make(small_jobs)
    job = Background(client, small(f"partial:{tmp_path / 'started'}"))
    until((tmp_path / "started").exists)
    pid = client.pid
    assert pid is not None and len(list(cache.iterdir())) == 1
    other = partial_path(cache, "other")
    other.mkdir()
    started = time.monotonic()
    client.begin_close()
    job.cancelled.set()
    client.close()
    job.finish()
    assert time.monotonic() - started < 8
    assert isinstance(job.error, MosaicCancelled)
    assert not alive(pid) and list(cache.iterdir()) == [other]
    assert not client.available


def test_an_idle_worker_closes_at_once(make: Callable[..., PreviewClient]) -> None:
    client = make(small_jobs)
    pid = int(frame_text(client.run(small("pid"), JOB)))
    started = time.monotonic()
    client.close()
    assert time.monotonic() - started < 1.5 and not alive(pid)


def test_a_kept_window_gives_cancelled_jobs_their_time_again(
    make: Callable[..., PreviewClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    client = make(small_jobs)
    client.begin_close()
    client.cancel_close()
    assert client.available and not client._closing


def test_partials_of_other_processes_stay(tmp_path: Path) -> None:
    mine = [partial_path(tmp_path, "entry"), partial_path(tmp_path, "step", ".npz")]
    mine[0].mkdir()
    (mine[0] / "level2.pixels.npy").write_bytes(b"x")
    mine[1].write_bytes(b"x")
    pid = os.getpid()
    kept = [
        tmp_path / mine[0].name.replace(f".{pid}-", f".{pid}1-"),
        tmp_path / f"{'a' * 32}",
        tmp_path / f"{'b' * 32}.npz",
    ]
    for path in kept:
        path.write_bytes(b"x")
    remove_partials(tmp_path, pid)
    assert sorted(tmp_path.iterdir()) == sorted(kept)
    remove_partials(tmp_path / "missing", pid)


def test_the_worker_ends_when_the_window_dies(tmp_path: Path) -> None:
    note = tmp_path / "pid"
    folder = Path(window_that_dies.__file__).parent
    subprocess.run(
        [sys.executable, str(folder / "window_that_dies.py"), str(note)], timeout=60, check=False
    )
    pid = int(note.read_text("utf-8"))
    until(lambda: not alive(pid), 15)
