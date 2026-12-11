"""Read-only view of the star-matched panel graph (R2)."""

from __future__ import annotations

from math import atan2, degrees, hypot

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHeaderView,
    QLabel,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from astromosaic.alignment.graph import PanelGraph, component_poses

_COLUMNS = (
    "Panels",
    "Result",
    "Inliers",
    "Chance",
    "P95 px",
    "Overlap",
    "Spread",
    "Angle",
)
_ACCEPTED = QColor(46, 160, 67)
_REJECTED = QColor(150, 150, 150)
_NODE_RADIUS = 13.0


def panel_directions(graph: PanelGraph) -> dict[int, tuple[int, float, float]]:
    """Map each linked panel to (component, azimuth, elevation) in degrees.

    Azimuth and elevation describe the optical axis in its component's frame, which
    is the first panel's camera frame (x right, y down, z forward). They are only a
    relative layout; R3 places panels on the sky.
    """
    directions = {}
    for panel, (root, rotation) in component_poses(graph.links).items():
        axis = rotation @ np.array([0.0, 0.0, 1.0])
        azimuth = degrees(atan2(float(axis[0]), float(axis[2])))
        elevation = degrees(atan2(-float(axis[1]), hypot(float(axis[0]), float(axis[2]))))
        directions[panel] = (root, azimuth, elevation)
    return directions


def _summary(graph: PanelGraph) -> str:
    detected = [item for item in graph.panels if item.status == "detected"]
    linked = {panel for group in graph.components for panel in group}
    parts = [
        f"{len(detected)} of {len(graph.panels)} panels with stars",
        f"{len(graph.accepted)} of {len(graph.links)} tried pairs linked",
    ]
    if graph.skipped_pairs:
        parts.append(f"{graph.skipped_pairs} pairs skipped as not overlapping")
    if graph.components:
        groups = "; ".join(
            ", ".join(str(panel + 1) for panel in group) for group in graph.components
        )
        parts.append(f"{len(graph.components)} linked group(s): {groups}")
    unlinked = [item.index + 1 for item in detected if item.index not in linked]
    if unlinked:
        parts.append("unlinked panels: " + ", ".join(map(str, unlinked)))
    skipped = [f"{item.index + 1} ({item.status})" for item in graph.panels if item.stars is None]
    if skipped:
        parts.append("not measured: " + ", ".join(skipped))
    return ". ".join(parts) + "."


class PanelGraphView(QWidget):
    """Draw linked panels at their relative optical-axis directions."""

    def __init__(self, graph: PanelGraph, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.graph = graph
        self.directions = panel_directions(graph)
        self.setMinimumSize(360, 220)
        self.setToolTip(
            "Panels are drawn at their relative pointing from the star links. "
            "Green lines are accepted links."
        )

    def node_positions(self) -> dict[int, QPointF]:
        """Widget positions of every detected panel; unlinked panels sit along the bottom."""
        margin = 2 * _NODE_RADIUS + 4
        area = QRectF(self.rect()).adjusted(margin, margin, -margin, -margin - 2 * margin)
        positions: dict[int, QPointF] = {}
        roots = sorted({root for root, _, _ in self.directions.values()})
        if roots:
            width = area.width() / len(roots)
            for slot, root in enumerate(roots):
                members = {p: d for p, d in self.directions.items() if d[0] == root}
                az = np.array([d[1] for d in members.values()])
                el = np.array([d[2] for d in members.values()])
                span = max(float(np.ptp(az)), float(np.ptp(el)), 1e-6)
                scale = min((width - margin) / span, area.height() / span)
                cx = area.left() + width * (slot + 0.5)
                cy = area.center().y()
                mid_az, mid_el = (az.max() + az.min()) / 2, (el.max() + el.min()) / 2
                for panel, (_, a, e) in members.items():
                    positions[panel] = QPointF(cx + (a - mid_az) * scale, cy - (e - mid_el) * scale)
        loose = [
            item.index
            for item in self.graph.panels
            if item.stars is not None and item.index not in positions
        ]
        for slot, panel in enumerate(loose):
            positions[panel] = QPointF(
                area.left() + (slot + 0.5) * area.width() / max(1, len(loose)),
                self.rect().bottom() - margin,
            )
        return positions

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 - Qt override
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        positions = self.node_positions()
        for link in self.graph.links:
            if link.accepted and link.left in positions and link.right in positions:
                painter.setPen(QPen(_ACCEPTED, 2.5))
                painter.drawLine(positions[link.left], positions[link.right])
        text = self.palette().windowText().color()
        for panel, point in positions.items():
            linked = panel in self.directions
            painter.setPen(QPen(_ACCEPTED if linked else _REJECTED, 2))
            painter.setBrush(self.palette().base())
            painter.drawEllipse(point, _NODE_RADIUS, _NODE_RADIUS)
            painter.setPen(text)
            box = QRectF(
                point.x() - _NODE_RADIUS,
                point.y() - _NODE_RADIUS,
                2 * _NODE_RADIUS,
                2 * _NODE_RADIUS,
            )
            painter.drawText(box, Qt.AlignmentFlag.AlignCenter, str(panel + 1))
        painter.end()


class PanelLinksDialog(QDialog):
    """Show the panel graph: a summary, the relative layout and every tried pair."""

    def __init__(self, graph: PanelGraph, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Panel Links")
        self.resize(760, 560)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(8)
        self.summary = QLabel(_summary(graph))
        self.summary.setProperty("sectionTitle", True)
        self.summary.setWordWrap(True)
        self.summary.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.summary)
        note = QLabel(
            "Links come from star patterns only; no plate solve is used. "
            "Placing panels on the sky needs verified catalog solves."
        )
        note.setProperty("muted", True)
        note.setWordWrap(True)
        layout.addWidget(note)
        splitter = QSplitter(Qt.Orientation.Vertical, self)
        self.view = PanelGraphView(graph, splitter)
        self.table = QTableWidget(len(graph.links), len(_COLUMNS), splitter)
        self.table.setHorizontalHeaderLabels(_COLUMNS)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        for row, link in enumerate(graph.links):
            cells = (
                f"{link.left + 1}–{link.right + 1}",
                "Linked" if link.accepted else link.reason,
                str(link.inliers),
                f"{link.expected_chance:.1f}",
                "" if link.residual_p95_px is None else f"{link.residual_p95_px:.2f}",
                f"{link.overlap_fraction:.0%}",
                f"{link.spread:.0%}" if link.accepted else "",
                "" if link.angle_deg is None else f"{link.angle_deg:.1f}°",
            )
            for column, value in enumerate(cells):
                item = QTableWidgetItem(value)
                if column == 1:
                    item.setForeground(
                        _ACCEPTED if link.accepted else self.palette().text().color()
                    )
                self.table.setItem(row, column, item)
        splitter.addWidget(self.view)
        splitter.addWidget(self.table)
        layout.addWidget(splitter, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
