"""SpotDesk's compact Fluent-inspired Qt widget appearance on Windows."""
import sys

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QPalette


# Use palette roles so that a system theme change also updates the widgets.
# Keep the operating system's window decorations and all standard Qt controls.
MODERN_STYLE = """
QMainWindow, QDialog { background: palette(window); }
QLabel[visualRole="heading"] { font-size: 19px; font-weight: 600; }
QLabel[visualRole="brand"] { font-size: 16px; font-weight: 600; }
QLabel[visualRole="section"] { font-size: 14px; font-weight: 600; }
QLabel[visualRole="muted"] { color: palette(placeholder-text); }
QPushButton, QLineEdit, QComboBox {
    border: 1px solid palette(mid);
    border-radius: 8px;
    background: palette(base);
    color: palette(text);
    min-height: 20px;
    padding: 5px 9px;
}
QPushButton { background: palette(button); }
QPushButton[compact="true"] { min-height: 16px; padding: 3px 8px; border-radius: 7px; }
QPushButton:hover, QComboBox:hover { background: palette(alternate-base); }
QPushButton:pressed, QPushButton:checked { background: palette(midlight); }
QPushButton:focus, QLineEdit:focus, QComboBox:focus {
    border: 1px solid palette(highlight);
    outline: none;
}
QPushButton[primary="true"]:enabled {
    background: palette(highlight);
    border-color: palette(highlight);
    color: palette(highlighted-text);
    font-weight: 600;
}
QPushButton[primary="true"]:enabled:hover { background: palette(link); }
QPushButton[primary="true"]:enabled:focus { border: 2px solid palette(text); padding: 4px 8px; }
QPushButton[primary="true"]:enabled:pressed { border: 2px solid palette(text); padding: 4px 8px; }
QPushButton:disabled, QComboBox:disabled, QLineEdit:disabled {
    color: palette(placeholder-text);
    background: palette(window);
    border-color: palette(mid);
}
QComboBox { padding-right: 22px; }
QComboBox::drop-down { width: 23px; border: none; }
QComboBox::down-arrow { image: none; }
QComboBox QAbstractItemView {
    background: palette(base); color: palette(text);
    border: 1px solid palette(mid); border-radius: 8px;
    selection-background-color: palette(highlight);
    selection-color: palette(highlighted-text);
    padding: 4px; outline: 0;
}
QMenu {
    background: palette(base); color: palette(text);
    border: 1px solid palette(mid); border-radius: 9px; padding: 5px;
}
QMenu::item { padding: 7px 22px 7px 12px; border-radius: 6px; }
QMenu::item:selected { background: palette(alternate-base); color: palette(text); }
QMenu::item:disabled { color: palette(placeholder-text); }
QMenu::separator { height: 1px; background: palette(mid); margin: 4px 6px; }
QMenuBar { background: palette(window); }
QMenuBar::item { padding: 3px 8px; border-radius: 6px; }
QMenuBar::item:selected { background: palette(alternate-base); }
QTabWidget::pane { border: none; background: palette(window); }
QTabBar::tab {
    background: transparent; color: palette(placeholder-text);
    border: 1px solid transparent; border-radius: 8px;
    padding: 6px 17px; margin: 1px 2px;
}
QTabBar::tab:selected { background: palette(base); color: palette(text); border-color: palette(mid); font-weight: 600; }
QTabBar::tab:hover:!selected { background: palette(midlight); }
QTabBar::tab:focus { border-color: palette(highlight); }
QScrollArea { border: none; background: transparent; }
QTableWidget, QListWidget, QPlainTextEdit {
    background: palette(base); color: palette(text);
    border: 1px solid palette(mid); border-radius: 10px;
    alternate-background-color: palette(alternate-base);
    selection-background-color: palette(midlight); selection-color: palette(text);
}
QTableWidget { selection-background-color: palette(midlight); }
QTableWidget::item { padding: 3px; border: none; }
QTableWidget::item:focus { border-bottom: 1px solid palette(highlight); }
QHeaderView { background: palette(base); }
QHeaderView::section {
    background: palette(base); color: palette(placeholder-text);
    border: none; border-bottom: 1px solid palette(mid);
    padding: 4px 5px;
}
QPlainTextEdit { padding: 3px 5px; }
QPlainTextEdit#pathPreview {
    background: palette(base); border: 1px solid transparent;
    border-radius: 6px; color: palette(text); padding: 1px 2px;
}
QPlainTextEdit#pathPreview:focus { border-color: palette(highlight); }
QGroupBox {
    border: 1px solid palette(mid); border-radius: 10px;
    margin-top: 12px; padding: 9px; background: palette(base);
}
QGroupBox::title {
    subcontrol-origin: margin; left: 12px; padding: 0 4px; color: palette(text);
}
QProgressBar {
    border: 1px solid palette(mid); border-radius: 6px;
    background: palette(alternate-base); text-align: center;
}
QProgressBar::chunk { background: palette(highlight); border-radius: 5px; }
QListWidget::item { padding: 5px 8px; }
QWidget#downloadSettings, QWidget#sectionCard {
    border: 1px solid palette(mid); border-radius: 12px; background: palette(base);
}
QWidget#emptyPreview {
    background: palette(base); border: 1px solid palette(mid); border-radius: 12px;
}
QCheckBox { spacing: 8px; padding: 3px 0; }
QCheckBox::indicator { width: 16px; height: 16px; }
QComboBox QAbstractItemView::item { min-height: 23px; padding: 3px 8px; }
QComboBox QAbstractItemView::item:selected {
    background: palette(highlight); color: palette(highlighted-text);
    border-radius: 5px;
}
"""


