"""Automatic placement of the ground layer in the sky frame (S3)."""

from math import ceil, radians

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from astromosaic.alignment.ground_placement import (
    GroundLayerPlacement,
    gap_band_px,
    place_ground_layer,
)
from astromosaic.alignment.ground_solution import GroundPlacement, GroundSolution
from astromosaic.core.masks import PanelRole


def _yaw(degrees: float) -> np.ndarray:
    return np.asarray(Rotation.from_euler("y", degrees, degrees=True).as_matrix())


def _solution(matrices: dict[int, np.ndarray], count: int, group: int = 0) -> GroundSolution:
    panels = tuple(
        GroundPlacement("placed", group, tuple(Rotation.from_matrix(matrices[i]).as_rotvec()), 20)
        if i in matrices
        else GroundPlacement("unplaced", reason="no link")
        for i in range(count)
    )
    return GroundSolution("0" * 64, panels, (), None, "test")


def _rotation(placement: GroundLayerPlacement, index: int) -> np.ndarray:
    return np.asarray(Rotation.from_rotvec(placement.rotations[index]).as_matrix())


def test_reference_panel_gets_its_own_sky_rotation() -> None:
    sky = {i: _yaw(10.0 * i) for i in range(3)}
    true_g = np.asarray(Rotation.from_euler("xyz", [0.01, -0.02, 0.005]).as_matrix())
    ground = {i: true_g.T @ sky[i] for i in range(3)}
    roles: dict[int, PanelRole] = dict.fromkeys(range(3), "sky-ground")
    placement = place_ground_layer(sky, _solution(ground, 3), roles)
    for i in range(3):
        assert np.allclose(_rotation(placement, i), sky[i], atol=1e-9)
    assert placement.drift_deg < 1e-6
    assert not placement.fallback_groups


def test_reference_is_the_panel_nearest_the_panorama_middle() -> None:
    sky = {i: _yaw(-20.0 + 10.0 * i) for i in range(5)}
    roles: dict[int, PanelRole] = dict.fromkeys(range(5), "sky-ground")
    placement = place_ground_layer(sky, _solution(dict(sky), 5), roles)
    assert placement.references == {0: 2}


def test_reference_lies_closest_to_all_candidates_and_drift_is_measured_from_it() -> None:
    sky = {i: _yaw(10.0 * i) for i in range(3)}
    shifts = {0: 0.0, 1: 0.5, 2: 0.8}
    ground = {i: (_yaw(shifts[i]) @ np.eye(3)).T @ sky[i] for i in range(3)}
    roles: dict[int, PanelRole] = dict.fromkeys(range(3), "sky-ground")
    placement = place_ground_layer(sky, _solution(ground, 3), roles)
    assert placement.references == {0: 1}
    assert abs(placement.drift_deg - 0.5) < 1e-6


def test_group_without_sky_ground_panel_falls_back_to_the_sky_view_centre() -> None:
    sky = {3: _yaw(-10.0), 4: _yaw(10.0)}
    ground = {i: _yaw(40.0 + 10.0 * i) for i in range(3)}
    roles: dict[int, PanelRole] = {0: "ground", 1: "ground", 2: "ground", 3: "sky", 4: "sky"}
    placement = place_ground_layer(sky, _solution(ground, 5), roles)
    assert placement.fallback_groups == frozenset({0})
    assert placement.references == {}
    placed = np.mean([_rotation(placement, i)[:, 2] for i in range(3)], axis=0)
    wanted = np.mean([m[:, 2] for m in sky.values()], axis=0)
    assert np.allclose(placed / np.linalg.norm(placed), wanted / np.linalg.norm(wanted), atol=1e-9)


def test_unplaced_panels_have_no_rotation() -> None:
    sky = {i: _yaw(10.0 * i) for i in range(3)}
    roles: dict[int, PanelRole] = dict.fromkeys(range(3), "sky-ground")
    placement = place_ground_layer(sky, _solution({0: sky[0], 1: sky[1]}, 3), roles)
    assert set(placement.rotations) == {0, 1}


def test_opposite_sky_views_have_no_middle_and_raise_instead_of_nan() -> None:
    sky = {0: _yaw(0.0), 1: _yaw(180.0)}
    roles: dict[int, PanelRole] = dict.fromkeys(range(2), "sky-ground")
    with pytest.raises(ValueError, match="cancel out"):
        place_ground_layer(sky, _solution(dict(sky), 2), roles)


def test_gap_band_px_covers_the_drift_plus_margin() -> None:
    placement = GroundLayerPlacement({}, {}, frozenset(), 0.8)
    assert gap_band_px(placement, 3000.0) == ceil(3000 * radians(0.8)) + 8


def test_fallback_group_is_levelled_to_the_sky_up_direction() -> None:
    tilt = np.asarray(Rotation.from_euler("x", 30.0, degrees=True).as_matrix())
    sky = {3: tilt @ _yaw(-10.0), 4: tilt @ _yaw(10.0)}
    roll = np.asarray(Rotation.from_euler("z", 70.0, degrees=True).as_matrix())  # a different roll
    ground = {i: roll @ _yaw(40.0 + 10.0 * i) for i in range(3)}
    roles: dict[int, PanelRole] = {0: "ground", 1: "ground", 2: "ground", 3: "sky", 4: "sky"}
    placement = place_ground_layer(sky, _solution(ground, 5), roles)
    sky_up = -np.mean([m[:, 1] for m in sky.values()], axis=0)
    ground_up = -np.mean([_rotation(placement, i)[:, 1] for i in range(3)], axis=0)
    cosine = float(sky_up @ ground_up / np.linalg.norm(sky_up) / np.linalg.norm(ground_up))
    assert cosine > 0.99
