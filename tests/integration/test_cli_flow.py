"""Integration tests for R6a CLI flow: create without grid, set-optics and mosaic <project>."""

from __future__ import annotations

import inspect
import json
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from astropy.io import fits

from astromosaic.alignment.ground_solution import GroundPlacement, GroundSolution
from astromosaic.alignment.solution import AlignmentSolution, PanelPlacement
from astromosaic.astrometry.hints import PanelOptics
from astromosaic.astrometry.solve import SolveOptions
from astromosaic.astrometry.solve_budget import SolveBudget, SolveBudgetExceeded
from astromosaic.astrometry.star_catalog import CATALOG_ENV
from astromosaic.cli import main
from astromosaic.core import Tile
from astromosaic.core.job import JobContext
from astromosaic.core.masks import FOREGROUND, SKY, SourceMask
from astromosaic.photometry.photo import PhotoTone
from astromosaic.photometry.star_color import StarColor
from astromosaic.pipeline.alignment import AlignOptions
from astromosaic.pipeline.enhancement import CACHE_ENV, ProjectEnhancement
from astromosaic.pipeline.mosaic import RenderSpec
from astromosaic.pipeline.sky_ground import needs_estimate
from astromosaic.pipeline.sky_ground_mask import MaskEstimate
from astromosaic.storage.project import (
    FileReference,
    Layer,
    MosaicProject,
    PanelSolveOutcome,
    ProjectPanel,
    load_project,
    save_project,
)


def _checked_stub(monkeypatch: pytest.MonkeyPatch, target: str, stub: Callable[..., Any]) -> None:
    module_name, _, attr = target.rpartition(".")
    real = getattr(import_module(module_name), attr)
    signature = inspect.signature(real)

    def wrapper(*args: Any, **kwargs: Any) -> Any:
        signature.bind(*args, **kwargs)
        result = stub(*args, **kwargs)
        if result is None and attr.startswith("render_project_"):
            return SimpleNamespace(star_color=None)  # the part of its result the flow reads
        return result

    monkeypatch.setattr(target, wrapper)


def _dummy_alignment(project: MosaicProject) -> AlignmentSolution:
    return AlignmentSolution(
        sources_key=project.alignment_sources_key(),
        frames=(),
        panels=tuple(PanelPlacement("unplaced") for _ in project.panels),
        application_version="0.1.0",
    )


def _dummy_ground_solution(project: MosaicProject, *, placed: bool) -> GroundSolution:
    if placed:
        panels = (
            GroundPlacement("placed", group=0, rotation_vector=(0.0, 0.0, 0.0), matches=5),
            *(GroundPlacement("unplaced", reason="sky panel") for _ in project.panels[1:]),
        )
    else:
        panels = tuple(GroundPlacement("unplaced", reason="no link") for _ in project.panels)
    return GroundSolution(
        sources_key=project.ground_sources_key(),
        panels=panels,
        links=(),
        held_out_p95_px=None,
        application_version="0.1.0",
    )


def _write_fits(
    path: Path,
    *,
    camera: str | None = None,
    focal_mm: float | None = None,
    pixel_um: float | None = None,
    wcs: bool = False,
    shape: tuple[int, int] = (16, 16),
) -> Path:
    hdu = fits.PrimaryHDU(np.zeros(shape, dtype=np.float32))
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


