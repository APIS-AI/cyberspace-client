import { command } from '/desk/modules/bus.js';
import { refreshOwnerSettings, clearOwnerSettings } from '/desk/modules/owner_settings.js';
import { roomTitle } from '/desk/modules/names.js';
import * as layout from '/desk/modules/layout.js';
import * as rooms from '/desk/modules/rooms.js';
import * as parcel from '/desk/modules/parcel.js';
import * as people from '/desk/modules/people.js';
import * as friends from '/desk/modules/friends.js';
import * as search from '/desk/modules/search.js';
import * as hear from '/desk/modules/hear.js';
import * as trust from '/desk/modules/trust.js';
import * as mail from '/desk/modules/mail.js';
import * as you from '/desk/modules/you.js';
import * as profile from '/desk/modules/profile.js';
import * as nodeProfile from '/desk/modules/node.js';
import * as things from '/desk/modules/things.js';
import * as inventory from '/desk/modules/inventory.js';
import * as artifacts from '/desk/modules/artifacts.js';
import * as groups from '/desk/modules/groups.js';
import * as moderation from '/desk/modules/moderation.js';
import * as plugins from '/desk/modules/plugins.js';
import * as place from '/desk/modules/place.js';
import * as chat from '/desk/modules/chat.js';

const gate = document.getElementById('gate');
const desk = document.getElementById('desk');
const gateError = document.getElementById('gate-error');
const roomName = document.getElementById('room-name');
const who = document.getElementById('who');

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

const ctx = {
  command,
  state,
  place: null,
  enterRoom,
  teleportToNode,
  refreshPlugins,
  refreshPlace,
  refreshSocial,
  paintRoom,
  refreshParcels() {
    return refreshRooms();
  },
  openPanel(id) {
    layout.openPanel(id);
  },
  showProfile(identityId, name) {
    profile.show(ctx, identityId, name);
  },
  repaintProfile() {
    layout.refresh('profile');
  },
  showNode(node) {
    nodeProfile.show(ctx, node);
  },
  repaintNode() {
    layout.refresh('node');
  },
  repaintPlugins() {
    layout.refresh('plugins');
  },
  repaintFriends() {
    layout.refresh('friends');
  },
  repaintSearch() {
    layout.refresh('search');
  },
  reloadYou() {
    return you.load(ctx);
  },
  repaintHear() {
    layout.refresh('hear');
  },
  repaintTrust() {
    layout.refresh('trust');
  },
  repaintMail() {
    layout.refresh('mail');
  },
  repaintYou() {
    layout.refresh('you');
  },
  repaintThings() {
    layout.refresh('things');
  },
  repaintInventory() {
    layout.refresh('inventory');
  },
  repaintArtifacts() {
    layout.refresh('artifacts');
  },
  reloadInventory() {
    return inventory.load(ctx);
  },
  reloadArtifacts() {
    return artifacts.load(ctx);
  },
  placeOnLand(point) {
    return inventory.placeOnLand(ctx, point);
  },
  repaintParcel() {
    layout.refresh('parcel');
  },
  paintWho,
  repaintGroups() {
    layout.refresh('groups');
  },
  repaintModeration() {
    layout.refresh('moderation');
  },
};

layout.register({
  id: 'place',
  title: 'This parcel',
  mount: (host, deskCtx) => place.mount(host, deskCtx),
});
layout.register(chat);
layout.register(rooms);
layout.register(parcel);
layout.register(people);
layout.register(friends);
layout.register(search);
layout.register(hear);
layout.register(trust);
layout.register(mail);
layout.register(you);
layout.register(profile);
layout.register(nodeProfile);
layout.register(things);
layout.register(inventory);
layout.register(artifacts);
layout.register(groups);
layout.register(moderation);
layout.register(plugins);

function paintWho() {
  const session = state.session || {};
  who.textContent = String(
    session.authoritative_display_name
    || session.public_display_name
    || session.authoritative_display_name_cached
    || session.public_display_name_cached
    || session.display_name
    || ''
  ).trim();
}

