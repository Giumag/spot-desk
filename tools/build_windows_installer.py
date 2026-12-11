"""Build the gated Windows NSIS candidate from a reviewed frozen payload."""
import hashlib
import os
from pathlib import Path
import re
import stat
import subprocess
import tarfile
import tempfile
import urllib.parse
import urllib.request
import zipfile
from tools.stage_windows_runtime import inventory, stage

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
    import pefile

    pe = pefile.PE(str(path))
    try:
        result = {entry.dll.decode("ascii").lower()
                  for attr in ("DIRECTORY_ENTRY_IMPORT", "DIRECTORY_ENTRY_DELAY_IMPORT")
                  for entry in getattr(pe, attr, [])}
        print("PE:", path.name, hex(pe.FILE_HEADER.Machine), hashlib.sha256(path.read_bytes()).hexdigest(), sorted(result), flush=True)
        return result
    finally:
        pe.close()


import argparse
import shutil

ROOT = r"$LOCALAPPDATA\Programs\SpotDesk"
RUNTIME_URL = "https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist"
MINIMUM = "14.51.36247.0"
NSIS_NOTICE_HASH = "388357c1215ff403c5ebde3a5ecd273e68f8b79a579996775245d1ee65442aba"
REQUIRED = ("msvcp140.dll", "msvcp140_1.dll", "msvcp140_2.dll",
            "vcruntime140.dll", "vcruntime140_1.dll")

# Native x64 PowerShell, fixed commands only, no execution policy override.
REGISTRY_CHECK = (
    r"$r=Get-ItemProperty -LiteralPath 'HKLM:\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64';"
    "if($env:PROCESSOR_ARCHITECTURE -ne 'AMD64' -or $r.Installed -ne 1 -or "
    "[version]($r.Version -replace '^v','') -lt [version]'" + MINIMUM +
    "'){throw 'Runtime registration invalid'}"
)
FILES_CHECK = (
    r"$env:PSModulePath=$PSHOME+'\Modules';"
    "Import-Module Microsoft.PowerShell.Security;"
    "foreach($n in '" + "','".join(REQUIRED) + "')"
    "{$p=Join-Path ([Environment]::SystemDirectory) $n;"
    "$f=Get-Item -LiteralPath $p;"
    "$b=[IO.File]::ReadAllBytes($p);$o=[BitConverter]::ToInt32($b,60);"
    "$s=Get-AuthenticodeSignature -LiteralPath $p;"
    "if(($f.Attributes -band 1024) -or [BitConverter]::ToUInt16($b,0) -ne 23117 "
    "-or [BitConverter]::ToUInt32($b,$o) -ne 17744 "
    "-or [BitConverter]::ToUInt16($b,$o+4) -ne 34404 "
    "-or [version]($f.VersionInfo.FileVersion -replace ' .*','') -lt [version]'" + MINIMUM +
    "' -or $s.Status -ne 'Valid' -or $s.SignerCertificate.Subject -notmatch "
    r"'(?:^|,\s*)O=Microsoft Corporation(?:,|$)'){throw 'Runtime file invalid'}}"
)
# Walk from the volume root down, refusing redirected ancestors before
# enumerating any child. Reject any existing destination, including files.
APP_PATH = r"$p=Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'Programs\SpotDesk';"
DIRECTORY_CHECK = (
    "$a=@();$d=[IO.DirectoryInfo]$p;while($d){$a+=,$d;$d=$d.Parent};"
    "[array]::Reverse($a);$found=$true;foreach($d in $a){"
    "if(-not $found){break};if($d.Parent){"
    "$e=Get-ChildItem -LiteralPath $d.Parent.FullName -Force | Where-Object {$_.Name -eq $d.Name};"
    "if(-not $e){$found=$false;break};"
    "if(($e.Attributes -band 1024) -or -not $e.PSIsContainer){throw 'Unsafe path'}}};"
)
PATH_PREFIX = APP_PATH + DIRECTORY_CHECK
FRESH_CHECK = PATH_PREFIX + "if($found){throw 'Existing destination'}"
PRESENT_CHECK = PATH_PREFIX + "if(-not $found){throw 'Missing destination'}"
UNINSTALL_CHECK = (
    r"$p=Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'Programs\SpotDesk';"
    "$q=[Collections.Queue]::new();$q.Enqueue($p);while($q.Count){"
    "foreach($e in (Get-ChildItem -LiteralPath ($q.Dequeue()) -Force)){"
    "if($e.Attributes -band 1024){throw 'Redirected entry'};"
    "if($e.PSIsContainer){$q.Enqueue($e.FullName)}}}"
)

