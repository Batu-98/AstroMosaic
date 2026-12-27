"""Check a copied Windows CLI bundle against small, independently reopened rasters."""

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from typing import Any, cast

import fitsio
import imagecodecs
import numpy as np
import tifffile
from astropy.io import fits
from astropy.wcs import WCS
from numpy.typing import NDArray
from scipy.spatial.transform import Rotation

from astromosaic.astrometry.solve import SolverAttempt, SolveResult, write_solution
from astromosaic.core import Region
from astromosaic.core.resources import cpu_workers
from astromosaic.geometry import tan_output_wcs
from astromosaic.geometry.camera import LensIntrinsics
from astromosaic.io import open_panel
from astromosaic.io.decode_cache import CACHE_ENV
from astromosaic.pipeline.mosaic import RenderSpec

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from raw_dng import write_dng  # noqa: E402

SIZE = (64, 48)
CENTER = (359.999, 20.0)
SCALE = 7.2


def run_cli(executable: Path, cwd: Path, *args: str) -> dict[str, object]:
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.upper().startswith(("PYTHON", "QT_", "CONDA", "VIRTUAL_ENV"))
    }
    windows = Path(os.environ["SystemRoot"])
    env["PATH"] = f"{windows / 'System32'};{windows}"
    result = subprocess.run(
        [str(executable), *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip())
    payload = json.loads(result.stdout)
    if not isinstance(payload, dict):
        raise ValueError("Expected a JSON object from the packaged CLI.")
    return payload


def check_mosaic(
    cli: Path,
    cwd: Path,
    source: Path,
    expected: NDArray[np.float32],
    target: WCS,
    output_suffix: str | None = None,
) -> Path:
    destination = cwd / f"{source.stem}-export{output_suffix or source.suffix}"
    width, height = SIZE
    result = run_cli(
        cli,
        cwd,
        "mosaic",
        str(source),
        "-o",
        str(destination),
        "--center",
        *(str(value) for value in CENTER),
        "--size",
        str(width),
        str(height),
        "--scale",
        str(SCALE),
        "--tile-size",
        "13",
    )
    check_raster(destination, expected, target, result)
    return destination


def check_raster(
    destination: Path,
    expected: NDArray[np.float32],
    target: WCS,
    result: dict[str, object],
) -> None:
    assert result["backend"] == "cpu"
    width, height = SIZE
    fits_rows = destination.suffix == ".fits"
    if fits_rows:
        # FITS exports store the rows bottom-up with a flipped header (Q-052).
        with fitsio.FITS(destination) as hdus:
            pixels = hdus[0].read()[::-1]
            coverage = hdus["COVERAGE"].read()[::-1]
        reopened = WCS(fits.getheader(destination))
    elif destination.suffix == ".xisf":
        with open_panel(destination) as source:
            tile = source.read_tile(Region(0, 0, width, height))
            pixels, coverage = tile.pixels, tile.valid
            assert source.descriptor.filter_name == "L" and source.descriptor.unit == "MJy/sr"
            reopened = WCS(source.header)
    else:
        with tifffile.TiffFile(destination) as tiff:
            page = tiff.pages[0]
            assert isinstance(page, tifffile.TiffPage) and page.pages is not None
            pixels, coverage = page.asarray(), page.pages[0].asarray()
            header = fits.Header.fromstring(page.description.split("\n", 1)[1], sep="\n")
        reopened = WCS(header)
    np.testing.assert_array_equal(pixels, expected)
    valid = np.isfinite(expected)
    if expected.ndim == 3:
        valid = valid.all(axis=-1)
    np.testing.assert_array_equal(coverage, valid)
    assert result["covered_pixels"] == int(valid.sum())
    x, y = np.array([0, width - 1, width / 2]), np.array([0, height - 1, height / 2])
    stored_y = height - 1 - y if fits_rows else y
    np.testing.assert_allclose(
        reopened.pixel_to_world_values(x, stored_y),
        target.pixel_to_world_values(x, y),
        atol=1e-9,
        rtol=0,
    )


def check_project(
    cli: Path,
    cwd: Path,
    source: Path,
    expected: NDArray[np.float32],
    target: WCS,
    *,
    projection: str = "TAN",
) -> None:
    project = source.with_suffix(".astromosaic")
    output = source.with_name(f"{source.stem} mosaic{source.suffix}")
    channels = expected.shape[-1] if expected.ndim == 3 else 1
    created = run_cli(
        cli,
        cwd,
        "project",
        "create",
        str(source),
        "-o",
        str(project),
        "--center",
        *map(str, CENTER),
        "--size",
        *map(str, SIZE),
        "--scale",
        str(SCALE),
        *(("--projection", projection) if projection != "TAN" else ()),
        "--json",
    )
    assert created["schema_version"] == 1 and created["status"] == "ok"
    assert project.is_file()
    saved = json.loads(project.read_text(encoding="utf-8"))
    assert saved["render"].get("projection", "TAN") == projection
    validated = run_cli(cli, cwd, "project", "validate", str(project), "-o", str(output), "--json")
    assert validated["schema_version"] == 1 and validated["status"] == "ok"
    assert (validated["width"], validated["height"], validated["channels"]) == (*SIZE, channels)
    assert not output.exists()
    exported = run_cli(cli, cwd, "project", "export", str(project), "-o", str(output), "--json")
    assert exported["schema_version"] == 1 and exported["status"] == "ok"
    assert exported["layer"] == "sky"
    check_raster(output, expected, target, exported)


def check_bands(
    cli: Path, cwd: Path, source: Path, expected: NDArray[np.float32], target: WCS
) -> None:
    second = cwd / "O III panel.fits"
    shifted = expected + np.float32(40)
    fits.writeto(second, shifted, fits.getheader(source))
    manifest = cwd / "Bands.astromosaic"
    created = run_cli(
        cli,
        cwd,
        "project",
        "create",
        str(source),
        str(second),
        "-o",
        str(manifest),
        "--panel-band",
        "2=O III",
        "--center",
        *map(str, CENTER),
        "--size",
        *map(str, SIZE),
        "--scale",
        str(SCALE),
        "--json",
    )
    assert created["panels"] == 2
    listed = run_cli(cli, cwd, "project", "bands", str(manifest), "--json")
    assert listed["bands"] == [{"band": "L", "panels": [1]}, {"band": "O III", "panels": [2]}]
    output = cwd / "O III sky.fits"
    selected = ("--band", "O III", "-o", str(output), "--json")
    validated = run_cli(cli, cwd, "project", "validate", str(manifest), *selected)
    assert validated["band"] == "O III" and validated["panels"] == 1
    result = run_cli(cli, cwd, "project", "export", str(manifest), *selected)
    check_raster(output, shifted, target, result)
    assert result["band"] == "O III" and fits.getheader(output)["FILTER"] == "O III"


def check_raw(cli: Path, cwd: Path) -> None:
    """The packaged LibRaw develops a RAW file to the same colors as the source checkout."""
    source = cwd / "camera panel.dng"
    rows, columns = np.indices((64, 96))
    write_dng(source, (900 + 8 * columns + 12 * rows).astype(np.uint16))
    size = (96, 64)
    whole = Region(0, 0, *size)
    # Each runtime has its own cache, so the package cannot reuse a file developed here.
    os.environ[CACHE_ENV] = str(cwd / "source cache")
    sidecar = cwd / "camera panel.wcs"
    with open_panel(source) as panel:
        expected = panel.read_tile(whole).pixels
        grid = RenderSpec(CENTER, size, SCALE).output_geometry()
        attempt = SolverAttempt("gaia-dr3", "solved", "package check")
        write_solution(sidecar, panel, SolveResult(grid, "gaia-dr3", (attempt,)))

    os.environ[CACHE_ENV] = str(cwd / "package cache")
    report = run_cli(cli, cwd, "inspect", str(source))
    assert report["camera_raw"] is True and report["channel_layout"] == "rgb"
    manifest, warm = cwd / "RAW.astromosaic", cwd / "RAW warm.astromosaic"
    run_cli(
        cli,
        cwd,
        "project",
        "create",
        str(source),
        "-o",
        str(manifest),
        "--wcs",
        f"1={sidecar}",
        "--assume-surface-brightness",
        "--center",
        *map(str, CENTER),
        "--size",
        *map(str, size),
        "--scale",
        str(SCALE),
        "--json",
    )
    choice = ("--raw-white-balance", "as-shot:1")
    run_cli(cli, cwd, "project", "set-photo", str(manifest), "-o", str(warm), *choice, "--json")
    saved = json.loads(warm.read_text(encoding="utf-8"))
    assert saved["version"] == 22
    assert saved["photo"]["raw_white_balance"]["panel"] == source.name

    pixels = []
    for project in (manifest, warm):
        output = project.with_suffix(".tif")
        run_cli(cli, cwd, "project", "export", str(project), "-o", str(output), "--json")
        with open_panel(output) as result:
            pixels.append(result.read_tile(whole).pixels)
    assert list((cwd / "package cache").glob("raw-*")), "The package developed no RAW file."
    inner = (slice(4, -4), slice(4, -4))
    np.testing.assert_allclose(pixels[0][inner], expected[inner], rtol=1e-3)
    assert np.abs(pixels[1][inner] - pixels[0][inner]).max() > 0.01 * expected[inner].max()
    check_photos(cli, cwd, manifest)


def check_photos(cli: Path, cwd: Path, manifest: Path) -> None:
    """The packaged codecs write the same photo in every format."""
    photos = {}
    for suffix in (".tif", ".png", ".jpg", ".fits"):
        output = cwd / f"photo{suffix}"
        choice = ("--grid", "saved", "-o", str(output), "--json")
        run_cli(cli, cwd, "project", "export-photo", str(manifest), *choice)
        photos[suffix] = output
    picture = tifffile.imread(photos[".tif"])
    np.testing.assert_array_equal(
        imagecodecs.png_decode(photos[".png"].read_bytes()), picture
    )
    jpeg = imagecodecs.jpeg8_decode(photos[".jpg"].read_bytes())
    assert np.abs(jpeg - picture[..., :3] / 257.0).mean() < 3
    display = np.moveaxis(fitsio.read(photos[".fits"], ext="DISPLAY"), 0, -1)[::-1]
    np.testing.assert_array_equal(display, picture[..., :3])


def check_align(cli: Path, cwd: Path) -> None:
    """Align three star fields that are large enough to be measured in other processes."""
    lens = LensIntrinsics(4000, 2700, 4000.0)
    rng = np.random.default_rng(5)
    stars = rng.normal(size=(12_000, 3))
    stars /= np.linalg.norm(stars, axis=1, keepdims=True)
    flux = 400 * rng.pareto(1.3, len(stars)) + 200
    yy, xx = np.mgrid[-6:7, -6:7]
    paths = []
    for index in range(3):
        rotation = Rotation.from_euler("y", 20.0 * index, degrees=True)
        x, y, seen = lens.rays_to_pixels(rotation.inv().apply(stars))
        inside = seen & (x > 10) & (y > 10) & (x < lens.width - 11) & (y < lens.height - 11)
        image = rng.normal(100.0, 2.0, (lens.height, lens.width)).astype(np.float32)
        for sx, sy, value in zip(x[inside], y[inside], flux[inside], strict=True):
            column, row = int(sx), int(sy)
            spot = np.exp(-((xx + column - sx) ** 2 + (yy + row - sy) ** 2) / (2 * 1.3**2))
            image[row - 6 : row + 7, column - 6 : column + 7] += value / 10.6 * spot
        header = fits.Header({"FOCALLEN": 20.0, "XPIXSZ": 5.0, "YPIXSZ": 5.0})
        paths.append(cwd / f"stars {index + 1}.fits")
        fits.writeto(paths[-1], image, header)
    project = cwd / "stars.astromosaic"
    grid = ("--center", *map(str, CENTER), "--size", *map(str, SIZE), "--scale", str(SCALE))
    run_cli(cli, cwd, "project", "create", *map(str, paths), "-o", str(project), *grid, "--json")

    most, over = 0, Event()

    def count() -> None:
        nonlocal most
        while not over.wait(0.2):
            command = ["tasklist", "/FI", f"IMAGENAME eq {cli.name}", "/FO", "CSV", "/NH"]
            listed = subprocess.run(command, capture_output=True, text=True, check=False).stdout
            most = max(most, listed.count(cli.name))

    counter = Thread(target=count)
    counter.start()
    try:
        report = run_cli(cli, cwd, "align", str(project), "--no-anchors")
    finally:
        over.set()
        counter.join()
    linked = [tuple(link["panels"]) for link in cast(Any, report["links"]) if link["accepted"]]
    assert {(1, 2), (2, 3)} <= set(linked)
    if cpu_workers() > 2:
        assert most >= 3, f"Align used {most} process(es); its workers did not start."


def check_bundle(bundle: Path) -> None:
    with TemporaryDirectory(prefix="AstroMosaic package check ") as scratch:
        cwd = Path(scratch)
        runtime = cwd / "runtime"
        shutil.copytree(bundle, runtime)
        cli = runtime / "astromosaic-cli.exe"
        assert not list(runtime.rglob("Qt6Core.dll")), "The headless bundle contains Qt."
        assert run_cli(cli, cwd, "smoke", "--spawn")["spawned"] is True
        check_raw(cli, cwd)
        check_align(cli, cwd)
        width, height = SIZE
        target = tan_output_wcs(CENTER, SIZE, SCALE, 0.0, Region(0, 0, width, height))
        header = target.to_header()
        header["FILTER"], header["BUNIT"] = "L", "MJy/sr"
        y, x = np.indices((height, width), dtype=np.int16)
        field = x - 3 * y
        path = cwd / "signed source.fits"
        fits.writeto(path, field, header)
        check_mosaic(cli, cwd, path, field.astype(np.float32), target)
        check_project(cli, cwd, path, field.astype(np.float32), target)
        check_bands(cli, cwd, path, field.astype(np.float32), target)

        zea_header = header.copy()
        zea_header["CTYPE1"], zea_header["CTYPE2"] = "RA---ZEA", "DEC--ZEA"
        zea = cwd / "equal area.fits"
        fits.writeto(zea, field, zea_header)
        check_project(cli, cwd, zea, field.astype(np.float32), WCS(zea_header), projection="ZEA")

        rgb = (np.stack((field, 2 * field, -field), axis=-1) / 4).astype(np.float32)
        rgb[12:17, 18:21] = np.nan
        fixtures: list[tuple[str, NDArray[np.float32] | NDArray[np.int16], int | None]] = [
            ("lzw", field.astype(np.int16), 2),
            ("deflate", rgb, 3),
            ("packbits", field.astype(np.int16), None),
        ]
        description = "AstroMosaic TIFF 1\n" + header.tostring(sep="\n", padding=False)
        for codec, samples, predictor in fixtures:
            path = cwd / f"{codec} source.tiff"
            tifffile.imwrite(
                path,
                samples,
                photometric="rgb" if samples.ndim == 3 else "minisblack",
                tile=(16, 16),
                compression=codec,
                predictor=predictor,
                description=description,
                metadata=None,
            )
            check_mosaic(cli, cwd, path, samples.astype(np.float32), target)
            if codec == "deflate":
                check_project(cli, cwd, path, rgb, target)
                xisf = check_mosaic(cli, cwd, path, rgb, target, output_suffix=".xisf")
                check_project(cli, cwd, xisf, rgb, target)
                report = run_cli(cli, cwd, "solve", str(xisf))
                assert report["stage"] == "existing-wcs"
        print(
            "Passed frozen worker spawning, camera RAW import, photos as TIFF/PNG/JPEG/FITS, Align in several processes, FITS/TIFF/XISF exports, ZEA, "
            "and saved band selection."
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path, help="Directory containing astromosaic-cli.exe.")
    check_bundle(parser.parse_args().bundle)
