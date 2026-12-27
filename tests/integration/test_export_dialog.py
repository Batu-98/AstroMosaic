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
        dialog.destination_edit.setText(str(tmp_path / "custom.webp"))
        dialog.formats.setCurrentText("TIFF")
        assert dialog.destination_edit.text() == str(tmp_path / "custom.webp")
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

        from astromosaic.io.output_format import DEFAULT_PHOTO

        monkeypatch.setattr(ExportReview, "exec", accept_with_alpha)
        result = window._confirm_export_review(description)
        assert result == (
            TIFF,
            tmp_path / "confirmed.tiff",
            tmp_path / "confirmed-alpha.tif",
            DEFAULT_PHOTO,
        )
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


def test_photo_options_visibility_resolve_and_depth_memory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    from astromosaic.io.output_format import PhotoOptions
    from astromosaic.ui.export_review import (
        FITS,
        JPEG,
        PNG,
        TIFF,
        ExportDescription,
        ExportReview,
    )

    photo_desc = ExportDescription(
        (("Intent", "sRGB photo"), ("Dimensions", "1,000 × 800 px")),
        (TIFF, PNG, JPEG, FITS),
        True,
        False,
        layer="sky",
        width=1000,
        height=800,
        channels=3,
    )
    dialog = ExportReview(photo_desc, None, destination=tmp_path / "out.tiff")
    try:
        dialog.show()
        assert dialog._depth_row is not None
        assert dialog.transparency_box is not None
        assert dialog.quality_box is not None
        assert dialog._photo_note is not None

        assert dialog._depth_row.isVisible()
        assert dialog._depth_buttons[8].isVisible()
        assert dialog._depth_buttons[16].isVisible()
        assert dialog._depth_buttons[32].isVisible()
        assert dialog.transparency_box.isVisible()
        assert not dialog.quality_box.isVisible()
        assert not dialog._photo_note.isVisible()
        assert dialog.photo_options == PhotoOptions(bit_depth=16, alpha=True, quality=None)
        assert dialog.photo_options.resolve("TIFF").bit_depth == 16
        tiff_16_size = dialog._size_label.text()
        assert tiff_16_size.endswith("uncompressed")
        dialog._depth_buttons[32].click()
        assert dialog.photo_options.resolve("TIFF").bit_depth == 32
        assert dialog._size_label.text() != tiff_16_size

        dialog.formats.setCurrentText("PNG")
        assert dialog._depth_row.isVisible()
        assert dialog._depth_buttons[8].isVisible()
        assert dialog._depth_buttons[16].isVisible()
        assert not dialog._depth_buttons[32].isVisible()
        assert dialog.transparency_box.isVisible()
        assert not dialog.quality_box.isVisible()
        assert not dialog._photo_note.isVisible()
        assert dialog._size_label.text().startswith("up to ~")
        dialog._depth_buttons[8].click()
        assert dialog.photo_options.resolve("PNG").bit_depth == 8

        dialog.formats.setCurrentText("JPEG")
        assert not dialog._depth_row.isVisible()
        assert not dialog.transparency_box.isVisible()
        assert dialog.quality_box.isVisible()
        assert dialog._photo_note.isVisible()
        assert dialog._photo_note.text() == "8-bit, without transparency."
        assert dialog._size_label.text().startswith("up to ~")
        dialog.quality_box.setValue(82)
        assert dialog.photo_options == PhotoOptions(bit_depth=8, alpha=None, quality=82)
        assert dialog.photo_options.resolve("JPEG").quality == 82

        dialog.formats.setCurrentText("FITS")
        assert dialog._depth_row.isVisible()
        assert not dialog._depth_buttons[8].isVisible()
        assert dialog._depth_buttons[16].isVisible()
        assert dialog._depth_buttons[32].isVisible()
        assert not dialog.transparency_box.isVisible()
        assert not dialog.quality_box.isVisible()
        assert dialog._photo_note.isVisible()
        assert "clipped" not in dialog._photo_note.text()
        assert dialog.photo_options.resolve("FITS").bit_depth == 32
        dialog._depth_buttons[16].click()
        assert "Values outside 0-1 are clipped." in dialog._photo_note.text()
        assert dialog.photo_options.resolve("FITS").bit_depth == 16

        dialog.formats.setCurrentText("TIFF")
        assert dialog.photo_options.resolve("TIFF").bit_depth == 32
        dialog.formats.setCurrentText("PNG")
        assert dialog.photo_options.resolve("PNG").bit_depth == 8
    finally:
        dialog.close()
        dialog.deleteLater()

    sci_desc = ExportDescription(
        (("Intent", "Linear mosaic"),),
        (TIFF, FITS),
        False,
        False,
        layer="sky",
    )
    sci_dialog = ExportReview(sci_desc, None, destination=tmp_path / "sci.tiff")
    try:
        assert sci_dialog._depth_row is None
        assert sci_dialog.transparency_box is None
        assert sci_dialog.quality_box is None
        assert sci_dialog._photo_note is None
        assert sci_desc.size_text(TIFF) == ""
    finally:
        sci_dialog.deleteLater()
    app.processEvents()


