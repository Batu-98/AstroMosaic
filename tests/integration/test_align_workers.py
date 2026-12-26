"""Align gives the same result with one or several processes, and reuses what it detected."""

import os
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from dataclasses import fields, replace
from functools import partial
from pathlib import Path
from types import ModuleType
from typing import Any

import numpy as np
import pytest
from astropy.io import fits
from raw_dng import write_dng
from scipy.spatial.transform import Rotation
from test_ground_align import _project as ground_project

from astromosaic.alignment import graph as graph_module
from astromosaic.alignment.features import StarList
from astromosaic.alignment.graph import PanelGraph, build_panel_graph
from astromosaic.alignment.links import PairLink
from astromosaic.astrometry.hints import PanelOptics
from astromosaic.core.job import JobContext, MosaicCancelled
from astromosaic.core.masks import FOREGROUND, MASK_EDGE, SKY, SourceMask, bounded_grid
from astromosaic.core.resources import WORKERS_ENV
from astromosaic.core.step_counts import StepCounts, step_counts
from astromosaic.geometry.camera import LensIntrinsics
from astromosaic.io.decode_cache import CACHE_ENV
from astromosaic.io.raw import DEVELOPMENT_BYTES_PER_PIXEL
from astromosaic.io.raw_source import develop_files, development_bytes
from astromosaic.pipeline import ground_align, panel_pool
from astromosaic.pipeline.alignment import AlignOptions, align_project
from astromosaic.pipeline.ground_align import align_ground
from astromosaic.pipeline.step_store import STORE_ENV
from astromosaic.storage.project import FileReference, MosaicProject, ProjectPanel

LENS = LensIntrinsics(1200, 800, 1000.0)
BUDGET = 1024**3
OPTIONS = AlignOptions(anchors=False)


@pytest.fixture(autouse=True)
def _own_store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(STORE_ENV, str(tmp_path / "steps"))
    # The small test panels are worth no process of their own.
    monkeypatch.setattr(graph_module, "MIN_PROCESS_PIXELS", 0)
    monkeypatch.setattr(ground_align, "MIN_PROCESS_PANELS", 2)


def _write(path: Path, rotation: Rotation, stars: np.ndarray, flux: np.ndarray, seed: int) -> None:
    x, y, seen = LENS.rays_to_pixels(rotation.inv().apply(stars))
    inside = seen & (x > 10) & (y > 10) & (x < LENS.width - 11) & (y < LENS.height - 11)
    image = np.random.default_rng(seed).normal(100.0, 2.0, (LENS.height, LENS.width))
    yy, xx = np.mgrid[-6:7, -6:7]
    for sx, sy, f in zip(x[inside], y[inside], flux[inside], strict=True):
        column, row = int(sx), int(sy)
        spot = np.exp(-((xx + column - sx) ** 2 + (yy + row - sy) ** 2) / (2 * 1.3**2))
        image[row - 6 : row + 7, column - 6 : column + 7] += f / 10.6 * spot
    fits.writeto(path, image.astype(np.float32), overwrite=True)


@pytest.fixture(scope="module")
def strip(tmp_path_factory: pytest.TempPathFactory) -> MosaicProject:
    """Four overlapping panels; the third has a mask whose lower rows are ground."""
    folder = tmp_path_factory.mktemp("strip")
    rng = np.random.default_rng(12)
    stars = rng.normal(size=(6_000, 3))
    stars /= np.linalg.norm(stars, axis=1, keepdims=True)
    flux = 400 * rng.pareto(1.3, len(stars)) + 200
    panels = []
    for index in range(4):
        path = folder / f"p{index}.fits"
        _write(path, Rotation.from_euler("y", 22.0 * index, degrees=True), stars, flux, index)
        panels.append(
            ProjectPanel(
                FileReference.capture(path),
                optics=PanelOptics(focal_length_mm=5.0, pixel_size_x_um=5.0, pixel_size_y_um=5.0),
            )
        )
    panels[2] = replace(panels[2], source_mask=_mask(12), mask_state="edited")
    return MosaicProject(tuple(panels))


def _mask(ground_rows: int) -> SourceMask:
    size = (LENS.width, LENS.height)
    columns, rows = bounded_grid(size, MASK_EDGE)
    labels = np.full((rows, columns), SKY, dtype=np.uint8)
    labels[-ground_rows:] = FOREGROUND
    return SourceMask(size, labels.tobytes())


