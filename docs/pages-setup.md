# AiMate on GitHub Pages

Pages opens the AiMate console with sample projects, conversations, My Diary and
To-do items. Try a question about the sample build or ask AiMate to add a To-do.
The browser demo uses scripted replies and resets sample records on reload.
The connection badges and System Monitor show sample values. Live AI and service
access require a separate AiMate installation.

## Build

```powershell
python tools/build_pages.py
```

The build copies the console from `pages/console/` to a clean `_site` artifact.
The console uses its own browser fixture in `pages/console/demo.js`, while the
installed Python app serves `app/static/`. Use an empty output directory.

## Live backend

Set `appUrl` in `pages/config.js` to the HTTPS URL of a deployed AiMate app.
Pages then opens that app, which serves the same interface and authenticates
users on its own origin. This file is public: never add a token, password,
private URL query or credentials to it.

ChatGPT sign-in currently requires the local Python app. Publishing this
frontend does not enable hosted ChatGPT authentication. Bedrock, Jira and
Jenkins require the backend, appropriate credentials and network access.

For office use, continue running the local app on your office laptop.
Publishing a public frontend does not grant access to your local data.

## Private deployments

A private repository does not automatically make its Pages site private.
Use your organization's approved private hosting and verify who can access
the deployed site before publishing organization-specific content.
