"""Shared desktop palette, astronomy-friendly theme tokens, and responsive layout helpers."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QEvent, QSettings, QSize, Qt
from PySide6.QtGui import QAction, QActionGroup, QColor, QFontDatabase, QPalette
from PySide6.QtWidgets import QApplication, QBoxLayout, QHBoxLayout, QMenu, QWidget
from shiboken6 import isValid


@dataclass(frozen=True, slots=True)
class ThemeTokens:
    """Role-based color tokens shared by the stylesheet and custom-painted widgets."""

    dark: bool
    bg: str
    surface: str
    surface_alt: str
    base: str
    elevated: str
    elevated_hover: str
    elevated_pressed: str
    border: str
    border_strong: str
    text: str
    text_muted: str
    text_disabled: str
    accent: str
    accent_hover: str
    accent_text: str
    highlight: str
    highlighted_text: str
    link: str
    tooltip_bg: str
    tooltip_text: str
    danger: str
    danger_bg: str
    warning: str
    warning_bg: str
    success: str
    success_bg: str
    canvas_bg: str
    ruler_bg: str
    ruler_pixel: str
    ruler_degree: str


DARK_TOKENS = ThemeTokens(
    dark=True,
    bg="#0f1117",
    surface="#161b22",
    surface_alt="#191f28",
    base="#12161e",
    elevated="#1e2530",
    elevated_hover="#273040",
    elevated_pressed="#303b4e",
    border="#2a3240",
    border_strong="#404c60",
    text="#e6edf3",
    text_muted="#8b949e",
    text_disabled="#6e7785",
    accent="#4cc9b8",
    accent_hover="#63d6c6",
    accent_text="#081a18",
    highlight="#1a3d39",
    highlighted_text="#e6fffb",
    link="#67d5c6",
    tooltip_bg="#1c222d",
    tooltip_text="#e6edf3",
    danger="#f87171",
    danger_bg="#2b171b",
    warning="#f0b44c",
    warning_bg="#282114",
    success="#3fb950",
    success_bg="#14261c",
    canvas_bg="#0b0e14",
    ruler_bg="#151a22",
    ruler_pixel="#8b97a8",
    ruler_degree="#f5cf76",
)

LIGHT_TOKENS = ThemeTokens(
    dark=False,
    bg="#f3f5f8",
    surface="#ffffff",
    surface_alt="#f6f8fb",
    base="#ffffff",
    elevated="#e9edf3",
    elevated_hover="#dde3ec",
    elevated_pressed="#d0d8e4",
    border="#cfd6e0",
    border_strong="#8f9db0",
    text="#171d26",
    text_muted="#525f70",
    text_disabled="#667384",
    accent="#0f766e",
    accent_hover="#115e59",
    accent_text="#ffffff",
    highlight="#d2f0ec",
    highlighted_text="#0b3a35",
    link="#0d6d66",
    tooltip_bg="#1d2430",
    tooltip_text="#f1f5f9",
    danger="#b91c1c",
    danger_bg="#fef2f2",
    warning="#9a5b08",
    warning_bg="#fffbeb",
    success="#15803d",
    success_bg="#f0fdf4",
    canvas_bg="#0f141b",
    ruler_bg="#e7ecf2",
    ruler_pixel="#4f5b6b",
    ruler_degree="#8a5a00",
)

_ACTIVE_TOKENS: ThemeTokens = DARK_TOKENS


def theme_tokens() -> ThemeTokens:
    """Return the active desktop theme tokens."""
    return _ACTIVE_TOKENS


_STYLE = """
    QWidget {
        font-size: BODY_SIZE;
    }
    QMainWindow, QDialog {
        background: BG;
        color: TEXT;
    }
    QFrame#workspaceHeader {
        background: SURFACE;
        border: 1px solid BORDER;
        border-radius: 8px;
    }
    QFrame#inlineEditorHeader {
        background: SURFACE;
        border: 1px solid BORDER;
        border-radius: 8px;
    }
    QFrame#panelInspector {
        background: SURFACE;
        border: 1px solid BORDER;
        border-radius: 8px;
    }
    QFrame#floatingCanvasBar {
        background: FLOATING_BG;
        border: 1px solid BORDER_STRONG;
        border-radius: 18px;
    }
    QFrame[card="true"] {
        background: SURFACE;
        border: 1px solid BORDER;
        border-radius: 8px;
    }
    QFrame[cardSubtle="true"] {
        background: SURFACE_ALT;
        border: 1px solid BORDER;
        border-radius: 6px;
    }
    QFrame#modeBanner {
        background: WARNING_BG;
        border: 1px solid WARNING;
        border-radius: 8px;
    }
    QFrame#statusBarFrame {
        background: SURFACE;
        border: 1px solid BORDER;
        border-radius: 6px;
    }
    QFrame#previewToolbar, QFrame#previewBottomBar, QFrame#panelsToolbar {
        background: SURFACE;
        border: 1px solid BORDER;
        border-radius: 6px;
    }
    QFrame#previewInspector {
        background: SURFACE;
        border: 1px solid BORDER;
        border-radius: 8px;
    }
    QFrame#collapsibleCard {
        background: SURFACE_ALT;
        border: 1px solid BORDER;
        border-radius: 6px;
    }
    QToolButton#collapsibleToggle {
        background: transparent;
        border: none;
        border-radius: 4px;
        padding: 5px 6px;
        font-weight: 600;
        color: TEXT;
        text-align: left;
    }
    QToolButton#collapsibleToggle:hover {
        background: ELEVATED;
    }
    QToolButton#collapsibleToggle:focus {
        border: 1px solid LINK;
    }
    QLabel[sectionTitle="true"] {
        font-size: HEADING_SIZE;
        font-weight: 600;
        color: TEXT;
    }
    QLabel[heroTitle="true"] {
        font-size: HERO_SIZE;
        font-weight: 600;
        color: TEXT;
    }
    QLabel[brandTitle="true"] {
        font-size: HEADING_SIZE;
        font-weight: 700;
        color: TEXT;
    }
    QLabel[muted="true"] {
        color: TEXT_MUTED;
    }
    QLabel[fieldLabel="true"] {
        color: TEXT_MUTED;
        font-weight: 500;
    }
    QLabel[errorText="true"] {
        color: DANGER;
        background: DANGER_BG;
        border: 1px solid DANGER;
        border-radius: 6px;
        padding: 6px 10px;
    }
    QLabel[badge="true"] {
        background: ELEVATED;
        color: TEXT_MUTED;
        border: 1px solid BORDER;
        border-radius: 10px;
        padding: 1px 8px;
    }
    QLabel[badgeState="active"] {
        background: HIGHLIGHT;
        color: HIGHLIGHTED_TEXT;
        border: 1px solid ACCENT;
        border-radius: 10px;
        padding: 1px 8px;
        font-weight: 600;
    }
    QLabel[badgeState="done"] {
        background: SUCCESS_BG;
        color: SUCCESS;
        border: 1px solid SUCCESS;
        border-radius: 10px;
        padding: 1px 8px;
        font-weight: 600;
    }
    QLabel[badgeState="warning"] {
        background: WARNING_BG;
        color: WARNING;
        border: 1px solid WARNING;
        border-radius: 10px;
        padding: 1px 8px;
        font-weight: 600;
    }
    QLabel[stepState="pending"] {
        color: TEXT_MUTED;
        padding: 3px 10px;
        border-radius: 12px;
        background: transparent;
        border: 1px solid transparent;
    }
    QLabel[stepState="active"] {
        color: HIGHLIGHTED_TEXT;
        background: HIGHLIGHT;
        border: 1px solid ACCENT;
        border-radius: 12px;
        padding: 3px 10px;
        font-weight: 600;
    }
    QLabel[stepState="done"] {
        color: SUCCESS;
        background: SUCCESS_BG;
        border: 1px solid BORDER;
        border-radius: 12px;
        padding: 3px 10px;
    }
    QMenuBar {
        background: BG;
        color: TEXT;
        border-bottom: 1px solid BORDER;
        padding: 2px 4px;
    }
    QMenuBar::item {
        background: transparent;
        padding: 4px 9px;
        border-radius: 4px;
    }
    QMenuBar::item:selected {
        background: ELEVATED;
    }
    QMenu {
        background: SURFACE;
        color: TEXT;
        border: 1px solid BORDER_STRONG;
        border-radius: 6px;
        padding: 4px;
    }
    QMenu::item {
        padding: 5px 22px 5px 12px;
        border-radius: 4px;
    }
    QMenu::item:selected {
        background: HIGHLIGHT;
        color: HIGHLIGHTED_TEXT;
    }
    QMenu::item:disabled {
        color: DISABLED_TEXT;
    }
    QMenu::separator {
        height: 1px;
        background: BORDER;
        margin: 4px 8px;
    }
    QToolTip {
        background: TOOLTIP_BG;
        color: TOOLTIP_TEXT;
        border: 1px solid BORDER_STRONG;
        border-radius: 5px;
        padding: 5px 8px;
    }
    QPushButton, QToolButton, QComboBox {
        padding: 4px 10px;
        border: 1px solid BORDER;
        border-radius: 5px;
        background: ELEVATED;
        color: TEXT;
    }
    QComboBox {
        padding-right: 20px;
    }
    QComboBox::drop-down {
        border: 0;
        width: 18px;
    }
    QComboBox QAbstractItemView {
        background: SURFACE;
        color: TEXT;
        border: 1px solid BORDER_STRONG;
        selection-background-color: HIGHLIGHT;
        selection-color: HIGHLIGHTED_TEXT;
        outline: 0;
    }
    QToolButton {
        padding-right: 16px;
    }
    QToolButton[segmented="true"] {
        padding: 4px 10px;
    }
    QToolButton[segmented="true"]:checked {
        background: HIGHLIGHT;
        color: HIGHLIGHTED_TEXT;
        border: 1px solid ACCENT;
        font-weight: 600;
    }
    QPushButton:hover, QToolButton:hover, QComboBox:hover {
        background: ELEVATED_HOVER;
        border-color: BORDER_STRONG;
    }
    QPushButton:focus, QToolButton:focus, QComboBox:focus {
        border-color: LINK;
    }
    QPushButton:pressed, QToolButton:pressed {
        background: ELEVATED_PRESSED;
    }
    QPushButton[primary="true"]:enabled {
        background: PRIMARY_FILL;
        color: PRIMARY_TEXT;
        border: 1px solid PRIMARY_FILL;
        font-weight: 600;
    }
    QPushButton[primary="true"]:enabled:hover {
        background: PRIMARY_HOVER;
        border-color: PRIMARY_HOVER;
    }
    QPushButton[primary="true"]:focus {
        border-color: TEXT;
    }
    QPushButton[subtle="true"] {
        background: transparent;
        border: 1px solid BORDER;
        color: TEXT;
    }
    QPushButton[subtle="true"]:hover {
        background: ELEVATED;
        border-color: BORDER_STRONG;
    }
    QPushButton:disabled, QToolButton:disabled, QComboBox:disabled {
        background: BG;
        color: DISABLED_TEXT;
        border: 1px dashed DISABLED_TEXT;
    }
    QLineEdit, QSpinBox, QDoubleSpinBox, QPlainTextEdit {
        background: BASE;
        color: TEXT;
        border: 1px solid BORDER;
        border-radius: 5px;
        padding: 4px 8px;
        selection-background-color: HIGHLIGHT;
        selection-color: HIGHLIGHTED_TEXT;
    }
    QLineEdit:hover, QSpinBox:hover, QDoubleSpinBox:hover {
        border-color: BORDER_STRONG;
    }
    QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QPlainTextEdit:focus {
        border-color: LINK;
    }
    QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {
        background: BG;
        color: DISABLED_TEXT;
        border-color: BORDER;
    }
    QCheckBox {
        spacing: 6px;
        color: TEXT;
    }
    QCheckBox:disabled {
        color: DISABLED_TEXT;
    }
    QCheckBox::indicator {
        width: 15px;
        height: 15px;
        border: 1px solid BORDER_STRONG;
        border-radius: 3px;
        background: BASE;
    }
    QCheckBox::indicator:hover {
        border-color: ACCENT;
    }
    QCheckBox::indicator:checked {
        background: PRIMARY_FILL;
        border-color: PRIMARY_FILL;
    }
    QCheckBox::indicator:disabled {
        background: BG;
        border-color: BORDER;
    }
    QSlider::groove:horizontal {
        height: 4px;
        background: BORDER;
        border-radius: 2px;
    }
    QSlider::sub-page:horizontal {
        background: PRIMARY_FILL;
        border-radius: 2px;
    }
    QSlider::handle:horizontal {
        background: TEXT;
        border: 1px solid BORDER_STRONG;
        width: 13px;
        height: 13px;
        margin: -5px 0;
        border-radius: 7px;
    }
    QSlider::handle:horizontal:hover {
        background: PRIMARY_FILL;
        border-color: PRIMARY_FILL;
    }
    QSlider::handle:horizontal:disabled {
        background: DISABLED_TEXT;
        border-color: BORDER;
    }
    QGroupBox {
        background: SURFACE;
        border: 1px solid BORDER;
        border-radius: 6px;
        margin-top: 12px;
        padding: 12px 10px 10px 10px;
        font-weight: 600;
        color: TEXT;
    }
    QGroupBox::title {
        subcontrol-origin: margin;
        left: 10px;
        padding: 0 5px;
        color: TEXT_MUTED;
    }
    QTabWidget::pane {
        border: 1px solid BORDER;
        border-radius: 6px;
        background: SURFACE;
        top: -1px;
        padding: 6px;
    }
    QTabBar::tab {
        background: ELEVATED;
        color: TEXT_MUTED;
        border: 1px solid BORDER;
        border-bottom: none;
        border-top-left-radius: 5px;
        border-top-right-radius: 5px;
        padding: 6px 14px;
        margin-right: 3px;
    }
    QTabBar::tab:selected {
        background: SURFACE;
        color: TEXT;
        font-weight: 600;
        border-bottom: 2px solid ACCENT;
    }
    QTabBar::tab:hover:!selected {
        background: ELEVATED_HOVER;
        color: TEXT;
    }
    QTableView, QTableWidget {
        background: BASE;
        alternate-background-color: SURFACE_ALT;
        border: 1px solid BORDER;
        border-radius: 6px;
        gridline-color: BORDER;
        selection-background-color: HIGHLIGHT;
        selection-color: HIGHLIGHTED_TEXT;
    }
    QTableView::item, QTableWidget::item {
        padding: 0 6px;
    }
    QHeaderView::section {
        background: SURFACE;
        color: TEXT_MUTED;
        font-weight: 600;
        padding: 4px 8px;
        border: 0;
        border-right: 1px solid BORDER;
        border-bottom: 1px solid BORDER;
    }
    QLabel#pinnedPanelHeader {
        background: SURFACE;
        color: TEXT_MUTED;
        font-weight: 600;
        border-right: 1px solid BORDER;
        border-bottom: 1px solid BORDER;
    }
    QListWidget {
        background: BASE;
        border: 1px solid BORDER;
        border-radius: 6px;
        padding: 4px;
        outline: 0;
    }
    QListWidget::item {
        padding: 6px 10px;
        border-radius: 4px;
    }
    QListWidget::item:hover {
        background: ELEVATED;
    }
    QListWidget::item:selected {
        background: HIGHLIGHT;
        color: HIGHLIGHTED_TEXT;
    }
    QListWidget#workspaceNavigation {
        background: BASE;
        border: 1px solid BORDER;
        border-radius: 6px;
        padding: 2px;
    }
    QListWidget#workspaceNavigation:focus {
        border: 1px solid LINK;
    }
    QListWidget#workspaceNavigation::item {
        padding: 4px 12px;
        margin: 0;
        border-left: 3px solid transparent;
        border-radius: 4px;
        font-weight: 500;
    }
    QListWidget#workspaceNavigation::item:hover:!selected {
        background: ELEVATED;
    }
    QListWidget#workspaceNavigation::item:selected {
        border-left: 3px solid palette(accent);
        background: HIGHLIGHT;
        color: HIGHLIGHTED_TEXT;
        font-weight: 600;
    }
    QFrame#mosaicPreviewSurface {
        border: 1px solid BORDER;
        background: CANVAS_BG;
    }
    QFrame#mosaicPreviewSurface:focus {
        border: 2px solid LINK;
    }
    QDockWidget {
        titlebar-close-icon: none;
        color: TEXT;
    }
    QDockWidget::title {
        background: SURFACE;
        padding: 5px 10px;
        border-top: 1px solid BORDER;
        border-bottom: 1px solid BORDER;
        font-weight: 600;
        color: TEXT_MUTED;
    }
    QProgressBar#workspaceProgress {
        background: BASE;
        border: 1px solid BORDER;
        border-radius: 5px;
    }
    QProgressBar#workspaceProgress::chunk {
        background: PRIMARY_FILL;
        border-radius: 4px;
    }
    QLabel#jobPercentage {
        font-size: HEADING_SIZE;
        font-weight: 700;
        min-width: 54px;
        color: TEXT;
    }
    QScrollArea {
        background: transparent;
        border: none;
    }
    QScrollBar:vertical {
        background: transparent;
        width: 10px;
        margin: 0;
    }
    QScrollBar::handle:vertical {
        background: BORDER_STRONG;
        min-height: 28px;
        border-radius: 5px;
        margin: 2px;
    }
    QScrollBar::handle:vertical:hover {
        background: TEXT_MUTED;
    }
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
        height: 0;
    }
    QScrollBar:horizontal {
        background: transparent;
        height: 10px;
        margin: 0;
    }
    QScrollBar::handle:horizontal {
        background: BORDER_STRONG;
        min-width: 28px;
        border-radius: 5px;
        margin: 2px;
    }
    QScrollBar::handle:horizontal:hover {
        background: TEXT_MUTED;
    }
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
        width: 0;
    }
    QSplitter::handle {
        background: BORDER;
    }
    QMainWindow::separator {
        background: BORDER;
        width: 4px;
        height: 4px;
    }
    QMainWindow::separator:hover {
        background: ACCENT;
    }
    QDockWidget#workspaceHeaderDock,
    QDockWidget#panelInspectorDock {
        border: none;
    }
