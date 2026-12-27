"""Export of the two-layer composition, the ground layer and the alpha raster (S3)."""

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import tifffile
from astropy.io import fits
from composition_scene import LENS, SIZE, scene_project
from numpy.typing import NDArray

from astromosaic.alignment.ground_solution import GroundSolution
from astromosaic.alignment.solution import AlignmentSolution, PanelPlacement
from astromosaic.cli import main
from astromosaic.core.masks import FOREGROUND, SourceMask
from astromosaic.storage.project import (
    FileReference,
    MosaicProject,
    ProjectPanel,
    save_project,
)

LAYER_KEYS = {
    "ground_panels",
    "left_out",
    "fallback_groups",
    "max_gap_px",
    "filled_px",
    "gap_fit_fallback",
}
STALE = "The ground solution is missing or stale; run Align."


def _saved(project: MosaicProject, tmp_path: Path, name: str = "scene") -> Path:
    path = tmp_path / f"{name}.astromosaic"
    save_project(path, project)
    return path


def _export(
    capsys: pytest.CaptureFixture[str], project: Path, output: Path, layer: str, *extra: str
) -> tuple[int, dict[str, Any]]:
    arguments = ["project", "export", str(project), "-o", str(output), "--layer", layer]
    status = main([*arguments, *extra, "--json"])
    lines = [line for line in capsys.readouterr().out.splitlines() if line.startswith("{")]
    return status, json.loads(lines[-1])


def _pixels(path: Path) -> NDArray[np.float32]:
    return np.asarray(fits.getdata(path, 0), dtype=np.float32)


