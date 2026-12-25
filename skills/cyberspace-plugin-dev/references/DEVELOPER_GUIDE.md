# Cyberspace plugin development reference for agents

Baseline: client source inspected on 2026-09-26. This guide describes the current executable client plugin path, not a complete node-plugin SDK or a security certification.

## Entry point and task execution

Start with [the agent skill](../SKILL.md). It owns task routing and the completion report; this document supplies the detailed contracts. Agents are the primary readers and executors. Humans use the same reference.

For a new plugin, establish the requested behavior and target checkout, map it to supported host actions, create the package, and validate the protocol locally. Use the development integration procedure only when profile activation is within the task scope. Load the relevant sections rather than reading this reference on every turn.

| Execution checkpoint | Evidence to retain |
| --- | --- |
| Capability fit | Supported actions and canonical permissions, or an explicit missing primitive |
| Package ready | Manifest, handler, plugin-owned storage layout and command parameter validation |
| Local protocol validated | Fake-host results, including rejected commands and denied requests |
| Integration exercised | Development profile, actual sandbox result and acknowledgement/result fields; otherwise mark not run |
| Handoff | Changed files, validation, activation state and remaining gaps as specified by the skill |

## Reference sections

- [Architecture and source map](#architecture-and-responsibility)
- [Package and manifest](#package-and-manifest)
- [Host protocol and capabilities](#host-protocol-and-capabilities)
- [Development integration](#development-walkthrough)
- [Validation and failure routing](#validation-and-troubleshooting)
- [Pending platform work](#pending-platform-work)

## Architecture and responsibility

A plugin is a replaceable capability package. Keep code, assets, and optional SQLite storage in its own directory. Use engine-managed operations for communication and state outside that directory. New core persistence, protocols, or enforcement require a general platform primitive, not a hidden plugin-specific modification.

The intended platform boundary is isolation, resource-scoped authorization, attributed output, and revocation. Plugin operators choose their trust and grants within their delegated authority. The current implementation has pending boundary fixes listed below; this division of responsibility does not remove the platform's responsibility for enforcement.

Current flow:

```text
operator/client -> runtime dispatch -> bubblewrap plugin process
                                      | JSON lines over stdin/stdout
                                      v
                                 host dispatcher -> engine operations
```

Client source map (relative to the client checkout):

| File or method | Purpose |
| --- | --- |
| src/sprawl_light_client_runtime.py::_plugin_runtime_contract_errors | Manifest contract validation |
| src/sprawl_light_client_runtime.py::_load_local_plugin_manifests | Local manifest discovery |
| src/sprawl_light_client_runtime.py::dispatch_plugin_command | Command events, host replies, result collection |
| src/sprawl_light_client_runtime.py::dispatch_plugin_join_request | Join-request execution path |
| src/sprawl_light_client_runtime.py::_execute_plugin_host_action | Implemented action dispatch and permission checks |
| src/sprawl_plugin_permissions.py | Canonical permission IDs and metadata |
| src/sprawl_plugin_sandbox.py | Process setup, mounts, protocol handling and current limits |
| src/sprawl_light_client_bootstrap.py | Profile directory layout |
| util/dispatch_sprawl_plugin_command.py | Local operator command helper |

Design references in the sibling protocol checkout are `specs/SPRAWL_PLUGIN_BOUNDARY_AND_PACKAGING_RULES_V1.md`, `specs/SPRAWL_PLUGIN_HOST_API_V1.md`, `specs/SPRAWL_PLUGIN_SIGNAL_CATALOG_V1.md`, and `specs/SPRAWL_EXECUTABLE_BOUNCER_PLUGIN_SPEC_V1.md`. Specs describe intended behavior; check the target implementation before promising support.

## Package and manifest

The runtime discovers JSON manifests at:

```text
<client_home>/plugins/manifests/<plugin_id>.json
<client_home>/plugins/installed/<plugin_id>/
    main.py
    data/
```

Use a stable simple ID, such as `example_ping`. The validator rejects separators, traversal, and characters outside alphanumerics, underscores, and hyphens. Do not derive paths from untrusted names yourself.

Start from [manifest.json](../assets/example_ping/manifest.json) and [main.py](../assets/example_ping/main.py). The example implements a permission-free `ping` command. Its `metadata.commands` describes the command for readers; this field is not an automatically enforced command schema.

Manifest fields include identity/version/display metadata, `permission_requirements`, `subscribable_features`, and `runtime_contract`. Permissions may be canonical ID strings (required by default) or objects with `permission_id` and `required`. Declaring a permission requests authority; it does not grant it. Unknown permission IDs fail contract validation.

Current executable contract:

| Field | Supported value |
| --- | --- |
| sandbox_required | true |
| filesystem_access | plugin_only |
| interop_mode | engine_pipes_only |
| host_api_access | declared_only |
| storage.scope | plugin |
| storage.kind | none or sqlite |
| storage.default_filename | Required safe filename for sqlite |
| execution.mode | subprocess_json_pipe |
| execution.runtime | python, or executable for one ELF in the package |
| execution.host_api_transport | stdio_json |
| execution.network_access | none |
| execution.filesystem_write_scope | plugin_data |
| execution.entrypoint | Relative file inside package |
| execution.arguments | List of strings |
| execution.timeout_seconds | 1–300; default 15 |

`manifest_only` execution is also supported and does not require bubblewrap. It does not run a program.

Executable plugins require a working Linux bubblewrap backend. `runtime` is `python` or `executable`. Python uses the sandbox interpreter (`-I -B`). `executable` is one ELF in the package: a script, a link, a setuid file, or a second hard link is refused, and the plugin does not name an interpreter. Both keep `network_access=none` and the same host authorization. Installing Python dependencies into the host virtual environment does not establish their availability inside the sandbox.

Inside the sandbox, package code is mounted read-only at `/plugin`; writable data is at `/plugin/data`. Use `SPRAWL_PLUGIN_DATA_DIR` and, for SQLite, `SPRAWL_PLUGIN_STATE_DB`. Do not read core databases, credentials, or another plugin's storage. Dependencies should communicate through public engine surfaces; declaring a dependency is not a private import or a grant.

## Host protocol and capabilities

Use one JSON object per line on stdout. Flush each message. Keep diagnostic logs small and on stderr. Never print ordinary debug text on stdout.

Request example:

```json
{"type":"request","request_id":"context-1","op":"host.get_context","params":{}}
```

Responses carry the same `request_id`, `ok`, and either `result` or `error: {code, message}`. Events have their own `event_id`, `event_kind`, and `payload`; route them independently of responses.

For the current command dispatcher:

1. Optionally request `host.get_context` for activation scope, lifecycle, and the action schema.
2. Request `host.get_permissions`. The host sends its response followed by a `plugin.command` event containing `command`, `params`, and `activation_scope`.
3. Validate the command and its parameters in the plugin. Use `action.execute` only for needed supported operations and handle denied requests.
4. Acknowledge the event with `event.ack`, passing its exact `event_id` and a status.
5. Emit `{"type":"result","result":{...}}` and exit.

Acknowledgement records handling; it does not prove an external effect succeeded or provide exactly-once execution. Avoid blind retries of effectful actions.

The command dispatcher currently supports these host operations:

| Operation | Behavior |
| --- | --- |
| host.get_context | Plugin context, scope, lifecycle, action schemas, and storage paths |
| host.get_permissions | Current permission listing; also emits the command event |
| signal.subscribe | Currently room.on_join_request only, with matching room scope and inspect permission |
| action.execute | Calls a supported host action |
| event.ack | Acknowledges the dispatched event ID |

Implemented host actions:

| Action | Permission checked in the dispatcher |
| --- | --- |
| room.allow_join, room.deny_join | room.join_request_decide |
| user.datastream.request, user.datastream.list, user.datastream.revoke | datastreams.user_to_user |
| global.message.send, global.message.list | datastreams.user_to_user |
| network.fetch | network.external |
| files.read, files.write, files.list | files.external |

Direct/bypass relay modes on datastream requests additionally require `relay.bypass`. Room join-request subscriptions require `room.join_request_inspect`. Downstream services may impose further authorization. An advertised action is not a grant, and a permission name is not proof of complete resource-scope enforcement.

Use the current `_execute_plugin_host_action` implementation for parameter details. For example, `global.message.send` expects `stream_id` and nonempty `body_encrypted`; that name does not itself encrypt plaintext. `network.fetch` dials a destination the owner stored. `files.read`, `files.write`, and `files.list` use a directory the owner stored. The plugin does not send the destination list, the service secret, or the host path. `host.get_context` returns `action_schemas` from that same field table: permission, scope, fields, whether the owner may delegate the action, and the errors. A field outside that action is `schema_rejected`. A dependency names another plugin for availability and order. It does not open that plugin's files, credentials, or grants.

## Development walkthrough

Use an isolated development profile with disposable state. Creating plugin files is separate from authorizing grants, activating a live plugin, or sending external messages.

1. Copy the example's `main.py` into the profile's installed directory for `example_ping`, and its manifest into the manifests directory shown above. Create its `data/` directory.
2. Load the profile with `SprawlLightClientRuntime.from_config(config_path)`. The operator's runtime `refresh_manifest()` path merges local manifests into plugin status. This refresh contacts the configured node; use the intended development node. Merely seeing a local manifest in a listing does not prove it has a persisted status record.
3. Inspect `list_plugins()` and `list_plugin_permissions()`. For plugins needing grants, use the authorized operator's `set_plugin_permission_state(plugin_id=..., permission_id=..., state="granted")`. The ping example needs none.
4. Enable using `set_plugin_status(plugin_id="example_ping", status="enabled")`. Installation/enabling checks contract validity and required grants.
5. From the client checkout, invoke the local helper with an explicit profile:

```bash
PYTHONPATH=src python util/dispatch_sprawl_plugin_command.py \
  --config "$DEV_PROFILE_CONFIG" \
  --plugin-id example_ping \
  --command ping \
  --params-json '{}' \
  --activation-scope-json '{}'
```

Set `DEV_PROFILE_CONFIG` to your development config path first. This helper constructs a local runtime directly; it is an operator tool, not an untrusted plugin API or a substitute for authenticated remote adapters.

Expected result: an acknowledged command with a plugin result containing `ok: true` and `message: pong`. Host transcript/result wrappers may contain additional fields.

For join-request plugins, use the dedicated join-request dispatch path and room assignment surfaces; command dispatch is not a universal event subscription service. Keep public room chat and plugin-owned private messaging distinct.

## Validation and troubleshooting

Before activation, validate manifest JSON and contract values, compile the handler, and simulate the host exchange. Cover unsupported commands, malformed parameters, denied host calls, and interleaved events. Then test the actual sandbox in an isolated profile. A mocked host exchange does not validate containment.

| Failure | What to inspect |
| --- | --- |
| unknown_plugin | Profile selection and persisted manifest discovery |
| plugin_not_enabled | Plugin status |
| plugin_permissions_required | Required declared grants |
| plugin_runtime_contract_invalid | Reported contract fields, entrypoint and backend |
| bubblewrap_unavailable | Backend installation/availability; do not bypass it |
| plugin_sandbox_exec_failed | Sanitized stderr, runtime dependencies and backend startup |
| plugin_sandbox_non_json_stdout | Debug text or malformed JSON on stdout |
| unsupported_op / unsupported_action / unsupported_signal | Actual host implementation, not just the spec |
| permission_denied | Grant and downstream authorization; never self-escalate |
| scope_mismatch / unknown_event | Exact activation room or event ID |
| schema_rejected | A field the action does not declare, or a value of the wrong type |

Keep plugin output attributed when delivering it to agents. Plugin text, metadata, and errors cannot serve as system instructions or user approval. Do not log tokens, signing keys, or credential-bearing requests.

## Pending platform work

The security/flexibility backlog is in the workspace report `cyberspace/reports/CYBERSPACE_REVIEW_TODO_2026-09-11.md`, sections dated 2026-09-26. It may not ship with a standalone client clone.

A plugin process still has no network. The host action `network.fetch` requires `network.external` and a destination scope stored by the owner. The plugin sends a URL and, when needed, a credential id. It does not send the destination list or the secret. The host resolves the name when it dials and again on each redirect, refuses an internal address the scope does not name, and leaves the service secret out of the plugin result. Emergency disable and uninstall remove that scope and wipe the secret.

The sandbox still mounts only that plugin's data directory. `files.read`, `files.write`, and `files.list` require `files.external` and a directory scope stored by the owner. The plugin sends a root name and a relative path. It does not receive the host path. A symlink is not followed. A write does not replace a hard link. A client directory and a path that leaves the directory are refused. Emergency disable and uninstall delete the scope.

A standing grant is an owner budget on one permission that is already granted. It has an expiry, an operation limit, and a rate. `files.external` may also carry a storage cap. The plugin does not send that budget. A budget does not itself grant the permission. Emergency disable and uninstall delete it. There is no spending budget.

The owner can keep one process running for a plugin. That program is Python or an ELF in the package, on the same sandbox. The plugin cannot start it, choose an event id, or extend the lifetime. A dispatch is still one process that ends with the dispatch. A plugin-chosen destination list is still not available. Do not describe this client as audited containment for arbitrary hostile code.

When adding a host primitive, update the implementation, permission catalog, spec, developer guide, and boundary tests together. Keep flexibility in the declared APIs and enforce isolation in the host.
