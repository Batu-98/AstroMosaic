"""Numerical tests for R9.3 project-level RC Astro enhancement."""

from __future__ import annotations

import copy
import gc
import json
import logging
import shutil
from collections.abc import Callable, Mapping
from dataclasses import replace
from hashlib import sha256
from pathlib import Path

import numpy as np
import pytest
import tifffile
from astropy.io import fits
from numpy.typing import NDArray

from astromosaic.alignment.solution import AlignmentSolution, PanelPlacement
from astromosaic.core import Region
from astromosaic.core.job import DEFAULT_JOB_CONTEXT, JobContext
from astromosaic.core.masks import FOREGROUND, MASK_EDGE, SKY, SourceMask, bounded_grid
from astromosaic.external.rc_astro import RcAstroSetup, RunResult
from astromosaic.io import open_panel
from astromosaic.photometry.photo_settings import PhotoProfile
from astromosaic.pipeline.enhancement import (
    CACHE_ENV,
    BxtSettings,
    EnhancementCache,
    EnhancementSettings,
    EnhancementTools,
    NxtSettings,
    ProductRunner,
    ProjectEnhancement,
)
from astromosaic.pipeline.project_enhancement import (
    EnhancementMissing,
    enhance_project,
    open_raw,
    plan_panel,
    resolve_enhancements,
)
from astromosaic.storage.project import (
    FileReference,
    MosaicProject,
    ProjectPanel,
    _verified_inputs,
    load_project,
    save_project,
)

SETUP = RcAstroSetup(
    executable=Path("rc-astro.exe"),
    schema_version=6,
    cli_version="2.7.0",
    activation_url=None,
    products={},
    devices=(),
    warnings=(),
)
TOOLS = EnhancementTools("2.7.0", (("bxt", 5.0), ("nxt", 3.1)))


def _write_fits(path: Path, data: NDArray[np.float32] | None = None) -> Path:
    pixels = np.zeros((16, 16), dtype=np.float32) if data is None else data
    hdu = fits.PrimaryHDU(pixels)
    hdu.writeto(path)
    return path


def _write_uint16_rgb_tiff(path: Path) -> Path:
    pixels = np.full((16, 16, 3), 1000, dtype=np.uint16)
    tifffile.imwrite(path, pixels, photometric="rgb")
    return path


def _numpy_runner(
    transform: Callable[[str, NDArray[np.float32]], NDArray[np.float32]],
    calls: list[tuple[str, Mapping[str, float | int | bool] | None]] | None = None,
) -> ProductRunner:
    def runner(
        setup: RcAstroSetup,
        product: str,
        input_path: Path,
        output_path: Path,
        *,
        options: Mapping[str, float | int | bool] | None = None,
        device: str | None = None,
        context: JobContext = DEFAULT_JOB_CONTEXT,
    ) -> RunResult:
        del setup, device, context
        if calls is not None:
            calls.append((product, options))
        array = np.asarray(tifffile.imread(input_path), dtype=np.float32)
        result = np.asarray(transform(product, array), dtype=np.float32)
        photometric = "minisblack" if result.ndim == 2 else "rgb"
        tifffile.imwrite(output_path, result, photometric=photometric)
        return RunResult(output_path, (), 0.01)

    return runner


def _make_mask(size: tuple[int, int], foreground_cells: int) -> SourceMask:
    columns, rows = bounded_grid(size, MASK_EDGE)
    labels = bytearray([SKY] * (columns * rows))
    for i in range(foreground_cells):
        labels[i] = FOREGROUND
    return SourceMask(size, bytes(labels))


def test_manifest_without_enhancement_stays_pre_v21(tmp_path: Path) -> None:
    p1 = _write_fits(tmp_path / "p1.fits")
    p2 = _write_fits(tmp_path / "p2.fits")
    project = MosaicProject(
        panels=(
            ProjectPanel(FileReference.capture(p1)),
            ProjectPanel(FileReference.capture(p2)),
        )
    )
    project_path = tmp_path / "plain.astromosaic"
    save_project(project_path, project)

    data = json.loads(project_path.read_text(encoding="utf-8"))
    assert data["version"] < 21
    assert "enhancement" not in data

    loaded = load_project(project_path)
    assert loaded.enhancement == ProjectEnhancement()
    assert all(panel.enhance for panel in loaded.panels)


