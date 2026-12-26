"""Exercise the packaged desktop with synthetic data and no visible windows.

The frozen check drives the current desktop: a Simple sky project (open, relink, save
recovery, preview, the one-step export dialog for FITS, TIFF and XISF, cancel and retry,
the preview side panel's projection, bands), a Sky + Ground project (guided Align with the
real ground stage, Composition preview and export with the alpha raster), the command
panel and the solver settings. ``--in-process`` runs the same checks from a source
checkout, which keeps the script testable without a Windows build.
"""

import argparse
import ctypes
import json
import os
import shutil
import signal
import subprocess
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import replace
from hashlib import file_digest
from multiprocessing import freeze_support
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from typing import Any
from unittest.mock import patch

import numpy as np
import tifffile
from astropy.io import fits
from astropy.wcs import WCS
from numpy.typing import NDArray
from PySide6.QtCore import QCoreApplication, QEvent, QEventLoop, QSettings, Qt, QTimer
from PySide6.QtGui import QAction, QPalette
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox
from scipy.ndimage import gaussian_filter, map_coordinates
from scipy.spatial.transform import Rotation

from astromosaic.alignment.solution import AlignmentSolution, PanelPlacement, SolvedFrame
from astromosaic.astrometry import astap_probe
from astromosaic.astrometry.solve import SolveOptions, SolverAttempt, SolveResult, write_solution
from astromosaic.core import Region, Tile
from astromosaic.core.job import JobContext
from astromosaic.core.masks import FOREGROUND, MASK_EDGE, SKY, SourceMask, bounded_grid
from astromosaic.display import normalize_tile
from astromosaic.geometry import read_panel_geometry, tan_output_wcs
from astromosaic.geometry.camera import LensIntrinsics
from astromosaic.io import open_panel
from astromosaic.io.decode_cache import CACHE_ENV
from astromosaic.pipeline.alignment import AlignResult
from astromosaic.pipeline.mosaic import RenderSpec
from astromosaic.storage.project import (
    FileReference,
    Layer,
    MosaicProject,
    ProjectPanel,
    load_project,
    preview_project_layer,
    save_project,
)
from astromosaic.ui import mosaic_job, plate_solve_settings
from astromosaic.ui.export_review import ExportReview
from astromosaic.ui.plate_solve_settings import PlateSolveSettings
from astromosaic.ui.preview_gl import OpenGLPreview
from astromosaic.ui.project_window import ProjectWindow
from astromosaic.ui.solve_info_dialog import SolveInfoDialog

GPU_MOSAIC: dict[str, object] = {}
SIMPLE_MANIFEST = "Simple.astromosaic"
SKY_GROUND_MANIFEST = "Sky ground.astromosaic"
SLOW_MANIFEST = "Cancel.astromosaic"
RAW_TIMEOUT_MS = 900_000


# Fixtures -----------------------------------------------------------------------------


def make_simple_project(directory: Path) -> tuple[Path, Path]:
    """Two sky panels on one TAN grid: a FITS and a tiled TIFF that is moved afterwards."""
    size, shift = (96, 72), (35, 5)
    width, height = size
    rng = np.random.default_rng(271)
    field = gaussian_filter(rng.normal(size=(height + shift[1], width + shift[0])), 1.45)
    spec = RenderSpec((359.999, 25.0), size, 2.0, tile_size=24)
    panels = []
    tiff = directory / "second.tiff"
    for index, (x, y) in enumerate(((0, 0), shift)):
        samples = (100 + 10 * field[y : y + height, x : x + width]).astype(np.float32)
        samples[2, 3] = np.nan
        header = tan_output_wcs(
            spec.center, size, spec.scale_arcsec, 0, Region(x, y, width, height)
        ).to_header()
        header["FILTER"], header["BUNIT"] = "L", "MJy/sr"
        if index == 0:
            path = directory / "first.fits"
            fits.writeto(path, samples, header)
        else:
            path = tiff
            tifffile.imwrite(
                path,
                samples,
                photometric="minisblack",
                tile=(16, 16),
                compression="deflate",
                predictor=3,
                metadata=None,
                description="AstroMosaic TIFF 1\n" + header.tostring(sep="\n", padding=False),
            )
        panels.append(ProjectPanel(FileReference.capture(path)))
    manifest = directory / SIMPLE_MANIFEST
    save_project(manifest, MosaicProject(tuple(panels), render=spec))
    return manifest, tiff.rename(directory / "Moved second.tiff")


_LENS = LensIntrinsics(480, 320, 500.0)
_WORLD = LensIntrinsics(2400, 1400, 1000.0)
_RIDGE_ROW = 560


def _rotation(yaw_deg: float) -> NDArray[np.float64]:
    """Camera-to-world rotation of a horizontal pan with a slight tilt."""
    angles = [np.radians(yaw_deg - 12.0), np.radians(0.5 * yaw_deg / 12.0)]
    return np.asarray(Rotation.from_euler("yx", angles).as_matrix())


def _view(world: NDArray[np.float32], rotation: NDArray[np.float64]) -> NDArray[np.float32]:
    y, x = np.mgrid[0 : _LENS.height, 0 : _LENS.width].astype(np.float64)
    rays, _ = _LENS.pixels_to_rays(x.ravel(), y.ravel())
    wx, wy, _ = _WORLD.rays_to_pixels(rays @ rotation.T)
    sampled = map_coordinates(world, [wy, wx], order=1, mode="nearest")
    return np.asarray(sampled.reshape(_LENS.height, _LENS.width), dtype=np.float32)


def _rotvec(matrix: NDArray[np.float64]) -> tuple[float, float, float]:
    values = Rotation.from_matrix(matrix).as_rotvec()
    return float(values[0]), float(values[1]), float(values[2])


