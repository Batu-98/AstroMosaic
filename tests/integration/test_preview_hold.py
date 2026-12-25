"""The preview keeps its picture while a new one is built."""

import os
from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any, cast

import numpy as np
import pytest

from astromosaic.alignment.ground_offset import GroundOffset
from astromosaic.core import Region
from astromosaic.display import DisplayFrame
from astromosaic.geometry.outline import DetectorOutline
from astromosaic.pipeline.gpu_scene import GpuDetail
from astromosaic.pipeline.mosaic import RenderSpec

pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, QPointF, Qt, Signal
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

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
    gpu_resources = None

    def __init__(self) -> None:
        super().__init__()
        self.view: object = None  # the analytic view; None shows the scene's own grid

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
