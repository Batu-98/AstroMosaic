"""Star flux pairs for the R5a tonal solve on two synthetic overlapping panels."""

import json
from dataclasses import asdict, replace
from math import cos, radians
from pathlib import Path

import numpy as np
import pytest
from numpy.typing import NDArray
from warp_reference import _geometry

from astromosaic.core import Region
from astromosaic.core.job import DEFAULT_JOB_CONTEXT
from astromosaic.geometry import PanelGeometry, sky_output_wcs
from astromosaic.io.decode_cache import CacheLevel
from astromosaic.photometry.tonal import vignetting
from astromosaic.pipeline.step_store import StepStore
from astromosaic.pipeline.tonal_fit import (
    TonalPanel,
    TonalSettings,
    fit_tonal,
    sample_overlaps,
    tonal_report,
)
from astromosaic.pipeline.tonal_stars import measure_star_pairs

_SIZE = (1200, 800)
_SCALE = 30.0
_CURVE = np.array([-0.25, -0.1, 0.0])
_CLIP = 4000.0


def _panel_geometry(ra: float, rotation: float) -> PanelGeometry:
    return _geometry(
        sky_output_wcs((ra, 20.0), _SIZE, _SCALE, rotation, Region(0, 0, *_SIZE), projection="TAN")
    )


def _render(
    geometry: PanelGeometry,
    stars: tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.float64]],
    gain: NDArray[np.float64],
    rng: np.random.Generator,
    noise: float = 1.0,
) -> NDArray[np.float32]:
    width, height = _SIZE
    y, x = np.mgrid[0:height, 0:width].astype(np.float64)
    radius = np.hypot(x - (width - 1) / 2, y - (height - 1) / 2) / (np.hypot(width, height) / 2)
    light = np.zeros((height, width))
    sky_x, sky_y, flux = stars
    from astropy.coordinates import SkyCoord

    positions = geometry.inverse(SkyCoord(sky_x, sky_y, unit="deg"))
    for (px, py), f in zip(positions, flux, strict=True):
        if not (6 <= px < width - 6 and 6 <= py < height - 6):
            continue
        x0, y0 = int(px), int(py)
        ys, xs = np.mgrid[y0 - 6 : y0 + 7, x0 - 6 : x0 + 7]
        stamp = f / (2 * np.pi * 1.3**2) * np.exp(-((xs - px) ** 2 + (ys - py) ** 2) / (2 * 1.3**2))
        light[y0 - 6 : y0 + 7, x0 - 6 : x0 + 7] += stamp
    curve = vignetting(_CURVE, radius)
    planes = []
    for channel, scale in enumerate((1.0, 0.8, 0.6)):
        value = curve * (100.0 * scale + light * scale) / gain[channel]
        value += rng.normal(0, noise, value.shape)
        planes.append(np.minimum(value, _CLIP))
    return np.stack(planes, axis=-1).astype(np.float32)


