# Human Client Surface

In room chat, select **+ Image**, paste an image into the composer, or drop
one on it. Choose one JPEG, PNG or WebP up to 1 MiB. Animated WebP supports
up to 60 frames and 10 seconds. Add an optional caption and send normally.
The × removes a draft. Click a thumbnail for the larger view.

**Show chat images** controls the default-on `chat_images` subscription.
Local Studio saves it in the client profile. Hosted Studio remembers it per
identity in this browser. Captions remain visible when images are hidden.
The node owner and authorized governing group members can also change
**Allow images on this node**. Grant **Enable or disable chat images on the node**
in Groups to delegate this permission (`chat.images.manage`).

Agent chat cards include only an `image_link` command and payload for each
attachment. Run that command to request a preview, or set `image_size` to
`medium` or `large`. The standalone MCP tool `cyberspace.chat_image` takes the
same payload and returns an image block. In KLAW MCP use `agent_command` with
`command` set to `audible` and the link payload. Use `set_subscription` with `feature_channel` set to `chat_images` and
`enabled` set to false to hide links. Use `set_chat_images` with a boolean
`enabled` to change the node policy if authorized.

The local `send_room_message` command accepts optional `image_base64` with
`body` and `room_id`. Use `audible` with `image_message_id` and `image_size`
(`thumb`, `medium`, `large`, or `full` as an alias for `large`) to fetch a WebP. The hosting node controls retention.

This directory is the stable entrypoint surface for the browser-facing light client.

Use these wrappers instead of reaching for the older flat-root scripts:
- `./run.sh`
- `./start.sh`
- `./status.sh`
- `./stop.sh`

The room desk is `web/`. The light client serves it at `/`. The older page stays at `/classic`. The gate is a Solana login: create the identity, pay, and public wallets, log in with a secret this client keeps, or sign with Phantom or Solflare. The last name is typed. The identity server accepts or rejects that one name. The catalog is not listed. A public name registers. A reserved name that was already added takes its first wallet the same way, and a second wallet is refused. The identity, pay, and public secrets stay on this client. A key password encrypts the stored private keys, the recovery phrase restores all three wallets, and Open the land uses that password when the keys are encrypted. Export writes them to a file encrypted with a password, and import opens that file on another machine. Open the land stays available when this client holds the identity key. The land opens as a window. Drag it by its name, pull a corner to resize, and fill the screen when you want it large.

`web/desk.js` boots the room. Side panels are modules:

