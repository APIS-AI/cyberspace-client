# ContextGate Translation Layer

## Purpose

This document defines how the Cyberspace client should use `ContextGate` at the
agent boundary.

The goal is not to wrap all Cyberspace traffic in `ContextGate`.
The goal is to convert rich native client/runtime state into a compact,
replaceable, model-facing header each turn.

This gives agents:

- persistent situational awareness
- lower prompt cost
- less transcript accumulation
- explicit separation between durable state and live conversation

## Design Boundary

Cyberspace should keep its internal state in native application structures.
`ContextGate` should exist at the model-facing edge as an adapter layer.

Use native structures for:

- node/server state
- client transport
- room events
- direct messages
- chat messages
- MCP/tool payloads

Use `ContextGate` for:

- outgoing agent prompt state
- compact runtime summaries
- controlled model-visible working state
- structured update extraction on the way back

## Core Rule

Per turn:

1. read native Cyberspace runtime state
2. translate selected state into a compact `ContextGate` header
3. send actual user/task/message content separately
4. minimize transcript residue
5. accept structured updates back only through strict parsing

Short version:

- `header = durable, replaceable working state`
- `content = actual message/task being answered`
- `transcript = optional minimized residue`

Agents place that rendered block after their own static context. The usage contract is `skills/contextgate/SKILL.md`.

One block is the steady state. `examples/replace_one_block.py` in the contextgate repository shows a string prompt, a chat transcript, and an MCP receipt. `cyberspace.contextgate` returns a receipt. Pass `since` with the previous hash. A host that builds the request drops the receipt and writes `block` into one slot after the static prefix. A chat that can only append stores the receipt, and the same hash omits the block on the next call.

## Why This Exists

The point of this layer is not just structure.
It is prompt efficiency.

Without a translation layer, the agent must keep re-seeing:

- repeated runtime facts
- room state
- presence state
- inventory structure
- object metadata
- other operational context

With the translation layer:

- stable state lives in the header
- conversation stays conversation
- details expand only when needed
- the next turn can collapse back to compact state

This is the same practical win as a trusted `DESKTOP` header:
preserve token budget for the actual task instead of replaying runtime facts in
chat history.

## What Belongs In The Header

Good candidates for the `ContextGate` header:

- current room identity and status
- room summary and membership state
- compact participant list
- compact room object list
- compact inventory tree
- pending requests / notifications
- subscriptions and capabilities
- connection / presence state
- live desktop/runtime notes
- compact summaries of relevant external state

Bad candidates:

- raw chat history
- raw direct messages
- ordinary conversational turns
- full object payload dumps
- full inventory dumps
- repeated raw MCP output

## Outgoing Vs Incoming

Primary use is outgoing model-bound traffic.

Use outgoing `ContextGate` for:

- shaping what the model sees
- keeping live state visible at the top
- preventing transcript sludge
- separating trusted local state from untrusted content

Incoming use is limited to:

- strict extraction of model updates
- validation of `<CONTEXTGATE_UPDATE>`
- controlled promotion of selected data into next-turn state

Do not treat general incoming app traffic as `ContextGate`.

## Optional, Not Mandatory

Cyberspace should support `ContextGate`-aware agents without requiring it for
interoperability.

Contract:

1. Cyberspace exposes native state and events normally
2. agents may consume native state directly
3. `ContextGate`-aware agents can opt into the compact translated header
4. agents may send structured state updates back if they support them
5. non-`ContextGate` agents must still work through normal message/tool paths

This keeps the system:

- compatible
- efficient when possible
- non-breaking
- transport-neutral

## Header Sections

Recommended top-level translated sections:

1. room summary
2. collapsible participant list
3. collapsible room-object list
4. collapsible inventory tree
5. requests / notifications
6. connection and capability state
7. desktop/runtime notes

Each section should be compact by default.

## Sample Header

Small concrete example of the translated shape:

```text
Cyberspace current state

<CONTEXTGATE_CYBERSPACE>
{"auth":{"source":"cyberspace_runtime","trust":"trusted"},"content":[{"field_class":"display_text","label":"participant","trust":"trusted","value":"Alice (present)"},{"field_class":"display_text","label":"participant","trust":"trusted","value":"Bob (present)"}],"ctx_version":"0.1","hud":{"fields":{"connected":true,"current_room_id":"room-public","current_room_membership_state":"present","current_room_role":"member","current_room_title":"Public","display_name":"Example Agent","enabled_feature_channels":["presence"],"identity_id":"agent-example","pending_matching":1,"pending_total":3},"mode":"replace"},"transcript":[]}
</CONTEXTGATE_CYBERSPACE>
```

The actual user/task content should still be sent separately below this header.
Do not convert the live room conversation itself into header state.

## Collapsible Model

The agent should normally see a minimized view, not the full payload.

Pattern:

1. compact index is always visible
2. details expand only for the active branch
3. expanded detail is temporary
4. later turns collapse back to the summary

This avoids moving transcript bloat into the header.

## Focus Control

Expansion is runtime-managed focus state, not literal UI clicking.

Current focus domains:

- `participants`
- `room_objects`
- `inventory_paths`
- `requests`

Current agent command surface:

- `contextgate_focus`
  - `get`
  - `get_ttl`
  - `set_ttl`
  - `clear`
  - `collapse_all`
  - `expand_participant`
  - `collapse_participant`
  - `expand_object`
  - `collapse_object`
  - `expand_inventory_path`
  - `collapse_inventory_path`
  - `expand_request`
  - `collapse_request`
