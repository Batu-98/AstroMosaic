"""Read linear panels through a common bounded tile interface."""

from collections.abc import Callable, Iterator, Sequence
from contextlib import AbstractContextManager, contextmanager
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

import numpy as np
from astropy.io.fits import Header
from numpy.typing import NDArray

from astromosaic.core import PanelDescriptor, Region, SourceFingerprint, Tile
from astromosaic.core.job import JobContext
from astromosaic.core.masks import EDGE_REFINE_MARK, FOREGROUND, SKY, ContentReach, SourceMask
from astromosaic.core.raw import RawWhiteBalance
from astromosaic.io.fits import open_fits_panel

if TYPE_CHECKING:
    from astromosaic.io.tiff_metadata import TiffPhotoMetadata

TIFF_SUFFIXES = {".tif", ".tiff"}
XISF_SUFFIX = ".xisf"
RAW_SUFFIXES = frozenset(
    {".nef", ".arw", ".cr2", ".cr3", ".dng", ".raf", ".orf", ".rw2", ".pef"}
)
SkyMask = Path | SourceMask


class PanelSource(Protocol):
    @property
    def descriptor(self) -> PanelDescriptor: ...
    @property
    def header(self) -> Header: ...
    @property
    def sky_mask_fingerprint(self) -> SourceFingerprint | str | None: ...
    @property
    def photo_metadata(self) -> "TiffPhotoMetadata | None": ...
    def tile_bytes(self, region: Region) -> int: ...
    def read_tile(self, region: Region, *, halo: int = 0) -> Tile: ...


def develop_raw_panels(
    paths: Sequence[Path],
    working_bytes: int,
    context: JobContext,
    *,
    skip_unusable: bool = False,
) -> None:
    """Develop the camera RAW files among ``paths`` ahead of a job, several at once.

    ``skip_unusable`` is for jobs that report a file they cannot use themselves.
    """
    raw = [path for path in paths if path.suffix.lower() in RAW_SUFFIXES]
    if raw:
        from astromosaic.io.raw_source import develop_files

        develop_files(raw, working_bytes, context, skip_unusable=skip_unusable)


def clipped_samples(source: PanelSource, region: Region) -> NDArray[np.bool_] | None:
    """The pixels of ``region`` with a channel at the sensor's limit, or ``None`` when the
    source does not know them (every source but camera RAW)."""
    read = getattr(source, "clipped_samples", None)
    return None if read is None else read(region)


class LabelRefiner(Protocol):
    """Sharpens a mask's labels on the pixels they cover; needs ``halo`` pixels around a tile."""

    @property
    def halo(self) -> int: ...
    def refine(
        self, pixels: NDArray[np.floating], valid: NDArray[np.bool_], labels: NDArray[np.uint8]
    ) -> NDArray[np.uint8]: ...