def _same(first: Any, second: Any) -> None:
    for item in fields(first):
        a, b = getattr(first, item.name), getattr(second, item.name)
        if isinstance(a, np.ndarray):
            np.testing.assert_array_equal(a, b)
        else:
            assert a == b, item.name


def _same_graph(first: PanelGraph, second: PanelGraph) -> None:
    assert len(first.links) == len(second.links)
    for a, b in zip(first.links, second.links, strict=True):
        _same(a, b)
    for left, right in zip(first.panels, second.panels, strict=True):
        assert left.status == right.status and left.lens == right.lens
        assert left.stars is not None and right.stars is not None
        _same(left.stars, right.stars)
    assert (first.components, first.skipped_pairs) == (second.components, second.skipped_pairs)
    assert dict(first.lenses) == dict(second.lenses)


def _counted(work: Callable[[], Any]) -> tuple[Any, StepCounts]:
    before = step_counts()
    result = work()
    return result, step_counts().since(before)


@pytest.mark.parametrize(("budget", "count"), [(BUDGET, 4), (24 * 1024**2, 2)])
def test_the_graph_does_not_depend_on_the_workers(
    strip: MosaicProject, monkeypatch: pytest.MonkeyPatch, budget: int, count: int
) -> None:
    graphs = []
    for workers in ("1", "3"):
        monkeypatch.setenv(STORE_ENV, "off")
        monkeypatch.setenv(WORKERS_ENV, workers)
        project = replace(strip, panels=strip.panels[:count])
        graphs.append(build_panel_graph(project, budget, JobContext()))
    assert graphs[0].components == (tuple(range(count)),)
    _same_graph(*graphs)