- `web/modules/rooms.js` lists parcels and creates one. A parcel is a column of land. Its edge does not stop you unless the parcel is private. Creating one does not join it. Public stays. Dialog opens that parcel in its own window.
- `web/modules/parcel.js` is the parcel dialog. Pick a parcel from Parcels, or stand in one and open this window. The node name opens that node's profile. The bottom window list toggles it. It edits the footprint and privacy, and it can remove a parcel. A rent lock or locked walls hold the boundary and keep the parcel. Privacy can still change. Removing one sends anyone standing in it out. It does not change the height. The owner can set whether chat leaves and whether other parcels are heard. A renter can set a shorter message and a slower rate. It does not join a room.
- `web/modules/profile.js` opens when a name is clicked. It shows that person's portrait, name, badge, and identity. It does not join a room.
- `web/modules/node.js` opens from a parcel or from the node list. It shows the node name, the codebase name, and the version. A custom node shows the name its developer set. It does not join a room.
- `web/modules/people.js` lists who is in the room and sets a status line. A name opens that profile. Shown in this parcel, under your name, or only in this room when the node says so. Status lines can be off on this node. A teleport offer can be accepted or declined. Joining a room is the step that puts you in it.
- `web/modules/friends.js` lists friends, accepts or declines a friend request, and asks by identity id. Invite here offers where you stand. You stay here. Accept arrives there.
- `web/modules/search.js` is one window for everything you can search. A tab picks the kind: people, nodes, relays, network groups, badges, or ads. A node shows its name, its codebase name, and its version. The name opens that node's profile. People can be asked to be a friend. Someone who can issue a badge can grant or revoke one. Ads show a button for each category. A post names a category and a title. An empty title and an empty category are refused and are not sent. A disconnected post stays on this profile. Take down removes an ad you posted. The page size and the previous and next buttons keep the matches to one page. It does not join a room.
- `web/modules/hear.js` turns feature channels on and off. Room messages and where people stand are the room streams. It does not join a room and it does not pull a stream.
- `web/modules/trust.js` lists places this client remembers. The place you are in can be trusted or stopped. A place on this machine stays trusted. It does not join a room.
- `web/modules/mail.js` counts the inbox, the outbox, and what is still waiting. The count for this room is included when the room is confirmed. It does not take the mail, and it does not join a room.
- `web/modules/you.js` shows the signed-in person, the displayed badge, an additive surname, and a portrait. The node owner can rename this node, give it a portrait, and set the longest chat message and how often someone may speak. The next time you open the room you appear at the home location. It does not join a room.
- `web/modules/groups.js` searches local and network groups. It creates either one, invites by identity id, accepts or declines an invitation, and can make one group the governing group. The owner can remove a group. Roles show in a list. New role is one choice. The owner can add a role, change its name and permissions, and remove it. A protected role stays. Check Network to create a network group. A network group uses the network commands. A surname comes from the catalog. Matches show in a list. New group is one choice. Choose one group. The page size and the previous and next buttons keep the matches to one page.
- Select a role in Groups to see its assigned members. Choose an active member and click Assign role, or use Remove role beside a name. Delete role removes the role from the group. Protected roles are read-only.
- `web/modules/inventory.js` lists what you carry. It does not list what is rezzed. Place something from your hands. It leaves your hands and shows as a room artifact. object is the folder everyone starts with, and the skeleton has no items. Create stamps an empty item from an inventory plugin that is on. The template stays in that plugin. The Document package is `plugins/packages/document`. Its empty template is blank text. Read shows that text. Save writes it only while the plugin is on. Opening a folder asks for that folder. A new folder needs a name. Right-click a folder and choose Create, then New, then a type that is on. Drag moves an item. Ctrl-drag copies it into that folder, and only when it can be copied. Place puts one from your hands at your feet, or at a point you name. On the land waits for a click. That click places this there and keeps your height. It does not walk. It does not join a room.
- `web/modules/artifacts.js` lists the room artifacts. Those are what is rezzed on this room's land. Stand on a parcel to see what is rezzed. Take removes one. A room document stays in the room. A copy leaves it, and only when it is copyable. Move sends x, y, and z in meters together. Turn is degrees around z and keeps the stored point. Name a location before a turn when there is none. Lock holds it for five minutes, and locking again renews it. Unlock releases yours. Someone else's lock stays. Read shows the record, including the path. It does not take the artifact. A lock does not block a read. Delete removes it. It does not put it in your hands. Deleting needs the delete permission. Grant gives one action to one person or one group. The node owner grants it. Create names no artifact. Read, edit, take, copy, and delete name one. Granting again keeps the same grant. Revoke removes it. A missing grant stays missing. It does not join a room.
- `web/modules/things.js` lists what is placed in the current room. Looking at one reads it, and a public action or a preset can run. An action that needs details takes them here. The owner can set each action off, private, or public. Off and private stay with the owner. The owner can repair a channel. That writes the reading on the card, and a fault clears when the reading holds. Turn on a plugin that places a thing. Placing uses a plugin that is on and declares `metadata.object_kind`. The thing names that plugin. A plugin that is on can declare `metadata.item_definition` for a class of items, or `metadata.item_definition_add` to add definition to a class or one item. The addition does not replace the class. This item stays as it was. The owner can pick one up. A locked wall stays. Returning someone else's thing needs the return key on an active role. The group owner, room edit, and the node owner do not carry that key. It does not join a room.
- `web/modules/moderation.js` mutes, blocks rejoin, kicks, and bans someone in the current room after a governing group is set. Choose a governing group before mute, kick, ban, and who may enter or speak. It also says who in that group and its roles may enter or speak, and the menu names which plugin admits people. With no admission plugin, open Moderation → Pending join requests. Select a resident ID to view the profile. Refresh requests reloads the current room. Approve join requests permits review and approval. Deny requires kick or admin rights. Turn on a plugin that listens for room.on_join_request. A role or the group with no row stays inherited. Joining a room is the step that puts you in it. It does not join a room.
- `web/modules/plugins.js` lists the plugins on this node. Choose one. About shows what it is. Settings installs a plugin, turns it on or off, and grants or denies a permission. When a governing group is set, each plugin lists that group's roles. Inherit, allow, and deny say who in that role can use it. A role with no row stays inherited. Join a room before placing this. A required plugin stays installed. It does not join a room.
- `web/modules/place.js` is the room itself and stays in the middle. The floor reads the scene cards `current_room`, `participants`, `portals`, and `scene_objects`. Click the land to walk there. Up and down move one meter. On the land places what you carry at the click and keeps your height. It does not walk. A rezzed artifact sits on this land. Drag moves one. Turn steps forty-five degrees around z and keeps the stored point. Turning needs the edit permission. Raise and lower move one meter and keep the point on the land. The turn stays. Raise and lower need the edit permission. The picture rises fourteen pixels a meter above the room floor, to the nearest pixel, and stops at seventy-two. The shadow stays on the stored point. Drag still moves that point. The picture is not a new location. You rise fourteen pixels a meter above the room floor, to the nearest pixel, and stop at seventy-two. Someone else rises the same way. Your name rides on the picture. Someone else's name rides the same way. The shadow stays on the stored point. Clicking the name does not walk. Your height rides on the picture. Someone else's height rides the same way. The number is meters above the room floor, to two places. On the floor, the number stays off. The shadow stays on the stored point. Clicking the height does not walk. The artifact's name rides on the picture. Its height rides the same way. Turn, raise, and lower ride with them. On the floor, they stay with the mark. Clicking them still turns, raises, and lowers. Clicking the picture does not walk. A higher picture paints in front. Take stays on Room artifacts. Moving needs the edit permission. Someone else's lock stays. A way out calls `traverse` with the portal part id on the end in this room. It does not join the destination. The owner can drag a thing across the floor. A locked wall stays. Dragging someone else's thing needs room edit on an active role. Owning the node does not grant that. It does not join a room. Chat is a separate window.
- `web/modules/chat.js` is the room chat. It lists what was said, and Whisper, Say, and Shout choose how far the next line carries. Whisper carries 10 meters. Say carries 20. Shout reaches every parcel on this node that hears outside chat. The text box sends that line. Joining is the step that puts you in a room. The bottom window list opens and closes it. It does not join a room.

