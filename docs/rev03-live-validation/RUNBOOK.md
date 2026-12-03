# Controlled REV-03 / BILL-01 runbook

Status **UNAPPROVED**. Do not provision real provider access, collect live quotas or execute this sequence as part of offline verification.

The proposed A/C small review and the ChatGPT profile check leave unpriced entries in current monthly accounting. Under the existing accounting rules, the full sequence cannot pass M. Resolve this separately with the approver before any paid step. Never remove real usage records, assign an arbitrary zero price, or use another workspace to get a passing receipt.

## Provision after separate authorization

1. From a clean isolated checkout, reverify PR #14 `04f55c86d85c9c7c0ac2a3affe4d552c96599563`, PR #15 `cc24e2cf1c092e3749ac70603cfbe778efe2030e`, integration `1156fe3db032df705e8e64febbcf902385b49965` and main `9e1a7f31dd8350e59750ebeac3b7b26db61f5ff7`. Reconcile any newer SHA with the approver. Build and verify a clean local combination containing the two engine changes and this lab. The integration-only checkout lacks the required engine. Sign the exact combined checkout commit after verification. Keep dependency installation, the Python executable and import paths controlled. Disable unapproved network/endpoint overrides for the lab process; if policy requires one, stop and obtain a compatible transport policy.
2. Under the designated Windows user, provision `%LOCALAPPDATA%\AiMate-REV03-Approval` on a local disk. Restrict write access to the ledger/workspace to this dedicated account; independently provision and verify the approver's raw 32-byte Ed25519 `authority.pub`. The approver holds the private key off the lab. Preserve the authoritative key fingerprint out of band and protect the trust files against ordinary operators. The lab never creates a signing key. Do not sync, share or restore this directory. Keep the ordinary AiMate app and other clients away from the pilot accounts and workspace. Confirm time sync, OS ACLs, egress destinations and any proxy policy out of band.
3. Use a fresh encrypted workspace under `workspaces/<name>` inside this directory. Provision saved named Non-Intel profiles and two empty saved chats via the established isolated app settings flow, with provider inference egress denied there. Connection tests, catalog discovery and normal chats are outside this setup. Arrange separately approved OAuth consent if needed, then close the settings instance. Record only the profile IDs, safe aliases/owners and the approved key file SHA-256. The operator's provider account evidence must confirm ownership, region, model and entitlement separately for each route. Use the verified profile fingerprint recipe below. Do not put provider configuration or OAuth records in the approval package.
4. Under separate read-only GitHub approval, obtain the raw PR metadata, compare response, all file pages and each pinned source via anonymous GitHub reads. Validate required Git blobs independently against an authorized clone or equivalent evidence. Replay those responses offline through the same `app.final_review_evidence.read_manifest` / `collect` using fixture services and the dedicated repository settings. Record `read_manifest`'s manifest object, `collect`'s `hash`, and `source_map(packet['sources'])`. Use `packet['coverage']['raw_bytes']` and the encoded packet size to set the signed bounds. S must be unstaged and L must have exactly two staged batches. A required file that violates approval disqualifies the PR. Keep source material only in the approved retention location.
5. Fill [APPROVAL.md](APPROVAL.md) and all values in [approval.json](approval.json). For each binding, calculate `tools.rev03_live_validation.approval.digest([profile_id, scope, ai, account_binding, alias, owner])` locally using the exact saved profile and provider settings from encrypted storage. A/G account binding in the array is `None` and the AI configuration incorporates the explicit bearer key. B uses `[effective_project, service_account_email]`; C uses the local active OAuth account ID. Emit only the resulting SHA-256. The safe alias is the saved profile name. Physical account ownership/destination policy remains attested by the operator. G's diagnostics remain separately approved and optional.
6. Recheck the account-limited egress, quota and worst-case price evidence. C requires affirmative permission for plan consumption, a verified owner/account and a conservative quota envelope because the OAuth adapter does not send a provider output-token cap. For A/B/G independently account for input/output/cache, hidden processing, context and billing/ceilings. Ask the approver to accept the operator-only residuals in the [readiness report](READINESS.md). Cross-check approved source scope, model output limits and current console values. Put the approved `APPROVAL.md` bytes and canonical `approval.json` in the protected directory and have the trusted approver sign exactly the JSON bytes. Serialize with `approval.encode(data) + b'\n'`, set `approval_document_sha256` from the final Markdown bytes and save the raw 64-byte signature as `approval.sig`. The final JSON must carry `authorized: true`, and the approved sheet must carry `Execution: APPROVED` and the same numeric revision. Do not edit files after signing. The default checked-in copies stay unapproved.