def test_detection_and_matching_run_in_other_processes(
    strip: MosaicProject, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(WORKERS_ENV, "3")
    names: list[str] = []
    submit = ProcessPoolExecutor.submit

    def counted(self: Any, work: Any, function: Any, *args: Any) -> Any:
        names.append(function.__name__)
        return submit(self, work, function, *args)

    monkeypatch.setattr(ProcessPoolExecutor, "submit", counted)
    build_panel_graph(strip, BUDGET, JobContext())
    assert names.count("detect_panel_stars") == 4
    assert names.count("match_panels") >= 3


def test_a_second_align_detects_no_star(
    strip: MosaicProject, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(WORKERS_ENV, "3")
    first, computed = _counted(lambda: build_panel_graph(strip, BUDGET, JobContext()))
    second, reused = _counted(lambda: build_panel_graph(strip, BUDGET, JobContext()))
    assert computed.of("star-list", "computed") == 4
    assert reused.of("star-list", "computed") == 0 and reused.of("star-list", "memory") == 4
    _same_graph(first, second)

    monkeypatch.setattr("astromosaic.pipeline.step_store._stores", {})
    third, loaded = _counted(lambda: build_panel_graph(strip, BUDGET, JobContext()))
    assert loaded.of("star-list", "disk") == 4
    _same_graph(first, third)


def test_only_a_changed_panel_is_detected_again(strip: MosaicProject, tmp_path: Path) -> None:
    build_panel_graph(strip, BUDGET, JobContext())
    panels = list(strip.panels)
    panels[2] = replace(panels[2], source_mask=_mask(20))
    _, steps = _counted(
        lambda: build_panel_graph(replace(strip, panels=tuple(panels)), BUDGET, JobContext())
    )
    assert steps.of("star-list", "computed") == 1

    changed = tmp_path / "p0.fits"
    data = fits.getdata(strip.panels[0].source.path)
    fits.writeto(changed, data + 1.0)
    for value in (0.0, 5.0):
        fits.writeto(changed, data + value, overwrite=True)
        os.utime(changed, ns=(10**18 + int(value) * 10**9,) * 2)
        panels[0] = replace(strip.panels[0], source=FileReference.capture(changed))
        project = replace(strip, panels=tuple(panels))
        _, steps = _counted(partial(build_panel_graph, project, BUDGET, JobContext()))
        assert steps.of("star-list", "computed") == 1


def test_a_changed_fits_sky_mask_is_detected_again(strip: MosaicProject, tmp_path: Path) -> None:
    path = tmp_path / "mask.fits"
    masks = np.zeros((2, LENS.height, LENS.width), np.uint8)
    masks[0, 500:] = 1
    masks[1, 300:] = 1
    found = []
    for number, mask in enumerate(masks):
        fits.writeto(path, mask, overwrite=True)
        os.utime(path, ns=(10**18 + number * 10**9,) * 2)
        panels = (replace(strip.panels[0], sky_mask=FileReference.capture(path)), *strip.panels[1:])
        graph, steps = _counted(
            partial(build_panel_graph, replace(strip, panels=panels), BUDGET, JobContext())
        )
        found.append(graph.panels[0])
        assert steps.of("star-list", "computed") == (4 if number == 0 else 1), found[-1].status
    assert found[0].sky_fraction != found[1].sky_fraction


def test_a_panel_that_fails_does_not_stop_the_others(
    strip: MosaicProject, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lost = tmp_path / "lost.fits"
    fits.writeto(lost, np.zeros((LENS.height, LENS.width), np.float32))
    panels = (replace(strip.panels[0], source=FileReference.capture(lost)), *strip.panels[1:])
    lost.write_bytes(b"not an image")
    statuses = []
    for workers in ("1", "3"):
        monkeypatch.setenv(WORKERS_ENV, workers)
        monkeypatch.setenv(STORE_ENV, "off")
        graph = build_panel_graph(replace(strip, panels=panels), BUDGET, JobContext())
        statuses.append([panel.status for panel in graph.panels])
    assert statuses[0] == statuses[1]
    assert statuses[0][0] != "detected" and statuses[0][1:] == ["detected"] * 3


def test_cancelling_during_the_detection_stops_the_align(
    strip: MosaicProject, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(WORKERS_ENV, "3")
    done: list[int] = []
    context = JobContext(lambda: bool(done), lambda number, _: done.append(number))
    with pytest.raises(MosaicCancelled):
        build_panel_graph(strip, BUDGET, context)
    assert len(done) == 1


def test_pairs_skipped_after_their_early_match_leave_no_trace(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Pairs matched ahead of their turn are judged in the original order."""
    count = 6
    zero = np.zeros(3)
    seen = np.ones((4, 4), np.bool_)
    stars = StarList(100, 100, zero, zero, zero, zero, zero, zero, seen)
    lens = LensIntrinsics(100, 100, 100.0)
    panels = [graph_module.PanelFeatures(i, "detected", stars, lens) for i in range(count)]
    matched: list[tuple[int, int]] = []

    def match(context: JobContext, left: int, right: int, *rest: Any) -> PairLink:
        matched.append((left, right))
        turn = (0.0, float(np.radians(-40.0 * (right - left))), 0.0)
        return PairLink(left, right, True, "linked", inliers=20, rotation_vector=turn)

    monkeypatch.setattr(graph_module, "match_panels", match)

    class Ahead(panel_pool.PanelPool):
        """Computes at the start, as processes that are faster than the loop would."""

        workers = 4

        def start(self, function: Any, *args: Any, **_: Any) -> Any:
            value = function(self.context, *args)
            waiting = panel_pool.Waiting(self, lambda *_: value, (), None)
            return waiting

    alone = graph_module.link_panels(panels, JobContext())
    in_turn = len(matched)
    ahead = graph_module.link_panels(panels, JobContext(), pool=Ahead(JobContext()))
    assert len(matched) - in_turn > in_turn  # it did match pairs that the loop then skipped
    assert [(a.left, a.right) for a in alone[0]] == [(b.left, b.right) for b in ahead[0]]
    assert alone[1:] == ahead[1:]


@pytest.mark.parametrize("workers", ["1", "3"])
def test_the_ground_does_not_depend_on_the_workers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, workers: str
) -> None:
    pytest.importorskip("cv2")
    project, _ = ground_project(tmp_path)
    monkeypatch.setenv(STORE_ENV, "off")
    monkeypatch.setenv(WORKERS_ENV, "1")
    reference = align_ground(project, BUDGET, JobContext()).solution
    monkeypatch.setenv(WORKERS_ENV, workers)
    monkeypatch.setenv(STORE_ENV, str(tmp_path / "steps"))
    first, computed = _counted(lambda: align_ground(project, BUDGET, JobContext()).solution)
    again, reused = _counted(lambda: align_ground(project, BUDGET, JobContext()).solution)
    assert first == reference and again == reference
    assert computed.of("ground-features", "computed") == 3
    assert reused.of("ground-features", "computed") == 0


def test_the_whole_align_is_equal(strip: MosaicProject, monkeypatch: pytest.MonkeyPatch) -> None:
    solutions = []
    for workers in ("1", "3"):
        monkeypatch.setenv(STORE_ENV, "off")
        monkeypatch.setenv(WORKERS_ENV, workers)
        solutions.append(align_project(strip, OPTIONS, BUDGET, JobContext()).solution)
    assert solutions[0] is not None and solutions[0] == solutions[1]


def test_a_ground_file_changed_before_its_detection_is_reported_and_not_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(WORKERS_ENV, "1")
    project = ground_project(tmp_path)[0]
    path = project.panels[2].source.path
    original, stat = path.read_bytes(), path.stat()
    prepare = ground_align._prepare

    def replaced(*args: Any) -> Any:
        ready = prepare(*args)
        if args[1] == 2:
            path.write_bytes(original[: len(original) // 2 * 2])
            os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 10**9))
        return ready

    with monkeypatch.context() as patch:
        patch.setattr(ground_align, "_prepare", replaced)
        changed = align_ground(project, BUDGET, JobContext()).solution
    assert "Source file changed" in str(changed.panels[2].reason)
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    result, counts = _counted(lambda: align_ground(project, BUDGET, JobContext()))
    assert result.solution.panels[2].status == "placed"
    assert counts.of("ground-features", "computed") == 1


@pytest.mark.parametrize("kind", ["sky", "ground"])
def test_a_file_changed_during_its_detection_is_not_kept(
    strip: MosaicProject, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    monkeypatch.setenv(WORKERS_ENV, "1")
    if kind == "sky":
        path = tmp_path / "own.fits"
        path.write_bytes(strip.panels[0].source.path.read_bytes())
        panel = replace(strip.panels[0], source=FileReference.capture(path))
        project = replace(strip, panels=(panel,))
        module: ModuleType = graph_module
        name, step = "detect_stars", "star-list"
        run: Callable[[], Any] = partial(build_panel_graph, project, BUDGET, JobContext())
    else:
        project = ground_project(tmp_path)[0]
        path = project.panels[1].source.path
        module = ground_align
        name, step = "detect_ground_points", "ground-features"
        run = partial(align_ground, project, BUDGET, JobContext())
    stat, detect = path.stat(), getattr(module, name)
    calls: list[int] = []

    def touched(*args: Any, **kwargs: Any) -> Any:
        result = detect(*args, **kwargs)
        if not calls:
            os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 10**9))
        calls.append(1)
        return result

    with monkeypatch.context() as patch:
        patch.setattr(module, name, touched)
        run()
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    assert _counted(run)[1].of(step, "computed") == 1


def test_stars_of_another_library_version_are_not_reused(
    strip: MosaicProject, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = replace(strip, panels=strip.panels[:1])
    build_panel_graph(project, BUDGET, JobContext())
    monkeypatch.setattr("sep.__version__", "0.0")
    _, counts = _counted(partial(build_panel_graph, project, BUDGET, JobContext()))
    assert counts.of("star-list", "computed") == 1


def test_undeveloped_raw_files_count_against_the_memory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without a cache every process would develop a RAW file of its own."""
    monkeypatch.setenv(CACHE_ENV, "off")
    path = tmp_path / "a.dng"
    write_dng(path, np.full((64, 96), 900, np.uint16))
    needed = 64 * 96 * DEVELOPMENT_BYTES_PER_PIXEL
    assert development_bytes(path) == needed
    panel = ProjectPanel(FileReference.capture(path))
    prepared = graph_module._prepare_panel(0, panel, BUDGET, JobContext(), "rectilinear")
    assert prepared.inputs and prepared.tile_bytes > needed

    monkeypatch.setenv(CACHE_ENV, str(tmp_path / "cache"))
    assert development_bytes(path) == needed
    develop_files([path], BUDGET, JobContext())
    assert development_bytes(path) == 0
    assert development_bytes(tmp_path / "a.fits") == 0


def test_a_package_without_library_metadata_detects_stars(
    strip: MosaicProject, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SEP reads its version from its metadata, which the Windows package does not hold."""
    monkeypatch.delattr("sep.__version__")
    project = replace(strip, panels=strip.panels[:1])
    assert build_panel_graph(project, BUDGET, JobContext()).panels[0].status == "detected"
