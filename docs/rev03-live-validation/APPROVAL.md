# REV-03 / BILL-01 pilot approval

Execution: UNAPPROVED
Approval revision: 2

The [canonical approval manifest](approval.json) is the source of truth for exact values. This sheet records the approver's reviewed scope and is bound to the signed manifest by its SHA-256. Approval covers the manifest and this sheet together. Review both before changing the status marker. The checked-in manifest contains no live identities, source pins, rates or authorization.

| Field to complete | Required evidence |
| --- | --- |
| Approval identity | Named approver, revision, UTC approval/expiry times, exact clean combined commit, this sheet's byte SHA-256 and the trusted approver's detached Ed25519 signature. |
| Workspace | Dedicated Windows operator and disposable encrypted workspace name, SHA-256 of `encryption.dpapi`, exact unused saved chat IDs and an approved evidence retention window. |
| S and L sources | Two distinct public, non-Intel GitHub PRs. Record exact repository, PR number/URL, target-base, merge-base and head, all changed-file pages, each required original/head path and commit, Git blob SHA, raw SHA-256 and byte length. Record both exact snapshot digests, included/excluded patterns, per-file, aggregate raw, file-count and serialized-packet limits. Confirm the source is public non-sensitive, including filenames, removed and renamed paths, and data derived from the source. |
| Outbound scope | Allow the pinned source/report data for S only to A and C, and for L only to A and B. A leads both. E is anonymous GitHub GETs. P is tool-free fixed text. M is a local usage observation. No public posting or Wiki writes. |
| A, B and C | For each route record safe account alias and owner, exact saved profile ID and model/inference profile ID, region and endpoint, binding SHA-256, approved input/output envelope and operator-enforced conditions. Use Claude Bedrock explicit bearer, Gemini Vertex explicit service account and ChatGPT OAuth with independent plan permission. |
| Quota | For each route record the authoritative source, observed UTC, valid-through UTC, reset UTC and remaining capacity expressed in worst-case bounded attempts. Record conversion evidence for provider quotas stated in tokens or weighted units. Certify that the evidence is current and certain. |
| USD and exposure | Give the aggregate USD ceiling, A/B allocations and exact model prices in integer USD micros per million tokens (ordinary input, output, cache read and cache creation), dated validity, upper token envelopes and any extra/minimum per-call exposure. Explain the provider-side control or other bounded exposure evidence for costs outside known token rates. C has a separate plan quota and no local USD estimate. |
| M budget evidence | Before L, require a protected receipt for the current UTC month: stop mode, finite positive threshold and subtotal, threshold at or below subtotal, complete cost coverage, zero unpriced requests and zero missing usage calls. ChatGPT currently contributes unpriced requests to monthly coverage. The planned A/C sequence cannot meet this gate as configured. Resolve the accounting policy separately before authorizing the pilot. |
| Optional G | Leave `diagnostic` null unless a distinct approval explicitly allows a one-attempt GPT via Bedrock check with its own account/profile, quota evidence, rates, USD allocation/ceiling and approval reference. No PR sources. |

The pilot sequence is E/P/S/M/L = 0/3/3/0/7 attempts. A/B/C = 8/3/2. Reserve full exposure for each attempt, including failure, cancellation, timeout and missing usage. Recovered validated checkpoints add zero attempts, USD reservations and inference quota. There are no replacement attempts in this pilot. Keep the 57-dispatch application limit separately enforced per frozen Final Review.

For L, each batch requires both reviewers' committed checkpoints before its lead. The first lead checkpoint unlocks batch 2, and both lead checkpoints are required for synthesis after the hold and restart.

Approver should record the operating conditions, permitted future GitHub reads and OAuth setup, provider-safe scope and data retention terms here. Enforced numeric limits and exact identities belong in the canonical JSON. Any change to the sheet invalidates its hash. If assumptions change during the pilot, stop and retain the evidence for reconciliation.