## Execute only after independent authorization

From the verified combined checkout, with the approved Python runtime:

```powershell
python -m tools.rev03_live_validation.lab enroll
python -m tools.rev03_live_validation.lab inspect
python -m tools.rev03_live_validation.lab E S
python -m tools.rev03_live_validation.lab E L
python -m tools.rev03_live_validation.lab P A
python -m tools.rev03_live_validation.lab P B
python -m tools.rev03_live_validation.lab P C
python -m tools.rev03_live_validation.lab inspect
# Confirm the saved A/C panel with A as lead in the isolated setup.
python -m tools.rev03_live_validation.lab S
# Configure the disposable workspace's known UTC month stop threshold, then close the settings process.
python -m tools.rev03_live_validation.lab M
# Stop here unless M printed VERIFIED. A legitimate local accounting correction can be inspected by rerunning M.
# Restore the previous threshold and select B in place of C in the saved panel. Close settings again.
python -m tools.rev03_live_validation.lab L-pause
python -m tools.rev03_live_validation.lab inspect
# The command exits at the deliberate hold. Restart under the same Windows user.
python -m tools.rev03_live_validation.lab L-resume
python -m tools.rev03_live_validation.lab inspect
```

| Step | Expected result and evidence |
| --- | --- |
| E | Both exact snapshots, no inference. Recheck source manifest equality, all required blob IDs and bytes, and approved batch plan. No modifications to GitHub. |
| P | One fixed tool-free attempt per approved route in A/B/C order. Compare local receipts and authoritative usage separately, including partial counters. A failed or ambiguous access result stops the pilot; do not repeat P. |
| S | Three dispatches, zero recoveries, exactly 3/57. Inspect the saved independent and lead reports using an approved read-only workspace viewer. Compare pins, lines, evidence and model identity. Inspect ChatGPT plan and account records separately if approved. |
| M | Zero calls. Require `stop`, the current UTC month, finite positive threshold and subtotal, threshold at or below subtotal, `reached`, complete coverage, zero unpriced requests and zero missing usage calls. `VERIFIED` stores those facts in the protected ledger. `NOT VERIFIED` clears any earlier receipt and keeps both L commands blocked. Restore the previous threshold only after verification. |
| L | Both batch-1 reviewer checkpoints precede the batch-1 lead checkpoint. That lead unlocks the batch-2 reviewers, followed by the batch-2 lead. `L-pause` runs batch 1 first and reuses its three checkpoints while running batch 2. At pause, require six validated checkpoints and 12 pilot reservations. A fresh CLI process revalidates the current-month M receipt and recovers all six checkpoints before A dispatches synthesis. Require 7/57 for L, 13 pilot reservations and A/B/C totals 8/3/2. Larger context limits remain unverified. |
| G, optional | Run `python -m tools.rev03_live_validation.lab G` only under its separate signed approval. One bounded fixed-prompt attempt. A success verifies only that outcome. Verify terminal usage only if a failed/incomplete response independently exposes counters; never deliberately exceed the envelope to force failure. |

Review `inspect` after each paid step. A `null` estimate or unknown/partial coverage is unavailable usage. Never treat it as zero or release its reservation. All attempted exposures are retained, including in-flight and cancelled calls. An observed token-bound breach latches a stop. Continue only while assumptions remain valid and reconciliation agrees with the authorized plan. Use a provider-side hard ceiling or dedicated bounded exposure evidence; the lab cannot observe an invoice or other consumers before a request. The workspace monthly estimate is an independent second guard.

## Stop and retain evidence

Stop if pins, GitHub access, data scope, approved configuration, prices/quotas or expected receipts change. A consumed slot with missing checkpoint is an unresolved attempt; do not retry it. All subprocesses use the same DPAPI-bound ledger. If the manifest expires, revoke it or preserve a read-only copy. Do not re-enroll, edit ledger rows, restore an older database or change accounts to recover allowance. A subsequent pilot needs explicit review and an independently reconciled enrollment workflow.

Keep signed scope, exact pins and digests, per-stage receipts, reconciliation, usage coverage, invoice/quota evidence, UTC times and hold/resume summaries under the approved retention policy. Record provider request IDs only if separately permitted. Preserve the encrypted workspace and ledger for audit until reconciliation; no raw traffic, tokens, detailed provider errors or plaintext configured records. Revoke temporary credentials/OAuth grants and retire only the disposable workspace with authorization, after handles close. Prior charges, quota consumption and external audit logs can persist.
