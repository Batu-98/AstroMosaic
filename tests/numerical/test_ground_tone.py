"""Numerical tests for the S5 per-channel ground tone solver and correction helper."""

import numpy as np
import pytest
from numpy.typing import NDArray

from astromosaic.photometry import PanelCorrection, TonalTerms
from astromosaic.photometry.ground_tone import (
    _FLOOR,
    MIN_PAIR_PIXELS,
    GroundPair,
    seam_step,
    solve_ground_tone,
)
from astromosaic.pipeline.ground_tone import toned_correction


def _make_pair(
    rng: np.random.Generator,
    first: int,
    second: int,
    gain_first: NDArray[np.float64],
    gain_second: NDArray[np.float64],
    fit_pixels: int = 2000,
    test_pixels: int = 2000,
    noise: float = 0.01,
) -> GroundPair:
    channels = gain_first.size

    def sample(count: int) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
        level = rng.uniform(0.002, 0.01, size=(count, channels))
        first_px = (level / gain_first) * (1.0 + rng.normal(0.0, noise, size=(count, channels)))
        second_px = (level / gain_second) * (1.0 + rng.normal(0.0, noise, size=(count, channels)))
        return first_px, second_px

    fit_first, fit_second = sample(fit_pixels)
    test_first, test_second = sample(test_pixels)
    return GroundPair(first, second, fit_first, fit_second, test_first, test_second)


def test_solve_ground_tone_recovers_chain_ratios_with_all_anchors() -> None:
    rng = np.random.default_rng(1)
    true_gains = np.array([[1.0, 1.0, 1.0], [1.2, 0.9, 1.1], [1.0, 1.0, 1.0]])
    pairs = [
        _make_pair(rng, 0, 1, true_gains[0], true_gains[1]),
        _make_pair(rng, 1, 2, true_gains[1], true_gains[2]),
    ]

    tone = solve_ground_tone(3, 3, pairs, (True, True, True))

    np.testing.assert_allclose(tone.gains[1] / tone.gains[0], true_gains[1], rtol=0.01)
    np.testing.assert_allclose(tone.gains[1] / tone.gains[2], true_gains[1], rtol=0.01)
    np.testing.assert_allclose(np.mean(np.log(tone.gains), axis=0), 0.0, atol=1e-6)


def test_solve_ground_tone_holds_anchor_subset_mean_log_gain_at_zero() -> None:
    rng = np.random.default_rng(2)
    true_gains = np.array([[1.0, 1.0, 1.0], [1.2, 0.9, 1.1], [1.0, 1.0, 1.0]])
    pairs = [
        _make_pair(rng, 0, 1, true_gains[0], true_gains[1]),
        _make_pair(rng, 1, 2, true_gains[1], true_gains[2]),
    ]

    tone = solve_ground_tone(3, 3, pairs, (True, True, False))

    np.testing.assert_allclose(np.mean(np.log(tone.gains[:2]), axis=0), 0.0, atol=1e-6)
    np.testing.assert_allclose(tone.gains[1] / tone.gains[0], true_gains[1], rtol=0.01)
    np.testing.assert_allclose(tone.gains[1] / tone.gains[2], true_gains[1], rtol=0.01)


def test_solve_ground_tone_skips_small_pair_and_notes_unlinked_panel() -> None:
    rng = np.random.default_rng(3)
    ones = np.ones(3)
    pairs = [
        _make_pair(rng, 0, 1, ones, np.array([1.2, 0.9, 1.1])),
        _make_pair(
            rng, 1, 2, ones, ones, fit_pixels=MIN_PAIR_PIXELS, test_pixels=MIN_PAIR_PIXELS - 1
        ),
    ]

    tone = solve_ground_tone(3, 3, pairs, (True, True, True))

    assert len(tone.steps) == 1
    np.testing.assert_allclose(tone.gains[2], 1.0)
    assert tone.notes == ("Ground panel 3 has no fitted overlap and keeps the sky gain.",)


def test_solve_ground_tone_huber_weights_absorb_small_inconsistent_pair() -> None:
    rng = np.random.default_rng(4)
    ones = np.ones(3)
    pairs = [
        _make_pair(rng, 0, 1, ones, ones, fit_pixels=4000, test_pixels=4000, noise=0.005),
        _make_pair(rng, 1, 2, ones, ones, fit_pixels=4000, test_pixels=4000, noise=0.005),
        _make_pair(
            rng, 0, 2, ones, np.full(3, 1.2), fit_pixels=500, test_pixels=500, noise=0.005
        ),
    ]

    tone = solve_ground_tone(3, 3, pairs, (True, True, True))

    assert len(tone.steps) == 3
    for step in tone.steps[:2]:
        assert max(step.after) < 0.01
    assert min(tone.steps[2].after) > 0.10


def test_seam_step_zero_for_identical_and_expected_ratio_for_scaled() -> None:
    rng = np.random.default_rng(5)
    a = rng.uniform(0.01, 0.05, size=(1000, 3))

    assert seam_step(a, a) == (0.0, 0.0, 0.0)
    assert seam_step(a, 1.1 * a) == pytest.approx((0.1 / 1.05,) * 3, rel=1e-4)


def test_toned_correction_scales_gains_and_preserves_vignetting() -> None:
    gains = np.array([1.1, 0.9, 1.2])

    from_none = toned_correction(None, gains)
    assert from_none.tonal is not None
    assert from_none.tonal.gain == pytest.approx((1.1, 0.9, 1.2))

    existing = PanelCorrection(
        tonal=TonalTerms(gain=(2.0, 2.0, 2.0), vignetting=((0.1, 0.1, 0.1), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0)))
    )
    scaled = toned_correction(existing, gains)
    assert scaled.tonal is not None
    assert scaled.tonal.vignetting[0] == (0.1, 0.1, 0.1)
    assert scaled.tonal.gain == pytest.approx((2.2, 1.8, 2.4))

    mono = toned_correction(existing, np.array([1.5]))
    assert mono.tonal is not None
    assert mono.tonal.gain == pytest.approx((3.0, 3.0, 3.0))


def test_solve_ground_tone_handles_empty_ground_set() -> None:
    tone = solve_ground_tone(0, 3, (), ())

    assert tone.gains.shape == (0, 3)
    assert tone.steps == ()
    assert tone.notes == ()


def test_solve_ground_tone_recovers_mono_pair_ratio() -> None:
    rng = np.random.default_rng(6)
    pair = _make_pair(rng, 0, 1, np.array([1.0]), np.array([1.0 / 1.2]))

    tone = solve_ground_tone(2, 1, [pair], (True, True))

    assert tone.gains.shape == (2, 1)
    np.testing.assert_allclose(tone.gains[1] / tone.gains[0], 1.0 / 1.2, rtol=0.01)


def test_solve_ground_tone_skips_dark_channel_overlap() -> None:
    rng = np.random.default_rng(7)
    ones = np.ones(3)
    dark_pair = _make_pair(
        rng, 1, 2, ones, ones, fit_pixels=MIN_PAIR_PIXELS, test_pixels=MIN_PAIR_PIXELS
    )
    dark_pair.fit_first[:, 2] = _FLOOR
    dark_pair.test_first[:, 2] = _FLOOR
    pairs = [
        _make_pair(rng, 0, 1, ones, np.array([1.2, 0.9, 1.1])),
        dark_pair,
    ]

    tone = solve_ground_tone(3, 3, pairs, (True, True, True))

    assert len(tone.steps) == 1
    np.testing.assert_allclose(tone.gains[2], 1.0)
    assert tone.notes == ("Ground panel 3 has no fitted overlap and keeps the sky gain.",)
