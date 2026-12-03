# Batch 04 release validation

This record covers integration commit `2c1c49a5c6b4871197edf09829c5a8d605c7afc0`
(tree `05d806eceedb2db78e0f7c38702bcd91f5efa23d`). Run each check with
synthetic workspaces, designated test identities and authorized sources only.

## SEC-02 Windows backup and restore

- All 16 Windows portable-backup tests passed. These include real DPAPI,
  competing destinations, temporary and persistent file locks, failure
  preservation, retry after interrupted export and abrupt child termination
  before publication.
- Five assertions against the actual PowerShell wrapper passed. An existing
  destination was rejected, its file was preserved, offline dependency failure
  propagated as a nonzero exit, no new destination was published and archive
  bytes were unchanged. A separate attempt to provision the pinned bootstrap
  dependencies could not resolve `cryptography>=43,<47` using the available
  package index. Full wrapper success and password prompt validation remain open.
- The export stages encrypted bytes, flushes the file before publication and
  uses no-overwrite publication. Queries after process termination do not
  establish that the destination directory entry survived abrupt power loss.

To close the physical gate, record Windows build, Python launcher version,
filesystem, device type and available space on two designated test devices.
Create an encrypted synthetic workspace with saved chats and attachments,
export it through the documented workflow and record the archive SHA-256.
On the second device, use a fresh destination and run `Restore-AiMate.ps1`
with the transferred archive and an approved dependency source. Verify the
saved-record counts, file hashes and a reopened chat. Try a wrong password and
an existing destination and verify nonzero exits and unchanged archive and
destination hashes. For crash durability, use a disposable VM or approved
scratch disk and interrupt power around publication. Reboot and verify any
published archive is complete, earlier archives survive and interrupted
exports can retry. Record each crash point and filesystem recovery result.

## DOC-01 Office previews

Five local Office tests and one real Windows Chromium test passed on the
integration source. Synthetic Word, Excel and PowerPoint fixtures covered
section/sheet/slide navigation, hidden content, malformed structure, ignored
external targets, original bytes on download and saved previews after reload.
The source worktree and fixture server are local browser evidence. A clean
installed application still needs its own test.

On an approved Windows installation of the same revision, use a fresh
workspace and fixture provider. Attach `plan.docx`, `cells.xlsx` and
`slides.pptx` from `tests/fixtures/office`, open each page or tab and verify
visible content against the fixture. Download each original before reload and
hash it. Reopen the saved chat after restarting and check that the preview
remains and the original is unavailable as documented. Repeat with an empty,
corrupt, encrypted, legacy and near-limit file. Use benign macro/embedded
object/external-relationship fixtures. Confirm no active content runs or
external request occurs and a subsequent valid upload still works. Record
peak process memory and elapsed time for near-limit files, the installed
revision and launcher details. Do not use work documents or live AI.

## Live source and provider checks

The following gates remain open. Fixture and loopback tests verify those local
paths only. Obtain approval for the targets and use an isolated workspace with
short-lived, least-privilege test access. Keep tokens out of logs and artifacts.

| Gate | Required approved access | Run and verify |
| --- | --- | --- |
| SRCH-02 Jenkins | Read-only controller job/build with progressive logs, archived JUnit, Annotations and build identity | Capture baseline source lengths, cursor headers and report counts. Stop the test worker after committed pages, restart with the same store and compare output hashes, ranges and page requests. Repeat on UTF-8 boundaries, empty/live logs, controller interruption and repeated polling. Measure skipped and duplicate requests. |
| SEC-03 Intel OIDC | Approved nonproduction registration, callback URL, issuer/JWKS, test users and owner-defined role mapping | Sign in and switch accounts. Verify expiry, revoked access, issuer/audience/nonce rejection and absence of inherited permissions. Exercise an authenticated request after revocation. Record statuses without token or claim values. |
| REV-02 Final Review | Dedicated read-only GitHub test PR, approved provider profiles/model IDs, test identity and explicit call/spend scope | Pin the head and interrupt after several source and reviewer commits, then again during final save. Verify actual source and per-model dispatch counts and consolidated-report equivalence. Change GitHub access, OAuth binding or pinned head and confirm no unauthorized or stale reuse. Interrupt before results commit and record the unavoidable replay window. |

Live benchmarking, promoted case sharing and SQ-07 stay in the existing
decision queue. This validation does not authorize live inference, new source
configuration or repository publication beyond reviewable draft changes.
