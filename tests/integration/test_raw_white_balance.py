"""Check the project-wide white balance of camera RAW panels."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import tifffile
from composition_scene import scene_project
from raw_dng import write_dng

from astromosaic.core.job import DEFAULT_JOB_CONTEXT as JOB
from astromosaic.core.raw import RawWhiteBalance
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
