"""Inline Enhance tab for configuring and running RC Astro panel enhancement."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Mapping

from PySide6.QtCore import QSettings, QSignalBlocker, QSize, Qt, Signal, Slot
from PySide6.QtWidgets import (
    QCheckBox,
    QDoubleSpinBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStyle,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from astromosaic.pipeline.enhancement import (
    BxtSettings,
    EnhancementSettings,
    NxtSettings,
    settings_from_json,
)
from astromosaic.pipeline.project_enhancement import PanelEnhancementState
from astromosaic.storage.project import MosaicProject
from astromosaic.ui.appearance import theme_tokens
from astromosaic.ui.icons import ui_icon
from astromosaic.ui.widgets import CollapsibleSection, ToggleSwitch

_STATUS_ORDER: tuple[str, ...] = ("Enhanced", "Missing", "Outdated", "Off")


def _format_size(size_bytes: int) -> str:
    megabytes = max(1, round(size_bytes / 1_000_000))
    if megabytes >= 1000:
        return f"{size_bytes / 1_000_000_000:.1f} GB"
    return f"{megabytes} MB"


class EnhanceTab(QFrame):
    """Right-dock tab for RC Astro enhancement settings and selected-panel toggles."""

    settings_edited = Signal(bool, object)
    panels_toggled = Signal(object, bool)
    run_requested = Signal(object)
    settings_requested = Signal()

    def __init__(
        self,
        preferences: QSettings | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("enhanceTab")
        self.setMaximumWidth(540)

        self._selected_rows: tuple[int, ...] = ()
        self._selected_enhanced_rows: tuple[int, ...] = ()
        self._all_selected_enhanced = False
        self._can_edit = False
        self._can_edit_settings = False
        self._can_run = False
        self._has_enabled_panel = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 10)
        outer.setSpacing(8)

        self.title_label = QLabel("Enhance", self)
        self.title_label.setProperty("sectionTitle", True)
        outer.addWidget(self.title_label)

        self.selection_label = QLabel("No panel selected", self)
        self.selection_label.setProperty("muted", True)
        self.selection_label.setTextFormat(Qt.TextFormat.PlainText)
        self.selection_label.setWordWrap(True)
        outer.addWidget(self.selection_label)

        self.selected_check = QCheckBox("Use enhanced version", self)
        self.selected_check.setToolTip(
            "Use the RC Astro enhanced copy of the panels selected in the table."
        )
        self.selected_check.setTristate(True)
        self.selected_check.clicked.connect(self._on_selected_clicked)
        outer.addWidget(self.selected_check)

        self.status_label = QLabel("", self)
        self.status_label.setProperty("muted", True)
        self.status_label.setWordWrap(True)
        outer.addWidget(self.status_label)

        self.bxt_note_label = QLabel("", self)
        self.bxt_note_label.setProperty("muted", True)
        self.bxt_note_label.setTextFormat(Qt.TextFormat.PlainText)
        self.bxt_note_label.setWordWrap(True)
        self.bxt_note_label.setVisible(False)
        outer.addWidget(self.bxt_note_label)

        self._scroll = QScrollArea(self)
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget(self._scroll)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 2, 0)
        layout.setSpacing(8)

        self.rc_astro_section = CollapsibleSection(
            "RC Astro",
            settings_key="panels/inspector/rc_astro",
            preferences=preferences,
            default_expanded=True,
            tooltip="Project-wide BlurXTerminator and NoiseXTerminator settings.",
            parent=content,
        )
        self.settings_button = QToolButton(self.rc_astro_section)
        self.settings_button.setObjectName("sectionHeaderButton")
        self.settings_button.setAutoRaise(True)
        hover = theme_tokens().elevated_hover
        self.settings_button.setStyleSheet(
            "QToolButton#sectionHeaderButton { padding: 0px; border: 0px; background: transparent; }"
            f"QToolButton#sectionHeaderButton:hover {{ background: {hover}; border-radius: 4px; }}"
        )
        self.settings_button.setIcon(ui_icon("settings", size=16))
        self.settings_button.setIconSize(QSize(16, 16))
        self.settings_button.setFixedSize(24, 24)
        self.settings_button.setToolTip("RC Astro settings: CLI location and processing device")
        self.settings_button.setAccessibleName("RC Astro settings")
        self.settings_button.clicked.connect(self.settings_requested.emit)
        self.rc_astro_section.add_header_widget(self.settings_button)
        self.enabled_check = ToggleSwitch("", self.rc_astro_section)
        self.enabled_check.setToolTip("Enhance with RC Astro")
        self.enabled_check.setAccessibleName("Enhance with RC Astro")
        self.enabled_check.toggled.connect(self._commit_settings)
        self.rc_astro_section.add_header_widget(self.enabled_check, leading=True)
        body = self.rc_astro_section.body
        body_layout = self.rc_astro_section.body_layout
        body_layout.setSpacing(6)

        bxt_row = QHBoxLayout()
        bxt_row.setContentsMargins(0, 2, 0, 0)
        bxt_row.setSpacing(6)
        self.bxt_enabled = QCheckBox("BlurXTerminator", body)
        self.bxt_enabled.toggled.connect(self._commit_settings)
        self.bxt_correct_only = QCheckBox("Correct only", body)
        self.bxt_correct_only.toggled.connect(self._commit_settings)
        self.sky_only = QCheckBox("Sky only", body)
        self.sky_only.toggled.connect(self._commit_settings)
        bxt_row.addWidget(self.bxt_enabled)
        bxt_row.addWidget(self.bxt_correct_only)
        bxt_row.addWidget(self.sky_only)
        bxt_row.addStretch(1)
        body_layout.addLayout(bxt_row)

        bxt_grid = QGridLayout()
        bxt_grid.setContentsMargins(0, 0, 0, 0)
        bxt_grid.setVerticalSpacing(4)
        bxt_grid.setHorizontalSpacing(6)
        self.sharpen_stars = self._unit_spin(
            BxtSettings().sharpen_stars, "Star sharpening strength (0 to 1).", body
        )
        self.sharpen_stars.editingFinished.connect(self._commit_settings)
        self.adjust_star_halos = self._unit_spin(
            BxtSettings().adjust_star_halos, "Star halo adjustment (0 to 1).", body
        )
        self.adjust_star_halos.editingFinished.connect(self._commit_settings)
        self.sharpen_nonstellar = self._unit_spin(
            BxtSettings().sharpen_nonstellar, "Nonstellar sharpening strength (0 to 1).", body
        )
        self.sharpen_nonstellar.editingFinished.connect(self._commit_settings)
        self.auto_nonstellar_radius = QCheckBox("Auto radius", body)
        self.auto_nonstellar_radius.toggled.connect(self._commit_settings)
        bxt_grid.addWidget(QLabel("Stars", body), 0, 0)
        bxt_grid.addWidget(self.sharpen_stars, 0, 1)
        bxt_grid.addWidget(QLabel("Halos", body), 0, 2)
        bxt_grid.addWidget(self.adjust_star_halos, 0, 3)
        bxt_grid.addWidget(QLabel("Nonstellar", body), 1, 0)
        bxt_grid.addWidget(self.sharpen_nonstellar, 1, 1)
        bxt_grid.addWidget(self.auto_nonstellar_radius, 1, 2, 1, 2)
        body_layout.addLayout(bxt_grid)

        self.nxt_enabled = QCheckBox("NoiseXTerminator", body)
        self.nxt_enabled.toggled.connect(self._commit_settings)
        body_layout.addWidget(self.nxt_enabled)

        nxt_grid = QGridLayout()
        nxt_grid.setContentsMargins(0, 0, 0, 0)
        nxt_grid.setVerticalSpacing(4)
        nxt_grid.setHorizontalSpacing(6)
        self.denoise = self._unit_spin(NxtSettings().denoise, "Denoise strength (0 to 1).", body)
        self.denoise.editingFinished.connect(self._commit_settings)
        self.iterations = QSpinBox(body)
        self.iterations.setRange(1, 5)
        self.iterations.setValue(NxtSettings().iterations)
        self.iterations.setMaximumWidth(72)
        self.iterations.setToolTip("Number of NoiseXTerminator iterations (1 to 5).")
        self.iterations.editingFinished.connect(self._commit_settings)
        self.separate_color = QCheckBox("Separate color", body)
        self.separate_color.toggled.connect(self._commit_settings)
        self.denoise_color = self._unit_spin(
            NxtSettings().denoise, "Color denoise strength (0 to 1).", body
        )
        self.denoise_color.editingFinished.connect(self._commit_settings)
        nxt_grid.addWidget(QLabel("Denoise", body), 0, 0)
        nxt_grid.addWidget(self.denoise, 0, 1)
        nxt_grid.addWidget(QLabel("Iterations", body), 0, 2)
        nxt_grid.addWidget(self.iterations, 0, 3)
        nxt_grid.addWidget(self.separate_color, 1, 0, 1, 2)
        nxt_grid.addWidget(QLabel("Color", body), 1, 2)
        nxt_grid.addWidget(self.denoise_color, 1, 3)
        body_layout.addLayout(nxt_grid)

        layout.addWidget(self.rc_astro_section)

        run_row = QHBoxLayout()
        run_row.setContentsMargins(0, 0, 0, 0)
        run_row.setSpacing(6)
        self.run_all_button = QPushButton("Run all", content)
        self.run_all_button.setProperty("primary", True)
        self.run_all_button.setToolTip(
            "Build enhanced copies of every panel that uses the enhanced version."
        )
        self.run_all_button.clicked.connect(self._run_all_clicked)
        self.run_selected_button = QPushButton("Run selected", content)
        self.run_selected_button.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.run_selected_button.setToolTip("Build enhanced copies of the selected panels only.")
        self.run_selected_button.clicked.connect(self._run_selected_clicked)
        run_row.addWidget(self.run_all_button, 1)
        run_row.addWidget(self.run_selected_button)
        layout.addLayout(run_row)

        self.run_hint_label = QLabel("", content)
        self.run_hint_label.setProperty("muted", True)
        self.run_hint_label.setWordWrap(True)
        self.run_hint_label.setVisible(False)
        layout.addWidget(self.run_hint_label)

        self.cache_label = QLabel("", content)
        self.cache_label.setProperty("muted", True)
        self.cache_label.setTextFormat(Qt.TextFormat.PlainText)
        self.cache_label.setWordWrap(True)
        self.cache_label.setToolTip(
            "Estimated disk space of the enhanced copies. They can be rebuilt at any time."
        )
        self.cache_label.setVisible(False)
        layout.addWidget(self.cache_label)

        self.error_label = QLabel("", content)
        self.error_label.setWordWrap(True)
        self.error_label.setVisible(False)
        layout.addWidget(self.error_label)

        layout.addStretch(1)
        self._scroll.setWidget(content)
        outer.addWidget(self._scroll, 1)

        self._sync_controls()
        outer_margins = outer.contentsMargins()
        content_margins = layout.contentsMargins()
        # Measure the section body too: it is hidden when the section starts collapsed.
        section_layout = self.rc_astro_section.layout()
        assert section_layout is not None
        section_margins = section_layout.contentsMargins()
        body_width = (
            self.rc_astro_section.body.minimumSizeHint().width()
            + section_margins.left()
            + section_margins.right()
        )
        needed = (
            max(content.minimumSizeHint().width(), body_width)
            + outer_margins.left()
            + outer_margins.right()
            + content_margins.left()
            + content_margins.right()
            + self.style().pixelMetric(QStyle.PixelMetric.PM_ScrollBarExtent)
        )
        self.setMinimumWidth(max(264, needed))

    @staticmethod
    def _unit_spin(value: float, tooltip: str, parent: QWidget) -> QDoubleSpinBox:
        spin = QDoubleSpinBox(parent)
        spin.setDecimals(2)
        spin.setRange(0.0, 1.0)
        spin.setSingleStep(0.05)
        spin.setValue(value)
        spin.setMaximumWidth(72)
        spin.setToolTip(tooltip)
        return spin

    def set_state(
        self,
        project: MosaicProject,
        selected: tuple[int, ...],
        states: Mapping[int, str],
        *,
        can_edit: bool,
        can_run: bool,
        run_hint: str,
        can_open_settings: bool = True,
        details: Mapping[int, PanelEnhancementState] | None = None,
    ) -> None:
        valid_selected = tuple(i for i in selected if 0 <= i < len(project.panels))
        self._selected_rows = valid_selected
        self._selected_enhanced_rows = tuple(i for i in valid_selected if project.panels[i].enhance)
        self._can_edit = can_edit
        self._can_edit_settings = can_open_settings
        self._can_run = can_run
        self._has_enabled_panel = any(panel.enhance for panel in project.panels)

        if not valid_selected:
            self.selection_label.setText("No panel selected")
            check_state = Qt.CheckState.Unchecked
            self._all_selected_enhanced = False
            self.status_label.setText("")
        else:
            if len(valid_selected) == 1:
                name = project.panels[valid_selected[0]].source.path.name
                self.selection_label.setText(f"1 panel selected: {name}")
            else:
                self.selection_label.setText(f"{len(valid_selected)} panels selected")
            flags = [project.panels[i].enhance for i in valid_selected]
            if all(flags):
                check_state = Qt.CheckState.Checked
                self._all_selected_enhanced = True
            elif any(flags):
                check_state = Qt.CheckState.PartiallyChecked
                self._all_selected_enhanced = False
            else:
                check_state = Qt.CheckState.Unchecked
                self._all_selected_enhanced = False
            self.status_label.setText(self._selection_status_text(project, valid_selected, states))

        enhancement = project.enhancement
        bxt = enhancement.settings.bxt
        bxt_defaults = bxt if bxt is not None else BxtSettings()
        nxt = enhancement.settings.nxt
        nxt_defaults = nxt if nxt is not None else NxtSettings()

        with (
            QSignalBlocker(self.selected_check),
            QSignalBlocker(self.enabled_check),
            QSignalBlocker(self.bxt_enabled),
            QSignalBlocker(self.bxt_correct_only),
            QSignalBlocker(self.sky_only),
            QSignalBlocker(self.sharpen_stars),
            QSignalBlocker(self.adjust_star_halos),
            QSignalBlocker(self.sharpen_nonstellar),
            QSignalBlocker(self.auto_nonstellar_radius),
            QSignalBlocker(self.nxt_enabled),
            QSignalBlocker(self.denoise),
            QSignalBlocker(self.separate_color),
            QSignalBlocker(self.denoise_color),
            QSignalBlocker(self.iterations),
        ):
            self.selected_check.setCheckState(check_state)
            self.enabled_check.setChecked(enhancement.enabled)
            self.bxt_enabled.setChecked(bxt is not None)
            self.bxt_correct_only.setChecked(bxt_defaults.correct_only)
            self.sky_only.setChecked(bxt_defaults.sky_only)
            self.sharpen_stars.setValue(bxt_defaults.sharpen_stars)
            self.adjust_star_halos.setValue(bxt_defaults.adjust_star_halos)
            self.sharpen_nonstellar.setValue(bxt_defaults.sharpen_nonstellar)
            self.auto_nonstellar_radius.setChecked(bxt_defaults.auto_nonstellar_radius)
            self.nxt_enabled.setChecked(nxt is not None)
            self.denoise.setValue(nxt_defaults.denoise)
            self.separate_color.setChecked(nxt_defaults.denoise_color is not None)
            self.denoise_color.setValue(
                nxt_defaults.denoise_color
                if nxt_defaults.denoise_color is not None
                else nxt_defaults.denoise
            )
            self.iterations.setValue(nxt_defaults.iterations)

        self.error_label.setText("")
        self.error_label.setVisible(False)
        bxt_note = self._bxt_note_text(project, valid_selected, details)
        self.bxt_note_label.setText(bxt_note)
        self.bxt_note_label.setVisible(bool(bxt_note))
        self.run_hint_label.setText(run_hint if not can_run else "")
        self.run_hint_label.setVisible(not can_run and bool(run_hint))
        cache_text = self._cache_text(project, details)
        self.cache_label.setText(cache_text)
        self.cache_label.setVisible(bool(cache_text))
        self._sync_controls()

    @staticmethod
    def _bxt_note_text(
        project: MosaicProject,
        selected: tuple[int, ...],
        details: Mapping[int, PanelEnhancementState] | None,
    ) -> str:
        if not project.enhancement.enabled or not details or not selected:
            return ""
        counts: Counter[str] = Counter()
        for index in selected:
            if not project.panels[index].enhance:
                continue
            detail = details.get(index)
            if detail is not None and detail.bxt_note:
                counts[detail.bxt_note] += 1
        if not counts:
            return ""
        if len(selected) == 1:
            return next(iter(counts))
        total = len(selected)
        return "\n".join(f"{count} of {total} selected: {note}" for note, count in counts.items())

    @staticmethod
    def _cache_text(
        project: MosaicProject,
        details: Mapping[int, PanelEnhancementState] | None,
    ) -> str:
        if not project.enhancement.enabled or not details:
            return ""
        total_bytes = 0
        missing_bytes = 0
        panel_count = 0
        for index, panel in enumerate(project.panels):
            if not panel.enhance:
                continue
            detail = details.get(index)
            if detail is None or detail.status == "off":
                continue
            total_bytes += detail.entry_bytes
            panel_count += 1
            if detail.status == "missing":
                missing_bytes += detail.entry_bytes
        if total_bytes <= 0:
            return ""
        unit = "panel" if panel_count == 1 else "panels"
        text = f"Cache: about {_format_size(total_bytes)} for {panel_count} {unit}"
        if missing_bytes > 0:
            text += f", {_format_size(missing_bytes)} still to build"
        return text

    @staticmethod
    def _selection_status_text(
        project: MosaicProject,
        selected: tuple[int, ...],
        states: Mapping[int, str],
    ) -> str:
        counts: Counter[str] = Counter()
        for index in selected:
            panel = project.panels[index]
            if not (project.enhancement.enabled and panel.enhance):
                counts["Off"] += 1
            else:
                state = states.get(index)
                if state:
                    counts[state] += 1
        ordered = [key for key in _STATUS_ORDER if key in counts]
        extras = sorted(key for key in counts if key not in _STATUS_ORDER)
        return " · ".join(f"{key} {counts[key]}" for key in (*ordered, *extras))

    @Slot()
    def _on_selected_clicked(self) -> None:
        if not self._selected_rows:
            return
        target = not self._all_selected_enhanced
        with QSignalBlocker(self.selected_check):
            self.selected_check.setCheckState(
                Qt.CheckState.Checked if target else Qt.CheckState.Unchecked
            )
        self._all_selected_enhanced = target
        self.panels_toggled.emit(self._selected_rows, target)

    def _sync_controls(self) -> None:
        editable = self._can_edit
        enabled = editable and self.enabled_check.isChecked()
        self.enabled_check.setEnabled(editable)

        bxt_on = enabled and self.bxt_enabled.isChecked()
        bxt_manual = bxt_on and not self.bxt_correct_only.isChecked()
        self.bxt_enabled.setEnabled(enabled)
        self.bxt_correct_only.setEnabled(bxt_on)
        self.sky_only.setEnabled(bxt_on)
        self.sharpen_stars.setEnabled(bxt_manual)
        self.adjust_star_halos.setEnabled(bxt_manual)
        self.sharpen_nonstellar.setEnabled(bxt_manual)
        self.auto_nonstellar_radius.setEnabled(bxt_on)

        nxt_on = enabled and self.nxt_enabled.isChecked()
        self.nxt_enabled.setEnabled(enabled)
        self.denoise.setEnabled(nxt_on)
        self.separate_color.setEnabled(nxt_on)
        self.denoise_color.setEnabled(nxt_on and self.separate_color.isChecked())
        self.iterations.setEnabled(nxt_on)

        self.selected_check.setEnabled(enabled and bool(self._selected_rows))
        self.settings_button.setEnabled(self._can_edit_settings)
        self._update_run_button()

    @Slot()
    def _run_all_clicked(self) -> None:
        self.run_requested.emit(None)

    @Slot()
    def _run_selected_clicked(self) -> None:
        self.run_requested.emit(self._selected_enhanced_rows)

    def _update_run_button(self) -> None:
        ready = (
            self._can_edit
            and self._can_run
            and self.enabled_check.isChecked()
            and self.error_label.isHidden()
        )
        self.run_all_button.setEnabled(ready and self._has_enabled_panel)
        self.run_selected_button.setEnabled(ready and bool(self._selected_enhanced_rows))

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

    @Slot()
    def _commit_settings(self) -> None:
        self._sync_controls()
        enabled = self.enabled_check.isChecked()
        if enabled and not (self.bxt_enabled.isChecked() or self.nxt_enabled.isChecked()):
            self.error_label.setText("Enable at least one product.")
            self.error_label.setVisible(True)
            self._update_run_button()
            return
        try:
            validated = self._validated_settings()
        except ValueError as error:
            self.error_label.setText(str(error))
            self.error_label.setVisible(True)
            self._update_run_button()
            return
        self.error_label.setText("")
        self.error_label.setVisible(False)
        self._update_run_button()
        self.settings_edited.emit(enabled, validated)
