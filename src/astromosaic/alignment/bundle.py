"""Relative bundle adjustment of star-linked panels (R3, unanchored frame).

Pairwise links compose along a spanning tree, so loop closures carry the drift of
each chain. The adjustment fits every panel rotation and the shared lens of a
connected component to all linked star pairs at once:

* unknowns: a rotation vector per panel (the most connected panel is held fixed as
  the gauge) and, with enough matches, the group's log focal scale and k1;
* residuals: the difference of the two observed rays of each matched star in the
  component frame, in pixels at the nominal focal length;
* solver: ``scipy.optimize.least_squares`` with a sparse Jacobian pattern and a
  ``soft_l1`` loss, followed by rounds of outlier rejection.

Without catalog anchors the result is a relative frame fixed to the reference panel
([reorientation plan, Section 5.4](../../../docs/core_base_update.md#54-global-bundle-adjustment)).
For an anchored frame, catalog matches add a second kind of residual: the
difference between a detected star's ray on the sky and its catalog direction,
with a weight well below the inter-panel terms. Every panel is then free, and the
catalog terms fix the absolute orientation.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from time import perf_counter
from typing import Literal

import numpy as np
from numpy.typing import NDArray
from scipy.optimize import least_squares
from scipy.sparse import coo_matrix
from scipy.spatial.transform import Rotation

from astromosaic.alignment.features import StarList
from astromosaic.alignment.links import PairLink
from astromosaic.geometry.camera import LensIntrinsics

FloatArray = NDArray[np.float64]
IndexArray = NDArray[np.intp]
LensTerm = Literal["focal", "k1", "k2", "cx", "cy"]
DEFAULT_LENS_TERMS: tuple[LensTerm, ...] = ("focal", "k1")
EXTENDED_LENS_TERMS: tuple[LensTerm, ...] = ("k2", "cx", "cy")

# The lens is refined only with this many matches.
LENS_FIT_MATCHES = 200
# The extended terms are tried with this many matches and kept when they reduce
# the P95 residual to this fraction of the default fit or less.
EXTENDED_LENS_MATCHES = 400
_EXTENDED_GAIN = 0.9
_FOCAL_BOUNDS = (-0.2, 0.2)  # log focal scale relative to the starting lens
_K1_BOUNDS = (-0.4, 0.4)
_K2_BOUNDS = (-0.4, 0.4)
_CENTER_BOUND = 0.05  # principal point offset, fraction of the long side
_LOSS_SCALE_PX = 1.0
# A match is rejected above max(this, _REJECT_SIGMA robust sigmas).
_REJECT_FLOOR_PX = 3.0
_REJECT_SIGMA = 5.0
_REJECT_ROUNDS = 3
# Catalog residuals count this much against inter-panel residuals of the same size.
CATALOG_WEIGHT = 0.3


@dataclass(frozen=True, slots=True)
class EdgeResidual:
    """Residuals of one link before (spanning-tree poses) and after the adjustment."""

    left: int
    right: int
    matches: int
    kept: int
    tree_p50_px: float
    tree_p95_px: float
    p50_px: float
    p95_px: float
    in_tree: bool


@dataclass(frozen=True, slots=True)
class AdjustedComponent:
    """Adjusted rotations and lens of one star-linked component."""

    panels: tuple[int, ...]
    reference: int
    # Rotation from each panel's camera frame to the reference panel's camera frame.
    poses: Mapping[int, FloatArray]
    lens: LensIntrinsics
    lens_terms: tuple[LensTerm, ...]  # the fitted lens terms; empty when the lens was kept
    edges: tuple[EdgeResidual, ...]
    matches: int
    kept: int
    p50_px: float
    p95_px: float
    tree_p50_px: float
    tree_p95_px: float
    default_p95_px: float  # P95 of the fit with the default lens terms only
    extended_tested: bool
    evaluations: int
    seconds: float
    # Rotation from the frame (the reference panel's camera frame) to ICRS, when the
    # adjustment included catalog terms.
    sky_rotation: FloatArray | None = None
    catalog: CatalogResiduals | None = None

    def panel_residuals(self) -> dict[int, tuple[float, float]]:
        """Inlier-weighted P50 and P95 of the edges at each panel (approximate)."""
        result: dict[int, tuple[float, float]] = {}
        for panel in self.panels:
            touching = [edge for edge in self.edges if panel in (edge.left, edge.right)]
            weights = np.array([edge.kept for edge in touching], dtype=np.float64)
            if not touching or weights.sum() == 0:
                continue
            p50 = np.array([edge.p50_px for edge in touching])
            p95 = np.array([edge.p95_px for edge in touching])
            result[panel] = (
                float(np.average(p50, weights=weights)),
                float(np.max(p95[weights > 0])),
            )
        return result


@dataclass(frozen=True, slots=True)
class CatalogMatches:
    """Detected stars matched to catalog directions, in project panel numbers."""

    panel: IndexArray
    x: FloatArray
    y: FloatArray
    sky: FloatArray  # (N, 3) ICRS unit vectors at the catalog epoch

    def __post_init__(self) -> None:
        count = self.panel.size
        if not (self.x.size == self.y.size == count and self.sky.shape == (count, 3)):
            raise ValueError("Catalog match arrays must have one row per match.")


@dataclass(frozen=True, slots=True)
class CatalogResiduals:
    """Catalog residuals of an adjustment, in pixels at the nominal focal length."""

    panel: IndexArray
    x: FloatArray
    y: FloatArray
    norms: FloatArray  # residual length of every match, kept or not
    keep: NDArray[np.bool_]
    weight: float

    def summary(self, panel: int | None = None) -> tuple[int, int, float, float]:
        """Matches, kept matches, and the P50 and P95 of the kept matches."""
        rows = np.ones(self.panel.size, dtype=bool) if panel is None else self.panel == panel
        p50, p95 = _percentiles(self.norms[rows & self.keep])
        return int(np.count_nonzero(rows)), int(np.count_nonzero(rows & self.keep)), p50, p95


@dataclass(frozen=True, slots=True)
class _Catalog:
    slot: IndexArray
    x: FloatArray
    y: FloatArray
    sky: FloatArray

    def subset(self, keep: NDArray[np.bool_]) -> _Catalog:
        return _Catalog(self.slot[keep], self.x[keep], self.y[keep], self.sky[keep])


_NO_CATALOG = _Catalog(np.zeros(0, dtype=np.intp), np.zeros(0), np.zeros(0), np.zeros((0, 3)))


@dataclass(frozen=True, slots=True)
class _Matches:
    left: IndexArray  # panel slot of each match
    right: IndexArray
    edge: IndexArray  # link number of each match
    lx: FloatArray
    ly: FloatArray
    rx: FloatArray
    ry: FloatArray

    def subset(self, keep: NDArray[np.bool_]) -> _Matches:
        return _Matches(
            self.left[keep],
            self.right[keep],
            self.edge[keep],
            self.lx[keep],
            self.ly[keep],
            self.rx[keep],
            self.ry[keep],
        )


def spanning_tree_poses(
    links: Sequence[PairLink],
) -> tuple[dict[int, FloatArray], set[tuple[int, int]]]:
    """Camera-to-root rotations composed along a maximum-inlier spanning tree.

    The root of each component is the panel added first (an endpoint of its
    strongest link). Returns the poses and the tree edges as (left, right) pairs.
    """
    root: dict[int, int] = {}
    pose: dict[int, FloatArray] = {}
    tree: set[tuple[int, int]] = set()
    for link in sorted(
        (item for item in links if item.accepted), key=lambda item: (-item.inliers, item.left)
    ):
        assert link.rotation_vector is not None
        left, right = link.left, link.right
        for panel in (left, right):
            if panel not in root:
                root[panel] = panel
                pose[panel] = np.eye(3)
        if root[left] == root[right]:
            continue
        between = Rotation.from_rotvec(link.rotation_vector).as_matrix()  # left -> right
        transform = pose[left] @ between.T @ pose[right].T
        old, new = root[right], root[left]
        for panel, owner in list(root.items()):
            if owner == old:
                root[panel] = new
                pose[panel] = transform @ pose[panel]
        tree.add((left, right))
    return pose, tree


def _link_lens(lens: LensIntrinsics, links: Sequence[PairLink]) -> LensIntrinsics:
    """Start from the lens the links were refined with.

    Links matched with a fixed group lens report that lens; links that refined their
    own focal scale and k1 (no group lens) give the inlier-weighted median.
    """
    weights = np.array([link.inliers for link in links], dtype=np.float64)

    def weighted_median(values: Sequence[float]) -> float:
        order = np.argsort(values)
        cumulative = np.cumsum(weights[order])
        return float(np.asarray(values)[order][np.searchsorted(cumulative, cumulative[-1] / 2)])

    scale = weighted_median([link.focal_scale for link in links])
    k1 = weighted_median([link.k1 for link in links])
    if scale == 1.0 and k1 == lens.k1:
        return lens
    return replace(lens, focal_px=lens.focal_px * scale, k1=k1)


def _reference(panels: Sequence[int], links: Sequence[PairLink]) -> int:
    degree = {panel: 0 for panel in panels}
    support = {panel: 0 for panel in panels}
    for link in links:
        for panel in (link.left, link.right):
            degree[panel] += 1
            support[panel] += link.inliers
    return max(panels, key=lambda panel: (degree[panel], support[panel], -panel))


def unheld_panels(panels: Sequence[int], links: Sequence[PairLink], matched: set[int]) -> set[int]:
    """Panels that no chain of accepted links joins to a panel in ``matched``."""
    held = set(panels) & matched
    grown = True
    while grown:
        grown = False
        for link in links:
            if link.accepted and (link.left in held) != (link.right in held):
                other = link.right if link.left in held else link.left
                if other in panels:
                    held.add(other)
                    grown = True
    return set(panels) - held


def _gather(
    links: Sequence[PairLink], slot: Mapping[int, int], stars: Mapping[int, StarList]
) -> _Matches:
    if not links:  # a frame held by catalog stars alone
        none, zero = np.zeros(0, dtype=np.intp), np.zeros(0, dtype=np.float64)
        return _Matches(none, none, none, zero, zero, zero, zero)
    parts: list[tuple[IndexArray, ...]] = []
    for number, link in enumerate(links):
        assert link.left_indices is not None and link.right_indices is not None
        count = link.left_indices.size
        parts.append(
            (
                np.full(count, slot[link.left], dtype=np.intp),
                np.full(count, slot[link.right], dtype=np.intp),
                np.full(count, number, dtype=np.intp),
            )
        )
    left_stars = [stars[link.left] for link in links]
    right_stars = [stars[link.right] for link in links]
    return _Matches(
        np.concatenate([part[0] for part in parts]),
        np.concatenate([part[1] for part in parts]),
        np.concatenate([part[2] for part in parts]),
        np.concatenate([s.x[link.left_indices] for s, link in zip(left_stars, links, strict=True)]),
        np.concatenate([s.y[link.left_indices] for s, link in zip(left_stars, links, strict=True)]),
        np.concatenate(
            [s.x[link.right_indices] for s, link in zip(right_stars, links, strict=True)]
        ),
        np.concatenate(
            [s.y[link.right_indices] for s, link in zip(right_stars, links, strict=True)]
        ),
    )


class _Problem:
    """Parameter layout and residuals for one component."""

    def __init__(
        self,
        lens: LensIntrinsics,
        count: int,
        reference_slot: int | None,
        lens_terms: Sequence[LensTerm],
        catalog_weight: float = CATALOG_WEIGHT,
    ) -> None:
        self.lens = lens
        self.count = count
        self.reference_slot = reference_slot  # None: every panel is free (catalog gauge)
        self.terms = tuple(lens_terms)
        self.catalog_weight = catalog_weight
        free = [slot for slot in range(count) if slot != reference_slot]
        self.column = {slot: 3 * n for n, slot in enumerate(free)}
        self.lens_start = 3 * len(free)
        self.size = self.lens_start + len(self.terms)
        # The match set (held so it is not reused), the lens key and the rays.
        self._cache: (
            tuple[_Matches, tuple[float, ...], tuple[FloatArray, FloatArray, NDArray[np.bool_]]]
            | None
        ) = None
        self._catalog_cache: (
            tuple[_Catalog, tuple[float, ...], tuple[FloatArray, NDArray[np.bool_]]] | None
        ) = None

    def pack(self, matrices: Sequence[FloatArray], lens: LensIntrinsics) -> FloatArray:
        params = np.zeros(self.size)
        for slot, column in self.column.items():
            params[column : column + 3] = Rotation.from_matrix(matrices[slot]).as_rotvec()
        for n, term in enumerate(self.terms):
            params[self.lens_start + n] = self._encode(term, lens)
        return params

    def _encode(self, term: LensTerm, lens: LensIntrinsics) -> float:
        # Parameters of similar size to rotation vectors keep the solver well scaled:
        # the focal length as a log scale, the principal point in focal-length units.
        if term == "focal":
            return float(np.log(lens.focal_px / self.lens.focal_px))
        if term in ("cx", "cy"):
            return float(getattr(lens, term)) / self.lens.focal_px
        return float(getattr(lens, term))

    def model(self, params: FloatArray) -> LensIntrinsics:
        if not self.terms:
            return self.lens
        values = dict(zip(self.terms, params[self.lens_start :].tolist(), strict=True))
        focal = self.lens.focal_px * float(np.exp(values.pop("focal", 0.0)))
        for term in ("cx", "cy"):
            if term in values:
                values[term] *= self.lens.focal_px
        return replace(self.lens, focal_px=focal, **values)

    def matrices(self, params: FloatArray) -> FloatArray:
        result = np.repeat(np.eye(3)[None], self.count, axis=0)
        for slot, column in self.column.items():
            result[slot] = Rotation.from_rotvec(params[column : column + 3]).as_matrix()
        return result

    def _rays(
        self, params: FloatArray, matches: _Matches
    ) -> tuple[FloatArray, FloatArray, NDArray[np.bool_]]:
        # Finite differences over rotation columns keep the lens, so reuse its rays.
        key = tuple(params[self.lens_start :].tolist())
        if self._cache is None or self._cache[0] is not matches or self._cache[1] != key:
            lens = self.model(params)
            lrays, lvalid = lens.pixels_to_rays(matches.lx, matches.ly)
            rrays, rvalid = lens.pixels_to_rays(matches.rx, matches.ry)
            self._cache = (matches, key, (lrays, rrays, lvalid & rvalid))
        return self._cache[2]

    def vectors(self, params: FloatArray, matches: _Matches) -> FloatArray:
        poses = self.matrices(params)
        lrays, rrays, valid = self._rays(params, matches)
        lworld = np.einsum("nij,nj->ni", poses[matches.left], lrays)
        rworld = np.einsum("nij,nj->ni", poses[matches.right], rrays)
        diff = (lworld - rworld) * self.lens.focal_px
        diff[~valid] = 1e3
        result: FloatArray = np.nan_to_num(diff, nan=1e3)
        return result

    def catalog_vectors(self, params: FloatArray, catalog: _Catalog) -> FloatArray:
        """Unweighted catalog residuals in pixels at the nominal focal length."""
        if catalog.slot.size == 0:
            return np.zeros((0, 3))
        key = tuple(params[self.lens_start :].tolist())
        cache = self._catalog_cache
        if cache is None or cache[0] is not catalog or cache[1] != key:
            cache = (catalog, key, self.model(params).pixels_to_rays(catalog.x, catalog.y))
            self._catalog_cache = cache
        rays, valid = cache[2]
        world = np.einsum("nij,nj->ni", self.matrices(params)[catalog.slot], rays)
        diff = (world - catalog.sky) * self.lens.focal_px
        diff[~valid] = 1e3
        result: FloatArray = np.nan_to_num(diff, nan=1e3)
        return result

    def residuals(
        self, params: FloatArray, matches: _Matches, catalog: _Catalog = _NO_CATALOG
    ) -> FloatArray:
        flat: FloatArray = self.vectors(params, matches).ravel()
        if catalog.slot.size:
            weighted = self.catalog_weight * self.catalog_vectors(params, catalog).ravel()
            flat = np.concatenate((flat, weighted))
        return flat

    def _block(
        self, base: IndexArray, slots: IndexArray, rows: list[IndexArray], columns: list[IndexArray]
    ) -> None:
        """Pattern of the residual rows ``base + 0..2`` that depend on the panels ``slots``."""
        offsets = np.arange(3, dtype=np.intp)
        start = np.array([self.column.get(slot, -1) for slot in range(self.count)], dtype=np.intp)
        first = start[slots]
        free = first >= 0
        # Each of the three rows of a match depends on the three rotation columns.
        r = (base[free][:, None, None] + offsets[None, :, None]).repeat(3, axis=2)
        c = (first[free][:, None, None] + offsets[None, None, :]).repeat(3, axis=1)
        rows.append(r.ravel())
        columns.append(c.ravel())

    def sparsity(self, matches: _Matches, catalog: _Catalog = _NO_CATALOG) -> coo_matrix:
        count = matches.left.size
        stars = catalog.slot.size
        rows: list[IndexArray] = []
        columns: list[IndexArray] = []
        base = 3 * np.arange(count, dtype=np.intp)
        self._block(base, matches.left, rows, columns)
        self._block(base, matches.right, rows, columns)
        self._block(3 * (count + np.arange(stars, dtype=np.intp)), catalog.slot, rows, columns)
        if self.terms:
            offsets = np.arange(3, dtype=np.intp)
            every = 3 * np.arange(count + stars, dtype=np.intp)
            width = len(self.terms)
            r = (every[:, None, None] + offsets[None, :, None]).repeat(width, axis=2)
            c = np.broadcast_to(self.lens_start + np.arange(width), r.shape)
            rows.append(r.ravel())
            columns.append(np.ascontiguousarray(c).ravel())
        row = np.concatenate(rows)
        column = np.concatenate(columns)
        pattern = coo_matrix(
            (np.ones(row.size, dtype=np.int8), (row, column)),
            shape=(3 * (count + stars), self.size),
        )
        pattern.sum_duplicates()
        pattern.data[:] = 1
        return pattern

    def bounds(self) -> tuple[FloatArray, FloatArray]:
        lower = np.full(self.size, -np.inf)
        upper = np.full(self.size, np.inf)
        offset = _CENTER_BOUND * max(self.lens.width, self.lens.height) / self.lens.focal_px
        limits = {
            "focal": _FOCAL_BOUNDS,
            "k1": _K1_BOUNDS,
            "k2": _K2_BOUNDS,
            "cx": (-offset, offset),
            "cy": (-offset, offset),
        }
        for n, term in enumerate(self.terms):
            lower[self.lens_start + n], upper[self.lens_start + n] = limits[term]
        return lower, upper


def _percentiles(values: FloatArray) -> tuple[float, float]:
    if values.size == 0:
        return float("nan"), float("nan")
    p50, p95 = np.percentile(values, [50, 95])
    return float(p50), float(p95)


@dataclass(frozen=True, slots=True)
class _Fit:
    params: FloatArray
    keep: NDArray[np.bool_]
    norms: FloatArray  # residual length of every match, kept or not
    evaluations: int
    catalog_keep: NDArray[np.bool_]
    catalog_norms: FloatArray


def _inliers(norms: FloatArray, keep: NDArray[np.bool_]) -> NDArray[np.bool_]:
    if not keep.any():
        return keep
    sigma = 1.4826 * float(np.median(norms[keep]))
    result: NDArray[np.bool_] = norms <= max(_REJECT_FLOOR_PX, _REJECT_SIGMA * sigma)
    return result


def _solve(
    problem: _Problem, all_matches: _Matches, x0: FloatArray, all_catalog: _Catalog = _NO_CATALOG
) -> _Fit:
    """Robust fit with rounds of outlier rejection, separately for each residual kind."""
    lower, upper = problem.bounds()
    params = np.clip(x0, lower + 1e-12, upper - 1e-12)
    keep = np.ones(all_matches.left.size, dtype=bool)
    catalog_keep = np.ones(all_catalog.slot.size, dtype=bool)
    evaluations = 0
    for _ in range(_REJECT_ROUNDS + 1):
        matches = all_matches.subset(keep)
        catalog = all_catalog.subset(catalog_keep)
        result = least_squares(
            problem.residuals,
            params,
            jac_sparsity=problem.sparsity(matches, catalog),
            bounds=(lower, upper),
            loss="soft_l1",
            f_scale=_LOSS_SCALE_PX,
            x_scale=1.0,  # the parameters are encoded on similar scales
            args=(matches, catalog),
        )
        params = result.x
        evaluations += int(result.nfev)
        norms = np.linalg.norm(problem.vectors(params, all_matches), axis=1)
        catalog_norms = np.linalg.norm(problem.catalog_vectors(params, all_catalog), axis=1)
        updated = _inliers(norms, keep)
        catalog_updated = _inliers(catalog_norms, catalog_keep)
        if np.array_equal(updated, keep) and np.array_equal(catalog_updated, catalog_keep):
            break
        keep, catalog_keep = updated, catalog_updated
    return _Fit(params, keep, norms, evaluations, catalog_keep, catalog_norms)


def adjust_component(
    panels: Sequence[int],
    links: Sequence[PairLink],
    stars: Mapping[int, StarList],
    lens: LensIntrinsics,
    *,
    lens_terms: Sequence[LensTerm] = DEFAULT_LENS_TERMS,
    extended_terms: Sequence[LensTerm] = EXTENDED_LENS_TERMS,
    initial: Mapping[int, FloatArray] | None = None,
    sky_rotation: FloatArray | None = None,
    catalog: CatalogMatches | None = None,
    catalog_weight: float = CATALOG_WEIGHT,
) -> AdjustedComponent:
    """Adjust the rotations (and shared lens) of one connected component.

    ``links`` are the accepted links between ``panels``, ``stars`` the star lists the
    links' indices refer to and ``lens`` the lens the links were matched with. The
    ``lens_terms`` are fitted with enough matches; with many matches the
    ``extended_terms`` are tried as well and kept when they lower the P95 residual
    by a clear margin.

    ``initial`` gives starting camera-to-frame rotations; ``lens`` is then used as
    it is. With ``catalog`` matches and the frame's ``sky_rotation``, the fit runs
    on the sky with every panel free, and the result reports the new rotation from
    the reference panel's camera frame to the sky.
    """
    started = perf_counter()
    members = sorted(panels)
    inside = set(members)
    used = [
        link for link in links if link.accepted and link.left in inside and link.right in inside
    ]
    held = initial is not None and catalog is not None
    if not used and not held:
        raise ValueError("A component needs at least one accepted link.")
    slot = {panel: n for n, panel in enumerate(members)}
    reference = _reference(members, used)
    tree_poses, tree = spanning_tree_poses(used)
    if held:
        # Catalog stars hold a panel that no link reaches; one of each linked island is enough.
        assert catalog is not None
        if unheld_panels(members, used, {int(panel) for panel in catalog.panel}):
            raise ValueError("A panel has neither a link nor catalog matches to hold it.")
    elif set(tree_poses) != inside:
        raise ValueError("The links do not connect every panel of the component.")
    if initial is None:
        anchor = tree_poses[reference].T
        start = [anchor @ tree_poses[panel] for panel in members]
        lens = _link_lens(lens, used)
    else:
        start = [np.asarray(initial[panel], dtype=np.float64) for panel in members]
    if (catalog is None) != (sky_rotation is None):
        raise ValueError("Catalog terms need the frame's sky rotation, and only they do.")
    gauge: int | None = slot[reference]
    all_catalog = _NO_CATALOG
    if catalog is not None and sky_rotation is not None:
        if any(int(panel) not in inside for panel in catalog.panel):
            raise ValueError("A catalog match refers to a panel outside the component.")
        gauge = None
        start = [sky_rotation @ matrix for matrix in start]
        all_catalog = _Catalog(
            np.array([slot[int(panel)] for panel in catalog.panel], dtype=np.intp),
            catalog.x,
            catalog.y,
            catalog.sky,
        )

    all_matches = _gather(used, slot, stars)
    if all_matches.left.size + all_catalog.slot.size < LENS_FIT_MATCHES:
        lens_terms = ()
    problem = _Problem(lens, len(members), gauge, lens_terms, catalog_weight)
    x0 = problem.pack(start, lens)
    tree_norms = np.linalg.norm(problem.vectors(x0, all_matches), axis=1)
    fit = _solve(problem, all_matches, x0, all_catalog)

    # With too few links the catalog stars show whether more lens terms help.
    by_catalog = all_matches.left.size < EXTENDED_LENS_MATCHES

    def spread(result: _Fit) -> float:
        norms, keep = (
            (result.catalog_norms, result.catalog_keep)
            if by_catalog
            else (result.norms, result.keep)
        )
        return _percentiles(norms[keep])[1]

    base_p95 = _percentiles(fit.norms[fit.keep])[1]
    tested = False
    extra = [term for term in extended_terms if term not in problem.terms]
    evidence = all_catalog.slot.size if by_catalog else all_matches.left.size
    if problem.terms and extra and evidence >= EXTENDED_LENS_MATCHES:
        # Decentering and k2 are kept only when they clearly lower the residuals.
        tested = True
        wider = _Problem(lens, len(members), gauge, (*problem.terms, *extra), catalog_weight)
        trial = _solve(
            wider,
            all_matches,
            wider.pack(list(problem.matrices(fit.params)), problem.model(fit.params)),
            all_catalog,
        )
        evaluations = fit.evaluations + trial.evaluations
        if spread(trial) <= _EXTENDED_GAIN * spread(fit) and not (
            by_catalog and _percentiles(trial.norms[trial.keep])[1] > base_p95
        ):
            problem, fit = wider, trial
        fit = replace(fit, evaluations=evaluations)
    params, keep, norms = fit.params, fit.keep, fit.norms

    edges = []
    for number, link in enumerate(used):
        on_edge = all_matches.edge == number
        tree_p50, tree_p95 = _percentiles(tree_norms[on_edge])
        p50, p95 = _percentiles(norms[on_edge & keep])
        edges.append(
            EdgeResidual(
                link.left,
                link.right,
                int(np.count_nonzero(on_edge)),
                int(np.count_nonzero(on_edge & keep)),
                tree_p50,
                tree_p95,
                p50,
                p95,
                (link.left, link.right) in tree,
            )
        )
    final = problem.matrices(params)
    frame_sky = None
    residuals = None
    if catalog is not None:
        # Express the sky poses in the reference panel's camera frame again.
        frame_sky = final[slot[reference]].copy()
        final = np.einsum("ji,njk->nik", frame_sky, final)
        residuals = CatalogResiduals(
            catalog.panel, catalog.x, catalog.y, fit.catalog_norms, fit.catalog_keep, catalog_weight
        )
    p50, p95 = _percentiles(norms[keep])
    tree_p50, tree_p95 = _percentiles(tree_norms)
    return AdjustedComponent(
        tuple(members),
        reference,
        {panel: final[slot[panel]] for panel in members},
        problem.model(params),
        problem.terms,
        tuple(edges),
        int(keep.size),
        int(np.count_nonzero(keep)),
        p50,
        p95,
        tree_p50,
        tree_p95,
        base_p95,
        tested,
        fit.evaluations,
        perf_counter() - started,
        frame_sky,
        residuals,
    )


def adjust_components(
    components: Sequence[Sequence[int]],
    links: Sequence[PairLink],
    stars: Mapping[int, StarList],
    lenses: Mapping[int, LensIntrinsics],
    *,
    lens_terms: Sequence[LensTerm] = DEFAULT_LENS_TERMS,
    extended_terms: Sequence[LensTerm] = EXTENDED_LENS_TERMS,
) -> tuple[AdjustedComponent, ...]:
    """Adjust every component with at least one link, each in its own relative frame."""
    adjusted = []
    for panels in components:
        # Links form only inside a lens group; the first panel's lens stands for it.
        lens = lenses[panels[0]]
        shape = (lens.width, lens.height, lens.projection)
        if any((lenses[p].width, lenses[p].height, lenses[p].projection) != shape for p in panels):
            raise ValueError("The panels of a component must share one lens group.")
        adjusted.append(
            adjust_component(
                panels, links, stars, lens, lens_terms=lens_terms, extended_terms=extended_terms
            )
        )
    return tuple(adjusted)


def adjustment_report(components: Sequence[AdjustedComponent]) -> list[dict[str, object]]:
    """JSON-ready summary with one-based panel numbers."""

    def rounded(value: float, digits: int = 3) -> float | None:
        return None if not np.isfinite(value) else round(value, digits)

    report: list[dict[str, object]] = []
    for item in components:
        per_panel = item.panel_residuals()
        loops = [edge for edge in item.edges if not edge.in_tree]
        report.append(
            {
                "panels": [panel + 1 for panel in item.panels],
                "status": "unanchored",
                "reference_panel": item.reference + 1,
                "lens": {
                    "fitted": list(item.lens_terms),
                    "extended_tested": item.extended_tested,
                    "default_terms_p95_px": rounded(item.default_p95_px),
                    "focal_px": round(item.lens.focal_px, 1),
                    "k1": round(item.lens.k1, 4),
                    "k2": round(item.lens.k2, 4),
                    "cx": round(item.lens.cx, 1),
                    "cy": round(item.lens.cy, 1),
                },
                "matches": item.matches,
                "kept": item.kept,
                "residual_px": {
                    "tree_p50": rounded(item.tree_p50_px),
                    "tree_p95": rounded(item.tree_p95_px),
                    "p50": rounded(item.p50_px),
                    "p95": rounded(item.p95_px),
                },
                "loop_closure_px": {
                    "tree_p50_median": rounded(
                        float(np.median([edge.tree_p50_px for edge in loops]))
                        if loops
                        else float("nan")
                    ),
                    "p50_median": rounded(
                        float(np.median([edge.p50_px for edge in loops])) if loops else float("nan")
                    ),
                    "p95_max": rounded(
                        float(np.max([edge.p95_px for edge in loops])) if loops else float("nan")
                    ),
                },
                "rotations": {
                    str(panel + 1): [
                        round(float(value), 9)
                        for value in Rotation.from_matrix(item.poses[panel]).as_rotvec()
                    ]
                    for panel in item.panels
                },
                "panel_residual_px": {
                    str(panel + 1): [rounded(p50), rounded(p95)]
                    for panel, (p50, p95) in per_panel.items()
                },
                "edges": [
                    {
                        "panels": [edge.left + 1, edge.right + 1],
                        "tree": edge.in_tree,
                        "matches": edge.matches,
                        "kept": edge.kept,
                        "tree_p50_px": rounded(edge.tree_p50_px),
                        "tree_p95_px": rounded(edge.tree_p95_px),
                        "p50_px": rounded(edge.p50_px),
                        "p95_px": rounded(edge.p95_px),
                    }
                    for edge in item.edges
                ],
                "evaluations": item.evaluations,
                "seconds": round(item.seconds, 2),
            }
        )
    return report
