"""Robustness of the Sky + Ground layer sets: band cap, shared refiners, tone sharing,
sRGB preview fallback and the composition/alpha pair (S3 review F4, F6)."""

import sys
from dataclasses import replace
from pathlib import Path
from struct import pack
from typing import Any

import pytest
import tifffile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from composition_scene import SIZE, scene_project  # noqa: E402

import astromosaic.pipeline.edge_refine as edge_refine  # noqa: E402
import astromosaic.storage.project as project_module  # noqa: E402
from astromosaic.core.job import JobContext, MosaicCancelled  # noqa: E402
from astromosaic.io import PanelSource  # noqa: E402
from astromosaic.pipeline.mosaic import _write_raster as write_raster  # noqa: E402
from astromosaic.storage.project import (  # noqa: E402
    _layer_sets,
    _share_tone,
    preview_project_layer,
    render_project_layer,
)


def test_both_layer_sets_measure_each_panel_edge_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    measured: list[PanelSource] = []
    original = edge_refine._strip_variance

    def counting(source: PanelSource, context: JobContext) -> float:
        measured.append(source)
        return original(source, context)

    monkeypatch.setattr(edge_refine, "_strip_variance", counting)
    project = scene_project(tmp_path)
    with _layer_sets(project, JobContext()) as (sky, ground_set, _):
        assert len(sky.panels) == len(ground_set.panels) == 3
    assert len(measured) == 3  # three Sky + Ground panels, not once per layer set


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


def _matrix_icc() -> bytes:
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


def test_srgb_composition_previews_as_display_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write = tifffile.imwrite

    def with_srgb_profile(*args: Any, **kwargs: Any) -> Any:
        return write(*args, iccprofile=_matrix_icc(), **kwargs)

    monkeypatch.setattr(tifffile, "imwrite", with_srgb_profile)
    project = scene_project(tmp_path, photo=True)
    monkeypatch.setattr(tifffile, "imwrite", write)
    with pytest.raises(ValueError, match="sRGB-encoded"):
        render_project_layer(project, "composition", tmp_path / "science.fits", JobContext())
    frame = preview_project_layer(project, "composition", JobContext())
    assert frame.visual_only and frame.tile.valid.any()


def test_linear_preview_errors_are_not_retried_as_photo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = scene_project(tmp_path)
    calls: list[bool] = []

    def failing(*args: Any, photo: bool = False, **kwargs: Any) -> Any:
        calls.append(photo)
        raise ValueError("Input BUNIT values must use the same brightness scale.")

    monkeypatch.setattr(project_module, "_project_layer", failing)
    with pytest.raises(ValueError, match="BUNIT"):
        preview_project_layer(project, "composition", JobContext())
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
