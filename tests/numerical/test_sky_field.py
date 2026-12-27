"""The size of the panorama decides which projection is suggested (4.6)."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pytest

from astromosaic.core import Region
from astromosaic.core.job import JobContext
from astromosaic.geometry import sky_output_geometry
from astromosaic.pipeline.framing import (
    SkyField,
    measure_field,
    panini_width,
    recommend_projection,
)

_SIZE = Region(0, 0, 90, 60)  # 73.7 x 53.1 degrees


def _field(centers: Sequence[tuple[float, float]], *, scale_deg: float = 1 / 1.047) -> SkyField:
    panels = [
        (
            Path(f"{i}.fits"),
            sky_output_geometry(
                center, (90, 60), scale_deg * 3600, 0.0, _SIZE, projection="TAN"
            ),
            _SIZE,
        )
        for i, center in enumerate(centers)
    ]
    field = measure_field(panels, JobContext())
    assert field is not None
    return field


def _half(pixels: int) -> float:
    return float(np.degrees(np.arctan(np.radians(pixels / 2 / 1.047))))


def test_a_level_row_suits_mercator() -> None:
    field = _field([(ra, 0.0) for ra in (300.0, 340.0, 20.0, 60.0)])
    assert field.row and not field.overhead
    assert field.width_deg == pytest.approx(120 + 2 * _half(90), abs=0.5)
    assert field.height_deg == pytest.approx(2 * _half(60), abs=0.5)
    assert recommend_projection(field) == "MER"


def test_a_full_turn_has_no_gap() -> None:
    field = _field([(ra, 10.0) for ra in range(0, 360, 40)])
    assert field.width_deg == 360 and field.row and not field.overhead
    assert recommend_projection(field) == "MER"


def test_a_picture_with_the_zenith_suits_a_dome() -> None:
    field = _field([(ra, 70.0) for ra in range(0, 360, 60)])
    assert field.row and field.overhead
    assert recommend_projection(field) == "ZEA"


def test_a_tilted_row_is_no_level_row() -> None:
    field = _field([(0.0, dec) for dec in (-60.0, -20.0, 20.0, 60.0)])
    assert not field.row
    assert recommend_projection(field) == "ZEA"


def test_a_narrow_field_stays_natural() -> None:
    field = _field([(10.0, 20.0), (12.0, 20.0)], scale_deg=0.05)
    assert field.radius_deg < 5 and recommend_projection(field) == "TAN"
    assert measure_field([], JobContext()) is None


def test_the_width_of_a_panini_picture() -> None:
    # Rectilinear at a distance of 0: 1 / cos^2 reaches 3 at 54.7 degrees.
    assert panini_width(0.0, 3.0) == pytest.approx(109.5, abs=1)
    assert panini_width(1.0, 2.0) < panini_width(1.0, 3.0) < 300
