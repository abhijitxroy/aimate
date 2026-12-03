# Large source reviews

AiMate can read GitHub files by line range with an exact commit SHA. A long line
continues at `next_line` / `next_column`; no middle section is silently omitted.
The PR manifest lists added, removed, modified and renamed sources, with head
and base commits. Both versions of changed files are required for read coverage.

`review_coverage` separates complete source reads from code correctness and
test results. Missing source versions and incomplete manifest pages remain
visible. The assistant must state coverage gaps before giving a verdict.

Review checkpoints are encrypted, scoped to a conversation and GitHub credential
configuration, and retained across restarts. They contain ranges and source IDs,
not file bodies. A resumed review must refresh PR metadata. A changed head resets
the derived coverage. Editing/deleting a chat clears its checkpoint. Private chats
keep review state only for the active turn.
Use `reset=true` on manifest page 1 for a new independent review at the same head.

Saved range pairs can be JSON lists while new reads use tuples. Their numeric
bounds are now sorted consistently, so rereading or continuing after restart
does not fail with a mixed-list/tuple TypeError. Existing encrypted checkpoints
remain usable without clearing the review or starting a new chat.

Limits remain explicit: GitHub's 3,000-file PR API cap, a 1.4 MB individual
contents-response limit, 100 cached files / approximately 8 MB per turn, and the
model's tool-round/context limits. These boundaries produce incomplete coverage,
never an invented complete review. Continue the same saved chat for larger work.

## Final Review source recovery

The three-model Final Review stores verified Git blob text and contiguous
read progress in encrypted checkpoints for the current workspace chat.
After an interruption it refreshes the manifest, verifies access to each
reused repository revision, and resumes at the first unread character.
An unchanged source can be reused only when it remains in the fresh
manifest at the same repository, path, and commit. Expired, corrupt, or
unverifiable entries fall back to the ordinary scoped fetch.
If the fetched contents disagree with the Git blob ID, Final Review stops
before starting model calls.

Recovery can be disabled with `AIMATE_FINAL_REVIEW_RESUME_ENABLED=0`.
Private chats skip these checkpoints. Editing or permanently deleting the
chat clears them. Checkpoints are eligible for reuse for 24 hours and
bounded to 3 MB of encrypted records per chat. Expired entries for a chat
are cleaned on the workspace's next Final Review. Existing limits still apply.

The 60-source fixture interrupted after 15 reads. Retry fetched 45 sources
with checkpoints enabled and 60 with them disabled. The final evidence
packets matched. Live GitHub/provider recovery remains unverified.

## Reviewer and lead recovery

An unfinished Final Review saves each bounded, validated response before
continuing. A retry on the same chat, PR, and request restores responses only
when the current evidence, provider profile, prompt, and call role match.
A changed independent report also changes the lead's input. Invalid responses
or blank summaries are retried. A ChatGPT response can be reused only while
its saved account is active and still has plan access. A complete saved review removes its model checkpoints in the
same transaction. A local process lock prevents concurrent recovery in the
same chat. Lock files are excluded from portable backups.

Model checkpoints expire after 24 hours, are encrypted, and are limited to
16 MB per chat. Private chats skip them. Disable this recovery using
`AIMATE_FINAL_REVIEW_CALL_RESUME_ENABLED=0`. Ambient Bedrock IAM responses
are excluded when no explicit credential identity is saved. Reused results
make no new provider call. The usage badge for the recovered turn reflects
new calls on that attempt, and earlier billable calls remain in usage history.

AiMate checks the workspace's monthly stop budget, then commits the review's
dispatch reservation and incomplete usage record in one database transaction
before invoking the provider. The saved review can reserve at most 57
dispatches across retries and application restarts. A timeout or lost response
still uses a slot. If the process stops after committing a reservation but
before the outbound request can be confirmed, the slot stays consumed.
Reusing a validated response uses no slot. A rejected dispatch creates no
usage record.

The ledger stores a count and a hashed identity in the encrypted workspace
database. The identity binds the conversation, repository and PR, full frozen
snapshot, reviewer profiles, lead, authorized GitHub connection, prompt
contract and output limit. Rewording the request, changing the case of the
GitHub repository in its URL, or clearing expired responses does not reset
the count. The counter survives portable backup and restore,
remains after a completed review clears its responses, and is removed with
the chat. Dispatches made before the ledger existed cannot be matched
retroactively. Private chats and saved chats with call recovery disabled
use a per-execution bound and cannot recover the cumulative count.

The report distinguishes planned stages, new dispatches, recovered stages,
cumulative reservations, remaining allowance, and unavailable or incomplete
usage for the current execution. If the ceiling prevents an unfinished stage
from dispatching, the review remains incomplete and retains its validated
work and reported usage. Hosted and live provider validation are tracked
separately from the local recovery fixtures.

## Bounded Final Review batches

Final Review freezes the current manifest and verifies all pinned source blobs
before partitioning. The [Final PR Review limits](final-pr-review.md#evidence-and-limits)
apply independently to source collection, serialized batches, provider prompts,
outputs, and the call plan. Each batch has a deterministic ID and hash. A segment
stores its original path, commit, 1-based line, 0-based column and half-open
character offsets. The saved report's line-ending code per source line uses
`_ n b r v f c d e x s u` respectively for no ending, LF, CRLF, CR, VT, FF,
U+001C, U+001D, U+001E, U+0085, U+2028 and U+2029.

On retry, existing encrypted source checkpoints are considered only for the
current conversation and current manifest. Each reused commit must still be
readable. App-level access and chat revision are checked across model dispatch
and checkpoint writes. The call key binds the full snapshot hash and exact
batch payload, stage role, prompt contract, profile, output limit and relevant
connection identity. Reconciliation also binds its complete independent inputs.
Changed evidence invalidates derived reports while unchanged still-authorized
source versions may be reused. Existing 24-hour retention, workspace isolation,
private-chat behavior, and 3 MB source / 16 MB call quotas remain.

The original model checkpoint format is invalidated by the new request contract.
Recovery reuses validated, durably stored stages and continues missing work.
A completed turn clears matching call checkpoints transactionally. If a provider
completed a request before its validated result was saved, a retry may bill
again. Stop, timeout, budget limit, and revoked access do not complete a review.
Live GitHub/large-PR and provider validation remain open.
