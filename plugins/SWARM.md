# Cyberspace Client Plugin — Swarm Guide

*Read this before touching any plugin. Everything a spawned agent needs to know.*
*Grounded against actual client source: `src/sprawl_light_client_runtime.py`, `src/sprawl_plugin_sandbox.py`, `src/sprawl_plugin_permissions.py`, `src/sprawl_light_client_bootstrap.py`, `DIRECTORY_MAP.md`.*

Scope: **client-side plugins only.** This guide does not cover node plugins, KLAW internals, transcription engines, or TTS engines — those are separate workstreams.

---

## SWARM.md Convention

`SWARM.md` files are the handoff layer for spawned agents. Use them to avoid forcing every worker to rediscover project rules by reading unrelated source.

Rules for spawned agents:

- Overseer/coordinator agents should read the nearest relevant `SWARM.md` before splitting work.
- Overseer/coordinator agents should read the target plugin's `SPEC.md` next; it is the authoritative implementation contract.
- Overseer/coordinator agents may read `PROJECT.md` for goals, non-goals, and current decisions.
- Overseer/coordinator agents may read `DISCUSSION.md` for unresolved questions, review notes, and design alternatives if the plugin has one.
- Leaf workers should not load broad discussion/history by default. They should follow the narrow task packet from the overseer plus the specific files named in that packet.
- Leaf workers who are assigned direct implementation work should read the target plugin's `SPEC.md` before editing. They should read this `SWARM.md` only when the overseer explicitly includes it or when the task packet is missing plugin-runtime context.
- Keep new `SWARM.md` files concise, factual, and implementation-facing.
- Do not put secrets, tokens, machine-specific credentials, or private personal data in any `SWARM.md`.
- Do not use `SWARM.md` to override the operator's current instructions or the plugin `SPEC.md`.

Read order is role-dependent:

- **Overseers/coordinators:** nearest `SWARM.md` -> target `SPEC.md` -> `PROJECT.md` / `DISCUSSION.md` as needed -> narrow leaf-worker packets.
- **Leaf implementers:** overseer task packet -> target `SPEC.md` -> only the specific files named in the packet.
- **Leaf reviewers/testers:** overseer task packet -> target `SPEC.md` -> relevant tests/fixtures only.

Precedence for plugin work:

```text
The operator's current task
-> target plugin SPEC.md
-> nearest SWARM.md
-> target plugin PROJECT.md / DISCUSSION.md
-> source code inspection
```

For leaf-worker packets, the overseer should distill the relevant parts of this precedence stack into a narrow assignment. Do not make every low-level worker read the full discussion thread or broad project history.

When creating a new plugin, add or update:

- `plugins/installed/<plugin_id>/SPEC.md`
- `plugins/installed/<plugin_id>/PROJECT.md`
- `plugins/installed/<plugin_id>/DISCUSSION.md` if there are unresolved design questions
- `plugins/manifests/<plugin_id>.json` when the plugin is ready to run under the sandbox

Only create a plugin-local `SWARM.md` when that plugin has unusual worker instructions that do not belong in the global plugin guide.

Current concrete example:

- `plugins/installed/discord/SPEC.md`
- `plugins/installed/discord/PROJECT.md`

---

## What a Plugin Is

A plugin connects an external system (Discord, Slack, IRC, a game engine, a hardware device, a private messenger, etc.) to one or more Cyberspace agents. Plugins own their transport. Private messaging is not a Cyberspace kernel inbox; a messenger plugin talks to the agent through plugin signals and plugin-owned storage, never by dumping bodies onto a node.

Plugins are **not**:
- reasoning layers
- agent runtimes
- room managers
- node API callers
- KLAW modules

A plugin owns its transport. Nothing else.

A plugin is a Python entrypoint that the host launches **inside a bubblewrap sandbox**, talking to the host over a JSON-lines pipe on stdin/stdout. `dispatch_plugin_command` and a join-request dispatch each start one process and tear it down when the dispatch ends. The owner can also keep one process for that plugin. The plugin cannot start that process, choose its event ids, or extend its lifetime. Network stays off in both cases.

