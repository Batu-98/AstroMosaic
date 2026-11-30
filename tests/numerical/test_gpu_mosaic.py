"""Native checks of the R4a GPU compositor against the CPU warp and visual sampling."""

from __future__ import annotations

import os
from collections.abc import Iterator
from dataclasses import dataclass

import numpy as np
import pytest
from numpy.typing import NDArray
from scipy.ndimage import binary_dilation
from warp_reference import _geometry, _output, _wide_sip_panel

from astromosaic.core import Region, Tile
from astromosaic.geometry import PanelGeometry, sky_output_wcs
from astromosaic.geometry.node_grid import PanelNodeGrid
from astromosaic.geometry.warp import TileWarp
from astromosaic.photometry import PanelCorrection
from astromosaic.resampling import sample_visual, source_window

pytest.importorskip("PySide6")

if os.environ.get("ASTROMOSAIC_TEST_OPENGL") != "1":
    pytest.skip(
        "Set ASTROMOSAIC_TEST_OPENGL=1 on a native desktop with OpenGL 3.3.",
        allow_module_level=True,
    )

from PySide6.QtGui import QGuiApplication  # noqa: E402

from astromosaic.ui.gpu_mosaic import (  # noqa: E402
    GpuMosaicCompositor,
    GpuMosaicUnavailable,
    GpuPanel,
    offscreen_compositor,
)

COORDINATE_TOLERANCE = 0.05  # source pixels (R4a acceptance)


@pytest.fixture(scope="module")
def compositor() -> Iterator[GpuMosaicCompositor]:
    if QGuiApplication.instance() is None:
        QGuiApplication([])
    if QGuiApplication.platformName() in {"minimal", "offscreen"}:
        pytest.skip("The Qt platform has no OpenGL.")
    try:
        with offscreen_compositor() as opened:
            yield opened
    except GpuMosaicUnavailable as error:
        pytest.skip(str(error))