# Use the native current-user Programs folder, never a global shortcut.
# Refuse redirected ancestors and existing entries, including empty keys.
SHELL_FOLDER = "$p=[Environment]::GetFolderPath('Programs');if(-not $p){throw 'Missing Programs folder'};"
SHELL_PATH_CHECK = SHELL_FOLDER + DIRECTORY_CHECK + "if(-not $found){throw 'Missing Programs folder'}"
SHELL_LINK = SHELL_FOLDER + " $l=Join-Path $p 'SpotDesk.lnk';"
SHELL_ENTRY = SHELL_LINK + "$e=Get-ChildItem -LiteralPath $p -Force|Where-Object {$_.Name -eq 'SpotDesk.lnk'};"
SHELL_KEY = r"$k='Software\Microsoft\Windows\CurrentVersion\Uninstall\SpotDesk';$h=[Microsoft.Win32.Registry]::CurrentUser;"
SHELL_FRESH_CHECK = SHELL_ENTRY + SHELL_KEY + "if($e -or $h.OpenSubKey($k)){throw 'Existing shell entry'}"
# Read the actual link bytes, with a size bound and no redirected files.
LINK_HASH = (
    "if($e.PSIsContainer -or ($e.Attributes -band 1024) -or $e.Length -gt 1048576){throw 'Unsafe shortcut'};"
    "$d=[IO.File]::Open($l,'Open','Read','None');"
    "try{$b=[BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash($d)).Replace('-','')}finally{$d.Dispose()};"
)


def shell_values(entries):
    owner = hashlib.sha256(marker_bytes(entries)).hexdigest()
    return (
        r"$a=Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'Programs\SpotDesk';"
        r"$v=@{DisplayName='SpotDesk';InstallLocation=$a;UninstallString=('{0}{1}\Uninstall.exe{0}' -f [char]34,$a);"
        "SpotDeskOwner='" + owner + "'};"
    )


def shell_register(entries):
    return (
        SHELL_KEY + shell_values(entries) +
        "if($h.OpenSubKey($k)){throw 'Shell registration collision'};"
        "$r=$h.CreateSubKey($k);"
        "try{foreach($n in $v.Keys){$r.SetValue($n,$v[$n],'String')}}finally{$r.Dispose()}"
    )


SHELL_RECORD_LINK = (
    SHELL_ENTRY + SHELL_KEY +
    "if(-not $e){throw 'Missing shortcut'};" + LINK_HASH +
    "$r=$h.OpenSubKey($k,$true);if(-not $r){throw 'Missing registration'};"
    "try{$r.SetValue('SpotDeskLinkSHA256',$b,'String')}finally{$r.Dispose()}"
)