class SharedReads:
    """One panel's raw reads with their mask labels, refined when a refiner is given.

    The views of one panel (gap-filled sky, plain sky, ground) read through one instance.
    Inside ``window()`` the last read window is kept, and a later read that lies inside it
    is served from it, so a build that reads the views of one strip in turn decodes and
    refines the file once. A view uses only the labels at least the refiner's halo inside
    its read (or at the image border), which do not depend on the window they come from.
    Outside ``window()`` every read goes to the file.

    ``finished`` gives the refined labels of any region, computed before for the whole panel
    (``pipeline.panel_content``); the labels then need no pixels around the tile.
    """

    def __init__(
        self,
        source: PanelSource,
        mask: SourceMask,
        refiner: LabelRefiner | None,
        finished: Callable[[Region], NDArray[np.uint8]] | None = None,
    ) -> None:
        self._source = source
        self._mask = mask
        self._refiner = refiner
        self._finished = finished if refiner is not None else None
        self._keep = False
        self._last: tuple[Region, Tile, NDArray[np.uint8]] | None = None

    @property
    def halo(self) -> int:
        """Pixels around a tile that its labels need."""
        return self._refiner.halo if self._refiner is not None and self._finished is None else 0

    @contextmanager
    def window(self) -> Iterator[None]:
        """Keep the last read window for the reads inside this block."""
        self._keep = True
        try:
            yield
        finally:
            self._keep = False
            self._last = None

    def read(self, region: Region, *, fresh: bool = False) -> tuple[Tile, NDArray[np.uint8]]:
        """The tile and labels of ``region``; ``fresh`` reads the file even inside a window
        (for a view that uses every label of its read)."""
        last = self._last
        if not fresh and last is not None and _inside(region, last[0]):
            window, tile, labels = last
            rows = slice(region.y - window.y, region.y - window.y + region.height)
            columns = slice(region.x - window.x, region.x - window.x + region.width)
            return Tile(region, tile.pixels[rows, columns], tile.valid[rows, columns]), labels[
                rows, columns
            ]
        tile = self._source.read_tile(region)
        if self._finished is not None:
            labels = self._finished(region)
        else:
            labels = self._mask.read_labels(region)
            if self._refiner is not None:
                labels = self._refiner.refine(tile.pixels, tile.valid, labels)
        if self._keep:
            for array in (tile.pixels, tile.valid, labels):
                array.flags.writeable = False  # served to several views; none may change it
            self._last = (region, tile, labels)
        return tile, labels


def _inside(region: Region, window: Region) -> bool:
    return (
        window.x <= region.x
        and window.y <= region.y
        and region.x + region.width <= window.x + window.width
        and region.y + region.height <= window.y + window.height
    )


class _ContentSelectedSource:
    def __init__(
        self,
        source: PanelSource,
        mask: SourceMask,
        label: int,
        max_tile_bytes: int,
        refiner: LabelRefiner | None = None,
        reads: SharedReads | None = None,
    ) -> None:
        panel = source.descriptor
        if mask.source_size != (panel.width, panel.height):
            raise ValueError("The saved content mask does not match the source dimensions.")
        provenance = "project-sky-mask" if label == SKY else "project-foreground-mask"
        marks = (provenance, EDGE_REFINE_MARK) if refiner is not None else (provenance,)
        self.descriptor = replace(panel, mask_provenance=panel.mask_provenance + marks)
        self.sky_mask_fingerprint = mask.sky_fingerprint if label == SKY else None
        # Ground content has no sky fingerprint; its identity keeps the decode cache apart.
        self.content_key = mask.foreground_fingerprint if label == FOREGROUND else None
        self.photo_metadata = source.photo_metadata
        self._source = source
        self._mask = mask
        self._label = label
        self._refiner = refiner
        self._max_tile_bytes = max_tile_bytes
        self._reads = reads if reads is not None else SharedReads(source, mask, refiner)

    def build_window(self) -> AbstractContextManager[None]:
        """Share each read window with the panel's other views during a cache build."""
        return self._reads.window()

    @property
    def header(self) -> Header:
        return self._source.header

    @property
    def coarse(self) -> PanelSource:
        """The same content selected by the saved mask cells alone, without edge refinement:
        no halo is read around a tile, for small reads such as star cutouts."""
        if self._refiner is None:
            return self
        return _ContentSelectedSource(self._source, self._mask, self._label, self._max_tile_bytes)

    @property
    def content_reach(self) -> ContentReach:
        """Refined edges move labels only within the refiner's halo of a boundary."""
        halo = self._refiner.halo if self._refiner is not None else 0
        return ContentReach(self._mask, self._label, halo)

    def clipped_samples(self, region: Region) -> NDArray[np.bool_] | None:
        return clipped_samples(self._source, region)

    def tile_bytes(self, region: Region) -> int:
        halo = self._reads.halo
        grown = Region(region.x, region.y, region.width + 2 * halo, region.height + 2 * halo)
        per_pixel = 2 if self._refiner is None else 6
        mask_bytes = per_pixel * grown.width * grown.height + 32 * (grown.width + grown.height)
        return self._source.tile_bytes(grown) + mask_bytes

    def read_tile(self, region: Region, *, halo: int = 0) -> Tile:
        actual = region.with_halo(self.descriptor.width, self.descriptor.height, halo)
        if self.tile_bytes(actual) > self._max_tile_bytes:
            raise ValueError("The content-selected tile exceeds the configured byte budget.")
        halo = self._reads.halo
        grown = actual.with_halo(self.descriptor.width, self.descriptor.height, halo)
        wide, labels = self._reads.read(grown)
        rows = slice(actual.y - grown.y, actual.y - grown.y + actual.height)
        columns = slice(actual.x - grown.x, actual.x - grown.x + actual.width)
        valid = wide.valid[rows, columns] & (labels[rows, columns] == self._label)
        core = wide.pixels[rows, columns]
        pixels = np.where(valid[..., None] if core.ndim == 3 else valid, core, core.dtype.type(np.nan))
        return Tile(actual, pixels, valid)


