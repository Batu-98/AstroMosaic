"""Ground poses of a panorama whose ground drifts against the stars about one axis.

Between two exposures the sky turns about the celestial pole, so in the frame of the sky
solution every ground panel is its sky pose turned about one common axis. The angle differs
per panel; the axis is measured from the accepted ground links, never from capture times.

Knowing the axis helps twice:

- A rejected pair is searched again along the one remaining angle. Matches that agree with
  one drift angle are few but clear, where a free rotation needs many of them.
- All panels are solved with rotations close to that axis. Near ground seen by a camera that
  does not turn about its entrance pupil shifts every neighbour a little the same way. Chained
  around a full circle this adds up (about 1 degree on ``panaroma1``). The sky poses already
  close the circle, so here the error is shared by the seams instead of opening one of them.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray
from scipy.spatial.transform import Rotation

from astromosaic.alignment.graph import predicted_overlap
from astromosaic.alignment.links import PairLink, batch_rotations
from astromosaic.geometry.camera import LensIntrinsics
from astromosaic.pipeline.ground_stitch_features import GroundFeatures

FloatArray = NDArray[np.float64]
IndexArray = NDArray[np.intp]

# Axis: at least this many links, the longest drift among them, and how much the common axis
# must stand out from the rest (ratio of the second moments; 160 on panaroma1).
_MIN_AXIS_LINKS = 3
_MIN_AXIS_DRIFT_DEG = 0.5
_MIN_AXIS_RATIO = 20.0

# Search along the axis. A true pair needs clearly more agreeing matches than the next angle
# finds among the other matches.
_ARC_STEP_DEG = 0.05
_ARC_MARGIN_DEG = 1.0
_ARC_RADII_PX = (30.0, 20.0, 10.0)
_ARC_PEAK_RATIO = 2.5
_DESCRIPTOR_SLACK = 1.15
_MIN_BRIDGE_INLIERS = 8
_MAX_BRIDGE_TURN_DEG = 0.5  # of the refitted rotation from the best angle on the axis

# Solve: expected size of a link's shared error (parallax), of one match, and of the drift
# away from the axis.
_LINK_ERROR_PX = 10.0
_MATCH_ERROR_PX = 5.0
_OFF_AXIS_DEG = 0.2
_ROUNDS = 20


@dataclass(frozen=True, slots=True)
class GroundDrift:
    """Sky poses (camera to common frame) and the unit axis the ground drifts about."""

    sky: Mapping[int, FloatArray]
    axis: FloatArray


def _rays(features: GroundFeatures, index: IndexArray, lens: LensIntrinsics) -> FloatArray:
    rays, _ = lens.pixels_to_rays(features.x[index], features.y[index])
    return np.asarray(rays, dtype=np.float64)


def _turn(vector: FloatArray) -> FloatArray:
    return np.asarray(Rotation.from_rotvec(vector).as_matrix(), dtype=np.float64)


def measure_drift(links: Sequence[PairLink], sky: Mapping[int, FloatArray]) -> GroundDrift | None:
    """The common drift axis of the accepted links, or None when they show no clear one."""
    turns = []
    for link in links:
        if not link.accepted or link.rotation_vector is None:
            continue
        if link.left in sky and link.right in sky:
            ground = _turn(np.asarray(link.rotation_vector))
            full = sky[link.right] @ ground @ sky[link.left].T
            turns.append(Rotation.from_matrix(full).as_rotvec() * np.sqrt(link.inliers))
    if len(turns) < _MIN_AXIS_LINKS:
        return None
    stack = np.asarray(turns, dtype=np.float64)
    values, vectors = np.linalg.eigh(stack.T @ stack)
    axis = vectors[:, -1]
    if values[-1] < _MIN_AXIS_RATIO * max(values[-2], 1e-30):
        return None
    drift = GroundDrift(sky, np.asarray(axis, dtype=np.float64))
    return drift if _largest_angle(links, drift) >= _MIN_AXIS_DRIFT_DEG else None


def _largest_angle(links: Sequence[PairLink], drift: GroundDrift) -> float:
    """The largest drift angle about the axis among the accepted links, in degrees."""
    largest = 0.0
    for link in links:
        if link.accepted and link.rotation_vector is not None:
            if link.left in drift.sky and link.right in drift.sky:
                ground = _turn(np.asarray(link.rotation_vector))
                full = drift.sky[link.right] @ ground @ drift.sky[link.left].T
                angle = float(Rotation.from_matrix(full).as_rotvec() @ drift.axis)
                largest = max(largest, abs(np.degrees(angle)))
    return largest


def _near_matches(
    left: GroundFeatures, right: GroundFeatures
) -> tuple[IndexArray, IndexArray, FloatArray]:
    """Every descriptor pair close to the best of its left feature, with its distance."""
    a, b = left.descriptors.astype(np.float32), right.descriptors.astype(np.float32)
    squared = (a * a).sum(1)[:, None] + (b * b).sum(1)[None, :] - 2.0 * a @ b.T
    distance = np.sqrt(np.maximum(squared, 0.0))
    li, ri = np.nonzero(distance <= _DESCRIPTOR_SLACK * distance.min(axis=1)[:, None])
    return li, ri, np.asarray(distance[li, ri], dtype=np.float64)


def _one_to_one(
    li: IndexArray, ri: IndexArray, distance: FloatArray, keep: IndexArray
) -> IndexArray:
    """The kept matches with every feature used once, the closest descriptors first."""
    order = keep[np.argsort(distance[keep], kind="stable")]
    order = order[np.sort(np.unique(li[order], return_index=True)[1])]
    return order[np.sort(np.unique(ri[order], return_index=True)[1])]


def bridge_pair(
    left: GroundFeatures,
    right: GroundFeatures,
    drift: GroundDrift,
    lens: LensIntrinsics,
    reach_deg: float,
) -> PairLink | None:
    """A link found by turning the sky poses about the drift axis, or None without a clear one."""
    if min(left.x.size, right.x.size) < _MIN_BRIDGE_INLIERS:
        return None
    sky_left, sky_right = drift.sky[left.panel], drift.sky[right.panel]
    li, ri, distance = _near_matches(left, right)
    lrays, rrays = _rays(left, li, lens), _rays(right, ri, lens)

    def errors(rotation: FloatArray) -> FloatArray:
        distance = np.linalg.norm(lrays @ rotation.T - rrays, axis=1) * lens.focal_px
        return np.asarray(distance, dtype=np.float64)

    def close(rotation: FloatArray, radius: float) -> IndexArray:
        return np.flatnonzero(errors(rotation) < radius)

    steps = int(np.ceil(reach_deg / _ARC_STEP_DEG))
    angles = np.arange(-steps, steps + 1) * _ARC_STEP_DEG
    arc = [sky_right.T @ _turn(np.radians(angle) * drift.axis) @ sky_left for angle in angles]
    agreeing = [close(pose, _ARC_RADII_PX[0]) for pose in arc]
    hits = [np.unique(ri[found]).size for found in agreeing]
    # Neighbouring angles often agree with the same matches; the closest fit of them counts.
    ties = np.flatnonzero(np.asarray(hits) == max(hits))
    best = int(min(ties, key=lambda k: float(errors(arc[k])[agreeing[k]].sum())))
    # Matches near the axis hardly move along the arc and agree with many angles, so another
    # angle competes only with the matches that the best one does not explain.
    free = np.ones(li.size, dtype=bool)
    free[agreeing[best]] = False
    other = max(np.unique(ri[found[free[found]]]).size for found in agreeing)
    if hits[best] < _MIN_BRIDGE_INLIERS or hits[best] < _ARC_PEAK_RATIO * other:
        return None
    rotation = arc[best]
    inliers = np.empty(0, dtype=np.intp)
    for radius in (*_ARC_RADII_PX, _ARC_RADII_PX[-1], _ARC_RADII_PX[-1]):
        inliers = _one_to_one(li, ri, distance, close(rotation, radius))
        if inliers.size < _MIN_BRIDGE_INLIERS:
            return None
        rotation = batch_rotations(lrays[inliers][None], rrays[inliers][None])[0]
    turn = np.degrees(Rotation.from_matrix(rotation @ arc[best].T).magnitude())
    if turn > _MAX_BRIDGE_TURN_DEG:
        return None
    residual = np.linalg.norm(lrays[inliers] @ rotation.T - rrays[inliers], axis=1) * lens.focal_px
    x, y, z = (float(value) for value in Rotation.from_matrix(rotation).as_rotvec())
    return PairLink(
        left.panel,
        right.panel,
        True,
        "linked along the ground drift",
        candidates=int(hits[best]),
        inliers=int(inliers.size),
        overlap_fraction=predicted_overlap(lens, rotation),
        rotation_vector=(x, y, z),
        residual_p50_px=float(np.percentile(residual, 50)),
        residual_p95_px=float(np.percentile(residual, 95)),
        left_indices=li[inliers],
        right_indices=ri[inliers],
    )


def bridge_links(
    features: Mapping[int, GroundFeatures],
    links: Sequence[PairLink],
    drift: GroundDrift,
    lens: LensIntrinsics,
) -> list[PairLink]:
    """``links`` with the rejected pairs replaced that match along the drift axis."""
    reach = _largest_angle(links, drift) + _ARC_MARGIN_DEG
    result = []
    for link in links:
        found = None
        if not link.accepted and link.left in drift.sky and link.right in drift.sky:
            found = bridge_pair(features[link.left], features[link.right], drift, lens, reach)
        result.append(link if found is None else found)
    return result


def _skew(v: FloatArray) -> FloatArray:
    """Cross-product matrices of the rows of ``v``."""
    zero = np.zeros(v.shape[0])
    rows = [[zero, -v[:, 2], v[:, 1]], [v[:, 2], zero, -v[:, 0]], [-v[:, 1], v[:, 0], zero]]
    return np.moveaxis(np.asarray(rows, dtype=np.float64), 2, 0)


def drift_poses(
    members: Collection[int],
    links: Sequence[PairLink],
    features: Mapping[int, GroundFeatures],
    drift: GroundDrift,
    lens: LensIntrinsics,
) -> dict[int, FloatArray]:
    """Camera rotations of one linked group into the camera frame of its first panel.

    Each panel is its sky pose turned by a small rotation. The turns are fitted to the matches
    of all links; a prior keeps them near the common axis, which is refined with them. Every
    link has about the same say, because its error is mostly shared by all of its matches.
    """
    panels = sorted(members)
    slot = {panel: 3 * i for i, panel in enumerate(panels)}
    data = []
    for link in links:
        if link.left not in slot or link.right not in slot:
            continue
        assert link.left_indices is not None and link.right_indices is not None
        lrays = _rays(features[link.left], link.left_indices, lens) @ drift.sky[link.left].T
        rrays = _rays(features[link.right], link.right_indices, lens) @ drift.sky[link.right].T
        variance = lrays.shape[0] * _LINK_ERROR_PX**2 + _MATCH_ERROR_PX**2
        data.append((link.left, link.right, lrays, rrays, lens.focal_px**2 / variance))
    turns = np.zeros((len(panels), 3))
    axis = drift.axis
    size = turns.size
    for _ in range(_ROUNDS):
        normal, gradient = np.zeros((size, size)), np.zeros(size)
        for left, right, lrays, rrays, weight in data:
            a, b = slot[left], slot[right]
            p = lrays @ _turn(turns[a // 3]).T
            q = rrays @ _turn(turns[b // 3]).T
            jacobian = np.concatenate((_skew(p), -_skew(q)), axis=2)
            where = np.r_[a : a + 3, b : b + 3]
            normal[np.ix_(where, where)] += weight * np.einsum("nij,nik->jk", jacobian, jacobian)
            gradient[where] -= weight * np.einsum("nij,ni->j", jacobian, q - p)
        prior = (np.eye(3) - np.outer(axis, axis)) / np.radians(_OFF_AXIS_DEG) ** 2
        for i in range(len(panels)):
            block = slice(3 * i, 3 * i + 3)
            normal[block, block] += prior
            gradient[block] -= prior @ turns[i]
        # The matches fix only differences along the axis; the first panel holds the origin.
        normal[:3, :3] += np.outer(axis, axis) * np.trace(normal)
        step = np.linalg.solve(normal, gradient).reshape(-1, 3)
        turns = np.asarray(
            (Rotation.from_rotvec(step) * Rotation.from_rotvec(turns)).as_rotvec(),
            dtype=np.float64,
        )
        vector = np.linalg.eigh(turns.T @ turns)[1][:, -1]
        axis = np.asarray(vector * (1.0 if vector @ axis >= 0 else -1.0), dtype=np.float64)
        if np.abs(step).max() < 1e-9:
            break
    poses = {panel: _turn(turns[i]) @ drift.sky[panel] for i, panel in enumerate(panels)}
    reference = poses[panels[0]].T
    return {panel: reference @ pose for panel, pose in poses.items()}
