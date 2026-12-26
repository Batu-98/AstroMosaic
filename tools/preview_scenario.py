"""Run a scripted Sky + Ground preview scenario in the real ProjectWindow."""

from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes
import json
import multiprocessing
import os
import signal
import sys
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from time import perf_counter, sleep
from typing import Any

_OPEN_TIMEOUT_S = 900.0
_STEP_TIMEOUT_S = 300.0
_CPU_PREVIEW_TIMEOUT_S = 900.0  # large sets take minutes without the GPU
_POLL_SLEEP_S = 0.002
_MEM_SAMPLE_S = 0.5
_PAN_STEP_PX = 8.0
_PAN_INTERVAL_S = 0.016
_PAN_REVERSE_FRAMES = 20
_CHECKED_ORIGINS = ("computed", "memory", "disk")
_ALL_STEP_NAMES = ("cell-mask", "gap-model", "edge-strips", "ground-tone")


@dataclass(slots=True)
class _CheckResult:
    status: str
    name: str
    value: object
    limit: str


@dataclass(slots=True)
class _JobRecord:
    name: str
    start_s: float
    end_s: float | None = None
    is_preview: bool = False
    finished_with_result: bool = False
    steps: Any = None

    @property
    def duration_s(self) -> float | None:
        if self.end_s is None:
            return None
        return self.end_s - self.start_s


@dataclass(slots=True)
class _StepData:
    name: str
    seconds: float = 0.0
    blank_ms: float = 0.0
    first_picture_s: float | None = None
    last_preview_end_s: float | None = None
    set_panels_calls: int = 0
    counts: dict[str, dict[str, int]] = field(default_factory=dict)
    picture: str = ""  # digest of the shown frame, to compare two runs
    jobs: list[dict[str, object]] = field(default_factory=list)
    pan_p95_ms: float | str | None = None