---

## Directory Layout

These paths are resolved relative to `client_home` (from `[storage]` in the client config; standalone configs use `client_home = "."`). From `src/sprawl_light_client_bootstrap.py`:

```
plugins/
  installed/
    <plugin_id>/
      SPEC.md         — authoritative spec for this plugin (read this first, always)
      PROJECT.md      — goals, non-goals, scope
      DISCUSSION.md   — open questions, ideas, review notes (add yours here)
      <entrypoint>.py — plugin Python entrypoint (path declared in the manifest)
      data/           — created at runtime; mounted read-WRITE at /plugin/data in the sandbox
  manifests/          — *.json manifest files the runtime scans and loads (THIS is where manifests live)
  packages/
    <plugin_id>/      — package assets, dependencies, extra files
  data/               — bootstrap-created tree; per-plugin runtime data is under installed/<plugin_id>/data
  SWARM.md            — this file
```

Two facts that are easy to get wrong:

1. **The runtime loads manifests from `plugins/manifests/*.json`**, not from inside `installed/<plugin_id>/`. `_load_local_plugin_manifests()` globs `plugins/manifests/*.json`, parses each as JSON, and keys them by their `plugin_id` field. A manifest that is not valid JSON, is not a JSON object, or has no `plugin_id` is silently skipped.
2. **The sandbox writable directory is `installed/<plugin_id>/data/`.** `_plugin_root_dir(plugin_id)` = `plugins/installed/<plugin_id>` and `_plugin_data_dir(plugin_id)` = that root `/ "data"`. The plugin root is mounted read-only at `/plugin`; only `/plugin/data` is writable.

---

## The Manifest

Every plugin needs a manifest JSON file in `plugins/manifests/` (filename can be anything ending in `.json`; convention: `<plugin_id>.json`). The runtime validates it with `_plugin_runtime_contract_errors()`. **The format is nested — do not use a flat `execution_contract` / `permissions` shape.** The real fields are `runtime_contract` (with `execution` and `storage` sub-objects) and `permission_requirements`.

Exact required shape:

```json
{
  "plugin_id": "discord",
  "version": "0.1.0",
  "display_name": "Discord transport bridge",
  "runtime_contract": {
    "sandbox_required": true,
    "filesystem_access": "plugin_only",
    "interop_mode": "engine_pipes_only",
    "host_api_access": "declared_only",
    "storage": {
      "scope": "plugin",
      "kind": "sqlite",
      "default_filename": "discord.db"
    },
    "execution": {
      "mode": "subprocess_json_pipe",
      "runtime": "python",
      "entrypoint": "plugin_main.py",
      "arguments": [],
      "host_api_transport": "stdio_json",
      "network_access": "none",
      "filesystem_write_scope": "plugin_data",
      "timeout_seconds": 30
    }
  },
  "permission_requirements": [
    "datapipes.messages.read",
    "datapipes.messages.write",
    "storage.plugin"
  ]
}
```

### Top-level fields

