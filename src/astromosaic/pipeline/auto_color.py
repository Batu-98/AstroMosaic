"""Measure the color of catalog stars on the panels of the tonal solve.

The alignment gives the sky position of every pixel, so the stars need no detection. Their
light is read on the reduced decode-cache level that the tonal solve already holds.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace
from threading import Lock
from typing import Any

import numpy as np
from astropy.coordinates import SkyCoord
from numpy.typing import NDArray

from astromosaic.astrometry.star_catalog import (
    CatalogError,
    ColorStars,
    catalog_id,
    find_catalog,
    load_color_stars,
)
from astromosaic.core.job import JobContext
from astromosaic.core.step_counts import record_step
from astromosaic.geometry.camera_sky import geometry_key
from astromosaic.io.decode_cache import CacheLevel
from astromosaic.photometry import PanelCorrection
from astromosaic.photometry.star_color import StarColor, star_color
from astromosaic.pipeline.step_store import Step, StepStore
from astromosaic.pipeline.tonal_fit import TonalPanel, _footprint

type FloatArray = NDArray[np.float64]

NOT_ALIGNED = "Run Align again to place the panels on the star catalog"
NOT_STANDARD = "Needs Standard brightness"
NO_CATALOG = "Star catalog not found"
NO_LEVELS = "The panels have no reduced copy in the image cache"
# Brighter stars are often saturated, and a denoised picture shows them in another color than
# the camera file. Fainter ones drown in the noise of a single exposure.
MAGNITUDES = (6.5, 7.5)
_CORE = 1  # half size of the summed square, in reduced pixels
_RING = 3  # the background starts at this distance
_HALF = 4


def _encode(result: StarColor) -> dict[str, NDArray[Any]]:
    values = (result.red_stops, result.blue_stops, result.red_error, result.blue_error)
    return {
        "gains": np.array(result.gains or (), dtype=np.float64),
        "stars": np.array(result.stars),
        "values": np.array(values, dtype=np.float64),
        "reason": np.array(result.reason or ""),
    }


def _decode(data: Mapping[str, NDArray[Any]]) -> StarColor:
    gains = [float(gain) for gain in data["gains"]]
    red, blue, red_error, blue_error = (float(value) for value in data["values"])
    return StarColor(
        (gains[0], gains[1], gains[2]) if gains else None,
        int(data["stars"]),
        red,
        blue,
        red_error,
        blue_error,
        str(data["reason"]) or None,
    )


# 2: only stars fainter than magnitude 6.5.
STAR_COLOR: Step[StarColor] = Step("star-color", 2, _encode, _decode)

# Without a step store, every detail window of a preview would measure again.
_lock = Lock()
_last: tuple[tuple[str], StarColor] | None = None


def measure_star_color(
    panels: Sequence[TonalPanel],
    corrections: Sequence[PanelCorrection | None],
    context: JobContext,
    *,
    store: StepStore,
) -> StarColor:
    """The gains for panels on the sky, with the corrections the renderer applies to them."""
    global _last
    directory = find_catalog(context.star_catalog)
    if directory is None:
        return StarColor(reason=NO_CATALOG)
    try:
        catalog = catalog_id(directory)
        inputs = (repr((
            catalog,
            [
                (panel.key, panel.level.factor, geometry_key(panel.geometry), _terms(correction))
                for panel, correction in zip(panels, corrections, strict=True)
            ],
        )),)  # fmt: skip
        with _lock:
            if _last is not None and _last[0] == inputs:
                return _last[1]
        found = store.load(STAR_COLOR, inputs)
        if found is not None:
            result = found.value
        else:
            result = _measure(
                panels, corrections, load_color_stars(directory, *MAGNITUDES), context
            )
            record_step(STAR_COLOR.name, "computed")
            store.save(STAR_COLOR, inputs, result)
    except CatalogError:
        return StarColor(reason="The star catalog cannot be read")
    with _lock:
        _last = inputs, result
    return result


def _terms(correction: PanelCorrection | None) -> tuple[object, ...]:
    """What scales the light of a star; offsets cancel against its background."""
    if correction is None:
        return ()
    tonal = correction.tonal
    if tonal is None:
        return (correction.gain,)
    return (correction.gain, tonal.gain, tonal.vignetting, tonal.center, tonal.radius)


def _measure(
    panels: Sequence[TonalPanel],
    corrections: Sequence[PanelCorrection | None],
    stars: ColorStars,
    context: JobContext,
) -> StarColor:
    fluxes, rows = [np.zeros((0, 3))], [np.zeros(0, dtype=np.int64)]
    for panel, correction in zip(panels, corrections, strict=True):
        context.check_cancelled()
        cap = _footprint(panel)
        if cap is None:
            continue
        near = np.flatnonzero(stars.vectors @ cap[0] >= np.cos(min(cap[1], np.pi)))
        x, y, z = stars.vectors[near].T
        sky = SkyCoord(x=x, y=y, z=z, representation_type="cartesian", frame="icrs")
        place = np.asarray(panel.geometry.inverse(sky), dtype=np.float64).reshape(-1, 2)
        flux, ok = _light(panel.level, place[:, 0], place[:, 1])
        if not ok.any():
            continue
        flux = flux[ok]
        flux *= _scale(correction, place[ok, 0], place[ok, 1], panel.width, panel.height)
        fluxes.append(flux)
        rows.append(near[ok])
    row = np.concatenate(rows)
    return star_color(np.concatenate(fluxes), stars.magnitude[row], stars.color[row], row)


def _scale(
    correction: PanelCorrection | None, x: FloatArray, y: FloatArray, width: int, height: int
) -> FloatArray:
    """How much the correction multiplies the light at each place, per channel."""
    scale = np.ones((x.size, 3))
    if correction is not None:
        tonal = correction.tonal
        if tonal is not None:
            zero = (0.0, 0.0, 0.0)
            tonal = replace(tonal, offset=zero, gradient=(zero,) * 5, sky=None)
        PanelCorrection(gain=correction.gain, tonal=tonal).apply(scale, x, y, width, height)
    return scale


def _light(level: CacheLevel, x: FloatArray, y: FloatArray) -> tuple[FloatArray, NDArray[np.bool_]]:
    """RGB light above the background around source points; valid only on whole windows."""
    finite = np.isfinite(x) & np.isfinite(y)
    size = max(level.width, level.height) * level.factor
    places = []
    for value, length in ((y, level.height), (x, level.width)):
        value = np.clip(np.where(finite, value, -size), -size, 2 * size)
        place = np.rint((value - (level.factor - 1) / 2) / level.factor).astype(np.int64)
        finite &= (place >= _HALF) & (place < length - _HALF)
        places.append(place)
    flux = np.full((x.size, 3), np.nan)
    index = np.flatnonzero(finite)
    if not index.size:
        return flux, finite
    dy, dx = (step.ravel() for step in np.mgrid[-_HALF : _HALF + 1, -_HALF : _HALF + 1])
    rows, columns = places[0][index, None] + dy, places[1][index, None] + dx
    whole = np.asarray(level.valid[rows, columns], dtype=np.bool_).all(axis=1)
    index = index[whole]
    pixels = np.asarray(level.pixels[rows[whole], columns[whole]], dtype=np.float64)
    distance = np.maximum(np.abs(dx), np.abs(dy))
    background = np.median(pixels[:, distance >= _RING], axis=1)
    flux[index] = (pixels[:, distance <= _CORE] - background[:, None]).sum(axis=1)
    ok = np.zeros(x.size, dtype=np.bool_)
    ok[index] = True
    return flux, ok
