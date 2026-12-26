"""Joint tonal solve over every sky overlap (R5a).

The model is the one in the reorientation plan, Section 7.1
(docs/core_base_update.md#71-brightness-color-vignetting-and-gradients). For panel
``i`` in lens group ``L`` and channel ``c``, a source value ``I`` at normalized panel
coordinates ``(u, v)`` and normalized radius ``r`` from the principal point becomes

    I' = g[i, c] * I / V[L, c](r) + o[i, c] + G[i, c](u, v)

with ``V(r) = 1 + a1 r^2 + a2 r^4 + a3 r^6``. The solve has two stages. Star flux
ratios fix the gains first: a smooth night sky cannot separate a gain from an offset
and a plane, and where the samples also hold foreground or changing glow, a sky fit
would push the gains far from what the stars show. One robust least-squares problem
then fits offsets, relative gradients and the vignetting curves to paired overlap
samples (both panels read at the same sky point) with those gains held. Each
connected overlap component has a reference panel with its prior gain, offset 0 and
no gradient. Terms the data do not constrain keep their prior and are reported.

Each difference of two corrected samples is divided by the level of the two before it is
minimized. The scatter of the samples grows with that level, so a plain difference would
favor a smaller sky, hence a weaker vignetting correction, the more the noisier the
samples are (Q-075). Each channel has its own curve: one curve for all leaves a color
difference that the offsets then spread over whole panels.

With the vignetting correction switched off the falloff stays in the panels. A plane would
take it for a slope of the sky, reach far below zero at the outer edges and spoil the
mosaic. The gradients then come from a solve that fits the falloff as well, and only the
offsets are fitted to the samples as they are.

Values are solved in units of the median sample level of their channel ("sky units"); the returned
offsets and gradients are in the input units again. This module has no I/O and no
knowledge of panels or projections: the pipeline supplies the samples.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from time import perf_counter

import numpy as np
from numpy.typing import NDArray
from scipy import linalg, sparse

type FloatArray = NDArray[np.float64]
type IntArray = NDArray[np.int64]
type BoolArray = NDArray[np.bool_]

GRADIENT_TERMS = {0: 0, 1: 2, 2: 5}
VIGNETTING_TERMS = 3
# Vignetting needs the two sides of an overlap at different radii. Below this spread of
# r^2 differences (P95 - P5) the curve is reported as unconstrained without a fit.
_MIN_RADIAL_LEVERAGE = 0.3
# Posterior standard deviation limits at the panel corner: of V, and in sky units for the
# gradient. The five panels of pano16 reach 0.007 with a curve per channel; an uncertain
# curve still beats none, which leaves the full falloff to the offsets.
_MAX_VIGNETTING_STD = 0.02
# At 0.02 panaroma1 keeps its gradients and the held-out seam P95 falls from 10% to 5%.
# The renderers weight offsets and gradients by the open-sky estimate, so gradients
# fitted on the sky do not tint the foreground in the panel corners (Q-053).
_MAX_GRADIENT_STD = 0.02
_ROBUST_SCALE = 3.0  # soft-L1 transition, in noise standard deviations
_OUTLIER_FACTOR = 4.0
_OUTLIER_WEIGHT = 0.01
_MIN_NOISE = 1e-5
# Sky units; keeps the level under a difference defined where samples are near zero.
_LEVEL_FLOOR = 0.05
_MIN_STAR_SIGMA = 0.003  # log flux; aperture photometry rarely beats this
_OFFSET_SIGMA = 10.0  # sky units; only keeps an offset defined when samples cannot
_MAX_ITERATIONS = 100
# A physical vignetting curve stays within these bounds on the detector; beyond them a
# steep penalty applies, so a curve cannot absorb gains or the sky level.
_CURVE_RADII = np.linspace(0.0, 1.0, 11)
_CURVE_LOW, _CURVE_HIGH, _CURVE_SIGMA = 0.15, 1.05, 0.002
_GAUGE_SIGMA = 1e-4  # log gain; holds a component's mean fitted gain
_MIN_GAIN_STARS = 10  # star pairs a panel needs before its gain is fitted
_STAR_ITERATIONS = 15
_STAR_CURVE_SIGMA = 2.0  # log vignetting coefficients in the star gain fit
_MAX_OUTLIER_ROUNDS = 3


def gradient_basis(uv: FloatArray, order: int) -> FloatArray:
    """Gradient basis functions at normalized panel coordinates, shape (n, terms)."""
    u, v = np.asarray(uv, dtype=np.float64).T
    if order == 0:
        return np.zeros((u.size, 0))
    if order == 1:
        return np.stack((u, v), axis=1)
    if order == 2:
        return np.stack((u, v, u * u, u * v, v * v), axis=1)
    raise ValueError("The gradient order must be 0, 1 or 2.")


def vignetting(coefficients: FloatArray, radius: FloatArray) -> FloatArray:
    """The relative illumination ``V(r)``; 1 at the principal point."""
    r2 = np.square(np.asarray(radius, dtype=np.float64))
    a1, a2, a3 = np.asarray(coefficients, dtype=np.float64)
    return np.asarray(1 + r2 * (a1 + r2 * (a2 + r2 * a3)), dtype=np.float64)


def _powers(radius: FloatArray) -> FloatArray:
    r2 = np.square(radius)
    return np.stack((r2, r2 * r2, r2 * r2 * r2), axis=1)


def _renumbered(values: IntArray, renumber: Mapping[int, int]) -> IntArray:
    table = np.full(int(values.max(initial=-1)) + 1, -1, dtype=np.int64)
    for old, new in renumber.items():
        if old < table.size:
            table[old] = new
    result = table[values]
    if np.any(result < 0):
        raise ValueError("The renumbering misses a sampled panel.")
    return result


@dataclass(frozen=True, slots=True)
class TonalSamples:
    """Paired overlap samples; ``first`` and ``second`` are panel indices."""

    first: IntArray
    second: IntArray
    first_values: FloatArray  # (n, channels)
    second_values: FloatArray
    first_uv: FloatArray  # (n, 2), normalized to [-1, 1] over the detector
    second_uv: FloatArray
    first_radius: FloatArray  # (n,), normalized by the half diagonal
    second_radius: FloatArray
    held_out: BoolArray  # spatial role; held-out samples are never fitted
    weight: FloatArray | None = None

    def __len__(self) -> int:
        return int(np.asarray(self.first).size)

    def subset(self, mask: BoolArray, renumber: Mapping[int, int] | None = None) -> TonalSamples:
        first, second = self.first[mask], self.second[mask]
        if renumber is not None:
            first, second = _renumbered(first, renumber), _renumbered(second, renumber)
        return TonalSamples(
            first,
            second,
            self.first_values[mask],
            self.second_values[mask],
            self.first_uv[mask],
            self.second_uv[mask],
            self.first_radius[mask],
            self.second_radius[mask],
            self.held_out[mask],
            None if self.weight is None else self.weight[mask],
        )


@dataclass(frozen=True, slots=True)
class StarPairs:
    """Aperture fluxes of the same star in two panels, per channel."""

    first: IntArray
    second: IntArray
    channel: IntArray
    first_flux: FloatArray
    second_flux: FloatArray
    first_radius: FloatArray
    second_radius: FloatArray

    def __len__(self) -> int:
        return int(np.asarray(self.first).size)

    def subset(self, mask: BoolArray, renumber: Mapping[int, int] | None = None) -> StarPairs:
        first, second = self.first[mask], self.second[mask]
        if renumber is not None:
            first, second = _renumbered(first, renumber), _renumbered(second, renumber)
        return StarPairs(
            first,
            second,
            self.channel[mask],
            self.first_flux[mask],
            self.second_flux[mask],
            self.first_radius[mask],
            self.second_radius[mask],
        )


@dataclass(frozen=True, slots=True)
class TonalProblem:
    panels: int
    channels: int
    lens_groups: IntArray  # per panel; -1 has no vignetting term
    log_gain_prior: FloatArray | None = None  # per panel, e.g. from exposure metadata
    vignetting: bool = True
    gradient_order: int = 1
    reference: int | None = None  # preferred reference panel
    gain_sigma: float = 0.7  # log units
    vignetting_sigma: float = 0.5
    gradient_sigma: float = 0.1  # sky units at the panel edge
    min_pair_samples: int = 12
    # One gain change per panel for all channels, as from exposure or transparency;
    # star pairs may then come from one channel.
    achromatic_gain: bool = False

    def __post_init__(self) -> None:
        if self.panels < 1 or self.channels < 1:
            raise ValueError("A tonal problem needs panels and channels.")
        if np.asarray(self.lens_groups).shape != (self.panels,):
            raise ValueError("Give one lens group per panel.")
        prior = self.log_gain_prior
        if prior is not None and (
            np.asarray(prior).shape != (self.panels,) or not np.all(np.isfinite(prior))
        ):
            raise ValueError("Give one finite log-gain prior per panel.")
        if self.gradient_order not in GRADIENT_TERMS:
            raise ValueError("The gradient order must be 0, 1 or 2.")
        if self.reference is not None and not 0 <= self.reference < self.panels:
            raise ValueError("The reference panel is out of range.")


@dataclass(frozen=True, slots=True)
class PairFit:
    """One overlap: its sample counts, seam steps and robust residual."""

    first: int
    second: int
    training: int
    held_out: int
    before_step: FloatArray  # per channel, fraction of the local sky level
    after_step: FloatArray
    robust_residual: float  # median |difference| after the fit, in sky units
    down_weighted: bool = False


@dataclass(frozen=True, slots=True)
class TonalSolution:
    log_gain: FloatArray  # (panels, channels)
    offset: FloatArray  # (panels, channels), input units
    gradient: FloatArray  # (panels, channels, terms), input units at the panel edge
    gradient_order: int
    vignetting: FloatArray  # (groups, channels, 3)
    vignetting_constrained: BoolArray  # (groups,)
    gradient_constrained: BoolArray  # (panels,)
    component: IntArray  # (panels,), -1 when a panel has no fitted overlap
    references: tuple[int, ...]
    pairs: tuple[PairFit, ...]
    notes: tuple[str, ...]
    scale: float  # the sky unit in input units
    noise: float  # robust sample noise, fraction of the local level
    training_samples: int
    star_pairs: int
    seconds: float
    lens_groups: IntArray = field(default_factory=lambda: np.zeros(0, dtype=np.int64))

    def corrected(
        self, panel: int, values: FloatArray, uv: FloatArray, radius: FloatArray
    ) -> FloatArray:
        """Apply the fitted terms of one panel to source values, shape (n, channels)."""
        group = int(self.lens_groups[panel]) if self.lens_groups.size else -1
        curve = (
            np.stack([vignetting(item, radius) for item in self.vignetting[group]], axis=1)
            if group >= 0
            else np.ones(np.shape(values))
        )
        result = np.exp(self.log_gain[panel])[None, :] * values / curve
        result += self.offset[panel][None, :]
        basis = gradient_basis(uv, self.gradient_order)
        result += basis @ self.gradient[panel].T
        return np.asarray(result, dtype=np.float64)


class _Layout:
    """Columns of the full parameter vector and which of them are free."""

    def __init__(self, problem: TonalProblem, groups: int) -> None:
        n, c = problem.panels, problem.channels
        self.terms = GRADIENT_TERMS[problem.gradient_order]
        self.log_gain = np.arange(n * c).reshape(n, c)
        self.offset = n * c + np.arange(n * c).reshape(n, c)
        start = 2 * n * c
        self.gradient = start + np.arange(n * c * self.terms).reshape(n, c, self.terms)
        start += n * c * self.terms
        count = groups * c * VIGNETTING_TERMS
        self.vignetting = start + np.arange(count).reshape(groups, c, VIGNETTING_TERMS)
        self.size = start + count
        self.free = np.zeros(self.size, dtype=np.bool_)

    def index(self) -> tuple[IntArray, IntArray]:
        columns = np.flatnonzero(self.free)
        lookup = np.full(self.size, -1, dtype=np.int64)
        lookup[columns] = np.arange(columns.size)
        return columns, lookup


def _components(count: int, links: list[tuple[int, int]]) -> IntArray:
    parent = list(range(count))

    def root(item: int) -> int:
        while parent[item] != item:
            parent[item] = parent[parent[item]]
            item = parent[item]
        return item

    for a, b in links:
        parent[root(a)] = root(b)
    linked = {a for pair in links for a in pair}
    roots: dict[int, int] = {}
    component = np.full(count, -1, dtype=np.int64)
    for item in range(count):
        if item in linked:
            component[item] = roots.setdefault(root(item), len(roots))
    return component


class _Model:
    """Residuals and their sparse Jacobian over the free parameters."""

    def __init__(
        self,
        problem: TonalProblem,
        layout: _Layout,
        groups: IntArray,
        samples: TonalSamples,
        rows: IntArray,
        prior: FloatArray,
    ) -> None:
        self.problem, self.layout, self.groups = problem, layout, groups
        self.channels = problem.channels
        self.first = samples.first[rows]
        self.second = samples.second[rows]
        self.values = (samples.first_values[rows], samples.second_values[rows])
        self.basis = (
            gradient_basis(samples.first_uv[rows], problem.gradient_order),
            gradient_basis(samples.second_uv[rows], problem.gradient_order),
        )
        self.powers = (_powers(samples.first_radius[rows]), _powers(samples.second_radius[rows]))
        weight = np.ones(rows.size) if samples.weight is None else samples.weight[rows]
        self.base_weight = np.sqrt(np.maximum(weight, 0.0))
        self.pair_weight = np.ones(rows.size)
        self.noise = 0.01
        self.prior = prior
        self.columns, self.lookup = layout.index()

    # -- parameter vector -------------------------------------------------------------

    def full(self, free: FloatArray, base: FloatArray) -> FloatArray:
        vector = base.copy()
        vector[self.columns] = free
        return vector

    def _side(
        self, vector: FloatArray, side: int
    ) -> tuple[IntArray, FloatArray, FloatArray, IntArray]:
        panels = self.first if side == 0 else self.second
        group = self.groups[panels]
        coefficients = vector[self.layout.vignetting] if self.layout.vignetting.size else None
        curve = np.ones((panels.size, self.channels))
        if coefficients is not None:
            has = group >= 0
            curve[has] = 1 + np.einsum(
                "nt,nct->nc", self.powers[side][has], coefficients[group[has]]
            )
        return panels, np.maximum(curve, 0.05), np.exp(vector[self.layout.log_gain][panels]), group

    def corrected(self, vector: FloatArray, side: int) -> FloatArray:
        panels, curve, gain, _ = self._side(vector, side)
        return self._shifted(vector, side, panels, gain * self.values[side] / curve)

    def _shifted(
        self, vector: FloatArray, side: int, panels: IntArray, scaled: FloatArray
    ) -> FloatArray:
        result = scaled + vector[self.layout.offset][panels]
        if self.layout.terms:
            gradient = vector[self.layout.gradient][panels]  # (n, c, t)
            result += np.einsum("nct,nt->nc", gradient, self.basis[side])
        return np.asarray(result, dtype=np.float64)

    def _difference(self, vector: FloatArray) -> tuple[FloatArray, FloatArray]:
        """The corrected difference and the level it is measured against.

        The level uses the scaled samples without offsets and gradients: their noise
        follows the recorded light, and a common offset must not lower the residual.
        """
        shifted, squares = [], []
        for side in (0, 1):
            panels, curve, gain, _ = self._side(vector, side)
            scaled = gain * self.values[side] / curve
            shifted.append(self._shifted(vector, side, panels, scaled))
            squares.append(np.square(scaled))
        level = np.sqrt((squares[0] + squares[1]) / 2 + _LEVEL_FLOOR**2)
        return shifted[0] - shifted[1], level

    def relative(self, vector: FloatArray) -> FloatArray:
        """The corrected difference as a fraction of the local level."""
        difference, level = self._difference(vector)
        return np.asarray(difference / level, dtype=np.float64)

    def residuals(self, free: FloatArray, base: FloatArray) -> FloatArray:
        vector = self.full(free, base)
        scale = (self.base_weight * self.pair_weight / self.noise)[:, None]
        data = (self.relative(vector) * scale).ravel()
        parts = [data]
        parts.append(self._prior_residuals(vector))
        parts.append(self._curve_penalty(vector)[0])
        return np.concatenate(parts)

    def _prior_sigmas(self) -> FloatArray:
        layout, problem = self.layout, self.problem
        sigma = np.full(layout.size, np.inf)
        sigma[layout.log_gain.ravel()] = problem.gain_sigma
        sigma[layout.offset.ravel()] = _OFFSET_SIGMA
        sigma[layout.gradient.ravel()] = problem.gradient_sigma
        sigma[layout.vignetting.ravel()] = problem.vignetting_sigma
        return sigma[self.columns]

    def _curve_penalty(self, vector: FloatArray) -> tuple[FloatArray, FloatArray]:
        """Hinge residuals that keep each free vignetting curve physical, and d/da.

        One row of curves per lens group and channel, in the layout's order.
        """
        groups = self.layout.vignetting.shape[0]
        if not groups:
            return np.zeros(0), np.zeros((0, 0, VIGNETTING_TERMS))
        powers = _powers(_CURVE_RADII)  # (radii, 3)
        curves = 1 + vector[self.layout.vignetting].reshape(-1, VIGNETTING_TERMS) @ powers.T
        low = np.maximum(_CURVE_LOW - curves, 0.0)
        high = np.maximum(curves - _CURVE_HIGH, 0.0)
        residual = np.concatenate((low, high), axis=1) / _CURVE_SIGMA
        sign = np.concatenate(
            (-(low > 0).astype(np.float64), (high > 0).astype(np.float64)), axis=1
        )
        derivative = sign[:, :, None] * np.tile(powers, (2, 1))[None] / _CURVE_SIGMA
        return residual.ravel(), derivative

    def _prior_residuals(self, vector: FloatArray) -> FloatArray:
        return (vector[self.columns] - self.prior[self.columns]) / self._prior_sigmas()

    def jacobian(self, free: FloatArray, base: FloatArray) -> sparse.csr_matrix:
        vector = self.full(free, base)
        layout, channels = self.layout, self.channels
        count = self.first.size
        weight = self.base_weight * self.pair_weight / self.noise
        rows_list, cols_list, vals_list = [], [], []
        sample_rows = np.arange(count)[:, None] * channels + np.arange(channels)[None, :]
        coefficients = vector[layout.vignetting] if layout.vignetting.size else None
        difference, level = self._difference(vector)
        for side, sign in ((0, 1.0), (1, -1.0)):
            panels, curve, gain, group = self._side(vector, side)
            scaled = sign * weight[:, None] / level
            term = gain * self.values[side] / curve  # d/d log-gain
            # A change of the scaled sample also changes the level it is divided by.
            follow = scaled - weight[:, None] * difference * term / (2 * level**3)
            entries = [
                (layout.log_gain[panels], term * follow),
                (layout.offset[panels], scaled),
            ]
            for t in range(layout.terms):
                entries.append(
                    (layout.gradient[panels, :, t], self.basis[side][:, t : t + 1] * scaled)
                )
            if coefficients is not None:
                has = group >= 0
                for m in range(VIGNETTING_TERMS):
                    columns = np.full((count, channels), -1, dtype=np.int64)
                    columns[has] = layout.vignetting[group[has], :, m]
                    derivative = -term / curve * self.powers[side][:, m : m + 1]
                    entries.append((columns, derivative * follow))
            for columns, values in entries:
                free_columns = np.where(columns >= 0, self.lookup[np.maximum(columns, 0)], -1)
                keep = free_columns >= 0
                rows_list.append(sample_rows[keep])
                cols_list.append(free_columns[keep])
                vals_list.append(np.broadcast_to(values, (count, channels))[keep])
        offset = count * channels
        prior_count = self.columns.size
        rows_list.append(offset + np.arange(prior_count))
        cols_list.append(np.arange(prior_count))
        vals_list.append(1 / self._prior_sigmas())
        offset += prior_count
        penalty, derivative = self._curve_penalty(vector)
        per_group = derivative.shape[1] if derivative.size else 0
        curves = layout.vignetting.reshape(-1, VIGNETTING_TERMS)
        for number in range(derivative.shape[0]):
            for m in range(VIGNETTING_TERMS):
                column = int(self.lookup[curves[number, m]])
                if column < 0:
                    continue
                rows_list.append(offset + number * per_group + np.arange(per_group))
                cols_list.append(np.full(per_group, column))
                vals_list.append(derivative[number, :, m])
        shape = (offset + penalty.size, self.columns.size)
        return sparse.csr_matrix(
            (np.concatenate(vals_list), (np.concatenate(rows_list), np.concatenate(cols_list))),
            shape=shape,
        )


def _seam_step(first: FloatArray, second: FloatArray, scale: float) -> FloatArray:
    if not first.shape[0]:
        return np.full(first.shape[1], np.nan)
    level = np.median((first + second) / 2, axis=0)
    level = np.where(level > 0, level, scale)
    return np.asarray(np.abs(np.median(first - second, axis=0)) / level, dtype=np.float64)


def solve_tonal(
    problem: TonalProblem, samples: TonalSamples, stars: StarPairs | None = None
) -> TonalSolution:
    """Fit gains, offsets, gradients and vignetting jointly over all overlaps."""
    started = perf_counter()
    n, channels = problem.panels, problem.channels
    first, second = np.asarray(samples.first), np.asarray(samples.second)
    if first.size and (min(first.min(), second.min()) < 0 or max(first.max(), second.max()) >= n):
        raise ValueError("A tonal sample refers to a missing panel.")
    if samples.first_values.shape != (first.size, channels):
        raise ValueError("Give one value per sample and channel.")
    notes: list[str] = []
    finite = np.all(np.isfinite(samples.first_values), axis=1) & np.all(
        np.isfinite(samples.second_values), axis=1
    )
    finite &= first != second
    training = finite & ~samples.held_out
    held = finite & samples.held_out
    level = (
        np.median(
            np.abs(
                np.concatenate((samples.first_values[training], samples.second_values[training]))
            )
        )
        if np.any(training)
        else 0.0
    )
    scale = float(level) if np.isfinite(level) and level > 0 else 1.0

    # The channels of one sky differ in level; each is solved in its own sky unit.
    units = np.full(channels, scale)
    if np.any(training):
        both = np.concatenate((samples.first_values[training], samples.second_values[training]))
        medians = np.median(np.abs(both), axis=0)
        units = np.where(np.isfinite(medians) & (medians > 0), medians, scale)

    pair_ids = np.minimum(first, second) * n + np.maximum(first, second)
    unique, counts = np.unique(pair_ids[training], return_counts=True)
    links = [
        (int(key // n), int(key % n))
        for key, count in zip(unique, counts, strict=True)
        if count >= problem.min_pair_samples
    ]
    component = _components(n, links)
    linked_pairs = {
        key for key, count in zip(unique, counts, strict=True) if count >= problem.min_pair_samples
    }
    degree = np.zeros(n, dtype=np.int64)
    for a, b in links:
        degree[a] += 1
        degree[b] += 1
    references: list[int] = []
    for number in range(int(component.max(initial=-1)) + 1):
        members = np.flatnonzero(component == number)
        if problem.reference is not None and problem.reference in members:
            references.append(problem.reference)
        else:
            references.append(int(members[np.argmax(degree[members])]))
    for panel in map(int, np.flatnonzero(component < 0)):
        notes.append(f"Panel {panel + 1} has no fitted overlap and keeps its exposure gain.")

    raw_groups = np.asarray(problem.lens_groups, dtype=np.int64)
    group_count = int(raw_groups.max(initial=-1)) + 1
    groups = raw_groups if problem.vignetting else np.full(n, -1, dtype=np.int64)
    layout = _Layout(problem, group_count)
    beside_curve: TonalSolution | None = None
    if not problem.vignetting and layout.terms and group_count:
        full = solve_tonal(replace(problem, vignetting=True), samples, stars)
        if full.vignetting_constrained.any():
            beside_curve = full

    prior_log = (
        np.zeros(n) if problem.log_gain_prior is None else np.asarray(problem.log_gain_prior)
    )
    prior = np.zeros(layout.size)
    for panel in map(int, range(n)):
        reference = references[component[panel]] if component[panel] >= 0 else None
        relative = prior_log[panel] - (prior_log[reference] if reference is not None else 0.0)
        prior[layout.log_gain[panel]] = 0.0 if panel == reference else relative
    if beside_curve is not None:
        prior[layout.gradient] = beside_curve.gradient / units[:, None]

    in_component = component >= 0
    use = training & np.isin(pair_ids, list(linked_pairs))
    rows = np.flatnonzero(use)
    star_rows = np.zeros(0, dtype=np.int64)
    if stars is not None and len(stars):
        valid = (
            (stars.first_flux > 0)
            & (stars.second_flux > 0)
            & np.isfinite(stars.first_flux)
            & np.isfinite(stars.second_flux)
        )
        same = component[stars.first] == component[stars.second]
        star_rows = np.flatnonzero(valid & same & in_component[stars.first])

    # Gains come from the star flux pairs alone and stay fixed in the sky solve; a panel
    # with too few pairs keeps its prior.
    star_count = np.zeros(n, dtype=np.int64)
    if stars is not None and star_rows.size:
        np.add.at(star_count, stars.first[star_rows], 1)
        np.add.at(star_count, stars.second[star_rows], 1)
    measured = in_component & (star_count >= _MIN_GAIN_STARS)
    if stars is not None and measured.any():
        gains = prior[layout.log_gain]
        _star_gains(problem, stars, star_rows, measured, component, references, groups, gains)
        prior[layout.log_gain] = gains
    unmeasured = [
        panel + 1
        for panel in map(int, np.flatnonzero(in_component & ~measured))
        if panel not in references
    ]
    # Free parameters: offsets and gradients of a linked, non-reference panel;
    # vignetting by group.
    gradient_free = np.zeros(n, dtype=np.bool_)
    for panel in map(int, np.flatnonzero(in_component)):
        if panel in references:
            continue
        layout.free[layout.offset[panel]] = True
        if layout.terms and beside_curve is None:
            layout.free[layout.gradient[panel].ravel()] = True
            gradient_free[panel] = True
    if unmeasured:
        notes.append(
            f"{len(unmeasured)} panel gains keep their exposure prior: too few star flux pairs."
        )
    vignetting_constrained = np.zeros(group_count, dtype=np.bool_)
    if problem.vignetting:
        for group in range(group_count):
            members = in_component & (groups == group)
            if not members.any():
                continue
            leverage = _radial_leverage(samples, rows, groups, group)
            if leverage < _MIN_RADIAL_LEVERAGE:
                notes.append(
                    f"Vignetting of lens group {group + 1} is unconstrained: the overlaps "
                    f"lie at similar radii in both panels (leverage {leverage:.3f})."
                )
                continue
            layout.free[layout.vignetting[group].ravel()] = True
            vignetting_constrained[group] = True

    pair_down = np.zeros(0, dtype=np.int64)
    vector = prior.copy()
    noise = 0.01
    if layout.free.any() and rows.size:
        normalized = TonalSamples(
            samples.first,
            samples.second,
            samples.first_values / units,
            samples.second_values / units,
            samples.first_uv,
            samples.second_uv,
            samples.first_radius,
            samples.second_radius,
            samples.held_out,
            samples.weight,
        )
        normalized_prior = prior.copy()

        def run(model: _Model, start: FloatArray) -> FloatArray:
            return model.full(_robust_solve(model, start), start)

        def build() -> _Model:
            return _Model(
                problem,
                layout,
                groups,
                normalized,
                rows,
                normalized_prior,
            )

        model = build()
        vector = run(model, normalized_prior)
        noise = _noise(model, vector)
        model.noise = noise
        vector = run(model, vector)
        noise = _noise(model, vector)

        # Overlaps whose residual stays far above the others are down-weighted and
        # reported, one at a time: a corrupted overlap shifts its panels, so their
        # other overlaps only look bad until it is down-weighted.
        sample_pairs = pair_ids[rows]
        keys = np.unique(sample_pairs)
        down: list[int] = []
        for _ in range(_MAX_OUTLIER_ROUNDS if keys.size > 2 else 0):
            difference = np.abs(model.relative(vector)).mean(1)
            medians = np.array([np.median(difference[sample_pairs == key]) for key in keys])
            kept = ~np.isin(keys, down)
            typical = float(np.median(medians[kept]))
            limit = max(_OUTLIER_FACTOR * typical, 5 * noise)
            # Worst first; an overlap that shares a panel with one just flagged waits for
            # the refit, since the corrupted overlap may only have pulled that panel.
            flagged: list[int] = []
            touched: set[int] = set()
            for position in np.argsort(-medians):
                if not kept[position] or medians[position] <= limit:
                    continue
                key = int(keys[position])
                a, b = key // n, key % n
                if a in touched or b in touched:
                    continue
                flagged.append(key)
                touched.update((a, b))
            if not flagged or len(down) + len(flagged) > max(1, keys.size // 4):
                break
            down.extend(flagged)
            model.pair_weight = np.where(np.isin(sample_pairs, down), _OUTLIER_WEIGHT, 1.0)
            vector = run(model, vector)
        pair_down = np.asarray(down, dtype=np.int64)

        # Terms the data cannot pin down fall back to their prior.
        refit = False
        covariance = _covariance(model, vector)
        if covariance is not None:
            for group in map(int, np.flatnonzero(vignetting_constrained)):
                std = 0.0  # of the corner value, the least certain channel
                for c in range(channels):
                    columns = model.lookup[layout.vignetting[group, c]]
                    variance = float(covariance[np.ix_(columns, columns)].sum())
                    std = max(std, float(np.sqrt(max(variance, 0.0))))
                if std > _MAX_VIGNETTING_STD:
                    notes.append(
                        f"Vignetting of lens group {group + 1} is unconstrained "
                        f"(corner uncertainty {100 * std:.2g}%)."
                    )
                    vignetting_constrained[group] = False
                    layout.free[layout.vignetting[group].ravel()] = False
                    vector[layout.vignetting[group]] = 0.0
                    refit = True
            if layout.terms:
                corners = gradient_basis(
                    np.array([[-1, -1], [-1, 1], [1, -1], [1, 1.0]]), problem.gradient_order
                )
                for panel in map(int, np.flatnonzero(gradient_free)):
                    largest = 0.0
                    for c in range(channels):
                        columns = model.lookup[layout.gradient[panel, c]]
                        block = covariance[np.ix_(columns, columns)]
                        spread = np.einsum("kt,ts,ks->k", corners, block, corners)
                        largest = max(largest, float(np.sqrt(max(float(spread.max()), 0.0))))
                    if largest > _MAX_GRADIENT_STD:
                        notes.append(
                            f"The gradient of panel {panel + 1} is unconstrained "
                            f"(corner uncertainty {100 * largest:.2g}% of the sky level)."
                        )
                        gradient_free[panel] = False
                        layout.free[layout.gradient[panel].ravel()] = False
                        vector[layout.gradient[panel].ravel()] = 0.0
                        refit = True
        if refit and layout.free.any():
            weights = model.pair_weight
            model = build()
            model.noise, model.pair_weight = noise, weights
            vector = run(model, vector)
        vector[layout.offset] *= units
        vector[layout.gradient] *= units[:, None]
    gradient = vector[layout.gradient] if layout.terms else np.zeros((n, channels, 0))
    solution = TonalSolution(
        log_gain=vector[layout.log_gain].copy(),
        offset=vector[layout.offset].copy(),
        gradient=np.asarray(gradient, dtype=np.float64).copy(),
        gradient_order=problem.gradient_order,
        vignetting=(
            vector[layout.vignetting].copy()
            if group_count
            else np.zeros((0, channels, VIGNETTING_TERMS))
        ),
        vignetting_constrained=vignetting_constrained,
        gradient_constrained=(
            gradient_free if beside_curve is None else beside_curve.gradient_constrained
        ),
        component=component,
        references=tuple(references),
        pairs=(),
        notes=tuple(notes),
        scale=scale,
        noise=noise,
        training_samples=int(rows.size),
        star_pairs=int(star_rows.size),
        seconds=0.0,
        lens_groups=groups,
    )
    pairs = _pair_fits(solution, samples, pair_ids, training, held, set(pair_down.tolist()), n)
    return replace(solution, pairs=pairs, seconds=perf_counter() - started)


def _star_gains(
    problem: TonalProblem,
    stars: StarPairs,
    rows: IntArray,
    measured: BoolArray,
    component: IntArray,
    references: list[int],
    groups: IntArray,
    log_gain: FloatArray,
) -> None:
    """Fit the log gains of measured panels in place from star flux ratios.

    A pair says ``l_a - l_b + log(f_a / f_b) - log V(r_a) + log V(r_b) = 0``; log V is a
    nuisance polynomial in r^2 per lens group. A measured reference keeps its gain;
    otherwise the mean of the fitted gains of its component stays at the prior mean.
    Soft-L1 reweighting at a robust scatter estimate absorbs mismatched stars.
    """
    n, channels = log_gain.shape
    achromatic = problem.achromatic_gain
    per_panel = 1 if achromatic else channels
    index = np.full((n, per_panel), -1, dtype=np.int64)
    fitted = measured.copy()
    fitted[[r for r in references if measured[r]]] = False
    index[fitted] = np.arange(int(fitted.sum()) * per_panel).reshape(-1, per_panel)
    unknowns = int(fitted.sum()) * per_panel
    curve_groups = int(groups.max(initial=-1)) + 1 if problem.vignetting else 0
    columns = unknowns + curve_groups * VIGNETTING_TERMS

    first, second = stars.first[rows], stars.second[rows]
    channel = stars.channel[rows]
    slot = np.zeros_like(channel) if achromatic else channel
    target = (
        log_gain[second, channel]
        - log_gain[first, channel]
        - np.log(stars.first_flux[rows])
        + np.log(stars.second_flux[rows])
    )
    matrix = np.zeros((rows.size, columns))
    line = np.arange(rows.size)
    for panels, sign in ((first, 1.0), (second, -1.0)):
        column = index[panels, slot]
        has = column >= 0
        matrix[line[has], column[has]] += sign
        # A fitted panel's slot replaces its prior; an achromatic slot is channel 0.
        target[has] += sign * log_gain[panels[has], slot[has]]
    if curve_groups:
        for panels, radius, sign in (
            (first, stars.first_radius[rows], -1.0),
            (second, stars.second_radius[rows], 1.0),
        ):
            group = groups[panels]
            has = group >= 0
            for m in range(VIGNETTING_TERMS):
                np.add.at(
                    matrix,
                    (line[has], unknowns + group[has] * VIGNETTING_TERMS + m),
                    sign * radius[has] ** (2 * m + 2),
                )
    # matrix @ x = target with x = fitted log gains, then log V coefficients.
    extra = [np.eye(columns)[:unknowns] / problem.gain_sigma]
    extra_target = [
        np.concatenate([log_gain[p, :per_panel] for p in np.flatnonzero(fitted)])
        / problem.gain_sigma
        if unknowns
        else np.zeros(0)
    ]
    extra.append(np.eye(columns)[unknowns:] / _STAR_CURVE_SIGMA)
    extra_target.append(np.zeros(columns - unknowns))
    for number, reference in enumerate(references):
        members = np.flatnonzero(fitted & (component == number))
        if measured[reference] or not members.size:
            continue
        for c in range(per_panel):
            row = np.zeros(columns)
            row[index[members, c]] = 1 / members.size / _GAUGE_SIGMA
            extra.append(row[None])
            extra_target.append(np.array([log_gain[members, c].mean() / _GAUGE_SIGMA]))
    prior_rows, prior_target = np.vstack(extra), np.concatenate(extra_target)

    weight = np.ones(rows.size)
    sigma = 1.0
    solution = np.zeros(columns)
    for _ in range(_STAR_ITERATIONS):
        scaled = weight / sigma
        system = np.vstack((matrix * scaled[:, None], prior_rows))
        solution = np.linalg.lstsq(
            system, np.concatenate((target * scaled, prior_target)), rcond=None
        )[0]
        residual = matrix @ solution - target
        sigma = max(1.4826 * float(np.median(np.abs(residual))), _MIN_STAR_SIGMA)
        scaled_residual = residual / (_ROBUST_SCALE * sigma)
        weight = 1 / np.sqrt(np.sqrt(1 + scaled_residual * scaled_residual))
    for panel in map(int, np.flatnonzero(fitted)):
        values = solution[index[panel]]
        if achromatic:
            log_gain[panel] += values[0] - log_gain[panel, 0]
        else:
            log_gain[panel] = values


def _radial_leverage(samples: TonalSamples, rows: IntArray, groups: IntArray, group: int) -> float:
    first, second = samples.first[rows], samples.second[rows]
    r1 = np.square(samples.first_radius[rows])
    r2 = np.square(samples.second_radius[rows])
    in_first, in_second = groups[first] == group, groups[second] == group
    spread = np.concatenate(
        (
            (r1 - r2)[in_first & in_second],
            r1[in_first & ~in_second],
            r2[in_second & ~in_first],
        )
    )
    if spread.size < 10:
        return 0.0
    low, high = np.percentile(spread, [5, 95])
    return float(high - low)


def _noise(model: _Model, vector: FloatArray) -> float:
    difference = model.relative(vector).ravel()
    mad = np.median(np.abs(difference - np.median(difference)))
    # The difference of two samples carries the noise of both.
    return max(float(1.4826 * mad / np.sqrt(2)), _MIN_NOISE)


def _robust_solve(model: _Model, start: FloatArray) -> FloatArray:
    """Damped Gauss-Newton with soft-L1 reweighting over the free parameters.

    The normal equations have one row and column per free parameter (a few hundred),
    so each iteration costs little more than evaluating the residuals.
    """
    x = start[model.columns].copy()
    rows = model.first.size * model.channels

    def weights(residual: FloatArray) -> FloatArray:
        weight = np.ones(residual.size)
        scaled = residual[:rows] / _ROBUST_SCALE
        weight[:rows] = 1 / np.sqrt(1 + scaled * scaled)
        return weight

    def cost(residual: FloatArray) -> float:
        scaled = residual[:rows] / _ROBUST_SCALE
        robust = 2 * _ROBUST_SCALE**2 * float(np.sum(np.sqrt(1 + scaled * scaled) - 1))
        return robust + float(np.sum(np.square(residual[rows:])))

    residual = model.residuals(x, start)
    current = cost(residual)
    damping = 1e-3
    for _ in range(_MAX_ITERATIONS):
        matrix = model.jacobian(x, start)
        weight = weights(residual)
        weighted = sparse.diags(weight) @ matrix
        normal = (matrix.T @ weighted).toarray()
        gradient = weighted.T @ residual
        diagonal = np.maximum(np.diag(normal), 1e-12)
        improved = False
        while damping < 1e12:
            try:
                # The damped normal matrix is symmetric positive definite; a Cholesky
                # solve is also far faster here than np.linalg.solve (OpenBLAS threads).
                factor = linalg.cho_factor(normal + damping * np.diag(diagonal), check_finite=False)
                step = linalg.cho_solve(factor, -gradient, check_finite=False)
            except (np.linalg.LinAlgError, linalg.LinAlgError):
                damping *= 10
                continue
            trial = x + step
            trial_residual = model.residuals(trial, start)
            trial_cost = cost(trial_residual)
            if np.isfinite(trial_cost) and trial_cost <= current:
                improved = True
                change = current - trial_cost
                x, residual, current = trial, trial_residual, trial_cost
                damping = max(damping / 3, 1e-9)
                break
            damping *= 5
        if not improved or change <= 1e-10 * max(current, 1.0) or np.max(np.abs(step)) < 1e-10:
            break
    return x


def _covariance(model: _Model, vector: FloatArray) -> FloatArray | None:
    matrix = model.jacobian(vector[model.columns], vector)
    normal = (matrix.T @ matrix).toarray()
    try:
        return np.asarray(np.linalg.pinv(normal, hermitian=True), dtype=np.float64)
    except np.linalg.LinAlgError:
        return None


def _oriented(
    samples: TonalSamples, rows: IntArray, flip: BoolArray
) -> tuple[FloatArray, FloatArray, FloatArray, FloatArray, FloatArray, FloatArray]:
    """Values, coordinates and radii of both sides, with the lower panel number first."""
    column, row = flip[:, None], flip
    first_values, second_values = samples.first_values[rows], samples.second_values[rows]
    first_uv, second_uv = samples.first_uv[rows], samples.second_uv[rows]
    first_radius, second_radius = samples.first_radius[rows], samples.second_radius[rows]
    return (
        np.where(column, second_values, first_values),
        np.where(column, second_uv, first_uv),
        np.where(row, second_radius, first_radius),
        np.where(column, first_values, second_values),
        np.where(column, first_uv, second_uv),
        np.where(row, first_radius, second_radius),
    )


def _pair_fits(
    solution: TonalSolution,
    samples: TonalSamples,
    pair_ids: IntArray,
    training: BoolArray,
    held: BoolArray,
    down: set[int],
    n: int,
) -> tuple[PairFit, ...]:
    result = []
    for key in np.unique(pair_ids[training | held]):
        a, b = int(key // n), int(key % n)
        in_pair = pair_ids == key
        train_rows = np.flatnonzero(in_pair & training)
        held_rows = np.flatnonzero(in_pair & held)
        measure = held_rows if held_rows.size else train_rows
        va, ua, ra, vb, ub, rb = _oriented(samples, measure, samples.first[measure] != a)
        fitted_a = solution.corrected(a, va, ua, ra)
        fitted_b = solution.corrected(b, vb, ub, rb)
        before = _seam_step(va, vb, solution.scale)
        after = _seam_step(fitted_a, fitted_b, solution.scale)
        residual = (
            float(np.median(np.abs(fitted_a - fitted_b))) / solution.scale if measure.size else 0.0
        )
        result.append(
            PairFit(
                a,
                b,
                int(train_rows.size),
                int(held_rows.size),
                before,
                after,
                residual,
                int(key) in down,
            )
        )
    return tuple(result)
