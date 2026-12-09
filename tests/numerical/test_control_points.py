"""R6b manual control points: sky and ground recovery of rejected links, and lens groups."""

from __future__ import annotations

import numpy as np
import pytest
from scipy.spatial.transform import Rotation
from test_panel_links import SEED_LENS, TRUE_LENS, _panel, _sky

from astromosaic.alignment.control_points import (
    ControlPair,
    make_pair,
    manual_sky_link,
    pair_points,
    reindexed,
    with_pair,
    without_pairs,
)
from astromosaic.alignment.graph import PanelFeatures, link_panels
from astromosaic.alignment.ground_links import (
    manual_ground_link,
    match_ground_pair,
    with_manual_points,
)
from astromosaic.alignment.links import match_pair
from astromosaic.core.job import DEFAULT_JOB_CONTEXT
from astromosaic.pipeline.ground_stitch_features import GroundFeatures

FIRST = Rotation.from_euler("yxz", [0.3, -0.2, 0.05])
SECOND = FIRST * Rotation.from_euler("yxz", [np.radians(55), np.radians(4), np.radians(2)])


def _sparse_pair(seed: int = 11):  # type: ignore[no-untyped-def]
    """Two overlapping panels; the right one keeps so few stars that auto matching fails."""
    rng = np.random.default_rng(seed)
    sky, flux = _sky(rng, 40000)
    left, left_ids = _panel(rng, sky, flux, FIRST)
    right, right_ids = _panel(rng, sky, flux, SECOND, keep=0.04, spurious=300)
    return left, left_ids, right, right_ids


def _clicks(left, left_ids, right, right_ids, count: int, error_px: float):  # type: ignore[no-untyped-def]
    shared = np.intersect1d(left_ids[left_ids >= 0], right_ids[right_ids >= 0])
    rng = np.random.default_rng(5)
    chosen = rng.choice(shared, count, replace=False)
    points = []
    for star in chosen:
        li = int(np.flatnonzero(left_ids == star)[0])
        ri = int(np.flatnonzero(right_ids == star)[0])
        points.append(
            (
                left.x[li] + error_px,
                left.y[li] - error_px,
                right.x[ri] - error_px,
                right.y[ri] + error_px,
            )
        )
    return np.asarray(points, dtype=np.float64)


def test_three_star_pairs_recover_a_rejected_sky_link() -> None:
    left, left_ids, right, right_ids = _sparse_pair()
    automatic = match_pair(0, 1, left, right, SEED_LENS, fit_lens=False)
    assert not automatic.accepted

    points = _clicks(left, left_ids, right, right_ids, 3, 3.0)
    link = manual_sky_link(0, 1, left, right, TRUE_LENS, points)

    assert link.accepted, link.reason
    assert link.reason == "manual" and link.candidates == 3
    truth = SECOND.inv() * FIRST
    error = Rotation.from_rotvec(link.rotation_vector) * truth.inv()
    assert np.degrees(error.magnitude()) < 0.05
    assert link.inliers > 3  # the guided match adds stars beyond the clicks
    assert link.left_indices is not None and link.right_indices is not None
    correct = left_ids[link.left_indices] == right_ids[link.right_indices]
    assert np.mean(correct) > 0.9


def test_a_wrong_click_rejects_the_manual_link() -> None:
    left, left_ids, right, right_ids = _sparse_pair()
    points = _clicks(left, left_ids, right, right_ids, 3, 0.0)
    # The third right click lands on another star far from the true one.
    far = np.hypot(right.x - points[2, 2], right.y - points[2, 3]) > 300
    other = int(np.flatnonzero(far)[0])
    points[2, 2:] = right.x[other], right.y[other]
    link = manual_sky_link(0, 1, left, right, TRUE_LENS, points)
    assert not link.accepted
    assert link.reason.startswith("manual: point 3 disagrees")


def test_link_panels_uses_sky_control_points_only_for_rejected_pairs() -> None:
    left, left_ids, right, right_ids = _sparse_pair()
    features = [
        PanelFeatures(0, "detected", left, TRUE_LENS),
        PanelFeatures(1, "detected", right, TRUE_LENS),
    ]
    links, _, _ = link_panels(features, DEFAULT_JOB_CONTEXT)
    assert not any(link.accepted for link in links)

    points = _clicks(left, left_ids, right, right_ids, 3, 2.0)
    # Stored the other way round: the pair normalizes the panel order.
    pair = make_pair("sky", 1, 0, [tuple(p) for p in points[:, [2, 3, 0, 1]]])
    assert (pair.left, pair.right) == (0, 1)
    np.testing.assert_allclose(pair_points((pair,), "sky", 0, 1), points)
    links, _, _ = link_panels(features, DEFAULT_JOB_CONTEXT, control_pairs=(pair,))
    assert [link.reason for link in links if link.accepted] == ["manual"]


