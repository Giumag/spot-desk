"""Review native curl release and Rust crate notices without executing inputs."""
import hashlib
import json
from pathlib import Path
import re
import tarfile
import tempfile
import tomllib
import urllib.parse
import urllib.request
import zipfile

from tools.collect_locked_wheel_notices import ROOT, release, download

MAX_ARCHIVE = 256 * 1024 * 1024
MAX_TEXT = 16 * 1024 * 1024
PREFIXES = ("license", "licence", "copying", "notice", "copyright", "authors", "unlicense")
CURL_REPO = "lexiforest/curl-impersonate"
CURL_TAG = "v2.3.1"
CURL_LICENSES = {
    "LICENSE", "LICENSE_BORINGSSL", "LICENSE_BROTLI", "LICENSE_CARES",
    "LICENSE_CURL", "LICENSE_NGHTTP2", "LICENSE_NGHTTP3", "LICENSE_NGTCP2",
    "LICENSE_ZLIB", "LICENSE_ZSTD",
}
RUST_LOCK_BLOB = "885c0350027a9ccbfee4b9efce060ab774ecc284"
WINDOWS_WHEEL = "4c3993c7df155d622869b82a56adb018440587fd3faffeaf8d01cc016d2e1357"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def validate_url(url, hosts):
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https" or parsed.netloc not in hosts or parsed.fragment:
        raise ValueError(f"Unapproved URL: {parsed.scheme} {parsed.netloc}")


class Redirects(urllib.request.HTTPRedirectHandler):
    def __init__(self, hosts):
        self.hosts = hosts

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_url(newurl, self.hosts)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url, hosts, max_bytes, expected=None, size=None):
    validate_url(url, hosts)
    opener = urllib.request.build_opener(Redirects(hosts))
    with opener.open(urllib.request.Request(url, headers={
        "User-Agent": "SpotDesk-native-notice-review/1.0",
    }), timeout=60) as response:
        validate_url(response.geturl(), hosts)
        data = response.read(max_bytes + 1)
    if not 0 < len(data) <= max_bytes:
        raise ValueError("Unexpected download size")
    if (expected is not None and sha(data) != expected) or (size is not None and len(data) != size):
        raise ValueError("Download identity mismatch")
    return data


def tar_members(archive):
    seen = set()
    for member in archive:
        name = member.name.rstrip("/")
        # GNU tar can prefix paths with ./; normalize only that prefix.
        while name.startswith("./"):
            name = name[2:]
        if not name and member.isdir():
            continue
        if not name or any(p in ("", ".", "..") for p in name.split("/")) or "\\" in name:
            raise ValueError("Unsafe tar path")
        if name in seen:
            raise ValueError("Duplicate tar member")
        seen.add(name)
        yield name, member


def read_member(archive, member, maximum):
    if not member.isfile() or not 0 < member.size <= maximum:
        raise ValueError(f"Unsafe or oversized member: {member.name}")
    with archive.extractfile(member) as stream:
        data = stream.read(maximum + 1)
    if len(data) != member.size:
        raise ValueError("Tar member size mismatch")
    return data


def save_notice(output, key, index, name, data):
    if b"\x00" in data:
        raise UnicodeError(f"NUL in notice: {name}")
    data.decode("utf-8-sig")
    path = f"text/{key}/{index:04d}.txt"
    dest = output / path
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("xb") as stream:
        stream.write(data)
    return {"path": name, "file": path, "bytes": len(data), "sha256": sha(data)}


def curl_review(output):
    import io
    hosts = {"github.com", "api.github.com", "release-assets.githubusercontent.com",
             "objects.githubusercontent.com"}
    release_url = f"https://api.github.com/repos/{CURL_REPO}/releases/tags/{CURL_TAG}"
    meta = json.loads(fetch(release_url, hosts, 8 * 1024 * 1024))
    if meta["tag_name"] != CURL_TAG or meta["draft"]:
        raise ValueError("Unexpected upstream release")
    wheel_rows = [r for r in release("curl-cffi", "0.17.0")
                  if r["digests"]["sha256"] == WINDOWS_WHEEL and r["packagetype"] == "bdist_wheel"]
    if len(wheel_rows) != 1:
        raise ValueError("Missing exact Windows wheel")
    with tempfile.TemporaryDirectory() as work:
        wheel = Path(work) / "curl.whl"
        download(wheel_rows[0], WINDOWS_WHEEL, wheel)
        with zipfile.ZipFile(wheel) as archive:
            members = [m for m in archive.infolist()
                       if m.filename == "curl_cffi.libs/libcurl-impersonate-ae864b926b0a86bfa3b18a664407a1ab.dll"]
            if len(members) != 1 or members[0].file_size > MAX_ARCHIVE:
                raise ValueError("Missing or unexpected wheel DLL")
            wheel_dll = sha(archive.read(members[0]))
    rows = []
    for target, label, library in (
        ("windows-x64", "x86_64-win32", "libcurl-impersonate.dll"),
        ("macos-arm64", "arm64-macos", "libcurl-impersonate.a"),
    ):
        name = f"libcurl-impersonate-{CURL_TAG}.{label}.tar.gz"
        assets = [a for a in meta["assets"] if a["name"] == name]
        if len(assets) != 1:
            raise ValueError(f"Missing exact release asset: {name}")
        asset = assets[0]
        digest = asset.get("digest") or ""
        if not re.fullmatch(r"sha256:[a-f0-9]{64}", digest):
            raise ValueError("Missing upstream asset SHA256")
        expected_url = f"https://github.com/{CURL_REPO}/releases/download/{CURL_TAG}/{name}"
        if asset["browser_download_url"] != expected_url:
            raise ValueError("Unexpected asset URL")
        data = fetch(expected_url, hosts, MAX_ARCHIVE, digest[7:], asset["size"])
        notices, libraries = [], []
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
            for path, member in tar_members(archive):
                basename = path.rsplit("/", 1)[-1]
                if basename in CURL_LICENSES:
                    notices.append(save_notice(output, "curl-" + target, len(notices), path,
                                               read_member(archive, member, MAX_TEXT)))
                if basename == library and member.isfile():
                    libraries.append({"path": path, "sha256": sha(read_member(archive, member, MAX_ARCHIVE))})
        names = [item["path"].rsplit("/", 1)[-1] for item in notices]
        if set(names) != CURL_LICENSES or len(names) != len(CURL_LICENSES) or len(libraries) != 1:
            raise ValueError(f"Incomplete release notice or library set: {target}")
        match = libraries[0]["sha256"] == wheel_dll if target == "windows-x64" else None
        if target == "windows-x64" and not match:
            print("OPEN: wheel DLL bytes differ from upstream release; verify repackaging", flush=True)
        rows.append({"target": target, "asset_id": asset["id"], "url": expected_url,
                     "sha256": digest[7:], "bytes": len(data), "notices": notices,
                     "library": libraries[0], "locked_windows_wheel_dll_sha256": wheel_dll if target == "windows-x64" else None,
                     "locked_windows_wheel_dll_match": match})
        print("CURL RELEASE", target, digest, len(notices), "DLL match", match, flush=True)
    return rows


