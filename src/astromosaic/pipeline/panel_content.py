"""A panel's finished native labels and gap fill, computed once and kept in the cache folder.

Refining a mask edge and filling the horizon gap need hundreds of source pixels around every
tile. An export, a close view and a cache build read the same panel in many tiles, so the work
for that margin is repeated many times. This module does it once per panel, in strips, and
keeps the result beside the decode cache entries:

- ``labels-<key>``: one byte per source pixel, the refined label.
- ``fill-<key>``: the pixels that the gap fill changes, sorted by row, with their values
  before the photo decode.

The key names everything that decides the result. ``DecodeCache.trim`` counts the folders and
deletes the oldest like every other entry. Nothing here is needed for a correct picture: when
the cache cannot be used, the views compute their tiles as before.
"""

from __future__ import annotations

import json
import os
import shutil
import traceback
from collections.abc import Callable
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from astromosaic.core import Region
from astromosaic.core.job import JobContext
from astromosaic.core.masks import FOREGROUND, SKY, SourceMask
from astromosaic.core.step_counts import record_step
from astromosaic.io import PanelSource, SharedReads, select_content
from astromosaic.io.decode_cache import DecodeCache, evict
from astromosaic.io.partials import partial_path
from astromosaic.pipeline.edge_refine import EdgeRefiner
from astromosaic.pipeline.horizon_gap import GapFill, GapFilledSource, GapModel
from astromosaic.pipeline.panel_steps import mask_inputs
from astromosaic.pipeline.step_store import Inputs

_VERSION = 1  # raise it whenever the refinement or the fill changes its result
_ENTRY_FILE = "entry.json"
_MIN_ROWS = 256

type Arrays = dict[str, NDArray[Any]]


@dataclass(frozen=True, slots=True, eq=False)
class LabelMap:
    """The refined label of every source pixel, read through a memory map."""

    folder: Path
    labels: NDArray[np.uint8]

    def __call__(self, region: Region) -> NDArray[np.uint8]:
        return np.array(self.labels[region.slices])


@dataclass(frozen=True, slots=True, eq=False)
class FillMap:
    """The pixels that the gap fill changes; ``starts[y]`` is the first entry of row ``y``."""

    folder: Path
    starts: NDArray[np.int64]
    columns: NDArray[np.int32]
    values: NDArray[np.floating]
    valid: NDArray[np.bool_]

    def within(self, region: Region) -> GapFill:
        starts = np.asarray(self.starts[region.y : region.y + region.height + 1])
        part = slice(int(starts[0]), int(starts[-1]))
        columns = np.asarray(self.columns[part], dtype=np.int64)
        rows = np.repeat(np.arange(region.height, dtype=np.int64), np.diff(starts))
        inside = (columns >= region.x) & (columns < region.x + region.width)
        return GapFill(
            rows[inside],
            columns[inside] - region.x,
            np.asarray(self.values[part])[inside],
            np.asarray(self.valid[part])[inside],
        )


@dataclass(frozen=True, slots=True, eq=False)
class PanelContent:
    """What is known of a panel's content; None for a part that must be computed per tile."""

    labels: LabelMap | None = None
    fill: FillMap | None = None


def panel_content(
    cache: DecodeCache,
    source: PanelSource,
    mask: SourceMask,
    refiner: EdgeRefiner | None,
    model: GapModel | None,
    band_px: int,
    pixels: Inputs,
    build_bytes: int,
    context: JobContext,
) -> PanelContent:
    """The finished content of a panel, computed now unless the cache has it.

    ``pixels`` names the pixels of ``source`` (``panel_steps.pixels_inputs``). Without a
    refiner the labels are the mask's cells, and without a model there is no fill; neither is
    stored then. A cache that cannot be written gives an empty content.
    """
    label_inputs: Inputs = (pixels, mask_inputs(mask), _refiner_inputs(refiner))
    labels = fill = None
    try:
        if refiner is not None:
            labels = _open_labels(cache.entry("labels-" + _key(label_inputs)), mask.source_size)
            if labels is None:
                folder = _store(
                    cache,
                    "labels-" + _key(label_inputs),
                    lambda part: _write_labels(part, source, mask, refiner, build_bytes, context),
                )
                labels = _open_labels(folder, mask.source_size)
                record_step("panel-labels", "computed")
        if model is not None and band_px > 0:
            key = "fill-" + _key((label_inputs, int(band_px), _model_inputs(model)))
            fill = _open_fill(cache.entry(key), mask.source_size[1])
            if fill is None:
                view = GapFilledSource(
                    source, mask, model, band_px, build_bytes, refiner,
                    SharedReads(source, mask, refiner, labels),
                )
                _store(cache, key, lambda part: _write_fill(part, view, build_bytes, context))
                fill = _open_fill(cache.entry(key), mask.source_size[1])
                record_step("panel-fill", "computed")
    except OSError:
        return PanelContent(labels, None)
    return PanelContent(labels, fill)


def open_label_map(folder: Path, size: tuple[int, int]) -> LabelMap:
    """The stored labels in ``folder``; an ``OSError`` when they are gone or damaged."""
    labels = _open_labels(folder, size)
    if labels is None:
        raise OSError("The stored mask edge of a panel is gone.")
    return labels


def open_fill_map(folder: Path, height: int) -> FillMap:
    """The stored gap fill in ``folder``; an ``OSError`` when it is gone or damaged."""
    fill = _open_fill(folder, height)
    if fill is None:
        raise OSError("The stored gap fill of a panel is gone.")
    return fill


def _key(inputs: Inputs) -> str:
    return sha256(repr((_VERSION, inputs)).encode("utf-8")).hexdigest()[:32]