def test_manifest_v21_enhancement_round_trip(tmp_path: Path) -> None:
    p1 = _write_fits(tmp_path / "p1.fits")
    p2 = _write_fits(tmp_path / "p2.fits")
    settings = EnhancementSettings(
        bxt=BxtSettings(
            correct_only=False,
            sharpen_stars=0.4,
            adjust_star_halos=0.1,
            sharpen_nonstellar=0.25,
            auto_nonstellar_radius=False,
            sky_only=False,
        ),
        nxt=NxtSettings(denoise=0.6, denoise_color=0.35, iterations=3),
    )
    project = MosaicProject(
        panels=(
            ProjectPanel(FileReference.capture(p1), enhance=True),
            ProjectPanel(FileReference.capture(p2), enhance=False),
        ),
        enhancement=ProjectEnhancement(enabled=True, settings=settings, tools=TOOLS),
    )
    project_path = tmp_path / "enhanced.astromosaic"
    save_project(project_path, project)

    data = json.loads(project_path.read_text(encoding="utf-8"))
    assert data["version"] == 21

    loaded = load_project(project_path)
    assert loaded.enhancement == project.enhancement
    assert loaded.panels[0].enhance is True
    assert loaded.panels[1].enhance is False


def test_manifest_refuses_invalid_enhancement_blocks(tmp_path: Path) -> None:
    p1 = _write_fits(tmp_path / "p1.fits")
    project = MosaicProject(
        panels=(ProjectPanel(FileReference.capture(p1)),),
        enhancement=ProjectEnhancement(enabled=True, tools=TOOLS),
    )
    valid_path = tmp_path / "valid.astromosaic"
    save_project(valid_path, project)
    base = json.loads(valid_path.read_text(encoding="utf-8"))

    v20 = copy.deepcopy(base)
    v20["version"] = 20

    bad_denoise = copy.deepcopy(base)
    bad_denoise["enhancement"]["nxt"]["denoise"] = 1.5

    bad_iterations = copy.deepcopy(base)
    bad_iterations["enhancement"]["nxt"]["iterations"] = 0

    bad_excluded = copy.deepcopy(base)
    bad_excluded["enhancement"]["excluded_panels"] = [len(base["panels"])]

    bad_product = copy.deepcopy(base)
    bad_product["enhancement"]["tools"]["ml_versions"] = {"bxt": 5.0, "sxt": 1.0}

    for index, payload in enumerate((v20, bad_denoise, bad_iterations, bad_excluded, bad_product)):
        bad_path = tmp_path / f"bad_{index}.astromosaic"
        bad_path.write_text(json.dumps(payload), encoding="utf-8")
        with pytest.raises(ValueError):
            load_project(bad_path)


def test_alignment_sources_key_compatibility_and_invalidation(tmp_path: Path) -> None:
    p1 = _write_fits(tmp_path / "p1.fits")
    p2 = _write_fits(tmp_path / "p2.fits")
    panels = (
        ProjectPanel(FileReference.capture(p1)),
        ProjectPanel(FileReference.capture(p2)),
    )
    project_off = MosaicProject(panels=panels)

    digest = sha256(b"astromosaic-alignment-sources-v2\n")
    for index, panel in enumerate(panels):
        fp = panel.source.fingerprint
        name = json.dumps(panel.source.path.name)
        digest.update(f"{index}:{name}:{fp.size_bytes}:{fp.modified_ns}\n".encode())
    expected_v2 = digest.hexdigest()

    assert project_off.alignment_sources_key() == expected_v2

    all_excluded = MosaicProject(
        panels=tuple(replace(panel, enhance=False) for panel in panels),
        enhancement=ProjectEnhancement(enabled=True, tools=TOOLS),
    )
    assert all_excluded.alignment_sources_key() == expected_v2

    project_on = MosaicProject(
        panels=panels,
        enhancement=ProjectEnhancement(enabled=True, tools=TOOLS),
    )
    key_on = project_on.alignment_sources_key()
    assert key_on != expected_v2

    project_nxt = MosaicProject(
        panels=panels,
        enhancement=ProjectEnhancement(
            enabled=True,
            settings=EnhancementSettings(nxt=NxtSettings(denoise=0.5)),
            tools=TOOLS,
        ),
    )
    assert project_nxt.alignment_sources_key() != key_on

    project_tools = MosaicProject(
        panels=panels,
        enhancement=ProjectEnhancement(
            enabled=True,
            tools=EnhancementTools("2.7.0", (("bxt", 5.0), ("nxt", 3.2))),
        ),
    )
    assert project_tools.alignment_sources_key() != key_on

    old_alignment = AlignmentSolution(
        sources_key=expected_v2,
        frames=(),
        panels=tuple(PanelPlacement("unplaced") for _ in panels),
        application_version="0.1.0",
    )
    assert replace(project_off, alignment=old_alignment).current_alignment() == old_alignment


