"""The preview keeps its picture while a new one is built."""

import os
from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path
from threading import Event
from time import monotonic, sleep
from typing import Any, cast

import numpy as np
import pytest
from composition_scene import scene_project

from astromosaic.alignment.ground_offset import GroundOffset
from astromosaic.core import Region
from astromosaic.core.job import JobContext
from astromosaic.core.masks import SourceMask
from astromosaic.display import DisplayFrame
from astromosaic.geometry.outline import DetectorOutline
from astromosaic.pipeline.gpu_scene import GpuDetail
from astromosaic.pipeline.mosaic import RenderSpec
from astromosaic.storage.project import MosaicProject

pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, QPointF, QSettings, Qt, Signal
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from astromosaic.ui.preview_state import PreviewResult

SIZE = (301, 201)
SPEC = RenderSpec((10.0, 5.0), SIZE, 360.0, 0.0)
MOVE = QPoint(30, -12)


class _Scene:
    """The parts of a layered GPU scene that the viewer reads."""

    layers = (0, 1)
    # Level frame columns right, down and forward for a view toward RA 0, Dec 0.
    ground_level = np.column_stack(((0.0, -1.0, 0.0), (0.0, 0.0, -1.0), (1.0, 0.0, 0.0)))
    ground_offset = GroundOffset()
    panels = ()


class _Gl(QWidget):
    """Stands in for the OpenGL view, which needs a real display, and records its view."""

    failed = Signal(str)
    scene_lost = Signal(str)
    scene_active = True
    scene_detail: GpuDetail | None = None
    scene_reason = ""
    native_ready = False
    native_drawn = False
    gpu_resources = None

    def __init__(self) -> None:
        super().__init__()
        self.view: object = None  # the analytic view; None shows the scene's own grid

    def isValid(self) -> bool:  # noqa: N802
        return True

    def analytic_ready(self) -> bool:
        return True

    def set_analytic_view(self, view: object) -> None:
        self.view = view

    def __getattr__(self, name: str) -> Any:
        if name.startswith("set_") or name == "release_resources":
            return lambda *args, **kwargs: None
        raise AttributeError(name)


@pytest.fixture
def app(monkeypatch: pytest.MonkeyPatch) -> QApplication:
    if "QT_QPA_PLATFORM" not in os.environ:
        monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = cast(QApplication | None, QApplication.instance()) or QApplication([])
    app.setQuitOnLastWindowClosed(False)
    return app


def _frame(size: tuple[int, int] = SIZE, scene: object = None) -> DisplayFrame:
    rgba = np.ones((201, 301, 4), dtype=np.float32)
    rgba.setflags(write=False)
    return replace(DisplayFrame(size, rgba, True), gpu_scene=scene)  # type: ignore[arg-type]


@pytest.fixture
def viewport(app: QApplication) -> Iterator[Any]:
    from astromosaic.ui.sky_viewport import SkyViewport

    view = SkyViewport(use_gpu=False)
    view.resize(400, 320)
    gl = _Gl()
    view._gl = gl  # type: ignore[assignment]
    view._use_gpu = True
    view._configure_canvas(gl)
    gl.failed.connect(view._fallback)
    gl.scene_lost.connect(view._scene_lost)
    view.show()
    view.set_frame(_frame(scene=_Scene()))
    view.set_sky_grid(SPEC)
    app.processEvents()
    assert view.canvas is gl and view.can_drag_sky
    yield view
    view.close()


def _drag(viewport: Any, by: QPoint = MOVE, *, release: bool = True) -> None:
    start = viewport.image_rect().center().toPoint()
    left, plain = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
    QTest.mousePress(viewport.canvas, left, plain, start)
    if by != QPoint():
        QTest.mouseMove(viewport.canvas, start + by)
    if release:
        QTest.mouseRelease(viewport.canvas, left, plain, start + by)


def _record(signal: Any) -> list[Any]:
    seen: list[Any] = []
    signal.connect(seen.append)
    return seen


