# Final PR review

Normal **Review** uses one model. **Final PR review** uses the panel saved in
your own workspace, then asks its lead model to reconcile the independent reports.
Configure it once; later reviews reuse it until you change Settings.

1. Save an AI connection in **Connections & settings → AI model**.
2. Open **Final PR review panel**. Save that connection as a named profile,
   select its model and mark whether it may handle Organization/Intel or
   Non-Intel data. Keys stay in encrypted storage; they do not go into chat.
3. **Check access** explicitly invokes that model with a tiny test prompt.
   Catalog presence alone does not establish access. Repeat for the connections
   and models you want. Switching the active AI connection preserves these profiles.
4. Select two to six distinct models and a lead, then **Save panel**.
   Latest Claude Opus is suggested when you have saved and checked it.
5. Choose **Final PR review** in the askbar Style dropdown. Include one full PR URL.
   Ambiguous/missing targets cause a question before source fetching.

The panel belongs to the signed-in user's workspace and survives restart. Another
user cannot read or replace it. Changing a saved credential requires refreshing
the affected profile and checking it again. Removing a profile invalidates a panel
that selected it; AiMate will not silently substitute another model.

## Evidence and limits

AiMate freezes the complete ordered changed-file manifest, target-base, merge-base
and head before any model call. It verifies each required version against its Git
blob and records the original UTF-8 SHA-256, line count and source coordinates.
Modified and renamed files require both versions. The saved snapshot preserves
line endings as well as the original paths and commits.

Small packets still use one independent call per reviewer and one lead call.
Larger packets use the same deterministic source batches across the panel.
Batches keep files whole when they fit and split long sources at original lines
or columns. Each batch includes its own hash and the global snapshot hash.
AiMate verifies contiguity and reassembles each source against its original hash
before dispatch. A reviewer can cite only visible text in its assigned batch,
and a citation must also match the exact path, commit, original line and quote
in the global snapshot.

Independent reviewers run at most two at a time and process their own batches
sequentially. Each lead reconciliation sees the batch and all independent reports
for it. A final bounded lead call summarizes all reconciliations and coverage.
The app preserves the cited stage findings and compares them across the full set.
Missing reviewers, failed reconciliation or failed synthesis leave the review
incomplete. A compact coverage summary shows finished stages, new calls, reused
work, and missing usage counters. Saved and private chats keep their existing
persistence behavior. Expand **Independent reviewers** for details.

**Lead comparison → finding provenance** shows retained, omitted, location-only,
and lead-only findings and severity differences. Repeated attribution does not
inflate counts. A location match can describe distinct failures. Source quotes
and model agreement do not establish that a claim is correct. Disable the
comparison display with `AIMATE_FINAL_COMPARISON_ENABLED=0`.

| Limit | Final Review |
| --- | --- |
| Changed files / required source versions | 80 / 100, unchanged. GitHub's manifest API caps at 3,000 changed files. |
| Individual / total raw UTF-8 source bytes | 300,000 / 400,000. The underlying scoped GitHub response cap remains 2,000,000 bytes. |
| Frozen evidence | Up to 640,000 serialized UTF-8 bytes, replacing the 180,000-character single-packet limit. |
| Batch envelope | Up to eight batches, each with up to 56,000 serialized UTF-8 bytes of source segments. Exact size depends on escaping and file boundaries. |
| Provider input | Up to 108,000 serialized prompt and instruction bytes per call, including lead reports. Request text is capped at 20,000 serialized UTF-8 bytes. These are local context estimates. A provider with a smaller window can decline a stage. |
| Provider output | Up to 8,192 requested output tokens on messages adapters, subject to the workspace output limit. ChatGPT sign-in uses a local streamed byte guard because its adapter lacks a validated provider-side token cap. Local report text is capped at 100,000 UTF-8 bytes and the validated stage report at 5,000 bytes. |
| Inference calls | Two to six reviewers, two in parallel. The plan has `(R + 1) × B + 1` stages for `B` batches and `R` reviewers, or `R + 1` stages for a small review. A saved frozen review can reserve at most 57 provider dispatches across retries and restarts. |

These independent limits bound ingestion, memory, per-call context, and repeated
inference. Final Review rejects incomplete manifests, unsupported or protected
sources, and absolute-limit violations before starting a model. It checks the
live PR and permission to read pinned commits before each stage and revalidates
the complete manifest before lead processing and again before accepting results.
A changed head, base, manifest, profile, or access blocks a completed result.

The source review does not execute tests, inspect CI, or collect unchanged
external dependencies and design documents. A source-complete review is still a
review assessment. It does not certify correctness or grant merge approval.

## Providers, privacy and usage

Profiles support the existing Claude/Bedrock, GPT via Bedrock, OpenCode gateway,
Gemini/Vertex, personal Anthropic and local signed-in ChatGPT adapters. These use
inference APIs, not terminal agents or arbitrary CLI execution. OpenCode/Codex and
geographic routes do not count as extra votes for the same underlying model.
Local LLM is excluded from this final-review mode.

Personal ChatGPT/Anthropic profiles cannot be marked for Intel data. Intel targets
and internal references require organization profiles. The profile label is a
user-selected data permission, not a declaration that a provider is company-approved:
only mark an organization route when your organization permits it.
Credential JSON and tokens are encrypted and omitted from public profile responses.

The app shows the planned call count before dispatch. Every new invocation is
metered through **Usage & billing**. Before each new model call, stop mode checks
recorded spend. Parallel calls already in flight may finish. Unknown provider
usage remains unavailable and any known token subtotal is labeled partial. The Responses
adapters report inclusive input in the review summary. Billing separates cached input
only when the provider supplies a valid nested partition. Missing or invalid counters
remain incomplete, including when the provider explicitly reports zero total input.
Recovered stages make no new call. A cancelled call or a lost response can have
an unknown outcome. Provider-reported usage is retained when available, even if
the resulting findings fail validation.

Disable the independent module with `AIMATE_FINAL_REVIEW_ENABLED=0`; normal reviews,
chat and saved data remain usable. Existing portable encrypted backup includes its
tables and saved chat metadata.
