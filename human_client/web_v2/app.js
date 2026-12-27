import { useResident } from '/v2/profile.js';
import '/v2/i18n.js';
import { openSettingsRoute, registerSettings } from '/v2/settings.js';
import { command, getAccountSession } from '/v2/api.js';
import { refreshOwnerSettings, clearOwnerSettings } from '/desk/modules/owner_settings.js';
import { createGate } from '/v2/gate.js';
import * as wm from '/v2/wm.js';
import { syncPlugins } from '/v2/plugin_host.js';
import { pollChat, unreadCount } from '/desk/modules/chat-alerts.js';
import * as chatV2 from '/v2/chat.js';
import * as parcelsV2 from '/v2/parcels.js';

// Reuse battle-tested v1 modules inside v2's movable/resizable/expandable windows
import { plainName, roomTitle } from '/desk/modules/names.js';
import * as place from '/desk/modules/place.js';
import * as parcel from '/desk/modules/parcel.js';
import * as people from '/desk/modules/people.js';
import * as friends from '/desk/modules/friends.js';
import * as search from '/desk/modules/search.js';
import * as hear from '/desk/modules/hear.js';
import * as trust from '/desk/modules/trust.js';
import * as mail from '/desk/modules/mail.js';
import * as you from '/desk/modules/you.js';
import * as profile from '/desk/modules/profile.js';
import * as things from '/desk/modules/things.js';
import * as inventory from '/desk/modules/inventory.js';
import * as artifacts from '/desk/modules/artifacts.js';
import * as groups from '/desk/modules/groups.js';
import * as moderation from '/desk/modules/moderation.js';
import * as plugins from '/desk/modules/plugins.js';

const deskEl = document.getElementById('desk');
const topbarPlace = document.getElementById('topbar-place');
const topbarWho = document.getElementById('topbar-who');
const launcherMenu = document.getElementById('launcher-menu');
const launcherBtn = document.getElementById('btn-launcher');

const state = {
  session: null,
  rooms: [],
  roomId: null,
  parcelId: null,
  snapshot: null,
  plugins: [],
  pluginResults: {},
  pluginBusy: false,
  pluginError: '',
  roomBusy: false,
  openingRoom: false,
  saying: false,
  placeError: '',
  chatError: '',
  floor: null,
  friends: null,
  friendAsks: [],
  groupInvites: [],
  networkInvites: [],
  groups: null,
  groupMembers: {},
  governance: null,
  friendBusy: false,
  friendError: '',
  hearBusy: false,
  hearError: '',
  trustBusy: false,
  trustError: '',
  mailError: '',
  youBusy: false,
  youError: '',
  thingsBusy: false,
  thingsError: '',
  artifactsBusy: false,
  artifactsError: '',
  rezzed: null,
  landPlace: '',
  groupRoles: {},
  registryGroups: null,
  registryGroupMembers: {},
  registryGroupRoles: {},
  nodeRecord: null,
  groupBusy: false,
  groupError: '',
  moderationBusy: false,
  moderationError: '',
  audible: null,
  chatPolicy: null,
  statusPolicy: null,
  localGroupsPolicy: null,
  peopleBusy: false,
  peopleError: '',
  teleportOffers: [],
};

