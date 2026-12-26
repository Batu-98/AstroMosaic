"""The preview process: runs preview requests for the desktop window, without Qt.

Messages are tuples over one two-way connection. To this process: ``("run", job, request)``,
``("cancel", job)``, ``("opened", job)`` and ``("stop",)``. To the window: ``("ready",)``,
``("stage", job, text)``, ``("progress", job, done, total)``, ``("picture", job, frame,
scene_id, scene)``, ``("done", job, answer, scene_id, scene)``, ``("failed", job, error)``,
``("cancelled", job)`` and ``("unknown-scene", job)``.

A scene travels once per preview and without its pixels, which the window reads from the
same decode cache entries. The job keeps them open until the window has them.
"""

from __future__ import annotations

import os
import pickle
import signal
import sys
import traceback
from dataclasses import dataclass, field, replace
from pathlib import Path
from threading import Event, Lock, Thread
from time import monotonic
from typing import Any
from uuid import uuid4

from astromosaic.core.job import JobContext, MosaicCancelled
from astromosaic.core.resources import lower_process_priority
from astromosaic.geometry import WCS_LOCK
from astromosaic.io.decode_cache import default_decode_cache
from astromosaic.io.partials import remove_partials
from astromosaic.pipeline.gpu_scene import GpuDetail, GpuScene, without_pixels
from astromosaic.pipeline.mosaic import PreviewFrame
from astromosaic.pipeline.preview_request import GridsRequest, Request, run_request
from astromosaic.pipeline.step_store import default_step_store

if sys.platform == "win32":
    from multiprocessing.connection import PipeConnection as Connection
else:
    from multiprocessing.connection import Connection

STOP_SECONDS = 10.0  # for running jobs, once the window is gone
PROGRESS_SECONDS = 0.05

type Message = tuple[Any, ...]


def encode(message: Message) -> bytes:
    """``message`` as bytes. A WCS writes its header, which no other thread may use then."""
    with WCS_LOCK:
        return pickle.dumps(message, pickle.HIGHEST_PROTOCOL)


def remove_process_partials(pid: int) -> None:
    """Delete the unfinished cache files of an ended preview process."""
    cache = default_decode_cache()
    roots: set[Path | None] = {cache.root if cache is not None else None, default_step_store().root}
    for root in roots:
        if root is not None:
            remove_partials(root, pid)


def sendable_error(error: Exception) -> Exception:
    """``error``, or an error with its text that survives the way to the window."""
    try:
        copy = pickle.loads(pickle.dumps(error))
        if type(copy) is type(error) and str(copy) == str(error):
            return error
    except Exception:
        pass
    for kind in (OSError, ValueError, RuntimeError):
        if isinstance(error, kind):
            return kind(str(error))
    return RuntimeError(f"Unexpected job error ({type(error).__name__}).")


@dataclass(eq=False)
class _Job:
    number: int
    cancelled: Event = field(default_factory=Event)
    opened: Event = field(default_factory=Event)
    scene: GpuScene | None = None  # with pixels, while the job runs
    scene_id: str = ""


class _Worker:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection
        self._sending = Lock()
        self._lock = Lock()
        self._jobs: dict[int, _Job] = {}
        self._threads: list[Thread] = []
        self._scene: GpuScene | None = None  # the last one, without pixels

    def serve(self) -> None:
        """Read messages until the window stops this process or is gone; never sends a result."""
        self._send(("ready",))
        while True:
            try:
                message = self._connection.recv()
            except (EOFError, OSError):
                break
            if message[0] == "stop":
                break
            if message[0] == "run":
                job = _Job(message[1])
                thread = Thread(target=self._work, args=(job, message[2]), daemon=True)
                with self._lock:
                    self._jobs[job.number] = job
                self._threads = [item for item in self._threads if item.is_alive()] + [thread]
                thread.start()
                continue
            with self._lock:
                known = self._jobs.get(message[1])
            if known is not None:
                (known.cancelled if message[0] == "cancel" else known.opened).set()
        with self._lock:
            for job in self._jobs.values():
                job.cancelled.set()
        deadline = monotonic() + STOP_SECONDS
        for thread in self._threads:
            thread.join(max(0.0, deadline - monotonic()))

    def _send(self, message: Message) -> None:
        data = encode(message)
        try:
            with self._sending:
                self._connection.send_bytes(data)
        except OSError:
            pass  # the window is gone; the reading loop ends this process

    def _work(self, job: _Job, request: Request) -> None:
        number = job.number
        try:
            if isinstance(request, GridsRequest):
                request = replace(request, scene=self._known_scene(request))
                if request.scene is None:
                    self._send(("unknown-scene", number))
                    return
            answer = run_request(request, self._context(job), lambda f: self._picture(job, f))
            if isinstance(answer, GpuDetail):
                # The window has the scene; only its place in the answer must stay filled.
                bare = replace(answer.scene, panels=(), target=None)
                self._send(("done", number, replace(answer, scene=bare), "", None))
            else:
                self._send_frame("done", job, answer)
        except MosaicCancelled:
            self._send(("cancelled", number))
        except Exception as error:
            # Frames in the traceback hold open memory maps, which block the cache on Windows.
            traceback.clear_frames(error.__traceback__)
            self._send(("failed", number, sendable_error(error)))
        finally:
            job.scene = None
            with self._lock:
                if self._jobs.get(number) is job:  # not a second try under the same number
                    del self._jobs[number]

    def _known_scene(self, request: GridsRequest) -> GpuScene | None:
        with self._lock:
            if request.scene is not None:
                self._scene = request.scene
            known = self._scene
        return known if known is not None and known.scene_id == request.scene_id else None

    def _context(self, job: _Job) -> JobContext:
        last = 0.0
        lock = Lock()

        def progress(done: int, total: int) -> None:
            nonlocal last
            with lock:
                now = monotonic()
                if done != total and now - last < PROGRESS_SECONDS:
                    return
                last = now
            self._send(("progress", job.number, done, total))

        return JobContext(
            job.cancelled.is_set,
            progress,
            on_stage=lambda text: self._send(("stage", job.number, text)),
        )

    def _picture(self, job: _Job, frame: PreviewFrame) -> None:
        self._send_frame("picture", job, frame)
        if job.cancelled.is_set():
            raise MosaicCancelled("The job was cancelled.")

    def _send_frame(self, kind: str, job: _Job, frame: PreviewFrame) -> None:
        """Send ``frame``; a scene the window does not have waits until it is opened there."""
        scene, new = frame.gpu_scene, None
        if scene is not None and scene is not job.scene:
            job.scene, job.scene_id = scene, uuid4().hex
            job.opened.clear()
            new = replace(without_pixels(scene), scene_id=job.scene_id)
            with self._lock:
                self._scene = new
        name = job.scene_id if scene is not None else ""
        # The window does not use the WCS of the frame.
        self._send((kind, job.number, replace(frame, gpu_scene=None, output_wcs=None), name, new))
        while new is not None and not job.opened.wait(0.05) and not job.cancelled.is_set():
            pass


def run_worker(connection: Connection) -> None:
    """The entry point of the preview process; it does not return."""
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # the window ends this process
    lower_process_priority()
    try:
        _Worker(connection).serve()
        remove_process_partials(os.getpid())
    finally:
        os._exit(0)  # a step that cannot be interrupted must not keep the process
