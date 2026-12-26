"""Detect SIFT features on the ground label of one panel, away from other labels."""

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from importlib import import_module
from threading import Lock
from types import ModuleType
from typing import Any

import numpy as np
from numpy.typing import NDArray
from scipy.ndimage import distance_transform_cdt

from astromosaic.core.job import JobContext
from astromosaic.core.masks import FOREGROUND, SourceMask, bounded_grid, grid_cells
from astromosaic.geometry.camera import LensIntrinsics
from astromosaic.io import PanelSource
from astromosaic.pipeline.masking import MATCHING_EDGE, read_thumbnail
from astromosaic.pipeline.step_store import Step

# Ground fills only part of a frame; 12 per cell kept 268-455 features on pano16-denoise
# and too few pair matches. 32 keeps 643-1147 (S2 real-data run, 2026-12-05).
_MAX_PER_CELL = 32
_SPREAD_EDGE = 12
_MIB = 1024**2
_SIFT_LOCK = Lock()


@dataclass(frozen=True, slots=True)
class GroundFeatures:
    """Ground features of one panel in source pixels and the panel camera frame."""

    panel: int
    x: NDArray[np.float64]
    y: NDArray[np.float64]
    descriptors: NDArray[np.float32]
    rays: NDArray[np.float64]
    source_size: tuple[int, int]
    ground_cells: int
    empty_reason: str | None = None  # why no features were found, when none were


@dataclass(frozen=True, slots=True)
class GroundPoints:
    """What detection finds on one panel, before a lens turns the points into rays."""

    x: NDArray[np.float64]
    y: NDArray[np.float64]
    descriptors: NDArray[np.float32]
    source_size: tuple[int, int]
    ground_cells: int
    empty_reason: str | None = None

    def features(self, panel: int, lens: LensIntrinsics) -> GroundFeatures:
        rays, valid = lens.pixels_to_rays(self.x, self.y)
        keep = np.flatnonzero(valid)
        return GroundFeatures(
            panel,
            self.x[keep],
            self.y[keep],
            self.descriptors[keep],
            rays[keep],
            self.source_size,
            self.ground_cells,
            self.empty_reason,
        )


def _point_arrays(points: GroundPoints) -> dict[str, NDArray[Any]]:
    return {
        "x": points.x,
        "y": points.y,
        "descriptors": points.descriptors,
        "size": np.array(points.source_size),
        "ground_cells": np.array(points.ground_cells),
        "reason": np.array(points.empty_reason or ""),
    }


def _points_from(data: Mapping[str, NDArray[Any]]) -> GroundPoints:
    width, height = (int(value) for value in data["size"])
    return GroundPoints(
        np.asarray(data["x"], np.float64),
        np.asarray(data["y"], np.float64),
        np.asarray(data["descriptors"], np.float32),
        (width, height),
        int(data["ground_cells"]),
        str(data["reason"]) or None,
    )


# Kept for the next Align. Raise the version together with ``detect_ground_points``.
GROUND_POINTS: Step[GroundPoints] = Step("ground-features", 1, _point_arrays, _points_from)


def require_backend() -> ModuleType:
    try:
        backend = import_module("cv2")
        if not hasattr(backend, "SIFT_create"):
            raise ImportError("The installed cv2 module does not provide SIFT.")
    except (ImportError, OSError) as error:
        raise ValueError("Ground stitching requires the optional OpenCV SIFT backend.") from error
    return backend


def _view(source: PanelSource, available: int) -> tuple[int, tuple[int, int], int]:
    panel_size = source.descriptor.width, source.descriptor.height
    for edge in range(MATCHING_EDGE, 255, -16):
        width, height = bounded_grid(panel_size, edge)
        # One SIFT worker: pyramids, native buffers and capped descriptors. The 272 bytes per
        # view pixel is a conservative round-up of the peak resident bytes measured on the
        # 768 px view of pano16-denoise (S2 real-data run, 2026-12-05); re-measure before
        # lowering it. 8 MiB covers the fixed OpenCV overhead.
        reserve = 272 * width * height + 8 * _MIB
        if reserve <= available:
            return edge, (width, height), reserve
    raise ValueError("The working budget cannot fit the smallest ground matching view.")


