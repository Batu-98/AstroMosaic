"""R4b: stereographic and cylindrical output grids on the existing WCS path."""

from math import cos, radians, sin
from pathlib import Path

import numpy as np
import pytest
from astropy.coordinates import ICRS, SkyCoord
from astropy.io import fits
from astropy.wcs import WCS
from numpy.typing import NDArray
from scipy.spatial.transform import Rotation

from astromosaic.core import Region
from astromosaic.geometry import PanelGeometry, sky_output_wcs
from astromosaic.geometry.camera import LensIntrinsics, PanelCamera
from astromosaic.geometry.camera_sky import CameraGeometry
from astromosaic.geometry.footprint import wide_footprint
from astromosaic.pipeline.mosaic import RenderSpec, preview_mosaic, render_mosaic
from astromosaic.storage.project import MosaicProject, load_project, save_project

_CYLINDRICAL = ("CAR", "CEA", "MER")
# Centers and rolls, including the cases a LONPOLE-only description cannot represent:
# the equator at a roll of 90 degrees and native poles on the celestial poles.
_ORIENTATIONS = [
    (30.0, 20.0, 25.0),
    (30.0, 20.0, -25.0),
    (10.0, 0.0, 90.0),
    (10.0, 1e-9, 90.0),
    (10.0, 0.0, -90.0),
    (123.0, 0.0, 0.0),
    (123.0, 0.0, 180.0),
    (10.0, 45.0, 180.0),
    (10.0, 90.0, 30.0),
    (10.0, -90.0, 30.0),
    (300.0, -89.99999, 77.0),
    (359.9, -35.0, 300.0),
]


def _unit(ra: NDArray[np.float64], dec: NDArray[np.float64]) -> NDArray[np.float64]:
    ra, dec = np.radians(ra), np.radians(dec)
    return np.stack((np.cos(dec) * np.cos(ra), np.cos(dec) * np.sin(ra), np.sin(dec)), axis=-1)


def _cylindrical_directions(
    projection: str,
    center: tuple[float, float],
    roll: float,
    x: NDArray[np.float64],
    y: NDArray[np.float64],
) -> NDArray[np.float64]:
    """Reference model: native longitude and latitude, then the rolled sphere at the center."""
    phi = np.radians(x)
    if projection == "CAR":
        theta = np.radians(y)
    elif projection == "CEA":
        theta = np.arcsin(np.clip(np.radians(y), -1, 1))
    else:
        theta = 2 * np.arctan(np.exp(np.radians(y))) - np.pi / 2
    native = np.stack(
        (np.cos(theta) * np.cos(phi), np.cos(theta) * np.sin(phi), np.sin(theta)), axis=-1
    )
    ra, dec = map(radians, center)
    middle = np.array([cos(dec) * cos(ra), cos(dec) * sin(ra), sin(dec)])
    east = np.array([-sin(ra), cos(ra), 0.0])
    north = np.cross(middle, east)
    # Rolling the sphere by +r turns the image like a TAN plane rotation by +r.
    side = cos(radians(roll)) * east - sin(radians(roll)) * north
    return np.asarray(native @ np.stack((middle, side, np.cross(middle, side))), dtype=np.float64)


def _angle_arcsec(first: NDArray[np.float64], second: NDArray[np.float64]) -> NDArray[np.float64]:
    cross = np.linalg.norm(np.cross(first, second), axis=-1)
    return np.degrees(np.arctan2(cross, np.sum(first * second, axis=-1))) * 3600