def make_sky_ground_project(directory: Path) -> tuple[Path, AlignmentSolution]:
    """Three Sky + Ground panels of one viewpoint: a smooth sky above a textured ground.

    The returned unanchored sky alignment is the truth. The check uses it in place of the
    sky stage, whose star matching has no synthetic fixture; the ground stage runs for real.
    """
    rng = np.random.default_rng(5)
    fine = gaussian_filter(rng.random((_WORLD.height, _WORLD.width)), 1.5)
    coarse = gaussian_filter(rng.random((_WORLD.height, _WORLD.width)), 8.0)
    texture = (fine - fine.min()) / np.ptp(fine) + 2 * (coarse - coarse.min()) / np.ptp(coarse)
    rows = np.arange(_WORLD.height)[:, None] * np.ones((1, _WORLD.width))
    ridge = (rows >= _RIDGE_ROW).astype(np.float32)
    world = np.where(ridge > 0, 20 + 10 * texture, 10).astype(np.float32)
    columns, grid_rows = bounded_grid((_LENS.width, _LENS.height), MASK_EDGE)
    truth = [_rotation(yaw) for yaw in (0.0, 12.0, 24.0)]
    panels = []
    for index, rotation in enumerate(truth):
        path = directory / f"sky ground {index}.fits"
        fits.writeto(path, _view(world, rotation), fits.Header({"BUNIT": "MJy/sr"}))
        below = _view(ridge, rotation)[
            ((np.arange(grid_rows) + 0.5) * _LENS.height / grid_rows).astype(int)
        ][:, ((np.arange(columns) + 0.5) * _LENS.width / columns).astype(int)]
        labels = np.where(below > 0.5, FOREGROUND, SKY).astype(np.uint8)
        panel = replace(
            ProjectPanel(FileReference.capture(path)),
            source_mask=SourceMask((_LENS.width, _LENS.height), labels.tobytes()),
            mask_state="edited",
        )
        panels.append(panel.with_role("sky-ground"))
    project = MosaicProject(
        tuple(panels),
        workflow="sky-ground",
        assume_surface_brightness=True,
        auto_frame_preview=True,
    )
    project = replace(project, render=replace(project.render, scale_arcsec=412.0))
    frame = SolvedFrame(0, "unanchored", _LENS, (), 0, 0, None, None)
    placements = tuple(PanelPlacement("unanchored", 0, _rotvec(r)) for r in truth)
    sky = AlignmentSolution(project.alignment_sources_key(), (frame,), placements, "0.0.0")
    manifest = directory / SKY_GROUND_MANIFEST
    save_project(manifest, project)
    return manifest, sky


# Window helpers -----------------------------------------------------------------------


def wait_for(
    window: ProjectWindow, condition: Callable[[], bool], timeout_ms: int = 15_000
) -> None:
    if condition():
        return
    loop = QEventLoop()
    poll, timeout = QTimer(), QTimer()
    poll.timeout.connect(lambda: loop.quit() if condition() else None)
    timeout.setSingleShot(True)
    timeout.timeout.connect(loop.quit)
    poll.start(10)
    timeout.start(timeout_ms)
    loop.exec()
    poll.stop()
    timeout.stop()
    if not condition():
        raise TimeoutError(f"Desktop check timed out. Last status: {window.status.text()}")


def idle(window: ProjectWindow, timeout_ms: int = 15_000) -> None:
    wait_for(
        window,
        lambda: (
            window.job is None and window._inspection_job is None and window._thumbnail_job is None
        ),
        timeout_ms,
    )


def open_project(window: ProjectWindow, path: Path) -> None:
    _, open_action, _, _ = window._file_actions
    with patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")):
        open_action.trigger()
    wait_for(window, lambda: window.job is None)  # projects open in a background job
    assert window.status.text() == f"Opened {path.name}.", window.status.text()
    idle(window)


def save_as(window: ProjectWindow, path: Path) -> None:
    _, _, _, save_as_action = window._file_actions
    with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")):
        save_as_action.trigger()
    assert window.project_path == path, window.status.text()


def build_preview(window: ProjectWindow, backend: str) -> Any:
    idle(window)
    assert window.preview_button.isEnabled(), window.status.text()
    window.preview_button.click()
    wait_for(window, lambda: window.job is None, 30_000)
    frame = window.viewport.frame
    assert frame is not None and frame.has_coverage, window.status.text()
    assert window.viewport.backend == backend, window.viewport.backend
    canvas = window.viewport.canvas
    if isinstance(canvas, OpenGLPreview):
        assert canvas.isValid() and not canvas.grabFramebuffer().isNull()
    else:
        assert not canvas.grab().isNull()
    return frame


@contextmanager
def export_dialog(
    destination: Path, *, alpha: bool = False, seen: list[ExportReview] | None = None
) -> Iterator[None]:
    """Answer the one-step export dialog with a typed destination and its format."""

    def answer(dialog: ExportReview) -> int:
        suffix = destination.suffix.casefold()
        index = next(
            (i for i, item in enumerate(dialog._description.formats) if suffix in item.suffixes),
            None,
        )
        assert index is not None, (suffix, [item.name for item in dialog._description.formats])
        dialog.formats.setCurrentIndex(index)
        dialog.destination_edit.setText(str(destination))
        if alpha:
            assert dialog.alpha_box is not None, "The dialog offers no alpha raster."
            dialog.alpha_box.setChecked(True)
        if seen is not None:
            seen.append(dialog)
        dialog.accept()
        return int(dialog.result())

    with (
        patch.object(ExportReview, "exec", answer),
        patch.object(
            QFileDialog,
            "getSaveFileName",
            side_effect=AssertionError("The export must not open a file dialog."),
        ),
    ):
        yield


def export(
    window: ProjectWindow, destination: Path, *, alpha: bool = False, wait: bool = True
) -> None:
    """Press Export Mosaic… and answer the export dialog."""
    idle(window)
    assert window.start_button.isEnabled(), window.status.text()
    with export_dialog(destination, alpha=alpha):
        window.start_button.click()
        if wait:
            wait_for(window, lambda: window.job is None, 60_000)
            assert window.status.text().startswith(f"Saved {destination.name}"), (
                window.status.text()
            )
        else:  # the review job runs first; keep the dialog patched until rendering starts
            wait_for(window, lambda: window.status.text().startswith("Rendering "))


