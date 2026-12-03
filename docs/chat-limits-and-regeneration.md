# Chat limits and reply regeneration

Under Connections & settings → Admin → Chat limits, the workspace owner can
lower the limits below. New requests use the current policy. Changes do not
truncate saved conversations or interrupt replies that are already running.

| Setting | Range | Default |
| --- | ---: | ---: |
| Simultaneous replies per workspace in one service process | 1–3 | 3 |
| Recent turns included as automatic transcript context | 0–10 | 10 |
| Question characters | 1–30,000 | 30,000 |
| Chat request bytes, including streamed bodies | 1,024–12,000,000 | 12,000,000 |
| Attachments per request | 0–6 | 6 |
| Images per request, included in the attachment limit | 0–4 | 4 |
| Output tokens per supported model call | 512–32,768 | 32,768 |

The output limit can only reduce the existing model budget. It applies to
messages-based providers and Bedrock OpenAI Responses. ChatGPT sign-in retains
its provider-managed output behavior. Existing file size/type, tool context,
request-rate and public-showcase limits still apply. Missing or invalid stored
settings use the bounded defaults. Set `AIMATE_CHAT_LIMIT_SETTINGS_ENABLED=0`
to hide the editor and use those defaults. Provider-specific context limits can
still be lower than the workspace limits.

For a saved reply, use the Askbar model selector and choose **Regenerate with
selected model** beneath the reply. AiMate keeps the original question, reply
and attachments. The alternative is expandable beneath the original. It uses
read-only tools and can incur additional provider usage. Reposting the same
request ID does not start another provider call, including after an interrupted
stream or a failed save. Starting a new attempt explicitly sends a new request.

Regeneration is unavailable in temporary chats, showcase and demo, and cannot
replace a Final Review. An older image-only preview may lack its replay bytes.
If the original attachment is unavailable, the request stops before calling
AI. Set `AIMATE_REPLY_REGENERATION_ENABLED=0` to hide the action without losing
saved alternatives. Cross-process regeneration uses the same local workspace
filesystem; shared multi-host workers are outside the verified setup.