def test_remembered_photo_choices_and_jpeg_side_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _app(monkeypatch)
    from astromosaic.io.output_format import (
        DEFAULT_DEPTH,
        DEFAULT_PHOTO,
        DEFAULT_QUALITY,
        JPEG_MAX_SIDE,
    )
    from astromosaic.io.output_size import check_photo_sides
    from astromosaic.ui.export_review import (
        FITS,
        JPEG,
        PNG,
        TIFF,
        ExportChoices,
        ExportDescription,
        ExportReview,
    )

    photo_desc = ExportDescription(
        (("Intent", "sRGB photo"), ("Dimensions", "100 × 80 px")),
        (TIFF, PNG, JPEG, FITS),
        True,
        False,
        layer="sky",
        width=100,
        height=80,
        channels=3,
    )
    saved = ExportChoices(
        format_name="JPEG",
        depths={"TIFF": 8, "PNG": 8, "JPEG": 8, "FITS": 16},
        alpha=False,
        quality=77,
    )
    dialog = ExportReview(photo_desc, None, destination=tmp_path / "out.tiff", remembered=saved)
    try:
        assert dialog.output == JPEG
        assert dialog.destination_edit.text() == str(tmp_path / "out.jpg")
        assert dialog.choices == saved
    finally:
        dialog.deleteLater()

    bad = ExportChoices(
        format_name="UNKNOWN",
        depths={"TIFF": 12, "PNG": 32, "JPEG": 16, "FITS": 8},
        alpha="yes",  # type: ignore[arg-type]
        quality=999,
    )
    fallback = ExportReview(photo_desc, None, destination=tmp_path / "out.tiff", remembered=bad)
    try:
        assert fallback.output == TIFF
        assert fallback.choices.depths["TIFF"] == DEFAULT_DEPTH["TIFF"]
        assert fallback.choices.depths["PNG"] == DEFAULT_DEPTH["PNG"]
        assert fallback.choices.depths["FITS"] == DEFAULT_DEPTH["FITS"]
        assert fallback.choices.alpha is True
        assert fallback.choices.quality == DEFAULT_QUALITY
    finally:
        fallback.deleteLater()

    jpeg_enc = DEFAULT_PHOTO.resolve("JPEG")
    with pytest.raises(ValueError) as exc:
        check_photo_sides(jpeg_enc, JPEG_MAX_SIDE + 1, 100)
    side_reason = str(exc.value)
    big_desc = ExportDescription(
        (("Intent", "sRGB photo"),),
        (TIFF, PNG, JPEG, FITS),
        True,
        False,
        layer="sky",
        oversized=((JPEG, side_reason),),
        width=JPEG_MAX_SIDE + 1,
        height=100,
        channels=3,
    )
    big_dialog = ExportReview(big_desc, None, remembered=saved)
    try:
        assert big_dialog.output == TIFF
        assert not big_dialog._format_buttons[2].isEnabled()
        assert big_dialog._format_buttons[2].toolTip() == side_reason
    finally:
        big_dialog.deleteLater()
    app.processEvents()


