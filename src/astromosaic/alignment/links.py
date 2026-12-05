"""Pairwise panel links from star asterisms, without plate solutions.

Panels of a nightscape mosaic share one viewpoint, so after the lens model
turns pixels into camera rays, two overlapping panels differ by a rotation.
Matching therefore works on rays:

1. Triangles of neighboring stars are described by the ratios of their angular
   sides, which a rotation preserves; matching triangles vote for star pairs.
2. RANSAC draws rotations from matched triangles and scores them on the voted
   star pairs, with a loose threshold that tolerates an unfitted lens.
3. The best rotation is refined on mutual nearest neighbors over all stars, with a
   radius that shrinks each round and grows toward the image corners. With enough
   matches, a shared focal-length scale and k1 are refined with the rotation.
4. A link is accepted only when its inliers clearly exceed the number of chance
   coincidences expected from the star densities.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from itertools import combinations
from math import sqrt

import numpy as np
from numpy.typing import NDArray
from scipy.optimize import least_squares
from scipy.spatial import Delaunay, cKDTree
from scipy.spatial.transform import Rotation

from astromosaic.alignment.features import COVERAGE_CELL, StarList, spread_selection
from astromosaic.geometry.camera import LensIntrinsics

FloatArray = NDArray[np.float64]
IndexArray = NDArray[np.intp]

TRIANGLE_STARS = 400
_NEIGHBORS = 6
_INVARIANT_RADIUS = 0.01
_MAX_SCALE_CHANGE = 0.15  # |log| of the longest-side ratio
_MIN_SIDE_GAP = 0.03  # skip nearly isosceles triangles whose vertex order is ambiguous
_HYPOTHESES = 4000
_LOOSE_RADIUS_PX = 25.0
_RADII_PX = (12.0, 6.0, 3.0)
_MIN_INLIERS = 15
_LENS_FIT_INLIERS = 40
_FOCAL_BOUNDS = (-0.2, 0.2)  # log focal scale
_K1_BOUNDS = (-0.4, 0.4)
_COINCIDENCE_SIGMA = 6.0
_COINCIDENCE_MARGIN = 10.0


@dataclass(frozen=True, slots=True)
class PairLink:
    """The result of matching panel ``left`` against panel ``right``."""

    left: int
    right: int
    accepted: bool
    reason: str
    triangle_matches: int = 0
    candidates: int = 0
    inliers: int = 0
    expected_chance: float = 0.0
    # Rotation taking left camera rays to right camera rays.
    rotation_vector: tuple[float, float, float] | None = None
    focal_scale: float = 1.0
    k1: float = 0.0
    residual_p50_px: float | None = None
    residual_p95_px: float | None = None
    overlap_fraction: float = 0.0  # of the left panel's valid sky
    spread: float = 0.0  # fraction of the overlap inside the inlier hull
    left_indices: IndexArray | None = None
    right_indices: IndexArray | None = None

    @property
    def angle_deg(self) -> float | None:
        if self.rotation_vector is None:
            return None
        return float(np.degrees(np.linalg.norm(self.rotation_vector)))


@dataclass(frozen=True, slots=True)
class _Triangles:
    vertices: IndexArray  # (T, 3), ordered opposite the shortest, middle and longest side
    invariants: FloatArray  # (T, 2): short/long and middle/long
    longest: FloatArray  # (T,) radians
    handedness: NDArray[np.int8]


def _triangles(rays: FloatArray, members: IndexArray) -> _Triangles:
    points = rays[members]
    count = min(_NEIGHBORS + 1, points.shape[0])
    if count < 3:
        empty = np.empty((0, 3), dtype=np.intp)
        return _Triangles(empty, np.empty((0, 2)), np.empty(0), np.empty(0, dtype=np.int8))
    _, neighbors = cKDTree(points).query(points, k=count)
    combos = np.array(list(combinations(range(1, count), 2)), dtype=np.intp)
    triangles = np.column_stack(
        (
            np.repeat(neighbors[:, 0], combos.shape[0]),
            neighbors[:, combos[:, 0]].ravel(),
            neighbors[:, combos[:, 1]].ravel(),
        )
    )
    triangles = np.unique(np.sort(triangles, axis=1), axis=0)
    a, b, c = (points[triangles[:, i]] for i in range(3))
    # Side opposite each vertex.
    sides = np.column_stack(
        (
            np.linalg.norm(b - c, axis=1),
            np.linalg.norm(a - c, axis=1),
            np.linalg.norm(a - b, axis=1),
        )
    )
    order = np.argsort(sides, axis=1)
    sides = np.take_along_axis(sides, order, axis=1)
    ordered = np.take_along_axis(triangles, order, axis=1)
    usable = (
        (sides[:, 0] > 0)
        & (sides[:, 1] - sides[:, 0] > _MIN_SIDE_GAP * sides[:, 2])
        & (sides[:, 2] - sides[:, 1] > _MIN_SIDE_GAP * sides[:, 2])
    )
    ordered, sides = ordered[usable], sides[usable]
    p0, p1, p2 = (points[ordered[:, i]] for i in range(3))
    handed = np.sign(np.einsum("ij,ij->i", np.cross(p1 - p0, p2 - p0), p0)).astype(np.int8)
    return _Triangles(
        members[ordered],
        np.column_stack((sides[:, 0] / sides[:, 2], sides[:, 1] / sides[:, 2])),
        sides[:, 2],
        handed,
    )


def _match_triangles(left: _Triangles, right: _Triangles) -> tuple[IndexArray, IndexArray]:
    if not left.vertices.size or not right.vertices.size:
        return np.empty(0, dtype=np.intp), np.empty(0, dtype=np.intp)
    found = cKDTree(right.invariants).query_ball_point(left.invariants, _INVARIANT_RADIUS)
    li = np.repeat(np.arange(len(found)), [len(item) for item in found]).astype(np.intp)
    ri = np.fromiter((j for item in found for j in item), dtype=np.intp, count=li.size)
    keep = (np.abs(np.log(left.longest[li] / right.longest[ri])) < _MAX_SCALE_CHANGE) & (
        left.handedness[li] == right.handedness[ri]
    )
    return li[keep], ri[keep]


def batch_rotations(left: FloatArray, right: FloatArray) -> FloatArray:
    """Kabsch rotations for stacks of three-point correspondences, shape (H, 3, 3)."""
    h = np.einsum("hni,hnj->hij", left, right)
    u, _, vt = np.linalg.svd(h)
    sign = np.sign(np.linalg.det(np.transpose(vt, (0, 2, 1)) @ np.transpose(u, (0, 2, 1))))
    d = np.ones((h.shape[0], 3))
    d[:, 2] = np.where(sign == 0, 1.0, sign)
    rotations: FloatArray = np.transpose(vt, (0, 2, 1)) @ (
        d[:, :, None] * np.transpose(u, (0, 2, 1))
    )
    return rotations


def _corner_scale(stars: StarList, x: FloatArray, y: FloatArray) -> FloatArray:
    """Radius multiplier that grows from 1 at the center to 2 at the corners."""
    cx, cy = (stars.width - 1) / 2, (stars.height - 1) / 2
    rho2 = ((x - cx) ** 2 + (y - cy) ** 2) / (cx**2 + cy**2)
    return 1 + rho2


def _mutual_matches(
    rotated: FloatArray, right: FloatArray, radius: FloatArray
) -> tuple[IndexArray, IndexArray]:
    tree = cKDTree(right)
    distance, nearest = tree.query(rotated, distance_upper_bound=float(radius.max()))
    candidates = np.flatnonzero(np.isfinite(distance) & (distance <= radius))
    if not candidates.size:
        return candidates, candidates
    _, back = cKDTree(rotated).query(right[nearest[candidates]])
    mutual = candidates[back == candidates]
    return mutual, nearest[mutual]


def _refine(
    lens: LensIntrinsics,
    left: StarList,
    right: StarList,
    li: IndexArray,
    ri: IndexArray,
    rotation: FloatArray,
    fit_lens: bool,
) -> tuple[FloatArray, LensIntrinsics]:
    start = Rotation.from_matrix(rotation).as_rotvec()

    def model(params: FloatArray) -> LensIntrinsics:
        if not fit_lens:
            return lens
        return replace(lens, focal_px=lens.focal_px * float(np.exp(params[3])), k1=float(params[4]))

    def residual(params: FloatArray) -> FloatArray:
        current = model(params)
        lrays, _ = current.pixels_to_rays(left.x[li], left.y[li])
        rrays, _ = current.pixels_to_rays(right.x[ri], right.y[ri])
        matrix = Rotation.from_rotvec(params[:3]).as_matrix()
        diff = (lrays @ matrix.T - rrays) * current.focal_px
        flat: FloatArray = np.nan_to_num(diff, nan=1e3).ravel()
        return flat

    if fit_lens:
        x0 = np.r_[start, 0.0, lens.k1]
        lower = np.r_[np.full(3, -np.inf), _FOCAL_BOUNDS[0], _K1_BOUNDS[0]]
        upper = np.r_[np.full(3, np.inf), _FOCAL_BOUNDS[1], _K1_BOUNDS[1]]
        x0 = np.clip(x0, lower + 1e-9, upper - 1e-9)
        bounds: tuple[FloatArray, FloatArray] | tuple[float, float] = (lower, upper)
    else:
        x0 = start
        bounds = (-np.inf, np.inf)
    result = least_squares(residual, x0, bounds=bounds, loss="soft_l1", f_scale=1.0, x_scale="jac")
    matrix: FloatArray = np.asarray(
        Rotation.from_rotvec(result.x[:3]).as_matrix(), dtype=np.float64
    )
    return matrix, model(result.x)


def _overlap_cells(
    lens: LensIntrinsics, rotation: FloatArray, left: StarList, right: StarList
) -> tuple[FloatArray, FloatArray]:
    """Centers of left coverage cells whose sky also lies on valid right cells."""
    rows, columns = np.nonzero(left.coverage)
    x = (columns + 0.5).astype(np.float64) * COVERAGE_CELL - 0.5
    y = (rows + 0.5).astype(np.float64) * COVERAGE_CELL - 0.5
    rays, valid = lens.pixels_to_rays(x, y)
    rx, ry, mapped = lens.rays_to_pixels(rays @ rotation.T)
    inside = (
        valid
        & mapped
        & (rx > -0.5)
        & (ry > -0.5)
        & (rx < right.width - 0.5)
        & (ry < right.height - 0.5)
    )
    cell_x = np.clip(
        np.floor((rx[inside] + 0.5) / COVERAGE_CELL).astype(np.intp), 0, right.coverage.shape[1] - 1
    )
    cell_y = np.clip(
        np.floor((ry[inside] + 0.5) / COVERAGE_CELL).astype(np.intp), 0, right.coverage.shape[0] - 1
    )
    shared = np.flatnonzero(inside)[right.coverage[cell_y, cell_x]]
    return x[shared], y[shared]


def coverage_spread(points: FloatArray, cells: FloatArray) -> float:
    if points.shape[0] < 3 or not cells.size:
        return 0.0
    try:
        hull = Delaunay(points)
    except Exception:  # noqa: BLE001 - collinear or duplicate points have no hull
        return 0.0
    return float(np.mean(hull.find_simplex(cells) >= 0))


def match_pair(
    left_index: int,
    right_index: int,
    left: StarList,
    right: StarList,
    lens: LensIntrinsics,
    *,
    seed: int = 0,
    fit_lens: bool = True,
) -> PairLink:
    """Match two panels taken with the same lens group.

    With ``fit_lens`` a well-supported pair refines its own focal scale and k1;
    without it the given lens is kept, so rotations from many pairs are consistent.
    """
    if (left.width, left.height) != (lens.width, lens.height) or (right.width, right.height) != (
        lens.width,
        lens.height,
    ):
        raise ValueError("Both panels must have the lens group's image size.")
    pair = (left_index, right_index)
    if len(left) < _MIN_INLIERS or len(right) < _MIN_INLIERS:
        return PairLink(*pair, False, "too few stars")
    lrays, lvalid = lens.pixels_to_rays(left.x, left.y)
    rrays, rvalid = lens.pixels_to_rays(right.x, right.y)
    lrays[~lvalid] = 10.0  # far from every unit vector
    rrays[~rvalid] = -10.0

    def members(stars: StarList, valid: NDArray[np.bool_]) -> IndexArray:
        usable = np.flatnonzero(valid)
        chosen = spread_selection(
            stars.x[usable],
            stars.y[usable],
            stars.flux[usable],
            stars.width,
            stars.height,
            TRIANGLE_STARS,
        )
        return usable[chosen]

    ltri = _triangles(lrays, members(left, lvalid))
    rtri = _triangles(rrays, members(right, rvalid))
    ti, tj = _match_triangles(ltri, rtri)
    if ti.size == 0:
        return PairLink(*pair, False, "no matching asterisms")

    # Votes for star correspondences.
    votes_l = ltri.vertices[ti].ravel()
    votes_r = rtri.vertices[tj].ravel()
    codes, counts = np.unique(votes_l * len(right) + votes_r, return_counts=True)
    cl, cr = np.divmod(codes, len(right))
    cl, cr = cl.astype(np.intp), cr.astype(np.intp)
    # Correct pairs recur in several triangles; chance pairs rarely do.
    repeated = counts >= 2
    if np.count_nonzero(repeated) >= _MIN_INLIERS:
        score_l, score_r, weights = cl[repeated], cr[repeated], counts[repeated].astype(np.float64)
    else:
        score_l, score_r, weights = cl, cr, counts.astype(np.float64)

    # RANSAC over triangle correspondences, most supported first.
    support = (
        counts[np.searchsorted(codes, votes_l * len(right) + votes_r)].reshape(-1, 3).sum(axis=1)
    )
    rng = np.random.default_rng(seed)
    order = np.lexsort((rng.random(ti.size), -support))[:_HYPOTHESES]
    hypotheses = batch_rotations(lrays[ltri.vertices[ti[order]]], rrays[rtri.vertices[tj[order]]])
    loose = _LOOSE_RADIUS_PX / lens.focal_px * _corner_scale(left, left.x[score_l], left.y[score_l])
    best, best_score = 0, -1.0
    chunk = max(1, 2_000_000 // max(1, score_l.size))
    for start in range(0, hypotheses.shape[0], chunk):
        batch = hypotheses[start : start + chunk]
        moved = np.einsum("hij,nj->hni", batch, lrays[score_l])
        close = np.linalg.norm(moved - rrays[score_r][None], axis=2) < loose[None]
        scores = close.astype(np.float64) @ weights
        top = int(np.argmax(scores))
        if scores[top] > best_score:
            best, best_score = start + top, float(scores[top])
    rotation = hypotheses[best]

    current = lens
    li = ri = np.empty(0, dtype=np.intp)
    for radius_px in (_LOOSE_RADIUS_PX, *_RADII_PX):
        crays, cvalid = current.pixels_to_rays(left.x, left.y)
        crays[~cvalid] = 10.0
        target, tvalid = current.pixels_to_rays(right.x, right.y)
        target[~tvalid] = -10.0
        radius = radius_px / current.focal_px * _corner_scale(left, left.x, left.y)
        li, ri = _mutual_matches(crays @ rotation.T, target, radius)
        if li.size < 3:
            break
        refine_lens = fit_lens and li.size >= _LENS_FIT_INLIERS and radius_px <= _RADII_PX[1]
        rotation, current = _refine(current, left, right, li, ri, rotation, refine_lens)

    cells_x, cells_y = _overlap_cells(current, rotation, left, right)
    overlap = cells_x.size * COVERAGE_CELL**2 / max(left.valid_pixels, 1.0)
    # Chance coincidences: left stars inside the overlap, each with the right density.
    lrays, lvalid = current.pixels_to_rays(left.x, left.y)
    rx, ry, mapped = current.rays_to_pixels(lrays @ rotation.T)
    inside = (
        mapped
        & lvalid
        & (rx > -0.5)
        & (ry > -0.5)
        & (rx < right.width - 0.5)
        & (ry < right.height - 0.5)
    )
    density = len(right) / max(right.valid_pixels, 1.0)
    final_radius = _RADII_PX[-1] * _corner_scale(left, left.x[inside], left.y[inside])
    expected = float(np.sum(density * np.pi * final_radius**2))
    base = dict(
        triangle_matches=int(ti.size),
        candidates=int(cl.size),
        inliers=int(li.size),
        expected_chance=expected,
        overlap_fraction=float(overlap),
    )
    needed = max(_MIN_INLIERS, expected + _COINCIDENCE_SIGMA * sqrt(expected) + _COINCIDENCE_MARGIN)
    if li.size < needed:
        return PairLink(*pair, False, f"{li.size} inliers, {needed:.0f} needed", **base)  # type: ignore[arg-type]

    lfinal, _ = current.pixels_to_rays(left.x[li], left.y[li])
    rfinal, _ = current.pixels_to_rays(right.x[ri], right.y[ri])
    residual = np.linalg.norm(lfinal @ rotation.T - rfinal, axis=1) * current.focal_px
    rotvec = Rotation.from_matrix(rotation).as_rotvec()
    return PairLink(
        *pair,
        True,
        "linked",
        rotation_vector=(float(rotvec[0]), float(rotvec[1]), float(rotvec[2])),
        focal_scale=current.focal_px / lens.focal_px,
        k1=current.k1,
        residual_p50_px=float(np.percentile(residual, 50)),
        residual_p95_px=float(np.percentile(residual, 95)),
        spread=coverage_spread(
            np.column_stack((left.x[li], left.y[li])), np.column_stack((cells_x, cells_y))
        ),
        left_indices=li,
        right_indices=ri,
        **base,  # type: ignore[arg-type]
    )
