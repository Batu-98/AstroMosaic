"""Render the tiles of a large export in several processes (ADR 0053).

The tile renderer holds the interpreter lock for part of its work, so threads of one process
do not use more than about five cores. ``process_tiles`` gives the tiles to a few processes
with some threads each. They render with the prepared panels of the caller: nothing is
fitted or measured again, so the pixels equal those of one process.

The panels travel once. Arrays in memory go to one shared block that the processes only
read, arrays in files are mapped again, and panel files are opened again and compared with
their fingerprint. The caller writes the file; it alone reports progress.
"""

from __future__ import annotations

import ctypes
import io
import logging
import mmap
import pickle
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from dataclasses import dataclass, fields
from multiprocessing import get_context
from multiprocessing.connection import Connection, wait
from multiprocessing.context import SpawnProcess
from multiprocessing.shared_memory import SharedMemory
from pathlib import Path
from threading import Lock
from typing import TYPE_CHECKING, Any

import numpy as np
from astropy.wcs import WCS
from numpy.typing import NDArray

from astromosaic.core import Region
from astromosaic.core.job import JobContext, MosaicCancelled
from astromosaic.core.resources import available_memory_bytes, prefer_performance_cores
from astromosaic.io.decode_cache import CachedPanelSource
from astromosaic.io.fits import FitsTileSource, open_fits_panel
from astromosaic.io.raw_source import RawTileSource
from astromosaic.io.tiff import TiffTileSource, open_tiff_panel
from astromosaic.io.xisf import XisfTileSource, open_xisf_panel
from astromosaic.pipeline.panel_pool import _begin_worker, _is_over

if TYPE_CHECKING:
    from astromosaic.pipeline.mosaic import _RenderedTile, _TileRenderer

PROCESSES = 4
MIN_THREADS = 3  # with fewer threads for each process, one process renders the export
# The tile side. Windows maps new memory for every array from about 508 KiB and clears it, which
# cost a quarter of the time. A plane of float64 with the halo of the layer blend stays below
# that. One process keeps larger tiles and blocks: its threads would wait for the interpreter
# lock more.
TILE = 240
CHUNK_PIXELS = 1 << 14  # output pixels blended at a time
MIN_PIXELS = 24_000_000  # a smaller export ends before the processes pay off
_PROCESS_BYTES = 400 * 1024**2  # the libraries and working state of one process
_POLL_SECONDS = 0.05
_END_SECONDS = 5.0
_ALIGNMENT = 64
_log = logging.getLogger(__name__)

type _Span = tuple[int, int]
type _FileSource = FitsTileSource | TiffTileSource | XisfTileSource


class ProcessesLost(RuntimeError):
    """The processes cannot render the rest of the tiles; the caller's process can."""


def thread_shares(threads: int) -> tuple[int, ...]:
    """How many threads each process gets of ``threads``; empty to stay in one process."""
    each, rest = divmod(threads, PROCESSES)
    if each < MIN_THREADS:
        return ()
    return tuple(each + (number < rest) for number in range(PROCESSES))


def process_tiles(
    regions: Sequence[Region],
    render_tile: _TileRenderer,
    job_limit: int,
    shares: Sequence[int],
    context: JobContext,
    peaks: list[int],
) -> Iterator[_RenderedTile]:
    """Render ``regions`` in ``len(shares)`` processes and yield the tiles in their order.

    Each of the ``sum(shares)`` threads works within ``job_limit`` bytes. An error of a tile
    is raised in its turn, as in one process. `ProcessesLost` tells that no further region
    will come: every tile of the regions before it was yielded, and none of those after it.
    """
    with _Crew(render_tile, job_limit, shares) as crew:
        # Enough for every thread to have its next tile while the caller writes.
        ahead = 2 * sum(shares)
        done: dict[int, tuple[list[_RenderedTile], int] | Exception] = {}
        sent = 0
        for number in range(len(regions)):
            while number not in done:
                context.check_cancelled()
                while sent < min(len(regions), number + ahead) and crew.give(sent, regions[sent]):
                    sent += 1
                done.update(crew.take())
            result = done.pop(number)
            if isinstance(result, Exception):
                raise result
            tiles, peak = result
            peaks.append(peak)
            for tile in tiles:
                context.check_cancelled()
                yield tile


