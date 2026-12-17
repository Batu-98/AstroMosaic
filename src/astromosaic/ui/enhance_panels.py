"""Configure RC Astro panel enhancement and launch the enhancement build."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import replace

from PySide6.QtCore import Qt, Slot
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from astromosaic.pipeline.enhancement import (
    BxtSettings,
    EnhancementSettings,
    NxtSettings,
    ProjectEnhancement,
    settings_from_json,
)
from astromosaic.pipeline.project_enhancement import PanelEnhancementState
from astromosaic.storage.project import MosaicProject
from astromosaic.ui.mosaic_job import EnhancementStatusJob


class EnhancePanelsDialog(QDialog):
    """Configure BlurXTerminator/NoiseXTerminator settings and panel selection."""

    def __init__(
        self,
        project: MosaicProject,
        can_run: bool,
        run_hint: str,
        current_states: Mapping[int, str] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Enhance Panels")
        self.resize(540, 620)
        self._project = project
        self._can_run = can_run
        self._current_states: dict[int, str] = (
            dict(current_states) if current_states is not None else {}
        )
        self._states: tuple[PanelEnhancementState, ...] = ()
        self._job: EnhancementStatusJob | None = None
        self._dismiss_pending = False
        self.run_requested = False

        enhancement = project.enhancement
        bxt = enhancement.settings.bxt
        bxt_defaults = bxt if bxt is not None else BxtSettings()
        nxt = enhancement.settings.nxt
        nxt_defaults = nxt if nxt is not None else NxtSettings()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        self.enabled_check = QCheckBox("Enhance panels with RC Astro")
        self.enabled_check.setChecked(enhancement.enabled)
        self.enabled_check.toggled.connect(self._sync_controls)
        self.enabled_check.toggled.connect(self._update_run_button)
        layout.addWidget(self.enabled_check)

        self.bxt_group = QGroupBox("BlurXTerminator")
        layout.addWidget(self.bxt_group)
        bxt_form = QFormLayout(self.bxt_group)
        bxt_form.setVerticalSpacing(6)
        bxt_form.setHorizontalSpacing(10)

        self.bxt_enabled = QCheckBox("Enable BlurXTerminator")
        self.bxt_enabled.setChecked(bxt is not None)
        self.bxt_enabled.toggled.connect(self._sync_controls)
        bxt_form.addRow(self.bxt_enabled)

        self.bxt_correct_only = QCheckBox("Correct only")
        self.bxt_correct_only.setChecked(bxt_defaults.correct_only)
        self.bxt_correct_only.toggled.connect(self._sync_controls)
        bxt_form.addRow(self.bxt_correct_only)

        self.sharpen_stars = self._unit_spin(
            bxt_defaults.sharpen_stars, "Star sharpening strength (0 to 1)."
        )
        bxt_form.addRow("Star sharpening", self.sharpen_stars)

        self.adjust_star_halos = self._unit_spin(
            bxt_defaults.adjust_star_halos, "Star halo adjustment (0 to 1)."
        )
        bxt_form.addRow("Star halos", self.adjust_star_halos)

        self.sharpen_nonstellar = self._unit_spin(
            bxt_defaults.sharpen_nonstellar, "Nonstellar sharpening strength (0 to 1)."
        )
        bxt_form.addRow("Nonstellar sharpening", self.sharpen_nonstellar)

        self.auto_nonstellar_radius = QCheckBox("Automatic nonstellar radius")
        self.auto_nonstellar_radius.setChecked(bxt_defaults.auto_nonstellar_radius)
        bxt_form.addRow(self.auto_nonstellar_radius)

        self.sky_only = QCheckBox("Limit to sky")
        self.sky_only.setChecked(bxt_defaults.sky_only)
        bxt_form.addRow(self.sky_only)

        self.nxt_group = QGroupBox("NoiseXTerminator")
        layout.addWidget(self.nxt_group)
        nxt_form = QFormLayout(self.nxt_group)
        nxt_form.setVerticalSpacing(6)
        nxt_form.setHorizontalSpacing(10)

        self.nxt_enabled = QCheckBox("Enable NoiseXTerminator")
        self.nxt_enabled.setChecked(nxt is not None)
        self.nxt_enabled.toggled.connect(self._sync_controls)
        nxt_form.addRow(self.nxt_enabled)

        self.denoise = self._unit_spin(
            nxt_defaults.denoise, "Denoise strength (0 to 1)."
        )
        nxt_form.addRow("Denoise", self.denoise)

        self.separate_color = QCheckBox("Separate color strength")
        self.separate_color.setChecked(nxt_defaults.denoise_color is not None)
        self.separate_color.toggled.connect(self._sync_controls)
        nxt_form.addRow(self.separate_color)

        self.denoise_color = self._unit_spin(
            nxt_defaults.denoise_color
            if nxt_defaults.denoise_color is not None
            else nxt_defaults.denoise,
            "Color denoise strength (0 to 1).",
        )
        nxt_form.addRow("Color denoise", self.denoise_color)

        self.iterations = QSpinBox()
        self.iterations.setRange(1, 5)
        self.iterations.setValue(nxt_defaults.iterations)
        self.iterations.setToolTip("Number of NoiseXTerminator iterations (1 to 5).")
        nxt_form.addRow("Iterations", self.iterations)

        panels_group = QGroupBox("Panels")
        layout.addWidget(panels_group, 1)
        panels_layout = QVBoxLayout(panels_group)
        panels_layout.setContentsMargins(10, 8, 10, 8)
        panels_layout.setSpacing(6)

        self.panel_list = QListWidget()
        for panel in project.panels:
            item = QListWidgetItem(panel.source.path.name)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(
                Qt.CheckState.Checked if panel.enhance else Qt.CheckState.Unchecked
            )
            self.panel_list.addItem(item)
        self.panel_list.itemChanged.connect(self._update_summary_labels)
        panels_layout.addWidget(self.panel_list)

        self.bxt_note_label = QLabel("")
        self.bxt_note_label.setProperty("muted", True)
        self.bxt_note_label.setWordWrap(True)
        self.bxt_note_label.setVisible(False)
        panels_layout.addWidget(self.bxt_note_label)

        self.cache_label = QLabel("")
        self.cache_label.setProperty("muted", True)
        self.cache_label.setWordWrap(True)
        panels_layout.addWidget(self.cache_label)

        self.status_label = QLabel("Checking panels…")
        self.status_label.setProperty("muted", True)
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        self.run_hint_label = QLabel(run_hint if not can_run else "")
        self.run_hint_label.setProperty("muted", True)
        self.run_hint_label.setWordWrap(True)
        self.run_hint_label.setVisible(not can_run and bool(run_hint))
        layout.addWidget(self.run_hint_label)

        self.error_label = QLabel("")
        self.error_label.setWordWrap(True)
        self.error_label.setVisible(False)
        layout.addWidget(self.error_label)

        buttons = QDialogButtonBox()
        self.run_button = QPushButton("Run")
        self.run_button.setProperty("primary", True)
        self.run_button.clicked.connect(self._accept_run)
        self.apply_button = QPushButton("Apply")
        self.apply_button.clicked.connect(self._accept_apply)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.clicked.connect(self.reject)
        buttons.addButton(self.run_button, QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton(self.apply_button, QDialogButtonBox.ButtonRole.ApplyRole)
        buttons.addButton(self.cancel_button, QDialogButtonBox.ButtonRole.RejectRole)
        layout.addWidget(buttons)

        self._sync_controls()
        self._refresh_panel_rows()
        self._update_summary_labels()
        self._start_check()

    @staticmethod
    def _unit_spin(value: float, tooltip: str) -> QDoubleSpinBox:
        spin = QDoubleSpinBox()
        spin.setDecimals(2)
        spin.setRange(0.0, 1.0)
        spin.setSingleStep(0.05)
        spin.setValue(value)
        spin.setToolTip(tooltip)
        return spin

    def _preview_project(self) -> MosaicProject:
        return replace(
            self._project,
            enhancement=replace(
                self._project.enhancement,
                enabled=True,
                settings=EnhancementSettings(BxtSettings(), NxtSettings()),
            ),
            panels=tuple(replace(panel, enhance=True) for panel in self._project.panels),
        )

    def _start_check(self) -> None:
        if not self._project.panels:
            self.status_label.setText("")
            self._update_run_button()
            return
        self._job = EnhancementStatusJob(self._preview_project(), self)
        self._job.finished.connect(self._finish_check)
        self.status_label.setText("Checking panels…")
        self._update_run_button()
        self._job.start()

    @Slot()
    def _finish_check(self) -> None:
        job, self._job = self._job, None
        if job is None:
            return
        job.deleteLater()
        if self._dismiss_pending:
            super().reject()
            return
        if job.result is not None and not job.cancellation_requested:
            self._states = job.result
            self.status_label.setText("")
        else:
            self.status_label.setText(job.error or "Could not check panels.")
        self._refresh_panel_rows()
        self._update_summary_labels()
        self._update_run_button()

    @Slot()
    def _update_run_button(self) -> None:
        self.run_button.setEnabled(
            self._can_run and self._job is None and self.enabled_check.isChecked()
        )

    def _stop_check_job(self) -> None:
        job = self._job
        if job is None:
            return
        try:
            job.finished.disconnect(self._finish_check)
        except (RuntimeError, TypeError):
            pass
        job.cancel()
        job.wait()
        job.deleteLater()
        self._job = None

    def _refresh_panel_rows(self) -> None:
        for index, panel in enumerate(self._project.panels):
            item = self.panel_list.item(index)
            if item is None:
                continue
            name = panel.source.path.name
            current_state = self._current_states.get(index)
            if not (self._project.enhancement.enabled and panel.enhance):
                item.setText(f"{name} — Off")
            elif current_state is not None:
                item.setText(f"{name} — {current_state}")
            else:
                item.setText(name)
            tooltip = self._states[index].bxt_note if index < len(self._states) else None
            item.setToolTip(tooltip or "")

    @Slot()
    def _sync_controls(self) -> None:
        enabled = self.enabled_check.isChecked()
        bxt_on = enabled and self.bxt_enabled.isChecked()
        bxt_manual = bxt_on and not self.bxt_correct_only.isChecked()
        self.bxt_group.setEnabled(enabled)
        self.bxt_correct_only.setEnabled(bxt_on)
        self.sharpen_stars.setEnabled(bxt_manual)
        self.adjust_star_halos.setEnabled(bxt_manual)
        self.sharpen_nonstellar.setEnabled(bxt_manual)
        self.auto_nonstellar_radius.setEnabled(bxt_on)
        self.sky_only.setEnabled(bxt_on)

        nxt_on = enabled and self.nxt_enabled.isChecked()
        self.nxt_group.setEnabled(enabled)
        self.denoise.setEnabled(nxt_on)
        self.separate_color.setEnabled(nxt_on)
        self.denoise_color.setEnabled(nxt_on and self.separate_color.isChecked())
        self.iterations.setEnabled(nxt_on)

        self.panel_list.setEnabled(enabled)
        self.error_label.setVisible(False)
        self._update_summary_labels()
        self._update_run_button()

    @Slot()
    def _update_summary_labels(self) -> None:
        checked = [
            index
            for index in range(self.panel_list.count())
            if (item := self.panel_list.item(index)) is not None
            and item.checkState() == Qt.CheckState.Checked
        ]
        total_bytes = sum(
            self._states[index].entry_bytes for index in checked if index < len(self._states)
        )
        gb = total_bytes / (1024**3)
        self.cache_label.setText(
            f"About {gb:.1f} GB of cache for {len(checked)} panel(s) (default limit 20 GB)"
        )
        bxt_skipped = sum(
            1
            for state in self._states
            if state.bxt_note is not None
        )
        show_note = (
            bxt_skipped > 0
            and self.enabled_check.isChecked()
            and self.bxt_enabled.isChecked()
        )
        self.bxt_note_label.setText(
            f"BlurXTerminator does not run on {bxt_skipped} panel(s)." if show_note else ""
        )
        self.bxt_note_label.setVisible(show_note)

    def _current_settings(self) -> EnhancementSettings:
        bxt = (
            BxtSettings(
                correct_only=self.bxt_correct_only.isChecked(),
                sharpen_stars=self.sharpen_stars.value(),
                adjust_star_halos=self.adjust_star_halos.value(),
                sharpen_nonstellar=self.sharpen_nonstellar.value(),
                auto_nonstellar_radius=self.auto_nonstellar_radius.isChecked(),
                sky_only=self.sky_only.isChecked(),
            )
            if self.bxt_enabled.isChecked()
            else None
        )
        nxt = (
            NxtSettings(
                denoise=self.denoise.value(),
                denoise_color=(
                    self.denoise_color.value() if self.separate_color.isChecked() else None
                ),
                iterations=self.iterations.value(),
            )
            if self.nxt_enabled.isChecked()
            else None
        )
        return EnhancementSettings(bxt=bxt, nxt=nxt)

    def _validated_settings(self) -> EnhancementSettings:
        return settings_from_json(json.loads(self._current_settings().canonical()))

    def result_project(self) -> MosaicProject:
        """Return the project with updated enhancement settings and panel flags."""
        panels = tuple(
            replace(
                panel,
                enhance=(
                    (item := self.panel_list.item(index)) is not None
                    and item.checkState() == Qt.CheckState.Checked
                ),
            )
            for index, panel in enumerate(self._project.panels)
        )
        enhancement = ProjectEnhancement(
            enabled=self.enabled_check.isChecked(),
            settings=self._validated_settings(),
            tools=self._project.enhancement.tools,
        )
        return replace(self._project, panels=panels, enhancement=enhancement)

    @Slot()
    def _accept_run(self) -> None:
        if not self.enabled_check.isChecked():
            self.run_requested = False
            return
        self.run_requested = True
        self.accept()
        if self.result() != QDialog.DialogCode.Accepted:
            self.run_requested = False

    @Slot()
    def _accept_apply(self) -> None:
        self.run_requested = False
        self.accept()

    def accept(self) -> None:
        if not self.enabled_check.isChecked():
            self.run_requested = False
        if self.enabled_check.isChecked() and not (
            self.bxt_enabled.isChecked() or self.nxt_enabled.isChecked()
        ):
            self.error_label.setText("Enable at least one product.")
            self.error_label.setVisible(True)
            return
        try:
            self._validated_settings()
        except ValueError as error:
            self.error_label.setText(str(error))
            self.error_label.setVisible(True)
            return
        self._stop_check_job()
        super().accept()

    def reject(self) -> None:
        if self._job is None:
            super().reject()
        else:
            self._dismiss_pending = True
            self._job.cancel()
            self.status_label.setText("Cancelling panel check…")

    def closeEvent(self, event: QCloseEvent) -> None:
        self._stop_check_job()
        super().closeEvent(event)
