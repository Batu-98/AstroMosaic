"""Ground pair matching on a pure rotation, with synthetic features of a known rotation."""

import tracemalloc

import numpy as np
import pytest
from numpy.typing import NDArray
from scipy.spatial.transform import Rotation

from astromosaic.alignment.ground_links import candidate_pairs, match_ground_pair
from astromosaic.geometry.camera import LensIntrinsics
from astromosaic.pipeline.ground_stitch_features import GroundFeatures

LENS = LensIntrinsics(1200, 800, 1000.0)
SIZE = (LENS.width, LENS.height)


def _features(
    panel: int, x: NDArray[np.float64], y: NDArray[np.float64], descriptors: NDArray[np.float32]
) -> GroundFeatures:
    rays, valid = LENS.pixels_to_rays(x, y)
    assert valid.all()
    return GroundFeatures(panel, x, y, descriptors, rays, SIZE, 1000)


def _descriptors(rng: np.random.Generator, count: int) -> NDArray[np.float32]:
    return rng.random((count, 128), dtype=np.float32)


def _pair(
    angle_deg: float, outliers: float, seed: int = 1, noise: float = 0.3
) -> tuple[GroundFeatures, GroundFeatures, NDArray[np.float64]]:
    rng = np.random.default_rng(seed)
    count = 500
    x = rng.uniform(0, LENS.width - 1, count)
    y = rng.uniform(0, LENS.height - 1, count)
    descriptors = _descriptors(rng, count)
    rays, _ = LENS.pixels_to_rays(x, y)
    axis = np.array([0.3, 1.0, -0.2])
    rotation = Rotation.from_rotvec(np.radians(angle_deg) * axis / np.linalg.norm(axis))
    rx, ry, mapped = LENS.rays_to_pixels(rays @ rotation.as_matrix().T)
    inside = mapped & (rx >= 0) & (ry >= 0) & (rx <= LENS.width - 1) & (ry <= LENS.height - 1)
    assert inside.sum() > 400
    left_x, left_y, left_d = x[inside], y[inside], descriptors[inside]
    right_x = rx[inside] + rng.normal(0, noise, left_x.size)
    right_y = ry[inside] + rng.normal(0, noise, left_x.size)
    wrong = rng.random(left_x.size) < outliers
    right_x[wrong] = rng.uniform(0, LENS.width - 1, int(wrong.sum()))
    right_y[wrong] = rng.uniform(0, LENS.height - 1, int(wrong.sum()))
    right_d = left_d + rng.normal(0, 0.01, left_d.shape).astype(np.float32)
    return (
        _features(0, left_x, left_y, left_d),
        _features(
            1, np.clip(right_x, 0, LENS.width - 1), np.clip(right_y, 0, LENS.height - 1), right_d
        ),
        rotation.as_matrix(),
    )


def test_recovers_a_known_rotation() -> None:
    left, right, truth = _pair(0.7, 0.15)

    link = match_ground_pair(left, right, lens=LENS)

    assert link.accepted, link.reason
    assert link.rotation_vector is not None
    error = Rotation.from_rotvec(link.rotation_vector).inv() * Rotation.from_matrix(truth)
    assert np.degrees(error.magnitude()) < 0.01
    assert link.left_indices is not None and link.right_indices is not None
    assert link.left_indices.size == link.right_indices.size == link.inliers
    assert link.inliers > 300
    assert link.residual_p95_px is not None and link.residual_p95_px < 1.5
    assert link.spread > 0.5


def test_unrelated_features_are_rejected() -> None:
    rng = np.random.default_rng(5)
    count = 400
    left = _features(
        0,
        rng.uniform(0, LENS.width - 1, count),
        rng.uniform(0, LENS.height - 1, count),
        _descriptors(rng, count),
    )
    right = _features(
        1,
        rng.uniform(0, LENS.width - 1, count),
        rng.uniform(0, LENS.height - 1, count),
        _descriptors(rng, count),
    )

    link = match_ground_pair(left, right, lens=LENS)

    assert not link.accepted