def shell_registry_check(entries):
    return (
        SHELL_KEY + shell_values(entries) +
        "$r=$h.OpenSubKey($k);if($r){try{"
        "if($r.SubKeyCount -or $r.ValueCount -ne 5 -or $r.GetValueKind('SpotDeskLinkSHA256') -ne 'String' -or $r.GetValue('SpotDeskLinkSHA256') -notmatch '^[A-Fa-f0-9]{64}
    if any(c in code for c in ('"', chr(96), '\n', '\r')):
        raise ValueError("Unexpected PowerShell quoting")
    command = (r'"$WINDIR\Sysnative\WindowsPowerShell\v1.0\powershell.exe" '
               '-NoLogo -NoProfile -NonInteractive -WindowStyle Hidden -Command "') + (
        "& {$ErrorActionPreference='Stop';try{" + code +
        ";exit 0}catch{exit 1}}"
    ).replace("$", "$$") + '"'
    if len(command) >= 1000:
        raise ValueError("Command exceeds reviewed NSIS string budget")
    return "  ExecWait " + chr(96) + command + chr(96) + " $0"

def safe_path(value):
    if not re.fullmatch(r"[A-Za-z0-9._+() @!,-]+(?:/[A-Za-z0-9._+() @!,-]+)*", value):
        raise ValueError(f"Unreviewed payload path: {value!r}")
    for part in value.split("/"):
        if part in (".", "..") or part.endswith((" ", ".")):
            raise ValueError(f"Invalid Windows payload path: {value!r}")
        if part.split(".")[0].upper() in (
            {"CON", "PRN", "AUX", "NUL"} |
            {f"{kind}{i}" for kind in ("COM", "LPT") for i in range(1, 10)}
        ):
            raise ValueError(f"Reserved Windows name: {value!r}")
    return value.replace("/", chr(92))

def marker_bytes(entries):
    """Exact build-specific ownership inventory, not an editable file list."""
    records = [(safe_path(p), digest) for p, digest in entries.values()
               if digest is not None]
    records.append(("NSIS-COPYING.txt", NSIS_NOTICE_HASH))
    for _, digest in records:
        if not re.fullmatch(r"[a-f0-9]{64}", digest):
            raise ValueError("Invalid payload digest")
    return "".join(f"{digest} {path}\n" for path, digest in sorted(records)).encode("ascii")


def ownership_check(entries):
    expected = hashlib.sha256(marker_bytes(entries)).hexdigest()
    # Read each existing known file exclusively, before any deletion. Missing
    # files are allowed so a partially completed uninstall can be retried.
    return (
        r"$env:PSModulePath=$PSHOME+'\Modules';"
        "Import-Module Microsoft.PowerShell.Utility;"
        r"$p=Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'Programs\SpotDesk';"
        "function Get-SpotDeskDigest($n){"
        "$f=[IO.File]::Open($n,'Open','Read','None');"
        "try{(Get-FileHash -InputStream $f -Algorithm SHA256).Hash}finally{$f.Dispose()}};"
        "$m=Join-Path $p 'SpotDesk.install-marker';"
        "if((Get-SpotDeskDigest $m) -ne '" + expected + "'){throw 'Invalid ownership marker'};"
        "foreach($line in (Get-Content -LiteralPath $m)){"
        "$parts=$line -split ' ',2;$n=Join-Path $p $parts[1];"
        "if((Test-Path -LiteralPath $n) -and (Get-SpotDeskDigest $n) -ne $parts[0])"
        "{throw 'Changed program file'}}"
    )


def render_script(entries):
    if "spotdeskprobe.exe" not in entries or entries["spotdeskprobe.exe"][1] is None:
        raise ValueError("Missing frozen application")
    reserved = {"uninstall.exe", "spotdesk.install-marker", "nsis-copying.txt"}
    if reserved & entries.keys():
        raise ValueError("Installer name collision")
    files = [safe_path(p) for p, digest in entries.values() if digest is not None]
    dirs = [safe_path(p) for p, digest in entries.values() if digest is None]
    lines = [
        "CPU x86", "Unicode true", 'Name "SpotDesk"',
        'OutFile "SpotDesk-Setup-Candidate.exe"',
        f'InstallDir "{ROOT}"',
        "RequestExecutionLevel user", "SetCompressor /SOLID zlib",
        "Page instfiles", "UninstPage uninstConfirm", "UninstPage instfiles",
        "Function .onInit", "  SetShellVarContext current",
        f'  StrCmp $INSTDIR "{ROOT}" +3',
        "  SetErrorLevel 1", "  Abort",
        "  ClearErrors", ps_command(REGISTRY_CHECK), "  IfErrors runtime_missing",
        "  StrCmp $0 0 +2", "  Goto runtime_missing",
        "  ClearErrors", ps_command(FILES_CHECK), "  IfErrors runtime_missing",
        "  StrCmp $0 0 +2", "  Goto runtime_missing",
        "  ClearErrors", ps_command(FRESH_CHECK), "  IfErrors unsafe",
        "  StrCmp $0 0 +2", "  Goto unsafe",
        "  ClearErrors", ps_command(SHELL_PATH_CHECK), "  IfErrors unsafe",
        "  StrCmp $0 0 +2", "  Goto unsafe",
        "  ClearErrors", ps_command(SHELL_FRESH_CHECK), "  IfErrors unsafe",
        "  StrCmp $0 0 safe", "  unsafe:",
        '  MessageBox MB_OK|MB_ICONSTOP "Installation folder or shell entry already exists or is unsafe. If this is a previous SpotDesk installation, uninstall it before retrying. No files changed." /SD IDOK',
        "  SetErrorLevel 1", "  Abort", "  safe:",
        '  MessageBox MB_OKCANCEL|MB_ICONQUESTION "Install SpotDesk for the current user?" /SD IDOK IDOK +2',
        "  Abort", "  Return",
        "  runtime_missing:",
        '  IfSilent runtime_abort',
        '  MessageBox MB_YESNO|MB_ICONEXCLAMATION "Microsoft Visual C++ x64 runtime is missing, invalid, or could not be verified. Open the official Microsoft download page?" IDNO runtime_abort',
        f'  ExecShell "open" "{RUNTIME_URL}"',
        "  runtime_abort:", "  SetErrorLevel 1", "  Abort", "FunctionEnd",
        "Section", "  ClearErrors", ps_command(FRESH_CHECK), "  IfErrors unsafe_section",
        "  StrCmp $0 0 +2", "  Goto unsafe_section",
        "  ClearErrors", ps_command(SHELL_PATH_CHECK), "  IfErrors unsafe_section",
        "  StrCmp $0 0 +2", "  Goto unsafe_section",
        "  ClearErrors", ps_command(SHELL_FRESH_CHECK), "  IfErrors unsafe_section",
        "  StrCmp $0 0 safe_section", "  unsafe_section:",
        "  SetErrorLevel 1", "  Abort", "  safe_section:",
        "  ClearErrors", '  SetOutPath "$INSTDIR"', "  IfErrors install_failed",
        "  SetOverwrite off",
        # Make recovery possible before extracting the application payload.
        r'  WriteUninstaller "$INSTDIR\Uninstall.exe"', "  IfErrors install_failed",
        '  File "SpotDesk.install-marker"', "  IfErrors install_failed",
        r'  File /r "payload\*"', "  IfErrors install_failed",
    ]
    for p in dirs:
        lines.extend(['  CreateDirectory "$INSTDIR\\' + p + '"', "  IfErrors install_failed"])
    lines += [
        '  File "NSIS-COPYING.txt"', "  IfErrors install_failed",
        # Check again immediately before creating any shell entries.
        "  ClearErrors", ps_command(SHELL_PATH_CHECK), "  IfErrors install_failed",
        "  StrCmp $0 0 +2", "  Goto install_failed",
        "  ClearErrors", ps_command(SHELL_FRESH_CHECK), "  IfErrors install_failed",
        "  StrCmp $0 0 +2", "  Goto install_failed",
        "  ClearErrors", ps_command(shell_register(entries)), "  IfErrors install_failed",
        "  StrCmp $0 0 +2", "  Goto install_failed",
        r'  CreateShortCut "$SMPROGRAMS\SpotDesk.lnk" "$INSTDIR\SpotDeskProbe.exe"',
        "  IfErrors install_failed",
        "  ClearErrors", ps_command(SHELL_RECORD_LINK), "  IfErrors install_failed",
        "  StrCmp $0 0 +2", "  Goto install_failed",
        "  Goto install_done", "  install_failed:",
        '  MessageBox MB_OK|MB_ICONSTOP "Installation incomplete. If Uninstall.exe is available, try it before reinstalling. Changed files or unsafe entries require inspection. Do not delete unrelated files." /SD IDOK',
        "  SetErrorLevel 1", "  Abort", "  install_done:",
        "SectionEnd", "Function un.onInit", "  SetShellVarContext current",
        f'  StrCmp $INSTDIR "{ROOT}" +3', "  SetErrorLevel 1", "  Abort",
        "  ClearErrors", ps_command(PRESENT_CHECK), "  IfErrors unsafe",
        "  StrCmp $0 0 +2", "  Goto unsafe",
        "  ClearErrors", ps_command(UNINSTALL_CHECK), "  IfErrors unsafe",
        "  StrCmp $0 0 safe", "  unsafe:",
        '  MessageBox MB_OK|MB_ICONSTOP "Installation folder could not be verified. No files changed." /SD IDOK',
        "  SetErrorLevel 1", "  Abort", "  safe:", "FunctionEnd",
        'Section "Uninstall"', "  ClearErrors", ps_command(PRESENT_CHECK),
        "  IfErrors unsafe_section", "  StrCmp $0 0 +2", "  Goto unsafe_section",
        "  ClearErrors", ps_command(UNINSTALL_CHECK),
        "  IfErrors unsafe_section", "  StrCmp $0 0 +2", "  Goto unsafe_section",
        "  ClearErrors", ps_command(ownership_check(entries)),
        "  IfErrors unsafe_section", "  StrCmp $0 0 +2", "  Goto unsafe_section",
        "  ClearErrors", ps_command(SHELL_PATH_CHECK), "  IfErrors unsafe_section",
        "  StrCmp $0 0 +2", "  Goto unsafe_section",
        "  ClearErrors", ps_command(shell_registry_check(entries)), "  IfErrors unsafe_section",
        "  StrCmp $0 0 +2", "  Goto unsafe_section",
        "  ClearErrors", ps_command(SHELL_LINK_CHECK), "  IfErrors unsafe_section",
        "  StrCmp $0 0 safe_section",
        "  unsafe_section:",
        '  MessageBox MB_OK|MB_ICONSTOP "Program files or shell entries are changed, locked, or unsafe. No files removed. Close SpotDesk and retry, or inspect the installation folder." /SD IDOK',
        "  SetErrorLevel 1", "  Abort", "  safe_section:",
    ]
    lines.append("  ClearErrors")
    lines.extend('  Delete "$INSTDIR\\' + p + '"' for p in files)
    lines += ["  IfErrors uninstall_failed"]
    lines += [r'  Delete "$SMPROGRAMS\SpotDesk.lnk"', "  IfErrors uninstall_failed",
              "  ClearErrors", ps_command(SHELL_REMOVE_REGISTRY), "  IfErrors uninstall_failed",
              "  StrCmp $0 0 +2", "  Goto uninstall_failed"]
    lines += [r'  Delete "$INSTDIR\NSIS-COPYING.txt"', "  IfErrors uninstall_failed",
              r'  Delete "$INSTDIR\Uninstall.exe"', "  IfErrors uninstall_failed",
              r'  Delete "$INSTDIR\SpotDesk.install-marker"', "  IfErrors uninstall_failed"]
    lines.extend('  RMDir "$INSTDIR\\' + p + '"' for p in
                 sorted(dirs, key=lambda x: (x.count(chr(92)), x), reverse=True))
    lines += ['  RMDir "$INSTDIR"', "  Goto uninstall_done", "  uninstall_failed:",
              '  MessageBox MB_OK|MB_ICONSTOP "Uninstall incomplete. Close SpotDesk and retry if the uninstaller remains available; otherwise inspect the folder." /SD IDOK',
              "  SetErrorLevel 1", "  Abort", "  uninstall_done:", "SectionEnd"]
    return "\n".join(lines) + "\n"

def compile_candidate(frozen, output):
    if os.name != "nt":
        raise RuntimeError("Native Windows build required")
    if os.path.lexists(output):
        raise FileExistsError(output)
    with tempfile.TemporaryDirectory(prefix="spotdesk-nsis-") as directory:
        root = Path(directory)
        staged = root / "payload"
        expected = stage(frozen, staged)
        for name in assets:
            download(name, root / name)
        with tarfile.open(root / "nsis-3.13-src.tar.bz2", "r:bz2") as source:
            member = source.getmember("nsis-3.13-src/COPYING")
            if not member.isfile() or member.size > 200000:
                raise RuntimeError("Unexpected NSIS notice file")
            data = source.extractfile(member).read()
            if hashlib.sha256(data).hexdigest() != NSIS_NOTICE_HASH:
                raise RuntimeError("NSIS notice identity mismatch")
            (root / "NSIS-COPYING.txt").write_bytes(data)
        (root / "SpotDesk.install-marker").write_bytes(marker_bytes(expected))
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
        if hashlib.sha256(stub.read_bytes()).hexdigest() != "5c376c4b417d81cb17fcb576471b64abb49d6d99ef75699d4968d803ea5d5f4e":
            raise RuntimeError("Unexpected NSIS stub identity")
        stub_imports = imports(stub)
        if any(re.match(r"^(?:msvcp|msvcr|vcruntime|ucrtbase|api-ms-win-crt|delphi)", name) for name in stub_imports):
            raise RuntimeError("Unexpected CRT/runtime import in selected stub")


        (root / "candidate.nsi").write_text(render_script(expected), encoding="utf-8")
        subprocess.run([str(compiler), "/V2", "candidate.nsi"], cwd=root,
                       check=True, timeout=180)
        setup = root / "SpotDesk-Setup-Candidate.exe"
        if imports(setup) != stub_imports or inventory(staged) != expected:
            raise RuntimeError("Installer imports or staged payload changed")
        with output.open("xb") as file, setup.open("rb") as source:
            shutil.copyfileobj(source, file)
        print("Candidate:", output.name, output.stat().st_size,
              hashlib.sha256(output.read_bytes()).hexdigest())

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("frozen", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    compile_candidate(args.frozen, args.output)

if __name__ == "__main__":
    main()
){throw 'Foreign registry data'};"
        "foreach($n in $v.Keys){if($r.GetValueKind($n) -ne 'String' -or $r.GetValue($n) -cne $v[$n]){throw 'Changed registration'}}"
        "}finally{$r.Dispose()}}"
    )


