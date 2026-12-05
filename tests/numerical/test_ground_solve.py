"""Ground bundle adjustment with held-out residuals, on synthetic matches of known rotations."""

from dataclasses import replace
from math import ceil

import numpy as np
import pytest
from numpy.typing import NDArray
from scipy.spatial.transform import Rotation

from astromosaic.alignment.bundle import adjust_component
from astromosaic.alignment.features import COVERAGE_CELL, StarList
from astromosaic.alignment.ground_solve import fitting_link, held_out_mask, solve_ground
from astromosaic.alignment.links import PairLink
from astromosaic.geometry.camera import LensIntrinsics
from astromosaic.pipeline.ground_stitch_features import GroundFeatures

# A lens with distortion and a non-nominal focal length, so a dropped lens shows.
LENS = LensIntrinsics(1500, 1000, 1300.0, k1=-0.03)
SIZE = (LENS.width, LENS.height)
KEY = "a" * 64
NOISE_PX = 0.05
MATCHES = 80

FloatArray = NDArray[np.float64]


def _truth(count: int) -> list[FloatArray]:
    """Camera-to-world rotations of a horizontal pan with a small tilt wobble."""
    return [
        Rotation.from_euler("yx", [np.radians(25.0 * i), np.radians(3.0 * np.sin(i))]).as_matrix()
        for i in range(count)
    ]


class _Scene:
    """Per-panel feature chunks; every link gets its own features on both panels."""

    def __init__(self, count: int, seed: int = 3) -> None:
        self.rng = np.random.default_rng(seed)
        self.truth = _truth(count)
        self.xs: dict[int, list[FloatArray]] = {i: [] for i in range(count)}
        self.ys: dict[int, list[FloatArray]] = {i: [] for i in range(count)}
        self.links: list[PairLink] = []

    def _append(self, panel: int, x: FloatArray, y: FloatArray) -> NDArray[np.intp]:
        start = sum(chunk.size for chunk in self.xs[panel])
        self.xs[panel].append(x)
        self.ys[panel].append(y)
        return np.arange(start, start + x.size, dtype=np.intp)

    def link(self, left: int, right: int, matches: int = MATCHES) -> None:
        rng = self.rng
        x = rng.uniform(0, LENS.width - 1, 6 * matches)
        y = rng.uniform(0, LENS.height - 1, 6 * matches)
        rays, _ = LENS.pixels_to_rays(x, y)
        relative = self.truth[right].T @ self.truth[left]  # left camera -> right camera
        rx, ry, mapped = LENS.rays_to_pixels(rays @ relative.T)
        inside = mapped & (rx >= 0) & (ry >= 0) & (rx <= LENS.width - 1) & (ry <= LENS.height - 1)
        chosen = np.flatnonzero(inside)[:matches]
        assert chosen.size == matches
        n = chosen.size
        li = self._append(
            left, x[chosen] + rng.normal(0, NOISE_PX, n), y[chosen] + rng.normal(0, NOISE_PX, n)
        )
        ri = self._append(
            right, rx[chosen] + rng.normal(0, NOISE_PX, n), ry[chosen] + rng.normal(0, NOISE_PX, n)
        )
        # The pair estimate is off by about 0.2 degrees, so the adjustment has work to do.
        error = Rotation.from_rotvec(np.radians(0.2) * rng.normal(size=3) / np.sqrt(3))
        rotvec = (error * Rotation.from_matrix(relative)).as_rotvec()
        self.links.append(
            PairLink(
                left,
                right,
                True,
                "linked",
                candidates=n,
                inliers=n,
                rotation_vector=(float(rotvec[0]), float(rotvec[1]), float(rotvec[2])),
                left_indices=li,
                right_indices=ri,
            )
        )

    def features(self) -> dict[int, GroundFeatures]:
        result = {}
        for panel, chunks in self.xs.items():
            x = np.concatenate(chunks) if chunks else np.empty(0)
            y = np.concatenate(self.ys[panel]) if chunks else np.empty(0)
            rays, valid = LENS.pixels_to_rays(x, y)
            assert valid.all()
            descriptors = np.zeros((x.size, 128), np.float32)
            result[panel] = GroundFeatures(panel, x, y, descriptors, rays, SIZE, 1000)
        return result


def _chain(count: int) -> _Scene:
    scene = _Scene(count)
    for panel in range(count - 1):
        scene.link(panel, panel + 1)
    return scene


def _matrix(vector: tuple[float, float, float] | None) -> FloatArray:
    assert vector is not None
    matrix: FloatArray = Rotation.from_rotvec(vector).as_matrix()
    return matrix


