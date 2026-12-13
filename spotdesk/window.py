"""Development UI: one active protected operation, including playlist updates."""
from pathlib import Path
from html import escape
import shutil
import sys
from time import monotonic
import unicodedata

from PySide6.QtCore import Qt, QSettings, QStandardPaths, QTimer, QUrl, QSignalBlocker, QItemSelectionModel, QRectF, QPointF
from PySide6.QtGui import QAction, QDesktopServices, QIcon, QKeySequence, QTextOption, QPainter, QPen, QPalette, QPainterPath, QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QHeaderView, QLayout,
    QLabel, QLineEdit, QListWidget, QMainWindow, QMessageBox, QProgressBar, QPushButton, QInputDialog,
    QApplication, QDialog, QMenu, QPlainTextEdit, QScrollArea, QStackedWidget, QStyle, QStyledItemDelegate, QStyleOptionComboBox, QStyleOptionButton, QStyleOptionViewItem, QSystemTrayIcon, QTabWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from spotdesk.activity import ActivityPanel
from spotdesk.artwork import ArtworkLoader, COVER_ROLE
from spotdesk.appearance import MODERN_STYLE
from spotdesk.audio import BITRATES, audio_options
from spotdesk.download_process import DownloadProcess
from spotdesk.dependency_runtime import managed_ffmpeg
from spotdesk.duplicates import unchanged_existing_audio
from spotdesk.job_queue import JobQueue
from spotdesk.links import normalize_spotify_link, normalize_spotify_links
from spotdesk.local_state import DEFAULT_LAYOUT, LocalState, preset_name
from spotdesk.i18n import translator, resolve_language
from spotdesk.paths import available_presets, plan_paths
from spotdesk.preview_process import PreviewProcess
from spotdesk.playlist_update import _valid_path
from spotdesk.playlist_eta import PlaylistETA
from spotdesk.playlist_retry import failed_track, retry_index
from spotdesk.publication import (Destination, _valid_stat_tuple, cleanup_empty_workspace,
                                  create_child_directory, publish_verified)
from spotdesk.result_file import confirmed_result, playlist_result


PRESETS = {
    "auto": "Automatic", "flat": "Single folder", "artist": "Artist",
    "album": "Album", "artist-album": "Artist / Album", "album-artist": "Album / Artist",
    "playlist": "Playlist", "playlist-artist": "Playlist / Artist",
    "playlist-album": "Playlist / Album", "playlist-artist-album": "Playlist / Artist / Album",
}
CONFLICTS = {
    "existing_path": "A file or folder already exists.",
    "directory_collision": "A destination folder conflicts with an existing entry.",
    "redirected_path": "A destination component redirects to another location.",
    "planned_collision": "The planned path conflicts with another track.",
}


STAGES = {
    "searching": "Searching for audio",
    "audio_metadata": "Retrieving audio information",
    "downloading": "Downloading",
    "converting": "Converting audio",
    "embedding_metadata": "Writing metadata",
    "engine_error": "Audio engine reported an error",
}
ERRORS = {
    "invalid_link": "Enter a public Spotify track, album, playlist or artist link.",
    "metadata_failed": "Could not retrieve metadata. Check the link and connection.",
    "no_tracks": "No usable tracks were returned.",
    "ffmpeg_missing": "FFmpeg is missing in this development environment.",
    "dependencies_invalid": "Local dependencies failed verification. Restart SpotDesk to repair setup.",
    "download_failed": "The audio operation failed. No successful result was confirmed.",
    "protection_failed": "Could not start the protected audio process.",
    "termination_failed": "Could not confirm process termination.",
    "existing_unverified": "Existing file could not be verified. No file was changed.",
    "verification_failed": "Could not confirm the existing file or destination. No file was changed.",
    "playlist_changed": "Playlist paths or associations changed. Analyze again before updating.",
    "playlist_busy": "Another SpotDesk playlist operation is active. Analyze again after it finishes.",
    "playlist_conflict": "Playlist destination conflict. Existing files were not replaced.",
    "playlist_failed": "Could not confirm the playlist operation. Check the destination and analyze again.",
    "playlist_download_failed": "A playlist track failed before publication. Analyze the same playlist and settings again to retry only that track.",
    "playlist_record_failed": "Audio was published, but its playlist association could not be confirmed. Files were preserved. Analyze again before changing anything.",
}


def application_icon():
    return QIcon(str(Path(__file__).with_name("icon.svg")))


SELECTION_COLUMN = 6


def _draw_check(painter, box, checked, accent, border, mark, base):
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(accent if checked else border, 1.2))
    painter.setBrush(accent if checked else base)
    painter.drawRoundedRect(box, 2.5, 2.5)
    if checked:
        tick = QPainterPath(QPointF(box.left() + 3, box.top() + 7))
        tick.lineTo(box.left() + 6, box.top() + 10)
        tick.lineTo(box.left() + 11, box.top() + 4)
        pen = QPen(mark, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.drawPath(tick)
    painter.restore()


class RoundedCheckBox(QCheckBox):
    """Use the same indicator as the track selection, keeping Qt input handling."""

    def paintEvent(self, event):
        super().paintEvent(event)
        if sys.platform != "win32":
            return
        option = QStyleOptionButton()
        self.initStyleOption(option)
        rect = self.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator, option, self)
        group = QPalette.ColorGroup.Active if self.isEnabled() else QPalette.ColorGroup.Disabled
        palette = QApplication.palette()
        role = QPalette.ColorRole
        painter = QPainter(self)
        # Clear the native indicator before drawing; the label and focus remain native.
        painter.fillRect(rect, palette.color(role.Window))
        box = QRectF(rect.center().x() - 7, rect.center().y() - 7, 14, 14)
        _draw_check(painter, box, self.isChecked(), palette.color(group, role.Highlight),
                    palette.color(group, role.PlaceholderText), palette.color(group, role.HighlightedText),
                    palette.color(group, role.Base))
        painter.end()


class SelectionCheckDelegate(QStyledItemDelegate):
    """The checkmark mirrors the row selection; it must not toggle independently."""

    def paint(self, painter, option, index):
        # Keep the widget style's background and keyboard focus, but draw an
        # explicit, high-contrast check indicator using the current palette.
        view = QStyleOptionViewItem(option)
        self.initStyleOption(view, index)
        checked = view.checkState == Qt.CheckState.Checked
        view.features &= ~QStyleOptionViewItem.ViewItemFeature.HasCheckIndicator
        style = view.widget.style() if view.widget else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, view, painter, view.widget)

        palette = view.palette
        group = (palette.currentColorGroup() if view.state & QStyle.StateFlag.State_Enabled
                 else QPalette.ColorGroup.Disabled)
        role = QPalette.ColorRole
        # A stylesheet can replace the view's Highlight role with the row
        # background. Use the application accent for the actual checkmark.
        accent = QApplication.palette().color(group, role.Highlight)
        border = palette.color(group, role.Text)
        mark = QApplication.palette().color(group, role.HighlightedText)
        box = QRectF(view.rect.center().x() - 7, view.rect.center().y() - 7, 14, 14)
        _draw_check(painter, box, checked, accent, border, mark, palette.color(group, role.Base))

    def editorEvent(self, event, model, option, index):
        # The table's MultiSelection mode handles mouse and keyboard toggling.
        return False


