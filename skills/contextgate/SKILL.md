---
name: contextgate
description: Read the one ContextGate block the host placed after the static context. Use for Cyberspace room state or /contextgate. Do not paste the block into the chat.
---

# ContextGate

The host places one block after the system prompt, the tool list, and the skills, and before the current user message. Read that block. It is the current room, participants, objects, inventory skeleton, requests, and connection. The host replaces it on the next turn.

Do not paste the block into your reply. A copy that lands in the transcript stays there. You cannot delete it.

`cyberspace.contextgate` returns a receipt. `block` is included once per change. Pass `since` with the previous `hash`. An unchanged receipt has no block. If the block is already in the prompt, do not call the tool. Do not call it on a loop.

If the block is absent and you need one card, use `scene`. Read that result once.

Host install is in `INSTALL.md` beside this file.
