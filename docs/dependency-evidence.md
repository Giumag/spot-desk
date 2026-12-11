# Native dependency evidence (development candidates)

M13 native CI verified Deno 2.9.9, Gyan FFmpeg 9.1 Essentials (Windows x64)
and Martin Riedl FFmpeg 9.1 build 1795207104 (macOS ARM64).
The manifest contains the compressed and executable sizes and SHA-256
values actually observed in the following runs:

- Deno: https://github.com/Giumag/spot-desk/actions/runs/48758406338
- Gyan ZIP and full conversion matrix: https://github.com/Giumag/spot-desk/actions/runs/48763546287
- macOS ZIPs, Developer ID KU3N25YGLU, full conversion matrix:
  https://github.com/Giumag/spot-desk/actions/runs/48764495693
- All three installed together, reuse, private PATH, loopback and corruption
  rejection on both architectures: https://github.com/Giumag/spot-desk/actions/runs/48765294753

The app does not fetch a latest tag or accept vendor-provided replacement hashes.
A changed asset fails verification. The managed first-run setup is explicit
in source development (python -m spotdesk --managed-setup) and used by
the normal frozen entry point; diagnostic smoke and direct dev workers do
not install. Setup cancellation exits before the main window opens.
Dependencies live beneath the user's OS data folder, separate from music.
Failed or old generations are preserved; concurrent instances can produce
duplicate generations. There is no automatic garbage collection yet.
The GUI verifies on setup, and workers rehash the selected generation before
using it. This costs local reads, to be measured with real playlists.
No protection against hostile same-user process changes after verification
is claimed. No global PATH changes, admin privilege or automatic updates.

Windows integration exposed Deno 2.9.9's Node compatibility shim: `deno eval`
creates an additional hard link to its executable in `DENO_DIR` when Node is
absent from PATH. Diagnostic run 48769320293 recorded the link count changing
from 1 to 2 with unchanged hashes, independently confirmed by Win32 metadata.
Managed activation sets the documented `DENO_DISABLE_NODE_SHIM=1`; the
single-link integrity check remains unchanged. This is not a Deno fork.
https://github.com/Giumag/spot-desk/actions/runs/48769320293
https://github.com/denoland/deno/blob/v2.9.9/cli/node_compat_shim.rs

Subsequent native and frozen evidence:

- Post-merge M13 source integration on both targets: run 48772753241.
- Frozen managed setup and guarded audio (console diagnostic): run 48771020055.
- Windows GUI-subsystem guarded IPC: run 48771993387.
- Windowed Windows and macOS app diagnostic fixture, setup and guarded audio:
  run 48772916679. The macOS local signature is not notarization.

These runs do not establish complete third-party license clearance, current
security clearance, physical OS compatibility or live provider compatibility. See distribution-review.md. Do not upload or release
application binaries until the remaining distribution gates are satisfied.
