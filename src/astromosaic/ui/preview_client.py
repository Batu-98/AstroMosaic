"""The window's side of the preview process (`pipeline.preview_worker`), without Qt.

`PreviewClient.run` works in the calling job thread. It takes the place of `run_request`: the
same request gives the same pictures and the same answer. When a process ends during a job,
the job runs once more in a new one. When that fails too, `WorkerUnavailable` tells the
caller to do the work itself, and the client stays off.
"""

from __future__ import annotations

import logging
import os
import pickle
import sys
from collections.abc import Callable
from dataclasses import dataclass, replace
from itertools import count
from multiprocessing import get_context
from multiprocessing.connection import wait
from multiprocessing.context import SpawnProcess
from queue import Empty, SimpleQueue
from threading import Event, Lock, Thread
from time import monotonic
from uuid import uuid4

from astromosaic.core.job import JobContext, MosaicCancelled
from astromosaic.io.decode_cache import default_decode_cache
from astromosaic.pipeline.gpu_scene import GpuDetail, GpuScene, open_scene, without_pixels
from astromosaic.pipeline.mosaic import PreviewFrame
from astromosaic.pipeline.preview_request import Answer, GridsRequest, Picture, Request
from astromosaic.pipeline.preview_worker import (
    Message,
    encode,
    remove_process_partials,
    run_worker,
)

if sys.platform == "win32":
    from multiprocessing.connection import PipeConnection as Connection
else:
    from multiprocessing.connection import Connection

WORKER_ENV = "ASTROMOSAIC_PREVIEW_WORKER"
START_SECONDS = 60.0  # until a new process answers
CANCEL_SECONDS = 60.0  # some steps, such as developing a RAW file, cannot be interrupted
CLOSE_SECONDS = 2.0
END_SECONDS = 10.0  # for a killed process to be gone
_POLL_SECONDS = 0.05
_OFF = frozenset({"off", "0", "false", "no"})
_LOST: Message = ("lost",)

_log = logging.getLogger(__name__)


class WorkerUnavailable(RuntimeError):
    """The preview process does not work; the caller does the work itself."""


class _Lost(Exception):
    """The process ended before it answered."""


class _SceneGone(Exception):
    """The window could not open the cache files of a scene."""


def _kill(process: SpawnProcess) -> None:
    try:
        process.kill()
    except OSError:  # Windows refuses while the process is just ending
        pass


