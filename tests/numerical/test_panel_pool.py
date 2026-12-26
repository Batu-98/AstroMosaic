"""Work on single panels in separate processes, with the same results as in this one."""

import os
import subprocess
import sys
import time
from collections.abc import Iterator
from multiprocessing import active_children, parent_process
from pathlib import Path
from threading import Event, Thread, Timer

import numpy as np
import pytest

from astromosaic.core.job import DEFAULT_JOB_CONTEXT, JobContext, MosaicCancelled
from astromosaic.core.resources import WORKERS_ENV
from astromosaic.pipeline import panel_pool as panel_pool_module
from astromosaic.pipeline.panel_pool import PanelPool, panel_pool


@pytest.fixture(autouse=True)
def _no_process_stays() -> Iterator[None]:
    yield
    assert not active_children()


def _where(context: JobContext, number: int) -> tuple[int, int]:
    context.check_cancelled()
    return number, os.getpid()


def _fails(context: JobContext) -> None:
    raise ValueError("This panel has no stars.")


def _dies(context: JobContext, number: int) -> int:
    if parent_process() is not None:
        os._exit(7)
    return number


def _waits(context: JobContext, started: Path) -> None:
    started.touch()
    while True:
        context.check_cancelled()
        time.sleep(0.01)


def test_results_come_in_order_from_other_processes() -> None:
    with panel_pool(DEFAULT_JOB_CONTEXT, 2) as pool:
        found = list(pool.map(_where, [(n,) for n in range(6)]))
    assert [number for number, _ in found] == list(range(6))
    assert os.getpid() not in {process for _, process in found}


