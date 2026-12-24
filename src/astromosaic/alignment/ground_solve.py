"""Ground bundle adjustment of linked ground panels, with held-out residuals.

Each group of panels joined by accepted ground links is adjusted with the star
bundle adjuster (``alignment.bundle``) on ground matches, with the lens held
fixed. A seeded share of every link's inlier matches is held out of the fit and
measured afterwards: the left ray is rotated into the right camera with the
solved poses, projected with the lens, and compared with the right feature in
full-resolution pixels. Held-out residuals therefore test the fit on matches it
never saw.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace
from math import ceil

import numpy as np
from numpy.typing import NDArray
from scipy.spatial.transform import Rotation

from astromosaic.alignment.bundle import adjust_component
from astromosaic.alignment.features import COVERAGE_CELL, StarList
from astromosaic.alignment.graph import graph_components
from astromosaic.alignment.ground_drift import GroundDrift, drift_poses
from astromosaic.alignment.ground_solution import GroundLinkStat, GroundPlacement, GroundSolution
from astromosaic.alignment.links import PairLink
from astromosaic.geometry.camera import LensIntrinsics
from astromosaic.pipeline.ground_stitch_features import GroundFeatures

FloatArray = NDArray[np.float64]
BoolArray = NDArray[np.bool_]

# Links with fewer inliers hold nothing out; the fit always keeps this many.
_MIN_HOLDOUT_INLIERS = 5
_MIN_FIT_MATCHES = 3


def held_out_mask(link: PairLink, fraction: float, seed: int) -> BoolArray:
    """Matches of ``link`` held out of the fit, from the seed, the pair and the count only.

    A link with at least five inliers holds out ``round(fraction * n)`` of them,
    at least one and at most ``n - 3``; a smaller link holds out none.
    """
    if not 0.0 < fraction < 1.0:
        raise ValueError("The held-out fraction must lie between 0 and 1.")
    if link.left_indices is None:
        raise ValueError("A ground link needs its match indices.")
    count = int(link.left_indices.size)
    mask = np.zeros(count, dtype=bool)
    if count < _MIN_HOLDOUT_INLIERS:
        return mask
    held = min(max(1, round(fraction * count)), count - _MIN_FIT_MATCHES)
    rng = np.random.default_rng([seed, link.left, link.right, count])
    mask[rng.choice(count, size=held, replace=False)] = True
    return mask


def fitting_link(link: PairLink, lens: LensIntrinsics, fit: BoolArray) -> PairLink:
    """The link restricted to its ``fit`` matches, reporting ``lens`` as its own.

    The adjuster starts from the lens its links report. Ground links leave the
    default focal scale and k1, so they are set to the held lens here.
    """
    if link.left_indices is None or link.right_indices is None:
        raise ValueError("A ground link needs its match indices.")
    return replace(
        link,
        inliers=int(np.count_nonzero(fit)),
        focal_scale=1.0,
        k1=lens.k1,
        left_indices=link.left_indices[fit],
        right_indices=link.right_indices[fit],
    )


def _star_list(features: GroundFeatures) -> StarList:
    width, height = features.source_size
    zeros = np.zeros(features.x.size)
    coverage = np.ones((ceil(height / COVERAGE_CELL), ceil(width / COVERAGE_CELL)), dtype=bool)
    return StarList(
        width, height, features.x, features.y, zeros, zeros, zeros, zeros, coverage, None
    )


def _held_out_distances(
    link: PairLink,
    held: BoolArray,
    features: Mapping[int, GroundFeatures],
    poses: Mapping[int, FloatArray],
    lens: LensIntrinsics,
) -> FloatArray:
    """Pixel distance of each held-out match from its predicted position in the right panel.

    A match that cannot be measured (the left pixel has no valid ray, or the
    rotated ray falls outside the lens field) gets a penalty residual equal to the
    image diagonal in pixels. It stays in the percentiles, so a badly wrong link
    is never reported as better than it is, and the value stays finite for JSON.
    """
    assert link.left_indices is not None and link.right_indices is not None
    left, right = features[link.left], features[link.right]
    li, ri = link.left_indices[held], link.right_indices[held]
    # Rays from pixels with the held lens, as in the fit (stored rays may use another lens).
    rays, valid = lens.pixels_to_rays(left.x[li], left.y[li])
    relative = poses[link.right].T @ poses[link.left]
    x, y, mapped = lens.rays_to_pixels(np.where(valid[:, None], rays, 0.0) @ relative.T)
    with np.errstate(invalid="ignore"):
        distance = np.hypot(x - right.x[ri], y - right.y[ri])
    measured = valid & mapped & np.isfinite(distance)
    penalty = float(np.hypot(lens.width, lens.height))
    result: FloatArray = np.where(measured, distance, penalty)
    return result


def _percentiles(values: FloatArray) -> tuple[float | None, float | None]:
    if values.size == 0:
        return None, None
    p50, p95 = np.percentile(values, [50, 95])
    return float(p50), float(p95)


def _empty_reason(found: GroundFeatures | None) -> str:
    return found.empty_reason if found is not None and found.empty_reason else "no ground features"


def solve_ground(
    features: Mapping[int, GroundFeatures],
    links: Sequence[PairLink],
    lens: LensIntrinsics,
    panel_count: int,
    sources_key: str,
    version: str,
    *,
    drift: GroundDrift | None = None,
    holdout_fraction: float = 0.2,
    seed: int = 0,
) -> GroundSolution:
    """Place every panel in a ground group, or mark it unplaced with a reason.

    Accepted links between panels with features are grouped into connected
    components; each component is adjusted on its fit matches with the lens held
    (the adjuster picks the gauge reference panel), and the rotations take each
    panel's camera rays into its reference panel's camera frame. A component whose
    panels all have a sky pose in ``drift`` is solved close to the drift axis instead.
    """
    if not 0.0 < holdout_fraction < 1.0:
        raise ValueError("The held-out fraction must lie between 0 and 1.")

    def has_features(panel: int) -> bool:
        return panel in features and features[panel].x.size > 0

    used = [
        link
        for link in links
        if link.accepted
        and 0 <= link.left < panel_count
        and 0 <= link.right < panel_count
        and has_features(link.left)
        and has_features(link.right)
    ]
    held = [held_out_mask(link, holdout_fraction, seed) for link in used]
    fit = [fitting_link(link, lens, ~mask) for link, mask in zip(used, held, strict=True)]
    stars = {panel: _star_list(item) for panel, item in features.items() if has_features(panel)}

    placements: dict[int, GroundPlacement] = {}
    stats: list[GroundLinkStat] = []
    every: list[FloatArray] = []
    matches = {panel: 0 for panel in range(panel_count)}
    for link in used:
        assert link.left_indices is not None
        matches[link.left] += int(link.left_indices.size)
        matches[link.right] += int(link.left_indices.size)
    group = 0
    failed: dict[int, str] = {}
    # Group 0 holds the lowest panel number; groups are numbered by their lowest panel.
    for members in sorted(graph_components(used), key=min):
        try:
            if drift is not None and all(panel in drift.sky for panel in members):
                poses = drift_poses(members, fit, features, drift, lens)
            else:
                poses = dict(
                    adjust_component(
                        members, fit, stars, lens, lens_terms=(), extended_terms=()
                    ).poses
                )
        except (ValueError, np.linalg.LinAlgError) as error:
            # A degenerate component leaves its panels unplaced; the others still solve.
            failed.update({panel: f"ground adjustment failed: {error}" for panel in members})
            continue
        for panel in members:
            vector = Rotation.from_matrix(poses[panel]).as_rotvec()
            placements[panel] = GroundPlacement(
                "placed",
                group,
                (float(vector[0]), float(vector[1]), float(vector[2])),
                matches[panel],
            )
        inside = set(members)
        for link, mask in zip(used, held, strict=True):
            if link.left not in inside:
                continue
            distances = _held_out_distances(link, mask, features, poses, lens)
            every.append(distances)
            p50, p95 = _percentiles(distances)
            stats.append(
                GroundLinkStat(
                    link.left, link.right, int(mask.size), int(np.count_nonzero(mask)), p50, p95
                )
            )
        group += 1

    panels = []
    for panel in range(panel_count):
        if panel in placements:
            panels.append(placements[panel])
        elif panel in failed:
            panels.append(GroundPlacement("unplaced", reason=failed[panel]))
        else:
            reason = (
                "no accepted ground link"
                if has_features(panel)
                else _empty_reason(features.get(panel))
            )
            panels.append(GroundPlacement("unplaced", reason=reason))
    stats.sort(key=lambda stat: (stat.left, stat.right))
    pooled = np.concatenate(every) if every else np.empty(0)
    return GroundSolution(
        sources_key, tuple(panels), tuple(stats), _percentiles(pooled)[1], version
    )
