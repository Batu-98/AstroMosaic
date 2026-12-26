"""R5a joint tonal solve on synthetic panel sets with known photometric terms.

Each synthetic panel is a rotated rectangle on a flat plane that sees one sky. The
camera records ``V(r) * (S - o - G) / g``, so the corrected value
``g * I / V(r) + o + G`` returns the sky. The solve sees only paired overlap samples
and star flux pairs, as the pipeline will give it.
"""

from dataclasses import dataclass, replace

import numpy as np
import pytest
from numpy.typing import NDArray

from astromosaic.photometry.tonal import (
    StarPairs,
    TonalProblem,
    TonalSamples,
    gradient_basis,
    solve_tonal,
    vignetting,
)

_WIDTH, _HEIGHT = 3000, 2000
_HALF_DIAGONAL = np.hypot(_WIDTH, _HEIGHT) / 2
_TRUE_VIGNETTING = np.array([-0.30, -0.12, 0.02])  # 40% falloff at the corner
# Per channel: 45, 60 and 40% falloff at the corner.
_CHANNEL_CURVES = np.array([[-0.35, -0.12, 0.02], [-0.50, -0.12, 0.02], [-0.30, -0.12, 0.02]])


@dataclass(frozen=True)
class _Panel:
    center: tuple[float, float]
    angle: float
    log_gain: NDArray[np.float64]  # per channel
    offset: NDArray[np.float64]  # per channel, in sky units
    gradient: NDArray[np.float64]  # (channels, 2) plane, in sky units at the edge

    def to_source(self, points: NDArray[np.float64]) -> NDArray[np.float64]:
        c, s = np.cos(self.angle), np.sin(self.angle)
        dx, dy = (points - np.asarray(self.center)).T
        return np.stack((c * dx + s * dy + _WIDTH / 2, -s * dx + c * dy + _HEIGHT / 2), axis=1)


def _sky(points: NDArray[np.float64], channels: int) -> NDArray[np.float64]:
    x, y = points.T
    band = 0.6 * np.exp(-(((y - 0.35 * x - 300) / 1800) ** 2))
    glow = 0.25 * np.tanh((x + y) / 6000)
    base = np.array([1.0, 0.85, 0.7])[:channels]
    return 0.04 * (1 + band + glow)[:, None] * base[None, :]


def _source_terms(
    xy: NDArray[np.float64],
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    u = 2 * xy[:, 0] / (_WIDTH - 1) - 1
    v = 2 * xy[:, 1] / (_HEIGHT - 1) - 1
    radius = np.hypot(xy[:, 0] - _WIDTH / 2, xy[:, 1] - _HEIGHT / 2) / _HALF_DIAGONAL
    return np.stack((u, v), axis=1), radius


def _observe(
    panel: _Panel,
    points: NDArray[np.float64],
    channels: int,
    curves: NDArray[np.float64] | None = None,
) -> tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.float64], NDArray[np.bool_]]:
    xy = panel.to_source(points)
    inside = (
        (xy[:, 0] >= 0) & (xy[:, 0] <= _WIDTH - 1) & (xy[:, 1] >= 0) & (xy[:, 1] <= _HEIGHT - 1)
    )
    uv, radius = _source_terms(xy)
    sky = _sky(points, channels)
    plane = uv @ panel.gradient.T * 0.04
    if curves is None:
        curves = np.tile(_TRUE_VIGNETTING, (channels, 1))
    values = (
        np.stack([vignetting(curve, radius) for curve in curves], axis=1)
        * (sky - panel.offset * 0.04 - plane)
        / np.exp(panel.log_gain)
    )
    return values, uv, radius, inside


