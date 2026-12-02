# Intel sign-in

AiMate accepts an Intel user ID, WWID, or email with `@intel.com`. It trims spaces and handles the email suffix automatically. The user authenticates on the company identity provider’s own page. A WWID is sent as a sign-in hint and checked against the account’s assigned aliases after authentication.

## Set up the company connection

1. Register AiMate with the approved Intel OpenID Connect provider. Enable authorization code flow with PKCE (`S256`), RS256-signed ID tokens, and the organization’s MFA policy. Register the exact redirect URI `<AiMate origin>/auth/intel/callback`.
2. Create an AiMate access grant for each person with the appropriate Viewer, Reviewer, or Developer role. Obtain the stable OIDC `sub` for each account from the approved identity provider for this app registration. Bind it to the grant ID and the person’s Intel identifiers.
3. Set these variables in the private runtime configuration and restart AiMate.

| Variable | Value |
| --- | --- |
| `AIMATE_INTEL_SIGNIN` | `1` enables the feature. |
| `AIMATE_INTEL_OIDC_ISSUER` | Exact HTTPS OIDC issuer published by the provider. |
| `AIMATE_INTEL_OIDC_CLIENT_ID` | Registered client ID. |
| `AIMATE_INTEL_OIDC_CLIENT_SECRET` | Client secret for a confidential registration that uses `client_secret_post`. Keep it in private configuration. |
| `AIMATE_INTEL_SIGNIN_ORIGIN` | Registered loopback origin for standalone development, such as `http://127.0.0.1:8765`. Hosted mode uses `APP_PUBLIC_URL`. |
| `AIMATE_INTEL_SIGNIN_BINDINGS` | Private JSON array of assigned accounts. |

Example binding with fictional values:

```json
[
  {
    "subject": "provider-issued-stable-subject",
    "grant": "aimate-access-grant-id",
    "identifiers": ["sample.id", "00123456"]
  }
]
```

The grant controls the person’s role, expiration, revocation, and separate workspace. GitHub, Jira, and Jenkins still use their configured service connections. AiMate’s existing local administrator and access-code sign-in methods remain available. Set `AIMATE_INTEL_SIGNIN=0` and restart to disable Intel sign-in.

Malformed provider discovery, token, and key-set responses produce a generic
sign-in error without creating an AiMate session. A callback that reaches the
provider exchange consumes the sign-in attempt. Start again to retry.
