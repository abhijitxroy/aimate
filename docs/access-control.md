# Access control

| Role | Project reads | Reviewed service writes | Workspace administration |
|---|---|---|---|
| Administrator | Yes | Yes | Yes |
| Developer | Yes | Allowed developer operations | No |
| Viewer | Yes | No | No |
| Reviewer | Yes | No | No |

Personal chats, notes and source credentials belong to the signed-in workspace.
The role picker cannot grant additional rights; the issued access code and
server-side role determine access. Production additionally requires OTP.

An administrator can change or revoke an issued role. Running AI requests
recheck session expiry, revocation and role changes before model calls, streamed
output and tool operations. The request stops and requires a fresh request
under the new permissions. An external call already submitted can finish at
the provider, but no further tools or model calls are started after the check.

Writes also require the administrator's execution switch, source permissions
and an explicit confirmation. Configuration changes invalidate old proposals.
Destructive operations remain administrator-only. Vault unlock is separate.

Confirmation checks the current session and role after waiting for the
configuration lock and again after preflight. The connector rechecks authority
before submission, including after a Jenkins crumb request. A request submitted
before revocation can still finish at the provider. An interrupted in-flight
write has an unknown outcome and cannot be replayed from the same proposal.

Cleanup checks the lease and reviewed plan under the application lock before
applying the current dependency checks. Grant revocation and sign-out run on
the request event loop so they cannot interleave with synchronous cleanup
after its authorization check. This ordering uses the supported single-process
server and its in-memory sessions. It does not establish multi-worker guarantees.

Optional [Intel sign-in](intel-signin.md) uses an approved OpenID Connect
registration and binds each verified identity to an existing delegated access
grant. The grant controls revocation, role, and isolated workspace. Live
organizational validation remains open.
