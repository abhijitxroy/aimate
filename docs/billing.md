# Usage and billing

AiMate records chat, routing and billable connection-test requests without
storing prompts in the usage ledger. Completed provider token reports supply
day/model totals and cache-token rates. Failed, interrupted or restarted
requests without a report remain visible with unknown tokens and cost. A price
requires both reported input and output counters. An explicit zero is valid.
Older records that cannot distinguish a missing counter from zero retain their
reported token totals but cannot establish an estimate. Mixed totals show
known usage only. Invoice differences are unavailable where recorded usage
for the model is incomplete. Per-call estimates require enough validated
provider counters to price that call. Null and invalid counters are recorded
as coverage reasons without retaining the raw provider payload. Unknown cache
partitions and unresolved thinking-token counts make estimates unavailable.
Model and day summaries, exports and invoice comparisons include coverage.

Enter your own USD prices per million tokens. The monthly UTC budget can warn
or stop new requests once the known estimate reaches the limit. Below that
threshold, an incomplete ledger shows **Budget coverage unknown**. Stop mode
continues to enforce the known subtotal as its threshold. For a hard spending
limit, use the provider's own controls. Requests
already running, unknown usage and other applications can exceed this budget.
It is a local request guard, not an AWS spending cap.

Usage completion writes the ledger entry and reservation status in one
transaction. Dashboard and monthly stop-budget calculations read a consistent
snapshot. A call still in progress at that snapshot has unknown cost. Once its
priced usage is recorded, the next budget check includes it.

The bill comparison accepts a month, exact model and billed USD amount from
your provider invoice; repeated entries replace that model/month amount.
Differences can include other clients, taxes, rates or missing usage.
AiMate does not fetch organization invoices using an inference key.
ChatGPT subscription limits and charges remain with OpenAI.