def test_mosaic_flow_reaches_align_with_bundled_catalog(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    catalog = tmp_path / "catalog"
    catalog.mkdir()
    (catalog / "manifest.json").write_text("{}", encoding="utf-8")
    monkeypatch.setenv(CATALOG_ENV, str(catalog))

    # Pattern anchors work on frames that Align places, so the project has two sky panels.
    p1 = _write_fits(tmp_path / "p1.fits", focal_mm=14.0, pixel_um=4.5, shape=(600, 400))
    p2 = _write_fits(tmp_path / "p2.fits", focal_mm=14.0, pixel_um=4.5, shape=(600, 400))
    project_path = tmp_path / "scene.astromosaic"
    output = tmp_path / "out.tif"
    assert main(["project", "create", str(p1), str(p2), "-o", str(project_path)]) == 0

    calls: list[str] = []

    def fake_align(
        project: MosaicProject,
        options: AlignOptions,
        budget: int,
        context: JobContext,
    ) -> SimpleNamespace:
        calls.append("align")
        return SimpleNamespace(solution=None, summary=lambda: "Placed 2 of 2 panel(s).")

    def fake_export(
        project: MosaicProject,
        destination: Path,
        context: JobContext,
        **kwargs: object,
    ) -> None:
        calls.append("export")
        destination.write_bytes(b"tiff")

    _checked_stub(monkeypatch, "astromosaic.pipeline.alignment.align_project", fake_align)
    _checked_stub(monkeypatch, "astromosaic.storage.project.render_project_photo", fake_export)
    capsys.readouterr()

    status = main(["mosaic", str(project_path), "-o", str(output)])

    assert status == 0
    assert calls == ["align", "export"]
    assert "No plate-solve setup" not in capsys.readouterr().err


def test_align_passes_star_catalog_and_no_pattern_anchors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    p1 = _write_fits(tmp_path / "p1.fits")
    p2 = _write_fits(tmp_path / "p2.fits")
    project_path = tmp_path / "scene.astromosaic"
    catalog = tmp_path / "custom-catalog"
    assert main(["project", "create", str(p1), str(p2), "-o", str(project_path)]) == 0

    seen: list[AlignOptions] = []

    def fake_align(
        project: MosaicProject,
        options: AlignOptions,
        budget: int,
        context: JobContext,
        *,
        links_only: bool = False,
    ) -> SimpleNamespace:
        seen.append(options)
        return SimpleNamespace(solution=None, report={})

    _checked_stub(monkeypatch, "astromosaic.pipeline.alignment.align_project", fake_align)

    status = main(
        [
            "align",
            str(project_path),
            "--star-catalog",
            str(catalog),
            "--no-pattern-anchors",
        ]
    )

    assert status == 0
    assert len(seen) == 1
    assert seen[0].star_catalog == catalog
    assert seen[0].pattern_anchors is False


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

    def fake_solve(
        project: MosaicProject,
        indices: Sequence[int],
        options: SolveOptions,
        directory: Path,
        context: JobContext,
        *,
        job_budget: SolveBudget | None = None,
    ) -> Iterator[PanelSolveOutcome]:
        calls.append("solve")
        directory.mkdir(parents=True, exist_ok=True)
        for index in indices:
            sidecar = directory / f"panel-{index + 1}.wcs.json"
            sidecar.write_text("{}", encoding="utf-8")
            yield PanelSolveOutcome(index, sidecar=FileReference.capture(sidecar), status="solved")

    def fake_align(
        project: MosaicProject,
        options: AlignOptions,
        budget: int,
        context: JobContext,
    ) -> SimpleNamespace:
        calls.append("align")
        return SimpleNamespace(solution=None, summary=lambda: "Placed 2 of 2 panel(s).")

    def fake_export(
        project: MosaicProject,
        destination: Path,
        context: JobContext,
        **kwargs: object,
    ) -> None:
        calls.append("export")
        destination.write_bytes(b"tiff")

    _checked_stub(monkeypatch, "astromosaic.storage.project.solve_project_panels", fake_solve)
    _checked_stub(monkeypatch, "astromosaic.pipeline.alignment.align_project", fake_align)
    _checked_stub(monkeypatch, "astromosaic.storage.project.render_project_photo", fake_export)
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

    def fake_solve(*args: object, **kwargs: object) -> Iterator[PanelSolveOutcome]:
        calls.append("solve")
        return iter(())

    def fake_align(
        project: MosaicProject,
        options: AlignOptions,
        budget: int,
        context: JobContext,
    ) -> SimpleNamespace:
        calls.append("align")
        return SimpleNamespace(solution=None, summary=lambda: "Placed 2 of 2 panel(s).")

    def fake_export(
        project: MosaicProject,
        destination: Path,
        context: JobContext,
        **kwargs: object,
    ) -> None:
        calls.append("export")
        destination.write_bytes(b"tiff")

    _checked_stub(monkeypatch, "astromosaic.storage.project.solve_project_panels", fake_solve)
    _checked_stub(monkeypatch, "astromosaic.pipeline.alignment.align_project", fake_align)
    _checked_stub(monkeypatch, "astromosaic.storage.project.render_project_photo", fake_export)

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

    def fake_render(
        panels: Sequence[Path],
        out_path: Path,
        spec: RenderSpec,
        **kwargs: object,
    ) -> FakeResult:
        recorded["panels"] = panels
        recorded["center"] = spec.center
        recorded["scale"] = spec.scale_arcsec
        recorded["size"] = spec.size
        return FakeResult(width=spec.size[0], height=spec.size[1])

    _checked_stub(monkeypatch, "astromosaic.pipeline.mosaic.render_mosaic", fake_render)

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

    def fake_solve(
        project: MosaicProject,
        indices: Sequence[int],
        options: SolveOptions,
        directory: Path,
        context: JobContext,
        *,
        job_budget: SolveBudget | None = None,
    ) -> Iterator[PanelSolveOutcome]:
        directory.mkdir(parents=True, exist_ok=True)
        sidecar = directory / "panel-1.wcs.json"
        sidecar.write_text("{}", encoding="utf-8")
        yield PanelSolveOutcome(0, sidecar=FileReference.capture(sidecar), status="solved")
        raise SolveBudgetExceeded("The job solve budget elapsed.")

    _checked_stub(monkeypatch, "astromosaic.storage.project.solve_project_panels", fake_solve)

    status = main(["project", "solve", str(project_path), "-o", str(solved_path), "--json"])

    assert status == 1
    assert not solved_path.exists()
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "error"
    assert len(payload["outcomes"]) == 1
    assert payload["outcomes"][0]["panel"] == 1
    assert payload["outcomes"][0]["status"] == "solved"


def test_create_sky_ground_mode_leaves_roles_automatic(tmp_path: Path) -> None:
    p1 = _write_fits(tmp_path / "p1.fits", wcs=True)
    p2 = _write_fits(tmp_path / "p2.fits", wcs=True)
    project_path = tmp_path / "sg.astromosaic"

    status = main(
        ["project", "create", "--mode", "sky-ground", str(p1), str(p2), "-o", str(project_path)]
    )

    assert status == 0
    project = load_project(project_path)
    assert project.workflow == "sky-ground"
    for panel in project.panels:
        assert panel.foreground_override is None
        assert panel.role_manual is False
        assert needs_estimate(panel) is True


@pytest.mark.parametrize(
    ("ground_error", "expected_message"),
    [
        (
            "No panel has a ground label in its mask; mask the ground first.",
            "Ground not placed: No panel has a ground label in its mask; mask the ground first.; "
            "exported the sky layer.",
        ),
        (
            None,
            "Ground not placed: no ground panel was placed; exported the sky layer.",
        ),
    ],
)
def test_flow_exports_sky_when_no_ground_placed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    ground_error: str | None,
    expected_message: str,
) -> None:
    p1 = _write_fits(tmp_path / "p1.fits", wcs=True)
    p2 = _write_fits(tmp_path / "p2.fits", wcs=True)
    project_path = tmp_path / "sg.astromosaic"
    output = tmp_path / "out.tif"
    assert (
        main(
            [
                "project",
                "create",
                "--mode",
                "sky-ground",
                str(p1),
                str(p2),
                "-o",
                str(project_path),
            ]
        )
        == 0
    )
    capsys.readouterr()

    calls: list[str] = []

    def fake_masks(
        project: MosaicProject,
        indices: Iterable[int],
        context: JobContext,
        on_thumbnail: Callable[[int, Tile], None] | None = None,
    ) -> tuple[dict[int, MaskEstimate], tuple[str, ...]]:
        calls.append("masks")
        return {i: MaskEstimate("sky-only", None, "auto", 0.0) for i in indices}, ()

    def fake_align(
        project: MosaicProject,
        options: AlignOptions,
        budget: int,
        context: JobContext,
        *,
        links_only: bool = False,
    ) -> SimpleNamespace:
        calls.append("align")
        return SimpleNamespace(
            solution=_dummy_alignment(project),
            summary=lambda: "Placed 2 of 2 panel(s).",
        )

    def fake_ground(
        project: MosaicProject,
        budget: int,
        context: JobContext,
    ) -> SimpleNamespace:
        calls.append("ground")
        if ground_error is not None:
            raise ValueError(ground_error)
        return SimpleNamespace(solution=_dummy_ground_solution(project, placed=False), report={})

    def fake_export_sky(
        project: MosaicProject,
        destination: Path,
        context: JobContext,
        *,
        tone: PhotoTone | None,
        band: str | None = None,
        grid: RenderSpec | None = None,
    ) -> None:
        calls.append("export-sky")
        assert tone == PhotoTone(None, neutral_shadows=True)
        destination.write_bytes(b"tiff")

    def fake_export_comp(
        project: MosaicProject,
        destination: Path,
        context: JobContext,
        *,
        tone: PhotoTone | None,
        layer: Layer = "composition",
        alpha_destination: Path | None = None,
    ) -> None:
        raise AssertionError("Composition export should not run when no ground is placed.")

    _checked_stub(monkeypatch, "astromosaic.pipeline.sky_ground.estimate_panel_masks", fake_masks)
    _checked_stub(monkeypatch, "astromosaic.pipeline.alignment.align_project", fake_align)
    _checked_stub(monkeypatch, "astromosaic.pipeline.ground_align.align_ground", fake_ground)
    _checked_stub(monkeypatch, "astromosaic.storage.project.render_project_photo", fake_export_sky)
    _checked_stub(
        monkeypatch,
        "astromosaic.storage.project.render_project_composition_photo",
        fake_export_comp,
    )

    status = main(["mosaic", str(project_path), "-o", str(output), "--json"])

    assert status == 0
    assert calls == ["masks", "align", "ground", "export-sky"]
    assert output.exists()
    payload = json.loads(capsys.readouterr().out)
    messages = [str(step.get("message", "")) for step in payload["steps"]]
    assert any(expected_message in msg for msg in messages)
    export_steps = [step for step in payload["steps"] if step["step"] == "export"]
    assert export_steps[0]["layer"] == "sky"


