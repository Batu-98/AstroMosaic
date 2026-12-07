"""Migration of retired Phase 3E 2D foreground manifests and CLI rejections."""

import json
import os
from pathlib import Path

import numpy as np
import pytest

from astromosaic.cli import main
from astromosaic.core.masks import FOREGROUND, SKY, SourceMask
from astromosaic.pipeline.mosaic import RenderSpec
from astromosaic.pipeline.smoke import write_smoke_panel
from astromosaic.storage.project import (
    FileReference,
    MosaicProject,
    ProjectPanel,
    load_project,
    save_project,
)

_NOTICE = (
    "This project's 2D foreground alignment and placement are no longer supported "
    "and were dropped; align the ground again with Align in Sky + Ground mode."
)


def _simple_masked_project(tmp_path: Path) -> tuple[MosaicProject, Path]:
    source = tmp_path / "panel.fits"
    write_smoke_panel(source)
    labels = np.full((12, 16), SKY, dtype=np.uint8)
    labels[8:] = FOREGROUND
    mask = SourceMask((16, 12), labels.tobytes())
    project = MosaicProject(
        panels=(
            ProjectPanel(
                source=FileReference.capture(source),
                foreground_suggestion="mixed",
                foreground_override="mixed",
                source_mask=mask,
            ),
        ),
        render=RenderSpec((359.999, 20.0), (12, 10), 7.2),
    )
    manifest = tmp_path / "legacy.astromosaic"
    save_project(manifest, project)
    return project, manifest


def _add_legacy_2d_fields(
    manifest: Path, *, foreground: object | None = None, composition: object | None = None
) -> None:
    data = json.loads(manifest.read_text(encoding="utf-8"))
    data["version"] = 8
    data["render"].setdefault("projection", "TAN")  # versions 5 and later name it
    for panel in data["panels"]:
        panel.setdefault("band_override", None)
    if foreground is not None:
        data["foreground"] = foreground
    if composition is not None:
        data["composition"] = composition
    manifest.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def test_legacy_2d_manifest_migrates_to_sky_ground_and_drops_2d_keys(tmp_path: Path) -> None:
    original, manifest = _simple_masked_project(tmp_path)
    _add_legacy_2d_fields(
        manifest,
        foreground={"input_key": "0" * 64, "alignment": {"panels": []}},
        composition={"placement": {"offset": [0, 10]}, "seam_y": 5.0},
    )

    loaded = load_project(manifest)
    assert loaded.workflow == "sky-ground"
    assert loaded.panels[0].source_mask == original.panels[0].source_mask
    assert loaded.panels[0].foreground_suggestion == "mixed"
    assert loaded.panels[0].foreground_override == "mixed"
    assert loaded.load_notes == (_NOTICE,)

    resaved = tmp_path / "migrated.astromosaic"
    save_project(resaved, loaded)
    saved_json = json.loads(resaved.read_text(encoding="utf-8"))
    assert "foreground" not in saved_json
    assert "composition" not in saved_json
    assert load_project(resaved).load_notes == ()


def test_clean_manifest_loads_without_notes_and_saves_byte_identically(tmp_path: Path) -> None:
    _, manifest = _simple_masked_project(tmp_path)
    original_bytes = manifest.read_bytes()

    loaded = load_project(manifest)
    assert loaded.load_notes == ()
    resaved = tmp_path / "resaved.astromosaic"
    save_project(resaved, loaded)
    assert resaved.read_bytes() == original_bytes


def test_cli_prints_migration_notice_to_stderr_and_json_notes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _, manifest = _simple_masked_project(tmp_path)
    _add_legacy_2d_fields(manifest, foreground={"any": 1}, composition={"any": 2})

    assert main(["project", "validate", str(manifest)]) == 0
    plain = capsys.readouterr()
    assert _NOTICE in plain.err

    assert main(["project", "validate", str(manifest), "--json"]) == 0
    reported = capsys.readouterr()
    assert _NOTICE in reported.err
    payload = json.loads(reported.out)
    assert payload["notes"] == [_NOTICE]


@pytest.mark.parametrize(
    "subcommand",
    ["align-foreground", "propose-placement", "set-placement", "fit-foreground"],
)
def test_cli_rejects_retired_2d_foreground_subcommands(
    subcommand: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["project", subcommand])
    assert exc_info.value.code != 0
    assert "invalid choice" in capsys.readouterr().err


def test_desktop_open_shows_load_notes_and_marks_project_modified(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication

    from astromosaic.ui.project_window import ProjectWindow

    if "QT_QPA_PLATFORM" not in os.environ:
        monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance()
    if not isinstance(app, QApplication):
        app = QApplication([])
    app.setQuitOnLastWindowClosed(False)

    _, manifest = _simple_masked_project(tmp_path)
    _add_legacy_2d_fields(manifest, foreground={"any": 1})

    window = ProjectWindow(
        use_gpu=False,
        preferences=QSettings(str(tmp_path / "workspace.ini"), QSettings.Format.IniFormat),
    )
    try:
        window._open_project(manifest)
        assert window.project.workflow == "sky-ground"
        assert _NOTICE in window.status.text()
        assert window.project != window._saved
    finally:
        window._saved = window.project
        window.close()