@pytest.mark.parametrize("projection", _CYLINDRICAL)
@pytest.mark.parametrize(("ra", "dec", "roll"), _ORIENTATIONS)
def test_cylindrical_grid_matches_the_rolled_sphere(
    projection: str, ra: float, dec: float, roll: float
) -> None:
    step = 0.5
    size = (721, 341)
    wcs = sky_output_wcs(
        (ra, dec), size, step * 3600, roll, Region(0, 0, *size), projection=projection
    )  # type: ignore[arg-type]
    y, x = np.mgrid[0 : size[1] : 17, 0 : size[0] : 9].astype(np.float64)
    # Plane coordinates in degrees, east to the left as in the zenithal grids.
    plane_x = -(x - (size[0] - 1) / 2) * step
    plane_y = -(y - (size[1] - 1) / 2) * step  # rows run toward native south
    observed_ra, observed_dec = wcs.all_pix2world(x, y, 0)
    expected = _cylindrical_directions(projection, (ra, dec), roll, plane_x, plane_y)
    usable = (np.abs(plane_y) < {"CAR": 89, "CEA": 57, "MER": 150}[projection]) & (
        np.abs(plane_x) < 179.9
    )
    assert usable.sum() > 100
    error = _angle_arcsec(_unit(observed_ra, observed_dec)[usable], expected[usable])
    assert error.max() < 1e-6
    # The grid center is the requested center.
    center = wcs.all_pix2world([[(size[0] - 1) / 2, (size[1] - 1) / 2]], 0)
    assert _angle_arcsec(_unit(*center.T), _unit(np.array([ra]), np.array([dec])))[0] < 1e-6
    back_x, back_y = wcs.all_world2pix(observed_ra[usable], observed_dec[usable], 0)
    np.testing.assert_allclose(back_x, x[usable], rtol=0, atol=1e-6)
    np.testing.assert_allclose(back_y, y[usable], rtol=0, atol=1e-6)


@pytest.mark.parametrize("projection", (*_CYLINDRICAL, "STG"))
@pytest.mark.parametrize("roll", (0.0, 25.0, -140.0))
def test_wide_grids_agree_with_tan_near_the_center(projection: str, roll: float) -> None:
    size = (101, 81)
    crop = Region(0, 0, *size)
    wide = sky_output_wcs((210.0, -48.0), size, 3.6, roll, crop, projection=projection)  # type: ignore[arg-type]
    tan = sky_output_wcs((210.0, -48.0), size, 3.6, roll, crop, projection="TAN")
    pixels = np.array([[40.0, 35.0], [55.0, 47.0], [50.0, 40.0]])
    difference = _angle_arcsec(
        _unit(*wide.all_pix2world(pixels, 0).T), _unit(*tan.all_pix2world(pixels, 0).T)
    )
    # Ten pixels of 1 mdeg: the projections differ at third order in the distance.
    assert difference.max() < 1e-5


def test_stereographic_radius_follows_the_half_angle_tangent() -> None:
    size = (401, 401)
    step = 0.4
    wcs = sky_output_wcs(
        (80.0, 10.0), size, step * 3600, 33.0, Region(0, 0, *size), projection="STG"
    )
    tan = sky_output_wcs(
        (80.0, 10.0), size, step * 3600, 33.0, Region(0, 0, *size), projection="TAN"
    )
    radius_px = np.array([0.0, 50.0, 150.0, 200.0])
    angle = np.radians(70.0)
    x = 200 + radius_px * cos(angle)
    y = 200 + radius_px * sin(angle)
    center = _unit(np.array([80.0]), np.array([10.0]))
    observed = _unit(*wcs.all_pix2world(x, y, 0))
    distance = _angle_arcsec(observed, center) / 3600
    expected = np.degrees(2 * np.arctan(np.radians(radius_px * step) / 2))
    np.testing.assert_allclose(distance, expected, rtol=0, atol=1e-9)
    # The bearing from the center matches the TAN grid's.
    near = _unit(*tan.all_pix2world(200 + 0.01 * cos(angle), 200 + 0.01 * sin(angle), 0))
    direction = np.cross(np.cross(center[0], near), center[0])
    for point in observed[1:]:
        along = np.cross(np.cross(center[0], point), center[0])
        assert _angle_arcsec(along, direction) < 1e-3


def test_points_outside_the_projection_domain_have_no_sky_position() -> None:
    size = (11, 11)
    crop = Region(0, 0, *size)
    for projection in _CYLINDRICAL:
        geometry = PanelGeometry(
            sky_output_wcs((30.0, 20.0), size, 3600 * 30, 10.0, crop, projection=projection),  # type: ignore[arg-type]
            ICRS(),
        )
        # 7 px from the center is 210 degrees of native longitude, beyond the seam.
        sky = geometry.forward(np.array([5.0, 12.0, -2.0]), np.array([5.0, 5.0, 5.0]))
        assert np.isfinite(sky.ra.deg[0])
        assert np.isnan(sky.ra.deg[1:]).all()
    stereographic = PanelGeometry(
        sky_output_wcs((30.0, 20.0), size, 3600, 0.0, crop, projection="STG"), ICRS()
    )
    antipode = SkyCoord(210.0, -20.0, unit="deg", frame="icrs")
    assert np.isnan(stereographic.inverse(antipode)).all()


