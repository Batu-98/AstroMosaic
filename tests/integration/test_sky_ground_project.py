from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
import tifffile
from scipy.ndimage import distance_transform_edt, gaussian_filter

from astromosaic.core.job import JobContext
from astromosaic.core.masks import SourceMask
from astromosaic.pipeline.sky_ground import (
    apply_mask_estimates,
    detect_workflow,
    estimate_panel_masks,
    needs_auto_mask,
)
from astromosaic.storage.project import FileReference, MosaicProject, ProjectPanel

_WIDTH, _HEIGHT = 384, 250


def _write_scene(path: Path, *, ground: bool, seed: int = 11) -> Path:
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:_HEIGHT, 0:_WIDTH]
    radius = np.hypot(x - _WIDTH / 2, y - _HEIGHT / 2) / np.hypot(_WIDTH, _HEIGHT) * 2
    sky = 1000 * (1 - 0.4 * radius**2) + rng.normal(0, 25, (_HEIGHT, _WIDTH))
    stars = rng.random((_HEIGHT, _WIDTH)) < 0.01
    sky[stars] += rng.uniform(200, 3000, int(stars.sum()))
    if ground:
        below = y > 190 + 10 * np.sin(x / 25)
        sky[below] = 150 + gaussian_filter(rng.normal(0, 8, (_HEIGHT, _WIDTH)), 0.5)[below]
    pixels = np.repeat((sky / 4000)[..., None], 3, axis=2).astype(np.float32)
    tifffile.imwrite(path, pixels, photometric="rgb")
    return path


def _panel(path: Path, **changes: object) -> ProjectPanel:
    return replace(ProjectPanel(FileReference.capture(path)), **changes)  # type: ignore[arg-type]


def test_detect_workflow_follows_roles(tmp_path: Path) -> None:
    sky = _panel(_write_scene(tmp_path / "sky.tiff", ground=False))
    assert detect_workflow(MosaicProject((sky, sky))) == "simple"
    mixed = replace(sky, foreground_suggestion="mixed")
    assert detect_workflow(MosaicProject((sky, mixed))) == "sky-ground"
    assert detect_workflow(MosaicProject((sky, sky.with_role("ground")))) == "sky-ground"


