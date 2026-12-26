"""Panel steps reused between renders: masks, gap fits, edge settings and tonal solutions."""

import os
import pkgutil
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import replace
from itertools import count
from pathlib import Path
from threading import Barrier, Lock
from threading import enumerate as enumerate_threads
from typing import Any

import numpy as np
import pytest
import tifffile
from astropy.io import fits
from composition_scene import scene_project
from numpy.typing import NDArray

from astromosaic.alignment.ground_offset import GroundOffset
from astromosaic.core.job import DEFAULT_JOB_CONTEXT, JobContext, MosaicCancelled
from astromosaic.core.masks import FOREGROUND, MASK_EDGE, SKY, SourceMask, bounded_grid
from astromosaic.core.raw import RawWhiteBalance
from astromosaic.core.resources import WORKERS_ENV
from astromosaic.core.step_counts import StepCounts, step_counts
from astromosaic.io import PanelSource, open_panel
from astromosaic.pipeline import mosaic
from astromosaic.pipeline.edge_refine import (
    EDGE_STRIPS,
    EdgeRefiner,
    cell_corrected_mask,
    shared_refiners,
)
from astromosaic.pipeline.horizon_gap import GAP_MODEL, GapModel
from astromosaic.pipeline.mosaic import PreviewFrame
from astromosaic.pipeline.panel_steps import mask_inputs, pixels_inputs
from astromosaic.pipeline.step_store import STORE_ENV, Inputs, StepStore
from astromosaic.storage.project import (
    MosaicProject,
    preview_project_layer,
    render_project_layer,
)

STEPS = ("cell-mask", "gap-model", "edge-strips", "tonal")
SIZE = (640, 480)
RIDGE = 300


@pytest.fixture(autouse=True)
def _own_store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv(STORE_ENV, str(tmp_path / "steps"))
    yield


def _preview(project: MosaicProject) -> PreviewFrame:
    return preview_project_layer(project, "composition", DEFAULT_JOB_CONTEXT)


def _computed(steps: StepCounts) -> dict[str, int]:
    return {step: steps.of(step, "computed") for step in STEPS if steps.of(step, "computed")}


def _with_mask(project: MosaicProject, index: int, mask: SourceMask) -> MosaicProject:
    panels = list(project.panels)
    panels[index] = replace(panels[index], source_mask=mask)
    changed = replace(project, panels=tuple(panels))
    assert changed.ground_solution is not None
    solution = replace(changed.ground_solution, sources_key=changed.ground_sources_key())
    return replace(changed, ground_solution=solution)


def _flipped(mask: SourceMask) -> SourceMask:
    grid = mask.grid().copy()
    row = int(np.argmax(grid[:, 5] == FOREGROUND)) - 1
    grid[row, 5] = FOREGROUND
    return SourceMask(mask.source_size, grid.tobytes())


def _image(seed: int, ground: float = 30.0) -> NDArray[np.float32]:
    width, height = SIZE
    image = np.random.default_rng(seed).normal(100.0, 2.0, (height, width))
    image[RIDGE:] -= 100.0 - ground
    return image.astype(np.float32)


