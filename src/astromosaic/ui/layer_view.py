"""The layer view switch and gap report of a Sky + Ground preview (S3).

The view is a preview aid: it picks which layer the viewer shows and never reaches an export.
"""

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QLabel, QToolButton, QWidget

from astromosaic.pipeline.composition import LayerView
from astromosaic.pipeline.mosaic import LayerReport

VIEWS: tuple[tuple[LayerView, str], ...] = (
    ("composite", "Composite"),
    ("sky", "Sky only"),
    ("ground", "Ground only"),
    ("horizon-check", "Horizon check"),
)


class LayerViewBar(QWidget):
    """Composite / Sky only / Ground only / Horizon check, and what the layers needed."""

    view_changed = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._buttons: dict[LayerView, QToolButton] = {}
        for key, text in VIEWS:
            button = QToolButton()
            button.setText(text)
            button.setCheckable(True)
            button.setAccessibleName(f"{text} view")
            button.setToolTip("A preview aid; exports always render the composition.")
            self._group.addButton(button)
            self._buttons[key] = button
            layout.addWidget(button)
            button.toggled.connect(lambda on, name=key: self._toggled(on, name))
        self._buttons["composite"].setChecked(True)
        self.report_label = QLabel()
        self.report_label.setAccessibleName("Layer report")
        layout.addWidget(self.report_label)
        layout.addStretch()

    def _toggled(self, on: bool, name: str) -> None:
        if on:
            self.view_changed.emit(name)

    @property
    def view(self) -> LayerView:
        return next(key for key, button in self._buttons.items() if button.isChecked())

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
