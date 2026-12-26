"""Robustness of the Sky + Ground layer sets: band cap, shared refiners, tone sharing,
sRGB preview fallback and the composition/alpha pair (S3 review F4, F6)."""

import sys
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
import tifffile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from composition_scene import SIZE, scene_project, srgb_icc  # noqa: E402

import astromosaic.pipeline.edge_refine as edge_refine  # noqa: E402
import astromosaic.storage.project as project_module  # noqa: E402
from astromosaic.core import Region  # noqa: E402
from astromosaic.core.job import JobContext, MosaicCancelled  # noqa: E402
from astromosaic.core.masks import MaskState  # noqa: E402
from astromosaic.io import PanelSource  # noqa: E402
from astromosaic.io.decode_cache import CACHE_ENV, DecodeCache  # noqa: E402
from astromosaic.pipeline.mosaic import _write_raster as write_raster  # noqa: E402
from astromosaic.storage.project import (  # noqa: E402
    _layer_sets,
    _share_tone,
    preview_project_layer,
    render_project_composition_photo,
    render_project_layer,
)


def test_both_layer_sets_measure_each_panel_edge_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    measured: list[PanelSource] = []
    original = edge_refine._strip_statistics

    def counting(source: PanelSource, context: JobContext) -> tuple[float, float]:
        measured.append(source)
        return original(source, context)

    monkeypatch.setattr(edge_refine, "_strip_statistics", counting)
    project = scene_project(tmp_path)
    with _layer_sets(project, JobContext()) as (sky, ground_set, _):
        assert len(sky.panels) == len(ground_set.panels) == 3
    assert len(measured) == 3  # three Sky + Ground panels, not once per layer set


@pytest.mark.parametrize(("state", "corrected"), [("auto", 3), ("review", 3), (None, 0)])
def test_only_automatic_masks_give_sky_cells_to_the_ground(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, state: MaskState | None, corrected: int
) -> None:
    calls: list[object] = []
    original = edge_refine._taken_by_ground

    def counting(*args: Any) -> Any:
        calls.append(args)
        return original(*args)

    monkeypatch.setattr(edge_refine, "_taken_by_ground", counting)
    project = scene_project(tmp_path)
    panels = tuple(replace(panel, mask_state=state) for panel in project.panels)
    with _layer_sets(replace(project, panels=panels), JobContext()):
        pass
    assert len(calls) == corrected