def check_gpu_mosaic(window: ProjectWindow) -> dict[str, object]:
    """Report the GPU mosaic viewer state after an OpenGL preview."""
    viewport = window.viewport
    view = viewport.gpu_view
    frame = viewport.frame
    assert view is not None and frame is not None
    scene = frame.gpu_scene
    if scene is not None:
        assert not view.grabFramebuffer().isNull()
        wait_for(window, lambda: view.scene_active or bool(view.scene_reason))
        QCoreApplication.processEvents()  # the readout follows the paint through a queued signal
    resources = view.gpu_resources
    return {
        "scene": scene is not None,
        "scene_active": view.scene_active,
        "reason": view.scene_reason,
        "renderer": None if resources is None else resources.renderer,
        "texture_bytes": None if resources is None else resources.texture_bytes,
        "budget": None if resources is None else resources.budget,
        "readout": viewport._backend.text(),
    }


def read_grid_tile(reopened: Any, region: Region, fits_rows: bool) -> Tile:
    """Read an exported tile in sky-grid row order; FITS stores rows bottom-up (Q-052)."""
    if not fits_rows:
        return reopened.read_tile(region)
    height = reopened.descriptor.height
    stored = Region(region.x, height - region.y - region.height, region.width, region.height)
    tile = reopened.read_tile(stored)
    return Tile(region, tile.pixels[::-1], tile.valid[::-1])