def test_plan_panel_rules(tmp_path: Path) -> None:
    fits_path = _write_fits(tmp_path / "sky.fits")
    tiff_path = _write_uint16_rgb_tiff(tmp_path / "srgb.tif")
    fits_ref = FileReference.capture(fits_path)
    tiff_ref = FileReference.capture(tiff_path)

    off_project = MosaicProject(panels=(ProjectPanel(fits_ref),))
    with open_raw(off_project.panels[0], 1024**2) as raw:
        assert plan_panel(off_project, 0, raw) is None

    excluded_project = MosaicProject(
        panels=(ProjectPanel(fits_ref, enhance=False),),
        enhancement=ProjectEnhancement(enabled=True, tools=TOOLS),
    )
    with open_raw(excluded_project.panels[0], 1024**2) as raw:
        assert plan_panel(excluded_project, 0, raw) is None

    ground_project = MosaicProject(
        panels=(ProjectPanel(fits_ref, include_sky=False),),
        enhancement=ProjectEnhancement(enabled=True, tools=TOOLS),
    )
    with open_raw(ground_project.panels[0], 1024**2) as raw:
        ground_plan = plan_panel(ground_project, 0, raw)
    assert ground_plan is not None
    assert ground_plan.settings.bxt is None
    assert ground_plan.settings.nxt is not None

    nonlinear_project = MosaicProject(
        panels=(ProjectPanel(tiff_ref, photo_profile=PhotoProfile("srgb")),),
        enhancement=ProjectEnhancement(enabled=True, tools=TOOLS),
    )
    with open_raw(nonlinear_project.panels[0], 1024**2) as raw:
        nonlinear_plan = plan_panel(nonlinear_project, 0, raw)
    assert nonlinear_plan is not None
    assert nonlinear_plan.linear is False
    assert nonlinear_plan.settings.bxt is None
    assert nonlinear_plan.settings.nxt is not None

    no_tools_project = MosaicProject(
        panels=(ProjectPanel(fits_ref),),
        enhancement=ProjectEnhancement(enabled=True, tools=None),
    )
    with open_raw(no_tools_project.panels[0], 1024**2) as raw:
        no_tools_plan = plan_panel(no_tools_project, 0, raw)
    assert no_tools_plan is not None
    assert no_tools_plan.key is None

    mask1 = _make_mask((16, 16), 1)
    mask2 = _make_mask((16, 16), 2)
    masked1 = MosaicProject(
        panels=(ProjectPanel(fits_ref, source_mask=mask1),),
        enhancement=ProjectEnhancement(enabled=True, tools=TOOLS),
    )
    masked2 = MosaicProject(
        panels=(ProjectPanel(fits_ref, source_mask=mask2),),
        enhancement=ProjectEnhancement(enabled=True, tools=TOOLS),
    )
    with open_raw(masked1.panels[0], 1024**2) as raw1:
        plan1 = plan_panel(masked1, 0, raw1)
    with open_raw(masked2.panels[0], 1024**2) as raw2:
        plan2 = plan_panel(masked2, 0, raw2)
    assert plan1 is not None and plan1.key is not None
    assert plan2 is not None and plan2.key is not None
    assert plan1.key != plan2.key