@dataclass(slots=True)
class _Member:
    process: SpawnProcess
    connection: Any  # a Connection; a PipeConnection on Windows
    threads: int
    waiting: int = 0


class _Crew:
    """The processes of one export and the shared block of its panels."""

    def __init__(
        self, render_tile: _TileRenderer, job_limit: int, shares: Sequence[int]
    ) -> None:
        self._members: list[_Member] = []
        self._block: SharedMemory | None = None
        spawn = get_context("spawn")
        try:
            self._closing = spawn.RawValue(ctypes.c_bool, False)
            needed = len(shares) * _PROCESS_BYTES + sum(shares) * job_limit
            free = available_memory_bytes()
            if free is not None and free < needed:
                raise MemoryError("too little free memory")
            self._block, spans = _share(render_tile)
            for threads in shares:
                ours, theirs = spawn.Pipe()
                process = spawn.Process(
                    target=_serve,
                    args=(theirs, self._closing, self._block.name, spans, threads, job_limit),
                    name="astromosaic-export",
                )
                try:
                    process.start()
                except BaseException:
                    ours.close()
                    raise
                finally:
                    theirs.close()
                self._members.append(_Member(process, ours, threads))
        except BaseException as error:
            self._end()
            if not isinstance(error, Exception):
                raise
            # A panel object may refuse to be sent in any way.
            raise ProcessesLost(f"{type(error).__name__}: {error}") from error

    def __enter__(self) -> _Crew:
        return self

    def __exit__(self, *_: object) -> None:
        self._end()

    def give(self, number: int, region: Region) -> bool:
        """Send a tile to the process with the shortest queue; false when all are full."""
        member = min(self._members, key=lambda member: member.waiting / member.threads)
        if member.waiting >= 2 * member.threads:
            return False
        try:
            member.connection.send((number, region))
        except OSError as error:
            raise ProcessesLost("a process ended early") from error
        member.waiting += 1
        return True

    def take(self) -> dict[int, tuple[list[_RenderedTile], int] | Exception]:
        """The results that are ready, after a short wait for the first one."""
        ready = set(wait([member.connection for member in self._members], _POLL_SECONDS))
        results = {}
        for member in self._members:
            if member.connection not in ready:
                continue
            try:
                number, result = _receive(member.connection)
            except (EOFError, OSError) as error:
                raise ProcessesLost("a process ended early") from error
            if number < 0:
                raise ProcessesLost(str(result))
            member.waiting -= 1
            results[number] = result
        return results

    def _end(self) -> None:
        if self._members:
            self._closing.value = True
        for member in self._members:
            member.connection.close()  # ends a process that waits for a tile or sends one
        for member in self._members:
            member.process.join(_END_SECONDS)
            if member.process.is_alive():  # it only reads, so nothing is left half done
                member.process.terminate()
                member.process.join()
            member.process.close()
        self._members = []
        if self._block is not None:
            self._block.close()
            self._block.unlink()
            self._block = None


