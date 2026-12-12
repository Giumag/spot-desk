"""Attribute actual Windows linker inputs; not a legal clearance or a reproducibility claim."""
import hashlib
import json
from pathlib import Path
import re
import subprocess


def resolve_input(raw, build, msys):
    path = Path(raw)
    if raw.startswith("/ucrt64/"):
        path = msys / raw.lstrip("/")
    elif not path.is_absolute():
        path = build / path
    return path.resolve(strict=True)


def check_link_maps(build, prefix, msys, env):
    pacman = msys / "usr/bin/pacman.exe"
    reports = {}
    for executable in ("ffmpeg", "ffprobe"):
        path = build / (executable + ".link.map")
        if not path.is_file() or not 0 < path.stat().st_size <= 64 * 1024 * 1024:
            raise RuntimeError(f"Missing or oversized linker map: {path.name}")
        raw = path.read_bytes()
        content = raw.decode("utf-8", errors="strict")
        if "Archive member included" not in content or "Linker script and memory map" not in content:
            raise RuntimeError("Unexpected GNU linker map format")
        # Member references occur both in the archive-inclusion explanation
        # and in output sections. Keep the union; LOAD alone is insufficient.
        members = {}
        for match in re.finditer(r"(?<!\S)([^\s()]+\.a)\(([^()\r\n]+)\)", content):
            name, member = match.groups()
            resolved = resolve_input(name, build, msys)
            members.setdefault(resolved, set()).add(member)
        loaded = {}
        for match in re.finditer(r"(?m)^LOAD[ \t]+(.+?)\s*$", content):
            name = match.group(1).strip()
            if name.lower().endswith((".a", ".o", ".obj")):
                resolved = resolve_input(name, build, msys)
                loaded.setdefault(resolved, set())
        if not members or not loaded:
            raise RuntimeError("Incomplete linker input evidence")
        inputs = set(members) | set(loaded)
        report = []
        groups = set()
        for item in sorted(inputs):
            if item.is_relative_to(build):
                group = "ffmpeg"
                name = item.relative_to(build).as_posix()
                owner = "FFmpeg 9.1"
            elif item.is_relative_to(prefix):
                group = "codec-prefix"
                name = item.relative_to(prefix).as_posix()
                owner = "source-pinned codec build"
            elif item.is_relative_to(msys / "ucrt64"):
                group = "toolchain"
                name = item.relative_to(msys).as_posix()
                owner = subprocess.check_output(
                    [str(pacman), "-Qo", "/" + name], env=env, text=True,
                    stderr=subprocess.STDOUT, timeout=15).strip()
                if " is owned by " not in owner:
                    raise RuntimeError(f"Unknown toolchain owner: {name}: {owner}")
            else:
                raise RuntimeError(f"Unattributed linker input outside reviewed roots: {item}")
            groups.add(group)
            used = sorted(members.get(item, set()))
            with item.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            record = {"group": group, "file": name, "owner": owner,
                      "sha256": digest,
                      "load_record": item in loaded, "archive_member_count": len(used)}
            # Full list of selected toolchain members, not every object in
            # FFmpeg or codecs. Includes import stubs; review their role.
            if group == "toolchain":
                record["archive_members"] = used
            report.append(record)
        if groups != {"ffmpeg", "codec-prefix", "toolchain"}:
            raise RuntimeError(f"Missing expected linker input class: {groups}")
        reports[executable] = {"map_bytes": len(raw), "map_sha256": hashlib.sha256(raw).hexdigest(),
                               "inputs": report}
    print("LINK MAP EVIDENCE", json.dumps(reports, sort_keys=True), flush=True)
    print("PASS: actual Windows executable link maps and input ownership; "
          "archive references include import stubs, not necessarily shipped implementation code.", flush=True)
    return reports
