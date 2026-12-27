"""Cancellation and progress shared by headless jobs."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path


class MosaicCancelled(RuntimeError):
    """The job was cancelled before publishing its result."""


@dataclass(frozen=True, slots=True)
class JobContext:
    is_cancelled: Callable[[], bool] | None = None
    on_progress: Callable[[int, int], None] | None = None
    checkpoint: Callable[[], None] | None = None
    on_cleanup: Callable[[float], None] | None = None
    on_stage: Callable[[str], None] | None = None
    split_export: bool = False  # a large CPU export may use several processes
    star_catalog: Path | None = None  # the user's catalog folder; None searches the defaults

    def check_cancelled(self) -> None:
        if self.is_cancelled is not None and self.is_cancelled():
            raise MosaicCancelled("The job was cancelled.")
        if self.checkpoint is not None:
            self.checkpoint()


DEFAULT_JOB_CONTEXT = JobContext()
