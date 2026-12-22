"""CLI tests for R9.4a RC Astro commands and build-first export."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
import tifffile
from astropy.io import fits
from numpy.typing import NDArray

from astromosaic.cli import main
from astromosaic.core.job import DEFAULT_JOB_CONTEXT
from astromosaic.photometry.photo_settings import PhotoProfile, PhotoSettings
from astromosaic.pipeline.enhancement import (
    CACHE_ENV,
    BxtSettings,
    EnhancementSettings,
    NxtSettings,
    ProjectEnhancement,
)
from astromosaic.pipeline.mosaic import RenderSpec
from astromosaic.pipeline.project_enhancement import ensure_enhancements
from astromosaic.storage.project import (
    FileReference,
    MosaicProject,
    ProjectPanel,
    load_project,
    save_project,
)

FAKE_CLI = Path(__file__).resolve().parents[1] / "fixtures" / "fake_rc_astro.py"


def _write_fits(
    path: Path,
    data: NDArray[np.float32] | None = None,
    *,
    with_wcs: bool = False,
) -> Path:
    pixels = np.linspace(0.0, 0.5, 256, dtype=np.float32).reshape(16, 16) if data is None else data
    hdu = fits.PrimaryHDU(pixels)
    if with_wcs:
        hdu.header["CTYPE1"] = "RA---TAN"
        hdu.header["CTYPE2"] = "DEC--TAN"
        hdu.header["CRVAL1"] = 10.0
        hdu.header["CRVAL2"] = 20.0
        hdu.header["CRPIX1"] = 8.5
        hdu.header["CRPIX2"] = 8.5
        hdu.header["CDELT1"] = -0.001
        hdu.header["CDELT2"] = 0.001
        hdu.header["CUNIT1"] = "deg"
        hdu.header["CUNIT2"] = "deg"
        hdu.header["RADESYS"] = "ICRS"
    hdu.writeto(path)
    return path


def _make_project(tmp_path: Path, *, enabled: bool = False, with_wcs: bool = False) -> Path:
    p1 = _write_fits(tmp_path / "panel_one.fits", with_wcs=with_wcs)
    p2 = _write_fits(tmp_path / "panel_two.fits", with_wcs=with_wcs)
    render = (
        RenderSpec(center=(10.0, 20.0), size=(16, 16), scale_arcsec=3.6)
        if with_wcs
        else RenderSpec((0.0, 0.0), (1024, 1024), 2.0)
    )
    project = MosaicProject(
        panels=(
            ProjectPanel(FileReference.capture(p1)),
            ProjectPanel(FileReference.capture(p2)),
        ),
        render=render,
        assume_surface_brightness=with_wcs,
        enhancement=ProjectEnhancement(enabled=enabled),
    )
    project_path = tmp_path / "mosaic.astromosaic"
    save_project(project_path, project)
    return project_path


def test_tools_rc_astro_probe_and_unavailable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    exit_code = main(["tools", "rc-astro", "--rc-astro", str(FAKE_CLI), "--json"])
    assert exit_code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["schema_version"] == 1
    assert payload["command"] == "tools rc-astro"
    assert payload["status"] == "ok"
    assert payload["found"] is True
    assert payload["executable"] == str(FAKE_CLI)
    assert payload["cli_version"] == "2.7.0"
    assert payload["schema"] == 6
    assert "activation_url" not in payload
    products = {item["key"]: item for item in payload["products"]}
    assert products["bxt"]["licensed"] is True
    assert products["sxt"]["licensed"] is False
    assert any(device["id"] == "gpu0" for device in payload["devices"])

    monkeypatch.setenv("PATH", "")
    monkeypatch.delenv("ProgramFiles", raising=False)
    missing = tmp_path / "missing-rc-astro.exe"
    exit_missing = main(["tools", "rc-astro", "--rc-astro", str(missing), "--json"])
    assert exit_missing == 1
    unavailable = json.loads(capsys.readouterr().out)
    assert unavailable["status"] == "unavailable"
    assert unavailable["found"] is False
    assert "--rc-astro" in unavailable["message"]


def test_project_set_enhancement(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    project_path = _make_project(tmp_path)
    out_on = tmp_path / "on.astromosaic"

    exit_code = main(
        [
            "project",
            "set-enhancement",
            str(project_path),
            "-o",
            str(out_on),
            "--no-bxt-correct-only",
            "--sharpen-stars",
            "0.4",
            "--denoise",
            "0.6",
            "--iterations",
            "3",
            "--exclude-panel",
            "2",
            "--json",
        ]
    )
    assert exit_code == 0
    result = json.loads(capsys.readouterr().out)
    assert result["enabled"] is True
    assert result["excluded"] == [2]
    assert result["settings"]["bxt"]["correct_only"] is False
    assert result["settings"]["bxt"]["sharpen_stars"] == pytest.approx(0.4)
    assert result["settings"]["nxt"]["denoise"] == pytest.approx(0.6)
    assert result["settings"]["nxt"]["iterations"] == 3

    loaded = load_project(out_on)
    assert loaded.enhancement.enabled is True
    assert loaded.enhancement.settings == EnhancementSettings(
        bxt=BxtSettings(correct_only=False, sharpen_stars=0.4),
        nxt=NxtSettings(denoise=0.6, iterations=3),
    )
    assert loaded.panels[0].enhance is True
    assert loaded.panels[1].enhance is False

    out_off = tmp_path / "off.astromosaic"
    assert (
        main(
            [
                "project",
                "set-enhancement",
                str(out_on),
                "-o",
                str(out_off),
                "--off",
                "--json",
            ]
        )
        == 0
    )
    capsys.readouterr()
    loaded_off = load_project(out_off)
    assert loaded_off.enhancement.enabled is False
    assert loaded_off.enhancement.settings == loaded.enhancement.settings

    assert (
        main(
            [
                "project",
                "set-enhancement",
                str(out_on),
                "-o",
                str(tmp_path / "bad.astromosaic"),
                "--denoise",
                "1.5",
                "--json",
            ]
        )
        == 1
    )
    capsys.readouterr()

    assert (
        main(
            [
                "project",
                "set-enhancement",
                str(project_path),
                "-o",
                str(out_on),
                "--json",
            ]
        )
        == 1
    )
    capsys.readouterr()


def test_project_enhance_builds_reuses_and_requires_enabled(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv(CACHE_ENV, str(tmp_path / "cache"))
    off_project = _make_project(tmp_path, enabled=False)

    assert (
        main(
            [
                "project",
                "enhance",
                str(off_project),
                "-o",
                str(tmp_path / "fail.astromosaic"),
                "--rc-astro",
                str(FAKE_CLI),
                "--json",
            ]
        )
        == 1
    )
    capsys.readouterr()

    on_project = tmp_path / "enabled.astromosaic"
    assert (
        main(
            [
                "project",
                "set-enhancement",
                str(off_project),
                "-o",
                str(on_project),
                "--exclude-panel",
                "2",
                "--json",
            ]
        )
        == 0
    )
    capsys.readouterr()

    built_project = tmp_path / "built.astromosaic"
    assert (
        main(
            [
                "project",
                "enhance",
                str(on_project),
                "-o",
                str(built_project),
                "--rc-astro",
                str(FAKE_CLI),
                "--json",
            ]
        )
        == 0
    )
    first = json.loads(capsys.readouterr().out)
    assert first["built"] == [1]
    assert first["reused"] == []
    assert first["cli_version"] == "2.7.0"
    assert "1" in first["seconds"]

    loaded = load_project(built_project)
    assert loaded.enhancement.tools is not None
    assert loaded.enhancement.tools.cli_version == "2.7.0"

    reused_project = tmp_path / "reused.astromosaic"
    assert (
        main(
            [
                "project",
                "enhance",
                str(built_project),
                "-o",
                str(reused_project),
                "--rc-astro",
                str(FAKE_CLI),
                "--json",
            ]
        )
        == 0
    )
    second = json.loads(capsys.readouterr().out)
    assert second["built"] == []
    assert second["reused"] == [1]


def test_project_export_build_first_and_missing_refusal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv(CACHE_ENV, str(tmp_path / "cache"))
    monkeypatch.setenv("PATH", "")
    monkeypatch.delenv("ProgramFiles", raising=False)

    project_path = _make_project(tmp_path, enabled=True, with_wcs=True)
    missing_out = tmp_path / "missing_export.fits"
    exit_missing = main(
        [
            "project",
            "export",
            str(project_path),
            "-o",
            str(missing_out),
            "--json",
        ]
    )
    assert exit_missing == 1
    lines = [line for line in capsys.readouterr().out.splitlines() if line.strip()]
    error_payload = json.loads(lines[-1])
    assert "panel_one.fits" in error_payload["message"]
    assert not missing_out.exists()

    export_out = tmp_path / "enhanced_export.fits"
    exit_ok = main(
        [
            "project",
            "export",
            str(project_path),
            "-o",
            str(export_out),
            "--rc-astro",
            str(FAKE_CLI),
            "--json",
        ]
    )
    assert exit_ok == 0
    ok_lines = [line for line in capsys.readouterr().out.splitlines() if line.strip()]
    ok_payload = json.loads(ok_lines[-1])
    assert export_out.is_file()
    assert ok_payload["enhanced_built"] == [1, 2]
    assert ok_payload["enhancement"]["enabled"] is True
    assert ok_payload["enhancement"]["products"] == ["bxt", "nxt"]
    with fits.open(export_out) as hdul:
        history = " ".join(str(line) for line in hdul[0].header.get("HISTORY", []))
    assert "RC Astro BXT+NXT enhanced" in history
    assert "CLI 2." in history
    assert "enhancement settings" in history


def test_product_toggle_is_not_a_version_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from dataclasses import replace

    from astromosaic.core.job import DEFAULT_JOB_CONTEXT
    from astromosaic.pipeline.project_enhancement import (
        ensure_enhancements,
        panel_enhancement_states,
    )

    monkeypatch.setenv(CACHE_ENV, str(tmp_path / "cache"))
    base = _make_project(tmp_path, enabled=False)
    nxt_only = tmp_path / "nxt.astromosaic"
    assert main(["project", "set-enhancement", str(base), "-o", str(nxt_only), "--no-bxt"]) == 0
    built = tmp_path / "built.astromosaic"
    assert (
        main(["project", "enhance", str(nxt_only), "-o", str(built), "--rc-astro", str(FAKE_CLI)])
        == 0
    )
    capsys.readouterr()
    project = load_project(built)
    states = panel_enhancement_states(project)
    assert [state.status for state in states] == ["enhanced", "enhanced"]

    # Adding BXT keeps the recorded versions valid: the missing entries are built, no refusal.
    both = tmp_path / "both.astromosaic"
    assert main(["project", "set-enhancement", str(built), "-o", str(both), "--bxt"]) == 0
    both_project = load_project(both)
    assert [s.status for s in panel_enhancement_states(both_project)] == ["missing", "missing"]
    updated, report = ensure_enhancements(both_project, DEFAULT_JOB_CONTEXT, executable=FAKE_CLI)
    assert report is not None and report.built == (0, 1)
    assert updated.enhancement.tools is not None
    assert set(updated.enhancement.tools.versions()) == {"bxt", "nxt"}

    # A different recorded CLI version is a real change and is refused.
    assert both_project.enhancement.tools is not None
    stale = replace(
        both_project,
        enhancement=replace(
            both_project.enhancement,
            tools=replace(both_project.enhancement.tools, cli_version="0.0.1"),
        ),
    )
    with pytest.raises(ValueError, match="versions changed"):
        ensure_enhancements(stale, DEFAULT_JOB_CONTEXT, executable=FAKE_CLI)


def test_enhance_progress_json_reports_enhancement_not_render(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv(CACHE_ENV, str(tmp_path / "cache"))
    base = _make_project(tmp_path, enabled=False)
    enabled = tmp_path / "enabled.astromosaic"
    assert main(["project", "set-enhancement", str(base), "-o", str(enabled)]) == 0
    capsys.readouterr()
    out = tmp_path / "out.astromosaic"
    argv = ["project", "enhance", str(enabled), "-o", str(out), "--rc-astro", str(FAKE_CLI)]
    assert main([*argv, "--progress", "--json"]) == 0
    text = capsys.readouterr()
    assert "render" not in text.out + text.err
    assert '"stage": "enhance"' in text.out + text.err


def test_export_photo_profile_override_builds_for_final_profile(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv(CACHE_ENV, str(tmp_path / "cache"))
    grid = RenderSpec((120.0, -25.0), (16, 16), 4.0)
    pixels = np.tile(np.array([1200, 4900, 12455], dtype=np.uint16), (16, 16, 1))
    panel_path = tmp_path / "photo_panel.tiff"
    tifffile.imwrite(
        panel_path,
        pixels,
        photometric="rgb",
        metadata=None,
        description="AstroMosaic TIFF 1\n" + grid.output_wcs().to_header().tostring(sep="\n"),
    )

    base = tmp_path / "photo_base.astromosaic"
    save_project(
        base,
        MosaicProject(
            panels=(ProjectPanel(FileReference.capture(panel_path)),),
            render=grid,
            photo_settings=PhotoSettings(profile=PhotoProfile("linear-srgb")),
            enhancement=ProjectEnhancement(enabled=True),
        ),
    )

    built = tmp_path / "photo_built.astromosaic"
    assert (
        main(
            [
                "project",
                "enhance",
                str(base),
                "-o",
                str(built),
                "--rc-astro",
                str(FAKE_CLI),
                "--json",
            ]
        )
        == 0
    )
    first = json.loads(capsys.readouterr().out)
    assert first["built"] == [1]

    out = tmp_path / "photo_export.tiff"
    exit_code = main(
        [
            "project",
            "export-photo",
            str(built),
            "-o",
            str(out),
            "--photo-profile",
            "srgb",
            "--rc-astro",
            str(FAKE_CLI),
            "--json",
        ]
    )
    assert exit_code == 0
    assert out.is_file()
    lines = [line for line in capsys.readouterr().out.splitlines() if line.strip()]
    payload = json.loads(lines[-1])
    assert payload["enhanced_built"] == [1]
    assert payload["enhancement"]["enabled"] is True
    assert payload["enhancement"]["products"] == ["nxt"]


def test_changed_model_version_with_same_cli_is_refused(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv(CACHE_ENV, str(tmp_path / "cache"))
    base = _make_project(tmp_path, enabled=True)
    built = tmp_path / "built.astromosaic"
    assert (
        main(["project", "enhance", str(base), "-o", str(built), "--rc-astro", str(FAKE_CLI)]) == 0
    )
    capsys.readouterr()

    project = load_project(built)
    assert project.enhancement.tools is not None
    tools = project.enhancement.tools
    changed_versions = tuple(
        (product, 99.0 if product == "bxt" else version) for product, version in tools.ml_versions
    )
    stale = replace(
        project,
        enhancement=replace(
            project.enhancement,
            tools=replace(tools, ml_versions=changed_versions),
        ),
    )
    with pytest.raises(ValueError, match="versions changed"):
        ensure_enhancements(stale, DEFAULT_JOB_CONTEXT, executable=FAKE_CLI)