SHELL_LINK_CHECK = (
    SHELL_ENTRY + SHELL_KEY +
    "if($e){$r=$h.OpenSubKey($k);if(-not $r){throw 'Unowned shortcut'};"
    "try{" + LINK_HASH +
    "if($r.GetValue('SpotDeskLinkSHA256') -ne $b){throw 'Changed shortcut'}}finally{$r.Dispose()}}"
)
# Registry preflight checks ownership before any deletion. Do not recurse.
SHELL_REMOVE_REGISTRY = (
    SHELL_KEY +
    "$r=$h.OpenSubKey($k,$true);if($r){try{"
    "foreach($n in 'DisplayName','InstallLocation','UninstallString','SpotDeskOwner','SpotDeskLinkSHA256'){$r.DeleteValue($n,$false)};"
    "$empty=($r.ValueCount -eq 0 -and $r.SubKeyCount -eq 0)"
    "}finally{$r.Dispose()};if($empty){$h.DeleteSubKey($k,$false)}}"
)


def ps_command(code):
    if any(c in code for c in ('"', chr(96), '\n', '\r')):
        raise ValueError("Unexpected PowerShell quoting")
    command = (r'"$WINDIR\Sysnative\WindowsPowerShell\v1.0\powershell.exe" '
               '-NoLogo -NoProfile -NonInteractive -WindowStyle Hidden -Command "') + (
        "& {$ErrorActionPreference='Stop';try{" + code +
        ";exit 0}catch{exit 1}}"
    ).replace("$", "$$") + '"'
    if len(command) >= 1000:
        raise ValueError("Command exceeds reviewed NSIS string budget")
    return "  ExecWait " + chr(96) + command + chr(96) + " $0"

