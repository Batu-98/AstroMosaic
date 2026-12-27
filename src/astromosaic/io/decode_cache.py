"""Decode a panel once into a float32 working cache with reduced pyramid levels.

The cache stores the 2x, 4x, 8x and 16x area-averaged levels as ``.npy`` files
read through memory maps. Full-resolution reads go to the original source: a
full-resolution float32 copy would take about three quarters of an entry's disk
space for the few views that need it. Each entry is keyed by the source path,
its fingerprint, its dimensions and the caller's decoding settings, so a
changed source or changed decoding builds a new entry. An entry is built in a
temporary folder and published by renaming that folder after ``entry.json`` is
written, so an interrupted build never appears complete. Caches are
rebuildable and contain no metadata beyond the dimensions and key inputs.
"""

from __future__ import annotations

import json
import os
import shutil
import time
import traceback
from collections.abc import Iterator, Sequence
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np
from astropy.io.fits import Header
from numpy.typing import NDArray

from astromosaic.core import PanelDescriptor, Region, SourceFingerprint, Tile
from astromosaic.core.job import DEFAULT_JOB_CONTEXT, JobContext
from astromosaic.io.partials import partial_path

if TYPE_CHECKING:
    from astromosaic.io import PanelSource
    from astromosaic.io.tiff_metadata import TiffPhotoMetadata

CACHE_SCHEMA = 2  # 2: no full-resolution level
PYRAMID_FACTORS = (2, 4, 8, 16)
DEFAULT_BUILD_BYTES = 256 * 1024**2
_MIN_STRIP_ROWS = 256  # build strips of sources without a halo
DEFAULT_LIMIT_BYTES = 20 * 1024**3
CACHE_ENV = "ASTROMOSAIC_DECODE_CACHE"
LIMIT_ENV = "ASTROMOSAIC_DECODE_CACHE_GIB"
_ENTRY_FILE = "entry.json"
_STALE_PART_SECONDS = 24 * 3600


@dataclass(frozen=True, slots=True)
class CacheLevel:
    """One pyramid level: YX or YXC float32 pixels (NaN where invalid) and a YX mask."""

    factor: int
    pixels: NDArray[np.float32]
    valid: NDArray[np.bool_]

    @property
    def width(self) -> int:
        return int(self.valid.shape[1])

    @property
    def height(self) -> int:
        return int(self.valid.shape[0])

    def tile_bytes(self, region: Region) -> int:
        """Bytes of one tile read from this level: float32 samples and the mask."""
        channels = 1 if self.pixels.ndim == 2 else int(self.pixels.shape[2])
        return region.width * region.height * (4 * channels + 1)

    def read(self, region: Region) -> Tile:
        if not Region(0, 0, self.width, self.height).contains(region):
            raise ValueError("The cache region is outside the cached level.")
        rows, columns = region.slices
        return Tile(
            region,
            np.array(self.pixels[rows, columns], dtype=np.float32),
            np.array(self.valid[rows, columns], dtype=np.bool_),
        )


def cache_key(path: Path, descriptor: PanelDescriptor, settings: str) -> str:
    """Return the entry name for one source and decoding configuration."""
    identity = dict(
        schema=CACHE_SCHEMA,
        path=str(path.resolve()).lower() if os.name == "nt" else str(path.resolve()),
        size_bytes=descriptor.fingerprint.size_bytes,
        modified_ns=descriptor.fingerprint.modified_ns,
        width=descriptor.width,
        height=descriptor.height,
        channel_layout=descriptor.channel_layout,
        settings=settings,
    )
    return sha256(json.dumps(identity, sort_keys=True).encode("utf-8")).hexdigest()[:32]