const localStudio = deskEl.hasAttribute('data-local-studio');
// The hosted build replaces api.js with its own wallet adapter.
const { roomModeration, deleteRoomMessage, selectedWalletName } = localStudio ? await import('/v2/api.js') : {};
const ctx = {
  deleteRoomMessage,
  moderation() {
    const viewer = state.viewer;
    if (!viewer || !state.session || !state.roomId || viewer.current_room_id !== state.roomId ||
        viewer.viewer_identity_id !== state.session.identity_id ||
        viewer.viewer_participant_id !== state.session.participant_id) return {};
    return viewer.room_moderation || {};
  },
  command,
  state,
  place: {
    refresh() {
      wm.refresh('place');
    },
    destroy() {},
  },
  enterRoom,
  teleportToNode,
  refreshPlugins,
  refreshPlace,
  refreshSocial,
  paintRoom,
  paintWho,
  refreshParcels: () => refreshRooms(),
  openPanel: (id) => wm.openPanel(id),
  showProfile: (identityId, name) => profile.show(ctx, identityId, name),
  repaintProfile: () => wm.refresh('profile'),
  repaintPlugins: () => wm.refresh('plugins'),
  repaintFriends: () => wm.refresh('friends'),
  repaintSearch: () => wm.refresh('search'),
  reloadYou: () => you.load(ctx),
  repaintHear: () => wm.refresh('hear'),
  repaintTrust: () => wm.refresh('trust'),
  repaintMail: () => wm.refresh('mail'),
  repaintYou: () => wm.refresh('you'),
  repaintThings: () => wm.refresh('things'),
  repaintInventory: () => wm.refresh('inventory'),
  repaintArtifacts: () => wm.refresh('artifacts'),
  reloadInventory: () => inventory.load(ctx),
  reloadArtifacts: () => artifacts.load(ctx),
  placeOnLand: (point) => inventory.placeOnLand(ctx, point),
  repaintParcel: () => wm.refresh('parcel'),
  repaintGroups: (opts) => wm.refresh('groups', opts),
  repaintModeration: () => wm.refresh('moderation'),
};

// Register Core, World, and Social modules
wm.register({
  id: 'place',
  title: 'This parcel',
  category: 'core',
  defaultOpen: true,
  description: 'Interactive spatial floor, movement, and portals.',
  mount: (host, deskCtx) => place.mount(host, deskCtx),
});
wm.register({ ...chatV2, badge: unreadCount });
window.addEventListener('chat-unread', wm.paintDock);
wm.register(parcelsV2);
wm.register({
  ...people,
  defaultOpen: true,
  category: 'core',
  description: 'Who is standing in this parcel, and a status line.',
  badge: (c) => (c.state.teleportOffers ? c.state.teleportOffers.length : 0),
});
wm.register({
  ...plugins,
  category: 'core',
  description: 'Install, enable, and manage UI, sound, and rendering plugins.',
});

// World & Space
wm.register({ ...parcel, title: 'Parcel settings', category: 'world', description: 'Edit parcel footprint, privacy, and chat rules.' });
wm.register({ ...inventory, category: 'world', description: 'Items and documents you carry.' });
wm.register({ ...artifacts, category: 'world', description: 'Artifacts placed on this parcel.' });
wm.register({ ...things, category: 'world', description: 'Interactive objects placed in this room.' });
wm.register({ ...hear, category: 'world', description: 'Toggle feature streams and room audio/events.' });

// Social & Governance
wm.register({
  ...friends,
  category: 'social',
  description: 'Friends list and incoming friend requests.',
  badge: (c) => (c.state.friendAsks ? c.state.friendAsks.length : 0),
});
wm.register({ ...you, category: 'social', description: 'Your profile, portrait, displayed badge, and home.' });
wm.register({ ...profile, category: 'social', description: 'Another person\'s portrait, name, and badge.' });
wm.register({ ...mail, category: 'social', description: 'Inbox, outbox, and waiting messages.' });
wm.register({ ...search, category: 'social', description: 'Search people, nodes, relays, groups, badges, and ads.' });
wm.register({ ...groups, category: 'social', description: 'Local and network groups.' });
wm.register({ ...moderation, category: 'social', description: 'Mute, kick, ban, and entry rules.' });
wm.register({ ...trust, category: 'social', description: 'Trusted nodes remembered by this client.' });
registerSettings(wm);

function panelFocused(id) {
  const active = document.activeElement;
  return Boolean(active && active.closest && active.closest(`[data-panel="${id}"]`));
}

function sessionText(value) {
  return String(value || '').trim();
}

function displayedName(session) {
  return sessionText(
    session.authoritative_display_name
    || session.public_display_name
    || session.authoritative_display_name_cached
    || session.public_display_name_cached
    || session.display_name,
  );
}