def test_clustered_almost_identity_matches_are_rejected() -> None:
    rng = np.random.default_rng(9)
    count = 60
    x = 500 + rng.uniform(0, 40, count)
    y = 300 + rng.uniform(0, 40, count)
    descriptors = _descriptors(rng, count)
    left = _features(0, x, y, descriptors)
    right = _features(1, x + rng.normal(0, 0.2, count), y + rng.normal(0, 0.2, count), descriptors)

    link = match_ground_pair(left, right, lens=LENS)

    assert not link.accepted
    assert "spread" in link.reason


def test_too_few_features_are_rejected() -> None:
    rng = np.random.default_rng(2)
    x, y = rng.uniform(0, 500, 5), rng.uniform(0, 500, 5)
    d = _descriptors(rng, 5)

    link = match_ground_pair(_features(0, x, y, d), _features(1, x, y, d), lens=LENS)

    assert not link.accepted
    assert "few" in link.reason


def test_candidate_pairs_use_predicted_overlap_and_all_ground_pairs() -> None:
    def yaw(degrees: float) -> NDArray[np.float64]:
        return np.asarray(Rotation.from_euler("y", degrees, degrees=True).as_matrix())

    roles = {0: "sky-ground", 1: "sky-ground", 2: "sky-ground", 3: "ground", 4: "sky"}
    sky_rotations = {0: yaw(0), 1: yaw(20), 2: yaw(120), 4: yaw(5)}

    pairs = candidate_pairs([0, 1, 2, 3, 4], roles, sky_rotations, LENS)  # type: ignore[arg-type]

    assert (0, 1) in pairs
    assert (0, 2) not in pairs and (1, 2) not in pairs
    assert {(0, 3), (1, 3), (2, 3)} <= set(pairs)
    assert not any(4 in pair for pair in pairs)

    with pytest.raises(ValueError, match="role"):
        candidate_pairs([0, 9], roles, sky_rotations, LENS)  # type: ignore[arg-type]


def test_a_few_percent_true_inliers_still_recover_the_rotation() -> None:
    left, right, truth = _pair(0.7, 0.94, seed=3, noise=0.05)

    link = match_ground_pair(left, right, lens=LENS)

    assert link.accepted, link.reason
    assert link.rotation_vector is not None
    assert link.inliers < 0.15 * left.x.size
    error = Rotation.from_rotvec(link.rotation_vector).inv() * Rotation.from_matrix(truth)
    assert np.degrees(error.magnitude()) < 0.01


def test_matching_descriptors_with_random_geometry_are_rejected() -> None:
    rng = np.random.default_rng(11)
    count = 400
    descriptors = _descriptors(rng, count)
    left = _features(0, rng.uniform(0, 1199, count), rng.uniform(0, 799, count), descriptors)
    right = _features(
        1, rng.uniform(0, 1199, count), rng.uniform(0, 799, count), descriptors.copy()
    )

    link = match_ground_pair(left, right, lens=LENS)

    assert not link.accepted
    assert link.candidates > 300  # the descriptor stage passes everything
    assert "rotation" in link.reason or "inliers" in link.reason


def test_the_closest_left_feature_wins_a_shared_right_feature() -> None:
    rng = np.random.default_rng(4)
    count = 40
    x, y = rng.uniform(0, 1199, count), rng.uniform(0, 799, count)
    descriptors = _descriptors(rng, count)
    # Left feature 0 and a worse copy 1 both match right feature 0 best.
    left_d = descriptors.copy()
    left_d[1] = descriptors[0] + 0.02
    left = _features(0, x, y, left_d)
    right = _features(1, x, y, descriptors)

    from astromosaic.alignment.ground_links import _ratio_matches

    li, ri = _ratio_matches(left, right)

    assert len(set(ri.tolist())) == ri.size
    assert li[ri == 0].tolist() == [0]


def test_large_feature_sets_do_not_allocate_a_dense_distance_matrix() -> None:
    rng = np.random.default_rng(6)
    count = 3000
    left = _features(
        0, rng.uniform(0, 1199, count), rng.uniform(0, 799, count), _descriptors(rng, count)
    )
    right = _features(
        1, rng.uniform(0, 1199, count), rng.uniform(0, 799, count), _descriptors(rng, count)
    )

    tracemalloc.start()
    try:
        link = match_ground_pair(left, right, lens=LENS)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()

    assert not link.accepted
    # A dense 3000 x 3000 float64 matrix alone is 72 MB, and the code needs several.
    assert peak < 100 * 1024**2
