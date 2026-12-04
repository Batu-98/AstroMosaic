from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
import tifffile
from scipy.ndimage import gaussian_filter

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
