"""The H-alpha layer as a tiled render beside the color picture."""

from __future__ import annotations

import pickle
from collections.abc import Iterator
from contextlib import ExitStack
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
import tifffile
from composition_scene import scene_project
from halpha_scene import (
    ARCSEC,
    CLOUD,
    CLOUD_LIGHT,
    LENS,
    NOISE,
    halpha_project,
    picture,
    prepared,
    sky_mask,
)
from numpy.typing import NDArray
from scipy.spatial.transform import Rotation

from astromosaic.alignment.solution import PanelPlacement
from astromosaic.core import Region, Tile
from astromosaic.core.job import JobContext
from astromosaic.core.step_counts import step_counts
from astromosaic.io.decode_cache import CACHE_ENV
from astromosaic.photometry import PanelCorrection
from astromosaic.photometry.halpha import add_halpha
from astromosaic.photometry.halpha_settings import HalphaSettings
from astromosaic.photometry.photo_settings import PhotoProfile, PhotoSettings
from astromosaic.pipeline import halpha as halpha_pipeline
from astromosaic.pipeline.composition import blend_layers, layered_raster
from astromosaic.pipeline.downsizing import averaged, plan_averaging
from astromosaic.pipeline.feather import FEATHER_FLOOR, feather_width
from astromosaic.pipeline.halpha import HalphaCorrection, HalphaReport, fade_map
from astromosaic.pipeline.mosaic import (
    _fit_tile,
    _PreparedMosaic,
    _RenderedTile,
    _WorkingBudget,
    reprojected_grid,
)
from astromosaic.pipeline.step_store import STORE_ENV
from astromosaic.storage.project import (
    FileReference,
    MosaicProject,
    ProjectPanel,
    _halpha_inputs,
    _layer_sets,
    halpha_check,
)

Layer = NDArray[np.float32]


@pytest.fixture(scope="module")
def scene(tmp_path_factory: pytest.TempPathFactory) -> MosaicProject:
    project: MosaicProject = halpha_project(tmp_path_factory.mktemp("halpha"))
    return project


@pytest.fixture
def empty_store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv(STORE_ENV, str(tmp_path / "steps"))
    yield


def _cloud_place(mosaic: _PreparedMosaic) -> tuple[int, int]:
    """Row and column of the middle of the cloud in the picture."""
    assert mosaic.halpha is not None
    camera = np.asarray(Rotation.from_euler("y", 3.0, degrees=True).as_matrix())
    x, y, _ = LENS.rays_to_pixels(np.array([[*CLOUD, 1.0]]) @ camera)
    sky = mosaic.halpha.mosaic.panels[0].geometry.forward(x, y)
    column, row = mosaic.target.inverse(sky)[0]
    return round(row), round(column)


def _near(shape: tuple[int, ...], place: tuple[int, int], radius: float) -> NDArray[np.bool_]:
    rows, columns = np.ogrid[: shape[0], : shape[1]]
    return np.asarray(np.hypot(rows - place[0], columns - place[1]) < radius)


def _numbers(mosaic: _PreparedMosaic) -> tuple[object, ...]:
    """What the fit decided: the terms of every frame, the gain and the noise."""
    layer = mosaic.halpha
    assert layer is not None
    terms = []
    for panel in layer.mosaic.panels:
        correction = panel.correction
        assert isinstance(correction, HalphaCorrection)
        terms.append((correction.green, correction.red, correction.plane, correction.ratio))
    return (*terms, layer.gain, layer.noise)


# The pieces ----------------------------------------------------------------------------------


def test_fade_rises_from_the_frame_edge_and_the_mask() -> None:
    valid = np.ones((400, 600), dtype=np.bool_)
    valid[300:] = False
    fade = fade_map(valid, 1.0, 60.0)
    x = np.full(5, 300.0)
    values = fade(x, np.array([299.0, 280.0, 270.0, 240.0, 150.0]))
    assert values[0] < 0.01 and values[2] == pytest.approx(0.5, abs=0.03)
    assert values[3] > 0.99 and values[4] == pytest.approx(1)
    assert np.diff(values).min() >= 0
    assert fade(np.array([0.0]), np.array([150.0]))[0] < 0.01  # the edge of the frame
    assert fade(x, np.full(5, 350.0)) == pytest.approx(FEATHER_FLOOR)