def configure_appearance(app):
    if sys.platform != "win32":
        return

    app.setStyle("Fusion")
    hints = app.styleHints()

    def apply_scheme():
        dark = hints.colorScheme() == Qt.ColorScheme.Dark
        role = QPalette.ColorRole
        palette = QPalette()
        colors = {
            role.Window: "#111318" if dark else "#f5f6fa",
            role.WindowText: "#f2f4f8" if dark else "#20242c",
            role.Base: "#1b1e25" if dark else "#ffffff",
            role.AlternateBase: "#20242c" if dark else "#f5f7fa",
            role.Text: "#f2f4f8" if dark else "#20242c",
            role.Button: "#262a33" if dark else "#ffffff",
            role.ButtonText: "#f2f4f8" if dark else "#20242c",
            role.ToolTipBase: "#262a33" if dark else "#ffffff",
            role.ToolTipText: "#f2f4f8" if dark else "#20242c",
            role.Highlight: "#79aaff" if dark else "#3267df",
            role.HighlightedText: "#101923" if dark else "#ffffff",
            role.Accent: "#79aaff" if dark else "#3267df",
            role.Link: "#94bcff" if dark else "#2855bd",
            role.LinkVisited: "#cdb4fa" if dark else "#6545a5",
            role.PlaceholderText: "#a7b0bf" if dark else "#596575",
            role.BrightText: "#ffb4ab" if dark else "#b42318",
            role.Light: "#505760" if dark else "#ffffff",
            role.Midlight: "#27374e" if dark else "#e5edfc",
            role.Mid: "#3b414d" if dark else "#dce0e8",
            role.Dark: "#16191d" if dark else "#a5aeba",
            role.Shadow: "#101215" if dark else "#626d7a",
        }
        for key, value in colors.items():
            palette.setColor(key, QColor(value))
        for key in (role.Text, role.WindowText, role.ButtonText, role.PlaceholderText):
            palette.setColor(QPalette.ColorGroup.Disabled, key,
                             QColor("#929ba8" if dark else "#697484"))
        palette.setColor(QPalette.ColorGroup.Disabled, role.Highlight, QColor("#3b4149" if dark else "#dce0e8"))
        palette.setColor(QPalette.ColorGroup.Disabled, role.HighlightedText, QColor("#c1c6ce" if dark else "#596575"))
        app.setPalette(palette)

    apply_scheme()
    hints.colorSchemeChanged.connect(lambda _: QTimer.singleShot(0, apply_scheme))