def test_flow_exports_composition_with_placed_ground(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    p1 = _write_fits(tmp_path / "p1.fits", wcs=True)
    p2 = _write_fits(tmp_path / "p2.fits", wcs=True)
    project_path = tmp_path / "sg.astromosaic"
    output = tmp_path / "out.tif"
    assert (
        main(
            [
                "project",
                "create",
                "--mode",
                "sky-ground",
                str(p1),
                str(p2),
                "-o",
                str(project_path),
            ]
        )
        == 0
    )
    capsys.readouterr()

    calls: list[str] = []
    mask = SourceMask((16, 16), bytes([SKY] * 128 + [FOREGROUND] * 128))

    def fake_masks(
        project: MosaicProject,
        indices: Iterable[int],
        context: JobContext,
        on_thumbnail: Callable[[int, Tile], None] | None = None,
    ) -> tuple[dict[int, MaskEstimate], tuple[str, ...]]:
        calls.append("masks")
        return {
            0: MaskEstimate("mixed", mask, "auto", 0.0),
            1: MaskEstimate("sky-only", None, "auto", 0.0),
        }, ()

    def fake_align(
        project: MosaicProject,
        options: AlignOptions,
        budget: int,
        context: JobContext,
        *,
        links_only: bool = False,
    ) -> SimpleNamespace:
        calls.append("align")
        return SimpleNamespace(
            solution=_dummy_alignment(project),
            summary=lambda: "Placed 2 of 2 panel(s).",
        )

    def fake_ground(
        project: MosaicProject,
        budget: int,
        context: JobContext,
    ) -> SimpleNamespace:
        calls.append("ground")
        return SimpleNamespace(solution=_dummy_ground_solution(project, placed=True), report={})

    def fake_export_sky(
        project: MosaicProject,
        destination: Path,
        context: JobContext,
        *,
        tone: PhotoTone | None,
        band: str | None = None,
        grid: RenderSpec | None = None,
    ) -> None:
        raise AssertionError("Sky export should not run when ground is placed.")

    def fake_export_comp(
        project: MosaicProject,
        destination: Path,
        context: JobContext,
        *,
        tone: PhotoTone | None,
        layer: Layer = "composition",
        alpha_destination: Path | None = None,
    ) -> None:
        calls.append("export-composition")
        assert tone == PhotoTone(None, neutral_shadows=True)
        assert layer == "composition"
        destination.write_bytes(b"tiff")

    _checked_stub(monkeypatch, "astromosaic.pipeline.sky_ground.estimate_panel_masks", fake_masks)
    _checked_stub(monkeypatch, "astromosaic.pipeline.alignment.align_project", fake_align)
    _checked_stub(monkeypatch, "astromosaic.pipeline.ground_align.align_ground", fake_ground)
    _checked_stub(monkeypatch, "astromosaic.storage.project.render_project_photo", fake_export_sky)
    _checked_stub(
        monkeypatch,
        "astromosaic.storage.project.render_project_composition_photo",
        fake_export_comp,
    )

    status = main(["mosaic", str(project_path), "-o", str(output), "--json"])

    assert status == 0
    assert calls == ["masks", "align", "ground", "export-composition"]
    assert output.exists()
    payload = json.loads(capsys.readouterr().out)
    export_steps = [step for step in payload["steps"] if step["step"] == "export"]
    assert export_steps[0]["layer"] == "composition"


def test_mosaic_tone_preview_passes_midtones(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    p1 = _write_fits(tmp_path / "p1.fits", wcs=True)
    p2 = _write_fits(tmp_path / "p2.fits", wcs=True)
    project_path = tmp_path / "scene.astromosaic"
    output = tmp_path / "out.tif"
    assert main(["project", "create", str(p1), str(p2), "-o", str(project_path)]) == 0

    received_tones: list[PhotoTone | None] = []

    def fake_align(
        project: MosaicProject,
        options: AlignOptions,
        budget: int,
        context: JobContext,
        *,
        links_only: bool = False,
    ) -> SimpleNamespace:
        return SimpleNamespace(solution=None, summary=lambda: "Placed 2 of 2 panel(s).")

    def fake_export(
        project: MosaicProject,
        destination: Path,
        context: JobContext,
        *,
        tone: PhotoTone | None,
        band: str | None = None,
        grid: RenderSpec | None = None,
    ) -> SimpleNamespace:
        received_tones.append(tone)
        destination.write_bytes(b"tiff")
        return SimpleNamespace(star_color=StarColor(reason="Star catalog not found"))

    _checked_stub(monkeypatch, "astromosaic.pipeline.alignment.align_project", fake_align)
    _checked_stub(monkeypatch, "astromosaic.storage.project.render_project_photo", fake_export)

    status = main(
        ["mosaic", str(project_path), "-o", str(output), "--tone", "preview", "--midtones", "40"]
    )

    assert status == 0
    assert received_tones == [PhotoTone(0.4, neutral_shadows=True)]
    assert "Auto color not applied: Star catalog not found." in capsys.readouterr().out


def test_mosaic_flow_keeps_fixed_grid(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    p1 = _write_fits(tmp_path / "p1.fits", wcs=True)
    p2 = _write_fits(tmp_path / "p2.fits", wcs=True)
    project_path = tmp_path / "fixed.astromosaic"
    output = tmp_path / "out.tif"
    assert (
        main(
            [
                "project",
                "create",
                str(p1),
                str(p2),
                "-o",
                str(project_path),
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
        == 0
    )

    exported_projects: list[MosaicProject] = []

    def fake_align(
        project: MosaicProject,
        options: AlignOptions,
        budget: int,
        context: JobContext,
        *,
        links_only: bool = False,
    ) -> SimpleNamespace:
        return SimpleNamespace(solution=None, summary=lambda: "Placed 2 of 2 panel(s).")

    def fake_export(
        project: MosaicProject,
        destination: Path,
        context: JobContext,
        *,
        tone: PhotoTone | None,
        band: str | None = None,
        grid: RenderSpec | None = None,
    ) -> None:
        exported_projects.append(project)
        destination.write_bytes(b"tiff")

    _checked_stub(monkeypatch, "astromosaic.pipeline.alignment.align_project", fake_align)
    _checked_stub(monkeypatch, "astromosaic.storage.project.render_project_photo", fake_export)

    status = main(["mosaic", str(project_path), "-o", str(output)])

    assert status == 0
    assert len(exported_projects) == 1
    assert exported_projects[0].auto_frame_preview is False
    assert exported_projects[0].render.center == (180.0, 0.0)
    assert exported_projects[0].render.scale_arcsec == 3.6
    assert exported_projects[0].render.size == (32, 32)


def test_flow_detects_sky_ground_mode_from_mask_estimates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    p1 = _write_fits(tmp_path / "p1.fits", wcs=True)
    p2 = _write_fits(tmp_path / "p2.fits", wcs=True)
    project_path = tmp_path / "auto.astromosaic"
    output = tmp_path / "out.tif"
    save_project(
        project_path,
        MosaicProject(
            (ProjectPanel(FileReference.capture(p1)), ProjectPanel(FileReference.capture(p2))),
            auto_frame_preview=True,
        ),
    )
    assert load_project(project_path).workflow == "simple"

    calls: list[str] = []
    mask = SourceMask((16, 16), bytes([SKY] * 128 + [FOREGROUND] * 128))

    def fake_masks(
        project: MosaicProject,
        indices: Iterable[int],
        context: JobContext,
        on_thumbnail: Callable[[int, Tile], None] | None = None,
    ) -> tuple[dict[int, MaskEstimate], tuple[str, ...]]:
        calls.append("masks")
        return {
            0: MaskEstimate("mixed", mask, "auto", 0.0),
            1: MaskEstimate("sky-only", None, "auto", 0.0),
        }, ()

    def fake_align(
        project: MosaicProject,
        options: AlignOptions,
        budget: int,
        context: JobContext,
        *,
        links_only: bool = False,
    ) -> SimpleNamespace:
        calls.append("align")
        return SimpleNamespace(
            solution=_dummy_alignment(project),
            summary=lambda: "Placed 2 of 2 panel(s).",
        )

    def fake_ground(
        project: MosaicProject,
        budget: int,
        context: JobContext,
    ) -> SimpleNamespace:
        calls.append("ground")
        return SimpleNamespace(solution=_dummy_ground_solution(project, placed=True), report={})

    def fake_export_comp(
        project: MosaicProject,
        destination: Path,
        context: JobContext,
        *,
        tone: PhotoTone | None,
        layer: Layer = "composition",
        alpha_destination: Path | None = None,
    ) -> None:
        calls.append("export-composition")
        assert layer == "composition"
        destination.write_bytes(b"tiff")

    _checked_stub(monkeypatch, "astromosaic.pipeline.sky_ground.estimate_panel_masks", fake_masks)
    _checked_stub(monkeypatch, "astromosaic.pipeline.alignment.align_project", fake_align)
    _checked_stub(monkeypatch, "astromosaic.pipeline.ground_align.align_ground", fake_ground)
    _checked_stub(
        monkeypatch,
        "astromosaic.storage.project.render_project_composition_photo",
        fake_export_comp,
    )

    status = main(["mosaic", str(project_path), "-o", str(output), "--json"])

    assert status == 0
    assert calls == ["masks", "align", "ground", "export-composition"]
    payload = json.loads(capsys.readouterr().out)
    assert [step["step"] for step in payload["steps"]] == ["mode", "align", "export"]
    assert payload["steps"][0]["workflow"] == "sky-ground"
    flow_project = load_project(tmp_path / "auto.flow.astromosaic")
    assert flow_project.workflow == "sky-ground"


def test_mosaic_flow_builds_enhancement_first(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv(CACHE_ENV, str(tmp_path / "cache"))
    fake_cli = Path(__file__).resolve().parents[1] / "fixtures" / "fake_rc_astro.py"
    p1 = _write_fits(tmp_path / "p1.fits", wcs=True)
    p2 = _write_fits(tmp_path / "p2.fits", wcs=True)
    project_path = tmp_path / "enhanced.astromosaic"
    save_project(
        project_path,
        MosaicProject(
            (
                ProjectPanel(FileReference.capture(p1)).with_role("sky"),
                ProjectPanel(FileReference.capture(p2)).with_role("sky"),
            ),
            auto_frame_preview=True,
            enhancement=ProjectEnhancement(enabled=True),
        ),
    )

    calls: list[str] = []

    def fake_align(
        project: MosaicProject,
        options: AlignOptions,
        budget: int,
        context: JobContext,
        *,
        links_only: bool = False,
    ) -> SimpleNamespace:
        assert project.enhancement.tools is not None
        calls.append("align")
        return SimpleNamespace(
            solution=_dummy_alignment(project),
            summary=lambda: "Placed 2 of 2 panel(s).",
        )

    def fake_export_sky(
        project: MosaicProject,
        destination: Path,
        context: JobContext,
        *,
        tone: PhotoTone | None,
        band: str | None = None,
        grid: RenderSpec | None = None,
    ) -> None:
        calls.append("export-sky")
        destination.write_bytes(b"tiff")

    _checked_stub(monkeypatch, "astromosaic.pipeline.alignment.align_project", fake_align)
    _checked_stub(monkeypatch, "astromosaic.storage.project.render_project_photo", fake_export_sky)

    output = tmp_path / "out.tif"
    status = main(
        ["mosaic", str(project_path), "-o", str(output), "--rc-astro", str(fake_cli), "--json"]
    )

    assert status == 0
    assert output.exists()
    assert calls == ["align", "export-sky"]
    payload = json.loads(capsys.readouterr().out)
    assert payload["enhancement"]["enabled"] is True
    enhance_steps = [step for step in payload["steps"] if step["step"] == "enhance"]
    assert len(enhance_steps) == 1
    assert enhance_steps[0]["built"] == [1, 2]


def test_flow_refuses_an_unsupported_suffix_before_any_step(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    panel = _write_fits(tmp_path / "p1.fits")
    project_path = tmp_path / "p.astromosaic"
    assert main(["project", "create", str(panel), "-o", str(project_path)]) == 0

    assert main(["mosaic", str(project_path), "-o", str(tmp_path / "out.xisf")]) != 0

    assert "Photo mosaic output requires" in capsys.readouterr().err
    assert not (tmp_path / "p.flow.astromosaic").exists()
