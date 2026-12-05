"""Pair links between ground panels that differ by a pure rotation.

Ground features carry SIFT descriptors and camera rays. A pair is matched by a
descriptor ratio test, a RANSAC over rotations drawn from three matches, and a
least-squares refit on the inliers. A link is accepted only with enough inliers
that also cover the predicted overlap, so a tight cluster near the identity is
not mistaken for a registration.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from itertools import combinations

import numpy as np
from numpy.typing import NDArray
from scipy.spatial.transform import Rotation

from astromosaic.alignment.features import COVERAGE_CELL
from astromosaic.alignment.graph import predicted_overlap
from astromosaic.alignment.links import PairLink, _batch_rotations, _spread
from astromosaic.core.masks import PanelRole
from astromosaic.geometry.camera import LensIntrinsics
from astromosaic.pipeline.ground_stitch_features import GroundFeatures

FloatArray = NDArray[np.float64]
IndexArray = NDArray[np.intp]

_RATIO = 0.8
_INLIER_RADIUS_PX = 3.0
_MIN_INLIERS = 12
_MIN_SPREAD = 0.15  # of the overlap area, inside the inlier hull
_HYPOTHESES = 3000
_MIN_PREDICTED_OVERLAP = 0.02
_REFIT_ROUNDS = 3


def _ratio_matches(left: GroundFeatures, right: GroundFeatures) -> tuple[IndexArray, IndexArray]:
    """Left to right descriptor matches passing the ratio test, one left per right."""
    a = left.descriptors.astype(np.float64)
    b = right.descriptors.astype(np.float64)
    squared = (a * a).sum(1)[:, None] + (b * b).sum(1)[None, :] - 2.0 * a @ b.T
    distance = np.sqrt(np.maximum(squared, 0.0))
    nearest = np.argpartition(distance, 1, axis=1)[:, :2]
    rows = np.arange(a.shape[0])
    d0, d1 = distance[rows[:, None], nearest].T
    first = np.where(d0 <= d1, nearest[:, 0], nearest[:, 1])
    best, second = np.minimum(d0, d1), np.maximum(d0, d1)
    keep = np.flatnonzero(best < _RATIO * second)
    li, ri, di = keep.astype(np.intp), first[keep].astype(np.intp), best[keep]
    # Keep the closest left feature for every right feature.
    order = np.lexsort((di, ri))
    li, ri = li[order], ri[order]
    unique = np.ones(ri.size, dtype=bool)
    unique[1:] = ri[1:] != ri[:-1]
    return li[unique], ri[unique]


def _fit(left: FloatArray, right: FloatArray) -> FloatArray:
    rotation: FloatArray = _batch_rotations(left[None], right[None])[0]
    return rotation


def _ransac(lrays: FloatArray, rrays: FloatArray, threshold: float, seed: int) -> FloatArray | None:
    count = lrays.shape[0]
    rng = np.random.default_rng(seed)
    samples = np.argsort(rng.random((_HYPOTHESES, count)), axis=1)[:, :3]
    candidates = _batch_rotations(lrays[samples], rrays[samples])
    best, best_score = -1, -1
    chunk = max(1, 2_000_000 // count)
    for start in range(0, candidates.shape[0], chunk):
        batch = candidates[start : start + chunk]
        moved = np.einsum("hij,nj->hni", batch, lrays)
        scores = (np.linalg.norm(moved - rrays[None], axis=2) < threshold).sum(axis=1)
        top = int(np.argmax(scores))
        if scores[top] > best_score:
            best, best_score = start + top, int(scores[top])
    if best < 0 or best_score < 3:
        return None
    result: FloatArray = candidates[best]
    return result


def _overlap_cells(lens: LensIntrinsics, rotation: FloatArray) -> FloatArray:
    """Centers of coverage cells of the left frame that the rotation maps into the right."""
    xs = np.arange(COVERAGE_CELL / 2, lens.width, COVERAGE_CELL) - 0.5
    ys = np.arange(COVERAGE_CELL / 2, lens.height, COVERAGE_CELL) - 0.5
    x, y = (axis.ravel() for axis in np.meshgrid(xs, ys))
    rays, valid = lens.pixels_to_rays(x, y)
    rx, ry, mapped = lens.rays_to_pixels(rays @ rotation.T)
    inside = valid & mapped & (rx > -0.5) & (ry > -0.5)
    inside &= (rx < lens.width - 0.5) & (ry < lens.height - 0.5)
    cells: FloatArray = np.column_stack((x[inside], y[inside]))
    return cells


def match_ground_pair(
    left: GroundFeatures,
    right: GroundFeatures,
    *,
    seed: int = 0,
    lens: LensIntrinsics | None = None,
) -> PairLink:
    """Match two ground panels taken from one viewpoint.

    ``lens`` converts angular errors to full-resolution pixels and predicts the
    overlap. Without it a nominal rectilinear lens with a focal length equal to
    the longer image side stands in, which only scales the reported pixel values.
    """
    pair = (left.panel, right.panel)
    if left.source_size != right.source_size:
        raise ValueError("Both panels must have the same source size.")
    if lens is None:
        width, height = left.source_size
        lens = LensIntrinsics(width, height, float(max(width, height)))
    if min(left.x.size, right.x.size) < _MIN_INLIERS:
        return PairLink(*pair, False, "too few features")
    li, ri = _ratio_matches(left, right)
    if li.size < _MIN_INLIERS:
        return PairLink(*pair, False, f"{li.size} descriptor matches", candidates=int(li.size))
    threshold = _INLIER_RADIUS_PX / lens.focal_px
    lrays, rrays = left.rays[li], right.rays[ri]
    rotation = _ransac(lrays, rrays, threshold, seed)
    if rotation is None:
        return PairLink(*pair, False, "no consistent rotation", candidates=int(li.size))
    inliers = np.flatnonzero(np.linalg.norm(lrays @ rotation.T - rrays, axis=1) < threshold)
    for _ in range(_REFIT_ROUNDS):
        if inliers.size < 3:
            break
        rotation = _fit(lrays[inliers], rrays[inliers])
        updated = np.flatnonzero(np.linalg.norm(lrays @ rotation.T - rrays, axis=1) < threshold)
        if np.array_equal(updated, inliers):
            break
        inliers = updated
    li, ri = li[inliers], ri[inliers]

    overlap = predicted_overlap(lens, rotation)
    base = {"candidates": int(lrays.shape[0]), "inliers": int(li.size), "overlap_fraction": overlap}
    if li.size < _MIN_INLIERS:
        return PairLink(*pair, False, f"{li.size} inliers, {_MIN_INLIERS} needed", **base)  # type: ignore[arg-type]
    cells = _overlap_cells(lens, rotation)
    spread = _spread(np.column_stack((left.x[li], left.y[li])), cells)
    residual = np.linalg.norm(left.rays[li] @ rotation.T - right.rays[ri], axis=1) * lens.focal_px
    rotvec = Rotation.from_matrix(rotation).as_rotvec()
    return PairLink(
        *pair,
        spread >= _MIN_SPREAD,
        "linked" if spread >= _MIN_SPREAD else f"spread {spread:.2f}, {_MIN_SPREAD} needed",
        rotation_vector=(float(rotvec[0]), float(rotvec[1]), float(rotvec[2])),
        residual_p50_px=float(np.percentile(residual, 50)),
        residual_p95_px=float(np.percentile(residual, 95)),
        spread=spread,
        left_indices=li,
        right_indices=ri,
        **base,  # type: ignore[arg-type]
    )


def candidate_pairs(
    panels: Sequence[int],
    roles: Mapping[int, PanelRole],
    sky_rotations: Mapping[int, FloatArray],
    lens: LensIntrinsics,
) -> list[tuple[int, int]]:
    """Panel pairs worth matching on the ground.

    Every pair that includes a Ground panel is tried. Two Sky + Ground panels are
    tried when their sky rotations (camera to common frame) predict at least 2%
    overlap.
    """
    pairs: list[tuple[int, int]] = []
    for first, second in combinations(panels, 2):
        if "ground" in (roles[first], roles[second]):
            pairs.append((first, second))
            continue
        if roles[first] != "sky-ground" or roles[second] != "sky-ground":
            continue
        if first not in sky_rotations or second not in sky_rotations:
            continue
        relative = sky_rotations[second].T @ sky_rotations[first]
        if predicted_overlap(lens, relative) >= _MIN_PREDICTED_OVERLAP:
            pairs.append((first, second))
    return pairs
