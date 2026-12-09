"""Pair links between ground panels that differ by a pure rotation.

Ground features carry SIFT descriptors and camera rays. A pair is matched by a
descriptor ratio test, a RANSAC over rotations drawn from three matches, and a
least-squares refit on the inliers. A link is accepted only with enough inliers
that also cover the predicted overlap, so a tight cluster near the identity is
not mistaken for a registration.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace
from itertools import combinations

import numpy as np
from numpy.typing import NDArray
from scipy.spatial.transform import Rotation

from astromosaic.alignment.features import COVERAGE_CELL
from astromosaic.alignment.graph import predicted_overlap
from astromosaic.alignment.links import PairLink, batch_rotations, coverage_spread
from astromosaic.core.masks import PanelRole
from astromosaic.geometry.camera import LensIntrinsics
from astromosaic.pipeline.ground_stitch_features import GroundFeatures

FloatArray = NDArray[np.float64]
IndexArray = NDArray[np.intp]

# Gates measured on pano16-denoise (S2 real-data run, 2026-12-05). Features come from
# a 768 px matching view, where one view pixel is about 9.6 full-resolution pixels,
# so true ground matches spread up to about 20 px and 3 px kept too few of them.
_RATIO = 0.85
_INLIER_RADIUS_PX = 10.0
_MIN_INLIERS = 12
# Of the whole predicted overlap, inside the inlier hull. Ground covers only the lower
# part of the overlap, so true adjacent links measured 0.09-0.19.
_MIN_SPREAD = 0.05
_MIN_HYPOTHESES = 500
_MAX_HYPOTHESES = 20000
_CONFIDENCE = 0.999
_RANSAC_BATCH = 250
_ROW_CHUNK = 512
_MIN_PREDICTED_OVERLAP = 0.02
_REFIT_ROUNDS = 10


def _ratio_matches(left: GroundFeatures, right: GroundFeatures) -> tuple[IndexArray, IndexArray]:
    """Left to right descriptor matches passing the ratio test, one left per right.

    The two nearest right descriptors are found for _ROW_CHUNK left rows at a time,
    so the distance block holds at most _ROW_CHUNK x M float64 values (about 12 MiB
    for 3000 right features) and never an N x M matrix.
    """
    a = left.descriptors.astype(np.float64)
    b = right.descriptors.astype(np.float64)
    b_norm = (b * b).sum(1)[None, :]
    kept_l: list[IndexArray] = []
    kept_r: list[IndexArray] = []
    kept_d: list[FloatArray] = []
    for start in range(0, a.shape[0], _ROW_CHUNK):
        block = a[start : start + _ROW_CHUNK]
        squared = (block * block).sum(1)[:, None] + b_norm - 2.0 * block @ b.T
        distance = np.sqrt(np.maximum(squared, 0.0))
        nearest = np.argpartition(distance, 1, axis=1)[:, :2]
        rows = np.arange(block.shape[0])
        d0, d1 = distance[rows[:, None], nearest].T
        first = np.where(d0 <= d1, nearest[:, 0], nearest[:, 1])
        best, second = np.minimum(d0, d1), np.maximum(d0, d1)
        keep = np.flatnonzero(best < _RATIO * second)
        kept_l.append((keep + start).astype(np.intp))
        kept_r.append(first[keep].astype(np.intp))
        kept_d.append(best[keep])
    li, ri, di = np.concatenate(kept_l), np.concatenate(kept_r), np.concatenate(kept_d)
    # Keep the closest left feature for every right feature.
    order = np.lexsort((di, ri))
    li, ri = li[order], ri[order]
    unique = np.ones(ri.size, dtype=bool)
    unique[1:] = ri[1:] != ri[:-1]
    return li[unique], ri[unique]


def _fit(left: FloatArray, right: FloatArray) -> FloatArray:
    rotation: FloatArray = batch_rotations(left[None], right[None])[0]
    return rotation


def _ransac(lrays: FloatArray, rrays: FloatArray, threshold: float, seed: int) -> FloatArray | None:
    """Best rotation from 3-match samples, stopping once 99.9% sure of an all-inlier sample."""
    count = lrays.shape[0]
    rng = np.random.default_rng(seed)
    # A scoring block holds at most about 1M x 3 float64 values.
    block = max(1, min(_RANSAC_BATCH, 1_000_000 // count))
    best_rotation: FloatArray | None = None
    best_score = 2
    tried = 0
    needed = _MAX_HYPOTHESES
    while tried < min(needed, _MAX_HYPOTHESES):
        samples = rng.integers(0, count, (block, 3))
        distinct = (
            (samples[:, 0] != samples[:, 1])
            & (samples[:, 0] != samples[:, 2])
            & (samples[:, 1] != samples[:, 2])
        )
        samples = samples[distinct]
        tried += block
        if not samples.shape[0]:
            continue
        candidates = batch_rotations(lrays[samples], rrays[samples])
        moved = np.einsum("hij,nj->hni", candidates, lrays)
        scores = (np.linalg.norm(moved - rrays[None], axis=2) < threshold).sum(axis=1)
        top = int(np.argmax(scores))
        if scores[top] > best_score:
            best_score = int(scores[top])
            best_rotation = candidates[top]
            ratio = best_score / count
            needed = max(
                _MIN_HYPOTHESES,
                int(np.ceil(np.log(1.0 - _CONFIDENCE) / np.log1p(-(ratio**3) + 1e-12))),
            )
    return best_rotation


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
    spread = coverage_spread(np.column_stack((left.x[li], left.y[li])), cells)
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

    Panels with role ``sky`` have no ground features and take part in no pair.
    Every pair that includes a Ground panel is tried. Two Sky + Ground panels are
    tried when their sky rotations (camera to common frame) predict at least 2%
    overlap.
    """
    missing = [panel for panel in panels if panel not in roles]
    if missing:
        raise ValueError(f"Panels without a role: {missing}.")
    pairs: list[tuple[int, int]] = []
    for first, second in combinations([panel for panel in panels if roles[panel] != "sky"], 2):
        if "ground" in (roles[first], roles[second]):
            pairs.append((first, second))
            continue
        if first not in sky_rotations or second not in sky_rotations:
            continue
        relative = sky_rotations[second].T @ sky_rotations[first]
        if predicted_overlap(lens, relative) >= _MIN_PREDICTED_OVERLAP:
            pairs.append((first, second))
    return pairs