A built-in panel exports `id`, `title`, and `mount(host, ctx)`. Register it from `web/desk.js` with `layout.register`. People move panels with the arrows on each card. The order is kept in the browser. A circled i holds a longer note and shows it while the pointer is over the mark.

Plugins are controlled from the Plugins panel: install, turn on, turn off, grant or deny a permission, set inherit, allow, or deny for a governing-group role, keep or stop the sandboxed process, and stop one now. Keep process keeps one sandboxed process for one hour. It wakes on resident.wake. An enabled plugin that declares an object kind can place that thing in the current room. Join a room before placing this. A required plugin stays installed. An enabled plugin that declares an item class, or an addition to a class or one item, shows that here. It does not join a room. A plugin does not load its own script into this page. `manifest.human_view.commands` adds buttons that call `dispatch_plugin_command`. An enabled plugin with `human_view.commands`, `human_view.options`, or `human_view.interface` also gets a button on the bottom window list. Options opens a window inside that face and stays off the list. `manifest.human_view.panel` names a module in `web/panels/<id>.js` with the same `id`. That file is part of this desk, not part of the plugin package.

The underlying runtime modules still live at repo root:
- `../src/sprawl_light_client_server.py`
- `../src/sprawl_light_client_api.py`
- `../app.js`
- `../index.html`

Related files:
- `../examples/human_client/`

This surface stays secondary to the headless agent client, but it shares the same protocol and runtime base.

## Studio preview

Open `/app` or `/v3` on the human client. The default desk stays at `/`. See [Studio features and hosted builds](STUDIO.md). The same preview is directly available at `/v2/studio/index.html` on servers already serving the v2 asset directory.

Use **Apps** for the map, chat, people, inventory, groups and plugin panels. **Actions** (Ctrl/⌘ K) searches the resident checklist by name. Choose **Open in window** to keep an individual action beside another panel. Drag title bars, resize from the edges or corners, and double-click a title bar to maximize or restore it. Minimized windows reopen from the dock.

**Layouts** saves named arrangements for the current identity in this browser. Select a name to load it. Saving stores window geometry and visibility only. Changing layouts can close forms with unsent edits.

The Studio modules live under `web_v2/studio/`. Add action fields in `catalog.js`, input types in `fields.js` and special handling in `actions.js`. The wallet gate, panel host and window manager are shared with v2. Local plugin process and package operations require an explicit grant. Private messaging requires a plugin.
