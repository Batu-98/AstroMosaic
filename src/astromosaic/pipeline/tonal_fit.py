"""Overlap samples for the R5a joint tonal solve, and the panel corrections it yields.

Samples are taken in panel space, not on the output grid: a regular grid of points
on one panel's detector is carried to the sky and into each overlapping panel. Both
panels are read at the same sky point as block medians on a reduced decode-cache
level (8x by default), which keeps stars and noise out of the sky terms. Because no
output grid is involved, dragging the view or changing the projection reuses the
solution.
"""

from __future__ import annotations

import json
import os
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from hashlib import sha256
from math import hypot
from pathlib import Path
from threading import Lock
from typing import Any
from uuid import uuid4

import numpy as np
from numpy.typing import NDArray

from astromosaic.core.job import JobContext
from astromosaic.core.step_counts import record_step
from astromosaic.geometry.camera_sky import CameraGeometry, SkyGeometry, geometry_key
from astromosaic.io.decode_cache import CacheLevel
from astromosaic.photometry import SkyWeight, TonalTerms
from astromosaic.photometry.tonal import (
    VIGNETTING_TERMS,
    PairFit,
    TonalProblem,
    TonalSamples,
    TonalSolution,
    solve_tonal,
)
from astromosaic.pipeline.tonal_sky import sky_estimate
from astromosaic.pipeline.tonal_stars import FullFrame, measure_star_pairs

type FloatArray = NDArray[np.float64]

DEFAULT_LEVEL = 8  # decode-cache reduction used for samples
_SKY_WORKERS = 4  # each holds one reduced level and a few filter buffers
_GRADIENT_SIGMA = 0.02  # sky units at the panel edge
_SPACING_PX = 64  # source pixels between sample points
_BLOCK_HALF = 2  # a (2h + 1)^2 block of reduced pixels per sample
_PER_PAIR = 300  # samples kept per overlapping pair
_HELD_CELL = 4  # sample points per side of a spatial role block
_BORDER_POINTS = 9


@dataclass(frozen=True, slots=True)
class TonalSettings:
    """What the joint solve fits; `photo` settings choose whether it runs."""

    vignetting: bool = True
    gradient_order: int = 1


@dataclass(frozen=True, slots=True)
class TonalPanel:
    """One panel as the sampler sees it."""

    key: str  # identifies the decoded pixels and their mask
    level: CacheLevel
    geometry: SkyGeometry
    width: int
    height: int
    group: int  # lens group; panels of one camera model share vignetting
    log_gain_prior: float = 0.0
    full: FullFrame | None = None  # full-resolution reads for star flux pairs
    # Estimate the open sky on ``level`` and sample only there; off when a saved mask
    # already removes the foreground.
    find_sky: bool = False

    @property
    def center(self) -> tuple[float, float]:
        if isinstance(self.geometry, CameraGeometry):
            return self.geometry.camera.intrinsics.principal_point
        return (self.width - 1) / 2, (self.height - 1) / 2

    @property
    def radius(self) -> float:
        return hypot(self.width, self.height) / 2


def _unit_vectors(geometry: SkyGeometry, x: FloatArray, y: FloatArray) -> FloatArray:
    sky = geometry.forward(x, y)
    xyz = sky.cartesian.xyz
    vectors = np.asarray(getattr(xyz, "value", xyz), dtype=np.float64).reshape(3, -1).T
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.asarray(vectors / norms, dtype=np.float64)


def _footprint(panel: TonalPanel) -> tuple[FloatArray, float] | None:
    """A sky cap that contains the panel: its center direction and angular radius."""
    t = np.linspace(0, 1, _BORDER_POINTS)
    w, h = panel.width - 1, panel.height - 1
    x = np.concatenate((t * w, np.full_like(t, w), t * w, np.zeros_like(t), [w / 2]))
    y = np.concatenate((np.zeros_like(t), t * h, np.full_like(t, h), t * h, [h / 2]))
    vectors = _unit_vectors(panel.geometry, x, y)
    vectors = vectors[np.all(np.isfinite(vectors), axis=1)]
    if not len(vectors):
        return None
    center = vectors.mean(axis=0)
    norm = np.linalg.norm(center)
    if norm < 1e-9:
        return None
    center /= norm
    radius = float(np.max(np.arccos(np.clip(vectors @ center, -1, 1))))
    # Border samples can miss a slightly wider edge between them.
    return center, radius * 1.05 + 1e-3