def _mask(ridge: int = RIDGE) -> SourceMask:
    columns, rows = bounded_grid(SIZE, MASK_EDGE)
    labels = np.full((rows, columns), SKY, dtype=np.uint8)
    labels[ridge * rows // SIZE[1] :] = FOREGROUND
    return SourceMask(SIZE, labels.tobytes())


def _pixels(path: Path, **changes: object) -> Inputs:
    with open_panel(path) as source:
        settings: dict[str, object] = dict(enhanced=None, raw_white_balance=None, keep_icc=False)
        return pixels_inputs(path, source, **(settings | changes))  # type: ignore[arg-type]


def test_second_preview_computes_no_panel_step(tmp_path: Path) -> None:
    project = scene_project(tmp_path)
    first = _preview(project)
    assert _computed(first.steps) == {
        "cell-mask": 3,
        "gap-model": 3,
        "edge-strips": 3,
        "tonal": 1,
    }

    render = first.fitted_grid or project.render
    center = (render.center[0] + 3.0) % 360.0, render.center[1]
    for grid in (replace(render, center=center), replace(render, projection="CAR")):
        turned = _preview(replace(project, render=grid, auto_frame_preview=False))
        assert _computed(turned.steps) == {}
        assert turned.steps.of("cell-mask", "memory") == 3


def test_a_changed_mask_computes_one_panel(tmp_path: Path) -> None:
    project = scene_project(tmp_path)
    _preview(project)
    mask = project.panels[1].source_mask
    assert mask is not None

    steps = _preview(_with_mask(project, 1, _flipped(mask))).steps

    assert _computed(steps) == {"cell-mask": 1, "gap-model": 1}


def test_ground_drag_computes_no_panel_step(tmp_path: Path) -> None:
    project = scene_project(tmp_path)
    _preview(project)

    steps = _preview(replace(project, ground_offset=GroundOffset(yaw=1.5, pitch=-0.5))).steps

    assert _computed(steps) == {}


def test_replaced_file_is_computed_again(tmp_path: Path) -> None:
    path = tmp_path / "panel.fits"
    mask = _mask(RIDGE - 60)  # a band of sky labelled ground

    def corrected() -> SourceMask:
        with open_panel(path) as source:
            pixels = pixels_inputs(path, source, None, None, False)
            return cell_corrected_mask(source, mask, pixels=pixels)

    fits.writeto(path, _image(1))
    first = corrected()
    before = step_counts()
    assert corrected() == first
    assert step_counts().since(before).of("cell-mask", "computed") == 0

    changed = _image(2)
    changed[RIDGE - 60 : RIDGE] = 30.0  # now the band is ground
    fits.writeto(path, changed, overwrite=True)
    os.utime(path, ns=(1, path.stat().st_mtime_ns + 1_000_000))
    second = corrected()

    with open_panel(path) as source:
        assert second == cell_corrected_mask(source, mask)
    assert second != first


def test_each_pixels_input_counts(tmp_path: Path) -> None:
    path = tmp_path / "a.tif"
    pixels = np.full((8, 10, 3), 7, dtype=np.uint16)
    tifffile.imwrite(path, pixels, photometric="rgb")
    base = _pixels(path)
    assert base == _pixels(path)
    balance = RawWhiteBalance((2.0, 1.0, 1.5), "Camera", "a.nef")

    class _Enhanced:
        class record:
            key = "entry"

    seen = [
        base,
        _pixels(path, keep_icc=True),
        _pixels(path, raw_white_balance=balance),
        _pixels(path, raw_white_balance=replace(balance, multipliers=(2.1, 1.0, 1.5))),
        _pixels(path, raw_white_balance=replace(balance, camera="Other")),
        _pixels(path, enhanced=_Enhanced),
    ]
    # The shown file name of the white balance does not change a pixel.
    renamed = replace(balance, panel="b.nef")
    assert _pixels(path, raw_white_balance=renamed) == seen[2]

    copy = tmp_path / "b.tif"
    copy.write_bytes(path.read_bytes())
    times = path.stat()
    os.utime(copy, ns=(times.st_atime_ns, times.st_mtime_ns))
    seen.append(_pixels(copy))
    os.utime(path, ns=(times.st_atime_ns, times.st_mtime_ns + 1_000_000))
    seen.append(_pixels(path))
    tifffile.imwrite(path, pixels[:7], photometric="rgb")
    seen.append(_pixels(path))
    assert len(set(seen)) == len(seen)


def test_the_mask_inputs_name_every_cell_and_the_size() -> None:
    mask = _mask()
    assert mask_inputs(mask) == mask_inputs(_mask())
    assert mask_inputs(mask) != mask_inputs(_flipped(mask))
    small = SourceMask((4, 2), bytes((SKY,) * 8))
    turned = SourceMask((2, 4), bytes((SKY,) * 8))
    assert mask_inputs(small) != mask_inputs(turned)


def test_a_hand_made_mask_has_its_own_result(tmp_path: Path) -> None:
    path = tmp_path / "panel.fits"
    image = _image(1)
    image[RIDGE - 24 : RIDGE, 200:320] = 30.0  # a summit labelled sky
    fits.writeto(path, image)
    mask = _mask()

    def corrected(by_hand: bool, pixels: bool) -> SourceMask:
        with open_panel(path) as source, shared_refiners(hand_masks=[mask] if by_hand else []):
            inputs = pixels_inputs(path, source, None, None, False) if pixels else None
            return cell_corrected_mask(source, mask, pixels=inputs)

    results = [corrected(by_hand, True) for by_hand in (False, True, False, True)]

    assert results[0] == results[2] == corrected(False, False)
    assert results[1] == results[3] == corrected(True, False)
    assert results[0] != results[1]


@pytest.mark.parametrize(
    "model",
    [
        None,
        GapModel(None, np.array([1.5]), True, (640, 480)),
        GapModel(
            np.random.default_rng(1).normal(size=(5, 3)), np.array([1.0, 2.0, 0.1]), False, (9, 7)
        ),
    ],
)
def test_a_stored_gap_model_is_equal(tmp_path: Path, model: GapModel | None) -> None:
    StepStore(tmp_path).save(GAP_MODEL, (), model)
    found = StepStore(tmp_path).load(GAP_MODEL, ())

    assert found is not None
    if model is None:
        assert found.value is None
        return
    assert found.value is not None
    assert (found.value.fallback, found.value.size) == (model.fallback, model.size)
    assert (found.value.coefficients is None) == (model.coefficients is None)
    if model.coefficients is not None:
        np.testing.assert_array_equal(found.value.coefficients, model.coefficients)
    np.testing.assert_array_equal(found.value.sigma, model.sigma)


def test_stored_edge_settings_are_equal(tmp_path: Path) -> None:
    path = tmp_path / "panel.fits"
    fits.writeto(path, _image(3))
    with open_panel(path) as source:
        fresh = EdgeRefiner.for_panel(source, _mask())
        pixels = pixels_inputs(path, source, None, None, False)
        for _ in range(2):
            assert EdgeRefiner.for_panel(source, _mask(), pixels=pixels) == fresh
        found = StepStore(tmp_path / "steps").load(EDGE_STRIPS, pixels)
    assert fresh is not None and found is not None
    assert found.value[1] == fresh.fill


@pytest.mark.parametrize("photo", [False, True])
def test_preview_and_export_equal_with_the_store_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, photo: bool
) -> None:
    project = scene_project(tmp_path, 0.3, photo=photo)

    def results(name: str) -> tuple[bytes, bytes, bytes]:
        frame = _preview(project)
        exported = tmp_path / f"{name}.fits"
        if not photo:
            render_project_layer(project, "composition", exported, DEFAULT_JOB_CONTEXT)
        data = fits.getdata(exported).tobytes() if not photo else b""
        return frame.tile.pixels.tobytes(), frame.tile.valid.tobytes(), data

    filled = results("first")
    before = step_counts()
    reused = results("second")
    assert _computed(step_counts().since(before)) == {}
    monkeypatch.setattr("astromosaic.pipeline.step_store._stores", {})
    from_disk = results("third")
    # A preview reads the panels with their color profile and a linear export without, so each
    # has its own entries.
    assert step_counts().since(before).of("cell-mask", "disk") == (3 if photo else 6)
    monkeypatch.setenv(STORE_ENV, "off")
    fresh = results("fourth")

    assert filled == reused == from_disk == fresh


