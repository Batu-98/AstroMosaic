import os
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from time import monotonic, sleep

import pytest

from astromosaic.core.job import DEFAULT_JOB_CONTEXT
from astromosaic.pipeline.mosaic import RenderSpec
from astromosaic.pipeline.smoke import write_smoke_panel
from astromosaic.storage.project import FileReference, MosaicProject, ProjectPanel


def _app(monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    if "QT_QPA_PLATFORM" not in os.environ:
        monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance()
    if not isinstance(app, QApplication):
        app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    return app


def _window(app, tmp_path: Path):  # type: ignore[no-untyped-def]
    from PySide6.QtCore import QSettings

    from astromosaic.ui.project_window import ProjectWindow

    settings = QSettings(str(tmp_path / "export-dialog.ini"), QSettings.Format.IniFormat)
    settings.setValue("view/liveSkyPreview", False)
    window = ProjectWindow(use_gpu=False, preferences=settings)
    secondary = next((s for s in app.screens() if s != app.primaryScreen()), None)
    if secondary is not None:
        window.move(secondary.availableGeometry().center() - window.rect().center())
    return window


def _until(app, condition: Callable[[], bool]) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtTest import QTest

    deadline = monotonic() + 15
    while not condition():
        assert monotonic() < deadline
        QTest.qWait(1)
        sleep(0.01)
    app.processEvents()


def test_default_destination_uses_project_name_and_layer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    from PySide6.QtCore import QStandardPaths
    from PySide6.QtWidgets import QDialogButtonBox

    from astromosaic.ui.export_review import TIFF, ExportDescription, ExportReview

    window = _window(app, tmp_path)
    try:
        window.project_path = tmp_path / "Orion.astromosaic"
        sky = ExportDescription((("Intent", "Linear mosaic"),), (TIFF,), False, False, layer="sky")
        dialog = ExportReview(sky, window)
        try:
            assert dialog.windowTitle() == "Review Mosaic Export"
            assert dialog.destination_edit.accessibleName() == "Export destination"
            buttons = dialog.findChild(QDialogButtonBox)
            assert buttons is not None
            ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
            assert ok.text() == "Export"
            assert dialog.destination_edit.text() == str(tmp_path / "Orion-sky.tiff")
        finally:
            dialog.deleteLater()

        window.project_path = None
        comp = ExportDescription(
            (("Intent", "Linear mosaic"),), (TIFF,), False, True, alpha=True, layer="composition"
        )
        pictures = Path(
            QStandardPaths.writableLocation(QStandardPaths.StandardLocation.PicturesLocation)
        )
        unsaved_dialog = ExportReview(comp, window)
        try:
            assert unsaved_dialog.destination_edit.text() == str(
                pictures / "mosaic-composition.tiff"
            )
        finally:
            unsaved_dialog.deleteLater()
    finally:
        window.close()
        window.deleteLater()


def test_format_change_updates_suffix(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app = _app(monkeypatch)
    from astromosaic.ui.export_review import FITS, TIFF, XISF, ExportDescription, ExportReview

    description = ExportDescription(
        (("Intent", "Linear mosaic"),), (TIFF, FITS, XISF), False, False, layer="sky"
    )
    dialog = ExportReview(description, None, destination=tmp_path / "Orion-sky.tiff")
    try:
        dialog.formats.setCurrentText("FITS")
        assert dialog.destination_edit.text() == str(tmp_path / "Orion-sky.fits")
        dialog.formats.setCurrentText("XISF")
        assert dialog.destination_edit.text() == str(tmp_path / "Orion-sky.xisf")
        dialog.destination_edit.setText(str(tmp_path / "custom.png"))
        dialog.formats.setCurrentText("TIFF")
        assert dialog.destination_edit.text() == str(tmp_path / "custom.png")
    finally:
        dialog.deleteLater()
    app.processEvents()


def test_single_dialog_exports_to_typed_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    from PySide6.QtWidgets import QFileDialog

    from astromosaic.ui.export_review import ExportReview

    source = tmp_path / "panel.fits"
    write_smoke_panel(source)
    spec = RenderSpec((359.999, 20.0), (16, 12), 7.2)
    project = MosaicProject((ProjectPanel(FileReference.capture(source)),), spec)
    window = _window(app, tmp_path)
    export_dir = tmp_path / "exports"
    export_dir.mkdir()
    typed_path = export_dir / "typed.tiff"

    def fail_save_dialog(*args: object, **kwargs: object) -> tuple[str, str]:
        raise AssertionError("QFileDialog.getSaveFileName must not be called for export")

    monkeypatch.setattr(QFileDialog, "getSaveFileName", fail_save_dialog)

    def accept_typed(dialog: ExportReview) -> int:
        dialog.destination_edit.setText(str(typed_path))
        dialog.accept()
        return dialog.result()

    monkeypatch.setattr(ExportReview, "exec", accept_typed)

    try:
        window.show()
        window._set_project(project, tmp_path / "Night.astromosaic")
        _until(app, lambda: window._inspection_job is None)
        window.scientific_export.trigger()
        _until(app, lambda: window.job is None)
        assert typed_path.is_file(), window.status.text()

        seen_defaults: list[str] = []

        def cancel_second(dialog: ExportReview) -> int:
            seen_defaults.append(dialog.destination_edit.text())
            dialog.reject()
            return dialog.result()

        monkeypatch.setattr(ExportReview, "exec", cancel_second)
        window.scientific_export.trigger()
        _until(app, lambda: window.job is None)
        assert seen_defaults == [str(export_dir / "Night-sky.tiff")]
    finally:
        window._saved = window.project
        window.close()
        window.deleteLater()


def test_export_dialog_refuses_existing_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    from types import SimpleNamespace

    from astromosaic.ui.export_review import TIFF, ExportDescription, ExportRequest, ExportReview

    taken = tmp_path / "taken.tiff"
    taken.write_bytes(b"kept")
    description = ExportDescription(
        (("Intent", "Linear mosaic"),), (TIFF,), False, False, layer="sky"
    )
    dialog = ExportReview(description, None, destination=taken)
    try:
        dialog.show()
        dialog.accept()
        assert dialog.isVisible()
        assert dialog.result() == 0
        assert dialog.error_label.isVisible()
        assert f"The output file already exists: {taken}" in dialog.error_label.text()
    finally:
        dialog.close()
        dialog.deleteLater()

    source = tmp_path / "panel.fits"
    write_smoke_panel(source)
    window = _window(app, tmp_path)
    try:
        window._set_project(MosaicProject((ProjectPanel(FileReference.capture(source)),)), None)
        request = ExportRequest(window.project, "sky", None)
        launched: list[object] = []
        monkeypatch.setattr(window, "_launch_job", lambda *a, **k: launched.append(a))

        def refuse_existing(dlg: ExportReview) -> int:
            dlg.destination_edit.setText(str(taken))
            dlg.accept()
            return dlg.result()

        monkeypatch.setattr(ExportReview, "exec", refuse_existing)
        job = SimpleNamespace(cancellation_requested=False, result=description, request=request)
        window._finish_export_review(job)
        assert not launched
        assert taken.read_bytes() == b"kept"
    finally:
        window._saved = window.project
        window.close()
        window.deleteLater()


def test_alpha_choice_in_same_dialog(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app = _app(monkeypatch)
    from PySide6.QtWidgets import QDialog

    from astromosaic.ui.export_review import TIFF, ExportDescription, ExportReview, alpha_path

    description = ExportDescription(
        (("Intent", "Linear mosaic"),), (TIFF,), False, True, alpha=True, layer="composition"
    )
    taken_alpha = tmp_path / "comp-alpha.tif"
    taken_alpha.write_bytes(b"kept")
    target = tmp_path / "comp.tiff"
    dialog = ExportReview(description, None, destination=target)
    try:
        assert dialog.alpha_box is not None
        dialog.show()
        dialog.alpha_box.setChecked(True)
        dialog.accept()
        assert dialog.isVisible()
        assert dialog.result() == 0
        assert (
            f"The alpha file already exists: {taken_alpha}. Choose another name."
            in dialog.error_label.text()
        )

        clean_target = tmp_path / "comp-clean.tiff"
        dialog.destination_edit.setText(str(clean_target))
        dialog.accept()
        assert dialog.result() == QDialog.DialogCode.Accepted
        assert dialog.destination() == clean_target
        assert alpha_path(clean_target) == tmp_path / "comp-clean-alpha.tif"
    finally:
        dialog.close()
        dialog.deleteLater()

    window = _window(app, tmp_path)
    try:

        def accept_with_alpha(dlg: ExportReview) -> int:
            assert dlg.alpha_box is not None
            dlg.alpha_box.setChecked(True)
            dlg.destination_edit.setText(str(tmp_path / "confirmed.tiff"))
            dlg.accept()
            return dlg.result()

        monkeypatch.setattr(ExportReview, "exec", accept_with_alpha)
        result = window._confirm_export_review(description)
        assert result == (TIFF, tmp_path / "confirmed.tiff", tmp_path / "confirmed-alpha.tif")
    finally:
        window._saved = window.project
        window.close()
        window.deleteLater()


def test_export_button_disabled_without_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    from PySide6.QtWidgets import QDialogButtonBox

    from astromosaic.ui.export_review import TIFF, ExportDescription, ExportReview

    description = ExportDescription(
        (("Intent", "Linear mosaic"),), (TIFF,), False, False, layer="sky"
    )
    dialog = ExportReview(description, None, destination=tmp_path / "out.tiff")
    try:
        dialog.show()
        buttons = dialog.findChild(QDialogButtonBox)
        assert buttons is not None
        export_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        assert export_button.isEnabled()
        dialog.destination_edit.clear()
        assert not export_button.isEnabled()
        dialog.destination_edit.setText("   ")
        assert not export_button.isEnabled()
        dialog.destination_edit.setText(str(tmp_path / "next.tiff"))
        assert export_button.isEnabled()
    finally:
        dialog.close()
        dialog.deleteLater()
    app.processEvents()


def test_export_request_marks_oversized_formats(tmp_path: Path) -> None:
    from astromosaic.ui.export_review import ExportRequest

    source = tmp_path / "panel.fits"
    write_smoke_panel(source)
    spec = RenderSpec((359.999, 20.0), (16, 12), 7.2)
    panel = ProjectPanel(FileReference.capture(source))

    default_desc = ExportRequest(MosaicProject((panel,), spec), "sky", None).review(
        DEFAULT_JOB_CONTEXT
    )
    assert default_desc.oversized == ()

    tiny_spec = replace(spec, max_output_bytes=1)
    tiny_desc = ExportRequest(MosaicProject((panel,), tiny_spec), "sky", None).review(
        DEFAULT_JOB_CONTEXT
    )
    assert [fmt for fmt, _ in tiny_desc.oversized] == list(tiny_desc.formats)

    exact_spec = replace(spec, max_output_bytes=16 * 12 * 5)
    exact_desc = ExportRequest(MosaicProject((panel,), exact_spec), "sky", None).review(
        DEFAULT_JOB_CONTEXT
    )
    assert exact_desc.oversized == ()


def test_oversized_format_is_disabled_and_skipped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    from PySide6.QtWidgets import QDialogButtonBox

    from astromosaic.ui.export_review import FITS, TIFF, ExportDescription, ExportReview

    reason = (
        "This TIFF export needs at least 10 KiB; "
        "the project's output limit is 1 KiB. Use a crop or a coarser scale."
    )
    description = ExportDescription(
        (("Intent", "Linear mosaic"),),
        (TIFF, FITS),
        False,
        False,
        layer="sky",
        oversized=((TIFF, reason),),
    )
    dialog = ExportReview(description, None, destination=tmp_path / "Orion-sky.tiff")
    try:
        dialog.show()
        buttons = dialog.findChild(QDialogButtonBox)
        assert buttons is not None
        export_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        assert not dialog._format_buttons[0].isEnabled()
        assert dialog._format_buttons[0].toolTip() == reason
        assert dialog.output == FITS
        assert dialog.destination_edit.text() == str(tmp_path / "Orion-sky.fits")
        assert export_button.isEnabled()
    finally:
        dialog.close()
        dialog.deleteLater()
    app.processEvents()


def test_all_formats_oversized_disables_export(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    from PySide6.QtWidgets import QDialogButtonBox

    from astromosaic.ui.export_review import FITS, TIFF, ExportDescription, ExportReview

    tiff_reason = (
        "This TIFF export needs at least 10 KiB; "
        "the project's output limit is 1 KiB. Use a crop or a coarser scale."
    )
    fits_reason = (
        "This FITS export needs at least 10 KiB; "
        "the project's output limit is 1 KiB. Use a crop or a coarser scale."
    )
    description = ExportDescription(
        (("Intent", "Linear mosaic"),),
        (TIFF, FITS),
        False,
        False,
        layer="sky",
        oversized=((TIFF, tiff_reason), (FITS, fits_reason)),
    )
    dialog = ExportReview(description, None)
    try:
        dialog.show()
        buttons = dialog.findChild(QDialogButtonBox)
        assert buttons is not None
        export_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        dialog.destination_edit.setText(str(tmp_path / "out.tiff"))
        assert not export_button.isEnabled()
        assert dialog.error_label.text() == tiff_reason
        dialog.accept()
        assert dialog.result() == 0
    finally:
        dialog.close()
        dialog.deleteLater()
    app.processEvents()
