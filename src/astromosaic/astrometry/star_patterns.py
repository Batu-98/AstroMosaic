"""Four-star patterns ("quads") shared by the star catalog builder and the pattern solver.

A quad is four stars. Its two most distant stars A and B and the midpoint of
their arc define a gnomonic (tangent) plane; in that plane the similarity
transform taking A to 0 and B to 1 puts C and D inside the circle on AB as its
diameter. Their coordinates form the quad's code, which does not depend on
where the stars are on the sky, on the image scale or on the image rotation
(as in astrometry.net, Lang et al. 2010). The catalog and the detected stars
use the same functions, so their codes agree up to measurement error.

Pattern stars are local brightness maxima: stars with no brighter star within
``radius``. The rule needs no grid and does not depend on how deep a list
goes, so a catalog and a detected star list pick the same stars where both see
the bright ones.

[R8 design, Sections 3 and 5](../../../docs/superpowers/specs/2026-12-12-r8-wide-field-catalog-design.md)
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations
from math import radians

import numpy as np
from numpy.typing import NDArray
from scipy.spatial import cKDTree

FloatArray = NDArray[np.float64]
IndexArray = NDArray[np.intp]


@dataclass(frozen=True, slots=True)
class QuadBand:
    """Quads whose A-B arc lies between ``low`` and ``high`` radians."""

    low: float
    high: float

    @property
    def radius(self) -> float:
        """Radius of the local-maximum rule for this band's pattern stars."""
        return self.high / 4.0


# A-B arcs from 3.2 to 54 degrees, factor 1.6 per band: fields from about 8 to 120 degrees.
QUAD_BANDS: tuple[QuadBand, ...] = tuple(
    QuadBand(radians(low), radians(high))
    for low, high in ((3.2, 5.1), (5.1, 8.2), (8.2, 13.1), (13.1, 21.0), (21.0, 33.6), (33.6, 53.7))
)
# Brightest stars inside the A-B circle tried as C and D.
INNER_STARS = 3


def _chord(angle: float) -> float:
    return float(2.0 * np.sin(angle / 2.0))


def local_maxima(vectors: FloatArray, brightness_rank: IndexArray, radius: float) -> IndexArray:
    """Indices of stars with no brighter star within ``radius`` radians.

    ``brightness_rank`` is 0 for the brightest star. The result is ordered from
    the brightest.
    """
    if len(vectors) == 0:
        return np.empty(0, dtype=np.intp)
    tree = cKDTree(vectors)
    chord = _chord(radius)
    keep = []
    for index, neighbours in enumerate(tree.query_ball_point(vectors, chord)):
        rank = brightness_rank[index]
        if all(brightness_rank[other] >= rank for other in neighbours):
            keep.append(index)
    result = np.asarray(keep, dtype=np.intp)
    return result[np.argsort(brightness_rank[result], kind="stable")]