"""


class ResponsiveRow(QWidget):
    """Switch from horizontal to vertical flow when available width is tight."""

    def __init__(self, first: QWidget, actions: QHBoxLayout) -> None:
        super().__init__()
        self._first = first
        self._actions = actions
        self._layout = QBoxLayout(QBoxLayout.Direction.LeftToRight, self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(6)
        self._layout.addWidget(first)
        self._layout.addLayout(actions, 1)

    def minimumSizeHint(self) -> QSize:
        if not (isValid(self) and isValid(self._first) and isValid(self._actions)):
            return QSize()
        size = super().minimumSizeHint()
        size.setWidth(max(self._first.minimumSizeHint().width(), self._actions.minimumSize().width()))
        return size

    def event(self, event: QEvent) -> bool:
        if not isValid(self):
            return False
        if (
            event.type() in (QEvent.Type.Resize, QEvent.Type.LayoutRequest)
            and isValid(self._first)
            and isValid(self._actions)
            and isValid(self._layout)
            and isValid(self.window())
        ):
            row_width = (
                self._first.minimumSizeHint().width()
                + self._actions.minimumSize().width()
                + self._layout.spacing()
            )
            direction = (
                QBoxLayout.Direction.TopToBottom
                if self.width() < row_width
                else QBoxLayout.Direction.LeftToRight
            )
            if direction != self._layout.direction():
                self._layout.setDirection(direction)
                self.updateGeometry()
        return super().event(event)


def apply_theme(name: str) -> None:
    global _ACTIVE_TOKENS
    app = QApplication.instance()
    assert isinstance(app, QApplication)
    dark = name == "Dark"
    tokens = DARK_TOKENS if dark else LIGHT_TOKENS
    _ACTIVE_TOKENS = tokens

    # Clear the stylesheet's widget palettes before resolving palette() colors again.
    app.setStyleSheet("")
    if app.style().name().lower() != "fusion":
        app.setStyle("Fusion")
    app.styleHints().setColorScheme(Qt.ColorScheme.Dark if dark else Qt.ColorScheme.Light)
    font = QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont)
    if font.pointSizeF() > 0:
        body_size = f"{font.pointSizeF():g}pt"
        heading_size = f"{font.pointSizeF() * 1.125:g}pt"
        hero_size = f"{font.pointSizeF() * 1.333:g}pt"
    else:
        body_size = f"{font.pixelSize()}px"
        heading_size = f"{round(font.pixelSize() * 1.125)}px"
        hero_size = f"{round(font.pixelSize() * 1.333)}px"
    app.setFont(font)

    palette = QPalette()
    role = QPalette.ColorRole
    colors = {
        role.Window: tokens.bg,
        role.WindowText: tokens.text,
        role.Base: tokens.base,
        role.AlternateBase: tokens.surface_alt,
        role.Text: tokens.text,
        role.Button: tokens.elevated,
        role.ButtonText: tokens.text,
        role.Mid: tokens.border,
        role.Light: tokens.border_strong,
        role.Midlight: tokens.surface,
        role.Dark: tokens.canvas_bg if dark else "#a0a7ac",
        role.Shadow: "#090b10" if dark else "#859096",
        role.Highlight: tokens.highlight,
        role.HighlightedText: tokens.highlighted_text,
        role.Accent: tokens.accent,
        role.Link: tokens.link,
        role.ToolTipBase: tokens.tooltip_bg,
        role.ToolTipText: tokens.tooltip_text,
        role.PlaceholderText: tokens.text_muted,
    }
    for key, value in colors.items():
        palette.setColor(key, QColor(value))
    for key in (role.Text, role.WindowText, role.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, key, QColor(tokens.text_disabled))
    app.setPalette(palette)

    replacements = {
        "PRIMARY_FILL": tokens.accent,
        "PRIMARY_HOVER": tokens.accent_hover,
        "PRIMARY_TEXT": tokens.accent_text,
        "DISABLED_TEXT": tokens.text_disabled,
        "BODY_SIZE": body_size,
        "HEADING_SIZE": heading_size,
        "HERO_SIZE": hero_size,
        "BG": tokens.bg,
        "SURFACE_ALT": tokens.surface_alt,
        "SURFACE": tokens.surface,
        "BASE": tokens.base,
        "ELEVATED_HOVER": tokens.elevated_hover,
        "ELEVATED_PRESSED": tokens.elevated_pressed,
        "ELEVATED": tokens.elevated,
        "BORDER_STRONG": tokens.border_strong,
        "BORDER": tokens.border,
        "TEXT_MUTED": tokens.text_muted,
        "TEXT": tokens.text,
        "HIGHLIGHTED_TEXT": tokens.highlighted_text,
        "HIGHLIGHT": tokens.highlight,
        "ACCENT": tokens.accent,
        "LINK": tokens.link,
        "TOOLTIP_BG": tokens.tooltip_bg,
        "TOOLTIP_TEXT": tokens.tooltip_text,
        "DANGER_BG": tokens.danger_bg,
        "DANGER": tokens.danger,
        "WARNING_BG": tokens.warning_bg,
        "WARNING": tokens.warning,
        "SUCCESS_BG": tokens.success_bg,
        "SUCCESS": tokens.success,
        "CANVAS_BG": tokens.canvas_bg,
        "FLOATING_BG": "rgba(18, 22, 30, 224)" if dark else "rgba(255, 255, 255, 235)",
    }
    style = _STYLE
    for placeholder, value in replacements.items():
        style = style.replace(placeholder, value)
    app.setStyleSheet(style)


def add_theme_menu(
    view: QMenu, settings: QSettings, *, on_changed: Callable[[], None] | None = None
) -> dict[str, QAction]:
    name = settings.value("appearance/theme", "Dark")
    if name not in ("Dark", "Light"):
        name = "Dark"
    apply_theme(name)
    menu = view.addMenu("Theme")
    group = QActionGroup(menu)
    actions: dict[str, QAction] = {}
    for option in ("Dark", "Light"):
        action = menu.addAction(option)
        group.addAction(action)
        action.setCheckable(True)
        action.setChecked(option == name)
        actions[option] = action

    def select(option: str) -> None:
        apply_theme(option)
        settings.setValue("appearance/theme", option)
        if on_changed is not None:
            on_changed()

    group.triggered.connect(lambda action: select(action.text()))
    return actions