class _Process:
    """One preview process: its life, its messages and the jobs that wait for them."""

    def __init__(self, entry: Callable[[Connection], None]) -> None:
        self.ready = Event()
        self.gone = Event()  # ended, and its unfinished files are deleted
        self.ended_here = False  # by the window, not by a failure
        self.pid: int | None = None
        self._entry = entry
        self._process: SpawnProcess | None = None
        self._connection: Connection | None = None
        self._lock = Lock()
        self._sending = Lock()
        self._queues: dict[int, SimpleQueue[Message]] = {}
        Thread(target=self._live, name="preview process", daemon=True).start()

    def listen(self, job: int) -> SimpleQueue[Message]:
        queue: SimpleQueue[Message] = SimpleQueue()
        with self._lock:
            self._queues[job] = queue
            if self.gone.is_set():
                queue.put(_LOST)
        return queue

    def forget(self, job: int) -> None:
        with self._lock:
            self._queues.pop(job, None)

    def send(self, message: Message) -> None:
        data = encode(message)
        connection = self._connection
        try:
            if connection is None:
                raise OSError("The process has not started.")
            with self._sending:
                connection.send_bytes(data)
        except OSError as error:
            raise _Lost from error

    def stop(self, seconds: float) -> None:
        """Ask the process to end, and end it when it does not within ``seconds``."""
        self.ended_here = True
        # A process that does not read would block this message, so another thread sends it.
        Thread(target=self._ask_to_stop, daemon=True).start()
        if not self.gone.wait(seconds):
            self.end()

    def end(self, *, failed: bool = False) -> None:
        self.ended_here = not failed
        with self._lock:
            process = self._process
        if process is not None:
            _kill(process)
        self.gone.wait(END_SECONDS)

    def _ask_to_stop(self) -> None:
        try:
            self.send(("stop",))
        except _Lost:
            pass

    def _live(self) -> None:
        process = connection = None
        try:
            spawn = get_context("spawn")
            connection, theirs = spawn.Pipe()
            with theirs:
                process = spawn.Process(
                    target=self._entry, args=(theirs,), name="AstroMosaic preview", daemon=True
                )
                process.start()
            with self._lock:
                self._process, self._connection, self.pid = process, connection, process.pid
            if self.ended_here:
                _kill(process)
            self._read(connection, process)
        except Exception as error:
            _log.info("The preview process ended (%s).", type(error).__name__)
        finally:
            try:
                if process is not None and process.pid is not None:
                    process.join(0.5)
                    if process.is_alive():
                        _kill(process)
                        process.join(5.0)
                if connection is not None:
                    with self._sending:  # a message on its way fails, as its reader has ended
                        connection.close()
                if process is not None and process.pid is not None:
                    remove_process_partials(process.pid)
            except Exception as error:
                _log.warning("The preview process left files behind (%s).", type(error).__name__)
            finally:
                with self._lock:
                    self.gone.set()
                    for queue in self._queues.values():
                        queue.put(_LOST)

    def _read(self, connection: Connection, process: SpawnProcess) -> None:
        """Pass messages on until the process ends; this thread never sends."""
        while True:
            if connection not in wait([connection, process.sentinel]) and not connection.poll():
                return  # ended, and every message is read
            message = pickle.loads(connection.recv_bytes())
            if message[0] == "ready":
                self.ready.set()
                continue
            with self._lock:
                queue = self._queues.get(message[1])
            if queue is not None:
                queue.put(message)


@dataclass(slots=True)
class _Progress:
    """What a job has reached over all its tries."""

    pictures: int = 0  # already shown, so a second try does not show them again


