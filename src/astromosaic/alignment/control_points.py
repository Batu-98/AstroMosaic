"""Manual control points: user-given point pairs that recover rejected panel links.

A control pair names two panels, a layer and up to ``MAX_POINTS`` correspondences
in zero-based source pixels. Align uses the points only when the automatic match of
the pair was rejected or not tried (ADR-0042). Sky points snap to detected stars
and seed the guided star match; ground points join the feature lists.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from math import isfinite
from typing import Any, Literal

import numpy as np
from numpy.typing import NDArray
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation

from astromosaic.alignment.features import StarList
from astromosaic.alignment.links import (
    _LOOSE_RADIUS_PX,
    _RADII_PX,
    PairLink,
    _corner_scale,
    _mutual_matches,
    _refine,
    batch_rotations,
)
from astromosaic.geometry.camera import LensIntrinsics

FloatArray = NDArray[np.float64]
IndexArray = NDArray[np.intp]

type ControlLayer = Literal["sky", "ground"]
type ControlPoint = tuple[float, float, float, float]  # left x, left y, right x, right y

CONTROL_LAYERS: tuple[ControlLayer, ...] = ("sky", "ground")
MAX_POINTS = 20
SNAP_RADIUS_PX = 12.0  # about 1.5 editor thumbnail pixels on a 6000 px panel
MIN_SKY_POINTS = 2
MIN_GROUND_POINTS = 3
MIN_MANUAL_MATCHES = 3
MANUAL_REASON = "manual"


@dataclass(frozen=True, slots=True)
class ControlPair:
    layer: ControlLayer
    left: int
    right: int
    points: tuple[ControlPoint, ...]

    def validate(self, panel_count: int | None = None) -> None:
        if self.layer not in CONTROL_LAYERS:
            raise ValueError("Unknown control point layer.")
        if not 0 <= self.left < self.right:
            raise ValueError("A control pair needs two distinct panels, the lower one first.")
        if panel_count is not None and self.right >= panel_count:
            raise ValueError("A control pair names a panel outside the project.")
        if not 1 <= len(self.points) <= MAX_POINTS:
            raise ValueError(f"A control pair holds 1 to {MAX_POINTS} points.")
        for point in self.points:
            if len(point) != 4 or not all(isfinite(value) for value in point):
                raise ValueError("Control points need four finite pixel coordinates.")

    @property
    def key(self) -> tuple[ControlLayer, int, int]:
        return self.layer, self.left, self.right

    def to_json(self) -> dict[str, object]:
        return {
            "layer": self.layer,
            "left": self.left,
            "right": self.right,
            "points": [list(point) for point in self.points],
        }

    @classmethod
    def from_json(cls, value: object) -> ControlPair:
        if not isinstance(value, dict):
            raise ValueError("Expected a control pair object.")
        record: dict[str, Any] = value
        layer, left, right, points = (
            record["layer"],
            record["left"],
            record["right"],
            record["points"],
        )
        if not all(isinstance(item, int) and not isinstance(item, bool) for item in (left, right)):
            raise ValueError("Control pair panels must be integers.")
        if not isinstance(points, list) or not all(
            isinstance(point, list)
            and all(isinstance(v, int | float) and not isinstance(v, bool) for v in point)
            for point in points
        ):
            raise ValueError("Control points must be lists of numbers.")
        pair = cls(
            layer,
            left,
            right,
            tuple(tuple(float(v) for v in point) for point in points),  # type: ignore[misc]
        )
        pair.validate()
        return pair


def make_pair(
    layer: ControlLayer, first: int, second: int, points: Sequence[ControlPoint]
) -> ControlPair:
    """A validated pair with the lower panel first, swapping the point sides as needed."""
    if first > second:
        first, second = second, first
        points = [(rx, ry, lx, ly) for lx, ly, rx, ry in points]
    pair = ControlPair(layer, first, second, tuple(tuple(map(float, p)) for p in points))  # type: ignore[misc]
    pair.validate()
    return pair


def with_pair(pairs: Sequence[ControlPair], pair: ControlPair) -> tuple[ControlPair, ...]:
    """``pairs`` with ``pair`` replacing any entry of the same layer and panels."""
    kept = [item for item in pairs if item.key != pair.key]
    return tuple(sorted((*kept, pair), key=lambda item: item.key))


def without_pairs(
    pairs: Sequence[ControlPair],
    *,
    layer: ControlLayer | None = None,
    panels: tuple[int, int] | None = None,
) -> tuple[ControlPair, ...]:
    """``pairs`` without the entries matching ``layer`` and ``panels`` (all when both are None)."""
    wanted = None if panels is None else tuple(sorted(panels))
    return tuple(
        item
        for item in pairs
        if not (
            (layer is None or item.layer == layer)
            and (wanted is None or (item.left, item.right) == wanted)
        )
    )


def reindexed(pairs: Sequence[ControlPair], kept: Sequence[int]) -> tuple[ControlPair, ...]:
    """Pairs renumbered for a panel list reduced or reordered to ``kept`` (old indices)."""
    position = {old: new for new, old in enumerate(kept)}
    moved: list[ControlPair] = []
    for item in pairs:
        if item.left in position and item.right in position:
            moved.append(
                make_pair(item.layer, position[item.left], position[item.right], item.points)
            )
    return tuple(sorted(moved, key=lambda item: item.key))


def pair_points(
    pairs: Sequence[ControlPair], layer: ControlLayer, left: int, right: int
) -> FloatArray:
    """Points of a pair as an (N, 4) array oriented as ``left`` to ``right``; empty when none."""
    low, high = sorted((left, right))
    for item in pairs:
        if item.key == (layer, low, high):
            points = np.asarray(item.points, dtype=np.float64).reshape(-1, 4)
            return points if left == low else points[:, [2, 3, 0, 1]]
    return np.empty((0, 4), dtype=np.float64)


def _rotvec(matrix: FloatArray) -> tuple[float, float, float]:
    vector = Rotation.from_matrix(matrix).as_rotvec()
    return float(vector[0]), float(vector[1]), float(vector[2])


def _snap(stars: StarList, x: FloatArray, y: FloatArray) -> IndexArray:
    """Nearest star of each point within the corner-scaled snap radius, or -1."""
    if not len(stars):
        return np.full(x.size, -1, dtype=np.intp)
    distance, nearest = cKDTree(np.column_stack((stars.x, stars.y))).query(np.column_stack((x, y)))
    limit = SNAP_RADIUS_PX * _corner_scale(stars, x, y)
    return np.where(distance <= limit, nearest, -1).astype(np.intp)


def manual_sky_link(
    left_index: int,
    right_index: int,
    left: StarList,
    right: StarList,
    lens: LensIntrinsics,
    points: FloatArray,
) -> PairLink:
    """Link two sky panels from manual star pairs and a guided star match (ADR-0042)."""
    pair = (left_index, right_index)
    lsnap = _snap(left, points[:, 0], points[:, 1])
    rsnap = _snap(right, points[:, 2], points[:, 3])
    snapped = (lsnap >= 0) & (rsnap >= 0)
    if np.count_nonzero(snapped) < MIN_SKY_POINTS:
        missing = ", ".join(str(int(k) + 1) for k in np.flatnonzero(~snapped))
        return PairLink(
            *pair,
            False,
            f"manual: {np.count_nonzero(snapped)} points on stars "
            f"({MIN_SKY_POINTS} needed; no star near point {missing})",
        )
    ml, mr = lsnap[snapped], rsnap[snapped]
    lrays, _ = lens.pixels_to_rays(left.x[ml], left.y[ml])
    rrays, _ = lens.pixels_to_rays(right.x[mr], right.y[mr])
    rotation: FloatArray = batch_rotations(lrays[None], rrays[None])[0]
    error = np.linalg.norm(lrays @ rotation.T - rrays, axis=1) * lens.focal_px
    limit = _LOOSE_RADIUS_PX * _corner_scale(left, left.x[ml], left.y[ml])
    if np.any(error > limit):
        worst = int(np.argmax(error / limit))
        number = int(np.flatnonzero(snapped)[worst]) + 1
        return PairLink(*pair, False, f"manual: point {number} disagrees by {error[worst]:.0f} px")

    li, ri = ml, mr
    for radius_px in (_LOOSE_RADIUS_PX, *_RADII_PX):
        crays, cvalid = lens.pixels_to_rays(left.x, left.y)
        crays[~cvalid] = 10.0
        target, tvalid = lens.pixels_to_rays(right.x, right.y)
        target[~tvalid] = -10.0
        radius = radius_px / lens.focal_px * _corner_scale(left, left.x, left.y)
        gl, gr = _mutual_matches(crays @ rotation.T, target, radius)
        keep = ~np.isin(gl, ml) & ~np.isin(gr, mr)
        li, ri = np.r_[ml, gl[keep]], np.r_[mr, gr[keep]]
        rotation, _ = _refine(lens, left, right, li, ri, rotation, False)
    if li.size < MIN_MANUAL_MATCHES:
        return PairLink(*pair, False, f"manual: {li.size} matches, {MIN_MANUAL_MATCHES} needed")
    lfinal, _ = lens.pixels_to_rays(left.x[li], left.y[li])
    rfinal, _ = lens.pixels_to_rays(right.x[ri], right.y[ri])
    residual = np.linalg.norm(lfinal @ rotation.T - rfinal, axis=1) * lens.focal_px
    return PairLink(
        *pair,
        True,
        MANUAL_REASON,
        candidates=int(ml.size),
        inliers=int(li.size),
        rotation_vector=_rotvec(rotation),
        k1=lens.k1,  # the lens is held, as in an automatic match with a fixed group lens
        residual_p50_px=float(np.percentile(residual, 50)),
        residual_p95_px=float(np.percentile(residual, 95)),
        left_indices=li.astype(np.intp),
        right_indices=ri.astype(np.intp),
    )


def is_manual(link: PairLink) -> bool:
    return link.accepted and link.reason == MANUAL_REASON