function permanentName(session) {
  const canonical = sessionText(session.canonical_name_display || session.canonical_name_display_cached);
  const parts = plainName(canonical).split(' ').filter(Boolean);
  const first = parts[0] || '';
  const listed = Array.isArray(session.available_last_names) ? session.available_last_names : [];
  const owned = listed.find((item) => item && item.is_default && sessionText(item.last_name));
  const permanentLast = sessionText(
    session.default_last_name
    || (owned && owned.last_name)
    || (parts.length > 1 ? parts[parts.length - 1] : ''),
  );
  if (first && permanentLast) return `${first} ${permanentLast}`;
  return plainName(canonical) || canonical;
}

function adoptSession(next) {
  if (!next || typeof next !== 'object') return;
  const prior = state.session || {};
  const merged = { ...next };
  if (!sessionText(merged.default_last_name) && sessionText(prior.default_last_name)) {
    merged.default_last_name = prior.default_last_name;
  }
  if (!sessionText(merged.canonical_name_display) && sessionText(prior.canonical_name_display)) {
    merged.canonical_name_display = prior.canonical_name_display;
  }
  const nextNames = Array.isArray(merged.available_last_names) ? merged.available_last_names : [];
  const priorNames = Array.isArray(prior.available_last_names) ? prior.available_last_names : [];
  if (!nextNames.length && priorNames.length) merged.available_last_names = priorNames;
  state.session = merged;
  useResident(merged.identity_id);
}

function paintWho() {
  if (localStudio) wm.refresh('account');
  const session = state.session || {};
  const name = displayedName(session);
  const registered = permanentName(session);
  const label = localStudio ? 'Connected as' : 'Signed in as';
  topbarWho.textContent = name ? `${label} ${name}` : '';
  if (registered) topbarWho.textContent += ` · Registered as ${registered}`;
}

function paintRoom() {
  const room = (state.rooms || []).find((item) => item.room_id === state.roomId);
  const card = state.floor && state.floor.room;
  const cardTitle = card && card.room_id === state.roomId ? String(card.title || '').trim() : '';
  if (room) topbarPlace.textContent = roomTitle(room);
  else if (cardTitle) topbarPlace.textContent = cardTitle;
  else topbarPlace.textContent = state.roomId ? 'This parcel' : 'Cyberspace';
}

let placeEpoch = 0;

async function loadFloor(roomId, epoch) {
  const cards = ['current_room', 'participants', 'portals', 'scene_objects'];
  const loaded = await Promise.all(cards.map(async (card) => {
    try {
      return await command('scene', { card, room_id: roomId });
    } catch (err) {
      return { card, error: err.message || String(err) };
    }
  }));
  if (epoch !== placeEpoch || state.roomId !== roomId) return;
  const byCard = {};
  const errors = [];
  for (const item of loaded) {
    if (item && item.error) errors.push(String(item.error));
    else if (item && item.card) byCard[item.card] = item;
  }
  const room = byCard.current_room && byCard.current_room.room_id === roomId ? byCard.current_room : null;
  state.floor = {
    room,
    participants: byCard.participants && Array.isArray(byCard.participants.items) ? byCard.participants.items : [],
    portals: byCard.portals && Array.isArray(byCard.portals.items) ? byCard.portals.items : [],
    objects: byCard.scene_objects && Array.isArray(byCard.scene_objects.items) ? byCard.scene_objects.items : [],
    error: [...new Set(errors)].join(' '),
  };
}

async function refreshRooms() {
  const result = await command('rooms_overview', { refresh: true });
  state.rooms = Array.isArray(result.items) ? result.items : [];
  paintRoom();
  wm.refresh('rooms', { background: true });
  if (!panelFocused('parcel')) wm.refresh('parcel', { background: true });
}

