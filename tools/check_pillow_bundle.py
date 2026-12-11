"""Check actual physical files; absence of names is not a full native audit."""
from pathlib import Path


def main():
    bundle = Path("dist/SpotDeskProbe")
    if not bundle.is_dir():
        raise RuntimeError("Missing bundle")
    pillow_files = []
    bad = []
    for path in bundle.rglob("*"):
        if not (path.is_file() or path.is_symlink()):
            continue
        rel = path.relative_to(bundle).as_posix().lower()
        if "/pil/" in rel or "/pillow.libs/" in rel or "/pil/.dylibs/" in rel:
            pillow_files.append(rel)
        if "_imagingft" in path.name.lower() or (
            ("/pil/" in rel or "/pillow.libs/" in rel)
            and any(s in path.name.lower() for s in ("brotli", "freetype", "harfbuzz", "fribidi", "raqm"))
        ):
            bad.append(rel)
    print("Physical Pillow files:", *sorted(pillow_files), sep="\n", flush=True)
    if not any("/_imaging." in name for name in pillow_files):
        raise RuntimeError("Expected Pillow imaging extension missing")
    if bad:
        raise RuntimeError(f"Unexpected font-related Pillow files: {bad}")
    print("Physical exclusion passed. Static native linkage and other components still require review.")


if __name__ == "__main__":
    main()
