"""Use consistent Qt widgets on Windows, respecting the system color scheme."""
import sys

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QPalette


def configure_appearance(app):
    if sys.platform != "win32":
        return

    # Fusion is part of Qt Widgets. It avoids the legacy Windows classic
    # appearance on hosts without a modern native widget style.
    app.setStyle("Fusion")
    hints = app.styleHints()

    def apply_scheme():
        # Return to the platform palette before assessing each change.
        app.setPalette(QPalette())
        role = QPalette.ColorRole
        palette = app.palette()
        if hints.colorScheme() != Qt.ColorScheme.Dark:
            return
        if palette.color(role.Window).lightness() < 128:
            # Keep the native dark palette. Alternate rows must not resemble
            # a second selection color (some hosts supply saturated blue).
            base = palette.color(role.Base)
            text = palette.color(role.Text)
            palette.setColor(role.AlternateBase, QColor(
                *(round(a * 0.92 + b * 0.08) for a, b in zip(
                    (base.red(), base.green(), base.blue()),
                    (text.red(), text.green(), text.blue())))))
            app.setPalette(palette)
            return
        # Some Windows hosts advertise Dark but still supply a light palette.
        colors = {
            role.Window: "#22252a",
            role.WindowText: "#f0f2f5",
            role.Base: "#191c20",
            role.AlternateBase: "#282c32",
            role.Text: "#f0f2f5",
            role.Button: "#30353c",
            role.ButtonText: "#f0f2f5",
            role.ToolTipBase: "#30353c",
            role.ToolTipText: "#f0f2f5",
            role.Highlight: "#7bbaff",
            role.HighlightedText: "#102033",
            role.Accent: "#7bbaff",
            role.Link: "#8bc4ff",
            role.LinkVisited: "#cdb4fa",
            role.PlaceholderText: "#a6acb5",
            role.BrightText: "#ffb4ab",
            role.Light: "#505760",
            role.Midlight: "#424850",
            role.Mid: "#373c44",
            role.Dark: "#16191d",
            role.Shadow: "#101215",
        }
        for key, value in colors.items():
            palette.setColor(key, QColor(value))
        for key in (role.Text, role.WindowText, role.ButtonText, role.PlaceholderText):
            palette.setColor(QPalette.ColorGroup.Disabled, key, QColor("#9097a1"))
        palette.setColor(QPalette.ColorGroup.Disabled, role.Highlight, QColor("#3b4149"))
        palette.setColor(QPalette.ColorGroup.Disabled, role.HighlightedText, QColor("#c1c6ce"))
        app.setPalette(palette)

    apply_scheme()
    # The system may update its palette immediately after this signal.
    hints.colorSchemeChanged.connect(lambda _: QTimer.singleShot(0, apply_scheme))