class PreviewClient:
    """Runs preview requests in one lasting process."""

    def __init__(self, entry: Callable[[Connection], None] = run_worker) -> None:
        self._entry = entry
        self._lock = Lock()
        self._process: _Process | None = None
        self._jobs = count(1)
        self._failed = False
        self._closing = False
        self._closed = False

    @property
    def available(self) -> bool:
        off = os.environ.get(WORKER_ENV, "").strip().lower() in _OFF
        return not (off or self._failed or self._closed)

    @property
    def pid(self) -> int | None:
        """The running process, once it has started."""
        process = self._process
        return process.pid if process is not None and not process.gone.is_set() else None

    def start(self) -> None:
        """Start the process ahead of the first job; returns at once."""
        try:
            self._current()
        except WorkerUnavailable:
            pass

    def begin_close(self) -> None:
        """The window wants to close: cancelled jobs get only a short time to end."""
        self._closing = True

    def cancel_close(self) -> None:
        self._closing = False

    def close(self) -> None:
        """End the process and delete what it left unfinished."""
        with self._lock:
            self._closed = True
            process = self._process
        if process is not None:
            process.stop(CLOSE_SECONDS)

    def run(
        self, request: Request, context: JobContext, on_picture: Picture | None = None
    ) -> Answer:
        """The answer of `run_request`, computed in the preview process."""
        progress = _Progress()
        lost = unopened = 0
        while True:
            context.check_cancelled()
            process = self._current()
            try:
                return self._try(process, request, context, on_picture, progress)
            except _Lost:
                process.gone.wait(END_SECONDS)  # else the next try meets the same process
                context.check_cancelled()
                lost += not process.ended_here
            except _SceneGone:
                unopened += 1
            if lost > 1 or unopened > 1:
                self._give_up(process)

    def _current(self) -> _Process:
        """The process for a new job: a new one when none runs."""
        with self._lock:
            if not self.available:
                raise WorkerUnavailable("The preview process is off.")
            process = self._process
            if process is None or process.gone.is_set() or process.ended_here:
                process = self._process = _Process(self._entry)
            return process

    def _give_up(self, process: _Process) -> None:
        self._failed = True
        process.end()
        raise WorkerUnavailable("The preview process stopped twice.")

    def _try(
        self,
        process: _Process,
        request: Request,
        context: JobContext,
        on_picture: Picture | None,
        progress: _Progress,
    ) -> Answer:
        self._wait_until_ready(process, context)
        job = next(self._jobs)
        queue = process.listen(job)
        answered = False
        try:
            process.send(("run", job, _without_known_scene(request)))
            cancelled_at: float | None = None
            shown = 0
            scene: GpuScene | None = None
            while True:
                if cancelled_at is None and context.is_cancelled is not None:
                    if context.is_cancelled():
                        process.send(("cancel", job))
                        cancelled_at = monotonic()
                if cancelled_at is not None:
                    limit = CLOSE_SECONDS if self._closing else CANCEL_SECONDS
                    if monotonic() - cancelled_at > limit:
                        process.end()
                        if not self._closing:
                            self.start()
                        raise MosaicCancelled("The job was cancelled.")
                try:
                    message = queue.get(timeout=_POLL_SECONDS)
                except Empty:
                    continue
                kind = message[0]
                if kind == "lost":
                    raise _Lost
                answered = kind in ("done", "failed", "cancelled", "unknown-scene")
                if kind == "cancelled" or (cancelled_at is not None and answered):
                    raise MosaicCancelled("The job was cancelled.")
                if cancelled_at is not None:
                    continue
                if kind == "failed":
                    raise message[2]
                if kind == "stage" and context.on_stage is not None:
                    context.on_stage(message[2])
                elif kind == "progress" and context.on_progress is not None:
                    context.on_progress(message[2], message[3])
                elif kind == "unknown-scene":
                    answered = False
                    process.send(("run", job, _with_scene(request)))
                elif kind in ("picture", "done"):
                    _, _, answer, scene_id, sent = message
                    if sent is not None:
                        answered = False  # until the process hears that the files are open
                        scene = _open(sent)
                        process.send(("opened", job))
                        answered = kind == "done"
                    if isinstance(answer, GpuDetail):
                        assert isinstance(request, GridsRequest) and request.scene is not None
                        return replace(answer, scene=request.scene)
                    frame: PreviewFrame = replace(answer, gpu_scene=scene if scene_id else None)
                    if kind == "done":
                        return frame
                    shown += 1
                    if on_picture is not None and shown > progress.pictures:
                        on_picture(frame)
                        progress.pictures = shown
        finally:
            process.forget(job)
            if not answered:
                try:
                    process.send(("cancel", job))
                except _Lost:
                    pass

    def _wait_until_ready(self, process: _Process, context: JobContext) -> None:
        deadline = monotonic() + START_SECONDS
        while not process.ready.wait(_POLL_SECONDS):
            context.check_cancelled()
            if process.gone.is_set():
                raise _Lost
            if monotonic() > deadline:
                process.end(failed=True)
                raise _Lost


def _without_known_scene(request: Request) -> Request:
    """The request with the scene's name alone, when the process gave it one."""
    if not isinstance(request, GridsRequest):
        return request
    return replace(request, scene=None) if request.scene_id else _with_scene(request)


def _with_scene(request: Request) -> Request:
    assert isinstance(request, GridsRequest) and request.scene is not None
    name = request.scene_id or uuid4().hex
    scene = replace(without_pixels(request.scene), scene_id=name)
    return replace(request, scene_id=name, scene=scene)


def _open(scene: GpuScene) -> GpuScene:
    cache = default_decode_cache()
    if cache is None:
        raise _SceneGone
    try:
        return open_scene(scene, cache.root)
    except (OSError, ValueError) as error:
        raise _SceneGone from error
