"""Integration tests for R6a CLI flow: create without grid, set-optics and mosaic <project>."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from astropy.io import fits

from astromosaic.astrometry.hints import PanelOptics
from astromosaic.astrometry.solve_budget import SolveBudgetExceeded
from astromosaic.cli import main
from astromosaic.storage.project import FileReference, PanelSolveOutcome, load_project


def _write_fits(
    path: Path,
    *,
    camera: str | None = None,
    focal_mm: float | None = None,
    pixel_um: float | None = None,
    wcs: bool = False,
) -> Path:
    hdu = fits.PrimaryHDU(np.zeros((16, 16), dtype=np.float32))
    if camera is not None:
        hdu.header["INSTRUME"] = camera
    if focal_mm is not None:
        hdu.header["FOCALLEN"] = focal_mm
    if pixel_um is not None:
        hdu.header["XPIXSZ"] = pixel_um
        hdu.header["YPIXSZ"] = pixel_um
    if wcs:
        hdu.header["CTYPE1"] = "RA---TAN"
        hdu.header["CTYPE2"] = "DEC--TAN"
        hdu.header["CRVAL1"] = 180.0
        hdu.header["CRVAL2"] = 0.0
        hdu.header["CRPIX1"] = 8.5
        hdu.header["CRPIX2"] = 8.5
        hdu.header["CDELT1"] = -0.001
        hdu.header["CDELT2"] = 0.001
    hdu.writeto(path)
    return path


def test_create_without_grid_sets_auto_frame(tmp_path: Path) -> None:
    p1 = _write_fits(tmp_path / "p1.fits", camera="CamA")
    p2 = _write_fits(tmp_path / "p2.fits", camera="CamA")
    project_path = tmp_path / "p.astromosaic"

    status = main(["project", "create", str(p1), str(p2), "-o", str(project_path)])

    assert status == 0
    project = load_project(project_path)
    assert project.auto_frame_preview is True
    assert [panel.source.path for panel in project.panels] == [p1.resolve(), p2.resolve()]


def test_create_with_partial_grid_fails(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    p1 = _write_fits(tmp_path / "p1.fits")
    project_path = tmp_path / "partial.astromosaic"

    status = main(["project", "create", str(p1), "-o", str(project_path), "--center", "10", "20"])

    assert status != 0
    assert not project_path.exists()
    assert "together" in capsys.readouterr().err


def test_set_optics_by_camera(tmp_path: Path) -> None:
    p1 = _write_fits(tmp_path / "p1.fits", camera="ILCE-7M3")
    p2 = _write_fits(tmp_path / "p2.fits", camera="ASI2600MM")
    p3 = _write_fits(tmp_path / "p3.fits", camera="ilce-7m3")
    source = tmp_path / "source.astromosaic"
    out = tmp_path / "optics.astromosaic"
    assert main(["project", "create", str(p1), str(p2), str(p3), "-o", str(source)]) == 0

    status = main(
        [
            "project",
            "set-optics",
            str(source),
            "-o",
            str(out),
            "--camera",
            "ILCE-7M3",
            "--focal",
            "24",
            "--pixel-size",
            "5.9",
        ]
    )

    assert status == 0
    updated = load_project(out)
    assert updated.panels[0].optics == PanelOptics(24.0, 5.9, 5.9)
    assert updated.panels[1].optics == PanelOptics()
    assert updated.panels[2].optics == PanelOptics(24.0, 5.9, 5.9)

    bad_out = tmp_path / "missing-cam.astromosaic"
    bad_status = main(
        [
            "project",
            "set-optics",
            str(source),
            "-o",
            str(bad_out),
            "--camera",
            "UnknownCam",
            "--focal",
            "50",
        ]
    )
    assert bad_status != 0
    assert not bad_out.exists()


def test_set_optics_by_panel_keeps_pitch(tmp_path: Path) -> None:
    p1 = _write_fits(tmp_path / "p1.fits")
    p2 = _write_fits(tmp_path / "p2.fits")
    source = tmp_path / "source.astromosaic"
    with_pitch = tmp_path / "with_pitch.astromosaic"
    updated_focal = tmp_path / "updated_focal.astromosaic"
    assert main(["project", "create", str(p1), str(p2), "-o", str(source)]) == 0
    assert (
        main(
            [
                "project",
                "set-optics",
                str(source),
                "-o",
                str(with_pitch),
                "--panel",
                "1",
                "--focal",
                "14",
                "--pixel-size",
                "4.5",
            ]
        )
        == 0
    )

    status = main(
        [
            "project",
            "set-optics",
            str(with_pitch),
            "-o",
            str(updated_focal),
            "--panel",
            "1",
            "--focal",
            "35",
        ]
    )

    assert status == 0
    project = load_project(updated_focal)
    assert project.panels[0].optics == PanelOptics(35.0, 4.5, 4.5)
    assert project.panels[1].optics == PanelOptics()


def test_mosaic_flow_stops_on_missing_optics(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    p1 = _write_fits(tmp_path / "p1.fits", focal_mm=14.0, pixel_um=4.5)
    p2 = _write_fits(tmp_path / "p2.fits")
    project_path = tmp_path / "scene.astromosaic"
    output = tmp_path / "out.tif"
    assert main(["project", "create", str(p1), str(p2), "-o", str(project_path)]) == 0

    status = main(["mosaic", str(project_path), "-o", str(output)])

    assert status == 2
    assert "2" in capsys.readouterr().err
    assert not output.exists()
    assert not (tmp_path / "scene.flow.astromosaic").exists()


def test_mosaic_flow_stops_without_solver(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    p1 = _write_fits(tmp_path / "p1.fits", focal_mm=14.0, pixel_um=4.5)
    project_path = tmp_path / "scene.astromosaic"
    output = tmp_path / "out.tif"
    assert main(["project", "create", str(p1), "-o", str(project_path)]) == 0

    status = main(["mosaic", str(project_path), "-o", str(output)])

    assert status == 2
    assert "No plate-solve setup" in capsys.readouterr().err
    assert not output.exists()
    assert not (tmp_path / "scene.flow.astromosaic").exists()


def test_mosaic_flow_runs_steps_in_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    p1 = _write_fits(tmp_path / "p1.fits", focal_mm=14.0, pixel_um=4.5)
    p2 = _write_fits(tmp_path / "p2.fits", focal_mm=14.0, pixel_um=4.5)
    project_path = tmp_path / "scene.astromosaic"
    output = tmp_path / "out.tif"
    astap = tmp_path / "astap.exe"
    catalog = tmp_path / "catalog"
    astap.write_text("", encoding="utf-8")
    catalog.mkdir()
    assert main(["project", "create", str(p1), str(p2), "-o", str(project_path)]) == 0

    calls: list[str] = []

    def fake_solve(project, indices, options, directory, context, *, job_budget=None):
        calls.append("solve")
        directory.mkdir(parents=True, exist_ok=True)
        for index in indices:
            sidecar = directory / f"panel-{index + 1}.wcs.json"
            sidecar.write_text("{}", encoding="utf-8")
            yield PanelSolveOutcome(index, sidecar=FileReference.capture(sidecar), status="solved")

    def fake_align(project, options, budget, context):
        calls.append("align")
        return SimpleNamespace(solution=None, summary=lambda: "Placed 2 of 2 panel(s).")

    def fake_export(project, destination, context, **kwargs):
        calls.append("export")
        destination.write_bytes(b"tiff")

    monkeypatch.setattr("astromosaic.storage.project.solve_project_panels", fake_solve)
    monkeypatch.setattr("astromosaic.pipeline.alignment.align_project", fake_align)
    monkeypatch.setattr("astromosaic.storage.project.render_project_photo", fake_export)
    capsys.readouterr()

    status = main(
        [
            "mosaic",
            str(project_path),
            "-o",
            str(output),
            "--astap",
            str(astap),
            "--astap-catalog",
            str(catalog),
            "--json",
        ]
    )

    assert status == 0
    assert calls == ["solve", "align", "export"]
    assert output.exists()
    flow_project = tmp_path / "scene.flow.astromosaic"
    assert flow_project.exists()
    payload = json.loads(capsys.readouterr().out)
    assert [step["step"] for step in payload["steps"]] == ["solve", "align", "export"]


def test_mosaic_flow_skips_solve_when_all_have_wcs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    p1 = _write_fits(tmp_path / "p1.fits", wcs=True)
    p2 = _write_fits(tmp_path / "p2.fits", wcs=True)
    project_path = tmp_path / "solved.astromosaic"
    output = tmp_path / "out.tif"
    assert main(["project", "create", str(p1), str(p2), "-o", str(project_path)]) == 0

    calls: list[str] = []

    def fake_solve(*args, **kwargs):
        calls.append("solve")
        return iter(())

    def fake_align(project, options, budget, context):
        calls.append("align")
        return SimpleNamespace(solution=None, summary=lambda: "Placed 2 of 2 panel(s).")

    def fake_export(project, destination, context, **kwargs):
        calls.append("export")
        destination.write_bytes(b"tiff")

    monkeypatch.setattr("astromosaic.storage.project.solve_project_panels", fake_solve)
    monkeypatch.setattr("astromosaic.pipeline.alignment.align_project", fake_align)
    monkeypatch.setattr("astromosaic.storage.project.render_project_photo", fake_export)

    status = main(["mosaic", str(project_path), "-o", str(output)])

    assert status == 0
    assert calls == ["align", "export"]


def test_mosaic_with_panel_paths_unchanged(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    p1 = _write_fits(tmp_path / "p1.fits", wcs=True)
    output = tmp_path / "out.tif"

    missing_grid_status = main(["mosaic", str(p1), "-o", str(output)])
    assert missing_grid_status != 0

    recorded: dict[str, object] = {}

    @dataclass
    class FakeResult:
        width: int
        height: int
        common_pixels: None = None
        photo: None = None
        profile: None = None
        refinement: None = None

    def fake_render(panels, out_path, spec, **kwargs):
        recorded["panels"] = panels
        recorded["center"] = spec.center
        recorded["scale"] = spec.scale_arcsec
        recorded["size"] = spec.size
        return FakeResult(width=spec.size[0], height=spec.size[1])

    monkeypatch.setattr("astromosaic.pipeline.mosaic.render_mosaic", fake_render)

    status = main(
        [
            "mosaic",
            str(p1),
            "-o",
            str(output),
            "--center",
            "180",
            "0",
            "--scale",
            "3.6",
            "--size",
            "32",
            "32",
        ]
    )
    assert status == 0
    assert recorded["center"] == (180.0, 0.0)
    assert recorded["scale"] == 3.6
    assert recorded["size"] == (32, 32)


def test_project_solve_keeps_outcomes_when_budget_stops(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    p1 = _write_fits(tmp_path / "p1.fits", focal_mm=14.0, pixel_um=4.5)
    p2 = _write_fits(tmp_path / "p2.fits", focal_mm=14.0, pixel_um=4.5)
    project_path = tmp_path / "scene.astromosaic"
    solved_path = tmp_path / "solved.astromosaic"
    assert main(["project", "create", str(p1), str(p2), "-o", str(project_path)]) == 0
    capsys.readouterr()

    def fake_solve(project, indices, options, directory, context, *, job_budget=None):
        directory.mkdir(parents=True, exist_ok=True)
        sidecar = directory / "panel-1.wcs.json"
        sidecar.write_text("{}", encoding="utf-8")
        yield PanelSolveOutcome(0, sidecar=FileReference.capture(sidecar), status="solved")
        raise SolveBudgetExceeded("The job solve budget elapsed.")

    monkeypatch.setattr("astromosaic.storage.project.solve_project_panels", fake_solve)

    status = main(["project", "solve", str(project_path), "-o", str(solved_path), "--json"])

    assert status == 1
    assert not solved_path.exists()
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "error"
    assert len(payload["outcomes"]) == 1
    assert payload["outcomes"][0]["panel"] == 1
    assert payload["outcomes"][0]["status"] == "solved"