def test_auto_masks_fill_mixed_panels_and_keep_edited_ones(tmp_path: Path) -> None:
    edited_mask = SourceMask((_WIDTH, _HEIGHT), bytes([1]) * (_WIDTH * _HEIGHT // 2) + bytes(
        [2]
    ) * (_WIDTH * _HEIGHT // 2))
    project = MosaicProject(
        (
            _panel(_write_scene(tmp_path / "a.tiff", ground=True), foreground_suggestion="mixed"),
            _panel(
                _write_scene(tmp_path / "b.tiff", ground=True, seed=12),
                foreground_suggestion="mixed",
                source_mask=edited_mask,
            ),
            _panel(_write_scene(tmp_path / "c.tiff", ground=False), foreground_suggestion="sky-only"),
        )
    )
    assert [needs_auto_mask(p) for p in project.panels] == [True, False, False]
    estimates, problems = estimate_panel_masks(project, range(3), JobContext())
    updated = apply_mask_estimates(project, estimates)
    assert problems == ()
    assert updated.panels[0].mask_status in ("auto", "review")
    assert updated.panels[0].source_mask is not None
    assert updated.panels[1].source_mask == edited_mask
    assert updated.panels[1].mask_status == "edited"
    assert updated.panels[2].source_mask is None and updated.panels[2].role == "sky"
    assert [p.include_sky for p in updated.panels] == [True, True, True]
    assert [p.foreground_override for p in updated.panels] == [None, None, None]


def _write_lit_tree(path: Path) -> tuple[Path, np.ndarray]:
    """A starry sky over lit foliage at the sky's level whose glints are wide spots."""
    width, height = 1920, 1250  # a 384 x 250 mask grid
    rng = np.random.default_rng(77)
    image = 1000 + rng.normal(0, 6, (height, width))
    y, x = np.mgrid[0:height, 0:width]
    tree = (x - 300) ** 2 / 750**2 + (y - 1250) ** 2 / 850**2 < 1
    spot_y, spot_x = np.mgrid[-12:13, -12:13]
    for count, sigma, inside, brightness in ((3000, 1.2, False, 1.0), (600, 3.5, True, 2.0)):
        placed = 0
        while placed < count:
            sx, sy = rng.uniform(12, width - 13), rng.uniform(12, height - 13)
            if tree[int(sy), int(sx)] != inside:
                continue
            cx, cy = int(sx), int(sy)
            flux = brightness * rng.uniform(3000, 12000)
            spot = np.exp(-((spot_x + cx - sx) ** 2 + (spot_y + cy - sy) ** 2) / (2 * sigma**2))
            image[cy - 12 : cy + 13, cx - 12 : cx + 13] += flux / (2 * np.pi * sigma**2) * spot
            placed += 1
    pixels = np.repeat((image / 4000)[..., None], 3, axis=2).astype(np.float32)
    tifffile.imwrite(path, pixels, photometric="rgb")
    cells = tree[2::5, 2::5]  # cell centers of the 384 x 250 grid
    return path, cells


def test_auto_masks_take_wide_glints_on_lit_foliage_for_ground(tmp_path: Path) -> None:
    path, tree = _write_lit_tree(tmp_path / "lit.tiff")
    project = MosaicProject((_panel(path, foreground_suggestion="mixed"),))
    estimates, problems = estimate_panel_masks(project, [0], JobContext())
    assert problems == ()
    mask = estimates[0].mask
    assert mask is not None
    labels = mask.grid()
    inside = distance_transform_edt(tree) > 16  # the star-free window places the edge
    assert np.mean(labels[inside] == 2) > 0.98
    assert np.mean(labels[~tree][: 50 * 384] == 1) > 0.95


def test_auto_masks_follow_the_detected_suggestion(tmp_path: Path) -> None:
    project = MosaicProject((_panel(_write_scene(tmp_path / "a.tiff", ground=True)),))
    assert not needs_auto_mask(project.panels[0])  # unchecked panels count as sky
    estimates, _ = estimate_panel_masks(project, [0], JobContext())
    updated = apply_mask_estimates(project, estimates)
    assert updated.panels[0].role == "sky-ground"
    assert updated.panels[0].mask_status in ("auto", "review")


def test_attached_fits_mask_is_never_replaced(tmp_path: Path) -> None:
    source = _write_scene(tmp_path / "a.tiff", ground=True)
    attached = tmp_path / "mask.fits"
    attached.write_bytes(b"mask placeholder")
    panel = _panel(source, sky_mask=FileReference.capture(attached)).with_role("sky-ground")
    assert not needs_auto_mask(panel)
    assert panel.mask_status == "edited"
    project = MosaicProject((panel,))
    estimates, _ = estimate_panel_masks(project, [0], JobContext())
    updated = apply_mask_estimates(project, estimates).panels[0]
    assert (updated.sky_mask, updated.source_mask, updated.mask_state, updated.role) == (
        panel.sky_mask, None, None, "sky-ground"
    )


def test_unreadable_panel_is_reported_and_others_continue(tmp_path: Path) -> None:
    gone = _write_scene(tmp_path / "gone.tiff", ground=True)
    kept = _write_scene(tmp_path / "kept.tiff", ground=True, seed=13)
    project = MosaicProject(
        (
            _panel(gone, foreground_suggestion="mixed"),
            _panel(kept, foreground_suggestion="mixed"),
        )
    )
    gone.unlink()
    estimates, problems = estimate_panel_masks(project, range(2), JobContext())
    assert list(estimates) == [1]
    assert len(problems) == 1 and problems[0].startswith("gone.tiff:")
    updated = apply_mask_estimates(project, estimates)
    assert updated.panels[0].mask_status == "missing"
    assert updated.panels[1].mask_status in ("auto", "review")


def test_cancellation_stops_the_estimates(tmp_path: Path) -> None:
    from astromosaic.core.job import MosaicCancelled

    project = MosaicProject(
        (_panel(_write_scene(tmp_path / "a.tiff", ground=True), foreground_suggestion="mixed"),)
    )
    with pytest.raises(MosaicCancelled):
        estimate_panel_masks(project, [0], JobContext(lambda: True))