async function refreshPlace() {
  const epoch = ++placeEpoch;
  if (!state.roomId) {
    state.viewer = null;
    state.snapshot = null;
    state.floor = null;
    state.audible = null;
    wm.refresh('place');
    wm.refresh('chat');
    wm.refresh('rooms');
    return;
  }
  const roomId = state.roomId;
  let snapshot;
  try {
    snapshot = await command('room_snapshot', { room_id: roomId, sync: true });
  } catch (err) {
    const expired = err && err.detail && err.detail.code === 'cursor_expired';
    try {
      if (!expired) throw err;
      snapshot = await command('room_snapshot', { room_id: roomId, sync: false });
    } catch (failure) {
      if (localStudio && epoch === placeEpoch && roomId === state.roomId) {
        topbarPlace.textContent = 'Reconnecting…';
      }
      throw failure;
    }
  }
  if (epoch !== placeEpoch) return;
  state.snapshot = snapshot;
  const locationRoom = snapshot && snapshot.location && snapshot.location.room_id;
  const roomChanged = Boolean(locationRoom && locationRoom !== state.roomId);
  if (roomChanged) {
    state.roomId = locationRoom;
    state.rezzed = null;
    state.landPlace = '';
    paintRoom();
    wm.refresh('rooms');
    if (!panelFocused('parcel')) wm.refresh('parcel');
  }
  if (localStudio) {
    let viewer = null;
    let error = '';
    try {
      viewer = await roomModeration();
    } catch (err) {
      error = err.status === 404 ? 'Restart the local human client to load moderation.' :
        err.detail?.code === 'local_capability_denied' ? 'Moderation is unavailable for this local profile.' :
        err.status === 401 ? 'The browser session expired. Reload to reconnect.' :
        err.status === 403 ? 'Access to moderation permissions was denied.' :
        'Could not check moderation permissions. ' + err.message;
    }
    if (epoch !== placeEpoch) return;
    state.viewer = roomChanged ? null : viewer;
    state.moderationErrorNote = error || (!viewer?.room_moderation ?
      'This node did not report moderation permissions.' : '');
  }
  await loadFloor(state.roomId, epoch);
  if (epoch !== placeEpoch) return;
  try {
    const heard = await command('audible', { limit: 50 });
    if (epoch === placeEpoch && heard && Array.isArray(heard.items)) {
      state.audible = heard.items;
      const me = state.session || {};
      pollChat(heard.items, state.roomId, me.identity_id,
        me.authoritative_display_name || me.public_display_name ||
        me.authoritative_display_name_cached || me.public_display_name_cached, me.display_name);
    }
  } catch {
    // Keep previous state.audible on transient poll errors instead of flapping back to snapshot.messages
  }
  try {
    const policy = await command('chat_policy', {});
    if (epoch === placeEpoch) state.chatPolicy = policy && policy.node ? policy : null;
  } catch {
    if (epoch === placeEpoch) state.chatPolicy = null;
  }
  try {
    const line = await command('status_line', {});
    if (epoch === placeEpoch) state.statusPolicy = line && typeof line.enabled === 'boolean' ? line : null;
  } catch {
    if (epoch === placeEpoch) state.statusPolicy = null;
  }
  try {
    const localGroups = await command('local_groups_policy', {});
    if (epoch === placeEpoch) {
      state.localGroupsPolicy = localGroups && typeof localGroups.allow_resident_local_groups === 'boolean'
        ? localGroups
        : null;
    }
  } catch {
    // Keep previous localGroupsPolicy on transient errors or older nodes
  }
  if (epoch !== placeEpoch) return;
  paintRoom();
  wm.refresh('place', { background: true });
  wm.refresh('chat', { background: true });
  if (!panelFocused('rooms')) wm.refresh('rooms', { background: true });
  if (!panelFocused('you')) wm.refresh('you', { background: true });
  if (!panelFocused('parcel')) wm.refresh('parcel', { background: true });
  if (!panelFocused('people')) wm.refresh('people', { background: true });
  if (!panelFocused('moderation')) wm.refresh('moderation', { background: true });
  if (!panelFocused('things')) wm.refresh('things', { background: true });
  if (!panelFocused('inventory')) inventory.load(ctx).catch(() => {});
  if (!panelFocused('artifacts')) artifacts.load(ctx).catch(() => {});
  if (roomChanged) mail.load(ctx).catch(() => {});
}