def test_fade_of_a_large_frame_stays_small() -> None:
    fade = fade_map(np.ones((1500, 3000), dtype=np.bool_), 2.0, 400.0)
    assert max(fade.values.shape) <= 1024
    assert fade(np.array([199.5]), np.array([1500.0]))[0] == pytest.approx(0.5, abs=0.02)


def test_correction_gives_light_and_share() -> None:
    values = np.array([[0.4, 0.2, 0.9], [0.1, 0.3, 0.9]], dtype=np.float32)
    x, y = np.array([59.0, 0.0]), np.array([19.5, 19.5])
    correction = HalphaCorrection(
        shift=(1.0, 2.0),
        gain=2.0,
        green=0.5,
        red=0.1,
        plane=(0.02, 0.06, 0.4),
        ratio=1.5,
    )
    correction.apply(values, x, y, 60, 40)
    slope = 0.06 * 29.5 / 60
    np.testing.assert_allclose(
        values,
        [
            [1.5 * (0.8 - 0.5 * 0.4 - 0.02 - slope), 0.15, 0],
            [1.5 * (0.2 - 0.5 * 0.6 - 0.02 + slope), 0.15, 0],
        ],
        rtol=1e-5,
    )
    assert isinstance(correction, PanelCorrection) and correction.shift == (1.0, 2.0)


# The layer -----------------------------------------------------------------------------------


def test_layer_finds_the_blob_and_nothing_else(scene: MosaicProject) -> None:
    with prepared(scene) as mosaic:
        _, layer = picture(mosaic)
        place = _cloud_place(mosaic)
        assert mosaic.halpha is not None
        noise = mosaic.halpha.noise
    light, weight = layer[..., 0], layer[..., 1]
    peak = float(np.median(light[_near(light.shape, place, 4)]))
    assert peak == pytest.approx(CLOUD_LIGHT, rel=0.05)
    empty = (weight > 0.5) & ~_near(light.shape, place, 150)
    assert abs(np.median(light[empty])) < noise
    assert np.percentile(np.abs(light[empty]), 99) < 0.15 * CLOUD_LIGHT  # stars included
    assert weight.max() == pytest.approx(1) and weight.min() == 0
    assert (light[weight == 0] == 0).all()


def test_fit_finds_the_shares_of_the_other_light(scene: MosaicProject) -> None:
    with prepared(scene) as mosaic:
        layer = mosaic.halpha
        assert layer is not None
        correction = layer.mosaic.panels[0].correction
        assert isinstance(correction, HalphaCorrection)
    green, red, noise = correction.green, correction.red, layer.noise
    assert green == pytest.approx(0.9, abs=0.05) and red == pytest.approx(0.15, abs=0.03)
    # Smoothed over 2.5 pixels, but the bilinear samples have blurred the noise already.
    assert 0.05 * NOISE < noise < NOISE
    assert layer.gain > 0


def test_layer_does_not_depend_on_tiles(scene: MosaicProject) -> None:
    with prepared(scene) as mosaic:
        small, large = (picture(mosaic, tile_size=size)[1] for size in (128, 1024))
    np.testing.assert_allclose(small, large, atol=1e-6)


def test_window_shows_the_same_layer(scene: MosaicProject) -> None:
    with prepared(scene) as mosaic:
        _, whole = picture(mosaic)
        row, column = _cloud_place(mosaic)
        _, part = picture(mosaic, window=Region(column - 60, row - 40, 130, 90))
    np.testing.assert_allclose(
        part, whole[row - 40 : row + 50, column - 60 : column + 70], atol=1e-6
    )


