"""Small verified ZIP primitives for native dependency validation.

The caller supplies a trusted, fixed pin and an exclusive staging directory.
These helpers neither select a release nor publish/install a dependency.
"""
import hashlib
from pathlib import Path
import re
import stat
import time
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
import zipfile


CHUNK = 128 * 1024
MAX_ARCHIVE = 512 * 1024 * 1024


def _check_pin(size, digest):
    if type(size) is not int or not 0 < size <= MAX_ARCHIVE:
        raise ValueError("Invalid archive size")
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("Invalid SHA-256 pin")


def _check_url(url, hosts):
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or parsed.hostname not in hosts
            or parsed.username is not None or parsed.password is not None
            or parsed.port not in (None, 443) or parsed.fragment):
        raise ValueError("Unapproved dependency URL")


class _Redirects(HTTPRedirectHandler):
    def __init__(self, hosts):
        self.hosts = hosts

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _check_url(newurl, self.hosts)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _copy_verified(source, target, size, digest, *, deadline=None,
                   cancelled=lambda: False, progress=lambda count: None):
    sha = hashlib.sha256()
    count = 0
    while True:
        if cancelled():
            raise InterruptedError("Dependency transfer cancelled")
        if deadline is not None and time.monotonic() > deadline:
            raise TimeoutError("Dependency transfer deadline exceeded")
        # Read at most one byte beyond the pin, including at the end.
        chunk = source.read(min(CHUNK, size - count + 1))
        if not chunk:
            break
        count += len(chunk)
        if count > size:
            raise ValueError("Dependency size exceeds pin")
        sha.update(chunk)
        if target is not None:
            target.write(chunk)
        progress(count)
    if cancelled():
        raise InterruptedError("Dependency transfer cancelled")
    if deadline is not None and time.monotonic() > deadline:
        raise TimeoutError("Dependency transfer deadline exceeded")
    if count != size or sha.hexdigest() != digest:
        raise ValueError("Dependency size or SHA-256 mismatch")


def download_verified(url, target, *, size, digest, hosts,
                      cancelled=lambda: False, progress=lambda count: None):
    """Stream an HTTPS asset into a new staging file, rejecting changed pins."""
    _check_pin(size, digest)
    _check_url(url, hosts)
    target = Path(target)
    opener = build_opener(_Redirects(frozenset(hosts)))
    created = False
    try:
        deadline = time.monotonic() + 300
        request = Request(url, headers={"User-Agent": "SpotDesk-dependency-probe",
                                        "Accept-Encoding": "identity"})
        with opener.open(request, timeout=30) as response:
            _check_url(response.geturl(), hosts)
            if response.status != 200:
                raise ValueError("Unexpected dependency HTTP status")
            if response.headers.get("Content-Encoding", "identity") != "identity":
                raise ValueError("Unexpected dependency content encoding")
            length = response.headers.get("Content-Length")
            if length is not None and int(length) != size:
                raise ValueError("Dependency Content-Length mismatch")
            with target.open("xb") as output:
                created = True
                _copy_verified(response, output, size, digest, deadline=deadline,
                               cancelled=cancelled, progress=progress)
    except BaseException:
        if created:
            target.unlink()
        raise


def extract_single_zip(archive, target, *, size, digest, member,
                       max_uncompressed, cancelled=lambda: False):
    """Verify before opening the ZIP and write only the exact expected file.

    This deliberately supports single-member archives only. No path supplied
    by an archive is used to choose the destination.
    """
    _check_pin(size, digest)
    if (not isinstance(member, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+", member)
            or member in (".", "..") or Path(target).name != member):
        raise ValueError("Invalid expected ZIP member")
    if type(max_uncompressed) is not int or not 0 < max_uncompressed <= MAX_ARCHIVE:
        raise ValueError("Invalid extraction limit")
    target = Path(target)
    created = False
    try:
        with Path(archive).open("rb") as source:
            _copy_verified(source, None, size, digest, cancelled=cancelled)
            source.seek(0)
            with zipfile.ZipFile(source) as zipped:
                entries = zipped.infolist()
                if len(entries) != 1 or entries[0].orig_filename != member:
                    raise ValueError("Unexpected ZIP members")
                info = entries[0]
                file_type = stat.S_IFMT(info.external_attr >> 16)
                if (info.is_dir() or file_type not in (0, stat.S_IFREG)
                        or info.external_attr & 0x410 or info.flag_bits & 1
                        or not 0 < info.file_size <= max_uncompressed):
                    raise ValueError("Unsafe ZIP member")
                with zipped.open(info) as binary, target.open("xb") as output:
                    created = True
                    count = 0
                    sha = hashlib.sha256()
                    while True:
                        if cancelled():
                            raise InterruptedError("Dependency extraction cancelled")
                        chunk = binary.read(CHUNK)
                        if not chunk:
                            break
                        count += len(chunk)
                        if count > info.file_size or count > max_uncompressed:
                            raise ValueError("ZIP member exceeds limit")
                        sha.update(chunk)
                        output.write(chunk)
                    if count != info.file_size or cancelled():
                        raise ValueError("Incomplete ZIP member")
        return sha.hexdigest()
    except BaseException:
        if created:
            target.unlink()
        raise
