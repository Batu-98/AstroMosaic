from astromosaic.core import Region
from astromosaic.pipeline.mosaic import RenderSpec, reprojected_grid


def test_reprojected_grid_keeps_center_scale_size() -> None:
    spec = RenderSpec((120.0, -30.0), (4000, 1500), 30.0, 2.5, Region(10, 10, 100, 100))
    grid = reprojected_grid(spec, "CAR")
    assert (grid.center, grid.size, grid.scale_arcsec, grid.rotation_deg) == (
        (120.0, -30.0),
        (4000, 1500),
        30.0,
        2.5,
    )
    assert grid.projection == "CAR"
    assert grid.crop is None
    assert grid.panini_distance == spec.panini_distance


def test_reprojected_grid_sets_panini_distance() -> None:
    grid = reprojected_grid(RenderSpec((0.0, 0.0), (10, 10), 1.0), "PANINI", 0.7)
    assert (grid.projection, grid.panini_distance) == ("PANINI", 0.7)
