"""Entry points of test preview processes. They must not import the window's code.

Each replaces the work of the real process (`run_request`) with a small job that the
``band`` of a layer request selects.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np

from astromosaic.core import Region, Tile
from astromosaic.core.job import JobContext, MosaicCancelled
from astromosaic.io.partials import partial_path
from astromosaic.pipeline import preview_worker
from astromosaic.pipeline.gpu_scene import GpuDetail
from astromosaic.pipeline.mosaic import PreviewFrame, SkyCalibrationError
from astromosaic.pipeline.preview_request import (
    GridsRequest,
    LayerRequest,
    Request,
    run_request,
)


class Unsendable(ValueError):
    """Its constructor takes other arguments than it keeps, so it does not unpickle."""

    def __init__(self, first: str, second: str) -> None:
        super().__init__(f"{first} {second}")


def text_frame(text: str) -> PreviewFrame:
    """A frame that carries ``text``."""
    data = np.frombuffer(text.encode(), dtype=np.uint8).astype(np.float32)[None, :]
    region = Region(0, 0, data.shape[1], 1)
    return PreviewFrame(
        Tile(region, data, np.ones(data.shape, dtype=np.bool_)), (data.shape[1], 1), None, 0
    )


def frame_text(frame: object) -> str:
    assert isinstance(frame, PreviewFrame)
    return bytes(frame.tile.pixels[0].astype(np.uint8)).decode()


def _work(request: Request, context: JobContext, on_picture: Any = None) -> object:
    if isinstance(request, GridsRequest):
        assert request.scene is not None
        return GpuDetail(request.scene, request.step, request.window, ())
    assert isinstance(request, LayerRequest)
    name, _, argument = (request.band or "").partition(":")
    if name == "echo":
        return text_frame(argument)
    if name == "pid":
        return text_frame(str(os.getpid()))
    if name == "progress":
        assert context.on_stage is not None and context.on_progress is not None
        context.on_stage("counting")
        end = time.monotonic() + 0.4
        while time.monotonic() < end:
            context.on_progress(1, 1000)
        context.on_progress(1000, 1000)
        return text_frame("counted")
    if name == "until-cancelled":
        Path(argument).touch()
        while True:
            context.check_cancelled()
            time.sleep(0.01)
    if name == "stuck":
        Path(argument).touch()
        time.sleep(600)
    if name == "die":  # always
        os._exit(3)
    if name == "die-once":
        try:
            Path(argument).touch(exist_ok=False)
        except FileExistsError:
            return text_frame("second try")
        os._exit(3)
    if name == "die-together":  # once two jobs run and no process has died yet
        folder = Path(argument)
        if (folder / "died").exists():
            return text_frame(str(os.getpid()))
        (folder / f"job{time.monotonic_ns()}").touch()
        while len(list(folder.glob("job*"))) < 2:
            time.sleep(0.01)
        (folder / "died").touch()
        time.sleep(0.2)
        os._exit(3)
    if name == "partial":  # leaves an unfinished cache folder
        root = Path(os.environ["ASTROMOSAIC_DECODE_CACHE"])
        partial_path(root, "entry").mkdir(parents=True)
        Path(argument).touch()
        time.sleep(600)
    if name == "calibration":
        raise SkyCalibrationError("filter", argument)
    if name == "unsendable":
        raise Unsendable("cannot", "travel")
    if name == "cancelled":
        raise MosaicCancelled("The job was cancelled.")
    raise KeyError(name)


def _replace_work(work: Any) -> None:
    vars(preview_worker)["run_request"] = work


def small_jobs(connection: Any) -> None:
    _replace_work(_work)
    preview_worker.run_worker(connection)


def real_then_modules(connection: Any) -> None:
    """The real work; the band ``modules`` then lists what this process has imported."""
    real = run_request

    def work(request: Request, context: JobContext, on_picture: Any = None) -> object:
        if isinstance(request, LayerRequest) and request.band == "modules":
            return text_frame("\n".join(sorted(sys.modules)))
        return real(request, context, on_picture)

    _replace_work(work)
    preview_worker.run_worker(connection)


def slow_detail(connection: Any) -> None:
    """The real work, but native detail never ends."""
    real = run_request

    def work(request: Request, context: JobContext, on_picture: Any = None) -> object:
        if isinstance(request, LayerRequest) and request.band == "slow":
            while True:
                context.check_cancelled()
                time.sleep(0.01)
        return real(request, context, on_picture)

    _replace_work(work)
    preview_worker.run_worker(connection)


def cannot_start(connection: Any) -> None:
    raise SystemExit(5)


def calibration_error(connection: Any) -> None:
    def work(request: Request, context: JobContext, on_picture: Any = None) -> object:
        raise SkyCalibrationError("filter", "Expected a common FILTER.")

    _replace_work(work)
    preview_worker.run_worker(connection)