def test_gap_width_counts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project = scene_project(tmp_path)
    _preview(project)
    name = "astromosaic.storage.project.gap_band_px"
    width: Callable[..., int] = pkgutil.resolve_name(name)
    monkeypatch.setattr(name, lambda *a, **k: width(*a, **k) + 5)

    # The tonal samples read the filled panels, so their solution follows the width too.
    assert _computed(_preview(project).steps) == {"gap-model": 3, "tonal": 1}


# The first pass corrects several panels at once.


@contextmanager
def _panels(folder: Path, panels: int = 4) -> Iterator[tuple[dict[int, PanelSource]]]:
    """Open panels, each with a summit in its sky so that every correction changes cells."""
    folder.mkdir(exist_ok=True)
    with ExitStack() as stack:
        raws = {}
        for index in range(panels):
            image = _image(index)
            image[RIDGE - 24 : RIDGE, 100 + 40 * index : 260 + 40 * index] = 30.0
            fits.writeto(folder / f"{index}.fits", image, overwrite=True)
            raws[index] = stack.enter_context(open_panel(folder / f"{index}.fits"))
        yield (raws,)


def _refined(
    raws: dict[int, PanelSource],
    context: JobContext = DEFAULT_JOB_CONTEXT,
    working_bytes: int = 256 * 1024**2,
) -> dict[int, tuple[SourceMask, EdgeRefiner | None]]:
    masks = {index: _mask() for index in raws}
    pixels: dict[int, Inputs] = {
        index: pixels_inputs(Path(f"{index}.fits"), raw, None, None, False)
        for index, raw in raws.items()
    }
    return mosaic._refine_panels(raws, masks, pixels, working_bytes, context)


