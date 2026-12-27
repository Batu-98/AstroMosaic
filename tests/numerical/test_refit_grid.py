"""The size of a fixed grid is fitted again when a new projection leaves a part out (4.4)."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest

from astromosaic.core import Region
from astromosaic.geometry import SkyProjection
from astromosaic.pipeline.framing import refit_grid, shown_sky
from astromosaic.pipeline.mosaic import RenderSpec, reprojected_grid

# 150 x 60 degrees at 0.1 degree per pixel, as wide as a Milky Way panorama.
_WIDE = RenderSpec((83.0, 12.0), (1501, 601), 360.0, 17.0, projection="CAR")
_ALL = np.ones((300, 750), np.bool_)


def _inside(grid: RenderSpec, pixels: np.ndarray) -> np.ndarray:
    region = grid.output_region()
    x, y = pixels.T
    return (x >= -0.5) & (x <= region.width - 0.5) & (y >= -0.5) & (y <= region.height - 0.5)


@pytest.mark.parametrize("projection", ("MER", "ZEA", "STG", "PANINI"))
def test_the_fitted_grid_shows_the_picture_again(projection: SkyProjection) -> None:
    shown = shown_sky(_WIDE, _ALL)
    assert shown is not None
    grid = reprojected_grid(_WIDE, projection)
    before = _inside(grid, grid.output_geometry().inverse(shown.sky)).mean()
    refit = refit_grid(grid, shown)
    if projection == "ZEA":
        # An equal-area plane needs less width, but the corners bend outward in height.
        assert before < 0.995
    assert refit is not None and refit.grid == grid
    assert refit.left_out == pytest.approx(1 - before, abs=0.005)
    fitted = refit.fitted
    assert _inside(fitted, fitted.output_geometry().inverse(shown.sky)).all()
    kept = ("center", "scale_arcsec", "rotation_deg", "projection", "panini_distance")
    assert all(getattr(fitted, name) == getattr(grid, name) for name in kept)
    assert refit_grid(fitted, shown) is None, "an accepted fit is not offered again"


def test_no_offer_without_a_loss() -> None:
    shown = shown_sky(_WIDE, _ALL)
    assert shown is not None and refit_grid(replace(_WIDE, crop=None), shown) is None
    # A narrow field looks the same in every projection.
    narrow = replace(_WIDE, scale_arcsec=10.0)
    shown = shown_sky(narrow, _ALL)
    assert shown is not None
    for projection in ("TAN", "ZEA", "STG", "MER", "PANINI"):
        assert refit_grid(reprojected_grid(narrow, projection), shown) is None


def test_the_fit_follows_the_picture_and_not_its_empty_parts() -> None:
    covered = np.zeros((601, 1501), np.bool_)
    covered[200:400, 500:1000] = True
    shown = shown_sky(_WIDE, covered)
    assert shown is not None
    pixels = _WIDE.output_geometry().inverse(shown.sky)
    assert pixels.min(axis=0) == pytest.approx((500, 200), abs=8)
    assert pixels.max(axis=0) == pytest.approx((999, 399), abs=8)
    # The same places through a crop, a shift and a picture of another size.
    moved = replace(_WIDE, crop=Region(400, 100, 700, 400), shift=(30.0, -20.0))
    part = shown_sky(moved, np.ones((40, 70), np.bool_))
    assert part is not None
    x, y = moved.output_geometry().inverse(part.sky).T
    assert (x.min(), x.max()) == pytest.approx((4.5, 694.5))
    assert (y.min(), y.max()) == pytest.approx((4.5, 394.5))
    assert shown_sky(_WIDE, np.zeros((5, 5), np.bool_)) is None


def test_a_shift_and_a_crop_end_in_a_fit() -> None:
    shown = shown_sky(_WIDE, _ALL)
    assert shown is not None
    refit = refit_grid(replace(_WIDE, shift=(300.0, 0.0)), shown)
    assert refit is not None and refit.left_out == pytest.approx(0.2, abs=0.01)
    assert refit.fitted.shift == (0.0, 0.0)
    assert _inside(refit.fitted, refit.fitted.output_geometry().inverse(shown.sky)).all()


def test_what_a_projection_cannot_show_well_does_not_count() -> None:
    # Up to 85 degrees of latitude: Mercator at the limit of 3 ends near 70 degrees.
    tall = RenderSpec((0.0, 0.0), (1201, 1701), 360.0, projection="CAR")
    shown = shown_sky(tall, _ALL)
    assert shown is not None
    refit = refit_grid(reprojected_grid(tall, "MER"), shown)
    assert refit is not None
    top = refit.fitted.output_region().height / 2 * np.radians(0.1)
    assert np.cosh(top) == pytest.approx(3, rel=0.1)
    assert refit_grid(refit.fitted, shown) is None
    # A gnomonic grid cannot reach 90 degrees; the fit ends where Auto Frame leaves TAN.
    whole = RenderSpec((0.0, 0.0), (3601, 1801), 360.0, projection="CAR")
    shown = shown_sky(whole, _ALL)
    assert shown is not None
    refit = refit_grid(reprojected_grid(whole, "TAN"), shown)
    assert refit is not None
    assert refit.fitted.size[0] / 2 == pytest.approx(
        np.degrees(np.tan(np.radians(75))) / 0.1, rel=0.1
    )
    # A size beyond any grid is no offer.
    assert refit_grid(reprojected_grid(replace(whole, scale_arcsec=1e-12), "TAN"), shown) is None
