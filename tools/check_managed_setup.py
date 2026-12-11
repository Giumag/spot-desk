"""Native managed setup UI and integration evidence; not bundled with the app."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QDialog

from spotdesk import setup_dialog
from spotdesk.dependency_runtime import activate, managed_ffmpeg, validate_runtime


def drive(base, *, language="en", clicks=0, cancel_active=False):
    dialog = setup_dialog.SetupDialog(base, language)
    timer = QTimer()
    actions = []
    errors = []

    def poll():
        if cancel_active and dialog.task is not None and dialog.task.download:
            dialog.reject()
            timer.stop()
        elif dialog.action.isEnabled():
            if len(actions) == clicks:
                dialog.reject()
                timer.stop()
            else:
                actions.append(dialog.action.text())
                dialog.action.click()

    def expired():
        errors.append("Setup dialog timed out")
        dialog.reject()

    timer.timeout.connect(poll)
    timeout = QTimer()
    timeout.setSingleShot(True)
    timeout.timeout.connect(expired)
    timer.start(50)
    timeout.start(480000)
    result = dialog.exec()
    timer.stop()
    timeout.stop()
    if errors:
        raise RuntimeError(errors[0])
    if dialog.task is not None:
        raise RuntimeError("Dialog closed with an active setup thread")
    return result, dialog.path, actions


def setup():
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise RuntimeError("Use this probe only in native CI")
    root = Path(tempfile.mkdtemp(prefix="spotdesk-managed-", dir=os.environ["RUNNER_TEMP"])).resolve()
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    # First-run cancellation must not start a network transfer.
    with patch.object(setup_dialog, "install", side_effect=AssertionError("Unexpected install")) as never:
        result, path, actions = drive(root)
        assert result == QDialog.DialogCode.Rejected and path is None and not actions
        never.assert_not_called()
    # Cancellation after a worker starts is cooperative; no destroyed running thread.
    def interrupted(*args, cancelled, progress, **kwargs):
        import time
        deadline = time.monotonic() + 10
        while not cancelled() and time.monotonic() < deadline:
            time.sleep(0.01)
        if not cancelled():
            raise AssertionError("Cancellation not observed")
        raise InterruptedError
    with patch.object(setup_dialog, "install", side_effect=interrupted) as cancel:
        result, path, actions = drive(root, clicks=1, cancel_active=True)
        assert result == QDialog.DialogCode.Rejected and path is None and len(actions) == 1
        cancel.assert_called_once()
    # Retry an explicit simulated failure, then run the real pinned download.
    real_install = setup_dialog.install
    count = 0

    def retry(*args, **kwargs):
        nonlocal count
        count += 1
        if count == 1:
            raise OSError("Controlled setup failure")
        return real_install(*args, **kwargs)

    with patch.object(setup_dialog, "install", side_effect=retry):
        result, path, actions = drive(root, language="it", clicks=2)
    assert result == QDialog.DialogCode.Accepted and path is not None and count == 2, actions
    assert actions == ["Installa dipendenze", "Riprova"], actions
    with patch.object(setup_dialog, "install", side_effect=AssertionError("Unexpected reinstall")) as never:
        result, reused, actions = drive(root)
        assert result == QDialog.DialogCode.Accepted and reused == path and not actions
        never.assert_not_called()
    activate(path)
    assert validate_runtime(managed_ffmpeg()) == managed_ffmpeg()
    # Subsequent dev checks use the same verified binaries via runner-local PATH.
    # Only the managed audio checks explicitly activate managed mode.
    with Path(os.environ["GITHUB_PATH"]).open("a", encoding="utf-8") as file:
        file.write(str(path) + "\n")
    with Path(os.environ["GITHUB_ENV"]).open("a", encoding="utf-8") as file:
        file.write("SPOTDESK_CI_MANAGED_BIN=" + str(path) + "\n")
    print("PASS: setup cancellation, Italian retry, actual install and verified offline reuse", flush=True)


def audio():
    directory = Path(os.environ["SPOTDESK_CI_MANAGED_BIN"])
    activate(directory)
    validate_runtime(managed_ffmpeg())
    os.environ["DENO_DIR"] = str(directory.parent.parent / "ci-deno-cache")
    from tools.check_download import check_dependencies

    check_dependencies()
    # Regression: Deno eval used to create a node.exe hard link. The
    # documented opt-out must prevent that without loosening verification.
    deno = directory / ("deno.exe" if sys.platform == "win32" else "deno")
    assert deno.lstat().st_nlink == 1
    assert not (Path(os.environ["DENO_DIR"]) / "node_compat_bin").exists()
    assert validate_runtime(managed_ffmpeg()) == managed_ffmpeg()
    print("PASS: Deno shim disabled, all dependency hashes and single-link checks survive execution", flush=True)
    for module in ("tools.check_download", "tools.check_playlist_gui"):
        subprocess.run([sys.executable, "-m", module], check=True, timeout=600)
    print("PASS: managed workers, upstream loopback and GUI queue/playlist integration", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--audio", action="store_true")
    args = parser.parse_args()
    audio() if args.audio else setup()