def with_manual_points(
    features: GroundFeatures, x: FloatArray, y: FloatArray, lens: LensIntrinsics
) -> tuple[GroundFeatures, IndexArray]:
    """``features`` with manual points appended (zero descriptors) and the new indices."""
    rays, _ = lens.pixels_to_rays(np.asarray(x, np.float64), np.asarray(y, np.float64))
    start = features.x.size
    extended = replace(
        features,
        x=np.r_[features.x, x],
        y=np.r_[features.y, y],
        descriptors=np.vstack(
            (features.descriptors, np.zeros((x.size, features.descriptors.shape[1]), np.float32))
        ),
        rays=np.vstack((features.rays.reshape(-1, 3), rays)),
    )
    return extended, np.arange(start, start + x.size, dtype=np.intp)


def manual_ground_link(
    left: GroundFeatures,
    right: GroundFeatures,
    manual_left: IndexArray,
    manual_right: IndexArray,
    lens: LensIntrinsics,
) -> PairLink:
    """Link two ground panels from manual point pairs and descriptor matches that agree."""
    from astromosaic.alignment.control_points import MANUAL_REASON, MIN_GROUND_POINTS

    pair = (left.panel, right.panel)
    if manual_left.size < MIN_GROUND_POINTS:
        return PairLink(*pair, False, f"manual: {MIN_GROUND_POINTS} ground points needed")
    threshold = _INLIER_RADIUS_PX / lens.focal_px
    ml, mr = left.rays[manual_left], right.rays[manual_right]
    rotation = _fit(ml, mr)
    error = np.linalg.norm(ml @ rotation.T - mr, axis=1)
    if np.any(error > 3 * threshold):
        worst = int(np.argmax(error))
        return PairLink(
            *pair,
            False,
            f"manual: point {worst + 1} disagrees by {error[worst] * lens.focal_px:.0f} px",
        )
    li, ri = _ratio_matches(left, right)
    automatic = ~np.isin(li, manual_left) & ~np.isin(ri, manual_right)
    li, ri = li[automatic], ri[automatic]
    inliers = np.empty(0, dtype=np.intp)
    for _ in range(_REFIT_ROUNDS):
        updated = np.flatnonzero(
            np.linalg.norm(left.rays[li] @ rotation.T - right.rays[ri], axis=1) < threshold
        )
        rotation = _fit(
            np.vstack((ml, left.rays[li[updated]])), np.vstack((mr, right.rays[ri[updated]]))
        )
        if np.array_equal(updated, inliers):
            break
        inliers = updated
    li = np.r_[manual_left, li[inliers]].astype(np.intp)
    ri = np.r_[manual_right, ri[inliers]].astype(np.intp)
    residual = np.linalg.norm(left.rays[li] @ rotation.T - right.rays[ri], axis=1) * lens.focal_px
    rotvec = Rotation.from_matrix(rotation).as_rotvec()
    return PairLink(
        *pair,
        True,
        MANUAL_REASON,
        candidates=int(manual_left.size),
        inliers=int(li.size),
        overlap_fraction=predicted_overlap(lens, rotation),
        rotation_vector=(float(rotvec[0]), float(rotvec[1]), float(rotvec[2])),
        residual_p50_px=float(np.percentile(residual, 50)),
        residual_p95_px=float(np.percentile(residual, 95)),
        left_indices=li,
        right_indices=ri,
    )