def test_fit_does_not_depend_on_the_view(scene: MosaicProject, empty_store: None) -> None:
    with prepared(scene) as mosaic:
        full, grid = _numbers(mosaic), mosaic.spec
    views = (
        replace(grid, crop=Region(40, 30, 260, 200)),
        reprojected_grid(grid, "MER"),
        replace(grid, scale_arcsec=2 * ARCSEC, size=(grid.size[0] // 2, grid.size[1] // 2)),
    )
    for index, view in enumerate(views):
        with pytest.MonkeyPatch.context() as patch:
            if index % 2 == 0:  # the others may read the saved fit
                patch.setenv(STORE_ENV, "off")
            with prepared(scene, grid=view) as mosaic:
                assert _numbers(mosaic) == full


@pytest.mark.parametrize("edge", [None, 432])
def test_fit_does_not_depend_on_the_intent(scene: MosaicProject, edge: int | None) -> None:
    numbers = []
    for preview in (True, False):
        with pytest.MonkeyPatch.context() as patch:
            patch.setenv(STORE_ENV, "off")
            if edge is not None:  # half the frame's diagonal, so the fit reads averaged levels
                patch.setattr(halpha_pipeline, "_MIN_FIT_EDGE", edge)
                patch.setattr(halpha_pipeline, "_FIT_EDGE", edge)
                patch.setattr("astromosaic.photometry.halpha.MIN_BLOCKS", 200)
            with prepared(scene, preview=preview) as mosaic:
                numbers.append(_numbers(mosaic))
    assert numbers[0] == numbers[1]


def test_star_sigmas_do_not_depend_on_the_crop(scene: MosaicProject) -> None:
    found = []
    with prepared(scene) as mosaic:
        grid = mosaic.spec
    for view in (grid, replace(grid, crop=Region(41, 33, 250, 190)), reprojected_grid(grid, "MER")):
        with pytest.MonkeyPatch.context() as patch, prepared(scene, grid=view) as mosaic:
            patch.setenv(STORE_ENV, "off")
            assert mosaic.halpha is not None
            found.append(_sigmas(mosaic))
    assert found[0] == found[1] == found[2]
    assert found[0] is not None and all(0 < value < 5 * NOISE for value in found[0])


def _sigmas(mosaic: _PreparedMosaic, limit: int = 2**30) -> tuple[float, float] | None:
    assert mosaic.halpha is not None
    budget = _WorkingBudget(limit)
    found: tuple[float, float] | None = mosaic.halpha.star_sigmas(
        mosaic, mosaic.spec.scale_arcsec, budget, JobContext()
    )
    assert budget.peak <= limit
    return found


def test_star_sigmas_with_little_memory(scene: MosaicProject, empty_store: None) -> None:
    with prepared(scene) as mosaic:
        assert _sigmas(mosaic, 2**20) is None  # and nothing is remembered or saved
        few = _sigmas(mosaic, 40 * 2**20)  # a window takes 72 MiB in one piece
    with pytest.MonkeyPatch.context() as patch, prepared(scene) as mosaic:
        patch.setenv(STORE_ENV, "off")
        assert few == _sigmas(mosaic) != (np.inf, np.inf)


def test_star_sigmas_stop_at_once_without_room(
    scene: MosaicProject, empty_store: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    with prepared(scene) as mosaic:
        assert mosaic.halpha is not None
        budget = _WorkingBudget(2**20)  # less than the windows themselves
        monkeypatch.setattr(halpha_pipeline, "_in_pieces", lambda *_: pytest.fail("rendered"))
        arcsec = mosaic.spec.scale_arcsec
        assert mosaic.halpha.star_sigmas(mosaic, arcsec, budget, JobContext()) is None
    assert budget.peak == 0


def test_star_sigmas_ignore_the_horizon_gap_fill(scene: MosaicProject) -> None:
    with pytest.MonkeyPatch.context() as patch, prepared(scene) as mosaic:
        patch.setenv(STORE_ENV, "off")
        first, second = mosaic.panels
        filled = replace(
            mosaic, panels=[replace(first, source=second.source, plain=first.source), second]
        )
        assert mosaic.halpha is not None
        other = replace(filled, halpha=replace(mosaic.halpha, token="other"))
        assert _sigmas(other) == _sigmas(mosaic)


def test_fit_grid_follows_the_memory_limit(scene: MosaicProject) -> None:
    with prepared(scene) as mosaic:
        assert mosaic.halpha is not None
        (panel,) = mosaic.halpha.mosaic.panels
        spec = replace(mosaic.spec, max_working_bytes=24 * 2**20)
        grid = halpha_pipeline._fit_grid(panel, spec)
        usual = halpha_pipeline._fit_grid(panel, mosaic.spec)
    held = halpha_pipeline._FIT_BYTES_PER_PIXEL * grid.size[0] ** 2
    assert (
        held <= spec.working_bytes // 2 < halpha_pipeline._FIT_BYTES_PER_PIXEL * usual.size[0] ** 2
    )
    small = replace(scene, render=replace(scene.render, max_working_bytes=48 * 2**20))
    with prepared(small) as mosaic:
        _, layer = picture(mosaic)
        row, column = _cloud_place(mosaic)
    assert layer[row, column, 0] == pytest.approx(CLOUD_LIGHT, rel=0.08)


def test_photo_ev_counts_once(scene: MosaicProject) -> None:
    panels = scene.panels
    brighter = replace(scene, panels=(*panels[:2], replace(panels[2], photo_ev=1.0)))
    light = []
    for project in (scene, brighter):
        with prepared(project) as mosaic:
            _, layer = picture(mosaic)
            row, column = _cloud_place(mosaic)
            light.append(float(layer[row, column, 0]))
    assert light[1] == pytest.approx(2 * light[0], rel=0.01)


def test_two_frames_get_one_brightness(tmp_path: Path) -> None:
    project = halpha_project(tmp_path, halpha=(3.0, 10.0), lights=(1.0, 0.7))
    with prepared(project) as mosaic:
        _, layer = picture(mosaic)
        row, column = _cloud_place(mosaic)
        ratios = [terms[3] for terms in _numbers(mosaic)[:2]]  # type: ignore[index]
        assert mosaic.halpha_report is not None
        assert replace(mosaic.halpha_report, tone=None) == HalphaReport((3, 4), ())
    assert max(ratios) / min(ratios) == pytest.approx(1 / 0.7, rel=0.05)
    assert min(abs(np.array(ratios) - 1)) == 0  # one frame is the reference
    expected = CLOUD_LIGHT * (1.0 if ratios[0] == 1 else 0.7)
    assert layer[row, column, 0] == pytest.approx(expected, rel=0.06)
    # The edge of one frame inside the other one leaves the full weight.
    middle = np.flatnonzero(layer[row, :, 1] > 0.999)
    assert middle.size > 0.9 * LENS.width
    assert layer[row, middle[0] : middle[-1], 1].min() > 0.999


def _with_mask(project: MosaicProject, index: int, ground_rows: int) -> MosaicProject:
    panels = list(project.panels)
    panels[index] = replace(panels[index], source_mask=sky_mask(ground_rows), mask_state="edited")
    return replace(project, panels=tuple(panels))


def test_mask_edge_fades(scene: MosaicProject) -> None:
    with prepared(_with_mask(scene, 2, 160)) as mosaic:
        _, layer = picture(mosaic)
        row, column = _cloud_place(mosaic)
    across = layer[:, column, 1]
    assert across.max() > 0.95 and across[-1] == 0
    assert np.abs(np.diff(across)).max() < 0.1
    assert (across > 0).sum() < 0.8 * LENS.height


# Panels that cannot take part ----------------------------------------------------------------


def _left_out(project: MosaicProject) -> tuple[tuple[int, str], ...]:
    with prepared(project) as mosaic:
        assert mosaic.halpha is None and mosaic.halpha_report is not None
        assert mosaic.halpha_report.panels == ()
        assert picture(mosaic)[1].max() == 0
        left_out: tuple[tuple[int, str], ...] = mosaic.halpha_report.left_out
    return left_out


def test_too_little_common_sky_is_named(tmp_path: Path) -> None:
    project = halpha_project(tmp_path, color=(-7.0, -5.0), halpha=(47.0,))
    assert _left_out(project) == ((3, "Too little sky in common with the color panels"),)


def test_unplaced_panel_is_named(scene: MosaicProject) -> None:
    alignment = scene.alignment
    assert alignment is not None
    placed = (*alignment.panels[:2], PanelPlacement("unplaced"))
    project = replace(scene, alignment=replace(alignment, panels=placed))
    assert _left_out(project) == ((3, "Not aligned with the color panels"),)


def test_missing_sky_mask_is_named(scene: MosaicProject) -> None:
    panel = replace(scene.panels[2], foreground_override=None, foreground_suggestion="mixed")
    project = replace(scene, panels=(*scene.panels[:2], panel))
    assert _left_out(project) == ((3, "Needs a sky mask or the role Sky"),)


def test_mono_frame_is_named(tmp_path: Path) -> None:
    project = halpha_project(tmp_path)
    path = tmp_path / "mono.tif"
    tifffile.imwrite(path, np.full((LENS.height, LENS.width), 900, dtype=np.uint16))
    panel = ProjectPanel(FileReference.capture(path)).with_role("sky").with_halpha(True)
    changed = replace(project, panels=(*project.panels[:2], panel))
    assert project.alignment is not None
    key = changed.alignment_sources_key()
    changed = replace(changed, alignment=replace(project.alignment, sources_key=key))
    assert _left_out(changed) == ((3, "H-alpha needs a color frame"),)


def test_a_missing_file_leaves_the_preview_without_its_layer(tmp_path: Path) -> None:
    project = halpha_project(tmp_path)
    project.panels[2].source.path.unlink()
    with prepared(project, preview=True) as mosaic:
        assert mosaic.halpha is None and mosaic.halpha_report is not None
        ((number, reason),) = mosaic.halpha_report.left_out
    assert number == 3 and reason


def test_a_missing_file_stops_the_export(tmp_path: Path) -> None:
    project = halpha_project(tmp_path)
    project.panels[2].source.path.unlink()
    with pytest.raises(ValueError, match=r"ha0\.tif"), prepared(project):
        pass


def test_a_mono_picture_names_the_reason(scene: MosaicProject) -> None:
    inputs = _halpha_inputs(scene, JobContext(), required=False)
    assert inputs is not None
    with prepared(replace(scene, halpha=HalphaSettings(0))) as mosaic, ExitStack() as stack:
        mono = replace(mosaic, channels=1, halpha=None, halpha_report=None)
        paths = [panel.source.path for panel in scene.panels[:2]]
        found = halpha_pipeline.attach_halpha(mono, paths, inputs, stack, JobContext())
    assert found.halpha is None
    assert found.halpha_report == HalphaReport((), ((3, halpha_pipeline.MONO_PICTURE),))


# The color picture ---------------------------------------------------------------------------


def test_color_tile_is_untouched(scene: MosaicProject) -> None:
    unmarked = replace(scene, halpha=HalphaSettings(strength=0))
    with prepared(scene) as mosaic:
        with_layer, layer = picture(mosaic)
    with prepared(unmarked) as mosaic:
        assert mosaic.halpha is None and mosaic.halpha_report is None
        without, _ = picture(mosaic)
    np.testing.assert_array_equal(with_layer, without)
    assert layer.max() > 0


def test_the_layer_travels_to_another_process(scene: MosaicProject) -> None:
    from astromosaic.pipeline.export_processes import _load, _share

    region = Region(150, 100, 96, 80)
    with prepared(scene) as mosaic:
        here = mosaic.try_tile(region, (1.0, 1.0), _WorkingBudget(2**30), JobContext())
        block, spans = _share(mosaic.try_tile)
        try:
            renderer = _load(block, spans)
            there = renderer(region, (1.0, 1.0), _WorkingBudget(2**30), JobContext())
            assert here is not None and there is not None
            assert here.halpha is not None and there.halpha is not None
            np.testing.assert_array_equal(here.halpha, there.halpha)
        finally:
            del renderer, there
            block.close()
            block.unlink()
        assert mosaic.halpha is not None
        pickle.dumps(mosaic.halpha.gain)


@pytest.mark.parametrize(("times", "factor"), [(3, 1), (6, 2)])
def test_smooth_downsizing_reduces_the_layer(scene: MosaicProject, times: int, factor: int) -> None:
    half = replace(scene, render=replace(scene.render, scale_arcsec=times * ARCSEC))
    with prepared(half) as mosaic, prepared(replace(half, halpha=HalphaSettings(0))) as plain:
        (planned,), samples = plan_averaging((mosaic,))
        (_,), plain_samples = plan_averaging((plain,))
        assert samples == plain_samples > 1  # the H-alpha frame does not change the picture
        assert planned.halpha is not None
        level = getattr(planned.halpha.mosaic.panels[0].source, "fixed_level", None)
        assert (1 if level is None else level.factor) == factor
        raster = averaged(replace(mosaic.raster(), render_tile=planned.try_tile), samples)
        region = Region(0, 0, *mosaic.size)
        tile = raster.render_tile(region, (1.0, 1.0), _WorkingBudget(2**31), JobContext())
        row, column = _cloud_place(mosaic)
    assert tile is not None and tile.halpha is not None
    assert tile.halpha.shape == (region.height, region.width, 2)
    expected = 0.8 if factor == 2 else 0.92  # the cloud has a radius of only 4 or 8 pixels
    assert expected * CLOUD_LIGHT < tile.halpha[row, column, 0] < 1.03 * CLOUD_LIGHT
    assert tile.halpha[row, column, 1] == pytest.approx(1, abs=0.02)


def test_finer_halpha_frames_do_not_ask_for_more_samples(
    scene: MosaicProject, monkeypatch: pytest.MonkeyPatch
) -> None:
    from astromosaic.pipeline import downsizing

    original = downsizing._spacings
    with prepared(replace(scene, render=replace(scene.render, scale_arcsec=3 * ARCSEC))) as mosaic:
        assert mosaic.halpha is not None
        layer = mosaic.halpha.mosaic
        _, usual = plan_averaging((mosaic,))

        def finer(item: _PreparedMosaic) -> list[tuple[float, float] | None]:
            times = 2.0 if item is layer else 1.0
            return [None if s is None else (s[0], times * s[1]) for s in original(item)]

        monkeypatch.setattr(downsizing, "_spacings", finer)
        assert plan_averaging((mosaic,))[1] == usual
        assert plan_averaging((layer,))[1] > usual


def test_a_small_budget_splits_the_tile(scene: MosaicProject) -> None:
    region = Region(100, 100, 200, 200)
    with prepared(scene) as mosaic:
        assert mosaic.halpha is not None
        _sigmas(mosaic)
        usual, plain = _WorkingBudget(2**30), _WorkingBudget(2**30)
        whole = mosaic.try_tile(region, (1.0, 1.0), usual, JobContext())
        color = replace(mosaic, halpha=None)
        assert color.try_tile(region, (1.0, 1.0), plain, JobContext()) is not None
        assert usual.peak > plain.peak
        # Enough for the color tile, but not for the layer beside it.
        tight = _WorkingBudget((usual.peak + plain.peak) // 2)
        assert mosaic.try_tile(region, (1.0, 1.0), tight, JobContext()) is None
        parts = list(_fit_tile(region, mosaic.try_tile, tight, JobContext(), (1.0, 1.0)))
    assert whole is not None and whole.halpha is not None and len(parts) > 1
    assert tight.peak <= tight.limit
    for part in parts:
        where = part.tile.region
        rows = slice(where.y - region.y, where.y - region.y + where.height)
        columns = slice(where.x - region.x, where.x - region.x + where.width)
        assert part.halpha is not None
        np.testing.assert_allclose(part.halpha, whole.halpha[rows, columns], atol=1e-6)


# Saved steps ---------------------------------------------------------------------------------


def test_second_run_reads_the_store(scene: MosaicProject, empty_store: None) -> None:
    runs = []
    for _ in range(2):
        before = step_counts()
        with prepared(scene) as mosaic:
            runs.append((step_counts().since(before).counts, _numbers(mosaic)))
    computed = [
        sum(n for step, origin, n in counts if step == "halpha-fit" and origin == "computed")
        for counts, _ in runs
    ]
    assert computed == [1, 0] and runs[0][1] == runs[1][1]


def test_star_sigmas_are_saved(scene: MosaicProject, empty_store: None) -> None:
    found, computed = [], []
    for _ in range(2):
        with prepared(scene) as mosaic:
            before = step_counts()
            found.append(_sigmas(mosaic))
            counts = step_counts().since(before).counts
        computed.append(
            sum(n for name, how, n in counts if (name, how) == ("halpha-noise", "computed"))
        )
    assert found[0] == found[1] and computed == [1, 0]


def test_star_light_fits_again(scene: MosaicProject) -> None:
    with prepared(scene) as mosaic:
        plain = _numbers(mosaic)[0]
    with prepared(replace(scene, halpha=HalphaSettings(star_light=-50))) as mosaic:
        less = _numbers(mosaic)[0]
    assert less[1] == pytest.approx(plain[1] / 2)  # type: ignore[index]


def test_works_without_the_decode_cache(
    scene: MosaicProject, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(CACHE_ENV, "off")
    with prepared(scene) as mosaic:
        _, layer = picture(mosaic)
        row, column = _cloud_place(mosaic)
    assert layer[row, column, 0] == pytest.approx(CLOUD_LIGHT, rel=0.06)


def test_feather_is_replaced_by_the_fade(scene: MosaicProject) -> None:
    with prepared(scene) as mosaic:
        assert mosaic.halpha is not None
        (panel,) = mosaic.halpha.mosaic.panels
        assert panel.feather == 0 and panel.fade is not None
        assert panel.footprint is None
        assert all(item.feather == feather_width(LENS.width, LENS.height) for item in mosaic.panels)


# Sky + Ground --------------------------------------------------------------------------------


def _tile(value: float, valid: NDArray[np.bool_], halpha: Layer | None = None) -> _RenderedTile:
    pixels = np.where(valid[..., None], np.float32(value), np.float32(np.nan))
    region = Region(0, 0, valid.shape[1], valid.shape[0])
    return _RenderedTile(
        Tile(region, np.repeat(pixels, 3, axis=-1).astype(np.float32), valid), 0, halpha=halpha
    )


def test_ground_gets_no_halpha() -> None:
    sky, ground = np.ones((1, 5), dtype=np.bool_), np.zeros((1, 5), dtype=np.bool_)
    sky[0, 3:], ground[0, 1:] = False, True
    ground[0, 4] = False
    layer = np.dstack((np.full((1, 5), 0.3), np.full((1, 5), 0.8))).astype(np.float32)
    alpha = np.array([[0.2, 0.25, 1.0, 0.6, 0.0]], dtype=np.float32)
    blended = blend_layers(_tile(1, sky, layer), _tile(2, ground), alpha)
    assert blended.halpha is not None
    # Sky only, both, ground in front, ground only although alpha is below 1, neither.
    np.testing.assert_allclose(blended.halpha[0, :, 1], [0.8, 0.6, 0, 0, 0], atol=1e-6)
    np.testing.assert_array_equal(blended.halpha[..., 0], layer[..., 0])
    assert layer[0, 1, 1] == np.float32(0.8)  # the sky tile keeps its own weights
    assert blend_layers(_tile(1, sky), _tile(2, ground), alpha).halpha is None


def test_composition_carries_the_layer(tmp_path: Path) -> None:
    project = scene_project(tmp_path, photo=True)
    project = replace(
        project,
        panels=(*project.panels[:2], project.panels[2].with_halpha(True)),
        photo_settings=PhotoSettings(PhotoProfile("linear-srgb"), "off", "off"),
    )
    assert project.ground_solution is not None
    ground_key = project.ground_sources_key()
    project = replace(
        project, ground_solution=replace(project.ground_solution, sources_key=ground_key)
    )
    with _layer_sets(project, JobContext(), photo=True) as (sky, ground, _):
        raster = layered_raster(sky, ground)
        assert raster.halpha_report is not None
        assert replace(raster.halpha_report, tone=None) == HalphaReport((3,), ())
        assert layered_raster(sky, ground, view="ground").halpha_report is None
        region = Region(0, 0, *sky.size)
        tile = raster.render_tile(region, (1.0, 1.0), _WorkingBudget(2**31), JobContext())
        alone = sky.try_tile(region, (1.0, 1.0), _WorkingBudget(2**31), JobContext())
    assert tile is not None and tile.halpha is not None and tile.ground_weight is not None
    assert alone is not None and alone.halpha is not None and tile.contributions is not None
    weight, code = tile.halpha[..., 1], tile.contributions & 3
    assert (weight[code == 2] == 0).all() and (weight[tile.ground_weight == 1] == 0).all()
    np.testing.assert_array_equal(weight[code == 1], alone.halpha[..., 1][code == 1])
    assert weight.max() > 0.9


def test_the_noisier_frame_sets_the_noise(tmp_path: Path) -> None:
    noises = (NOISE, 5 * NOISE)
    project = halpha_project(tmp_path, halpha=(-5.0, 9.0), noises=noises, nebula=False)
    with prepared(project) as mosaic:
        _, layer = picture(mosaic)
        assert mosaic.halpha_report is not None and mosaic.halpha_report.tone is not None
        tone = replace(mosaic.halpha_report.tone, strength=50, threshold=1.0)
    pixels = np.full((*layer.shape[:2], 3), 0.13, dtype=np.float32)
    add_halpha(pixels, layer, tone, 1.0)
    added = pixels[layer[..., 1] > 0.5][:, 0] - 0.13
    assert np.percentile(added, 99) < 0.05  # empty sky gets no red blotches


def _without_profile(project: MosaicProject) -> MosaicProject:
    """Only the color panels have a photo profile, each its own."""
    profile = PhotoProfile("linear-srgb")
    panels = tuple(
        item if item.halpha else replace(item, photo_profile=profile) for item in project.panels
    )
    photo = replace(project.photo_settings, profile=PhotoProfile())
    return _aligned(replace(project, panels=panels, photo_settings=photo), project)


def _aligned(changed: MosaicProject, project: MosaicProject) -> MosaicProject:
    assert project.alignment is not None
    key = changed.alignment_sources_key()
    return replace(changed, alignment=replace(project.alignment, sources_key=key))


@pytest.mark.parametrize("preview", [False, True])
def test_a_frame_without_a_photo_profile_is_named(scene: MosaicProject, preview: bool) -> None:
    with prepared(_without_profile(scene), preview=preview) as mosaic:
        report = mosaic.halpha_report
        assert mosaic.halpha is None and report is not None and report.panels == ()
        ((number, reason),) = report.left_out
        assert number == 3 and "Assign a photo profile" in reason


@pytest.mark.parametrize("preview", [False, True])
def test_a_float_frame_is_named(tmp_path: Path, preview: bool) -> None:
    project = halpha_project(tmp_path)
    path = tmp_path / "float.tif"
    pixels = np.full((LENS.height, LENS.width, 3), 0.1, dtype=np.float32)
    tifffile.imwrite(path, pixels, photometric="rgb")
    panel = ProjectPanel(FileReference.capture(path)).with_role("sky").with_halpha(True)
    changed = _aligned(replace(project, panels=(*project.panels[:2], panel)), project)
    with prepared(changed, preview=preview) as mosaic:
        assert mosaic.halpha is None and mosaic.halpha_report is not None
        ((number, reason),) = mosaic.halpha_report.left_out
    assert number == 3 and "RGB UInt16 TIFF" in reason


def test_a_linear_color_picture_names_the_reason(scene: MosaicProject) -> None:
    linear = replace(scene, photo_settings=replace(scene.photo_settings, profile=PhotoProfile()))
    with prepared(_aligned(linear, scene), preview=True) as mosaic:
        assert not mosaic.visual_only and mosaic.halpha is None
        assert mosaic.halpha_report == HalphaReport(
            (), ((3, "The color picture is not a photo. Assign a photo profile"),)
        )


def test_a_mask_without_sky_is_named(scene: MosaicProject) -> None:
    ground = replace(scene.panels[2], source_mask=sky_mask(LENS.height))
    changed = _aligned(replace(scene, panels=(*scene.panels[:2], ground)), scene)
    assert changed.halpha_indices() == ()
    report = HalphaReport((), ((3, "Its mask has no sky"),))
    assert halpha_check(changed, JobContext()) == report
    with prepared(changed) as mosaic:
        assert mosaic.halpha is None and mosaic.halpha_report == report