let socialEpoch = 0;

function applyRequests(result) {
  const asks = Array.isArray(result.requests) ? result.requests : [];
  state.friendAsks = asks.filter((item) => item && item.request_kind === 'friend.request');
  state.teleportOffers = asks.filter((item) => item && item.request_kind === 'teleport.offer');
  state.groupInvites = Array.isArray(result.group_invitations) ? result.group_invitations : [];
  state.networkInvites = Array.isArray(result.network_group_invitations) ? result.network_group_invitations : [];
}

async function refreshSocial() {
  const epoch = ++socialEpoch;
  const [friendsResult, requestsResult] = await Promise.all([
    command('friends').then((item) => ({ item })).catch((err) => ({ error: err })),
    command('requests', { request_state: 'pending' }).then((item) => ({ item })).catch((err) => ({ error: err })),
  ]);
  if (epoch !== socialEpoch) return;
  if (friendsResult.item) {
    state.friends = Array.isArray(friendsResult.item.items) ? friendsResult.item.items : [];
    if (!state.friendBusy) state.friendError = '';
  }
  if (requestsResult.item) applyRequests(requestsResult.item);
  if (!panelFocused('friends')) wm.refresh('friends', { background: true });
  if (!panelFocused('groups')) {
    wm.refresh('groups', { background: true });
    if (typeof groups.sync === 'function') groups.sync(ctx).catch(() => {});
  }
  if (!panelFocused('people')) wm.refresh('people', { background: true });
}

async function refreshPlugins() {
  const result = await command('plugins_overview');
  state.plugins = Array.isArray(result.plugins) ? result.plugins : [];
  state.governance = result.node_governance || null;
  state.nodeRecord = await you.registryNode(result, command);
  await syncPlugins(ctx);
  if (!panelFocused('plugins')) wm.refresh('plugins', { background: true });
  if (!panelFocused('groups')) wm.refresh('groups', { background: true });
  if (!panelFocused('moderation')) wm.refresh('moderation', { background: true });
  if (!panelFocused('you')) wm.refresh('you', { background: true });
  if (!panelFocused('things')) wm.refresh('things', { background: true });
}

async function teleportToNode(payload) {
  if (!payload || state.roomBusy) return null;
  state.roomBusy = true;
  state.placeError = '';
  state.chatError = '';
  wm.refresh('rooms');
  try {
    clearOwnerSettings();
    const result = await command('teleport', payload).finally(() => { refreshOwnerSettings(); });
    try {
      const nextStatus = await command('status');
      if (nextStatus && nextStatus.session) adoptSession(nextStatus.session);
    } catch {
      // keep existing session metadata if status refresh fails
    }
    state.rooms = [];
    state.floor = null;
    state.snapshot = null;
    state.audible = null;
    state.rezzed = null;
    state.landPlace = '';
    state.localGroupsPolicy = null;
    state.statusPolicy = null;
    state.chatPolicy = null;
    state.roomId = result && result.room_id ? String(result.room_id) : '';
    paintWho();
    paintRoom();
    await refreshRooms();
    await refreshPlace();
    await Promise.allSettled([
      refreshPlugins(),
      refreshSocial(),
      you.load(ctx),
      mail.load(ctx),
      inventory.load(ctx),
      artifacts.load(ctx),
    ]);
    wm.refresh('chat');
    wm.refresh('place');
    return result;
  } catch (err) {
    state.placeError = (err && err.message) || String(err);
    wm.refresh('place');
    throw err;
  } finally {
    state.roomBusy = false;
    wm.refresh('rooms');
    wm.refresh('parcel');
  }
}

