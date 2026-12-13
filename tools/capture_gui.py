"""Capture the real source GUI with offline, synthetic worker events.

Visual evidence only: mocked worker outcomes do not prove audio or publication.
Run in a separate process with an isolated state directory.
"""
import argparse
import json
from pathlib import Path
import tempfile
from unittest.mock import patch

from PySide6.QtCore import QSettings, QStandardPaths, Qt
from PySide6.QtGui import QImage, QRawFont, QColor, QPalette, QPixmap, QPainter
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest

from spotdesk.appearance import configure_appearance
from spotdesk.artwork import COVER_ROLE
from spotdesk.download_process import DownloadProcess
from spotdesk.local_state import LocalState
from spotdesk.publication import Destination
from spotdesk.window import MainWindow, SELECTION_COLUMN


def link(kind, identifier):
    return "https://open.spotify.com/" + kind + "/" + identifier


def tracks(count):
    titles = ["Città di notte", "Morning light", "Un titolo particolarmente lungo — an extended instrumental version"]
    return [
        dict(url=link("track", str(i).zfill(22)),
             title=titles[i - 1] if i <= len(titles) else f"Studio recording {i:02d}",
             artists=["Fixture ensemble", "Guest"] if i == 2 else ["Fixture ensemble"],
             album="A synthetic album", album_artist="Fixture ensemble",
             duration=120 + i, track_number=i, list_name="Offline playlist",
             list_position=i)
        for i in range(1, count + 1)
    ]


