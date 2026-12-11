import hashlib
import os
from pathlib import Path
import re
import stat
import subprocess
import tarfile
import tempfile
import time
import urllib.parse
import urllib.request
import zipfile
import pefile
from tools.stage_windows_runtime import inventory

# Binary hash from the upstream SourceForge download page, source hash
# from Fossies; source MD5/SHA1 also recorded by Apache Tomcat.
assets = {
    "nsis-3.13.zip": "ba63dffc4410ee89193e1cb5a41989991bd77c61068da17e3156d136b7b0b3d8",
    "nsis-3.13-src.tar.bz2": "a8ffe024602d46b6d766f9e1ce30c324ad2a24daeacd3efc2642d436a0c157ac",
}
def approved(url):
    u = urllib.parse.urlsplit(url)
    if u.scheme != "https" or not u.hostname or not (u.hostname == "sourceforge.net" or u.hostname.endswith(".sourceforge.net")) or u.username or u.password or u.port not in (None, 443):
        raise RuntimeError(f"Unexpected download origin: {url}")
class Redirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        approved(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)
opener = urllib.request.build_opener(Redirects())
def download(name, path):
    url = "https://downloads.sourceforge.net/project/nsis/NSIS%203/3.13/" + name
    approved(url)
    digest = hashlib.sha256()
    count = 0
    with opener.open(urllib.request.Request(url, headers={"User-Agent": "SpotDesk-evidence/1.0", "Accept-Encoding": "identity"}), timeout=45) as response:
        approved(response.geturl())
        with path.open("xb") as file:
            while chunk := response.read(128 * 1024):
                count += len(chunk)
                if count > 12 * 1024 * 1024:
                    raise RuntimeError("Archive exceeds limit")
                digest.update(chunk)
                file.write(chunk)
    if digest.hexdigest() != assets[name]:
        raise RuntimeError(f"SHA256 mismatch: {name}")
    print("Verified archive:", name, count, digest.hexdigest(), flush=True)

def imports(path):
    pe = pefile.PE(str(path))
    try:
        result = {entry.dll.decode("ascii").lower()
                  for attr in ("DIRECTORY_ENTRY_IMPORT", "DIRECTORY_ENTRY_DELAY_IMPORT")
                  for entry in getattr(pe, attr, [])}
        print("PE:", path.name, hex(pe.FILE_HEADER.Machine), hashlib.sha256(path.read_bytes()).hexdigest(), sorted(result), flush=True)
        return result
    finally:
        pe.close()

if os.environ.get("GITHUB_ACTIONS") != "true":
    raise RuntimeError("Disposable runner only")
