"""Catalog matching over the whole field of every panel of an anchored frame.

Steps 5 and 6 of the
[reorientation plan, Section 5.3](../../../docs/core_base_update.md#53-multi-anchor-sky-placement):
once a frame is anchored, catalog stars are projected through each panel's
predicted camera model and matched to its detected stars, with no blind solve.
The matches cover the whole field, edges without overlap included, so they
constrain the lens. The bundle adjustment then fits the inter-panel and catalog
residuals together, and a second pass matches again from the adjusted poses.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from math import ceil, pi
from pathlib import Path

import numpy as np
from numpy.typing import NDArray
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation

from astromosaic.alignment.bundle import (
    AdjustedComponent,
    CatalogMatches,
    adjust_component,
    unheld_panels,
)
from astromosaic.alignment.features import COVERAGE_CELL, StarList
from astromosaic.alignment.links import PairLink
from astromosaic.alignment.solution import AlignmentSolution, SolvedFrame
from astromosaic.astrometry.astap_catalog import (
    ASTAP_DATABASES,
    TILE_SUFFIXES,
    CatalogSelection,
    CatalogStar,
    query_astap_cone,
)
from astromosaic.core.job import DEFAULT_JOB_CONTEXT, JobContext
from astromosaic.geometry.camera import PanelCamera, angular_distance, fit_rotation, unit_vectors

FloatArray = NDArray[np.float64]
IndexArray = NDArray[np.intp]
# center (RA, Dec in degrees), radius in degrees, brightest star count -> catalog stars
type CatalogQuery = Callable[[tuple[float, float], float, int], Sequence[CatalogStar]]

# Matching radii in panel pixels: the anchored poses are good to a few pixels.
MATCH_RADII_PX = (12.0, 6.0)
_FINAL_RADIUS_PX = (2.5, 6.0)  # the last radius is three robust sigmas within these limits
# A panel's matches are kept when there are this many and this many times the
# number expected by chance.
MIN_CATALOG_MATCHES = 30
CHANCE_MARGIN = 5.0
# Catalog stars per detected star taken from the brightest end of the catalog.
CATALOG_STAR_RATIO = 1.5
_CONE_LIMIT_DEG = 10.0  # query_astap_cone limit
_CONE_STEP_DEG = 13.0  # starting cell size of the cone grid
_PASSES = 2
_MAX_PASSES = 4  # while the widest final radius still limits the matches


@dataclass(frozen=True, slots=True)
class PanelCatalogMatch:
    """Catalog matching of one panel."""

    panel: int
    detected: int  # detected stars
    catalog: int  # catalog stars projected into the panel's sky area
    matched: int
    chance: float  # matches expected by chance at the final radius
    radius_px: float
    rms_px: float  # after a rotation-only fit of the matches
    accepted: bool
    reason: str | None
    stars: IndexArray  # indices into the panel's star list
    sky: FloatArray  # (N, 3) catalog directions of the matched stars


@dataclass(frozen=True, slots=True)
class PanelCatalog:
    """Catalog directions in one panel's sky area, brightest first."""

    sky: FloatArray
    magnitude: FloatArray
    cones: int


@dataclass(frozen=True, slots=True)
class FrameCatalogResult:
    component: AdjustedComponent
    matches: tuple[PanelCatalogMatch, ...]  # of the last pass
    catalogs: Mapping[int, PanelCatalog]
    passes: int


