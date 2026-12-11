"""The layer view switch and gap report of a Sky + Ground preview (S3).

The view is a preview aid: it picks which layer the viewer shows and never reaches an export.
"""

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QButtonGroup, QFrame, QHBoxLayout, QLabel, QToolButton, QWidget

from astromosaic.pipeline.composition import LayerView
from astromosaic.pipeline.mosaic import LayerReport

VIEWS: tuple[tuple[LayerView, str], ...] = (
    ("composite", "Composite"),
    ("sky", "Sky only"),
    ("ground", "Ground only"),
    ("horizon-check", "Horizon check"),
)

_VIEW_TOOLTIPS: dict[LayerView, str] = {
    "composite": "Show the blended sky and ground composition. Preview aid only; exports always render the composition.",
    "sky": "Show only the sky layer to inspect star alignment and masking. Does not change exports.",
    "ground": "Show only the stitched ground layer. Does not change exports.",
    "horizon-check": "Highlight the sky/ground seam along the horizon to check alignment and gap fill.",
}

DRAG_TARGETS: tuple[tuple[str, str], ...] = (("panorama", "Panorama"), ("ground", "Ground layer"))


class LayerViewBar(QFrame):
    """Composite / Sky only / Ground only / Horizon check, what the layers needed, and
    whether a drag in the viewer moves the panorama or the ground layer (S4b)."""

    view_changed = Signal(str)
    drag_target_changed = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("previewBottomBar")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(6)

        view_label = QLabel("View")
        view_label.setProperty("fieldLabel", True)
        layout.addWidget(view_label)

        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._buttons: dict[LayerView, QToolButton] = {}
        for key, text in VIEWS:
            button = QToolButton()
            button.setText(text)
            button.setCheckable(True)
            button.setProperty("segmented", True)
            button.setAccessibleName(f"{text} view")
            button.setToolTip(_VIEW_TOOLTIPS[key])
            self._group.addButton(button)
            self._buttons[key] = button
            layout.addWidget(button)
            button.toggled.connect(lambda on, name=key: self._toggled(on, name))
        self._buttons["composite"].setChecked(True)

        self.report_label = QLabel()
        self.report_label.setProperty("muted", True)
        self.report_label.setAccessibleName("Layer report")
        layout.addWidget(self.report_label)

        layout.addStretch()

        drag_label = QLabel("Drag")
        drag_label.setProperty("fieldLabel", True)
        layout.addWidget(drag_label)

        self._targets = QButtonGroup(self)
        self._targets.setExclusive(True)
        self._target_buttons: dict[str, QToolButton] = {}
        for target, text in DRAG_TARGETS:
            button = QToolButton()
            button.setText(text)
            button.setCheckable(True)
            button.setProperty("segmented", True)
            button.setAccessibleName(f"Drag the {text.lower()}")
            self._targets.addButton(button)
            self._target_buttons[target] = button
            layout.addWidget(button)
            button.toggled.connect(lambda on, name=target: self._target_toggled(on, name))
        self._target_buttons["panorama"].setChecked(True)
        self._target_buttons["panorama"].setToolTip(
            "Drag rotates the entire panorama; right-drag rolls it."
        )
        self._target_buttons["ground"].setToolTip(
            "Drag moves the ground layer and right-drag rolls it (GPU preview only)."
        )

    def _toggled(self, on: bool, name: str) -> None:
        if on:
            self.view_changed.emit(name)

    @property
    def view(self) -> LayerView:
        return next(key for key, button in self._buttons.items() if button.isChecked())

    def _target_toggled(self, on: bool, name: str) -> None:
        if on:
            self.drag_target_changed.emit(name)

    @property
    def drag_target(self) -> str:
        return next(key for key, button in self._target_buttons.items() if button.isChecked())

    def select_drag_target(self, target: str) -> None:
        self._target_buttons[target].setChecked(True)

    def set_ground_drag_available(self, available: bool) -> None:
        """Enable the ground target; without it a drag moves the panorama."""
        self._target_buttons["ground"].setEnabled(available)
        if not available and self.drag_target == "ground":
            self.select_drag_target("panorama")

    def select(self, view: LayerView) -> None:
        self._buttons[view].setChecked(True)

    def set_report(self, report: LayerReport | None) -> None:
        if report is None:
            self.report_label.setText("")
            return
        parts = []
        if report.left_out:
            names = ", ".join(str(index + 1) for index in report.left_out)
            parts.append(f"Left out (another sky frame): panel {names}")
        if report.fallback_groups:
            parts.append("Ground placed at the sky view centre (no Sky + Ground panel)")
        if report.gap_fit_fallback:
            parts.append(f"Gap fill copied the nearest row on {report.gap_fit_fallback} panel(s)")
        if report.filled_px:
            parts.append(
                f"Horizon gap filled: widest {report.max_gap_px} px, {report.filled_px:,} px"
            )
        self.report_label.setText(" · ".join(parts))
