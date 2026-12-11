"""Shared reusable UI primitives: collapsible cards, workflow stepper, and empty-state guide."""

from __future__ import annotations

from typing import Literal

from PySide6.QtCore import QSettings, Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

StepState = Literal["pending", "active", "done"]


def _repolish(widget: QWidget) -> None:
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


class CollapsibleSection(QFrame):
    """Card-styled collapsible section with optional QSettings persistence and summary badge."""

    def __init__(
        self,
        title: str,
        *,
        settings_key: str | None = None,
        preferences: QSettings | None = None,
        default_expanded: bool = True,
        tooltip: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("collapsibleCard")
        self._key = settings_key
        self._preferences = preferences

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 5, 6, 6)
        layout.setSpacing(4)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(6)

        self.toggle = QToolButton(self)
        self.toggle.setObjectName("collapsibleToggle")
        self.toggle.setText(title)
        self.toggle.setCheckable(True)
        self.toggle.setAutoRaise(True)
        self.toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.toggle.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.toggle.setAccessibleName(f"{title} section")
        if tooltip:
            self.toggle.setToolTip(tooltip)
        header.addWidget(self.toggle, 1)

        self.summary_badge = QLabel(self)
        self.summary_badge.setProperty("badge", True)
        self.summary_badge.setVisible(False)
        self.summary_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header.addWidget(self.summary_badge)

        layout.addLayout(header)

        self.body = QWidget(self)
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(6, 4, 2, 2)
        self.body_layout.setSpacing(6)
        layout.addWidget(self.body)

        expanded = (
            bool(preferences.value(self._key, default_expanded, type=bool))
            if preferences is not None and self._key is not None
            else default_expanded
        )
        self.toggle.setChecked(expanded)
        self._apply_expanded(expanded)
        self.toggle.toggled.connect(self._toggled)

    def set_summary(self, text: str) -> None:
        """Show a short status summary in the section header (especially helpful when collapsed)."""
        self.summary_badge.setText(text)
        self.summary_badge.setVisible(bool(text))

    def set_expanded(self, expanded: bool) -> None:
        self.toggle.setChecked(expanded)

    def is_expanded(self) -> bool:
        return self.toggle.isChecked()

    def _apply_expanded(self, expanded: bool) -> None:
        self.toggle.setArrowType(Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow)
        self.body.setVisible(expanded)

    def _toggled(self, expanded: bool) -> None:
        self._apply_expanded(expanded)
        if self._preferences is not None and self._key is not None:
            self._preferences.setValue(self._key, expanded)


class WorkflowStepper(QFrame):
    """Compact 3-step wayfinding bar showing progress from Panels to Align to Preview & Export."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setProperty("cardSubtle", True)
        self.setAccessibleName("Workflow steps")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 5, 10, 5)
        layout.setSpacing(6)

        self._steps: list[QLabel] = []
        titles = (
            ("1. Add Panels", "Import linear FITS, TIFF, or XISF panels to build your mosaic."),
            ("2. Align", "Match stars (and ground in Sky + Ground mode) to register panels."),
            ("3. Preview & Export", "Inspect projection, tone, crop, and export the final mosaic."),
        )
        for index, (label, tip) in enumerate(titles):
            if index > 0:
                arrow = QLabel("›", self)
                arrow.setProperty("muted", True)
                layout.addWidget(arrow)
            pill = QLabel(label, self)
            pill.setProperty("stepState", "pending")
            pill.setToolTip(tip)
            layout.addWidget(pill)
            self._steps.append(pill)

        layout.addStretch(1)
        self.next_hint = QLabel(self)
        self.next_hint.setProperty("muted", True)
        self.next_hint.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.next_hint)

    def set_states(
        self,
        states: tuple[StepState, StepState, StepState],
        hint: str,
        *,
        panel_count: int = 0,
    ) -> None:
        labels = (
            f"1. Panels ({panel_count})" if panel_count else "1. Add Panels",
            "2. Align",
            "3. Preview & Export",
        )
        for pill, text, state in zip(self._steps, labels, states, strict=True):
            prefix = "✓ " if state == "done" else ""
            pill.setText(f"{prefix}{text}")
            if pill.property("stepState") != state:
                pill.setProperty("stepState", state)
                _repolish(pill)
        self.next_hint.setText(hint)


class EmptyProjectCard(QFrame):
    """Friendly onboarding card shown when a new project has no panels yet."""

    add_requested = Signal()
    open_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setProperty("card", True)
        self.setAccessibleName("Get started guide")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(8)

        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(12)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(4)

        title = QLabel("Build an Astronomical Mosaic", self)
        title.setProperty("heroTitle", True)
        text_col.addWidget(title)

        subtitle = QLabel(
            "Drag and drop FITS, TIFF, or XISF panels anywhere into this window, "
            "or choose an option to begin.",
            self,
        )
        subtitle.setProperty("muted", True)
        subtitle.setWordWrap(True)
        text_col.addWidget(subtitle)
        header_row.addLayout(text_col, 1)

        actions = QHBoxLayout()
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(8)

        self.add_cta = QPushButton("Add Panels…", self)
        self.add_cta.setProperty("primary", True)
        self.add_cta.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.add_cta.setToolTip("Choose linear FITS, TIFF, or XISF images to add to this project.")
        self.add_cta.clicked.connect(self.add_requested)
        actions.addWidget(self.add_cta)

        self.open_cta = QPushButton("Open Project…", self)
        self.open_cta.setProperty("subtle", True)
        self.open_cta.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.open_cta.setToolTip("Open an existing .astromosaic project file.")
        self.open_cta.clicked.connect(self.open_requested)
        actions.addWidget(self.open_cta)

        header_row.addLayout(actions)
        layout.addLayout(header_row)

        steps = QLabel(
            "Step 1: Add panels   ·   Step 2: Align stars & ground   ·   "
            "Step 3: Adjust projection & export",
            self,
        )
        steps.setProperty("muted", True)
        steps.setWordWrap(True)
        layout.addWidget(steps)


class SidebarSummary(QFrame):
    """Compact project status card displayed at the bottom of the left navigation sidebar."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setProperty("cardSubtle", True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(4)

        title = QLabel("PROJECT", self)
        title.setProperty("muted", True)
        layout.addWidget(title)

        self.mode_badge = QLabel("Simple", self)
        self.mode_badge.setProperty("badge", True)
        self.mode_badge.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.mode_badge)

        self.panels_label = QLabel("No panels yet", self)
        self.panels_label.setProperty("muted", True)
        self.panels_label.setWordWrap(True)
        layout.addWidget(self.panels_label)

        self.align_label = QLabel("", self)
        self.align_label.setProperty("muted", True)
        self.align_label.setWordWrap(True)
        layout.addWidget(self.align_label)

    def update_summary(self, *, mode: str, panel_count: int, align_status: str) -> None:
        self.mode_badge.setText(mode)
        if panel_count == 0:
            self.panels_label.setText("No panels yet")
        elif panel_count == 1:
            self.panels_label.setText("1 panel loaded")
        else:
            self.panels_label.setText(f"{panel_count} panels loaded")
        self.align_label.setText(align_status)
        self.align_label.setVisible(bool(align_status))
