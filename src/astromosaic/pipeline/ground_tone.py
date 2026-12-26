"""Ground overlap samples and the cached ground tone fit of a prepared ground set.

Each ground panel is rendered alone on a sampling grid with its current (shared sky)
correction. The grid follows from the panels' geometry alone, so where the user looks does
not change the gains. The coverage is eroded so that frame edges and the ridge
stay out, and matched pixels of every overlap are split on a checkerboard of blocks into
a fit half and a held-out test half for the seam report.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray
from scipy import ndimage

from astromosaic.core import Region
from astromosaic.core.job import JobContext
from astromosaic.core.step_counts import record_step
from astromosaic.geometry.camera_sky import geometry_key, pixel_scale_arcsec
from astromosaic.io.decode_cache import CachedPanelSource
from astromosaic.photometry import PanelCorrection, TonalTerms
from astromosaic.photometry.ground_tone import (
    GroundPair,
    GroundPairStep,
    GroundTone,
    solve_ground_tone,
)
from astromosaic.pipeline.framing import FrameLock, fit_preview_grid
from astromosaic.pipeline.mosaic import RenderSpec, _Panel, _PreparedMosaic, _WorkingBudget
from astromosaic.pipeline.photo_color import raw_settings
from astromosaic.pipeline.step_store import Inputs, Step, default_step_store

SAMPLE_WIDTH = 1536  # samples along the longest edge of the sampling grid
_COARSE_ARCSEC = 60.0  # the grid that only measures how far the panels reach
_TILE = 256  # fixed, because the reduced level of a read is chosen per tile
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


def sampling_grid(prepared: _PreparedMosaic, context: JobContext) -> RenderSpec:
    """The equal-area grid around the ground panels, from their geometry alone.

    It is no finer than the panels' own pixels.
    """
    panels = [
        (
            Path(panel.name),
            panel.geometry,
            Region(0, 0, panel.source.descriptor.width, panel.source.descriptor.height),
        )
        for panel in prepared.panels
    ]
    spec = RenderSpec(
        (0.0, 0.0),
        (1, 1),
        _COARSE_ARCSEC,
        tile_size=_TILE,
        max_working_bytes=prepared.spec.max_working_bytes,
        projection="ZEA",
    )
    locks: frozenset[FrameLock] = frozenset(("scale",))
    reach = fit_preview_grid(spec, panels, context, locks=locks).grid.output_region()
    native = float(np.median([pixel_scale_arcsec(panel.geometry) for panel in prepared.panels]))
    scale = max(native, _COARSE_ARCSEC * max(reach.width, reach.height) / SAMPLE_WIDTH)
    return fit_preview_grid(replace(spec, scale_arcsec=scale), panels, context, locks=locks).grid


def ground_pairs(prepared: _PreparedMosaic, context: JobContext) -> list[GroundPair]:
    """Matched pixels of every overlapping pair of ground panels on the sampling grid."""
    grid = sampling_grid(prepared, context)
    region = grid.output_region()
    width, height = region.width, region.height
    sampled = replace(prepared, target=grid.output_geometry(), size=(width, height), spec=grid)
    images = []
    for index in range(len(prepared.panels)):
        context.check_cancelled()
        images.append(_render_alone(sampled, index, width, height, context))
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


def _for_sampling(prepared: _PreparedMosaic) -> _PreparedMosaic:
    """The set as a preview reads it, so that an export gets the ground tone that was shown.

    The sampling grid is much coarser than the panels. An export's single full-resolution
    pixels carry their noise into the gains of dark channels; the averaged levels do not.
    """
    panels = [
        replace(panel, source=panel.source.with_pyramid())
        if isinstance(panel.source, CachedPanelSource)
        else panel
        for panel in prepared.panels
    ]
    return replace(prepared, panels=panels, preview=True, visual_only=True)


def _key(prepared: _PreparedMosaic, anchors: Sequence[bool]) -> object:
    return (
        prepared.channels,
        prepared.preview,
        prepared.visual_only,
        tuple(anchors),
        tuple(
            (
                panel.name,
                panel.source.descriptor.fingerprint,
                panel.source.descriptor.mask_provenance,
                getattr(panel.source, "content_key", None),
                getattr(panel.source, "key", None),
                getattr(panel.source, "pyramid", None),
                getattr(panel.source, "decode_settings", None),
                raw_settings(panel.source),
                geometry_key(panel.geometry),
                repr(panel.correction),
            )
            for panel in prepared.panels
        ),
    )


def _correction_inputs(correction: PanelCorrection | None) -> Inputs:
    if correction is None:
        return ()
    tonal = correction.tonal
    values = [*correction.shift, correction.gain, *correction.background]
    if tonal is not None:
        values += [*tonal.gain, *tonal.offset, *(x for row in tonal.gradient for x in row)]
        values += [x for row in tonal.vignetting for x in row]
        values += [*tonal.center, tonal.radius]
    return tuple(float(value) for value in values)


def _panel_inputs(panel: _Panel) -> Inputs | None:
    """What decides a panel's samples; None when the decode cache does not name its pixels."""
    source, correction = panel.source, panel.correction
    if not isinstance(source, CachedPanelSource):
        return None
    if correction is not None and correction.tonal is not None and correction.tonal.sky is not None:
        return None  # a sky weight has no short name
    return (
        source.key,
        source.pyramid,
        geometry_key(panel.geometry),
        _correction_inputs(correction),
    )


