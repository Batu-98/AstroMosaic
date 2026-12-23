"""Ground overlap samples and the cached ground tone fit of a prepared ground set.

Each ground panel is rendered alone on a reduced copy of the composition grid with its
current (shared sky) correction. The coverage is eroded so that frame edges and the ridge
stay out, and matched pixels of every overlap are split on a checkerboard of blocks into
a fit half and a held-out test half for the seam report.
"""

from __future__ import annotations

import threading
from collections.abc import Sequence
from dataclasses import replace

import numpy as np
from numpy.typing import NDArray
from scipy import ndimage

from astromosaic.core.job import JobContext
from astromosaic.geometry.camera_sky import geometry_key
from astromosaic.photometry import PanelCorrection, TonalTerms
from astromosaic.photometry.ground_tone import GroundPair, GroundTone, solve_ground_tone
from astromosaic.pipeline.mosaic import _PreparedMosaic, _WorkingBudget
from astromosaic.pipeline.photo_color import raw_settings

SAMPLE_WIDTH = 1536  # columns of the reduced sampling grid
_EROSION = 4  # sampling-grid pixels kept away from each panel's coverage edge
_BLOCK = 16  # checkerboard block size in sampling-grid pixels

_cache_lock = threading.Lock()
_cached: tuple[object, GroundTone] | None = None


def _render_alone(
    prepared: _PreparedMosaic, index: int, width: int, height: int, context: JobContext
) -> tuple[NDArray[np.float32], NDArray[np.bool_]]:
    alone = replace(prepared, panels=[prepared.panels[index]], footprint_bytes=0)
    plan = alone.raster()
    image = np.zeros((height, width, prepared.channels), dtype=np.float32)
    valid = np.zeros((height, width), dtype=bool)
    budget = _WorkingBudget(max(prepared.spec.working_bytes, 64 << 20))
    for rendered in plan.tiles(width, height, budget, context):
        tile, region = rendered.tile, rendered.tile.region
        pixels = tile.pixels if tile.pixels.ndim == 3 else tile.pixels[..., None]
        rows = slice(region.y, region.y + region.height)
        cols = slice(region.x, region.x + region.width)
        image[rows, cols] = pixels
        valid[rows, cols] = tile.valid
    return image, ndimage.binary_erosion(valid, iterations=_EROSION)


def ground_pairs(prepared: _PreparedMosaic, context: JobContext) -> list[GroundPair]:
    """Matched pixels of every overlapping pair of ground panels on the reduced grid."""
    full_width, full_height = prepared.size
    factor = min(1.0, SAMPLE_WIDTH / max(full_width, full_height))  # longest edge
    width = max(1, round(full_width * factor))
    height = max(1, round(full_height * factor))
    images = []
    for index in range(len(prepared.panels)):
        context.check_cancelled()
        images.append(_render_alone(prepared, index, width, height, context))
    rows = (np.arange(height) // _BLOCK)[:, None]
    columns = (np.arange(width) // _BLOCK)[None, :]
    fit_half = (rows + columns) % 2 == 0
    pairs = []
    for a in range(len(images)):
        for b in range(a + 1, len(images)):
            both = images[a][1] & images[b][1]
            if not np.any(both):
                continue
            fit, test = both & fit_half, both & ~fit_half
            pairs.append(
                GroundPair(
                    a,
                    b,
                    images[a][0][fit].astype(np.float64),
                    images[b][0][fit].astype(np.float64),
                    images[a][0][test].astype(np.float64),
                    images[b][0][test].astype(np.float64),
                )
            )
    return pairs


def _key(prepared: _PreparedMosaic, anchors: Sequence[bool]) -> object:
    spec = prepared.spec
    return (
        prepared.size,
        prepared.channels,
        (
            spec.center,
            spec.scale_arcsec,
            spec.rotation_deg,
            spec.crop,
            spec.projection,
            spec.panini_distance,
        ),
        repr(prepared.level),
        tuple(anchors),
        tuple(
            (
                panel.name,
                panel.source.descriptor.fingerprint,
                getattr(panel.source, "content_key", None),
                getattr(panel.source, "key", None),
                getattr(panel.source, "decode_settings", None),
                raw_settings(panel.source),
                geometry_key(panel.geometry),
                repr(panel.correction),
            )
            for panel in prepared.panels
        ),
    )


def fit_ground_tone(
    prepared: _PreparedMosaic, anchors: Sequence[bool], context: JobContext
) -> GroundTone:
    """The ground tone of ``prepared``; the last fit is reused for the same inputs."""
    global _cached
    key = _key(prepared, anchors)
    with _cache_lock:
        if _cached is not None and _cached[0] == key:
            return _cached[1]
    if context.on_stage is not None:
        context.on_stage("ground-tone")
    pairs = ground_pairs(prepared, context)
    tone = solve_ground_tone(len(prepared.panels), prepared.channels, pairs, anchors)
    with _cache_lock:
        _cached = (key, tone)
    return tone


def toned_correction(
    correction: PanelCorrection | None, gains: NDArray[np.float64]
) -> PanelCorrection:
    """``correction`` with its per-channel tonal gain multiplied by ``gains``."""
    factor = [float(gains[min(c, gains.size - 1)]) for c in range(3)]
    base = correction if correction is not None else PanelCorrection()
    tonal = base.tonal if base.tonal is not None else TonalTerms()
    gain = (tonal.gain[0] * factor[0], tonal.gain[1] * factor[1], tonal.gain[2] * factor[2])
    return replace(base, tonal=replace(tonal, gain=gain))


def apply_ground_tone(prepared: _PreparedMosaic, tone: GroundTone) -> _PreparedMosaic:
    """``prepared`` with the fitted ground gains on each panel's correction."""
    return replace(
        prepared,
        panels=[
            replace(panel, correction=toned_correction(panel.correction, tone.gains[index]))
            for index, panel in enumerate(prepared.panels)
        ],
    )
