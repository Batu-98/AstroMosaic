"""Ground layer tone: per-channel panel gains fitted on ground overlaps (Sky + Ground S5).

The ground layer keeps the sky's gains and lens vignetting and drops the additive sky
terms (Section 8.5 of the Sky + Ground design). What is left between ground panels is a
per-channel brightness ratio, measured here on matched pixels of each overlap and solved
as one log gain per panel and channel. The panels that share a frame with the sky
(anchors) keep their mean log gain at zero in each linked group, so the level of the
ground against the sky, which *Ground exposure* sets, does not move.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

FloatArray = NDArray[np.float64]

MIN_PAIR_PIXELS = 400  # matched pixels per half below which an overlap is not fitted
_PRIOR_WEIGHT = 0.01  # pull toward the shared sky gain, against unit-weight pair rows
_HUBER = 0.03  # log units; pair residuals beyond this are down-weighted
_ITERATIONS = 8
_FLOOR = 1e-6  # linear level below which a pixel carries no ratio


@dataclass(frozen=True, slots=True)
class GroundPair:
    """One ground overlap: matched pixels of two panels split into fit and test halves."""

    first: int
    second: int
    fit_first: FloatArray  # (pixels, channels)
    fit_second: FloatArray
    test_first: FloatArray
    test_second: FloatArray

    @property
    def log_ratio(self) -> FloatArray:
        """Median per-channel log(first / second) over the fit half."""
        return _log_ratio(self.fit_first, self.fit_second)


@dataclass(frozen=True, slots=True)
class GroundPairStep:
    first: int
    second: int
    pixels: int  # fit half
    before: tuple[float, ...]  # held-out seam step per channel, fraction of the local level
    after: tuple[float, ...]


@dataclass(frozen=True, slots=True)
class GroundTone:
    """Per-panel, per-channel gain factors on top of the shared sky gains."""

    gains: FloatArray  # (panels, channels), linear factors
    steps: tuple[GroundPairStep, ...]
    notes: tuple[str, ...] = ()

    @property
    def worst_before(self) -> float:
        return max((max(s.before) for s in self.steps), default=float("nan"))

    @property
    def worst_after(self) -> float:
        return max((max(s.after) for s in self.steps), default=float("nan"))


def _usable(first: FloatArray, second: FloatArray) -> int:
    """Pixels that carry a ratio in every channel."""
    if not first.shape[0]:
        return 0
    ok = (first > _FLOOR) & (second > _FLOOR) & np.isfinite(first) & np.isfinite(second)
    return int(ok.sum(axis=0).min())


def _log_ratio(first: FloatArray, second: FloatArray) -> FloatArray:
    result = np.zeros(first.shape[1])
    for channel in range(first.shape[1]):
        a, b = first[:, channel], second[:, channel]
        ok = (a > _FLOOR) & (b > _FLOOR) & np.isfinite(a) & np.isfinite(b)
        result[channel] = float(np.median(np.log(a[ok] / b[ok]))) if np.any(ok) else 0.0
    return result


def seam_step(first: FloatArray, second: FloatArray) -> tuple[float, ...]:
    """Per-channel |median(first - second)| over the median local level."""
    if not first.shape[0]:
        return tuple(float("nan") for _ in range(first.shape[1]))
    level = np.median((first + second) / 2, axis=0)
    step = np.abs(np.median(first - second, axis=0))
    return tuple(float(s / v) if v > 0 else float("nan") for s, v in zip(step, level, strict=True))


def _components(count: int, links: Sequence[tuple[int, int]]) -> list[int]:
    parent = list(range(count))

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for a, b in links:
        parent[root(a)] = root(b)
    return [root(i) for i in range(count)]


def solve_ground_tone(
    panels: int, channels: int, pairs: Sequence[GroundPair], anchors: Sequence[bool]
) -> GroundTone:
    """Fit one log gain per panel and channel so that the overlaps agree.

    Each fitted pair asks ``l[a] - l[b]`` to equal minus its median log ratio, weighted by the
    square root of its pixel count and down-weighted when it disagrees with the others
    (a Huber loss over iteratively reweighted least squares). A weak prior holds every
    gain near the shared sky gain; within each linked group the anchors' mean log gain
    is held at zero, or all panels' mean when the group has no anchor.
    """
    if len(anchors) != panels:
        raise ValueError("Give one anchor flag per ground panel.")
    if panels == 0:
        return GroundTone(np.empty((0, channels)), ())
    used = [
        p
        for p in pairs
        if min(_usable(p.fit_first, p.fit_second), _usable(p.test_first, p.test_second))
        >= MIN_PAIR_PIXELS
    ]
    notes: list[str] = []
    component = _components(panels, [(p.first, p.second) for p in used])
    linked = {p.first for p in used} | {p.second for p in used}
    for panel in range(panels):
        if panel not in linked:
            notes.append(f"Ground panel {panel + 1} has no fitted overlap and keeps the sky gain.")
    # Corrected panels agree when g[a] * a == g[b] * b, so l[a] - l[b] = -log(a / b).
    targets = -np.array([p.log_ratio for p in used]).reshape(len(used), channels)
    base = np.sqrt(np.array([p.fit_first.shape[0] for p in used], dtype=np.float64))
    base = base / base.max() if base.size else base
    log_gain = np.zeros((panels, channels))
    for channel in range(channels):
        weights = np.ones(len(used))
        solution = np.zeros(panels)
        for _ in range(_ITERATIONS):
            rows: list[FloatArray] = []
            rhs: list[float] = []
            for index, pair in enumerate(used):
                row = np.zeros(panels)
                row[pair.first], row[pair.second] = 1.0, -1.0
                w = base[index] * weights[index]
                rows.append(row * w)
                rhs.append(float(targets[index, channel]) * w)
            for panel in range(panels):
                row = np.zeros(panels)
                row[panel] = _PRIOR_WEIGHT
                rows.append(row)
                rhs.append(0.0)
            for root in sorted(set(component)):
                members = [i for i in range(panels) if component[i] == root]
                held = [i for i in members if anchors[i]] or members
                row = np.zeros(panels)
                row[held] = 1.0e3 / len(held)
                rows.append(row)
                rhs.append(0.0)
            solution = np.linalg.lstsq(np.array(rows), np.array(rhs), rcond=None)[0]
            if not used:
                break
            residual = np.abs(
                targets[:, channel]
                - np.array([solution[p.first] - solution[p.second] for p in used])
            )
            # Row factors are the square roots of the Huber weights (lstsq squares them).
            weights = np.sqrt(
                np.where(residual <= _HUBER, 1.0, _HUBER / np.maximum(residual, 1e-12))
            )
        log_gain[:, channel] = solution
    gains = np.exp(log_gain)
    steps = tuple(
        GroundPairStep(
            p.first,
            p.second,
            int(p.fit_first.shape[0]),
            seam_step(p.test_first, p.test_second),
            seam_step(p.test_first * gains[p.first], p.test_second * gains[p.second]),
        )
        for p in used
    )
    return GroundTone(gains, steps, tuple(notes))