def select_content(
    source: PanelSource,
    mask: SourceMask,
    label: int,
    max_tile_bytes: int,
    refiner: LabelRefiner | None = None,
    reads: SharedReads | None = None,
) -> PanelSource:
    """The pixels of ``source`` that ``mask`` gives ``label``, optionally with refined edges.

    ``reads`` shares the file reads and refined labels with the panel's other views; it
    must read ``source`` with ``mask`` and ``refiner``.
    """
    return _ContentSelectedSource(source, mask, label, max_tile_bytes, refiner, reads)


@contextmanager
def open_panel(
    path: Path,
    *,
    max_tile_bytes: int = 32 * 1024**2,
    sky_mask: SkyMask | None = None,
    foreground_mask: SourceMask | None = None,
    keep_icc: bool = False,
    enhancement: Callable[[PanelSource], PanelSource] | None = None,
    raw_white_balance: RawWhiteBalance | None = None,
) -> Iterator[PanelSource]:
    """Open one panel file, optionally with a sky or ground selection.

    ``enhancement`` replaces the raw reader's pixels (stage R9, ``EnhancedRaster.wrap``)
    before any selection, so a sky or ground view reads the enhanced samples.
    ``raw_white_balance`` applies to camera RAW files of the camera it names; other RAW
    files use their daylight values.
    """
    if sky_mask is not None and foreground_mask is not None:
        raise ValueError("Choose one content selection per source reader.")
    supplied = sky_mask if isinstance(sky_mask, Path) else None
    opened: AbstractContextManager[PanelSource]
    suffix = path.suffix.lower()
    if suffix in TIFF_SUFFIXES:
        from astromosaic.io.tiff import open_tiff_panel

        opened = open_tiff_panel(
            path, max_tile_bytes=max_tile_bytes, sky_mask=supplied, keep_icc=keep_icc
        )
    elif suffix == XISF_SUFFIX:
        from astromosaic.io.xisf import open_xisf_panel

        opened = open_xisf_panel(path, max_tile_bytes=max_tile_bytes, sky_mask=supplied)
    elif suffix in RAW_SUFFIXES:
        from astromosaic.io.raw_source import open_raw_panel

        opened = open_raw_panel(
            path,
            max_tile_bytes=max_tile_bytes,
            sky_mask=supplied,
            white_balance=raw_white_balance,
        )
    else:
        opened = open_fits_panel(
            path, max_tile_bytes=max_tile_bytes, memmap=False, sky_mask=supplied
        )
    with opened as raw:
        source = enhancement(raw) if enhancement is not None else raw
        if isinstance(sky_mask, SourceMask):
            yield _ContentSelectedSource(source, sky_mask, SKY, max_tile_bytes)
        elif foreground_mask is not None:
            yield _ContentSelectedSource(source, foreground_mask, FOREGROUND, max_tile_bytes)
        else:
            yield source
