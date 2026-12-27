"""A synthetic sky with a Milky Way, stars and one H-alpha cloud, seen by color and H-alpha frames."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path

import numpy as np
import tifffile
from composition_scene import rotvec
from numpy.typing import NDArray
from scipy.spatial.transform import Rotation

from astromosaic.alignment.solution import AlignmentSolution, PanelPlacement, SolvedFrame
from astromosaic.core import Region
from astromosaic.core.job import JobContext
from astromosaic.core.masks import FOREGROUND, MASK_EDGE, SKY, SourceMask, bounded_grid
from astromosaic.geometry.camera import LensIntrinsics
from astromosaic.photometry.photo_settings import PhotoProfile, PhotoSettings
from astromosaic.pipeline.mosaic import RenderSpec, _prepare_mosaic, _PreparedMosaic, _WorkingBudget
from astromosaic.storage.project import (
    FileReference,
    MosaicProject,
    ProjectPanel,
    _halpha_inputs,
    _verified_inputs,
)

FloatArray = NDArray[np.float64]
LENS = LensIntrinsics(720, 480, 720.0)
ARCSEC = 290.0  # a little coarser than the frames (286 arcsec per pixel)
CLOUD, CLOUD_LIGHT, CLOUD_WIDTH = (0.13, 0.07), 0.05, 0.035
NOISE = 8e-4
_WHITE = 65_535


def _camera(yaw: float) -> FloatArray:
    return np.asarray(Rotation.from_euler("y", yaw, degrees=True).as_matrix())


def _places(yaw: float) -> tuple[FloatArray, FloatArray]:
    """World positions of the pixels on the tangent plane of the middle of the sky."""
    y, x = np.mgrid[0 : LENS.height, 0 : LENS.width].astype(np.float64)
    rays, _ = LENS.pixels_to_rays(x.ravel(), y.ravel())
    world = rays @ _camera(yaw).T
    u, v = world[:, 0] / world[:, 2], world[:, 1] / world[:, 2]
    return u.reshape(x.shape), v.reshape(x.shape)


def _stars(u: FloatArray, v: FloatArray, yaw: float) -> FloatArray:
    rng = np.random.default_rng(11)
    places, light = rng.uniform(-0.8, 0.8, (500, 2)), rng.uniform(0.02, 0.3, 500)
    rays = np.column_stack((places, np.ones(500)))
    rays /= np.linalg.norm(rays, axis=1)[:, None]
    px, py, _ = LENS.rays_to_pixels(rays @ _camera(yaw))
    image = np.zeros(u.shape)
    for x, y, peak in zip(px, py, light, strict=True):
        if 6 < x < LENS.width - 7 and 6 < y < LENS.height - 7:
            rows, columns = np.mgrid[round(y) - 5 : round(y) + 6, round(x) - 5 : round(x) + 6]
            image[rows, columns] += peak * np.exp(-((rows - y) ** 2 + (columns - x) ** 2) / 2.4)
    return image


def color_light(u: FloatArray, v: FloatArray) -> FloatArray:
    """Red, green and blue of the sky without stars; each has structure of its own."""
    band = np.exp(-((v - 0.15 * u) ** 2) / 0.03)
    red = 0.10 + 0.05 * band + 0.02 * np.sin(5 * u)
    green = 0.09 + 0.03 * band + 0.02 * np.cos(6 * v)
    return np.stack((red, green, 0.08 + 0.02 * band), axis=-1)


def cloud(u: FloatArray, v: FloatArray) -> FloatArray:
    distance = (u - CLOUD[0]) ** 2 + (v - CLOUD[1]) ** 2
    return np.asarray(CLOUD_LIGHT * np.exp(-distance / (2 * CLOUD_WIDTH**2)))


def _write(path: Path, image: FloatArray, seed: int, noise: float = NOISE) -> None:
    noisy = image + np.random.default_rng(seed).normal(0, noise, image.shape)
    levels = np.clip(np.rint(noisy * _WHITE), 0, 65535).astype(np.uint16)
    tifffile.imwrite(path, levels, photometric="rgb" if levels.ndim == 3 else "minisblack")


def color_frame(path: Path, yaw: float, seed: int) -> None:
    u, v = _places(yaw)
    _write(path, color_light(u, v) + _stars(u, v, yaw)[..., None] * (1.0, 0.9, 0.8), seed)


def halpha_frame(
    path: Path, yaw: float, seed: int, *, light: float = 1.0, noise: float = NOISE,
    nebula: bool = True,
) -> None:  # fmt: skip
    """A color camera behind an H-alpha filter: red has the cloud and a part of the other light."""
    u, v = _places(yaw)
    sky, stars = color_light(u, v), _stars(u, v, yaw)
    green = 0.4 * sky[..., 1] + 0.01 * np.sin(9 * u + 4 * v) + 0.1 * stars
    red = 0.9 * green + 0.15 * sky[..., 0] + 0.2 * stars + 0.004
    red += nebula * cloud(u, v)
    _write(path, light * np.stack((red, green, green), axis=-1), seed, noise)


def sky_mask(ground_rows: int = 0) -> SourceMask:
    columns, rows = bounded_grid((LENS.width, LENS.height), MASK_EDGE)
    labels = np.full((rows, columns), SKY, dtype=np.uint8)
    if ground_rows:
        labels[-ground_rows * rows // LENS.height :] = FOREGROUND
    return SourceMask((LENS.width, LENS.height), labels.tobytes())


def halpha_project(
    folder: Path,
    *,
    color: Sequence[float] = (-7.0, 7.0),
    halpha: Sequence[float] = (3.0,),
    lights: Sequence[float] | None = None,
    noises: Sequence[float] | None = None,
    nebula: bool = True,
) -> MosaicProject:
    """Color panels first, then the marked H-alpha panels, at these yaw angles in degrees."""
    paths = []
    for index, yaw in enumerate(color):
        paths.append(folder / f"color{index}.tif")
        color_frame(paths[-1], yaw, 20 + index)
    for index, yaw in enumerate(halpha):
        paths.append(folder / f"ha{index}.tif")
        light = 1.0 if lights is None else lights[index]
        noise = NOISE if noises is None else noises[index]
        halpha_frame(paths[-1], yaw, 40 + index, light=light, noise=noise, nebula=nebula)
    panels = tuple(
        ProjectPanel(FileReference.capture(path)).with_role("sky").with_halpha(index >= len(color))
        for index, path in enumerate(paths)
    )
    project = MosaicProject(
        panels,
        assume_surface_brightness=True,
        photo_settings=PhotoSettings(PhotoProfile("linear-srgb"), exposure="off", brightness="off"),
    )
    project = replace(project, render=replace(project.render, scale_arcsec=ARCSEC))
    frame = SolvedFrame(0, "unanchored", LENS, (), 0, 0, None, None)
    places = tuple(
        PanelPlacement("unanchored", 0, rotvec(_camera(yaw))) for yaw in (*color, *halpha)
    )
    solution = AlignmentSolution(project.alignment_sources_key(), (frame,), places, "0.0.0")
    return replace(project, alignment=solution)


@contextmanager
def prepared(
    project: MosaicProject,
    *,
    preview: bool = False,
    grid: RenderSpec | None = None,
    context: JobContext | None = None,
) -> Iterator[_PreparedMosaic]:
    """The mosaic as the photo export or the preview prepares it; ``grid`` is a finished grid."""
    context = context or JobContext()
    with _prepare_mosaic(
        spec=grid or project.render,
        destination=None,
        context=context,
        intent="preview" if preview else "photo",
        fixed_grid=grid is not None,
        **_verified_inputs(project, context, use_photo=True, require_enhancement=not preview),
        halpha=_halpha_inputs(project, context, required=not preview),
    ) as mosaic:
        yield mosaic


def picture(
    mosaic: _PreparedMosaic, *, tile_size: int = 512, window: Region | None = None
) -> tuple[NDArray[np.float32], NDArray[np.float32]]:
    """The color pixels and the H-alpha layer of the whole grid or of ``window``."""
    raster = replace(mosaic, spec=replace(mosaic.spec, tile_size=tile_size)).raster()
    where = window or Region(0, 0, *mosaic.size)
    pixels = np.full((where.height, where.width, 3), np.nan, dtype=np.float32)
    layer = np.zeros((where.height, where.width, 2), dtype=np.float32)
    budget = _WorkingBudget(mosaic.spec.working_bytes)
    for rendered in raster.tiles(*mosaic.size, budget, JobContext(), window=window):
        region = rendered.tile.region
        rows = slice(region.y - where.y, region.y - where.y + region.height)
        columns = slice(region.x - where.x, region.x - where.x + region.width)
        pixels[rows, columns] = rendered.tile.pixels
        if rendered.halpha is not None:
            layer[rows, columns] = rendered.halpha
    return pixels, layer