function paintRoom() {
  const room = (state.rooms || []).find((item) => item.room_id === state.roomId);
  const card = state.floor && state.floor.room;
  const cardTitle = card && card.room_id === state.roomId ? String(card.title || '').trim() : '';
  if (room) roomName.textContent = roomTitle(room);
  else if (cardTitle) roomName.textContent = cardTitle;
  else roomName.textContent = state.roomId ? 'This parcel' : 'Choose a parcel';
}

function showDesk(status) {
  state.session = status && status.session ? status.session : state.session;
  gate.classList.add('hidden');
  desk.classList.remove('hidden');
  paintWho();
  paintRoom();
  layout.mount(
    document.getElementById('desktop'),
    document.getElementById('dock'),
    ctx,
  );
}

function showGate(message) {
  if (message) gateError.textContent = message;
  desk.classList.add('hidden');
  gate.classList.remove('hidden');
}

function panelFocused(id) {
  const active = document.activeElement;
  return Boolean(active && active.closest && active.closest(`[data-panel="${id}"]`));
}

async function refreshRooms() {
  const result = await command('rooms_overview', { refresh: true });
  state.rooms = Array.isArray(result.items) ? result.items : [];
  paintRoom();
  layout.refresh('rooms');
  if (!panelFocused('parcel')) layout.refresh('parcel');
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

async function refreshPlace() {
  const epoch = ++placeEpoch;
  if (!state.roomId) {
    state.snapshot = null;
    state.floor = null;
    state.rezzed = null;
    state.landPlace = '';
    state.audible = null;
    state.chatPolicy = null;
    state.statusPolicy = null;
    if (ctx.place) ctx.place.refresh();
    layout.refresh('chat');
    layout.refresh('rooms');
    if (!panelFocused('parcel')) layout.refresh('parcel');
    layout.refresh('people');
    if (!panelFocused('moderation')) layout.refresh('moderation');
    if (!panelFocused('things')) layout.refresh('things');
    if (!panelFocused('inventory')) inventory.load(ctx);
    if (!panelFocused('artifacts')) artifacts.load(ctx);
    return;
  }
  const roomId = state.roomId;
  let snapshot;
  try {
    snapshot = await command('room_snapshot', { room_id: roomId, sync: true });
  } catch (err) {
    const expired = err && err.detail && err.detail.code === 'cursor_expired';
    if (!expired) throw err;
    snapshot = await command('room_snapshot', { room_id: roomId, sync: false });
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
    layout.refresh('rooms');
    if (!panelFocused('parcel')) layout.refresh('parcel');
  }
  await loadFloor(state.roomId, epoch);
  if (epoch !== placeEpoch) return;
  try {
    const heard = await command('audible', { limit: 50 });
    if (epoch === placeEpoch && heard && Array.isArray(heard.items)) {
      state.audible = heard.items;
    }
  } catch {
    // Keep previous state.audible on transient poll errors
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
  if (ctx.place) ctx.place.refresh();
  layout.refresh('chat');
  if (!panelFocused('you')) layout.refresh('you');
  layout.refresh('rooms');
  if (!panelFocused('parcel')) layout.refresh('parcel');
  if (!panelFocused('people')) layout.refresh('people');
  if (!panelFocused('moderation')) layout.refresh('moderation');
  if (!panelFocused('things')) layout.refresh('things');
  if (!panelFocused('inventory')) inventory.load(ctx);
  if (!panelFocused('artifacts')) artifacts.load(ctx);
  if (roomChanged) mail.load(ctx);
}

function applyRequests(result) {
  const asks = Array.isArray(result.requests) ? result.requests : [];
  state.friendAsks = asks.filter((item) => item && item.request_kind === 'friend.request');
  state.teleportOffers = asks.filter((item) => item && item.request_kind === 'teleport.offer');
  state.groupInvites = Array.isArray(result.group_invitations) ? result.group_invitations : [];
  state.networkInvites = Array.isArray(result.network_group_invitations) ? result.network_group_invitations : [];
}

let socialEpoch = 0;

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
  } else if (!state.friendError) {
    state.friendError = friendsResult.error.message || String(friendsResult.error);
  }
  if (requestsResult.item) {
    applyRequests(requestsResult.item);
  } else if (!state.friendError) {
    state.friendError = requestsResult.error.message || String(requestsResult.error);
  }
  layout.refresh('friends');
  layout.refresh('groups');
  if (!panelFocused('people')) layout.refresh('people');
  if (!panelFocused('find')) layout.refresh('find');
}