def test_resolve_enhancements_missing_behavior(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    p1 = _write_fits(tmp_path / "missing_panel.fits")
    project = MosaicProject(
        panels=(ProjectPanel(FileReference.capture(p1)),),
        enhancement=ProjectEnhancement(enabled=True, tools=TOOLS),
    )
    cache = EnhancementCache(tmp_path / "cache")

    with pytest.raises(EnhancementMissing) as exc_info:
        resolve_enhancements(project, [0], DEFAULT_JOB_CONTEXT, required=True, cache=cache)
    assert p1.name in str(exc_info.value)

    with caplog.at_level(logging.WARNING):
        found = resolve_enhancements(project, [0], DEFAULT_JOB_CONTEXT, required=False, cache=cache)
    assert found == {}
    assert p1.name in caplog.text


def test_enhance_project_builds_and_reuses_entries(tmp_path: Path) -> None:
    data = np.linspace(0.0, 0.5, 256, dtype=np.float32).reshape(16, 16)
    p1 = _write_fits(tmp_path / "p1.fits", data)
    p2 = _write_fits(tmp_path / "p2.fits", data)
    project = MosaicProject(
        panels=(
            ProjectPanel(FileReference.capture(p1), enhance=True),
            ProjectPanel(FileReference.capture(p2), enhance=False),
        ),
        enhancement=ProjectEnhancement(enabled=True),
    )
    cache = EnhancementCache(tmp_path / "cache")
    calls: list[tuple[str, Mapping[str, float | int | bool] | None]] = []
    runner = _numpy_runner(lambda _product, arr: arr, calls)

    updated, report1 = enhance_project(
        project, SETUP, DEFAULT_JOB_CONTEXT, cache=cache, tools=TOOLS, runner=runner
    )
    assert report1.built == (0,)
    assert report1.reused == ()
    assert updated.enhancement.tools == TOOLS
    assert len(calls) == 2

    calls.clear()
    updated2, report2 = enhance_project(
        updated, SETUP, DEFAULT_JOB_CONTEXT, cache=cache, tools=TOOLS, runner=runner
    )
    assert report2.built == ()
    assert report2.reused == (0,)
    assert updated2.enhancement.tools == TOOLS
    assert calls == []

    resolved = resolve_enhancements(
        updated, range(len(updated.panels)), DEFAULT_JOB_CONTEXT, required=True, cache=cache
    )
    assert set(resolved) == {0}


def test_enhance_project_progress_is_one_forward_scale(tmp_path: Path) -> None:
    """Nested product progress advances one bar across panels instead of restarting it."""
    data = np.linspace(0.0, 0.5, 256, dtype=np.float32).reshape(16, 16)
    panels = tuple(
        ProjectPanel(FileReference.capture(_write_fits(tmp_path / f"p{i}.fits", data)))
        for i in range(2)
    )
    project = MosaicProject(
        panels=tuple(replace(panel, enhance=True) for panel in panels),
        enhancement=ProjectEnhancement(enabled=True),
    )
    inner = _numpy_runner(lambda _product, arr: arr)

    def runner(
        *args: object, context: JobContext = DEFAULT_JOB_CONTEXT, **kwargs: object
    ) -> RunResult:
        for done in (0, 500, 1000):
            assert context.on_progress is not None
            context.on_progress(done, 1000)
        assert context.on_stage is not None
        context.on_stage("BXT: working")
        return inner(*args, context=context, **kwargs)  # type: ignore[arg-type]

    seen: list[tuple[int, int]] = []
    stages: list[str] = []
    context = JobContext(on_progress=lambda d, t: seen.append((d, t)), on_stage=stages.append)
    enhance_project(
        project,
        SETUP,
        context,
        cache=EnhancementCache(tmp_path / "cache"),
        tools=TOOLS,
        runner=runner,
    )
    assert {total for _, total in seen} == {1000}
    values = [done for done, _ in seen]
    assert values == sorted(values)
    assert values[-1] == 1000
    assert 250 in values and 500 in values  # half of panel 1's first product, end of panel 1
    assert "Panel 2 (p1.fits) · BXT: working" in stages


def test_rendering_reads_enhancement_entry(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv(CACHE_ENV, str(cache_dir))

    data = np.linspace(0.0, 0.5, 256, dtype=np.float32).reshape(16, 16)
    p1 = _write_fits(tmp_path / "p1.fits", data)
    project = MosaicProject(
        panels=(ProjectPanel(FileReference.capture(p1)),),
        enhancement=ProjectEnhancement(
            enabled=True,
            settings=EnhancementSettings(bxt=None, nxt=NxtSettings()),
        ),
    )
    cache = EnhancementCache(cache_dir)
    runner = _numpy_runner(lambda product, arr: arr + 0.25 if product == "nxt" else arr)

    updated, _ = enhance_project(
        project, SETUP, DEFAULT_JOB_CONTEXT, cache=cache, tools=TOOLS, runner=runner
    )
    resolved = resolve_enhancements(updated, [0], DEFAULT_JOB_CONTEXT, required=True, cache=cache)
    raster = resolved[0]

    region = Region(0, 0, 16, 16)
    with open_panel(p1) as plain_source:
        plain_tile = plain_source.read_tile(region)
    with open_panel(p1, enhancement=raster.wrap) as enhanced_source:
        enhanced_tile = enhanced_source.read_tile(region)
    assert not np.allclose(enhanced_tile.pixels, plain_tile.pixels)

    inputs = _verified_inputs(updated, DEFAULT_JOB_CONTEXT, require_enhancement=True)
    assert "enhanced" in inputs
    assert list(inputs["enhanced"]) == [0]

    del inputs, resolved, raster, enhanced_source, enhanced_tile
    gc.collect()
    shutil.rmtree(cache_dir)

    with pytest.raises(EnhancementMissing):
        _verified_inputs(updated, DEFAULT_JOB_CONTEXT, require_enhancement=True)
