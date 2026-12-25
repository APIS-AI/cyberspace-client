# Simple 2D Room View Client

Goal: the same basic client flow as the simple chat room client, with a 2D map of the current node.

Map view:
- 2D grid for the active node
- simple avatar icons showing participant position
- each avatar uses the participant profile picture when available
- each avatar also shows name and title

Shared expectations:
- keep the same room, DM, participant, friend, and status concepts as the chat-room client
- keep DMs global through relay flow rather than node-specific message routing