class CachedPanelSource:
    """A ``PanelSource`` whose reduced levels come from a cache entry.

    Full-resolution tiles, descriptor, header and photo metadata come from the
    open original source, which must stay open for the lifetime of this object.
    """

    def __init__(
        self,
        source: PanelSource,
        levels: tuple[CacheLevel, ...],
        key: str,
        *,
        pyramid: bool = False,
        fixed_level: CacheLevel | None = None,
    ) -> None:
        self._source = source
        self.levels = levels
        self.key = key
        self.pyramid = pyramid  # reduced levels may serve decimated preview samples
        self.fixed_level = fixed_level  # serves every sample, whatever its spacing
        self.descriptor: PanelDescriptor = source.descriptor
        self.sky_mask_fingerprint: SourceFingerprint | str | None = source.sky_mask_fingerprint
        self.photo_metadata: TiffPhotoMetadata | None = source.photo_metadata

    @property
    def header(self) -> Header:
        return self._source.header

    def with_pyramid(self) -> CachedPanelSource:
        """The same panel, with its reduced levels for decimated samples."""
        if self.pyramid:
            return self
        return CachedPanelSource(self._source, self.levels, self.key, pyramid=True)

    def with_fixed_level(self, factor: int) -> CachedPanelSource:
        """The same panel, sampled only from the level that averages ``factor`` pixels."""
        level = next(level for level in self.levels if level.factor == factor)
        return CachedPanelSource(
            self._source, self.levels, self.key, pyramid=True, fixed_level=level
        )

    @property
    def original(self) -> PanelSource:
        """The source that full-resolution tiles come from."""
        return self._source

    @property
    def lock_key(self) -> object:
        """The reader that full-resolution reads share with other wrappers of the file."""
        return getattr(self._source, "lock_key", self._source)

    @property
    def coarse(self) -> PanelSource:
        """The original source's view without edge refinement or gap fill, when it has one."""
        return getattr(self._source, "coarse", self._source)

    def tile_bytes(self, region: Region) -> int:
        return self._source.tile_bytes(region)

    def read_tile(self, region: Region, *, halo: int = 0) -> Tile:
        return self._source.read_tile(region, halo=halo)

    def level_for(self, factor: float) -> CacheLevel | None:
        """Return the coarsest level whose factor does not exceed ``factor``, if any."""
        chosen = None
        for level in self.levels:
            if level.factor <= factor:
                chosen = level
        return chosen


