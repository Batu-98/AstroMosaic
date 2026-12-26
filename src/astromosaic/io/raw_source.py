"""Serve camera RAW files as linear sRGB panels, each developed once into the decode cache.

An entry is a folder ``raw-<key>`` with the 16-bit development (``pixels.npy``) and what is
needed to read it (``entry.json``). Opening a panel develops nothing: the first tile does,
or ``develop_files`` ahead of a job. The white balance is applied on reading, so changing it
keeps the entry. With the cache turned off, each open panel develops into its own temporary
folder.
"""

from __future__ import annotations

import errno
import json
import os
import shutil
import tempfile
import threading
import time
from collections.abc import Iterator, Sequence
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from contextlib import ExitStack, contextmanager
from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path
from typing import Any

import numpy as np
from astropy.io import fits
from numpy.typing import NDArray

from astromosaic.astrometry.hints import add_catalog_pixel_size
from astromosaic.core import PanelDescriptor, Region, SourceFingerprint, Tile
from astromosaic.core.job import JobContext
from astromosaic.core.raw import RawWhiteBalance
from astromosaic.core.resources import cpu_workers
from astromosaic.io import raw as raw_files
from astromosaic.io.decode_cache import default_decode_cache, evict
from astromosaic.io.fits import FitsTileSource, open_fits_sky_mask
from astromosaic.io.partials import partial_path
from astromosaic.io.raw import RawInfo, RawLevels, Triple
from astromosaic.io.tiff_metadata import CameraExposure, RawOrigin, TiffPhotoMetadata

ENTRY_PREFIX = "raw-"
_SCHEMA = 1
_ENTRY_FILE, _PIXELS_FILE = "entry.json", "pixels.npy"
_MAX_PARALLEL = 5
# Output, one camera channel, one product, and the clipped, comparison and valid masks.
_TILE_BYTES_PER_PIXEL = 23
_LAZY = threading.Lock()  # developments on a first read run one at a time
# Another writer or reader of a damaged entry holds it for a moment only.
_PUBLISH_TRIES, _PUBLISH_WAIT_SECONDS = 20, 0.05


class _EntryInUse(OSError):
    """A damaged entry cannot be replaced, because a reader still has its pixels mapped."""


@dataclass(frozen=True, slots=True)
class _Entry:
    info: RawInfo
    levels: RawLevels