def test_the_output_limit_follows_the_chosen_encoding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A grid too large for the default TIFF still exports with fewer bytes per pixel."""
    app = _app(monkeypatch)
    from PySide6.QtWidgets import QDialogButtonBox

    from astromosaic.ui.export_review import FITS, JPEG, PNG, TIFF, ExportDescription, ExportReview

    description = ExportDescription(
        (("Dimensions", "1,000 x 1,000 px"),), (TIFF, PNG, JPEG, FITS), True, True,
        layer="composition", width=1000, height=1000, limit=7_900_000,
    )
    dialog = ExportReview(description, None, destination=tmp_path / "wide.tiff")
    try:
        buttons = dialog.findChild(QDialogButtonBox)
        assert buttons is not None and dialog.transparency_box is not None
        export = buttons.button(QDialogButtonBox.StandardButton.Ok)
        assert not export.isEnabled() and "output limit" in dialog.error_label.text()
        dialog._depth_buttons[8].click()
        assert export.isEnabled() and not dialog.error_label.text()
        dialog._depth_buttons[16].click()
        assert not export.isEnabled()
        dialog.transparency_box.setChecked(False)
        assert export.isEnabled()
        dialog.formats.setCurrentText("FITS")
        assert not export.isEnabled()
        dialog.formats.setCurrentText("PNG")
        assert export.isEnabled()
    finally:
        dialog.deleteLater()
    app.processEvents()


def test_photo_size_and_smooth_downsizing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app = _app(monkeypatch)
    from astromosaic.io.output_format import JPEG_MAX_SIDE
    from astromosaic.ui.export_review import (
        JPEG,
        TIFF,
        XISF,
        ExportChoices,
        ExportDescription,
        ExportReview,
    )

    wide = JPEG_MAX_SIDE + 1
    description = ExportDescription(
        (
            ("Dimensions", f"{wide:,} × 1,000 px"),
            ("Grid", "Fitted\n120 arcsec/px · Rotation 3°"),
            ("Crop", "4, 2 · 90 × 80 px"),
        ),
        (TIFF, JPEG), True, False,
        oversized=((JPEG, "too wide"),), width=wide, height=1000, limit=300_000_000,
        scale_arcsec=120.0,
    )
    dialog = ExportReview(description, None, destination=tmp_path / "wide.tiff")
    try:
        assert dialog.size_box is not None and dialog.smooth_box is not None
        assert dialog._smooth_note is not None and dialog._dimensions_label is not None
        assert (dialog.photo_options.size_percent, dialog.photo_options.smooth) == (100, False)
        assert not dialog._export_button.isEnabled()
        assert not dialog._format_buttons[1].isEnabled()
        assert dialog._smooth_note.isHidden()
        dialog.show()

        dialog.size_box.setValue(50)
        layout = dialog.layout()
        assert layout is not None
        assert dialog.height() >= layout.totalHeightForWidth(dialog.width())
        assert dialog._dimensions_label.text() == f"{wide // 2:,} × 500 px"
        assert [label.text() for _, _, label in dialog._grid_labels] == [
            "Fitted\n240 arcsec/px · Rotation 3°", "4, 2 · 90 × 80 px at full size",
        ]
        assert dialog._export_button.isEnabled() and dialog._format_buttons[1].isEnabled()
        assert not dialog._smooth_note.isHidden()
        dialog.smooth_box.setChecked(True)
        assert dialog._smooth_note.isHidden()
        assert (dialog.photo_options.size_percent, dialog.photo_options.smooth) == (50, True)
        choices = dialog.choices
        assert choices.smooth
    finally:
        dialog.deleteLater()

    again = ExportReview(description, None, remembered=choices)
    try:  # the averaging is a preference; a reduced size is not kept
        assert (again.photo_options.size_percent, again.photo_options.smooth) == (100, True)
    finally:
        again.deleteLater()

    linear = ExportReview(ExportDescription((), (TIFF, XISF), False, False), None)
    try:
        assert linear.size_box is None and linear.smooth_box is None
        assert ExportChoices("TIFF", {}, True, 95).smooth is False
    finally:
        linear.deleteLater()
    app.processEvents()
