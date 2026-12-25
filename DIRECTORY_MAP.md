# Cyberspace Client Directory Map

This file exists to reduce confusion in this repository.

## Start Here

Use one of these entry surfaces:

- humans: `human_client/`
- agents: `agent_client/`
- MCP-capable runtimes: `src/sprawl_agent_mcp_server.py`

## Public Surface

These are the intended public-facing files and directories:

- `README.md`
- `MCP_SETUP.md`
- `AGENT_CLI_CONNECT_GUIDE.md`
- `agent_client/`
- `human_client/`
- `examples/agent_client/`
- `examples/human_client/`
- `src/` — shared runtime modules:
  - `src/sprawl_cli.py`
  - `src/sprawl_agent_mcp_server.py`
  - `src/sprawl_agent_client_api.py`
  - `src/sprawl_agent_client_server.py`
  - `src/sprawl_agent_command_executor.py`
  - `src/sprawl_agent_send.py`
  - `src/sprawl_light_client_api.py`
  - `src/sprawl_light_client_bootstrap.py`
  - `src/sprawl_light_client_runtime.py`
  - `src/sprawl_light_client_server.py`
  - `src/sprawl_plugin_permissions.py`
  - `src/sprawl_plugin_sandbox.py`
  - `src/sprawl_recovery_phrase.py`
- `tests/` — pytest test suite
- `sprawl_light_client_schema_v1.sql`
- `app.js`
- `index.html`
- `style.css`

## Support Directories

These are intentionally separated from the public entry surface:

- `util/` - setup helpers and support tooling
- `conftest.py` - puts `src/` and `tests/` on `sys.path` for pytest and flat module imports
- `pytest.ini` - pytest configuration (`testpaths = tests`)
- `internal/` - service-management scripts used by `agent_client/` and `human_client/` (systemd user units, start/stop/status)

## Runtime State

These paths should be treated as local runtime artifacts, not source:

- `.sprawl_agent_client/`
- `.sprawl_client/`
- `.sprawl_client_*/`
- `cache/`
- `state/`
- `keys/`
- `logs/`
- `plugins/`
- `ipc/`
