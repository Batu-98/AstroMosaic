"""Check the project-wide white balance of camera RAW panels."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from threading import current_thread, main_thread
from time import monotonic, sleep
from typing import Any

import numpy as np
import pytest
import tifffile
from composition_scene import scene_project
from raw_dng import write_dng

from astromosaic.cli import main as cli_main
from astromosaic.core.job import DEFAULT_JOB_CONTEXT as JOB
from astromosaic.core.raw import RawWhiteBalance
from astromosaic.io import open_panel
from astromosaic.io import raw as raw_io
from astromosaic.io.decode_cache import CACHE_ENV
from astromosaic.photometry.photo_settings import PhotoSettings, raw_white_balance_note
from astromosaic.pipeline.enhancement import EnhancementTools, ProjectEnhancement
from astromosaic.pipeline.project_enhancement import (
    missing_enhancements,
    open_raw,
    panel_enhancement_states,
    plan_panel,
)
from astromosaic.storage.project import (
    FileReference,
    MosaicProject,
    ProjectPanel,
    _layer_sets,
    load_project,
    preview_project,
    render_project,
    render_project_photo,
    save_project,
)

CAMERA = "NIKON D5300"
WARM = RawWhiteBalance((2.0, 1.0, 1.43), CAMERA, "p1.dng")
TOOLS = EnhancementTools("2.7.0", (("bxt", 5.0), ("nxt", 3.1)))


@pytest.fixture(autouse=True)
def _own_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(CACHE_ENV, str(tmp_path / "decoded"))


def _raw(path: Path, **options: Any) -> Path:
    write_dng(path, np.full((64, 96), 900, np.uint16), **options)
    return path


def _with(project: MosaicProject, balance: RawWhiteBalance | None) -> MosaicProject:
    settings = replace(project.photo_settings, raw_white_balance=balance)
    return replace(project, photo_settings=settings)


def _single(path: Path) -> MosaicProject:
    return MosaicProject((ProjectPanel(FileReference.capture(path)),))


def test_as_shot_values_come_from_the_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    balance = raw_io.as_shot_white_balance(_raw(tmp_path / "a.dng", as_shot=(2.0, 1.0, 1.43)))
    assert balance.multipliers == pytest.approx((2.0, 1.0, 1.43), rel=1e-3)
    assert (balance.camera, balance.panel) == (CAMERA, "a.dng")
    info = raw_io.read_raw_info(tmp_path / "a.dng")
    for change, reason in ((dict(as_shot=None), "no as-shot"), (dict(camera=None), "unknown")):
        changed = replace(info, **change)  # type: ignore[arg-type]
        monkeypatch.setattr(raw_io, "read_raw_info", lambda _, value=changed: value)
        with pytest.raises(ValueError, match=reason) as caught:
            raw_io.as_shot_white_balance(tmp_path / "a.dng")
        assert "a.dng" in str(caught.value)


def test_note_names_the_source_panel() -> None:
    settings = PhotoSettings(raw_white_balance=WARM)
    assert raw_white_balance_note(PhotoSettings(), CAMERA) == "Daylight"
    assert raw_white_balance_note(settings, CAMERA) == "As shot, from p1.dng"
    for camera in ("ILCE-7R", None):
        assert raw_white_balance_note(settings, camera) == (
            "Daylight (the as-shot values are from another camera)"
        )


def test_manifest_22_only_with_a_white_balance(tmp_path: Path) -> None:
    project = _single(_raw(tmp_path / "a.dng"))
    path = tmp_path / "project.astromosaic"
    save_project(path, project)
    plain = json.loads(path.read_text("utf-8"))
    assert plain["version"] < 10 and "photo" not in plain

    save_project(path, _with(project, WARM), replace_existing=True)
    data = json.loads(path.read_text("utf-8"))
    assert data["version"] == 22
    assert data["photo"]["raw_white_balance"] == {
        "multipliers": [2.0, 1.0, 1.43],
        "camera": CAMERA,
        "panel": "p1.dng",
    }
    assert load_project(path).photo_settings == _with(project, WARM).photo_settings

    edited = json.loads(path.read_text("utf-8"))
    edited["version"] = 21
    path.write_text(json.dumps(edited), "utf-8")
    with pytest.raises(ValueError, match="version 22"):
        load_project(path)


@pytest.mark.parametrize(
    "value",
    [
        None,
        {"multipliers": [2.0, 1.0], "camera": CAMERA, "panel": "a.dng"},
        {"multipliers": [2.0, 1.5, 1.2], "camera": CAMERA, "panel": "a.dng"},
        {"multipliers": [2.0, 1.0, True], "camera": CAMERA, "panel": "a.dng"},
        {"multipliers": [2.0, 1.0, 1.4], "camera": "", "panel": "a.dng"},
        {"multipliers": [2.0, 1.0, 1.4], "camera": CAMERA},
    ],
)
def test_damaged_white_balance_is_refused(tmp_path: Path, value: object) -> None:
    path = tmp_path / "project.astromosaic"
    save_project(path, _with(_single(_raw(tmp_path / "a.dng")), WARM))
    data = json.loads(path.read_text("utf-8"))
    data["photo"]["raw_white_balance"] = value
    path.write_text(json.dumps(data), "utf-8")
    with pytest.raises(ValueError):
        load_project(path)


def test_render_uses_the_saved_white_balance(tmp_path: Path) -> None:
    daylight = scene_project(tmp_path, raw=True)
    warm = _with(daylight, WARM)
    other = _with(daylight, replace(WARM, camera="ILCE-7R"))
    assert warm.current_alignment() is not None and warm.current_ground_solution() is not None

    def photo(project: MosaicProject, name: str) -> Any:
        render_project_photo(project, tmp_path / f"{name}-photo.tif", JOB, tone=None)
        return tifffile.imread(tmp_path / f"{name}-photo.tif").astype(np.float64)

    def science(project: MosaicProject, name: str) -> Any:
        render_project(project, tmp_path / f"{name}.tif", JOB)
        return tifffile.imread(tmp_path / f"{name}.tif").astype(np.float64)

    def preview(project: MosaicProject, _: str) -> Any:
        return preview_project(project, JOB, allow_visual=True).tile.pixels

    for output in (photo, science, preview):
        first = output(daylight, "daylight")
        assert np.nanmax(np.abs(output(warm, "warm") - first)) > 0.01 * np.nanmax(first)
        np.testing.assert_array_equal(output(other, "other"), first)  # values of another camera

    with _layer_sets(warm, JOB, photo=True) as (sky, ground, _):
        used = {
            panel.source.photo_metadata.raw.settings
            for layer in (sky, ground)
            for panel in layer.panels
            if panel.source.photo_metadata is not None
            and panel.source.photo_metadata.raw is not None
        }
        assert len(sky.panels) == len(ground.panels) == 3
    assert len(used) == 1 and "2 1 1.43" in used.pop()


def test_enhanced_raw_panel_becomes_stale(tmp_path: Path) -> None:
    class Entries:
        def __init__(self, keys: set[str | None]) -> None:
            self.keys = keys

        def is_complete(self, key: str) -> bool:
            return key in self.keys

    project = replace(
        _single(_raw(tmp_path / "a.dng")),
        enhancement=ProjectEnhancement(enabled=True, tools=TOOLS),
    )
    with open_raw(project.panels[0], 1024**2) as source:
        plan = plan_panel(project, 0, source)
    assert plan is not None and plan.key is not None and plan.linear
    cache: Any = Entries({plan.key})
    assert missing_enhancements(project, JOB, cache=cache) == []
    warm = _with(project, WARM)
    assert missing_enhancements(warm, JOB, cache=cache) == [0]
    assert panel_enhancement_states(warm, JOB, cache=cache)[0].status == "missing"


def test_white_balance_survives_removing_its_panel(tmp_path: Path) -> None:
    project = scene_project(tmp_path, raw=True)
    balance = raw_io.as_shot_white_balance(project.panels[1].source.path)
    kept = _with(replace(project, panels=(project.panels[0], project.panels[2])), balance)
    path = tmp_path / "kept.astromosaic"
    save_project(path, kept)
    assert load_project(path).photo_settings.raw_white_balance == balance


def _make_window(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    pytest.importorskip("PySide6")
    import os

    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication

    from astromosaic.ui.project_window import ProjectWindow

    if "QT_QPA_PLATFORM" not in os.environ:
        monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    app.setQuitOnLastWindowClosed(False)
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = ProjectWindow(use_gpu=False, preferences=settings)
    secondary = next((screen for screen in app.screens() if screen != app.primaryScreen()), None)
    window.show_workspace(secondary)

    def idle() -> None:
        deadline = monotonic() + 15
        while window.job is not None or window._inspection_job is not None:
            app.processEvents()
            assert monotonic() < deadline, window.status.text()
            sleep(0.005)

    return app, window, idle


def _mixed_project(tmp_path: Path) -> tuple[MosaicProject, Path, Path, Path]:
    first = _raw(tmp_path / "first.dng", as_shot=(1.9, 1.0, 1.5))
    tiff = tmp_path / "middle.tif"
    tifffile.imwrite(tiff, np.full((32, 32, 3), 100, np.uint16))
    second = _raw(tmp_path / "second.dng", as_shot=(2.2, 1.0, 1.3))
    project = MosaicProject(
        tuple(ProjectPanel(FileReference.capture(path)) for path in (first, tiff, second))
    )
    return project, first, tiff, second


def test_cli_white_balance(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    project, _first, _tiff, second = _mixed_project(tmp_path)
    source = tmp_path / "source.astromosaic"
    save_project(source, project)
    expected = raw_io.as_shot_white_balance(second)

    chosen = tmp_path / "chosen.astromosaic"
    assert (
        cli_main(
            [
                "project",
                "set-photo",
                str(source),
                "-o",
                str(chosen),
                "--raw-white-balance",
                "as-shot:3",
            ]
        )
        == 0
    )
    assert load_project(chosen).photo_settings.raw_white_balance == expected

    kept = tmp_path / "kept.astromosaic"
    assert cli_main(["project", "set-photo", str(chosen), "-o", str(kept)]) == 0
    assert load_project(kept).photo_settings.raw_white_balance == expected

    cleared = tmp_path / "cleared.astromosaic"
    assert (
        cli_main(
            [
                "project",
                "set-photo",
                str(kept),
                "-o",
                str(cleared),
                "--raw-white-balance",
                "daylight",
            ]
        )
        == 0
    )
    assert load_project(cleared).photo_settings.raw_white_balance is None
    assert json.loads(cleared.read_text("utf-8"))["version"] < 22

    capsys.readouterr()
    for bad in ("as-shot:9", "as-shot:0", "as-shot:x", "warm", "as-shot:2"):
        out = tmp_path / f"bad-{bad.replace(':', '-')}.astromosaic"
        assert (
            cli_main(
                ["project", "set-photo", str(source), "-o", str(out), "--raw-white-balance", bad]
            )
            != 0
        )
        captured = capsys.readouterr()
        assert (captured.err or captured.out).strip()
        assert not out.exists()


def test_desktop_choice(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("PySide6")
    from astromosaic.ui.project_settings import ProjectSettings

    _app, window, idle = _make_window(tmp_path, monkeypatch)
    try:
        tiff = tmp_path / "only.tif"
        tifffile.imwrite(tiff, np.full((32, 32, 3), 100, np.uint16))
        tiff_dialog = ProjectSettings(_single(tiff), window)
        assert tiff_dialog.raw_white_balance is None
        tiff_dialog.close()

        project, first, _tiff, second = _mixed_project(tmp_path)
        dialog = ProjectSettings(project, window)
        combo = dialog.raw_white_balance
        assert combo is not None
        assert [combo.itemText(i) for i in range(combo.count())] == [
            "Daylight",
            f"As shot, from panel 1 ({first.name})",
            f"As shot, from panel 3 ({second.name})",
        ]
        assert combo.currentIndex() == 0

        combo.setCurrentIndex(2)
        chosen = dialog.settings()
        expected = raw_io.as_shot_white_balance(second)
        assert chosen.photo_settings.raw_white_balance == expected
        dialog.close()

        def fail(_path: Path) -> RawWhiteBalance:
            raise AssertionError("as_shot_white_balance must not be called")

        monkeypatch.setattr(raw_io, "as_shot_white_balance", fail)
        unchanged = ProjectSettings(chosen, window)
        assert unchanged.raw_white_balance is not None
        assert unchanged.raw_white_balance.currentText() == f"As shot, from {second.name} (current)"
        assert unchanged.settings() == chosen
        unchanged.close()

        missing_project = _with(
            replace(project, panels=(project.panels[0], project.panels[1])), WARM
        )
        missing_dialog = ProjectSettings(missing_project, window)
        missing_combo = missing_dialog.raw_white_balance
        assert missing_combo is not None
        assert missing_combo.currentText() == f"As shot, from {WARM.panel} (current)"
        assert missing_dialog.settings() == missing_project
        missing_combo.setCurrentIndex(0)
        assert missing_dialog.settings().photo_settings.raw_white_balance is None
        missing_dialog.close()

        window._commit_project(project, "Add panels")
        window._commit_project(chosen, "Change white balance")
        window._refresh()
        idle()
        assert window.project.photo_settings.raw_white_balance == expected
        assert window.undo_action.isEnabled()
        window.undo_action.trigger()
        idle()
        assert window.project.photo_settings.raw_white_balance is None
    finally:
        window._saved = window.project
        window.close()


def test_mosaic_settings_opens_no_raw_file_on_the_ui_thread(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("PySide6")
    from astromosaic.ui.project_settings import ProjectSettings

    _app, window, idle = _make_window(tmp_path, monkeypatch)
    try:
        project, _first, _tiff, second = _mixed_project(tmp_path)
        on_ui_thread: list[bool] = []
        open_file = raw_io._open

        def record(path: Path) -> Any:
            on_ui_thread.append(current_thread() is main_thread())
            return open_file(path)

        monkeypatch.setattr(raw_io, "_open", record)
        window._set_project(project, None)
        idle()  # the panel inspection has read both files

        def choose_second(dialog: ProjectSettings) -> int:
            assert dialog.raw_white_balance is not None
            dialog.raw_white_balance.setCurrentIndex(2)
            return 1

        monkeypatch.setattr(ProjectSettings, "exec", choose_second)
        window._settings()
        assert on_ui_thread and not any(on_ui_thread)
        balance = window.project.photo_settings.raw_white_balance
        assert balance is not None and balance.panel == second.name
    finally:
        window._saved = window.project
        window.close()


def test_desktop_choice_with_repeated_file_names(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("PySide6")
    from astromosaic.ui.project_settings import ProjectSettings

    _app, window, _idle = _make_window(tmp_path, monkeypatch)
    try:
        for folder in ("100", "101"):
            (tmp_path / folder).mkdir()
        first = _raw(tmp_path / "100" / "a.dng", as_shot=(1.9, 1.0, 1.5))
        second = _raw(tmp_path / "101" / "a.dng", as_shot=(2.2, 1.0, 1.3))
        project = MosaicProject(
            tuple(ProjectPanel(FileReference.capture(path)) for path in (first, second))
        )
        saved = _with(project, raw_io.as_shot_white_balance(second))
        dialog = ProjectSettings(saved, window)
        assert dialog.raw_white_balance is not None
        assert dialog.settings() == saved
        dialog.raw_white_balance.setCurrentIndex(1)
        chosen = dialog.settings().photo_settings.raw_white_balance
        assert chosen == raw_io.as_shot_white_balance(first)
        dialog.close()
    finally:
        window._saved = window.project
        window.close()


def test_inspector_names_the_white_balance(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("PySide6")
    from astromosaic.storage.project import PanelInspection
    from astromosaic.ui.panel_table import panel_row

    _app, window, _idle = _make_window(tmp_path, monkeypatch)
    try:
        project, first, tiff, _second = _mixed_project(tmp_path)
        window.panels.properties.refresh(
            [
                panel_row(project.panels[0], None, None, None),
                panel_row(project.panels[1], None, None, None),
            ]
        )
        with open_panel(first) as source:
            descriptor = source.descriptor
        raw_info = PanelInspection(
            "Missing",
            "RAW",
            camera_model=CAMERA,
            descriptor=descriptor,
            photo_color_hint="Camera RAW",
        )
        tiff_info = PanelInspection(
            "Missing",
            "TIFF",
            camera_model=CAMERA,
            photo_color_hint="sRGB",
        )
        for balance, expected in (
            (None, "White balance: Daylight"),
            (WARM, f"White balance: As shot, from {WARM.panel}"),
            (
                replace(WARM, camera="ILCE-7R"),
                "White balance: Daylight (the as-shot values are from another camera)",
            ),
        ):
            window._commit_project(_with(project, balance), "Change white balance")
            window._sync_panel_inspector(0, raw_info, source_ready=True, can_link=True)
            assert window.panel_inspector.color_info.text() == f"Camera RAW\n{expected}"
        unreadable = PanelInspection("Unavailable", "The file is missing.")
        window._sync_panel_inspector(0, unreadable, source_ready=False, can_link=False)
        assert "White balance:" not in window.panel_inspector.color_info.text()
        window._sync_panel_inspector(1, tiff_info, source_ready=True, can_link=True)
        assert "White balance:" not in window.panel_inspector.color_info.text()
        assert first.exists() and tiff.exists()
    finally:
        window._saved = window.project
        window.close()


def test_white_balance_refreshes_enhancement_badges(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("PySide6")
    from astromosaic.ui import project_window as window_module

    started: list[MosaicProject] = []

    class FakeSignal:
        def connect(self, _slot: Any) -> None:
            pass

    class FakeJob:
        def __init__(self, project: MosaicProject, _parent: Any) -> None:
            self.finished = FakeSignal()
            started.append(project)

        def start(self) -> None:
            pass

    monkeypatch.setattr(window_module, "EnhancementStatusJob", FakeJob)
    _app, window, _idle = _make_window(tmp_path, monkeypatch)
    try:
        project = replace(
            _single(_raw(tmp_path / "a.dng")),
            enhancement=ProjectEnhancement(enabled=True, tools=TOOLS),
        )
        window._commit_project(project, "Set project")
        window._enhancement_project = window.project
        window._start_enhancement_status()
        assert started == []

        window._commit_project(_with(project, WARM), "Change white balance")
        window._start_enhancement_status()
        assert len(started) == 1
        assert started[0].photo_settings.raw_white_balance == WARM
    finally:
        window._enhancement_status_job = None
        window._saved = window.project
        window.close()