def _block_medians(
    level: CacheLevel, x: FloatArray, y: FloatArray, sky: NDArray[np.bool_] | None = None
) -> tuple[FloatArray, NDArray[np.bool_]]:
    """Medians of the reduced-level blocks around source points; valid only when whole."""
    factor = level.factor
    # Points that did not map into this panel have no coordinates, or far-off ones from
    # behind the projection; keep them outside without overflowing the integer cast.
    finite = np.isfinite(x) & np.isfinite(y)
    x = np.clip(np.where(finite, x, -1e9), -1e9, 1e9)
    y = np.clip(np.where(finite, y, -1e9), -1e9, 1e9)
    column = np.rint((x - (factor - 1) / 2) / factor).astype(np.int64)
    row = np.rint((y - (factor - 1) / 2) / factor).astype(np.int64)
    inside = (
        (column >= _BLOCK_HALF)
        & (row >= _BLOCK_HALF)
        & (column < level.width - _BLOCK_HALF)
        & (row < level.height - _BLOCK_HALF)
    )
    channels = 1 if level.pixels.ndim == 2 else level.pixels.shape[2]
    values = np.full((x.size, channels), np.nan)
    indices = np.flatnonzero(inside)
    if not indices.size:
        return values, inside
    steps = np.arange(-_BLOCK_HALF, _BLOCK_HALF + 1)
    shape = (indices.size, steps.size, steps.size)
    rows = np.broadcast_to(row[indices, None, None] + steps[None, :, None], shape)
    columns = np.broadcast_to(column[indices, None, None] + steps[None, None, :], shape)
    rows, columns = rows.reshape(indices.size, -1), columns.reshape(indices.size, -1)
    usable = level.valid if sky is None else sky
    whole = np.all(np.asarray(usable[rows, columns], dtype=np.bool_), axis=1)
    pixels = np.asarray(level.pixels[rows, columns], dtype=np.float64)
    if pixels.ndim == 2:
        pixels = pixels[..., None]
    values[indices] = np.median(pixels, axis=1)
    inside[indices] = whole
    values[~inside] = np.nan
    return values, inside


SkyEstimate = tuple[NDArray[np.bool_], NDArray[np.uint8]]


def estimate_skies(panels: Sequence[TonalPanel], context: JobContext) -> list[SkyEstimate | None]:
    """Open-sky masks and render weights of panels that need one, a few at a time."""

    def one(panel: TonalPanel) -> SkyEstimate | None:
        context.check_cancelled()
        if not panel.find_sky:
            return None
        level = panel.level
        return sky_estimate(np.asarray(level.pixels), np.asarray(level.valid, dtype=np.bool_))

    workers = max(1, min(_SKY_WORKERS, os.cpu_count() or 1, len(panels)))
    with ThreadPoolExecutor(workers, thread_name_prefix="astromosaic-sky") as pool:
        return list(pool.map(one, panels))


