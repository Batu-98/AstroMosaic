"""Every photo format against the default TIFF photo, read by other libraries."""

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import cv2
import fitsio
import imagecodecs
import numpy as np
import pytest
import tifffile
from astropy.io import fits
from astropy.wcs import WCS
from composition_scene import scene_project
from numpy.typing import NDArray

from astromosaic.core import Region, Tile
from astromosaic.core.job import JobContext, MosaicCancelled
from astromosaic.io import open_panel
from astromosaic.io.fits_export import open_fits_photo
from astromosaic.io.output_format import JPEG_MAX_SIDE, OutputFormatName, PhotoOptions
from astromosaic.io.output_size import check_photo_sides
from astromosaic.io.picture_export import open_picture
from astromosaic.photometry.photo import PhotoTone
from astromosaic.photometry.photo_settings import PhotoProfile, PhotoSettings
from astromosaic.storage.project import (
    MosaicProject,
    render_project_composition_photo,
    render_project_layer,
    render_project_photo,
)

JOB = JobContext()
TONE = PhotoTone(0.3)


@pytest.fixture(scope="module")
def project(tmp_path_factory: pytest.TempPathFactory) -> MosaicProject:
    scene = scene_project(tmp_path_factory.mktemp("scene"), drift_deg=1.0, photo=True)
    return replace(scene, photo_settings=PhotoSettings(PhotoProfile("srgb")))