class DecodeCache:
    """A folder of decode cache entries."""

    def __init__(self, root: Path, limit_bytes: int = DEFAULT_LIMIT_BYTES) -> None:
        self.root = root
        self.limit_bytes = limit_bytes

    def size_bytes(self) -> int:
        if not self.root.is_dir():
            return 0
        return sum(path.stat().st_size for path in self.root.rglob("*") if path.is_file())

    def entry(self, key: str) -> Path:
        return self.root / key

    def is_complete(self, key: str) -> bool:
        return _read_entry(self.entry(key)) is not None

    @contextmanager
    def open(
        self,
        source: PanelSource,
        path: Path,
        settings: str,
        *,
        build_bytes: int = DEFAULT_BUILD_BYTES,
        context: JobContext = DEFAULT_JOB_CONTEXT,
        pyramid: bool = False,
    ) -> Iterator[CachedPanelSource]:
        """Yield a cached view of ``source``, decoding it first when no entry exists."""
        key = self.ensure(source, path, settings, build_bytes=build_bytes, context=context)
        levels = load_levels(self.entry(key))
        try:
            yield CachedPanelSource(source, levels, key, pyramid=pyramid)
        finally:
            del levels

    def ensure(
        self,
        source: PanelSource,
        path: Path,
        settings: str,
        *,
        build_bytes: int = DEFAULT_BUILD_BYTES,
        context: JobContext = DEFAULT_JOB_CONTEXT,
    ) -> str:
        """Decode ``source`` into its entry unless the entry exists; return the entry key.

        Builds of different entries may run in parallel threads: each writes its own
        temporary folder and renames it into place.
        """
        return self.ensure_group(
            [(source, settings)], path, build_bytes=build_bytes, context=context
        )[0]

    def ensure_group(
        self,
        sources: Sequence[tuple[PanelSource, str]],
        path: Path,
        *,
        build_bytes: int = DEFAULT_BUILD_BYTES,
        context: JobContext = DEFAULT_JOB_CONTEXT,
    ) -> list[str]:
        """Decode the missing entries of several views of one file in one pass; return the
        keys in order.

        The views (for example a panel's gap-filled sky, plain sky and ground) are read strip
        by strip in the given order inside the first view's ``build_window``, so views that
        share their reads decode and refine each strip once. Put the view with the widest
        reads first.
        """
        keys = [cache_key(path, source.descriptor, text) for source, text in sources]
        missing: list[tuple[PanelSource, str]] = []
        for (source, _), key in zip(sources, keys, strict=True):
            folder = self.entry(key)
            if _read_entry(folder) is not None:
                os.utime(folder / _ENTRY_FILE)  # mark as recently used for trimming
            elif key not in (item[1] for item in missing):
                missing.append((source, key))
        if missing:
            window = getattr(missing[0][0], "build_window", None)
            with window() if window is not None else nullcontext():
                self._build_group(missing, build_bytes, context)
        return keys

    def trim(self, keep: frozenset[str] = frozenset()) -> int:
        """Delete least recently used entries until the cache fits its limit.

        Entries in ``keep`` and entries still open elsewhere are skipped. Returns
        the remaining size in bytes.
        """
        if not self.root.is_dir():
            return 0
        now = time.time()
        entries = []
        for folder in self.root.iterdir():
            if not folder.is_dir():
                continue
            if folder.name.endswith(".part"):
                if now - folder.stat().st_mtime > _STALE_PART_SECONDS:
                    shutil.rmtree(folder, ignore_errors=True)
                continue
            if _is_key(folder.name) and folder.name not in keep and _read_entry(folder) is None:
                # Incomplete, or written by another cache schema: never read again. Other
                # folders, such as the stored tonal solutions, are not entries.
                if evict(folder):
                    continue
            marker = folder / _ENTRY_FILE
            used = marker.stat().st_mtime if marker.exists() else 0.0
            entries.append((used, folder, _folder_bytes(folder)))
        total = sum(size for _, _, size in entries)
        for _, folder, size in sorted(entries, key=lambda item: item[0]):
            if total <= self.limit_bytes:
                break
            if folder.name in keep:
                continue
            if evict(folder):
                total -= size
        return total

    def trim_changed(self, keep: frozenset[str] = frozenset()) -> None:
        """``trim``, unless the folder is as the last one in this process left it.

        Measuring every file of a full cache takes about a second, and most previews write
        nothing. Listing the entries shows those that any process has added since.
        """
        try:
            names = frozenset(os.listdir(self.root))
        except FileNotFoundError:
            return
        if _SETTLED.get(self.root) == (self.limit_bytes, names):
            return
        size = self.trim(keep)
        if size <= self.limit_bytes:
            _SETTLED[self.root] = (self.limit_bytes, frozenset(os.listdir(self.root)))
        else:
            _SETTLED.pop(self.root, None)

    def _build(self, source: PanelSource, key: str, build_bytes: int, context: JobContext) -> None:
        self._build_group([(source, key)], build_bytes, context)

    def _build_group(
        self, items: Sequence[tuple[PanelSource, str]], build_bytes: int, context: JobContext
    ) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        todo = []
        for source, key in items:
            final = self.entry(key)
            if _read_entry(final) is not None:
                continue  # a concurrent build published it meanwhile
            if final.exists():
                shutil.rmtree(final)  # an entry without entry.json is incomplete
            todo.append((source, key))
        if not todo:
            return
        partials = [partial_path(self.root, key) for _, key in todo]
        try:
            for partial in partials:
                partial.mkdir()
            shapes = _write_group(
                [(source, partial) for (source, _), partial in zip(todo, partials, strict=True)],
                build_bytes,
                context,
            )
            for (_, key), partial, levels in zip(todo, partials, shapes, strict=True):
                entry = dict(schema=CACHE_SCHEMA, key=key, levels=levels)
                (partial / _ENTRY_FILE).write_text(json.dumps(entry, indent=2), "utf-8")
                final = self.entry(key)
                try:
                    partial.rename(final)
                except OSError:
                    if _read_entry(final) is None:
                        raise
                    shutil.rmtree(partial)  # a concurrent build published first
        except BaseException as error:
            # Frames in the traceback hold open memory maps; Windows cannot delete them.
            traceback.clear_frames(error.__traceback__)
            for partial in partials:
                shutil.rmtree(partial, ignore_errors=True)
            raise


