"""Check camera RAW panels in rendering, photometry, caching and enhancement."""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Literal

import numpy as np
import pytest
import tifffile
from astropy.io import fits
from composition_scene import scene_project
from numpy.typing import NDArray
from raw_dng import write_dng

from astromosaic.alignment.graph import build_panel_graph
from astromosaic.astrometry.solve import SolverAttempt, SolveResult, write_solution
from astromosaic.core import PanelDescriptor, Region, SourceFingerprint
from astromosaic.core.job import DEFAULT_JOB_CONTEXT, JobContext
from astromosaic.core.masks import FOREGROUND, MASK_EDGE, SKY, SourceMask, bounded_grid
from astromosaic.core.raw import RawWhiteBalance
from astromosaic.io import PanelSource, develop_raw_panels, open_panel, select_content
from astromosaic.io import raw as raw_io
from astromosaic.io.decode_cache import CACHE_ENV, LIMIT_ENV, cache_key
from astromosaic.photometry.photo_settings import PhotoProfile, PhotoSettings
from astromosaic.pipeline import ground_tone, photo_fit
from astromosaic.pipeline.enhancement import (
    EnhancedPanelSource,
    EnhancedRaster,
    EnhancementRecord,
    EnhancementSettings,
    entry_key,
)
from astromosaic.pipeline.horizon_gap import GapFilledSource
from astromosaic.pipeline.mosaic import RenderSpec, _decode_settings, preview_mosaic
from astromosaic.pipeline.photo_color import (
    PhotoColor,
    PhotoTileSource,
    resolve_photo_profile,
)
from astromosaic.pipeline.photo_preparation import PhotoInputs
from astromosaic.pipeline.project_enhancement import open_raw
from astromosaic.storage.project import (
    FileReference,
    MosaicProject,
    ProjectPanel,
    inspect_project_panel,
    preview_project,
    preview_project_layer,
    render_project,
    render_project_photo,
)

WIDTH, HEIGHT = 384, 256
WHOLE = Region(0, 0, WIDTH, HEIGHT)
BUDGET = 64 * 1024**2
JOB = DEFAULT_JOB_CONTEXT
GRID = RenderSpec((120.0, -25.0), (WIDTH, HEIGHT), 4.0)
LINEAR = PhotoSettings(profile=PhotoProfile("linear-srgb"))
RAW_COLOR = PhotoColor("linear-srgb", "camera-raw")
WARM = RawWhiteBalance((2.0, 1.0, 1.43), "NIKON D5300", "a.dng")


@pytest.fixture(autouse=True)
def cache_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "cache"
    monkeypatch.setenv(CACHE_ENV, str(root))
    raw_io._read_info.cache_clear()
    return root


@pytest.fixture
def developed(monkeypatch: pytest.MonkeyPatch) -> Callable[[], int]:
    calls: list[Path] = []
    original = raw_io.develop

    def count(path: Path):  # type: ignore[no-untyped-def]
        calls.append(path)
        return original(path)

    monkeypatch.setattr(raw_io, "develop", count)
    return lambda: len(calls)


def _scene() -> NDArray[np.uint16]:
    """A smooth scene with stars, everywhere above black and below saturation."""
    y, x = np.mgrid[0:HEIGHT, 0:WIDTH].astype(np.float64)
    values = 1200 + 1.0 * x + 0.8 * y
    rng = np.random.default_rng(4)
    for _ in range(40):
        cy, cx = rng.uniform(12, HEIGHT - 12), rng.uniform(12, WIDTH - 12)
        values += rng.uniform(400, 1500) * np.exp(-((y - cy) ** 2 + (x - cx) ** 2) / 8)
    return np.asarray(np.rint(values + rng.normal(0, 8, values.shape)), dtype=np.uint16)


def _raw(path: Path, mosaic: NDArray[np.uint16] | None = None, model: str = "NIKON D5300") -> Path:
    write_dng(path, _scene() if mosaic is None else mosaic, model=model)
    return path