def _source_coordinate(
    value: NDArray[np.float64], source_span: int, view_span: int
) -> NDArray[np.float64]:
    # Each view sample is the mean of [edge[i], edge[i+1]) in the source raster.
    edges = np.arange(view_span + 1, dtype=np.int64) * source_span // view_span
    return np.interp(value, np.arange(view_span), (edges[:-1] + edges[1:] - 1) / 2)


def matching_view(source: PanelSource, budget: int) -> tuple[int, int]:
    """The longest side of the view that SIFT reads, and the bytes this takes.

    The view changes the features. It therefore follows from the whole budget, however many
    panels are measured at once.
    """
    edge, _, reserve = _view(source, budget)
    return edge, reserve


def _empty(size: tuple[int, int], ground_cells: int, reason: str) -> GroundPoints:
    return GroundPoints(
        np.empty(0, np.float64),
        np.empty(0, np.float64),
        np.empty((0, 128), np.float32),
        size,
        ground_cells,
        reason,
    )


def _enhanced(
    pixels: NDArray[np.float32], valid: NDArray[np.bool_], cv: ModuleType, clahe: bool
) -> NDArray[np.uint8]:
    samples = pixels[valid].astype(np.float64)
    low, high = np.percentile(samples, (1, 99.5))
    if high <= low:
        return np.zeros(pixels.shape, np.uint8)
    unit = np.clip((np.where(valid, pixels, low) - low) / (high - low), 0.0, 1.0)
    # Log compression lifts dark terrain; CLAHE then evens the local contrast.
    stretched = np.log1p(1000.0 * unit) / np.log1p(1000.0)
    view: NDArray[np.uint8] = np.rint(stretched * 255).astype(np.uint8)
    if not clahe:
        return view
    enhanced: NDArray[np.uint8] = cv.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8)).apply(view)
    return enhanced


def detect_ground_features(
    source: PanelSource,
    mask: SourceMask,
    lens: LensIntrinsics,
    panel: int,
    budget: int,
    context: JobContext,
    *,
    margin_cells: int = 2,
    max_features: int = 2000,
    clahe: bool = True,
) -> GroundFeatures:
    """The ground features of one panel, see ``detect_ground_points``."""
    points = detect_ground_points(
        source,
        mask,
        budget,
        context,
        margin_cells=margin_cells,
        max_features=max_features,
        clahe=clahe,
    )
    return points.features(panel, lens)


