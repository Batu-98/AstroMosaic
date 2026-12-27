"""Inline right-hand inspector for viewing and editing the selected panel without modals."""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import QSettings, QSignalBlocker, Qt, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from astromosaic.astrometry.hints import PanelOptics
from astromosaic.core.masks import PanelRole
from astromosaic.photometry.halpha_settings import suggests_halpha
from astromosaic.storage.project import PanelInspection, ProjectPanel
from astromosaic.ui.appearance import theme_tokens
from astromosaic.ui.decimal_input import axis_value, format_decimal, parse_decimal
from astromosaic.ui.icons import ui_icon
from astromosaic.ui.widgets import CollapsibleSection, ToggleSwitch, repolish

_ROLES: tuple[tuple[PanelRole, str], ...] = (
    ("sky", "Sky"),
    ("sky-ground", "Sky + Ground"),
    ("ground", "Ground"),
)
_HALPHA_TOOLTIP = (
    "The panel holds H-alpha light. It joins no sky or ground; its light goes into the red "
    "of the color panels."
)
_FOCAL_TOOLTIP = "Lens focal length in mm. Clear to inherit file metadata."
_PIXEL_TOOLTIP = "Sensor pixel pitch in µm. Clear to inherit metadata or catalog estimate."


class PanelInspector(QFrame):
    """Inline inspector beside the panel table so users rarely need the Panel Settings modal."""

    panel_edited = Signal(int, object)
    role_selected = Signal(object)  # PanelRole | None (None = Automatic)
    edit_mask_requested = Signal()
    control_points_requested = Signal()
    solve_info_requested = Signal()
    full_settings_requested = Signal()

    def __init__(
        self,
        preferences: QSettings | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("panelInspector")
        self.setMinimumWidth(264)
        self.setMaximumWidth(540)
        self._index: int = -1
        self._panel: ProjectPanel | None = None
        self._info: PanelInspection | None = None
        self._pixel_text: str = ""

        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 10)
        outer.setSpacing(8)

        header = QHBoxLayout()
        header.setContentsMargins(2, 0, 2, 0)
        header.setSpacing(6)
        self.title_label = QLabel("Panel Inspector", self)
        self.title_label.setProperty("sectionTitle", True)
        header.addWidget(self.title_label, 1)
        self.status_badge = QLabel(self)
        self.status_badge.setProperty("badge", True)
        self.status_badge.setVisible(False)
        header.addWidget(self.status_badge)
        outer.addLayout(header)

        self.empty_label = QLabel(
            "Select a panel from the list to inspect or edit its role, optics, mask, and links.",
            self,
        )
        self.empty_label.setProperty("muted", True)
        self.empty_label.setWordWrap(True)
        outer.addWidget(self.empty_label)

        self._scroll = QScrollArea(self)
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget(self._scroll)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 2, 0)
        layout.setSpacing(8)

        # Panel identity + thumbnail + quick actions card
        summary_card = QFrame(content)
        summary_card.setProperty("cardSubtle", True)
        summary_layout = QVBoxLayout(summary_card)
        summary_layout.setContentsMargins(8, 8, 8, 8)
        summary_layout.setSpacing(6)

        self.name_label = QLabel(summary_card)
        self.name_label.setProperty("sectionTitle", True)
        self.name_label.setTextFormat(Qt.TextFormat.PlainText)
        self.name_label.setWordWrap(True)
        summary_layout.addWidget(self.name_label)

        self.meta_label = QLabel(summary_card)
        self.meta_label.setProperty("muted", True)
        self.meta_label.setTextFormat(Qt.TextFormat.PlainText)
        self.meta_label.setWordWrap(True)
        summary_layout.addWidget(self.meta_label)

        self.thumb_label = QLabel(summary_card)
        self.thumb_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.thumb_label.setVisible(False)
        summary_layout.addWidget(self.thumb_label)

        # Quick role selector pills
        role_row = QHBoxLayout()
        role_row.setContentsMargins(0, 0, 0, 0)
        role_row.setSpacing(4)
        self._role_group = QButtonGroup(self)
        self._role_group.setExclusive(True)
        self._role_buttons: dict[PanelRole, QToolButton] = {}
        for role_key, text in _ROLES:
            btn = QToolButton(summary_card)
            btn.setText(text)
            btn.setCheckable(True)
            btn.setProperty("segmented", True)
            btn.setToolTip(f"Assign this panel to the {text} role.")
            btn.clicked.connect(lambda _checked=False, r=role_key: self.role_selected.emit(r))
            self._role_group.addButton(btn)
            self._role_buttons[role_key] = btn
            role_row.addWidget(btn)
        summary_layout.addLayout(role_row)

        # Direct inline action shortcuts (no modal hunting!)
        quick_actions = QHBoxLayout()
        quick_actions.setContentsMargins(0, 2, 0, 0)
        quick_actions.setSpacing(6)
        self.mask_button = QPushButton("Edit Mask", summary_card)
        self.mask_button.setIcon(ui_icon("mask"))
        self.mask_button.setToolTip("Open the inline Sky Mask editor for this panel.")
        self.mask_button.clicked.connect(self.edit_mask_requested)
        quick_actions.addWidget(self.mask_button, 1)

        self.link_button = QPushButton("Link Points", summary_card)
        self.link_button.setIcon(ui_icon("points"))
        self.link_button.setToolTip(
            "Pick manual star or ground control points to link this panel with a neighbor."
        )
        self.link_button.clicked.connect(self.control_points_requested)
        quick_actions.addWidget(self.link_button, 1)
        summary_layout.addLayout(quick_actions)

        self.optics_cta = QPushButton("Complete Missing Optics…", summary_card)
        self.optics_cta.setProperty("primary", True)
        self.optics_cta.setToolTip("Fill missing focal length or pixel size to enable plate solving.")
        self.optics_cta.clicked.connect(self.solve_info_requested)
        self.optics_cta.setVisible(False)
        summary_layout.addWidget(self.optics_cta)

        layout.addWidget(summary_card)

        # Optics & Blending section
        self.optics_section = CollapsibleSection(
            "Optics & Blending",
            settings_key="panels/inspector/optics",
            preferences=preferences,
            default_expanded=True,
            tooltip="Edit focal length, pixel pitch, sky band, and overlap blend weight inline.",
            parent=content,
        )
        optics_form = QFormLayout()
        optics_form.setContentsMargins(0, 0, 0, 0)
        optics_form.setVerticalSpacing(6)
        optics_form.setHorizontalSpacing(8)

        self.include_sky = ToggleSwitch("Include in sky layer", self.optics_section.body)
        self.include_sky.setToolTip("Turn off to keep only the panel's foreground without sky alignment.")
        self.include_sky.toggled.connect(self._commit_include_sky)
        optics_form.addRow(self.include_sky)

        self.halpha = ToggleSwitch("H-alpha", self.optics_section.body)
        self.halpha.setToolTip(_HALPHA_TOOLTIP)
        self.halpha.toggled.connect(self._commit_halpha)
        self.halpha_hint = QLabel("Looks like an H-alpha frame", self.optics_section.body)
        self.halpha_hint.setProperty("muted", True)
        halpha_row = QHBoxLayout()
        halpha_row.setSpacing(8)
        halpha_row.addWidget(self.halpha)
        halpha_row.addWidget(self.halpha_hint, 1)
        optics_form.addRow(halpha_row)

        self.focal_edit = QLineEdit(self.optics_section.body)
        self.focal_edit.setAccessibleName("Inspector focal length (mm)")
        self.focal_edit.setToolTip(_FOCAL_TOOLTIP)
        self.focal_edit.editingFinished.connect(self._commit_optics)
        optics_form.addRow("Focal (mm)", self.focal_edit)

        self.pixel_edit = QLineEdit(self.optics_section.body)
        self.pixel_edit.setAccessibleName("Inspector pixel size (µm)")
        self.pixel_edit.setToolTip(_PIXEL_TOOLTIP)
        self.pixel_edit.editingFinished.connect(self._commit_optics)
        optics_form.addRow("Pixel (µm)", self.pixel_edit)

        self.weight_box = QDoubleSpinBox(self.optics_section.body)
        self.weight_box.setLocale(self.locale())
        self.weight_box.setRange(0.01, 100.0)
        self.weight_box.setDecimals(2)
        self.weight_box.setSingleStep(0.1)
        self.weight_box.setAccessibleName("Inspector blend weight")
        self.weight_box.setToolTip("Relative weight of this panel in overlap regions.")
        self.weight_box.editingFinished.connect(self._commit_weight)
        optics_form.addRow("Weight", self.weight_box)

        self.band_edit = QLineEdit(self.optics_section.body)
        self.band_edit.setAccessibleName("Inspector sky band")
        self.band_edit.setToolTip("Optional filter or spectral band label override.")
        self.band_edit.editingFinished.connect(self._commit_band)
        optics_form.addRow("Sky band", self.band_edit)

        self.optics_section.body_layout.addLayout(optics_form)
        layout.addWidget(self.optics_section)

        # Color & Exposure section (progressive disclosure)
        self.color_section = CollapsibleSection(
            "Exposure & Color",
            settings_key="panels/inspector/color",
            preferences=preferences,
            default_expanded=False,
            tooltip="Manual EV compensation and source color metadata.",
            parent=content,
        )
        color_form = QFormLayout()
        color_form.setContentsMargins(0, 0, 0, 0)
        color_form.setVerticalSpacing(6)
        color_form.setHorizontalSpacing(8)

        self.ev_box = QDoubleSpinBox(self.color_section.body)
        self.ev_box.setLocale(self.locale())
        self.ev_box.setRange(-16.0, 16.0)
        self.ev_box.setDecimals(2)
        self.ev_box.setSingleStep(0.25)
        self.ev_box.setSuffix(" EV")
        self.ev_box.setAccessibleName("Inspector manual exposure")
        self.ev_box.setToolTip("Applies when Preview Light Exposure is set to Manual EV.")
        self.ev_box.editingFinished.connect(self._commit_ev)
        color_form.addRow("Manual EV", self.ev_box)

        self.color_info = QLabel("—", self.color_section.body)
        self.color_info.setProperty("muted", True)
        self.color_info.setWordWrap(True)
        color_form.addRow("Color", self.color_info)

        self.color_section.body_layout.addLayout(color_form)
        layout.addWidget(self.color_section)

        self.more_settings_button = QPushButton("Attachments && Profile…", content)
        self.more_settings_button.setProperty("subtle", True)
        self.more_settings_button.setToolTip("Open full panel settings for ICC profiles and external WCS/FITS masks.")
        self.more_settings_button.clicked.connect(self.full_settings_requested)
        layout.addWidget(self.more_settings_button)

        layout.addStretch(1)
        self._scroll.setWidget(content)
        outer.addWidget(self._scroll, 1)

        self.set_panel(-1, None, None)

    def _sync_action_icons(self) -> None:
        accent_ink = theme_tokens().accent_text
        mask_color = (
            accent_ink
            if bool(self.mask_button.property("primary")) and self.mask_button.isEnabled()
            else None
        )
        link_color = (
            accent_ink
            if bool(self.link_button.property("primary")) and self.link_button.isEnabled()
            else None
        )
        self.mask_button.setIcon(ui_icon("mask", color=mask_color))
        self.link_button.setIcon(ui_icon("points", color=link_color))

    def refresh_icons(self) -> None:
        self._sync_action_icons()

    def set_panel(
        self,
        index: int,
        panel: ProjectPanel | None,
        info: PanelInspection | None,
        *,
        status_text: str | None = None,
        alignment_text: str | None = None,
        preview: tuple[bytes, int, int] | None = None,
        can_link: bool = False,
        source_ready: bool = False,
        needs_optics: bool = False,
        white_balance_note: str | None = None,
    ) -> None:
        self._index = index
        self._panel = panel
        self._info = info
        has_panel = panel is not None and index >= 0
        self.empty_label.setVisible(not has_panel)
        self._scroll.setVisible(has_panel)
        if not has_panel or panel is None:
            self._pixel_text = ""
            self.status_badge.setVisible(False)
            return

        self.name_label.setText(panel.source.path.name)
        meta_parts: list[str] = []
        if info is not None and info.camera_model:
            meta_parts.append(info.camera_model)
        if info is not None and info.descriptor is not None:
            meta_parts.append(f"{info.descriptor.width} × {info.descriptor.height} px")
        if alignment_text:
            meta_parts.append(alignment_text)
        self.meta_label.setText(" · ".join(meta_parts) if meta_parts else "Inspecting metadata…")

        if status_text:
            self.status_badge.setText(status_text)
            self.status_badge.setVisible(True)
        else:
            self.status_badge.setVisible(False)

        if preview is not None:
            pixels, width, height = preview
            image = QImage(pixels, width, height, 4 * width, QImage.Format.Format_RGBA8888).copy()
            pixmap = QPixmap.fromImage(image).scaled(
                220,
                110,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            self.thumb_label.setPixmap(pixmap)
            self.thumb_label.setVisible(True)
        else:
            self.thumb_label.clear()
            self.thumb_label.setVisible(False)

        for role_key, btn in self._role_buttons.items():
            with QSignalBlocker(btn):
                btn.setChecked(panel.role == role_key)
                btn.setEnabled(source_ready)

        self.mask_button.setEnabled(source_ready)
        needs_mask_review = panel.mask_status in ("review", "missing")
        self.mask_button.setProperty("primary", needs_mask_review)
        repolish(self.mask_button)

        self.link_button.setEnabled(source_ready and can_link)
        unlinked = alignment_text in ("Unplaced", "Unanchored")
        self.link_button.setText("Link Manually" if unlinked else "Control Points")
        self.link_button.setProperty("primary", unlinked and source_ready and can_link)
        repolish(self.link_button)
        self._sync_action_icons()

        self.optics_cta.setVisible(needs_optics)

        embedded = info.embedded_optics if info else PanelOptics()
        focal_text = self._formatted_focal_text(panel)
        pixel_text = self._formatted_pixel_text(panel)
        self._pixel_text = pixel_text
        with (
            QSignalBlocker(self.include_sky),
            QSignalBlocker(self.halpha),
            QSignalBlocker(self.focal_edit),
            QSignalBlocker(self.pixel_edit),
            QSignalBlocker(self.weight_box),
            QSignalBlocker(self.band_edit),
            QSignalBlocker(self.ev_box),
        ):
            self.include_sky.setChecked(panel.include_sky)
            self.halpha.setChecked(panel.halpha)
            self.halpha_hint.setVisible(
                not panel.halpha
                and suggests_halpha(panel.source.path.name, info.filter_name if info else None)
            )
            self.focal_edit.setText(focal_text)
            focal_placeholder = (
                f"{format_decimal(embedded.focal_length_mm, self.locale())} (metadata)"
                if embedded.focal_length_mm is not None
                else "Missing"
            )
            self.focal_edit.setPlaceholderText(focal_placeholder)

            self.pixel_edit.setText(pixel_text)
            embedded_pitch = axis_value(
                embedded.pixel_size_x_um, embedded.pixel_size_y_um, self.locale()
            )
            origin = "catalog" if (info and info.catalog_pixel_size) else "metadata"
            if isinstance(embedded_pitch, str):
                pitch_placeholder = f"{embedded_pitch} ({origin})"
            elif embedded_pitch is not None:
                pitch_placeholder = f"{format_decimal(embedded_pitch, self.locale())} ({origin})"
            else:
                pitch_placeholder = "Missing"
            self.pixel_edit.setPlaceholderText(pitch_placeholder)

            self.weight_box.setValue(float(panel.weight))
            self.band_edit.setText(panel.band_override or "")
            self.band_edit.setPlaceholderText(
                (info.filter_name or "Auto") if info is not None else "Auto"
            )
            self.ev_box.setValue(float(panel.photo_ev))
            color_text = (info.photo_color_hint or "Standard") if info is not None else "Checking…"
            if white_balance_note is not None:
                color_text = f"{color_text}\nWhite balance: {white_balance_note}"
            self.color_info.setText(color_text)

        self.optics_section.set_summary(
            f"{panel.optics.focal_length_mm or embedded.focal_length_mm or '?'} mm"
            if (panel.optics.focal_length_mm or embedded.focal_length_mm)
            else "Needs optics"
        )
        self.color_section.set_summary(f"{panel.photo_ev:+.2f} EV" if panel.photo_ev else "0 EV")
        self._set_field_invalid(self.focal_edit, None, _FOCAL_TOOLTIP)
        self._set_field_invalid(self.pixel_edit, None, _PIXEL_TOOLTIP)

    def _emit_if_changed(self, updated: ProjectPanel) -> None:
        if self._panel is not None and self._index >= 0 and updated != self._panel:
            self._panel = updated
            self.panel_edited.emit(self._index, updated)

    def _commit_include_sky(self, checked: bool) -> None:
        if self._panel is not None:
            self._emit_if_changed(self._panel.with_sky(checked))

    def _commit_halpha(self, checked: bool) -> None:
        if self._panel is not None:
            self._emit_if_changed(self._panel.with_halpha(checked))

    def _commit_weight(self) -> None:
        if self._panel is not None:
            value = self.weight_box.value()
            if value > 0:
                self._emit_if_changed(replace(self._panel, weight=value))

    def _commit_band(self) -> None:
        if self._panel is not None:
            self._emit_if_changed(replace(self._panel, band_override=self.band_edit.text().strip() or None))

    def _commit_ev(self) -> None:
        if self._panel is not None:
            value = self.ev_box.value()
            if round(self._panel.photo_ev, 2) != round(value, 2):
                self._emit_if_changed(replace(self._panel, photo_ev=value))

    def _formatted_focal_text(self, panel: ProjectPanel) -> str:
        if panel.optics.focal_length_mm is None:
            return ""
        return format_decimal(panel.optics.focal_length_mm, self.locale())

    def _formatted_pixel_text(self, panel: ProjectPanel) -> str:
        pitch_override = axis_value(
            panel.optics.pixel_size_x_um, panel.optics.pixel_size_y_um, self.locale()
        )
        if isinstance(pitch_override, str):
            return pitch_override
        if pitch_override is not None:
            return format_decimal(pitch_override, self.locale())
        return ""

    @staticmethod
    def _set_field_invalid(edit: QLineEdit, error: str | None, default_tooltip: str) -> None:
        is_invalid = error is not None
        edit.setToolTip(error if error is not None else default_tooltip)
        if bool(edit.property("invalid")) != is_invalid:
            edit.setProperty("invalid", is_invalid)
            repolish(edit)

    def _parse_positive_decimal(self, text: str, label: str) -> float | None:
        if not text:
            return None
        value = parse_decimal(text, self.locale())
        if value <= 0:
            raise ValueError(f"{label} must be greater than zero.")
        return value

    def _commit_optics(self) -> None:
        if self._panel is None:
            return
        focal_text = self.focal_edit.text().strip()
        pixel_text = self.pixel_edit.text().strip()

        focal: float | None = self._panel.optics.focal_length_mm
        focal_error: str | None = None
        try:
            focal = self._parse_positive_decimal(focal_text, "Focal length")
        except ValueError as error:
            focal_error = str(error)

        pixel_x = self._panel.optics.pixel_size_x_um
        pixel_y = self._panel.optics.pixel_size_y_um
        pixel_error: str | None = None
        if pixel_text != self._pixel_text:
            try:
                pixel = self._parse_positive_decimal(pixel_text, "Pixel size")
            except ValueError as error:
                pixel_error = str(error)
            else:
                pixel_x = pixel
                pixel_y = pixel

        self._set_field_invalid(self.focal_edit, focal_error, _FOCAL_TOOLTIP)
        self._set_field_invalid(self.pixel_edit, pixel_error, _PIXEL_TOOLTIP)

        if focal_error is not None:
            with QSignalBlocker(self.focal_edit):
                self.focal_edit.setText(self._formatted_focal_text(self._panel))
        if pixel_error is not None:
            with QSignalBlocker(self.pixel_edit):
                self.pixel_edit.setText(self._formatted_pixel_text(self._panel))
        if focal_error is not None or pixel_error is not None:
            return

        optics = PanelOptics(focal, pixel_x, pixel_y)
        self._emit_if_changed(replace(self._panel, optics=optics))
        self._pixel_text = self._formatted_pixel_text(self._panel)
