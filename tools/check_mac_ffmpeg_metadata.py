"""Read the exact ARM64 build's published metadata; never execute/download ZIPs."""
from html.parser import HTMLParser
import re
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, build_opener

from spotdesk.dependency_archive import _Redirects, _check_url

PAGE = "https://ffmpeg.martin-riedl.de/info/detail/macos/arm64/1795207104_9.1"
HOSTS = {"ffmpeg.martin-riedl.de"}
LIMIT = 1024 * 1024


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.href = None
        self.label = []
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.href = dict(attrs).get("href")
            self.label = []

    def handle_data(self, data):
        if self.href:
            self.label.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.href:
            self.links.append((self.href, " ".join(self.label).strip()))
            self.href = None


def read(url, limit):
    _check_url(url, HOSTS)
    with build_opener(_Redirects(HOSTS)).open(
            Request(url, headers={"User-Agent": "SpotDesk metadata probe"}), timeout=30) as response:
        _check_url(response.geturl(), HOSTS)
        if response.status != 200:
            raise ValueError("Unexpected response status")
        data = response.read(limit + 1)
        if len(data) > limit:
            raise ValueError("Metadata too large")
        return data


def main():
    page = read(PAGE, LIMIT)
    parser = Links()
    parser.feed(page.decode("utf-8"))
    candidates = []
    for href, label in parser.links:
        url = urljoin(PAGE, href)
        parsed = urlsplit(url)
        if parsed.scheme != "https" or parsed.hostname not in HOSTS or "latest" in url.lower():
            continue
        if not re.search(r"(?i)(ffmpeg|ffprobe|sha256|checksum|zip)", parsed.path + " " + label):
            continue
        print("BUILD LINK:", repr(label), repr(url), flush=True)
        if "1795207104_9.1" not in url:
            continue
        if re.search(r"(?i)(sha256|checksum)", parsed.path + " " + label):
            data = read(url, 8192).decode("utf-8-sig")
            hashes = re.findall(r"(?i)(?<![0-9a-f])[0-9a-f]{64}(?![0-9a-f])", data)
            print("VENDOR CHECKSUM:", repr(url), hashes, flush=True)
            candidates.extend(hashes)
    if len(candidates) < 2:
        print("REVIEW REQUIRED: could not read two version-specific checksums; no binaries downloaded.")
    else:
        print("PASS: checksum candidates collected; no binaries downloaded or executed.")


if __name__ == "__main__":
    main()
