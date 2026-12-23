"""A synthetic Sky + Ground scene shared by the composition tests: three panels, one ridge."""

from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from struct import pack

import numpy as np
import tifffile
from astropy.io import fits
from numpy.typing import NDArray
from raw_dng import write_dng
from scipy.ndimage import map_coordinates
from scipy.spatial.transform import Rotation

from astromosaic.alignment.ground_solution import GroundPlacement, GroundSolution
from astromosaic.alignment.solution import AlignmentSolution, PanelPlacement, SolvedFrame
from astromosaic.core.masks import FOREGROUND, MASK_EDGE, SKY, SourceMask, bounded_grid
from astromosaic.geometry.camera import LensIntrinsics
from astromosaic.storage.project import FileReference, MosaicProject, ProjectPanel

FloatArray = NDArray[np.float64]
LENS = LensIntrinsics(480, 320, 500.0)
SIZE = (LENS.width, LENS.height)
WORLD = LensIntrinsics(2400, 1400, 1000.0)
SKY_LEVEL, GROUND_LEVEL, RIDGE_ROW = 10.0, 20.0, 760
DRIFT_DEG = 1.375  # about 12 output pixels at 0.1144 degrees per pixel


def rotation_at(yaw_deg: float) -> FloatArray:
    angles = [np.radians(yaw_deg - 10.0), np.radians(0.5 * yaw_deg / 12.0)]
    return np.asarray(Rotation.from_euler("yx", angles).as_matrix())


def view_of(world: NDArray[np.float32], rotation: FloatArray) -> NDArray[np.float32]:
    y, x = np.mgrid[0 : LENS.height, 0 : LENS.width].astype(np.float64)
    rays, _ = LENS.pixels_to_rays(x.ravel(), y.ravel())
    wx, wy, _ = WORLD.rays_to_pixels(rays @ rotation.T)
    sampled = map_coordinates(world, [wy, wx], order=1, mode="nearest")
    return np.asarray(sampled.reshape(LENS.height, LENS.width), dtype=np.float32)


def rotvec(matrix: FloatArray) -> tuple[float, float, float]:
    values = Rotation.from_matrix(matrix).as_rotvec()
    return float(values[0]), float(values[1]), float(values[2])


def scene_project(
    tmp_path: Path,
    drift_deg: float = 0.0,
    *,
    photo: bool = False,
    raw: bool = False,
    ground_gain: Sequence[float] | None = None,
) -> MosaicProject:
    rows = np.arange(WORLD.height, dtype=np.float32)[:, None] * np.ones((1, WORLD.width))
    ridge = (rows >= RIDGE_ROW).astype(np.float32)
    world = np.where(ridge > 0, GROUND_LEVEL, SKY_LEVEL).astype(np.float32)
    columns, grid_rows = bounded_grid(SIZE, MASK_EDGE)
    panels = []
    truth = [rotation_at(yaw) for yaw in (0.0, 10.0, 20.0)]
    if ground_gain is not None and len(ground_gain) != len(truth):
        raise ValueError("Give one ground gain per panel.")
    for i, rotation in enumerate(truth):
        view = view_of(world, rotation)
        ridge_view = view_of(ridge, rotation)
        if ground_gain is not None:
            view = np.where(ridge_view > 0.5, view * np.float32(ground_gain[i]), view)
        if raw:  # a camera RAW file with its black level at 600
            path = tmp_path / f"p{i}.dng"
            write_dng(path, np.rint(600 + view * 200.0).astype(np.uint16))
        elif photo:  # an RGB UInt16 TIFF, the input of the photo path
            path = tmp_path / f"p{i}.tif"
            levels = np.clip(view * 2000.0, 0, 65535).astype(np.uint16)
            tifffile.imwrite(path, np.stack([levels] * 3, axis=-1), photometric="rgb")
        else:
            path = tmp_path / f"p{i}.fits"
            fits.writeto(path, view, overwrite=True)
        below = ridge_view[
            ((np.arange(grid_rows) + 0.5) * LENS.height / grid_rows).astype(int)
        ][:, ((np.arange(columns) + 0.5) * LENS.width / columns).astype(int)]
        labels = np.where(below > 0.5, FOREGROUND, SKY).astype(np.uint8)
        panel = replace(
            ProjectPanel(FileReference.capture(path)),
            source_mask=SourceMask(SIZE, labels.tobytes()),
            mask_state="edited",
        )
        panels.append(panel.with_role("sky-ground"))
    project = MosaicProject(tuple(panels), workflow="sky-ground", assume_surface_brightness=True)
    project = replace(project, render=replace(project.render, scale_arcsec=412.0))
    frame = SolvedFrame(0, "unanchored", LENS, (), 0, 0, None, None)
    placements = tuple(PanelPlacement("unanchored", 0, rotvec(r)) for r in truth)
    alignment = AlignmentSolution(project.alignment_sources_key(), (frame,), placements, "0.0.0")
    project = replace(project, alignment=alignment)
    true_g = np.asarray(Rotation.from_euler("xyz", [0.01, -0.02, 0.005], degrees=True).as_matrix())
    # The ground stitch of the last panel is off by ``drift_deg`` (the sky turned between exposures).
    drift = [np.eye(3), np.eye(3), Rotation.from_euler("x", drift_deg, degrees=True).as_matrix()]
    ground = GroundSolution(
        project.ground_sources_key(),
        tuple(
            GroundPlacement("placed", 0, rotvec(true_g.T @ d @ r), 30)
            for d, r in zip(drift, truth, strict=True)
        ),
        (),
        None,
        "test",
    )
    return replace(project, ground_solution=ground)


def srgb_icc() -> bytes:
    """A minimal matrix/TRC ICC profile with the sRGB tone curve."""

    def fixed(values: tuple[float, ...]) -> bytes:
        return pack(f">{len(values)}i", *(round(value * 65536) for value in values))

    colorants = (
        (0.43607, 0.22249, 0.01392),
        (0.38506, 0.71689, 0.09708),
        (0.14308, 0.06062, 0.71410),
    )
    curve = (
        b"para"
        + bytes(4)
        + pack(">HH", 4, 0)
        + fixed((2.4, 1 / 1.055, 0.055 / 1.055, 1 / 12.92, 0.04045, 0, 0))
    )
    header = bytearray(128)
    header[8] = 4
    header[12:24] = b"mntrRGB XYZ "
    header[36:40] = b"acsp"
    tags = bytearray(pack(">I", 6))
    offset = 128 + 4 + 6 * 12
    payload = bytearray()
    for channel, xyz in zip((b"r", b"g", b"b"), colorants, strict=True):
        for tag, data in ((b"XYZ", b"XYZ " + bytes(4) + fixed(xyz)), (b"TRC", curve)):
            tags.extend(pack(">4sII", channel + tag, offset + len(payload), len(data)))
            payload.extend(data)
    header[:4] = pack(">I", offset + len(payload))
    return bytes(header + tags + payload)