def test_lens_group_names_decide_which_panels_link() -> None:
    rng = np.random.default_rng(11)
    sky, flux = _sky(rng, 40000)
    features = [
        PanelFeatures(0, "detected", _panel(rng, sky, flux, FIRST)[0], SEED_LENS),
        PanelFeatures(1, "detected", _panel(rng, sky, flux, SECOND)[0], SEED_LENS),
    ]
    apart, _, _ = link_panels(features, DEFAULT_JOB_CONTEXT, lens_groups={0: "24mm", 1: "14mm"})
    assert apart == []
    one, _, _ = link_panels(features, DEFAULT_JOB_CONTEXT, lens_groups={0: "24mm"})
    assert one == []
    together, _, _ = link_panels(features, DEFAULT_JOB_CONTEXT, lens_groups={0: "a", 1: "a"})
    assert [link.accepted for link in together] == [True]


def test_three_ground_points_place_a_pair_without_shared_texture() -> None:
    from test_ground_links import LENS, SIZE

    rng = np.random.default_rng(3)
    rotation = Rotation.from_euler("yx", [np.radians(20), np.radians(2)]).as_matrix()

    def features(panel: int, x: np.ndarray, y: np.ndarray) -> GroundFeatures:
        rays, _ = LENS.pixels_to_rays(x, y)
        return GroundFeatures(
            panel, x, y, rng.random((x.size, 128), dtype=np.float32), rays, SIZE, 100
        )

    left = features(0, rng.uniform(0, 1199, 300), rng.uniform(0, 799, 300))
    right = features(1, rng.uniform(0, 1199, 300), rng.uniform(0, 799, 300))
    assert not match_ground_pair(left, right, lens=LENS).accepted

    lx = np.array([900.0, 1100.0, 1000.0])
    ly = np.array([600.0, 700.0, 400.0])
    rays, _ = LENS.pixels_to_rays(lx, ly)
    rx, ry, _ = LENS.rays_to_pixels(rays @ rotation.T)
    left, ml = with_manual_points(left, lx, ly, LENS)
    right, mr = with_manual_points(right, rx + 1.5, ry - 1.5, LENS)
    link = manual_ground_link(left, right, ml, mr, LENS)

    assert link.accepted, link.reason
    error = Rotation.from_rotvec(link.rotation_vector) * Rotation.from_matrix(rotation).inv()
    assert np.degrees(error.magnitude()) < 0.2
    assert left.x.size == 303 and link.left_indices is not None
    assert set(ml) <= set(link.left_indices)
    two = manual_ground_link(left, right, ml[:2], mr[:2], LENS)
    assert not two.accepted


def test_rejected_manual_ground_link_leaves_features_unchanged() -> None:
    from test_ground_links import LENS, SIZE

    from astromosaic.pipeline.ground_align import _manual_link

    rng = np.random.default_rng(5)

    def features(panel: int) -> GroundFeatures:
        x, y = rng.uniform(0, 1199, 200), rng.uniform(0, 799, 200)
        rays, _ = LENS.pixels_to_rays(x, y)
        return GroundFeatures(
            panel, x, y, rng.random((x.size, 128), dtype=np.float32), rays, SIZE, 100
        )

    store = {0: features(0), 1: features(1)}
    before = (store[0], store[1])
    two_points = np.array([[900.0, 600.0, 300.0, 600.0], [1100.0, 700.0, 500.0, 700.0]])

    link = _manual_link(store, 0, 1, two_points, LENS)

    assert not link.accepted
    assert store[0] is before[0] and store[1] is before[1]
    assert store[0].x.size == 200 and not np.any(np.all(store[0].descriptors == 0, axis=1))


def test_control_pair_editing_and_panel_removal() -> None:
    first = make_pair("sky", 0, 2, [(1, 2, 3, 4)])
    second = make_pair("ground", 1, 2, [(5, 6, 7, 8)])
    pairs = with_pair((first,), second)
    replaced = with_pair(pairs, make_pair("sky", 2, 0, [(9, 9, 8, 8)]))
    assert replaced == (second, make_pair("sky", 0, 2, [(8, 8, 9, 9)]))
    assert without_pairs(replaced, layer="ground") == (replaced[1],)
    assert without_pairs(replaced, panels=(2, 0)) == (second,)
    # Panel 1 removed: the sky pair 0-2 becomes 0-1; the ground pair is dropped.
    moved = reindexed(replaced, [0, 2])
    assert [(p.layer, p.left, p.right) for p in moved] == [("sky", 0, 1)]
    assert ControlPair.from_json(first.to_json()) == first
    with pytest.raises(ValueError):
        make_pair("sky", 1, 1, [(0, 0, 0, 0)])
    with pytest.raises(ValueError):
        make_pair("sky", 0, 1, [(0, 0, 0, float("nan"))])
