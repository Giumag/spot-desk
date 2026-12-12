"""Source-only evidence; never compile or publish a binary."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import ssl
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
import zipfile

from tools.probe_ffmpeg_audio import SOURCES, Redirects, approved, fetch_source
from tools.inspect_msys2_runtime_sources import collect_runtime, MINGW_COMMIT

FINGERPRINT = "FCF986EA15E6E293A5644F10B4322F04D67658D8"


def fetch_small(url, path):
    approved(url)
    opener = urllib.request.build_opener(Redirects())
    req = urllib.request.Request(url, headers={"User-Agent": "SpotDesk-source-evidence/1.0"})
    with opener.open(req, timeout=60) as response:
        approved(response.geturl())
        data = response.read(1024 * 1024 + 1)
    if not 0 < len(data) <= 1024 * 1024:
        raise RuntimeError("Unexpected signature/key size")
    with path.open("xb") as file:
        file.write(data)
    print("Source evidence", path.name, len(data), hashlib.sha256(data).hexdigest(), flush=True)


# Exact successful recipes, not the current mutable branch or a new binary.
RECIPES = {
    "managed-both-platforms": "2ade7abfee2406947acc74fa430f5aaf05c0dc00",
    "trusted-https-both-platforms": "c9646ec61450f3ff819b0f81af4d8dee0bf017a4",
}
PATCH_INPUTS = {
    "libvorbis-1.3.7/configure": "6ea0eb76f8c2996c59ed9a5b67d3215a610cd4bcda7a68c09c4f66b5ab82605b",
    "ffmpeg-9.1/configure": "cef6d8a2bbe34a2752665187ac6853a33eb2981c4d253909af16c0fb0372ee63",
    "ffmpeg-9.1/libavformat/tls_schannel.c": "a4f335af8726cee7463fc368a217fdff01687c6a879edde2372f39eb914cad54",
}
PATCH_RESULTS = {
    "macos-arm64/libvorbis-1.3.7/configure": "fd233bc328b87307aea56f868da743f7100daa98e2771d6bb916b6817f57a3a2",
    "windows-x64/ffmpeg-9.1/configure": "25738d0886b3e8b7a0c8db29bdc94fc5183b36b7ad442171c0636b0f2a782d52",
    "windows-x64/ffmpeg-9.1/libavformat/tls_schannel.c": "ded62f16c864c00a2c77f85e12bebd9024b3a0f7383bbea09e6756b58f57c7bc",
}



# Selected license-bearing source headers, from the exact trees already
# verified by collect_runtime. This inventory is not a full linked SBOM.
MINGW_NOTICE_SOURCES = (
    "gdtoa/dmisc.c", "gdtoa/g__fmt.c", "gdtoa/gdtoa.c",
    "gdtoa/gethex.c", "gdtoa/gmisc.c", "gdtoa/hd_init.c",
    "gdtoa/hexnan.c", "gdtoa/misc.c", "gdtoa/smisc.c",
    "gdtoa/strtodg.c", "gdtoa/strtodnrp.c", "gdtoa/strtof.c",
    "gdtoa/strtopx.c", "gdtoa/sum.c", "gdtoa/gdtoaimp.h",
    "gdtoa/gdtoa.h", "stdio/mingw_pformat.c", "stdio/mingw_pformat.h",
    "stdio/mingw_sformat.c", "stdio/mingw_sformat.h",
    "stdio/mingw_fprintf.c", "stdio/mingw_printf.c",
    "stdio/mingw_snprintf.c", "stdio/mingw_vfprintf.c",
    "stdio/mingw_vprintf.c", "stdio/mingw_vsnprintf.c",
)
WINPTHREAD_NOTICE_SOURCES = (
    "affinity", "cond", "misc", "mutex", "rwlock", "sched",
    "spinlock", "thread", "time",
)
IJG_SOURCES = (
    "jfdctfst.c", "jfdctint_template.c", "jrevdct.c",
)


def add_notice(root, entries, relative, data):
    if not 0 < len(data) <= 1024 * 1024:
        raise RuntimeError(f"Unexpected notice size: {relative}")
    name = "notices/" + relative
    if name in entries:
        raise RuntimeError(f"Duplicate notice: {relative}")
    path = root / "additional-notices" / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as target:
        target.write(data)
    entries[name] = path
    print("ADDITIONAL NOTICE", relative, len(data),
          hashlib.sha256(data).hexdigest(), flush=True)


def first_license_comment(data, name):
    # The reviewed pformat.h starts with an include guard before its
    # license. No arbitrary search through subsequent code or comments.
    data = data.lstrip()
    if name.endswith("/mingw_pformat.h") and data.startswith(b"#ifndef PFORMAT_H"):
        data = data.split(b"\n", 1)[1].lstrip()
    if not data.startswith(b"/*"):
        raise RuntimeError(f"Missing reviewed leading license comment: {name}")
    end = data.find(b"*/", 2)
    if end < 0:
        raise RuntimeError(f"Unterminated license comment: {name}")
    comment = data[:end + 2]
    lower = comment.lower()
    if b"copyright" not in lower or not (b"warranty" in lower or b"warranties" in lower):
        raise RuntimeError(f"Unexpected license comment: {name}")
    return comment + b"\n"


def collect_additional_notices(root, entries):
    def mingw(family, path):
        return subprocess.check_output(
            ["git", "--git-dir", str(root / (family + ".git")), "show",
             MINGW_COMMIT + ":" + path], timeout=30)

    add_notice(root, entries, "msys2/crt/DISCLAIMER.PD",
               mingw("crt", "DISCLAIMER.PD"))
    for source in MINGW_NOTICE_SOURCES:
        path = "mingw-w64-crt/" + source
        add_notice(root, entries, "msys2/crt/headers/" + source + ".txt",
                   first_license_comment(mingw("crt", path), path))
    for source in WINPTHREAD_NOTICE_SOURCES:
        path = "mingw-w64-libraries/winpthreads/src/" + source + ".c"
        add_notice(root, entries, "msys2/winpthreads/headers/" + source + ".txt",
                   first_license_comment(mingw("winpthreads", path), path))
    for source in IJG_SOURCES:
        path = root / "ffmpeg-9.1" / "libavcodec" / source
        add_notice(root, entries, "ffmpeg-9.1/ijg/" + source + ".txt",
                   first_license_comment(path.read_bytes(), source))
    add_notice(root, entries, "ffmpeg-9.1/ijg/ACKNOWLEDGEMENT.txt",
               b"This software is based in part on the work of the Independent JPEG Group.\n"
               b"The SpotDesk candidate recipe does not patch these three files.\n"
               b"Retain upstream notices and review any modifications before distribution.\n")
    # Read the actual LAME release's short license note instead of relying
    # on older mirror tags. COPYING remains in the source ZIP.
    lame = root / "lame-4.1" / "LICENSE"
    if lame.stat().st_size > 8192:
        raise RuntimeError("Unexpected LAME LICENSE size")
    print("LAME 4.1 LICENSE (read only)", repr(lame.read_text(encoding="utf-8")), flush=True)


def build_source_candidate(root, notice_paths, retain=None):
    """Assemble exact source bytes; optionally retain the reviewed archive."""
    for name, digest in PATCH_INPUTS.items():
        if hashlib.sha256((root / name).read_bytes()).hexdigest() != digest:
            raise RuntimeError(f"Unexpected patch input: {name}")
    entries = collect_runtime(root)
    collect_additional_notices(root, entries)
    for name, url, sha in SOURCES:
        suffix = ".tar.xz" if url.endswith(".tar.xz") else ".tar.gz"
        entries["sources/" + name + suffix] = root / (name + ".archive")
    entries["signatures/ffmpeg-devel.asc"] = root / "ffmpeg-devel.asc"
    entries["signatures/ffmpeg-9.1.tar.xz.asc"] = root / "ffmpeg-9.1.tar.xz.asc"
    for notice in notice_paths:
        entries["notices/" + notice.relative_to(root).as_posix()] = notice
    for target, commit in RECIPES.items():
        recipe = root / (target + "-recipe.tar")
        # Full public tracked repository snapshot contains the exact build
        # and patch scripts, workflows, tests, lockfiles and MIT notice.
        subprocess.run(["git", "archive", "--format=tar", "--output=" + str(recipe), commit],
                       check=True, timeout=60)
        import tarfile
        with tarfile.open(recipe, "r:") as tar:
            names = set(tar.getnames())
            if not {"tools/probe_ffmpeg_audio.py", "tools/check_hls_candidate.py",
                    ".github/workflows/ffmpeg-audio-network.yml", "LICENSE"} <= names:
                raise RuntimeError(f"Incomplete recipe snapshot: {target}")
        entries["recipes/" + recipe.name] = recipe
    manifest = {
        "scope": "FFmpeg, codec and linked MSYS2 source candidate; not distribution clearance",
        "msys2_signature_evidence_run": 48960392704,
        "recipes": RECIPES,
        "patch_input_sha256": PATCH_INPUTS,
        "observed_patched_sha256": PATCH_RESULTS,
        "source_origins": [{"name": n, "url": u, "sha256": s} for n, u, s in SOURCES],
        "open": ["per-file runtime terms and complete notices",
                 "durable equivalent access next to eventual binaries",
                 "exact final build identity and final artifact verification",
                 "complete application corresponding source and Deno vendor attribution"],
        "files": {},
    }
    output = root / "ffmpeg-source-candidate.zip"
    with zipfile.ZipFile(output, "x", compression=zipfile.ZIP_STORED) as archive:
        for name, path in sorted(entries.items()):
            data = path.read_bytes()
            manifest["files"][name] = {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
            archive.writestr(zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0)), data)
        archive.writestr(zipfile.ZipInfo("manifest.json", (1980, 1, 1, 0, 0, 0)),
                         json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    with zipfile.ZipFile(output) as archive:
        if archive.testzip() is not None or len(archive.namelist()) != len(entries) + 1:
            raise RuntimeError("Source candidate ZIP integrity failure")
        reread = json.loads(archive.read("manifest.json"))
        if reread != manifest or set(archive.namelist()) != set(entries) | {"manifest.json"}:
            raise RuntimeError("Unexpected source manifest")
        for name, expected in manifest["files"].items():
            data = archive.read(name)
            if len(data) != expected["size"] or hashlib.sha256(data).hexdigest() != expected["sha256"]:
                raise RuntimeError(f"Source candidate entry mismatch: {name}")
    print("SOURCE CANDIDATE MANIFEST", json.dumps(manifest, sort_keys=True), flush=True)
    print("PASS: source-only ZIP round-trip", output.stat().st_size,
          hashlib.sha256(output.read_bytes()).hexdigest(), flush=True)
    if retain is None:
        print("Temporary candidate only; no durable hosting or complete source claim.")
        return
    evidence = json.loads(Path("docs/ffmpeg-source-candidate-evidence.json").read_text(
        encoding="utf-8"))
    with output.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if (manifest != evidence["manifest"]
            or output.stat().st_size != evidence["archive_size"]
            or digest != evidence["archive_sha256"]):
        raise RuntimeError("Retained archive must match the previously reviewed candidate exactly")
    with output.open("rb") as source, retain.open("xb") as target:
        shutil.copyfileobj(source, target)
    print("RETAINED review-only source archive", retain, digest, flush=True)



def fetch_source_for_review(root, name, url, digest):
    try:
        return fetch_source(root, name, url, digest)
    except urllib.error.URLError as error:
        # The observed runner failure was a TLS EOF during the handshake,
        # before creating an archive. Retry once with unchanged verification.
        # Certificate errors, partial files and digest failures fail closed.
        if (not isinstance(error.reason, ssl.SSLEOFError)
                or (root / (name + ".archive")).exists()
                or (root / name).exists()):
            raise
        print("Retrying source handshake EOF once:", name, flush=True)
        time.sleep(2)
        return fetch_source(root, name, url, digest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--retain", type=Path, help="Retain only the exact reviewed source ZIP")
    args = parser.parse_args()
    if os.environ.get("GITHUB_ACTIONS") != "true" or not shutil.which("gpg"):
        raise RuntimeError("Disposable CI with GnuPG required")
    with tempfile.TemporaryDirectory(prefix="spotdesk-source-evidence-",
                                     dir=os.environ["RUNNER_TEMP"]) as folder:
        root = Path(folder)
        key = root / "ffmpeg-devel.asc"
        sig = root / "ffmpeg-9.1.tar.xz.asc"
        fetch_small("https://ffmpeg.org/ffmpeg-devel.asc", key)
        fetch_small("https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz.asc", sig)
        home = root / "gnupg"
        home.mkdir(mode=0o700)
        gpg = ["gpg", "--no-options", "--batch", "--homedir", str(home), "--no-auto-key-retrieve"]
        subprocess.run([*gpg, "--import", str(key)], check=True, timeout=30)
        listing = subprocess.check_output([*gpg, "--with-colons", "--list-keys"],
                                          text=True, timeout=30)
        primary = []
        pending = False
        for line in listing.splitlines():
            fields = line.split(":")
            if fields[0] == "pub":
                pending = True
            elif fields[0] == "fpr" and pending:
                primary.append(fields[9])
                pending = False
        if primary != [FINGERPRINT]:
            raise RuntimeError(f"Unexpected release key fingerprint: {primary}")
        notice_paths = []
        for name, url, sha in SOURCES:
            path = fetch_source_for_review(root, name, url, sha)
            if name == "ffmpeg-9.1":
                status = subprocess.check_output(
                    [*gpg, "--status-fd", "1", "--verify", str(sig), str(root / (name + ".archive"))],
                    text=True, timeout=60)
                print(status, flush=True)
                valid = [line.split()[2] for line in status.splitlines()
                         if line.startswith("[GNUPG:] VALIDSIG ")]
                if valid != [FINGERPRINT]:
                    raise RuntimeError(f"Unexpected signer: {valid}")
                print("PASS: exact FFmpeg archive publisher PGP signature", flush=True)
            notices = sorted(p for p in path.iterdir() if p.is_file()
                             and p.name.upper().startswith(("COPYING", "LICENSE", "LICENCE",
                                                           "NOTICE", "PATENTS", "COPYRIGHT")))
            if not notices:
                raise RuntimeError(f"No top-level license files for {name}")
            notice_paths.extend(notices)
            for notice in notices:
                print("LICENSE FILE", name, notice.name, notice.stat().st_size,
                      hashlib.sha256(notice.read_bytes()).hexdigest(), flush=True)
        build_source_candidate(root, notice_paths, args.retain)
        print("PASS: source archives and top-level license inventory; not full license clearance.")
        print("Per-file terms, final artifact identity and durable source distribution remain open.")


if __name__ == "__main__":
    main()
