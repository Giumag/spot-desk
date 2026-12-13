"""Disposable Windows CI test of the actual installer; never a release."""
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile
import time

from tools.build_windows_installer import (
    compile_candidate, imports, marker_bytes, VENDOR_DIRECTORY_CHECK, VENDOR_DOWNLOAD, VENDOR_VERIFY,
    VENDOR_SHA256, VENDOR_SIZE,
)
from tools.stage_windows_runtime import EXCLUDED, inventory


def main():
    if os.name != "nt" or os.environ.get("GITHUB_ACTIONS") != "true":
        raise RuntimeError("Disposable Windows CI runner only")
    frozen = Path("dist/SpotDeskProbe").resolve(strict=True)
    original = inventory(frozen)
    expected = {key: value for key, value in original.items() if key not in EXCLUDED}
    dest = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "SpotDesk"
    if os.path.lexists(dest):
        raise RuntimeError("Refusing to touch an existing installation")
    import winreg

    key_path = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\SpotDesk"
    access = winreg.KEY_READ | winreg.KEY_WOW64_64KEY
    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    programs = Path(subprocess.check_output(
        [str(powershell), "-NoProfile", "-NonInteractive", "-Command",
         "[Environment]::GetFolderPath('Programs')"], text=True, timeout=30
    ).strip())
    if not programs.is_absolute() or not programs.is_dir():
        raise RuntimeError("Expected current-user Programs directory")
    link = programs / "SpotDesk.lnk"

    def registry():
        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, access)
        except FileNotFoundError:
            return None
        with key:
            subkeys, count, _ = winreg.QueryInfoKey(key)
            return subkeys, {name: (value, kind)
                             for name, value, kind in (winreg.EnumValue(key, i) for i in range(count))}

    def set_value(name, value):
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0,
                            winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY) as key:
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)

    if os.path.lexists(link) or registry() is not None:
        raise RuntimeError("Refusing to touch existing shell entries")
    with tempfile.TemporaryDirectory(prefix="spotdesk-installer-test-", dir=os.environ["RUNNER_TEMP"]) as folder:
        root = Path(folder)
        # Execute exactly the download/verification commands used by NSIS,
        # but NEVER VENDOR_LAUNCH in hosted CI. Use only a disposable fixture.
        vendor = root / "vendor"
        vendor.mkdir()
        def vendor_command(code, *, check=True):
            command = "& {$ErrorActionPreference='Stop';try{" + code + ";exit 0}catch{exit 1}}"
            return subprocess.run([str(powershell), "-NoLogo", "-NoProfile", "-NonInteractive",
                                   "-Command", command], cwd=vendor, check=check, timeout=120)

        vendor_command(VENDOR_DIRECTORY_CHECK)
        vendor_command(VENDOR_DOWNLOAD)
        package = vendor / "VC_redist.x64.exe"
        assert package.stat().st_size == VENDOR_SIZE
        assert hashlib.sha256(package.read_bytes()).hexdigest() == VENDOR_SHA256
        vendor_command(VENDOR_VERIFY)
        assert vendor_command(VENDOR_DIRECTORY_CHECK, check=False).returncode != 0
        assert vendor_command(VENDOR_DOWNLOAD, check=False).returncode != 0
        assert hashlib.sha256(package.read_bytes()).hexdigest() == VENDOR_SHA256
        with package.open("r+b") as stream:
            stream.seek(0)
            stream.write(b"X")
        assert vendor_command(VENDOR_VERIFY, check=False).returncode != 0
        print("PASS: exact Microsoft download, Authenticode, no overwrite, modified package rejected; vendor not executed", flush=True)

        setup = root / "SpotDesk-Setup-Candidate.exe"
        compile_candidate(frozen, setup, verify_console=True)

        def run_setup(*args, check=True):
            return subprocess.run([str(setup), "/S", *args], cwd=root,
                                  check=check, timeout=180)

        wrong = root / "wrong"
        result = run_setup("/D=" + str(wrong), check=False)
        if result.returncode == 0 or wrong.exists() or dest.exists():
            raise RuntimeError("Installer accepted an alternative destination")
        dest.mkdir(parents=True, exist_ok=False)
        keep = dest / "keep.txt"
        keep.write_bytes(b"preserve me")
        result = run_setup(check=False)
        if result.returncode == 0 or set(dest.iterdir()) != {keep} or keep.read_bytes() != b"preserve me":
            raise RuntimeError("Existing destination not preserved")
        keep.unlink()
        dest.rmdir()
        print("PASS: fixed per-user destination, existing directory refusal", flush=True)

        outside = root / "outside"
        outside.mkdir()
        sentinel = outside / "sentinel.txt"
        sentinel.write_bytes(b"external data")

        def junction(path):
            subprocess.run([str(Path(os.environ["SystemRoot"]) / "System32/cmd.exe"),
                            "/d", "/c", "mklink", "/J", str(path), str(outside)],
                           check=True, timeout=15)

        junction(dest)
        result = run_setup(check=False)
        if result.returncode == 0 or set(outside.iterdir()) != {sentinel} or sentinel.read_bytes() != b"external data":
            raise RuntimeError("Redirected install destination not preserved")
        dest.rmdir()
        print("PASS: redirected destination rejected", flush=True)

        link.write_bytes(b"unrelated shortcut")
        result = run_setup(check=False)
        if result.returncode == 0 or dest.exists() or link.read_bytes() != b"unrelated shortcut" or registry() is not None:
            raise RuntimeError("Existing shortcut not preserved")
        link.unlink()
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key_path, 0,
                                winreg.KEY_WRITE | winreg.KEY_WOW64_64KEY):
            pass
        result = run_setup(check=False)
        if result.returncode == 0 or dest.exists() or os.path.lexists(link) or registry() != (0, {}):
            raise RuntimeError("Existing empty registry key not preserved")
        set_value("DisplayName", "unrelated application")
        before = registry()
        result = run_setup(check=False)
        if result.returncode == 0 or dest.exists() or os.path.lexists(link) or registry() != before:
            raise RuntimeError("Existing registry data not preserved")
        winreg.DeleteKeyEx(winreg.HKEY_CURRENT_USER, key_path, winreg.KEY_WOW64_64KEY, 0)
        print("PASS: existing shortcut and registry entries refused without modification", flush=True)

        run_setup()
        original_link = link.read_bytes()
        expected_registry = (0, {
            "DisplayName": ("SpotDesk", winreg.REG_SZ),
            "InstallLocation": (str(dest), winreg.REG_SZ),
            "UninstallString": ('"' + str(dest / "Uninstall.exe") + '"', winreg.REG_SZ),
            "SpotDeskOwner": (hashlib.sha256(marker_bytes(expected)).hexdigest(), winreg.REG_SZ),
            "SpotDeskLinkSHA256": (hashlib.sha256(original_link).hexdigest().upper(), winreg.REG_SZ),
        })
        if registry() != expected_registry:
            raise RuntimeError("Incorrect per-user uninstall registration")
        link_env = os.environ.copy()
        link_env["SPOTDESK_TEST_LINK"] = str(link)
        target = subprocess.check_output(
            [str(powershell), "-NoProfile", "-NonInteractive", "-Command",
             "(New-Object -ComObject WScript.Shell).CreateShortcut($env:SPOTDESK_TEST_LINK).TargetPath"],
            env=link_env, text=True, timeout=30).strip()
        if Path(target) != dest / "SpotDeskProbe.exe":
            raise RuntimeError("Incorrect Start Menu shortcut target")
        print("PASS: current-user Start Menu target and uninstall registration verified", flush=True)
        installed = inventory(dest)
        actual = dict(installed)
        uninstall = dest / "Uninstall.exe"
        for key in ("uninstall.exe", "nsis-copying.txt", "spotdesk.install-marker"):
            if actual.pop(key, None) is None:
                raise RuntimeError(f"Missing installer file: {key}")
        if actual != expected or imports(uninstall) != imports(setup):
            raise RuntimeError("Installed payload or uninstaller differs")
        if (dest / "SpotDesk.install-marker").read_bytes() != marker_bytes(expected):
            raise RuntimeError("Incorrect marker")
        env = os.environ.copy()
        windows = Path(os.environ["SystemRoot"])
        env["PATH"] = os.pathsep.join(map(str, (windows / "System32", windows)))
        env.pop("SPOTDESK_MANAGED_BIN", None)
        env["RAPIDFUZZ_IMPLEMENTATION"] = "cpp"
        done = subprocess.run([str(dest / "SpotDeskProbe.exe"), "--smoke"], cwd=root,
                              env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=120)
        print(done.stdout.decode("utf-8", errors="replace"), flush=True)
        print(done.stderr.decode("utf-8", errors="replace"), flush=True)
        done.check_returncode()
        for marker in (b"retained Qt image formats", b"Protected download and verification worker dispatch OK"):
            if marker not in done.stdout:
                raise RuntimeError("Missing installed application smoke evidence")
        redirect = dest / "_internal/redirected"
        junction(redirect)
        # Keep this refusal test synchronous; normal uninstall uses the
        # default NSIS temporary-copy behavior.
        blocked = subprocess.run([str(uninstall), "/S", "_?=" + str(dest)],
                                 cwd=root, timeout=60)
        if blocked.returncode == 0 or not uninstall.exists() or sentinel.read_bytes() != b"external data":
            raise RuntimeError("Uninstaller accepted redirected tree")
        redirect.rmdir()
        if inventory(dest) != installed:
            raise RuntimeError("Refused uninstall changed program files")
        print("PASS: redirected uninstall tree rejected", flush=True)
        def refuse_uninstall():
            result = subprocess.run([str(uninstall), "/S", "_?=" + str(dest)],
                                    cwd=root, timeout=120)
            if result.returncode == 0:
                raise RuntimeError("Unsafe uninstall unexpectedly accepted")

        marker = dest / "SpotDesk.install-marker"
        original_marker = marker.read_bytes()
        marker.write_bytes(original_marker + b"tampered")
        before = inventory(dest)
        refuse_uninstall()
        if inventory(dest) != before:
            raise RuntimeError("Tampered ownership marker refusal changed files")
        marker.write_bytes(original_marker)

        app = dest / "SpotDeskProbe.exe"
        original_app = app.read_bytes()
        app.write_bytes(b"replacement user file")
        before = inventory(dest)
        refuse_uninstall()
        if inventory(dest) != before:
            raise RuntimeError("Changed file refusal changed files")
        app.write_bytes(original_app)

        with app.open("rb"):
            refuse_uninstall()
        if inventory(dest) != installed:
            raise RuntimeError("Locked file refusal changed files")
        print("PASS: modified, locked and tampered-marker uninstall refusals", flush=True)

        link.write_bytes(b"replacement user shortcut")
        refuse_uninstall()
        if inventory(dest) != installed or link.read_bytes() != b"replacement user shortcut" or registry() != expected_registry:
            raise RuntimeError("Changed shortcut refusal changed data")
        link.write_bytes(original_link)
        set_value("DisplayName", "unrelated application")
        before = registry()
        refuse_uninstall()
        if inventory(dest) != installed or registry() != before or link.read_bytes() != original_link:
            raise RuntimeError("Changed registry refusal changed data")
        set_value("DisplayName", "SpotDesk")
        set_value("KeepUserData", "unrelated registry value")
        before = registry()
        refuse_uninstall()
        if inventory(dest) != installed or registry() != before or link.read_bytes() != original_link:
            raise RuntimeError("Foreign registry value refusal changed data")
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0,
                            winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY) as key:
            winreg.DeleteValue(key, "KeepUserData")
        if registry() != expected_registry:
            raise RuntimeError("Registry test restoration failed")
        print("PASS: changed shortcut and changed/foreign registry values refused", flush=True)

        # A missing known file is permitted during retry after partial removal.
        original_uninstaller = uninstall.read_bytes()
        app.unlink()
        nested = dest / "_internal/keep-user-data.txt"
        nested.write_bytes(b"preserve nested data")
        keep.write_bytes(b"preserve me")
        subprocess.run([str(uninstall), "/S"], cwd=root, check=True, timeout=120)
        def digest(data):
            return hashlib.sha256(data).hexdigest()

        wanted = {"keep.txt": ("keep.txt", digest(b"preserve me")),
                  "_internal": ("_internal", None),
                  "_internal/keep-user-data.txt": ("_internal/keep-user-data.txt", digest(b"preserve nested data"))}
        def wait_for_uninstall(label):
            # NSIS launches a temporary child and returns from the original
            # executable before the child finishes. Deleting Uninstall.exe
            # is not the final step: marker and directories still follow.
            deadline = time.monotonic() + 30
            while True:
                # Do not open payload files for hashing while the child is
                # deleting them. The marker is removed after all owned files.
                if os.path.lexists(marker) and time.monotonic() < deadline:
                    time.sleep(0.2)
                    continue
                try:
                    remaining = inventory(dest)
                except (FileNotFoundError, PermissionError) as error:
                    # Directory enumeration can race the temporary child.
                    if time.monotonic() >= deadline:
                        raise RuntimeError(f"{label}: cannot inventory destination") from error
                else:
                    shell_left = os.path.lexists(link) or registry() is not None
                    if remaining == wanted and not shell_left:
                        break
                    if time.monotonic() >= deadline:
                        extra = sorted(remaining.keys() - wanted.keys())
                        missing = sorted(wanted.keys() - remaining.keys())
                        changed = sorted(k for k in remaining.keys() & wanted.keys()
                                         if remaining[k] != wanted[k])
                        raise RuntimeError(
                            f"{label}: extra={extra}, missing={missing}, changed={changed}, "
                            f"shell entries remain={shell_left}"
                        )
                time.sleep(0.2)

        wait_for_uninstall("Normal uninstall")
        if inventory(frozen) != original:
            raise RuntimeError("Original frozen payload changed")
        if sentinel.read_bytes() != b"external data":
            raise RuntimeError("Outside data changed")
        if os.path.lexists(link) or registry() is not None:
            raise RuntimeError("Owned shell entries were not removed")
        print("PASS: fixed-folder NSIS candidate installed exact payload and uninstalled conservatively", flush=True)

        # Model interruption after writing recovery metadata and one complete
        # payload file, before creating any shell entries. Use the actual
        # uninstaller, not a mock and not a destructive forced cleanup.
        uninstall.write_bytes(original_uninstaller)
        marker.write_bytes(original_marker)
        app.write_bytes(original_app)
        subprocess.run([str(uninstall), "/S"], cwd=root, check=True, timeout=120)
        wait_for_uninstall("Interrupted-install recovery")
        if sentinel.read_bytes() != b"external data" or inventory(frozen) != original:
            raise RuntimeError("Interrupted-install recovery changed external data")
        print("PASS: actual uninstaller recovered a modeled partial payload without shell entries", flush=True)


if __name__ == "__main__":
    main()
