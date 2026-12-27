"""The numbers of the H-alpha blend: fit, star step, gain and the formula."""

from __future__ import annotations

from math import exp

import numpy as np
import pytest
from numpy.typing import NDArray

from astromosaic.photometry.halpha import (
    MIN_BLOCKS,
    HalphaTone,
    add_halpha,
    clean_stars,
    fit_frame,
    frame_ratio,
    layer_gain,
    scatter,
    smooth_layer,
    star_sigmas,
)

FloatArray = NDArray[np.float64]


type Blocks = tuple[FloatArray, FloatArray, FloatArray, FloatArray, FloatArray]


def _blocks(count: int = 6_000) -> Blocks:
    """Own red, own green, color red and places of blocks; 3 % hold a bright nebula."""
    rng = np.random.default_rng(5)
    x, y = rng.uniform(-0.5, 0.5, count), rng.uniform(-0.75, 0.75, count)
    color = 0.05 + 0.03 * np.exp(-((x - 0.1) ** 2) / 0.05) + rng.normal(0, 2e-3, count)
    green = 0.02 + 0.4 * color + 0.01 * y + rng.normal(0, 2e-3, count)
    red = 0.9 * green + 0.12 * color + 0.004 - 0.003 * x + 0.002 * y + rng.normal(0, 5e-4, count)
    red[: count * 3 // 100] += rng.uniform(0.01, 0.2, count * 3 // 100)
    return red, green, color, x, y


def test_fit_finds_the_other_light() -> None:
    red, green, color, x, y = _blocks()
    fit = fit_frame(red, green, color, x, y)
    assert fit is not None
    assert fit.green == pytest.approx(0.9, abs=0.02) and fit.red == pytest.approx(0.12, abs=0.02)
    assert fit.plane == pytest.approx((0.004, -0.003, 0.002), abs=5e-4)
    assert fit.noise == pytest.approx(5e-4, rel=0.15)
    assert fit.blocks == red.size
    # The nebula stays in the light that is left over.
    left = red - fit.green * green - fit.red * color - fit.plane[0]
    assert np.median(left[:180]) > 0.08


def test_fit_leaves_out_blocks_without_a_value() -> None:
    red, green, color, x, y = _blocks()
    x[:50], y[50:100] = np.nan, np.inf  # a place that the frame does not reach
    clean = fit_frame(red[1000:], green[1000:], color[1000:], x[1000:], y[1000:])
    red[100:400], green[400:700], color[700:1000] = np.nan, np.inf, np.nan
    assert fit_frame(red, green, color, x, y) == clean


def test_too_few_blocks_give_no_fit() -> None:
    assert MIN_BLOCKS == 2_000
    red, green, color, x, y = _blocks(1_999)
    assert fit_frame(red, green, color, x, y) is None
    red, green, color, x, y = _blocks(2_050)
    red[:51] = np.nan
    assert fit_frame(red, green, color, x, y) is None


def test_a_perfect_fit_does_not_reject_everything() -> None:
    _, green, color, x, y = _blocks()
    fit = fit_frame(0.5 * green + 0.1 * color, green, color, x, y)
    assert fit is not None
    assert fit.green == pytest.approx(0.5, abs=1e-6) and fit.noise < 1e-9


@pytest.mark.parametrize("star_light", [-100, -40, 60])
def test_star_light_scales_the_color_share_and_fits_the_rest_again(star_light: int) -> None:
    red, green, color, x, y = _blocks()
    plain, changed = (fit_frame(red, green, color, x, y, value) for value in (0, star_light))
    assert plain is not None and changed is not None
    assert changed.red == pytest.approx(plain.red * (1 + star_light / 100))
    # Green carries color light, so its share moves the other way.
    assert (changed.green - plain.green) * star_light < 0
    used = red - changed.green * green - changed.red * color
    used -= changed.plane[0] + changed.plane[1] * x + changed.plane[2] * y
    assert abs(np.median(used)) < 2 * changed.noise


def test_ratio_uses_blocks_that_are_bright_in_both_frames() -> None:
    rng = np.random.default_rng(2)
    light = np.r_[rng.uniform(0.1, 0.4, 80), rng.normal(0, 0.001, 5_000)]
    noise = 0.004
    other = light / 1.25
    other[:5] = np.nan
    assert frame_ratio(light, other, noise) == pytest.approx(1.25)
    assert frame_ratio(light[31:], other[31:], noise) == 1.0  # 49 blocks
    # Light that only one frame shows says nothing about their brightness.
    light[100:300], other[300:500] = 0.3, 0.3
    assert frame_ratio(light, other, noise) == pytest.approx(1.25)
    assert frame_ratio(light[31:], other[31:], noise) == 1.0


def _star_field() -> tuple[NDArray[np.float32], NDArray[np.float32], NDArray[np.bool_]]:
    rng = np.random.default_rng(8)
    layer = rng.normal(0, 1, (80, 80)).astype(np.float32)
    guide = rng.normal(0, 1, (80, 80)).astype(np.float32)
    return layer, guide, np.ones((80, 80), dtype=np.bool_)


def test_star_step_needs_a_star_in_the_color_picture() -> None:
    layer, guide, valid = _star_field()
    star, hole, knot = (20, 20), (20, 50), (55, 40)
    layer[star], guide[star] = 60, 80
    layer[hole], guide[hole] = -40, 80  # too much taken off a star
    layer[knot] = 50  # a small bright knot only in H-alpha
    before = layer.copy()
    out = clean_stars(layer, guide, valid, 7, 1.0, 1.0)
    assert abs(out[star]) < 3 and abs(out[hole]) < 3
    assert out[knot] == layer[knot]
    assert out.dtype == np.float32
    np.testing.assert_array_equal(layer, before)
    # A star reaches one pixel further than its hit in the color picture.
    layer[20, 21] = 30
    assert abs(clean_stars(layer, guide, valid, 7, 1.0, 1.0)[20, 21]) < 3


def test_star_step_does_not_read_masked_pixels() -> None:
    layer, guide, valid = _star_field()
    layer[30, 30], guide[30, 30] = 60, 80
    valid[:, 32:] = False
    layer[:, 32:] = 900
    guide[:, 32:] = 900
    masked = clean_stars(layer, guide, valid, 7, 1.0, 1.0)
    layer[:, 32:], guide[:, 32:] = np.nan, np.nan
    empty = clean_stars(layer, guide, valid, 7, 1.0, 1.0)
    np.testing.assert_array_equal(masked[:, :32], empty[:, :32])
    assert abs(masked[30, 30]) < 5


def test_star_step_keeps_the_sky_at_a_corner_of_the_mask() -> None:
    layer, guide, valid = _star_field()
    layer, guide = layer + 20, guide + 50  # linear sky is not zero
    valid[33:, :], valid[:, 33:] = False, False
    guide[32, 32] = 47
    out = clean_stars(layer, guide, valid, 7, 1.0, 1.0)
    np.testing.assert_array_equal(out[valid], layer[valid])
    guide[31, 31], layer[31, 31] = 130, 80
    assert 17 < clean_stars(layer, guide, valid, 7, 1.0, 1.0)[31, 31] < 23


def test_smoothing_ignores_masked_pixels() -> None:
    layer = np.full((40, 40), 3, dtype=np.float32)
    valid = np.ones((40, 40), dtype=np.bool_)
    valid[:, 20:] = False
    layer[:, 20:] = np.nan
    out = smooth_layer(layer, valid, 2.5)
    np.testing.assert_allclose(out[:, :20], 3, rtol=1e-5)
    assert (out[:, 20:] == 0).all() and out.dtype == np.float32
    np.testing.assert_array_equal(smooth_layer(layer, valid, 0)[:, :20], layer[:, :20])


def test_empty_sky_gets_no_gain() -> None:
    assert layer_gain(p995=1e-3, noise=8e-4) == pytest.approx(0.36 / 8e-3)
    assert layer_gain(p995=0.05, noise=8e-4) == pytest.approx(0.36 / 0.05)
    assert layer_gain(p995=0.0, noise=0.0) == 0.0


def _picture() -> tuple[NDArray[np.float32], NDArray[np.float32]]:
    rng = np.random.default_rng(1)
    pixels = rng.uniform(0, 0.45, (30, 40, 3)).astype(np.float32)
    layer = np.dstack((rng.normal(0.02, 0.03, (30, 40)), rng.uniform(0, 1, (30, 40))))
    layer[0, 0] = 0.08, 0.7
    return pixels, layer.astype(np.float32)


TONE = HalphaTone(strength=50, threshold=1.0, gain=7.0, noise=0.004)


def test_blend_formula_and_limits() -> None:
    pixels, layer = _picture()
    before = pixels.copy()
    add_halpha(pixels, layer, TONE, white=0.5)
    np.testing.assert_array_equal(pixels[..., 1:], before[..., 1:])
    assert (pixels[..., 0] >= before[..., 0]).all()
    assert (pixels[..., 0] <= np.maximum(before[..., 0], 0.5)).all()
    light, w = float(layer[0, 0, 0]), float(layer[0, 0, 1])
    r = float(before[0, 0, 0])
    x = TONE.gain * 0.5 * w * max(0.0, light - TONE.threshold * TONE.noise)
    assert x > 0.1
    assert pixels[0, 0, 0] == pytest.approx(r + (0.5 - r) * (1 - exp(-x)), rel=1e-6)
    # Nothing below the threshold is added.
    dark = layer[..., 0] <= 0.004
    np.testing.assert_array_equal(pixels[dark], before[dark])


def test_strength_zero_changes_nothing() -> None:
    pixels, layer = _picture()
    before = pixels.copy()
    add_halpha(pixels, layer, HalphaTone(0, 0.0, 7.0, 0.004), white=0.5)
    np.testing.assert_array_equal(pixels, before)


def test_red_above_white_stays() -> None:
    pixels, layer = _picture()
    pixels[0, 0, 0] = 0.8
    add_halpha(pixels, layer, TONE, white=0.5)
    assert pixels[0, 0, 0] == np.float32(0.8)


def test_bright_light_ends_at_white() -> None:
    pixels, layer = _picture()
    layer[0, 0] = 1e6, 1
    add_halpha(pixels, layer, TONE, white=0.5)
    assert pixels[0, 0, 0] == pytest.approx(0.5)
    assert pixels[..., 0].max() <= 0.5


@pytest.mark.parametrize("white", [0.3, 0.6, 0.8, 0.99])
def test_red_does_not_round_up_past_white(white: float) -> None:
    pixels, layer = _picture()
    pixels[..., 0] = 0.1
    pixels[0, 1, 0] = np.nextafter(np.float32(white), np.float32(0))
    layer[...] = 1e6, 1
    before = pixels.copy()
    add_halpha(pixels, layer, TONE, white)
    assert float(pixels[..., 0].max()) <= white
    assert (pixels >= before).all()


def test_a_layer_without_gain_changes_nothing() -> None:
    pixels, layer = _picture()
    layer[0, 0] = np.inf, 1
    before = pixels.copy()
    add_halpha(pixels, layer, HalphaTone(50, 0.0, 0.0, 0.0), white=0.5)
    np.testing.assert_array_equal(pixels, before)


def test_missing_light_and_missing_pixels_are_left_alone() -> None:
    pixels, layer = _picture()
    layer[0, 0, 0] = np.nan
    pixels[0, 1] = np.nan
    layer[0, 1] = 0.08, 1
    pixels[0, 2, 0], layer[0, 2] = -0.01, (0.08, 1)
    before = pixels.copy()
    add_halpha(pixels, layer, TONE, white=0.5)
    np.testing.assert_array_equal(pixels[0, :2], before[0, :2])
    assert pixels[0, 2, 0] > 0  # negative red is a valid value and rises like any other


def test_scatter_reads_the_lower_half() -> None:
    values = np.random.default_rng(3).normal(5, 0.2, 200_000).astype(np.float32)
    assert scatter(values) == pytest.approx(0.2, rel=0.02)
    bright = np.concatenate((values, np.full(10_000, 50, np.float32)))  # a nebula
    assert scatter(bright) == pytest.approx(0.2, rel=0.08)


def test_star_sigmas_measure_the_fine_scatter() -> None:
    rng = np.random.default_rng(4)
    slope = np.linspace(0, 0.5, 256)[None, :]
    layer = (slope + rng.normal(0, 0.01, (256, 256))).astype(np.float32)
    guide = (2 * slope + rng.normal(0, 0.03, (256, 256))).astype(np.float32)
    valid = np.ones((256, 256), dtype=np.bool_)
    layer[:40], valid[:40] = np.nan, False
    found = star_sigmas(layer, guide, valid, 5)
    assert found == pytest.approx((0.01, 0.03), rel=0.1)
