"""Tests for display buffer helpers."""

import numpy as np

from astromosaic.display import luma_histogram_bins


def test_luma_histogram_bins_empty() -> None:
    empty = np.empty((0, 0, 4), dtype=np.float32)
    assert luma_histogram_bins(empty) is None


def test_luma_histogram_bins_all_transparent() -> None:
    rgba = np.ones((16, 16, 4), dtype=np.float32)
    rgba[..., 3] = 0.5
    assert luma_histogram_bins(rgba) is None


def test_luma_histogram_bins_gradient() -> None:
    rgba = np.zeros((16, 64, 4), dtype=np.float32)
    grad = np.linspace(0.0, 1.0, 64, dtype=np.float32)
    rgba[..., 0] = grad
    rgba[..., 1] = grad
    rgba[..., 2] = grad
    rgba[..., 3] = 1.0

    result = luma_histogram_bins(rgba)
    assert result is not None
    assert result.dtype == np.float32
    assert result.shape == (64,)
    assert float(result.max()) == 1.0
    assert float(result.min()) >= 0.0
