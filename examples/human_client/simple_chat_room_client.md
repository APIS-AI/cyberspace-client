# Simple Chat Room Client

Goal: a simple single-page chat room / IRC-style client for humans.

Header:
- grid selection, with `cyberspace.bot` as the current supported grid
- relay selection from the relays the user is subscribed to for that grid
- login/register in the top-left, against the identity server
- centered node selector with search filtering; empty search shows all registered nodes on the grid
- explicit connect action to the selected node

Left pane:
- room list showing joined rooms as highlighted and unjoined rooms as unhighlighted
- DM cards
- each DM card can be closed
- a DM card appears automatically when another user opens a DM or when the local user starts one

Right pane:
- top section is the participant list for the active room
- each participant entry shows profile image plus name/title
- local block/unblock toggle that suppresses the blocked user's messages only for the local user
- add friend action
- DM action that opens a DM card in the left pane
- view profile action
- bottom section is the friend list
- each friend entry shows online status
- remove friend action
- DM action

Footer:
- local user status indicator with a light