@pytest.fixture(scope="module")
def reference(project: MosaicProject, tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("reference") / "photo.tif"
    render_project_composition_photo(
        project, path, JOB, tone=TONE, alpha_destination=path.with_name("alpha.tif")
    )
    return path


def _render(project: MosaicProject, path: Path, options: PhotoOptions) -> Path:
    render_project_composition_photo(project, path, JOB, tone=TONE, options=options)
    return path


def _encode(linear: NDArray[np.float64]) -> NDArray[np.float64]:
    linear = np.clip(linear, 0, 1)
    return np.where(linear <= 0.0031308, linear * 12.92, 1.055 * linear ** (1 / 2.4) - 0.055)


@pytest.mark.parametrize("depth", (8, 16, 32))
@pytest.mark.parametrize("alpha", (True, False))
def test_tiff_depth_and_alpha(
    project: MosaicProject, reference: Path, tmp_path: Path, depth: int, alpha: bool
) -> None:
    expected = tifffile.imread(reference)
    with tifffile.TiffFile(
        _render(project, tmp_path / "photo.tif", PhotoOptions(depth, alpha))
    ) as tiff:
        page = tiff.pages[0]
        assert isinstance(page, tifffile.TiffPage)
        data = page.asarray()
        assert page.iccprofile
        assert data.dtype == (np.float32 if depth == 32 else f"u{depth // 8}")
        assert data.shape[2] == (4 if alpha else 3)
        valid = expected[..., 3] > 0
        if not alpha:
            assert page.pages is not None
            np.testing.assert_array_equal(page.pages[0].asarray(), valid)
    scale = 1.0 if depth == 32 else 2.0**depth - 1
    unit = data.astype(np.float64) / scale
    np.testing.assert_allclose(
        unit[..., :3], expected[..., :3] / 65535, atol=0.5 / min(scale, 65535) + 1e-5
    )
    assert valid.any() and not valid.all()
    if alpha:
        np.testing.assert_array_equal(unit[..., 3], valid)
    if depth == 32:  # not the 16-bit codes in a float file
        assert np.abs(unit[valid][:, :3] * 65535 % 1 - 0.5).min() < 0.4


@pytest.mark.parametrize(("depth", "alpha"), ((16, True), (16, False), (8, True), (8, False)))
def test_png_matches_the_tiff(
    project: MosaicProject, tmp_path: Path, depth: int, alpha: bool
) -> None:
    options = PhotoOptions(depth, alpha)
    expected = tifffile.imread(_render(project, tmp_path / "photo.tif", options))
    path = _render(project, tmp_path / "photo.png", options)
    data = path.read_bytes()
    np.testing.assert_array_equal(imagecodecs.png_decode(data), expected)
    other = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    assert other is not None
    other[..., :3] = other[..., 2::-1].copy()
    np.testing.assert_array_equal(other, expected)
    assert b"iCCP" in data[:100]
    assert not list(tmp_path.glob(".astromosaic-*"))


def test_jpeg_quality_and_profile(
    project: MosaicProject, reference: Path, tmp_path: Path
) -> None:
    expected = tifffile.imread(reference)[..., :3] / 257.0
    sizes = []
    errors = []
    for quality in (40, 95):
        data = _render(
            project, tmp_path / f"{quality}.jpg", PhotoOptions(quality=quality)
        ).read_bytes()
        assert b"ICC_PROFILE" in data
        sizes.append(len(data))
        errors.append(float(np.abs(imagecodecs.jpeg8_decode(data) - expected).mean()))
    assert sizes[0] < sizes[1]
    assert errors[1] < errors[0] and errors[1] < 3


@pytest.mark.parametrize("depth", (16, 32))
def test_fits_holds_everything(
    project: MosaicProject, reference: Path, tmp_path: Path, depth: int
) -> None:
    path = _render(project, tmp_path / "photo.fits", PhotoOptions(depth))
    tiff = tifffile.imread(reference)
    valid = tiff[..., 3] > 0
    with fits.open(path) as hdus:
        hdus.verify("exception")
        assert [hdu.name for hdu in hdus] == [
            "PRIMARY", "COVERAGE", "LAYERS", "GROUND_WEIGHT", "DISPLAY",
        ]
        header = hdus[0].header.copy()

    def image(name: str | int) -> NDArray[np.float64]:
        data = np.asarray(fitsio.read(path, ext=name), dtype=np.float64)
        return (np.moveaxis(data, 0, -1) if data.ndim == 3 else data)[::-1]

    np.testing.assert_array_equal(image("COVERAGE"), valid)
    np.testing.assert_array_equal(image("DISPLAY"), tiff[..., :3])
    np.testing.assert_array_equal(
        image("GROUND_WEIGHT"), tifffile.imread(reference.with_name("alpha.tif"))
    )
    codes = image("LAYERS")
    assert {1, 3} <= set(np.unique(codes))
    np.testing.assert_array_equal(codes > 0, valid)
    linear = image(0)
    if depth == 16:
        assert np.all(linear[~valid] == 0)
        linear /= 65535
    else:
        assert np.isnan(linear[~valid]).all()
    black, white, middle = header["PHOTOBLK"], header["PHOTOWHT"], header["PHOTOMID"]
    unit = np.clip((linear[valid] - black) / (white - black), 0, 1)
    toned = (middle - 1) * unit / ((2 * middle - 1) * unit - middle)
    apart = np.abs(_encode(toned) * 65535 - tiff[valid][:, :3])
    assert np.percentile(apart, 99) < (2 if depth == 32 else 400)


def test_a_sky_photo_has_no_layer_rasters(project: MosaicProject, tmp_path: Path) -> None:
    render_project_photo(project, tmp_path / "sky.fits", JOB, tone=None)
    with fits.open(tmp_path / "sky.fits") as hdus:
        assert [hdu.name for hdu in hdus] == ["PRIMARY", "COVERAGE", "DISPLAY"]


def test_fits_keeps_the_sky_position(tmp_path: Path) -> None:
    wcs = WCS(naxis=2)
    wcs.wcs.ctype = ["RA---TAN", "DEC--TAN"]
    wcs.wcs.crval, wcs.wcs.crpix = (80.0, 20.0), (11.0, 6.0)
    wcs.wcs.cd = [[-0.09, 0.02], [0.02, -0.09]]  # rotated, rows going south
    path = tmp_path / "sky.fits"
    pixels = np.arange(30 * 20 * 3, dtype=np.float32).reshape(20, 30, 3) / 1800
    tile = Tile(Region(0, 0, 30, 20), pixels, np.ones((20, 30), np.bool_))
    encoding = PhotoOptions().resolve("FITS")
    with open_fits_photo(path, 30, 20, wcs.to_header(), 1 << 30, encoding) as writer:
        writer.write_linear(tile, None, None)
        writer.write(tile)
    with fits.open(path) as hdus:
        cube, header = hdus[0].data, hdus[0].header
        assert cube.shape == (3, 20, 30)
        x, y = np.array([3, 25]), np.array([2, 11])
        np.testing.assert_array_equal(cube[:, 19 - y, x].T, pixels[y, x])
        np.testing.assert_allclose(
            WCS(header, naxis=2).pixel_to_world_values(x, 19 - y),
            wcs.pixel_to_world_values(x, y),
            atol=1e-9,
        )


def test_scientific_rgb_fits_matches_the_tiff(tmp_path: Path) -> None:
    scene = scene_project(tmp_path, drift_deg=1.0, photo=True)
    for name in ("science.fits", "science.tif"):
        try:
            render_project_layer(scene, "composition", tmp_path / name, JOB)
        except ValueError as error:
            pytest.skip(f"The scene has no scientific RGB: {error}")
    cube = np.moveaxis(fits.getdata(tmp_path / "science.fits"), 0, -1)[::-1]
    np.testing.assert_array_equal(cube, tifffile.imread(tmp_path / "science.tif"))


def test_a_float_photo_is_not_read_as_linear_data(project: MosaicProject, tmp_path: Path) -> None:
    for depth in (8, 32):
        path = _render(project, tmp_path / f"{depth}.tif", PhotoOptions(depth, False))
        with pytest.raises(ValueError), open_panel(path):
            pass


@pytest.mark.parametrize(
    ("name", "options"),
    (
        ("JPEG", PhotoOptions(16)),
        ("JPEG", PhotoOptions(alpha=True)),
        ("JPEG", PhotoOptions(quality=0)),
        ("PNG", PhotoOptions(32)),
        ("TIFF", PhotoOptions(quality=90)),
        ("FITS", PhotoOptions(8)),
        ("XISF", PhotoOptions()),
    ),
)
def test_options_the_format_lacks(name: OutputFormatName, options: PhotoOptions) -> None:
    with pytest.raises(ValueError):
        options.resolve(name)


def test_jpeg_side_limit() -> None:
    jpeg = PhotoOptions().resolve("JPEG")
    check_photo_sides(jpeg, JPEG_MAX_SIDE, 1)
    with pytest.raises(ValueError, match="65,500"):
        check_photo_sides(jpeg, 1, JPEG_MAX_SIDE + 1)


@pytest.mark.parametrize("name", ("photo.png", "photo.jpg"))
@pytest.mark.parametrize("fault", ("limit", "render", "encode"))
def test_a_failed_picture_leaves_no_file(tmp_path: Path, name: str, fault: str) -> None:
    encoding = PhotoOptions().resolve("PNG" if name.endswith("png") else "JPEG")
    rng = np.random.default_rng(1)
    pixels = rng.integers(0, 255, (400, 300, 3)).astype(np.float32)
    tile = Tile(Region(0, 0, 300, 400), pixels, np.ones((400, 300), np.bool_))
    stop = False

    def check() -> None:
        if stop:
            raise MosaicCancelled

    action: Callable[[], None] = check
    with (
        pytest.raises((ValueError, MosaicCancelled)),
        open_picture(
            tmp_path / name, 300, 400, encoding, 1000 if fault == "limit" else 1 << 30,
            publish_check=action,
        ) as writer,
    ):
        writer.write(tile)
        if fault == "render":
            raise ValueError("no coverage")
        stop = fault == "encode"
    assert not list(tmp_path.iterdir())
