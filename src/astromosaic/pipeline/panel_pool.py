"""Run work on single panels in separate processes, with the same results as in this one.

Star detection and matching hold the interpreter lock, so threads do not make them faster.
A ``PanelPool`` starts processes when the first work arrives and shares them between the
steps of one job. The caller sees no difference: work that no process can take runs in the
caller's process when its result is asked for. That is the case with one worker, when the
processes cannot start and after one of them was lost.

The functions must be importable, take the job context first and depend only on their
arguments, so that neither the number of workers nor their speed changes a result.
"""

from __future__ import annotations

import ctypes
import logging
import os
import signal
from collections import deque
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import Future, ProcessPoolExecutor, wait
from concurrent.futures.process import BrokenProcessPool
from contextlib import contextmanager
from multiprocessing import get_context, parent_process
from threading import Thread
from typing import Any, Concatenate

from astromosaic.core.job import JobContext
from astromosaic.core.resources import cpu_workers, lower_process_priority

_POLL_SECONDS = 0.05
_MOST_WORKERS = 61  # the limit of ProcessPoolExecutor on Windows
_log = logging.getLogger(__name__)
# In a worker: true when the job is cancelled or over. Shared memory without a lock, because
# a worker that ends while it holds a lock would block the caller for good.
_closing: ctypes.c_bool | None = None


class Waiting[T]:
    """A result that a process computes, or this one when it is asked for."""

    def __init__(
        self,
        pool: PanelPool,
        function: Callable[..., T],
        arguments: tuple[Any, ...],
        future: Future[T] | None,
    ) -> None:
        self._pool = pool
        self._function = function
        self._arguments = arguments
        self._future = future

    def result(self) -> T:
        context, future = self._pool.context, self._future
        if future is not None:
            while not wait((future,), timeout=_POLL_SECONDS).done:
                context.check_cancelled()
            try:
                return future.result()
            except BrokenProcessPool as error:
                self._pool.lost(error)
        context.check_cancelled()
        return self._function(context, *self._arguments)


class PanelPool:
    """Processes for the panels of one job; without an executor all work stays here."""

    def __init__(
        self, context: JobContext, workers: int = 1, executor: ProcessPoolExecutor | None = None
    ) -> None:
        # Progress and stages belong to the whole job, which its own thread reports.
        self.context = JobContext(context.is_cancelled, checkpoint=context.checkpoint)
        self._workers = workers
        self._executor = executor

    @property
    def workers(self) -> int:
        """How many results can be computed at once; 1 without processes."""
        return 1 if self._executor is None else self._workers

    def start[**P, T](
        self, function: Callable[Concatenate[JobContext, P], T], *args: P.args, **kwargs: P.kwargs
    ) -> Waiting[T]:
        """Begin ``function`` in a process; without processes it runs in ``result``."""
        assert not kwargs, "Pass the arguments of panel work by position."
        future = None
        if self._executor is not None:
            try:
                future = self._executor.submit(_work, function, args)
            except (OSError, RuntimeError) as error:  # also a pool that broke in between
                self.lost(error)
        return Waiting(self, function, args, future)

    def map[*A, T](
        self,
        function: Callable[[JobContext, *A], T],
        jobs: Iterable[tuple[*A]],
        *,
        limit: int | None = None,
    ) -> Iterator[T]:
        """The results of ``jobs`` in their order, with at most ``limit`` computed at once."""
        ahead = self.workers if limit is None else min(limit, self.workers)
        if ahead < 2:
            for arguments in jobs:
                yield Waiting(self, function, arguments, None).result()
            return
        waiting: deque[Waiting[T]] = deque()
        for arguments in jobs:
            waiting.append(self.start(function, *arguments))
            if len(waiting) >= ahead:
                yield waiting.popleft().result()
        while waiting:
            yield waiting.popleft().result()

    def lost(self, error: Exception) -> None:
        """Go on without processes after one could not start or ended early."""
        if self._executor is not None:
            _log.warning(
                "The processes for panel work are not available (%s); going on without them.",
                type(error).__name__,
            )
            self._executor = None


@contextmanager
def panel_pool(context: JobContext, workers: int | None = None) -> Iterator[PanelPool]:
    """A pool for one job, with ``ASTROMOSAIC_RENDER_WORKERS`` processes at most.

    No process starts before the first work, and none is left at the end: work whose result
    was not asked for is given up.
    """
    count = min(cpu_workers() if workers is None else workers, _MOST_WORKERS)
    if count < 2:
        yield PanelPool(context)
        return
    spawn = get_context("spawn")
    try:
        closing = spawn.RawValue(ctypes.c_bool, False)
        executor = ProcessPoolExecutor(
            count, mp_context=spawn, initializer=_begin_worker, initargs=(closing,)
        )
    except (OSError, RuntimeError, ValueError) as error:
        _log.warning("Panel work runs without processes (%s).", type(error).__name__)
        yield PanelPool(context)
        return
    try:
        yield PanelPool(context, count, executor)
    finally:
        closing.value = True
        executor.shutdown(wait=True, cancel_futures=True)


def _begin_worker(closing: ctypes.c_bool) -> None:
    global _closing
    _closing = closing
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # the job's own process ends this one
    lower_process_priority()
    Thread(target=_end_with_parent, name="astromosaic-parent-watch", daemon=True).start()


def _end_with_parent() -> None:
    parent = parent_process()
    if parent is not None:
        parent.join()
        os._exit(1)


def _is_over() -> bool:
    return _closing is not None and _closing.value


def _work[T](function: Callable[..., T], arguments: tuple[Any, ...]) -> T:
    context = JobContext(_is_over)
    context.check_cancelled()  # queued work of a job that is over
    return function(context, *arguments)