def _panels(
    rng: np.random.Generator, channels: int, columns: int = 3, rows: int = 3, step: float = 2100
) -> list[_Panel]:
    panels = []
    reference = (rows // 2) * columns + columns // 2
    for index in range(rows * columns):
        row, col = divmod(index, columns)
        center = ((col - columns // 2) * step, (row - rows // 2) * step * 0.66)
        if index == reference:
            panels.append(
                _Panel(center, 0.0, np.zeros(channels), np.zeros(channels), np.zeros((channels, 2)))
            )
            continue
        exposure = rng.uniform(np.log(0.7), np.log(1.3))
        panels.append(
            _Panel(
                center,
                rng.uniform(-0.08, 0.08),
                exposure + rng.uniform(-0.05, 0.05, channels),
                rng.uniform(-0.1, 0.1, channels),
                rng.uniform(-0.03, 0.03, (channels, 2)),
            )
        )
    return panels


def _samples(
    rng: np.random.Generator,
    panels: list[_Panel],
    channels: int,
    *,
    per_pair: int = 400,
    noise: float = 2e-5,
    scatter: tuple[float, ...] = (0.0,),
    curves: NDArray[np.float64] | None = None,
) -> TonalSamples:
    """``scatter`` is per channel, relative to each sample; ``noise`` is absolute."""
    rows: dict[str, list[NDArray[np.float64]]] = {
        key: [] for key in ("first", "second", "a", "b", "ua", "ub", "ra", "rb", "held")
    }
    centers = np.array([panel.center for panel in panels])
    for i in range(len(panels)):
        for j in range(i + 1, len(panels)):
            span = np.ptp(centers[[i, j]], axis=0) / 2 + (_WIDTH / 2, _HEIGHT / 2)
            middle = centers[[i, j]].mean(axis=0)
            points = middle + rng.uniform(-1, 1, (20 * per_pair, 2)) * span
            a, ua, ra, inside_a = _observe(panels[i], points, channels, curves)
            b, ub, rb, inside_b = _observe(panels[j], points, channels, curves)
            both = np.flatnonzero(inside_a & inside_b)[:per_pair]
            if both.size < 20:
                continue
            if any(scatter):
                a[both] *= 1 + rng.normal(0, scatter, (both.size, channels))
                b[both] *= 1 + rng.normal(0, scatter, (both.size, channels))
            rows["first"].append(np.full(both.size, i))
            rows["second"].append(np.full(both.size, j))
            rows["a"].append(a[both] + rng.normal(0, noise, (both.size, channels)))
            rows["b"].append(b[both] + rng.normal(0, noise, (both.size, channels)))
            rows["ua"].append(ua[both])
            rows["ub"].append(ub[both])
            rows["ra"].append(ra[both])
            rows["rb"].append(rb[both])
            # Spatial roles: a coarse checkerboard over the plane.
            cells = np.floor(points[both] / 700).astype(int)
            rows["held"].append((cells[:, 0] + 2 * cells[:, 1]) % 5 == 0)
    return TonalSamples(
        first=np.concatenate(rows["first"]),
        second=np.concatenate(rows["second"]),
        first_values=np.concatenate(rows["a"]),
        second_values=np.concatenate(rows["b"]),
        first_uv=np.concatenate(rows["ua"]),
        second_uv=np.concatenate(rows["ub"]),
        first_radius=np.concatenate(rows["ra"]),
        second_radius=np.concatenate(rows["rb"]),
        held_out=np.concatenate(rows["held"]),
    )


def _stars(
    rng: np.random.Generator,
    panels: list[_Panel],
    channels: int,
    curves: NDArray[np.float64] | None = None,
) -> StarPairs:
    if curves is None:
        curves = np.tile(_TRUE_VIGNETTING, (channels, 1))
    first, second, fa, fb, ra, rb, channel = [], [], [], [], [], [], []
    for i in range(len(panels)):
        for j in range(i + 1, len(panels)):
            points = np.array(panels[i].center) + rng.uniform(-1, 1, (1500, 2)) * (_WIDTH, _HEIGHT)
            xa, xb = panels[i].to_source(points), panels[j].to_source(points)
            inside = np.all((xa >= 0) & (xa < (_WIDTH, _HEIGHT)), axis=1)
            inside &= np.all((xb >= 0) & (xb < (_WIDTH, _HEIGHT)), axis=1)
            keep = np.flatnonzero(inside)[:80]
            for c in range(channels):
                flux = rng.uniform(1, 20, keep.size)
                _, rad_a = _source_terms(xa[keep])
                _, rad_b = _source_terms(xb[keep])
                scatter = rng.normal(0, 0.01, (2, keep.size))
                first.append(np.full(keep.size, i))
                second.append(np.full(keep.size, j))
                fa.append(
                    flux
                    * vignetting(curves[c], rad_a)
                    / np.exp(panels[i].log_gain[c])
                    * np.exp(scatter[0])
                )
                fb.append(
                    flux
                    * vignetting(curves[c], rad_b)
                    / np.exp(panels[j].log_gain[c])
                    * np.exp(scatter[1])
                )
                ra.append(rad_a)
                rb.append(rad_b)
                channel.append(np.full(keep.size, c))
    return StarPairs(
        first=np.concatenate(first),
        second=np.concatenate(second),
        channel=np.concatenate(channel),
        first_flux=np.concatenate(fa),
        second_flux=np.concatenate(fb),
        first_radius=np.concatenate(ra),
        second_radius=np.concatenate(rb),
    )


def _problem(count: int, channels: int, **changes: object) -> TonalProblem:
    problem = TonalProblem(
        panels=count, channels=channels, lens_groups=np.zeros(count, dtype=np.int64)
    )
    return replace(problem, **changes)  # type: ignore[arg-type]


def _gradient_error(solution_gradient: NDArray[np.float64], panel: _Panel) -> float:
    """Mean absolute error of the fitted gradient over the detector, in sky units.

    The plan's 0.2% criterion is applied over the detector. Extrapolated to the
    corners alone, the error is larger, because a small gain error trades against
    the plane wherever the sky is nearly planar across a panel.
    """
    x, y = np.meshgrid(np.linspace(0, _WIDTH - 1, 9), np.linspace(0, _HEIGHT - 1, 9))
    uv, _ = _source_terms(np.stack((x.ravel(), y.ravel()), axis=1))
    fitted = gradient_basis(uv, 1) @ solution_gradient.T
    true = uv @ panel.gradient.T * 0.04
    return float(np.mean(np.abs(fitted - true)) / 0.04)


@pytest.mark.parametrize("channels", [1, 3])
def test_joint_solve_recovers_gains_vignetting_and_gradients(channels: int) -> None:
    rng = np.random.default_rng(5 + channels)
    panels = _panels(rng, channels)
    solution = solve_tonal(
        _problem(len(panels), channels),
        _samples(rng, panels, channels),
        _stars(rng, panels, channels),
    )

    assert solution.references == (4,)
    for index, panel in enumerate(panels):
        gain_error = np.exp(solution.log_gain[index] - panel.log_gain) - 1
        assert np.max(np.abs(gain_error)) < 0.005, (index, gain_error)
        assert _gradient_error(solution.gradient[index], panel) < 0.002, index
        assert np.max(np.abs(solution.offset[index] / 0.04 - panel.offset)) < 0.005, index
    radius = np.linspace(0, 1, 101)
    for fitted in solution.vignetting[0]:
        curve = vignetting(fitted, radius) / vignetting(_TRUE_VIGNETTING, radius) - 1
        assert np.max(np.abs(curve)) < 0.01
    assert solution.vignetting_constrained[0]
    assert all(pair.after_step.max() <= 0.01 for pair in solution.pairs)
    assert max(pair.before_step.max() for pair in solution.pairs) > 0.05


def test_scatter_does_not_weaken_the_vignetting_or_tint_the_panels() -> None:
    """Q-075: noisy samples and channels that darken differently toward the corners."""
    rng = np.random.default_rng(71)
    panels = [
        replace(panel, log_gain=np.full(3, panel.log_gain.mean()), gradient=panel.gradient * 0)
        for panel in _panels(rng, 3)
    ]
    samples = _samples(
        rng, panels, 3, per_pair=1200, scatter=(0.03, 0.05, 0.08), curves=_CHANNEL_CURVES
    )
    stars = _stars(rng, panels, 3, _CHANNEL_CURVES)
    solution = solve_tonal(
        _problem(9, 3, achromatic_gain=True, gradient_sigma=0.02),
        samples,
        stars.subset(stars.channel == 1),
    )

    assert solution.vignetting_constrained[0]
    radius = np.array([0.5, 0.7, 0.9])
    for fitted, true in zip(solution.vignetting[0], _CHANNEL_CURVES, strict=True):
        error = vignetting(fitted, radius) - vignetting(true, radius)
        assert np.max(np.abs(error)) < 0.015, (true, error)
    for index, panel in enumerate(panels):
        error = solution.offset[index] / 0.04 - panel.offset
        assert np.ptp(error) < 0.03, (index, error)


def test_jacobian_matches_finite_differences() -> None:
    from astromosaic.photometry import tonal

    rng = np.random.default_rng(73)
    panels = _panels(rng, 3, columns=2, rows=1, step=1500)
    samples = _samples(rng, panels, 3, per_pair=30)
    problem = _problem(2, 3)
    layout = tonal._Layout(problem, 1)
    layout.free[:] = True
    scaled = replace(
        samples,
        first_values=samples.first_values / 0.04,
        second_values=samples.second_values / 0.04,
    )
    model = tonal._Model(
        problem, layout, np.zeros(2, dtype=np.int64), scaled, np.arange(len(samples)),
        np.zeros(layout.size),
    )  # fmt: skip
    point = rng.normal(0, 0.05, layout.size)
    analytic = model.jacobian(point, point).toarray()
    step = 1e-6
    for column in range(layout.size):
        shift = np.zeros(layout.size)
        shift[column] = step
        numeric = (
            model.residuals(point + shift, point) - model.residuals(point - shift, point)
        ) / (2 * step)
        rows = slice(0, 3 * len(samples))  # the curve penalty has kinks
        np.testing.assert_allclose(analytic[rows, column], numeric[rows], atol=1e-4)


def test_samples_around_zero_still_solve() -> None:
    """Background-subtracted panels have no level to compare with."""
    rng = np.random.default_rng(79)
    panels = _panels(rng, 3)
    samples = _samples(rng, panels, 3, noise=4e-4)
    level = samples.first_values.mean(axis=0)
    samples = replace(
        samples,
        first_values=samples.first_values - level,
        second_values=samples.second_values - level,
    )
    solution = solve_tonal(_problem(9, 3), samples, _stars(rng, panels, 3))
    assert np.all(np.isfinite(solution.offset)) and np.all(np.isfinite(solution.vignetting))
    curves = [vignetting(curve, np.linspace(0, 1, 11)) for curve in solution.vignetting[0]]
    assert 0.1 < np.min(curves) and np.max(curves) < 1.1


def test_thin_overlaps_leave_vignetting_at_its_prior() -> None:
    rng = np.random.default_rng(11)
    panels = _panels(rng, 1, columns=2, rows=1, step=2900)
    solution = solve_tonal(_problem(2, 1), _samples(rng, panels, 1))

    assert not solution.vignetting_constrained[0]
    np.testing.assert_array_equal(solution.vignetting[0], 0.0)
    assert "vignetting" in " ".join(solution.notes).lower()


def test_gains_are_stable_when_one_panel_is_removed() -> None:
    rng = np.random.default_rng(23)
    panels = _panels(rng, 3)
    samples = _samples(rng, panels, 3)
    stars = _stars(rng, panels, 3)
    full = solve_tonal(_problem(9, 3), samples, stars)
    for removed in (0, 2, 7):
        keep = [i for i in range(9) if i != removed]
        renumber = {old: new for new, old in enumerate(keep)}
        mask = (samples.first != removed) & (samples.second != removed)
        star_mask = (stars.first != removed) & (stars.second != removed)
        reduced = solve_tonal(
            _problem(8, 3),
            samples.subset(mask, renumber),
            stars.subset(star_mask, renumber),
        )
        for old, new in renumber.items():
            change = np.exp(reduced.log_gain[new] - full.log_gain[old]) - 1
            assert np.max(np.abs(change)) < 0.01, (removed, old, change)


def test_a_corrupted_overlap_is_down_weighted_and_reported() -> None:
    rng = np.random.default_rng(31)
    panels = _panels(rng, 3)
    samples = _samples(rng, panels, 3)
    cloud = (samples.first == 0) & (samples.second == 1)
    corrupted = replace(
        samples, first_values=samples.first_values + np.where(cloud, 0.006, 0.0)[:, None]
    )
    solution = solve_tonal(_problem(9, 3), corrupted, _stars(rng, panels, 3))

    flagged = [pair for pair in solution.pairs if pair.down_weighted]
    assert [(pair.first, pair.second) for pair in flagged] == [(0, 1)]
    for pair in solution.pairs:
        if not pair.down_weighted:
            assert pair.after_step.max() <= 0.01, (pair.first, pair.second, pair.after_step)


def test_star_gains_hold_against_foreground_in_the_sky_samples() -> None:
    """Achromatic gains come from green star pairs alone; sky samples cannot move them."""
    rng = np.random.default_rng(37)
    panels = [
        replace(panel, log_gain=np.full(3, panel.log_gain.mean())) for panel in _panels(rng, 3)
    ]
    samples = _samples(rng, panels, 3)
    # Trees and glow in one side of panel 2: brighter than any sky term can model.
    for side, values, uv in (
        (samples.first, samples.first_values, samples.first_uv),
        (samples.second, samples.second_values, samples.second_uv),
    ):
        values[(side == 2) & (uv[:, 0] > 0.3)] *= 1.2
    stars = _stars(rng, panels, 3)
    green = stars.subset(stars.channel == 1)
    solution = solve_tonal(_problem(9, 3, achromatic_gain=True), samples, green)

    for index, panel in enumerate(panels):
        gain_error = np.exp(solution.log_gain[index] - panel.log_gain) - 1
        assert np.max(np.abs(gain_error)) < 0.005, (index, gain_error)


def test_separate_components_have_their_own_reference() -> None:
    rng = np.random.default_rng(41)
    left = _panels(rng, 1, columns=2, rows=1, step=2100)
    right = [replace(panel, center=(panel.center[0] + 40000, panel.center[1])) for panel in left]
    panels = [*left, *right]
    lonely = _Panel((0.0, 90000.0), 0.0, np.zeros(1), np.zeros(1), np.zeros((1, 2)))
    solution = solve_tonal(
        _problem(5, 1, log_gain_prior=np.log(np.array([1, 1, 1, 1, 1.7]))),
        _samples(rng, [*panels, lonely], 1),
    )

    assert len(solution.references) == 2
    assert solution.component[4] == -1
    assert solution.log_gain[4, 0] == pytest.approx(np.log(1.7))
    assert solution.component[0] == solution.component[1] != solution.component[2]


def test_disabled_terms_stay_at_zero() -> None:
    rng = np.random.default_rng(53)
    panels = _panels(rng, 1)
    solution = solve_tonal(
        _problem(9, 1, vignetting=False, gradient_order=0), _samples(rng, panels, 1)
    )

    np.testing.assert_array_equal(solution.vignetting, 0.0)
    assert solution.gradient.shape == (9, 1, 0)


@pytest.mark.parametrize("channels", [1, 3])
def test_panel_terms_apply_the_solved_correction(channels: int) -> None:
    from astromosaic.photometry import PanelCorrection
    from astromosaic.pipeline.tonal_fit import TonalPanel, panel_terms

    rng = np.random.default_rng(61)
    panels = _panels(rng, channels)
    solution = solve_tonal(
        _problem(9, channels, gradient_order=2),
        _samples(rng, panels, channels),
        _stars(rng, panels, channels),
    )
    level = type("Level", (), {"factor": 8})()
    tonal_panels = [
        TonalPanel(str(index), level, None, _WIDTH, _HEIGHT, 0)  # type: ignore[arg-type]
        for index in range(9)
    ]
    terms = panel_terms(solution, tonal_panels)
    x = rng.uniform(0, _WIDTH - 1, 500)
    y = rng.uniform(0, _HEIGHT - 1, 500)
    uv, _ = _source_terms(np.stack((x, y), axis=1))
    cx, cy = tonal_panels[0].center
    radius = np.hypot(x - cx, y - cy) / tonal_panels[0].radius
    for index in (0, 5, 8):
        values = rng.uniform(0.01, 0.08, (500, channels))
        expected = solution.corrected(index, values, uv, radius)
        term = terms[index]
        assert term is not None
        applied = values.copy() if channels > 1 else values[:, 0].copy()
        PanelCorrection(tonal=term).apply(applied, x, y, _WIDTH, _HEIGHT)
        np.testing.assert_allclose(applied.reshape(500, -1), expected, rtol=1e-12, atol=1e-15)


@pytest.mark.parametrize("channels", [1, 3])
def test_gradients_do_not_absorb_the_vignetting_that_is_left_in(channels: int) -> None:
    """Without the vignetting correction the falloff stays; it is not a slope of the sky."""
    rng = np.random.default_rng(5 + channels)
    panels = _panels(rng, channels)
    samples, stars = _samples(rng, panels, channels), _stars(rng, panels, channels)
    solution = solve_tonal(_problem(len(panels), channels, vignetting=False), samples, stars)

    np.testing.assert_array_equal(solution.vignetting, 0.0)
    assert not solution.vignetting_constrained.any()
    for index, panel in enumerate(panels):
        assert _gradient_error(solution.gradient[index], panel) < 0.002, index
    for side, (panel_index, values, uv, radius) in enumerate(
        (
            (samples.first, samples.first_values, samples.first_uv, samples.first_radius),
            (samples.second, samples.second_values, samples.second_uv, samples.second_radius),
        )
    ):
        for index in range(len(panels)):
            mine = panel_index == index
            assert not mine.any() or solution.corrected(
                index, values[mine], uv[mine], radius[mine]
            ).min() > 0, side


def test_flat_panels_keep_their_gradients_without_the_vignetting_term() -> None:
    """Panels without falloff are the usual reason to switch the correction off."""
    rng = np.random.default_rng(6)
    panels = _panels(rng, 1)
    flat = np.zeros((1, 3))
    solution = solve_tonal(
        _problem(len(panels), 1, vignetting=False),
        _samples(rng, panels, 1, curves=flat),
        _stars(rng, panels, 1, flat),
    )

    for index, panel in enumerate(panels):
        assert _gradient_error(solution.gradient[index], panel) < 0.002, index
    assert all(pair.after_step.max() <= 0.01 for pair in solution.pairs)