@pytest.mark.parametrize("kind", ["right", "old"])
def test_a_held_picture_keeps_zoom_pan_and_stretch(viewport: Any, kind: str) -> None:
    frame = viewport.frame
    viewport._zoom_at(3.0, QPointF(150, 100))
    viewport.midtones.setValue(31)
    rect = viewport.image_rect()
    assert rect != viewport.canvas.rect()

    viewport.hold_frame(kind)

    assert viewport.held == kind
    assert viewport.frame is frame
    assert viewport.image_rect() == rect
    assert viewport.midtones.value() == 31 and viewport.midtones.isEnabled()
    viewport._zoom_at(1.0, QPointF(150, 100))
    assert viewport.image_rect().width() > rect.width()  # still a live view


def test_a_held_picture_has_no_detail_outlines_or_crop(viewport: Any) -> None:
    corners = np.array(((0.0, 0.0), (9.0, 0.0), (9.0, 9.0), (0.0, 9.0)))
    viewport.set_outlines((DetectorOutline(Path("a.fits"), corners),))
    viewport.set_crop(Region(0, 0, 50, 50))
    viewport.set_detail(Region(0, 0, 10, 10), viewport.frame)
    assert viewport._outline_paths and viewport.detail is not None

    viewport.hold_frame("old")

    assert not viewport._outline_paths
    assert viewport.crop is None and viewport.detail is None
    viewport.set_detail(Region(0, 0, 10, 10), viewport.frame)  # an in-flight job finishes
    assert viewport.detail is None