def test_parallel_masks_equal_sequential_ones(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(STORE_ENV, "off")
    with _panels(tmp_path / "p") as (raws,):
        monkeypatch.setenv(WORKERS_ENV, "1")
        before = step_counts()
        alone = _refined(raws)
        assert step_counts().since(before).of("cell-mask", "computed") == 4
        monkeypatch.setenv(WORKERS_ENV, "4")
        assert _refined(raws) == alone
    assert list(alone) == [0, 1, 2, 3]
    assert len({corrected.labels for corrected, _ in alone.values()}) == 4
    assert all(corrected != _mask() for corrected, _ in alone.values())


def test_masks_of_several_panels_run_together(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(WORKERS_ENV, "2")
    meeting = Barrier(2, timeout=20)

    def together(*args: Any, **kwargs: Any) -> SourceMask:
        meeting.wait()  # breaks unless two corrections run at the same time
        return cell_corrected_mask(*args, **kwargs)

    monkeypatch.setattr(mosaic, "cell_corrected_mask", together)
    with _panels(tmp_path / "p") as (raws,):
        assert len(_refined(raws)) == 4


def test_a_small_budget_uses_one_worker(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(WORKERS_ENV, "4")
    running, most = 0, 0
    lock = Lock()

    def counted(*args: Any, **kwargs: Any) -> SourceMask:
        nonlocal running, most
        with lock:
            running += 1
            most = max(most, running)
        try:
            return cell_corrected_mask(*args, **kwargs)
        finally:
            with lock:
                running -= 1

    monkeypatch.setattr(mosaic, "cell_corrected_mask", counted)
    with _panels(tmp_path / "p") as (raws,):
        assert len(_refined(raws, working_bytes=1024)) == 4
    assert most == 1


def test_both_layers_share_one_correction(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(STORE_ENV, "off")
    steps = _preview(scene_project(tmp_path)).steps
    assert steps.of("cell-mask", "computed") == 3
    assert steps.of("edge-strips", "computed") == 3


def test_an_error_names_the_panel(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(WORKERS_ENV, "4")

    def refused(source: PanelSource, *args: Any, **kwargs: Any) -> SourceMask:
        if source in (raws[1], raws[3]):
            raise ValueError("The tile exceeds the byte budget.")
        return cell_corrected_mask(source, *args, **kwargs)

    monkeypatch.setattr(mosaic, "cell_corrected_mask", refused)
    with (
        _panels(tmp_path / "p") as (raws,),
        pytest.raises(ValueError, match=r"^Input panel 2: The tile exceeds"),
    ):
        _refined(raws)


def test_cancelling_stops_every_thread(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(WORKERS_ENV, "4")
    checks = count()
    context = JobContext(is_cancelled=lambda: next(checks) > 10)
    with _panels(tmp_path / "p") as (raws,), pytest.raises(MosaicCancelled):
        _refined(raws, context)
    assert not [thread for thread in enumerate_threads() if "edge-mask" in thread.name]
    assert not (tmp_path / "steps").exists() or not list((tmp_path / "steps").glob(".*"))