def test_gap_band_is_capped_at_a_quarter_of_the_frame_height(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(project_module, "gap_band_px", lambda placement, focal_px: 10_000)
    with _layer_sets(scene_project(tmp_path), JobContext()) as (sky, _, _):
        assert sky.gap_band_px == SIZE[1] // 4


def test_tone_sharing_tolerates_a_missing_sky_panel(tmp_path: Path) -> None:
    project = scene_project(tmp_path)
    with _layer_sets(project, JobContext()) as (sky, ground_set, ground):
        shared = _share_tone(project, replace(sky, panels=sky.panels[1:]), ground_set, ground)
    assert len(shared.panels) == len(ground_set.panels)
    # No pair matches after the shift, so no sky correction is lent to the wrong panel.
    assert [p.correction for p in shared.panels] == [p.correction for p in ground_set.panels]


def test_srgb_composition_previews_as_display_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write = tifffile.imwrite

    def with_srgb_profile(*args: Any, **kwargs: Any) -> Any:
        return write(*args, iccprofile=srgb_icc(), **kwargs)

    monkeypatch.setattr(tifffile, "imwrite", with_srgb_profile)
    project = scene_project(tmp_path, photo=True)
    monkeypatch.setattr(tifffile, "imwrite", write)
    with pytest.raises(ValueError, match="sRGB-encoded"):
        render_project_layer(project, "composition", tmp_path / "science.fits", JobContext())
    prepared: list[str] = []
    prepare: Any = vars(project_module)["_prepare_mosaic"]

    def counted(*args: Any, **kwargs: Any) -> Any:
        prepared.append(kwargs["intent"])
        return prepare(*args, **kwargs)

    monkeypatch.setattr(project_module, "_prepare_mosaic", counted)
    frame = preview_project_layer(project, "composition", JobContext())
    assert frame.visual_only and frame.tile.valid.any()
    assert prepared == ["preview", "preview"]  # one sky and one ground set, no second attempt
    prepared.clear()
    window = Region(0, 0, 20, 20)
    preview_project_layer(project, "composition", JobContext(), window=window)
    assert prepared == ["photo", "photo"]  # full resolution, no scientific attempt


def test_the_size_limit_of_the_photo_file_does_not_stop_a_preview(tmp_path: Path) -> None:
    project = scene_project(tmp_path, raw=True)  # RAW layers preview in photo colors
    project = replace(project, render=replace(project.render, max_output_bytes=1000))
    for view in ("composite", "ground"):
        frame = preview_project_layer(project, "composition", JobContext(), view=view)
        assert frame.tile.valid.any()
    with pytest.raises(ValueError, match="photo TIFF exceeds"):
        render_project_composition_photo(project, tmp_path / "photo.tif", JobContext(), tone=None)


def test_linear_detail_errors_are_not_retried_as_photo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = scene_project(tmp_path)
    calls: list[bool] = []

    def failing(*args: Any, photo: bool = False, **kwargs: Any) -> Any:
        calls.append(photo)
        raise ValueError("Input BUNIT values must use the same brightness scale.")

    monkeypatch.setattr(project_module, "_project_layer", failing)
    with pytest.raises(ValueError, match="BUNIT"):
        preview_project_layer(
            project, "composition", JobContext(), window=Region(0, 0, 20, 20)
        )
    assert calls == [False]


def _no_staged_files(directory: Path) -> bool:
    return not any(path.name.startswith(".astromosaic-") for path in directory.iterdir())


def test_cancelled_alpha_output_leaves_no_composition(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = write_raster
    calls = 0

    def cancel_second(*args: Any, **kwargs: Any) -> Any:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise MosaicCancelled("The job was cancelled.")
        return original(*args, **kwargs)

    monkeypatch.setattr(project_module, "_write_raster", cancel_second)
    project = scene_project(tmp_path)
    output, alpha = tmp_path / "out" / "composition.fits", tmp_path / "out" / "alpha.tif"
    output.parent.mkdir()
    with pytest.raises(MosaicCancelled):
        render_project_layer(project, "composition", output, JobContext(), alpha_destination=alpha)
    assert not output.exists() and not alpha.exists()
    assert _no_staged_files(output.parent)


def test_composition_taken_during_alpha_render_is_kept_and_alpha_removed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = write_raster
    output, alpha = tmp_path / "out" / "composition.fits", tmp_path / "out" / "alpha.tif"
    output.parent.mkdir()

    def other_writer(plan: Any, destination: Path, *args: Any, **kwargs: Any) -> Any:
        result = original(plan, destination, *args, **kwargs)
        if destination == alpha:
            output.write_bytes(b"another program")
        return result

    monkeypatch.setattr(project_module, "_write_raster", other_writer)
    with pytest.raises(FileExistsError):
        render_project_layer(
            scene_project(tmp_path), "composition", output, JobContext(), alpha_destination=alpha
        )
    assert output.read_bytes() == b"another program" and not alpha.exists()
    assert _no_staged_files(output.parent)


def test_composition_and_alpha_pair_is_published(tmp_path: Path) -> None:
    output, alpha = tmp_path / "out" / "composition.fits", tmp_path / "out" / "alpha.tif"
    output.parent.mkdir()
    render_project_layer(
        scene_project(tmp_path), "composition", output, JobContext(), alpha_destination=alpha
    )
    assert output.exists() and alpha.exists()
    assert _no_staged_files(output.parent)


def test_ground_entries_come_from_the_sky_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(CACHE_ENV, str(tmp_path / "cache"))
    groups: list[tuple[tuple[str, ...], ...]] = []
    original = DecodeCache._build_group

    def spy(
        self: DecodeCache,
        items: Sequence[tuple[PanelSource, str]],
        build_bytes: int,
        context: JobContext,
    ) -> None:
        groups.append(tuple(source.descriptor.mask_provenance for source, _ in items))
        original(self, items, build_bytes, context)

    monkeypatch.setattr(DecodeCache, "_build_group", spy)
    with _layer_sets(scene_project(tmp_path), JobContext(), preview=True) as (sky, ground_set, _):
        assert len(sky.panels) == len(ground_set.panels) == 3

    ground_groups = [
        group
        for group in groups
        if any("project-foreground-mask" in provenance for provenance in group)
    ]
    assert len(ground_groups) == 3
    for group in ground_groups:
        assert any("project-sky-mask" in provenance for provenance in group)


def test_photo_ground_entries_come_from_the_sky_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(CACHE_ENV, str(tmp_path / "cache"))
    write = tifffile.imwrite

    def with_srgb_profile(*args: Any, **kwargs: Any) -> Any:
        return write(*args, iccprofile=srgb_icc(), **kwargs)

    monkeypatch.setattr(tifffile, "imwrite", with_srgb_profile)
    project = scene_project(tmp_path, photo=True)
    monkeypatch.setattr(tifffile, "imwrite", write)

    groups: list[tuple[tuple[str, ...], ...]] = []
    original = DecodeCache._build_group

    def spy(
        self: DecodeCache,
        items: Sequence[tuple[PanelSource, str]],
        build_bytes: int,
        context: JobContext,
    ) -> None:
        groups.append(tuple(source.descriptor.mask_provenance for source, _ in items))
        original(self, items, build_bytes, context)

    monkeypatch.setattr(DecodeCache, "_build_group", spy)
    with _layer_sets(project, JobContext(), photo=True, preview=True) as (sky, ground_set, _):
        assert len(sky.panels) == len(ground_set.panels) == 3

    ground_groups = [
        group
        for group in groups
        if any("project-foreground-mask" in provenance for provenance in group)
    ]
    assert len(ground_groups) == 3
    for group in ground_groups:
        assert any("project-sky-mask" in provenance for provenance in group)