def _serve(
    connection: Connection, closing: ctypes.c_bool, block_name: str, spans: Sequence[_Span],
    threads: int, job_limit: int,
) -> None:
    """The main function of a process: render the tiles that arrive until the caller is done."""
    _begin_worker(closing)
    prefer_performance_cores()
    from astromosaic.pipeline import mosaic
    from astromosaic.pipeline.mosaic import _fit_tile, _WorkingBudget

    mosaic._CHUNK_PIXELS = CHUNK_PIXELS  # in this process only

    sending = Lock()
    context = JobContext(_is_over)
    # The arrays of the panels lie in the block, so only the end of the process unmaps it.
    block = SharedMemory(block_name, track=False)
    block.close = lambda: None  # type: ignore[method-assign]  # also called when it is deleted
    try:
        render_tile = _load(block, spans)
    except Exception as error:
        try:
            _send(connection, sending, -1, f"{type(error).__name__}: {error}")
        except OSError:
            pass  # another process failed first and the caller is done
        connection.close()
        return

    def job(number: int, region: Region) -> None:
        try:
            budget = _WorkingBudget(job_limit)
            tiles = list(_fit_tile(region, render_tile, budget, context, (1.0, 1.0)))
            result: object = (tiles, budget.peak)
        except MosaicCancelled:
            return
        except Exception as error:
            result = _sendable(error)
        try:
            _send(connection, sending, number, result)
        except OSError:
            pass  # the caller is gone or done

    with ThreadPoolExecutor(threads, thread_name_prefix="astromosaic-tile") as pool:
        while True:
            try:
                number, region = connection.recv()
            except (EOFError, OSError):
                break
            pool.submit(job, number, region)
        pool.shutdown(wait=True, cancel_futures=True)


def _sendable(error: Exception) -> Exception:
    try:
        pickle.loads(pickle.dumps(error))
    except Exception:
        return RuntimeError(f"{type(error).__name__}: {error}")
    return error


# A result is one message with its pickle and the sizes of its arrays, then one per array.


def _send(connection: Connection, sending: Lock, number: int, result: object) -> None:
    buffers: list[pickle.PickleBuffer] = []
    body = pickle.dumps((number, result), 5, buffer_callback=buffers.append)
    raw = [buffer.raw() for buffer in buffers]
    with sending:
        connection.send((body, [part.nbytes for part in raw]))
        for part in raw:
            if part.nbytes:
                connection.send_bytes(part)


def _receive(connection: Connection) -> tuple[int, Any]:
    body, sizes = connection.recv()
    buffers = [bytearray(size) for size in sizes]  # the writer changes tiles in place
    for buffer in buffers:
        if buffer:
            connection.recv_bytes_into(buffer)
    number, result = pickle.loads(body, buffers=buffers)
    return number, result


