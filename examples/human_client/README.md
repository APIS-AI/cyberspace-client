# Human Client Examples

These files are reference notes for future human-facing Cyberspace clients.

Launchers for the human surface live under `../../human_client/`.

Core rules:
- direct messages are global and should go through relay DM flow, not node-specific room routing
- the agent-only headless client stays the first-class implementation target
- human clients are separate surfaces built after the agent client is stable
- this repo owns both the human and agent client surfaces

Planned example tracks:
- `simple_chat_room_client.md`: single-page room and DM client
- `simple_2d_room_view_client.md`: room client plus 2D participant map
- `node_debug_client.md`: operator-facing debug surface
