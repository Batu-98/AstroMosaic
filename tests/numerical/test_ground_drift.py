"""Ground poses near one drift axis, on a synthetic full circle with a known drift."""

from dataclasses import replace

import numpy as np
from numpy.typing import NDArray
from scipy.spatial.transform import Rotation

from astromosaic.alignment.ground_drift import bridge_links, drift_poses, measure_drift
from astromosaic.alignment.ground_solve import solve_ground
from astromosaic.alignment.links import PairLink
from astromosaic.geometry.camera import LensIntrinsics
from astromosaic.pipeline.ground_stitch_features import GroundFeatures

FloatArray = NDArray[np.float64]

LENS = LensIntrinsics(1500, 1000, 1300.0, k1=-0.03)
COUNT = 9
AXIS = np.array([0.3, -0.8, 0.52]) / np.linalg.norm([0.3, -0.8, 0.52])
# Degrees; the second half of the circle was taken after a pause.
DRIFT = np.array([0.0, 0.1, 0.2, 0.3, 0.4, 2.0, 2.1, 2.2, 2.3])
POINTS = 60


def _turn(vector: FloatArray) -> FloatArray:
    return np.asarray(Rotation.from_rotvec(vector).as_matrix())


def _sky() -> dict[int, FloatArray]:
    return {
        i: Rotation.from_euler("y", 360.0 * i / COUNT, degrees=True).as_matrix()
        for i in range(COUNT)
    }


def _ground(sky: dict[int, FloatArray]) -> dict[int, FloatArray]:
    return {i: _turn(np.radians(DRIFT[i]) * AXIS) @ sky[i] for i in range(COUNT)}


def _circle(
    step_error_deg: float = 0.0, points: dict[int, int] | None = None
) -> tuple[dict[int, GroundFeatures], list[PairLink]]:
    """Neighbour links of the circle; every step turns ``step_error_deg`` too far (parallax)."""
    rng = np.random.default_rng(5)
    ground = _ground(_sky())
    xs: dict[int, list[FloatArray]] = {i: [] for i in range(COUNT)}
    descriptors: dict[int, list[FloatArray]] = {i: [] for i in range(COUNT)}
    links = []
    for left in range(COUNT):
        right = (left + 1) % COUNT
        n = (points or {}).get(left, POINTS)
        extra = Rotation.from_euler("y", -step_error_deg, degrees=True).as_matrix()
        relative = extra @ ground[right].T @ ground[left]
        x, y = rng.uniform(0, LENS.width - 1, 20000), rng.uniform(500, LENS.height - 1, 20000)
        rays, _ = LENS.pixels_to_rays(x, y)
        rx, ry, mapped = LENS.rays_to_pixels(rays @ relative.T)
        inside = mapped & (rx >= 0) & (ry >= 0) & (rx < LENS.width - 1) & (ry < LENS.height - 1)
        chosen = np.flatnonzero(inside)[:n]
        assert chosen.size == n
        base = rng.normal(0, 1, (n, 32))
        index = []
        for panel, px, py in ((left, x[chosen], y[chosen]), (right, rx[chosen], ry[chosen])):
            start = sum(len(part) for part in xs[panel])
            xs[panel].append(np.column_stack((px, py)))
            descriptors[panel].append(base + rng.normal(0, 0.01, base.shape))
            index.append(np.arange(start, start + n, dtype=np.intp))
        vector = Rotation.from_matrix(relative).as_rotvec()
        accepted = n >= POINTS
        links.append(
            PairLink(
                min(left, right),
                max(left, right),
                accepted,
                "linked" if accepted else "too few",
                candidates=n,
                inliers=n,
                rotation_vector=tuple(vector if left < right else -vector),
                left_indices=index[0 if left < right else 1],
                right_indices=index[1 if left < right else 0],
            )
        )
    features = {}
    for i in range(COUNT):
        xy = np.concatenate(xs[i])
        rays, _ = LENS.pixels_to_rays(xy[:, 0], xy[:, 1])
        features[i] = GroundFeatures(
            panel=i,
            x=xy[:, 0],
            y=xy[:, 1],
            descriptors=np.concatenate(descriptors[i]).astype(np.float32),
            rays=rays,
            source_size=(LENS.width, LENS.height),
            ground_cells=1,
        )
    return features, links


