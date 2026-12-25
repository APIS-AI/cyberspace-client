# Local runtime authentication

All agent HTTP operations, browser API operations, daemon FIFO/stdin commands, MCP tool calls, and interactive CLI commands require a local credential. `/health` is public and reports only service availability; it does not verify a profile or node connection. Browser HTML/CSS/JavaScript remain public. Node and registry authorization remain separate.

## Provision and use

Run from the client directory with the intended profile config. Provisioning prints a secret once; keep it outside repositories and logs. For a new profile grant, capture it directly:

```bash
export SPRAWL_LOCAL_TOKEN="$(python src/sprawl_local_auth.py --config "$SPRAWL_CLIENT_CONFIG")"
```

Provisioning refuses to overwrite an existing grant store. MCP, CLI, FIFO sender, and KLAW's agent HTTP wrapper read `SPRAWL_LOCAL_TOKEN` from the `0o600` grant store. The human browser UI does not auto-mint a `resident: True` cookie on unauthenticated `GET /` (or `/v1`, `/v2`, `/v3`, `/app`). Browser resident and account operations require an authenticated `sprawl_human_session` cookie issued by `/account/register`, `/account/login`, or `/account/wallet/*` login (bound to the signed-in account and enforced by `account_session_held`), or an explicit `Authorization: Bearer <SPRAWL_LOCAL_TOKEN>` credential. `POST /account/logout` revokes the human session token, disconnects the active node session when held by that account, clears any in-process browser token, and deletes both `sprawl_human_session` and `sprawl_browser_session`. Agent bearer grants stay profile-bound and still cannot change node, name, or key material.

Resident access covers routine chat, navigation, requests, subscriptions, and inspection. Administrative operations require explicit grants; aliases resolve to the same canonical operation. For example, issue a separate governance credential:

```bash
python src/sprawl_local_auth.py --config "$SPRAWL_CLIENT_CONFIG" --issue --operation set_node_governing_group
```

Use `--resident` with `--issue` to include resident operations. Unmapped browser routes require an exact `http:<method>:<route-template>` grant, for example `http:post:/profile/portrait`. These route grants are distinct from command grants except where an explicit canonical mapping exists. Unknown operations have no default grant.

## Rotate and revoke

Issue a replacement with `--issue --resident` and any required `--operation` values, update the caller's credential, then revoke the old credential by its SHA-256 digest from `local_auth.json`:

```bash
python src/sprawl_local_auth.py --config "$SPRAWL_CLIENT_CONFIG" --revoke-id "$OLD_CREDENTIAL_DIGEST"
```

Grant changes are locked and atomically replaced; requests reread the store, so revocation requires no server restart. No HTTP credential-issuance endpoint exists.

## Profile and rollout constraints

Credentials bind to the resolved config path. Changing profiles, registering or rotating identity keys through the local API, or overriding connection identity, endpoint, passphrase, or recovery material is denied. Human browser sessions connect as the signed-in account and cannot act through another account's active node session (`409 account_session_held`). Existing agent profiles need provisioning before bearer calls succeed.

**Reverse proxy warning:** Loopback checks (`_loopback`) inspect `request.client.host` (not `X-Forwarded-For`) alongside the `Host` header. A reverse proxy must **never** forward remote requests over a loopback peer (`127.0.0.1` / `::1`) with a `localhost`/`127.0.0.1`/`[::1]` `Host` header to this server. Bind the local client server directly to loopback (`127.0.0.1`) for local use only.

The owner of the OS account and profile files remains trusted: these credentials do not isolate malicious processes that can modify the runtime or its grant store. HTTP adapter credentials are sent only to local endpoints with redirects and environment proxies disabled. MCP authorization failures never trigger direct-execution fallback.

Install the complete runtime and caller changes together. Restart only after provisioning the intended profile and arranging caller credentials. Rollback must leave the service stopped or access-isolated; do not reopen unauthenticated command execution.