with tempfile.TemporaryDirectory(prefix="spotdesk-nsis-review-", dir=os.environ["RUNNER_TEMP"]) as folder:
    root = Path(folder)
    for name in assets:
        download(name, root / name)
    with tarfile.open(root / "nsis-3.13-src.tar.bz2", "r:bz2") as source:
        names = source.getnames()
        for suffix in ("COPYING", "Source/exehead/SConscript", "Source/zlib/ZLIB.H", "Source/zlib/INFBLOCK.C", "SConstruct"):
            matches = [name for name in names if name == "nsis-3.13-src/" + suffix]
            if len(matches) != 1:
                raise RuntimeError(f"Missing exact source: {suffix}")
            member = source.getmember(matches[0])
            if not member.isfile() or member.size > 2 * 1024 * 1024:
                raise RuntimeError("Unexpected source member")
            data = source.extractfile(member).read()
            print("Source:", suffix, hashlib.sha256(data).hexdigest(), flush=True)
            if suffix == "COPYING":
                print(data.decode("utf-8", errors="replace"), flush=True)
            elif suffix in ("SConstruct", "Source/exehead/SConscript"):
                print("\n".join(line for line in data.decode("utf-8", errors="replace").splitlines()
                                if re.search(r"zlib|NODEFLIB|NOCRT|stub_|compression", line, re.I)), flush=True)
    compiler_root = root / "compiler"
    compiler_root.mkdir()
    with zipfile.ZipFile(root / "nsis-3.13.zip") as archive:
        seen = set()
        total = 0
        for member in archive.infolist():
            name = member.orig_filename.rstrip("/")
            parts = name.split("/")
            if (not name or any(not part or part in (".", "..") or not re.fullmatch(r"[A-Za-z0-9._+() @!$,-]+", part) or part.endswith((".", " ")) for part in parts)
                    or name.casefold() in seen or member.flag_bits & 1
                    or member.external_attr & 0x400
                    or stat.S_IFMT(member.external_attr >> 16) not in (0, stat.S_IFREG, stat.S_IFDIR)):
                raise RuntimeError(f"Unsafe archive member: {name!r}")
            seen.add(name.casefold())
            total += member.file_size
            if total > 48 * 1024 * 1024:
                raise RuntimeError("Unpacked archive exceeds limit")
        archive.extractall(compiler_root)
    # The upstream ZIP has both the launcher and Bin/makensis.exe.
    # Use the documented root launcher and the explicit solid Unicode stub.
    compiler = compiler_root / "nsis-3.13" / "makensis.exe"
    stub = compiler.parent / "Stubs" / "zlib_solid-x86-unicode"
    if not compiler.is_file() or not stub.is_file():
        print("Stub inventory:", [p.name for p in (compiler.parent / "Stubs").iterdir()], flush=True)
        raise RuntimeError("Expected launcher or solid Unicode stub missing")
    stub_imports = imports(stub)
    if any(re.match(r"^(?:msvcp|msvcr|vcruntime|ucrtbase|api-ms-win-crt|delphi)", name) for name in stub_imports):
        raise RuntimeError("Unexpected CRT/runtime import in selected stub")

    payload = Path(os.environ["RUNNER_TEMP"]) / "central-payload/dist/SpotDeskProbe"
    expected = inventory(payload)
    if "spotdeskprobe.exe" not in expected or not expected:
        raise RuntimeError("Missing real staged payload")

    # Generate exact per-file uninstall entries. No recursive deletion of
    # installed directories, no registry or global shortcuts in this probe.
    # This is intentionally a disposable-directory installer, not an upgrade.
    def safe_path(value):
        if not re.fullmatch(r"[A-Za-z0-9._+() @!$,-]+(?:/[A-Za-z0-9._+() @!$,-]+)*", value) or "$" in value:
            raise RuntimeError(f"Unreviewed payload path: {value!r}")
        if any(part.endswith((" ", ".")) or part in (".", "..") for part in value.split("/")):
            raise RuntimeError(f"Invalid Windows payload path: {value!r}")
        return value.replace("/", chr(92))

    files = [relative for relative, digest in expected.values() if digest is not None]
    directories = [relative for relative, digest in expected.values() if digest is None]
    if "uninstall.exe" in expected:
        raise RuntimeError("Unexpected existing uninstaller")
    # NSIS refuses any preexisting destination in this diagnostic. The
    # caller chooses a fresh fixed path; no user folder or OS is modified.
    dest = root / "installed"
    lines = [
        "CPU x86",
        "Unicode true",
        'Name "SpotDesk NSIS Diagnostic"',
        'OutFile "candidate.exe"',
        r'InstallDir "$TEMP\\SpotDesk-NSIS-Diagnostic"',
        "RequestExecutionLevel user",
        "SetCompressor /SOLID zlib",
        "Function .onInit",
        '  IfFileExists "$INSTDIR" 0 fresh',
        "  SetErrorLevel 1",
        "  Abort",
        "  fresh:",
        "FunctionEnd",
        "Section",
        '  SetOutPath "$INSTDIR"',
        '  File /r "payload\\*"',
    ]
    for relative in directories:
        lines.append('  CreateDirectory "$INSTDIR\\' + safe_path(relative) + '"')
    lines += [
        '  WriteUninstaller "$INSTDIR\\Uninstall.exe"',
        "SectionEnd",
        'Section "Uninstall"',
    ]
    for relative in files:
        lines.append('  Delete "$INSTDIR\\' + safe_path(relative) + '"')
    lines.append('  Delete "$INSTDIR\\Uninstall.exe"')
    for relative in sorted(directories, key=lambda x: (x.count("/"), x), reverse=True):
        lines.append('  RMDir "$INSTDIR\\' + safe_path(relative) + '"')
    lines += ['  RMDir "$INSTDIR"', "SectionEnd"]
    # Stage a fresh local copy so the script does not interpolate absolute
    # filenames into NSIS source. Retain the original for hash comparison.
    import shutil
    shutil.copytree(payload, root / "payload")
    (root / "candidate.nsi").write_text("\n".join(lines) + "\n", encoding="utf-8")
    subprocess.run([str(compiler), "/V2", "candidate.nsi"], cwd=root, check=True, timeout=180)
    setup = root / "candidate.exe"
    if imports(setup) != stub_imports:
        raise RuntimeError("Generated installer imports differ from reviewed stub")
    # Exercise refusal without writing into the preexisting folder.
    dest.mkdir()
    keep = dest / "keep.txt"
    keep.write_bytes(b"preserve me")
    refused = subprocess.run([str(setup), "/S", "/D=" + str(dest)], cwd=root, timeout=60)
    if refused.returncode == 0 or inventory(dest) != {"keep.txt": ("keep.txt", hashlib.sha256(b"preserve me").hexdigest())}:
        raise RuntimeError("Existing destination not preserved")
    keep.unlink()
    dest.rmdir()
    print("PASS: existing installation destination rejected without mutation", flush=True)
    subprocess.run([str(setup), "/S", "/D=" + str(dest)], cwd=root, check=True, timeout=180)
    actual = inventory(dest)
    uninstall = dest / "Uninstall.exe"
    if actual.pop("uninstall.exe", None) is None or actual != expected:
        raise RuntimeError("Installed payload differs from the reviewed staged files")
    if inventory(payload) != expected:
        raise RuntimeError("Original staged payload changed")
    if imports(uninstall) != stub_imports:
        raise RuntimeError("Generated uninstaller imports differ from reviewed stub")
    print("PASS: installed", len(expected), "exact staged entries; no local MSVC runtime", flush=True)
    env = os.environ.copy()
    windows = Path(os.environ["SystemRoot"])
    env["PATH"] = os.pathsep.join(map(str, (windows / "System32", windows)))
    env.pop("SPOTDESK_MANAGED_BIN", None)
    env["RAPIDFUZZ_IMPLEMENTATION"] = "cpp"
    finished = subprocess.run([str(dest / "SpotDeskProbe.exe"), "--smoke"], cwd=root,
                              env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=120)
    print(finished.stdout.decode("utf-8", errors="replace"), flush=True)
    print(finished.stderr.decode("utf-8", errors="replace"), flush=True)
    finished.check_returncode()
    for evidence in (b"retained Qt image formats", b"Protected download and verification worker dispatch OK",
                     b"actual frozen GUI uses System32 MSVC runtime"):
        if evidence not in finished.stdout:
            raise RuntimeError("Missing installed application smoke evidence")
    nested = dest / "_internal" / "keep-user-data.txt"
    nested.write_bytes(b"preserve nested data")
    keep.write_bytes(b"preserve me")
    subprocess.run([str(uninstall), "/S"], cwd=root, check=True, timeout=120)
    deadline = time.monotonic() + 30
    while (dest / "SpotDeskProbe.exe").exists() or uninstall.exists():
        if time.monotonic() >= deadline:
            raise RuntimeError("Uninstall not completed")
        time.sleep(0.2)
    remaining = inventory(dest)
    wanted = {"keep.txt": ("keep.txt", hashlib.sha256(b"preserve me").hexdigest()),
              "_internal": ("_internal", None),
              "_internal/keep-user-data.txt": ("_internal/keep-user-data.txt", hashlib.sha256(b"preserve nested data").hexdigest())}
    if remaining != wanted:
        raise RuntimeError("Unexpected files after uninstall: " + repr(remaining))
    if inventory(payload) != expected:
        raise RuntimeError("Original payload changed during uninstall")
    print("PASS: installed real x64 SpotDesk, guarded GUI/worker smoke, exact-file uninstall preserved unrelated data", flush=True)