class RawTileSource:
    """A developed camera RAW file as a ``PanelSource`` in linear sRGB, 0-65535."""

    def __init__(
        self,
        path: Path,
        key: str,
        root: Path | None,
        info: RawInfo,
        descriptor: PanelDescriptor,
        max_tile_bytes: int,
        sky_mask: FitsTileSource | None,
        white_balance: Triple,
    ) -> None:
        self.descriptor = descriptor
        self.photo_metadata = TiffPhotoMetadata(
            embedded_icc=None,
            uint16_rgb=True,
            exif_srgb=False,
            color_conflict=False,
            exposure=CameraExposure(
                info.seconds,
                info.f_number,
                info.iso,
                info.camera.casefold() if info.camera else None,
                info.make.casefold() if info.make else None,
            ),
            raw=RawOrigin(
                key,
                f"{raw_files.development_version()}|white balance "
                + " ".join(f"{value:.6g}" for value in white_balance),
                info.camera in raw_files.TESTED_CAMERAS,
            ),
        )
        self._path = path
        self._key = key
        self._root = root
        self._info = info
        self._max_tile_bytes = max_tile_bytes
        self._sky_mask = sky_mask
        self._white_balance = white_balance
        self._temporary: tempfile.TemporaryDirectory[str] | None = None
        self._developed: tuple[NDArray[np.uint16], RawLevels] | None = None

    @property
    def header(self) -> fits.Header:
        header = fits.Header()
        if self._info.focal_length_mm is not None:
            header["FOCALLEN"] = (self._info.focal_length_mm, "Camera RAW focal length [mm]")
        if self._info.camera is not None:
            header["INSTRUME"] = (self._info.camera[:68], "Camera RAW model")
        add_catalog_pixel_size(header)
        return header

    @property
    def sky_mask_fingerprint(self) -> SourceFingerprint | None:
        return self._sky_mask.descriptor.fingerprint if self._sky_mask is not None else None

    def tile_bytes(self, region: Region) -> int:
        mask_bytes = self._sky_mask.tile_bytes(region) if self._sky_mask is not None else 0
        return _TILE_BYTES_PER_PIXEL * region.width * region.height + mask_bytes

    def read_tile(self, region: Region, *, halo: int = 0) -> Tile:
        actual = region.with_halo(self.descriptor.width, self.descriptor.height, halo)
        if self.tile_bytes(actual) > self._max_tile_bytes:
            raise ValueError("The camera RAW tile exceeds the configured byte budget.")
        # The mask comes first: an error in it must not keep the mapped file in its traceback.
        valid = None if self._sky_mask is None else self._sky_mask.read_binary_mask(actual)
        stored, levels = self._pixels()
        pixels, _ = raw_files.to_linear_srgb(
            stored[actual.slices], levels, self._white_balance, self._info.camera_to_srgb
        )
        if valid is None:
            return Tile(actual, pixels, np.ones(pixels.shape[:2], dtype=np.bool_))
        pixels[~valid] = np.nan
        return Tile(actual, pixels, valid)

    def clipped_samples(self, region: Region) -> NDArray[np.bool_]:
        """The pixels of ``region`` with at least one channel at the sensor's limit."""
        actual = region.with_halo(self.descriptor.width, self.descriptor.height, 0)
        stored, levels = self._pixels()
        return raw_files.clipped_pixels(stored[actual.slices], levels, self._white_balance)

    def close(self) -> None:
        self._developed = None  # Windows cannot delete a mapped file
        if self._temporary is not None:
            self._temporary.cleanup()
            self._temporary = None

    def _pixels(self) -> tuple[NDArray[np.uint16], RawLevels]:
        """The mapped development, made first when there is none."""
        if self._developed is not None:
            return self._developed
        with _LAZY:
            if self._developed is not None:
                return self._developed
            if self._root is not None:
                try:
                    self._developed = self._develop_in(self._root)
                except _EntryInUse:
                    pass  # developed below, when the error and its buffers are released
            if self._developed is None:
                self._developed = self._develop_in(self._temporary_root())
            return self._developed

    def _develop_in(self, root: Path) -> tuple[NDArray[np.uint16], RawLevels]:
        opened = _open_entry(root / self._key)
        for _ in range(2):  # another process may trim the entry before it is mapped
            if opened is not None:
                return opened
            _build_entry(self._path, self._key, root)
            opened = _open_entry(root / self._key)
        if opened is None:
            raise ValueError(f"The developed file of {self._path.name} is not readable.")
        return opened

    def _temporary_root(self) -> Path:
        """This panel's own folder, deleted when the panel is closed."""
        if self._temporary is None:
            self._temporary = tempfile.TemporaryDirectory(
                prefix="astromosaic-raw-", ignore_cleanup_errors=True
            )
        return Path(self._temporary.name)


@contextmanager
def open_raw_panel(
    path: Path,
    *,
    max_tile_bytes: int,
    sky_mask: Path | None,
    white_balance: RawWhiteBalance | None,
) -> Iterator[RawTileSource]:
    """Open a camera RAW file; its first tile develops it when no entry exists."""
    if max_tile_bytes < 1:
        raise ValueError("The camera RAW tile byte budget must be positive.")
    path = path.resolve()
    stat = path.stat()
    key = _entry_key(path, stat)
    cache = default_decode_cache()
    entry = _read_entry(cache.entry(key)) if cache is not None else None
    if cache is not None and entry is not None:
        _touch(cache.entry(key))
    info = entry.info if entry is not None else raw_files.read_raw_info(path)
    # A saved balance belongs to one camera model; other cameras keep their daylight values.
    own = white_balance is not None and white_balance.camera == info.camera
    balance = white_balance.multipliers if white_balance is not None and own else info.daylight
    provenance: tuple[str, ...] = ("finite-raw-pixels",)
    with ExitStack() as resources:
        mask = None
        if sky_mask is not None:
            mask = resources.enter_context(open_fits_sky_mask(sky_mask, info.width, info.height))
            provenance += ("supplied-sky-mask",)
        descriptor = PanelDescriptor(
            fingerprint=SourceFingerprint(stat.st_size, stat.st_mtime_ns),
            width=info.width,
            height=info.height,
            channel_layout="rgb",
            filter_name=None,
            unit=None,
            bitpix=-32,
            bscale=1.0,
            bzero=0.0,
            wcs_provenance=None,
            blank=None,
            mask_provenance=provenance,
        )
        source = RawTileSource(
            path,
            key,
            cache.root if cache is not None else None,
            info,
            descriptor,
            max_tile_bytes,
            mask,
            balance,
        )
        resources.callback(source.close)
        yield source