class RoundedComboBox(QComboBox):
    """Retain the native popup and provide a visible palette-aware chevron."""

    def paintEvent(self, event):
        super().paintEvent(event)
        if sys.platform != "win32":
            return
        option = QStyleOptionComboBox()
        self.initStyleOption(option)
        arrow = self.style().subControlRect(QStyle.ComplexControl.CC_ComboBox, option,
                                            QStyle.SubControl.SC_ComboBoxArrow, self)
        center = arrow.center()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        group = QPalette.ColorGroup.Active if self.isEnabled() else QPalette.ColorGroup.Disabled
        color = QApplication.palette().color(group, QPalette.ColorRole.PlaceholderText)
        painter.setPen(QPen(color, 1.6, Qt.PenStyle.SolidLine,
                           Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        path = QPainterPath(QPointF(center.x() - 4, center.y() - 2))
        path.lineTo(center.x(), center.y() + 2)
        path.lineTo(center.x() + 4, center.y() - 2)
        painter.drawPath(path)
        painter.end()


class TrackTitleDelegate(QStyledItemDelegate):
    """Two-line metadata with a bounded thumbnail cache and musical fallback."""

    def __init__(self, table, artwork):
        super().__init__(table)
        self.artwork = artwork

    def paint(self, painter, option, index):
        view = QStyleOptionViewItem(option)
        self.initStyleOption(view, index)
        title = view.text
        artist = str(index.siblingAtColumn(1).data() or "")
        view.text = ""
        style = view.widget.style() if view.widget else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, view, painter, view.widget)
        palette = view.palette
        role = QPalette.ColorRole
        r = view.rect
        tile = QRectF(r.left() + 6, r.center().y() - 15, 30, 30)
        painter.save()
        painter.setClipRect(r)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setPen(QPen(palette.color(role.Mid), 1))
        painter.setBrush(palette.color(role.Base))
        painter.drawRoundedRect(tile, 6, 6)
        pixmap = self.artwork.pixmap(index.data(COVER_ROLE))
        if pixmap is not None:
            painter.save()
            clip = QPainterPath()
            clip.addRoundedRect(tile, 6, 6)
            painter.setClipPath(clip, Qt.ClipOperation.IntersectClip)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawPixmap(tile.toRect(), pixmap)
            painter.restore()
        else:
            painter.setBrush(palette.color(role.PlaceholderText))
            painter.drawEllipse(QRectF(tile.left() + 8, tile.top() + 17, 7, 5))
            painter.setPen(QPen(palette.color(role.PlaceholderText), 1.8, Qt.PenStyle.SolidLine,
                               Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.drawLine(QPointF(tile.left() + 14, tile.top() + 19), QPointF(tile.left() + 14, tile.top() + 8))
            painter.drawLine(QPointF(tile.left() + 14, tile.top() + 8), QPointF(tile.left() + 22, tile.top() + 11))
        left = r.left() + 44
        width = max(0, r.right() - left - 5)
        font = view.font
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(palette.color(role.Text))
        painter.drawText(QRectF(left, r.top() + 3, width, r.height() / 2),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                         painter.fontMetrics().elidedText(title, Qt.TextElideMode.ElideRight, width))
        font.setBold(False)
        painter.setFont(font)
        painter.setPen(palette.color(role.PlaceholderText))
        painter.drawText(QRectF(left, r.top() + r.height() / 2, width, r.height() / 2 - 3),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                         painter.fontMetrics().elidedText(artist, Qt.TextElideMode.ElideRight, width))
        painter.restore()


class TrackStateDelegate(QStyledItemDelegate):
    """Keep state text readable in both selected and unselected rows."""

    def paint(self, painter, option, index):
        state = index.data(Qt.ItemDataRole.UserRole)
        if state not in ("existing", "missing", "conflict"):
            super().paint(painter, option, index)
            return
        view = QStyleOptionViewItem(option)
        self.initStyleOption(view, index)
        label = view.text
        view.text = ""
        style = view.widget.style() if view.widget else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, view, painter, view.widget)
        palette = QApplication.palette()
        dark = palette.color(QPalette.ColorRole.Base).lightness() < 128
        colors = {"existing": "#78d8ac" if dark else "#196b43",
                  "missing": "#a7c7ff" if dark else "#2855bd",
                  "conflict": "#ffb4ab" if dark else "#a12419"}
        painter.save()
        painter.setFont(view.font)
        painter.setPen(QColor(colors[state]) if view.state & QStyle.StateFlag.State_Enabled
                       else palette.color(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text))
        rect = view.rect.adjusted(6, 0, -4, 0)
        painter.drawText(rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                         painter.fontMetrics().elidedText(label, Qt.TextElideMode.ElideRight, max(0, rect.width())))
        painter.restore()


class MainWindow(QMainWindow):
    def __init__(self, local_state=None, *, language="en"):
        super().__init__()
        self._local_state = local_state
        self._language = resolve_language(language)
        self._tr = translator(self._language)
        self._preferred_layout = dict(DEFAULT_LAYOUT)
        self.setWindowTitle(self._tr("SpotDesk — development preview"))
        self.setWindowIcon(application_icon())
        if sys.platform == "win32":
            self.setStyleSheet(MODERN_STYLE)
        self.resize(800, 600)
        self._queue = JobQueue()
        self._queue_blocked = False
        self._retry_job = None
        self._playlist_retry = None
        self._active_playlist_payload = None
        self._tracks = []
        self._source_kind = None
        self._mode = None
        self._download = None
        self._active_plan = None
        self._job = None
        self._job_identity = None
        self._cancel_requested = False
        self._result = None
        self._closing = False
        self._explicit_exit = False
        self._background = False
        self._tray = None
        self._background_watch = QTimer(self)
        self._background_watch.setInterval(1000)
        self._background_watch.timeout.connect(self._check_tray)
        self._background_exit = QTimer(self)
        self._background_exit.setSingleShot(True)
        self._background_exit.timeout.connect(self._exit_after_notice)
        quit_action = QAction(self._tr("Quit SpotDesk"), self)
        quit_action.setMenuRole(QAction.MenuRole.QuitRole)
        quit_action.setShortcut(QKeySequence.StandardKey.Quit)
        quit_action.triggered.connect(self._request_exit)
        self.menuBar().addMenu(self._tr("File")).addAction(quit_action)
        self.addAction(quit_action)
        from spotdesk import __version__
        from spotdesk.updates import ReleaseCheck

        self._release_check = ReleaseCheck(self)
        self._release_check.finished.connect(self._release_result)
        help_menu = self.menuBar().addMenu(self._tr("Help"))
        self._update_action = help_menu.addAction(self._tr("Check for updates…"), self._check_updates)
        version_action = help_menu.addAction(self._tr("Version: {version}", version=__version__))
        version_action.setEnabled(False)
        self._playlist_state_dir = Path(QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.GenericDataLocation)) / "SpotDesk" / "playlists"
        self._playlist_payload = None
        self._playlist_entries = []
        self._playlist_scope = None
        self._playlist_analysis_pending = False
        self._playlist_analysis_timer = QTimer(self)
        self._playlist_analysis_timer.setSingleShot(True)
        self._playlist_analysis_timer.setInterval(350)
        self._playlist_analysis_timer.timeout.connect(self._run_pending_playlist_analysis)
        self._playlist_invalid = False
        self._playlist_operation = None
        self._playlist_total = None
        self._playlist_counts = (0, 0)
        self._playlist_eta = None
        self._activity_started = None
        self._elapsed_for_audio = False
        self._preview_error = ""
        self._unavailable_returned = 0
        self._preview_pending = False
        self._preview_concurrent = False
        self._preview = PreviewProcess(self)
        self._preview.finished.connect(self._preview_finished)

        central = QWidget(self)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(16, 8, 16, 8)
        outer.setSpacing(6)
        self.tabs = QTabWidget(central)
        self.tabs.setDocumentMode(True)
        self.tabs.tabBar().setExpanding(False)
        self.tabs.tabBar().setDrawBase(False)
        brand = QWidget(self.tabs)
        brand_layout = QHBoxLayout(brand)
        brand_layout.setContentsMargins(2, 0, 12, 0)
        brand_layout.setSpacing(6)
        logo = QLabel()
        logo.setPixmap(application_icon().pixmap(22, 22))
        brand_layout.addWidget(logo)
        name = QLabel("SpotDesk")
        name.setProperty("visualRole", "brand")
        brand_layout.addWidget(name)
        self.tabs.setCornerWidget(brand, Qt.Corner.TopLeftCorner)
        self.tabs.setAccessibleName(self._tr("Main sections"))
        outer.addWidget(self.tabs, 1)
        self.setCentralWidget(central)

        self.download_tab = QWidget()
        download_layout = QVBoxLayout(self.download_tab)
        download_layout.setContentsMargins(0, 6, 0, 0)
        download_layout.setSpacing(6)
        download_page = QWidget()
        layout = QVBoxLayout(download_page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self.download_scroll = QScrollArea()
        self.download_scroll.setWidgetResizable(True)
        self.download_scroll.setWidget(download_page)
        self.tabs.addTab(self.download_tab, self._tr("Download"))

        activity_page = QWidget()
        activity_layout = QVBoxLayout(activity_page)
        activity_layout.setContentsMargins(0, 6, 0, 0)
        activity_layout.setSpacing(10)
        self.activity_scroll = QScrollArea()
        self.activity_scroll.setWidgetResizable(True)
        self.activity_scroll.setWidget(activity_page)
        self.tabs.addTab(self.activity_scroll, self._tr("Activity"))

        settings_page = QWidget()
        settings_layout = QVBoxLayout(settings_page)
        settings_layout.setContentsMargins(0, 6, 0, 0)
        settings_layout.setSpacing(10)
        self.settings_scroll = QScrollArea()
        self.settings_scroll.setWidgetResizable(True)
        self.settings_scroll.setWidget(settings_page)
        self.tabs.addTab(self.settings_scroll, self._tr("Settings"))
        heading = QLabel(self._tr("New download"))
        heading.setProperty("visualRole", "heading")
        intro = QLabel(self._tr("Paste a public Spotify link (Share → Copy link)."))
        intro.setProperty("visualRole", "muted")
        intro.setWordWrap(True)
        heading_row = QHBoxLayout()
        heading_row.setSpacing(12)
        heading_row.addWidget(heading)
        intro.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        heading_row.addWidget(intro, 1)
        download_layout.addLayout(heading_row)
        row = QHBoxLayout()
        self.link = QLineEdit()
        self.link.setPlaceholderText("https://open.spotify.com/...")
        self.link.setAccessibleName(self._tr("Spotify link"))
        self.preview_button = QPushButton(self._tr("Load link"))
        self.preview_button.setProperty("primary", True)
        self.preview_button.setMinimumWidth(94)
        row.addWidget(self.link, 1)
        row.addWidget(self.preview_button)
        self.preview_cancel = QPushButton(self._tr("Cancel loading"))
        row.addWidget(self.preview_cancel)
        self.import_links_button = QPushButton(self._tr("Multiple links…"))
        self.import_links_button.setToolTip(self._tr("Paste multiple links…"))
        row.addWidget(self.import_links_button)
        download_layout.addLayout(row)
        self.imported_row = QWidget()
        row = QHBoxLayout(self.imported_row)
        row.setContentsMargins(0, 0, 0, 0)
        self.imported_links = RoundedComboBox()
        self.imported_links.setAccessibleName(self._tr("Imported Spotify links"))
        self.imported_links.setPlaceholderText(self._tr("Choose an imported link to load"))
        self.clear_imported_links = QPushButton(self._tr("Clear imported links"))
        row.addWidget(self.imported_links, 1)
        row.addWidget(self.clear_imported_links)
        download_layout.addWidget(self.imported_row)
        self.import_links_button.clicked.connect(self._import_links)
        self.imported_links.activated.connect(self._choose_imported_link)
        self.clear_imported_links.clicked.connect(self._clear_imported_links)
        self.editor_status = QLabel()
        self.editor_status.setWordWrap(True)
        self.editor_status.setTextFormat(Qt.TextFormat.PlainText)
        download_layout.addWidget(self.editor_status)
        self.editor_status.hide()
        self.preview_cancel.clicked.connect(self._preview.cancel)
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels([self._tr("Title / Artist"), self._tr("Artists"), self._tr("Album"), self._tr("Duration"), self._tr("Status"), self._tr("Destination"), ""])
        self._artwork = ArtworkLoader(self.table)
        self.table.setItemDelegateForColumn(0, TrackTitleDelegate(self.table, self._artwork))
        self.table.setItemDelegateForColumn(4, TrackStateDelegate(self.table))
        self.table.setColumnHidden(1, True)
        self.table.setItemDelegateForColumn(SELECTION_COLUMN, SelectionCheckDelegate(self.table))
        self.table.horizontalHeaderItem(SELECTION_COLUMN).setToolTip(self._tr("Selected for download"))
        self.table.horizontalHeader().moveSection(SELECTION_COLUMN, 0)
        self.table.verticalHeader().hide()
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.verticalHeader().setDefaultSectionSize(max(40, self.table.fontMetrics().height() * 2 + 8))
        self.table.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.table.setColumnHidden(4, True)
        self.table.setColumnHidden(5, True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        header = self.table.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(SELECTION_COLUMN, QHeaderView.ResizeMode.Fixed)
        header.resizeSection(SELECTION_COLUMN, 32)
        header.resizeSection(1, 120)
        header.resizeSection(2, 176)
        header.resizeSection(4, 128)
        header.resizeSection(5, 230)
        self.table.setAccessibleName(self._tr("Loaded tracks"))
        self.table.setMinimumHeight(80)
        self.table.setAlternatingRowColors(True)
        self.preview_stack = QStackedWidget()
        self.empty_preview = QWidget()
        self.empty_preview.setObjectName("emptyPreview")
        empty_layout = QVBoxLayout(self.empty_preview)
        empty_layout.setContentsMargins(24, 16, 24, 16)
        empty_layout.setSpacing(6)
        self.empty_heading = QLabel()
        self.empty_heading.setProperty("visualRole", "section")
        self.empty_message = QLabel()
        self.empty_message.setProperty("visualRole", "muted")
        for label in (self.empty_heading, self.empty_message):
            label.setWordWrap(True)
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout.addStretch(1)
        empty_layout.addWidget(self.empty_heading)
        empty_layout.addWidget(self.empty_message)
        empty_layout.addStretch(1)
        self.preview_stack.addWidget(self.empty_preview)
        self.preview_stack.addWidget(self.table)

        self.selection_bar = QWidget()
        selection_row = QHBoxLayout(self.selection_bar)
        selection_row.setContentsMargins(0, 0, 0, 0)
        self.selection_summary = QLabel()
        selection_font = self.selection_summary.font()
        selection_font.setBold(True)
        self.selection_summary.setFont(selection_font)
        self.playlist_select_all = QPushButton(self._tr("Select all"))
        self.deselect_all = QPushButton(self._tr("Deselect all"))
        for button in (self.playlist_select_all, self.deselect_all):
            button.setProperty("compact", True)
        selection_row.addWidget(self.selection_summary, 1)
        selection_row.addWidget(self.playlist_select_all)
        selection_row.addWidget(self.deselect_all)
        download_layout.addWidget(self.selection_bar)
        self.playlist_actions = QWidget()
        playlist_actions = QHBoxLayout(self.playlist_actions)
        playlist_actions.setContentsMargins(0, 0, 0, 0)
        self.playlist_plan_button = QPushButton(self._tr("Refresh analysis"))
        self.playlist_plan_button.setToolTip(self._tr("Check existing files, missing tracks and conflicts before updating."))
        self.playlist_export_button = QPushButton(self._tr("Export M3U8"))
        for button in (self.playlist_plan_button, self.playlist_export_button):
            playlist_actions.addWidget(button)
        playlist_actions.addStretch(1)

        # Details are optional and modeless: opening them never shrinks the
        # track list, and every change still updates the same live controls.
        self.options_panel = QDialog(self)
        self.options_panel.setWindowTitle(self._tr("Download options"))
        self.options_panel.setModal(False)
        self.options_panel.setMinimumWidth(380)
        options_layout = QVBoxLayout(self.options_panel)
        options_layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        options_layout.setContentsMargins(16, 16, 16, 16)
        options_layout.setSpacing(10)
        explanation = QLabel(self._tr("Changes apply immediately to the next download."))
        explanation.setWordWrap(True)
        options_layout.addWidget(explanation)
        self.audio_format = RoundedComboBox()
        self.audio_format.setAccessibleName(self._tr("Audio format"))
        for value in BITRATES:
            self.audio_format.addItem(value.upper() if value != "opus" else "Opus", value)
        self.bitrate = RoundedComboBox()
        self.bitrate.setAccessibleName(self._tr("Conversion bitrate"))
        self.bitrate.setToolTip(self._tr("Conversion setting only; does not increase source quality. Existing verified files are kept."))
        self._set_bitrates()
        row = QHBoxLayout()
        self.destination = QLineEdit()
        music = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.MusicLocation)
        self._default_parent = None
        if music and Path(music).is_absolute():
            try:
                self._default_parent = Destination.capture(music)
            except (ValueError, OSError, RuntimeError):
                pass
        self._default_destination = str(self._default_parent.root / "SpotDesk"
                                        if self._default_parent else Path.home())
        self.destination.setText(self._default_destination)
        self.destination.setAccessibleName(self._tr("Destination folder"))
        self.browse = QPushButton(self._tr("Browse…"))
        self.create_destination = QPushButton(self._tr("Create folder"))
        self.create_destination.setAccessibleName(self._tr("Create default destination folder"))
        label = QLabel(self._tr("Destination"))
        label.setBuddy(self.destination)
        row.addWidget(label)
        row.addWidget(self.destination, 1)
        row.addWidget(self.browse)
        row.addWidget(self.create_destination)
        destination_row = row
        self.preset = RoundedComboBox()
        self.preset.setAccessibleName(self._tr("Folder preset"))
        self.preset.addItem(self._tr(PRESETS["auto"]), "auto")
        self.preset.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.preset.setMinimumContentsLength(12)
        self.show_paths = RoundedCheckBox(self._tr("Show file paths in list"))
        options_layout.addWidget(self.show_paths)
        self.show_paths.toggled.connect(self._update_path_column)
        self._update_path_column()
        self.advanced_toggle = RoundedCheckBox(self._tr("Advanced naming options"))
        options_layout.addWidget(self.advanced_toggle)
        self.advanced_options = QWidget()
        advanced = QVBoxLayout(self.advanced_options)
        advanced.setContentsMargins(0, 0, 0, 0)
        naming_form = QFormLayout()
        naming_form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.filename = RoundedComboBox()
        self.filename.setAccessibleName(self._tr("File name pattern"))
        for value, label in (
            ("auto", "Automatic"), ("title", "Title"), ("artist-title", "Artist – Title"),
            ("number-title", "Number – Title"), ("number-artist-title", "Number – Artist – Title"),
        ):
            self.filename.addItem(self._tr(label), value)
        self.numbering = RoundedComboBox()
        self.numbering.setAccessibleName(self._tr("Track numbering"))
        self.numbering.setToolTip(self._tr("Applies to automatic or numbered file names."))
        self._set_numbering(None)
        label = QLabel(self._tr("File name"))
        label.setBuddy(self.filename)
        naming_form.addRow(label, self.filename)
        label = QLabel(self._tr("Numbering"))
        label.setBuddy(self.numbering)
        naming_form.addRow(label, self.numbering)
        advanced.addLayout(naming_form)
        self.all_artists = RoundedCheckBox(self._tr("Use all track artists in names"))
        self.split_compilations = RoundedCheckBox(self._tr("Group by track artist instead of album artist"))
        advanced.addWidget(self.all_artists)
        advanced.addWidget(self.split_compilations)
        self.advanced_options.hide()
        options_layout.addWidget(self.advanced_options)
        self.advanced_toggle.toggled.connect(self.advanced_options.setVisible)
        self.advanced_toggle.toggled.connect(lambda _: self.options_panel.adjustSize())
        self.options_close = QPushButton(self._tr("Close"))
        self.options_close.setAutoDefault(False)
        self.options_close.clicked.connect(self.options_panel.accept)
        options_layout.addWidget(self.options_close, 0, Qt.AlignmentFlag.AlignRight)
        layout.addWidget(self.preview_stack, 1)
        download_layout.addWidget(self.download_scroll, 1)
        download_layout.addWidget(self.playlist_actions)
        download_settings = QWidget()
        download_settings.setObjectName("downloadSettings")
        settings_strip = QVBoxLayout(download_settings)
        settings_strip.setContentsMargins(10, 8, 10, 6)
        settings_strip.setSpacing(5)
        settings_strip.addLayout(destination_row)
        row = QHBoxLayout()
        for control, label_text, minimum in (
            (self.audio_format, "Format", 4),
            (self.bitrate, "Bitrate", 8),
            (self.preset, "Folder preset", 10),
        ):
            control.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            control.setMinimumContentsLength(minimum)
            field = QVBoxLayout()
            field.setSpacing(2)
            label = QLabel(self._tr(label_text))
            label.setProperty("visualRole", "muted")
            label.setBuddy(control)
            field.addWidget(label)
            field.addWidget(control)
            row.addLayout(field, 2 if control is self.preset else 1)
        self.options_toggle = QPushButton(self._tr("More options…"))
        self.options_toggle.setCheckable(True)
        self.options_toggle.toggled.connect(self._set_options_visible)
        self.options_panel.finished.connect(lambda _: self.options_toggle.setChecked(False))
        self.personal_presets_button = QPushButton(self._tr("Personal presets"))
        self.personal_presets_button.setToolTip(self._tr("Save or apply your download settings."))
        self.personal_presets_menu = QMenu(self.personal_presets_button)
        self.personal_presets_menu.aboutToShow.connect(self._populate_personal_presets_menu)
        self.personal_presets_button.setMenu(self.personal_presets_menu)
        self.personal_presets_button.setVisible(self._local_state is not None)
        row.addWidget(self.personal_presets_button, 0, Qt.AlignmentFlag.AlignBottom)
        row.addWidget(self.options_toggle, 0, Qt.AlignmentFlag.AlignBottom)
        settings_strip.addLayout(row)
        download_layout.addWidget(download_settings)
        self.options_panel.hide()
        self.path_preview = QPlainTextEdit(self._tr("Select a track to preview its destination."))
        self.path_preview.setObjectName("pathPreview")
        self.path_preview.setAccessibleName(self._tr("Planned destination"))
        self.path_preview.setToolTip(self._tr("Planned destination"))
        self.path_preview.setReadOnly(True)
        self.path_preview.setTabChangesFocus(True)
        self.path_preview.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.path_preview.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        # Keep long paths scrollable and copyable without growing the fixed footer.
        self._set_path_preview_height(2)
        self.playlist_note = QLabel(self._tr("Existing audio is never replaced or removed."))
        self.playlist_note.setProperty("visualRole", "muted")
        self.playlist_note.setWordWrap(True)
        playlist_actions.addWidget(self.playlist_note, 1)
        settings_strip.addWidget(self.path_preview)

        # Keep the path, authorization notice and primary actions outside the
        # scrolling editor so they cannot disappear below a long preview.
        self.download_actions = QWidget()
        actions = QVBoxLayout(self.download_actions)
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(4)
        note = QLabel(self._tr("Audio from external sources, not Spotify. Authorized content only."))
        note.setWordWrap(True)
        note.setProperty("visualRole", "muted")
        row = QHBoxLayout()
        row.addWidget(note, 1)
        self.download_button = QPushButton(self._tr("Download selected track"))
        self.download_button.setMinimumHeight(34)
        self.download_button.setMinimumWidth(132)
        self.download_button.setProperty("primary", True)
        self.verify_button = QPushButton(self._tr("Verify existing file"))
        self.enqueue_button = QPushButton(self._tr("Add to queue"))
        self.cancel_button = QPushButton(self._tr("Cancel"))
        self.open_button = QPushButton(self._tr("Open result folder"))
        row.addWidget(self.verify_button)
        row.addWidget(self.enqueue_button)
        row.addWidget(self.download_button)
        actions.addLayout(row)
        outer.addWidget(self.download_actions)
        self.tabs.currentChanged.connect(lambda index: self.download_actions.setVisible(index == 0))
        self.operation_controls = QWidget()
        operation_layout = QVBoxLayout(self.operation_controls)
        operation_layout.setContentsMargins(0, 0, 0, 0)
        operation_layout.setSpacing(5)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setMaximumHeight(max(18, self.progress.fontMetrics().height() + 6))
        self.progress.hide()
        operation_layout.addWidget(self.progress)
        self.busy_note = QLabel(self._tr("Working…"))
        self.busy_note.setProperty("visualRole", "muted")
        self.busy_note.setWordWrap(True)
        self.busy_note.hide()
        operation_layout.addWidget(self.busy_note)
        self.elapsed = QLabel()
        self.elapsed.setAccessibleName(self._tr("Elapsed time"))
        self.elapsed.setProperty("visualRole", "muted")
        self.elapsed.hide()
        outer.addWidget(self.operation_controls)
        self._outer_layout = outer
        self.tabs.currentChanged.connect(self._download_tab_changed)
        current_group, current_layout = self._section_card("Current or last audio activity")
        self.empty_activity = QLabel(self._tr("No audio operation yet. Start a download from Download."))
        self.empty_activity.setWordWrap(True)
        current_layout.addWidget(self.empty_activity)
        self.activity = ActivityPanel(self, language=self._language)
        current_layout.addWidget(self.activity)
        self._activity_operation_layout = current_layout
        activity_layout.addWidget(current_group)
        queue_group, queue_layout = self._section_card("Queue")
        queue_row = QHBoxLayout()
        self.queue_start_button = QPushButton(self._tr("Start / resume queue"))
        self.queue_start_button.setProperty("primary", True)
        self.queue_clear_button = QPushButton(self._tr("Clear waiting jobs"))
        self.queue_retry_button = QPushButton(self._tr("Retry failed track…"))
        self.playlist_retry_button = QPushButton(self._tr("Retry failed playlist track…"))
        self.playlist_retry_button.setToolTip(self._tr("Analyze the same playlist with the original settings before retrying."))
        self.queue_status = QLabel()
        self.queue_status.setTextFormat(Qt.TextFormat.PlainText)
        queue_layout.addWidget(self.queue_status)
        self.queue_list = QListWidget()
        self.queue_list.setAccessibleName(self._tr("Confirmed download jobs"))
        self.queue_list.setMaximumHeight(120)
        queue_layout.addWidget(self.queue_list)
        for button in (self.queue_start_button, self.queue_clear_button):
            queue_row.addWidget(button)
        queue_row.addStretch(1)
        queue_layout.addLayout(queue_row)
        retry_row = QHBoxLayout()
        retry_row.addWidget(self.queue_retry_button)
        retry_row.addWidget(self.playlist_retry_button)
        retry_row.addStretch(1)
        queue_layout.addLayout(retry_row)
        activity_layout.addWidget(queue_group)
        if self._local_state is not None:
            history_group, history_content = self._section_card("History")
            history_layout = QHBoxLayout()
            history_content.addLayout(history_layout)
            for label, handler in (("View local history…", self._show_history),
                                   ("Clear local history…", self._clear_history)):
                button = QPushButton(self._tr(label))
                button.clicked.connect(handler)
                history_layout.addWidget(button)
            history_layout.addStretch(1)
            activity_layout.addWidget(history_group)
        activity_layout.addStretch(1)

        if self._local_state is not None:
            settings_note = QLabel(self._tr("Configure the next download in Download. Save those settings here to reuse them."))
            settings_note.setWordWrap(True)
            settings_note.setProperty("visualRole", "muted")
            settings_layout.addWidget(settings_note)
            for title, description, items in (
                ("Defaults", "Settings used on the next launch.",
                 (("Save current", "Save current settings as defaults", self._save_defaults),
                  ("Reset", "Reset defaults", self._reset_defaults))),
                ("Personal presets", "Reusable download settings.",
                 (("Save…", "Save personal preset…", self._save_personal_preset),
                  ("Apply…", "Apply personal preset…", self._apply_personal_preset),
                  ("Remove…", "Remove personal preset…", self._remove_personal_preset))),
                ("General", "Choose the app language.",
                 (("Language…", "Language…", self._choose_language),)),
            ):
                group, content = self._section_card(title)
                group_layout = QHBoxLayout()
                description_label = QLabel(self._tr(description))
                description_label.setWordWrap(True)
                description_label.setProperty("visualRole", "muted")
                group_layout.addWidget(description_label, 1)
                for label, full_label, handler in items:
                    button = QPushButton(self._tr(label))
                    button.setAccessibleName(self._tr(full_label))
                    button.setToolTip(self._tr(full_label))
                    button.clicked.connect(handler)
                    group_layout.addWidget(button)
                content.addLayout(group_layout)
                settings_layout.addWidget(group)
        updates_group, updates_layout = self._section_card("Updates")
        updates_row = QHBoxLayout()
        updates_row.addWidget(QLabel(self._tr("Version: {version}", version=__version__)), 1)
        update_button = QPushButton(self._update_action.text())
        update_button.clicked.connect(self._update_action.trigger)
        self._update_action.changed.connect(lambda: update_button.setEnabled(self._update_action.isEnabled()))
        updates_row.addWidget(update_button)
        updates_layout.addLayout(updates_row)
        settings_layout.addWidget(updates_group)
        settings_layout.addStretch(1)
        self.enqueue_button.clicked.connect(self._enqueue_selection)
        self.queue_start_button.clicked.connect(self._resume_queue)
        self.queue_clear_button.clicked.connect(self._clear_queue)
        self.queue_retry_button.clicked.connect(self._retry_failed)
        self.playlist_retry_button.clicked.connect(self._retry_playlist_track)
        self._elapsed_timer = QTimer(self)
        self._elapsed_timer.setInterval(1000)
        self._elapsed_timer.timeout.connect(self._update_elapsed)
        self.status = QLabel(self._tr("Ready. This is a development preview, not a release."))
        self.status.setWordWrap(True)
        self.status.setProperty("visualRole", "muted")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        outer.addWidget(self.status)
        footer = QHBoxLayout()
        footer.addWidget(self.elapsed, 1)
        footer.addStretch(1)
        footer.addWidget(self.cancel_button)
        footer.addWidget(self.open_button)
        operation_layout.addLayout(footer)
        self.link.textChanged.connect(self._link_changed)
        self.preview_button.clicked.connect(self._start_preview)
        self.link.returnPressed.connect(self._start_preview)
        self.link.setFocus()
        self.preview_button.setShortcut(QKeySequence("Ctrl+Return"))
        self.progress.setAccessibleName(self._tr("Operation progress"))
        self.queue_status.setWordWrap(True)
        self.table.selectionModel().selectionChanged.connect(self._sync_selection_checks)
        self.table.itemChanged.connect(self._selection_check_changed)
        self.table.itemSelectionChanged.connect(self._selection_changed)
        self.audio_format.currentIndexChanged.connect(self._audio_format_changed)
        self.bitrate.currentIndexChanged.connect(self._audio_settings_changed)
        self.destination.textChanged.connect(self._settings_changed)
        self.preset.currentIndexChanged.connect(self._settings_changed)
        self.filename.currentIndexChanged.connect(self._settings_changed)
        self.numbering.currentIndexChanged.connect(self._settings_changed)
        self.all_artists.toggled.connect(self._settings_changed)
        self.split_compilations.toggled.connect(self._settings_changed)
        self.browse.clicked.connect(self._browse)
        self.create_destination.clicked.connect(self._create_default_destination)
        self.download_button.clicked.connect(self._start_download)
        self.verify_button.clicked.connect(self._start_verification)
        self.playlist_plan_button.clicked.connect(self._start_playlist_plan)
        self.playlist_export_button.clicked.connect(self._start_playlist_export)
        self.playlist_select_all.clicked.connect(
            lambda: self.table.selectRow(0) if len(self._tracks) == 1 else self.table.selectAll())
        self.deselect_all.clicked.connect(self.table.clearSelection)
        self.cancel_button.clicked.connect(self._cancel)
        self.open_button.clicked.connect(self._open_result)
        if self._local_state is not None:
            self._setup_local_menu()
            try:
                defaults = self._local_state.defaults()
                if defaults is not None:
                    self._apply_layout(defaults["layout"])
                    self.destination.setText(defaults["destination"])
            except OSError:
                self.status.setText(self._tr("Could not read local preferences. Using defaults."))
        if sys.platform == "win32":
            self._install_compact_menu()
        self._refresh()

    def _section_card(self, title):
        card = QWidget()
        card.setObjectName("sectionCard")
        content = QVBoxLayout(card)
        content.setContentsMargins(12, 10, 12, 10)
        content.setSpacing(8)
        heading = QLabel(self._tr(title))
        heading.setProperty("visualRole", "section")
        content.addWidget(heading)
        return card, content

    def _install_compact_menu(self):
        # Settings and Activity already expose their commands. Keep only the
        # remaining application commands in this compact Windows menu.
        self.main_menu_button = QPushButton(self._tr("Menu"), self.tabs)
        self.main_menu = QMenu(self.main_menu_button)
        file_menu, help_menu = (action.menu() for action in self.menuBar().actions()[:2])
        for action in help_menu.actions():
            self.main_menu.addAction(action)
        self.main_menu.addSeparator()
        for action in file_menu.actions():
            self.main_menu.addAction(action)
        self.main_menu_button.setMenu(self.main_menu)
        self.tabs.setCornerWidget(self.main_menu_button, Qt.Corner.TopRightCorner)
        self.menuBar().hide()

    def _set_options_visible(self, visible):
        self.options_toggle.setText(self._tr("Hide options" if visible else "More options…"))
        if visible:
            self.options_panel.adjustSize()
            self.options_panel.show()
            self.options_panel.raise_()
            self.options_panel.activateWindow()
        else:
            self.options_panel.hide()

    def _download_tab_changed(self, index):
        if index != 0:
            self.options_toggle.setChecked(False)
        # Move the existing widgets rather than maintaining a second set of
        # progress values or cancellation controls.
        if index == 1:
            self._activity_operation_layout.insertWidget(2, self.operation_controls)
        else:
            self._outer_layout.insertWidget(self._outer_layout.indexOf(self.status), self.operation_controls)
        self._sync_elapsed_visibility()

    def _sync_elapsed_visibility(self):
        # The previous operation's elapsed time belongs to Activity, not
        # the editor. Keep actual progress visible while work is running.
        self.elapsed.setVisible(bool(self.elapsed.text()) and (
            self._mode is not None or (self._elapsed_for_audio and self.tabs.currentWidget() is self.activity_scroll)))
        busy = self._mode is not None and self.progress.maximum() == 0
        self.busy_note.setText(self._tr("Retrieving metadata…" if self._mode == "preview"
                                        else "Working…"))
        # During audio work the observed stage is already shown in Activity.
        self.busy_note.setVisible(busy and self._mode != "preview"
                                  and self.tabs.currentWidget() is not self.activity_scroll)
        self.progress.setToolTip(self._tr("Progress percentage unavailable") if busy else "")
        self.progress.setTextVisible(not busy)
        self.operation_controls.setVisible(any(not widget.isHidden() for widget in (
            self.progress, self.elapsed, self.cancel_button, self.open_button)))

    def _check_updates(self):
        if self._release_check.start():
            self._update_action.setEnabled(False)
            self.status.setText(self._tr("Checking GitHub for updates…"))

    def _release_result(self, result, release):
        self._update_action.setEnabled(True)
        if self._closing or not self.isVisible():
            return
        if result != "available":
            messages = {
                "error": "Could not check for updates. Try again later.",
                "no_release": "No public stable release is available yet.",
                "current": "You already have the latest stable version.",
            }
            self.status.setText(self._tr(messages[result]))
            return
        self.status.setText(self._tr("Update available: {version}", version=release.tag))
        notice = QMessageBox(self)
        notice.setWindowTitle(self._tr("SpotDesk update"))
        notice.setTextFormat(Qt.TextFormat.PlainText)
        notice.setText(self._tr("Update available: {version}", version=release.tag))
        notice.setInformativeText(self._tr("Open the official GitHub release to review and download it manually."))
        if release.notes:
            notice.setDetailedText(release.notes)
        visit = notice.addButton(self._tr("Open GitHub release"), QMessageBox.ButtonRole.AcceptRole)
        notice.addButton(QMessageBox.StandardButton.Close)
        notice.exec()
        if notice.clickedButton() is visit:
            if not QDesktopServices.openUrl(QUrl(release.url)):
                self.status.setText(self._tr("Could not open the official release page."))

    def _setup_local_menu(self):
        settings = self.menuBar().addMenu(self._tr("Settings"))
        settings.addAction(self._tr("Save current settings as defaults"), self._save_defaults)
        settings.addAction(self._tr("Reset defaults"), self._reset_defaults)
        settings.addAction(self._tr("Language…"), self._choose_language)
        settings.addSeparator()
        settings.addAction(self._tr("Save personal preset…"), self._save_personal_preset)
        settings.addAction(self._tr("Apply personal preset…"), self._apply_personal_preset)
        settings.addAction(self._tr("Remove personal preset…"), self._remove_personal_preset)
        activity = self.menuBar().addMenu(self._tr("Activity"))
        activity.addAction(self._tr("View local history…"), self._show_history)
        activity.addAction(self._tr("Clear local history…"), self._clear_history)

    def _choose_language(self):
        if self._has_work() or self._closing:
            self._editor_message(self._tr("Finish current work before changing language."))
            return
        try:
            options = ("system", "en", "it")
            labels = [self._tr(label) for label in ("System language", "English", "Italiano")]
            current = self._local_state.language()
            selected, accepted = QInputDialog.getItem(self, self._tr("Language"),
                self._tr("Choose the language for the next launch:"), labels, options.index(current), False)
            if accepted and not self._has_work() and not self._closing:
                self._local_state.save_language(options[labels.index(selected)])
                self.status.setText(self._tr("Language saved. Restart SpotDesk when the current work is finished."))
        except (ValueError, OSError) as error:
            self._local_error(error)

    def _current_layout(self):
        return dict(audio_format=self.audio_format.currentData(), bitrate=self.bitrate.currentData(),
                    preset=self.preset.currentData(), filename=self.filename.currentData(),
                    numbering=self.numbering.currentData(), all_artists=self.all_artists.isChecked(),
                    split_compilations=self.split_compilations.isChecked())

    def _apply_layout(self, layout):
        self._preferred_layout = dict(layout)
        self.audio_format.setCurrentIndex(self.audio_format.findData(layout["audio_format"]))
        self._set_bitrates()
        self.bitrate.setCurrentIndex(self.bitrate.findData(layout["bitrate"]))
        self.filename.setCurrentIndex(self.filename.findData(layout["filename"]))
        self.all_artists.setChecked(layout["all_artists"])
        self.split_compilations.setChecked(layout["split_compilations"])
        self.preset.setCurrentIndex(max(0, self.preset.findData(layout["preset"])))
        self.numbering.setCurrentIndex(max(0, self.numbering.findData(layout["numbering"])))
        self._settings_changed()

    def _local_error(self, error):
        detail = self._tr(str(error))
        if isinstance(error, OSError):
            detail = self._tr("Could not save local settings. Check access to your user settings.")
        elif self._language == "it" and detail == str(error):
            detail = self._tr("Unexpected local setting or invalid value.")
        QMessageBox.warning(self, self._tr("Local settings"), detail)

    def _save_defaults(self):
        if not self._editor_ready():
            return
        try:
            layout = self._current_layout()
            self._local_state.save_defaults(dict(destination=self.destination.text(), layout=layout))
            self._preferred_layout = layout
            self._editor_message(self._tr("Current settings saved as local defaults."))
        except (ValueError, OSError) as error:
            self._local_error(error)

    def _reset_defaults(self):
        if not self._editor_ready():
            return
        try:
            self._local_state.clear_defaults()
            self._apply_layout(DEFAULT_LAYOUT)
            self.destination.setText(self._default_destination)
            self._editor_message(self._tr("Local defaults reset."))
        except OSError as error:
            self._local_error(error)

    def _save_personal_preset(self):
        if not self._editor_ready():
            return
        name, accepted = QInputDialog.getText(self, self._tr("Save personal preset"), self._tr("Preset name:"))
        if not accepted or not self._editor_ready():
            return
        try:
            name = preset_name(name)
            existing = name in self._local_state.presets()
            if existing and QMessageBox.question(
                self, self._tr("Replace preset?"), self._tr("Replace the saved layout with the current settings?"),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            ) != QMessageBox.StandardButton.Yes:
                return
            if self._editor_ready():
                self._local_state.save_preset(name, self._current_layout(), replace=existing)
                self._editor_message(self._tr("Personal preset saved locally."))
        except (ValueError, OSError) as error:
            self._local_error(error)

    def _choose_personal_preset(self):
        presets = self._local_state.presets()
        if not presets:
            QMessageBox.information(self, self._tr("Personal presets"), self._tr("No personal presets saved."))
            return None, None
        name, accepted = QInputDialog.getItem(self, self._tr("Personal presets"), self._tr("Choose a layout:"),
                                              sorted(presets), 0, False)
        return (name, presets[name]) if accepted else (None, None)

    def _preset_compatible(self, layout):
        return self._source_kind in (None, "playlist") or not (
            layout["preset"].startswith("playlist") or layout["numbering"] == "playlist")

    def _apply_saved_layout(self, layout):
        if not self._editor_ready():
            return
        try:
            if not self._preset_compatible(layout):
                raise ValueError("This preset requires playlist context.")
            self._apply_layout(layout)
            self._editor_message(self._tr("Personal preset applied. Confirm the new destination preview before downloading."))
        except (ValueError, OSError) as error:
            self._local_error(error)

    def _populate_personal_presets_menu(self):
        menu = self.personal_presets_menu
        menu.clear()
        if self._local_state is None:
            return
        try:
            presets = self._local_state.presets()
        except (ValueError, OSError):
            menu.addAction(self._tr("Could not read local preferences. Using defaults.")).setEnabled(False)
            return
        if not presets:
            menu.addAction(self._tr("No personal presets saved.")).setEnabled(False)
        for name, layout in sorted(presets.items()):
            action = menu.addAction(name.replace("&", "&&"))
            action.setEnabled(self._editor_ready() and self._preset_compatible(layout))
            action.triggered.connect(lambda checked=False, value=layout: self._apply_saved_layout(value))
        menu.addSeparator()
        menu.addAction(self._tr("Save personal preset…"), self._save_personal_preset)
        menu.addAction(self._tr("Remove personal preset…"), self._remove_personal_preset).setEnabled(bool(presets))

    def _apply_personal_preset(self):
        if not self._editor_ready():
            return
        try:
            name, layout = self._choose_personal_preset()
            if name is not None:
                self._apply_saved_layout(layout)
        except (ValueError, OSError) as error:
            self._local_error(error)

    def _remove_personal_preset(self):
        try:
            name, _ = self._choose_personal_preset()
            if name is not None and QMessageBox.question(
                self, self._tr("Remove preset?"), self._tr("Remove this saved layout?"),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            ) == QMessageBox.StandardButton.Yes:
                self._local_state.remove_preset(name)
        except (ValueError, OSError) as error:
            self._local_error(error)

    def _show_history(self):
        try:
            records = self._local_state.history()
        except OSError as error:
            self._local_error(error)
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(self._tr("Local audio history"))
        dialog.resize(640, 380)
        layout = QVBoxLayout(dialog)
        note = QLabel(self._tr("Last 200 terminal audio operations. History does not verify that files still exist."))
        note.setWordWrap(True)
        layout.addWidget(note)
        items = QListWidget()
        items.setAccessibleName(self._tr("Local audio history"))
        items.setWordWrap(True)
        for entry in records:
            counts = " · ".join(f"{n} {self._tr(state).lower()}" for state, n in entry["counts"].items() if n)
            items.addItem(f'{entry["at"][:19].replace("T", " ")} UTC · {entry["title"]} — '
                          f'{self._tr(entry["outcome"])} ({entry["seconds"]} s)\n{counts}')
        if not records:
            items.addItem(self._tr("No local history."))
        layout.addWidget(items)
        close = QPushButton(self._tr("Close"))
        close.clicked.connect(dialog.accept)
        layout.addWidget(close)
        dialog.exec()

    def _clear_history(self):
        if QMessageBox.question(
            self, self._tr("Clear local history?"), self._tr("Remove saved activity history only? Audio files, playlists and presets are not changed."),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) == QMessageBox.StandardButton.Yes:
            try:
                self._local_state.clear_history()
            except OSError as error:
                self._local_error(error)

    def _finish_activity(self, outcome, **evidence):
        summary = self.activity.finish(outcome, **evidence)
        if summary is not None and self._local_state is not None:
            seconds = int(max(0, monotonic() - self._activity_started)) if self._activity_started is not None else 0
            try:
                self._local_state.record(summary, seconds)
            except (ValueError, OSError):
                # A history write must never change the audio outcome.
                self.status.setText(self.status.text() + self._tr(" Local history could not be saved."))
                self._restore_from_tray()

    def _selected(self):
        rows = self._selected_rows()
        if len(rows) == 1 and 0 <= rows[0] < len(self._tracks):
            return self._tracks[rows[0]]
        return None

    def _editor_ready(self):
        return (not self._closing and not self._preview_pending
                and (self._mode in (None, "download")
                     or self._mode == "playlist" and self._playlist_operation == "update"))

    def _editor_message(self, message):
        if self._mode not in (None, "preview") or self._preview_concurrent:
            self.editor_status.setText(message)
            self.editor_status.setVisible(bool(message))
        else:
            self.status.setText(message)

    def _refresh(self):
        idle = self._mode is None and not self._preview_pending and not self._closing
        editing = self._editor_ready()
        self.link.setEnabled(editing)
        self.import_links_button.setEnabled(editing)
        self.imported_row.setVisible(bool(self.imported_links.count()))
        self.imported_links.setVisible(bool(self.imported_links.count()))
        self.imported_links.setEnabled(editing)
        self.clear_imported_links.setVisible(bool(self.imported_links.count()))
        self.clear_imported_links.setEnabled(editing)
        self.preview_button.setEnabled(editing and bool(self.link.text().strip()))
        self.preview_cancel.setVisible(self._preview_pending and self._preview_concurrent)
        self.preview_cancel.setEnabled(self._preview_pending and not self._closing)
        self.table.setEnabled(editing)
        self.preview_stack.setCurrentWidget(self.table if self._tracks else self.empty_preview)
        if self._preview_pending:
            heading, message = self._tr("Loading tracks…"), self._tr("Retrieving Spotify metadata. No audio is being downloaded.")
        elif self._preview_error:
            heading, message = self._tr("No tracks loaded"), self._preview_error
        else:
            heading, message = self._tr("Your tracks will appear here"), self._tr("Paste a public Spotify link above, then press Enter or Load link.")
        self.empty_heading.setText(heading)
        self.empty_message.setText(message)
        self.empty_activity.setVisible(self.activity.isHidden())
        self.destination.setEnabled(editing)
        self.browse.setEnabled(editing)
        needs_creation = self._default_needs_creation()
        self.create_destination.setVisible(needs_creation)
        self.create_destination.setEnabled(editing and needs_creation)
        playlist = self._source_kind == "playlist"
        group = self._source_kind in ("album", "artist")
        selected = self._selected_rows()
        self.selection_bar.setVisible(bool(self._tracks))
        self.selection_summary.setText(self._tr(
            "{selected} of {total} tracks selected", selected=len(selected), total=len(self._tracks)))
        self.preset.setToolTip(self.preset.currentText())
        # Multiple ordinary tracks have a one-line summary; full paths remain
        # available per row. Keep two lines for single-track and playlist details.
        self._set_path_preview_height(1 if not selected or group and len(selected) > 1 else 2)
        has_tracks = bool(self._tracks) if playlist else bool(selected)
        self.options_toggle.setEnabled(editing)
        self.personal_presets_button.setEnabled(editing)
        if not editing:
            self.options_toggle.setChecked(False)
        self.audio_format.setEnabled(editing)
        self.bitrate.setEnabled(editing and bool(BITRATES[self.audio_format.currentData()]))
        self.preset.setEnabled(editing and has_tracks)
        self.advanced_toggle.setEnabled(editing and has_tracks)
        self.advanced_options.setEnabled(editing and has_tracks)
        self.playlist_actions.setVisible(playlist)
        self.playlist_note.setVisible(playlist)
        self.playlist_plan_button.setVisible(playlist)
        self.playlist_export_button.setVisible(playlist)
        self.playlist_select_all.setVisible(bool(self._tracks))
        self.playlist_plan_button.setEnabled(idle and playlist and has_tracks and not self._queue_blocked
                                             and not needs_creation)
        self.playlist_select_all.setEnabled(editing and bool(self._tracks) and len(selected) < len(self._tracks))
        self.deselect_all.setVisible(bool(self._tracks))
        self.deselect_all.setEnabled(editing and bool(selected))
        self.download_button.setText(
            self._tr("Update {count} tracks", count=len(selected)) if playlist and len(selected) > 1 else
            self._tr("Update track") if playlist and len(selected) == 1 else
            self._tr("Update selected tracks") if playlist else
            self._tr("Download {count} tracks", count=len(selected)) if len(selected) > 1 else
            self._tr("Download track") if len(selected) == 1 else self._tr("Download"))
        if playlist:
            selected = self._selected_rows()
            planned = (self._playlist_payload is not None and self._playlist_scope is not None
                       and len(self._playlist_entries) == len(self._tracks)
                       and all(entry is not None for entry in self._playlist_entries))
            ready = bool(planned and selected and all(
                self._playlist_entries[index]["state"] != "conflict" for index in selected))
            can_verify = False
            self.playlist_export_button.setEnabled(idle and not self._queue_blocked and bool(planned and self._tracks
                and self._unavailable_returned == 0
                and all(entry["state"] == "existing" for entry in self._playlist_entries)))
            if editing and not planned:
                self._set_path_preview(self._tr("Create the default destination folder or choose an existing one."
                    if needs_creation else "Playlist analysis pending…" if self._playlist_analysis_pending
                    else "Refresh analysis to check verified files, missing tracks and conflicts."))
        else:
            planned = self._selection_plan() if editing else None
            ready = planned is not None and all(not plan.conflict for plan in planned[2])
            can_verify = (planned is not None and len(planned[2]) == 1
                          and planned[2][0].conflict == "existing_path")
            self.playlist_export_button.setEnabled(False)
            if editing:
                # The column is useful for actual conflicts, not a wall of
                # identical "Ready" entries. Keep the underlying plan intact.
                self.table.setColumnHidden(4, not (group and planned is not None
                                                   and any(plan.conflict for plan in planned[2])))
        if playlist:
            self.table.setColumnHidden(4, False)
        self.verify_button.setVisible(can_verify)
        self.verify_button.setEnabled(idle and can_verify and not self._queue_blocked)
        can_confirm = editing and ready and not self._queue_blocked
        self.download_button.setEnabled(idle and can_confirm and not self._queue.pending)
        # A playlist requires a confirmed protected analysis before mutation.
        self.enqueue_button.setEnabled(can_confirm and (idle or not playlist))
        self.queue_start_button.setEnabled(idle and bool(self._queue.pending)
                                           and not self._queue_blocked)
        self.queue_clear_button.setEnabled(bool(self._queue.pending) and not self._closing)
        self.queue_retry_button.setVisible(self._retry_job is not None)
        self.queue_retry_button.setEnabled(idle and self._retry_job is not None and not self._queue_blocked)
        self.playlist_retry_button.setVisible(self._playlist_retry is not None)
        self.playlist_retry_button.setEnabled(idle and not self._queue_blocked
                                             and self._playlist_retry_index() is not None)
        self._refresh_queue()
        self.cancel_button.setEnabled((self._mode is not None or self._preview_pending) and not self._closing)
        self.cancel_button.setVisible(self._mode is not None or self._preview_pending)
        self.open_button.setEnabled(idle and self._result is not None)
        self.open_button.setVisible(self._result is not None)
        self.progress.setVisible(self._mode is not None)
        if self._mode is not None and self._activity_started is None:
            self._activity_started = monotonic()
            self._elapsed_for_audio = (self._mode in ("download", "verify")
                                       or self._mode == "playlist" and self._playlist_operation == "update")
            if self._mode == "playlist" and self._playlist_operation == "update":
                self.progress.setRange(0, self._playlist_total)
                self.progress.setFormat(self._tr("%v / %m unique tracks processed"))
                self.progress.setValue(0)
            else:
                self.progress.setRange(0, 0)
            self.elapsed.show()
            self._update_elapsed()
            self._elapsed_timer.start()
        elif self._mode is None and self._activity_started is not None:
            self._update_elapsed()
            self._elapsed_timer.stop()
            self._activity_started = None
        self._sync_elapsed_visibility()

    def _refresh_queue(self):
        active = self._queue.active
        pending = self._queue.pending
        state = (self._tr(" · process termination uncertain; restart and inspect before continuing")
                 if self._queue_blocked else self._tr(" · paused") if pending and self._queue.paused else "")
        self.queue_status.setText(self._tr("Queue: {active} active, {waiting} waiting{state}",
                                          active=int(active is not None), waiting=len(pending), state=state))
        labels = []
        for job in ((active,) if active else ()) + pending:
            payload = job.payload()
            name = (payload["playlist_name"] if job.kind == "playlist"
                    else payload["track"].get("title") or payload["track"]["url"])
            audio_format = payload["layout"]["audio_format"]
            labels.append(self._tr("{state} · {name} · {format}", state=self._tr("Active" if job is active else "Waiting"),
                                   name=name, format=audio_format.upper()))
        if labels != [self.queue_list.item(i).text() for i in range(self.queue_list.count())]:
            self.queue_list.clear()
            self.queue_list.addItems(labels)
        self.queue_list.setVisible(bool(labels))
        if labels:
            row_height = max(22, self.queue_list.sizeHintForRow(0))
            self.queue_list.setFixedHeight(min(120, row_height * len(labels) + 2 * self.queue_list.frameWidth() + 4))

    def _enqueue_selection(self):
        if not self.enqueue_button.isEnabled():
            return
        kind = "playlist" if self._source_kind == "playlist" else "download"
        if kind == "playlist":
            payload = self._playlist_update_payload()
            payloads = [payload] if payload is not None else []
        else:
            payloads = self._download_payloads()
        if not payloads:
            return
        return self._stage_jobs(kind, payloads)

    def _stage_jobs(self, kind, payloads):
        try:
            self._queue.enqueue_many(kind, payloads)
        except (TypeError, ValueError):
            self._editor_message(self._tr("Could not save the confirmed job."))
            return
        if self._queue.active is None:
            self._queue.pause()
        count = len(payloads)
        self._editor_message(self._tr("Added {count} confirmed job(s). Start or resume the queue when ready."
                             if self._queue.paused else "Added {count} confirmed job(s) to the running queue.", count=count))
        self._refresh()
        return True

    def _resume_queue(self):
        if self._mode is not None or self._preview_pending or self._closing or self._queue_blocked:
            return
        # Continuing other jobs is an explicit choice, not a retry.
        self._retry_job = None
        self._playlist_retry = None
        self._queue.resume()
        self._dispatch_next(show_activity=True)
        self._refresh()

    def _retry_failed(self):
        if not self.queue_retry_button.isEnabled() or self._retry_job is None:
            return
        payload = self._retry_job.payload()
        if QMessageBox.question(
            self, self._tr("Confirm retry"),
            self._tr("Retry only this failed track?") + f"\n{Path(payload['root']) / payload['relative']}\n"
            f"{payload['layout']['audio_format'].upper()} / {payload['bitrate']}\n"
            + self._tr("I confirm I have permission to download the matching audio source."),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) != QMessageBox.StandardButton.Yes:
            return
        self._queue.enqueue("download", payload, first=True)
        self._retry_job = None
        self._queue.resume()
        self._dispatch_next(pause_after_claim=True, show_activity=True)
        self._refresh()

    def _playlist_retry_index(self):
        return retry_index(self._playlist_retry, self._playlist_payload,
                           self._playlist_scope, self._playlist_entries)

    def _retry_playlist_track(self):
        if not self.playlist_retry_button.isEnabled():
            return
        failure = self._playlist_retry
        index = self._playlist_retry_index()
        if index is None:
            return
        path = Path(failure["context"]["root"]) / failure["relative"]
        if QMessageBox.question(
            self, self._tr("Confirm playlist retry"),
            self._tr("Retry only the failed track?") + f"\n{path}\n"
            f"{failure['context']['layout']['audio_format'].upper()} / {failure['context']['bitrate']}\n"
            + self._tr("Previously completed and not-attempted tracks will not be downloaded.") + "\n"
            + self._tr("I confirm I have permission to download the matching audio source."),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) != QMessageBox.StandardButton.Yes:
            return
        if (self._mode is not None or self._preview_pending or self._closing or self._queue_blocked
                or self._playlist_retry is not failure or self._playlist_retry_index() != index):
            return
        payload = dict(self._playlist_payload, operation="update", selected=[index],
                       entries=self._playlist_entries, authorized=True, **self._playlist_scope)
        # Never resume unrelated jobs on a selective retry.
        self._queue.pause()
        self._run_playlist(payload)

    def _clear_queue(self):
        self._queue.discard_pending()
        self._arm_playlist_analysis()
        self._refresh()

    def _dispatch_next(self, *, pause_after_claim=False, show_activity=False):
        if self._mode is not None or self._preview_pending or self._closing or self._queue_blocked:
            return
        job = self._queue.start_next()
        if job is None:
            return
        # A retry confirms this track only, not automatic resumption of the queue.
        if pause_after_claim:
            self._queue.pause()
        payload = job.payload()
        try:
            if payload["authorized"] is not True:
                raise ValueError("Missing confirmation")
            destination = Destination(Path(payload["root"]), tuple(payload["identity"]))
            destination.check()
            if (managed_ffmpeg() or shutil.which("ffmpeg")) != payload["ffmpeg"]:
                raise ValueError("FFmpeg changed")
            if job.kind == "download":
                plan = plan_paths(destination.root, [payload["track"]],
                                  payload["source_kind"], **payload["layout"])[0]
                if plan.conflict or plan.relative != Path(payload["relative"]):
                    raise ValueError("Confirmed path changed")
        except (ValueError, OSError, RuntimeError, TypeError, KeyError):
            self._queue.finish(job, "stale")
            self.status.setText(self._tr("Queued destination or plan changed. Preview and confirm again."))
            self._restore_from_tray()
            self._arm_playlist_analysis()
            self._refresh()
            return
        if job.kind == "playlist":
            # The protected worker rechecks scope, entries, selection and consent
            # before any mutation, including after another job changes the scope.
            self._run_playlist(payload, show_activity=show_activity)
        else:
            self._run_single(payload, destination, show_activity=show_activity)

    def _finish_queued(self, outcome, result):
        job = self._queue.active
        if result.get("code") == "termination_failed":
            self._queue_blocked = True
            self._queue.pause()
            self._retry_job = None
            self._playlist_retry = None
        if job is not None:
            self._queue.finish(job, outcome)
            if (job.kind == "download" and outcome == "failed"
                    and result.get("event") == "error" and result.get("code") == "download_failed"):
                self._retry_job = job
        if outcome != "completed" or self._queue_blocked:
            self._restore_from_tray()

    def _update_elapsed(self):
        if self._activity_started is not None:
            now = monotonic()
            seconds = int(max(0, now - self._activity_started))
            hours, remainder = divmod(seconds, 3600)
            minutes, seconds = divmod(remainder, 60)
            label = self._tr("Elapsed: {time}", time=f"{hours:d}:{minutes:02d}:{seconds:02d}")
            estimate = self._playlist_eta.remaining(now) if self._playlist_eta is not None else None
            if estimate is not None:
                # Avoid second-by-second precision for an uncertain forecast.
                minutes = max(1, (estimate + 59) // 60)
                label += self._tr(" · Estimated remaining: about {minutes} min", minutes=minutes)
            self.elapsed.setText(label)

    def _set_bitrates(self):
        self.bitrate.blockSignals(True)
        self.bitrate.clear()
        rates = BITRATES[self.audio_format.currentData()]
        if rates:
            self.bitrate.addItem(self._tr("Automatic"), "auto")
            for rate in rates:
                self.bitrate.addItem(rate[:-1] + " kbps", rate)
        else:
            self.bitrate.addItem(self._tr("Not applicable"), "disable")
        self.bitrate.blockSignals(False)

    def _audio_format_changed(self):
        self._set_bitrates()
        self._audio_settings_changed()

    def _audio_settings_changed(self):
        self._settings_changed()

    def _audio_options(self):
        return audio_options(self.audio_format.currentData(), self.bitrate.currentData())

    def _set_presets(self, source_kind):
        self._source_kind = source_kind
        playlist = source_kind == "playlist"
        multiple = source_kind in ("playlist", "album", "artist")
        self.table.setColumnHidden(4, not multiple)
        self._update_path_column()
        self.preset.blockSignals(True)
        self.preset.clear()
        for value in available_presets(source_kind) if source_kind else ("auto",):
            self.preset.addItem(self._tr(PRESETS[value]), value)
        self.preset.setCurrentIndex(max(0, self.preset.findData(self._preferred_layout["preset"])))
        self.preset.blockSignals(False)
        self._set_numbering(source_kind)
        self.numbering.blockSignals(True)
        self.numbering.setCurrentIndex(max(0, self.numbering.findData(self._preferred_layout["numbering"])))
        self.numbering.blockSignals(False)

    def _update_path_column(self):
        multiple = self._source_kind in ("playlist", "album", "artist")
        self.show_paths.setVisible(multiple)
        self.table.setColumnHidden(5, not (multiple and self.show_paths.isChecked()))

    def _sync_selection_checks(self, selected, deselected):
        # Only the existing selection model decides which tracks can be downloaded.
        with QSignalBlocker(self.table):
            for selection, state in ((deselected, Qt.CheckState.Unchecked),
                                     (selected, Qt.CheckState.Checked)):
                for span in selection:
                    for row in range(span.top(), span.bottom() + 1):
                        item = self.table.item(row, SELECTION_COLUMN)
                        if item is not None:
                            item.setCheckState(state)

    def _selection_check_changed(self, item):
        # Accessibility tools may change the item's check role directly.
        if item.column() != SELECTION_COLUMN:
            return
        model = self.table.selectionModel()
        selected = model.isRowSelected(item.row())
        checked = item.checkState() == Qt.CheckState.Checked
        if selected == checked:
            return
        if not self.table.isEnabled():
            with QSignalBlocker(self.table):
                item.setCheckState(Qt.CheckState.Checked if selected else Qt.CheckState.Unchecked)
            return
        flags = QItemSelectionModel.SelectionFlag
        operation = flags.Deselect if not checked else flags.Select
        model.select(self.table.model().index(item.row(), SELECTION_COLUMN), operation | flags.Rows)

    def _set_numbering(self, source_kind):
        selected = self.numbering.currentData()
        self.numbering.blockSignals(True)
        self.numbering.clear()
        self.numbering.addItem(self._tr("Automatic"), "auto")
        self.numbering.addItem(self._tr("Album track"), "album")
        if source_kind == "playlist":
            self.numbering.addItem(self._tr("Playlist position"), "playlist")
        self.numbering.addItem(self._tr("No number"), "none")
        self.numbering.setCurrentIndex(max(0, self.numbering.findData(selected)))
        self.numbering.blockSignals(False)

    def _selection_plan(self):
        rows = self._selected_rows()
        group = self._source_kind in ("album", "artist")
        if group:
            for row in range(self.table.rowCount()):
                self.table.takeItem(row, 4)
                self.table.takeItem(row, 5)
        if not rows or not self._source_kind or any(not 0 <= row < len(self._tracks) for row in rows):
            self._set_path_preview(self._tr("Select a track to preview its destination."))
            return
        tracks = [self._tracks[row] for row in rows]
        if not self.destination.text().strip():
            self._set_path_preview(self._tr("Choose an existing destination directory."))
            return
        try:
            if self._default_needs_creation():
                self._set_path_preview(self._tr("Create the default destination folder or choose an existing one."))
                return
            root = self._destination_root()
            plans = plan_paths(
                root, tracks, self._source_kind, self.preset.currentData(),
                filename=self.filename.currentData(), numbering=self.numbering.currentData(),
                all_artists=self.all_artists.isChecked(),
                split_compilations=self.split_compilations.isChecked(),
                audio_format=self.audio_format.currentData(),
            )
            if group:
                for row, plan in zip(rows, plans):
                    status = QTableWidgetItem(self._tr("Conflict" if plan.conflict else "Ready"))
                    if plan.conflict:
                        status.setData(Qt.ItemDataRole.UserRole, "conflict")
                        status.setToolTip(self._tr(CONFLICTS.get(plan.conflict, "Destination unavailable.")))
                    self.table.setItem(row, 4, status)
                    item = QTableWidgetItem(str(plan.relative))
                    item.setToolTip("<qt>" + escape(str(plan.relative)) + "</qt>")
                    self.table.setItem(row, 5, item)
            if len(plans) == 1:
                plan = plans[0]
                text = self._tr("Planned destination: {path}", path=root / plan.relative)
                if plan.conflict:
                    text = (self._tr("Conflict: ") + self._tr(CONFLICTS.get(plan.conflict, "Destination unavailable."))
                            + "\n" + text)
            else:
                conflicts = sum(bool(plan.conflict) for plan in plans)
                text = self._tr("{count} selected · {conflicts} conflicts. File paths in More options.",
                                count=len(plans), conflicts=conflicts)
            self._set_path_preview(text)
            return root, tracks, plans
        except ValueError as exc:
            detail = self._tr(str(exc))
            if self._language == "it" and detail == str(exc):
                self._set_path_preview(self._tr("Cannot plan destination. Check the folder and naming settings."))
            else:
                self._set_path_preview(self._tr("Cannot plan destination: {error}", error=detail))
        except (OSError, RuntimeError):
            self._set_path_preview(self._tr("Cannot inspect destination directory."))

    def _set_path_preview_height(self, lines):
        self.path_preview.setFixedHeight(
            lines * self.path_preview.fontMetrics().lineSpacing()
            + 2 * self.path_preview.frameWidth() + 10)

    def _set_path_preview(self, text):
        if self.path_preview.toPlainText() != text:
            self.path_preview.setPlainText(text)

    def _update_path_preview(self):
        planned = self._selection_plan()
        if planned is not None and len(planned[2]) == 1:
            return planned[0], planned[2][0]

    def _selected_rows(self):
        return sorted(index.row() for index in self.table.selectionModel().selectedRows())

    def _clear_playlist_plan(self):
        self._playlist_payload = None
        self._playlist_entries = []
        self._playlist_scope = None
        for row in range(self.table.rowCount()):
            for column in (4, 5):
                self.table.takeItem(row, column)

    def _request_playlist_analysis(self):
        """Coalesce editor changes without competing with confirmed work."""
        self._playlist_analysis_pending = bool(self._source_kind == "playlist" and self._tracks)
        self._playlist_analysis_timer.stop()
        self._arm_playlist_analysis()

    def _can_analyze_playlist(self):
        return (self._playlist_analysis_pending and self._mode is None and not self._preview_pending
                and not self._closing and not self._background and not self._queue_blocked
                and not (self._queue.pending and not self._queue.paused)
                and not self._default_needs_creation())

    def _arm_playlist_analysis(self):
        if self._can_analyze_playlist():
            self._playlist_analysis_timer.start()

    def _run_pending_playlist_analysis(self):
        if self._can_analyze_playlist():
            self._start_playlist_plan()

    def _settings_changed(self):
        if self._source_kind == "playlist" and self._editor_ready():
            self._clear_playlist_plan()
            self._request_playlist_analysis()
        self._refresh()

    def _selection_changed(self):
        self._refresh()

    def _link_changed(self):
        self._playlist_analysis_pending = False
        self._playlist_analysis_timer.stop()
        self.imported_links.setCurrentIndex(self.imported_links.findData(self.link.text()))
        self.editor_status.clear()
        self.editor_status.hide()
        self._preview_error = ""
        self._artwork.reset()
        self._tracks = []
        self._clear_playlist_plan()
        self._unavailable_returned = 0
        self._set_presets(None)
        self.table.setRowCount(0)
        self._refresh()

    def _tr_import_error(self, message):
        prefix = "Invalid Spotify link on line "
        if message.startswith(prefix) and message.endswith("."):
            line = message[len(prefix):-1]
            if line.isdecimal():
                return self._tr("Invalid Spotify link on line {line}.", line=line)
        return self._tr(message)

    def _import_links(self):
        if not self._editor_ready():
            return
        previous = "\n".join(self.imported_links.itemData(i) for i in range(self.imported_links.count()))
        text, accepted = QInputDialog.getMultiLineText(
            self, self._tr("Import Spotify links"), self._tr("Paste one public Spotify link per line. Choose each imported link to preview and confirm separately."), previous)
        if not accepted or not self._editor_ready():
            return
        try:
            urls = normalize_spotify_links(text)
        except ValueError as exc:
            self._editor_message(self._tr_import_error(str(exc)))
            return
        self.imported_links.clear()
        for index, url in enumerate(urls, 1):
            self.imported_links.addItem(f"{index}. {url}", url)
        self.imported_links.setCurrentIndex(0)
        self.link.setText(urls[0])
        self._editor_message(self._tr("{count} unique links imported. Choose a link and click Preview.", count=len(urls)))
        self._refresh()

    def _choose_imported_link(self, index):
        if self._editor_ready() and 0 <= index < self.imported_links.count():
            self.link.setText(self.imported_links.itemData(index))

    def _clear_imported_links(self):
        if self._editor_ready():
            self.imported_links.clear()
            self._refresh()

    def _default_selected(self):
        return self._default_parent is not None and self.destination.text() == self._default_destination

    def _default_needs_creation(self):
        if not self._default_selected():
            return False
        try:
            self._default_parent.check()
            Path(self._default_destination).lstat()
        except FileNotFoundError:
            # A missing parent must not be recreated by this action.
            try:
                self._default_parent.check()
            except (ValueError, OSError, RuntimeError):
                return False
            return True
        except (ValueError, OSError, RuntimeError):
            return False
        return False

    def _destination_root(self):
        path = Path(self.destination.text()).expanduser()
        if self._default_selected():
            self._default_parent.check()
            info = path.lstat()
            # Do not silently follow a link at the suggested child directory.
            Destination(path, (info.st_dev, info.st_ino)).check()
        return path.resolve(strict=True)

    def _create_default_destination(self):
        if not self._editor_ready() or not self._default_needs_creation():
            return
        try:
            create_child_directory(self._default_parent, "SpotDesk")
        except (ValueError, OSError, RuntimeError):
            self._editor_message(self._tr("Could not create the default folder. Choose an existing destination."))
        else:
            self._editor_message(self._tr("Default destination folder created."))
        self._settings_changed()

    def _browse(self):
        start = str(self._default_parent.root) if self._default_needs_creation() else self.destination.text()
        folder = QFileDialog.getExistingDirectory(self, self._tr("Choose destination"), start)
        if folder:
            self.destination.setText(folder)

    def _start_preview(self):
        if not self._editor_ready():
            return
        self._link_changed()
        try:
            url = normalize_spotify_link(self.link.text())
        except ValueError:
            self._preview_error = self._tr(ERRORS["invalid_link"])
            self._editor_message(self._preview_error)
            self._refresh()
            return
        self._set_presets(url.split("/")[3])
        self._preview_concurrent = self._mode is not None
        self._preview_pending = True
        if not self._preview_concurrent:
            self._mode = "preview"
        self._editor_message(self._tr("Retrieving metadata…"))
        self._refresh()
        self._preview.start(url)

    def _preview_finished(self, result):
        if not self._preview_pending:
            return
        if result.get("event") == "preview" and not self._closing:
            # Artwork is display-only, never part of a confirmed download payload.
            self._tracks = [{key: value for key, value in track.items() if key != "cover_url"}
                            for track in result["tracks"]]
            self._preview_error = "" if self._tracks else self._tr(ERRORS["no_tracks"])
            self.table.setRowCount(len(self._tracks))
            for row, track in enumerate(self._tracks):
                artists = track.get("artists") or []
                duration = track.get("duration")
                values = [
                    track.get("title") or "", ", ".join(artists),
                    track.get("album") or "",
                    f"{duration // 60}:{duration % 60:02d}" if isinstance(duration, int) else "",
                ]
                for column, value in enumerate(values):
                    item = QTableWidgetItem(str(value))
                    item.setToolTip("<qt>" + escape(str(value)) + "</qt>")
                    if column == 0:
                        item.setData(COVER_ROLE, result["tracks"][row].get("cover_url"))
                        item.setData(Qt.ItemDataRole.AccessibleTextRole, str(value) + " — " + ", ".join(artists))
                        item.setToolTip("<qt>" + escape(str(value)) + "<br>" + escape(", ".join(artists)) + "</qt>")
                    self.table.setItem(row, column, item)
                check = QTableWidgetItem()
                check.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsUserCheckable)
                check.setCheckState(Qt.CheckState.Unchecked)
                check.setToolTip(self._tr("Selected for download"))
                self.table.setItem(row, SELECTION_COLUMN, check)
            if self._tracks:
                if self._source_kind in ("playlist", "album"):
                    self.table.selectAll()
                else:
                    self.table.selectRow(0)
            missing = result.get("unavailable_returned", 0)
            self._unavailable_returned = missing
            self._editor_message(
                self._tr("{missing} returned entries unavailable. The source may omit others.", missing=missing)
                if missing else self._tr("Tracks loaded. The source may omit unavailable tracks.")
            )
        else:
            code = result.get("code", "unknown")
            self._preview_error = (self._tr("Preview cancelled.") if self._closing or result.get("event") == "cancelled"
                                   else self._tr(ERRORS[code]) if code in ERRORS else self._tr("Preview failed ({code}).", code=code))
            self._editor_message(self._preview_error)
        self._preview_pending = False
        self._preview_concurrent = False
        self._artwork.schedule()
        if result.get("event") == "preview" and self._tracks and self._source_kind == "playlist":
            self._request_playlist_analysis()
        # A preview needs a visible editor for review, not unattended exit.
        self._restore_from_tray()
        if self._mode in (None, "preview"):
            self._idle()
        else:
            self._refresh()

    def _start_download(self):
        # The enabled action confirms the current selection and path preview.
        if (not self.download_button.isEnabled() or self._mode is not None or self._preview_pending or self._closing
                or self._queue.pending or self._queue_blocked):
            return
        if self._source_kind == "playlist":
            self._start_playlist_update()
            return
        payloads = self._download_payloads()
        if not payloads:
            return
        if len(payloads) > 1:
            if self._stage_jobs("download", payloads):
                self._resume_queue()
        else:
            payload = payloads[0]
            destination = Destination(Path(payload["root"]), tuple(payload["identity"]))
            self._run_single(payload, destination)

    def _download_payloads(self):
        if not self._editor_ready() or self._queue_blocked:
            return
        if sys.platform not in ("win32", "darwin"):
            self._editor_message(self._tr("Organized publication is available only on the Windows and macOS development targets."))
            return
        planned = self._selection_plan()
        if planned is None or any(plan.conflict for plan in planned[2]):
            self._editor_message(self._tr("Resolve the destination conflicts before downloading."))
            self._refresh()
            return
        root, tracks, plans = planned
        try:
            destination = Destination.capture(root)
        except (ValueError, OSError, RuntimeError):
            self._editor_message(self._tr("Could not confirm the destination directory."))
            self._refresh()
            return
        ffmpeg = (managed_ffmpeg() or shutil.which("ffmpeg"))
        if not ffmpeg:
            self._editor_message(self._tr(ERRORS["ffmpeg_missing"]))
            return
        audio_format, bitrate = self._audio_options()
        return [dict(authorized=True, root=str(destination.root), identity=list(destination.identity),
                     relative=str(plan.relative), track=track, source_kind=self._source_kind,
                     ffmpeg=ffmpeg, bitrate=bitrate,
                     layout=dict(preset=self.preset.currentData(), playlist_name=track.get("list_name"),
                                 filename=self.filename.currentData(), numbering=self.numbering.currentData(),
                                 all_artists=self.all_artists.isChecked(),
                                 split_compilations=self.split_compilations.isChecked(),
                                 audio_format=audio_format))
                for track, plan in zip(tracks, plans)]

    def _run_single(self, payload, destination, *, show_activity=True):
        self._mode = "download"
        self._clear_playlist_plan()
        self._request_playlist_analysis()
        self._active_plan = (destination, Path(payload["relative"]))
        self._job = None
        self._job_identity = None
        self._cancel_requested = False
        self._result = None
        self._download = DownloadProcess(self)
        self._download.event.connect(self._download_event)
        self._download.finished.connect(self._download_finished)
        self.activity.start_single(payload["track"])
        if show_activity:
            self.tabs.setCurrentWidget(self.activity_scroll)
        self.status.setText(self._tr("Starting protected audio operation…"))
        self._refresh()
        self._download.start(payload["track"]["url"], destination, payload["ffmpeg"],
                             authorized=payload["authorized"],
                             audio_format=payload["layout"]["audio_format"], bitrate=payload["bitrate"])

    def _start_verification(self):
        if self._source_kind == "playlist" or self._queue_blocked:
            return
        track = self._selected()
        if self._mode is not None or self._preview_pending or self._closing or not track:
            return
        if sys.platform not in ("win32", "darwin"):
            self.status.setText(self._tr("Local verification is available on the Windows and macOS development targets."))
            return
        planned = self._update_path_preview()
        if planned is None or planned[1].conflict != "existing_path":
            self.status.setText(self._tr("There is no existing file to verify at this destination."))
            self._refresh()
            return
        if type(track.get("duration")) is not int or track["duration"] <= 0:
            self.status.setText(self._tr("Cannot verify the existing file without track duration metadata."))
            return
        ffmpeg = (managed_ffmpeg() or shutil.which("ffmpeg"))
        if not ffmpeg:
            self.status.setText(self._tr(ERRORS["ffmpeg_missing"]))
            return
        root, plan = planned
        try:
            destination = Destination.capture(root)
        except (ValueError, OSError, RuntimeError):
            self.status.setText(self._tr(ERRORS["verification_failed"]))
            return
        self._mode = "verify"
        self._active_plan = (destination, plan.relative)
        self._cancel_requested = False
        self._result = None
        self._download = DownloadProcess(self)
        self._download.finished.connect(self._verification_finished)
        self.activity.start_single(track, verification=True)
        self.status.setText(self._tr("Verifying existing audio…"))
        self._refresh()
        self._download.start_verification(destination, plan.relative, track, ffmpeg,
                                          audio_format=plan.relative.suffix[1:])

    def _verification_finished(self, result):
        reference = None
        outcome = "cancelled" if self._cancel_requested or result.get("event") == "cancelled" else "failed"
        if result.get("event") == "verified" and (self._cancel_requested or self._closing):
            self.status.setText(self._tr("Operation cancelled."))
        elif result.get("event") == "verified":
            try:
                destination, expected = self._active_plan
                actual = Path(result["path"])
                if (actual.anchor or tuple(unicodedata.normalize("NFC", part) for part in actual.parts)
                        != tuple(expected.parts)):
                    raise ValueError("Unexpected verified path")
                destination.check()
                if not unchanged_existing_audio(destination.root, actual, result["snapshot"],
                                                audio_format=expected.suffix[1:]):
                    raise ValueError("Verified path changed")
                destination.check()
                path = destination.root / actual
                self._result = path.parent
                reference = confirmed_result(destination, expected, actual, result["snapshot"])
                self.status.setText(self._tr("Skipped: existing audio verified at {path}. No download performed.", path=path))
                outcome = "skipped"
            except (ValueError, OSError, RuntimeError, TypeError, KeyError):
                self.status.setText(self._tr(ERRORS["verification_failed"]))
        else:
            self._show_terminal(result)
        self._download.deleteLater()
        self._download = None
        self._active_plan = None
        self._finish_activity(outcome, result=reference)
        self._finish_queued("failed", result)
        self._idle()

    def _download_event(self, item):
        if item.get("event") == "started":
            self._job = item.get("job")
            self._job_identity = item.get("job_identity")
        elif item.get("event") == "stage":
            label = STAGES.get(item.get("stage"), "Processing audio")
            self.status.setText(self._tr(label))
            self.activity.stage(label)

    def _download_finished(self, result):
        reference = None
        outcome = "cancelled" if self._cancel_requested or result.get("event") == "cancelled" else "failed"
        if result.get("event") == "completed" and (self._cancel_requested or self._closing):
            self.status.setText(self._tr("Operation cancelled. No organized result was published."))
        elif result.get("event") == "completed":
            try:
                if (self._active_plan is None or not isinstance(self._job, str)
                        or result.get("job") != self._job or not isinstance(result.get("path"), str)
                        or not _valid_stat_tuple(self._job_identity, 2)
                        or result.get("job_identity") != self._job_identity
                        or not _valid_stat_tuple(result.get("snapshot"), 6)):
                    raise ValueError("Unexpected result")
                destination, relative = self._active_plan
                job = Destination(Path(self._job), tuple(self._job_identity))
                path, retained = publish_verified(destination, relative, job, result["path"],
                                                  snapshot=result["snapshot"],
                                                  audio_format=relative.suffix[1:])
                self._result = path.parent
                reference = confirmed_result(destination, relative, path.relative_to(destination.root),
                                             result["snapshot"], published=True)
                message = self._tr("Completed: {path}", path=path)
                if retained:
                    message += self._tr(" (temporary result retained)")
                elif (sys.platform == "win32" and reference is not None
                      and not cleanup_empty_workspace(destination, job, result.get("workspace_dirs"))):
                    message += self._tr(" Last isolated workspace: {job}", job=self._job)
                self.status.setText(message)
                outcome = "completed"
            except FileExistsError:
                self.status.setText(self._tr("Destination conflict. Check the isolated job: {job}", job=self._job))
            except (ValueError, OSError, RuntimeError):
                self.status.setText(self._tr("Could not confirm organized result. Check destination and isolated job: {job}", job=self._job))
        else:
            self._show_terminal(result)
        if self._job and (result.get("event") != "completed" or self._cancel_requested):
            self.status.setText(self.status.text() + self._tr(" Last isolated workspace: {job}", job=self._job))
        self._download.deleteLater()
        self._download = None
        self._active_plan = None
        self._job = None
        self._job_identity = None
        self._finish_activity(outcome, result=reference)
        self._finish_queued(outcome, result)
        self._idle()

    def _start_playlist_plan(self):
        if (self._mode is not None or self._preview_pending or self._closing or self._queue_blocked
                or not self._tracks or self._source_kind != "playlist"):
            return
        self._playlist_analysis_pending = False
        self._playlist_analysis_timer.stop()
        self._refresh()
        if sys.platform not in ("win32", "darwin"):
            self.status.setText(self._tr("Playlist operations require a supported development target."))
            return
        ffmpeg = (managed_ffmpeg() or shutil.which("ffmpeg"))
        if not ffmpeg:
            self.status.setText(self._tr(ERRORS["ffmpeg_missing"]))
            return
        try:
            if not self.destination.text().strip():
                raise ValueError("Empty destination")
            destination = Destination.capture(self._destination_root())
            url = normalize_spotify_link(self.link.text())
            name = self._tracks[0].get("list_name")
            if not isinstance(name, str) or not name.strip():
                raise ValueError("Missing playlist name")
            audio_format, bitrate = self._audio_options()
            payload = dict(operation="plan", root=str(destination.root),
                           identity=list(destination.identity), playlist_url=url,
                           state_dir=str(self._playlist_state_dir), tracks=list(self._tracks),
                           playlist_name=name, unavailable_returned=self._unavailable_returned,
                           ffmpeg=ffmpeg, bitrate=bitrate,
                           layout=dict(preset=self.preset.currentData(), audio_format=audio_format,
                               filename=self.filename.currentData(), numbering=self.numbering.currentData(),
                               all_artists=self.all_artists.isChecked(),
                               split_compilations=self.split_compilations.isChecked()))
        except (ValueError, OSError, RuntimeError):
            self.status.setText(self._tr("Could not confirm the playlist or destination."))
            return
        self._clear_playlist_plan()
        self._playlist_payload = payload
        self._playlist_entries = [None] * len(self._tracks)
        self._set_path_preview(self._tr("Analyzing local playlist files…"))
        self._run_playlist(payload)

    def _start_playlist_update(self):
        if self._queue_blocked:
            return
        payload = self._playlist_update_payload()
        if payload is not None:
            self._run_playlist(payload)

    def _playlist_update_payload(self):
        if (self._mode is not None or self._preview_pending or self._closing or self._playlist_payload is None
                or self._playlist_scope is None or self._queue_blocked):
            return
        selected = self._selected_rows()
        if not selected or any(self._playlist_entries[index]["state"] == "conflict" for index in selected):
            return
        return dict(self._playlist_payload, operation="update", selected=selected,
                    entries=self._playlist_entries, authorized=True, **self._playlist_scope)

    def _start_playlist_export(self):
        if (self._mode is not None or self._preview_pending or self._closing or self._queue_blocked or not self.playlist_export_button.isEnabled()
                or self._playlist_payload is None or self._playlist_scope is None):
            return
        filename, accepted = QInputDialog.getText(self, self._tr("Export M3U8"),
                                                 self._tr("New playlist filename (existing files are preserved):"),
                                                 text="Playlist.m3u8")
        if not accepted:
            return
        payload = dict(self._playlist_payload, operation="export", filename=filename,
                       **self._playlist_scope)
        self._run_playlist(payload)

    def _run_playlist(self, payload, *, show_activity=True):
        self._mode = "playlist"
        self._playlist_operation = payload["operation"]
        self._active_playlist_payload = payload
        self._playlist_counts = (0, 0)
        self._playlist_eta = PlaylistETA(payload) if self._playlist_operation == "update" else None
        self._playlist_total = (len({payload["entries"][index]["url"] for index in payload["selected"]})
                                if self._playlist_operation == "update" else None)
        self._playlist_invalid = False
        self._cancel_requested = False
        self._job = None
        if self._playlist_operation != "plan":
            self._result = None
        self._download = DownloadProcess(self)
        self._download.event.connect(self._playlist_event)
        self._download.finished.connect(self._playlist_finished)
        self.status.setText({"plan": self._tr("Analyzing local playlist files…"),
                             "update": self._tr("Rechecking selected tracks…"),
                             "export": self._tr("Verifying playlist for export…")}[self._playlist_operation])
        if self._playlist_operation == "update":
            self.activity.start_playlist(payload)
            if show_activity:
                self.tabs.setCurrentWidget(self.activity_scroll)
            self._playlist_retry = None
            self._clear_playlist_plan()
        self._refresh()
        self._download.start_playlist(payload)

    def _playlist_event(self, item):
        if self._cancel_requested or self._playlist_invalid:
            return
        try:
            kind = item["event"]
            if self._playlist_operation == "plan" and kind == "playlist_scope":
                folder = item["folder"]
                identity = item["identity"]
                if (self._playlist_scope is not None or not isinstance(folder, str)
                        or not folder.startswith("SpotDesk-") or len(Path(folder).parts) != 1
                        or Path(folder).name != folder
                        or (identity is not None and (not isinstance(identity, list)
                            or len(identity) != 2 or any(type(value) is not int for value in identity)))):
                    raise ValueError("Invalid scope")
                self._playlist_scope = {"folder": folder, "scope_identity": identity}
            elif self._playlist_operation == "plan" and kind == "playlist_entry":
                index = item["index"]
                if (self._playlist_scope is None or type(index) is not int
                        or not 0 <= index < len(self._tracks)
                        or self._playlist_entries[index] is not None
                        or item["url"] != normalize_spotify_link(self._tracks[index]["url"])
                        or item["state"] not in {"existing", "missing", "conflict"}
                        or not _valid_path(item["relative"], audio_format=self._playlist_payload["layout"]["audio_format"])
                        or Path(item["relative"]).parts[0] != self._playlist_scope["folder"]):
                    raise ValueError("Invalid playlist entry")
                entry = {key: item[key] for key in ("url", "relative", "state", "conflict")}
                self._playlist_entries[index] = entry
                label = {"existing": self._tr("Verified"), "missing": self._tr("Missing"), "conflict": self._tr("Conflict")}[entry["state"]]
                status = QTableWidgetItem(label)
                status.setData(Qt.ItemDataRole.UserRole, entry["state"])
                if entry["conflict"]:
                    status.setToolTip(self._tr(CONFLICTS.get(entry["conflict"],
                        "Existing audio could not be verified." if entry["conflict"] == "previous_unverified"
                        else "Destination unavailable.")))
                self.table.setItem(index, 4, status)
                item = QTableWidgetItem(str(Path(entry["relative"])))
                item.setToolTip("<qt>" + escape(item.text()) + "</qt>")
                self.table.setItem(index, 5, item)
            elif self._playlist_operation == "update" and kind == "playlist_progress":
                if "workspace" in item:
                    raw = item["workspace"]
                    if raw is not None:
                        if not isinstance(raw, str):
                            raise ValueError("Invalid workspace")
                        path = Path(raw)
                        expected = Path(self._active_playlist_payload["root"]) / self._active_playlist_payload["folder"]
                        if path.parent != expected or not path.name.startswith("spotdesk-probe-"):
                            raise ValueError("Unexpected workspace")
                    self._job = raw
                elif "stage" in item:
                    label = STAGES.get(item["stage"], "Processing audio")
                    self.status.setText(self._tr(label))
                    self.activity.stage(label)
                else:
                    completed, skipped = item["completed"], item["skipped"]
                    previous_completed, previous_skipped = self._playlist_counts
                    if (type(completed) is not int or type(skipped) is not int
                            or completed < previous_completed or skipped < previous_skipped
                            or completed + skipped > self._playlist_total):
                        raise ValueError("Invalid progress counts")
                    index = item.get("index")
                    reference = (playlist_result(self._active_playlist_payload, index, item.get("result"))
                                 if type(index) is int and index >= 0
                                 and completed + skipped > previous_completed + previous_skipped else None)
                    self.activity.observe(index, (completed, skipped), result=reference)
                    self._playlist_counts = (completed, skipped)
                    if self._playlist_eta is not None:
                        self._playlist_eta.observe(item.get("index"), self._playlist_counts, monotonic())
                        self._update_elapsed()
                    self.progress.setValue(completed + skipped)
                    self.status.setText(self._tr("{completed} downloaded; {skipped} verified and skipped.", completed=completed, skipped=skipped))
            else:
                raise ValueError("Unexpected playlist event")
        except (ValueError, TypeError, KeyError, AttributeError):
            self._playlist_invalid = True
            self._playlist_eta = None
            self._update_elapsed()
            self._download.cancel()

    def _playlist_finished(self, result):
        self._playlist_eta = None
        operation = self._playlist_operation
        cancelled = self._cancel_requested or self._closing or result.get("event") == "cancelled"
        keep_plan = False
        outcome = "cancelled" if cancelled else "failed"
        if result.get("code") == "termination_failed":
            self._show_terminal(result)
        elif self._playlist_invalid:
            self.status.setText(self._tr("Invalid playlist response. Analyze again."))
        elif cancelled:
            self.status.setText(self._tr("Operation cancelled. Previously published files are preserved; analyze again."))
        elif result.get("event") == "playlist_done" and result.get("operation") == operation:
            try:
                if operation == "plan":
                    if (self._playlist_scope is None or result.get("count") != len(self._tracks)
                            or any(entry is None for entry in self._playlist_entries)):
                        raise ValueError("Incomplete plan")
                    counts = {state: sum(e["state"] == state for e in self._playlist_entries)
                              for state in ("existing", "missing", "conflict")}
                    self._set_path_preview(
                        self._tr("{existing} verified · {missing} missing · {conflict} conflicts (rows, including repeats). Select tracks to update.", **counts))
                    self.status.setText(self._tr("Playlist analyzed. No files changed."))
                    keep_plan = True
                else:
                    payload = self._active_playlist_payload
                    root = Path(payload["root"])
                    destination = Destination(root, tuple(payload["identity"]))
                    destination.check()
                    folder = root / payload["folder"]
                    path = Path(result["path"])
                    if (operation == "export" and (path.parent != folder or path.suffix != ".m3u8")
                            or operation == "update" and path != folder):
                        raise ValueError("Unexpected result")
                    if operation == "export":
                        self.status.setText(self._tr("Exported: {path}", path=path))
                        keep_plan = True
                    else:
                        completed, skipped = result["completed"], result["skipped"]
                        if (type(completed) is not int or type(skipped) is not int
                                or (completed, skipped) != self._playlist_counts
                                or completed + skipped != self._playlist_total):
                            raise ValueError("Incomplete playlist result")
                        self.status.setText(self._tr("Update completed: {completed} downloaded; {skipped} verified and skipped.",
                                                     completed=completed, skipped=skipped))
                    self._result = folder
                    outcome = "completed"
            except (ValueError, OSError, RuntimeError, TypeError, KeyError):
                self.status.setText(self._tr(ERRORS["playlist_failed"]))
        else:
            self._show_terminal(result)
            if operation == "update":
                self._playlist_retry = failed_track(self._active_playlist_payload, result, self._playlist_counts)
                if self._playlist_retry is not None:
                    failure = self._playlist_retry
                    self._queue.pause()
                    self.status.setText(self.status.text() +
                                        self._tr(" {completed} downloaded; {skipped} verified; 1 failed; {not_attempted} not attempted. Failed path: {path}",
                                                 completed=failure["completed"], skipped=failure["skipped"],
                                                 not_attempted=failure["not_attempted"], path=failure["relative"]))
                elif result.get("code") == "playlist_download_failed":
                    self.status.setText(self._tr("Invalid playlist failure evidence. Analyze again; retry unavailable."))
                elif type(result.get("completed")) is int:
                    self.status.setText(self.status.text() +
                                        self._tr(" {completed} tracks recorded before the error.", completed=result["completed"]))
        if self._job is not None:
            self.status.setText(self.status.text() + self._tr(" Last isolated workspace: {job}", job=self._job))
        self._job = None
        if not keep_plan:
            self._clear_playlist_plan()
        self._download.deleteLater()
        self._download = None
        self._playlist_operation = None
        self._active_playlist_payload = None
        if operation == "update":
            self._finish_activity(outcome, failed_index=result.get("failed_index")
                                 if self._playlist_retry is not None else None)
        self._finish_queued(outcome, result)
        if operation == "update" and outcome == "completed":
            self._request_playlist_analysis()
        self._idle()

    def _show_terminal(self, result):
        if result.get("event") == "cancelled":
            self.status.setText(self._tr("Operation cancelled."))
        else:
            code = result.get("code", "unknown")
            self.status.setText(self._tr(ERRORS[code]) if code in ERRORS else self._tr("Operation failed ({code}).", code=code))

    def _idle(self):
        self._mode = None
        self._refresh()
        if self._preview_pending:
            return
        if self._closing:
            QTimer.singleShot(0, self.close)
        elif self._queue.pending and not self._queue.paused and not self._queue_blocked:
            QTimer.singleShot(0, self._dispatch_next)
        elif self._background:
            if self._queue.pending or self._queue_blocked:
                self._restore_from_tray()
            else:
                self._notify_and_exit()
        else:
            self._arm_playlist_analysis()

    def _cancel(self):
        if self._queue.active is not None or self._queue.pending:
            self._queue.pause()
        if self._mode == "preview" or self._mode is None and self._preview_pending:
            self._preview.cancel()
        elif self._mode in ("download", "verify", "playlist"):
            self._cancel_requested = True
            if self._mode != "playlist" or self._playlist_operation == "update":
                self.activity.cancelling()
            self._playlist_eta = None
            self._update_elapsed()
            self._download.cancel()
        if self._mode:
            self.status.setText(self._tr("Cancelling…"))

    def _open_result(self):
        if self._result is not None and self._result.is_dir():
            if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._result))):
                self.status.setText(self._tr("Could not open the result directory."))

    def _has_work(self):
        return bool(self._mode is not None or self._preview_pending
                    or self._queue.active is not None or self._queue.pending)

    def _hide_in_background(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return False
        if self._tray is None:
            icon = self.windowIcon()
            if icon.isNull():
                icon = self.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon)
            if icon.isNull():
                return False
            self._tray = QSystemTrayIcon(icon, self)
            self._tray.setToolTip("SpotDesk")
            menu = QMenu(self)
            menu.addAction(self._tr("Open SpotDesk"), self._restore_from_tray)
            menu.addAction(self._tr("Quit SpotDesk"), self._request_exit)
            self._tray.setContextMenu(menu)
            self._tray.activated.connect(self._tray_activated)
            self._tray.messageClicked.connect(self._restore_from_tray)
        self._tray.show()
        self._background = True
        self._background_watch.start()
        self.hide()
        return True

    def _tray_activated(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger,
                      QSystemTrayIcon.ActivationReason.DoubleClick):
            self._restore_from_tray()

    def _stop_background(self):
        self._background = False
        self._background_watch.stop()
        self._background_exit.stop()
        if self._tray is not None:
            self._tray.hide()

    def _restore_from_tray(self):
        if not self._background:
            return
        self._stop_background()
        self.show()
        if self.isMinimized():
            self.showNormal()
        self.raise_()
        self.activateWindow()
        self._arm_playlist_analysis()

    def _check_tray(self):
        if self._background and not QSystemTrayIcon.isSystemTrayAvailable():
            self._restore_from_tray()

    def _notify_and_exit(self):
        if self._has_work() or not self._background:
            return
        if not QSystemTrayIcon.isSystemTrayAvailable() or not QSystemTrayIcon.supportsMessages():
            # No reliable notification route: show the result instead.
            self._restore_from_tray()
            return
        self._tray.showMessage("SpotDesk", self._tr("Confirmed operations finished."),
                               QSystemTrayIcon.MessageIcon.Information, 5000)
        # Allow a brief opportunity to reopen from the notification.
        self._background_exit.start(5000)

    def _exit_after_notice(self):
        if self._background and not self._has_work() and self.close():
            QApplication.quit()

    def _request_exit(self):
        self._restore_from_tray()
        self._explicit_exit = True
        try:
            self.close()
        finally:
            self._explicit_exit = False

    def closeEvent(self, event):
        self.options_toggle.setChecked(False)
        if (not self._closing and not self._explicit_exit and self._has_work()
                and self._hide_in_background()):
            event.ignore()
            return
        if self._mode is None and not self._preview_pending:
            if self._queue.pending and QMessageBox.question(
                self, self._tr("Discard waiting jobs?"), self._tr("Close SpotDesk and discard the waiting jobs?"),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            ) != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self._queue.pause()
            self._queue.discard_pending()
            self._playlist_analysis_pending = False
            self._playlist_analysis_timer.stop()
            self._stop_background()
            event.accept()
            return
        event.ignore()
        if not self._closing and QMessageBox.question(
            self, self._tr("Cancel operation?"), self._tr("Cancel the active operation, discard waiting jobs and close SpotDesk?"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) == QMessageBox.StandardButton.Yes:
            self._closing = True
            self._queue.discard_pending()
            self._cancel()
            if self._preview_pending and self._preview_concurrent and self._mode is not None:
                self._preview.cancel()
            self._refresh()


def run(*, managed=False):
    from PySide6.QtWidgets import QApplication

    app = QApplication([])
    from spotdesk.appearance import configure_appearance
    configure_appearance(app)
    app.setWindowIcon(application_icon())
    state = LocalState(QSettings("SpotDesk", "SpotDesk"))
    try:
        language = state.language()
    except OSError:
        language = "system"
    language = resolve_language(language)
    from PySide6.QtCore import QLibraryInfo, QTranslator
    qt_translator = QTranslator(app)
    if language == "it" and qt_translator.load("qtbase_it", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(qt_translator)
    if managed:
        from spotdesk.setup_dialog import SetupDialog
        from spotdesk.dependency_runtime import activate

        app.setQuitOnLastWindowClosed(False)
        setup = SetupDialog(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericDataLocation), language)
        if setup.exec() != QDialog.DialogCode.Accepted:
            return 0
        try:
            activate(setup.path)
        except (OSError, ValueError, KeyError):
            QMessageBox.critical(None, "SpotDesk", translator(language)("Local dependencies failed verification. Restart SpotDesk to repair setup."))
            return 1
        app.setQuitOnLastWindowClosed(True)
    window = MainWindow(state, language=language)
    window.show()
    return app.exec()