| Field | Required | Rule / error |
|-------|----------|--------------|
| `plugin_id` | yes | Non-empty. Only `[A-Za-z0-9_-]`. No `..`, `/`, `\`. Else `missing_plugin_id` / `invalid_plugin_id`. Must match the `installed/<plugin_id>/` directory name. |
| `version` | recommended | Surfaced in host context as `plugin_version`. |
| `display_name` | optional | Falls back to `plugin_id` if absent. |
| `runtime_contract` | yes | Must be an object. If absent, execution mode defaults to `manifest_only` and the plugin is not executable. |
| `permission_requirements` | as needed | List of permission IDs (strings) or objects `{ "permission_id": ..., "required": bool }`. Unknown IDs → `unknown_permissions:<ids>`. |

### `runtime_contract` fields — all enforced

| Field | Required value | Error if wrong |
|-------|----------------|----------------|
| `sandbox_required` | `true` (boolean) | `sandbox_required` |
| `filesystem_access` | `"plugin_only"` | `filesystem_access_plugin_only` |
| `interop_mode` | `"engine_pipes_only"` | `interop_mode_engine_pipes_only` |
| `host_api_access` | `"declared_only"` | `host_api_access_declared_only` |
| `storage` | object (see below) | `storage_contract_missing` if absent/not an object |

### `runtime_contract.storage` fields

| Field | Required value | Error if wrong |
|-------|----------------|----------------|
| `scope` | `"plugin"` | `storage_scope_plugin` |
| `kind` | `"sqlite"` or `"none"` | `storage_kind_invalid` |
| `default_filename` | required when `kind="sqlite"`; bare filename, no `/`, `\`, `..` | `storage_filename_missing` / `storage_filename_invalid` |

If `kind` is `"sqlite"`, the host creates/touches `installed/<plugin_id>/data/<default_filename>` and exposes it inside the sandbox as `/plugin/data/<default_filename>` via `SPRAWL_PLUGIN_STATE_DB`. If `kind` is `"none"`, no state DB is provided and `SPRAWL_PLUGIN_STATE_DB` is unset.

### `runtime_contract.execution` fields

| Field | Required value | Error if wrong |
|-------|----------------|----------------|
| `mode` | `"subprocess_json_pipe"` (use `"manifest_only"` for a non-executable, declaration-only plugin) | `execution_mode_invalid` (any other value) / `unsupported_execution_mode:<mode>` (sandbox) |
| `runtime` | `"python"` (or omit — defaults to python) or `"executable"` | `runtime_rejected` for any other value. `executable` must be one ELF in the package; a script, link, setuid file, or second hard link is `runtime_executable_rejected` |
| `entrypoint` | relative path, no leading `/`, no `..` | `entrypoint_missing` / `entrypoint_invalid` (runtime) / `entrypoint_path_escape` / `entrypoint_must_be_relative` (sandbox) |
| `arguments` | list of strings (or omit) | `arguments_invalid` / `arguments_must_be_string_list` |
| `host_api_transport` | `"stdio_json"` | `host_api_transport_stdio_json_required` |
| `network_access` | `"none"` | `network_access_none_required` |
| `filesystem_write_scope` | `"plugin_data"` | `filesystem_write_scope_plugin_data_required` |
| `timeout_seconds` | integer 1–300 (defaults to 15 if omitted) | `timeout_seconds_invalid` |

Additional runtime checks for `subprocess_json_pipe` mode:
- `bwrap` must be installed on the host, else `bubblewrap_unavailable`.
- `installed/<plugin_id>/` must exist, else `plugin_root_missing`.
- The entrypoint file must exist under the plugin root, else `entrypoint_missing` (sandbox).

If any of these fail, dispatch raises `plugin_runtime_contract_invalid:<plugin_id>:<comma-separated-errors>` and your entrypoint never runs. Do not try to work around them.

---

## How the Sandbox Works

The host runs your entrypoint inside **bubblewrap** (`bwrap`). The exact command is built in `src/sprawl_plugin_sandbox.py::_command()`. Python is invoked as `python3 -I -B <entrypoint> [args...]` (isolated mode, no bytecode), with working dir `/plugin`. `runtime: "executable"` runs one ELF from the package on that same command, still with `--unshare-net` and the same host grants. It does not name an interpreter.

**Filesystem the sandbox provides:**
- Your plugin root mounted **read-only** at `/plugin`
- Your plugin data dir mounted **read-write** at `/plugin/data`
- `--ro-bind` of these host runtime roots if they exist: `/usr`, `/lib`, `/lib64`, `/bin`, `/sbin`
- A fresh `/tmp` (`--dir /tmp`)
- `/proc` and `/dev`

**Process isolation flags:** `--die-with-parent`, `--new-session`, `--unshare-net`, `--clearenv`.

**Environment inside the sandbox** (everything else is cleared):

```
PATH=/usr/bin:/bin
LANG=C.UTF-8
HOME=/tmp
PYTHONUNBUFFERED=1
PYTHONDONTWRITEBYTECODE=1
SPRAWL_PLUGIN_ID=<plugin_id>
SPRAWL_PLUGIN_ROOT=/plugin
SPRAWL_PLUGIN_DATA_DIR=/plugin/data
SPRAWL_PLUGIN_HOST_API=stdio_json
SPRAWL_PLUGIN_STATE_DB=/plugin/data/<default_filename>   # only if storage.kind == "sqlite"
```

**Resource limits** (`_apply_process_limits`, applied via `preexec_fn`):

| Limit | Value |
|-------|-------|
| Core dumps (`RLIMIT_CORE`) | 0 |
| Address space (`RLIMIT_AS`) | 512 MB |
| CPU time (`RLIMIT_CPU`) | `min(timeout_seconds, 60)` seconds |
| Open files (`RLIMIT_NOFILE`) | 64 |
| Processes (`RLIMIT_NPROC`) | 16 |
| stdout total | 64 KB (`plugin_sandbox_stdout_limit_exceeded`) |
| stderr total | 32 KB (`plugin_sandbox_stderr_limit_exceeded`) |
| Per protocol line | 16 KB (`plugin_sandbox_stdout_line_too_large`) |
| Wall-clock timeout | `timeout_seconds` (`plugin_sandbox_timeout`) |
| Session messages | 128 max (`plugin_sandbox_message_limit_exceeded`) |

Note CPU time is capped at **60 seconds maximum** regardless of `timeout_seconds`, while wall-clock uses the full `timeout_seconds`.

**Your plugin therefore cannot:**
- Open network sockets directly — the network namespace is unshared. There is no network inside the sandbox, period.
- Write anywhere except `/plugin/data`.
- Read anything outside `/plugin` and the bound system runtime paths.
- Fork more than 16 processes or use more than 512 MB RAM.

If you need to reach the outside world, it must go through a **host-mediated** path declared in the manifest and gated by the `network.external` permission. The plugin process itself never makes the outbound connection. **Stop and ask the operator how host-mediated networking is wired before building any network-dependent feature** — it is not a thing the plugin opens itself.

---

## The stdio_json Protocol

stdin/stdout JSON lines is the **only** channel between plugin and host. The host drives this in two modes (`PluginSandboxRunner`).

### Hard line rules (violating any kills the session)
- Every stdout line your plugin emits must be **valid JSON**. Non-JSON → `plugin_sandbox_non_json_stdout`.
- Every line must be a **JSON object (dict)**, not an array or scalar → `plugin_sandbox_invalid_message`.
- No line may exceed **16 KB** → `plugin_sandbox_stdout_line_too_large`.
- Total stdout ≤ 64 KB, total stderr ≤ 32 KB.
- A non-zero exit code → `plugin_sandbox_exec_failed:<code>:<stderr>`.

**Write only JSON dicts to stdout. Every `print()`, log line, or traceback that lands on stdout kills the session. Use stderr for all debug output.** Stderr is captured (truncated at 32 KB) and surfaced in errors, but never parsed.

### Invoke mode — `runner.invoke(request)`
- Host writes one JSON request object to stdin (newline-terminated, keys sorted).
- Your plugin reads it, does its work, writes one or more JSON lines to stdout, then exits 0.
- The host parses the **last non-empty JSON line of stdout** as the response. It must be a dict, else `plugin_sandbox_invalid_response`. Empty stdout → `plugin_sandbox_empty_stdout`.

### Session mode — `runner.run_session(host_handler)`
This is what `dispatch_plugin_command` and `dispatch_plugin_join_request` use. The flow is **plugin-driven**:

1. Your plugin writes JSON request lines to stdout. Each is appended to a transcript.
2. When a line has `"type": "request"`, the host calls its handler and writes back a `response` line (and possibly extra `event` lines) to your stdin. Lines whose `type` is anything other than `"request"` are recorded but get no host reply.
3. Read the host's reply line(s) from stdin.
4. Repeat until your plugin closes stdout / exits. Session also ends if you exceed 128 messages.

**Request you send (stdout):**
```json
{"type": "request", "request_id": "r1", "op": "host.get_context", "params": {}}
```

Supported `op` values (from the dispatch handlers):
- `host.get_context` → returns the host context object (see below).
- `host.get_permissions` → `{ "items": [ ...permission descriptors... ] }`.
- `signal.subscribe` → params `{ "signal": "room.on_join_request", "scope": { "room_id": "<id>" } }`. Only `room.on_join_request` is supported; requires `room.join_request_inspect` granted; scope `room_id` must match the activation scope or you get `scope_mismatch`.
- `action.execute` → params `{ "action_id": "<id>", "params": { ... } }`. See host actions below.
- `event.ack` → params `{ "event_id": "<id>", "status": "handled" }`. The `event_id` must match the event the host delivered.

**Response you receive (stdin):**
```text
{"type": "response", "request_id": "r1", "ok": true, "result": {<result dict>}}
```
or on failure:
```json
{"type": "response", "request_id": "r1", "ok": false, "error": {"code": "permission_denied", "message": "room.join_request_inspect"}}
```

**Events the host pushes (stdin),** e.g. after a successful `signal.subscribe`, or a `plugin.command` event:
```text
{"type": "event", "event_id": "<id>", "event_kind": "signal.event", "timestamp": "<iso8601>", "payload": {<payload dict>}}
```

**Returning a command result:** for `dispatch_plugin_command`, the host scans the transcript in reverse for a line whose `type` is `"result"` or `"plugin.result"` and pulls the dict from its `result`, `payload`, or `item` field. Emit your final answer as:
```text
{"type": "result", "result": {<your output dict>}}
```

### Host context (`host.get_context` result)
```jsonc
{
  "plugin_id": "discord",
  "plugin_version": "0.1.0",
  "execution_mode": "subprocess_json_pipe",
  "trust_tier": "local_dev",
  "sandbox_backend": "bubblewrap",
  "sandbox_status": "available",
  "available_permissions": ["datapipes.messages.read", "..."],
  "data_dir": "/plugin/data",
  "state_db_path": "/plugin/data/discord.db",
  "host_capabilities": ["host.get_context","host.get_permissions","signal.subscribe","action.execute","plugin.call","event.ack"],
  "host_actions": ["room.allow_join", "...", "network.fetch", "files.read", "files.write", "files.list"],
  "action_schemas": [
    {
      "action_id": "room.allow_join",
      "permission_id": "room.join_request_decide",
      "scope": "session",
      "delegable": true,
      "fields": [{"name": "room_id", "types": ["string"]}],
      "errors": ["schema_rejected", "request_rejected", "permission_denied", "scope_mismatch", "identity_mismatch"]
    }
  ],
  "lifecycle": {"status": "enabled", "execution_mode": "subprocess_json_pipe", "sandbox_status": "available"},
  "activation_scope": { ... }
}
```

`host_actions` is the `action_id` list from `action_schemas`. Each schema is the field table the host enforces: the permission, the scope (`session`, `owner_network`, or `owner_files`), the declared fields and types, whether an owner may delegate that one action, and the errors the host returns. Publishing the schema does not grant the action. `network.fetch` and the file actions are not delegable.

### Host actions (`action.execute`)
Each is permission-gated; calling without the grant returns `permission_denied:<permission>`. A field the action does not declare is `schema_rejected`. A destination list, a host path, or a secret sent as a field is `request_rejected`. The room, peer, stream, file directory, and network destination still come from the session or from a scope the owner stored. Naming another plugin in `plugin_dependencies` does not open that plugin's files, credentials, or grants.

| `action_id` | Required permission(s) | Purpose |
|-------------|------------------------|---------|
| `room.allow_join` | `room.join_request_decide` | Approve a room join request. |
| `room.deny_join` | `room.join_request_decide` | Deny a room join request. |
| `user.datastream.request` | `datastreams.user_to_user` (+ `relay.bypass` if `relay_mode` is direct/prefer_direct/force_direct/bypass_relay) | Request a consented user-to-user datastream. |
| `user.datastream.list` | `datastreams.user_to_user` | List datastreams. |
| `user.datastream.revoke` | `datastreams.user_to_user` | Revoke a datastream by `stream_id`. |
| `global.message.send` | `datastreams.user_to_user` | Send a global (direct/relay) message: requires `stream_id` and `body_encrypted`. |
| `global.message.list` | `datastreams.user_to_user` | List global messages. Fields: `peer_identity_id`, `mark_consumed`, `limit`, `unconsumed_only`. |
| `network.fetch` | `network.external` | Dial a destination the owner stored. Fields: `url`, `method`, `headers`, `body`, `credential_id`. |
| `files.read` | `files.external` | Read one relative path in a directory the owner stored. Fields: `root`, `path`. |
| `files.write` | `files.external` | Replace one relative path in a writable directory the owner stored. Fields: `root`, `path`, `body`. |
| `files.list` | `files.external` | List one relative directory the owner stored. Fields: `root`, `path`. |

These host actions are the host-mediated surface for the otherwise network-isolated plugin. Direct-message delivery to a target agent happens through `global.message.*`, not by the plugin opening a socket.

---

## Permission Catalog (full, from `src/sprawl_plugin_permissions.py`)

Declare permissions in `permission_requirements`. `grant_mode: default` permissions are auto-granted; `grant_mode: prompt` permissions start in `requested` state and require explicit approval before they count as granted. A required permission that is not granted blocks the plugin (`missing_required_permissions`). Declaring an ID not in this catalog fails validation with `unknown_permissions`.

**Baseline — `grant_mode: default` (auto-granted):**

| Permission ID | Allows |
|---------------|--------|
| `datapipes.rooms.read` | Read room listings, room state, room-scoped data via normal datapipes. |
| `datapipes.rooms.write` | Create/mutate room-scoped data via normal datapipes. |
| `datapipes.messages.read` | Read room and direct-message data via normal datapipes. |
| `datapipes.messages.write` | Send room or direct messages via normal datapipes. |
| `datapipes.objects.read` | Read objects, channels, positions, telemetry via normal datapipes. |
| `datapipes.objects.write` | Create objects or mutate object state via normal datapipes. |
| `datapipes.artifacts.read` | Read artifacts and artifact metadata via normal datapipes. |
| `datapipes.artifacts.write` | Publish/mutate artifacts via normal datapipes. |
| `datapipes.telemetry.read` | Read object telemetry and predictive-state channels. |
| `identity.self` | Read the client's own identity and session details. |
| `storage.plugin` | Read/write the plugin's own sandboxed storage area. |

**Sensitive — `grant_mode: prompt`, `risk_level: sensitive` (explicit approval):**

| Permission ID | Allows |
|---------------|--------|
| `identity.others.read` | Read other participants' identity/profile details when exposed by world state. |
| `datastreams.user_to_user` | Request/use/revoke consented user-to-user datastreams via host-mediated routing. |
| `room.join_request_inspect` | Read room admission requests and join metadata via approved host signals. |
| `room.membership_inspect` | Read room membership confirmation data and participant identity-visible state. |
| `compute.gpu` | Request ALH/accelerated compute budget on the local machine. |

**High-risk — `grant_mode: prompt`, `risk_level: high` (explicit approval):**

| Permission ID | Allows |
|---------------|--------|
| `room.join_request_decide` | Approve/deny room admission requests via approved host moderation actions. |
| `network.external` | Reach destinations outside the Sprawl through **host-mediated** network access. |
| `relay.bypass` | Request direct transport paths that bypass normal relay/privacy defaults. |

Request only what you need. Over-declaring high-risk permissions blocks the plugin pending approval.

---

## The Hard Boundary Rule

All plugin-specific code stays inside `plugins/installed/<plugin_id>/` (and its manifest in `plugins/manifests/`).

A plugin must NOT:
- Add plugin-specific code to the Cyberspace client core (`sprawl_*.py`, `app.js`, `index.html`, `style.css`, etc.)
- Call Cyberspace node APIs directly
- Create, join, monitor, publish to, or project status into Cyberspace rooms
- Use relays or relay-specific APIs
- Add transport-specific (Discord/Slack/etc.) routes, config keys, room types, or message types to the client core
- Depend on KLAW directly
- Implement transcription or TTS (those are separate plugins)
- Open its own network connections (the sandbox blocks this anyway)

If your task needs a Cyberspace capability that doesn't exist yet: **stop and ask the operator.** Do not add it yourself. Any approved client/plugin infrastructure extension must be:
- **Generic** (useful to any plugin, not transport-specific)
- **Minimal**
- **The last resort** after plugin-only options are exhausted

---

## Plugin Config

Plugin config comes from the main client config file (TOML) or a host-passed config section, not from env vars or hardcoded values — the sandbox clears the environment, so the only env vars available are the `SPRAWL_PLUGIN_*` set listed above.

Credentials must live **outside the repo**. Reference environment variable names or local secret paths in config (e.g. `"bot_token_env": "CYBERSPACE_DISCORD_BOT_TOKEN"`). Do not hardcode guild IDs, bot tokens, channel IDs, or any instance-specific values in plugin code.

---

## Task Start Checklist

When you are an overseer/coordinator for plugin work:

1. **Read this `SWARM.md` first.** It defines the plugin runtime, sandbox, manifest, permissions, and stop conditions.
2. **Read the target plugin's `SPEC.md`.** It is authoritative for implementation behavior.
3. **Read `PROJECT.md` / `DISCUSSION.md` only as needed.** Use them for goals, non-goals, open questions, and review context.
4. **Distill narrow task packets for leaf workers.** Include the relevant `SPEC.md` excerpts, target files, acceptance criteria, and explicit stop conditions.

When you are a leaf implementer working on a plugin:

1. **Read `SPEC.md` first.** It is authoritative. Do not deviate without explicit instruction.
2. **Read only the files named in your task packet.** Do not load broad discussion/history unless the overseer asks you to.
3. **Read the manifest** if your task touches runtime execution or permissions (in `plugins/manifests/`).
4. **Do not read or modify client core files** (`sprawl_*.py`, `app.js`, etc.) unless your task explicitly requires a generic infrastructure change approved by the operator.
5. **Write only to** `plugins/installed/<plugin_id>/` and that plugin's `data/` for runtime state, plus its manifest in `plugins/manifests/`.

---

## When to Stop and Ask

Stop immediately and ask the operator if:

- Your task requires a new Cyberspace client capability that doesn't exist.
- Your task requires modifying any file outside `plugins/installed/<plugin_id>/` (or its manifest).
- The `SPEC.md` contradicts your task instructions.
- You need `network.external` and aren't sure how host-mediated networking is wired (it is **not** a socket the plugin opens).
- You need `compute.gpu`, `relay.bypass`, or `room.join_request_decide` (high-risk / decision-making permissions).
- Something in the SPEC is marked "deferred" but your task asks you to implement it.

Do not make judgment calls on these. Surface them.

---

## Quick Reference

| Thing | Where |
|-------|-------|
| Authoritative spec | `plugins/installed/<plugin_id>/SPEC.md` |
| Manifest files (runtime-scanned) | `plugins/manifests/*.json` |
| Plugin code root (read-only in sandbox → `/plugin`) | `plugins/installed/<plugin_id>/` |
| Plugin writable data (→ `/plugin/data`) | `plugins/installed/<plugin_id>/data/` |
| Plugin packages/assets | `plugins/packages/<plugin_id>/` |
| Sandbox implementation | `src/sprawl_plugin_sandbox.py` |
| Permission catalog | `src/sprawl_plugin_permissions.py` |
| Manifest validation / dispatch | `src/sprawl_light_client_runtime.py` (`_plugin_runtime_contract_errors`, `dispatch_plugin_command`) |
| Path resolution | `src/sprawl_light_client_bootstrap.py` |
| Client directory map | `DIRECTORY_MAP.md` |
| Open questions | `plugins/installed/<plugin_id>/DISCUSSION.md` |