def _angle_deg(first: FloatArray, second: FloatArray) -> float:
    return float(np.degrees(Rotation.from_matrix(first @ second.T).magnitude()))


def _stars(features: dict[int, GroundFeatures]) -> dict[int, StarList]:
    coverage = np.ones((ceil(LENS.height / COVERAGE_CELL), ceil(LENS.width / COVERAGE_CELL)), bool)
    stars = {}
    for panel, item in features.items():
        zeros = np.zeros(item.x.size)
        stars[panel] = StarList(
            LENS.width, LENS.height, item.x, item.y, zeros, zeros, zeros, zeros, coverage
        )
    return stars


def test_five_panel_chain_recovers_rotations() -> None:
    scene = _chain(5)
    solution = solve_ground(scene.features(), scene.links, LENS, 5, KEY, "0.1")

    assert all(panel.status == "placed" and panel.group == 0 for panel in solution.panels)
    truth = scene.truth
    for left in range(5):
        for right in range(left + 1, 5):
            solved = _matrix(solution.panels[right].rotation_vector).T @ _matrix(
                solution.panels[left].rotation_vector
            )
            assert _angle_deg(solved, truth[right].T @ truth[left]) < 0.01
    assert solution.held_out_p95_px is not None and solution.held_out_p95_px < 0.5
    assert [(link.left, link.right) for link in solution.links] == [(i, i + 1) for i in range(4)]
    for link in solution.links:
        assert link.inliers == MATCHES and link.held_out == round(0.2 * MATCHES)
        assert link.held_out_p95_px is not None and link.held_out_p95_px < 0.5
    assert solution.panels[0].matches == MATCHES and solution.panels[2].matches == 2 * MATCHES
    assert solution.application_version == "0.1" and solution.sources_key == KEY


def test_held_out_matches_are_not_in_the_fit() -> None:
    scene = _chain(5)
    features = scene.features()
    clean = solve_ground(features, scene.links, LENS, 5, KEY, "0.1", seed=7)

    poisoned = dict(features)
    for link in scene.links:
        held = held_out_mask(link, 0.2, 7)
        assert held.sum() >= 1
        right = poisoned[link.right]
        assert link.right_indices is not None
        x = right.x.copy()
        x[link.right_indices[held]] += 30.0
        poisoned[link.right] = replace(right, x=x)
    moved = solve_ground(poisoned, scene.links, LENS, 5, KEY, "0.1", seed=7)

    for before, after in zip(clean.panels, moved.panels, strict=True):
        assert _angle_deg(_matrix(before.rotation_vector), _matrix(after.rotation_vector)) < 1e-6
    assert moved.held_out_p95_px is not None and moved.held_out_p95_px > 20.0
    assert clean.held_out_p95_px is not None and clean.held_out_p95_px < 0.5


def test_holdout_split_is_deterministic_per_seed_and_pair() -> None:
    link = _chain(2).links[0]
    first = held_out_mask(link, 0.2, 0)
    assert np.array_equal(first, held_out_mask(link, 0.2, 0))
    assert first.sum() == round(0.2 * MATCHES)
    assert not np.array_equal(first, held_out_mask(link, 0.2, 1))
    other = replace(link, left=3, right=4)
    assert not np.array_equal(first, held_out_mask(other, 0.2, 0))
    small = replace(link, left_indices=link.left_indices[:5], right_indices=link.right_indices[:5])  # type: ignore[index]
    assert held_out_mask(small, 0.01, 0).sum() == 1
    tiny = replace(link, left_indices=link.left_indices[:4], right_indices=link.right_indices[:4])  # type: ignore[index]
    assert held_out_mask(tiny, 0.5, 0).sum() == 0
    with pytest.raises(ValueError):
        held_out_mask(link, 0.0, 0)
    with pytest.raises(ValueError):
        held_out_mask(link, 1.0, 0)


def test_unlinked_panel_is_unplaced() -> None:
    scene = _chain(3)
    features = scene.features()
    # Panel 3 has features but only a rejected link; panel 4 has no features at all.
    features[3] = replace(features[1], panel=3)
    links = [*scene.links, PairLink(2, 3, False, "12 inliers, 12 needed")]
    solution = solve_ground(features, links, LENS, 5, KEY, "0.1")

    assert [panel.status for panel in solution.panels] == ["placed"] * 3 + ["unplaced"] * 2
    assert solution.panels[3].reason == "no accepted ground link"
    assert solution.panels[4].reason == "no ground features"
    assert [(link.left, link.right) for link in solution.links] == [(0, 1), (1, 2)]


