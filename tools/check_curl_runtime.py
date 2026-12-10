"""Check the Brotli version reported by the loaded native libcurl.

This is a targeted regression check for CVE-2026-111497, not a complete
security assessment. It makes no network requests.
"""
import re


def check_version(version):
    match = re.search(r"\bbrotli/(\d+)\.(\d+)\.(\d+)\b", version)
    if not match or tuple(map(int, match.groups())) < (1, 2, 1):
        raise RuntimeError("Native libcurl must report Brotli 1.2.1 or newer")


def main():
    from curl_cffi import Curl

    curl = Curl()
    try:
        version = curl.version().decode("ascii")
    finally:
        curl.close()
    print(version, flush=True)
    check_version(version)


if __name__ == "__main__":
    main()