def _in_coverage(stars: StarList, x: FloatArray, y: FloatArray) -> NDArray[np.bool_]:
    inside = np.isfinite(x) & np.isfinite(y) & (x >= 0) & (y >= 0)
    inside &= (x < stars.width) & (y < stars.height)
    cells_y, cells_x = stars.coverage.shape
    column = np.clip(np.where(inside, x, 0) // COVERAGE_CELL, 0, cells_x - 1).astype(np.intp)
    row = np.clip(np.where(inside, y, 0) // COVERAGE_CELL, 0, cells_y - 1).astype(np.intp)
    result: NDArray[np.bool_] = inside & stars.coverage[row, column]
    return result


def _cell_cones(
    camera: PanelCamera, stars: StarList, columns: int, rows: int
) -> list[tuple[tuple[float, float], float, float]] | None:
    """Cones around a grid of cells with sky coverage; None when one is too large."""
    width, height = stars.width, stars.height
    cones = []
    for row in range(rows):
        for column in range(columns):
            x0, x1 = width * column / columns, width * (column + 1) / columns
            y0, y1 = height * row / rows, height * (row + 1) / rows
            cover = stars.coverage[
                int(y0 // COVERAGE_CELL) : ceil(y1 / COVERAGE_CELL),
                int(x0 // COVERAGE_CELL) : ceil(x1 / COVERAGE_CELL),
            ]
            if not cover.any():
                continue
            gx, gy = np.meshgrid(np.linspace(x0, x1 - 1, 5), np.linspace(y0, y1 - 1, 5))
            vectors, valid = camera.pixels_to_vectors(gx.ravel(), gy.ravel())
            vectors = vectors[valid]
            if vectors.shape[0] < 3:
                continue
            center = vectors.mean(axis=0)
            center /= np.linalg.norm(center)
            radius = float(np.degrees(angular_distance(vectors, center[None]).max())) + 0.25
            if radius > _CONE_LIMIT_DEG:
                return None
            ra = float(np.degrees(np.arctan2(center[1], center[0])) % 360)
            dec = float(np.degrees(np.arcsin(np.clip(center[2], -1, 1))))
            cones.append(((ra, dec), radius, float(np.count_nonzero(cover)) / max(cover.size, 1)))
    return cones


def panel_cones(
    camera: PanelCamera, stars: StarList
) -> list[tuple[tuple[float, float], float, float]]:
    """Query cones of at most 10 degrees that cover the panel's sky area.

    Each cone is (center, radius, sky share of its cell).
    """
    lens = camera.intrinsics
    mid = np.array([lens.height / 2])
    left, _ = camera.pixels_to_vectors(np.array([0.0]), mid)
    right, _ = camera.pixels_to_vectors(np.array([lens.width - 1.0]), mid)
    centre = np.array([lens.width / 2])
    top, _ = camera.pixels_to_vectors(centre, np.array([0.0]))
    bottom, _ = camera.pixels_to_vectors(centre, np.array([lens.height - 1.0]))
    across = float(np.degrees(angular_distance(left, right)[0]))
    down = float(np.degrees(angular_distance(top, bottom)[0]))
    columns = max(1, ceil(across / _CONE_STEP_DEG))
    rows = max(1, ceil(down / _CONE_STEP_DEG))
    while True:
        cones = _cell_cones(camera, stars, columns, rows)
        if cones is not None:
            return cones
        columns, rows = columns + 1, rows + 1


def panel_catalog(
    camera: PanelCamera,
    stars: StarList,
    query: CatalogQuery,
    *,
    ratio: float = CATALOG_STAR_RATIO,
) -> PanelCatalog:
    """The brightest catalog stars in the panel's sky area, about ``ratio`` per detected star."""
    wanted = max(MIN_CATALOG_MATCHES, round(ratio * len(stars)))
    cones = panel_cones(camera, stars)
    total = sum(share for _, _, share in cones) or 1.0
    found: dict[str, CatalogStar] = {}
    for center, radius, share in cones:
        # The cone is larger than its cell, so ask for twice its share.
        brightest = ceil(2 * wanted * share / total) + 50
        for star in query(center, radius, brightest):
            found.setdefault(star.identifier, star)
    ordered = sorted(found.values(), key=lambda star: star.magnitude)
    sky = unit_vectors(
        np.array([star.ra_deg for star in ordered]), np.array([star.dec_deg for star in ordered])
    )
    magnitude = np.array([star.magnitude for star in ordered], dtype=np.float64)
    x, y, valid = camera.vectors_to_pixels(sky)
    keep = np.flatnonzero(valid & _in_coverage(stars, x, y))[:wanted]
    return PanelCatalog(sky[keep].reshape(-1, 3), magnitude[keep], len(cones))


def _mutual_pairs(
    stars: StarList, x: FloatArray, y: FloatArray, radius: float
) -> tuple[IndexArray, IndexArray]:
    """Mutual nearest neighbors within ``radius``: (star indices, catalog indices)."""
    finite = np.flatnonzero(np.isfinite(x) & np.isfinite(y))
    if finite.size == 0 or len(stars) == 0:
        return np.zeros(0, dtype=np.intp), np.zeros(0, dtype=np.intp)
    detected = np.column_stack((stars.x, stars.y))
    projected = np.column_stack((x[finite], y[finite]))
    distance, nearest = cKDTree(detected).query(projected, distance_upper_bound=radius)
    found = np.isfinite(distance)
    back_distance, back = cKDTree(projected).query(detected, distance_upper_bound=radius)
    catalog = np.flatnonzero(found)
    star = nearest[catalog]
    mutual = np.isfinite(back_distance[star]) & (back[star] == catalog)
    return star[mutual].astype(np.intp), finite[catalog[mutual]].astype(np.intp)


def match_panel(
    panel: int, camera: PanelCamera, stars: StarList, catalog: PanelCatalog
) -> PanelCatalogMatch:
    """Match the panel's detected stars to the projected catalog with shrinking radii.

    Each round refits the panel rotation to its matches (lens unchanged), so the
    next, smaller radius starts from a better projection. The last radius follows
    the scatter of the previous round.
    """
    current = camera
    star_index = sky_index = np.zeros(0, dtype=np.intp)
    rms = float("nan")
    reason: str | None = None
    radius = MATCH_RADII_PX[0]
    radii = list(MATCH_RADII_PX)
    final = False
    while radii:
        radius = radii.pop(0)
        x, y, _ = current.vectors_to_pixels(catalog.sky)
        star_index, sky_index = _mutual_pairs(stars, x, y, radius)
        rays, valid = current.intrinsics.pixels_to_rays(stars.x[star_index], stars.y[star_index])
        if np.count_nonzero(valid) < 3:
            reason = "Fewer than three catalog stars lie near detected stars."
            break
        vector = Rotation.from_matrix(
            fit_rotation(rays[valid], catalog.sky[sky_index][valid]).matrix
        ).as_rotvec()
        current = PanelCamera(
            current.intrinsics, (float(vector[0]), float(vector[1]), float(vector[2]))
        )
        mx, my, _ = current.vectors_to_pixels(catalog.sky[sky_index])
        offsets = np.hypot(mx - stars.x[star_index], my - stars.y[star_index])
        rms = float(np.sqrt(np.nanmean(offsets**2)))
        if not radii and not final:
            # One last round at three robust sigmas (median of a 2-D Gaussian offset).
            final = True
            sigma = float(np.nanmedian(offsets)) / 1.1774
            radii.append(float(np.clip(3 * sigma, *_FINAL_RADIUS_PX)))
    density = len(stars) / max(stars.valid_pixels, 1.0)
    chance = catalog.sky.shape[0] * density * pi * radius**2
    matched = int(star_index.size)
    if reason is None:
        if matched < MIN_CATALOG_MATCHES:
            reason = f"Only {matched} catalog matches; at least {MIN_CATALOG_MATCHES} are needed."
        elif matched < CHANCE_MARGIN * chance:
            reason = (
                f"{matched} catalog matches are not well above the {chance:.0f} expected by chance."
            )
    accepted = reason is None
    return PanelCatalogMatch(
        panel,
        len(stars),
        int(catalog.sky.shape[0]),
        matched,
        chance,
        radius,
        rms,
        accepted,
        reason,
        star_index if accepted else np.zeros(0, dtype=np.intp),
        catalog.sky[sky_index] if accepted else np.zeros((0, 3)),
    )


def catalog_matches(
    results: Sequence[PanelCatalogMatch], stars: Mapping[int, StarList]
) -> CatalogMatches:
    used = [item for item in results if item.accepted]
    if not used:
        raise ValueError("No panel has verified catalog matches.")
    return CatalogMatches(
        np.concatenate([np.full(item.stars.size, item.panel, dtype=np.intp) for item in used]),
        np.concatenate([stars[item.panel].x[item.stars] for item in used]),
        np.concatenate([stars[item.panel].y[item.stars] for item in used]),
        np.concatenate([item.sky for item in used]),
    )


def catalog_adjust_frame(
    solution: AlignmentSolution,
    frame: int,
    links: Sequence[PairLink],
    stars: Mapping[int, StarList],
    query: CatalogQuery,
    *,
    passes: int = _PASSES,
    context: JobContext = DEFAULT_JOB_CONTEXT,
    on_stage: Callable[[str], None] | None = None,
) -> FrameCatalogResult | None:
    """Match the catalog in every panel of an anchored frame and adjust the frame with it.

    Returns None when no panel has verified catalog matches; the frame then keeps
    its anchor-only orientation. More than ``passes`` follow while a panel matches with the
    widest final radius: its projection is then still off by several pixels, and the stars
    beyond that radius would be missing.
    """
    record = solution.frames[frame]
    if record.sky_rotation is None:
        raise ValueError("Catalog matching needs an anchored frame.")
    panels = solution.frame_panels(frame)
    poses = {}
    for index in panels:
        camera = solution.group_camera(index)
        assert camera is not None
        poses[index] = camera.matrix
    lens = record.lens
    sky = Rotation.from_rotvec(record.sky_rotation).as_matrix()
    catalogs: dict[int, PanelCatalog] = {}
    component: AdjustedComponent | None = None
    results: list[PanelCatalogMatch] = []
    number = 0
    while True:
        results = []
        for index in panels:
            context.check_cancelled()
            if index not in stars:
                continue
            vector = Rotation.from_matrix(sky @ poses[index]).as_rotvec()
            camera = PanelCamera(lens, (float(vector[0]), float(vector[1]), float(vector[2])))
            if index not in catalogs:
                if on_stage is not None:
                    on_stage(f"Reading catalog stars for panel {index + 1}")
                catalogs[index] = panel_catalog(camera, stars[index], query)
            results.append(match_panel(index, camera, stars[index], catalogs[index]))
        if not any(item.accepted for item in results):
            if component is None:
                return None
            break
        if on_stage is not None:
            on_stage(f"Adjusting frame {frame + 1} with catalog stars (pass {number + 1})")
        # A panel without links or verified catalog matches keeps its own sky position.
        loose = unheld_panels(panels, links, {item.panel for item in results if item.accepted})
        fixed = {index: sky @ poses[index] for index in loose}
        component = adjust_component(
            [index for index in panels if index not in loose],
            links,
            stars,
            lens,
            initial=poses,
            sky_rotation=sky,
            catalog=catalog_matches(results, stars),
        )
        assert component.sky_rotation is not None
        if fixed:
            to_frame = component.sky_rotation.T
            component = replace(
                component,
                panels=panels,
                poses={
                    **component.poses,
                    **{index: to_frame @ pose for index, pose in fixed.items()},
                },
            )
        poses = dict(component.poses)
        lens = component.lens
        sky = component.sky_rotation
        number += 1
        limited = any(item.accepted and item.radius_px >= _FINAL_RADIUS_PX[1] for item in results)
        if number >= (_MAX_PASSES if limited else passes):
            break
    return FrameCatalogResult(component, tuple(results), catalogs, number)


def astap_catalog_query(
    directory: Path, database: str = "auto", context: JobContext = DEFAULT_JOB_CONTEXT
) -> CatalogQuery:
    """Bright-star cones from a local ASTAP Gaia catalog."""
    if database == "auto":
        installed = [
            name for name in ASTAP_DATABASES if (directory / f"{name}_{TILE_SUFFIXES[0]}").is_file()
        ]
        if not installed:
            raise ValueError(f"No ASTAP D05, D20, D50 or D80 catalog in {directory}.")
        database = installed[0]  # the sparsest catalog holds every bright star

    def query(center: tuple[float, float], radius: float, brightest: int) -> Sequence[CatalogStar]:
        return query_astap_cone(
            directory,
            database,
            center,
            radius,
            max_stars=max(brightest, 1),
            max_read_bytes=256 * 1024**2,
            context=context,
            selection=CatalogSelection(brightest, lambda block: block),
        ).stars

    return query


_RADIAL_BANDS = (0.0, 0.33, 0.67, 1.0)  # distance from the principal point / half diagonal


def catalog_report(
    frame: int, before: SolvedFrame, after: SolvedFrame, result: FrameCatalogResult | None
) -> dict[str, object]:
    """JSON-ready summary with one-based panel numbers."""

    def rounded(value: float | None, digits: int = 3) -> float | None:
        return None if value is None or not np.isfinite(value) else round(float(value), digits)

    if result is None:
        return {"frame": frame, "status": "unmatched", "reason": "No panel matched the catalog."}
    residuals = result.component.catalog
    assert residuals is not None and before.sky_rotation is not None
    lens = result.component.lens
    px, py = lens.principal_point
    radius = np.hypot(residuals.x - px, residuals.y - py) / np.hypot(lens.width, lens.height) * 2
    bands = []
    for low, high in zip(_RADIAL_BANDS[:-1], _RADIAL_BANDS[1:], strict=True):
        rows = residuals.keep & (radius >= low) & (radius < high if high < 1 else True)
        p50, p95 = (
            np.percentile(residuals.norms[rows], [50, 95]) if rows.any() else (np.nan, np.nan)
        )
        bands.append(
            {
                "radius": [low, high],
                "kept": int(np.count_nonzero(rows)),
                "p50_px": rounded(p50),
                "p95_px": rounded(p95),
            }
        )
    assert after.sky_rotation is not None
    shift = (
        Rotation.from_rotvec(after.sky_rotation) * Rotation.from_rotvec(before.sky_rotation).inv()
    )
    return {
        "frame": frame,
        "status": "matched",
        "passes": result.passes,
        "weight": residuals.weight,
        "orientation_change_deg": rounded(float(np.degrees(shift.magnitude())), 4),
        "matches": after.catalog_matches,
        "kept": after.catalog_kept,
        "p50_px": rounded(after.catalog_p50_px),
        "p95_px": rounded(after.catalog_p95_px),
        "overlap_p50_px": rounded(after.p50_px),
        "overlap_p95_px": rounded(after.p95_px),
        "overlap_p95_before_px": rounded(before.p95_px),
        "lens": {
            "fitted": list(after.fitted_terms),
            "focal_px": round(lens.focal_px, 1),
            "k1": round(lens.k1, 4),
            "k2": round(lens.k2, 4),
            "cx": round(lens.cx, 1),
            "cy": round(lens.cy, 1),
        },
        "radial_bands": bands,
        "panels": [
            {
                "panel": item.panel + 1,
                "accepted": item.accepted,
                "detected": item.detected,
                "catalog": item.catalog,
                "matched": item.matched,
                "chance": rounded(item.chance, 1),
                "radius_px": rounded(item.radius_px, 2),
                "rms_px": rounded(item.rms_px, 2),
                "cones": result.catalogs[item.panel].cones,
                "reason": item.reason,
            }
            for item in result.matches
        ],
        "seconds": round(result.component.seconds, 2),
    }
