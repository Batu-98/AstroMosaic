"""Check the R3 panel camera model: projections, distortion, rotation fits and WCS seeding."""

from __future__ import annotations

import numpy as np
import pytest
from astropy.io import fits
from astropy.wcs import WCS
from scipy.spatial.transform import Rotation

from astromosaic.geometry.camera import (
    LENS_PROJECTIONS,
    LensIntrinsics,
    LensProjection,
    PanelCamera,
    angular_distance,
    camera_from_wcs,
    fit_rotation,
    focal_px_from_wcs,
    unit_vectors,
)

WIDTH, HEIGHT = 6000, 4000
ROTATION = (0.41, -1.27, 0.88)


def _grid(intrinsics: LensIntrinsics, count: int = 41) -> tuple[np.ndarray, np.ndarray]:
    x, y = np.meshgrid(
        np.linspace(0, intrinsics.width - 1, count), np.linspace(0, intrinsics.height - 1, count)
    )
    return x.ravel(), y.ravel()


@pytest.mark.parametrize("projection", LENS_PROJECTIONS)
@pytest.mark.parametrize("mirrored", [False, True])
def test_pixel_sky_round_trip(projection: LensProjection, mirrored: bool) -> None:
    # A 14 mm lens on a 6000 px wide sensor, with barrel distortion and a decentered axis.
    lens = LensIntrinsics(
        WIDTH, HEIGHT, 3500.0, projection, k1=-0.04, k2=0.006, k3=-0.0004, cx=11.5, cy=-7.25
    )
    camera = PanelCamera(lens, ROTATION, mirrored)
    x, y = _grid(lens)
    ra, dec, valid = camera.pixels_to_sky(x, y)
    assert valid.all()
    assert ((ra >= 0) & (ra < 360) & (np.abs(dec) <= 90)).all()
    back_x, back_y, back_valid = camera.sky_to_pixels(ra, dec)
    assert back_valid.all()
    assert np.max(np.hypot(back_x - x, back_y - y)) < 1e-7


@pytest.mark.parametrize(
    ("projection", "radius", "angle"),
    [
        ("rectilinear", np.tan(0.5), 0.5),
        ("equidistant", 1.2, 1.2),
        ("equisolid", 2 * np.sin(0.7), 1.4),
        ("stereographic", 2 * np.tan(0.8), 1.6),
    ],
)
def test_projection_radius_matches_definition(
    projection: LensProjection, radius: float, angle: float
) -> None:
    lens = LensIntrinsics(1001, 801, 400.0, projection)
    px, py = lens.principal_point
    rays, valid = lens.pixels_to_rays(np.array([px + 400.0 * radius]), np.array([py]))
    assert valid.all()
    assert np.arccos(rays[0, 2]) == pytest.approx(angle, abs=1e-12)
    assert rays[0, 1] == pytest.approx(0.0, abs=1e-15)


def test_rays_outside_the_field_are_invalid() -> None:
    rectilinear = LensIntrinsics(1000, 1000, 500.0)
    sideways = np.array([[1.0, 0.0, 0.0], [0.0, 1.0, -0.1], [0.0, 0.0, -1.0]])
    _, _, valid = rectilinear.rays_to_pixels(sideways)
    assert not valid.any()
    # A fisheye sees past 90 degrees, but not straight backwards.
    fisheye = LensIntrinsics(1000, 1000, 300.0, "equisolid")
    _, _, valid = fisheye.rays_to_pixels(sideways)
    assert valid.tolist() == [True, True, False]


def test_folded_distortion_is_outside_the_domain() -> None:
    # r_d = r - 0.5 r^3 peaks at r = sqrt(2/3); beyond it two angles share one radius.
    lens = LensIntrinsics(4001, 4001, 1000.0, k1=-0.5)
    limit = np.sqrt(2 / 3)
    rays = np.array([[np.tan(np.arctan(limit) * s), 0.0, 1.0] for s in (0.9, 1.1)])
    x, _, valid = lens.rays_to_pixels(rays)
    assert valid.tolist() == [True, False]
    px, py = lens.principal_point
    peak = limit * (1 - 0.5 * limit**2)
    _, valid = lens.pixels_to_rays(
        np.array([px + 1000 * peak * 0.999, px + 1000 * peak * 1.01]), np.full(2, py)
    )
    assert valid.tolist() == [True, False]
    back, _ = lens.pixels_to_rays(x[:1], np.full(1, py))
    assert angular_distance(back, rays[:1] / np.linalg.norm(rays[:1])) < 1e-12