def _share(render_tile: _TileRenderer) -> tuple[SharedMemory, list[_Span]]:
    """Pickle the renderer with its panels into a shared block: the pickle, then its arrays."""
    stream, buffers = io.BytesIO(), list[pickle.PickleBuffer]()
    _PanelPickler(stream, 5, buffer_callback=buffers.append).dump(render_tile)
    parts = [stream.getbuffer(), *(buffer.raw() for buffer in buffers)]
    spans, size = [], 0
    for part in parts:
        spans.append((size, part.nbytes))
        size += -(-part.nbytes // _ALIGNMENT) * _ALIGNMENT
    block = SharedMemory(create=True, size=max(1, size))
    target = np.ndarray(block.size, np.uint8, block.buf)
    for (start, length), part in zip(spans, parts, strict=True):
        if length:
            target[start : start + length] = np.frombuffer(part, np.uint8)
    return block, spans


def _load(block: SharedMemory, spans: Sequence[_Span]) -> _TileRenderer:
    assert block.buf is not None
    view = block.buf.toreadonly()
    body, *arrays = (view[start : start + length] for start, length in spans)
    renderer: _TileRenderer = pickle.loads(body, buffers=arrays)
    return renderer


class _PanelPickler(pickle.Pickler):
    """Sends panel sources by their files, and leaves out what rendering tiles never reads."""

    def reducer_override(self, value: Any) -> Any:
        from astromosaic.pipeline.mosaic import _Panel

        if isinstance(value, np.memmap):
            return _reduce_mapped(value)
        if isinstance(value, _Panel):
            skipped = ("native", "ground")  # for the viewer and for the decode cache
            return _Panel, tuple(
                None if field.name in skipped else getattr(value, field.name)
                for field in fields(value)
            )
        if isinstance(value, CachedPanelSource) and not value.pyramid:
            return CachedPanelSource, (value.original, (), value.key)
        if isinstance(value, WCS):
            return _rebuild_wcs, (value.__reduce__(), _wcs_numbers(value))
        if isinstance(value, RawTileSource):
            value._pixels()  # develops now what is not developed, once for all processes
            # The caller's process owns, and deletes, a temporary development.
            return _restore, (RawTileSource, {**vars(value), "_temporary": None})
        for kind, (_, name_of, own) in _FILES.items():
            if type(value) is kind:
                state = {k: v for k, v in vars(value).items() if k not in own}
                return _reopen, (kind, Path(name_of(value)).absolute(), state)
        return NotImplemented


# How each file source is opened, where its path is, and which attributes hold the open file.
_FILES: dict[type, tuple[Callable[..., Any], Callable[[Any], str], tuple[str, ...]]] = {
    FitsTileSource: (
        lambda path, limit: open_fits_panel(path, max_tile_bytes=limit, memmap=False),
        lambda source: source._hdu.fileinfo()["file"].name,
        ("_hdu", "_coverage"),
    ),
    TiffTileSource: (
        lambda path, limit: open_tiff_panel(path, max_tile_bytes=limit),
        lambda source: source._science.stream.name,
        ("_science", "_coverage"),
    ),
    XisfTileSource: (
        lambda path, limit: open_xisf_panel(path, max_tile_bytes=limit),
        lambda source: source._stream.name,
        ("_stream", "_science", "_coverage"),
    ),
}
_open_files = ExitStack()  # in an export process: the panel files, open until it ends


def _reopen(kind: type[_FileSource], path: Path, state: dict[str, Any]) -> _FileSource:
    source: _FileSource = _open_files.enter_context(
        _FILES[kind][0](path, state["_max_tile_bytes"])
    )
    if source.descriptor.fingerprint != state["descriptor"].fingerprint:
        raise ValueError(f"{path.name} changed during the export.")
    vars(source).update(state)
    return source


def _restore[T](kind: type[T], state: dict[str, Any]) -> T:
    value = kind.__new__(kind)
    vars(value).update(state)
    return value


def _wcs_numbers(wcs: WCS) -> dict[str, Any]:
    """The numbers of the core projection, which astropy sends as rounded header text."""
    if wcs.wcs.has_crota():  # an old form whose matrix is not among the numbers below
        raise pickle.PicklingError("a projection with CROTA is not sent")
    names = ["crpix", "crval", "cdelt", "lonpole", "latpole"]
    names.append("cd" if wcs.wcs.has_cd() else "pc")
    numbers = {name: np.copy(getattr(wcs.wcs, name)) for name in names}
    return numbers | {"parameters": wcs.wcs.get_pv()}


def _rebuild_wcs(reduced: tuple[Any, ...], numbers: dict[str, Any]) -> WCS:
    build, arguments, *_ = reduced
    wcs: WCS = build(*arguments)
    if wcs.wcs.has_cd() != ("cd" in numbers):
        raise ValueError("The projection matrix changed its form on the way.")
    if parameters := numbers.pop("parameters"):  # setting none is an error in astropy
        wcs.wcs.set_pv(parameters)
    for name, number in numbers.items():
        setattr(wcs.wcs, name, number)
    wcs.wcs.set()
    return wcs


def _reduce_mapped(array: np.memmap[Any, Any]) -> tuple[Any, ...]:
    """Map the same part of the file again; a view that is not contiguous is copied."""
    mapped = getattr(array, "_mmap", None)
    if array.filename is None or mapped is None or not array.flags.c_contiguous:
        return np.asarray, (np.array(array),)
    # A view keeps the offset of the array it was cut from, so its address tells its place.
    first = array.offset - array.offset % mmap.ALLOCATIONGRANULARITY
    within = array.ctypes.data - np.frombuffer(mapped, np.uint8).ctypes.data
    return _map, (str(Path(array.filename).absolute()), array.dtype, first + within, array.shape)


def _map(path: str, dtype: np.dtype[Any], offset: int, shape: tuple[int, ...]) -> NDArray[Any]:
    return np.memmap(path, dtype, "r", offset, shape)