@pytest.mark.parametrize("projection", ("STG", *_CYLINDRICAL))
def test_wide_grid_header_round_trips_through_fits(projection: str) -> None:
    size = (300, 200)
    wcs = sky_output_wcs(
        (10.0, 0.0), size, 90.0, 90.0, Region(20, 10, 200, 150), projection=projection
    )  # type: ignore[arg-type]
    header = wcs.to_header()
    assert header["CTYPE1"] == f"RA---{projection}"
    reread = WCS(fits.Header.fromstring(header.tostring()))
    pixels = np.array([[0.0, 0.0], [99.5, 74.5], [199.0, 149.0]])
    np.testing.assert_allclose(
        reread.all_pix2world(pixels, 0), wcs.all_pix2world(pixels, 0), atol=1e-10
    )


def _camera(direction: tuple[float, float], focal_px: float = 400.0) -> CameraGeometry:
    ra, dec = map(radians, direction)
    forward = np.array([cos(dec) * cos(ra), cos(dec) * sin(ra), sin(dec)])
    east = np.array([-sin(ra), cos(ra), 0.0])
    up = np.cross(forward, east)
    # Columns: camera x (right), y (down) and z (forward) in ICRS.
    matrix = np.column_stack((-east, -up, forward))
    rotation = tuple(float(value) for value in Rotation.from_matrix(matrix).as_rotvec())
    intrinsics = LensIntrinsics(800, 600, focal_px)
    return CameraGeometry(PanelCamera(intrinsics, rotation), anchored=True)  # type: ignore[arg-type]


def test_wide_footprint_encloses_a_camera_panel_and_skips_singular_directions() -> None:
    size = (2000, 1000)
    crop = Region(0, 0, *size)
    target = PanelGeometry(
        sky_output_wcs((40.0, 10.0), size, 360.0, 0.0, crop, projection="CAR"), ICRS()
    )
    panel = _camera((60.0, 25.0))
    bounds = wide_footprint(panel, target, (800, 600), size, (0.0, 0.0))
    assert bounds is not None
    y, x = np.mgrid[0:600:5, 0:800:5].astype(np.float64)
    inside = target.inverse(panel.forward(x.ravel(), y.ravel()))
    assert np.isfinite(inside).all()
    assert (inside[:, 0] >= bounds.left).all() and (inside[:, 0] <= bounds.right).all()
    assert (inside[:, 1] >= bounds.top).all() and (inside[:, 1] <= bounds.bottom).all()
    # A panel holding the native pole (90 degrees north of the center) keeps the full path.
    assert wide_footprint(_camera((220.0, 80.0)), target, (800, 600), size, (0.0, 0.0)) is None
    # Legacy WCS panels keep the full path too.
    assert wide_footprint(target, target, (800, 600), size, (0.0, 0.0)) is None


@pytest.mark.parametrize("projection", ("STG", *_CYLINDRICAL, "PANINI"))
def test_wide_projection_needs_manifest_version_12(tmp_path: Path, projection: str) -> None:
    project = MosaicProject(
        render=RenderSpec((10.0, 0.0), (300, 200), 90.0, 90.0, projection=projection)
    )  # type: ignore[arg-type]
    path = tmp_path / "wide.astromosaic"
    save_project(path, project)
    data = path.read_text(encoding="utf-8")
    assert '"version": 12' in data
    assert load_project(path) == project
    path.write_text(data.replace('"version": 12', '"version": 11'), encoding="utf-8")
    with pytest.raises(ValueError, match="requires project manifest version 12"):
        load_project(path)