async function refreshInbox() {
  if (desk.classList.contains('hidden') || state.friendBusy || state.groupBusy) return;
  const epoch = ++socialEpoch;
  const [friendsResult, requestsResult] = await Promise.all([
    command('friends').then((item) => item).catch(() => null),
    command('requests', { request_state: 'pending' }).then((item) => item).catch(() => null),
  ]);
  if (epoch !== socialEpoch) return;
  if (friendsResult && Array.isArray(friendsResult.items)) {
    state.friends = friendsResult.items;
    state.friendError = '';
  }
  if (requestsResult) applyRequests(requestsResult);
  if (!panelFocused('friends')) layout.refresh('friends');
  if (!panelFocused('groups')) {
    layout.refresh('groups');
    if (typeof groups.sync === 'function') groups.sync(ctx).catch(() => {});
  }
  if (!panelFocused('people')) layout.refresh('people');
  if (!panelFocused('find')) layout.refresh('find');
}

async function refreshPlugins() {
  const result = await command('plugins_overview');
  state.plugins = Array.isArray(result.plugins) ? result.plugins : [];
  state.governance = result.node_governance || null;
  state.nodeRecord = await you.registryNode(result, command);
  await layout.attachDeclared(state.plugins, plugins.declaredPanelId);
  plugins.syncPluginFaces(ctx);
  layout.refresh('plugins');
  layout.refresh('groups');
  if (!panelFocused('moderation')) layout.refresh('moderation');
  if (!panelFocused('you')) layout.refresh('you');
  if (!panelFocused('things')) layout.refresh('things');
  if (!panelFocused('inventory')) layout.refresh('inventory');
  if (!panelFocused('artifacts')) layout.refresh('artifacts');
}

