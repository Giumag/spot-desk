# CI policy

Routine main pushes and pull requests run Foundation checks on Windows x64.
For native macOS checks use Foundation checks > Run workflow > macos (or all
for both). Relevant download/worker dependency changes trigger native controlled
integration on both targets on main and applicable pull requests. Conversion
probes are triggered by relevant conversion/verification/cancellation changes. Packaging, license evidence,
source evidence and public metadata are manual to avoid unrelated builds.
The source evidence workflow is historical and depends on a specific
expiring artifact; do not run it after expiry without updating its inputs.

Workflows use concurrency per workflow/ref, so new runs supersede old ones.
Do not start a manual Foundation run on the same ref while an automatic
run is still needed. The separate CI maintenance workflow can cancel older
active runs only if a newer run of the same workflow and branch exists at
the current branch head. It never cancels a current-head run or a different
workflow. Initial execution cleans up eligible historical duplicates.

Only cancelled, unassigned macos-15 jobs with zero steps and an exact GitHub
failure annotation for hosted-runner acquisition are eligible for retry.
A completed current-head run can be retried at most twice (three total
attempts). Code/test failures, missing annotations, other failure
annotations, stale commits and manual cancellations are not retried.
A retry requests just the affected job, not successful Windows jobs.
The workflow uses repository GITHUB_TOKEN, no extra credentials or paid
runners. If GitHub suppresses follow-up events for token-triggered reruns,
use CI maintenance > Run workflow on main with the completed run ID.
Do not retry a merely queued job. No scheduled polling.

## Before distributing

Native ARM64 validation is mandatory, not a routine development blocker.
Run Foundation checks, Controlled download integration, Audio conversion
probe and Native packaging probe on both Windows x64 and macOS ARM64 for
the final candidate SHA and review actual outcomes and logs. A skipped,
queued, cancelled or nonexecuted job is not a pass. Review the license,
source, security and frozen integration gates in distribution-review.md.
No binary upload or release is enabled by these workflows.

References:
- https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency
- https://docs.github.com/en/rest/actions/workflow-runs
- https://docs.github.com/en/rest/checks/runs

The trusted maintenance branch allowlist also includes probe/frozen-download
for the targeted native packaging experiment. Do not extend it to untrusted
forks or arbitrary branches.

## Observed retry outcome

The frozen ARM64 probe run 48590624690 succeeded on attempt 3.
CI maintenance runs 48593807364 and 48597006977 retried only the
unassigned macOS job (attempts 2 and 3), with no redundant Windows build.
The retry limit was respected. An application failure in Windows
Foundation run 48596826074 was not retried; a targeted fix on a new SHA
passed run 48597262970.

Controlled download integration now also checks the protected local MP3
verification worker and controller, with real generated audio and FFmpeg.
Relevant worker, planner and test changes trigger this existing workflow on
main. macOS additionally runs organized-publication unit tests and the offline
GUI interaction checks; this does not build or publish a distributable bundle.

On b629fc6, Windows Foundation 48603616362 and both native Controlled
download integration jobs 48603616583 passed. The Windows-only diagnostic
48602368596 verified the ctime regression fix without rebuilding frozen
binaries. Its temporary branch workflow is not part of main. Changing
protected-controller tests also triggers the existing audio conversion
probe; do not start an additional manual conversion run for that SHA.


## Playlist scope validation (10 December 2026)

On e172955, PR #1 Foundation 48606973084 and main Foundation 48607488188
passed on Windows (77 passed, 14 skipped). The feature-branch Audio conversion
48606931535 passed on Windows and ARM64, including six protected controller
tests per target and the real replaced-root regression. Both main Controlled
download integration jobs in 48607488009 passed: 11 duplicate, 10 playlist
planner, 6 playlist scope, 8 probe and 6 controller tests per target, with
real generated MP3 association/reload and no-clobber M3U8 export. ARM64 also
passed 15 native publication tests (2 platform-specific skips) and GUI checks.
The conversion workflow was automatically triggered again by the main
fast-forward; do not manually repeat conversion on the same code. The older
48603616504 ARM64 job ended cancelled without a runner or steps; maintenance
48606764064 skipped retry of the obsolete head. No frozen rebuild was needed.

https://github.com/Giumag/spot-desk/actions/runs/48607488009
https://github.com/Giumag/spot-desk/actions/runs/48606931535


## Branch lifecycle and main protection

Use short-lived feature branches and pull requests for significant changes,
and separate probe branches for technical experiments. Before deleting a
feature branch, verify its tip is reachable from main and that no unfinished
work depends on it. Delete the branch ref only, never rewrite history.
Keep probe branches only while their validation or evidence is still useful.
The three historical feature branches were verified to have zero commits
outside main on 10 December 2026.

Foundation runs on every pull request. The existing job name
`checks (windows-2022)` is retained for branch protection. The job compares
the checked-out PR merge commit against its confirmed base parent. Only
README.md and Markdown files under docs/ qualify for the documentation-only
fast path. Other changes, including non-Markdown distribution evidence,
workflow files, deletions and renames of code, run the full Foundation
suite. A failed comparison fails the check; it never grants an exemption.
Main push path filters and manual platform selections remain unchanged.

The zero-cost [Protect main ruleset](https://github.com/Giumag/spot-desk/rules/29222238)
is active: require a pull request, the GitHub Actions
`checks (windows-2022)` check, up-to-date branch, no force push and no
deletion. No bypass actors. The documentation-only PR #7 verified the
fast path (48617768906). Native controlled integration and conversion are
also triggered on applicable PRs; they are reviewed as relevant merge
gates, not globally required status checks.

## Native GUI batch evidence (10 December 2026)

Main 1cf724e passed Foundation Windows (81 passed, 16 skipped),
Controlled download integration 48610777173 on both targets, and Audio
conversion 48610777160 on both targets. The native GUI loopback test uses
real protected subprocesses, original spotDL, generated audio, native
publication, and M3U8 export; metadata retrieval and source matching are
fixtures. Live external providers and the frozen playlist dispatch remain
unverified.

https://github.com/Giumag/spot-desk/actions/runs/48610777173
https://github.com/Giumag/spot-desk/actions/runs/48610777160

## M7 audio validation (10 December 2026)

PR #12 (head b8e7489) passed Foundation 48636619376 (101 passed,
19 expected skips) and Controlled download integration 48636619392 on both
native targets, including real GUI single-track M4A, protected duplicate
verification and separate FLAC/legacy MP3 playlist scopes. PR #11 passed
both conversion jobs 48634070316 and integration jobs 48634070350. These
are synthetic loopback tests, not live provider or frozen release evidence.