def _blank(factor: int, size: tuple[int, int]) -> tuple[NDArray[np.float32], NDArray[np.bool_]]:
    shape = (-(-size[1] // factor), -(-size[0] // factor))
    return np.zeros((*shape, 3), np.float32), np.ones(shape, np.bool_)


def _check_coordinates(
    compositor: GpuMosaicCompositor,
    target: PanelGeometry,
    panel: PanelGeometry,
    source_size: tuple[int, int],
    region: Region,
    scale: tuple[float, float] = (1.0, 1.0),
    shift: tuple[float, float] = (0.0, 0.0),
) -> int:
    grid = PanelNodeGrid.build(target, panel, region, scale, shift=shift)
    pixels, valid = _blank(16, source_size)
    compositor.set_panels([GpuPanel(pixels, valid, 16, source_size, grid)])
    drawn = compositor.render(
        (region.width, region.height), (region.x, region.y), mode="coordinates"
    ).reshape(-1, 4)
    warp = TileWarp.from_region(target, region, scale, always=True)
    assert warp is not None
    x, y, usable = warp.in_panel(panel, shift)
    mapped = drawn[:, 2] == 1.0
    np.testing.assert_array_equal(mapped, usable)
    error = np.hypot(drawn[mapped, 0] - x[usable], drawn[mapped, 1] - y[usable])
    assert float(error.max(initial=0.0)) <= COORDINATE_TOLERANCE
    return int(mapped.sum())


def test_gpu_coordinates_match_cpu_warp_on_reduced_and_detail_views(
    compositor: GpuMosaicCompositor,
) -> None:
    panel = _wide_sip_panel()
    size = (9600, 6400)
    target = _output(panel, "ZEA", size)
    # A reduced overview of the whole grid, then a 1:1 detail window.
    assert (
        _check_coordinates(
            compositor, target, panel, (6000, 4000), Region(0, 0, 400, 267), (24.0, 6400 / 267)
        )
        > 50_000
    )
    assert (
        _check_coordinates(
            compositor, target, panel, (6000, 4000), Region(4100, 3050, 320, 200), shift=(0.3, -0.2)
        )
        == 320 * 200
    )


def test_gpu_coordinates_follow_domain_edge_overrides(compositor: GpuMosaicCompositor) -> None:
    region = Region(0, 0, 256, 256)
    target = _geometry(
        sky_output_wcs((10.0, 40.0), (256, 256), 4100.0, 0.0, region, projection="ZEA")
    )
    panel = _geometry(
        sky_output_wcs((10.0, 40.0), (256, 256), 4300.0, 31.0, region, projection="ZEA")
    )
    grid = PanelNodeGrid.build(target, panel, region)
    assert len(grid.overrides) and (grid.cells < 0).any()
    assert _check_coordinates(compositor, target, panel, (256, 256), region) > 20_000


@dataclass(frozen=True)
class _Panel:
    geometry: PanelGeometry
    pixels: NDArray[np.float32]  # level 0
    valid: NDArray[np.bool_]
    weight: float
    correction: PanelCorrection | None


def _panel(
    center: tuple[float, float],
    rotation: float,
    size: tuple[int, int],
    channels: int,
    weight: float,
    correction: PanelCorrection | None,
    hole: bool,
) -> _Panel:
    region = Region(0, 0, *size)
    geometry = _geometry(sky_output_wcs(center, size, 31.0, rotation, region, projection="TAN"))
    y, x = np.mgrid[0 : size[1], 0 : size[0]].astype(np.float64)
    planes = [0.4 + 0.2 * np.sin(x / 37 + k) * np.cos(y / 29 - k) for k in range(channels)]
    pixels = np.stack(planes, axis=-1).astype(np.float32)
    valid = np.ones(size[::-1], np.bool_)
    if hole:
        valid &= np.hypot(x - 0.4 * size[0], y - 0.5 * size[1]) > 23
    pixels = pixels if channels == 3 else pixels[..., 0]
    return _Panel(geometry, pixels, valid, weight, correction)


def _level(panel: _Panel, factor: int) -> tuple[NDArray[np.float32], NDArray[np.bool_]]:
    if factor == 1:
        return panel.pixels, panel.valid
    height, width = (s // factor for s in panel.valid.shape)
    blocks = panel.valid[: height * factor, : width * factor].reshape(height, factor, width, factor)
    valid = blocks.all(axis=(1, 3))
    data = panel.pixels[: height * factor, : width * factor]
    data = data.reshape(height, factor, width, factor, *data.shape[2:]).mean(axis=(1, 3))
    return data.astype(np.float32), valid


def _cpu(
    target: PanelGeometry,
    panels: list[_Panel],
    factor: int,
    region: Region,
    scale: tuple[float, float],
) -> tuple[NDArray[np.float64], NDArray[np.bool_], NDArray[np.bool_]]:
    """Blend as the CPU visual preview; also return the band along each panel's edge."""
    warp = TileWarp.from_region(target, region, scale, always=True)
    assert warp is not None
    count = region.width * region.height
    numerator, denominator = np.zeros((count, 3)), np.zeros(count)
    edges = np.zeros((region.height, region.width), np.bool_)
    for panel in panels:
        px, py, usable = warp.in_panel(panel.geometry)
        pixels, valid = _level(panel, factor)
        offset = (factor - 1) / 2
        window = source_window(
            (px - offset) / factor, (py - offset) / factor, usable, valid.shape[1], valid.shape[0]
        )
        if window is None:
            continue
        rows, columns = window.region.slices
        tile = Tile(window.region, pixels[rows, columns].copy(), valid[rows, columns].copy())
        sampled = sample_visual(tile, window)
        assert sampled is not None
        indices, samples = sampled
        values = samples.astype(np.float64).reshape(indices.size, -1)
        if panel.correction is not None:
            height, width = panel.valid.shape
            panel.correction.apply(values, px[indices, None], py[indices, None], width, height)
        numerator[indices] += panel.weight * values
        denominator[indices] += panel.weight
        mask = np.zeros(count, np.bool_)
        mask[indices] = True
        mask = mask.reshape(edges.shape)
        edges |= (binary_dilation(mask) & ~mask) | (mask & binary_dilation(~mask))
    covered = denominator > 0
    numerator[covered] /= denominator[covered, None]
    shape = (region.height, region.width)
    return numerator.reshape(*shape, 3), covered.reshape(shape), edges


@pytest.mark.parametrize("factor", [1, 2])
@pytest.mark.parametrize("channels", [3, 1])
def test_gpu_blend_matches_cpu_visual_path(
    compositor: GpuMosaicCompositor, factor: int, channels: int
) -> None:
    size = (420, 300)
    region = Region(0, 0, *size)
    target = _geometry(sky_output_wcs((150.0, 20.0), size, 31.0, 0.0, region, projection="TAN"))
    panels = [
        _panel((149.96, 20.01), 7.0, (256, 200), channels, 1.0, None, hole=True),
        _panel(
            (150.05, 19.99),
            -4.0,
            (240, 210),
            channels,
            2.0,
            PanelCorrection(gain=1.1, background=(0.01, 0.02, -0.015)),
            hole=False,
        ),
    ]
    gpu_panels = []
    for panel in panels:
        pixels, valid = _level(panel, factor)
        grid = PanelNodeGrid.build(target, panel.geometry, region)
        height, width = panel.valid.shape
        gpu_panels.append(
            GpuPanel(pixels, valid, factor, (width, height), grid, panel.weight, panel.correction)
        )
    compositor.set_panels(gpu_panels)
    assert compositor.texture_bytes > 0
    drawn = compositor.render(size, (0, 0))
    covered = drawn[..., 3] > 0
    expected, expected_covered, edges = _cpu(target, panels, factor, region, (1.0, 1.0))

    # Coverage agrees except along a one-pixel band at each panel's edge, where
    # OpenCV's 1/32 px position rounding can add or drop a sample.
    assert not ((covered != expected_covered) & ~edges).any()
    assert expected_covered.sum() > 0.4 * expected_covered.size

    # Inside those bands the same panels contribute, so the blends agree.
    both = covered & expected_covered & ~edges
    values = drawn[..., :3][both] / drawn[..., 3][both, None]
    reference = expected[both]
    if channels == 1:
        values, reference = values[:, :1], reference[:, :1]
    # sample_visual rounds positions to 1/32 px; the data change by < 0.011 per px.
    assert float(np.abs(values - reference).max()) < 5e-4
