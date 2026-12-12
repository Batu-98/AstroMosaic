"""Tests for four-star patterns and local-maximum selection in ``star_patterns``."""

from __future__ import annotations

from math import radians

import numpy as np
from numpy.typing import NDArray
from scipy.spatial.transform import Rotation

from astromosaic.astrometry.star_patterns import (
    QUAD_BANDS,
    build_quads,
    local_maxima,
    quad_code,
)

FloatArray = NDArray[np.float64]


def _cap_vectors(rng: np.random.Generator, count: int, radius_deg: float) -> FloatArray:
    """Uniform random unit vectors within ``radius_deg`` of +z."""
    cos_min = np.cos(radians(radius_deg))
    z = 1.0 - rng.random(count) * (1.0 - cos_min)
    phi = rng.uniform(0.0, 2.0 * np.pi, count)
    sin_theta = np.sqrt(1.0 - z * z)
    return np.column_stack((sin_theta * np.cos(phi), sin_theta * np.sin(phi), z))


def _gnomonic_vectors(points: list[tuple[float, float]]) -> FloatArray:
    """Unit vectors from small gnomonic (x, y) offsets about +z."""
    vectors = np.array([[x, y, 1.0] for x, y in points], dtype=np.float64)
    return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


def test_quad_code_is_rotation_invariant_and_rejects_outside_circle() -> None:
    rng = np.random.default_rng(101)
    inside = _gnomonic_vectors([(-0.1, 0.0), (0.1, 0.0), (-0.02, 0.04), (0.03, -0.05)])
    base = quad_code(inside)
    assert base is not None
    base_code, base_order = base

    for _ in range(10):
        rot = Rotation.random(random_state=rng).as_matrix()
        rotated = quad_code(inside @ rot.T)
        assert rotated is not None
        rot_code, rot_order = rotated
        assert rot_order == base_order
        assert np.allclose(rot_code, base_code, atol=1e-9, rtol=0.0)

    # A-B is the widest pair (0.20), while C at (0, 0.12) lies outside the A-B circle.
    outside = _gnomonic_vectors([(-0.1, 0.0), (0.1, 0.0), (0.0, 0.12), (0.0, 0.02)])
    assert quad_code(outside) is None


def test_quad_code_satisfies_canonical_rules() -> None:
    rng = np.random.default_rng(202)
    accepted = 0
    for _ in range(300):
        vectors = _cap_vectors(rng, 4, 20.0)
        result = quad_code(vectors)
        if result is None:
            continue
        accepted += 1
        code, _ = result
        w_c = complex(code[0], code[1])
        w_d = complex(code[2], code[3])
        assert abs(w_c - 0.5) <= 0.5 + 1e-12
        assert abs(w_d - 0.5) <= 0.5 + 1e-12
        assert code[0] <= code[2] + 1e-12
        assert code[0] + code[2] <= 1.0 + 1e-12
    assert accepted > 20


def test_local_maxima_keeps_brightest_in_radius_ordered_by_rank() -> None:
    rng = np.random.default_rng(303)
    vectors = _cap_vectors(rng, 300, 30.0)
    ranks = rng.permutation(len(vectors)).astype(np.intp)
    radius = radians(5.0)
    chord = 2.0 * np.sin(radius / 2.0)

    kept = local_maxima(vectors, ranks, radius)
    assert len(kept) > 0
    assert np.all(np.diff(ranks[kept]) > 0)

    kept_set = set(kept.tolist())
    distances = np.linalg.norm(vectors[:, None, :] - vectors[None, :, :], axis=-1)
    for index in range(len(vectors)):
        neighbours = np.flatnonzero(distances[index] <= chord)
        brighter = [other for other in neighbours if ranks[other] < ranks[index]]
        if index in kept_set:
            assert not brighter
        else:
            assert brighter

    empty = local_maxima(np.empty((0, 3), dtype=np.float64), np.empty(0, dtype=np.intp), radius)
    assert empty.size == 0


def test_build_quads_is_rotation_invariant_and_respects_band_limit_and_allowed() -> None:
    rng = np.random.default_rng(404)
    vectors = _cap_vectors(rng, 90, 25.0)
    ranks = np.arange(len(vectors), dtype=np.intp)
    band = QUAD_BANDS[1]
    pattern = local_maxima(vectors, ranks, band.radius)
    quads = build_quads(vectors, pattern, band)
    assert len(quads) > 10

    rot = Rotation.random(random_state=rng).as_matrix()
    rotated_vectors = vectors @ rot.T
    rotated_pattern = local_maxima(rotated_vectors, ranks, band.radius)
    rotated_quads = build_quads(rotated_vectors, rotated_pattern, band)

    assert np.array_equal(quads.stars, rotated_quads.stars)
    assert np.allclose(quads.codes, rotated_quads.codes, atol=1e-9, rtol=0.0)
    assert np.allclose(quads.arcs, rotated_quads.arcs, atol=1e-9, rtol=0.0)
    assert np.all((quads.arcs >= band.low - 1e-12) & (quads.arcs <= band.high + 1e-12))

    limited = build_quads(vectors, pattern, band, limit=5)
    assert len(limited) == 5
    assert np.array_equal(limited.stars, quads.stars[:5])

    allowed = np.ones(len(vectors), dtype=bool)
    blocked = int(quads.stars[0, 0])  # the A star of the first quad
    allowed[blocked] = False
    restricted = build_quads(vectors, pattern, band, allowed=allowed)
    assert len(restricted) < len(quads)
    assert not np.isin(restricted.stars[:, :2], [blocked]).any()
    for a, b, _, _ in restricted.stars:
        assert allowed[a] and allowed[b]