def _linear_tiff(path: Path, raw: Path) -> Path:
    with open_panel(raw) as source:
        pixels = source.read_tile(WHOLE).pixels
    assert pixels.min() > 0 and pixels.max() < 65535
    header = GRID.output_wcs().to_header()
    tifffile.imwrite(
        path,
        np.rint(pixels).astype(np.uint16),
        photometric="rgb",
        metadata=None,
        description="AstroMosaic TIFF 1\n" + header.tostring(sep="\n"),
    )
    return path


def _project(path: Path, tmp_path: Path, settings: PhotoSettings | None = None) -> MosaicProject:
    """One panel; a RAW file has no WCS, so it gets a sidecar with the grid's own WCS."""
    panel = ProjectPanel(FileReference.capture(path))
    if path.suffix == ".dng":
        sidecar = tmp_path / f"{path.stem}.wcs"
        with open_panel(path) as source:
            solution = SolveResult(
                GRID.output_geometry(), "gaia-dr3", (SolverAttempt("gaia-dr3", "solved", "test"),)
            )
            write_solution(sidecar, source, solution)
        panel = replace(panel, wcs_sidecar=FileReference.capture(sidecar))
    project = MosaicProject((panel,), GRID, assume_surface_brightness=True)
    return project if settings is None else replace(project, photo_settings=settings)


@pytest.mark.parametrize(
    "profile",
    [PhotoProfile(), PhotoProfile("srgb"), PhotoProfile("icc", Path("missing.icc"), "0" * 64)],
)
def test_raw_resolves_to_camera_raw_for_every_assignment(
    tmp_path: Path, profile: PhotoProfile
) -> None:
    with open_panel(_raw(tmp_path / "a.dng")) as source:
        assert resolve_photo_profile(source, None, profile) == RAW_COLOR
        assert resolve_photo_profile(source, profile, PhotoProfile()) == RAW_COLOR


def test_raw_and_linear_tiff_render_alike(tmp_path: Path) -> None:
    raw = _raw(tmp_path / "a.dng")
    own = _project(raw, tmp_path)
    reference = _project(_linear_tiff(tmp_path / "a.tif", raw), tmp_path, LINEAR)
    # Automatic settings: the RAW file alone is enough for a photo preview.
    first = preview_project(own, JOB, allow_visual=True)
    second = preview_project(reference, JOB, allow_visual=True)
    assert first.photo is not None and first.photo.panels[0].color_origin == "camera-raw"
    np.testing.assert_array_equal(first.tile.valid, second.tile.valid)
    np.testing.assert_allclose(first.tile.pixels, second.tile.pixels, atol=1 / 65535, rtol=0)
    for project, name in ((own, "raw.tif"), (reference, "tiff.tif")):
        render_project_photo(project, tmp_path / name, JOB, tone=None)
    results = [tifffile.imread(tmp_path / name).astype(int) for name in ("raw.tif", "tiff.tif")]
    assert results[0].std() > 0
    assert np.abs(results[0] - results[1]).max() <= 2  # sRGB is steeper than linear near black


def test_scientific_render_accepts_raw(tmp_path: Path) -> None:
    raw = _raw(tmp_path / "a.dng")
    render_project(_project(raw, tmp_path), tmp_path / "science.tif", JOB)
    with open_panel(raw) as source, open_panel(tmp_path / "science.tif") as result:
        middle = Region(50, 50, 200, 150)
        np.testing.assert_allclose(
            result.read_tile(middle).pixels, source.read_tile(middle).pixels, rtol=1e-3
        )


