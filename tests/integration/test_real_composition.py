"""S3 acceptance on the real master set: two-layer composition of `pano16-denoise`.

The time ratio of the composition to the sky-only export is recorded, not asserted, until
the owner accepts it. Set ``ASTROMOSAIC_COMPOSITION_REPORT`` to a folder to keep the
report and the owner-review crops; otherwise they go to the test's temporary folder.
"""

import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from time import perf_counter

import numpy as np
import pytest
import tifffile
from numpy.typing import NDArray

from astromosaic.core.job import JobContext
from astromosaic.pipeline.alignment import AlignOptions, align_project
from astromosaic.pipeline.composition import LayerView
from astromosaic.pipeline.ground_align import align_ground
from astromosaic.pipeline.mosaic import PhotoExport, _RasterPlan, _resolve_photo, _write_raster
from astromosaic.pipeline.sky_ground import apply_mask_estimates, estimate_panel_masks
from astromosaic.storage.project import (
    MosaicProject,
    _layer_plan,
    _layer_sets,
    load_project,
    render_project_composition_photo,
    render_project_photo,
)

_ROOT = Path(__file__).resolve().parents[2]
_SET = _ROOT / "data/pano16_denoise"
_PROJECT = _SET / "pano16_denoise.astromosaic"
_PANELS = ("DSC07211", "DSC07217", "DSC07223", "DSC07229", "DSC07235")
_STRIP, _STRIP_ROWS = 1536, 320  # 100% crops along the horizon


def _require() -> None:
    paths = [_PROJECT, *(_SET / f"{name}.tiff" for name in _PANELS)]
    if not all(path.is_file() for path in paths):
        pytest.skip("Place the pano16-denoise set in data/pano16_denoise (docs/regression-set.md).")


def _prepared(job: JobContext) -> MosaicProject:
    project = load_project(_PROJECT)
    project = replace(
        project,
        workflow="sky-ground",
        panels=tuple(panel.with_automatic_role() for panel in project.panels),
    )
    estimates, problems = estimate_panel_masks(project, range(len(project.panels)), job)
    assert not problems
    project = apply_mask_estimates(project, estimates)
    sky = align_project(
        project, AlignOptions(anchors=False), project.render.working_bytes, job
    ).solution
    assert sky is not None
    aligned = replace(project, alignment=sky)
    ground = align_ground(aligned, project.render.working_bytes, job)
    return replace(aligned, ground_solution=ground.solution)


@contextmanager
def _layer_views(project: MosaicProject, job: JobContext, view: LayerView) -> Iterator[_RasterPlan]:
    with _layer_sets(project, job, photo=True) as (sky, ground_set, ground):
        yield replace(_layer_plan(sky, ground_set, ground, view), seam_width=None)


def _display(pixels: NDArray[np.float32]) -> NDArray[np.uint8]:
    finite = pixels[np.isfinite(pixels)]
    low, high = np.percentile(finite, [1.0, 99.7])
    scaled = np.clip((np.nan_to_num(pixels) - low) / max(float(high - low), 1e-9), 0.0, 1.0)
    return np.asarray(np.round(255.0 * scaled**0.5), dtype=np.uint8)


def _save_png(path: Path, pixels: NDArray[np.float32]) -> None:
    import cv2

    image = _display(pixels[..., :3] if pixels.ndim == 3 else pixels)
    cv2.imwrite(str(path), image[..., ::-1] if image.ndim == 3 else image)


def _horizon_rows(alpha: NDArray[np.float32]) -> NDArray[np.int64]:
    """Per column, the first row where the ground blend weight passes one half."""
    ground = alpha > 0.5
    rows = np.where(ground.any(axis=0), ground.argmax(axis=0), -1)
    return np.asarray(rows, dtype=np.int64)


def _write_crops(
    folder: Path,
    composition: NDArray[np.float32],
    check: NDArray[np.float32],
    alpha: NDArray[np.float32],
) -> list[str]:
    rows = _horizon_rows(alpha)
    height, width = alpha.shape
    written = []
    for index, left in enumerate(range(0, width, _STRIP)):
        right = min(left + _STRIP, width)
        found = rows[left:right][rows[left:right] >= 0]
        if not found.size:
            continue
        top = int(np.clip(np.median(found) - _STRIP_ROWS // 2, 0, max(height - _STRIP_ROWS, 0)))
        window = (slice(top, top + _STRIP_ROWS), slice(left, right))
        for label, image in (("composition", composition), ("horizon-check", check)):
            name = f"horizon-{index:02d}-{label}.png"
            _save_png(folder / name, image[window])
            written.append(name)
    return written


def test_pano16_denoise_composition(tmp_path: Path) -> None:
    _require()
    pytest.importorskip("cv2")
    job = JobContext()
    project = _prepared(job)
    folder = Path(os.environ.get("ASTROMOSAIC_COMPOSITION_REPORT", tmp_path / "composition"))
    folder.mkdir(parents=True, exist_ok=True)

    started = perf_counter()
    render_project_photo(project, folder / "sky.tif", job, tone=None)
    sky_seconds = perf_counter() - started

    started = perf_counter()
    result = render_project_composition_photo(project, folder / "composition.tif", job, tone=None)
    composition_seconds = perf_counter() - started
    views: tuple[tuple[LayerView, str], ...] = (
        ("horizon-check", "horizon-check.tif"),
        ("alpha", "alpha.tif"),
    )
    for view, name in views:
        with _layer_views(project, job, view) as plan:
            photo = _resolve_photo(plan, PhotoExport(None), job) if view != "alpha" else None
            _write_raster(plan, folder / name, job, photo=photo)

    composition = np.asarray(tifffile.imread(folder / "composition.tif"), dtype=np.float32)
    check = np.asarray(tifffile.imread(folder / "horizon-check.tif"), dtype=np.float32)
    alpha = np.asarray(tifffile.imread(folder / "alpha.tif"), dtype=np.float32)
    layers = result.layers
    assert layers is not None
    assert layers.ground_panels == len(_PANELS) and layers.left_out == ()
    assert result.covered_pixels > 0
    # Pixels the render did not cover are written as zero; covered ones are finite.
    assert np.isfinite(composition).all()
    crops = _write_crops(folder, composition, check, alpha)

    report = {
        "set": "pano16-denoise",
        "size": [result.width, result.height],
        "layers": {
            "ground_panels": layers.ground_panels,
            "left_out": list(layers.left_out),
            "fallback_groups": list(layers.fallback_groups),
            "max_gap_px": layers.max_gap_px,
            "filled_px": layers.filled_px,
        },
        "seconds": {
            "sky": sky_seconds,
            "composition": composition_seconds,
            "ratio": composition_seconds / sky_seconds,
        },
        "ratio_limit": 1.6,
        "crops": crops,
    }
    (folder / "composition.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