def develop_files(
    paths: Sequence[Path],
    working_bytes: int,
    context: JobContext,
    *,
    skip_unusable: bool = False,
) -> None:
    """Develop the camera RAW files that have no entry yet, several at once within the budget.

    Raises when a single file does not fit ``working_bytes``. With the cache turned off
    only that check is made, because nothing could keep the result. ``skip_unusable`` leaves
    a file that cannot be used to its own reader, which then reports the reason.
    """
    context.check_cancelled()
    cache = default_decode_cache()
    todo: list[tuple[Path, str]] = []
    for path in dict.fromkeys(path.resolve() for path in paths):
        key = _entry_key(path, path.stat())
        if cache is not None and _open_entry(cache.entry(key)) is not None:
            _touch(cache.entry(key))
        else:
            todo.append((path, key))
    if not todo:
        return
    limit = max(1, min(_MAX_PARALLEL, cpu_workers()))
    with ThreadPoolExecutor(limit, thread_name_prefix="raw") as pool:
        try:
            needed = 0
            usable: list[tuple[Path, str]] = []
            infos = [(item, pool.submit(raw_files.read_raw_info, item[0])) for item in todo]
            for (path, key), pending in infos:
                context.check_cancelled()
                try:
                    info = pending.result()
                except ValueError:
                    if skip_unusable:
                        continue
                    raise
                usable.append((path, key))
                own = raw_files.DEVELOPMENT_BYTES_PER_PIXEL * info.width * info.height
                if own > working_bytes:
                    raise ValueError(
                        f"Developing {path.name} needs {-(-own // 1024**2)} MiB of working "
                        f"memory; the limit is {working_bytes // 1024**2} MiB."
                    )
                needed = max(needed, own)
            if cache is None or not usable:
                return
            parallel = min(limit, working_bytes // needed)
            running: set[Future[None]] = set()

            def finish(future: Future[None]) -> None:
                try:
                    future.result()
                except _EntryInUse:
                    pass  # its reader develops it into a temporary folder
                except ValueError:
                    if not skip_unusable:
                        raise

            for number, (path, key) in enumerate(usable, start=1):
                while len(running) >= parallel:
                    done, running = wait(running, return_when=FIRST_COMPLETED)
                    for future in done:
                        finish(future)
                context.check_cancelled()
                if context.on_stage is not None:
                    context.on_stage(f"Developing camera RAW {number} of {len(usable)}")
                running.add(pool.submit(_build_entry, path, key, cache.root))
            for future in running:
                finish(future)
        except BaseException:
            pool.shutdown(wait=True, cancel_futures=True)
            raise


def development_bytes(path: Path) -> int:
    """The memory that reading ``path`` takes to develop it; 0 with an entry or another format."""
    from astromosaic.io import RAW_SUFFIXES

    if path.suffix.lower() not in RAW_SUFFIXES:
        return 0
    path = path.resolve()
    cache = default_decode_cache()
    if cache is not None and _open_entry(cache.entry(_entry_key(path, path.stat()))) is not None:
        return 0
    info = raw_files.read_raw_info(path)
    return raw_files.DEVELOPMENT_BYTES_PER_PIXEL * info.width * info.height


def _entry_key(path: Path, stat: os.stat_result) -> str:
    identity = dict(
        schema=_SCHEMA,
        path=str(path).lower() if os.name == "nt" else str(path),
        size_bytes=stat.st_size,
        modified_ns=stat.st_mtime_ns,
        version=raw_files.development_version(),
    )
    text = json.dumps(identity, sort_keys=True)
    return ENTRY_PREFIX + sha256(text.encode("utf-8")).hexdigest()[:32]


def _build_entry(path: Path, key: str, root: Path) -> None:
    """Develop ``path`` into ``root / key``; the folder appears only when it is complete."""
    final = root / key
    if _usable_entry(final):
        return  # another thread or process published it meanwhile
    info = raw_files.read_raw_info(path)
    stored, levels = raw_files.develop(path)
    if _entry_key(path, path.stat()) != key:
        raise ValueError(f"{path.name} changed while it was open. Add or open it again.")
    entry = dict(schema=_SCHEMA, info=asdict(info), levels=asdict(levels))
    partial = partial_path(root, key)
    try:
        partial.mkdir(parents=True)
        # Flushed before the rename: a power loss must not leave a complete-looking entry.
        with (partial / _PIXELS_FILE).open("wb") as pixels:
            np.save(pixels, stored)
            pixels.flush()
            os.fsync(pixels.fileno())
        with (partial / _ENTRY_FILE).open("w", encoding="utf-8") as text:
            json.dump(entry, text, indent=2)
            text.flush()
            os.fsync(text.fileno())
        _publish(partial, final)
    except _EntryInUse:
        raise
    except OSError as error:
        raise OSError(
            error.errno or errno.EIO,
            f"Cannot store the developed camera RAW file {path.name} "
            f"({-(-stored.nbytes // 1024**2)} MiB) in {root}: {error.strerror or error}",
        ) from error
    finally:
        shutil.rmtree(partial, ignore_errors=True)


def _usable_entry(folder: Path) -> bool:
    """Whether a usable entry exists; one that cannot be opened is deleted."""
    for _ in range(_PUBLISH_TRIES):
        if _open_entry(folder) is not None:
            return True
        if not folder.exists() or evict(folder):  # damaged or written by another schema
            return False
        time.sleep(_PUBLISH_WAIT_SECONDS)
    raise _EntryInUse(errno.EEXIST, f"The cache entry {folder.name} is in use.")


def _publish(partial: Path, final: Path) -> None:
    """Rename a complete folder into place, unless another writer published it first."""
    for _ in range(_PUBLISH_TRIES):
        try:
            partial.rename(final)
            return
        except OSError:
            pass  # not kept: its traceback would keep the caller's mapped file open
        if _usable_entry(final):
            return
        time.sleep(_PUBLISH_WAIT_SECONDS)
    partial.rename(final)


def _touch(folder: Path) -> None:
    """Mark an entry as recently used, for trimming."""
    try:
        os.utime(folder / _ENTRY_FILE)
    except OSError:
        pass  # trimmed or locked meanwhile; the first read develops it again


def _open_entry(folder: Path) -> tuple[NDArray[np.uint16], RawLevels] | None:
    entry = _read_entry(folder)
    if entry is None:
        return None
    try:
        # A plain string: see ``decode_cache._memmap_path``. Unlike ``np.load``, this raises
        # only these two errors for an empty or foreign file.
        stored = np.lib.format.open_memmap(str(folder / _PIXELS_FILE), mode="r")
    except (OSError, ValueError):
        return None
    if stored.dtype != np.uint16 or stored.shape != (entry.info.height, entry.info.width, 3):
        return None
    return stored, entry.levels


def _read_entry(folder: Path) -> _Entry | None:
    """The entry's metadata, or ``None`` when it is missing, damaged or of another schema."""
    try:
        data: dict[str, Any] = json.loads((folder / _ENTRY_FILE).read_text("utf-8"))
        if data["schema"] != _SCHEMA or not (folder / _PIXELS_FILE).is_file():
            return None
        info, levels = data["info"], data["levels"]
        as_shot = info["as_shot"]
        red, green, blue = info["camera_to_srgb"]
        return _Entry(
            RawInfo(
                **{
                    **info,
                    "daylight": _triple(info["daylight"]),
                    "as_shot": None if as_shot is None else _triple(as_shot),
                    "camera_to_srgb": (_triple(red), _triple(green), _triple(blue)),
                }
            ),
            RawLevels(
                _triple(levels["black"]), int(levels["white"]), _triple(levels["multipliers"])
            ),
        )
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _triple(values: Sequence[float]) -> Triple:
    first, second, third = values
    return float(first), float(second), float(third)