async function teleportToNode(payload) {
  if (!payload || state.roomBusy) return null;
  state.roomBusy = true;
  state.placeError = '';
  state.chatError = '';
  layout.refresh('rooms');
  try {
    clearOwnerSettings();
    const result = await command('teleport', payload).finally(() => { refreshOwnerSettings(); });
    try {
      const nextStatus = await command('status');
      if (nextStatus && nextStatus.session) state.session = nextStatus.session;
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
    layout.refresh('chat');
    if (ctx.place && typeof ctx.place.refresh === 'function') ctx.place.refresh();
    return result;
  } catch (err) {
    state.placeError = (err && err.message) || String(err);
    if (ctx.place && typeof ctx.place.refresh === 'function') ctx.place.refresh();
    throw err;
  } finally {
    state.roomBusy = false;
    layout.refresh('rooms');
    layout.refresh('parcel');
  }
}

async function enterRoom(roomId) {
  if (!roomId || state.roomBusy) return;
  state.roomBusy = true;
  state.placeError = '';
  state.floor = null;
  layout.refresh('rooms');
  try {
    await command('join_room', { room_id: roomId });
    state.roomId = roomId;
    paintRoom();
    await refreshPlace();
  } catch (err) {
    state.placeError = err.message || String(err);
    if (ctx.place) ctx.place.refresh();
    throw err;
  } finally {
    state.roomBusy = false;
    layout.refresh('rooms');
    layout.refresh('parcel');
    if (state.roomId === roomId) mail.load(ctx);
  }
}

async function enterDesk(status) {
  showDesk(status);
  refreshOwnerSettings();
  await refreshRooms();
  await refreshPlugins();
  await refreshSocial();
  await hear.load(ctx);
  await trust.load(ctx);
  await mail.load(ctx);
  await you.load(ctx);
  await inventory.load(ctx);
  await artifacts.load(ctx);
}

async function openRoom() {
  gateError.textContent = '';
  const button = document.getElementById('open-room');
  button.disabled = true;
  try {
    const endpoint = document.getElementById('node-endpoint').value.trim();
    const payload = {};
    if (endpoint) payload.node_endpoint = endpoint;
    const keyPassword = document.getElementById('land-password').value;
    if (keyPassword) payload.passphrase = keyPassword;
    const status = await command('connect', payload);
    await enterDesk(status);
  } catch (err) {
    const message = err.message || String(err);
    if (desk.classList.contains('hidden')) showGate(message);
    else {
      state.placeError = message;
      if (ctx.place) ctx.place.refresh();
    }
  } finally {
    button.disabled = false;
  }
}

function clearSocial() {
  state.friends = null;
  state.friendAsks = [];
  state.teleportOffers = [];
  state.groupInvites = [];
  state.networkInvites = [];
  state.groups = null;
  state.groupMembers = {};
  state.governance = null;
  state.friendError = '';
  state.groupError = '';
  state.moderationError = '';
  state.hearBusy = false;
  state.hearError = '';
  state.trustBusy = false;
  state.trustError = '';
  state.mailError = '';
  state.youBusy = false;
  state.youError = '';
  state.groupRoles = {};
  state.registryGroups = null;
  state.registryGroupMembers = {};
  state.registryGroupRoles = {};
  state.nodeRecord = null;
  search.reset();
  groups.reset();
  hear.reset();
  trust.reset();
  mail.reset();
  you.reset();
  profile.reset();
  nodeProfile.reset();
  things.reset();
  inventory.reset();
  artifacts.reset();
  state.thingsBusy = false;
  state.thingsError = '';
  state.inventoryBusy = false;
  state.inventoryError = '';
  state.artifactsBusy = false;
  state.artifactsError = '';
  state.rezzed = null;
  state.landPlace = '';
  layout.refresh('search');
  layout.refresh('groups');
  layout.refresh('hear');
  layout.refresh('trust');
  layout.refresh('mail');
  layout.refresh('you');
  layout.refresh('node');
  layout.refresh('things');
  layout.refresh('inventory');
  layout.refresh('artifacts');
}

async function leave() {
  clearOwnerSettings();
  placeEpoch += 1;
  state.floor = null;
  try {
    await command('disconnect');
  } catch (err) {
    const message = String(err && err.message || '');
    if (message && message !== 'no_active_client_session' && message !== 'identity_not_connected') {
      gateError.textContent = message;
    }
  }
  state.roomId = null;
  state.parcelId = null;
  state.snapshot = null;
  state.session = null;
  clearSocial();
  showGate('');
}

function browserProvider() {
  const solana = window.solana;
  const solflare = window.solflare;
  if (solana && typeof solana.signMessage === 'function') return solana;
  if (solflare && typeof solflare.signMessage === 'function') return solflare;
  return null;
}

function applyAccount(account) {
  const holdsKey = Boolean(account && account.logged_in && account.key_on_client);
  document.getElementById('land-row').classList.toggle('hidden', !holdsKey);
  document.getElementById('export-row').classList.toggle('hidden', !holdsKey);
}

async function accountSession() {
  const response = await fetch('/account/session', {
    credentials: 'same-origin',
    headers: { Accept: 'application/json' },
  });
  if (!response.ok) return { logged_in: false };
  return response.json();
}

async function postWallet(path, body) {
  const response = await fetch(path, {
    method: 'POST',
    credentials: 'same-origin',
    headers: { Accept: 'application/json', 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  let data = {};
  try {
    data = await response.json();
  } catch {
    data = {};
  }
  if (!response.ok) {
    const detail = data.detail;
    const message = detail && typeof detail === 'object' ? (detail.hint || detail.code) : detail;
    throw new Error(message || 'Request failed');
  }
  return data;
}

function showSecrets(data) {
  const box = document.getElementById('wallet-secrets');
  box.replaceChildren();
  const note = document.createElement('p');
  note.textContent = 'These stay on this client. Copy them if you want a plaintext copy. Export saves a file encrypted with a password.';
  box.append(note);
  for (const [label, wallet] of [['Identity', data.identity], ['Pay', data.pay], ['Public', data.public]]) {
    if (!wallet || !wallet.address) continue;
    const line = document.createElement('p');
    line.textContent = label + ' ' + wallet.address;
    box.append(line);
    if (wallet.secret) {
      const secret = document.createElement('p');
      secret.className = 'wallet-secret';
      secret.textContent = wallet.secret;
      box.append(secret);
    }
  }
  const phraseText = (data.identity && data.identity.recovery_phrase) || data.recovery_phrase;
  if (phraseText) {
    const label = document.createElement('p');
    label.textContent = 'Recovery phrase';
    box.append(label);
    const phrase = document.createElement('p');
    phrase.className = 'wallet-secret';
    phrase.textContent = phraseText;
    box.append(phrase);
  }
  box.classList.remove('hidden');
}

let walletMode = 'create';

const SAVED_PASSWORDS_KEY = 'cyberspace.saved-key-passwords';

function readSavedPasswords() {
  try {
    const parsed = JSON.parse(localStorage.getItem(SAVED_PASSWORDS_KEY) || '{}');
    if (!parsed || typeof parsed !== 'object') return {};
    return parsed;
  } catch {
    return {};
  }
}

function rememberKeyPassword(name, password, save) {
  const saved = readSavedPasswords();
  if (save && password) saved[name] = password;
  else delete saved[name];
  localStorage.setItem(SAVED_PASSWORDS_KEY, JSON.stringify(saved));
}

function shortAddress(address) {
  const text = String(address || '');
  if (text.length <= 12) return text;
  return text.slice(0, 4) + '…' + text.slice(-4);
}

async function loadSavedLogins() {
  const select = document.getElementById('saved-login');
  if (!select || select.dataset.loaded === 'yes') return;
  const response = await fetch('/account/wallet/saved', {
    credentials: 'same-origin',
    headers: { Accept: 'application/json' },
  });
  let data = {};
  try {
    data = await response.json();
  } catch {
    data = {};
  }
  if (!response.ok) {
    const detail = data.detail;
    const message = detail && typeof detail === 'object' ? (detail.hint || detail.code) : detail;
    throw new Error(message || 'Saved logins could not be loaded.');
  }
  const items = Array.isArray(data.items) ? data.items : [];
  const placeholder = document.createElement('option');
  placeholder.value = '';
  placeholder.textContent = items.length ? 'Choose a saved login' : 'No saved logins';
  select.replaceChildren(placeholder);
  let selected = '';
  for (const item of items) {
    const name = item && String(item.canonical_name || '').trim();
    if (!name) continue;
    const option = document.createElement('option');
    option.value = name;
    const address = shortAddress(item.address);
    option.textContent = address ? name + ' · ' + address : name;
    if (item.encrypted) option.dataset.encrypted = 'yes';
    select.append(option);
    if (item.selected) selected = name;
  }
  if (selected) select.value = selected;
  select.dataset.loaded = 'yes';
}

function applySavedLogin() {
  const select = document.getElementById('saved-login');
  if (!select) return;
  const name = select.value.trim();
  if (!name) return;
  const parts = name.split(/\s+/);
  document.getElementById('first-name').value = parts[0] || '';
  document.getElementById('surname-text').value = parts.slice(1).join(' ');
  const saved = readSavedPasswords();
  const password = typeof saved[name] === 'string' ? saved[name] : '';
  document.getElementById('key-password').value = password;
  document.getElementById('save-password').checked = Boolean(password);
}

function setWalletMode(mode) {
  walletMode = mode;
  document.getElementById('mode-create').classList.toggle('solid', mode === 'create');
  document.getElementById('mode-login').classList.toggle('solid', mode === 'login');
  document.getElementById('mode-browser').classList.toggle('solid', mode === 'browser');
  document.getElementById('mode-import').classList.toggle('solid', mode === 'import');
  const showSaved = mode === 'login' || mode === 'browser';
  document.getElementById('saved-login-label').classList.toggle('hidden', !showSaved);
  document.getElementById('secret-label').classList.toggle('hidden', mode !== 'login');
  document.getElementById('key-password-label').classList.toggle('hidden', mode !== 'create' && mode !== 'login');
  document.getElementById('save-password-label').classList.toggle('hidden', mode !== 'create' && mode !== 'login');
  document.getElementById('key-password-confirm-label').classList.toggle('hidden', mode !== 'create');
  document.getElementById('import-file-label').classList.toggle('hidden', mode !== 'import');
  document.getElementById('import-password-label').classList.toggle('hidden', mode !== 'import');
  document.getElementById('claim-token-label').classList.toggle('hidden', mode !== 'create' && mode !== 'import');
  document.getElementById('claim-token').value = '';
  const naming = mode !== 'import';
  const choosing = mode === 'create';
  document.getElementById('name-label').classList.toggle('hidden', !naming);
  document.getElementById('surname-choice-label').classList.toggle('hidden', !choosing);
  document.getElementById('surname-choice').required = choosing;
  document.getElementById('surname-label').classList.toggle('hidden', !naming || choosing);
  document.getElementById('first-name').required = naming;
  document.getElementById('surname-text').required = naming && !choosing;
  if (choosing) {
    loadAvailableSurnames().catch((err) => {
      gateError.textContent = err.message || String(err);
    });
  }
  const submit = document.getElementById('wallet-submit');
  if (mode === 'create') submit.textContent = 'Create wallets';
  else if (mode === 'login') submit.textContent = 'Log in';
  else if (mode === 'import') submit.textContent = 'Import wallets';
  else submit.textContent = 'Sign in';
  const note = document.getElementById('browser-note');
  if (mode === 'browser' && !browserProvider()) note.classList.remove('hidden');
  else note.classList.add('hidden');
  if (showSaved) {
    loadSavedLogins().then(() => {
      if (mode === 'login') applySavedLogin();
    }).catch((err) => {
      gateError.textContent = err.message || String(err);
    });
  }
}

function takeClaimToken() {
  const field = document.getElementById('claim-token');
  const token = field.value.trim();
  field.value = '';
  return token ? { claim_token: token } : {};
}

async function importWallets() {
  const file = document.getElementById('wallet-file').files[0];
  if (!file) throw new Error('Choose the encrypted wallet file.');
  if (file.size > 20000) throw new Error('That file is not an encrypted wallet export.');
  const password = document.getElementById('import-password').value;
  const documentText = await file.text();
  await postWallet('/account/wallet/import', { password, document: documentText, ...takeClaimToken() });
  document.getElementById('import-password').value = '';
  applyAccount({ logged_in: true, key_on_client: true });
}

async function exportWallets() {
  const password = document.getElementById('export-password').value;
  const exported = await postWallet('/account/wallet/export', { password });
  document.getElementById('export-password').value = '';
  const blob = new Blob([exported.document], { type: 'application/json' });
  const link = document.createElement('a');
  link.href = URL.createObjectURL(blob);
  link.download = exported.filename || 'cyberspace-wallets.json';
  link.click();
  URL.revokeObjectURL(link.href);
}

function signatureBytes(signed) {
  const raw = signed && signed.signature ? signed.signature : signed;
  if (raw instanceof Uint8Array) return raw;
  if (Array.isArray(raw)) return Uint8Array.from(raw);
  return null;
}

function bytesToBase64(bytes) {
  let binary = '';
  for (let index = 0; index < bytes.length; index += 1) binary += String.fromCharCode(bytes[index]);
  return btoa(binary);
}

async function signBrowser(provider, message) {
  const signed = await provider.signMessage(new TextEncoder().encode(message), 'utf8');
  const bytes = signatureBytes(signed);
  if (!bytes) throw new Error('The wallet did not return a signature.');
  return bytesToBase64(bytes);
}

// A browser wallet finishes its own login. This does not call connect.
async function browserLogin(names) {
  const provider = browserProvider();
  if (!provider) {
    document.getElementById('browser-note').classList.remove('hidden');
    throw new Error('No browser wallet is installed. Install Phantom or Solflare, or create a wallet here.');
  }
  const connected = await provider.connect();
  const key = (connected && connected.publicKey) || provider.publicKey;
  const address = key.toBase58();
  const started = await postWallet('/account/wallet/browser/start', { ...names, public_key: address });
  const signature = await signBrowser(provider, started.message || started.challenge);
  let finished = await postWallet('/account/wallet/browser/finish', {
    ...names,
    public_key: address,
    signature,
    bind_id: started.bind_id || '',
    login_id: started.login_id || '',
  });
  if (finished.phase === 'sign') {
    const second = await signBrowser(provider, finished.challenge);
    finished = await postWallet('/account/wallet/browser/finish', {
      ...names,
      public_key: address,
      signature: second,
      bind_id: '',
      login_id: finished.login_id || '',
    });
  }
  if (!finished.status || !finished.status.connected) {
    throw new Error('The sign-in finished without a session. Start again.');
  }
  applyAccount({ logged_in: true, key_on_client: false });
  await enterDesk(finished.status);
}

async function loadAvailableSurnames() {
  const select = document.getElementById('surname-choice');
  if (!select || select.dataset.loaded === 'yes') return;
  const response = await fetch('/registry/surnames/available', {
    credentials: 'same-origin',
    headers: { Accept: 'application/json' },
  });
  let data = {};
  try {
    data = await response.json();
  } catch {
    data = {};
  }
  if (!response.ok) {
    const detail = data.detail;
    const message = detail && typeof detail === 'object' ? (detail.hint || detail.code) : detail;
    throw new Error(message || 'The last names could not be loaded.');
  }
  const items = Array.isArray(data.items) ? data.items : [];
  const placeholder = document.createElement('option');
  placeholder.value = '';
  placeholder.textContent = 'Choose a last name';
  select.replaceChildren(placeholder);
  for (const item of items) {
    const display = item && String(item.surname_display || '').trim();
    if (!/^[A-Za-z]+$/.test(display)) continue;
    const option = document.createElement('option');
    option.value = display;
    option.textContent = display;
    select.append(option);
  }
  select.dataset.loaded = 'yes';
}

function startGateRain() {
  const canvas = document.getElementById('gate-rain');
  if (!canvas) return;
  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  const context = canvas.getContext('2d');
  if (!context) return;
  const glyphs = '0123456789ABCDEF<>[]{}#$%&*+-=';
  const fontSize = 16;
  let drops = [];
  function resize() {
    const width = canvas.clientWidth;
    const height = canvas.clientHeight;
    if (!width || !height) return;
    const ratio = window.devicePixelRatio || 1;
    canvas.width = Math.floor(width * ratio);
    canvas.height = Math.floor(height * ratio);
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    const count = Math.max(1, Math.ceil(width / fontSize));
    drops = Array.from({ length: count }, () => Math.random() * (height / fontSize));
  }
  resize();
  window.addEventListener('resize', resize);
  function frame() {
    const width = canvas.clientWidth;
    const height = canvas.clientHeight;
    context.fillStyle = 'rgba(3, 6, 15, 0.22)';
    context.fillRect(0, 0, width, height);
    context.font = fontSize + 'px ui-monospace, monospace';
    for (let index = 0; index < drops.length; index += 1) {
      const glyph = glyphs[Math.floor(Math.random() * glyphs.length)];
      context.fillStyle = Math.random() > 0.92 ? '#f4fff8' : 'rgba(120, 255, 176, 0.85)';
      context.fillText(glyph, index * fontSize, drops[index] * fontSize);
      if (drops[index] * fontSize > height && Math.random() > 0.975) drops[index] = 0;
      else drops[index] += 1;
    }
    window.requestAnimationFrame(frame);
  }
  window.requestAnimationFrame(frame);
}

async function submitWallet() {
  gateError.textContent = '';
  if (walletMode === 'import') {
    await importWallets();
    return;
  }
  const surname = walletMode === 'create'
    ? document.getElementById('surname-choice').value.trim()
    : document.getElementById('surname-text').value.trim();
  if (walletMode === 'create') {
    if (!/^[A-Za-z]+$/.test(surname)) throw new Error('Choose a last name.');
  } else if (!/^[A-Za-z]+$/.test(surname)) {
    throw new Error('Type your last name.');
  }
  const names = {
    first_name: document.getElementById('first-name').value.trim(),
    surname,
  };
  if (walletMode === 'browser') {
    await browserLogin(names);
    return;
  }
  if (walletMode === 'login') {
    const secret = document.getElementById('wallet-secret').value.trim();
    const savedName = document.getElementById('saved-login').value.trim();
    const body = { ...names };
    const keyPassword = document.getElementById('key-password').value;
    if (keyPassword) {
      if (keyPassword.trim().length < 8) throw new Error('Use a password of at least 8 characters.');
      body.key_password = keyPassword;
    }
    const opened = secret || !savedName
      ? await postWallet('/account/wallet/login', { ...body, secret })
      : await postWallet('/account/wallet/saved/login', body);
    rememberKeyPassword(opened.canonical_name || `${names.first_name} ${names.surname}`.trim(), keyPassword, document.getElementById('save-password').checked);
    document.getElementById('wallet-secret').value = '';
    document.getElementById('key-password').value = '';
    document.getElementById('land-password').value = keyPassword || '';
    applyAccount({ logged_in: true, key_on_client: true });
    await openRoom();
    return;
  }
  const keyPassword = document.getElementById('key-password').value;
  const confirmPassword = document.getElementById('key-password-confirm').value;
  if (keyPassword.trim().length < 8) throw new Error('Use a password of at least 8 characters.');
  if (keyPassword !== confirmPassword) throw new Error('The key passwords do not match.');
  const created = await postWallet('/account/wallet/create', { ...names, key_password: keyPassword, ...takeClaimToken() });
  rememberKeyPassword(created.canonical_name || `${names.first_name} ${names.surname}`.trim(), keyPassword, document.getElementById('save-password').checked);
  document.getElementById('saved-login').dataset.loaded = '';
  document.getElementById('land-password').value = keyPassword;
  document.getElementById('export-password').value = keyPassword;
  document.getElementById('key-password').value = '';
  document.getElementById('key-password-confirm').value = '';
  showSecrets(created);
  applyAccount({ logged_in: true, key_on_client: true });
}

async function protectWallets() {
  const password = document.getElementById('land-password').value;
  const protectedWallets = await postWallet('/account/wallet/protect', { password });
  showSecrets(protectedWallets);
}

document.getElementById('open-room').addEventListener('click', () => {
  openRoom().catch((err) => showGate(err.message || String(err)));
});
startGateRain();
setWalletMode('create');
document.getElementById('saved-login').addEventListener('change', () => {
  applySavedLogin();
});
document.getElementById('mode-create').addEventListener('click', () => setWalletMode('create'));
document.getElementById('mode-login').addEventListener('click', () => setWalletMode('login'));
document.getElementById('mode-browser').addEventListener('click', () => setWalletMode('browser'));
document.getElementById('mode-import').addEventListener('click', () => setWalletMode('import'));
document.getElementById('export-wallets').addEventListener('click', () => {
  exportWallets().catch((err) => showGate(err.message || String(err)));
});
document.getElementById('protect-wallets').addEventListener('click', () => {
  protectWallets().catch((err) => showGate(err.message || String(err)));
});
document.getElementById('wallet-form').addEventListener('submit', (event) => {
  event.preventDefault();
  submitWallet().catch((err) => showGate(err.message || String(err)));
});
document.getElementById('reset-windows').addEventListener('click', () => {
  layout.reset();
});
document.getElementById('leave').addEventListener('click', () => {
  leave().catch((err) => showGate(err.message || String(err)));
});

accountSession().catch(() => ({ logged_in: false })).then((account) => {
  applyAccount(account);
  return command('status');
}).then((status) => {
  if (!status || !status.connected) return;
  return enterDesk(status);
}).catch(() => {
  showGate('');
});

window.setInterval(() => {
  if (desk.classList.contains('hidden')) return;
  if (state.roomId) refreshPlace().catch(() => {});
  refreshInbox().catch(() => {});
  if (!panelFocused('mail')) mail.load(ctx).catch(() => {});
  if (!panelFocused('inventory')) inventory.load(ctx).catch(() => {});
  if (!panelFocused('artifacts')) artifacts.load(ctx).catch(() => {});
}, 4000);
