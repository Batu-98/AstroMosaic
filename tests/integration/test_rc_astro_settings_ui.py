"""Offscreen UI tests for RC Astro per-user preferences and Settings menu integration."""

from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication

    from astromosaic.ui.rc_astro_settings import RcAstroSettings

_FAKE_CLI = Path(__file__).resolve().parents[1] / "fixtures" / "fake_rc_astro.py"


def _app(monkeypatch: pytest.MonkeyPatch) -> QApplication:
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    if "QT_QPA_PLATFORM" not in os.environ:
        monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance()
    if not isinstance(app, QApplication):
        app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    return app


def _ini_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> QSettings:
    from PySide6.QtCore import QSettings

    import astromosaic.ui.rc_astro_settings as rc_astro_settings

    ini_path = tmp_path / "rc_astro_prefs.ini"

    def _make_settings() -> QSettings:
        settings = QSettings(str(ini_path), QSettings.Format.IniFormat)
        settings.setFallbacksEnabled(False)
        return settings

    monkeypatch.setattr(rc_astro_settings, "_settings", _make_settings)
    return _make_settings()


def _wait_for_probe(dialog: RcAstroSettings, app: QApplication) -> None:
    from PySide6.QtTest import QTest

    for _ in range(250):
        app.processEvents()
        if dialog._job is None:
            return
        QTest.qWait(20)
    raise AssertionError("Timed out waiting for RC Astro probe job to finish.")


def test_preferences_round_trip_and_ignore_non_strings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _app(monkeypatch)
    ini = _ini_settings(tmp_path, monkeypatch)

    from astromosaic.ui.rc_astro_settings import (
        RcAstroPreferences,
        load_rc_astro_preferences,
        save_rc_astro_preferences,
    )

    assert load_rc_astro_preferences() == RcAstroPreferences()

    prefs = RcAstroPreferences(executable=_FAKE_CLI, device="gpu0")
    save_rc_astro_preferences(prefs)
    assert load_rc_astro_preferences() == RcAstroPreferences(
        executable=_FAKE_CLI.absolute(), device="gpu0"
    )

    save_rc_astro_preferences(RcAstroPreferences(executable=None, device=None))
    assert ini.value("rc_astro/executable") == ""
    assert ini.value("rc_astro/device") == ""
    assert load_rc_astro_preferences() == RcAstroPreferences()

    ini.setValue("rc_astro/executable", ["not", "a", "string"])
    ini.setValue("rc_astro/device", ["bad"])
    ini.sync()
    assert load_rc_astro_preferences() == RcAstroPreferences()


