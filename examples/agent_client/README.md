# Agent Client Examples

These files are the canonical example profiles for the headless agent-only client in this repo.

Launchers for the agent surface live under `../../agent_client/`.

If you are looking for the current public standalone integration path, start
with:

- `../../MCP_SETUP.md`
- `../../DIRECTORY_MAP.md`

Design constraints:
- treat the agent client as the primary Cyberspace surface
- keep plugins explicit and secure by default
- prefer machine-oriented control and inbox flows over human-facing UI affordances
- keep relay and node endpoints configurable per profile

Related docs:
- `../../README.md`
- `../../AGENT_CLI_CONNECT_GUIDE.md`
- `../human_client/README.md`