def _refiner_inputs(refiner: EdgeRefiner | None) -> Inputs | None:
    if refiner is None:
        return None
    return (int(refiner.band_px), int(refiner.radius), float(refiner.eps), float(refiner.fill))


def _model_inputs(model: GapModel) -> Inputs:
    coefficients = model.coefficients
    return (
        None if coefficients is None else np.asarray(coefficients, dtype=np.float64).tobytes(),
        np.asarray(model.sigma, dtype=np.float64).tobytes(),
        model.fallback,
    )


def _store(cache: DecodeCache, name: str, write: Callable[[Path], dict[str, Any]]) -> Path:
    """Write a folder under a temporary name and rename it when it is complete."""
    cache.root.mkdir(parents=True, exist_ok=True)
    final = cache.entry(name)
    partial = partial_path(cache.root, name)
    try:
        partial.mkdir()
        entry = write(partial)
        (partial / _ENTRY_FILE).write_text(json.dumps(entry), "utf-8")
        if final.exists() and not evict(final):  # damaged, or another process published it
            return final
        partial.rename(final)
    except OSError:
        if not (final / _ENTRY_FILE).exists():
            raise
    except BaseException as error:
        traceback.clear_frames(error.__traceback__)  # frames hold open memory maps
        raise
    finally:
        shutil.rmtree(partial, ignore_errors=True)
    return final


def _load(folder: Path, *names: str) -> Arrays | None:
    """The mapped arrays of a complete folder, or None when one is missing or damaged."""
    try:
        json.loads((folder / _ENTRY_FILE).read_text("utf-8"))
        arrays = {name: np.load(str(folder / f"{name}.npy"), mmap_mode="r") for name in names}
        os.utime(folder / _ENTRY_FILE)  # recently used, for trimming
    except (OSError, ValueError, EOFError):
        return None
    return arrays


def _open_labels(folder: Path, size: tuple[int, int]) -> LabelMap | None:
    arrays = _load(folder, "labels")
    if arrays is None or arrays["labels"].shape != (size[1], size[0]):
        return None
    return LabelMap(folder, arrays["labels"])


def _open_fill(folder: Path, height: int) -> FillMap | None:
    arrays = _load(folder, "starts", "columns", "values", "valid")
    if arrays is None or arrays["starts"].shape != (height + 1,):
        return None
    count = int(arrays["starts"][-1])
    if any(len(arrays[part]) < count for part in ("columns", "values", "valid")):
        return None
    return FillMap(
        folder,
        np.array(arrays["starts"]),
        arrays["columns"],
        arrays["values"],
        arrays["valid"],
    )


def _strips(source: PanelSource, halo: int, build_bytes: int) -> list[Region]:
    """Full-width strips, at least twice as tall as the halo unless the budget is too small."""
    width, height = source.descriptor.width, source.descriptor.height
    rows = min(height, max(_MIN_ROWS, 4 * halo))
    while rows > 1 and source.tile_bytes(Region(0, 0, width, rows)) > build_bytes:
        rows = max(1, rows // 2)
    return [Region(0, top, width, min(rows, height - top)) for top in range(0, height, rows)]


def _write_labels(
    folder: Path,
    source: PanelSource,
    mask: SourceMask,
    refiner: EdgeRefiner,
    build_bytes: int,
    context: JobContext,
) -> dict[str, Any]:
    width, height = mask.source_size
    out = np.lib.format.open_memmap(
        str(folder / "labels.npy"), mode="w+", dtype=np.uint8, shape=(height, width)
    )
    reads = SharedReads(source, mask, refiner)
    # A view's budget covers the halo that its strips read.
    view = select_content(source, mask, SKY, build_bytes, refiner, reads)
    halo = refiner.halo
    for strip in _strips(view, halo, build_bytes):
        context.check_cancelled()
        grown = strip.with_halo(width, height, halo)
        saved = mask.read_labels(grown)
        if (saved == SKY).any() and (saved == FOREGROUND).any():
            _, labels = reads.read(grown)
            top = strip.y - grown.y
            out[strip.slices] = labels[top : top + strip.height]
        else:  # no boundary near: the refiner would return the mask's cells
            out[strip.slices] = saved[strip.y - grown.y : strip.y - grown.y + strip.height]
    out.flush()
    del out
    return {"version": _VERSION}


def _write_fill(
    folder: Path, view: GapFilledSource, build_bytes: int, context: JobContext
) -> dict[str, Any]:
    height = view.descriptor.height
    counts = np.zeros(height, dtype=np.int64)
    columns, values, valid = [], [], []
    for strip in _strips(view, view.fill_margin, build_bytes):
        context.check_cancelled()
        if not view.fills(strip):
            continue
        fill = view.fill_within(strip)
        order = np.lexsort((fill.column, fill.row))
        counts[strip.y : strip.y + strip.height] = np.bincount(fill.row, minlength=strip.height)
        columns.append(fill.column[order].astype(np.int32))
        values.append(fill.values[order])
        valid.append(fill.valid[order])
    channels = (3,) if view.descriptor.channel_layout == "rgb" else ()
    arrays: Arrays = {
        "starts": np.concatenate((np.zeros(1, dtype=np.int64), np.cumsum(counts))),
        "columns": np.concatenate(columns) if columns else np.zeros(0, dtype=np.int32),
        "values": np.concatenate(values) if values else np.zeros((0, *channels), np.float32),
        "valid": np.concatenate(valid) if valid else np.zeros(0, dtype=np.bool_),
    }
    for name, array in arrays.items():
        np.save(str(folder / f"{name}.npy"), array)
    return {"version": _VERSION}