def sample_overlaps(
    panels: Sequence[TonalPanel],
    context: JobContext,
    *,
    per_pair: int = _PER_PAIR,
    skies: Sequence[SkyEstimate | None] | None = None,
) -> TonalSamples:
    """Paired block medians over every overlap, with spatial training and held-out roles.

    ``skies`` are the panels' open-sky estimates; they are made here when not given.
    """
    footprints = [_footprint(panel) for panel in panels]
    channels = {1 if panel.level.pixels.ndim == 2 else panel.level.pixels.shape[2]
                for panel in panels}  # fmt: skip
    if len(channels) != 1:
        raise ValueError("The tonal solve needs panels with the same channel layout.")
    count = channels.pop()
    if skies is None:
        skies = estimate_skies(panels, context)
    masks = [None if item is None else item[0] for item in skies]
    parts: dict[str, list[NDArray[np.generic]]] = {
        key: [] for key in ("first", "second", "a", "b", "ua", "ub", "ra", "rb", "held")
    }
    for i, panel in enumerate(panels):
        context.check_cancelled()
        here = footprints[i]
        if here is None:
            continue
        neighbors = []
        for j in range(i + 1, len(panels)):
            there = footprints[j]
            if there is None:
                continue
            separation = float(np.arccos(np.clip(here[0] @ there[0], -1, 1)))
            if separation < here[1] + there[1]:
                neighbors.append(j)
        if not neighbors:
            continue
        xs = np.arange(_SPACING_PX / 2, panel.width - 1, _SPACING_PX)
        ys = np.arange(_SPACING_PX / 2, panel.height - 1, _SPACING_PX)
        gx, gy = np.meshgrid(xs, ys)
        x, y = gx.ravel(), gy.ravel()
        ix, iy = np.meshgrid(np.arange(xs.size), np.arange(ys.size))
        held = ((ix.ravel() // _HELD_CELL) + 2 * (iy.ravel() // _HELD_CELL)) % 5 == 0
        values_a, valid_a = _block_medians(panel.level, x, y, masks[i])
        if not valid_a.any():
            continue
        sky = panel.geometry.forward(x[valid_a], y[valid_a])
        x, y, held, values_a = x[valid_a], y[valid_a], held[valid_a], values_a[valid_a]
        for j in neighbors:
            context.check_cancelled()
            other = panels[j]
            mapped = other.geometry.inverse(sky)
            xb, yb = mapped[:, 0], mapped[:, 1]
            finite = np.isfinite(xb) & np.isfinite(yb)
            xb, yb = np.where(finite, xb, -1e9), np.where(finite, yb, -1e9)
            values_b, valid_b = _block_medians(other.level, xb, yb, masks[j])
            keep = np.flatnonzero(valid_b & finite)
            if keep.size > per_pair:
                keep = keep[np.linspace(0, keep.size - 1, per_pair).astype(np.int64)]
            if not keep.size:
                continue
            parts["first"].append(np.full(keep.size, i))
            parts["second"].append(np.full(keep.size, j))
            parts["a"].append(values_a[keep])
            parts["b"].append(values_b[keep])
            parts["ua"].append(_uv(panel, x[keep], y[keep]))
            parts["ub"].append(_uv(other, xb[keep], yb[keep]))
            parts["ra"].append(_radius(panel, x[keep], y[keep]))
            parts["rb"].append(_radius(other, xb[keep], yb[keep]))
            parts["held"].append(held[keep])
    if not parts["first"]:
        empty = np.zeros(0)
        return TonalSamples(
            np.zeros(0, np.int64), np.zeros(0, np.int64),
            np.zeros((0, count)), np.zeros((0, count)),
            np.zeros((0, 2)), np.zeros((0, 2)), empty, empty, np.zeros(0, np.bool_),
        )  # fmt: skip
    return TonalSamples(
        first=np.concatenate(parts["first"]).astype(np.int64),
        second=np.concatenate(parts["second"]).astype(np.int64),
        first_values=np.concatenate(parts["a"]).astype(np.float64),
        second_values=np.concatenate(parts["b"]).astype(np.float64),
        first_uv=np.concatenate(parts["ua"]).astype(np.float64),
        second_uv=np.concatenate(parts["ub"]).astype(np.float64),
        first_radius=np.concatenate(parts["ra"]).astype(np.float64),
        second_radius=np.concatenate(parts["rb"]).astype(np.float64),
        held_out=np.concatenate(parts["held"]).astype(np.bool_),
    )


def _uv(panel: TonalPanel, x: FloatArray, y: FloatArray) -> FloatArray:
    # Matches `photometry.normalized_pixel`, which the renderer and the shader use.
    return np.stack(
        (2 * x / max(panel.width - 1, 1) - 1, 2 * y / max(panel.height - 1, 1) - 1), axis=1
    )


def _radius(panel: TonalPanel, x: FloatArray, y: FloatArray) -> FloatArray:
    cx, cy = panel.center
    return np.asarray(np.hypot(x - cx, y - cy) / panel.radius, dtype=np.float64)


def _triple(values: FloatArray) -> tuple[float, float, float]:
    items = [float(value) for value in np.ravel(values)]
    padded = items + [items[0]] * (3 - len(items)) if items else [0.0, 0.0, 0.0]
    return padded[0], padded[1], padded[2]


def panel_terms(
    solution: TonalSolution,
    panels: Sequence[TonalPanel],
    skies: Sequence[SkyEstimate | None] | None = None,
) -> list[TonalTerms | None]:
    """Per-panel corrections; a panel without any fitted term gets None.

    With a sky estimate, a panel's offsets and gradients fade out over its foreground.
    """
    result: list[TonalTerms | None] = []
    terms = solution.gradient.shape[2]
    for index, panel in enumerate(panels):
        group = int(solution.lens_groups[index]) if solution.lens_groups.size else -1
        fitted = group >= 0 and bool(solution.vignetting_constrained[group])
        vignetting = tuple(
            _triple(solution.vignetting[group, :, t]) if fitted else (0.0, 0.0, 0.0)
            for t in range(VIGNETTING_TERMS)
        )
        gradient = [
            _triple(solution.gradient[index, :, t]) if t < terms else (0.0, 0.0, 0.0)
            for t in range(5)
        ]
        item = TonalTerms(
            gain=_triple(np.exp(solution.log_gain[index])),
            offset=_triple(solution.offset[index]),
            gradient=tuple(gradient),
            vignetting=vignetting,
            center=panel.center,
            radius=panel.radius,
        )
        estimate = skies[index] if skies is not None else None
        if estimate is not None and np.any(estimate[1] < 255):
            item = replace(item, sky=SkyWeight(estimate[1], panel.level.factor))
        identity = TonalTerms(center=panel.center, radius=panel.radius)
        result.append(None if item == identity else item)
    return result


# Bump when the solver or the samples change, so stored solutions are not reused.
# v2: star cutouts use the coarse sky mask. v3: a vignetting curve per channel and
# differences relative to the local level.
_STORE_VERSION = "tonal-v3"
_PAIR_FIELDS = ("first", "second", "training", "held_out", "robust_residual", "down_weighted")


def _store_path(store: Path, key: tuple[object, ...]) -> Path:
    digest = sha256(repr((_STORE_VERSION, key)).encode("utf-8")).hexdigest()
    return store / f"{digest}.npz"


def save_solution(path: Path, solution: TonalSolution) -> None:
    """Write a solution as plain arrays; a later reader rebuilds it without pickles."""
    pairs = solution.pairs
    channels = solution.log_gain.shape[1] if solution.log_gain.ndim == 2 else 1
    meta = {
        "gradient_order": solution.gradient_order,
        "references": list(solution.references),
        "notes": list(solution.notes),
        "scale": solution.scale,
        "noise": solution.noise,
        "training_samples": solution.training_samples,
        "star_pairs": solution.star_pairs,
        "seconds": solution.seconds,
    }
    arrays: dict[str, Any] = {
        "log_gain": solution.log_gain,
        "offset": solution.offset,
        "gradient": solution.gradient,
        "vignetting": solution.vignetting,
        "vignetting_constrained": solution.vignetting_constrained,
        "gradient_constrained": solution.gradient_constrained,
        "component": solution.component,
        "lens_groups": solution.lens_groups,
        "pair_before": np.array([pair.before_step for pair in pairs]).reshape(-1, channels),
        "pair_after": np.array([pair.after_step for pair in pairs]).reshape(-1, channels),
        **{
            f"pair_{name}": np.array([getattr(pair, name) for pair in pairs])
            for name in _PAIR_FIELDS
        },
        "meta": np.array(json.dumps(meta)),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(f".{path.stem}.{uuid4().hex}.npz")
    try:
        np.savez(partial, **arrays)
        os.replace(partial, path)
    finally:
        partial.unlink(missing_ok=True)


def load_solution(path: Path) -> TonalSolution | None:
    """A stored solution, or None when it is missing or unreadable."""
    try:
        with np.load(path, allow_pickle=False) as data:
            meta = json.loads(str(data["meta"]))
            count = data["pair_first"].size
            pairs = tuple(
                PairFit(
                    int(data["pair_first"][i]),
                    int(data["pair_second"][i]),
                    int(data["pair_training"][i]),
                    int(data["pair_held_out"][i]),
                    np.array(data["pair_before"][i], dtype=np.float64),
                    np.array(data["pair_after"][i], dtype=np.float64),
                    float(data["pair_robust_residual"][i]),
                    bool(data["pair_down_weighted"][i]),
                )
                for i in range(count)
            )
            return TonalSolution(
                log_gain=np.array(data["log_gain"], dtype=np.float64),
                offset=np.array(data["offset"], dtype=np.float64),
                gradient=np.array(data["gradient"], dtype=np.float64),
                gradient_order=int(meta["gradient_order"]),
                vignetting=np.array(data["vignetting"], dtype=np.float64),
                vignetting_constrained=np.array(data["vignetting_constrained"], dtype=np.bool_),
                gradient_constrained=np.array(data["gradient_constrained"], dtype=np.bool_),
                component=np.array(data["component"], dtype=np.int64),
                references=tuple(int(item) for item in meta["references"]),
                pairs=pairs,
                notes=tuple(str(item) for item in meta["notes"]),
                scale=float(meta["scale"]),
                noise=float(meta["noise"]),
                training_samples=int(meta["training_samples"]),
                star_pairs=int(meta["star_pairs"]),
                seconds=float(meta["seconds"]),
                lens_groups=np.array(data["lens_groups"], dtype=np.int64),
            )
    except (OSError, KeyError, ValueError, TypeError, json.JSONDecodeError):
        return None


# Previews repeat the solve for every view; it depends only on the panels and settings.
_cache_lock = Lock()
_cached: tuple[tuple[object, ...], TonalSolution, list[SkyEstimate | None]] | None = None


def fit_tonal(
    panels: Sequence[TonalPanel],
    settings: TonalSettings,
    context: JobContext,
    *,
    store: Path | None = None,
) -> tuple[list[TonalTerms | None], TonalSolution]:
    """Solve the joint tonal model over the panels' overlaps and return their terms.

    With ``store`` (a folder of rebuildable files), a solution for the same panels,
    geometry and settings is read from there instead of solved again, also after a
    restart; a changed panel, mask or alignment changes the key, so it is not reused.
    """
    global _cached
    key = (
        settings,
        tuple(
            (panel.key, panel.level.factor, geometry_key(panel.geometry), panel.group,
             panel.log_gain_prior, panel.find_sky)
            for panel in panels
        ),
    )  # fmt: skip
    with _cache_lock:
        hit = _cached if _cached is not None and _cached[0] == key else None
    stored = load_solution(_store_path(store, key)) if hit is None and store is not None else None
    if hit is not None:
        solution, skies = hit[1], hit[2]
    elif stored is not None and stored.log_gain.shape[0] == len(panels):
        solution = stored
        skies = estimate_skies(panels, context)
        with _cache_lock:
            _cached = (key, solution, skies)
    else:
        if context.on_stage is not None:
            context.on_stage("tonal-samples")
        skies = estimate_skies(panels, context)
        samples = sample_overlaps(panels, context, skies=skies)
        context.check_cancelled()
        if context.on_stage is not None:
            context.on_stage("tonal-solve")
        channels = samples.first_values.shape[1]
        problem = TonalProblem(
            panels=len(panels),
            channels=channels,
            lens_groups=np.array([panel.group for panel in panels], dtype=np.int64),
            log_gain_prior=np.array([panel.log_gain_prior for panel in panels]),
            vignetting=settings.vignetting,
            gradient_order=settings.gradient_order,
            # Sky gradients across one panel are a few percent; a tight prior keeps
            # weakly constrained panels from bending (Q-053).
            gradient_sigma=_GRADIENT_SIGMA,
            achromatic_gain=True,
        )
        if context.on_stage is not None:
            context.on_stage("tonal-stars")
        stars = measure_star_pairs(panels, samples, context)
        solution = solve_tonal(problem, samples, stars)
        context.check_cancelled()
        record_step("tonal", "computed")
        with _cache_lock:
            _cached = (key, solution, skies)
        if store is not None:
            try:
                save_solution(_store_path(store, key), solution)
            except OSError:
                pass  # the store only saves time; the solve itself succeeded
    return panel_terms(solution, panels, skies), solution


_FEW_HELD_OUT = 10  # below this a seam step is flagged in the report


@dataclass(frozen=True, slots=True)
class TonalSeam:
    """Held-out brightness step of one overlap, the largest over the channels."""

    first: int  # one-based panel numbers
    second: int
    before_percent: float  # of the local sky level
    after_percent: float
    down_weighted: bool
    held_out: int = 0  # samples behind the step; a few give a noisy value


@dataclass(frozen=True, slots=True)
class TonalReport:
    """The joint tonal solve in plain values, for the CLI JSON and the summary."""

    seams: tuple[TonalSeam, ...]
    gains: tuple[float, ...]  # per panel, the mean over channels
    references: tuple[int, ...]  # one-based panel numbers
    # Per lens group, the mean over the channels; None if unfitted.
    corner_vignetting_percent: tuple[float | None, ...]
    star_pairs: int
    training_samples: int
    seconds: float
    notes: tuple[str, ...]

    def step_percentiles(self) -> tuple[float, float, float] | None:
        """P50, P95 and the largest held-out step after the solve, in percent."""
        steps = [seam.after_percent for seam in self.seams if np.isfinite(seam.after_percent)]
        if not steps:
            return None
        p50, p95, top = np.percentile(steps, [50, 95, 100])
        return float(p50), float(p95), float(top)

    def lines(self, *, worst: int = 3, notes: bool = True) -> list[str]:
        """The summary, the ``worst`` largest seam steps and, with ``notes``, the notes."""
        lines = [
            f"Tonal solve: {len(self.seams)} seams, {self.star_pairs:,} star pairs, "
            f"{self.training_samples:,} sky samples, {self.seconds:.1f} s."
        ]
        steps = self.step_percentiles()
        if steps is not None:
            lines.append(
                "Seam steps after the solve: P50 {:.1f}%, P95 {:.1f}%, max {:.1f}% of the sky.".format(
                    *steps
                )
            )
        largest = sorted(
            (seam for seam in self.seams if np.isfinite(seam.after_percent)),
            key=lambda seam: seam.after_percent,
            reverse=True,
        )
        for seam in largest[:worst]:
            flag = " (down-weighted)" if seam.down_weighted else ""
            if seam.held_out < _FEW_HELD_OUT:
                flag += f" ({seam.held_out} held-out samples)"
            lines.append(
                f"Seam {seam.first} / {seam.second}: {seam.before_percent:.1f}% to "
                f"{seam.after_percent:.1f}%{flag}"
            )
        if notes:
            lines.extend(self.notes)
        return lines


def _percent(values: FloatArray) -> float:
    finite = np.asarray(values, dtype=np.float64)
    finite = finite[np.isfinite(finite)]
    return round(100 * float(finite.max()), 3) if finite.size else float("nan")


def tonal_report(solution: TonalSolution) -> TonalReport:
    """Plain values of a solve: seam steps, gains and vignetting."""
    corners = tuple(
        round(-100 * float(np.mean(np.sum(curves, axis=1))), 2) if constrained else None
        for curves, constrained in zip(
            solution.vignetting, solution.vignetting_constrained, strict=True
        )
    )
    return TonalReport(
        seams=tuple(
            TonalSeam(
                pair.first + 1,
                pair.second + 1,
                _percent(pair.before_step),
                _percent(pair.after_step),
                pair.down_weighted,
                pair.held_out,
            )
            for pair in solution.pairs
        ),
        gains=tuple(round(float(np.mean(np.exp(row))), 5) for row in np.asarray(solution.log_gain)),
        references=tuple(reference + 1 for reference in solution.references),
        corner_vignetting_percent=corners,
        star_pairs=solution.star_pairs,
        training_samples=solution.training_samples,
        seconds=round(solution.seconds, 2),
        notes=solution.notes,
    )


def solution_lines(solution: TonalSolution, names: Sequence[str]) -> list[str]:
    """A short text report: seam steps, gains and the vignetting curves."""
    lines = [
        f"Tonal solve: {solution.training_samples:,} overlap samples, "
        f"{len(solution.pairs)} seams, {solution.seconds:.2f} s."
    ]
    for reference in solution.references:
        lines.append(f"Tonal reference: {names[reference]}")
    for group, constrained in enumerate(solution.vignetting_constrained):
        if constrained:
            falloff = -100 * np.sum(solution.vignetting[group], axis=1)
            values = " / ".join(f"{value:.1f}%" for value in falloff)
            channels = " (R / G / B)" if falloff.size == 3 else ""
            lines.append(f"Lens group {group + 1} vignetting: {values} at the corner{channels}")
    for pair in solution.pairs:
        before = 100 * float(np.nanmax(pair.before_step))
        after = 100 * float(np.nanmax(pair.after_step))
        flag = " (down-weighted)" if pair.down_weighted else ""
        lines.append(
            f"Seam {names[pair.first]} / {names[pair.second]}: step {before:.2f}% to "
            f"{after:.2f}% of the sky{flag}"
        )
    lines.extend(solution.notes)
    return lines
