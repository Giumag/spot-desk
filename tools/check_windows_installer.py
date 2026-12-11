"""Disposable Windows CI test of the actual installer; never a release."""
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile
import time

from tools.build_windows_installer import compile_candidate, imports, marker_bytes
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
    with tempfile.TemporaryDirectory(prefix="spotdesk-installer-test-", dir=os.environ["RUNNER_TEMP"]) as folder:
        root = Path(folder)
        setup = root / "SpotDesk-Setup-Candidate.exe"
        compile_candidate(frozen, setup)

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
        run_setup()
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

        # A missing known file is permitted during retry after partial removal.
        app.unlink()
        nested = dest / "_internal/keep-user-data.txt"
        nested.write_bytes(b"preserve nested data")
        keep.write_bytes(b"preserve me")
        subprocess.run([str(uninstall), "/S"], cwd=root, check=True, timeout=120)
        deadline = time.monotonic() + 30
        while uninstall.exists():
            if time.monotonic() >= deadline:
                raise RuntimeError("Uninstall not completed")
            time.sleep(0.2)

        def digest(data):
            return hashlib.sha256(data).hexdigest()

        wanted = {"keep.txt": ("keep.txt", digest(b"preserve me")),
                  "_internal": ("_internal", None),
                  "_internal/keep-user-data.txt": ("_internal/keep-user-data.txt", digest(b"preserve nested data"))}
        if inventory(dest) != wanted or inventory(frozen) != original:
            raise RuntimeError("Uninstall or original payload verification failed")
        if sentinel.read_bytes() != b"external data":
            raise RuntimeError("Outside data changed")
        print("PASS: fixed-folder NSIS candidate installed exact payload and uninstalled conservatively", flush=True)


if __name__ == "__main__":
    main()