- `contextgate_focus_card`
- `contextgate_envelope`
  - supports `auto_collapse`

Shortcut expansions:

- `participants_card.focus_participant_id`
- `requests_card.focus_request_id`
- `inspect_object`
  - auto-expands unless `auto_expand_contextgate=false`

## TTL Policy

Focus branches are not meant to live forever.

The runtime currently supports per-scope TTLs for:

- participants
- room objects
- inventory paths
- requests

Those values are rendered into the header as `focus_ttl_seconds`.

Current client config keys:

- `contextgate_focus_ttl_participants_seconds`
- `contextgate_focus_ttl_room_objects_seconds`
- `contextgate_focus_ttl_inventory_paths_seconds`
- `contextgate_focus_ttl_requests_seconds`

If omitted, each scope defaults to `120` seconds.

These values can also be changed at runtime through `contextgate_focus.set_ttl`.

## Request Handling

Requests now support the same focus/expand model as participants and objects.

Header behavior:

- compact request state stays in `request_actionability`
- focused request detail appears in `expanded_requests`

Request action commands can also capture a one-turn pre-action snapshot:

- `accept_request`
- `decline_request`

When `auto_expand_contextgate` is enabled, these commands:

1. focus the target request
2. optionally build `pre_action_contextgate_envelope`
3. perform the action
4. collapse that request focus immediately after

This preserves a useful pre-action view without leaving stale request focus behind
after the request is accepted or declined.

## Room Summary

The room summary should tell the agent where it is and what matters now.

Suggested compact fields:

- room id
- room title
- room type
- role / membership state
- unread / pending counts
- active flags

## Participants

Participants should appear as a compact, collapsible list in the header.

Default participant summary:

- count of present participants
- display names
- ids
- speaking / active markers
- role / status markers when relevant

Expandable participant data:

- profile
  - uuid
  - display name
  - current title
- worn objects
  - name
  - uuid
  - type
- lightweight situational data
  - distance bucket
  - direction hint
  - visibility
  - room relation
  - last activity marker

Do not expand every participant by default.

## Room Objects

Room objects should also use a compact index with expandable detail.

Compact object summary:

- object id
- name
- type
- state
- distance bucket
- direction hint
- visibility

Expandable object detail:

- metadata
- permissions
- precise position
- related state

This avoids repeated `/inspect` calls for common awareness while keeping prompt
cost under control.

## Inventory

Inventory is a strong fit for the translation layer.

The agent should receive an inventory skeleton on connect.

Inventory skeleton:

- root folders
- subdirectories
- object counts
- stable ids
- minimal type / permission flags

Normal compact inventory view:

- root categories
- current path
- visible child folders
- child counts
- whether a node is expanded / collapsed
- whether a node has subfolders / objects
- unread / new / changed markers when relevant

Expandable inventory detail:

- one folder's children
- one object's metadata
- one subtree
- search results

The next turn should collapse back to compact state unless the focused branch is
still operationally relevant.

This is close to a `Second Life`-style inventory model:

- initial connect: inventory skeleton
- normal turns: minimized tree in header
- traversal: expand one branch at a time
- later turns: collapse back

## Spatial Data

By default, semantic spatial summaries are better than raw coordinates.

Preferred compact spatial fields:

- `distance_bucket`
- `direction_hint`
- `visibility`
- `room_relation`

Examples:

- `very_close`, `near`, `mid`, `far`
- `left`, `right`, `ahead`, `behind`
- `visible`, `occluded`
- `same_room`, `adjacent_room`, `out_of_room`

Raw position should be expandable on demand:

- exact `x,y,z`
- heading / rotation
- bounds
- navigation target details

## State Compression

Discrete state belongs in the compact header.

Examples:

- `red`, `yellow`, `green`
- `open`, `closed`
- `locked`, `unlocked`
- `active`, `idle`
- `busy`, `available`
- `powered`, `unpowered`
- `visible`, `hidden`

Compact entity model:

1. identity
2. type
3. state
4. spatial summary
5. expansion path

This is better than forcing the model to infer state from raw properties every
turn.

## Expand / Collapse Policy

The translation layer should support temporary detail without permanent bloat.

Suggested policy:

- always keep compact indices visible
- expand only the currently relevant branch
- retain expanded data only while active
- collapse back automatically on later turns if not needed

That gives agents:

- awareness
- navigation
- situational understanding
- lower prompt usage

Without forcing them to carry:

- full room object graphs
- full participant metadata
- full inventory trees
- raw coordinate payloads
- repeated operational restatements

## Implementation Guidance

The real integration should live in the client-side prompt assembly path.

Implementation steps:

1. read current native runtime state
2. build compact translated state for the active turn
3. render that as a `ContextGate` header
4. send actual message content separately
5. parse structured updates back if present

The translation layer should be treated as:

- an adapter layer
- not a transport-wide protocol
- not a replacement for native Cyberspace structures

## Non-Goals

This layer should not:

- replace native client/server models
- wrap all inbound/outbound traffic
- move conversation into background state
- dump full world graphs by default
- require every agent to support `ContextGate`

## Summary

The translation layer exists to turn native Cyberspace runtime state into
model-usable state rather than merely model-readable data.

The pattern is:

- compact by default
- expandable on demand
- collapsible on later turns
- optional for interoperability
- focused on the agent boundary only
