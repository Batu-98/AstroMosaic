"""Check that the renderer maps panels through the R3 camera model."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from astropy.coordinates import SkyCoord
from astropy.io import fits
from astropy.wcs import WCS
from scipy.spatial.transform import Rotation

from astromosaic.alignment.solution import AlignmentSolution, PanelPlacement, SolvedFrame
from astromosaic.geometry.camera import LensIntrinsics, PanelCamera, spherical, unit_vectors
from astromosaic.geometry.camera_sky import CameraGeometry
from astromosaic.pipeline.mosaic import RenderSpec, render_mosaic

LENS = LensIntrinsics(200, 150, 300.0, k1=-0.05, cx=2.0, cy=-1.5)
FIRST = Rotation.from_rotvec([0.3, -0.2, 0.1])
SECOND = FIRST * Rotation.from_euler("y", 14, degrees=True)
GRADIENT = unit_vectors(np.array([40.0]), np.array([-10.0]))[0]


def _camera(rotation: Rotation) -> PanelCamera:
    vector = rotation.as_rotvec()
    return PanelCamera(LENS, (float(vector[0]), float(vector[1]), float(vector[2])))


def _brightness(vectors: np.ndarray) -> np.ndarray:
    return np.asarray(1.0 + 0.5 * vectors @ GRADIENT, dtype=np.float64)


def _write_panel(path: Path, camera: PanelCamera) -> Path:
    y, x = np.mgrid[0 : LENS.height, 0 : LENS.width].astype(np.float64)
    vectors, valid = camera.pixels_to_vectors(x.ravel(), y.ravel())
    assert valid.all()
    data = _brightness(vectors).reshape(x.shape).astype(np.float32)
    fits.PrimaryHDU(data).writeto(path)
    return path


def test_camera_geometry_round_trips_and_rejects_rays_behind_the_lens() -> None:
    geometry = CameraGeometry(_camera(FIRST))
    x = np.array([[0.0, 100.0], [199.0, 37.5]])
    y = np.array([[0.0, 75.0], [149.0, 120.25]])
    sky = geometry.forward(x, y)
    assert sky.shape == x.shape
    pixels = geometry.inverse(sky)
    np.testing.assert_allclose(pixels, np.column_stack((x.ravel(), y.ravel())), atol=1e-8)
    # The direction opposite the optical axis has no image.
    axis = FIRST.as_matrix()[:, 2]
    behind = geometry.forward(np.array([100.0]), np.array([75.0]))
    assert np.allclose(behind.cartesian.xyz.value.ravel(), axis, atol=0.02)
    ra, dec = spherical(-axis[None, :])
    assert np.isnan(geometry.inverse(SkyCoord(ra, dec, unit="deg"))).all()


def test_render_cameras_level_the_frame_and_keep_relative_poses() -> None:
    poses = [FIRST, SECOND]
    placements = tuple(
        PanelPlacement("unanchored", 0, tuple(float(v) for v in pose.as_rotvec()))  # type: ignore[arg-type]
        for pose in poses
    )
    frame = SolvedFrame(0, "unanchored", LENS, (), 10, 10, 0.1, 0.2)
    solution = AlignmentSolution("0" * 64, (frame,), placements, "0.1")
    cameras = solution.render_cameras(0)
    matrices = np.stack([cameras[i].matrix for i in (0, 1)])
    # The panels' mean "up" (camera -y) is the display pole.
    up = -matrices[:, :, 1].sum(axis=0)
    np.testing.assert_allclose(up / np.linalg.norm(up), [0.0, 0.0, 1.0], atol=1e-12)
    # Their mean viewing direction lies at longitude zero.
    view = matrices[:, :, 2].sum(axis=0)
    assert abs(view[1]) < 1e-12 and view[0] > 0
    # Leveling is one common rotation, so pixels transfer between panels unchanged.
    x, y = np.array([150.0, 190.0]), np.array([20.0, 140.0])
    vectors, _ = cameras[0].pixels_to_vectors(x, y)
    tx, ty, _ = cameras[1].vectors_to_pixels(vectors)
    vectors, _ = _camera(FIRST).pixels_to_vectors(x, y)
    ex, ey, _ = _camera(SECOND).vectors_to_pixels(vectors)
    np.testing.assert_allclose((tx, ty), (ex, ey), atol=1e-8)


def test_anchored_cameras_render_the_sky_on_the_saved_grid(tmp_path: Path) -> None:
    paths = (
        _write_panel(tmp_path / "a.fits", _camera(FIRST)),
        _write_panel(tmp_path / "b.fits", _camera(SECOND)),
    )
    middle = FIRST.as_matrix()[:, 2] + SECOND.as_matrix()[:, 2]
    ra, dec = spherical(middle[None, :])
    spec = RenderSpec((float(ra[0]), float(dec[0])), (260, 180), 800.0)
    cameras = {0: CameraGeometry(_camera(FIRST), True), 1: CameraGeometry(_camera(SECOND), True)}
    output = tmp_path / "anchored.fits"
    result = render_mosaic(
        paths, output, spec, filter_name="L", assume_surface_brightness=True, cameras=cameras
    )
    assert (result.width, result.height) == spec.size
    with fits.open(output) as written:
        header, pixels, coverage = written[0].header, written[0].data, written[1].data
    assert "AMFRAME" not in header
    y, x = np.nonzero(coverage)
    assert x.size > 0.5 * pixels.size
    ra, dec = WCS(header).all_pix2world(x, y, 0)
    expected = _brightness(unit_vectors(ra, dec))
    # Both panels sample the same smooth sky, so no seam appears in the overlap.
    np.testing.assert_allclose(pixels[y, x], expected, atol=2e-3)


def test_unanchored_cameras_fit_a_relative_grid_without_sky_wcs(tmp_path: Path) -> None:
    paths = (
        _write_panel(tmp_path / "a.fits", _camera(FIRST)),
        _write_panel(tmp_path / "b.fits", _camera(SECOND)),
    )
    cameras = {0: CameraGeometry(_camera(FIRST)), 1: CameraGeometry(_camera(SECOND))}
    output = tmp_path / "relative.fits"
    spec = RenderSpec((123.0, 45.0), (16, 16), 900.0)
    result = render_mosaic(
        paths, output, spec, filter_name="L", assume_surface_brightness=True, cameras=cameras
    )
    with fits.open(output) as written:
        header, coverage = written[0].header, written[1].data
    assert header["AMFRAME"] == "UNANCHORED"
    assert not any(key.startswith(("CTYPE", "CRVAL", "CRPIX")) for key in header)
    # The grid is fitted to the panels at the saved scale instead of the saved center.
    assert (result.width, result.height) != spec.size
    assert coverage.mean() > 0.4


def test_unanchored_preview_keeps_a_chosen_center_and_roll(tmp_path: Path) -> None:
    from astromosaic.pipeline.mosaic import preview_mosaic

    paths = (
        _write_panel(tmp_path / "a.fits", _camera(FIRST)),
        _write_panel(tmp_path / "b.fits", _camera(SECOND)),
    )
    cameras = {0: CameraGeometry(_camera(FIRST)), 1: CameraGeometry(_camera(SECOND))}
    fitted = preview_mosaic(
        paths,
        RenderSpec((123.0, 45.0), (16, 16), 900.0),
        assume_surface_brightness=True,
        cameras=cameras,
    ).fitted_grid
    # The relative frame frames itself and reports the grid it used.
    assert fitted is not None and fitted.center != (123.0, 45.0)
    chosen = RenderSpec((fitted.center[0] + 2.0, fitted.center[1] - 1.0), (16, 16), 900.0, 12.0)
    kept = preview_mosaic(
        paths,
        chosen,
        assume_surface_brightness=True,
        cameras=cameras,
        frame_locks=frozenset({"center"}),
    ).fitted_grid
    assert kept is not None
    assert kept.center == chosen.center and kept.rotation_deg == chosen.rotation_deg


def test_unanchored_crop_editor_shows_the_full_grid_and_keeps_the_applied_crop(
    tmp_path: Path,
) -> None:
    from dataclasses import replace

    from astromosaic.core import Region
    from astromosaic.pipeline.mosaic import preview_mosaic

    paths = (
        _write_panel(tmp_path / "a.fits", _camera(FIRST)),
        _write_panel(tmp_path / "b.fits", _camera(SECOND)),
    )
    cameras = {0: CameraGeometry(_camera(FIRST)), 1: CameraGeometry(_camera(SECOND))}
    fitted = preview_mosaic(
        paths,
        RenderSpec((123.0, 45.0), (16, 16), 900.0),
        assume_surface_brightness=True,
        cameras=cameras,
    ).fitted_grid
    assert fitted is not None
    editor = preview_mosaic(
        paths,
        replace(fitted, crop=None),
        assume_surface_brightness=True,
        cameras=cameras,
        inspect_crop=True,
    )
    assert editor.output_size == fitted.size
    crop = Region(3, 2, fitted.size[0] // 2, fitted.size[1] // 2)
    applied = replace(fitted, crop=crop)
    again = preview_mosaic(
        paths,
        applied,
        assume_surface_brightness=True,
        cameras=cameras,
        frame_locks=frozenset({"crop"}),
    )
    assert again.fitted_grid == applied and again.output_size == (crop.width, crop.height)
