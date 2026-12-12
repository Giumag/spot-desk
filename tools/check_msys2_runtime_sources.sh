#!/usr/bin/env bash
# Read-only verification; never execute PKGBUILD or extract a source tree.
set -euo pipefail
export LC_ALL=C
[[ "$GITHUB_ACTIONS" == true ]]
work=$(mktemp -d "$(cygpath -u "$RUNNER_TEMP")/spotdesk-source.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
cd "$work"
# The Windows pacman-key wrapper rejects verification from this runner
# account. Copy only the installed distributor's PUBLIC key database and
# existing trust database to a writable disposable home. No private keys,
# trust overrides, new trust assignments or changes to the system keyring.
keyring="$work/public-keyring"
# Public key material only; use inherited Windows runner ACLs instead of POSIX chmod.
mkdir "$keyring"
for file in pubring.gpg pubring.kbx trustdb.gpg; do
  if [[ -f "/etc/pacman.d/gnupg/$file" ]]; then
    cp "/etc/pacman.d/gnupg/$file" "$keyring/$file"
  fi
done
[[ -s "$keyring/trustdb.gpg" ]]
[[ -s "$keyring/pubring.gpg" || -s "$keyring/pubring.kbx" ]]
pacman -Q msys2-keyring
for package in \
  mingw-w64-gcc-16.2.0-7 \
  mingw-w64-crt-14.0.0.r777.g38da246f8-2 \
  mingw-w64-winpthreads-14.0.0.r777.g38da246f8-2 \
  mingw-w64-windows-default-manifest-20260815-1; do
  archive="$package.src.tar.zst"
  base=https://repo.msys2.org/mingw/sources
  curl --fail --silent --show-error --proto '=https' --max-time 240 \
    --max-filesize 268435456 --output "$archive" "$base/$archive"
  curl --fail --silent --show-error --proto '=https' --max-time 60 \
    --max-filesize 65536 --output "$archive.sig" "$base/$archive.sig"
  gpg --no-options --batch --no-auto-key-retrieve \
    --homedir "$keyring" --trust-model pgp --status-fd 1 \
    --verify "$archive.sig" "$archive" > "$archive.status"
  cat "$archive.status"
  grep -q '^\[GNUPG:\] VALIDSIG ' "$archive.status"
  grep -Eq '^\[GNUPG:\] TRUST_(FULLY|ULTIMATE)( |$)' "$archive.status"
  sha256sum "$archive" "$archive.sig"
  wc -c "$archive" "$archive.sig"
  tar --zstd -tf "$archive" > "$archive.entries"
  echo "Source package entries: $package"
  wc -l "$archive.entries"
  sed -n '1,100p' "$archive.entries"
  [[ $(grep -Ec '(^|/)PKGBUILD$' "$archive.entries") -eq 1 ]]
  recipe=$(grep -E '(^|/)PKGBUILD$' "$archive.entries")
  tar --zstd -xOf "$archive" -- "$recipe" > "$archive.PKGBUILD"
  [[ -s "$archive.PKGBUILD" ]]
  [[ $(wc -c < "$archive.PKGBUILD") -le 262144 ]]
  sha256sum "$archive.PKGBUILD"
  echo "REVIEW ONLY: exact signed PKGBUILD for $package"
  cat "$archive.PKGBUILD"
  echo "PASS: signed source package and recipe readability: $package"
done
echo "PASS: four exact-version MSYS2 source packages; review nested source payloads, licenses and build inputs separately."
echo "Temporary evidence only; no binary, source upload or redistribution clearance."
