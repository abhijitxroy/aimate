# REV-03 / BILL-01 live readiness

Execution remains **UNAPPROVED**. The guarded lab requires the expanded Final Review and usage adapters from the verified PR #14/#15 combination.

| Control | Result | Boundary |
| --- | --- | --- |
| Explicit authorization and approval hash/revision | PASS (offline) | Signed canonical JSON, trusted Ed25519 public key, exact document digest, fixed Windows ledger, checkout and workspace identity. Default denies. |
| Exact GitHub source scope | PASS (offline) | Two public PRs, signed pins, full manifest, exact blob IDs and byte limits. Restricted anonymous GitHub GETs and rechecks precede dispatch and cached recovery. Actual GitHub access and source contents remain unverified. |
| Provider destinations and approved configuration | PASS (offline) | Separate A/B/C and optional G routes, exact profile/configuration fingerprint and egress targets, local ChatGPT account and consent check. Physical ownership, data residency, actual entitlements and upstream account state are operator evidence. |
| 13-attempt pilot and separate G slot | PASS (offline) | Fixed SQLite ledger, immediate write transactions, DPAPI-bound integrity key and retained reservations. Slot duplication and alternate workspace limits are rejected. The regular app and other tools are outside the lab boundary. |
| M stop-budget gate | PASS (offline) | Only a protected receipt with a finite positive threshold and subtotal, complete coverage and zero unpriced or missing usage unlocks L in the same UTC month. A failed recheck invalidates the receipt. A generic milestone cannot grant access. |
| L stage ordering | PASS (offline) | Both saved validated reviewer checkpoints precede each batch lead. Batch-1 lead unlocks batch 2. Both validated leads, the pause and a valid M receipt are required before synthesis. A returned response alone does not unlock a dependent stage. |
| Full A/C pilot under current accounting | GAP | ChatGPT plan usage is currently counted as unpriced in monthly coverage. Even a `reached` status after S cannot verify M. Keep the live sequence blocked pending separately approved accounting treatment. |
| 57-dispatch frozen-review ceiling | PASS (offline) | Native app reservation remains in its own metering transaction. Six validated recoveries reserve zero new pilot or app dispatches. |
| Known exposure, concurrency and unknown usage | PASS (offline) | Worst-case USD micros are reserved before the call, including in-flight/unknown/cancelled outcomes. Complete reported counters can produce a known estimate; reservations are never refunded by the lab. ChatGPT quota is tracked in a separate attempt envelope. |
| Actual bills, provider quotas/model limits and hard spend | GAP / NOT VERIFIED | Dated evidence and provider-side controls are operator-enforced. Local bounds cannot prove actual pricing, other client spend, hidden billing or quota, or enforce a provider server's token limits. |
| Trust installation and host rollback | GAP | The approver's key anchor, Windows ACLs, dependencies and system clock are trusted. A machine administrator or user who can replace the trusted key and ledger, roll back host storage or run a different client is outside this local control. No multi-host ledger or replay after manual restore. |
| Live large-PR, ChatGPT and billing behavior | NOT VERIFIED | No live GitHub source reads, provider account checks, quota queries, OAuth or inference performed as part of offline engineering. Local fixtures are not provider evidence. |

Before authorization, fill the [approval sheet](APPROVAL.md), confirm dedicated accounts and the signed frozen checkout, and approve residual operator controls and evidence retention. An interruption before final report persistence can leave a billable attempt in reserve. The pilot never grants a replacement slot. A changing PR can move immediately after a GitHub response; input remains pinned to the already verified immutable source packet. Stop at the next failed recheck.

## Local verification

Windows fixtures on the exact PR #14/#15 combination passed 59 focused tests
and all 527 integration tests. The real monthly aggregator returned `reached`
with partial coverage in a fixture. M rejected it, and L made no provider
dispatch. With a verified synthetic receipt, the lab recorded E/P/S/M/L =
0/3/3/0/7 and the required predecessor order, then recovered six stages and
dispatched only synthesis after reopening the large review. The native app
test blocked dispatch 58. The integration-based draft passed 15 lab tests
with two combination-only cases skipped, and 70 unit tests. Ruff, 60
JavaScript syntax checks, Pages consistency and Pages package smoke passed.