def test_fit_rotation_recovers_rotation_and_rejects_reflection() -> None:
    rng = np.random.default_rng(7)
    rays = rng.normal(size=(200, 3))
    rays /= np.linalg.norm(rays, axis=1, keepdims=True)
    truth = Rotation.from_rotvec(ROTATION).as_matrix()
    noise = np.radians(2 / 3600) * rng.normal(size=(200, 3))
    sky = rays @ truth.T + noise
    fit = fit_rotation(rays, sky)
    assert fit.proper
    assert np.degrees(Rotation.from_matrix(fit.matrix @ truth.T).magnitude()) * 3600 < 0.5
    assert fit.rms_rad * 206264.806 < 4

    mirrored = rays * np.array([1.0, -1.0, 1.0])
    reflected = fit_rotation(mirrored, rays @ truth.T, allow_reflection=True)
    assert not reflected.proper
    assert reflected.max_rad < 1e-12
    assert fit_rotation(mirrored, rays @ truth.T).max_rad > 0.1


def test_fit_rotation_needs_three_usable_pairs() -> None:
    rays = np.array([[0.0, 0.0, 1.0], [1.0, 0.0, 0.0], [np.nan, 0.0, 1.0]])
    with pytest.raises(ValueError, match="three"):
        fit_rotation(rays, rays)


def _tan_wcs(*, flip: bool) -> WCS:
    scale = 40 / 3600
    header = fits.Header()
    header.update(
        CTYPE1="RA---TAN",
        CTYPE2="DEC--TAN",
        CRPIX1=(WIDTH + 1) / 2,
        CRPIX2=(HEIGHT + 1) / 2,
        CRVAL1=266.4,
        CRVAL2=-28.9,
        CD1_1=-scale * 0.8,
        CD1_2=-scale * 0.6 * (-1 if flip else 1),
        CD2_1=scale * 0.6,
        CD2_2=-scale * 0.8 * (-1 if flip else 1),
    )
    return WCS(header)


@pytest.mark.parametrize("flip", [False, True])
def test_camera_from_tan_wcs_reproduces_the_solution(flip: bool) -> None:
    wcs = _tan_wcs(flip=flip)
    lens = LensIntrinsics(WIDTH, HEIGHT, focal_px_from_wcs(wcs))
    pose = camera_from_wcs(wcs, lens)
    assert pose.camera.mirrored is flip
    assert pose.max_arcsec < 1e-6
    x, y = _grid(lens, 13)
    ra, dec, valid = pose.camera.pixels_to_sky(x, y)
    expected = unit_vectors(*wcs.all_pix2world(x, y, 0))
    assert valid.all()
    assert np.max(angular_distance(unit_vectors(ra, dec), expected)) * 206264.806 < 1e-6


def test_camera_from_wcs_reports_a_wrong_lens_model() -> None:
    wcs = _tan_wcs(flip=False)
    fisheye = LensIntrinsics(WIDTH, HEIGHT, focal_px_from_wcs(wcs), "equidistant")
    pose = camera_from_wcs(wcs, fisheye)
    # A 67 x 44 degree rectilinear field is not equidistant: the corners differ by degrees.
    assert pose.max_arcsec > 3600


def test_intrinsics_reject_invalid_values() -> None:
    with pytest.raises(ValueError, match="focal"):
        LensIntrinsics(10, 10, 0.0)
    with pytest.raises(ValueError, match="projection"):
        LensIntrinsics(10, 10, 5.0, "fisheye")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="finite"):
        LensIntrinsics(10, 10, 5.0, k1=float("nan"))
