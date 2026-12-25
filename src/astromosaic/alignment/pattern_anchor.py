"""Wide-field pattern anchors: match a panel's star rays to the bundled catalog.

The panel's detected stars become unit vectors in its frame through the
frame's camera model, so no plate model, crop or scale search is needed: the
angles between stars do not depend on where the camera points. Four-star
patterns (``star_patterns``) of the brightest stars are looked up in the
catalog's pattern tables; each hit gives a rotation from the frame to the sky,
which is accepted only when enough catalog stars fall on detected stars, far
more than chance would give (log-odds against a Poisson model of chance
matches, as in astrometry.net). The result is an ordinary ``AnchorCandidate``;
the frame's correctness and majority checks still apply.

[R8 design, Section 3](../../../docs/superpowers/specs/2026-12-12-r8-wide-field-catalog-design.md)
"""

from __future__ import annotations

from dataclasses import dataclass
from math import log, pi
from time import perf_counter

import numpy as np
from numpy.typing import NDArray
from scipy.ndimage import distance_transform_edt
from scipy.spatial import cKDTree
from scipy.stats import poisson

from astromosaic.alignment.anchors import AnchorCandidate, central_crop
from astromosaic.alignment.features import COVERAGE_CELL, StarList
from astromosaic.astrometry.star_catalog import StarCatalog
from astromosaic.astrometry.star_patterns import QUAD_BANDS, build_quads, local_maxima
from astromosaic.core.job import DEFAULT_JOB_CONTEXT, JobContext
from astromosaic.geometry.camera import PanelCamera, fit_rotation

FloatArray = NDArray[np.float64]
IndexArray = NDArray[np.intp]

ACCEPT_LOG_ODDS = log(1e9)  # astrometry.net's default odds to accept a solve
MIN_MATCHES = 8
CODE_TOLERANCE = 0.025
# The verification fits a rotation only, so the focal length must be right to a few percent:
# a larger scale error moves the stars at the field edge beyond the match radius.
ARC_TOLERANCE = 0.05
ZONE = 0.6  # pattern stars within this share of the half-diagonal
HORIZON_DEG = 5.0  # pattern stars at least this far from masked (ground) pixels
TEST_STARS = 150
QUADS_PER_BAND = 3000
BUDGET_SECONDS = 10.0
_MATCH_PX = 5.0  # base match radius; grows by _MATCH_GROWTH per pixel from the center
_MATCH_GROWTH = 0.015


@dataclass(frozen=True, slots=True)
class PatternResult:
    candidate: AnchorCandidate | None
    matches: int = 0
    log_odds: float = 0.0
    tried: int = 0
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class PanelStars:
    vectors: FloatArray  # frame vectors of the usable stars, brightest first
    x: FloatArray
    y: FloatArray
    radius_px: FloatArray  # distance from the principal point
    zone: NDArray[np.bool_]  # usable for patterns and scoring
    focal_px: float