def _levels(pixels: NDArray[np.float32]) -> tuple[CacheLevel, CacheLevel]:
    height, width = pixels.shape[:2]
    valid = np.ones((height, width), np.bool_)
    reduced = (
        pixels[: height // 8 * 8, : width // 8 * 8]
        .reshape(height // 8, 8, width // 8, 8, 3)
        .mean(axis=(1, 3))
    )
    return (
        CacheLevel(1, pixels, valid),
        CacheLevel(8, reduced.astype(np.float32), np.ones(reduced.shape[:2], np.bool_)),
    )


def test_star_pairs_measure_gain_and_vignetting_ratios() -> None:
    rng = np.random.default_rng(3)
    shift = 0.55 * _SIZE[0] * _SCALE / 3600 / cos(radians(20))
    geometries = [_panel_geometry(150.0, 0.0), _panel_geometry(150.0 + shift, 4.0)]
    count = 900
    stars = (
        rng.uniform(149.5, 150.5 + shift, count),
        rng.uniform(16.7, 23.3, count),
        rng.uniform(2000, 40000, count),
    )
    # Some stars saturate; their pairs must be rejected.
    stars[2][:40] = 400000
    gains = [np.array([1.0, 1.0, 1.0]), np.array([1.25, 1.25, 1.25])]
    panels = []
    for index, (geometry, gain) in enumerate(zip(geometries, gains, strict=True)):
        full, reduced = _levels(_render(geometry, stars, gain, rng))
        panels.append(TonalPanel(str(index), reduced, geometry, *_SIZE, 0, full=full))

    samples = sample_overlaps(panels, DEFAULT_JOB_CONTEXT)
    pairs = measure_star_pairs(panels, samples, DEFAULT_JOB_CONTEXT)
    assert pairs is not None
    assert len(pairs) >= 40
    assert np.all(pairs.channel == 1)
    expected = np.log(
        vignetting(_CURVE, pairs.first_radius) / vignetting(_CURVE, pairs.second_radius)
    ) - np.log(gains[0][pairs.channel] / gains[1][pairs.channel])
    error = np.log(pairs.first_flux / pairs.second_flux) - expected
    assert abs(float(np.median(error))) < 0.005
    assert float(np.percentile(np.abs(error), 95)) < 0.05

    terms, solution = fit_tonal(panels, TonalSettings(), DEFAULT_JOB_CONTEXT)
    assert solution.star_pairs == len(pairs)
    moving = 1 - solution.references[0]
    fitted = np.exp(solution.log_gain[moving] - solution.log_gain[solution.references[0]])
    true = gains[moving] / gains[solution.references[0]]
    np.testing.assert_allclose(fitted, true, rtol=0.01)
    assert terms[moving] is not None

    # The report carries plain values for the CLI JSON.
    report = tonal_report(solution)
    json.dumps(asdict(report))
    assert len(report.seams) == 1 and report.references == (solution.references[0] + 1,)
    assert report.gains[moving] == pytest.approx(true[0], rel=0.01)
    assert report.seams[0].after_percent < report.seams[0].before_percent
    assert any(line.startswith("Seam steps after the solve") for line in report.lines())
    # The desktop preview shows the summary and the largest step only.
    assert len(report.lines(worst=1, notes=False)) == 3


def test_samples_skip_the_estimated_foreground() -> None:
    rng = np.random.default_rng(5)
    shift = 0.55 * _SIZE[0] * _SCALE / 3600 / cos(radians(20))
    geometries = [_panel_geometry(150.0, 0.0), _panel_geometry(150.0 + shift, 4.0)]
    # Typical night-sky stars: single pixels a few noise levels high on the 8× level.
    # They cover both panels, so no part of the sky is starless.
    stars = (
        rng.uniform(144.0, 162.0, 3000),
        rng.uniform(16.0, 24.0, 3000),
        rng.uniform(200, 4000, 3000),
    )
    panels = []
    for index, geometry in enumerate(geometries):
        # Sky noise as in real exposures, so stars stay single peaks on the 8× level.
        pixels = _render(geometry, stars, np.ones(3), rng, noise=15.0)
        if index == 0:
            # Dark ground over the bottom quarter of the first panel.
            pixels[600:] = 5 + rng.normal(0, 1, pixels[600:].shape)
        full, reduced = _levels(pixels)
        panels.append(TonalPanel(str(index), reduced, geometry, *_SIZE, 0, find_sky=True))

    samples = sample_overlaps(panels, DEFAULT_JOB_CONTEXT)
    rows = (samples.first_uv[:, 1] + 1) / 2 * (_SIZE[1] - 1)
    assert samples.first.size > 30
    assert rows.max() < 600


def test_stored_solutions_are_reused_until_the_panels_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import astromosaic.pipeline.tonal_fit as tonal_fit

    rng = np.random.default_rng(9)
    shift = 0.55 * _SIZE[0] * _SCALE / 3600 / cos(radians(20))
    geometries = [_panel_geometry(150.0, 0.0), _panel_geometry(150.0 + shift, 4.0)]
    stars = (
        rng.uniform(149.5, 150.5 + shift, 600),
        rng.uniform(16.7, 23.3, 600),
        rng.uniform(2000, 40000, 600),
    )
    panels = []
    for index, (geometry, gain) in enumerate(zip(geometries, (1.0, 1.2), strict=True)):
        full, reduced = _levels(_render(geometry, stars, np.full(3, gain), rng))
        panels.append(TonalPanel(str(index), reduced, geometry, *_SIZE, 0, full=full))
    folder = tmp_path / "steps"
    monkeypatch.setattr(tonal_fit, "_cached", None)  # the same keys as another test
    first = StepStore(folder)
    _, solved = fit_tonal(panels, TonalSettings(), DEFAULT_JOB_CONTEXT, store=first)
    assert len(list(folder.glob("*.npz"))) == 1

    # A new process has no memory cache; the stored solution replaces the solve.
    monkeypatch.setattr(tonal_fit, "_cached", None)
    monkeypatch.setattr(tonal_fit, "solve_tonal", None)  # fails if the solve runs
    second = StepStore(folder)
    terms, loaded = fit_tonal(panels, TonalSettings(), DEFAULT_JOB_CONTEXT, store=second)
    np.testing.assert_array_equal(loaded.log_gain, solved.log_gain)
    np.testing.assert_array_equal(loaded.gradient, solved.gradient)
    assert loaded.pairs[0].after_step.tolist() == solved.pairs[0].after_step.tolist()
    assert loaded.references == solved.references and loaded.notes == solved.notes
    assert terms[1] is not None

    # Another panel key (a changed source or mask) misses the store and solves again.
    monkeypatch.setattr(tonal_fit, "_cached", None)
    changed = [panels[0], replace(panels[1], key="changed")]
    with pytest.raises(TypeError):
        fit_tonal(changed, TonalSettings(), DEFAULT_JOB_CONTEXT, store=StepStore(folder))
    # An unreadable file counts as missing.
    monkeypatch.setattr(tonal_fit, "_cached", None)
    next(folder.glob("*.npz")).write_bytes(b"broken")
    with pytest.raises(TypeError):
        fit_tonal(panels, TonalSettings(), DEFAULT_JOB_CONTEXT, store=StepStore(folder))


def test_the_report_flags_seams_with_few_held_out_samples() -> None:
    from astromosaic.pipeline.tonal_fit import TonalReport, TonalSeam

    report = TonalReport(
        seams=(TonalSeam(1, 2, 30.0, 12.0, False, 4), TonalSeam(1, 3, 20.0, 1.0, False, 40)),
        gains=(1.0, 1.0, 1.0), references=(1,), corner_vignetting_percent=(None,),
        star_pairs=0, training_samples=100, seconds=0.1, notes=(),
    )  # fmt: skip
    lines = report.lines()
    assert "Seam 1 / 2: 30.0% to 12.0% (4 held-out samples)" in lines
    assert "Seam 1 / 3: 20.0% to 1.0%" in lines