def compare_export(
    window: ProjectWindow, path: Path, layer: Layer, frame: Any, *, band: str | None = None
) -> int:
    """Check an export against an independent preview render and the displayed frame."""
    reference = preview_project_layer(window.project, layer, JobContext(), band=band)
    assert reference.output_size == frame.size, (reference.output_size, frame.size)
    fits_rows = path.suffix.casefold() in (".fits", ".fit", ".fts")
    with open_panel(path) as reopened:
        tile = read_grid_tile(reopened, Region(0, 0, *reference.output_size), fits_rows)
        np.testing.assert_array_equal(tile.pixels, reference.tile.pixels)
        np.testing.assert_array_equal(tile.valid, reference.tile.valid)
        np.testing.assert_array_equal(normalize_tile(tile, frame.size).rgba, frame.rgba)
        if layer == "sky":
            assert reopened.descriptor.wcs_provenance is not None
        if reference.output_wcs is not None:
            width, height = reference.output_size
            columns = np.array([0, width // 2, width - 1])
            rows = np.array([0, height // 2, height - 1])
            stored_rows = height - 1 - rows if fits_rows else rows
            np.testing.assert_allclose(
                WCS(reopened.header).pixel_to_world_values(columns, stored_rows),
                reference.output_wcs.pixel_to_world_values(columns, rows),
                rtol=0,
                atol=1e-9,
            )
    return int(tile.valid.sum())


# Checks -------------------------------------------------------------------------------


def check_appearance(window: ProjectWindow) -> None:
    for name in ("Dark", "Light", "Dark"):
        next(a for a in window.findChildren(QAction) if a.text() == name).trigger()
        base = window.panels.viewport().palette().color(QPalette.ColorRole.Base)
        assert (base.lightness() < 128) == (name == "Dark")


def check_simple_project(window: ProjectWindow, directory: Path, backend: str) -> dict[str, int]:
    """Open, relink, save recovery, preview and export a Simple sky project."""
    manifest, moved = make_simple_project(directory)
    _, _, save_action, _ = window._file_actions

    open_project(window, manifest)
    assert window.project.workflow == "simple"
    assert "Source missing" in window.panels.cell(1, "Link").data()
    window.panels.selectRow(1)
    with patch.object(QFileDialog, "getOpenFileName", return_value=(str(moved), "")):
        window.relink_action.trigger()
    assert "Linked" in window.panels.cell(1, "Link").data()
    assert window.project.panels[1].source.path == moved
    idle(window)
    assert window.panels.cell(0, "WCS").data() == "Embedded"
    assert window.panels.cell(1, "WCS").data() == "Embedded"

    snapshot = manifest.read_bytes()
    with (
        patch.object(Path, "replace", side_effect=PermissionError("Test publication failure")),
        patch.object(window, "_error") as error,
    ):
        save_action.trigger()
        error.assert_called_once()
    assert manifest.read_bytes() == snapshot and not list(directory.glob("*.part"))
    save_action.trigger()
    assert load_project(manifest) == window.project
    open_project(window, manifest)
    assert "Linked" in window.panels.cell(1, "Link").data()

    assert window.layer_box.currentData() == "sky"
    # The fixture fits at full preview resolution once the scale is 100% (default 50%).
    resolution = window.viewport.resolution_box
    resolution.setCurrentIndex(resolution.findData(100))
    frame = build_preview(window, backend)
    if backend == "OpenGL":
        GPU_MOSAIC.update(check_gpu_mosaic(window))

    covered: dict[str, int] = {}
    for suffix in (".fits", ".tiff", ".xisf"):
        path = directory / f"sky{suffix}"
        export(window, path)
        covered[suffix[1:]] = compare_export(window, path, "sky", frame)
    assert len(set(covered.values())) == 1, covered

    # Cancel a slow export, then export again from the original project.
    slow = directory / SLOW_MANIFEST
    large = replace(window.project.render, size=(4096, 3072), tile_size=16)
    save_project(slow, replace(window.project, render=large, auto_frame_preview=False))
    open_project(window, slow)
    destination = directory / "cancelled.fits"
    export(window, destination, wait=False)
    assert list(directory.glob("*.part")) and not destination.exists()
    assert window.cancel_button.isEnabled() and window.job is not None
    window.cancel_button.click()
    wait_for(window, lambda: window.job is None)
    assert window.status.text() == "Mosaic cancelled.", window.status.text()
    assert not destination.exists() and not list(directory.glob("*.part"))
    open_project(window, manifest)
    export(window, destination)
    assert destination.is_file() and window.progress.value() == 100
    return covered


def check_projection(window: ProjectWindow, directory: Path, backend: str) -> int:
    """Switch the projection in the preview side panel and export the refreshed preview."""
    manifest = directory / SIMPLE_MANIFEST
    open_project(window, manifest)
    window.preview_settings_action.setChecked(True)
    box = window.preview_settings.projection
    assert box.currentData() == "TAN", box.currentData()
    box.setCurrentIndex(box.findData("ZEA"))
    assert window.project.render.projection == "ZEA"
    # The side panel refreshes the preview by itself after a short pause.
    wait_for(window, lambda: window.job is not None or window.viewport.frame is None, 5_000)
    wait_for(
        window,
        lambda: (
            window.job is None
            and window.viewport.frame is not None
            and "ICRS ZEA" in window.grid_summary.text()
        ),
        30_000,
    )
    frame = window.viewport.frame
    assert frame is not None and frame.has_coverage, window.status.text()
    assert window.viewport.backend == backend
    saved = directory / "Equal area.astromosaic"
    save_as(window, saved)
    open_project(window, saved)
    assert window.project.render.projection == "ZEA"
    frame = build_preview(window, backend)
    destination = directory / "Equal area sky.fits"
    export(window, destination)
    with fits.open(destination) as hdus:
        assert any(hdu.header.get("CTYPE1") == "RA---ZEA" for hdu in hdus)
    return compare_export(window, destination, "sky", frame)


def check_xisf_input(window: ProjectWindow, directory: Path, backend: str) -> int:
    """Add the exported XISF as a panel and preview it as an embedded-WCS sky panel."""
    exported = directory / "sky.xisf"
    reference_project = load_project(directory / SIMPLE_MANIFEST)
    window._set_project(MosaicProject(render=reference_project.render), None)
    with patch.object(
        QFileDialog, "getOpenFileNames", return_value=([str(exported)], "")
    ) as dialog:
        window.add_button.click()
        assert "*.xisf" in dialog.call_args.args[-1]
    idle(window, 30_000)
    assert window.panels.cell(0, "WCS").data() == "Embedded"
    frame = build_preview(window, backend)
    assert frame.has_coverage
    return int(np.count_nonzero(frame.rgba[..., 3]))


def check_bands(window: ProjectWindow, directory: Path, backend: str) -> int:
    spec = RenderSpec((359.999, 20.0), (16, 12), 7.2, projection="ZEA")
    header = spec.output_wcs().to_header()
    first, second = directory / "H-alpha panel.fits", directory / "O III panel.fits"
    expected = np.arange(192, dtype=np.float32).reshape(12, 16) - 30
    expected[5, 3] = np.nan
    header["FILTER"], header["BUNIT"] = "H-alpha", "MJy/sr"
    fits.writeto(first, -2 * expected, header)
    del header["FILTER"]
    header["BUNIT"] = "Jy/sr"
    fits.writeto(second, expected, header)
    project = MosaicProject(
        tuple(ProjectPanel(FileReference.capture(p)) for p in (first, second)), spec
    )
    window._set_project(project, None)
    idle(window)
    window.panels.selectRow(1)

    window.table_view.setCurrentText("All properties")
    assert window.panels.cell(1, "Size (px)").data() == "16 × 12"
    assert window.panels.properties.setData(window.panels.cell(1, "Band"), "O III")
    assert window.project.panels[1].band_override == "O III"
    manifest = directory / "Saved band selection.astromosaic"
    save_as(window, manifest)
    open_project(window, manifest)
    assert window.project.panels[1].band_override == "O III"
    assert not window.start_button.isEnabled()
    window.band_box.setCurrentIndex(window.band_box.findData("O III"))
    assert window.start_button.isEnabled() and "O III" in window.grid_summary.text()
    frame = build_preview(window, backend)
    destination = directory / "O III from desktop.fits"
    export(window, destination)
    with open_panel(destination) as reopened:
        tile = read_grid_tile(reopened, Region(0, 0, *spec.size), True)
        assert reopened.descriptor.filter_name == "O III" and reopened.descriptor.unit == "Jy/sr"
        assert reopened.header["CTYPE1"] == "RA---ZEA"
        np.testing.assert_array_equal(tile.pixels, expected)
        np.testing.assert_array_equal(tile.valid, np.isfinite(expected))
        np.testing.assert_array_equal(normalize_tile(tile, frame.size).rgba, frame.rgba)
    return int(tile.valid.sum())


def check_sky_ground(window: ProjectWindow, directory: Path, backend: str) -> dict[str, object]:
    """Guided Align with the real ground stage, then the Composition preview and export."""
    manifest, sky = make_sky_ground_project(directory)
    sky_stages: list[int] = []

    def stored_sky(project: MosaicProject, options: object, budget: int, context: JobContext):  # type: ignore[no-untyped-def]
        sky_stages.append(len(project.panels))
        context.check_cancelled()
        solution = replace(sky, sources_key=project.alignment_sources_key())
        return AlignResult(None, solution, {})  # type: ignore[arg-type]

    open_project(window, manifest)
    assert window.project.workflow == "sky-ground"
    assert window.align_button.isEnabled(), window.status.text()
    with patch.object(mosaic_job, "align_project", stored_sky):
        window.align_button.click()
        # Align opens the preview by itself once a panel is placed.
        wait_for(
            window,
            lambda: (
                window.job is None
                and window._inspection_job is None
                and window.viewport.frame is not None
            ),
            90_000,
        )
    assert sky_stages == [3], sky_stages
    ground = window.project.current_ground_solution()
    assert ground is not None, window.status.text()
    placed = [panel.status for panel in ground.panels]
    assert placed == ["placed"] * 3, (placed, window.status.text())
    assert window.layer_box.currentData() == "composition", window.layer_box.currentText()
    frame = window.viewport.frame
    assert frame is not None and frame.has_coverage, window.status.text()
    assert window.viewport.backend == backend
    gpu_scene = None
    if backend == "OpenGL":
        gpu_scene = check_gpu_mosaic(window)
    # The overlap highlight is a canvas overlay toggle since the UI redesign.
    assert window._overlap_overlay_action.isVisible()
    if window.overlap_check.isEnabled():
        window.overlap_check.setChecked(True)
        shown = window.viewport.frame
        assert shown is not None
        window.overlap_check.setChecked(False)

    _, _, save_action, _ = window._file_actions
    save_action.trigger()
    assert load_project(manifest) == window.project

    destination = directory / "composition.tif"
    export(window, destination, alpha=True)
    alpha = destination.with_name(f"{destination.stem}-alpha.tif")
    assert destination.is_file() and alpha.is_file(), window.status.text()
    # The preview is a reduced view of the export grid; the command panel check compares the
    # file with a CLI export of the same project byte for byte.
    with open_panel(destination) as reopened:
        width, height = reopened.descriptor.width, reopened.descriptor.height
        tile = reopened.read_tile(Region(0, 0, width, height))
    preview_width, preview_height = frame.output_size
    assert abs(width / height - preview_width / preview_height) < 0.02, (
        (width, height),
        frame.output_size,
    )
    with tifffile.TiffFile(alpha) as tiff:
        weight = tiff.pages[0].asarray()
    assert weight.shape[:2] == (height, width), (weight.shape, width, height)
    assert float(np.min(weight)) == 0 and float(np.max(weight)) == 1
    covered = int(tile.valid.sum())
    assert covered > 0
    return {
        "ground_placed": len(placed),
        "composition_pixels": covered,
        "alpha": True,
        "gpu_scene": gpu_scene,
    }


def check_commands(window: ProjectWindow, directory: Path) -> dict[str, object]:
    manifest = directory / SIMPLE_MANIFEST
    window._set_project(load_project(manifest), manifest)
    idle(window)
    panel = window.command_panel
    if not panel.isVisible():
        if window.command_toggle.isVisible():
            window.command_toggle.click()
        else:
            window.command_panel_action.setChecked(True)
    assert panel.isVisible() and window.command_panel_action.isChecked()
    assert panel.directory_field.text() == str(directory)

    def start(command: str) -> None:
        panel.entry.setText(command)
        panel.run_button.click()
        assert panel.is_running and not window.start_button.isEnabled()

    def result() -> dict[str, object]:
        wait_for(window, lambda: not panel.is_running, 60_000)
        lines = panel.output.toPlainText().splitlines()
        return dict(json.loads(next(line for line in reversed(lines) if line.startswith("{"))))

    start("smoke --spawn")
    assert result()["spawned"] is True

    start(f'project validate "{SIMPLE_MANIFEST}" --json')
    checked = result()
    assert checked["status"] == "ok", checked
    assert checked["panels"] == 2 and checked["width"] == 96, checked

    cancelled = directory / "command interrupted.fits"
    start(f'project export "{SLOW_MANIFEST}" -o "{cancelled.name}" --json --progress')
    wait_for(window, lambda: panel.status.text().startswith("Rendering "))
    assert list(directory.glob("*.part")) and not cancelled.exists()
    window.cancel_button.click()
    assert result()["status"] == "cancelled" and "130" in panel.status.text()
    assert not cancelled.exists() and not list(directory.glob("*.part"))

    matching = []
    for name, layer, output in (
        (SIMPLE_MANIFEST, "sky", "sky.fits"),
        (SKY_GROUND_MANIFEST, "composition", "composition.tif"),
    ):
        destination = f"command {output}"
        start(f'project export "{name}" -o "{destination}" --layer {layer} --json')
        exported = result()
        assert exported["status"] == "ok" and exported["layer"] == layer, exported
        assert (directory / destination).read_bytes() == (directory / output).read_bytes()
        matching.append(layer)
    assert panel.progress.value() == 100 and window.start_button.isEnabled()
    return {"validation": True, "cancelled": True, "matching_layers": matching}


def check_solver_settings(window: ProjectWindow, directory: Path) -> None:
    settings_file = directory / "settings.ini"
    missing_catalog = directory / "moved-stars.bin"

    def edit(dialog: PlateSolveSettings) -> int:
        dialog.gaia_catalog.setText(str(missing_catalog))
        dialog.astap.setText(str(directory / "moved-astap.exe"))
        dialog.astap_catalog.setText(str(directory))
        dialog.astap_database.setCurrentText("D50")
        dialog.check_button.click()
        try:
            wait_for(window, dialog.save_button.isEnabled)
            assert "catalog is missing" in dialog.message.text(), dialog.message.text()
            assert "ASTAP executable is missing" in dialog.message.text()
            dialog.save_button.click()
            return dialog.result()
        finally:
            if dialog._job is not None:
                dialog._job.cancel()
                assert dialog._job.wait(15_000)

    with (
        patch.object(
            plate_solve_settings,
            "_settings",
            side_effect=lambda: QSettings(str(settings_file), QSettings.Format.IniFormat),
        ),
        patch.object(PlateSolveSettings, "exec", edit),
    ):
        window.plate_solve_settings_action.trigger()
        assert window.status.text() == "Saved local plate solve settings.", window.status.text()
        options = plate_solve_settings.load_plate_solve_settings()
        assert options.gaia_catalog == missing_catalog and options.astap_database == "d50"


def check_plate_solve(window: ProjectWindow, directory: Path, fixtures: Path) -> dict[str, str]:
    """Solve with Gaia, ASTAP (cancelled mid-batch) and the fallback chain; optional fixtures."""
    directory.mkdir()
    center, size, scale = (250.42, 36.46), (32, 24), 1.0069
    spec = RenderSpec(center, size, scale)
    metadata = fits.Header({"FILTER": "L", "BUNIT": "ADU"})
    embedded = tan_output_wcs(center, size, scale, 0, spec.output_region()).to_header()
    sky_ready, reuse, ground = (
        directory / name for name in ("sky.fits", "reuse.fits", "ground.fits")
    )
    for path, header in ((sky_ready, embedded + metadata), (reuse, metadata), (ground, metadata)):
        fits.writeto(path, np.full((size[1], size[0]), 10.0, dtype=np.float32), header)

    reuse_path = directory / "reusable.wcs.json"
    with open_panel(reuse) as opened:
        solution = SolveResult(
            read_panel_geometry(embedded, *size),
            "existing-wcs",
            (SolverAttempt("existing-wcs", "solved", "Reference WCS"),),
        )
        write_solution(reuse_path, opened, solution)

    gaia_input, astap_input, retry_input = (
        directory / name for name in ("gaia-m13.fits", "astap-m13.fits", "retry-m13.fits")
    )
    fixture = fixtures / "phase2-solve-evidence/m13-primary.fits"
    with fits.open(fixture, memmap=False) as hdus:
        pixels = hdus[0].data
    for path in (gaia_input, astap_input, retry_input):
        header = metadata.copy()
        header["RA"], header["DEC"] = (60.0, 0.0) if path == retry_input else center
        header["PIXSCALE"] = scale * 2 if path == retry_input else scale
        fits.writeto(path, pixels, header)

    def digest(path: Path) -> bytes:
        with path.open("rb") as stream:
            return file_digest(stream, "sha256").digest()

    originals = {
        path: digest(path)
        for path in (sky_ready, reuse, ground, gaia_input, astap_input, retry_input, reuse_path)
    }
    options = SolveOptions(
        gaia_catalog=fixtures / "phase2-gaia/stars-gaia.bin",
        astap=fixtures / "astap/cli/astap_cli.exe",
        astap_catalog=fixtures / "astap/catalog",
    )
    reused = FileReference.capture(reuse_path)
    initial = MosaicProject(
        (
            ProjectPanel(FileReference.capture(sky_ready)),
            ProjectPanel(FileReference.capture(reuse), wcs_sidecar=reused),
            ProjectPanel(FileReference.capture(ground)).with_role("ground"),
            ProjectPanel(FileReference.capture(gaia_input)),
        ),
        render=spec,
        assume_surface_brightness=True,
    )
    manifest = directory / "Solve.astromosaic"
    save_project(manifest, initial)
    window._set_project(load_project(manifest), manifest)
    idle(window)

    def result(index: int) -> dict[str, object]:
        reference = window.project.panels[index].wcs_sidecar
        assert reference is not None, window.panels.cell(index, "Solve result").data(
            Qt.ItemDataRole.ToolTipRole
        )
        return json.loads(reference.path.read_text(encoding="utf-8"))

    def solve_and_wait() -> None:
        idle(window)
        window.plate_solve_action.trigger()
        assert window.job is not None
        wait_for(window, lambda: window.job is None, 65_000)

    settings_file = directory / "solver-settings.ini"
    with patch.object(
        plate_solve_settings,
        "_settings",
        side_effect=lambda: QSettings(str(settings_file), QSettings.Format.IniFormat),
    ):
        plate_solve_settings.save_plate_solve_settings(
            replace(options, astap=None, astap_catalog=None)
        )
        solve_and_wait()
        assert result(3)["stage"] == "gaia-dr3"
        assert window.project.panels[0].wcs_sidecar is None
        assert window.project.panels[1].wcs_sidecar == reused
        assert window.project.panels[2].wcs_sidecar is None
        assert window.status.text() == "Plate solve finished. 1 solved, 0 failed.", (
            window.status.text()
        )

        window._commit_project(
            replace(
                window.project,
                panels=window.project.panels
                + tuple(
                    ProjectPanel(FileReference.capture(path)) for path in (astap_input, retry_input)
                ),
            ),
            "Add Panels",
        )
        window._refresh()
        plate_solve_settings.save_plate_solve_settings(replace(options, gaia_catalog=None))
        paused, release = Event(), Event()
        processes: list[subprocess.Popen[str]] = []
        original_wait = astap_probe._wait_for_astap

        def pause_second(
            process: subprocess.Popen[str], timeout: float, context: JobContext
        ) -> str:
            if "-f" not in process.args:
                return original_wait(process, timeout, context)
            processes.append(process)
            if len(processes) == 2:
                paused.set()
                while not release.wait(0.01):
                    context.check_cancelled()
                context.check_cancelled()
            return original_wait(process, timeout, context)

        with (
            patch.object(astap_probe, "_wait_for_astap", pause_second),
            patch.object(
                astap_probe,
                "TemporaryDirectory",
                side_effect=lambda **kwargs: TemporaryDirectory(dir=directory, **kwargs),
            ),
        ):
            try:
                idle(window)
                window.plate_solve_action.trigger()
                wait_for(window, paused.is_set, 40_000)
                window.cancel_button.click()
                wait_for(window, lambda: window.job is None)
            finally:
                release.set()
        assert window.status.text() == "Plate solve cancelled. 1 solved, 0 failed.", (
            window.status.text()
        )
        first_astap = window.project.panels[4].wcs_sidecar
        assert result(4)["stage"] == "astap-hinted"
        assert window.project.panels[5].wcs_sidecar is None
        assert len(processes) == 2 and all(process.poll() is not None for process in processes)
        assert not list(directory.glob("astromosaic-astap-*"))

        plate_solve_settings.save_plate_solve_settings(
            replace(
                options,
                astap_catalog=directory / "missing-catalog",
                gaia_catalog=fixtures / "phase2-gaia/stars-deep-gaia17.bin",
                gaia_index=fixtures / "phase2-gaia/blind-gaia16.idx",
            )
        )
        solve_and_wait()
        fallback = result(5)
        assert fallback["stage"] == "gaia-dr3", window.panels.cell(5, "Solve result").data(
            Qt.ItemDataRole.ToolTipRole
        )
        assert window.project.panels[4].wcs_sidecar == first_astap

    assert window._save()
    reopened = load_project(manifest)
    assert reopened == window.project
    window._set_project(reopened, manifest)
    idle(window)
    build_preview(window, window.viewport.backend)
    exported = directory / "solved-mosaic.fits"
    export(window, exported)
    with fits.open(exported) as hdus:
        assert np.any(hdus[1].data > 0)
        assert any("astap-hinted WCS sidecar" in entry for entry in hdus[0].header["HISTORY"])
    assert all(digest(path) == expected for path, expected in originals.items())
    assert not list(directory.rglob("*.part"))
    return {"gaia": "gaia-dr3", "astap": "astap-hinted", "fallback": "gaia-dr3"}


def check_preview_process(window: ProjectWindow, directory: Path, backend: str) -> bool:
    """End the preview process once, preview again in a new one, and close without leaving it."""
    client = window._preview_client
    first = client.pid
    assert first is not None and client.available, "Previews did not run in their own process."
    open_project(window, directory / SIMPLE_MANIFEST)
    before = build_preview(window, backend)
    os.kill(first, signal.SIGTERM)
    after = build_preview(window, backend)
    second = client.pid
    assert second is not None and second != first and client.available
    assert np.array_equal(before.rgba, after.rgba)
    client.close()
    assert client.pid is None and not process_runs(second)
    return True


def process_runs(pid: int) -> bool:
    kernel = ctypes.WinDLL("kernel32")
    kernel.OpenProcess.restype = ctypes.c_void_p
    handle = kernel.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
    if not handle:
        return False
    try:
        return bool(kernel.WaitForSingleObject(ctypes.c_void_p(handle), 0) == 0x102)
    finally:
        kernel.CloseHandle(ctypes.c_void_p(handle))


# Runners ------------------------------------------------------------------------------


def check_raw_project(window: ProjectWindow, project: Path, output: Path) -> dict[str, object]:
    """Preview an aligned project of camera RAW files and export its photo with preserved tone."""
    cache = Path.cwd() / "raw cache"  # empty, so that this runtime develops the files itself
    with patch.dict(os.environ, {CACHE_ENV: str(cache)}):
        report = _raw_project_report(window, project, output)
    developed = len(list(cache.glob("raw-*/entry.json")))
    assert developed, "This runtime developed no camera RAW file."
    return report


def _raw_project_report(window: ProjectWindow, project: Path, output: Path) -> dict[str, object]:
    _, open_action, _, _ = window._file_actions
    with patch.object(QFileDialog, "getOpenFileName", return_value=(str(project), "")):
        open_action.trigger()
    idle(window, RAW_TIMEOUT_MS)
    window.panels.selectRow(0)
    label = window.panel_inspector.color_info.text()
    assert label.startswith("Camera RAW (linear)") and "White balance: Daylight" in label, label
    window.preview_button.click()
    idle(window, RAW_TIMEOUT_MS)
    frame = window.viewport.frame
    assert frame is not None and frame.photo_levels is not None, window.status.text()
    window.viewport.tone_box.setCurrentIndex(1)
    with export_dialog(output):
        window.start_button.click()
        wait_for(window, lambda: window.job is None, RAW_TIMEOUT_MS)
    assert window.status.text().startswith(f"Saved {output.name}"), window.status.text()
    with tifffile.TiffFile(output) as tiff:
        page = tiff.pages[0]
        assert page.dtype == np.uint16 and page.shape[-1] == 4, (page.dtype, page.shape)
    return {"panels": len(window.project.panels), "color": label, "output": str(output)}


def _refuse_modal(*args: object, **kwargs: object) -> object:
    raise AssertionError(f"Unexpected modal dialog: {args[1:3] if len(args) > 2 else args}")


def run_checks(
    backend: str,
    solve_fixtures: Path | None,
    directory: Path,
    raw: tuple[Path, Path] | None = None,
) -> dict[str, object]:
    """Drive one desktop window through every check and return the report."""
    app = QApplication.instance() or QApplication([sys.argv[0]])
    assert isinstance(app, QApplication)
    app.setQuitOnLastWindowClosed(False)
    platform = app.platformName()
    preferences = QSettings(str(directory / "workspace.ini"), QSettings.Format.IniFormat)
    preferences.setValue("view/liveSkyPreview", False)
    with (
        patch.object(SolveInfoDialog, "exec", _refuse_modal),
        patch.object(QMessageBox, "exec", _refuse_modal),
        patch.object(QMessageBox, "warning", _refuse_modal),
        patch.object(QMessageBox, "critical", _refuse_modal),
        patch.object(QMessageBox, "information", _refuse_modal),
        patch.object(QMessageBox, "question", _refuse_modal),
    ):
        window = ProjectWindow(preferences=preferences)
        window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        window.show()
        try:
            check_appearance(window)
            check_solver_settings(window, directory)
            simple = check_simple_project(window, directory, backend)
            projection = check_projection(window, directory, backend)
            xisf = check_xisf_input(window, directory, backend)
            bands = check_bands(window, directory, backend)
            sky_ground = check_sky_ground(window, directory, backend)
            commands = check_commands(window, directory)
            plate_solve = (
                check_plate_solve(window, directory / "solver", solve_fixtures)
                if solve_fixtures is not None
                else None
            )
            raw_project = check_raw_project(window, *raw) if raw is not None else None
            preview_process = check_preview_process(window, directory, backend)
            return {
                "backend": backend,
                "platform": platform,
                "covered_pixels": simple,
                "recovery": True,
                "cancel_and_retry": True,
                "solver_settings": True,
                "zea_covered_pixels": projection,
                "xisf_input_pixels": xisf,
                "band_covered_pixels": bands,
                "sky_ground": sky_ground,
                "command_panel": commands,
                "plate_solve": plate_solve,
                "raw_project": raw_project,
                "gpu_mosaic": GPU_MOSAIC or None,
                "preview_process": preview_process,
            }
        finally:
            panel = window.command_panel
            panel.cancel()
            wait_for(window, lambda: not panel.is_running)
            for job in (window.job, window._inspection_job, window._thumbnail_job):
                if job is not None:
                    job.cancel()
                    assert job.wait(15_000)
            window._saved = window.project
            window.hide()
            window.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def verify_report(report: dict[str, Any], backend: str, solve_fixtures: Path | None) -> None:
    assert report["backend"] == backend
    assert report["recovery"] and report["cancel_and_retry"] and report["solver_settings"]
    covered = report["covered_pixels"]
    assert covered["fits"] == covered["tiff"] == covered["xisf"] > 0, covered
    assert report["zea_covered_pixels"] > 0
    assert report["xisf_input_pixels"] > 0
    assert report["band_covered_pixels"] == 191
    sky_ground = report["sky_ground"]
    assert sky_ground["ground_placed"] == 3 and sky_ground["alpha"], sky_ground
    assert sky_ground["composition_pixels"] > 0, sky_ground
    assert report["command_panel"]["matching_layers"] == ["sky", "composition"]
    if backend == "OpenGL":
        gpu = report["gpu_mosaic"]
        assert gpu["scene"] and gpu["scene_active"], gpu
        # The small fixture fits zoomed in, so the readout may name native samples.
        assert gpu["texture_bytes"] > 0 and gpu["renderer"], gpu
        assert gpu["readout"].startswith("OpenGL · ") and " / " in gpu["readout"], gpu
    assert report["preview_process"]
    if solve_fixtures is not None:
        assert report["plate_solve"]["fallback"] == "gaia-dr3"


def frozen_check(backend: str, solve_fixtures: Path | None, raw: tuple[Path, Path] | None) -> None:
    runtime = Path(sys.executable).parent / "_internal"
    assert Path(sys._MEIPASS).resolve() == runtime.resolve()  # type: ignore[attr-defined]
    app = QApplication([sys.argv[0]])
    platform = "offscreen" if backend == "CPU" else "windows"
    assert app.platformName() == platform, app.platformName()
    print(json.dumps(run_checks(backend, solve_fixtures, Path.cwd(), raw)))


def in_process_check(
    backend: str, solve_fixtures: Path | None, raw: tuple[Path, Path] | None
) -> None:
    """Run the checks from a source checkout, for example on a development machine or CI."""
    if backend == "CPU":
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    with TemporaryDirectory(prefix="AstroMosaic desktop check ") as folder:
        directory = Path(folder)
        previous = Path.cwd()
        os.chdir(directory)
        try:
            report = run_checks(backend, solve_fixtures, directory, raw)
        finally:
            os.chdir(previous)
    verify_report(report, backend, solve_fixtures)
    print(json.dumps(report))


def check_bundle(
    bundle: Path,
    probe: Path,
    backend: str,
    solve_fixtures: Path | None,
    raw: tuple[Path, Path] | None,
) -> None:
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.upper().startswith(("PYTHON", "QT_", "CONDA", "VIRTUAL_ENV", "_PYI_"))
    }
    windows = Path(os.environ["SystemRoot"])
    env["PATH"] = f"{windows / 'System32'};{windows}"
    env["OPENBLAS_NUM_THREADS"] = "1"
    env["QT_QPA_PLATFORM"] = "offscreen" if backend == "CPU" else "windows"
    with TemporaryDirectory(prefix="AstroMosaic desktop check ") as folder:
        working = Path(folder)
        copied = working / "runtime"
        shutil.copytree(bundle, copied)
        check = copied / "astromosaic-desktop-check.exe"
        shutil.copy2(probe, check)
        command = [str(check), "--backend", backend]
        if solve_fixtures is not None:
            command.extend(("--solve-fixtures", str(solve_fixtures.resolve())))
        if raw is not None:
            command.extend(("--raw-project", *map(str, raw)))
        result = subprocess.run(
            command,
            cwd=working,
            env=env,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=(300 if solve_fixtures is not None else 240) + (3600 if raw is not None else 0),
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        if result.returncode:
            raise RuntimeError(result.stderr.strip() or result.stdout.strip())
        report = json.loads(result.stdout.strip().splitlines()[-1])
        verify_report(report, backend, solve_fixtures)
        print(json.dumps(report))


if __name__ == "__main__":
    freeze_support()
    parser = argparse.ArgumentParser(description=__doc__)
    frozen = getattr(sys, "frozen", False)
    parser.add_argument("--backend", choices=("CPU", "OpenGL"), default="CPU")
    parser.add_argument("--solve-fixtures", type=Path, help="Local Phase 2 fixture directory.")
    parser.add_argument(
        "--raw-project",
        type=Path,
        nargs=2,
        metavar=("PROJECT", "TIFF"),
        help="Also export this aligned project of camera RAW files to a new photo TIFF.",
    )
    if not frozen:
        parser.add_argument(
            "--in-process",
            action="store_true",
            help="Run the checks with this Python from a source checkout instead of a bundle.",
        )
        parser.add_argument("bundle", type=Path, nargs="?")
        parser.add_argument("probe", type=Path, nargs="?")
    args = parser.parse_args()
    raw_files = tuple(path.resolve() for path in args.raw_project) if args.raw_project else None
    if raw_files is not None:
        if not raw_files[0].is_file():
            parser.error(f"The project does not exist: {raw_files[0]}")
        if raw_files[1].exists():
            parser.error(f"The TIFF already exists: {raw_files[1]}")
    if frozen:
        frozen_check(args.backend, args.solve_fixtures, raw_files)
    elif args.in_process:
        in_process_check(args.backend, args.solve_fixtures, raw_files)
    else:
        if args.bundle is None or args.probe is None:
            parser.error("Give the desktop bundle and the check executable, or --in-process.")
        check_bundle(args.bundle, args.probe, args.backend, args.solve_fixtures, raw_files)