def test_a_held_picture_requests_no_detail(viewport: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from astromosaic.ui import sky_viewport

    monkeypatch.setattr(sky_viewport, "detail_request", lambda *args: (Region(0, 0, 9, 9), 1))
    large = replace(_frame((3010, 2010), _Scene()), tone_levels=np.zeros((3, 2)))  # type: ignore[arg-type]
    viewport.set_frame(large)
    viewport.actual_size()
    assert viewport.visible_detail() is not None
    assert viewport.scene_detail_request() is not None

    viewport.hold_frame("right")

    assert viewport.visible_detail() is None
    assert viewport.scene_detail_request() is None


def test_an_old_picture_cannot_be_dragged(viewport: Any) -> None:
    viewport.set_drag_target("ground")
    assert viewport.can_drag_sky and viewport.can_drag_ground
    viewport.hold_frame("old")
    assert not viewport.can_drag_sky and not viewport.can_drag_ground


def test_a_right_picture_can_be_dragged(viewport: Any) -> None:
    viewport.set_drag_target("ground")
    viewport.hold_frame("right")
    assert viewport.can_drag_sky and viewport.can_drag_ground


@pytest.mark.parametrize("size", [None, SIZE, (400, 300)])
def test_a_new_frame_ends_the_hold(viewport: Any, size: tuple[int, int] | None) -> None:
    viewport.hold_frame("old")
    viewport.set_frame(None if size is None else _frame(size))
    assert viewport.held is None


def test_hold_without_a_frame_does_nothing(viewport: Any) -> None:
    viewport.set_frame(None)
    viewport.hold_frame("old")
    assert viewport.held is None


@pytest.mark.parametrize("target", ["panorama", "ground"])
def test_a_drag_goes_on_in_a_right_picture_and_ends_in_an_old_one(
    viewport: Any, target: str
) -> None:
    viewport.set_drag_target(target)
    ended = _record(viewport.drag_ended)
    _drag(viewport, release=False)
    assert viewport.dragging
    viewport.hold_frame("right")
    assert viewport.dragging and ended == []
    viewport.hold_frame("old")
    assert not viewport.dragging and ended == [False]


@pytest.mark.parametrize("target", ["panorama", "ground"])
def test_drag_ended_reports_whether_something_moved(viewport: Any, target: str) -> None:
    viewport.set_drag_target(target)
    moved = viewport.grid_dragged if target == "panorama" else viewport.ground_dragged
    order: list[object] = []
    moved.connect(lambda _: order.append("moved"))
    viewport.drag_ended.connect(lambda value: order.append((value, viewport.dragging)))

    _drag(viewport)
    assert order == ["moved", (True, False)]
    order.clear()
    _drag(viewport, QPoint())  # a click
    assert order == [(False, False)]
    order.clear()
    _drag(viewport, release=False)
    viewport._surface.setFocus()
    QTest.keyPress(viewport._surface, Qt.Key.Key_Escape)
    assert order == [(False, False)]
    order.clear()
    viewport.cancel_sky_drag()
    viewport.cancel_ground_drag()
    assert order == []
    _drag(viewport, release=False)
    viewport.set_frame(_frame(scene=_Scene()))
    assert order == [(False, False)]


def test_a_click_on_a_held_picture_does_not_jump_back(viewport: Any) -> None:
    grids = _record(viewport.grid_dragged)
    _drag(viewport)
    viewport.hold_frame("right")
    viewport.set_sky_grid(grids[0])
    shown = viewport.canvas.view
    assert shown is not None

    _drag(viewport, QPoint())
    assert viewport.canvas.view is shown
    _drag(viewport, release=False)
    assert viewport.canvas.view is not shown
    viewport.cancel_sky_drag()
    assert viewport.canvas.view is shown

    viewport.set_drag_target("ground")
    _drag(viewport, release=False)
    viewport.cancel_ground_drag()
    assert viewport.canvas.view is shown


def test_a_click_after_a_ground_drag_keeps_the_ground_view(viewport: Any) -> None:
    viewport.set_drag_target("ground")
    _drag(viewport)
    viewport.hold_frame("right")
    assert viewport.canvas.view is not None

    viewport.set_drag_target("panorama")
    _drag(viewport, QPoint())
    assert viewport.canvas.view is not None  # the turned ground needs an analytic view


def _lose_scene(viewport: Any, signal: str) -> list[object]:
    """What was held when the window heard of the lost scene."""
    held: list[object] = []
    viewport.layered_scene_lost.connect(lambda: held.append(viewport.held))
    getattr(viewport._gl, signal).emit("test")
    return held


def _drag_sky(viewport: Any) -> None:
    _drag(viewport)


def _drag_ground(viewport: Any) -> None:
    viewport.set_drag_target("ground")
    _drag(viewport)


def _raise_ground_light(viewport: Any) -> None:
    viewport.set_ground_offset(GroundOffset(ev=0.5))


def _other_layer_view(viewport: Any) -> None:
    viewport.set_layer_view("ground")
    viewport.set_frame(viewport.frame)  # painted again, for example for the overlap view


def _hold(viewport: Any) -> None:
    viewport.hold_frame("right")


@pytest.mark.parametrize("signal", ["failed", "scene_lost"])
@pytest.mark.parametrize(
    "change", [_drag_sky, _drag_ground, _raise_ground_light, _other_layer_view, _hold]
)
def test_a_lost_gpu_scene_holds_the_cpu_picture_as_old(
    viewport: Any, change: Callable[[Any], None], signal: str
) -> None:
    change(viewport)
    frame = viewport.frame
    assert _lose_scene(viewport, signal) == ["old"]
    assert viewport.frame is frame


@pytest.mark.parametrize("signal", ["failed", "scene_lost"])
def test_a_lost_gpu_scene_of_a_current_preview_holds_nothing(viewport: Any, signal: str) -> None:
    viewport.set_layer_view("ground")
    viewport.set_frame(_frame(scene=_Scene()))  # its CPU picture was made for this layer view
    assert _lose_scene(viewport, signal) == [None]


# The window decides when a picture is kept, and whether it is right or old.


class _Rig:
    """A window with a layered scene in a stand-in OpenGL view and preview jobs held by hand."""

    def __init__(self, app: QApplication, folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        from astromosaic.ui.mosaic_job import PreviewJob
        from astromosaic.ui.project_window import ProjectWindow

        self.app = app
        self.gate = Event()  # preview jobs wait for it
        self.gate.set()
        self.error: Exception | None = None
        self.jobs: list[Any] = []
        self.shown: list[DisplayFrame | None] = []
        rig = self

        def perform(job: PreviewJob, context: JobContext) -> PreviewResult:
            rig.jobs.append(job)
            while not rig.gate.wait(0.005):
                context.check_cancelled()
            if rig.error is not None:
                raise rig.error
            return PreviewResult(rig.frame(job.project), fitted_grid=job.project.render)

        monkeypatch.setattr(PreviewJob, "perform", perform)
        settings = QSettings(str(folder / "workspace.ini"), QSettings.Format.IniFormat)
        window = self.window = ProjectWindow(use_gpu=False, preferences=settings)
        window.live_preview_action.setChecked(False)
        self.view: Any = window.viewport
        self.gl: _Gl | None = None
        set_frame = self.view.set_frame

        def recorded(frame: DisplayFrame | None, **options: Any) -> None:
            self.shown.append(frame)
            set_frame(frame, **options)

        monkeypatch.setattr(self.view, "set_frame", recorded)
        window.resize(1200, 800)
        window.show()
        self.project = scene_project(folder)

    def use_scene(self) -> None:
        gl = self.gl = _Gl()
        gl.scene_active = False  # no detail jobs
        self.view._gl = gl
        self.view._use_gpu = True
        self.view._configure_canvas(gl)
        gl.scene_lost.connect(self.view._scene_lost)

    def frame(self, project: MosaicProject, *, scene: bool = True) -> DisplayFrame:
        region = project.render.output_region()
        item = _Scene() if scene and self.gl is not None else None
        if item is not None:
            item.ground_offset = project.ground_offset
        return _frame((region.width, region.height), item)

    def until(self, check: Callable[[], object]) -> None:
        deadline = monotonic() + 10
        while not check():
            assert monotonic() < deadline, self.window.status.text()
            QTest.qWait(1)
            sleep(0.002)  # qWait holds the GIL; job threads run meanwhile

    def idle(self) -> None:
        self.until(lambda: self.window.job is None and self.window._inspection_job is None)

    def open(self, layer: str = "Composition") -> DisplayFrame:
        window = self.window
        window._set_project(self.project, None)
        self.idle()
        window.layer_box.setCurrentIndex(window.layer_box.findText(layer))
        window.preview_button.click()
        self.idle()
        frame: DisplayFrame | None = self.view.frame
        assert frame is not None and self.view.held is None
        self.shown.clear()
        return frame

    def pause(self) -> None:
        self.gate.clear()
        self.jobs.clear()

    def running(self) -> Any:
        """The preview job that now waits at the gate."""
        self.until(lambda: self.jobs and self.window.job is self.jobs[-1])
        return self.jobs[-1]

    def resume(self) -> None:
        self.gate.set()
        self.idle()

    def proxy(self, *, scene: bool) -> DisplayFrame:
        frame = self.frame(self.window.project, scene=scene)
        self.running().proxy_ready.emit(frame, False)
        return frame

    @property
    def title(self) -> str:
        return str(self.window.preview_title.text())

    def commit(self, **changes: Any) -> None:
        self.window._commit_project(replace(self.window.project, **changes), "Test")
        self.window._refresh(self.window.panels.currentIndex().row())

    def close(self) -> None:
        self.gate.set()
        if self.window.job is not None:
            self.window.job.cancel()
        self.idle()
        self.window._saved = self.window.project
        self.window.close()


@pytest.fixture
def rig(app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[_Rig]:
    rig = _Rig(app, tmp_path, monkeypatch)
    rig.use_scene()
    yield rig
    rig.close()


@pytest.fixture
def cpu_rig(app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[_Rig]:
    rig = _Rig(app, tmp_path, monkeypatch)
    yield rig
    rig.close()


def _sky_drag(rig: _Rig) -> None:
    _drag(rig.view)
    assert rig.window.project.render != rig.project.render


def _ground_drag(rig: _Rig) -> None:
    rig.window.layer_view_bar.select_drag_target("ground")
    rig.view.set_drag_target("ground")
    _drag(rig.view)
    assert rig.window.project.ground_offset != rig.project.ground_offset


def _projection(rig: _Rig) -> None:
    rig.commit(render=replace(rig.project.render, projection="CAR"))


def _mask(rig: _Rig) -> None:
    first = rig.window.project.panels[0]
    mask = first.source_mask
    assert mask is not None
    labels = bytes((mask.labels[0] ^ 1,)) + mask.labels[1:]
    changed = replace(first, source_mask=SourceMask(mask.source_size, labels))
    rig.commit(panels=(changed, *rig.window.project.panels[1:]))


def _remove_panel(rig: _Rig) -> None:
    rig.window.panels.selectRow(0)
    rig.window._remove()
    assert len(rig.window.project.panels) == 2


def _undo(rig: _Rig) -> None:
    _projection(rig)
    rig.window.undo_action.trigger()
    assert rig.window.project == rig.project


def _resolution(rig: _Rig) -> None:
    box = rig.view.resolution_box
    box.setCurrentIndex((box.currentIndex() + 1) % box.count())


@pytest.mark.parametrize(
    "change", [_sky_drag, _ground_drag, _projection, _mask, _remove_panel, _undo, _resolution]
)
def test_no_blank_view_after(rig: _Rig, change: Callable[[_Rig], None]) -> None:
    before = rig.open()
    rig.pause()
    change(rig)
    rig.window._preview()  # some changes start a preview by themselves
    rig.running()
    assert rig.view.frame is before and rig.view.held is not None
    rig.resume()
    assert None not in rig.shown
    assert rig.view.frame is not before and rig.view.held is None
    assert rig.title == "Preview"


def _open_other(rig: _Rig) -> None:
    rig.window._set_project(replace(rig.project, guides=()), None)


def _other_layer(rig: _Rig) -> None:
    rig.window.layer_box.setCurrentIndex(rig.window.layer_box.findText("Sky"))


def _remove_all(rig: _Rig) -> None:
    for _ in range(3):
        rig.window.panels.selectRow(0)
        rig.window._remove()


@pytest.mark.parametrize("change", [_open_other, _other_layer, _remove_all])
@pytest.mark.parametrize("held", [False, True])
def test_blank_view_after(rig: _Rig, change: Callable[[_Rig], None], held: bool) -> None:
    rig.open()
    if held:
        _mask(rig)
        assert rig.view.held == "old"
    change(rig)
    assert rig.view.frame is None and rig.view.held is None
    assert rig.title == "Preview"


def test_titles(rig: _Rig) -> None:
    rig.open()
    _mask(rig)  # Composition starts no preview by itself
    assert rig.view.held == "old" and rig.title == "Outdated"
    rig.window._preview()
    assert rig.title == "Updating, previous settings shown"
    rig.idle()
    assert rig.title == "Preview"
    rig.pause()
    _drag(rig.view)
    assert rig.view.held == "right" and rig.title == "Updating"


def test_a_dragged_picture_skips_coarse_pictures(rig: _Rig) -> None:
    before = rig.open()
    rig.pause()
    _drag(rig.view)
    coarse = rig.proxy(scene=False)
    rig.until(lambda: rig.window._preview_state.frame is coarse)
    assert rig.view.frame is before and rig.title == "Updating"
    assert not rig.window.overlap_check.isEnabled()
    fine = rig.proxy(scene=True)
    rig.until(lambda: rig.view.frame is fine)
    assert rig.view.held is None and rig.title == "Preview"


def test_an_old_picture_takes_the_first_coarse_one(rig: _Rig) -> None:
    rig.open()
    rig.pause()
    _projection(rig)
    rig.window._preview()
    coarse = rig.proxy(scene=False)
    rig.until(lambda: rig.view.frame is coarse)
    assert rig.view.held is None


def test_the_cpu_viewport_takes_the_first_coarse_picture(cpu_rig: _Rig) -> None:
    rig = cpu_rig
    before = rig.open()
    rig.pause()
    center = (rig.project.render.center[0] + 1.0, rig.project.render.center[1])
    rig.view.grid_dragged.emit(replace(rig.project.render, center=center))
    assert rig.view.frame is before and rig.title == "Updating"
    coarse = rig.proxy(scene=False)
    rig.until(lambda: rig.view.frame is coarse)
    assert None not in rig.shown


def test_export_crop_grid_and_overlap_stay_off_while_held(rig: _Rig) -> None:
    rig.open("Sky")
    window = rig.window
    assert window.edit_crop_button.isEnabled() and window.use_preview_grid_button.isEnabled()
    rig.error = ValueError("The panels do not overlap.")
    _projection(rig)
    window._preview()
    rig.idle()
    assert rig.view.held == "old"
    assert not window.edit_crop_button.isEnabled()
    assert not window.use_preview_grid_button.isEnabled()
    assert not window.overlap_check.isEnabled()
    assert window._preview_state.frame is None
    assert not window._photo_preview_ready()


def test_failure_and_cancellation_keep_an_outdated_picture(rig: _Rig) -> None:
    before = rig.open()
    rig.pause()
    _drag(rig.view)
    rig.running()
    rig.window._cancel()
    rig.idle()
    assert rig.view.frame is before and rig.title == "Outdated"
    assert rig.window.status.text() == "Preview cancelled."
    rig.error = ValueError("The panels do not overlap.")
    rig.window._preview()
    assert rig.title == "Updating"
    rig.resume()
    assert rig.view.frame is before and rig.title == "Outdated"
    assert "The panels do not overlap." in rig.window.status.text()
    assert None not in rig.shown


def test_a_change_after_a_failure_makes_the_picture_old(rig: _Rig) -> None:
    rig.open()
    rig.error = ValueError("The panels do not overlap.")
    _drag(rig.view)
    rig.idle()
    assert rig.view.held == "right"
    _mask(rig)
    assert rig.view.held == "old"
    rig.window.undo_action.trigger()
    assert rig.view.held == "right"


def test_picture_waits_for_the_end_of_a_drag(rig: _Rig) -> None:
    before = rig.open()
    rig.pause()
    _drag(rig.view)
    rig.running()
    _drag(rig.view, release=False)
    fine = rig.proxy(scene=True)
    rig.until(lambda: rig.window._preview_state.frame is fine)
    assert rig.view.frame is before and rig.view.dragging
    rig.view.cancel_sky_drag()
    assert rig.view.frame is fine  # shown when nothing moved

    _drag(rig.view, release=False)
    rig.resume()  # the finished preview waits as well
    assert rig.view.frame is fine and rig.view.dragging
    rig.pause()
    center = rig.view.image_rect().center().toPoint() + MOVE
    left, plain = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
    QTest.mouseRelease(rig.view.canvas, left, plain, center)
    assert rig.view.frame is fine and rig.view.held == "right"  # dropped, no jump back
    rig.resume()
    assert rig.view.frame is not fine


def test_a_drag_during_a_running_preview_drops_the_waiting_picture(rig: _Rig) -> None:
    before = rig.open()
    rig.pause()
    _drag(rig.view)
    first = rig.running()
    _drag(rig.view, release=False)
    fine = rig.proxy(scene=True)
    rig.until(lambda: rig.window._preview_state.frame is fine)
    center = rig.view.image_rect().center().toPoint() + MOVE
    left, plain = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
    QTest.mouseRelease(rig.view.canvas, left, plain, center)
    assert first.cancellation_requested and rig.title == "Updating"
    rig.until(lambda: len(rig.jobs) == 2)
    assert rig.view.frame is before and fine not in rig.shown
    rig.resume()


def test_a_second_drag_starts_from_the_first_and_cancels_the_running_preview(rig: _Rig) -> None:
    rig.open()
    rig.pause()
    _drag(rig.view)
    first, once = rig.running(), rig.window.project.render
    assert rig.view._sky_grid == once
    _drag(rig.view)
    assert first.cancellation_requested
    rig.until(lambda: len(rig.jobs) == 2)
    twice = rig.window.project.render
    start, one, two = (grid.center[0] for grid in (rig.project.render, once, twice))
    step = (one - start + 180.0) % 360.0 - 180.0
    # About as far again; nearer to the pole the same drag turns the center a little more.
    assert (two - one + 180.0) % 360.0 - 180.0 == pytest.approx(step, rel=0.2)
    rig.resume()
    assert None not in rig.shown


def _stopping(rig: _Rig, monkeypatch: pytest.MonkeyPatch) -> Any:
    """Two sky drags whose cancelled preview does not end before the gate opens."""
    from astromosaic.ui.mosaic_job import PreviewJob

    def perform(job: PreviewJob, context: JobContext) -> PreviewResult:
        rig.jobs.append(job)
        assert rig.gate.wait(10)
        context.check_cancelled()
        return PreviewResult(rig.frame(job.project), fitted_grid=job.project.render)

    monkeypatch.setattr(PreviewJob, "perform", perform)
    rig.open()
    rig.pause()
    _drag(rig.view)
    job, once = rig.running(), rig.window.project.render
    _drag(rig.view)
    assert job.cancellation_requested and rig.window.job is job
    return once


def test_a_third_drag_continues_from_the_second(rig: _Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    once = _stopping(rig, monkeypatch)
    _drag(rig.view)
    assert rig.view.held == "right" and rig.title == "Updating"
    rig.resume()
    start, one, last = (
        grid.center[0] for grid in (rig.project.render, once, rig.window.project.render)
    )
    step = (one - start + 180.0) % 360.0 - 180.0
    assert (last - one + 180.0) % 360.0 - 180.0 == pytest.approx(2 * step, rel=0.2)
    assert rig.jobs[-1].project == rig.window.project and None not in rig.shown


def test_undo_takes_back_a_drag_that_waits(rig: _Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    once = _stopping(rig, monkeypatch)
    rig.window.undo_action.trigger()
    rig.resume()
    assert rig.window.project.render == once and rig.window.redo_action.isEnabled()
    assert rig.jobs[-1].project == rig.window.project and rig.title == "Preview"


def test_a_projection_chosen_after_a_drag_stays(rig: _Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    once = _stopping(rig, monkeypatch)
    changed = replace(rig.window.project.render, projection="CAR")
    rig.window._preview_settings_changed(replace(rig.window.project, render=changed))
    rig.resume()
    rig.until(lambda: rig.title == "Preview")
    render = rig.window.project.render
    assert render.projection == "CAR" and render.center != once.center


def test_a_declined_close_keeps_the_drag_and_its_title(
    rig: _Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    once = _stopping(rig, monkeypatch)
    monkeypatch.setattr(rig.window, "_confirm_discard", lambda: False)
    rig.window.close()
    rig.resume()
    rig.until(lambda: rig.title == "Outdated")  # the window asks after the job has ended
    assert rig.window.isVisible() and not rig.window._close_after_job
    assert rig.window.project.render != once
    monkeypatch.undo()


def test_a_sky_and_a_ground_drag_are_both_kept(rig: _Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    once = _stopping(rig, monkeypatch)
    _ground_drag(rig)
    assert rig.view.held == "right"
    rig.resume()
    assert rig.window.project.render != once
    assert rig.jobs[-1].project == rig.window.project


def test_undo_during_a_rebuild_shows_the_current_settings(rig: _Rig) -> None:
    before = rig.open()
    rig.pause()
    _drag(rig.view)
    dragged = rig.running()
    rig.window.undo_action.trigger()
    assert dragged.cancellation_requested and rig.view.held == "old"
    assert rig.title == "Outdated"
    rig.idle()
    rig.window._preview()
    rig.resume()
    assert rig.jobs[-1].project == rig.project
    assert rig.view.frame is not before and rig.view.held is None


def test_a_lost_scene_of_another_layer_view_is_rebuilt(rig: _Rig) -> None:
    before = rig.open()
    rig.window.layer_view_bar.select("ground")
    rig.pause()
    assert rig.gl is not None
    rig.gl.scene_lost.emit("test")
    job = rig.running()
    assert rig.view.frame is before and rig.view.held == "old"
    assert job.request.selection.view == "ground"
    rig.resume()
    assert rig.view.held is None and None not in rig.shown


def test_a_cancelled_crop_shows_the_stored_preview(rig: _Rig) -> None:
    before = rig.open("Sky")
    rig.pause()
    rig.window._start_crop()
    rig.running()
    assert rig.view.frame is before and rig.view.held == "old"  # the full grid is not shown yet
    rig.window._cancel()
    rig.idle()
    assert rig.view.frame is before and rig.view.held is None
    assert None not in rig.shown
