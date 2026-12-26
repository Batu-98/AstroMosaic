"""Measure pan, zoom and stretch in the real ProjectWindow on a saved Sky + Ground project.

Each movement waits for the frame before it, so a latency is the time from the input event to
the frame on screen (display sync included). ``paint`` is the time inside the canvas's paint.
"""

from __future__ import annotations

import argparse
import json
import multiprocessing
import os
import sys
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from time import perf_counter, sleep
from typing import Any

LIMIT_MS = 33.0
_FRAMES = 60


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--cpu", action="store_true", help="Use the CPU viewport.")
    parser.add_argument("--projections", default="CAR,ZEA")
    parser.add_argument("--layers", default="composition,sky")
    parser.add_argument("--window", default=None, help="Window size, such as 2560x1440.")
    parser.add_argument("--store", type=Path, default=Path("output/viewer_benchmark/steps"))
    parser.add_argument("--json", dest="json_path", type=Path, default=None)
    parser.add_argument("--profile", type=Path, default=None, help="Write a cProfile of the moves.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    args.store.mkdir(parents=True, exist_ok=True)
    os.environ["ASTROMOSAIC_STEP_STORE"] = str(args.store.resolve())
    run_dir = Path("output/viewer_benchmark") / f"{datetime.now():%Y%m%d-%H%M%S}-{os.getpid()}"
    run_dir.mkdir(parents=True)

    import cProfile

    import numpy as np
    from PySide6.QtCore import QEvent, QObject, QPointF, QSettings, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication

    from astromosaic.storage.project import load_project, save_project
    from astromosaic.ui.main_thread_gc import MainThreadGarbageCollector
    from astromosaic.ui.project_window import ProjectWindow

    profile = cProfile.Profile() if args.profile else None
    app = QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)
    collector = MainThreadGarbageCollector(app)
    second = next((s for s in app.screens() if s != app.primaryScreen()), None)
    source = load_project(args.project)
    rows: list[dict[str, Any]] = []

    class Paints(QObject):
        """Counts finished frames of the canvas and the time spent in its paint."""

        def __init__(self, canvas: Any) -> None:
            super().__init__()
            self.frames = 0
            self.paint_ms: list[float] = []
            self._canvas = canvas
            if hasattr(canvas, "frameSwapped"):
                original = canvas.paintGL

                def timed() -> None:
                    started = perf_counter()
                    original()
                    self.paint_ms.append((perf_counter() - started) * 1000)

                canvas.paintGL = timed
                canvas.frameSwapped.connect(self._count)
            else:
                original_event = canvas.paintEvent

                def timed_event(event: Any) -> None:
                    started = perf_counter()
                    original_event(event)
                    self.paint_ms.append((perf_counter() - started) * 1000)
                    self.frames += 1

                canvas.paintEvent = timed_event

        def _count(self) -> None:
            self.frames += 1

    def idle(window: Any) -> bool:
        jobs = ("job", "_inspection_job", "_thumbnail_job", "_detail_job", "_scene_detail_job")
        timers = ("_preview_timer", "_settings_preview_timer", "_detail_timer")
        return all(getattr(window, name) is None for name in jobs) and not any(
            getattr(window, name).isActive() for name in timers
        )

    def wait(ready: Callable[[], bool], seconds: float, what: str) -> None:
        limit = perf_counter() + seconds
        while not ready():
            app.processEvents()
            if perf_counter() > limit:
                raise SystemExit(f"Timed out: {what}")
            sleep(0.002)

    def settle(window: Any, seconds: float = 120.0) -> None:
        for _ in range(3):
            wait(lambda: idle(window), seconds, "idle")
            stop = perf_counter() + 0.25
            wait(lambda stop=stop: perf_counter() > stop, 5, "pause")

    def measure(label: str, paints: Paints, moves: list[Callable[[], None]]) -> None:
        latency: list[float] = []
        paints.paint_ms.clear()
        if profile:
            profile.enable()
        for move in moves:
            seen, started = paints.frames, perf_counter()
            move()
            while paints.frames == seen and perf_counter() - started < 5:
                app.processEvents()
            latency.append((perf_counter() - started) * 1000)
        if profile:
            profile.disable()
        p50, p95 = np.percentile(latency, (50, 95))
        paint50, paint95 = np.percentile(paints.paint_ms or [0.0], (50, 95))
        verdict = "ok  " if p95 <= LIMIT_MS else "SLOW"
        rows.append(
            {
                "step": label,
                "p50_ms": round(float(p50), 1),
                "p95_ms": round(float(p95), 1),
                "max_ms": round(max(latency), 1),
                "paint_p50_ms": round(float(paint50), 1),
                "paint_p95_ms": round(float(paint95), 1),
            }
        )
        print(
            f"{verdict} {label:34s} p50 {p50:6.1f}  p95 {p95:6.1f}  max {max(latency):6.1f}"
            f"  paint {paint50:6.1f} / {paint95:6.1f}",
            flush=True,
        )

    def drive(window: Any, prefix: str) -> None:
        view = window.viewport
        canvas = view.canvas
        paints = Paints(canvas)
        center = QPointF(canvas.width() / 2, canvas.height() / 2)
        kinds = QEvent.Type
        middle = Qt.MouseButton.MiddleButton
        none = Qt.MouseButton.NoButton
        at = [center]

        def send(kind: Any, button: Any, held: Any) -> None:
            position = canvas.mapToGlobal(at[0])
            plain = Qt.KeyboardModifier.NoModifier
            QApplication.sendEvent(canvas, QMouseEvent(kind, at[0], position, button, held, plain))

        def pan(label: str) -> None:
            send(kinds.MouseButtonPress, middle, middle)

            def move(index: int) -> None:
                sign = 1 if (index // 15) % 2 == 0 else -1
                at[0] = at[0] + QPointF(9.0 * sign, 4.0 * sign)
                send(kinds.MouseMove, none, middle)

            measure(label, paints, [lambda i=i: move(i) for i in range(_FRAMES)])
            send(kinds.MouseButtonRelease, middle, none)

        def physical() -> float:
            frame = view.frame
            width = view.image_rect().width() * canvas.devicePixelRatioF()
            return float(width / frame.output_size[0])

        def zoom(label: str, goal: float) -> None:
            steps = int(np.ceil(abs(np.log(goal / physical()) / np.log(1.2))))
            sign = 1 if goal > physical() else -1
            measure(label, paints, [lambda: view._zoom_at(sign, center)] * max(1, steps))

        def stretch(label: str) -> None:
            tone = view.tone_box.currentIndex()
            view.set_tone_index(0)  # the stretch slider belongs to the automatic tone
            settle(window)
            if view.midtones.isEnabled():
                start = view.midtones.value()
                values = [start + 1 + i % 20 for i in range(30)]
                measure(label, paints, [lambda v=v: view.midtones.setValue(v) for v in values])
                view.midtones.setValue(start)
            view.set_tone_index(tone)
            settle(window)

        view.fit()
        settle(window)
        pan(f"{prefix} pan fitted")
        view.fit()
        settle(window)
        zoom(f"{prefix} zoom in to 1:1", 1.0)
        pan(f"{prefix} pan 1:1, detail loading")
        settle(window)
        pan(f"{prefix} pan 1:1, settled")
        settle(window)
        stretch(f"{prefix} stretch at 1:1")
        zoom(f"{prefix} zoom in to 4:1", 4.0)
        settle(window)
        pan(f"{prefix} pan 4:1, settled")
        zoom(f"{prefix} zoom out", 0.2)
        view.fit()
        settle(window)
        stretch(f"{prefix} stretch")

    try:
        for projection in args.projections.split(","):
            path = run_dir / f"{projection}.astromosaic"
            render = replace(source.render, projection=projection)
            save_project(path, replace(source, render=render))
            settings = QSettings(str(run_dir / "p.ini"), QSettings.Format.IniFormat)
            window = ProjectWindow(use_gpu=not args.cpu, preferences=settings)
            window.show_workspace(second)
            if args.window:
                window.showNormal()
                window.resize(*(int(value) for value in args.window.split("x")))
            window._open_project(path)
            for layer in args.layers.split(","):
                settle(window, 900)
                index = window.layer_box.findData(layer)
                if index < 0:
                    print(f"SKIP {projection} {layer}: not offered")
                    continue
                window.layer_box.setCurrentIndex(index)
                settle(window, 900)
                started = perf_counter()
                if window.viewport.frame is None or window.viewport.held is not None:
                    window.preview_button.click()
                    settle(window, 900)
                canvas = window.viewport.canvas
                scene = window.viewport.shows_scene()
                print(
                    f"{projection} {layer}: canvas {canvas.width()} x {canvas.height()},"
                    f" GPU scene {scene}, prepared in {perf_counter() - started:.1f} s",
                    flush=True,
                )
                drive(window, f"{projection} {layer}")
            window._saved = window.project
            window.close()
            wait(lambda window=window: not window.isVisible(), 60, "close")
    finally:
        collector.stop()
        if profile:
            profile.dump_stats(str(args.profile))
    slow = sum(row["p95_ms"] > LIMIT_MS for row in rows)
    print(f"SUMMARY {len(rows) - slow} within {LIMIT_MS:.0f} ms, {slow} slower")
    if args.json_path:
        args.json_path.write_text(json.dumps(rows, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    multiprocessing.freeze_support()
    raise SystemExit(main())