def test_cli_exports_composition_ground_and_sky_layers(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    saved = _saved(scene_project(tmp_path), tmp_path)
    images = {}
    for layer in ("composition", "ground", "sky"):
        output = tmp_path / f"{layer}.fits"
        status, report = _export(capsys, saved, output, layer)
        assert status == 0 and output.exists(), report
        images[layer] = _pixels(output)
        if layer == "composition":
            assert set(report["layers"]) == LAYER_KEYS
            assert report["layers"]["ground_panels"] == 3
    covered = np.isfinite(images["composition"]) & (images["composition"] != 0)
    either = (np.isfinite(images["ground"]) & (images["ground"] != 0)) | (
        np.isfinite(images["sky"]) & (images["sky"] != 0)
    )
    assert covered.any() and covered[either].mean() > 0.99
    assert images["composition"].shape == images["sky"].shape == images["ground"].shape


def test_alpha_export_matches_the_composition_grid(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    saved = _saved(scene_project(tmp_path), tmp_path)
    output, alpha = tmp_path / "composition.fits", tmp_path / "alpha.tif"
    status, _ = _export(capsys, saved, output, "composition", "--alpha-output", str(alpha))
    assert status == 0
    values = np.asarray(tifffile.imread(alpha), dtype=np.float32)
    assert values.shape == _pixels(output).shape
    assert values.min() >= 0.0 and values.max() <= 1.0 and values.max() > 0.99


def test_alpha_output_needs_the_composition_layer(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    saved = _saved(scene_project(tmp_path), tmp_path)
    output, alpha = tmp_path / "sky.fits", tmp_path / "alpha.tif"
    status, report = _export(capsys, saved, output, "sky", "--alpha-output", str(alpha))
    assert status == 1 and "composition" in str(report["message"])
    assert not output.exists() and not alpha.exists()


def test_missing_or_stale_ground_solution_refuses(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    project = scene_project(tmp_path)
    panels = list(project.panels)
    mask = panels[1].source_mask
    assert mask is not None
    edited = bytearray(mask.labels)
    edited[:] = bytes([FOREGROUND]) * len(edited)
    panels[1] = replace(panels[1], source_mask=SourceMask(mask.source_size, bytes(edited)))
    for name, changed in (
        ("stale", replace(project, panels=tuple(panels))),
        ("missing", replace(project, ground_solution=None)),
    ):
        output = tmp_path / f"{name}.fits"
        status, report = _export(capsys, _saved(changed, tmp_path, name), output, "composition")
        assert status == 1 and STALE in str(report["message"]), name
        assert not output.exists()


def test_two_sky_frames_use_the_largest_and_report_the_rest(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    project = scene_project(tmp_path)
    alignment = project.alignment
    assert alignment is not None
    placements = list(alignment.panels)
    placements[2] = replace(placements[2], frame=1)
    frames = (*alignment.frames, replace(alignment.frames[0], reference=2))
    split = replace(project, alignment=replace(alignment, frames=frames, panels=tuple(placements)))
    output = tmp_path / "composition.fits"
    status, report = _export(capsys, _saved(split, tmp_path), output, "composition")
    assert status == 0, report
    assert report["layers"]["left_out"] == [2]
    assert report["layers"]["ground_panels"] == 2


def test_mixed_channel_layouts_are_rejected(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    project = scene_project(tmp_path)
    extra = tmp_path / "ground.tif"
    tifffile.imwrite(
        extra, np.full((LENS.height, LENS.width, 3), 20.0, np.float32), photometric="rgb"
    )
    mask = project.panels[0].source_mask
    assert mask is not None
    ground = replace(
        ProjectPanel(FileReference.capture(extra)),
        source_mask=SourceMask(SIZE, bytes([FOREGROUND]) * len(mask.labels)),
        mask_state="edited",
    ).with_role("ground")
    widened = replace(project, panels=(*project.panels, ground))
    alignment, solution = project.alignment, project.ground_solution
    assert alignment is not None and solution is not None
    widened = replace(
        widened,
        alignment=AlignmentSolution(
            widened.alignment_sources_key(),
            alignment.frames,
            (*alignment.panels, PanelPlacement("unplaced")),
            alignment.application_version,
        ),
    )
    widened = replace(
        widened,
        ground_solution=GroundSolution(
            widened.ground_sources_key(),
            (*solution.panels, replace(solution.panels[2])),
            solution.links,
            solution.held_out_p95_px,
            solution.application_version,
        ),
    )
    output = tmp_path / "composition.fits"
    status, report = _export(capsys, _saved(widened, tmp_path), output, "composition")
    assert status == 1 and not output.exists(), report
    assert "channel" in str(report["message"]) or "RGB" in str(report["message"]), report


def test_simple_mode_export_is_unchanged(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    project = replace(scene_project(tmp_path), workflow="simple", ground_solution=None)
    project = replace(
        project,
        panels=tuple(
            replace(p, source_mask=None, mask_state=None).with_role("sky") for p in project.panels
        ),
    )
    saved = _saved(project, tmp_path)
    sky = tmp_path / "sky.fits"
    status, report = _export(capsys, saved, sky, "sky")
    assert status == 0, report
    assert report["layers"] is None
    ground = tmp_path / "ground.fits"
    status, report = _export(capsys, saved, ground, "ground")
    assert status == 1 and "Sky + Ground" in str(report["message"])
    assert not ground.exists()


def test_photo_export_of_the_composition(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    saved = _saved(scene_project(tmp_path, photo=True), tmp_path)
    output = tmp_path / "composition.tif"
    status = main(["project", "export-photo", str(saved), "-o", str(output),
                   "--layer", "composition", "--panel-profile", "1=srgb",
                   "--panel-profile", "2=srgb", "--panel-profile", "3=srgb", "--json"])
    lines = [line for line in capsys.readouterr().out.splitlines() if line.startswith("{")]
    report = json.loads(lines[-1])
    assert status == 0 and output.exists(), report
    assert report["layers"]["ground_panels"] == 3
    assert tifffile.imread(output).shape[:2] == (report["height"], report["width"])


def test_photo_export_png_fits_and_option_validation(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    saved = _saved(scene_project(tmp_path, photo=True), tmp_path)
    png_out = tmp_path / "composition.png"
    status = main(
        [
            "project",
            "export-photo",
            str(saved),
            "-o",
            str(png_out),
            "--layer",
            "composition",
            "--bit-depth",
            "8",
            "--no-alpha",
            "--panel-profile",
            "1=srgb",
            "--panel-profile",
            "2=srgb",
            "--panel-profile",
            "3=srgb",
            "--json",
        ]
    )
    lines = [line for line in capsys.readouterr().out.splitlines() if line.startswith("{")]
    png_report = json.loads(lines[-1])
    assert status == 0 and png_out.exists(), png_report
    assert png_report["format"] == "PNG"
    assert png_report["bit_depth"] == 8
    assert png_report["alpha"] is False
    assert "quality" not in png_report

    fits_out = tmp_path / "composition.fits"
    status = main(
        [
            "project",
            "export-photo",
            str(saved),
            "-o",
            str(fits_out),
            "--layer",
            "composition",
            "--bit-depth",
            "16",
            "--panel-profile",
            "1=srgb",
            "--panel-profile",
            "2=srgb",
            "--panel-profile",
            "3=srgb",
            "--json",
        ]
    )
    lines = [line for line in capsys.readouterr().out.splitlines() if line.startswith("{")]
    fits_report = json.loads(lines[-1])
    assert status == 0 and fits_out.exists(), fits_report
    assert fits_report["format"] == "FITS"
    assert fits_report["bit_depth"] == 16
    assert fits_report["alpha"] is False
    assert "quality" not in fits_report

    bad_tif = tmp_path / "bad.tif"
    status = main(
        ["project", "export-photo", str(saved), "-o", str(bad_tif), "--quality", "90", "--json"]
    )
    assert status != 0 and not bad_tif.exists()
    capsys.readouterr()

    bad_jpg = tmp_path / "bad.jpg"
    status = main(
        ["project", "export-photo", str(saved), "-o", str(bad_jpg), "--no-alpha", "--json"]
    )
    err_lines = [line for line in capsys.readouterr().out.splitlines() if line.startswith("{")]
    err_report = json.loads(err_lines[-1])
    assert status != 0 and not bad_jpg.exists()
    assert "Only TIFF and PNG photos have an alpha channel." in str(err_report["message"])


def test_export_photo_writes_the_alpha_raster(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    saved = _saved(scene_project(tmp_path, photo=True), tmp_path)
    output, alpha = tmp_path / "composition.tif", tmp_path / "alpha.tif"
    status = main(["project", "export-photo", str(saved), "-o", str(output),
                   "--layer", "composition", "--alpha-output", str(alpha),
                   "--panel-profile", "1=srgb", "--panel-profile", "2=srgb",
                   "--panel-profile", "3=srgb", "--json"])
    lines = [line for line in capsys.readouterr().out.splitlines() if line.startswith("{")]
    report = json.loads(lines[-1])
    assert status == 0 and output.exists() and alpha.exists(), report
    weight = tifffile.imread(alpha)
    assert weight.ndim == 2 and weight.dtype.kind == "f"
    assert weight.shape == tifffile.imread(output).shape[:2]
    assert np.nanmin(weight) >= 0.0 and np.nanmax(weight) <= 1.0 and np.nanmax(weight) > 0.99


def test_export_photo_alpha_needs_the_composition_layer(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    saved = _saved(scene_project(tmp_path, photo=True), tmp_path)
    status = main(["project", "export-photo", str(saved), "-o", str(tmp_path / "s.tif"),
                   "--layer", "ground", "--alpha-output", str(tmp_path / "a.tif"),
                   "--panel-profile", "1=srgb", "--panel-profile", "2=srgb",
                   "--panel-profile", "3=srgb"])
    assert status != 0 and not (tmp_path / "a.tif").exists()
    assert "alpha" in capsys.readouterr().err.lower()