class _ProcessMemoryCounters(ctypes.Structure):
    _fields_ = [
        ("cb", ctypes.wintypes.DWORD),
        ("PageFaultCount", ctypes.wintypes.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


def _working_set_bytes(pid: int) -> int:
    if sys.platform != "win32":
        return 0
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    process_query = 0x0400 | 0x0010  # PROCESS_QUERY_INFORMATION | PROCESS_VM_READ
    handle = kernel32.OpenProcess(process_query, False, pid)
    if not handle:
        return 0
    try:
        counters = _ProcessMemoryCounters()
        counters.cb = ctypes.sizeof(counters)
        ok = kernel32.K32GetProcessMemoryInfo(
            handle,
            ctypes.byref(counters),
            counters.cb,
        )
        return int(counters.WorkingSetSize) if ok else 0
    finally:
        kernel32.CloseHandle(handle)


def _pid_running(pid: int) -> bool:
    if sys.platform == "win32":
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        process_query = 0x1000  # PROCESS_QUERY_LIMITED_INFORMATION
        handle = kernel32.OpenProcess(process_query, False, pid)
        if not handle:
            return False
        try:
            exit_code = ctypes.wintypes.DWORD()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return False
            return int(exit_code.value) == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def _step_origin_count(steps: Any, step: str, origin: str) -> int:
    if steps is None:
        return 0
    return int(steps.of(step, origin))


def _picture_digest(frame: Any) -> str:
    return "" if frame is None else sha256(frame.rgba.tobytes()).hexdigest()


def _summarize_counts(records: list[_JobRecord]) -> dict[str, dict[str, int]]:
    totals: dict[str, dict[str, int]] = {
        step: {origin: 0 for origin in _CHECKED_ORIGINS} for step in _ALL_STEP_NAMES
    }
    for record in records:
        if not record.is_preview or record.steps is None:
            continue
        for step in _ALL_STEP_NAMES:
            for origin in _CHECKED_ORIGINS:
                totals[step][origin] += _step_origin_count(record.steps, step, origin)
    return totals


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path, help="Saved Sky + Ground .astromosaic project.")
    parser.add_argument("--cpu", action="store_true", help="Disable GPU preview acceleration.")
    parser.add_argument(
        "--worker",
        choices=("off",),
        default=None,
        help="Optional preview worker mode ('off' sets ASTROMOSAIC_PREVIEW_WORKER=off).",
    )
    parser.add_argument(
        "--store",
        type=Path,
        default=None,
        help="Directory for ASTROMOSAIC_STEP_STORE (defaults to <run>/steps).",
    )
    parser.add_argument("--json", dest="json_path", type=Path, default=None, help="JSON output.")
    parser.add_argument(
        "--acceptance",
        action="store_true",
        help="Record extra acceptance timings, pan latency, set_panels calls and peak memory.",
    )
    return parser.parse_args(argv)


def _run(args: argparse.Namespace) -> int:
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    os.environ.pop("QT_QPA_PLATFORM", None)
    if args.worker == "off":
        os.environ["ASTROMOSAIC_PREVIEW_WORKER"] = "off"

    run_dir = (
        Path("output/preview_scenario")
        / f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-{os.getpid()}"
    )
    run_dir.mkdir(parents=True, exist_ok=True)
    store_dir = (args.store if args.store is not None else run_dir / "steps").resolve()
    store_dir.mkdir(parents=True, exist_ok=True)
    os.environ["ASTROMOSAIC_STEP_STORE"] = str(store_dir)

    import numpy as np
    from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QSettings, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

    from astromosaic.core.masks import FOREGROUND, SKY, SourceMask  # type: ignore[import-untyped]
    from astromosaic.storage.project import load_project, save_project  # type: ignore[import-untyped]
    from astromosaic.ui.gpu_mosaic import GpuMosaicCompositor  # type: ignore[import-untyped]
    from astromosaic.ui.main_thread_gc import (  # type: ignore[import-untyped]
        MainThreadGarbageCollector,
    )
    from astromosaic.ui.mosaic_job import PreviewJob  # type: ignore[import-untyped]
    from astromosaic.ui.project_window import ProjectWindow  # type: ignore[import-untyped]

    def _patch_dialogs() -> None:
        def _blocked_exec(self: QDialog) -> int:
            print(f"DIALOG {type(self).__name__} title={self.windowTitle()!r}")
            return int(QDialog.DialogCode.Rejected)

        def _make_box_stub(name: str, result: object) -> Callable[..., object]:
            def _stub(*_args: object, **_kwargs: object) -> object:
                title = _args[1] if len(_args) > 1 else ""
                print(f"MESSAGEBOX {name} title={title!r}")
                return result

            return _stub

        QDialog.exec = _blocked_exec  # type: ignore[method-assign]
        ok = QMessageBox.StandardButton.Ok
        no = QMessageBox.StandardButton.No
        QMessageBox.information = _make_box_stub("information", ok)  # type: ignore[assignment]
        QMessageBox.warning = _make_box_stub("warning", ok)  # type: ignore[assignment]
        QMessageBox.critical = _make_box_stub("critical", ok)  # type: ignore[assignment]
        QMessageBox.question = _make_box_stub("question", no)  # type: ignore[assignment]
        QMessageBox.about = _make_box_stub("about", None)  # type: ignore[assignment]
        QMessageBox.aboutQt = _make_box_stub("aboutQt", None)  # type: ignore[assignment]

    def _idle(window: ProjectWindow) -> bool:
        jobs_none = (
            window.job is None
            and window._inspection_job is None
            and window._thumbnail_job is None
            and window._detail_job is None
            and window._scene_detail_job is None
            and window._enhancement_status_job is None
        )
        timers_idle = (
            not window._preview_timer.isActive()
            and not window._settings_preview_timer.isActive()
            and not window._detail_timer.isActive()
        )
        return jobs_none and timers_idle

    def _dual_label_indices(project: Any) -> list[int]:
        indices: list[int] = []
        for idx, panel in enumerate(project.panels):
            mask = panel.source_mask
            if mask is None:
                continue
            labels = mask.labels
            if SKY in labels and FOREGROUND in labels:
                indices.append(idx)
        return indices

    def _flip_touching_sky_cell(mask: SourceMask) -> SourceMask | None:
        grid = mask.grid().copy()
        sky = grid == SKY
        fg = grid == FOREGROUND
        touching = np.zeros_like(fg)
        touching[1:] |= fg[:-1]
        touching[:-1] |= fg[1:]
        touching[:, 1:] |= fg[:, :-1]
        touching[:, :-1] |= fg[:, 1:]
        candidates = np.argwhere(sky & touching)
        if candidates.size == 0:
            return None
        row, col = int(candidates[0, 0]), int(candidates[0, 1])
        grid[row, col] = FOREGROUND
        return SourceMask(mask.source_size, grid.tobytes())

    class _PaintWatcher(QObject):
        def __init__(self, parent: QObject | None = None) -> None:
            super().__init__(parent)
            self.pending_start: float | None = None
            self.latencies_ms: list[float] = []
            self._connected_gl: Any = None
            self._watched_canvas: Any = None

        def attach(self, canvas: Any) -> None:
            if canvas is self._watched_canvas:
                return
            if self._watched_canvas is not None:
                try:
                    self._watched_canvas.removeEventFilter(self)
                except RuntimeError:
                    pass
            if self._connected_gl is not None:
                try:
                    self._connected_gl.frameSwapped.disconnect(self._on_paint)
                except (RuntimeError, TypeError):
                    pass
                self._connected_gl = None
            self._watched_canvas = canvas
            if hasattr(canvas, "frameSwapped"):
                canvas.frameSwapped.connect(self._on_paint)
                self._connected_gl = canvas
            else:
                canvas.installEventFilter(self)

        def _on_paint(self) -> None:
            if self.pending_start is not None:
                self.latencies_ms.append((perf_counter() - self.pending_start) * 1000.0)
                self.pending_start = None

        def eventFilter(self, watched: QObject, event: QEvent) -> bool:
            if watched is self._watched_canvas and event.type() == QEvent.Type.Paint:
                self._on_paint()
            return False

    class _Runner:
        def __init__(self, app: QApplication, window: ProjectWindow) -> None:
            self.app = app
            self.window = window
            self.started_at = perf_counter()
            self.checks: list[_CheckResult] = []
            self.steps: list[_StepData] = []
            self.measures: dict[str, object] = {}
            self.first_frame_shown = False
            self.peak_rss_bytes = 0
            self.peak_step = ""
            self._step_name = ""
            self._last_mem_sample = 0.0
            self._set_panels_calls = 0
            self._step_jobs: list[_JobRecord] = []
            self._all_jobs: list[_JobRecord] = []
            self._step_start_s = self.started_at
            self._step_base_frame: Any = None
            self._step_first_picture_s: float | None = None
            self._step_last_preview_end_s: float | None = None
            self._paint_watcher = _PaintWatcher(app)

        def install_compositor_hook(self) -> None:
            original = GpuMosaicCompositor.set_panels

            def _wrapped_set_panels(compositor: Any, panels: Any) -> None:
                self._set_panels_calls += 1
                original(compositor, panels)

            GpuMosaicCompositor.set_panels = _wrapped_set_panels

        def wrap_window(self, window: ProjectWindow) -> None:
            self.window = window
            original_launch = window._launch_job

            def _wrapped_launch(job: Any, message: str) -> None:
                record = _JobRecord(
                    name=type(job).__name__,
                    start_s=perf_counter(),
                    is_preview=isinstance(job, PreviewJob),
                )
                self._all_jobs.append(record)
                self._step_jobs.append(record)

                def _on_finished() -> None:
                    now = perf_counter()
                    record.end_s = now
                    result = getattr(job, "result", None)
                    record.finished_with_result = result is not None
                    if record.is_preview:
                        record.steps = getattr(result, "steps", None)
                        self._step_last_preview_end_s = now - self._step_start_s

                job.finished.connect(_on_finished)
                original_launch(job, message)

            window._launch_job = _wrapped_launch

        def begin_step(self, name: str) -> _StepData:
            self._step_name = name
            self._step_jobs = []
            self._step_start_s = perf_counter()
            self._step_base_frame = self.window.viewport.frame
            self._step_first_picture_s = None
            self._step_last_preview_end_s = None
            self._set_panels_calls = 0
            return _StepData(name=name)

        def end_step(self, step: _StepData, blank_ms: float) -> None:
            step.seconds = perf_counter() - self._step_start_s
            step.blank_ms = blank_ms
            step.first_picture_s = self._step_first_picture_s
            step.last_preview_end_s = self._step_last_preview_end_s
            step.set_panels_calls = self._set_panels_calls
            step.counts = _summarize_counts(self._step_jobs)
            step.picture = _picture_digest(self.window.viewport.frame)
            if args.acceptance:
                self.measures[f"{step.name}.first_picture_s"] = (
                    round(step.first_picture_s, 4) if step.first_picture_s is not None else "none"
                )
                self.measures[f"{step.name}.last_preview_end_s"] = (
                    round(step.last_preview_end_s, 4)
                    if step.last_preview_end_s is not None
                    else "none"
                )
                self.measures[f"{step.name}.set_panels_calls"] = step.set_panels_calls
                if step.name == "open":
                    step.jobs = [
                        {
                            "class": r.name,
                            "start_s": round(r.start_s - self._step_start_s, 4),
                            "duration_s": round(r.duration_s, 4)
                            if r.duration_s is not None
                            else None,
                        }
                        for r in self._step_jobs
                    ]
                    self.measures["open.jobs"] = json.dumps(step.jobs)
            self.steps.append(step)

        def _sample_memory(self, now: float) -> None:
            if not args.acceptance:
                return
            if now - self._last_mem_sample < _MEM_SAMPLE_S:
                return
            self._last_mem_sample = now
            total = _working_set_bytes(os.getpid())
            for child in multiprocessing.active_children():
                if child.pid is not None:
                    total += _working_set_bytes(child.pid)
            if total > self.peak_rss_bytes:
                self.peak_rss_bytes = total
                self.peak_step = self._step_name

        def wait(
            self,
            condition: Callable[[], bool],
            seconds: float,
            step_name: str,
            *,
            pan_during_wait: bool = False,
        ) -> tuple[bool, float, list[float]]:
            deadline = perf_counter() + seconds
            last = perf_counter()
            blank_ms = 0.0
            pan_latencies: list[float] = []
            last_pan_at = 0.0
            pan_count = 0
            pan_direction = 1.0
            if pan_during_wait:
                self._paint_watcher.latencies_ms.clear()
                self._paint_watcher.pending_start = None
                self._paint_watcher.attach(self.window.viewport.canvas)

            while True:
                self.app.processEvents()
                now = perf_counter()
                elapsed = now - last
                last = now
                frame = self.window.viewport.frame
                if frame is not None:
                    if not self.first_frame_shown:
                        self.first_frame_shown = True
                    if self._step_first_picture_s is None and frame is not self._step_base_frame:
                        self._step_first_picture_s = now - self._step_start_s
                elif self.first_frame_shown:
                    blank_ms += elapsed * 1000.0
                self._sample_memory(now)

                if (
                    pan_during_wait
                    and frame is not None
                    and isinstance(self.window.job, PreviewJob)
                ):
                    if (
                        self._paint_watcher.pending_start is None
                        and now - last_pan_at >= _PAN_INTERVAL_S
                    ):
                        last_pan_at = now
                        self.window.viewport._pan += QPointF(_PAN_STEP_PX * pan_direction, 0.0)
                        pan_count += 1
                        if pan_count % _PAN_REVERSE_FRAMES == 0:
                            pan_direction = -pan_direction
                        self._paint_watcher.pending_start = now
                        self.window.viewport.canvas.update()

                if condition():
                    if pan_during_wait:
                        pan_latencies = list(self._paint_watcher.latencies_ms)
                    return True, blank_ms, pan_latencies
                if now >= deadline:
                    self.record(
                        "FAIL",
                        f"{step_name}.timeout",
                        f">{seconds:.0f}s",
                        f"<={seconds:.0f}s",
                    )
                    if pan_during_wait:
                        pan_latencies = list(self._paint_watcher.latencies_ms)
                    return False, blank_ms, pan_latencies
                sleep(_POLL_SLEEP_S)

        def record(self, status: str, name: str, value: object, limit: str) -> None:
            self.checks.append(_CheckResult(status, name, value, limit))
            print(f"{status} {name} {value} {limit}")

        def check_eq(self, name: str, value: int | float, expected: int | float) -> None:
            status = "PASS" if value == expected else "FAIL"
            self.record(status, name, value, f"=={expected}")

        def preview_finished_count(self) -> int:
            return sum(1 for r in self._step_jobs if r.is_preview and r.end_s is not None)

        def select_composition_and_preview(
            self, step_name: str, timeout: float
        ) -> tuple[bool, float]:
            blank_ms = 0.0
            ok, b, _ = self.wait(lambda: _idle(self.window), timeout, step_name)
            blank_ms += b
            if not ok:
                return False, blank_ms
            layer_box = self.window.layer_box
            index = layer_box.findData("composition")
            if index >= 0:
                layer_box.setCurrentIndex(index)
            ok, b, _ = self.wait(lambda: _idle(self.window), timeout, step_name)
            blank_ms += b
            if not ok:
                return False, blank_ms
            if self.window.viewport.frame is None:
                self.window.preview_button.click()
                ok, b, _ = self.wait(lambda: _idle(self.window), timeout, step_name)
                blank_ms += b
                if not ok:
                    return False, blank_ms
            return True, blank_ms

        def close_window(self, timeout: float = 60.0) -> None:
            window = self.window
            window._saved = window.project
            window.close()
            self.wait(lambda: not window.isVisible(), timeout, "close")

    source_project = load_project(args.project)
    copy_name = (
        args.project.name
        if args.project.suffix.lower() == ".astromosaic"
        else f"{args.project.name}.astromosaic"
    )
    copy_path = run_dir / copy_name
    save_project(copy_path, source_project, replace_existing=True)

    _patch_dialogs()
    app = QApplication.instance() or QApplication(sys.argv[:1])
    assert isinstance(app, QApplication)
    app.setQuitOnLastWindowClosed(False)
    collector = MainThreadGarbageCollector(app)
    preferences = QSettings(str(run_dir / "preferences.ini"), QSettings.Format.IniFormat)
    secondary = next((screen for screen in app.screens() if screen != app.primaryScreen()), None)

    window = ProjectWindow(use_gpu=not args.cpu, preferences=preferences)
    runner = _Runner(app, window)
    if args.acceptance:
        runner.install_compositor_hook()
    runner.wrap_window(window)
    window.show_workspace(secondary)

    try:
        # 1. open
        step = runner.begin_step("open")
        window._open_project(copy_path)
        ok, blank_ms = runner.select_composition_and_preview("open", _OPEN_TIMEOUT_S)
        runner.end_step(step, blank_ms)
        if ok:
            expected_masks = len(_dual_label_indices(window.project))
            runner.check_eq(
                "open.cell-mask",
                step.counts["cell-mask"]["computed"],
                expected_masks,
            )

        # 2. turn
        step = runner.begin_step("turn")
        blank_ms = 0.0
        use_cpu_turn = args.cpu
        if not use_cpu_turn:
            window.layer_view_bar.select_drag_target("panorama")
            window.viewport.set_drag_target("panorama")
            if not window.viewport.can_drag_sky:
                runner.record("FAIL", "turn.draggable", False, "==True")
                use_cpu_turn = True
            else:
                canvas = window.viewport.canvas
                rect = window.viewport.image_rect()
                center = rect.center().toPoint()
                dx = max(1, int(rect.width() * 0.25))
                QTest.mousePress(
                    canvas,
                    Qt.MouseButton.LeftButton,
                    Qt.KeyboardModifier.NoModifier,
                    center,
                )
                end_pt = center
                for i in range(1, 11):
                    end_pt = QPoint(center.x() + int(dx * i / 10), center.y())
                    QTest.mouseMove(canvas, end_pt)
                    app.processEvents()
                QTest.mouseRelease(
                    canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, end_pt
                )
        if use_cpu_turn:
            render = window.project.render
            moved = replace(render, center=((render.center[0] + 5.0) % 360.0, render.center[1]))
            window.viewport.grid_dragged.emit(moved)
        ok, b, pan_latencies = runner.wait(
            lambda: runner.preview_finished_count() >= 1 and _idle(window),
            _STEP_TIMEOUT_S,
            "turn",
            pan_during_wait=args.acceptance,
        )
        blank_ms += b
        if args.acceptance:
            if pan_latencies:
                samples = np.asarray(pan_latencies, dtype=np.float64)
                p95 = round(float(np.percentile(samples, 95)), 2)
                step.pan_p95_ms = p95
                runner.measures["turn.pan_p95_ms"] = p95
            else:
                step.pan_p95_ms = "none"
                runner.measures["turn.pan_p95_ms"] = "none"
        runner.end_step(step, blank_ms)
        if ok:
            runner.check_eq("turn.blank_ms", round(blank_ms, 2), 0)
            for name in _ALL_STEP_NAMES:
                runner.check_eq(f"turn.{name}", step.counts[name]["computed"], 0)

        # 3. projection
        step = runner.begin_step("projection")
        project = window.project
        next_proj = "ZEA" if project.render.projection == "CAR" else "CAR"
        updated = replace(project, render=replace(project.render, projection=next_proj))
        window._commit_project(updated, "Scenario")
        window._refresh(window.panels.currentIndex().row())
        window._preview()
        ok, blank_ms, _ = runner.wait(
            lambda: runner.preview_finished_count() >= 1 and _idle(window),
            _STEP_TIMEOUT_S,
            "projection",
        )
        runner.end_step(step, blank_ms)
        if ok:
            runner.check_eq("projection.blank_ms", round(blank_ms, 2), 0)
            for name in _ALL_STEP_NAMES:
                runner.check_eq(f"projection.{name}", step.counts[name]["computed"], 0)

        # 4. mask
        step = runner.begin_step("mask")
        dual = _dual_label_indices(window.project)
        flipped_ok = False
        if dual:
            target_idx = dual[0]
            panel = window.project.panels[target_idx]
            assert panel.source_mask is not None
            new_mask = _flip_touching_sky_cell(panel.source_mask)
            if new_mask is not None:
                panels = list(window.project.panels)
                panels[target_idx] = replace(panel, source_mask=new_mask)
                changed = replace(window.project, panels=tuple(panels))
                if changed.ground_solution is not None:
                    # A new mask asks for a new ground alignment. Keep the old placements as
                    # its stand-in, so that the step measures the preview and not Align.
                    solution = replace(
                        changed.ground_solution, sources_key=changed.ground_sources_key()
                    )
                    changed = replace(changed, ground_solution=solution)
                window._commit_project(changed, "Scenario")
                window._refresh(window.panels.currentIndex().row())
                window._preview()
                flipped_ok = True
        if not flipped_ok:
            runner.end_step(step, 0.0)
            runner.record("FAIL", "mask.target", "none", "touching SKY/FOREGROUND cell")
        else:
            ok, blank_ms, _ = runner.wait(
                lambda: runner.preview_finished_count() >= 1 and _idle(window),
                _STEP_TIMEOUT_S,
                "mask",
            )
            runner.end_step(step, blank_ms)
            if ok:
                runner.check_eq("mask.blank_ms", round(blank_ms, 2), 0)
                runner.check_eq("mask.cell-mask", step.counts["cell-mask"]["computed"], 1)

        # 5. gpu
        step = runner.begin_step("gpu")
        if args.cpu or not window.viewport.shows_layered_scene():
            reason = "cpu" if args.cpu else "no-layered-scene"
            runner.end_step(step, 0.0)
            runner.record("SKIP", "gpu", reason, "-")
        else:
            window.layer_view_bar.select("ground")
            for _ in range(5):
                app.processEvents()
            gl = window.viewport.gpu_view
            if gl is None:
                runner.end_step(step, 0.0)
                runner.record("FAIL", "gpu.view", "None", "active OpenGL view")
            else:
                gl._disable_scene("scenario")
                ok, blank_ms, _ = runner.wait(
                    lambda: runner.preview_finished_count() >= 1 and _idle(window),
                    _CPU_PREVIEW_TIMEOUT_S,
                    "gpu",
                )
                runner.end_step(step, blank_ms)
                if ok:
                    runner.check_eq("gpu.blank_ms", round(blank_ms, 2), 0)
                    runner.check_eq("gpu.preview", runner.preview_finished_count(), 1)
                    # A failed preview also ends; only a finished one replaces the kept picture.
                    outdated = window.preview_title.text() == "Outdated"
                    runner.check_eq("gpu.outdated", int(outdated), 0)

        # 6. reopen
        step = runner.begin_step("reopen")
        runner.close_window()
        window = ProjectWindow(use_gpu=not args.cpu, preferences=preferences)
        runner.wrap_window(window)
        window.show_workspace(secondary)
        window._open_project(copy_path)
        ok, blank_ms = runner.select_composition_and_preview("reopen", _STEP_TIMEOUT_S)
        runner.end_step(step, blank_ms)
        if ok:
            runner.check_eq("reopen.cell-mask", step.counts["cell-mask"]["computed"], 0)
            runner.check_eq("reopen.gap-model", step.counts["gap-model"]["computed"], 0)
            runner.check_eq("reopen.ground-tone", step.counts["ground-tone"]["computed"], 0)

        # 7. worker
        step = runner.begin_step("worker")
        client = getattr(window, "_preview_client", None)
        pid = getattr(client, "pid", None) if client is not None else None
        if client is None or pid is None:
            runner.end_step(step, 0.0)
            runner.record("SKIP", "worker", "no-worker", "-")
        else:
            window._preview()
            warmup_end = perf_counter() + 0.5
            while perf_counter() < warmup_end:
                app.processEvents()
                sleep(_POLL_SLEEP_S)
            os.kill(int(pid), signal.SIGTERM)
            ok, blank_ms, _ = runner.wait(lambda: _idle(window), _STEP_TIMEOUT_S, "worker")
            finished_with_result = any(
                r.is_preview and r.finished_with_result for r in runner._step_jobs
            )
            current_client = getattr(window, "_preview_client", None)
            current_pid = (
                getattr(current_client, "pid", None) if current_client is not None else pid
            )
            runner.close_window()
            still_running = _pid_running(int(current_pid)) if current_pid is not None else False
            runner.end_step(step, blank_ms)
            if ok:
                runner.record(
                    "PASS" if finished_with_result else "FAIL",
                    "worker.result",
                    finished_with_result,
                    "==True",
                )
                runner.record(
                    "PASS" if not still_running else "FAIL",
                    "worker.exited",
                    not still_running,
                    "==True",
                )
    finally:
        if window.isVisible():
            runner.close_window()
        collector.stop()

    total_seconds = round(perf_counter() - runner.started_at, 2)
    if args.acceptance:
        runner.measures["peak_working_set_bytes"] = runner.peak_rss_bytes
        runner.measures["peak_step"] = runner.peak_step
        for key, value in runner.measures.items():
            print(f"MEASURE {key} {value}")

    passed = sum(1 for c in runner.checks if c.status == "PASS")
    failed = sum(1 for c in runner.checks if c.status == "FAIL")
    print(f"SUMMARY {passed} passed, {failed} failed, {total_seconds} s")

    if args.json_path is not None:
        args.json_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "checks": [
                {"status": c.status, "name": c.name, "value": c.value, "limit": c.limit}
                for c in runner.checks
            ],
            "steps": [
                {
                    "name": s.name,
                    "seconds": round(s.seconds, 4),
                    "blank_ms": round(s.blank_ms, 2),
                    "counts": s.counts,
                    "picture": s.picture,
                    **(
                        {
                            "first_picture_s": s.first_picture_s,
                            "last_preview_end_s": s.last_preview_end_s,
                            "set_panels_calls": s.set_panels_calls,
                            **({"jobs": s.jobs} if s.jobs else {}),
                            **({"pan_p95_ms": s.pan_p95_ms} if s.pan_p95_ms is not None else {}),
                        }
                        if args.acceptance
                        else {}
                    ),
                }
                for s in runner.steps
            ],
            "measures": runner.measures if args.acceptance else {},
            "summary": {"passed": passed, "failed": failed, "seconds": total_seconds},
        }
        args.json_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    return _run(_parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
