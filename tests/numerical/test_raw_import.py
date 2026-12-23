"""Check camera RAW metadata, development and conversion on synthetic DNG files."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import rawpy
from raw_dng import write_dng


@pytest.mark.parametrize(("orientation", "flip"), [(1, 0), (3, 3), (6, 6), (8, 5)])
def test_written_dng_is_a_readable_camera_file(tmp_path: Path, orientation: int, flip: int) -> None:
    path = tmp_path / "panel.dng"
    mosaic = np.arange(64 * 96, dtype=np.uint16).reshape(64, 96)
    write_dng(path, mosaic, orientation=orientation, black=(600, 610, 620, 640))
    with rawpy.imread(str(path)) as raw:
        assert (raw.sizes.width, raw.sizes.height, raw.sizes.flip) == (96, 64, flip)
        assert raw.black_level_per_channel == [600, 610, 640, 620]  # R, G, B, second G
        assert raw.white_level == 16383
        assert np.any(raw.rgb_xyz_matrix)
        np.testing.assert_allclose(raw.camera_whitebalance[:3], (2.0, 1.0, 1.43), rtol=1e-3)
        np.testing.assert_array_equal(raw.raw_image_visible, mosaic)
        assert raw.other.shutter_speed == 10 and raw.other.aperture == 4
        assert raw.other.focal_length == 24