async function enterRoom(roomId) {
  if (!roomId || state.roomBusy) return;
  state.roomBusy = true;
  state.placeError = '';
  state.floor = null;
  wm.refresh('rooms');
  try {
    await command('join_room', { room_id: roomId });
    state.roomId = roomId;
    paintRoom();
    await refreshPlace();
  } catch (err) {
    state.placeError = err.message || String(err);
    wm.refresh('place');
    throw err;
  } finally {
    state.roomBusy = false;
    wm.refresh('rooms');
    wm.refresh('parcel');
    if (state.roomId === roomId) mail.load(ctx).catch(() => {});
  }
}

function publicRoomId() {
  const rooms = Array.isArray(state.rooms) ? state.rooms : [];
  const match = rooms.find((room) => {
    const title = String((room && room.title) || '').trim();
    const kind = String((room && room.metadata && room.metadata.system_room_kind) || '').trim().toLowerCase();
    return kind === 'public' || title === 'Public' || title === 'Main';
  });
  return match && match.room_id ? String(match.room_id) : '';
}

async function showOpenedRoom(roomId) {
  state.roomId = roomId;
  paintRoom();
  state.openingRoom = false;
  wm.refresh('chat');
  await refreshPlace();
}

async function standAtOpening() {
  try {
    const placed = await command('opening_room');
    const roomId = placed && placed.room_id ? String(placed.room_id) : '';
    if (roomId) {
      await showOpenedRoom(roomId);
      return;
    }
  } catch (err) {
    const denied = Boolean(err && (err.status === 403 || (err.detail && err.detail.code === 'local_capability_denied')));
    if (!denied) throw err;
  }
  try {
    const card = await command('scene', { card: 'current_room' });
    const roomId = card && card.room_id ? String(card.room_id) : '';
    if (roomId) {
      await showOpenedRoom(roomId);
      return;
    }
  } catch {
    // This client has no joined room yet.
  }
  const roomId = publicRoomId();
  if (!roomId) throw new Error('Choose a parcel.');
  await enterRoom(roomId);
}

export async function enterDesk(status, configureWorkspace = null) {
  if (status && status.session) adoptSession(status.session);
  if (status && status.registry_endpoint) state.registryEndpoint = String(status.registry_endpoint).trim();
  const alreadyThere = status && String(status.current_room_id || '').trim();
  if (alreadyThere) state.roomId = alreadyThere;
  deskEl.classList.remove('hidden');
  if (!deskEl.hasAttribute('data-hosted')) refreshOwnerSettings();
  paintWho();
  paintRoom();
  if (configureWorkspace) configureWorkspace(ctx);
  wm.mount(
    document.getElementById('desktop'),
    document.getElementById('dock'),
    document.getElementById('launcher-body'),
    ctx,
  );
  openSettingsRoute();
  if (status?.registryOnly) return;
  if (localStudio) {
    const destination = new URLSearchParams(location.hash.slice(1)).get('teleport');
    if (destination) {
      history.replaceState(null, '', location.pathname + location.search);
      // A shared link must never move a resident without their consent.
      if (confirm('Travel to node ' + destination + '?')) {
        try {
          if (await teleportToNode({ node_id: destination })) wm.openPanel('chat');
        } catch {
          wm.openPanel('directory');
          wm.openPanel('place');
        }
      }
    }
  }
  await refreshRooms();

  // Stay where the node already placed this person. Otherwise stand on the
  // node's default position, or join Public when the node has not set one.
  state.placeError = '';
  let needsEntry = !state.roomId;
  if (state.roomId) {
    // Status remembers the last room even after the node drops the participant.
    // Only recover a rejected saved room, never a poll or an explicit travel.
    const savedRoom = state.roomId;
    if (localStudio) state.openingRoom = true;
    const initialRead = refreshPlace();
    const epoch = placeEpoch;
    try {
      await initialRead;
    } catch (err) {
      if (epoch !== placeEpoch || state.roomId !== savedRoom) return;
      if (localStudio && savedRoom === alreadyThere &&
          (err.detail?.code || err.message) === 'participant_not_connected') {
        needsEntry = true;
        state.roomId = null;
        paintRoom();
      } else {
        state.placeError = (err && err.message) || 'Could not open this parcel.';
        wm.refresh('place');
      }
    } finally {
      state.openingRoom = false;
    }
  }
  if (needsEntry) {
    state.openingRoom = true;
    wm.refresh('chat');
    try {
      await standAtOpening();
    } catch (err) {
      state.placeError = (err && err.message) || 'Could not join a parcel.';
      wm.refresh('place');
    } finally {
      state.openingRoom = false;
      wm.refresh('chat');
    }
  }

  await Promise.allSettled([
    refreshPlugins(),
    refreshSocial(),
    hear.load(ctx),
    trust.load(ctx),
    mail.load(ctx),
    you.load(ctx),
    inventory.load(ctx),
    artifacts.load(ctx),
  ]);
}