def _folder_bytes(folder: Path) -> int:
    """The size of every file under ``folder``; Windows lists the sizes with the names."""
    total = 0
    with os.scandir(folder) as items:
        for item in items:
            if item.is_dir(follow_symlinks=False):
                total += _folder_bytes(Path(item.path))
            else:
                total += item.stat(follow_symlinks=False).st_size
    return total


# The limit and the entries of each cache folder after its last measurement here.
_SETTLED: dict[Path, tuple[int, frozenset[str]]] = {}


def user_cache_folder(name: str) -> Path:
    """The folder ``name`` of the user's AstroMosaic cache; it may not exist yet."""
    if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        return Path(os.environ["LOCALAPPDATA"]) / "AstroMosaic" / "cache" / name
    return Path.home() / ".cache" / "astromosaic" / name


def default_decode_cache() -> DecodeCache | None:
    """Return the per-user decode cache, or ``None`` when it is turned off.

    ``ASTROMOSAIC_DECODE_CACHE`` selects another folder, or ``off`` to disable
    the cache. ``ASTROMOSAIC_DECODE_CACHE_GIB`` sets the disk limit (20 GiB).
    """
    setting = os.environ.get(CACHE_ENV, "").strip()
    if setting.lower() in {"off", "0", "false", "no"}:
        return None
    root = Path(setting) if setting else user_cache_folder("decode")
    limit = DEFAULT_LIMIT_BYTES
    if os.environ.get(LIMIT_ENV):
        try:
            limit = max(0, int(float(os.environ[LIMIT_ENV]) * 1024**3))
        except ValueError as error:
            raise ValueError(f"{LIMIT_ENV} must be a number of GiB.") from error
    return DecodeCache(root, limit)


def evict(folder: Path) -> bool:
    """Delete a cache folder, or leave it whole when a reader has it open.

    Windows cannot rename a folder with a memory-mapped file. Deleting it in place would
    remove its entry file and keep its pixels.
    """
    doomed = partial_path(folder.parent, folder.name)
    try:
        folder.rename(doomed)
    except OSError:
        return False
    shutil.rmtree(doomed, ignore_errors=True)
    return True


def _is_key(name: str) -> bool:
    """Whether a folder name has the form of a ``cache_key`` entry name."""
    return len(name) == 32 and all(c in "0123456789abcdef" for c in name)


