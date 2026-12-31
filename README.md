# AiMate

[![Tests](https://github.com/abhijitxroy/aimate/actions/workflows/tests.yml/badge.svg)](https://github.com/abhijitxroy/aimate/actions/workflows/tests.yml)

A standalone, local, single-operator app for asking questions across your GitHub
repositories, Jira projects and Jenkins jobs. Built from scratch with FastAPI,
ChatGPT Responses or Claude tool calling, SQLite and plain browser JavaScript.

**[Try the public demo →](https://abhijitxroy.github.io/aimate/)**

The public demo opens the AiMate console with sample projects, a sample chat,
and scripted replies. Try asking about the sample build or adding a To-do.
Changes reset on reload. Live AI and authorized project access use the local
Python application.

**[Set up real GitHub questions →](docs/live-setup.md)** — add AI access and one
repository. Public GitHub repositories can be read without a token.

For local ChatGPT access, choose **ChatGPT account → Continue with ChatGPT**
in Settings, review permission on OpenAI's page, then select an available model.
Plan eligibility and a real answer must be verified with your own account.
No ChatGPT password or API key is entered in AiMate for this flow.

## AiMate console walkthrough

Explore the console and its tools. Click any screenshot to open it at full size.
Screenshots use sample or sanitized data. Controls vary by edition and provider. Try the [browser demo](https://abhijitxroy.github.io/aimate/)
or follow the [local setup guide](docs/live-setup.md) for live model and service access.

<table>
  <tr>
    <td width="42%" valign="middle">
      <h3>One workspace for investigations</h3>
      <p>Follow a review in the same workspace where you keep your project chats, connections, and source references.</p>
      <p>A single conversation can bring together evidence from a change, an issue, and a build. Supported service writes require your confirmation.</p>
    </td>
    <td width="58%" valign="middle" align="center">
      <a href="docs/assets/aimate-walkthrough-overview.webp"><img src="docs/assets/aimate-walkthrough-overview.webp" alt="Full AiMate console with project navigation, a sample review, the Askbar, and the system monitor." width="420"></a>
    </td>
  </tr>
  <tr>
    <td width="42%" valign="middle">
      <h3>Ask AiMate bar</h3>
      <p>Write a prompt, attach context, and choose how AiMate should respond. The available model and mode choices depend on your setup.</p>
      <p>The controls sit beside the prompt, so you can adjust a single request without switching views.</p>
    </td>
    <td width="58%" valign="middle" align="center">
      <a href="docs/assets/aimate-walkthrough-askbar.webp"><img src="docs/assets/aimate-walkthrough-askbar.webp" alt="Askbar with formatting tools, model selection, Final Review, private mode, and attachments." width="420"></a>
    </td>
  </tr>
  <tr>
    <td width="42%" valign="middle">
      <h3>Final Review</h3>
      <p>Configure reviewer models and pick a lead model to synthesize their findings.</p>
      <p>The result can bring independent findings together in one review, with disagreements and gaps visible before you act.</p>
    </td>
    <td width="58%" valign="middle" align="center">
      <a href="docs/assets/aimate-walkthrough-final-review.webp"><img src="docs/assets/aimate-walkthrough-final-review.webp" alt="Final Review panel with sample reviewer models and a lead model selector." width="340"></a>
    </td>
  </tr>
  <tr>
    <td width="42%" valign="middle">
      <h3>Connections &amp; settings</h3>
      <p>Set up model access and connect the services you use for engineering work. Availability depends on your installation and account.</p>
      <p>Model and service connections have their own settings, so you can change a provider without reorganizing your project chats.</p>
    </td>
    <td width="58%" valign="middle" align="center">
      <a href="docs/assets/aimate-walkthrough-settings.webp"><img src="docs/assets/aimate-walkthrough-settings.webp" alt="Connections and settings with example provider setup and an automatic model policy." width="340"></a>
    </td>
  </tr>
  <tr>
    <td width="42%" valign="middle">
      <h3>Appearance</h3>
      <p>Choose a theme and adjust the console typography, chat width, or transparency to suit how you work.</p>
      <p>Theme previews let you see the color palettes before selecting one.</p>
    </td>
    <td width="58%" valign="middle" align="center">
      <a href="docs/assets/aimate-walkthrough-appearance.webp"><img src="docs/assets/aimate-walkthrough-appearance.webp" alt="Appearance controls for themes, typography, and transparency." width="280"></a>
    </td>
  </tr>
  <tr>
    <td width="42%" valign="middle">
      <h3>Usage &amp; billing</h3>
      <p>See recorded tokens, model calls, estimated spend, and budget information over the selected period.</p>
      <p>Partial estimates are identified on the dashboard, so gaps in pricing data are visible alongside usage.</p>
    </td>
    <td width="58%" valign="middle" align="center">
      <a href="docs/assets/aimate-walkthrough-usage.webp"><img src="docs/assets/aimate-walkthrough-usage.webp" alt="Usage and billing showing sample spend, token counts, call volumes, and a monthly budget." width="420"></a>
    </td>
  </tr>
  <tr>
    <td width="42%" valign="middle">
      <h3>Bedrock token expiry alerts</h3>
      <p>In workspaces with TokenGen, the notification bell warns you when your Bedrock token has less than 24 hours left. Open the alert to see the expiry time in UTC.</p>
      <p>Open TokenGen in AiMate or your usual browser to generate a new key. Follow the link to <strong>AI model settings</strong>, paste the key and select <strong>Connect</strong> to save and test it.</p>
    </td>
    <td width="58%" valign="middle" align="center">
      <a href="docs/assets/aimate-walkthrough-alerts.webp"><img src="docs/assets/aimate-walkthrough-alerts.webp" alt="AiMate notification showing the Bedrock token expiry time and links to TokenGen and AI model settings." width="384"></a>
    </td>
  </tr>
  <tr>
    <td width="42%" valign="middle">
      <h3>Tools at your fingertips</h3>
      <p>Open Favorites, Utilities, My Diary, To-do, and usage from the workspace sidebar.</p>
      <p>The shortcuts stay alongside your projects and recent chats, where you can return to the investigation quickly.</p>
    </td>
    <td width="58%" valign="middle" align="center">
      <a href="docs/assets/aimate-walkthrough-tools.webp"><img src="docs/assets/aimate-walkthrough-tools.webp" alt="AiMate sidebar with sample projects and shortcuts for Favorites, Utilities, My Diary, To-do, and usage." width="185"></a>
    </td>
  </tr>
  <tr>
    <td width="42%" valign="middle">
      <h3>To-do</h3>
      <p>Capture a follow-up, assign it to a project, and track priority, progress, and completion evidence.</p>
      <p>A conversation can produce a workspace task, and the task list gives you a place to record how the follow-up was verified.</p>
    </td>
    <td width="58%" valign="middle" align="center">
      <a href="docs/assets/aimate-walkthrough-todo.webp"><img src="docs/assets/aimate-walkthrough-todo.webp" alt="To-do form with priority and project controls, filters, and sample completed tasks." width="405"></a>
    </td>
  </tr>
  <tr>
    <td width="42%" valign="middle">
      <h3>Utilities</h3>
      <p>Use the document formatter, calculator, reports, or morning briefing from the utilities menu.</p>
      <p>Draft a status report in your current chat or open a briefing to review work by status.</p>
    </td>
    <td width="58%" valign="middle" align="center">
      <a href="docs/assets/aimate-walkthrough-utilities.webp"><img src="docs/assets/aimate-walkthrough-utilities.webp" alt="Utilities menu with document formatter, calculator, reports, and morning briefing." width="220"></a>
    </td>
  </tr>
  <tr>
    <td width="42%" valign="middle">
      <h3>Favorite messages</h3>
      <p>Save a specific answer you expect to revisit, such as a review summary or an explanation.</p>
      <p>You can return to the saved message without searching through the full conversation.</p>
    </td>
    <td width="58%" valign="middle" align="center">
      <a href="docs/assets/aimate-walkthrough-favorites.webp"><img src="docs/assets/aimate-walkthrough-favorites.webp" alt="Favorite messages showing a saved sample answer and pull request summary." width="390"></a>
    </td>
  </tr>
  <tr>
    <td width="42%" valign="middle">
      <h3>My Diary</h3>
      <p>Store reusable notes and preferences, filter records by project, and open saved prompts.</p>
      <p>Relevant records can provide context on a later question, and the diary gives you one place to edit them.</p>
    </td>
    <td width="58%" valign="middle" align="center">
      <a href="docs/assets/aimate-walkthrough-diary.webp"><img src="docs/assets/aimate-walkthrough-diary.webp" alt="My Diary with search, saved prompts, and an example reusable note." width="390"></a>
    </td>
  </tr>
</table>

## Try without credentials

After installing dependencies using the Windows setup below, run:

```powershell
.\run-demo.ps1
```

Open http://127.0.0.1:8765 and click **Try the offline demo**. No AI account,
GitHub token, Jira account or Jenkins installation is required.

Try these scenarios:

1. “Why did the build fail?” — inspect the sample build, log, requirements,
   Jira issue and related PR.
2. “Explain the sample repository architecture.”
3. “Propose a Jira comment with the failure evidence.” — review the card,
   confirm the simulated comment, then ask “Show issues and comments.”
4. “Create a sample GitHub issue.”
5. “Trigger the demo build.”

Demo answers are **scripted**, not generated by an LLM. All source data is
fictional and source identifiers use non-resolving `.invalid` domains.
The demo exercises the application's real validation, confirmation and audit
code through an in-memory HTTP transport. It never contacts an AI provider or
external project service. Unsupported questions show the supported scenarios.

Demo state uses `.demo-data/`, separate from live credentials in `.data/`.
Comments, created issues and queued builds live in memory and reset when the
process restarts. Conversation and audit history persist; restarting invalidates
old pending proposals. Demo settings are fixed and reject credential changes.
Stop the server and run `.\run.ps1` for live mode.

### GitHub Pages and hosting

The GitHub Pages workflow publishes the console and the in-memory browser
fixture from `pages/console/`. The [Pages guide](docs/pages-setup.md) explains
the build and how to link to a separately hosted app.

GitHub Pages cannot run this application's FastAPI server. Copying the local
app's HTML to a root `index.html` will not make its `/api/*` endpoints work.

For a private, single-owner live assistant, host the frontend and Python backend
together behind HTTPS using [the live setup](docs/live-setup.md). A Pages
landing page can then link to that hosted app. Keep service and AI tokens in the
backend; never embed them in a public HTML file.

`run.ps1` is an optional Windows development launcher: it selects the repository
folder and starts Uvicorn using `.venv` on loopback port 8765. Keeping it at the
root makes local setup simple. Production can use its own container/server
startup command.

### Docker demo

With Docker Engine and Compose installed:

```powershell
docker compose up --build
```

The demo opens at http://127.0.0.1:8765. The port is published only on loopback.
The container runs as a non-root user; the named volume preserves demo history.
`docker compose down` stops it. Shared/public hosting needs the authentication
and deployment controls described below.

## Run on Windows

Python 3.11+ is required.

```powershell
git clone https://github.com/abhijitxroy/aimate.git
cd aimate
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\run.ps1
```

Open http://127.0.0.1:8765. Sign in with the password in
`.data/access-password.txt`, generated at the first startup. Alternatively, set
`APP_PASSWORD` to a password of at least 12 characters before startup.
If script execution is restricted, launch directly:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8765
```

## Configure once

Open **Connections & settings** and add:

| Connection | Required setup |
|---|---|
| AI | Local ChatGPT account + an available model; Anthropic API key + model ID; or Bedrock Simple mode with only an API key (Claude Haiku 5.5, us-east-2, Runtime). Advanced exposes region, model/profile ID, bearer/IAM auth and Runtime/Mantle endpoints. Your AWS account must allow the selected model. |
| GitHub | `https://api.github.com` + `OWNER/REPO` entries; public reads need no token. Private reads and writes need a PAT. Enterprise API bases require a token. |
| Jira Data Center | HTTPS site URL, bearer PAT, API version 2, project keys. |
| Jira Cloud | HTTPS site URL, email + API token using Basic auth, API version 3, project keys. |
| Jenkins | HTTPS controller URL, username + API token, exact job names. Nested folders use `folder/job`. |

Save, then test each connection. ChatGPT's access check reads the model catalog;
Anthropic/Bedrock testing makes a small **billable** model request. Service checks
only read metadata. Blank token fields preserve saved
tokens. Use the removal checkbox to clear one. Adding scopes does not grant
permissions: the upstream service still enforces your token's rights.

Your questions and selected source data are sent to the configured AI provider.
Use a provider/account approved for your project's data. No credentials are
included in the model's system prompt or tool definitions.

You can add a source from chat: “Add OWNER/REPO to my GitHub sources.”
To replace an entry, ask “Replace OWNER/OLD with OWNER/NEW.”
AiMate uses the saved GitHub host and token to check repository, issues, PR and
Actions read access, then shows a confirmation card. Confirming rechecks access
and saves the local repository list. This works in read mode; credentials stay in
Settings. Failed checks leave the list unchanged.

Bedrock Advanced provides Standard and Analysis dropdowns with example
Haiku/Sonnet/Opus 5.5, Fable 5.2, and Opus/Sonnet 5 presets, plus custom IDs.
**Refresh available models** reads AWS's current catalog for the saved region and
endpoint. It does not invoke any model or verify inference permission; use
**Save & test AI** for that. Catalog listing requires its own AWS permissions.
Runtime discovery uses ListFoundationModels/ListInferenceProfiles; Mantle uses
its separate `/v1/models` API. No automatic model fallback is enabled.

The conversation menu (`⋯`) offers Rename, Copy chat and Delete. Copy includes the
user messages, AiMate replies, citations and reviewed-action statuses as Markdown,
plus rich HTML when supported by the clipboard. Deletion requires confirmation;
completed action audit records remain. Answer styling includes scrollable tables,
code-copy controls, typed callouts, evidence-backed metric cards and bar charts.
Optional choice buttons fill the composer; they never send or execute automatically.

Connection badges retain their last verified state across restarts. While the app
is open, GitHub, Jira and Jenkins checks refresh automatically at most every five
minutes and when the tab regains focus. Settings changes invalidate the previous
result. Individual missing PRs/builds do not invalidate a service connection.
AI verification updates after real answers or explicit checks; automatic refresh
does not invoke a billable model. Hover a badge to see its last verification time.

### Auto and manual models

The ask bar offers **Auto**, **Standard** and **Analysis**. Your existing AI model
is Standard. Add an optional Analysis model under **Settings → AI model → Model
selection**, then save and check access. Both models use the same provider,
credentials and AWS region; the app does not assume access to another model.
ChatGPT offers models from the connected account's catalog.

Auto uses a separate, tool-free Standard-model request to classify a bounded
question and recent conversation excerpt. It chooses Analysis for debugging
and deeper reasoning, or Standard for routine work. Without a second model,
Auto uses Standard without classification. Manual selection skips classification.
Routing errors visibly fall back to Standard; answer errors do not silently retry
with a different model. Model access checks verify both configured models.

Each completed turn saves the selected mode, model and reported token usage,
including classification, with per-model totals. Reopening the chat retains these
details. This is usage reporting, not a provider invoice; interrupted requests
may be billed even when no completed turn is saved. See [the work plan](ROADMAP.md)
for performance, token optimization, billing, vault, privacy and role work.

## What is implemented

**Read and investigate**

- GitHub repository metadata, files, directory listings, recursive Git trees,
  branches, commits, issues/comments, PRs/files/reviews, checks, Actions runs/jobs,
  releases and tags. Supports Enterprise base URLs and pagination.
- Jira scoped JQL search, issues, comments, changelogs, projects and transitions.
- Jenkins configured jobs, numbered/latest builds and console logs, with
  progressive byte-offset paging for long logs.
- Cross-system investigation through a bounded multi-step AI loop.
- Streamed answers, tool activity, source links and conversation history.

**Propose and confirm**

- GitHub: create/update issues, comment on issues/PRs, create working branches,
  create/update/delete a file on a working branch, create a draft PR, merge a PR
  using an expected head SHA.
- Jira: create/update/delete issues, add comments, transition issues.
- Jenkins: trigger a job with optional parameters, stop a numbered build.
- Each write is stored as a card showing its target and payload. It runs only
  when you click **Confirm change**, and gets an audit record.
- Proposals expire after 30 minutes; changes to connection settings invalidate
  existing proposals. Executed/uncertain actions cannot be replayed.
- File updates use the current SHA and are rechecked before confirmation.
  Direct writes to the repository default branch are blocked.

Example questions:

```text
Read DEMO-123 and find related pull requests in team/service.
Explain why the last completed team/build Jenkins build failed.
Read the README and source tree in team/service and explain its architecture.
Propose a comment on DEMO-123 with the build failure and evidence.
Create a working branch named fix/DEMO-123 from the current main commit.
On that branch, propose the fix and then a draft pull request.
Trigger team/build with BRANCH=fix/DEMO-123.
```

A workflow with dependent writes takes multiple confirmations. For example,
confirm branch creation, then ask the assistant to edit that branch; confirm
the edit, then ask it to open the draft PR. The next question receives recorded
action outcomes as context.

## Architecture

```text
Browser → authenticated FastAPI endpoint → bounded AI tool loop
                                            ↓
                                 scoped service connector
                                            ↓
                                  GitHub / Jira / Jenkins

Model proposes write → stored card → user confirmation
                    → revalidation → service write → audit
```

| File | Responsibility |
|---|---|
| `app/main.py` | Authentication, CSRF/origin checks, settings, chat stream and confirmation routes |
| `app/agent.py` | Provider clients, model instructions, tool loop and proposal persistence |
| `app/chatgpt.py` | Local OpenAI OAuth, verified identity, protected account tokens, refresh and Responses streaming |
| `app/connectors.py` | Scope validation, service authentication, read endpoints and write operations |
| `app/validation.py` | Dependency-free URL, path, JQL and settings validators |
| `app/store.py` | SQLite state and encrypted credentials |
| `app/static/` | Chat, connections, proposal cards and history UI |
| `app/demo.py`, `demo-data/project.json` | Offline scripted scenarios and fictional service responses |

Detailed flow: [architecture](docs/architecture.md).

## Scope and practical limits

This is an extensible starter, not unrestricted access to every endpoint.
Unsupported operations produce an explicit error. Add a validated operation
to `connectors.py`, document its payload in `agent.py`, and test it before use.
It does not execute shell commands, run local tests, bulk edit files, retrieve
binary artifacts, or implement autonomous test/fix loops.

Source payloads and log excerpts are limited to control model cost; paginate or
narrow the question when data is truncated. GitHub/Jira search visibility and
Jenkins job access depend on actual service permissions.

The app has a workspace password, HTTP-only session cookie, same-origin checks
and CSRF protection. Local startup binds to loopback. Private HTTPS hosting uses
`APP_PUBLIC_URL`, secure cookies and a required `APP_PASSWORD`; see
[live setup](docs/live-setup.md). For a shared multi-user deployment, add real
user accounts/SSO, per-user credentials and scopes, persistent sessions and
production rate limiting.

Tokens are encrypted with a locally generated key. Both key and database are
under `.data/`; restrict access to that directory and your OS account. This
protects against accidental plaintext disclosure, not an attacker who can read
both files. Conversations and action previews are stored in SQLite with
best-effort secret redaction; do not paste credentials into chat.

Write failures are conservatively marked **unknown**, because a network timeout
can happen after the target accepted the operation. Inspect the target before
requesting the change again. Restarting does not replay pending writes.

For corporate certificates, set `SSL_CERT_FILE` to a trusted PEM CA bundle
before starting the app. Standard HTTPS proxy environment variables are
respected; TLS verification remains enabled.

## Chats, knowledge and usage

Chats can be standalone or organized under projects, modules and nested groups.
Use the chat menu to rename, move, pin, copy, export Markdown, or continue in a new
chat. Continuing keeps a reference and a bounded excerpt; it does not duplicate
the entire transcript. AiMate can search relevant past user/assistant messages
and saved Knowledge key/value records. Internal tool bodies are excluded from
cross-chat recall. Recalled facts may be stale, so current status needs a fresh
service read. Knowledge records are user-managed reference data, not a password vault.

**Usage & billing** tracks reported chat and Auto-routing requests by local day
and model, including cache tokens when reported. Its independent ledger survives
chat deletion. Enter your provider's USD rates per million tokens for estimates;
unpriced requests remain marked unpriced. Changing rates recalculates historical
estimates. ChatGPT subscription limits and organization invoices remain with the
provider. Connection checks and calls without reported usage are excluded.
Export daily and model breakdowns as CSV. Imported historical usage lacks provider
and cache details that were not previously saved.

## Tests

The test suite uses local HTTP mocks and a fake AI client; it never spends AI
credits or writes to a real project.
GitHub Actions runs the suite on Windows and Linux for each push and pull request.
Demo tests reject any attempt to use the real HTTP transport and cover reads,
proposals, confirm/cancel, replay protection, scope restrictions and audit records.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

If dependencies are unavailable, the input/scope checks can run independently:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_validation.py -v
```

API references: [ChatGPT local OAuth](https://developers.openai.com/siwc/token-sharing-open-source),
[Anthropic Python SDK](https://github.com/anthropics/anthropic-sdk-python),
[Jira Cloud enhanced JQL search](https://developer.atlassian.com/cloud/jira/platform/rest/v3/api-group-issue-search/).