def rust_review(output):
    import io
    from concurrent.futures import ThreadPoolExecutor

    raw = (ROOT / "docs/licenses/pydantic-core-2.50.5-Cargo.lock").read_bytes()
    blob = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\x00" + raw).hexdigest()
    if blob != RUST_LOCK_BLOB:
        raise ValueError("Unexpected upstream Cargo.lock")
    packages = tomllib.loads(raw.decode("utf-8"))["package"]
    crates = []
    for p in packages:
        if p["name"] == "pydantic-core" and p["version"] == "2.50.5" and "source" not in p:
            continue
        if (p["source"] != "registry+https://github.com/rust-lang/crates.io-index"
                or not re.fullmatch(r"[a-zA-Z0-9_-]+", p["name"])
                or not re.fullmatch(r"[0-9][a-zA-Z0-9.+-]*", p["version"])
                or not re.fullmatch(r"[a-f0-9]{64}", p["checksum"])):
            raise ValueError("Unreviewed Rust lock entry")
        crates.append(p)
    if len(crates) != 101 or len({(p["name"], p["version"]) for p in crates}) != len(crates):
        raise ValueError("Unexpected Rust dependency inventory")

    def inspect(p):
        key = p["name"] + "-" + p["version"]
        url = f"https://static.crates.io/crates/{p['name']}/{key}.crate"
        data = fetch(url, {"static.crates.io"}, MAX_ARCHIVE, p["checksum"])
        notices, skipped = [], []
        metadata = None
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
            for name, member in tar_members(archive):
                if name == key and member.isdir():
                    continue
                if not name.startswith(key + "/"):
                    raise ValueError(f"Unexpected crate prefix: {key}")
                relative = name[len(key) + 1:]
                if relative == "Cargo.toml":
                    metadata = tomllib.loads(read_member(archive, member, MAX_TEXT).decode("utf-8"))["package"]
                if not member.isfile():
                    continue
                basename = relative.rsplit("/", 1)[-1].lower()
                if not basename.startswith(PREFIXES):
                    continue
                try:
                    notice = read_member(archive, member, MAX_TEXT)
                    notices.append(save_notice(output, "rust-" + key, len(notices), relative, notice))
                except UnicodeError:
                    skipped.append(relative)
        if not metadata or metadata["name"] != p["name"] or metadata["version"] != p["version"]:
            raise ValueError(f"Crate metadata mismatch: {key}")
        row = {"name": p["name"], "version": p["version"], "url": url,
               "sha256": p["checksum"], "bytes": len(data),
               "declared_license": metadata.get("license"), "license_file": metadata.get("license-file"),
               "notices": notices, "skipped": skipped}
        print("RUST CRATE", key, row["declared_license"], len(notices), flush=True)
        return row

    with ThreadPoolExecutor(max_workers=6) as pool:
        return list(pool.map(inspect, crates))


def main():
    output = ROOT / "native-notice-evidence"
    output.mkdir(exist_ok=False)
    curl = curl_review(output)
    rust = rust_review(output)
    manifest = {"scope": "review only; curl release evidence and conservative Rust lock inventory, not a linked SBOM",
                "curl": curl, "rust_lock_blob": RUST_LOCK_BLOB, "rust": rust}
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print("RUST TOTAL", len(rust), sum(len(r["notices"]) for r in rust),
          "no notice", [(r["name"], r["version"]) for r in rust if not r["notices"]],
          "skipped", [(r["name"], r["skipped"]) for r in rust if r["skipped"]], flush=True)
    print("PASS: native notice review only; macOS static linkage and Rust actual feature set not proven.", flush=True)


if __name__ == "__main__":
    main()