const gate = deskEl.hasAttribute('data-hosted') ? null : createGate({ onEnterDesk: enterDesk, selectedWalletName });

async function leave() {
  clearOwnerSettings();
  placeEpoch += 1;
  state.floor = null;
  let errorMsg = '';
  try {
    await command('disconnect');
  } catch (err) {
    const msg = String((err && err.message) || '');
    if (msg && msg !== 'no_active_client_session' && msg !== 'identity_not_connected') {
      errorMsg = msg;
    }
  }
  state.roomId = null;
  state.parcelId = null;
  state.snapshot = null;
  state.viewer = null;
  state.moderationErrorNote = '';
  state.session = null;
  useResident(null);
  deskEl.classList.add('hidden');
  launcherMenu.classList.add('hidden');
  const account = await getAccountSession();
  let localStatus = null;
  try {
    localStatus = await command('status');
  } catch {
    localStatus = null;
  }
  if (wm.reloadOnLeave() && !errorMsg) return location.reload();
  gate.show(account, errorMsg, localStatus);
}

// Topbar controls
launcherBtn.addEventListener('click', () => {
  const open = launcherMenu.classList.toggle('hidden') === false;
  launcherBtn.setAttribute('aria-expanded', String(open));
  if (open) wm.paintLauncher();
});

document.getElementById('launcher-close').addEventListener('click', () => {
  launcherMenu.classList.add('hidden');
  launcherBtn.setAttribute('aria-expanded', 'false');
});

document.addEventListener('keydown', (event) => {
  if (event.key === 'Escape' && !launcherMenu.classList.contains('hidden')) {
    launcherMenu.classList.add('hidden');
    launcherBtn.setAttribute('aria-expanded', 'false');
  }
});

document.getElementById('btn-reset-layout').addEventListener('click', () => {
  wm.reset();
});

document.getElementById('btn-leave').addEventListener('click', () => {
  if (gate) leave();
});

// Boot sequence
if (gate) (async function boot() {
  const account = await getAccountSession();
  let localStatus = null;
  try {
    localStatus = await command('status');
    if (localStatus && localStatus.connected) {
      gate.hide();
      await enterDesk(localStatus);
      return;
    }
  } catch {
    // Not connected yet — show gate
  }
  gate.show(account, '', localStatus);
}());

// Background polling while in desk (non-overlapping)
let pollInFlight = false;
window.setInterval(async () => {
  if (deskEl.classList.contains('hidden') || pollInFlight) return;
  pollInFlight = true;
  try {
    const tasks = [refreshSocial().catch(() => {})];
    if (state.roomId && !state.openingRoom) tasks.push(refreshPlace().catch(() => {}));
    if (!panelFocused('mail')) tasks.push(mail.load(ctx).catch(() => {}));
    if (!panelFocused('inventory')) tasks.push(inventory.load(ctx).catch(() => {}));
    if (!panelFocused('artifacts')) tasks.push(artifacts.load(ctx).catch(() => {}));
    await Promise.allSettled(tasks);
  } finally {
    pollInFlight = false;
  }
}, 4000);