def test_two_groups_are_solved_separately() -> None:
    scene = _Scene(6)
    scene.link(0, 1)
    scene.link(1, 2)
    scene.link(3, 4)
    features = scene.features()
    solution = solve_ground(features, scene.links, LENS, 6, KEY, "0.1")

    groups = [panel.group for panel in solution.panels]
    assert groups[0] == groups[1] == groups[2]
    assert groups[3] == groups[4]
    assert groups[0] != groups[3] and {groups[0], groups[3]} == {0, 1}
    assert groups[0] == 0  # group 0 holds the lowest panel number
    assert solution.panels[5].status == "unplaced"
    truth = scene.truth
    solved = _matrix(solution.panels[4].rotation_vector).T @ _matrix(
        solution.panels[3].rotation_vector
    )
    assert _angle_deg(solved, truth[4].T @ truth[3]) < 0.01


def test_unmeasurable_held_out_match_gets_the_diagonal_penalty() -> None:
    scene = _chain(3)
    features = scene.features()
    bad = scene.links[0]
    held = held_out_mask(bad, 0.2, 0)
    assert bad.left_indices is not None
    # Every held-out left feature of the first link leaves the lens field.
    left = features[bad.left]
    x = left.x.copy()
    x[bad.left_indices[held]] = -1e7
    features[bad.left] = replace(left, x=x)
    solution = solve_ground(features, scene.links, LENS, 3, KEY, "0.1")

    penalty = float(np.hypot(LENS.width, LENS.height))
    first, second = solution.links
    assert first.held_out == int(held.sum()) > 0
    assert first.held_out_p50_px is not None and first.held_out_p95_px is not None
    assert first.held_out_p95_px >= penalty
    assert first.held_out_p50_px == pytest.approx(penalty)  # the penalty, not a raw distance
    assert second.held_out_p95_px is not None and second.held_out_p95_px < 0.5
    assert solution.held_out_p95_px is not None and solution.held_out_p95_px >= penalty
    for link in solution.links:
        assert (link.held_out > 0) == (link.held_out_p95_px is not None)


def test_failed_component_is_unplaced_and_others_still_solve(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scene = _Scene(5)
    scene.link(0, 1)
    scene.link(1, 2)
    scene.link(3, 4)

    def failing(panels, *args, **kwargs):  # type: ignore[no-untyped-def]
        if 0 in panels:
            raise ValueError("ill-conditioned component")
        return adjust_component(panels, *args, **kwargs)

    monkeypatch.setattr("astromosaic.alignment.ground_solve.adjust_component", failing)
    solution = solve_ground(scene.features(), scene.links, LENS, 5, KEY, "0.1")

    for panel in solution.panels[:3]:
        assert panel.status == "unplaced"
        assert panel.reason == "ground adjustment failed: ill-conditioned component"
    assert [panel.status for panel in solution.panels[3:]] == ["placed", "placed"]
    assert solution.panels[3].group == 0
    assert [(link.left, link.right) for link in solution.links] == [(3, 4)]
    truth = scene.truth
    solved = _matrix(solution.panels[4].rotation_vector).T @ _matrix(
        solution.panels[3].rotation_vector
    )
    assert _angle_deg(solved, truth[4].T @ truth[3]) < 0.01


def test_no_held_out_match_gives_no_residual() -> None:
    scene = _Scene(2)
    scene.link(0, 1, matches=4)
    solution = solve_ground(scene.features(), scene.links, LENS, 2, KEY, "0.1")

    assert all(panel.status == "placed" for panel in solution.panels)
    assert solution.held_out_p95_px is None
    (link,) = solution.links
    assert link.held_out == 0 and link.held_out_p50_px is None and link.held_out_p95_px is None


def test_lens_is_kept() -> None:
    scene = _chain(3)
    features = scene.features()
    stars = _stars(features)
    panels = (0, 1, 2)
    # Links as match_ground_pair reports them carry a default k1 of zero, which the
    # adjuster would otherwise take as the links' lens.
    raw = adjust_component(panels, scene.links, stars, LENS, lens_terms=(), extended_terms=())
    assert raw.lens != LENS

    fitted = [fitting_link(link, LENS, ~held_out_mask(link, 0.2, 0)) for link in scene.links]
    adjusted = adjust_component(panels, fitted, stars, LENS, lens_terms=(), extended_terms=())
    assert adjusted.lens == LENS
    assert adjusted.lens_terms == ()


def test_unplaced_panel_keeps_the_reason_its_features_were_empty() -> None:
    scene = _chain(3)
    features = scene.features()
    features[3] = replace(features[1], panel=3, x=features[1].x[:0], empty_reason="mask too sparse")
    solution = solve_ground(features, scene.links, LENS, 4, KEY, "0.1")
    assert solution.panels[3].reason == "mask too sparse"
