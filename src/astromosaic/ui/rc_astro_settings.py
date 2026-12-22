"""Edit and check per-user preferences for the external RC Astro CLI."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QSettings, Qt, QUrl, Signal, Slot
from PySide6.QtGui import QCloseEvent, QDesktopServices
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from astromosaic.core.job import JobContext
from astromosaic.external.rc_astro import (
    ComputeDevice,
    ProductInfo,
    RcAstroSetup,
    find_executable,
    probe,
)
from astromosaic.ui.mosaic_job import BackgroundJob
from astromosaic.ui.widgets import add_path_row

_EXECUTABLE_KEY = "rc_astro/executable"
_DEVICE_KEY = "rc_astro/device"
_NOT_FOUND_MESSAGE = "Not found: install the RC Astro CLI or browse to rc-astro.exe"


def _settings() -> QSettings:
    settings = QSettings("AstroMosaic", "AstroMosaic")
    settings.setFallbacksEnabled(False)
    return settings


def _path(value: object) -> Path | None:
    if isinstance(value, str) and (text := value.strip()):
        return Path(text).absolute()
    return None


def _device(value: object) -> str | None:
    if isinstance(value, str) and (text := value.strip()):
        return text
    return None


@dataclass(frozen=True)
class RcAstroPreferences:
    """Per-user settings for the external RC Astro CLI."""

    executable: Path | None = None
    device: str | None = None


def load_rc_astro_preferences() -> RcAstroPreferences:
    """Load per-user RC Astro CLI path and compute device."""
    settings = _settings()
    return RcAstroPreferences(
        executable=_path(settings.value(_EXECUTABLE_KEY, "")),
        device=_device(settings.value(_DEVICE_KEY, "")),
    )


def save_rc_astro_preferences(prefs: RcAstroPreferences) -> None:
    """Save per-user RC Astro CLI path and compute device."""
    settings = _settings()
    settings.setValue(_EXECUTABLE_KEY, str(prefs.executable or ""))
    settings.setValue(_DEVICE_KEY, prefs.device or "")
    settings.sync()
    if settings.status() != QSettings.Status.NoError:
        raise OSError("Could not save the RC Astro settings. Check settings access.")


def locate_rc_astro(prefs: RcAstroPreferences) -> Path | None:
    """Locate the configured or system RC Astro CLI without starting a process."""
    return find_executable(prefs.executable)


@dataclass(frozen=True)
class _ProbeOutcome:
    setup: RcAstroSetup | None


class _RcAstroProbeJob(BackgroundJob[_ProbeOutcome]):
    def __init__(self, configured_executable: Path | None, parent: QDialog) -> None:
        super().__init__(parent)
        self.configured_executable = configured_executable

    def perform(self, context: JobContext) -> _ProbeOutcome:
        context.check_cancelled()
        resolved = find_executable(self.configured_executable)
        if resolved is None:
            return _ProbeOutcome(setup=None)
        context.check_cancelled()
        return _ProbeOutcome(setup=probe(resolved))


def _format_product_line(product: ProductInfo) -> str:
    state = "Licensed" if product.licensed else "Not licensed"
    if product.license_status:
        state = f"{state} ({product.license_status})"
    versions = ", ".join(f"{version:g}" for version in product.ml_versions) or "none"
    return f"{product.display_name}: {state} — ML {versions}"


class RcAstroSettings(QDialog):
    """Per-user preferences dialog for locating and inspecting the RC Astro CLI."""

    operation_summary = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("RC Astro Settings")
        self.resize(620, 440)
        self._job: _RcAstroProbeJob | None = None
        self._dismiss_pending = False
        self._activation_url: str | None = None

        prefs = load_rc_astro_preferences()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        intro = QLabel(
            "Configure the external RC Astro CLI executable and compute device. "
            "AstroMosaic invokes your locally installed CLI without modifying original files."
        )
        intro.setProperty("muted", True)
        intro.setWordWrap(True)
        layout.addWidget(intro)

        self._fields = QWidget(self)
        fields = QVBoxLayout(self._fields)
        fields.setContentsMargins(0, 0, 0, 0)
        fields.setSpacing(10)
        layout.addWidget(self._fields)

        cli_group = QGroupBox("RC Astro CLI")
        fields.addWidget(cli_group)
        cli_form = QFormLayout(cli_group)
        cli_form.setVerticalSpacing(8)
        cli_form.setHorizontalSpacing(10)
        self.executable = add_path_row(
            self, cli_form, "CLI executable", prefs.executable, "Programs (*.exe)"
        )
        self.executable.setPlaceholderText("Detected automatically")
        self.executable.setToolTip(
            "Path to rc-astro.exe. Leave blank to detect from PATH or Program Files."
        )

        self.device_combo = QComboBox()
        self.device_combo.setToolTip("Compute device passed to RC Astro, or Automatic.")
        cli_form.addRow("Compute device", self.device_combo)

        status_group = QGroupBox("CLI Status")
        layout.addWidget(status_group)
        status_form = QFormLayout(status_group)
        status_form.setVerticalSpacing(6)
        status_form.setHorizontalSpacing(10)

        self.status_label = self._readonly_label("Checking RC Astro CLI…", wrap=True)
        self.executable_path_label = self._readonly_label("—", wrap=True, selectable=True)
        self.cli_version_label = self._readonly_label("—")
        self.schema_version_label = self._readonly_label("—")
        status_form.addRow("Status", self.status_label)
        status_form.addRow("Executable", self.executable_path_label)
        status_form.addRow("CLI version", self.cli_version_label)
        status_form.addRow("Schema version", self.schema_version_label)

        products_group = QGroupBox("Products")
        layout.addWidget(products_group)
        self._products_layout = QVBoxLayout(products_group)
        self._products_layout.setContentsMargins(10, 8, 10, 8)
        self._products_layout.setSpacing(4)
        self.product_labels: list[QLabel] = []
        self._set_products({})

        self._populate_devices((), prefs.device)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        self.save_button: QPushButton | None = buttons.button(
            QDialogButtonBox.StandardButton.Save
        )
        if self.save_button is not None:
            self.save_button.setProperty("primary", True)
        self.recheck_button = buttons.addButton(
            "Re-check", QDialogButtonBox.ButtonRole.ActionRole
        )
        self.recheck_button.setProperty("subtle", True)
        self.recheck_button.clicked.connect(self._start_check)
        self.account_button = buttons.addButton(
            "Open RC Astro account", QDialogButtonBox.ButtonRole.ActionRole
        )
        self.account_button.setProperty("subtle", True)
        self.account_button.setEnabled(False)
        self.account_button.clicked.connect(self._open_account)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self._start_check()

    @staticmethod
    def _readonly_label(
        text: str, *, wrap: bool = False, selectable: bool = False
    ) -> QLabel:
        label = QLabel(text)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(wrap)
        if selectable:
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        return label

    def _current_device(self) -> str | None:
        data = self.device_combo.currentData()
        if isinstance(data, str) and (text := data.strip()):
            return text
        return None

    def _preferences(self) -> RcAstroPreferences:
        return RcAstroPreferences(
            executable=_path(self.executable.text()),
            device=self._current_device(),
        )

    def _populate_devices(
        self, devices: tuple[ComputeDevice, ...], selected_id: str | None
    ) -> None:
        self.device_combo.clear()
        self.device_combo.addItem("Automatic", None)
        for device in devices:
            if device.name and device.name != device.id:
                label = f"{device.name} ({device.id})"
            else:
                label = device.id
            self.device_combo.addItem(label, device.id)

        if selected_id is None:
            self.device_combo.setCurrentIndex(0)
            return

        for index in range(self.device_combo.count()):
            if self.device_combo.itemData(index) == selected_id:
                self.device_combo.setCurrentIndex(index)
                return

        self.device_combo.addItem(f"{selected_id} (not found)", selected_id)
        self.device_combo.setCurrentIndex(self.device_combo.count() - 1)

    def _set_products(self, products: Mapping[str, ProductInfo]) -> None:
        for label in self.product_labels:
            self._products_layout.removeWidget(label)
            label.deleteLater()
        self.product_labels.clear()

        if not products:
            empty = self._readonly_label("No products reported.")
            empty.setProperty("muted", True)
            self._products_layout.addWidget(empty)
            self.product_labels.append(empty)
            return

        for product in products.values():
            label = self._readonly_label(_format_product_line(product), wrap=True)
            self._products_layout.addWidget(label)
            self.product_labels.append(label)

    def _set_busy(self, busy: bool) -> None:
        self._fields.setEnabled(not busy)
        if self.save_button is not None:
            self.save_button.setEnabled(not busy)
        self.recheck_button.setEnabled(not busy)
        self.account_button.setEnabled(not busy and self._activation_url is not None)

    @Slot()
    def _open_account(self) -> None:
        if self._activation_url:
            QDesktopServices.openUrl(QUrl(self._activation_url))

    @Slot()
    def _start_check(self) -> None:
        if self._job is not None:
            return
        self._job = _RcAstroProbeJob(_path(self.executable.text()), self)
        self._job.finished.connect(self._finish_check)
        self._set_busy(True)
        message = "Checking RC Astro CLI…"
        self.status_label.setText(message)
        self.operation_summary.emit(message)
        self._job.start()

    @Slot()
    def _finish_check(self) -> None:
        job, self._job = self._job, None
        assert job is not None
        job.deleteLater()
        if self._dismiss_pending:
            self.operation_summary.emit("RC Astro CLI check cancelled.")
            super().reject()
            return

        selected_device = self._current_device()
        if job.result is None:
            self._activation_url = None
            self.status_label.setText(job.error or "RC Astro CLI probe failed.")
            self.executable_path_label.setText("—")
            self.cli_version_label.setText("—")
            self.schema_version_label.setText("—")
            self._set_products({})
            self._populate_devices((), selected_device)
            self.operation_summary.emit("RC Astro CLI check failed.")
        elif job.result.setup is None:
            self._activation_url = None
            self.status_label.setText(_NOT_FOUND_MESSAGE)
            self.executable_path_label.setText("—")
            self.cli_version_label.setText("—")
            self.schema_version_label.setText("—")
            self._set_products({})
            self._populate_devices((), selected_device)
            self.operation_summary.emit("RC Astro CLI not found.")
        else:
            setup = job.result.setup
            self._activation_url = setup.activation_url
            self.status_label.setText("Found")
            self.executable_path_label.setText(str(setup.executable))
            self.cli_version_label.setText(setup.cli_version or "—")
            self.schema_version_label.setText(str(setup.schema_version))
            self._set_products(setup.products)
            self._populate_devices(setup.devices, selected_device)
            self.operation_summary.emit("RC Astro CLI check completed.")

        self._set_busy(False)

    def accept(self) -> None:
        if self._job is not None:
            return
        try:
            save_rc_astro_preferences(self._preferences())
        except OSError as error:
            self.status_label.setText(str(error))
            self.operation_summary.emit("Could not save RC Astro settings.")
            return
        super().accept()

    def reject(self) -> None:
        if self._job is None:
            super().reject()
        else:
            self._dismiss_pending = True
            self._job.cancel()
            self.status_label.setText("Cancelling RC Astro check…")

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._job is not None:
            self._dismiss_pending = True
            self._job.cancel()
            self.status_label.setText("Cancelling RC Astro check…")
            event.ignore()
            return
        super().closeEvent(event)
