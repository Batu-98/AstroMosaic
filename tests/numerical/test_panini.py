"""General Panini plane against its definition and the rectilinear limit."""

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from astropy.io import fits
from numpy.typing import NDArray
from test_wide_projections import _unit

from astromosaic.geometry.panini import PaniniPlane
from astromosaic.pipeline.mosaic import RenderSpec, preview_mosaic, render_mosaic


@pytest.mark.parametrize("distance", [0.0, 0.5, 1.0, 2.0, 4.0])
def test_panini_round_trips_inside_its_longitude_limit(distance: float) -> None:
    plane = PaniniPlane(distance)
    limit = plane.max_longitude
    lon, lat = np.meshgrid(
        np.linspace(-0.98, 0.98, 41) * limit, np.radians(np.linspace(-80, 80, 33))
    )
    x, y, valid = plane.forward(lon, lat)
    assert valid.all()
    back_lon, back_lat, back_valid = plane.inverse(x, y)
    assert back_valid.all()
    np.testing.assert_allclose(back_lon, lon, atol=1e-9)
    np.testing.assert_allclose(back_lat, lat, atol=1e-9)


def test_panini_matches_its_definition_and_the_rectilinear_limit() -> None:
    lon, lat = np.radians([[30.0, -100.0, 150.0]]), np.radians([[10.0, -40.0, 60.0]])
    x, y, _ = PaniniPlane(1.0).forward(lon, lat)
    scale = 2 / (1 + np.cos(lon))
    np.testing.assert_allclose(x, scale * np.sin(lon))
    np.testing.assert_allclose(y, scale * np.tan(lat))
    # Distance zero is the gnomonic view of a cylinder: x = tan(lon), y = tan(lat) / cos(lon).
    lon, lat = np.radians([[20.0, -60.0]]), np.radians([[30.0, 5.0]])
    x, y, _ = PaniniPlane(0.0).forward(lon, lat)
    np.testing.assert_allclose(x, np.tan(lon))
    np.testing.assert_allclose(y, np.tan(lat) / np.cos(lon))
    # Near the center every distance agrees with the rectilinear scale.
    for distance in (0.0, 1.0, 3.0):
        x, y, _ = PaniniPlane(distance).forward(np.array([1e-4]), np.array([1e-4]))
        np.testing.assert_allclose([x[0], y[0]], [1e-4, 1e-4], rtol=1e-6)


def test_panini_marks_points_outside_its_domain() -> None:
    plane = PaniniPlane(1.0)
    _, _, valid = plane.forward(np.radians([0.0, 180.0, 10.0]), np.radians([0.0, 0.0, 90.0]))
    assert valid.tolist() == [True, False, False]
    # Beyond a distance of one the plane folds back past its widest column.
    folded = PaniniPlane(2.0)
    edge, _, _ = folded.forward(np.array([folded.max_longitude - 1e-6]), np.array([0.0]))
    _, _, valid = folded.inverse(np.array([edge[0] * 1.01]), np.array([0.0]))
    assert not valid.any()
    with pytest.raises(ValueError, match="Panini distance"):
        PaniniPlane(-0.1)


def _panini_directions(spec: RenderSpec) -> NDArray[np.float64]:
    from test_wide_projections import _cylindrical_directions

    width, height = spec.size
    y, x = np.indices((height, width), dtype=np.float64)
    step = np.radians(spec.scale_arcsec / 3600)
    lon, lat, valid = PaniniPlane(spec.panini_distance).inverse(
        -(x - (width - 1) / 2) * step, -(y - (height - 1) / 2) * step
    )
    assert valid.all()
    return _cylindrical_directions(
        "CAR", spec.center, spec.rotation_deg, np.degrees(lon), np.degrees(lat)
    )


@pytest.mark.parametrize("distance", [1.0, 0.4, 2.5])
def test_panini_grid_matches_its_model_and_round_trips(distance: float) -> None:
    from test_wide_projections import _angle_arcsec

    spec = RenderSpec(
        (40.0, 20.0), (151, 91), 3600.0, 25.0, projection="PANINI", panini_distance=distance
    )
    directions = _panini_directions(spec)
    target = spec.output_geometry()
    assert not target.has_fits_wcs
    y, x = np.indices((spec.size[1], spec.size[0]), dtype=np.float64)
    sky = target.forward(x, y)
    np.testing.assert_array_less(_angle_arcsec(_unit(sky.ra.deg, sky.dec.deg), directions), 1e-6)
    back = target.inverse(sky.ravel())
    np.testing.assert_allclose(back, np.column_stack((x.ravel(), y.ravel())), atol=1e-6)
    # Near the center Panini agrees with the equirectangular grid of the same frame.
    car = replace(spec, projection="CAR").output_geometry()
    near = car.forward(np.array([73.0, 77.0]), np.array([44.0, 46.0]))
    np.testing.assert_allclose(target.inverse(near), car.inverse(near), atol=2e-3)


def test_panini_render_matches_the_model_and_exports_without_wcs(tmp_path: Path) -> None:
    from test_zea import _fixture_header, _tan_support

    spec = RenderSpec((10.0, 0.0), (81, 41), 2.0 * 3600, 30.0, tile_size=16, projection="PANINI")
    directions = _panini_directions(spec)
    size, step = (43, 35), 1.25
    height, width = spec.size[1], spec.size[0]
    paths, numerator, denominator = [], np.zeros((height, width)), np.zeros((height, width))
    for index, (center, brightness) in enumerate((((340.0, -8.0), 2.0), ((45.0, 15.0), -1.0))):
        image = np.full(size[::-1], brightness, dtype=np.float32)
        path = tmp_path / f"tan-{index}.fits"
        fits.writeto(path, image, _fixture_header(center, size, step, "TAN"))
        paths.append(path)
        covered = _tan_support(directions, center, step, np.isfinite(image))
        numerator[covered] += brightness
        denominator[covered] += 1
    coverage = denominator > 0
    assert 0 < coverage.sum() < coverage.size
    frame = preview_mosaic(paths, spec)
    np.testing.assert_array_equal(frame.tile.valid, coverage)
    np.testing.assert_allclose(
        frame.tile.pixels[coverage], (numerator / np.maximum(denominator, 1))[coverage], atol=1e-6
    )
    output = tmp_path / "panini.fits"
    report = render_mosaic(paths, output, spec)
    assert report.covered_pixels == int(coverage.sum())
    with fits.open(output) as hdus:
        np.testing.assert_array_equal(hdus[0].data[::-1], frame.tile.pixels)
        header = hdus[0].header
    assert header["AMPROJ"] == "PANINI"
    assert "CTYPE1" not in header and "CRVAL1" not in header


def test_panini_distance_survives_save_and_reopen(tmp_path: Path) -> None:
    from astromosaic.storage.project import MosaicProject, load_project, save_project

    render = RenderSpec(
        (10.0, 0.0), (300, 200), 90.0, 0.0, projection="PANINI", panini_distance=0.7
    )
    path = tmp_path / "panini.astromosaic"
    save_project(path, MosaicProject(render=render))
    assert '"panini_distance": 0.7' in path.read_text(encoding="utf-8")
    assert load_project(path).render == render
    # Other grids do not write the distance.
    other = tmp_path / "car.astromosaic"
    save_project(other, MosaicProject(render=replace(render, projection="CAR")))
    assert "panini_distance" not in other.read_text(encoding="utf-8")