def _plane(vectors: FloatArray, center: FloatArray) -> NDArray[np.complex128]:
    """Gnomonic coordinates of ``vectors`` about the unit vector ``center``, as complex numbers."""
    helper = np.array([1.0, 0.0, 0.0]) if abs(center[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    east = np.cross(helper, center)
    east /= np.linalg.norm(east)
    north = np.cross(center, east)
    scale = vectors @ center
    points = vectors / scale[:, None]
    plane: NDArray[np.complex128] = (points @ east) + 1j * (points @ north)
    return plane


def quad_code(vectors: FloatArray) -> tuple[FloatArray, tuple[int, int, int, int]] | None:
    """The code of four unit vectors and their canonical order (A, B, C, D).

    Returns None when C or D lies outside the circle on A-B, or the stars are
    degenerate.
    """
    distances = vectors @ vectors.T
    np.fill_diagonal(distances, 2.0)
    a, b = np.unravel_index(np.argmin(distances), distances.shape)
    others = [index for index in range(4) if index not in (a, b)]
    center = vectors[a] + vectors[b]
    norm = np.linalg.norm(center)
    if norm < 1e-12:
        return None
    center = center / norm
    if np.any(vectors @ center <= 0):
        return None  # a star on the far hemisphere of the tangent plane
    z = _plane(vectors, center)
    span = z[b] - z[a]
    if abs(span) < 1e-12:
        return None
    w = (z - z[a]) / span
    c, d = others
    # C and D must lie inside the circle on A-B (center 0.5, radius 0.5).
    if abs(w[c] - 0.5) > 0.5 or abs(w[d] - 0.5) > 0.5:
        return None
    # Swapping A and B maps w to 1 - w; keep the order whose C + D lies left of 1.
    if w[c].real + w[d].real > 1.0:
        a, b = b, a
        w = 1.0 - w
    if w[c].real > w[d].real:
        c, d = d, c
    code = np.array([w[c].real, w[c].imag, w[d].real, w[d].imag], dtype=np.float64)
    return code, (int(a), int(b), int(c), int(d))


@dataclass(frozen=True, slots=True)
class Quads:
    """Quads of one band: star indices in canonical order, codes and A-B arcs."""

    stars: NDArray[np.int32]  # (N, 4)
    codes: FloatArray  # (N, 4)
    arcs: FloatArray  # (N,) radians

    def __len__(self) -> int:
        return int(self.stars.shape[0])


def build_quads(
    vectors: FloatArray,
    pattern: IndexArray,
    band: QuadBand,
    *,
    allowed: NDArray[np.bool_] | None = None,
    limit: int | None = None,
) -> Quads:
    """Quads of the pattern stars ``pattern`` (ordered from the brightest) in ``band``.

    Every pair of pattern stars whose arc lies in the band is an A-B pair; the
    ``INNER_STARS`` brightest pattern stars inside its circle give the C-D
    pairs. ``allowed`` restricts the pairs to stars where it is true; ``limit``
    stops after that many quads, brightest pairs first.
    """
    stars: list[tuple[int, int, int, int]] = []
    codes: list[FloatArray] = []
    arcs: list[float] = []
    if len(pattern) < 4:
        return _quads(stars, codes, arcs)
    points = vectors[pattern]
    tree = cKDTree(points)
    pairs = tree.query_pairs(_chord(band.high), output_type="ndarray")
    if len(pairs):
        arc = 2.0 * np.arcsin(np.linalg.norm(points[pairs[:, 0]] - points[pairs[:, 1]], axis=1) / 2)
        pairs = pairs[arc >= band.low]
        # Brightest pairs first: pattern is ordered by brightness, so by index sum.
        pairs = pairs[np.lexsort((pairs.min(axis=1), pairs.sum(axis=1)))]
    for first, second in pairs:
        if allowed is not None and not (allowed[pattern[first]] and allowed[pattern[second]]):
            continue
        middle = points[first] + points[second]
        middle /= np.linalg.norm(middle)
        half = np.arccos(np.clip(points[first] @ middle, -1.0, 1.0))
        inside = [
            index
            for index in sorted(tree.query_ball_point(middle, _chord(half)))
            if index not in (first, second)
        ][:INNER_STARS]
        for third, fourth in combinations(inside, 2):
            members = np.array([first, second, third, fourth])
            result = quad_code(points[members])
            if result is None:
                continue
            code, order = result
            a, b, c, d = (int(pattern[members[i]]) for i in order)
            stars.append((a, b, c, d))
            codes.append(code)
            arcs.append(
                float(
                    np.arccos(np.clip(points[members[order[0]]] @ points[members[order[1]]], -1, 1))
                )
            )
            if limit is not None and len(stars) >= limit:
                return _quads(stars, codes, arcs)
    return _quads(stars, codes, arcs)


def _quads(
    stars: list[tuple[int, int, int, int]], codes: list[FloatArray], arcs: list[float]
) -> Quads:
    return Quads(
        np.asarray(stars, dtype=np.int32).reshape(-1, 4),
        np.asarray(codes, dtype=np.float64).reshape(-1, 4),
        np.asarray(arcs, dtype=np.float64),
    )