def capture(app, root, output, language, size):
    music = root / "Music"
    destination = music / "SpotDesk"
    destination.mkdir(parents=True)
    state = LocalState(QSettings(str(root / "settings.ini"), QSettings.Format.IniFormat))
    with patch.object(QStandardPaths, "writableLocation", return_value=str(music)):
        window = MainWindow(state, language=language)
    window._playlist_state_dir = root / "playlist-state"
    window.resize(*size)
    window.show()
    manifest = []

    def shot(name, target=None, surface=None):
        app.processEvents()
        app.processEvents()
        target = window if target is None else target
        assert target.isVisible()
        pixmap = target.grab()
        path = output / (name + ".png")
        assert not pixmap.isNull() and pixmap.save(str(path), "PNG"), name
        image = QImage(str(path))
        assert not image.isNull() and image.size() == pixmap.size(), name
        # Small menus have sparse text. A 13px lattice can miss every glyph.
        step = 2 if min(image.width(), image.height()) < 220 else 13
        samples = [image.pixel(x, y) for x in range(0, image.width(), step)
                   for y in range(0, image.height(), step)]
        assert len(set(samples)) > 4, f"Apparently blank screenshot: {name}"
        dark_fraction = sum(QColor.fromRgba(pixel).lightness() < 128 for pixel in samples) / len(samples)
        if app.styleHints().colorScheme() == Qt.ColorScheme.Dark:
            assert dark_fraction > 0.6, f"Dark scheme did not render dark: {name} ({dark_fraction:.2f})"
        record = dict(file=path.name, requested=list(size),
                      widget=[target.width(), target.height()],
                      surface=surface or ("main" if target is window else "options"),
                      pixels=[image.width(), image.height()],
                      device_pixel_ratio=pixmap.devicePixelRatio(),
                      dark_fraction=round(dark_fraction, 3),
                      tab=window.tabs.currentIndex(), rows=window.table.rowCount(),
                      selected=len(window.table.selectionModel().selectedRows()),
                      table_viewport_height=(window.table.viewport().height()
                                             if window.table.isVisible() else None))
        manifest.append(record)
        print(json.dumps(record), flush=True)

    def begin(kind):
        url = link(kind, "P" * 22)
        window.link.setText(url)
        assert window.preview_button.isEnabled()
        window.preview_button.click()
        preview.assert_called_with(url)
        assert window._preview_pending

    def finish(items):
        window._preview.finished.emit(dict(event="preview", tracks=items, unavailable_returned=0))
        assert not window._preview_pending and window.table.rowCount() == len(items)

    try:
        # Keep worker entry points offline for the whole scenario, even when actions are enabled.
        with patch.object(window._preview, "start") as preview, \
                patch.object(DownloadProcess, "start") as download, \
                patch.object(DownloadProcess, "start_playlist") as playlist, \
                patch.object(DownloadProcess, "start_verification",
                             side_effect=AssertionError("Unexpected verification")), \
                patch.object(DownloadProcess, "cancel"), \
                patch("spotdesk.window.managed_ffmpeg", return_value=None), \
                patch("spotdesk.window.shutil.which", return_value="fixture-ffmpeg"):
            assert not window.download_button.isEnabled()
            shot("01-empty")
            begin("track")
            assert window.empty_heading.text() == window._tr("Loading tracks…")
            assert window.busy_note.isHidden()
            assert window.progress.isVisible() and window.progress.maximum() == 0
            assert window.progress.toolTip() == window._tr("Progress percentage unavailable")
            shot("02-loading")
            window._preview.finished.emit(dict(event="error", code="metadata_failed"))
            assert not window._preview_pending
            assert window.empty_heading.text() == window._tr("No tracks loaded")
            assert window.empty_message.text() == window.status.text()
            assert window.busy_note.isHidden()
            shot("03-error")
            begin("track")
            finish(tracks(1))
            # Offline thumbnail fixture: exercise the actual delegate without
            # contacting Spotify or depending on remote image availability.
            cover = "https://i.scdn.co/image/" + "a" * 40
            art = QPixmap(64, 64)
            art.fill(QColor("#245779"))
            painter = QPainter(art)
            painter.fillRect(6, 6, 30, 30, QColor("#e6b278"))
            painter.fillRect(30, 30, 28, 28, QColor("#94d2c2"))
            painter.end()
            window._artwork.cache[cover] = art
            window.table.item(0, 0).setData(COVER_ROLE, cover)
            shot("04-single")
            check = window.table.item(0, SELECTION_COLUMN)
            pos = window.table.visualItemRect(check).center()
            QTest.mouseClick(window.table.viewport(), Qt.MouseButton.LeftButton, pos=pos)
            assert not window._selected_rows()
            QTest.mouseClick(window.table.viewport(), Qt.MouseButton.LeftButton, pos=pos)
            assert window._selected_rows() == [0]
            window.deselect_all.click()
            assert window.playlist_select_all.isEnabled()
            window.playlist_select_all.click()
            assert window._selected_rows() == [0]
            begin("album")
            finish(tracks(24))
            assert len(window.table.selectionModel().selectedRows()) == 24
            shot("05-album-all")
            assert window.table.isColumnHidden(4)
            assert window.download_button.text() == window._tr("Download {count} tracks", count=24)
            assert window.audio_format.isVisible() and window.bitrate.isVisible() and window.preset.isVisible()
            table_height = window.table.viewport().height()
            assert table_height >= 120
            # Exercise real mouse clicks without Ctrl, on the checkbox and title.
            table = window.table
            assert table.item(0, SELECTION_COLUMN).checkState() == Qt.CheckState.Checked
            QTest.mouseClick(table.viewport(), Qt.MouseButton.LeftButton,
                             pos=table.visualItemRect(table.item(0, SELECTION_COLUMN)).center())
            assert 0 not in window._selected_rows()
            assert table.item(0, SELECTION_COLUMN).checkState() == Qt.CheckState.Unchecked
            QTest.mouseClick(table.viewport(), Qt.MouseButton.LeftButton,
                             pos=table.visualItemRect(table.item(1, 0)).center())
            assert window._selected_rows() == list(range(2, 24))
            table.clearSelection()
            QTest.mouseClick(table.viewport(), Qt.MouseButton.LeftButton,
                             pos=table.visualItemRect(table.item(2, SELECTION_COLUMN)).center())
            assert window._selected_rows() == [2]
            assert table.item(2, SELECTION_COLUMN).checkState() == Qt.CheckState.Checked
            QTest.keyClick(table, Qt.Key.Key_Space)
            assert not window._selected_rows()
            QTest.keyClick(table, Qt.Key.Key_Space)
            assert window._selected_rows() == [2]
            shot("06-album-selection")
            window.deselect_all.click()
            assert not window._selected_rows() and not window.download_button.isEnabled()
            shot("06b-album-none")
            window.playlist_select_all.click()
            assert len(window._selected_rows()) == 24
            window.table.clearSelection()
            window.table.selectRow(2)
            # Changing from zero to one selected track can resize the path
            # preview; settle that layout before measuring the dialog's effect.
            app.processEvents()
            app.processEvents()
            height = window.table.viewport().height()
            window.options_toggle.click()
            shot("07a-options", window.options_panel)
            assert window.table.viewport().height() == height
            window.advanced_toggle.setChecked(True)
            shot("07-advanced", window.options_panel)
            assert window.table.viewport().height() == height
            window.advanced_toggle.setChecked(False)
            window.options_close.click()
            assert window.options_panel.isHidden() and not window.options_toggle.isChecked()
            # Save and apply via the actual Download controls, using isolated preferences.
            with patch("spotdesk.window.QInputDialog.getText", return_value=("Fixture MP3", True)):
                window._populate_personal_presets_menu()
                save = next(a for a in window.personal_presets_menu.actions()
                            if a.text() == window._tr("Save personal preset…"))
                save.trigger()
            window.audio_format.setCurrentIndex(window.audio_format.findData("flac"))
            window._populate_personal_presets_menu()
            preset = next(a for a in window.personal_presets_menu.actions() if a.text() == "Fixture MP3")
            preset.trigger()
            assert window.audio_format.currentData() == "mp3"
            assert window._selected_rows() == [2]
            shot("07b-preset-applied")
            window.audio_format.showPopup()
            app.processEvents()
            shot("07c-format-menu", window.audio_format.view().window(), "format-menu")
            window.audio_format.hidePopup()
            window.personal_presets_menu.popup(window.personal_presets_button.mapToGlobal(
                window.personal_presets_button.rect().bottomLeft()))
            app.processEvents()
            shot("07d-presets-menu", window.personal_presets_menu, "presets-menu")
            window.personal_presets_menu.hide()
            if hasattr(window, "main_menu"):
                window.main_menu.popup(window.main_menu_button.mapToGlobal(
                    window.main_menu_button.rect().bottomLeft()))
                app.processEvents()
                shot("07e-main-menu", window.main_menu, "main-menu")
                window.main_menu.hide()

            begin("playlist")
            items = tracks(6)
            finish(items)
            assert not window.download_button.isEnabled()
            assert window._playlist_analysis_pending
            window._run_pending_playlist_analysis()
            shot("08-playlist-before-plan")
            # These are synthetic plan events, not claims about real media.
            folder = destination / "SpotDesk-fixture"
            folder.mkdir()
            assert playlist.call_args.args[0]["operation"] == "plan"
            controller = window._download
            controller.event.emit(dict(event="playlist_scope", folder=folder.name,
                                       identity=list(Destination.capture(folder).identity)))
            for index, item in enumerate(items):
                status = ("existing", "missing", "conflict")[index % 3]
                controller.event.emit(dict(event="playlist_entry", index=index, url=item["url"],
                                           relative=f"{folder.name}/Track-{index + 1}.mp3",
                                           state=status,
                                           conflict="existing_path" if status == "conflict" else None))
            controller.finished.emit(dict(event="playlist_done", operation="plan", count=len(items)))
            assert len(window._playlist_entries) == len(items)
            assert not window.download_button.isEnabled()
            shot("09-playlist-partial")
            assert window.playlist_plan_button.isVisible() and window.playlist_export_button.isVisible()
            assert not window.download_scroll.isAncestorOf(window.playlist_plan_button)
            assert not window.table.isColumnHidden(4)
            window.table.clearSelection()
            window.table.selectRow(1)
            assert window.download_button.isEnabled()
            shot("10-playlist-selection")

            begin("album")
            finish(tracks(3))
            assert window.enqueue_button.isEnabled()
            window.enqueue_button.click()
            assert len(window._queue.pending) == 3
            window.tabs.setCurrentWidget(window.activity_scroll)
            assert window.elapsed.isHidden()  # A metadata preview is not an audio operation.
            shot("11-queue")
            assert window.queue_start_button.isEnabled()
            window.queue_start_button.click()
            download.assert_called_once()
            assert window._queue.active is not None and len(window._queue.pending) == 2
            window._download.event.emit(dict(event="stage", stage="downloading"))
            assert window.activity.track_stage.text() == window._tr("Downloading")
            assert window.activity.summary.text() == window._tr("Audio activity: {count} unique track(s)", count=1)
            assert not window.activity.track_card.isHidden()
            assert window.activity_scroll.isAncestorOf(window.progress)
            assert window.progress.isVisible() and window.progress.maximum() == 0
            shot("12-activity-running")
            window.tabs.setCurrentWidget(window.download_tab)
            assert not window.activity_scroll.isAncestorOf(window.progress) and window.progress.isVisible()
            shot("12b-download-while-running")
            window.tabs.setCurrentWidget(window.activity_scroll)
            window.activity.details.setChecked(True)
            assert window.activity.tracks.height() < 80
            assert window.activity.open_actions.isHidden()
            shot("13-activity-details")
            assert window.activity.log.isHidden()
            window.activity.log_toggle.setChecked(True)
            shot("13b-activity-log")
            window.activity.log_toggle.setChecked(False)
            window.cancel_button.click()
            window._download.finished.emit(dict(event="cancelled"))
            assert window._queue.paused and window._download is None
            shot("14-activity-cancelled")
            window.tabs.setCurrentWidget(window.settings_scroll)
            shot("15-settings")
            assert not any(destination.rglob("*.mp3")), "Fixture wrote audio"
    finally:
        # Never invoke a close dialog for a synthetic pending queue.
        window.hide()
        window.deleteLater()
        app.processEvents()
        (output / "manifest.json").write_text(json.dumps(dict(
            language=language, platform=app.platformName(),
            color_scheme=app.styleHints().colorScheme().name,
            style=app.style().objectName(),
            window_color=app.palette().color(QPalette.ColorRole.Window).name(),
            fixture="Synthetic metadata and worker events; no audio or network",
            captures=manifest), indent=2), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--language", choices=["it", "en"], default="it")
    parser.add_argument("--size", nargs=2, type=int, default=[800, 600], metavar=("WIDTH", "HEIGHT"))
    parser.add_argument("--theme", choices=["system", "light", "dark"], default="system")
    args = parser.parse_args()
    if min(args.size) <= 0:
        parser.error("Window dimensions must be positive")
    args.output.mkdir(parents=True, exist_ok=False)
    QStandardPaths.setTestModeEnabled(True)
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    if args.theme != "system":
        app.styleHints().setColorScheme(Qt.ColorScheme.Dark if args.theme == "dark" else Qt.ColorScheme.Light)
    configure_appearance(app)
    app.processEvents()
    if args.theme != "system":
        expected = Qt.ColorScheme.Dark if args.theme == "dark" else Qt.ColorScheme.Light
        assert app.styleHints().colorScheme() == expected, "Requested theme unavailable"
    # Qt offscreen on Windows may render every character as a missing glyph.
    # A nonblank pixmap alone is insufficient visual evidence.
    font = QRawFont.fromFont(app.font())
    if not font.isValid() or not all(font.supportsCharacter(ord(c)) for c in "Aa09àè—"):
        raise RuntimeError(f"No usable UI font: {app.font().family()}, platform={app.platformName()}")
    print(f"UI font: {font.familyName()}, platform={app.platformName()}", flush=True)
    with tempfile.TemporaryDirectory(prefix="spotdesk-visual-") as directory:
        capture(app, Path(directory).resolve(), args.output.resolve(), args.language, args.size)


if __name__ == "__main__":
    main()