def _mask(ridge: int = 200) -> SourceMask:
    columns, rows = bounded_grid((WIDTH, HEIGHT), MASK_EDGE)
    labels = np.full((rows, columns), FOREGROUND, dtype=np.uint8)
    labels[: ridge * rows // HEIGHT] = SKY
    return SourceMask((WIDTH, HEIGHT), labels.tobytes())


def test_photometry_excludes_clipped_stars(tmp_path: Path) -> None:
    mosaic = _scene()
    mosaic[98:104, 148:154] = 16383
    with open_panel(_raw(tmp_path / "a.dng", mosaic)) as raw:
        views: list[PanelSource] = [
            raw,
            select_content(raw, _mask(), SKY, BUDGET),
            GapFilledSource(raw, _mask(), None, 0, BUDGET),
        ]
        for view in views:
            tile = PhotoTileSource(view, RAW_COLOR, BUDGET).read_photometry_tile(WHOLE)
            assert not tile.valid[95:107, 145:157].any()
            assert tile.valid[60:80, 100:200].all()
            assert PhotoTileSource(view, RAW_COLOR, BUDGET).read_tile(WHOLE).valid[100, 150]


def test_white_balance_rebuilds_levels_not_the_development(
    tmp_path: Path, cache_root: Path, developed: Callable[[], int]
) -> None:
    raw = _raw(tmp_path / "a.dng")
    project = _project(raw, tmp_path)
    sidecar = project.panels[0].wcs_sidecar
    assert sidecar is not None

    def preview(balance: RawWhiteBalance | None) -> NDArray[np.float32]:
        return preview_mosaic(
            [raw],
            GRID,
            context=JOB,
            assume_surface_brightness=True,
            allow_visual=True,
            wcs_sidecars={0: sidecar.path},
            photo_inputs=PhotoInputs(project.photo_settings, {}, {}),
            raw_white_balance=balance,
        ).tile.pixels

    daylight = preview(None)
    entries = {folder.name for folder in cache_root.iterdir()}
    warm = preview(WARM)
    added = {folder.name for folder in cache_root.iterdir()} - entries
    assert developed() == 1
    assert sum(name.startswith("raw-") for name in entries) == 1
    assert added and not any(name.startswith("raw-") for name in added)
    assert np.nanmedian(np.abs(warm - daylight)) > 1e-3


def test_enhancement_key_follows_raw_settings(tmp_path: Path) -> None:
    descriptor = PanelDescriptor(
        SourceFingerprint(123, 456),
        10,
        8,
        "rgb",
        None,
        None,
        16,
        1.0,
        0.0,
        None,
        None,
        ("finite-raw-pixels",),
    )

    def key(raw_settings: str | None) -> str:
        return entry_key(
            Path("C:/panels/a.tif"),
            descriptor,
            settings=EnhancementSettings(),
            cli_version="1.0",
            ml_versions={"nxt": 3.0, "bxt": 4.0},
            ground_fingerprint=None,
            raw_settings=raw_settings,
        )

    if os.name == "nt":
        assert key(None) == "a93f603c1d3360b46fcdb5d318c4e538"  # recorded in 0.4.1b1
    panel = ProjectPanel(FileReference.capture(_raw(tmp_path / "a.dng")))
    settings = []
    for balance in (None, WARM):
        with open_raw(panel, BUDGET, balance) as source:
            assert source.photo_metadata is not None and source.photo_metadata.raw is not None
            settings.append(source.photo_metadata.raw.settings)
    assert len({key(None), key(settings[0]), key(settings[1])}) == 3


def test_cache_keys_of_tiff_panels_are_unchanged(tmp_path: Path) -> None:
    raw = _raw(tmp_path / "a.dng")
    color = PhotoColor("linear-srgb", "project_assignment")
    with open_panel(_linear_tiff(tmp_path / "a.tif", raw)) as source:
        photo = PhotoTileSource(source, color, BUDGET)
        assert photo.decode_settings == "photo-v1|linear-srgb|-|-|None|finite-raw-pixels"
        assert _decode_settings(photo) == photo.decode_settings
        assert _decode_settings(source) == "linear-v1|None|finite-raw-pixels"
    texts = set()
    for balance in (None, WARM):
        with open_panel(raw, raw_white_balance=balance) as source:
            linear = _decode_settings(source)
            photo = PhotoTileSource(source, color, BUDGET)
            assert linear is not None and "raw-v1" in linear and "raw-v1" in photo.decode_settings
            texts |= {
                cache_key(raw, source.descriptor, text) for text in (linear, photo.decode_settings)
            }
    assert len(texts) == 4


def _raster(value: float = 0.0) -> EnhancedRaster:
    record = EnhancementRecord(
        "k" * 32, WIDTH, HEIGHT, 3, 0.0, 1.0, ("nxt",), "{}", "1.0", {}, {}, ()
    )
    pixels = np.full((HEIGHT, WIDTH, 3), 5000 + value, np.float32)
    pixels[100, 150] = 65535
    return EnhancedRaster(record, pixels, np.ones((HEIGHT, WIDTH), np.bool_))


def test_enhanced_panels_are_not_developed(tmp_path: Path, developed: Callable[[], int]) -> None:
    raw = _raw(tmp_path / "a.dng")
    project = _project(raw, tmp_path)
    sidecar = project.panels[0].wcs_sidecar
    assert sidecar is not None
    preview_mosaic(
        [raw],
        GRID,
        context=JOB,
        assume_surface_brightness=True,
        allow_visual=True,
        wcs_sidecars={0: sidecar.path},
        photo_inputs=PhotoInputs(project.photo_settings, {}, {}),
        enhanced={0: _raster()},
    )
    with open_panel(raw) as source:
        view = select_content(EnhancedPanelSource(source, _raster()), _mask(), SKY, BUDGET)
        tile = PhotoTileSource(view, RAW_COLOR, BUDGET).read_photometry_tile(WHOLE)
        assert not tile.valid[100, 150] and tile.valid[60, 100]
    assert developed() == 0


def test_align_develops_first_and_ignores_the_white_balance(
    tmp_path: Path, developed: Callable[[], int]
) -> None:
    panels = tuple(
        ProjectPanel(FileReference.capture(_raw(tmp_path / f"{name}.dng"))) for name in "ab"
    )
    stages: list[str] = []
    graph = build_panel_graph(
        MosaicProject(panels, GRID), BUDGET, JobContext(), on_stage=stages.append
    )
    assert stages[:3] == [
        "Developing camera RAW 1 of 2",
        "Developing camera RAW 2 of 2",
        "Detecting stars in panel 1",
    ]
    assert developed() == 2
    assert all(features.stars is not None for features in graph.panels)


def test_preflight_develops_nothing(tmp_path: Path, developed: Callable[[], int]) -> None:
    from astromosaic.storage.project import validate_project_sky

    result = validate_project_sky(_project(_raw(tmp_path / "a.dng"), tmp_path), JOB)
    assert result.channels == 3 and developed() == 0


@pytest.mark.parametrize(
    ("model", "camera", "expected"),
    [
        ("NIKON D5300", "NIKON D5300", "Camera RAW (linear)"),
        ("NIKON D7000", "NIKON D7000", "Camera RAW (linear), camera not tested"),
        ("NIKON D5300", None, "Camera RAW (linear), unknown camera, not tested"),
    ],
)
def test_panel_label_names_the_camera_state(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    model: str,
    camera: str | None,
    expected: str,
) -> None:
    monkeypatch.setattr(raw_io, "_camera_name", lambda _: ("NIKON CORPORATION", camera))
    panel = ProjectPanel(FileReference.capture(_raw(tmp_path / "a.dng", model=model)))
    assert inspect_project_panel(panel, JOB).photo_color_hint == expected


def test_fits_panels_still_need_no_raw_library(tmp_path: Path) -> None:
    fits.writeto(tmp_path / "a.fits", np.ones((16, 16), np.float32))
    with open_panel(tmp_path / "a.fits", raw_white_balance=WARM) as source:
        assert source.photo_metadata is None and _decode_settings(source) == (
            "linear-v1|None|finite-raw-pixels"
        )


@pytest.mark.parametrize("assume", [False, True])
@pytest.mark.parametrize("layer", ["composition", "ground"])
def test_layered_previews_of_raw_panels_share_the_photo_scale(
    tmp_path: Path, assume: bool, layer: Literal["composition", "ground"]
) -> None:
    project = replace(scene_project(tmp_path, raw=True), assume_surface_brightness=assume)
    whole = preview_project_layer(project, layer, JOB)
    rows, columns = np.nonzero(whole.tile.valid)
    middle = len(rows) // 2  # a covered place: the ground layer leaves the top empty
    height, width = whole.tile.valid.shape
    x = min(int(columns[middle] * whole.output_size[0] / width), whole.output_size[0] - 20)
    y = min(int(rows[middle] * whole.output_size[1] / height), whole.output_size[1] - 20)
    window = preview_project_layer(project, layer, JOB, window=Region(x, y, 20, 20))
    scene = preview_project_layer(project, "composition", JOB, gpu_scene=True)
    assert whole.visual_only and scene.visual_only
    for frame in (whole, window, scene):
        assert 0 < np.nanmax(frame.tile.pixels) <= 1


def test_ground_tone_key_follows_the_white_balance(tmp_path: Path) -> None:
    raw = _raw(tmp_path / "a.dng")

    def key(balance: RawWhiteBalance | None) -> object:
        with open_panel(raw, raw_white_balance=balance) as source:
            panel = SimpleNamespace(
                name="a", source=source, geometry=GRID.output_geometry(), correction=None
            )
            prepared = SimpleNamespace(
                spec=GRID, size=(WIDTH, HEIGHT), channels=3, level=None, panels=[panel]
            )
            return ground_tone._key(prepared, (True,))  # type: ignore[arg-type]

    assert key(None) == key(None) != key(WARM)


def test_photo_fit_follows_the_white_balance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(photo_fit, "_cached_fit", None)
    fits_made: list[object] = []
    paths = [_raw(tmp_path / f"{name}.dng") for name in "ab"]
    sidecars = {}
    for index, path in enumerate(paths):
        reference = _project(path, tmp_path).panels[0].wcs_sidecar
        assert reference is not None
        sidecars[index] = reference.path
    settings = replace(PhotoSettings(), brightness="sky-offset")
    for balance in (None, None, WARM):
        preview_mosaic(
            paths,
            GRID,
            context=JOB,
            assume_surface_brightness=True,
            allow_visual=True,
            wcs_sidecars=sidecars,
            photo_inputs=PhotoInputs(settings, {}, {}),
            raw_white_balance=balance,
        )
        assert photo_fit._cached_fit is not None
        fits_made.append(photo_fit._cached_fit[1])
    assert fits_made[0] is fits_made[1] and fits_made[1] is not fits_made[2]


def test_trim_keeps_the_developed_file_of_an_open_project(
    tmp_path: Path,
    cache_root: Path,
    developed: Callable[[], int],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = _project(_raw(tmp_path / "a.dng"), tmp_path)
    other = _raw(tmp_path / "other.dng")
    develop_raw_panels([other], BUDGET, JOB)
    monkeypatch.setenv(LIMIT_ENV, "0")
    for _ in range(2):  # the second run reads the levels and does not map the development
        preview_project(project, JOB, allow_visual=True)
    assert len(list(cache_root.glob("raw-*"))) == 1 and developed() == 2
    with open_panel(project.panels[0].source.path) as source:
        source.read_tile(WHOLE)
    assert developed() == 2


def test_align_reports_unusable_raw_panels_and_continues(tmp_path: Path) -> None:
    paths = [_raw(tmp_path / f"{name}.dng") for name in ("a", "missing", "changed", "broken")]
    paths[3].write_bytes(b"not a camera file")
    panels = tuple(ProjectPanel(FileReference.capture(path)) for path in paths)
    paths[1].unlink()
    os.utime(paths[2], ns=(1, 1))
    graph = build_panel_graph(MosaicProject(panels, GRID), BUDGET, JobContext())
    assert graph.panels[0].stars is not None
    assert [panel.stars for panel in graph.panels[1:]] == [None] * 3
    assert "broken.dng" in graph.panels[3].status
