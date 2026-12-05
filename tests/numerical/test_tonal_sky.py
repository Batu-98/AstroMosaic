"""Open-sky estimation for the R5a tonal samples on a synthetic reduced level."""

import numpy as np
from scipy.ndimage import binary_erosion, gaussian_filter

from astromosaic.photometry import SkyWeight, TonalTerms
from astromosaic.pipeline.tonal_sky import sky_estimate, sky_pixels


def _scene(
    rng: np.random.Generator, *, foreground: bool = True
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    height, width = 250, 380
    y, x = np.mgrid[0:height, 0:width]
    radius = np.hypot(x - width / 2, y - height / 2) / np.hypot(width, height) * 2
    sky = 1000 * (1 - 0.4 * radius**2) + rng.normal(0, 25, (height, width))
    stars = rng.random((height, width)) < 0.01
    sky[stars] += rng.uniform(200, 3000, int(stars.sum()))
    mask = np.zeros((height, width), dtype=np.bool_)
    if not foreground:
        return np.repeat(sky[..., None], 3, axis=2).astype(np.float32), ~mask, mask
    # Dark ground across the bottom: no stars, low level.
    ground = y > 190 + 10 * np.sin(x / 25)
    sky[ground] = 150 + rng.normal(0, 8, int(ground.sum()))
    mask |= ground
    # A lit tree: bright, structured foliage on a few-pixel scale.
    tree = (x - 90) ** 2 / 40**2 + (y - 150) ** 2 / 70**2 < 1
    foliage = gaussian_filter(rng.normal(0, 1, (height, width)), 1.5) * 1500 + 1800
    sky[tree] = foliage[tree]
    mask |= tree
    pixels = np.repeat(sky[..., None], 3, axis=2).astype(np.float32)
    return pixels, np.ones((height, width), dtype=np.bool_), mask


def test_sky_pixels_drop_ground_and_lit_trees_but_keep_starry_sky() -> None:
    pixels, valid, foreground = _scene(np.random.default_rng(7))
    sky = sky_pixels(pixels, valid)

    assert not np.any(sky & foreground)
    open_sky = ~foreground
    # The dilated edge around the foreground and the frame border cost a little sky.
    assert sky[open_sky].mean() > 0.85


def test_sky_pixels_keep_a_sky_only_panel() -> None:
    pixels, valid, _ = _scene(np.random.default_rng(11), foreground=False)
    sky = sky_pixels(pixels, valid)

    assert sky.mean() > 0.95


def test_sky_pixels_respect_invalid_pixels() -> None:
    pixels, valid, _ = _scene(np.random.default_rng(13))
    valid[:, :40] = False

    assert not sky_pixels(pixels, valid)[:, :40].any()


def test_sky_weight_fades_out_over_the_foreground() -> None:
    pixels, valid, foreground = _scene(np.random.default_rng(17))
    mask, weight = sky_estimate(pixels, valid)

    assert weight.dtype == np.uint8
    np.testing.assert_array_equal(mask, sky_pixels(pixels, valid))
    # Deep inside the foreground the terms are off; on the sample mask they are on.
    deep = binary_erosion(foreground, iterations=4)
    assert np.percentile(weight[deep], 99) < 10
    assert np.percentile(weight[mask], 5) > 245
    # The weight follows the foreground edge more closely than the sample mask.
    assert np.mean(weight[~foreground] > 128) > np.mean(mask[~foreground])


def test_sky_weight_interpolates_between_grid_centers() -> None:
    grid = np.array([[0, 255], [255, 255]], dtype=np.uint8)
    weight = SkyWeight(grid, 8)
    # Grid pixel i covers source pixels [8 i, 8 i + 8); its center is at 8 i + 3.5.
    x = np.array([3.5, 11.5, 7.5, 0.0, 15.0])
    y = np.array([3.5, 3.5, 3.5, 0.0, 15.0])
    np.testing.assert_allclose(weight.at(x, y), [0.0, 1.0, 0.5, 0.0, 1.0])


def test_tonal_terms_keep_the_foreground_free_of_sky_terms() -> None:
    sky = SkyWeight(np.array([[0, 255]], dtype=np.uint8), 8)
    terms = TonalTerms(gain=(2.0, 2.0, 2.0), offset=(0.1, 0.1, 0.1), sky=sky)
    values = np.ones((2, 3))
    terms.apply(values, np.array([3.5, 11.5]), np.array([3.5, 3.5]), 16, 8)
    np.testing.assert_allclose(values, [[2.0] * 3, [2.1] * 3])


def test_tonal_terms_leave_an_empty_sample_set_alone() -> None:
    """A tile that holds no sample of a panel (a ground panel above its ridge) is a no-op."""
    terms = TonalTerms(gain=(1.1, 1.1, 1.1), offset=(0.01, 0.01, 0.01))
    values = np.empty((0, 3))
    terms.apply(values, np.empty(0), np.empty(0), 100, 100)
    assert values.shape == (0, 3)
