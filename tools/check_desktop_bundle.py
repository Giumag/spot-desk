"""Verify the actual non-fixture desktop package on a native runner."""
import os
from pathlib import Path
import plistlib
import struct
import subprocess
import sys


def check_windows_icon(binary):
    import pefile

    with pefile.PE(str(binary)) as pe:
        resources = {entry.id: entry for entry in pe.DIRECTORY_ENTRY_RESOURCE.entries}
        images = resources[pefile.RESOURCE_TYPE["RT_ICON"]].directory.entries
        groups = resources[pefile.RESOURCE_TYPE["RT_GROUP_ICON"]].directory.entries
        if not images or not groups:
            raise RuntimeError("Missing embedded Windows icon resources")
        image_ids = {entry.id for entry in images}
        sizes = set()
        for group in groups:
            for language in group.directory.entries:
                item = language.data.struct
                data = pe.get_data(item.OffsetToData, item.Size)
                reserved, kind, count = struct.unpack_from("<HHH", data)
                if reserved or kind != 1 or not count or len(data) != 6 + 14 * count:
                    raise RuntimeError("Invalid Windows icon group")
                for index in range(count):
                    width, height, _, _, _, _, length, image_id = struct.unpack_from(
                        "<BBBBHHIH", data, 6 + 14 * index)
                    if image_id not in image_ids or not length:
                        raise RuntimeError("Unresolved Windows icon image")
                    sizes.add((width or 256, height or 256))
        if not {(16, 16), (32, 32), (256, 256)} <= sizes:
            raise RuntimeError(f"Missing expected icon dimensions: {sizes}")
        print("PASS: embedded Windows icon group sizes:", sorted(sizes), flush=True)


def check_macos_icon(bundle, info):
    name = info["CFBundleIconFile"]
    if not isinstance(name, str) or not name or Path(name).name != name:
        raise RuntimeError("Invalid macOS icon resource name")
    path = bundle / "Contents/Resources" / name
    if not path.suffix:
        path = path.with_suffix(".icns")
    data = path.read_bytes()
    if len(data) < 8 or data[:4] != b"icns" or struct.unpack_from(">I", data, 4)[0] != len(data):
        raise RuntimeError("Invalid macOS icon resource")
    print("PASS: macOS bundle icon resource:", path.name, flush=True)


def main():
    dist = Path("dist").resolve()
    env = os.environ.copy()
    env.pop("SPOTDESK_MANAGED_BIN", None)
    if sys.platform == "win32":
        binary = dist / "SpotDeskProbe/SpotDeskProbe.exe"
        with binary.open("rb") as file:
            file.seek(0x3c)
            offset = struct.unpack("<I", file.read(4))[0]
            file.seek(offset)
            assert file.read(4) == b"PE\0\0"
            assert struct.unpack("<H", file.read(2))[0] == 0x8664
            file.seek(offset + 24 + 68)
            assert struct.unpack("<H", file.read(2))[0] == 2, "Expected GUI subsystem"
        check_windows_icon(binary)
        windows = Path(os.environ["SystemRoot"])
        paths = (windows / "System32", windows)
        # A conflicting inherited setting must not select excluded native modules.
        env["RAPIDFUZZ_IMPLEMENTATION"] = "cpp"
        print("PASS: native x64 Windows GUI subsystem.", flush=True)
    elif sys.platform == "darwin":
        bundle = dist / "SpotDeskProbe.app"
        with (bundle / "Contents/Info.plist").open("rb") as file:
            info = plistlib.load(file)
        assert info["CFBundlePackageType"] == "APPL"
        assert info["CFBundleIdentifier"] == "io.github.giumag.spotdesk"
        check_macos_icon(bundle, info)
        binary = bundle / "Contents/MacOS" / info["CFBundleExecutable"]
        subprocess.run(["/usr/bin/codesign", "--verify", "--deep", "--strict", str(bundle)],
                       check=True, timeout=120)
        architectures = subprocess.check_output(["/usr/bin/lipo", str(binary), "-archs"], text=True).split()
        if architectures != ["arm64"]:
            raise RuntimeError(f"Unexpected executable architectures: {architectures}")
        print("Verified architecture:", architectures[0], flush=True)
        paths = tuple(Path(p) for p in ("/usr/bin", "/bin", "/usr/sbin", "/sbin"))
        print("PASS: macOS ARM64 app, local code signature (not notarization).", flush=True)
        physical = [p for p in bundle.rglob("*") if p.is_file() and not p.is_symlink()]
        if any("_imagingft" in p.name.lower() for p in physical):
            raise RuntimeError("Excluded Pillow extension present in app bundle")
        print("Actual app bytes:", sum(p.stat().st_size for p in physical), flush=True)
    else:
        raise RuntimeError("Unsupported native target")
    env["PATH"] = os.pathsep.join(map(str, paths))
    completed = subprocess.run([str(binary.resolve(strict=True)), "--smoke"],
                               cwd=os.environ["RUNNER_TEMP"], env=env,
                               stdin=subprocess.DEVNULL, capture_output=True,
                               timeout=120)
    print(completed.stdout.decode("utf-8", errors="replace"), flush=True)
    print(completed.stderr.decode("utf-8", errors="replace"), flush=True)
    completed.check_returncode()
    for expected in (b"imports OK", b"Preview worker dispatch OK",
                     b"Protected download and verification worker dispatch OK"):
        if expected not in completed.stdout:
            raise RuntimeError("Missing application smoke evidence")
    if sys.platform == "win32" and b"actual frozen upstream scorer uses Python RapidFuzz" not in completed.stdout:
        raise RuntimeError("Missing frozen Windows Python scorer evidence")
    print("PASS: actual application entry and guarded worker IPC; no fixture dispatch.", flush=True)


if __name__ == "__main__":
    main()
