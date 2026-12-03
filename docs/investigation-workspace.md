# Investigation workspace

Open a saved chat's menu → **Investigation workspace**. Choose Ticket → PR → build, PR review or Build investigation. Save the target, checklist and a multiline checkpoint. **Continue in askbar** saves progress and prepares a follow-up; press Ask yourself to run it.

The checkpoint survives restart and follows the chat when moved. Relevant continuation/review/debug questions receive the compact checkpoint in both AI providers. Checklist ticks are operator notes, not verified findings.

Read evidence comes only from actual tool results saved in the same chat's last 50 turns, with at most 40 source links. Links outside current configured scope are hidden. Source timestamp, result fingerprint and explicit page/coverage limitations are shown. A historical read is not proof of current access or correctness; mutable sources must be rechecked.

The workspace uses the account's encrypted database and portable backup. Private/session-only chats do not create durable checkpoints. Its save/continue buttons do not call a model, run code or change GitHub/Jira/Jenkins.

For UTF-8 Jenkins progressive logs, the returned byte cursor stops before any
character split at AiMate's local page limit. Resume with that cursor to read
the whole character on the next page.

## Durable Jenkins evidence

In a saved chat, ask for a completed, numbered Jenkins build and specify the
log or JUnit report. AiMate saves separate progress for each kind in the
encrypted workspace database before returning a page. It records page
boundaries and fingerprints. To recover page text, AiMate reads the source
again with current access. Chat edits clear the obsolete checkpoints, and
deleting the chat removes them. Full encrypted backups retain the checkpoints.

After an interruption, continue at `next_start`. If a page committed before
its tool result arrived, replay its saved start from `page_starts` before
continuing. Replaying a page leaves the frontier unchanged. Polling a finished
checkpoint returns its existing coverage without adding another page. On a
fresh read after restart, AiMate verifies the numbered build and the saved
prefix before resuming. A changed build timestamp or connection starts a new
checkpoint from zero. Changed evidence in the saved prefix requires a fresh
read in a new chat.

Partial responses, nonadvancing cursors, and offsets that contradict the
received bytes leave the saved frontier unchanged. Controllers that transform
console annotations may report offsets that cannot be verified against the
plain-text response. The tool reports that gap. Reports cover enumerated
suites and up to ten sampled cases per suite. The tool treats active builds
and evidence beyond the 128-page limit as unverified.

Set `AIMATE_JENKINS_CHECKPOINTS_ENABLED=0` to disable the tool while preserving
saved progress and ordinary Jenkins reads. Local tests use a loopback Jenkins
fixture and separate Windows processes, including interruption during a
database write. Live controller annotation behavior, JUnit pagination and a
physical-device restart remain open under SRCH-02.
Durable log reads reject malformed UTF-8 without advancing the checkpoint.
When a valid character crosses the local page boundary, the next read starts
at that character's first byte.
