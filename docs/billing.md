# Usage and billing

AiMate records chat, routing and billable connection-test requests without
storing prompts in the usage ledger. Completed provider token reports supply
day/model totals and cache-token rates. Failed, interrupted or restarted
requests without a report remain visible with unknown tokens and cost. A price
requires both reported input and output counters. An explicit zero is valid.
Older records that cannot distinguish a missing counter from zero retain their
reported token totals but cannot establish an estimate. Mixed totals show
known usage only. Invoice differences are unavailable where recorded usage
for the model is incomplete.

Enter your own USD prices per million tokens. The monthly UTC budget can warn
or stop new requests once the known estimate reaches the limit. Requests
already running, unknown usage and other applications can exceed this budget.
It is a local request guard, not an AWS spending cap.

The bill comparison accepts a month, exact model and billed USD amount from
your provider invoice; repeated entries replace that model/month amount.
Differences can include other clients, taxes, rates or missing usage.
AiMate does not fetch organization invoices using an inference key.
ChatGPT subscription limits and charges remain with OpenAI.