def _store_inputs(prepared: _PreparedMosaic, anchors: Sequence[bool]) -> Inputs | None:
    panels = [_panel_inputs(panel) for panel in prepared.panels]
    known = tuple(item for item in panels if item is not None)
    if len(known) != len(panels):
        return None
    return (
        prepared.channels,
        prepared.preview,
        prepared.visual_only,
        tuple(bool(anchor) for anchor in anchors),
        known,
    )


def _encode_tone(tone: GroundTone) -> dict[str, NDArray[Any]]:
    channels = tone.gains.shape[1]
    return {
        "gains": tone.gains,
        "pairs": np.array(
            [(step.first, step.second, step.pixels) for step in tone.steps], dtype=np.int64
        ).reshape(-1, 3),
        "before": np.array([step.before for step in tone.steps]).reshape(-1, channels),
        "after": np.array([step.after for step in tone.steps]).reshape(-1, channels),
        "notes": np.array(json.dumps(tone.notes)),
    }


def _decode_tone(data: Mapping[str, NDArray[Any]]) -> GroundTone:
    steps = tuple(
        GroundPairStep(
            int(pair[0]),
            int(pair[1]),
            int(pair[2]),
            tuple(float(value) for value in before),
            tuple(float(value) for value in after),
        )
        for pair, before, after in zip(data["pairs"], data["before"], data["after"], strict=True)
    )
    gains = np.array(data["gains"], dtype=np.float64)
    return GroundTone(gains, steps, tuple(str(note) for note in json.loads(str(data["notes"]))))


# Raise the version when this module, photometry/ground_tone.py, the sampling grid in
# framing.py or the tile renderer changes the result.
GROUND_TONE: Step[GroundTone] = Step("ground-tone", 1, _encode_tone, _decode_tone)


def fit_ground_tone(
    prepared: _PreparedMosaic, anchors: Sequence[bool], context: JobContext
) -> GroundTone:
    """The ground tone of ``prepared``, which its view does not change.

    The last fit is reused for the same inputs, and that of cached panels also after a restart.
    """
    global _cached
    prepared = _for_sampling(prepared)
    key = _key(prepared, anchors)
    with _cache_lock:
        if _cached is not None and _cached[0] == key:
            return _cached[1]

    def compute() -> GroundTone:
        if context.on_stage is not None:
            context.on_stage("ground-tone")
        pairs = ground_pairs(prepared, context)
        tone = solve_ground_tone(len(prepared.panels), prepared.channels, pairs, anchors)
        record_step("ground-tone", "computed")
        return tone

    inputs = _store_inputs(prepared, anchors)
    tone = compute() if inputs is None else default_step_store().get(GROUND_TONE, inputs, compute)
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