def safe_path(value):
    if not re.fullmatch(r"[A-Za-z0-9._+() @!,-]+(?:/[A-Za-z0-9._+() @!,-]+)*", value):
        raise ValueError(f"Unreviewed payload path: {value!r}")
    for part in value.split("/"):
        if part in (".", "..") or part.endswith((" ", ".")):
            raise ValueError(f"Invalid Windows payload path: {value!r}")
        if part.split(".")[0].upper() in (
            {"CON", "PRN", "AUX", "NUL"} |
            {f"{kind}{i}" for kind in ("COM", "LPT") for i in range(1, 10)}
        ):
            raise ValueError(f"Reserved Windows name: {value!r}")
    return value.replace("/", chr(92))

def marker_bytes(entries):
    """Exact build-specific ownership inventory, not an editable file list."""
    records = [(safe_path(p), digest) for p, digest in entries.values()
               if digest is not None]
    records.append(("NSIS-COPYING.txt", NSIS_NOTICE_HASH))
    for _, digest in records:
        if not re.fullmatch(r"[a-f0-9]{64}", digest):
            raise ValueError("Invalid payload digest")
    return "".join(f"{digest} {path}\n" for path, digest in sorted(records)).encode("ascii")


def ownership_check(entries):
    expected = hashlib.sha256(marker_bytes(entries)).hexdigest()
    # Read each existing known file exclusively, before any deletion. Missing
    # files are allowed so a partially completed uninstall can be retried.
    return (
        r"$env:PSModulePath=$PSHOME+'\Modules';"
        "Import-Module Microsoft.PowerShell.Utility;"
        r"$p=Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'Programs\SpotDesk';"
        "function Get-SpotDeskDigest($n){"
        "$f=[IO.File]::Open($n,'Open','Read','None');"
        "try{(Get-FileHash -InputStream $f -Algorithm SHA256).Hash}finally{$f.Dispose()}};"
        "$m=Join-Path $p 'SpotDesk.install-marker';"
        "if((Get-SpotDeskDigest $m) -ne '" + expected + "'){throw 'Invalid ownership marker'};"
        "foreach($line in (Get-Content -LiteralPath $m)){"
        "$parts=$line -split ' ',2;$n=Join-Path $p $parts[1];"
        "if((Test-Path -LiteralPath $n) -and (Get-SpotDeskDigest $n) -ne $parts[0])"
        "{throw 'Changed program file'}}"
    )


