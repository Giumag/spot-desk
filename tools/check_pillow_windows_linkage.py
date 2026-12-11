"""Windows wheel linkage diagnostic; absence of markers is not clearance."""
import hashlib
import json
from pathlib import Path
import sys

import pefile
import PIL
from PIL import features

MARKERS = (b"brotli", b"brotlidecoder", b"freetype", b"woff2",
           b"FT_Load_Glyph", b"FT_Init_FreeType")


def main():
    if sys.platform != "win32" or PIL.__version__ != "13.0.0":
        raise RuntimeError("Unexpected diagnostic target")
    root = Path(PIL.__file__).resolve().parent
    modules = sorted(root.rglob("*.pyd")) + sorted(root.rglob("*.dll"))
    if not any(path.name.startswith("_imagingft.") for path in modules):
        raise RuntimeError("Missing excluded-extension positive control")
    if not any(path.name.startswith("_imaging.") for path in modules):
        raise RuntimeError("Missing core imaging extension")
    print("Pillow:", PIL.__version__, "FreeType:", features.version("freetype2"))
    for path in modules:
        data = path.read_bytes()
        with pefile.PE(str(path)) as pe:
            imports = sorted({entry.dll.decode("ascii") for table in
                              ("DIRECTORY_ENTRY_IMPORT", "DIRECTORY_ENTRY_DELAY_IMPORT")
                              for entry in getattr(pe, table, [])})
            exports = getattr(pe, "DIRECTORY_ENTRY_EXPORT", None)
            names = [entry.name.decode("ascii", errors="replace") for entry in
                     exports.symbols if entry.name] if exports is not None else []
        report = {"file": path.relative_to(root).as_posix(), "bytes": len(data),
                  "sha256": hashlib.sha256(data).hexdigest(),
                  "imports": imports, "exports": names,
                  "marker_counts": {marker.decode(): data.lower().count(marker.lower())
                                    for marker in MARKERS}}
        print(json.dumps(report, sort_keys=True), flush=True)
    print("Diagnostic only. Static code can have no surviving names or markers.")


if __name__ == "__main__":
    main()
