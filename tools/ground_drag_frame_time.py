"""Frame time of a ground or panorama drag in the desktop viewer (SG S4b, R4c target 33 ms).

Builds the composition preview of a Sky + Ground project with its layered GPU scene, shows
it in a `SkyViewport` on the second monitor when there is one, and drags through the
viewport's own mouse events: ``--steps`` pointer moves, each painted before the next, so
every move draws one frame. Prints one JSON object with the P50 and P95 GPU frame times in
milliseconds. ``--target panorama`` repeats the R4c panorama drag on the same scene.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from math import cos, sin, tau
from pathlib import Path

import numpy as np


def measure(
    project_path: Path, *, target: str, steps: int, size: tuple[int, int], roll: bool
) -> dict[str, object]:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from astromosaic.core.job import JobContext
    from astromosaic.display import normalize_preview
    from astromosaic.storage.project import load_project, preview_project_layer
    from astromosaic.ui.sky_viewport import SkyViewport

    app = QApplication.instance() or QApplication(sys.argv[:1])
    project = load_project(project_path)
    preview = preview_project_layer(
        project, "composition", JobContext(), gpu_scene=True, adaptive_edge=max(size)
    )
    if preview.gpu_scene is None or preview.fitted_grid is None:
        raise SystemExit("The project gave no layered GPU scene (Sky + Ground with Align?).")
    viewport = SkyViewport(use_gpu=True)
    viewport.resize(*size)
    screens = QGuiApplication.screens()
    if len(screens) > 1:
        viewport.move(screens[1].availableGeometry().topLeft())
    viewport.show()
    viewport.set_frame(normalize_preview(preview))
    viewport.set_sky_grid(preview.fitted_grid, preview.level)
    viewport.set_drag_target(target)  # type: ignore[arg-type]
    for _ in range(10):
        app.processEvents()
    gl = viewport.gpu_view
    if gl is None or not gl.scene_active:
        raise SystemExit("The viewer has no active GPU scene.")
    ready = viewport.can_drag_ground if target == "ground" else viewport.can_drag_sky
    if not ready:
        raise SystemExit(f"The viewer cannot drag the {target}.")
    canvas = viewport.canvas
    center = viewport.image_rect().center().toPoint()
    radius = min(viewport.image_rect().width(), viewport.image_rect().height()) * 0.25
    button = Qt.MouseButton.RightButton if roll else Qt.MouseButton.LeftButton
    start = center + QPoint(int(radius), 0)
    gl.measure_frames = True
    gl.frame_seconds.clear()
    QTest.mousePress(canvas, button, Qt.KeyboardModifier.NoModifier, start)
    for step in range(1, steps + 1):
        angle = tau * step / steps
        point = center + QPoint(int(radius * cos(angle)), int(0.5 * radius * sin(angle)))
        QTest.mouseMove(canvas, point)
        gl.update()
        app.processEvents()  # one paint per move; repaint() does not draw a QOpenGLWidget
    QTest.mouseRelease(canvas, button, Qt.KeyboardModifier.NoModifier, start)
    times = np.asarray(gl.frame_seconds, dtype=np.float64) * 1000.0
    viewport.close()
    viewport.release_opengl()
    return {
        "target": target,
        "mode": "roll" if roll else "move",
        "frames": int(times.size),
        "panels": len(preview.gpu_scene.panels),
        "view": list(size),
        "p50_ms": round(float(np.percentile(times, 50)), 2) if times.size else None,
        "p95_ms": round(float(np.percentile(times, 95)), 2) if times.size else None,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path, help="A Sky + Ground .astromosaic project.")
    parser.add_argument("--target", choices=("ground", "panorama"), default="ground")
    parser.add_argument("--steps", type=int, default=200)
    parser.add_argument("--size", type=int, nargs=2, default=(1600, 900), metavar=("W", "H"))
    parser.add_argument("--roll", action="store_true", help="Right-drag (roll) instead of move.")
    arguments = parser.parse_args()
    os.environ.pop("QT_QPA_PLATFORM", None)  # a native window, so OpenGL is available
    result = measure(
        arguments.project,
        target=arguments.target,
        steps=arguments.steps,
        size=tuple(arguments.size),
        roll=arguments.roll,
    )
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