def render_script(entries):
    if "spotdeskprobe.exe" not in entries or entries["spotdeskprobe.exe"][1] is None:
        raise ValueError("Missing frozen application")
    reserved = {"uninstall.exe", "spotdesk.install-marker", "nsis-copying.txt"}
    if reserved & entries.keys():
        raise ValueError("Installer name collision")
    files = [safe_path(p) for p, digest in entries.values() if digest is not None]
    dirs = [safe_path(p) for p, digest in entries.values() if digest is None]
    lines = [
        "CPU x86", "Unicode true", 'Name "SpotDesk"',
        'OutFile "SpotDesk-Setup-Candidate.exe"',
        f'InstallDir "{ROOT}"',
        "RequestExecutionLevel user", "SetCompressor /SOLID zlib",
        "Page instfiles", "UninstPage uninstConfirm", "UninstPage instfiles",
        "Function .onInit", "  SetShellVarContext current",
        f'  StrCmp $INSTDIR "{ROOT}" +3',
        "  SetErrorLevel 1", "  Abort",
        "  ClearErrors", ps_command(REGISTRY_CHECK), "  IfErrors runtime_missing",
        "  StrCmp $0 0 +2", "  Goto runtime_missing",
        "  ClearErrors", ps_command(FILES_CHECK), "  IfErrors runtime_missing",
        "  StrCmp $0 0 +2", "  Goto runtime_missing",
        "  ClearErrors", ps_command(FRESH_CHECK), "  IfErrors unsafe",
        "  StrCmp $0 0 safe", "  unsafe:",
        '  MessageBox MB_OK|MB_ICONSTOP "Installation folder already exists or is unsafe. If this is a previous SpotDesk installation, uninstall it before retrying. No files changed." /SD IDOK',
        "  SetErrorLevel 1", "  Abort", "  safe:",
        '  MessageBox MB_OKCANCEL|MB_ICONQUESTION "Install SpotDesk for the current user?" /SD IDOK IDOK +2',
        "  Abort", "  Return",
        "  runtime_missing:",
        '  IfSilent runtime_abort',
        '  MessageBox MB_YESNO|MB_ICONEXCLAMATION "Microsoft Visual C++ x64 runtime is missing, invalid, or could not be verified. Open the official Microsoft download page?" IDNO runtime_abort',
        f'  ExecShell "open" "{RUNTIME_URL}"',
        "  runtime_abort:", "  SetErrorLevel 1", "  Abort", "FunctionEnd",
        "Section", "  ClearErrors", ps_command(FRESH_CHECK), "  IfErrors unsafe_section",
        "  StrCmp $0 0 safe_section", "  unsafe_section:",
        "  SetErrorLevel 1", "  Abort", "  safe_section:",
        "  ClearErrors", '  SetOutPath "$INSTDIR"', "  IfErrors install_failed",
        "  SetOverwrite off", r'  File /r "payload\*"', "  IfErrors install_failed",
    ]
    for p in dirs:
        lines.extend(['  CreateDirectory "$INSTDIR\\' + p + '"', "  IfErrors install_failed"])
    lines += [
        '  File "NSIS-COPYING.txt"', "  IfErrors install_failed",
        r'  WriteUninstaller "$INSTDIR\Uninstall.exe"', "  IfErrors install_failed",
        '  File "SpotDesk.install-marker"', "  IfErrors install_failed",
        "  Goto install_done", "  install_failed:",
        '  MessageBox MB_OK|MB_ICONSTOP "Installation incomplete. Keep the folder intact and review it before retrying." /SD IDOK',
        "  SetErrorLevel 1", "  Abort", "  install_done:",
        "SectionEnd", "Function un.onInit", "  SetShellVarContext current",
        f'  StrCmp $INSTDIR "{ROOT}" +3', "  SetErrorLevel 1", "  Abort",
        "  ClearErrors", ps_command(PRESENT_CHECK), "  IfErrors unsafe",
        "  StrCmp $0 0 +2", "  Goto unsafe",
        "  ClearErrors", ps_command(UNINSTALL_CHECK), "  IfErrors unsafe",
        "  StrCmp $0 0 safe", "  unsafe:",
        '  MessageBox MB_OK|MB_ICONSTOP "Installation folder could not be verified. No files changed." /SD IDOK',
        "  SetErrorLevel 1", "  Abort", "  safe:", "FunctionEnd",
        'Section "Uninstall"', "  ClearErrors", ps_command(PRESENT_CHECK),
        "  IfErrors unsafe_section", "  StrCmp $0 0 +2", "  Goto unsafe_section",
        "  ClearErrors", ps_command(UNINSTALL_CHECK),
        "  IfErrors unsafe_section", "  StrCmp $0 0 +2", "  Goto unsafe_section",
        "  ClearErrors", ps_command(ownership_check(entries)),
        "  IfErrors unsafe_section", "  StrCmp $0 0 safe_section",
        "  unsafe_section:",
        '  MessageBox MB_OK|MB_ICONSTOP "Program files are changed, locked, or unsafe. No files removed. Close SpotDesk and retry, or inspect the installation folder." /SD IDOK',
        "  SetErrorLevel 1", "  Abort", "  safe_section:",
    ]
    lines.append("  ClearErrors")
    lines.extend('  Delete "$INSTDIR\\' + p + '"' for p in files)
    lines += ["  IfErrors uninstall_failed"]
    lines += [r'  Delete "$INSTDIR\NSIS-COPYING.txt"', "  IfErrors uninstall_failed",
              r'  Delete "$INSTDIR\Uninstall.exe"', "  IfErrors uninstall_failed",
              r'  Delete "$INSTDIR\SpotDesk.install-marker"', "  IfErrors uninstall_failed"]
    lines.extend('  RMDir "$INSTDIR\\' + p + '"' for p in
                 sorted(dirs, key=lambda x: (x.count(chr(92)), x), reverse=True))
    lines += ['  RMDir "$INSTDIR"', "  Goto uninstall_done", "  uninstall_failed:",
              '  MessageBox MB_OK|MB_ICONSTOP "Uninstall incomplete. Close SpotDesk and retry if the uninstaller remains available; otherwise inspect the folder." /SD IDOK',
              "  SetErrorLevel 1", "  Abort", "  uninstall_done:", "SectionEnd"]
    return "\n".join(lines) + "\n"