def test_cylindrical_render_matches_the_model_in_preview_and_fits(tmp_path: Path) -> None:
    from test_zea import _fixture_header, _tan_support

    spec = RenderSpec((10.0, 0.0), (61, 41), 2.0 * 3600, 30.0, tile_size=16, projection="CAR")
    height, width = spec.size[1], spec.size[0]
    y, x = np.indices((height, width), dtype=np.float64)
    directions = _cylindrical_directions(
        "CAR",
        spec.center,
        spec.rotation_deg,
        -(x - (width - 1) / 2) * 2.0,
        -(y - (height - 1) / 2) * 2.0,
    )
    size, step = (43, 35), 1.25
    paths, numerator, denominator = [], np.zeros((height, width)), np.zeros((height, width))
    for index, (center, brightness) in enumerate((((350.0, -8.0), 2.0), ((35.0, 15.0), -1.0))):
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
    output = tmp_path / "car.fits"
    report = render_mosaic(paths, output, spec)
    assert report.covered_pixels == int(coverage.sum())
    with fits.open(output) as hdus:
        # FITS stores the rows bottom-up, with a header for that order.
        np.testing.assert_array_equal(hdus[0].data[::-1], frame.tile.pixels)
        header = hdus[0].header
        assert header["CTYPE1"] == "RA---CAR" and header["PV1_2"] == 90.0
        assert header["CDELT2"] > 0
        ra, dec = WCS(header).all_pix2world(x, height - 1 - y, 0)
    np.testing.assert_array_less(_angle_arcsec(_unit(ra, dec), directions), 1e-6)


def _pan_head_camera(
    axis: NDArray[np.float64], azimuth: float, altitude: float, *, portrait: bool = False
) -> CameraGeometry:
    u = np.cross(axis, (1.0, 0.0, 0.0))
    u /= np.linalg.norm(u)
    v = np.cross(axis, u)
    az, alt = radians(azimuth), radians(altitude)
    forward = cos(alt) * (cos(az) * u + sin(az) * v) + sin(alt) * axis
    right = np.cross(forward, axis)
    right /= np.linalg.norm(right)
    down = np.cross(forward, right)
    if portrait:
        right, down = down, -right
    matrix = np.column_stack((right, down, forward))
    rotation = tuple(float(value) for value in Rotation.from_matrix(matrix).as_rotvec())
    intrinsics = LensIntrinsics(800, 600, 500.0)
    return CameraGeometry(PanelCamera(intrinsics, rotation), anchored=True)  # type: ignore[arg-type]


@pytest.mark.parametrize("portrait", [False, True])
def test_cylindrical_auto_frame_puts_the_pole_on_the_pan_axis(portrait: bool) -> None:
    from astromosaic.core.job import DEFAULT_JOB_CONTEXT
    from astromosaic.geometry import _cylindrical_pole
    from astromosaic.pipeline.framing import fit_preview_grid

    zenith = _unit(np.array([75.0]), np.array([40.0]))[0]
    # Two rows on a level panoramic head with an empty sector around azimuth 180 degrees.
    panels = [
        (
            Path(f"{row}-{azimuth}.fits"),
            _pan_head_camera(zenith, azimuth, altitude, portrait=portrait),
        )
        for row, altitude in enumerate((15.0, 50.0))
        for azimuth in range(-120, 121, 30)
    ]
    regions = [(path, camera, Region(0, 0, 800, 600)) for path, camera in panels]
    start = RenderSpec((0.0, 0.0), (64, 64), 600.0, 25.0, projection="CAR")
    grid = fit_preview_grid(start, regions, DEFAULT_JOB_CONTEXT).grid
    (pole_ra, pole_dec), _ = _cylindrical_pole(*grid.center, radians(grid.rotation_deg))
    pole = _unit(np.array([pole_ra]), np.array([pole_dec]))[0]
    assert np.degrees(np.arccos(min(1.0, float(pole @ zenith)))) < 0.01
    # The grid center faces azimuth 0, so the seam falls in the empty sector.
    facing = _pan_head_camera(zenith, 0.0, 0.0).camera.pixels_to_vectors(
        np.array([399.5]), np.array([299.5])
    )[0][0]
    center = _unit(np.array([grid.center[0]]), np.array([grid.center[1]]))[0]
    assert np.degrees(np.arccos(min(1.0, float(center @ facing)))) < 3.0
    # Near the pole the coverage closes, but the grid never repeats a longitude.
    assert grid.size[0] * grid.scale_arcsec / 3600 <= 360
