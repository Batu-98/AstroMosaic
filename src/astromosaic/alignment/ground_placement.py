"""Automatic placement of the ground layer in the sky frame (S3 of the Sky + Ground workflow).

A ground solution rotates each panel's camera rays into the frame of its ground *group*.
One rotation ``G`` per group takes that frame into the rendered sky frame. In every
*Sky + Ground* panel the ground and the sky were captured together, so
``G = R_sky(k) · R_ground(k)ᵀ`` puts the ridge exactly where panel k saw it. The panels
suggest slightly different values, because the sky turns between exposures. The reference is
the panel whose value lies closest to all others (the one nearest the middle of the panorama
on a tie); the largest distance from it is the drift that the horizon gap fill has to cover.
A group without any *Sky + Ground* panel is centered on the sky view instead.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from math import ceil, radians

import numpy as np
from numpy.typing import NDArray
from scipy.spatial.transform import Rotation

from astromosaic.alignment.ground_solution import GroundSolution
from astromosaic.core.masks import PanelRole

FloatArray = NDArray[np.float64]


@dataclass(frozen=True, slots=True)
class GroundLayerPlacement:
    """Camera-to-render rotation vectors of the placed ground panels and how they were found."""

    rotations: Mapping[int, tuple[float, float, float]]  # project panel index -> rotation vector
    references: Mapping[int, int]  # group -> reference panel index (absent for fallback groups)
    fallback_groups: frozenset[int]
    drift_deg: float  # largest angle of a group's G candidates from the one used


def _unit(vector: FloatArray) -> FloatArray:
    norm = float(np.linalg.norm(vector))
    if not norm > 1e-12:  # also catches NaN
        raise ValueError("The panel view directions cancel out; their mean direction is undefined.")
    return np.asarray(vector / norm, dtype=np.float64)


def _turn(source: FloatArray, target: FloatArray) -> FloatArray:
    """The shortest rotation matrix taking the unit vector ``source`` onto ``target``."""
    axis = np.cross(source, target)
    sine = float(np.linalg.norm(axis))
    cosine = float(np.dot(source, target))
    if sine < 1e-12:
        if cosine > 0:
            return np.eye(3)
        # Opposite vectors: turn half a revolution about any axis perpendicular to both.
        side = np.cross(source, [1.0, 0.0, 0.0])
        if np.linalg.norm(side) < 1e-6:
            side = np.cross(source, [0.0, 1.0, 0.0])
        return np.asarray(Rotation.from_rotvec(_unit(side) * np.pi).as_matrix(), dtype=np.float64)
    angle = float(np.arctan2(sine, cosine))
    return np.asarray(Rotation.from_rotvec(axis / sine * angle).as_matrix(), dtype=np.float64)


def _level(
    seen: FloatArray, middle: FloatArray, ground: list[FloatArray], sky: list[FloatArray]
) -> FloatArray:
    """Turn the group's view onto the sky view centre, then level it to the sky's image up.

    A fallback group has no sky panel to fix its roll, so the roll follows the mean image up
    of the sky panels (spec 8.1: levelled by the pan axis).
    """
    up_ground = -np.sum([matrix[:, 1] for matrix in ground], axis=0)
    up_sky = -np.sum([matrix[:, 1] for matrix in sky], axis=0)
    if np.linalg.norm(up_ground) < 1e-9 or np.linalg.norm(up_sky) < 1e-9:
        return _turn(seen, middle)
    rotation, _ = Rotation.align_vectors(
        [middle, _unit(up_sky)], [seen, _unit(up_ground)], weights=[np.inf, 1.0]
    )
    return np.asarray(rotation.as_matrix(), dtype=np.float64)


def _rotvec(matrix: FloatArray) -> tuple[float, float, float]:
    x, y, z = (float(v) for v in Rotation.from_matrix(matrix).as_rotvec())
    return x, y, z


def place_ground_layer(
    sky: Mapping[int, FloatArray],
    solution: GroundSolution,
    roles: Mapping[int, PanelRole],
) -> GroundLayerPlacement:
    """Place every placed ground panel in the sky frame of ``sky`` (camera-to-render matrices)."""
    if not sky:
        raise ValueError("Ground placement needs at least one panel placed on the sky.")
    middle = _unit(np.sum([matrix[:, 2] for matrix in sky.values()], axis=0))
    groups: dict[int, list[int]] = {}
    group_matrix: dict[int, FloatArray] = {}
    for index, placement in enumerate(solution.panels):
        if placement.group is None or placement.rotation_vector is None:
            continue
        groups.setdefault(placement.group, []).append(index)
        group_matrix[index] = np.asarray(
            Rotation.from_rotvec(placement.rotation_vector).as_matrix(), dtype=np.float64
        )

    rotations: dict[int, tuple[float, float, float]] = {}
    references: dict[int, int] = {}
    fallback: set[int] = set()
    drift = 0.0
    for group, members in groups.items():
        candidates = {
            index: sky[index] @ group_matrix[index].T
            for index in members
            if roles.get(index) == "sky-ground" and index in sky
        }
        if candidates:
            angles = {
                first: [
                    float(np.degrees(Rotation.from_matrix(matrix @ other.T).magnitude()))
                    for other in candidates.values()
                ]
                for first, matrix in candidates.items()
            }
            reference = min(
                candidates,
                key=lambda index: (
                    round(sum(angles[index]), 6),
                    -float(sky[index][:, 2] @ middle),
                ),
            )
            references[group] = reference
            shift = candidates[reference]
            drift = max(drift, *angles[reference])
        else:
            fallback.add(group)
            seen = _unit(np.sum([group_matrix[index][:, 2] for index in members], axis=0))
            shift = _level(seen, middle, [group_matrix[i] for i in members], list(sky.values()))
        for index in members:
            rotations[index] = _rotvec(shift @ group_matrix[index])
    return GroundLayerPlacement(rotations, references, frozenset(fallback), drift)


def gap_band_px(placement: GroundLayerPlacement, focal_px: float, margin_px: float = 8.0) -> int:
    """Width in source pixels of the band that covers the largest drift plus a margin."""
    return int(ceil(focal_px * radians(placement.drift_deg) + margin_px))