def compile_candidate(frozen, output):
    if os.name != "nt":
        raise RuntimeError("Native Windows build required")
    if os.path.lexists(output):
        raise FileExistsError(output)
    with tempfile.TemporaryDirectory(prefix="spotdesk-nsis-") as directory:
        root = Path(directory)
        staged = root / "payload"
        expected = stage(frozen, staged)
        for name in assets:
            download(name, root / name)
        with tarfile.open(root / "nsis-3.13-src.tar.bz2", "r:bz2") as source:
            member = source.getmember("nsis-3.13-src/COPYING")
            if not member.isfile() or member.size > 200000:
                raise RuntimeError("Unexpected NSIS notice file")
            data = source.extractfile(member).read()
            if hashlib.sha256(data).hexdigest() != NSIS_NOTICE_HASH:
                raise RuntimeError("NSIS notice identity mismatch")
            (root / "NSIS-COPYING.txt").write_bytes(data)
        (root / "SpotDesk.install-marker").write_bytes(marker_bytes(expected))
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
        if hashlib.sha256(stub.read_bytes()).hexdigest() != "5c376c4b417d81cb17fcb576471b64abb49d6d99ef75699d4968d803ea5d5f4e":
            raise RuntimeError("Unexpected NSIS stub identity")
        stub_imports = imports(stub)
        if any(re.match(r"^(?:msvcp|msvcr|vcruntime|ucrtbase|api-ms-win-crt|delphi)", name) for name in stub_imports):
            raise RuntimeError("Unexpected CRT/runtime import in selected stub")


        (root / "candidate.nsi").write_text(render_script(expected), encoding="utf-8")
        subprocess.run([str(compiler), "/V2", "candidate.nsi"], cwd=root,
                       check=True, timeout=180)
        setup = root / "SpotDesk-Setup-Candidate.exe"
        if imports(setup) != stub_imports or inventory(staged) != expected:
            raise RuntimeError("Installer imports or staged payload changed")
        with output.open("xb") as file, setup.open("rb") as source:
            shutil.copyfileobj(source, file)
        print("Candidate:", output.name, output.stat().st_size,
              hashlib.sha256(output.read_bytes()).hexdigest())

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("frozen", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    compile_candidate(args.frozen, args.output)

if __name__ == "__main__":
    main()