def test_dialog_probes_fake_cli_and_lists_products_and_devices(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    _ini_settings(tmp_path, monkeypatch)

    from astromosaic.ui.rc_astro_settings import (
        RcAstroPreferences,
        RcAstroSettings,
        save_rc_astro_preferences,
    )

    save_rc_astro_preferences(RcAstroPreferences(executable=_FAKE_CLI))
    dialog = RcAstroSettings()
    try:
        _wait_for_probe(dialog, app)
        assert dialog.status_label.text() == "Found"
        assert dialog.executable_path_label.text() == str(_FAKE_CLI.absolute())
        assert dialog.cli_version_label.text() == "2.7.0"
        assert dialog.schema_version_label.text() == "6"
        assert dialog.account_button.isEnabled()

        product_lines = [label.text() for label in dialog.product_labels]
        assert len(product_lines) == 3
        assert "BlurXTerminator" in product_lines[0]
        assert "Licensed (permanent)" in product_lines[0]
        assert "5, 4, 2" in product_lines[0]
        assert "NoiseXTerminator" in product_lines[1]
        assert "Licensed (permanent)" in product_lines[1]
        assert "StarXTerminator" in product_lines[2]
        assert "Not licensed (unlicensed)" in product_lines[2]
        assert all("someone@example.invalid" not in line for line in product_lines)

        device_items = [
            (dialog.device_combo.itemText(i), dialog.device_combo.itemData(i))
            for i in range(dialog.device_combo.count())
        ]
        assert device_items[0] == ("Automatic", None)
        assert [data for _, data in device_items[1:]] == ["auto", "gpu0", "cpu"]
    finally:
        dialog.close()
        dialog.deleteLater()
        app.processEvents()


def test_dialog_save_persists_executable_and_device_and_keeps_missing_device(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    _ini_settings(tmp_path, monkeypatch)

    from astromosaic.ui.rc_astro_settings import (
        RcAstroPreferences,
        RcAstroSettings,
        load_rc_astro_preferences,
        save_rc_astro_preferences,
    )

    save_rc_astro_preferences(RcAstroPreferences(executable=_FAKE_CLI))
    dialog = RcAstroSettings()
    try:
        _wait_for_probe(dialog, app)
        gpu_index = dialog.device_combo.findData("gpu0")
        assert gpu_index > 0
        dialog.device_combo.setCurrentIndex(gpu_index)
        dialog.accept()
    finally:
        dialog.deleteLater()
        app.processEvents()

    saved = load_rc_astro_preferences()
    assert saved == RcAstroPreferences(executable=_FAKE_CLI.absolute(), device="gpu0")

    reopened = RcAstroSettings()
    try:
        _wait_for_probe(reopened, app)
        assert Path(reopened.executable.text()) == _FAKE_CLI.absolute()
        assert reopened.device_combo.currentData() == "gpu0"
    finally:
        reopened.close()
        reopened.deleteLater()
        app.processEvents()

    save_rc_astro_preferences(RcAstroPreferences(executable=_FAKE_CLI, device="old_gpu"))
    missing_device_dialog = RcAstroSettings()
    try:
        _wait_for_probe(missing_device_dialog, app)
        assert missing_device_dialog.device_combo.currentData() == "old_gpu"
        assert missing_device_dialog.device_combo.currentText() == "old_gpu (not found)"
    finally:
        missing_device_dialog.close()
        missing_device_dialog.deleteLater()
        app.processEvents()


def test_dialog_missing_cli_shows_not_found_and_disables_account_button(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    _ini_settings(tmp_path, monkeypatch)

    import astromosaic.external.rc_astro as rc_astro
    import astromosaic.ui.rc_astro_settings as rc_astro_settings
    from astromosaic.ui.rc_astro_settings import (
        RcAstroPreferences,
        RcAstroSettings,
        save_rc_astro_preferences,
    )

    monkeypatch.setattr(
        rc_astro_settings,
        "find_executable",
        lambda configured: rc_astro.find_executable(
            configured, environ={}, which=lambda _name: None
        ),
    )

    save_rc_astro_preferences(RcAstroPreferences(executable=tmp_path / "missing-rc-astro.exe"))
    dialog = RcAstroSettings()
    try:
        _wait_for_probe(dialog, app)
        assert "Not found" in dialog.status_label.text()
        assert not dialog.account_button.isEnabled()
    finally:
        dialog.close()
        dialog.deleteLater()
        app.processEvents()


def test_settings_menu_has_rc_astro_action(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QMenu

    from astromosaic.ui.project_window import ProjectWindow

    prefs = QSettings(str(tmp_path / "workspace.ini"), QSettings.Format.IniFormat)
    prefs.setValue("view/liveSkyPreview", False)
    window = ProjectWindow(use_gpu=False, preferences=prefs)
    try:
        settings_menu = next(
            action.menu()
            for action in window.menuBar().actions()
            if action.text() == "&Settings"
        )
        assert isinstance(settings_menu, QMenu)
        action_texts = [action.text() for action in settings_menu.actions()]
        assert "RC Astro…" in action_texts
        assert window.rc_astro_settings_action.isEnabled()
    finally:
        window._saved = window.project
        window.close()
        window.deleteLater()
        app.processEvents()