def panel_stars(camera: PanelCamera, stars: StarList) -> PanelStars:
    lens = camera.intrinsics
    order = np.argsort(-stars.flux, kind="stable")
    x, y = stars.x[order], stars.y[order]
    vectors, valid = camera.pixels_to_vectors(x, y)
    x, y, vectors = x[valid], y[valid], vectors[valid]
    cx, cy = lens.principal_point
    radius = np.hypot(x - cx, y - cy)
    half_diagonal = float(np.hypot(lens.width, lens.height) / 2)
    zone = radius <= ZONE * half_diagonal
    coverage = np.asarray(stars.coverage, dtype=bool)
    if coverage.size and not coverage.all():
        distance = distance_transform_edt(coverage) * COVERAGE_CELL
        rows = np.clip((y // COVERAGE_CELL).astype(int), 0, coverage.shape[0] - 1)
        cols = np.clip((x // COVERAGE_CELL).astype(int), 0, coverage.shape[1] - 1)
        zone &= distance[rows, cols] >= np.radians(HORIZON_DEG) * lens.focal_px
    return PanelStars(vectors, x, y, radius, zone, lens.focal_px)


def score_pose(
    panel: PanelStars,
    rotation: FloatArray,
    catalog: StarCatalog,
    epoch: float | None,
    scale: float = 1.0,
    given: int = 0,
) -> tuple[int, float, IndexArray, IndexArray]:
    """Matches of the brightest zone stars to catalog stars for a frame-to-sky rotation.

    Returns the match count, the log-odds against chance, and the matched star
    and catalog indices. ``given`` stars matched by construction (the four stars
    of the quad that proposed the rotation) do not count as evidence.
    """
    test = np.flatnonzero(panel.zone)[:TEST_STARS]
    if len(test) < MIN_MATCHES:
        return 0, 0.0, np.empty(0, np.intp), np.empty(0, np.intp)
    sky = panel.vectors[test] @ rotation.T
    center = sky.mean(axis=0)
    center /= np.linalg.norm(center)
    reach = float(np.arccos(np.clip(sky @ center, -1, 1)).max())
    tolerance = scale * (_MATCH_PX + _MATCH_GROWTH * panel.radius_px[test]) / panel.focal_px
    found = catalog.cone(center, reach + float(tolerance.max()), 3 * len(test))
    if len(found) == 0:
        return 0, 0.0, np.empty(0, np.intp), np.empty(0, np.intp)
    catalog_sky = catalog.vectors(found, epoch)
    tree = cKDTree(catalog_sky)
    chord = 2 * np.sin(tolerance / 2)
    distance, nearest = tree.query(sky, distance_upper_bound=float(chord.max()))
    hit = np.isfinite(distance) & (distance <= chord)
    # Each catalog star matches one detected star, the brightest that reached it.
    used: set[int] = set()
    stars: list[int] = []
    partners: list[int] = []
    for star, catalog_index, ok in zip(test, nearest, hit, strict=True):
        if ok and int(catalog_index) not in used:
            used.add(int(catalog_index))
            stars.append(int(star))
            partners.append(int(found[catalog_index]))
    matches = len(stars)
    # Chance matches: the density of the catalog stars searched, over the cap they were
    # taken from, times each star's match area.
    cap = 2 * pi * (1 - np.cos(min(pi, reach + float(tolerance.max()))))
    density = len(found) / cap
    expected = float(np.sum(density * pi * tolerance**2))
    evidence = matches - given
    odds = float(-poisson.logsf(evidence - 1, expected)) if evidence > 0 else 0.0
    return matches, odds, np.asarray(stars, np.intp), np.asarray(partners, np.intp)


def _refine(
    panel: PanelStars,
    rotation: FloatArray,
    catalog: StarCatalog,
    epoch: float | None,
    given: int,
) -> tuple[FloatArray, int, float, IndexArray, IndexArray]:
    matches, odds, stars, partners = score_pose(panel, rotation, catalog, epoch, given=given)
    for scale in (1.0, 0.5):
        if len(stars) < 3:
            break
        rotation = fit_rotation(panel.vectors[stars], catalog.vectors(partners, epoch)).matrix
        matches, odds, stars, partners = score_pose(
            panel, rotation, catalog, epoch, scale, given=given
        )
    return rotation, matches, odds, stars, partners


def _candidate(
    index: int,
    camera: PanelCamera,
    panel: PanelStars,
    rotation: FloatArray,
    catalog: StarCatalog,
    epoch: float | None,
    stars: IndexArray,
    partners: IndexArray,
) -> AnchorCandidate:
    rays = panel.vectors[stars]
    sky = catalog.vectors(partners, epoch)
    window = central_crop(camera.intrinsics)
    crop = (
        (panel.x[stars] >= window.x)
        & (panel.x[stars] < window.x + window.width)
        & (panel.y[stars] >= window.y)
        & (panel.y[stars] < window.y + window.height)
    )
    fit_rays, fit_sky = (rays[crop], sky[crop]) if np.count_nonzero(crop) >= 6 else (rays, sky)
    residual = np.arccos(np.clip(np.sum((fit_rays @ rotation.T) * fit_sky, axis=1), -1, 1))
    fit_px = float(np.sqrt(np.mean(residual**2)) * camera.intrinsics.focal_px)
    return AnchorCandidate(index, "wide-pattern", rotation, fit_px, rays, sky)


def pattern_anchor(
    index: int,
    camera: PanelCamera,
    stars: StarList,
    catalog: StarCatalog,
    *,
    rotation: FloatArray | None = None,
    epoch: float | None = None,
    budget_seconds: float = BUDGET_SECONDS,
    context: JobContext = DEFAULT_JOB_CONTEXT,
) -> PatternResult:
    """Anchor one panel of a frame on the catalog.

    With ``rotation`` (the frame's orientation from another anchor) only the
    verification runs; without it the pattern tables are searched.
    """
    started = perf_counter()
    context.check_cancelled()
    panel = panel_stars(camera, stars)
    if np.count_nonzero(panel.zone) < MIN_MATCHES:
        return PatternResult(None, reason="Too few stars in the usable sky area.")
    if rotation is not None:
        refined, matches, odds, hits, partners = _refine(panel, rotation, catalog, epoch, 0)
        if matches >= MIN_MATCHES and odds >= ACCEPT_LOG_ODDS:
            candidate = _candidate(index, camera, panel, refined, catalog, epoch, hits, partners)
            return PatternResult(candidate, matches, odds, 1)
        return PatternResult(
            None, matches, odds, 1, "The predicted pose matches too few catalog stars."
        )

    zone_vectors = panel.vectors[panel.zone]
    centre = zone_vectors.mean(axis=0)
    centre /= np.linalg.norm(centre)
    zone_diameter = 2 * float(np.arccos(np.clip(zone_vectors @ centre, -1, 1)).max())
    rank = np.arange(len(panel.vectors))
    best = (0, 0.0)
    tried = 0
    out_of_time = "The pattern search ran out of time."
    seen: list[FloatArray] = []
    bands = [
        number
        for number, band in enumerate(QUAD_BANDS)
        if band.low < 0.9 * zone_diameter and band.high > 0.1 * zone_diameter
    ]
    for number in reversed(bands):  # widest patterns first: fewest quads
        context.check_cancelled()
        if perf_counter() - started > budget_seconds:
            return PatternResult(None, best[0], best[1], tried, out_of_time)
        band = QUAD_BANDS[number]
        table = catalog.quads[number]
        if len(table) == 0:
            continue
        pattern = local_maxima(panel.vectors, rank, band.radius)
        quads = build_quads(panel.vectors, pattern, band, allowed=panel.zone, limit=QUADS_PER_BAND)
        if len(quads) == 0:
            continue
        hits = catalog.code_tree(number).query_ball_point(quads.codes, CODE_TOLERANCE)
        for quad, found in enumerate(hits):
            for match in found:
                context.check_cancelled()
                if perf_counter() - started > budget_seconds:
                    return PatternResult(None, best[0], best[1], tried, out_of_time)
                ratio = table.arcs[match] / quads.arcs[quad]
                if abs(ratio - 1) > ARC_TOLERANCE:
                    continue
                image = panel.vectors[quads.stars[quad]]
                sky = catalog.vectors(table.stars[match].astype(np.intp), epoch)
                fit = fit_rotation(image, sky)
                if fit.rms_rad > 0.02 * quads.arcs[quad]:
                    continue
                if any(
                    np.trace(fit.matrix @ other.T) > 1 + 2 * np.cos(np.radians(0.5))
                    for other in seen
                ):
                    continue  # a rotation already scored
                seen.append(fit.matrix)
                tried += 1
                matches, odds, _, _ = score_pose(panel, fit.matrix, catalog, epoch, given=4)
                best = max(best, (matches, odds), key=lambda item: item[1])
                if matches >= MIN_MATCHES and odds >= ACCEPT_LOG_ODDS:
                    refined, matches, odds, stars_hit, partners = _refine(
                        panel, fit.matrix, catalog, epoch, 4
                    )
                    if matches >= MIN_MATCHES and odds >= ACCEPT_LOG_ODDS:
                        candidate = _candidate(
                            index, camera, panel, refined, catalog, epoch, stars_hit, partners
                        )
                        return PatternResult(candidate, matches, odds, tried)
    return PatternResult(None, best[0], best[1], tried, "No star pattern matched the catalog.")
