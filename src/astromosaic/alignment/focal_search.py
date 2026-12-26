"""Find a lens group's focal length from the stars when the given one is wrong.

The pattern solver (``pattern_anchor``) needs the focal length to a few percent:
its verification fits a rotation only. This search repeats the pattern lookup on
a ladder of focal lengths. Quad codes tolerate the half step between two rungs,
and each catalog hit then gives its own focal length, because the arc between the
quad's two outer stars is known on the sky. The candidate pose is scored with that
focal length; an accepted one is refined together with the focal length and k1 on
all its matches and has to pass the same log-odds test again.

``correct_focal_lengths`` runs it for every lens group. The focal length the links used
is the first rung, so a group with the right value is confirmed in well under a second.
The links alone cannot confirm it: with a value twice too long they still agreed on a
wrong one on real data.

[Q-071](../../../questions_open_topics.md#q-071---r8-follow-up-items) item 4
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from math import atan, ceil, degrees, log
from time import perf_counter

import numpy as np
from numpy.typing import NDArray
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation

from astromosaic.alignment.control_points import ControlPair
from astromosaic.alignment.features import StarList
from astromosaic.alignment.graph import PanelFeatures, PanelGraph, lens_groups, relink_group
from astromosaic.alignment.pattern_anchor import (
    ACCEPT_LOG_ODDS,
    CODE_TOLERANCE,
    MIN_MATCHES,
    PanelStars,
    score_pose,
)
from astromosaic.alignment.pattern_anchor import panel_stars as stars_at
from astromosaic.astrometry.star_catalog import StarCatalog
from astromosaic.astrometry.star_patterns import QUAD_BANDS, build_quads, local_maxima
from astromosaic.core.job import DEFAULT_JOB_CONTEXT, JobContext
from astromosaic.geometry.camera import LensIntrinsics, PanelCamera, fit_rotation
from astromosaic.pipeline.panel_pool import PanelPool

FloatArray = NDArray[np.float64]

STEP = 1.12  # ratio between neighbouring rungs of the focal length ladder
QUADS_PER_BAND = 600  # brightest pairs first; one rung costs about this many lookups per band
MIN_FIELD_DEG = 8.0  # the catalog's patterns need a field this wide
MAX_FIELD_DEG = 120.0
REACH = 2.2  # the given focal length may be wrong by this factor either way
BUDGET_SECONDS = 45.0  # all searches of one alignment
_PANELS = 3  # panels tried per lens group; one may be cloudy or mostly ground
_CHANGED = 0.05  # links absorb a smaller error on their own
_K1_BOUND = 0.4
_OUT_OF_TIME = "The focal length search ran out of time."
_RECTILINEAR_ONLY = "The focal length search supports rectilinear lenses only."


@dataclass(frozen=True, slots=True)
class FocalResult:
    lens: LensIntrinsics | None  # with the focal length and k1 found, or None
    rotation: FloatArray | None = None
    matches: int = 0
    log_odds: float = 0.0
    tried: int = 0
    rungs: int = 0
    seconds: float = 0.0
    reason: str | None = None


def field_deg(lens: LensIntrinsics) -> float:
    return degrees(2 * atan(max(lens.width, lens.height) / 2 / lens.focal_px))


def ladder(lens: LensIntrinsics, reach: float) -> tuple[float, ...]:
    """Focal lengths in pixels within a factor ``reach`` of the lens, nearest first."""
    count = ceil(log(reach) / log(STEP))
    steps = sorted(range(-count, count + 1), key=lambda n: (abs(n), n))
    focals = [lens.focal_px * STEP**n for n in steps]
    return tuple(
        focal
        for focal in focals
        if MIN_FIELD_DEG <= field_deg(replace(lens, focal_px=focal)) <= MAX_FIELD_DEG
    )


def _quad_focals(ax: FloatArray, bx: FloatArray, arc: FloatArray, start: float) -> FloatArray:
    """Focal lengths at which the pixel pairs ``ax``-``bx`` (from the centre) span ``arc``."""
    aa, bb, ab = (np.sum(p * q, axis=1) for p, q in ((ax, ax), (bx, bx), (ax, bx)))

    def angle(focal: FloatArray) -> FloatArray:
        square = focal * focal
        cosine: FloatArray = (ab + square) / np.sqrt((aa + square) * (bb + square))
        return np.asarray(np.arccos(cosine.clip(-1.0, 1.0)), dtype=np.float64)

    low, high = np.full(len(arc), start / STEP), np.full(len(arc), start * STEP)
    outside = (angle(low) < arc) | (angle(high) > arc)  # the arc shrinks as the focal grows
    for _ in range(20):
        half = (low + high) / 2
        wide = angle(half) > arc
        low, high = np.where(wide, half, low), np.where(wide, high, half)
    middle: FloatArray = (low + high) / 2
    middle[outside] = np.nan
    return middle


def _with_lens(panel: PanelStars, lens: LensIntrinsics) -> PanelStars:
    vectors, valid = lens.pixels_to_rays(panel.x, panel.y)
    vectors[~valid] = 0.0
    return replace(panel, vectors=vectors, zone=panel.zone & valid, focal_px=lens.focal_px)


def _refine(
    panel: PanelStars,
    lens: LensIntrinsics,
    rotation: FloatArray,
    catalog: StarCatalog,
    epoch: float | None,
    given: int,
) -> tuple[LensIntrinsics, FloatArray, int, float]:
    """Fit rotation, focal length and k1 to the matches, twice with shrinking radii."""
    matches, odds, stars, partners = score_pose(panel, rotation, catalog, epoch, given=given)
    for scale, with_k1 in ((1.0, False), (0.7, False), (0.5, True)):
        if len(stars) < MIN_MATCHES:
            break
        x, y = panel.x[stars], panel.y[stars]
        sky = catalog.vectors(partners, epoch)
        base, start = lens, Rotation.from_matrix(rotation).as_rotvec()

        def model(
            params: FloatArray, base: LensIntrinsics = base, with_k1: bool = with_k1
        ) -> LensIntrinsics:
            return replace(
                base,
                focal_px=base.focal_px * float(np.exp(params[3])),
                k1=float(params[4]) if with_k1 else base.k1,
            )

        def residual(
            params: FloatArray, x: FloatArray = x, y: FloatArray = y, sky: FloatArray = sky
        ) -> FloatArray:
            current = model(params)
            rays, _ = current.pixels_to_rays(x, y)
            turned = rays @ Rotation.from_rotvec(params[:3]).as_matrix().T
            flat: FloatArray = np.nan_to_num((turned - sky) * current.focal_px, nan=1e3).ravel()
            return flat

        guess = np.r_[start, 0.0, *([lens.k1] if with_k1 else [])]
        limit = np.r_[np.full(3, np.inf), 0.2, *([_K1_BOUND] if with_k1 else [])]
        fit = least_squares(
            residual, guess, bounds=(-limit, limit), loss="soft_l1", f_scale=2.0, x_scale="jac"
        )
        lens = model(fit.x)
        rotation = np.asarray(Rotation.from_rotvec(fit.x[:3]).as_matrix(), dtype=np.float64)
        panel = _with_lens(panel, lens)
        matches, odds, stars, partners = score_pose(
            panel, rotation, catalog, epoch, scale, given=given
        )
    return lens, rotation, matches, odds


def find_focal(
    stars: StarList,
    lens: LensIntrinsics,
    catalog: StarCatalog,
    focals: Sequence[float],
    *,
    epoch: float | None = None,
    budget_seconds: float = 20.0,
    context: JobContext = DEFAULT_JOB_CONTEXT,
) -> FocalResult:
    """Search the pattern tables at each focal length until one verifies against the catalog."""
    started = perf_counter()
    lens = replace(lens, k1=0.0, k2=0.0, k3=0.0, cx=0.0, cy=0.0)
    best = (0, 0.0)
    tried = 0

    def ended(rungs: int, reason: str) -> FocalResult:
        return FocalResult(None, None, *best, tried, rungs, perf_counter() - started, reason)

    context.check_cancelled()
    if lens.projection != "rectilinear":
        return ended(0, _RECTILINEAR_ONLY)
    centre = np.array(lens.principal_point)
    for rung, focal in enumerate(focals):
        context.check_cancelled()
        if perf_counter() - started >= budget_seconds:
            return ended(rung, _OUT_OF_TIME)
        base = replace(lens, focal_px=focal)
        panel = stars_at(PanelCamera(base, (0.0, 0.0, 0.0)), stars)
        if np.count_nonzero(panel.zone) < MIN_MATCHES:
            continue
        seen: list[tuple[FloatArray, float]] = []
        zone = panel.vectors[panel.zone]
        middle = zone.mean(axis=0)
        middle /= np.linalg.norm(middle)
        diameter = 2 * float(np.arccos(np.clip(zone @ middle, -1, 1)).max())
        rank = np.arange(len(panel.vectors))
        for number in reversed(range(len(QUAD_BANDS))):
            band, table = QUAD_BANDS[number], catalog.quads[number]
            if band.low >= 0.9 * diameter or band.high <= 0.1 * diameter or not len(table):
                continue
            context.check_cancelled()
            pattern = local_maxima(panel.vectors, rank, band.radius)
            quads = build_quads(
                panel.vectors, pattern, band, allowed=panel.zone, limit=QUADS_PER_BAND
            )
            if not len(quads):
                continue
            hits = catalog.code_tree(number).query_ball_point(quads.codes, CODE_TOLERANCE)
            quad = np.repeat(np.arange(len(quads)), [len(found) for found in hits])
            entry = np.fromiter((m for found in hits for m in found), np.intp, len(quad))
            ratio = table.arcs[entry] / quads.arcs[quad]
            near = (ratio > 1 / STEP) & (ratio < STEP)
            quad, entry = quad[near], entry[near]
            pixels = np.column_stack((panel.x, panel.y)) - centre
            own = _quad_focals(
                pixels[quads.stars[quad, 0]],
                pixels[quads.stars[quad, 1]],
                table.arcs[entry],
                focal,
            )
            for q, e, f in zip(quad, entry, own, strict=True):
                if not np.isfinite(f):
                    continue
                context.check_cancelled()
                if perf_counter() - started > budget_seconds:
                    return ended(rung, _OUT_OF_TIME)
                members = quads.stars[q]
                rays = np.column_stack((pixels[members], np.full(4, f)))
                rays /= np.linalg.norm(rays, axis=1)[:, None]
                fit = fit_rotation(rays, catalog.vectors(table.stars[e].astype(np.intp), epoch))
                if fit.rms_rad > 0.01 * table.arcs[e]:
                    continue
                if any(
                    abs(f / other - 1) < 0.01
                    and np.trace(fit.matrix @ matrix.T) > 1 + 2 * np.cos(np.radians(0.5))
                    for matrix, other in seen
                ):
                    continue
                seen.append((fit.matrix, float(f)))
                tried += 1
                current = replace(base, focal_px=float(f))
                trial = _with_lens(panel, current)
                matches, odds, _, _ = score_pose(trial, fit.matrix, catalog, epoch, given=4)
                best = max(best, (matches, odds), key=lambda item: item[1])
                if matches < MIN_MATCHES or odds < ACCEPT_LOG_ODDS:
                    continue
                found_lens, rotation, matches, odds = _refine(
                    trial, current, fit.matrix, catalog, epoch, 4
                )
                if matches >= MIN_MATCHES and odds >= ACCEPT_LOG_ODDS:
                    return FocalResult(
                        found_lens,
                        rotation,
                        matches,
                        odds,
                        tried,
                        rung + 1,
                        perf_counter() - started,
                    )
    return ended(len(focals), "No star pattern matched the catalog at any focal length.")


@dataclass(frozen=True, slots=True)
class GroupFocal:
    """The search of one lens group."""

    panels: tuple[int, ...]
    given_px: float
    given_mm: float | None
    result: FocalResult
    panel: int | None  # the panel that verified the focal length

    @property
    def changed(self) -> bool:
        lens = self.result.lens
        return lens is not None and abs(lens.focal_px / self.given_px - 1) > _CHANGED

    @property
    def found_mm(self) -> float | None:
        if self.result.lens is None or self.given_mm is None:
            return None
        return self.given_mm * self.result.lens.focal_px / self.given_px


def search_group(
    group: Sequence[PanelFeatures],
    start_px: float,
    catalog: StarCatalog,
    budget_seconds: float,
    context: JobContext,
) -> GroupFocal:
    """Search up to three panels of a lens group, one rung of the ladder at a time.

    ``start_px`` is the focal length the links used, the centre of the ladder.
    """
    started = perf_counter()
    lens = group[0].lens
    assert lens is not None
    panels = sorted(
        (item for item in group if item.stars is not None),
        key=lambda item: (-len(item.stars or ()), -item.sky_fraction, item.index),
    )[:_PANELS]
    start = replace(lens, focal_px=start_px)
    rectilinear = lens.projection == "rectilinear"
    # A field that looks narrow is left to ASTAP; its wider rungs would only cost time.
    usable = rectilinear and field_deg(start) >= MIN_FIELD_DEG
    rungs = ladder(start, REACH) if usable else ()
    tried = done = 0
    best = (0, 0.0)
    reason = "No star pattern matched the catalog at any focal length."
    if not rungs:
        reason = (
            "The field is too narrow for the star patterns." if rectilinear else _RECTILINEAR_ONLY
        )
    for number, focal in enumerate(rungs):
        for item in panels:
            remaining = budget_seconds - (perf_counter() - started)
            if remaining <= 0:
                reason = _OUT_OF_TIME
                break
            assert item.stars is not None
            result = find_focal(
                item.stars, lens, catalog, [focal], budget_seconds=remaining, context=context
            )
            tried += result.tried
            if result.lens is not None:
                result = replace(
                    result, tried=tried, rungs=number + 1, seconds=perf_counter() - started
                )
                return GroupFocal(
                    tuple(item.index for item in group),
                    lens.focal_px,
                    group[0].focal_mm,
                    result,
                    item.index,
                )
            best = max(best, (result.matches, result.log_odds), key=lambda pair: pair[1])
        else:
            done = number + 1
            continue
        break
    failed = FocalResult(None, None, *best, tried, done, perf_counter() - started, reason)
    return GroupFocal(
        tuple(item.index for item in group), lens.focal_px, group[0].focal_mm, failed, None
    )


def correct_focal_lengths(
    graph: PanelGraph,
    catalog: StarCatalog,
    context: JobContext,
    *,
    all_pairs: bool = False,
    control_pairs: Sequence[ControlPair] = (),
    names: Mapping[int, str] | None = None,
    budget_seconds: float = BUDGET_SECONDS,
    pool: PanelPool | None = None,
) -> tuple[PanelGraph, list[GroupFocal]]:
    """Check the focal length of every lens group and relink the groups that had it wrong.

    The project keeps the focal length it was given; only this alignment uses the found one.
    """
    started = perf_counter()
    searches: list[GroupFocal] = []
    for group in lens_groups(graph.panels, names):
        context.check_cancelled()
        if context.on_stage is not None:
            context.on_stage("Checking the focal length against the star catalog")
        remaining = budget_seconds - (perf_counter() - started)
        used = graph.lenses[group[0].index].focal_px
        found = search_group(group, used, catalog, remaining, context)
        searches.append(found)
        lens = group[0].lens
        if (
            lens is not None
            and found.result.lens is not None
            and abs(found.result.lens.focal_px / used - 1) > _CHANGED
        ):
            lens = replace(lens, focal_px=found.result.lens.focal_px)
            graph = relink_group(
                graph,
                {item.index: lens for item in group},
                context,
                all_pairs=all_pairs,
                control_pairs=control_pairs,
                lens_groups=names,
                pool=pool,
            )
    return graph, searches


def focal_report(searches: Sequence[GroupFocal]) -> list[dict[str, object]]:
    """JSON-ready report with one-based panel numbers."""
    return [
        {
            "panels": [index + 1 for index in item.panels],
            "status": "failed"
            if item.result.lens is None
            else "corrected"
            if item.changed
            else "confirmed",
            "given_focal_px": round(item.given_px, 1),
            "given_focal_mm": item.given_mm,
            "found_focal_px": None
            if item.result.lens is None
            else round(item.result.lens.focal_px, 1),
            "found_focal_mm": None if item.found_mm is None else round(item.found_mm, 1),
            "verified_on_panel": None if item.panel is None else item.panel + 1,
            "matches": item.result.matches,
            "log_odds": round(item.result.log_odds, 1),
            "poses_tried": item.result.tried,
            "seconds": round(item.result.seconds, 2),
            "reason": item.result.reason,
        }
        for item in searches
    ]