def _angle_deg(first: FloatArray, second: FloatArray) -> float:
    return float(np.degrees(Rotation.from_matrix(first @ second.T).magnitude()))


def test_the_common_axis_is_measured_from_the_links() -> None:
    drift = measure_drift(_circle()[1], _sky())
    assert drift is not None
    assert abs(float(drift.axis @ AXIS)) > np.cos(np.radians(0.5))


def test_no_axis_without_a_clear_drift() -> None:
    links = _circle()[1]
    assert measure_drift(links[:2], _sky()) is None
    assert measure_drift(links, _ground(_sky())) is None  # the ground does not drift


def test_a_pair_with_few_matches_is_linked_along_the_axis() -> None:
    features, links = _circle(points={3: 10})
    drift = measure_drift(links, _sky())
    assert drift is not None and not links[3].accepted
    bridged = bridge_links(features, links, drift, LENS)
    assert bridged[3].accepted and bridged[3].inliers == 10
    assert bridged[3].left_indices is not None and links[3].left_indices is not None
    assert sorted(bridged[3].left_indices) == sorted(links[3].left_indices)
    assert all(
        new is old for i, (new, old) in enumerate(zip(bridged, links, strict=True)) if i != 3
    )


def test_a_pair_without_common_ground_stays_unlinked() -> None:
    features, links = _circle(points={3: 10})
    drift = measure_drift(links, _sky())
    assert drift is not None
    rng = np.random.default_rng(1)
    other = features[4]
    noise = rng.normal(0, 1, other.descriptors.shape).astype(np.float32)
    shuffled = replace(other, descriptors=noise)
    assert not bridge_links({**features, 4: shuffled}, links, drift, LENS)[3].accepted


def test_parallax_of_a_full_circle_is_shared_instead_of_opening_one_seam() -> None:
    sky = _sky()
    truth = _ground(sky)
    features, links = _circle(step_error_deg=0.12)  # 1.1 degrees around the circle
    drift = measure_drift(links, sky)
    assert drift is not None
    poses = drift_poses(range(COUNT), links, features, drift, LENS)
    for i in range(COUNT):
        neighbour = (i + 1) % COUNT
        step = poses[neighbour].T @ poses[i]
        assert _angle_deg(step, truth[neighbour].T @ truth[i]) < 0.15
    # Nothing piles up: every panel lies near its true place against the first one.
    assert max(_angle_deg(poses[i], truth[0].T @ truth[i]) for i in range(COUNT)) < 0.3


def test_solve_uses_the_drift_only_for_panels_with_a_sky_pose() -> None:
    sky = _sky()
    truth = _ground(sky)
    features, links = _circle()
    drift = measure_drift(links, sky)
    assert drift is not None
    solution = solve_ground(features, links, LENS, COUNT, "a" * 64, "test", drift=drift)
    assert all(panel.status == "placed" and panel.group == 0 for panel in solution.panels)
    assert solution.held_out_p95_px is not None and solution.held_out_p95_px < 1.0
    vector = solution.panels[4].rotation_vector
    first = solution.panels[0].rotation_vector
    assert vector is not None and first is not None
    relative = _turn(np.asarray(first)).T @ _turn(np.asarray(vector))
    assert _angle_deg(relative, truth[0].T @ truth[4]) < 0.02

    partial = type(drift)({i: pose for i, pose in sky.items() if i != 4}, drift.axis)
    plain = solve_ground(features, links, LENS, COUNT, "a" * 64, "test")
    mixed = solve_ground(features, links, LENS, COUNT, "a" * 64, "test", drift=partial)
    assert mixed.panels == plain.panels
