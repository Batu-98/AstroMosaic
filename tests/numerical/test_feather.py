"""Feather weights of R5b blending."""

import numpy as np

from astromosaic.pipeline.feather import FEATHER_FLOOR, feather_weight, feather_width


def test_feather_rises_from_the_frame_edge_to_one() -> None:
    x = np.array([-0.5, 9.5, 19.5, 50.0, 99.5])
    weight = feather_weight(x, np.full(5, 40.0), 100, 80, 20.0)
    # The edge has the floor, half the feather is the smoothstep midpoint, beyond is one.
    np.testing.assert_allclose(weight, [FEATHER_FLOOR, 0.5, 1.0, 1.0, FEATHER_FLOOR])
    assert np.all(np.diff(feather_weight(np.arange(0, 20.0), np.full(20, 40.0), 100, 80, 20)) > 0)


def test_no_feather_gives_ones_and_the_default_follows_the_short_side() -> None:
    np.testing.assert_array_equal(feather_weight(np.zeros(3), np.zeros(3), 10, 10, 0), 1.0)
    assert feather_width(6000, 4000) == 600.0