def test_one_worker_stays_in_this_process(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(WORKERS_ENV, "1")
    with panel_pool(DEFAULT_JOB_CONTEXT) as pool:
        assert pool.workers == 1
        assert list(pool.map(_where, [(1,), (2,)])) == [(1, os.getpid()), (2, os.getpid())]


def test_a_limit_of_one_starts_no_process() -> None:
    with panel_pool(DEFAULT_JOB_CONTEXT, 4) as pool:
        assert list(pool.map(_where, [(1,), (2,)], limit=1)) == [(1, os.getpid()), (2, os.getpid())]


def test_an_error_of_the_work_reaches_the_caller() -> None:
    with panel_pool(DEFAULT_JOB_CONTEXT, 2) as pool, pytest.raises(ValueError, match="no stars"):
        pool.start(_fails).result()


def test_lost_processes_leave_the_work_to_this_one() -> None:
    with panel_pool(DEFAULT_JOB_CONTEXT, 2) as pool:
        assert list(pool.map(_dies, [(n,) for n in range(5)])) == list(range(5))
        assert pool.workers == 1


def test_processes_that_cannot_start_leave_the_work_to_this_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(*args: object, **options: object) -> None:
        raise OSError("no more processes")

    monkeypatch.setattr("astromosaic.pipeline.panel_pool.ProcessPoolExecutor.submit", refuse)
    with panel_pool(DEFAULT_JOB_CONTEXT, 2) as pool:
        assert list(pool.map(_where, [(1,), (2,)])) == [(1, os.getpid()), (2, os.getpid())]


def test_cancelling_stops_the_running_work(tmp_path: Path) -> None:
    cancelled = Event()
    started = tmp_path / "started"

    def is_cancelled() -> bool:
        if started.exists() and not timer.is_alive() and not cancelled.is_set():
            timer.start()
        return cancelled.is_set()

    timer = Timer(0.2, cancelled.set)
    with pytest.raises(MosaicCancelled), panel_pool(JobContext(is_cancelled), 2) as pool:
        waiting = pool.start(_waits, started)
        begun = time.monotonic()
        waiting.result()
    assert time.monotonic() - begun < 20


def test_work_not_needed_any_more_does_not_hold_the_end(tmp_path: Path) -> None:
    with panel_pool(DEFAULT_JOB_CONTEXT, 2) as pool:
        for number in range(8):
            pool.start(_waits, tmp_path / str(number))


def test_the_processes_end_with_a_killed_parent(tmp_path: Path) -> None:
    script = tmp_path / "parent.py"
    script.write_text(
        "import os, sys, time\n"
        "from pathlib import Path\n"
        "from astromosaic.core.job import DEFAULT_JOB_CONTEXT\n"
        "from astromosaic.pipeline.panel_pool import panel_pool\n"
        "def work(context, folder):\n"
        "    Path(folder, str(os.getpid())).touch()\n"
        "    while True:\n"
        "        Path(folder, str(os.getpid())).write_text(str(time.time()))\n"
        "        time.sleep(0.05)\n"
        "if __name__ == '__main__':\n"
        "    with panel_pool(DEFAULT_JOB_CONTEXT, 2) as pool:\n"
        "        jobs = [pool.start(work, sys.argv[1]) for _ in range(2)]\n"
        "        jobs[0].result()\n",
        encoding="utf-8",
    )
    folder = tmp_path / "workers"
    folder.mkdir()
    parent = subprocess.Popen([sys.executable, str(script), str(folder)])
    try:
        deadline = time.monotonic() + 60
        while len(list(folder.iterdir())) < 2:
            assert time.monotonic() < deadline and parent.poll() is None
            time.sleep(0.05)
    finally:
        parent.kill()
        parent.wait()
    deadline = time.monotonic() + 30
    while True:
        before = [path.read_text() for path in sorted(folder.iterdir())]
        time.sleep(1.0)
        if [path.read_text() for path in sorted(folder.iterdir())] == before:
            break
        assert time.monotonic() < deadline, "a worker outlived its parent"


def test_a_pool_without_processes_needs_no_scope() -> None:
    pool = PanelPool(DEFAULT_JOB_CONTEXT)
    assert pool.workers == 1 and pool.start(_where, 3).result() == (3, os.getpid())


def test_an_enhanced_panel_is_sent_by_its_files(tmp_path: Path) -> None:
    import pickle

    from astromosaic.pipeline.enhancement import EnhancedRaster, EnhancementRecord

    np.save(tmp_path / "pixels.npy", np.arange(1_000_000, dtype=np.float32).reshape(1000, 1000))
    np.save(tmp_path / "valid.npy", np.ones((1000, 1000), np.bool_))
    raster = EnhancedRaster(
        object.__new__(EnhancementRecord),
        np.load(tmp_path / "pixels.npy", mmap_mode="r"),
        np.load(tmp_path / "valid.npy", mmap_mode="r"),
    )
    pixels, valid = raster.pixels, raster.valid
    function, arguments = raster.__reduce__()
    assert len(pickle.dumps(arguments[1:])) < 2000
    opened = function(None, *arguments[1:])
    np.testing.assert_array_equal(opened.pixels, pixels)
    np.testing.assert_array_equal(opened.valid, valid)
    assert isinstance(opened.pixels, np.memmap)


def _dies_with_the_lock(context: JobContext) -> None:
    """End as a killed process would while it asks whether the job is over."""
    lock = getattr(getattr(panel_pool_module._closing, "_cond", None), "_lock", None)
    if lock is not None:
        lock.acquire()
    os._exit(7)


def test_a_process_lost_at_any_moment_does_not_block_the_end() -> None:
    def job() -> None:
        with panel_pool(DEFAULT_JOB_CONTEXT, 2) as pool:
            pool.start(_dies_with_the_lock)
            while pool._executor is not None and not pool._executor._broken:
                time.sleep(0.01)

    thread = Thread(target=job, daemon=True)
    thread.start()
    thread.join(20)
    assert not thread.is_alive()


def test_more_workers_than_windows_allows() -> None:
    with panel_pool(DEFAULT_JOB_CONTEXT, 100) as pool:
        assert 1 < pool.workers <= 61
        assert pool.start(_where, 1).result()[0] == 1


def test_a_pool_that_cannot_be_made_leaves_the_work_to_this_process(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fails(*args: object, **kwargs: object) -> None:
        raise OSError("no more handles")

    monkeypatch.setattr(panel_pool_module, "ProcessPoolExecutor", fails)
    with panel_pool(DEFAULT_JOB_CONTEXT, 2) as pool:
        assert list(pool.map(_where, [(1,), (2,)])) == [(1, os.getpid()), (2, os.getpid())]