def _read_entry(folder: Path) -> dict[str, Any] | None:
    try:
        entry = json.loads((folder / _ENTRY_FILE).read_text("utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(entry, dict) or entry.get("schema") != CACHE_SCHEMA:
        return None
    return entry


def _memmap_path(folder: Path, name: str) -> str:
    """A plain string path: `numpy.memmap` resolves `Path` objects through
    `Path.resolve()`, several system calls per file that a busy GUI thread can stretch
    to 0.1-0.5 s each through GIL hand-offs."""
    return str(folder / name)


def load_levels(folder: Path) -> tuple[CacheLevel, ...]:
    """The memory-mapped levels of a complete entry, finest first."""
    entry = _read_entry(folder)
    if entry is None:
        raise ValueError("The decode cache entry is incomplete.")
    levels = []
    for item in entry["levels"]:
        factor = int(item["factor"])
        pixels = np.load(_memmap_path(folder, f"level{factor}.pixels.npy"), mmap_mode="r")
        valid = np.load(_memmap_path(folder, f"level{factor}.valid.npy"), mmap_mode="r")
        if valid.shape != tuple(item["shape"]) or pixels.shape[:2] != valid.shape:
            raise ValueError("The decode cache entry does not match its index.")
        levels.append(CacheLevel(factor, pixels, valid))
    return tuple(levels)


def _strip_rows(source: PanelSource, width: int, height: int, budget: int) -> int:
    """Rows per build strip of one source; see ``_group_strip_rows``."""
    return _group_strip_rows([source], width, height, budget)


def _group_strip_rows(sources: Sequence[PanelSource], width: int, height: int, budget: int) -> int:
    """Rows per build strip: tall enough that each source's halo stays a small share of its
    reads, and within ``budget`` for every source.

    A source that reads a halo around each tile (edge refinement, horizon gap fill) has a
    fixed cost per strip on top of the cost per row; the two come from ``tile_bytes`` of one
    and two rows. Strips get at least twice the widest halo, so at most a third of each read
    is halo read again by the next strip.
    """

    def wanted(source: PanelSource) -> int:
        one = source.tile_bytes(Region(0, 0, width, 1))
        per_row = max(1, source.tile_bytes(Region(0, 0, width, 2)) - one)
        fixed = max(0, one - per_row)
        return max(_MIN_STRIP_ROWS, -(-2 * fixed // per_row))

    def fits(rows: int) -> bool:
        return all(source.tile_bytes(Region(0, 0, width, rows)) <= budget for source in sources)

    rows = min(height, max(wanted(source) for source in sources))
    if fits(rows):
        return rows
    low, high = 1, rows  # the tallest strip within the budget
    while low < high:
        middle = (low + high + 1) // 2
        if fits(middle):
            low = middle
        else:
            high = middle - 1
    return low


def _write_levels(
    source: PanelSource, folder: Path, build_bytes: int, context: JobContext
) -> list[dict[str, Any]]:
    """Write the reduced levels; the 2x level is reduced from source strips directly."""
    return _write_group([(source, folder)], build_bytes, context)[0]


def _write_group(
    items: Sequence[tuple[PanelSource, Path]], build_bytes: int, context: JobContext
) -> list[list[dict[str, Any]]]:
    """Write the reduced levels of views of one file, reading each strip of every view in
    turn; the 2x level is reduced from the strips directly."""
    descriptor = items[0][0].descriptor
    width, height = descriptor.width, descriptor.height
    if any(
        (source.descriptor.width, source.descriptor.height) != (width, height)
        for source, _ in items
    ):
        raise ValueError("The views of one cache build must have the same dimensions.")
    if min(width, height) < 2:
        return [[] for _ in items]
    first = PYRAMID_FACTORS[0]
    levels = [
        _open_level(
            folder,
            first,
            (height + 1) // 2,
            (width + 1) // 2,
            (3,) if source.descriptor.channel_layout == "rgb" else (),
        )
        for source, folder in items
    ]
    rows = _group_strip_rows([source for source, _ in items], width, height, build_bytes)
    rows = max(2, rows - rows % 2)  # whole 2 x 2 blocks in every strip but the last
    for top in range(0, height, rows):
        region = Region(0, top, width, min(rows, height - top))
        for (source, _), (pixels, valid) in zip(items, levels, strict=True):
            context.check_cancelled()
            tile = source.read_tile(region)
            mean, has_data = _average_blocks(tile.pixels, tile.valid)
            pixels[top // 2 : top // 2 + mean.shape[0]] = mean
            valid[top // 2 : top // 2 + mean.shape[0]] = has_data
    shapes: list[list[dict[str, Any]]] = []
    for (_, folder), (pixels, valid) in zip(items, levels, strict=True):
        pixels.flush()
        valid.flush()
        entry = [dict(factor=first, shape=list(valid.shape))]
        for factor in PYRAMID_FACTORS[1:]:
            if min(valid.shape) < 2:
                break
            context.check_cancelled()
            pixels, valid = _reduce(folder, factor, pixels, valid, build_bytes)
            entry.append(dict(factor=factor, shape=list(valid.shape)))
        shapes.append(entry)
        # Release every memory map so Windows can rename the entry folder.
        del pixels, valid
    levels.clear()
    return shapes


def _open_level(
    folder: Path, factor: int, height: int, width: int, channels: tuple[int, ...]
) -> tuple[np.memmap[Any, np.dtype[np.float32]], np.memmap[Any, np.dtype[np.bool_]]]:
    pixels = np.lib.format.open_memmap(
        _memmap_path(folder, f"level{factor}.pixels.npy"),
        mode="w+",
        dtype=np.float32,
        shape=(height, width, *channels),
    )
    valid = np.lib.format.open_memmap(
        _memmap_path(folder, f"level{factor}.valid.npy"),
        mode="w+",
        dtype=np.bool_,
        shape=(height, width),
    )
    return pixels, valid


def _reduce(
    folder: Path,
    factor: int,
    pixels: NDArray[np.float32],
    valid: NDArray[np.bool_],
    build_bytes: int,
) -> tuple[np.memmap[Any, np.dtype[np.float32]], np.memmap[Any, np.dtype[np.bool_]]]:
    """Write the next level from ``pixels`` and ``valid`` in strips of whole blocks."""
    height, width = valid.shape
    extra = pixels.shape[2:]
    out_pixels, out_valid = _open_level(
        folder, factor, (height + 1) // 2, (width + 1) // 2, tuple(extra)
    )
    channels = int(np.prod(extra)) if extra else 1
    row_bytes = max(1, 2 * width * (4 * channels + 1) * 4)
    step = max(1, build_bytes // row_bytes)
    for out_top in range(0, out_pixels.shape[0], step):
        top = 2 * out_top
        mean, has_data = _average_blocks(pixels[top : top + 2 * step], valid[top : top + 2 * step])
        out_pixels[out_top : out_top + mean.shape[0]] = mean
        out_valid[out_top : out_top + mean.shape[0]] = has_data
    out_pixels.flush()
    out_valid.flush()
    return out_pixels, out_valid


def _average_blocks(
    pixels: NDArray[np.float32], valid: NDArray[np.bool_]
) -> tuple[NDArray[np.float32], NDArray[np.bool_]]:
    """Area-average 2 x 2 blocks of valid samples; a block with no valid sample is invalid.

    An odd last row or column forms blocks of its own samples only. Non-finite values of
    valid samples count as zero.
    """
    height, width = valid.shape
    pad = ((0, height % 2), (0, width % 2))
    if any(after for _, after in pad):
        valid = np.pad(valid, pad)
        pixels = np.pad(pixels, pad + ((0, 0),) * (pixels.ndim - 2))
    weighted = np.where(valid[..., None] if pixels.ndim == 3 else valid, pixels, np.float32(0))
    np.nan_to_num(weighted, copy=False, nan=0.0)
    sums = weighted[0::2, 0::2] + weighted[1::2, 0::2]
    sums += weighted[0::2, 1::2]
    sums += weighted[1::2, 1::2]
    counts = (
        valid[0::2, 0::2].astype(np.float32)
        + valid[1::2, 0::2]
        + valid[0::2, 1::2]
        + valid[1::2, 1::2]
    )
    has_data = counts > 0
    with np.errstate(invalid="ignore", divide="ignore"):
        sums /= counts[..., None] if sums.ndim == 3 else counts
    sums[~has_data] = np.nan
    return sums.astype(np.float32, copy=False), has_data