def detect_ground_points(
    source: PanelSource,
    mask: SourceMask,
    budget: int,
    context: JobContext,
    *,
    margin_cells: int = 2,
    max_features: int = 2000,
    clahe: bool = True,
) -> GroundPoints:
    """Return SIFT features on ground cells, at least ``margin_cells`` from non-ground.

    The margin is the chessboard distance, in mask cells, to the nearest cell whose
    label is not FOREGROUND (sky or unclassified). The image border is not a
    boundary. At most ``_MAX_PER_CELL`` features are kept per cell of a coarse grid over the
    matching view, then the strongest ``max_features`` overall.
    """
    context.check_cancelled()
    size = source.descriptor.width, source.descriptor.height
    if mask.source_size != size:
        raise ValueError("The ground mask does not match the panel size.")
    if margin_cells < 0 or max_features < 1:
        raise ValueError("Expected a non-negative margin and a positive feature limit.")
    grid = mask.grid()
    ground = grid == FOREGROUND
    if ground.all():
        distance = np.full(grid.shape, np.iinfo(np.int32).max, dtype=np.int64)
    else:
        distance = distance_transform_cdt(ground, metric="chessboard")
    allowed = ground & (distance >= margin_cells)
    ground_cells = int(allowed.sum())
    if not ground_cells:
        reason = (
            "The mask has no ground label."
            if not ground.any()
            else "No ground cell is far enough from the sky edge; lower the margin or widen the ground."
        )
        return _empty(size, 0, reason)

    cv = require_backend()
    edge, (width, height), reserve = _view(source, budget)
    thumb = read_thumbnail(source, edge, reserve, context, complete_support=True)
    if int(thumb.valid.sum()) < 64:
        return _empty(size, ground_cells, "The matching view has too few valid pixels.")

    # Cell centers of the matching view, looked up in the (coarser) mask grid.
    grid_width, grid_height = mask.size
    cx = _source_coordinate(np.arange(width, dtype=np.float64), size[0], width)
    cy = _source_coordinate(np.arange(height, dtype=np.float64), size[1], height)
    columns = grid_cells(0, size[0], size[0], grid_width)[np.rint(cx).astype(np.int64)]
    rows = grid_cells(0, size[1], size[1], grid_height)[np.rint(cy).astype(np.int64)]
    detect_mask = (allowed[rows[:, None], columns] & thumb.valid).astype(np.uint8)
    if not detect_mask.any():
        return _empty(size, ground_cells, "The ground cells lie outside the valid image.")

    context.check_cancelled()
    with _SIFT_LOCK:
        threads = cv.getNumThreads()
        cv.setNumThreads(1)
        try:
            view = _enhanced(thumb.pixels, thumb.valid, cv, clahe)
            # OpenCV's default is 0.04. 0.018 was chosen in the S2 run on pano16-denoise, where
            # it kept the 643-1147 features per panel noted at _MAX_PER_CELL.
            sift = cv.SIFT_create(contrastThreshold=0.018, enable_precise_upscale=True)
            found = sift.detect(view, detect_mask)
            xs = np.array([key.pt[0] for key in found], dtype=np.float64)
            ys = np.array([key.pt[1] for key in found], dtype=np.float64)
            sx = _source_coordinate(xs, size[0], width)
            sy = _source_coordinate(ys, size[1], height)
            # Re-check each keypoint at its own source pixel in the mask grid.
            px = np.clip(np.floor(sx).astype(np.int64), 0, size[0] - 1)
            py = np.clip(np.floor(sy).astype(np.int64), 0, size[1] - 1)
            inside = allowed[
                grid_cells(0, size[1], size[1], grid_height)[py],
                grid_cells(0, size[0], size[0], grid_width)[px],
            ]
            spread_w, spread_h = bounded_grid((width, height), _SPREAD_EDGE)
            chosen: list[int] = []
            cells: Counter[tuple[int, int]] = Counter()
            order = sorted(
                np.flatnonzero(inside).tolist(),
                key=lambda i: (-found[i].response, ys[i], xs[i], found[i].size, found[i].angle),
            )
            for i in order:
                cell = (
                    min(int(xs[i] * spread_w / width), spread_w - 1),
                    min(int(ys[i] * spread_h / height), spread_h - 1),
                )
                if cells[cell] >= _MAX_PER_CELL:
                    continue
                cells[cell] += 1
                chosen.append(i)
                if len(chosen) == max_features:
                    break
            if not chosen:
                return _empty(size, ground_cells, "SIFT found no features on the ground.")
            keys, descriptors = sift.compute(view, [found[i] for i in chosen])
            if len(keys) != len(chosen) or descriptors.shape != (len(chosen), 128):
                raise ValueError("The SIFT backend returned an unexpected descriptor shape.")
        except cv.error as error:
            raise ValueError(f"Ground feature extraction failed: {error}") from error
        finally:
            cv.setNumThreads(threads)
    context.check_cancelled()

    return GroundPoints(
        sx[chosen], sy[chosen], np.asarray(descriptors, np.float32), size, ground_cells
    )
