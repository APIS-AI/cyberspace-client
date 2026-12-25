'use strict';

// Page hooks stay closed. A plugin cannot register code that runs in this session.
const Sprawl = {
  registerRenderer() {},
  registerViewer() {},
  registerCommand() {},
  registerFeature() {},
};

// State --------------------------------------------------------------------
const state = {
  nodeUrl: '',
  registryEndpoint: '',
  manifest: null,
  session: null,
  participantId: '',
  displayName: '',
  rooms: [],
  selectedRoomId: null,
  sceneCard: null,
  streamCursors: {},
  joinedRooms: new Set(),
  currentRoomMessages: [],
  currentRoomDirectMessages: [],
  currentRoomParticipants: [],
  currentRoomPolicies: [],
  currentRoomPluginAssignments: [],
  currentRoomObjectChannels: [],
  currentRoomObjects: [],
  currentRoomPositions: [],
  currentParticipantLocation: null,
  currentObjectInspect: null,
  inboxCount: 0,
  outboxCount: 0,
  roomUnread: new Map(),
  roomPendingCounts: new Map(),
  subscriptions: new Set(['room_presence']),
  selectedDirectParticipantId: null,
  pollTimer: null,
  requiredPluginMode: 'connect_read_only',
  contextgateFocusTtls: {},
  pendingTotal: 0,
  pendingRoomCount: 0,
  featureSubscriptions: new Map(),
  pluginFailure: null,
  presenceValidation: null,
  currentNodePresence: null,
  nodeTrust: null,
  trustLoading: false,
  trustList: [],
  groupsList: [],
  pluginsList: [],
  friendsList: [],
  friendActionBusy: false,
  requestsList: [],
  requestsError: '',
  requestActionBusy: false,
  registryQuery: '',
  registryDirectory: { identities: [], nodes: [], relays: [], networkGroups: [], badges: [] },
  registryDirectorySummary: null,
  registryBadgeCatalog: [],
  registryBusy: false,
  registryError: '',
  registryBadgeActionBusy: false,
  pluginActionBusy: false,
  governanceActionBusy: false,
  moderationActionBusy: false,
  roomPluginAssignmentBusy: false,
  nodeGovernance: null,
  nodeRegistryRecord: null,
  objectActionBusy: false,
  movementActionBusy: false,
  profileActionBusy: false,
  profilePortraitBusy: false,
  profileDisplayGroupBusy: false,
  nodeProfileBusy: false,
  nodePortraitBusy: false,
  nodeDisplayNameDraft: null,
  selectedObjectId: null,
  dragObject: null,
  pendingRecoveryPhrase: '',
  keepaliveConnected: false,
  lastPongAt: '',
  lastPingLatencyMs: null,
  groupMemberSearchQuery: '',
  groupMemberSearchResults: [],
  groupMemberSearchBusy: false,
  groupMemberSearchError: '',
  groupInvitations: [],
  groupMembersByGroupId: {},
  groupRolesByGroupId: {},
  registryGroupsList: [],
  registryGroupInvitations: [],
  registryGroupMembersByGroupId: {},
  registryGroupRolesByGroupId: {},
  registryGroupSearchQueryByGroupId: {},
  registryGroupSearchResultsByGroupId: {},
  registryGroupSearchErrorByGroupId: {},
  registryGroupSearchBusyGroupId: '',
  selectedRegistryGroupMemberIdentityIdByGroupId: {},
  selectedRegistryGroupRoleIdByGroupId: {},
  selectedGovernanceMemberIdentityId: '',
  selectedGovernanceRoleId: '',
  governanceRoleDraftPermissions: {},
  profileDisplayNetworkGroupDraft: null,
  registryGroupSurnameOverlayDraftByGroupId: {},
  registryGroupSurnameBusyGroupId: '',
  pluginCommandResultsByPluginId: {},
  deferredPanelRenders: {},
  deferredLiveRender: false,
  activeConfigPath: '',
  account: null,
  localIdentities: [],
};

const GOVERNANCE_PERMISSION_OPTIONS = [
  'group.admin',
  'group.profile.edit',
  'group.member.add',
  'group.member.remove',
  'group.role.create',
  'group.role.assign',
  'room.create',
  'room.edit',
  'room.delete',
  'room.mute',
  'room.kick',
  'room.join_request_inspect',
  'portal.create',
  'portal.edit',
  'portal.delete',
];

const REGISTER_NEW_IDENTITY_VALUE = '__register_new__';

const LOCAL_BADGE_DEFINITIONS = {
  local_node_owner: {
    badge_id: 'local_node_owner',
    badge_key: 'local_node_owner',
    display_name: 'Node Owner',
    glyph: '🏠',
    description: 'Owns the current node.',
    scope: 'local',
  },
  local_governing_group_member: {
    badge_id: 'local_governing_group_member',
    badge_key: 'local_governing_group_member',
    display_name: 'Governing Group Member',
    glyph: '🛡️',
    description: 'Member of the current node governing group.',
    scope: 'local',
  },
};

function selectedRoom() {
  return state.rooms.find((room) => room.room_id === state.selectedRoomId) || null;
}

function hasCapability(capabilityId) {
  const manifest = state.manifest || {};
  const items = []
    .concat(Array.isArray(manifest.capabilities) ? manifest.capabilities : [])
    .concat(Array.isArray(manifest.actions) ? manifest.actions : []);
  return items.some((item) => String(item?.capability_id || item?.action_id || '').trim() === capabilityId);
}

function roomDisplayTitle(room) {
  if (!room) return '';
  const metadata = room.metadata || {};
  const title = String(room.title || '').trim();
  if (String(metadata.system_room_kind || '').trim().toLowerCase() === 'public') return 'Public';
  if (title === 'Main' || title === 'Public') return 'Public';
  return title || 'Untitled Channel';
}

function channelPurposeLabel(room) {
  const purpose = String(room?.purpose || '').trim().toLowerCase();
  if (purpose === 'group_chat') return 'group channel';
  if (purpose === 'chat') return 'chat channel';
  if (purpose === 'custom') return 'custom channel';
  return purpose || 'channel';
}

function explainClientError(err, fallback = 'Request failed') {
  const message = String(err?.message || err || '').trim();
  if (!message) return fallback;
  if (message === 'room_has_active_participants') return 'Channel still has active participants.';
  if (message === 'room_is_public_default') return 'The Public channel cannot be deleted.';
  if (message === 'room_is_group_default') return 'Default group channels cannot be deleted.';
  if (message === 'node_action_not_supported:room.delete') return 'Channel deletion is not available in the current node manifest.';
  return message;
}

function currentIdentityId() {
  return String(state.session?.identity_id || '').trim();
}

function activeLocalGroupDefaultRoomIds() {
  const identityId = currentIdentityId();
  const visible = new Set();
  if (!identityId) return visible;
  for (const group of (state.groupsList || [])) {
    const groupId = String(group?.group_id || '').trim();
    const defaultRoomId = String(group?.default_room_id || '').trim();
    if (!groupId || !defaultRoomId) continue;
    const members = state.groupMembersByGroupId?.[groupId] || [];
    const isActive = members.some((member) => {
      return String(member?.identity_id || '').trim() === identityId
        && String(member?.membership_state || '').trim().toLowerCase() === 'active';
    });
    if (isActive) {
      visible.add(defaultRoomId);
    }
  }
  return visible;
}

function roomIsVisible(room) {
  if (!room) return false;
  const purpose = String(room.purpose || '').trim().toLowerCase();
  if (purpose !== 'group_chat') return true;
  return activeLocalGroupDefaultRoomIds().has(String(room.room_id || '').trim());
}

function visibleRooms(items) {
  return (Array.isArray(items) ? items : []).filter((room) => roomIsVisible(room));
}

function canDeleteRoom(room) {
  if (!room || room.status === 'deleted') return false;
  if (!hasCapability('room.delete')) return false;
  const metadata = room.metadata || {};
  if (String(metadata.system_room_kind || '').trim().toLowerCase() === 'public') return false;
  const title = String(room.title || '').trim();
  if (title === 'Main' || title === 'Public') return false;
  if (String(room.purpose || '').trim().toLowerCase() === 'group_chat') return false;
  return !(state.groupsList || []).some((group) => group.default_room_id === room.room_id);
}

function selectedDirectParticipant() {
  if (!state.selectedDirectParticipantId || !state.selectedRoomId) return null;
  const items = state.currentRoomParticipants || [];
  return items.find((item) => item.participant_id === state.selectedDirectParticipantId) || null;
}

function isRoomMessagesEnabled() {
  return state.subscriptions.has('room_messages');
}

function isReadOnly() {
  if (!state.manifest) return false;
  return (state.manifest.plugins || []).some((plugin) => {
    return plugin.required && !plugin.download_url;
  });
}

function formatTime(iso) {
  if (!iso) return '';
  try {
    return new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  } catch (_) {
    return '';
  }
}

function formatDateTime(iso) {
  if (!iso) return '';
  try {
    return new Date(iso).toLocaleString();
  } catch (_) {
    return '';
  }
}

function formatValueSummary(value) {
  if (value === null || value === undefined) return 'none';
  if (typeof value === 'string') return value;
  if (typeof value === 'number' || typeof value === 'boolean') return String(value);
  if (Array.isArray(value)) return value.length ? value.join(', ') : 'empty';
  if (typeof value === 'object') {
    const entries = Object.entries(value);
    if (!entries.length) return 'empty';
    return entries
      .slice(0, 3)
      .map(([key, item]) => `${key}: ${formatValueSummary(item)}`)
      .join(' • ');
  }
  return String(value);
}

function identityDisplayName(item, fallback = '') {
  if (!item || typeof item !== 'object') return fallback;
  return item.authoritative_display_name
    || item.public_display_name
    || item.canonical_name_display
    || item.display_name
    || item.role_label
    || item.group_key
    || item.node_id
    || fallback
    || item.identity_id;
}

function groupMemberDisplayName(member) {
  if (!member || typeof member !== 'object') return '';
  if (String(member.identity_id || '') === String(state.session?.identity_id || '')) {
    return identityDisplayName(state.session, state.displayName || member.display_name || member.identity_id);
  }
  return identityDisplayName(member, member.display_name || member.identity_id);
}

function findRoleDisplayName(roleId) {
  const normalizedRoleId = String(roleId || '').trim();
  if (!normalizedRoleId) return '';
  const governanceRoles = Array.isArray(state.nodeGovernance?.governing_group?.roles)
    ? state.nodeGovernance.governing_group.roles
    : [];
  const localRoles = (state.groupsList || []).flatMap((group) => Array.isArray(group.roles) ? group.roles : []);
  const registryRoles = Object.values(state.registryGroupRolesByGroupId || {}).flatMap((items) => Array.isArray(items) ? items : []);
  const allRoles = [...governanceRoles, ...localRoles, ...registryRoles];
  const role = allRoles.find((item) => String(item.role_id || '') === normalizedRoleId);
  return role ? String(role.display_name || role.role_key || normalizedRoleId) : '';
}

function findGroupDisplayName(groupId) {
  const normalizedGroupId = String(groupId || '').trim();
  if (!normalizedGroupId) return '';
  const local = (state.groupsList || []).find((item) => String(item.group_id || '') === normalizedGroupId);
  if (local) return String(local.display_name || local.group_key || normalizedGroupId);
  const network = (state.registryGroupsList || []).find((item) => String(item.group_id || '') === normalizedGroupId);
  if (network) return String(network.display_name || network.group_key || normalizedGroupId);
  return '';
}

function formatRoomPolicyRule(rule) {
  const action = String(rule?.action_key || '').toUpperCase();
  const targetKind = String(rule?.target_kind || '').toUpperCase();
  const targetRef = String(rule?.target_ref || '');
  let targetLabel = targetRef;
  if (targetKind === 'ROLE') {
    targetLabel = findRoleDisplayName(targetRef) || targetRef;
  } else if (targetKind === 'GROUP') {
    targetLabel = findGroupDisplayName(targetRef) || targetRef;
  }
  return [
    action,
    targetKind,
    targetLabel,
    String(rule?.access_mode || '').toUpperCase(),
    rule?.reason || null,
  ].filter(Boolean).join(' • ');
}

function canManageObjectInRoom(object) {
  if (!object || typeof object !== 'object') return false;
  const isOwner = object.owner_identity_id === state.session?.identity_id;
  return isOwner || hasCapability('room.edit');
}

function normalizePermissionList(permissions) {
  return Array.from(
    new Set(
      (Array.isArray(permissions) ? permissions : [])
        .map((item) => String(item || '').trim())
        .filter(Boolean),
    ),
  ).sort();
}

function syncRolePermissionDraft(groupKey, selectedRoleId, roles) {
  const roleId = String(selectedRoleId || '').trim();
  if (!groupKey) return [];
  if (!roleId) {
    state.governanceRoleDraftPermissions[groupKey] = [];
    return [];
  }
  const selectedRole = (Array.isArray(roles) ? roles : []).find(
    (role) => String(role?.role_id || '').trim() === roleId,
  );
  const permissions = normalizePermissionList(selectedRole?.permissions || []);
  state.governanceRoleDraftPermissions[groupKey] = permissions;
  return permissions;
}

function activeEditableElement() {
  const active = document.activeElement;
  if (!active || !(active instanceof HTMLElement)) return null;
  if (!elementBlocksLiveRender(active)) return null;
  if (active instanceof HTMLInputElement || active instanceof HTMLTextAreaElement || active instanceof HTMLSelectElement) {
    return active;
  }
  return active.isContentEditable ? active : null;
}

function elementBlocksLiveRender(element) {
  if (!(element instanceof HTMLElement) || !element.isConnected) return false;
  if (element.id === 'message-input') return false;
  const hiddenAncestor = element.closest('[hidden], .hidden, [aria-hidden="true"]');
  if (hiddenAncestor) return false;
  try {
    const style = window.getComputedStyle(element);
    if (style.display === 'none' || style.visibility === 'hidden') return false;
  } catch (_) {
    return true;
  }
  return true;
}

let _livePointerDown = false;
let _liveFlushTimer = null;
let _renderedMessageScope = '';
const _renderedMessageNodes = new Map();

function _scheduleLiveFlush(delayMs = 280) {
  if (_liveFlushTimer !== null) window.clearTimeout(_liveFlushTimer);
  _liveFlushTimer = window.setTimeout(() => {
    _liveFlushTimer = null;
    if (!liveUiInteractionActive()) {
      flushDeferredLiveRender();
      flushDeferredPanelRenders();
    }
  }, delayMs);
}

if (typeof document !== 'undefined' && typeof window !== 'undefined') {
  const _onLivePointerDown = (event) => {
    if (event.button === undefined || event.button === 0) {
      _livePointerDown = true;
      if (_liveFlushTimer !== null) {
        window.clearTimeout(_liveFlushTimer);
        _liveFlushTimer = null;
      }
    }
  };
  const _onLivePointerUp = () => {
    if (!_livePointerDown) return;
    _livePointerDown = false;
    _scheduleLiveFlush(320);
  };
  document.addEventListener('pointerdown', _onLivePointerDown, true);
  document.addEventListener('mousedown', _onLivePointerDown, true);
  window.addEventListener('pointerup', _onLivePointerUp, true);
  window.addEventListener('mouseup', _onLivePointerUp, true);
  window.addEventListener('pointercancel', _onLivePointerUp, true);
  window.addEventListener('blur', _onLivePointerUp);
  document.addEventListener('selectionchange', () => {
    if (!_livePointerDown && !documentSelectionActive()) _scheduleLiveFlush(180);
  });
}

function documentSelectionActive() {
  const selection = window.getSelection ? window.getSelection() : null;
  return Boolean(selection && selection.rangeCount > 0 && !selection.isCollapsed);
}

function liveUiInteractionActive() {
  return _livePointerDown || Boolean(activeEditableElement()) || documentSelectionActive();
}

const INTERACTIVE_PANEL_ROOTS = {
  plugins: ['plugin-governance', 'plugin-list'],
  groups: ['group-list'],
  moderation: ['moderation-list'],
  profile: ['profile-card'],
  registry: ['registry-directory', 'registry-search-input', 'registry-search-btn'],
  requests: ['request-list'],
  friends: ['friend-list'],
};

function panelInteractionActive(panelKey) {
  const active = document.activeElement;
  if (!active) return false;
  const roots = INTERACTIVE_PANEL_ROOTS[panelKey] || [];
  return roots.some((rootId) => {
    const root = document.getElementById(rootId);
    return Boolean(root && (root === active || root.contains(active)));
  });
}

function deferPanelRender(panelKey, renderFn) {
  if (liveUiInteractionActive() || panelInteractionActive(panelKey)) {
    state.deferredPanelRenders[panelKey] = true;
    return;
  }
  delete state.deferredPanelRenders[panelKey];
  renderFn();
}

function flushDeferredPanelRenders() {
  const deferred = { ...state.deferredPanelRenders };
  if (deferred.plugins && !panelInteractionActive('plugins')) {
    delete state.deferredPanelRenders.plugins;
    renderPlugins();
  }
  if (deferred.groups && !panelInteractionActive('groups')) {
    delete state.deferredPanelRenders.groups;
    renderGroups();
  }
  if (deferred.moderation && !panelInteractionActive('moderation')) {
    delete state.deferredPanelRenders.moderation;
    renderModeration();
  }
  if (deferred.profile && !panelInteractionActive('profile')) {
    delete state.deferredPanelRenders.profile;
    renderProfile();
  }
  if (deferred.registry && !panelInteractionActive('registry')) {
    delete state.deferredPanelRenders.registry;
    renderRegistryDirectory();
  }
  if (deferred.requests && !panelInteractionActive('requests')) {
    delete state.deferredPanelRenders.requests;
    renderRequests();
  }
  if (deferred.friends && !panelInteractionActive('friends')) {
    delete state.deferredPanelRenders.friends;
    renderFriends();
  }
}

function markDeferredLiveRender() {
  state.deferredLiveRender = true;
}

function renderLiveStateNow() {
  state.deferredLiveRender = false;
  renderRooms();
  updateStatus();
  renderParticipants(state.currentRoomParticipants || []);
  renderMessages();
  renderRoomScene();
  renderMovementControls();
  renderObjectChannels();
  renderModeration();
  renderComposer();
  flushDeferredPanelRenders();
}

function flushDeferredLiveRender() {
  if (!state.deferredLiveRender || liveUiInteractionActive()) return;
  renderLiveStateNow();
}

function showConnectedApp() {
  document.getElementById('login-screen')?.classList.add('hidden');
  document.getElementById('app')?.classList.remove('hidden');
  renderHeader();
}

function showLoginScreen() {
  document.getElementById('login-screen')?.classList.remove('hidden');
  document.getElementById('app')?.classList.add('hidden');
}

function showAccountGate() {
  document.getElementById('account-panel')?.classList.remove('hidden');
  document.getElementById('node-panel')?.classList.add('hidden');
  document.getElementById('login-screen')?.classList.remove('hidden');
  document.getElementById('app')?.classList.add('hidden');
}

function showNodeGate(name) {
  const hello = document.getElementById('account-hello');
  if (hello) hello.textContent = `${name} is logged in. Enter a node address and connect.`;
  document.getElementById('account-panel')?.classList.add('hidden');
  document.getElementById('node-panel')?.classList.remove('hidden');
  document.getElementById('login-screen')?.classList.remove('hidden');
  document.getElementById('app')?.classList.add('hidden');
}

function showAccountMode(registering) {
  document.getElementById('account-login-fields')?.classList.toggle('hidden', registering);
  document.getElementById('account-register-fields')?.classList.toggle('hidden', !registering);
  document.getElementById('show-login-btn')?.classList.toggle('ghost-btn', registering);
  document.getElementById('show-register-btn')?.classList.toggle('ghost-btn', !registering);
}

function hideRegistrationRecoveryPanel() {
  document.getElementById('registration-recovery-panel')?.classList.add('hidden');
  const phrase = document.getElementById('registration-recovery-phrase');
  const meta = document.getElementById('registration-recovery-meta');
  const status = document.getElementById('registration-recovery-status');
  if (phrase) phrase.value = '';
  if (meta) meta.textContent = '';
  if (status) status.textContent = '';
  state.pendingRecoveryPhrase = '';
}

function syncLoginFormFromState() {
  const nodeUrlInput = document.getElementById('login-node-url');
  if (nodeUrlInput) nodeUrlInput.value = state.nodeUrl || nodeUrlInput.value || '';
}

function showRegistrationRecoveryPanel(recoveryPhrase, recoveryWordCount) {
  const phrase = document.getElementById('registration-recovery-phrase');
  const meta = document.getElementById('registration-recovery-meta');
  const status = document.getElementById('registration-recovery-status');
  if (phrase) phrase.value = recoveryPhrase || '';
  if (meta) meta.textContent = `${recoveryWordCount || 0} words • copyable recovery phrase`;
  if (status) status.textContent = '';
  state.pendingRecoveryPhrase = recoveryPhrase || '';
  document.getElementById('registration-recovery-panel')?.classList.remove('hidden');
}

function authProof() {
  return `${state.session.login_id}:${state.session.session_token}:${crypto.randomUUID()}`;
}

function isExpiredLoginError(err) {
  const message = String(err?.message || err || '');
  return message === 'expired_login' || message === 'session_token_mismatch' || message === 'login_not_found';
}

function isAuthenticationRequiredError(err) {
  return String(err?.message || err || '') === 'authentication_required';
}

function isReconnectableSessionError(err) {
  const message = String(err?.message || err || '').trim();
  return message === 'participant_not_connected'
    || message === 'node_presence_not_confirmed'
    || message === 'presence_validation_failed'
    || message === 'authentication_required';
}

function isDisconnectedClientError(err) {
  const message = String(err?.message || err || '').trim();
  return isReconnectableSessionError(err)
    || message === 'no_active_client_session'
    || message === 'identity_not_connected';
}

function isPendingCountFallbackError(err) {
  const message = String(err?.message || err || '').trim();
  return isReconnectableSessionError(err)
    || message.startsWith('room_visibility_not_confirmed');
}

function isRoomCacheFallbackError(err) {
  const message = String(err?.message || err || '').trim();
  return message === 'node_presence_not_confirmed'
    || message === 'authentication_required'
    || message === 'presence_validation_failed'
    || message.startsWith('room_visibility_not_confirmed');
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function handleExpiredLogin(err) {
  stopPolling();
  resetConnectedState();
  const loginError = document.getElementById('login-error');
  if (loginError) loginError.textContent = 'Your node login expired. Connect again.';
  hideRegistrationRecoveryPanel();
  showLoginScreen();
  updateStatus();
  renderComposer();
  throw err;
}

function resetConnectedState() {
  state.manifest = null;
  state.session = null;
  state.participantId = '';
  state.displayName = '';
  state.rooms = [];
  state.selectedRoomId = null;
  state.joinedRooms = new Set();
  state.currentRoomMessages = [];
  state.currentRoomDirectMessages = [];
  state.currentRoomParticipants = [];
  state.currentRoomPolicies = [];
  state.currentRoomPluginAssignments = [];
  state.currentRoomObjectChannels = [];
  state.currentRoomObjects = [];
  state.currentRoomPositions = [];
  state.currentParticipantLocation = null;
  state.currentObjectInspect = null;
  state.inboxCount = 0;
  state.outboxCount = 0;
  state.roomUnread = new Map();
  state.roomPendingCounts = new Map();
  state.pendingTotal = 0;
  state.pendingRoomCount = 0;
  state.selectedDirectParticipantId = null;
  state.selectedObjectId = null;
  state.pluginFailure = null;
  state.presenceValidation = null;
  state.currentNodePresence = null;
  state.nodeTrust = null;
  state.nodeRegistryRecord = null;
  state.friendsList = [];
  state.requestsList = [];
  state.requestsError = '';
}

async function api(method, path, body) {
  // The human page is on this machine. The runtime set an HttpOnly session cookie.
  const opts = { method, credentials: 'same-origin', headers: { Accept: 'application/json' } };
  if (body !== undefined) {
    if (body instanceof FormData) {
      opts.body = body;
    } else {
      opts.body = JSON.stringify(body);
      opts.headers['Content-Type'] = 'application/json';
    }
  }
  const res = await fetch(path, opts);
  const data = await res.json();
  if (!res.ok) {
    if (res.status === 401) {
      showLoginScreen();
    }
    const detail = data.detail;
    const err = new Error((detail && typeof detail === 'object' ? detail.hint || detail.code : detail) || res.statusText);
    if (detail && typeof detail === 'object') err.detail = detail;
    if (isExpiredLoginError(err)) {
      handleExpiredLogin(err);
    }
    throw err;
  }
  return data;
}

async function runAgentCommand(command, payload = {}) {
  const result = await api('POST', '/agent/command', { command, payload });
  return result.result || {};
}

function readLoginForm() {
  return {
    nodeUrl: document.getElementById('login-node-url')?.value.trim() || '',
    displayName: String(state.account?.canonical_name || '').trim(),
    identityKind: 'human',
  };
}

function resolveRegistryMediaUrl(rawUrl) {
  const value = String(rawUrl || '').trim();
  if (!value) return '';
  if (/^https?:\/\//i.test(value)) return value;
  if (value.startsWith('/')) {
    const base = String(state.registryEndpoint || '').trim().replace(/\/$/, '');
    return base ? `${base}${value}` : value;
  }
  return value;
}

function readRegistrationForm() {
  return {
    firstName: document.getElementById('register-first-name')?.value.trim() || '',
    surname: document.getElementById('register-surname')?.value.trim()
      || document.getElementById('register-surname-select')?.value.trim()
      || '',
    password: document.getElementById('account-register-password')?.value || '',
  };
}

async function refreshStatus({ deferRender = false } = {}) {
  const previousDisplay = identityDisplayName(state.session || {}, '');
  const status = await runAgentCommand('status');
  syncStateFromStatus(status);
  state.currentNodePresence = status.node_presence || null;
  if (deferRender) {
    markDeferredLiveRender();
  } else {
    updateStatus();
  }
  if (identityDisplayName(state.session || {}, '') !== previousDisplay) {
    if (deferRender || liveUiInteractionActive()) {
      state.deferredPanelRenders.profile = true;
      state.deferredPanelRenders.groups = true;
      state.deferredPanelRenders.friends = true;
      markDeferredLiveRender();
    } else {
      renderProfile();
      renderParticipants(state.currentRoomParticipants || []);
      renderGroups();
      renderFriends();
    }
  }
  await refreshPendingCounts(state.selectedRoomId, { suppressStats: deferRender });
  await refreshPlugins();
  return status;
}

async function pingLightClient() {
  const startedAt = performance.now();
  const pong = await runAgentCommand('ping');
  state.keepaliveConnected = !!pong.ok;
  state.lastPongAt = String(pong.server_time || '');
  state.lastPingLatencyMs = Math.max(0, Math.round(performance.now() - startedAt));
  return pong;
}

function syncStateFromStatus(status) {
  const priorSessionId = state.session?.local_session_id || '';
  const nextSessionId = status?.session?.local_session_id || '';
  if (priorSessionId && nextSessionId && priorSessionId !== nextSessionId) {
    state.joinedRooms = new Set();
  }
  state.nodeUrl = status.node_endpoint || state.nodeUrl;
  state.registryEndpoint = status.registry_endpoint || state.registryEndpoint;
  state.session = status.session || null;
  state.activeConfigPath = status.config_path || state.activeConfigPath;
  state.manifest = status.manifest || { node: {}, features: [], plugins: [] };
  state.participantId = state.session?.participant_id || '';
  state.displayName = state.session?.display_name || state.displayName;
  state.requiredPluginMode = status.required_plugin_policy || state.requiredPluginMode;
  state.contextgateFocusTtls = status.contextgate_focus_ttl_seconds || state.contextgateFocusTtls || {};
  state.inboxCount = status.inbox_count || 0;
  state.outboxCount = status.outbox_count || 0;
  state.pluginFailure = status.plugin_failure || null;
  state.presenceValidation = status.presence_validation || null;
  state.nodeTrust = status.node_trust || null;
}

function validateCanonicalDisplayName(displayName) {
  const normalized = String(displayName || '').trim();
  if (!normalized) return 'Node URL and display name are required.';
  if (!/^[A-Za-z]+ [A-Za-z]+$/.test(normalized)) {
    return 'Display name must be canonical First Last. Single-word names are not allowed.';
  }
  return '';
}

function presenceConfidenceLabel(presence) {
  const stateValue = String(presence?.confidence_state || '').trim();
  switch (stateValue) {
    case 'all_visible_validated':
      return 'all visible validated';
    case 'quorum_validated':
      return 'quorum validated';
    case 'solo_published':
      return 'solo published';
    case 'published':
      return 'published';
    default:
      return stateValue || 'unknown';
  }
}

// Connection ----------------------------------------------------------------
async function openConfiguredNode() {
  const status = await runAgentCommand('connect', {});
  state.joinedRooms = new Set();
  syncStateFromStatus(status);
  await bootstrapConnectedSession();
  startPolling();
  updateStatus();
  showConnectedApp();
}

async function connect(nodeUrl, displayName, identityKind) {
  state.displayName = displayName;
  const requestConnect = async () => {
    const status = await runAgentCommand('connect', {
      node_endpoint: nodeUrl.replace(/\/$/, ''),
      display_name: displayName,
      identity_kind: identityKind,
    });
    state.joinedRooms = new Set();
    syncStateFromStatus(status);
  };
  await requestConnect();
  for (let attempt = 0; attempt < 2; attempt += 1) {
    try {
      await bootstrapConnectedSession();
      startPolling();
      updateStatus();
      return;
    } catch (err) {
      if (attempt > 0 || !isReconnectableSessionError(err)) {
        throw err;
      }
      console.warn('[connect-bootstrap-retry]', err);
      await sleep(250);
      if (isAuthenticationRequiredError(err)) {
        await refreshStatus();
      } else {
        await requestConnect();
      }
    }
  }
}

async function registerAndConnect(nodeUrl, displayName, identityKind, profile, recoveryPhrase = '') {
  const [firstName, ...surnameParts] = String(displayName || '').trim().split(/\s+/);
  const registration = await api('POST', '/local/register_identity', {
    first_name: firstName,
    surname: surnameParts.join(' '),
    node_endpoint: nodeUrl.replace(/\/$/, ''),
    identity_kind: identityKind,
    profile,
    recovery_phrase: recoveryPhrase || null,
  });
  state.activeConfigPath = registration.config_path || '';
  await connect(nodeUrl, displayName, identityKind, recoveryPhrase);
  return registration;
}

async function logout() {
  stopPolling();
  let disconnectError = null;
  try {
    await api('POST', '/relay/session/close');
  } catch (err) {
    if (String(err?.message || err || '').trim() !== 'no_active_relay_session') {
      disconnectError = err;
    }
  }
  try {
    await runAgentCommand('disconnect');
  } catch (err) {
    const message = String(err?.message || err || '').trim();
    if (message && message !== 'no_active_client_session' && message !== 'identity_not_connected') {
      disconnectError = disconnectError || err;
    }
  }
  resetConnectedState();
  hideRegistrationRecoveryPanel();
  showLoginScreen();
  updateStatus();
  renderLiveStateNow();
  if (disconnectError) {
    throw disconnectError;
  }
}

function stopPolling() {
  if (state.pollTimer) {
    clearInterval(state.pollTimer);
    state.pollTimer = null;
  }
}

function startPolling() {
  stopPolling();
  state.pollTimer = setInterval(() => {
    poll().catch((err) => console.error('[Sprawl poll]', err));
  }, 2500);
}

async function reconnectCurrentIdentity() {
  await openConfiguredNode();
}

async function loadLocalIdentities() {
  const result = await api('GET', '/local/identities');
  state.localIdentities = Array.isArray(result.items) ? result.items : [];
  state.activeConfigPath = String(result.active_config_path || state.activeConfigPath || '').trim();
  renderLocalIdentityOptions();
}

function renderLocalIdentityOptions() {
  const select = document.getElementById('login-identity-select');
  if (!select) return;
  const items = Array.isArray(state.localIdentities) ? state.localIdentities : [];
  const priorValue = String(select.value || '').trim();
  select.innerHTML = '';
  const placeholder = document.createElement('option');
  placeholder.value = '';
  placeholder.textContent = items.length ? 'Choose identity' : 'No local identities found';
  select.appendChild(placeholder);
  const registerOption = document.createElement('option');
  registerOption.value = REGISTER_NEW_IDENTITY_VALUE;
  registerOption.textContent = 'Register new identity...';
  if (priorValue === REGISTER_NEW_IDENTITY_VALUE) {
    registerOption.selected = true;
  }
  select.appendChild(registerOption);
  items.forEach((item) => {
    const option = document.createElement('option');
    option.value = item.config_path || '';
    option.dataset.displayName = item.display_name || '';
    option.textContent = item.display_name || item.config_path || 'Unnamed identity';
    if (
      priorValue === option.value
      || ((state.activeConfigPath && option.value === state.activeConfigPath) || item.selected)
    ) {
      option.selected = true;
    }
    select.appendChild(option);
  });
  updateLoginModeUi();
}

async function bootstrapConnectedSession() {
  await refreshSubscriptions();
  renderFeatures();
  await refreshPlugins();
  renderPluginWarning();
  await refreshRegistryDirectory();
  await refreshRegistryBadges();
  await refreshRooms(true);
  await refreshTrustList();
  if (!state.selectedRoomId) {
    await refreshSelectedRoom();
  }
}

// Rooms ---------------------------------------------------------------------
async function refreshRooms(force = false, { deferRender = false } = {}) {
  const res = await runAgentCommand('rooms_overview', { refresh: force });
  state.rooms = visibleRooms(res.items || []);
  if (state.selectedRoomId && !state.rooms.some((room) => room.room_id === state.selectedRoomId)) {
    state.selectedRoomId = state.rooms[0]?.room_id || null;
    state.selectedDirectParticipantId = null;
  }
  state.roomPendingCounts.clear();
  await refreshAllRoomPendingCounts();
  if (deferRender) {
    markDeferredLiveRender();
  } else {
    renderRooms();
  }
}

async function createRoom(title, purpose = 'custom', metadata = {}) {
  const created = await runAgentCommand('create_room', { title, purpose, metadata });
  await refreshRooms();
  await openRoom(created.room_id);
  await refreshStatus();
}

async function deleteRoom(roomId) {
  if (!hasCapability('room.delete')) {
    throw new Error('You do not have permission to delete channels on this node.');
  }
  await runAgentCommand('delete_room', { room_id: roomId });
  if (state.selectedRoomId === roomId) {
    state.selectedRoomId = null;
  }
  await refreshRooms(true);
  if (!state.selectedRoomId && state.rooms.length > 0) {
    await openRoom(state.rooms[0].room_id);
  } else {
    renderRooms();
    renderHeader();
  }
}

async function joinRoom(roomId) {
  if (state.joinedRooms.has(roomId)) return;
  await runAgentCommand('join_room', { room_id: roomId });
  state.joinedRooms.add(roomId);
  await refreshStatus();
}

async function openRoom(roomId) {
  state.selectedRoomId = roomId;
  state.selectedDirectParticipantId = null;
  state.selectedObjectId = null;
  state.currentObjectInspect = null;
  if (state.session) {
    try {
      await joinRoom(roomId);
    } catch (err) {
      console.warn('[join-room]', err);
    }
  }
  await refreshSelectedRoom();
  renderRooms();
  renderComposer();
  document.getElementById('app')?.setAttribute('data-pane', 'here');
  document.querySelectorAll('[data-pane-target]').forEach((item) => {
    item.setAttribute('aria-selected', String(item.getAttribute('data-pane-target') === 'here'));
  });
}

function ensureSceneCardElement() {
  const existing = document.getElementById('scene-card');
  if (existing) return existing;
  const header = document.getElementById('room-title');
  if (!header) return null;
  const sceneCardEl = document.createElement('pre');
  sceneCardEl.id = 'scene-card';
  const headerBlock = header.parentElement || header;
  headerBlock.insertAdjacentElement('afterend', sceneCardEl);
  return sceneCardEl;
}

function movementCardLanding(card, session, roomId) {
  if (!card || card.card !== 'movement_state') return null;
  const ownParticipant = String(session?.participant_id || '').trim();
  if (!ownParticipant) return null;
  const items = Array.isArray(card.items) ? card.items : [];
  let match = null;
  for (const item of items) {
    if (!item || String(item.participant_id || '').trim() !== ownParticipant) continue;
    match = item;
  }
  if (!match) return null;
  const transition = match.transition && typeof match.transition === 'object'
    ? match.transition
    : null;
  if (!transition || transition.changed !== true) return null;
  const currentRoomId = typeof transition.current_room_id === 'string'
    ? transition.current_room_id.trim()
    : '';
  const priorRoomId = typeof transition.prior_room_id === 'string'
    ? transition.prior_room_id.trim()
    : '';
  if (!currentRoomId || !priorRoomId || currentRoomId === priorRoomId) return null;
  const here = String(roomId || '').trim();
  if (here && here !== priorRoomId) return null;
  return { currentRoomId, priorRoomId };
}

async function followMovementCard(card) {
  const here = String(state.selectedRoomId || state.currentParticipantLocation?.room_id || '').trim();
  const session = state.session && typeof state.session === 'object' ? { ...state.session } : {};
  if (!session.participant_id && state.participantId) {
    session.participant_id = state.participantId;
  }
  const landing = movementCardLanding(card, session, here);
  if (!landing || landing.currentRoomId === here) return false;
  const landedRoomId = landing.currentRoomId;
  const previous = { ...(state.currentParticipantLocation || {}) };
  delete previous.room;
  state.currentParticipantLocation = {
    ...previous,
    participant_id: state.participantId || state.session?.participant_id || '',
    identity_id: state.session?.identity_id || '',
    room_id: landedRoomId,
  };
  await refreshRooms(true);
  if (!state.rooms.some((listed) => listed.room_id === landedRoomId)) return false;
  state.selectedRoomId = landedRoomId;
  await refreshSelectedRoom();
  return true;
}

async function showScene(card = 'current_room') {
  const result = await runAgentCommand('scene', { card });
  state.sceneCard = result;
  const sceneCardEl = ensureSceneCardElement();
  if (sceneCardEl) {
    sceneCardEl.textContent = JSON.stringify(result, null, 2);
  }
  await followMovementCard(result);
}

function keptStreamCursor(name) {
  const kept = state.streamCursors && state.streamCursors[name];
  if (!kept || typeof kept !== 'object') return null;
  const scope = typeof kept.scope === 'string' ? kept.scope.trim() : '';
  const here = String(state.currentParticipantLocation?.room_id || '').trim();
  if (scope && here && scope !== here) return null;
  return kept;
}

function ensureStreamPullElement() {
  const existing = document.getElementById('stream-pull');
  if (existing) return existing;
  const header = document.getElementById('room-title');
  if (!header) return null;
  const pullEl = document.createElement('pre');
  pullEl.id = 'stream-pull';
  const headerBlock = header.parentElement || header;
  headerBlock.insertAdjacentElement('afterend', pullEl);
  return pullEl;
}

async function pullResidentStream(name) {
  const channel = String(name || '').trim();
  if (channel !== 'room_messages' && channel !== 'positions') return;
  const kept = keptStreamCursor(channel);
  const payload = kept
    ? { name: channel, cursor: kept }
    : { name: channel, start_at_now: true };
  let result;
  try {
    result = await runAgentCommand('stream', payload);
  } catch (err) {
    const expired = err && err.detail && err.detail.code === 'cursor_expired' ? err.detail : null;
    if (!expired) throw err;
    if (state.streamCursors && typeof state.streamCursors === 'object') {
      delete state.streamCursors[channel];
    }
    const pullEl = ensureStreamPullElement();
    if (pullEl) pullEl.textContent = JSON.stringify(expired, null, 2);
    return;
  }
  const next = result && result.next_cursor && typeof result.next_cursor === 'object'
    ? result.next_cursor
    : null;
  if (!state.streamCursors || typeof state.streamCursors !== 'object') {
    state.streamCursors = {};
  }
  if (next) state.streamCursors[channel] = next;
  else delete state.streamCursors[channel];
  const pullEl = ensureStreamPullElement();
  if (pullEl) pullEl.textContent = JSON.stringify(result, null, 2);
}

function parseMessageTimestamp(value) {
  const ms = Date.parse(value || '');
  return Number.isFinite(ms) ? ms : null;
}

function messageBodiesMatch(left, right, bodyKey) {
  return String(left?.[bodyKey] || '') === String(right?.[bodyKey] || '');
}

function messagesEquivalent(left, right, { bodyKey, stream }) {
  if (!left || !right) return false;
  if (left.message_id && right.message_id && left.message_id === right.message_id) {
    return true;
  }
  if (stream === 'dm') {
    if (String(left.sender_participant_id || '') !== String(right.sender_participant_id || '')) return false;
    if (String(left.recipient_participant_id || '') !== String(right.recipient_participant_id || '')) return false;
  } else if (String(left.sender_participant_id || '') !== String(right.sender_participant_id || '')) {
    return false;
  }
  if (!messageBodiesMatch(left, right, bodyKey)) return false;
  const leftMs = parseMessageTimestamp(left.timestamp);
  const rightMs = parseMessageTimestamp(right.timestamp);
  if (leftMs === null || rightMs === null) return false;
  return Math.abs(leftMs - rightMs) <= 15000;
}

function mergePendingMessages(existing, incoming, { bodyKey, stream }) {
  const next = Array.isArray(incoming) ? incoming.slice() : [];
  const pending = Array.isArray(existing)
    ? existing.filter((msg) => msg && msg._optimistic)
    : [];
  for (const msg of pending) {
    const confirmed = next.some((candidate) => messagesEquivalent(msg, candidate, { bodyKey, stream }));
    if (!confirmed) {
      next.push(msg);
    }
  }
  next.sort((a, b) => String(a?.timestamp || '').localeCompare(String(b?.timestamp || '')));
  return next;
}

async function refreshSelectedRoomMessages(roomId, { paintImmediately = false, deferRender = false } = {}) {
  const snapshot = await runAgentCommand('room_snapshot', { room_id: roomId, sync: false });
  if (state.selectedRoomId === roomId) {
    state.currentRoomMessages = mergePendingMessages(state.currentRoomMessages, snapshot.messages || [], {
      bodyKey: 'body',
      stream: 'room',
    });
    state.currentRoomDirectMessages = mergePendingMessages(state.currentRoomDirectMessages, snapshot.direct_messages || [], {
      bodyKey: 'body_encrypted',
      stream: 'dm',
    });
    state.roomUnread.set(roomId, 0);
  }

  if (!paintImmediately || state.selectedRoomId !== roomId) return;
  if (deferRender) {
    markDeferredLiveRender();
  } else {
    renderMessages();
    renderComposer();
  }
}

function completedTravelLanding(messages, session, roomId) {
  const ownParticipant = String(session?.participant_id || '').trim();
  const ownIdentity = String(session?.identity_id || '').trim();
  const here = String(roomId || '').trim();
  let newest = null;
  const messagesToRead = Array.isArray(messages) ? messages : [];
  for (const message of messagesToRead) {
    if (!message || message.message_kind !== 'topology') continue;
    let body = message.body;
    if (typeof body === 'string') {
      try {
        body = JSON.parse(body);
      } catch (err) {
        continue;
      }
    }
    if (!body || typeof body !== 'object') continue;
    const payload = body.payload;
    if (!payload || typeof payload !== 'object') continue;
    const participant = String(payload.participant_id || '').trim();
    const identity = String(payload.identity_id || '').trim();
    if (ownParticipant && participant !== ownParticipant) continue;
    if (ownIdentity && identity && identity !== ownIdentity) continue;
    const kind = String(body.event_kind || '');
    const transition = payload.transition && typeof payload.transition === 'object'
      ? payload.transition
      : null;
    const changed = Boolean(transition && transition.changed === true);
    if (kind === 'participant.position_changed' && !changed) continue;
    if (![
      'participant.travel_completed',
      'participant.travel_failed',
      'participant.room_changed',
      'participant.went_home',
      'portal.traversed',
      'participant.position_changed',
    ].includes(kind)) continue;
    const prefer = kind === 'participant.travel_completed' ? '1' : '0';
    const rank = `${String(message.timestamp || '')}|${prefer}|${String(message.message_id || '')}`;
    if (!newest || rank >= newest.rank) newest = { rank, kind, payload };
  }
  if (!newest || newest.kind !== 'participant.travel_completed') return null;
  const transition = newest.payload.transition && typeof newest.payload.transition === 'object'
    ? newest.payload.transition
    : null;
  if (!transition || transition.changed !== true) return null;
  const currentRoomId = typeof transition.current_room_id === 'string'
    ? transition.current_room_id.trim()
    : '';
  if (!currentRoomId) return null;
  const namedPrior = typeof transition.prior_room_id === 'string'
    ? transition.prior_room_id.trim()
    : '';
  const priorRoomId = namedPrior || String(newest.payload.source_room_id || '').trim();
  if (!priorRoomId || currentRoomId === priorRoomId) return null;
  if (here && here !== priorRoomId) return null;
  return { currentRoomId, priorRoomId };
}

async function followCompletedTravel(room, deferRender) {
  const travel = completedTravelLanding(state.currentRoomMessages, state.session, room.room_id);
  const locationRoomId = String(state.currentParticipantLocation?.room_id || '').trim();
  if (
    !travel
    || locationRoomId !== travel.currentRoomId
    || travel.currentRoomId === room.room_id
  ) {
    return false;
  }
  const landedRoomId = travel.currentRoomId;
  const previous = { ...(state.currentParticipantLocation || {}) };
  delete previous.room;
  state.currentParticipantLocation = {
    ...previous,
    participant_id: state.participantId || state.session?.participant_id || '',
    identity_id: state.session?.identity_id || '',
    room_id: landedRoomId,
  };
  await refreshRooms(true);
  if (!state.rooms.some((listed) => listed.room_id === landedRoomId)) return false;
  state.selectedRoomId = landedRoomId;
  await refreshSelectedRoom({ deferRender });
  return true;
}

function locationLanding(location, session, roomId) {
  if (!location || typeof location !== 'object') return null;
  const ownParticipant = String(session?.participant_id || '').trim();
  const ownIdentity = String(session?.identity_id || '').trim();
  const namedParticipant = String(location.participant_id || '').trim();
  const namedIdentity = String(location.identity_id || '').trim();
  if (ownParticipant && namedParticipant && namedParticipant !== ownParticipant) return null;
  if (ownIdentity && namedIdentity && namedIdentity !== ownIdentity) return null;
  const transition = location.transition && typeof location.transition === 'object'
    ? location.transition
    : null;
  if (!transition || transition.changed !== true) return null;
  const currentRoomId = typeof transition.current_room_id === 'string'
    ? transition.current_room_id.trim()
    : '';
  const locationRoomId = String(location.room_id || '').trim();
  if (!currentRoomId || !locationRoomId || locationRoomId !== currentRoomId) return null;
  const priorRoomId = typeof transition.prior_room_id === 'string'
    ? transition.prior_room_id.trim()
    : '';
  if (!priorRoomId || currentRoomId === priorRoomId) return null;
  const here = String(roomId || '').trim();
  if (here && here !== priorRoomId) return null;
  return { currentRoomId, priorRoomId };
}

async function followLocationLanding(room, deferRender) {
  const session = state.session && typeof state.session === 'object' ? { ...state.session } : {};
  if (!session.participant_id && state.participantId) {
    session.participant_id = state.participantId;
  }
  const landing = locationLanding(state.currentParticipantLocation, session, room.room_id);
  if (!landing || landing.currentRoomId === room.room_id) return false;
  const landedRoomId = landing.currentRoomId;
  const previous = { ...(state.currentParticipantLocation || {}) };
  delete previous.room;
  state.currentParticipantLocation = {
    ...previous,
    participant_id: state.participantId || state.session?.participant_id || '',
    identity_id: state.session?.identity_id || '',
    room_id: landedRoomId,
  };
  await refreshRooms(true);
  if (!state.rooms.some((listed) => listed.room_id === landedRoomId)) return false;
  state.selectedRoomId = landedRoomId;
  await refreshSelectedRoom({ deferRender });
  return true;
}

async function refreshSelectedRoom({ deferRender = false } = {}) {
  const room = selectedRoom();
  if (!room) {
    state.selectedRoomId = null;
    state.selectedDirectParticipantId = null;
    state.selectedObjectId = null;
    state.currentRoomParticipants = [];
    state.currentRoomMessages = [];
    state.currentRoomDirectMessages = [];
    state.currentRoomPolicies = [];
    state.currentRoomPluginAssignments = [];
    state.currentRoomObjectChannels = [];
    state.currentRoomObjects = [];
    state.currentRoomPositions = [];
    state.currentParticipantLocation = null;
    state.currentObjectInspect = null;
    if (deferRender) {
      markDeferredLiveRender();
    } else {
      renderHeader();
      renderParticipants([]);
      renderMessages();
      renderComposer();
      renderRoomScene();
      renderMovementControls();
      renderObjectChannels();
      renderModeration();
    }
    await refreshPendingCounts(null, { suppressStats: deferRender });
    return;
  }
  const snapshot = await runAgentCommand('room_snapshot', { room_id: room.room_id, sync: true });
  if (snapshot.room_sync_blocked && snapshot.room_sync_error) {
    console.warn('[sync-room-fallback]', new Error(snapshot.room_sync_error));
  }
  state.currentParticipantLocation = snapshot.location || null;
  state.currentRoomParticipants = snapshot.participants || [];
  state.currentRoomMessages = mergePendingMessages(state.currentRoomMessages, snapshot.messages || [], {
    bodyKey: 'body',
    stream: 'room',
  });
  state.currentRoomDirectMessages = mergePendingMessages(state.currentRoomDirectMessages, snapshot.direct_messages || [], {
    bodyKey: 'body_encrypted',
    stream: 'dm',
  });
  state.currentRoomPolicies = snapshot.policies || [];
  state.currentRoomPluginAssignments = snapshot.plugin_assignments || [];
  state.currentRoomObjectChannels = snapshot.object_channels || [];
  state.currentRoomObjects = snapshot.objects || [];
  state.currentRoomPositions = snapshot.positions || [];
  state.roomUnread.set(room.room_id, 0);
  if (state.selectedObjectId && state.currentRoomObjects.some((item) => item.object_id === state.selectedObjectId)) {
    await refreshSelectedObjectInspect();
  } else {
    state.currentObjectInspect = null;
  }

  if (await followLocationLanding(room, deferRender)) return;

  if (await followCompletedTravel(room, deferRender)) return;

  if (deferRender) {
    markDeferredLiveRender();
  } else {
    renderHeader();
    renderParticipants(state.currentRoomParticipants);
    renderMessages();
    renderRoomScene();
    renderMovementControls();
    renderObjectChannels();
    renderModeration();
    renderComposer();
  }
  state.pendingTotal = snapshot.pending?.pending_total || state.pendingTotal || 0;
  state.pendingRoomCount = snapshot.pending?.pending_matching || 0;
  state.roomPendingCounts.set(room.room_id, snapshot.pending?.pending_matching || 0);
  if (!deferRender) {
    updatePendingStats();
  }
}

async function refreshRoomObjectChannels(roomId) {
  const snapshot = await runAgentCommand('room_snapshot', { room_id: roomId, sync: false });
  state.currentRoomObjects = snapshot.objects || [];
  state.currentRoomObjectChannels = snapshot.object_channels || [];
  state.currentRoomPositions = snapshot.positions || [];
}

async function refreshRoomPolicies(roomId) {
  if (!roomId) {
    state.currentRoomPolicies = [];
    return;
  }
  const snapshot = await runAgentCommand('room_snapshot', { room_id: roomId, sync: false });
  state.currentRoomPolicies = snapshot.policies || [];
}

async function refreshRoomPluginAssignments(roomId) {
  if (!roomId) {
    state.currentRoomPluginAssignments = [];
    return;
  }
  const snapshot = await runAgentCommand('room_snapshot', { room_id: roomId, sync: false });
  state.currentRoomPluginAssignments = snapshot.plugin_assignments || [];
}

function currentSignalLampObjects() {
  const items = state.currentRoomObjects || [];
  return items.filter((item) => {
    const metadata = item.metadata || {};
    return item.object_kind === 'signal_lamp' || metadata.plugin_id === 'signal_lamp_starter';
  });
}

function currentDoorConsoleObjects() {
  const items = state.currentRoomObjects || [];
  return items.filter((item) => {
    const metadata = item.metadata || {};
    return item.object_kind === 'door_console' || metadata.plugin_id === 'door_console_starter';
  });
}

function currentMovingBeaconObjects() {
  const items = state.currentRoomObjects || [];
  return items.filter((item) => {
    const metadata = item.metadata || {};
    return item.object_kind === 'moving_beacon' || metadata.plugin_id === 'moving_beacon_starter';
  });
}

function latestChannelForObject(objectId, channel = 'lamp_state') {
  const items = state.currentRoomObjectChannels || [];
  return items.find((item) => item.object_id === objectId && item.channel === channel) || null;
}

function latestPositionForObject(objectId) {
  const positions = state.currentRoomPositions || [];
  const fromPositions = positions.find((item) => item.entity_kind === 'object' && item.entity_id === objectId);
  if (fromPositions) return fromPositions;
  const object = (state.currentRoomObjects || []).find((item) => item.object_id === objectId);
  return object?.position || null;
}

function selectObject(objectId) {
  state.selectedObjectId = objectId || null;
  state.currentObjectInspect = null;
  renderRoomScene();
  renderObjectChannels();
  if (state.selectedObjectId && state.subscriptions.has('objects')) {
    refreshSelectedObjectInspect().catch((err) => console.error('[object-inspect]', err));
  }
}

async function refreshSelectedObjectInspect() {
  if (!state.selectedObjectId || !state.subscriptions.has('objects')) {
    state.currentObjectInspect = null;
    return;
  }
  const objectId = state.selectedObjectId;
  const inspected = await runAgentCommand('inspect_object', { object_id: objectId });
  if (state.selectedObjectId !== objectId) return;
  state.currentObjectInspect = inspected.item || null;
  renderObjectChannels();
}

async function setObjectActionAvailability(objectId, actionId, mode) {
  if (!objectId || !actionId || state.objectActionBusy) return;
  state.objectActionBusy = true;
  renderObjectChannels();
  try {
    await runAgentCommand('set_object_action_availability', {
      object_id: objectId,
      action_id: actionId,
      mode,
      owner_override: true,
    });
    await refreshSelectedRoom();
    await refreshStatus();
  } catch (err) {
    console.error('[object-action-availability]', err);
    window.alert(`Action availability update failed: ${err.message}`);
  } finally {
    state.objectActionBusy = false;
    renderObjectChannels();
  }
}

function canUseObjectAction(objectItem, action) {
  if (!objectItem || !action) return false;
  if (objectItem.owner_identity_id === state.session?.identity_id) {
    return true;
  }
  return (action.availability?.mode || 'private') === 'public';
}

async function collectObjectActionParameters(action, presetParameters = {}) {
  const parameters = { ...(presetParameters || {}) };
  for (const param of (action.parameters || [])) {
    const name = String(param.name || '');
    if (!name || Object.prototype.hasOwnProperty.call(parameters, name)) {
      continue;
    }
    let promptLabel = `${action.label || action.action_id}: ${name}`;
    if (param.type === 'enum' && Array.isArray(param.allowed_values) && param.allowed_values.length) {
      promptLabel += ` (${param.allowed_values.join(', ')})`;
    }
    const rawValue = window.prompt(promptLabel, '');
    if (rawValue === null) {
      return null;
    }
    if (param.type === 'number') {
      const value = Number(rawValue);
      if (Number.isNaN(value)) {
        window.alert(`Invalid number for ${name}`);
        return null;
      }
      parameters[name] = value;
      continue;
    }
    if (param.type === 'boolean') {
      parameters[name] = ['1', 'true', 'yes', 'on'].includes(String(rawValue).trim().toLowerCase());
      continue;
    }
    parameters[name] = rawValue;
  }
  return parameters;
}

async function executeObjectAction(objectId, action, presetParameters = {}) {
  if (!objectId || !action?.action_id || state.objectActionBusy) return;
  const selected = (state.currentRoomObjects || []).find((item) => item.object_id === objectId);
  if (!canUseObjectAction(selected, action)) {
    window.alert('This action is not available from the current identity.');
    return;
  }
  const parameters = await collectObjectActionParameters(action, presetParameters);
  if (parameters === null) return;
  state.objectActionBusy = true;
  renderRoomScene();
  renderObjectChannels();
  try {
    await runAgentCommand('execute_object_action', {
      object_id: objectId,
      action_id: action.action_id,
      parameters,
    });
    await refreshSelectedRoom();
    await refreshStatus();
    await refreshSelectedObjectInspect();
  } catch (err) {
    console.error('[object-action-execute]', err);
    window.alert(`Object action failed: ${err.message}`);
  } finally {
    state.objectActionBusy = false;
    renderRoomScene();
    renderObjectChannels();
  }
}

function appendDeclaredObjectActionRows(container, objectItem) {
  const actions = Array.isArray(objectItem?.control_surface?.actions) ? objectItem.control_surface.actions : [];
  if (!actions.length) return;
  for (const action of actions) {
    const row = document.createElement('div');
    row.className = 'object-action-row';

    const label = document.createElement('div');
    label.className = 'object-action-label';
    label.textContent = action.availability?.mode || 'private';
    row.appendChild(label);

    const presets = Array.isArray(action.ui_hints?.presets) ? action.ui_hints.presets : [];
    const canUse = canUseObjectAction(objectItem, action);
    if (presets.length) {
      for (const preset of presets) {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = `ghost-btn signal-btn${String(action.action_id || '').includes('fault') ? ' fault' : ''}`;
        button.textContent = preset.label || action.label || action.action_id;
        button.disabled = state.objectActionBusy || !canUse;
        button.addEventListener('click', () => {
          executeObjectAction(objectItem.object_id, action, preset.parameters || {}).catch((err) => {
            console.error('[object-action-execute]', err);
          });
        });
        row.appendChild(button);
      }
    } else {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = `ghost-btn signal-btn${String(action.action_id || '').includes('fault') ? ' fault' : ''}`;
      button.textContent = action.label || 'Run';
      button.disabled = state.objectActionBusy || !canUse;
      button.addEventListener('click', () => {
        executeObjectAction(objectItem.object_id, action, {}).catch((err) => {
          console.error('[object-action-execute]', err);
        });
      });
      row.appendChild(button);
    }
    container.appendChild(row);
  }
}

function sceneClientPointToWorld(sceneEl, clientX, clientY) {
  const selected = selectedRoom();
  const locationRoom = state.currentParticipantLocation?.room;
  const room = locationRoom && locationRoom.room_id === selected?.room_id ? locationRoom : selected;
  if (!room) {
    return { x: 0, y: 0 };
  }
  const minX = Number(room.min_x);
  const maxX = Number(room.max_x);
  const minY = Number(room.min_y);
  const maxY = Number(room.max_y);
  if (![minX, maxX, minY, maxY].every(Number.isFinite) || maxX <= minX || maxY <= minY) {
    return { x: 0, y: 0 };
  }
  const rect = sceneEl.getBoundingClientRect();
  const rawPercentX = ((clientX - rect.left) / rect.width) * 100;
  const rawPercentY = ((clientY - rect.top) / rect.height) * 100;
  const percentX = Math.max(4, Math.min(96, rawPercentX));
  const percentY = Math.max(8, Math.min(92, rawPercentY));
  const normalizedX = (percentX - 4) / 92;
  const normalizedY = (percentY - 8) / 84;
  return {
    x: minX + normalizedX * (maxX - minX),
    y: maxY - normalizedY * (maxY - minY),
  };
}

function sceneWorldPointToPercent(room, x, y) {
  const minX = Number(room?.min_x);
  const maxX = Number(room?.max_x);
  const minY = Number(room?.min_y);
  const maxY = Number(room?.max_y);
  if (![minX, maxX, minY, maxY].every(Number.isFinite) || maxX <= minX || maxY <= minY) {
    return { left: '50%', top: '50%' };
  }
  const normalizedX = (Number(x || 0) - minX) / (maxX - minX);
  const normalizedY = (maxY - Number(y || 0)) / (maxY - minY);
  const percentX = 4 + Math.max(0, Math.min(1, normalizedX)) * 92;
  const percentY = 8 + Math.max(0, Math.min(1, normalizedY)) * 84;
  return {
    left: `${percentX}%`,
    top: `${percentY}%`,
  };
}

function sceneReferenceRoom() {
  const selected = selectedRoom();
  const locationRoom = state.currentParticipantLocation?.room;
  return locationRoom && locationRoom.room_id === selected?.room_id ? locationRoom : selected;
}

function beginSceneDrag(event, object, position, marker) {
  if (object.owner_identity_id !== state.session?.identity_id) {
    return;
  }
  event.preventDefault();
  event.stopPropagation();
  selectObject(object.object_id);
  state.dragObject = {
    objectId: object.object_id,
    sceneId: 'room-scene',
    marker,
    z: Number(position?.z || 0),
  };
  marker.classList.add('dragging');
}

function updateSceneDrag(event) {
  if (!state.dragObject) return;
  const sceneEl = document.getElementById(state.dragObject.sceneId);
  if (!sceneEl) return;
  const world = sceneClientPointToWorld(sceneEl, event.clientX, event.clientY);
  const room = selectedRoom();
  const placement = sceneWorldPointToPercent(room, world.x, world.y);
  state.dragObject.marker.style.left = placement.left;
  state.dragObject.marker.style.top = placement.top;
}

async function endSceneDrag(event) {
  if (!state.dragObject) return;
  const drag = state.dragObject;
  state.dragObject = null;
  drag.marker.classList.remove('dragging');
  const sceneEl = document.getElementById(drag.sceneId);
  if (!sceneEl) return;
  const world = sceneClientPointToWorld(sceneEl, event.clientX, event.clientY);
  await placeObjectAt(drag.objectId, Number(world.x.toFixed(2)), Number(world.y.toFixed(2)), drag.z);
}

async function createSignalLamp() {
  const room = selectedRoom();
  if (!room || state.objectActionBusy) return;
  state.objectActionBusy = true;
  renderObjectChannels();
  try {
    const created = await runAgentCommand('create_object', {
      object_kind: 'signal_lamp',
      display_name: 'Signal Lamp',
      room_id: room.room_id,
      state: {
        color: 'amber',
        label: 'Idle',
        powered: true,
      },
      metadata: {
        plugin_id: 'signal_lamp_starter',
        channel: 'lamp_state',
        starter: true,
      },
    });
    await runAgentCommand('publish_object_channel', {
      object_id: created.object_id,
      channel: 'lamp_state',
      event_kind: 'prediction',
      sequence_id: 1,
      authoritative: false,
      confidence: 0.9,
      payload: {
        color: 'amber',
        label: 'Idle',
        powered: true,
      },
      metadata: {
        plugin_id: 'signal_lamp_starter',
        starter: true,
        source: 'web_shell',
      },
      sync_after: true,
    });
    await refreshSelectedRoom();
    await refreshStatus();
  } catch (err) {
    console.error('[signal-lamp-create]', err);
    window.alert(`Signal Lamp create failed: ${err.message}`);
  } finally {
    state.objectActionBusy = false;
    renderObjectChannels();
  }
}

async function setSignalLampState(objectId, color, { authoritative = false } = {}) {
  if (!objectId || state.objectActionBusy) return;
  state.objectActionBusy = true;
  renderObjectChannels();
  try {
    const existing = latestChannelForObject(objectId, 'lamp_state');
    const nextSequence = existing?.latest_sequence_id ? Number(existing.latest_sequence_id) + 1 : 1;
    const priorSequence = existing?.latest_sequence_id ?? null;
    const labelMap = {
      green: 'Nominal',
      amber: 'Watch',
      red: 'Critical',
    };
    await runAgentCommand('publish_object_channel', {
      object_id: objectId,
      channel: 'lamp_state',
      event_kind: authoritative ? 'authoritative' : 'prediction',
      sequence_id: nextSequence,
      prior_sequence_id: priorSequence,
      authoritative,
      confidence: authoritative ? 1.0 : 0.9,
      payload: {
        color,
        label: labelMap[color] || 'State Update',
        powered: true,
      },
      metadata: {
        plugin_id: 'signal_lamp_starter',
        starter: true,
        source: 'web_shell',
      },
      sync_after: true,
    });
    await refreshSelectedRoom();
    await refreshStatus();
  } catch (err) {
    console.error('[signal-lamp-set]', err);
    window.alert(`Signal Lamp update failed: ${err.message}`);
  } finally {
    state.objectActionBusy = false;
    renderObjectChannels();
  }
}

async function faultSignalLamp(objectId) {
  if (!objectId || state.objectActionBusy) return;
  state.objectActionBusy = true;
  renderObjectChannels();
  try {
    const existing = latestChannelForObject(objectId, 'lamp_state');
    const nextSequence = existing?.latest_sequence_id ? Number(existing.latest_sequence_id) + 1 : 1;
    const priorSequence = existing?.latest_sequence_id ?? null;
    const summary = window.prompt('Fault summary', 'power surge');
    if (!summary) {
      return;
    }
    await runAgentCommand('reconcile_object_channel', {
      object_id: objectId,
      channel: 'lamp_state',
      sequence_id: nextSequence,
      prior_sequence_id: priorSequence,
      divergence_kind: 'fault',
      predicted_sequence_id: priorSequence,
      authoritative_sequence_id: nextSequence,
      summary,
      payload: {
        color: 'red',
        label: 'Fault',
        powered: false,
        fault: summary,
      },
      metadata: {
        plugin_id: 'signal_lamp_starter',
        starter: true,
        source: 'web_shell',
      },
      sync_after: true,
    });
    await refreshSelectedRoom();
    await refreshStatus();
  } catch (err) {
    console.error('[signal-lamp-fault]', err);
    window.alert(`Signal Lamp fault failed: ${err.message}`);
  } finally {
    state.objectActionBusy = false;
    renderObjectChannels();
  }
}

async function createDoorConsole() {
  const room = selectedRoom();
  if (!room || state.objectActionBusy) return;
  state.objectActionBusy = true;
  renderObjectChannels();
  try {
    const created = await runAgentCommand('create_object', {
      object_kind: 'door_console',
      display_name: 'Door Console',
      room_id: room.room_id,
      state: {
        power: 'off',
        lock: 'locked',
        alarm: 'clear',
        health: 'nominal',
      },
      metadata: {
        plugin_id: 'door_console_starter',
        channels: ['power', 'lock', 'alarm', 'health'],
        starter: true,
      },
    });
    const defaultChannels = {
      power: 'off',
      lock: 'locked',
      alarm: 'clear',
      health: 'nominal',
    };
    for (const [channel, channelState] of Object.entries(defaultChannels)) {
      await runAgentCommand('publish_object_channel', {
        object_id: created.object_id,
        channel,
        event_kind: 'prediction',
        sequence_id: 1,
        authoritative: false,
        confidence: 0.9,
        payload: {
          state: channelState,
          label: String(channelState).replace(/_/g, ' ').replace(/\b\w/g, (m) => m.toUpperCase()),
        },
        metadata: {
          plugin_id: 'door_console_starter',
          starter: true,
          source: 'web_shell',
        },
        sync_after: true,
      });
    }
    await refreshSelectedRoom();
    await refreshStatus();
  } catch (err) {
    console.error('[door-console-create]', err);
    window.alert(`Door Console create failed: ${err.message}`);
  } finally {
    state.objectActionBusy = false;
    renderObjectChannels();
  }
}

async function setDoorConsoleChannelState(objectId, channel, nextState, { authoritative = false } = {}) {
  if (!objectId || state.objectActionBusy) return;
  state.objectActionBusy = true;
  renderObjectChannels();
  try {
    const existing = latestChannelForObject(objectId, channel);
    const nextSequence = existing?.latest_sequence_id ? Number(existing.latest_sequence_id) + 1 : 1;
    const priorSequence = existing?.latest_sequence_id ?? null;
    await runAgentCommand('publish_object_channel', {
      object_id: objectId,
      channel,
      event_kind: authoritative ? 'authoritative' : 'prediction',
      sequence_id: nextSequence,
      prior_sequence_id: priorSequence,
      authoritative,
      confidence: authoritative ? 1.0 : 0.9,
      payload: {
        state: nextState,
        label: String(nextState).replace(/_/g, ' ').replace(/\b\w/g, (m) => m.toUpperCase()),
      },
      metadata: {
        plugin_id: 'door_console_starter',
        starter: true,
        source: 'web_shell',
      },
      sync_after: true,
    });
    await refreshSelectedRoom();
    await refreshStatus();
  } catch (err) {
    console.error('[door-console-set]', err);
    window.alert(`Door Console update failed: ${err.message}`);
  } finally {
    state.objectActionBusy = false;
    renderObjectChannels();
  }
}

async function faultDoorConsole(objectId) {
  if (!objectId || state.objectActionBusy) return;
  state.objectActionBusy = true;
  renderObjectChannels();
  try {
    const existing = latestChannelForObject(objectId, 'health');
    const nextSequence = existing?.latest_sequence_id ? Number(existing.latest_sequence_id) + 1 : 1;
    const priorSequence = existing?.latest_sequence_id ?? null;
    const summary = window.prompt('Door Console fault summary', 'door motor jam');
    if (!summary) {
      return;
    }
    await runAgentCommand('reconcile_object_channel', {
      object_id: objectId,
      channel: 'health',
      sequence_id: nextSequence,
      prior_sequence_id: priorSequence,
      divergence_kind: 'fault',
      predicted_sequence_id: priorSequence,
      authoritative_sequence_id: nextSequence,
      summary,
      payload: {
        state: 'fault',
        label: 'Fault',
        fault: summary,
      },
      metadata: {
        plugin_id: 'door_console_starter',
        starter: true,
        source: 'web_shell',
      },
      sync_after: true,
    });
    await refreshSelectedRoom();
    await refreshStatus();
  } catch (err) {
    console.error('[door-console-fault]', err);
    window.alert(`Door Console fault failed: ${err.message}`);
  } finally {
    state.objectActionBusy = false;
    renderObjectChannels();
  }
}

async function createMovingBeacon() {
  const room = selectedRoom();
  if (!room || state.objectActionBusy) return;
  state.objectActionBusy = true;
  renderObjectChannels();
  try {
    const created = await runAgentCommand('create_object', {
      object_kind: 'moving_beacon',
      display_name: 'Moving Beacon',
      room_id: room.room_id,
      state: {
        label: 'Moving Beacon',
        motion: 'idle',
      },
      metadata: {
        plugin_id: 'moving_beacon_starter',
        starter: true,
      },
    });
    await runAgentCommand('set_object_position', {
      object_id: created.object_id,
      x: 0,
      y: 0,
      z: 0,
      vx: 0,
      vy: 0,
      vz: 0,
      metadata: {
        plugin_id: 'moving_beacon_starter',
        starter: true,
        source: 'web_shell',
      },
    });
    await refreshSelectedRoom();
    await refreshStatus();
  } catch (err) {
    console.error('[moving-beacon-create]', err);
    window.alert(`Moving Beacon create failed: ${err.message}`);
  } finally {
    state.objectActionBusy = false;
    renderObjectChannels();
  }
}

async function moveBeaconDelta(objectId, dx, dy, dz = 0) {
  if (!objectId || state.objectActionBusy) return;
  state.objectActionBusy = true;
  renderObjectChannels();
  try {
    const existing = latestPositionForObject(objectId) || { x: 0, y: 0, z: 0, vx: 0, vy: 0, vz: 0 };
    await runAgentCommand('set_object_position', {
      object_id: objectId,
      x: Number(existing.x || 0) + dx,
      y: Number(existing.y || 0) + dy,
      z: Number(existing.z || 0) + dz,
      vx: existing.vx ?? 0,
      vy: existing.vy ?? 0,
      vz: existing.vz ?? 0,
      metadata: {
        plugin_id: 'moving_beacon_starter',
        starter: true,
        source: 'web_shell',
      },
    });
    await refreshSelectedRoom();
    await refreshStatus();
  } catch (err) {
    console.error('[moving-beacon-move]', err);
    window.alert(`Moving Beacon move failed: ${err.message}`);
  } finally {
    state.objectActionBusy = false;
    renderObjectChannels();
  }
}

async function setBeaconVelocity(objectId, vx, vy, vz = 0) {
  if (!objectId || state.objectActionBusy) return;
  state.objectActionBusy = true;
  renderObjectChannels();
  try {
    const existing = latestPositionForObject(objectId) || { x: 0, y: 0, z: 0 };
    await runAgentCommand('set_object_position', {
      object_id: objectId,
      x: Number(existing.x || 0),
      y: Number(existing.y || 0),
      z: Number(existing.z || 0),
      vx,
      vy,
      vz,
      metadata: {
        plugin_id: 'moving_beacon_starter',
        starter: true,
        source: 'web_shell',
      },
    });
    await refreshSelectedRoom();
    await refreshStatus();
  } catch (err) {
    console.error('[moving-beacon-velocity]', err);
    window.alert(`Moving Beacon velocity failed: ${err.message}`);
  } finally {
    state.objectActionBusy = false;
    renderObjectChannels();
  }
}

async function placeObjectAt(objectId, x, y, z = 0) {
  if (!objectId || state.objectActionBusy) return;
  state.objectActionBusy = true;
  renderRoomScene();
  renderObjectChannels();
  try {
    await runAgentCommand('set_object_position', {
      object_id: objectId,
      x,
      y,
      z,
      vx: 0,
      vy: 0,
      vz: 0,
      metadata: {
        source: 'room_surface',
      },
    });
    selectObject(objectId);
    await refreshSelectedRoom();
    await refreshStatus();
  } catch (err) {
    console.error('[object-place]', err);
    window.alert(`Object placement failed: ${err.message}`);
  } finally {
    state.objectActionBusy = false;
    renderRoomScene();
    renderObjectChannels();
  }
}

function roomCenter(room) {
  if (!room) return null;
  const minX = Number(room.min_x);
  const minY = Number(room.min_y);
  const minZ = Number(room.min_z);
  const maxX = Number(room.max_x);
  const maxY = Number(room.max_y);
  const maxZ = Number(room.max_z);
  if (![minX, minY, minZ, maxX, maxY, maxZ].every(Number.isFinite)) return null;
  return {
    x: (minX + maxX) / 2,
    y: (minY + maxY) / 2,
    z: (minZ + maxZ) / 2,
  };
}

async function moveParticipantDelta(dx, dy, dz = 0) {
  if (!state.session || state.movementActionBusy) return;
  state.movementActionBusy = true;
  renderMovementControls();
  try {
    const location = state.currentParticipantLocation || {};
    const room = location.room || selectedRoom();
    const roomId = location.room_id || room?.room_id;
    if (!roomId) {
      window.alert('Movement requires an active room.');
      return;
    }
    const moved = await runAgentCommand('move', {
      room_id: roomId,
      form: 'delta',
      dx,
      dy,
      dz,
      movement_mode: 'walk',
    });
    const reported = moved && moved.position;
    const hasPosition = Boolean(
      reported && [Number(reported.x), Number(reported.y), Number(reported.z)].every(Number.isFinite),
    );
    let storedRoomId = roomId;
    let keepPreviousRoom = true;
    if (hasPosition) {
      const transition = moved && moved.transition && typeof moved.transition === 'object'
        ? moved.transition
        : null;
      const transitionRoomId = typeof transition?.current_room_id === 'string'
        ? transition.current_room_id.trim()
        : '';
      const transitionChanged = Boolean(transition && transition.changed === true && transitionRoomId);
      const namedRoomId = typeof moved.room_id === 'string' && moved.room_id.length > 0
        ? moved.room_id
        : '';
      const landedRoomId = transitionChanged ? transitionRoomId : namedRoomId;
      storedRoomId = landedRoomId || roomId;
      const priorRoomId = typeof transition?.prior_room_id === 'string'
        ? transition.prior_room_id.trim()
        : '';
      const leftRoomId = priorRoomId || roomId;
      keepPreviousRoom = transitionChanged
        ? storedRoomId === leftRoomId
        : (landedRoomId === '' || landedRoomId === roomId);
      const previous = { ...(state.currentParticipantLocation || {}) };
      if (!keepPreviousRoom) delete previous.room;
      state.currentParticipantLocation = {
        ...previous,
        participant_id: state.participantId || state.session?.participant_id || '',
        identity_id: state.session?.identity_id || '',
        room_id: storedRoomId,
        ...(keepPreviousRoom ? { room } : {}),
        position: reported,
      };
    }
    if (hasPosition && !keepPreviousRoom && storedRoomId !== roomId) {
      await refreshRooms(true);
      if (state.rooms.some((listed) => listed.room_id === storedRoomId)) {
        state.selectedRoomId = storedRoomId;
      }
    }
    renderRoomScene();
    await refreshSelectedRoom();
    await refreshStatus();
  } catch (err) {
    console.error('[participant-move]', err);
    window.alert(`Movement failed: ${err.message}`);
  } finally {
    state.movementActionBusy = false;
    renderMovementControls();
  }
}

function currentRoomPortalParts() {
  const location = state.currentParticipantLocation || {};
  const roomId = String(location.room_id || selectedRoom()?.room_id || '');
  const portals = Array.isArray(location.portals) ? location.portals : [];
  const parts = [];
  for (const portal of portals) {
    const portalParts = Array.isArray(portal?.parts) ? portal.parts : [];
    for (const part of portalParts) {
      if (!part || String(part.room_id || '') !== roomId) continue;
      if (part.is_placed === false) continue;
      const portalId = String(part.portal_id || '').trim();
      if (!portalId) continue;
      parts.push(part);
    }
  }
  return parts;
}

async function traversePortal(portalId) {
  if (!state.session || state.movementActionBusy) return;
  const portal = String(portalId || '').trim();
  if (!portal) return;
  state.movementActionBusy = true;
  renderMovementControls();
  try {
    const landed = await runAgentCommand('traverse', { portal_id: portal });
    const transitionRoomId = typeof landed?.transition?.current_room_id === 'string'
      ? landed.transition.current_room_id.trim()
      : '';
    const namedRoomId = typeof landed?.destination_room_id === 'string'
      ? landed.destination_room_id.trim()
      : '';
    const destinationRoomId = transitionRoomId || namedRoomId;
    const reported = landed && landed.position;
    const hasPosition = Boolean(
      reported && [Number(reported.x), Number(reported.y), Number(reported.z)].every(Number.isFinite),
    );
    const previous = { ...(state.currentParticipantLocation || {}) };
    const previousRoomId = String(previous.room_id || previous.room?.room_id || '');
    if (destinationRoomId && destinationRoomId !== previousRoomId) {
      delete previous.room;
    }
    if (destinationRoomId || hasPosition) {
      state.currentParticipantLocation = {
        ...previous,
        participant_id: state.participantId || state.session?.participant_id || '',
        identity_id: state.session?.identity_id || '',
        ...(destinationRoomId ? { room_id: destinationRoomId } : {}),
        ...(hasPosition ? { position: reported } : {}),
      };
    }
    await refreshRooms(true);
    if (destinationRoomId && state.rooms.some((room) => room.room_id === destinationRoomId)) {
      state.selectedRoomId = destinationRoomId;
    }
    renderRoomScene();
    await refreshSelectedRoom();
    await refreshStatus();
  } catch (err) {
    console.error('[participant-traverse]', err);
    window.alert(`Portal traverse failed: ${err.message}`);
  } finally {
    state.movementActionBusy = false;
    renderMovementControls();
  }
}

async function sendParticipantHome() {
  if (!state.session || state.movementActionBusy) return;
  state.movementActionBusy = true;
  renderMovementControls();
  try {
    const landed = await runAgentCommand('go_home', { reason: 'manual' });
    const location = landed && landed.location && typeof landed.location === 'object'
      ? landed.location
      : {};
    const reported = location.position || (landed && landed.position);
    const hasPosition = Boolean(
      reported && [Number(reported.x), Number(reported.y), Number(reported.z)].every(Number.isFinite),
    );
    const transition = landed && landed.transition && typeof landed.transition === 'object'
      ? landed.transition
      : null;
    const transitionRoomId = typeof transition?.current_room_id === 'string'
      ? transition.current_room_id.trim()
      : '';
    const transitionChanged = Boolean(transition && transition.changed === true && transitionRoomId);
    const namedRoomId = typeof location.room_id === 'string' && location.room_id.length > 0
      ? location.room_id
      : '';
    const landedRoomId = transitionChanged ? transitionRoomId : namedRoomId;
    const previous = { ...(state.currentParticipantLocation || {}) };
    const previousRoomId = String(previous.room_id || previous.room?.room_id || '');
    const roomChanged = Boolean(landedRoomId && landedRoomId !== previousRoomId);
    if (roomChanged) delete previous.room;
    if (landedRoomId || hasPosition) {
      state.currentParticipantLocation = {
        ...previous,
        participant_id: state.participantId || state.session?.participant_id || '',
        identity_id: state.session?.identity_id || '',
        ...(landedRoomId ? { room_id: landedRoomId } : {}),
        ...(hasPosition ? { position: reported } : {}),
      };
    }
    if (roomChanged) {
      await refreshRooms(true);
      if (state.rooms.some((listed) => listed.room_id === landedRoomId)) {
        state.selectedRoomId = landedRoomId;
      }
    }
    renderRoomScene();
    await refreshSelectedRoom();
    await refreshStatus();
  } catch (err) {
    console.error('[participant-home]', err);
    window.alert(`Go home failed: ${err.message}`);
  } finally {
    state.movementActionBusy = false;
    renderMovementControls();
  }
}

async function deleteSelectedObject() {
  const objectId = state.selectedObjectId;
  if (!objectId || state.objectActionBusy) return;
  const object = (state.currentRoomObjects || []).find((item) => item.object_id === objectId);
  if (!object) return;
  const isOwner = object.owner_identity_id === state.session?.identity_id;
  const canRemove = isOwner || hasCapability('room.edit');
  if (!canRemove) {
    window.alert('You need object ownership or room-edit authority to remove this object from the room.');
    return;
  }
  const confirmed = window.confirm(
    isOwner
      ? `Pick up ${object.display_name || object.object_id} and return it to your inventory?`
      : `Return ${object.display_name || object.object_id} to the owner's inventory?`
  );
  if (!confirmed) return;
  state.objectActionBusy = true;
  renderRoomScene();
  renderObjectChannels();
  let removalSucceeded = false;
  try {
    if (isOwner) {
      await runAgentCommand('delete_object', { object_id: objectId });
    } else {
      await runAgentCommand('return_object_to_owner', { object_id: objectId });
    }
    removalSucceeded = true;
    state.selectedObjectId = null;
    state.currentObjectInspect = null;
    state.currentRoomObjects = (state.currentRoomObjects || []).filter((item) => item.object_id !== objectId);
    state.currentRoomPositions = (state.currentRoomPositions || []).filter(
      (item) => !(item.entity_kind === 'object' && item.entity_id === objectId)
    );
    renderRoomScene();
    renderObjectChannels();
    const refreshResults = await Promise.allSettled([refreshSelectedRoom(), refreshStatus()]);
    for (const result of refreshResults) {
      if (result.status === 'rejected') {
        console.warn('[object-delete-refresh]', result.reason);
      }
    }
  } catch (err) {
    console.error('[object-delete]', err);
    if (!removalSucceeded) {
      window.alert(`Object removal failed: ${err.message}`);
    }
  } finally {
    state.objectActionBusy = false;
    renderRoomScene();
    renderObjectChannels();
  }
}

async function poll() {
  if (!state.session) return;
  const deferRender = liveUiInteractionActive();
  await pingLightClient();
  await refreshStatus({ deferRender: deferRender || liveUiInteractionActive() });
  if (!state.session) return;
  await refreshRooms(false, { deferRender: deferRender || liveUiInteractionActive() });
  if (state.selectedRoomId) {
    await refreshSelectedRoom({ deferRender: deferRender || liveUiInteractionActive() });
  }
  if (!liveUiInteractionActive()) {
    flushDeferredLiveRender();
  }
}

// Messaging -----------------------------------------------------------------
async function sendSelectedRoomMessage(body) {
  const room = selectedRoom();
  if (!room || !body.trim()) return;
  if (isReadOnly()) return;
  const trimmedBody = body.trim();
  const sentAt = new Date().toISOString();
  const session = state.session || {};
  const participantId = session.participant_id || state.participantId || '';

  if (state.selectedDirectParticipantId) {
    const result = await runAgentCommand('send_direct_message', {
      room_id: room.room_id,
      recipient_participant_id: state.selectedDirectParticipantId,
      body: trimmedBody,
    });
    if (room.room_id === state.selectedRoomId) {
      state.currentRoomDirectMessages = (state.currentRoomDirectMessages || []).concat({
        message_id: result.message_id || `optimistic-dm-${Date.now()}`,
        room_id: room.room_id,
        sender_participant_id: participantId,
        recipient_participant_id: state.selectedDirectParticipantId,
        body_encrypted: trimmedBody,
        timestamp: sentAt,
        message_kind: 'chat',
        _optimistic: true,
      });
      renderMessages();
      renderComposer();
    }
  } else {
    const result = await runAgentCommand('send_room_message', {
      room_id: room.room_id,
      body: trimmedBody,
    });
    if (room.room_id === state.selectedRoomId) {
      state.currentRoomMessages = (state.currentRoomMessages || []).concat({
        message_id: result.message_id || `optimistic-room-${Date.now()}`,
        room_id: room.room_id,
        sender_participant_id: participantId,
        sender_display_name: identityDisplayName(session, 'You'),
        body: trimmedBody,
        timestamp: sentAt,
        message_kind: 'chat',
        is_system_authored: false,
        _optimistic: true,
      });
      renderMessages();
      renderComposer();
    }
  }
  Promise.allSettled([
    refreshSelectedRoomMessages(room.room_id, { paintImmediately: true }),
    refreshPendingCounts(room.room_id, { suppressStats: false }),
  ]).catch((err) => console.warn('[send-room-message-refresh]', err));
}

// Rendering -----------------------------------------------------------------
function renderRooms() {
  const el = document.getElementById('room-list');
  el.innerHTML = '';
  document.getElementById('room-count').textContent = state.rooms.length === 1 ? '1 room' : `${state.rooms.length} rooms`;
  for (const room of state.rooms) {
    const card = document.createElement('div');
    card.className = `room-card${room.room_id === state.selectedRoomId ? ' selected' : ''}`;

    const openButton = document.createElement('button');
    openButton.type = 'button';
    openButton.className = 'room-card-open';
    openButton.addEventListener('click', () => {
      openRoom(room.room_id).catch((err) => console.error('[openRoom]', err));
    });

    const title = document.createElement('div');
    title.className = 'room-card-title';
    title.textContent = roomDisplayTitle(room);

    const meta = document.createElement('div');
    meta.className = 'room-card-meta';
    meta.textContent = room.status && room.status !== 'active' ? String(room.status) : '';

    const unread = state.roomUnread.get(room.room_id) || 0;
    if (unread > 0) {
      const badge = document.createElement('span');
      badge.className = 'room-badge';
      badge.textContent = String(unread);
      meta.appendChild(document.createTextNode(' '));
      meta.appendChild(badge);
    }

    const pending = state.roomPendingCounts.get(room.room_id) || 0;
    if (pending > 0) {
      const badge = document.createElement('span');
      badge.className = 'room-badge';
      badge.textContent = String(pending);
      meta.appendChild(document.createTextNode(' '));
      meta.appendChild(badge);
    }

    openButton.append(title, meta);
    card.appendChild(openButton);
    if (canDeleteRoom(room)) {
      const deleteButton = document.createElement('button');
      deleteButton.type = 'button';
      deleteButton.className = 'room-card-delete';
      deleteButton.title = `Delete channel ${roomDisplayTitle(room)}`;
      deleteButton.textContent = '×';
      deleteButton.addEventListener('click', async (event) => {
        event.stopPropagation();
        if (!window.confirm(`Delete channel "${roomDisplayTitle(room)}"?`)) return;
        try {
          await deleteRoom(room.room_id);
        } catch (err) {
          console.error('[deleteRoom]', err);
          alert(explainClientError(err, 'Failed to delete channel'));
        }
      });
      card.appendChild(deleteButton);
    }
    el.appendChild(card);
  }
}

function renderHeader() {
  const room = selectedRoom();
  const node = state.manifest?.node || null;
  const nodeDisplayName = String(state.nodeRegistryRecord?.display_name || node?.display_name || '').trim() || 'Disconnected';
  const activeBadge = displayedBadgeSummary(state.session, state.session?.identity_id);
  const sessionName = identityDisplayName(state.session, state.displayName);
  const presence = state.presenceValidation;
  const confidence = presence?.confidence_state ? presenceConfidenceLabel(presence) : '';
  const witnessSummary = presence
    ? `${Number(presence.other_witness_count || 0)}/${Number(presence.other_visible_participant_count || 0)} witnesses`
    : '';
  document.getElementById('node-name').textContent = nodeDisplayName;
  document.getElementById('client-status').textContent = state.session
    ? `${activeBadge ? `${activeBadge} · ` : ''}${sessionName}${confidence ? ` · ${confidence}` : ''}`
    : 'No one is signed in';
  document.getElementById('logout-btn')?.classList.toggle('hidden', !state.session);
  document.getElementById('room-title').textContent = room ? roomDisplayTitle(room) : 'No room yet';
  const peopleHere = Array.isArray(state.currentRoomParticipants) ? state.currentRoomParticipants.length : 0;
  const standingHere = !!(room && state.joinedRooms.has(room.room_id));
  let roomMeta = 'Choose a room and stand in it.';
  if (room && standingHere) {
    roomMeta = peopleHere
      ? `You are here · ${peopleHere} ${peopleHere === 1 ? 'person' : 'people'}`
      : 'You are here.';
  } else if (room) {
    roomMeta = 'You are looking in.';
  }
  if (room && confidence) roomMeta += ` · ${confidence}`;
  if (room && witnessSummary) roomMeta += ` · ${witnessSummary}`;
  document.getElementById('room-meta').textContent = roomMeta;
  const joinBtn = document.getElementById('join-btn');
  if (joinBtn) {
    joinBtn.disabled = !room || standingHere;
    joinBtn.textContent = standingHere ? 'In the room' : 'Join';
  }
  document.querySelector('.room-scene-panel')?.classList.toggle('no-room', !room);
  renderNodeOwnerControls();
}

function renderNodeOwnerControls() {
  const el = document.getElementById('node-owner-controls');
  if (!el) return;
  const nodeId = String(state.nodeRegistryRecord?.node_id || '').trim();
  const ownerIdentityId = String(state.nodeRegistryRecord?.owner_identity_id || '').trim();
  const sessionIdentityId = String(state.session?.identity_id || '').trim();
  const activeElement = document.activeElement;
  const focusedInside = Boolean(activeElement && el.contains(activeElement));
  if (!nodeId || !ownerIdentityId || ownerIdentityId !== sessionIdentityId) {
    el.innerHTML = '';
    return;
  }
  if (focusedInside && activeElement instanceof HTMLInputElement) {
    state.nodeDisplayNameDraft = activeElement.value;
    return;
  }
  el.innerHTML = '';

  const row = document.createElement('div');
  row.className = 'control-row';

  const input = document.createElement('input');
  input.type = 'text';
  input.maxLength = 120;
  input.placeholder = 'Node display name';
  input.value = state.nodeDisplayNameDraft !== null
    ? String(state.nodeDisplayNameDraft || '')
    : String(state.nodeRegistryRecord?.display_name || '');
  input.addEventListener('input', () => {
    state.nodeDisplayNameDraft = input.value;
  });
  input.addEventListener('keydown', async (event) => {
    if (event.key === 'Enter') {
      event.preventDefault();
      await updateNodeDisplayName(input.value);
    }
  });
  row.appendChild(input);

  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'ghost-btn';
  button.textContent = state.nodeProfileBusy ? 'Saving...' : 'Rename';
  button.disabled = state.nodeProfileBusy;
  button.addEventListener('click', async () => {
    await updateNodeDisplayName(input.value);
  });
  row.appendChild(button);

  el.appendChild(row);
}

function renderTrustPanel() {
  const messageEl = document.getElementById('trust-message');
  const button = document.getElementById('trust-btn');
  if (!messageEl || !button) return;
  const trust = state.nodeTrust;
  if (!trust) {
    messageEl.textContent = 'Trust is unknown';
    button.textContent = 'Trust this place';
    button.disabled = true;
    return;
  }
  const reason = trust.trust_reason || 'unknown';
  messageEl.parentElement?.classList.toggle('hidden', !!(trust.trusted && reason === 'local_node'));
  if (trust.trusted) {
    messageEl.textContent = reason === 'local_node' ? 'On this machine' : 'You trust this place';
    button.textContent = state.trustLoading ? 'Working...' : 'Stop trusting';
    button.disabled = state.trustLoading || reason === 'local_node';
  } else {
    messageEl.textContent = 'You have not trusted this place yet.';
    button.textContent = state.trustLoading ? 'Working...' : 'Trust this place';
    button.disabled = state.trustLoading || !state.session;
  }
}

async function refreshTrustList() {
  try {
    const result = await runAgentCommand('trust_state');
    state.nodeTrust = result.trust || state.nodeTrust;
    state.trustList = result.trust_list || [];
    renderTrustList();
  } catch (err) {
    console.error('[trust-list]', err);
  }
}

function renderTrustList() {
  const el = document.getElementById('trust-list');
  if (!el) return;
  el.innerHTML = '';
  if (!state.trustList.length) {
    el.innerHTML = '<div class="empty-note">No nodes registered yet.</div>';
    return;
  }
  for (const entry of state.trustList) {
    const isCurrentNode = String(entry.node_url || '').trim() === String(state.nodeUrl || '').trim();
    const registryDisplayName = isCurrentNode
      ? String(state.nodeRegistryRecord?.display_name || '').trim()
      : '';
    const displayName = registryDisplayName
      || String(entry.display_name || entry.manifest?.node?.display_name || entry.node_url || '').trim();
    const card = document.createElement('div');
    card.className = `trust-card${entry.trusted ? '' : ' untrusted'}`;
    const label = document.createElement('div');
    const name = document.createElement('strong');
    name.textContent = displayName;
    const address = document.createElement('small');
    address.textContent = String(entry.node_url || '');
    label.append(name, document.createElement('br'), address);
    const action = document.createElement('button');
    action.type = 'button';
    action.textContent = entry.trusted ? 'Stop trusting' : 'Trust';
    action.disabled = entry.trusted && entry.trust_reason === 'local_node';
    action.addEventListener('click', async () => {
      try {
        const result = await runAgentCommand('set_node_trust', {
          trusted: !entry.trusted,
          reason: 'client_action',
        });
        state.nodeTrust = result.trust || state.nodeTrust;
        state.trustList = result.trust_list || state.trustList;
        await refreshStatus();
        renderTrustList();
      } catch (err) {
        console.error('[trust-card]', err);
      }
    });
    card.append(label, action);
    el.appendChild(card);
  }
}

async function toggleNodeTrust() {
  if (!state.nodeTrust) return;
  const shouldTrust = !state.nodeTrust.trusted;
  state.trustLoading = true;
  renderTrustPanel();
    try {
      const result = await runAgentCommand('set_node_trust', {
        trusted: shouldTrust,
        reason: shouldTrust ? 'manual_trust' : 'manual_untrust',
      });
      state.nodeTrust = result.trust || state.nodeTrust;
      state.trustList = result.trust_list || state.trustList;
      await refreshStatus();
      renderTrustList();
    } catch (err) {
      console.error('[trust]', err);
    } finally {
      state.trustLoading = false;
      renderTrustPanel();
  }
}

function renderParticipants(items) {
  const el = document.getElementById('participant-list');
  el.innerHTML = '';
  const moderationEnabled = hasModerationControls();
  const nodePresenceItems = Array.isArray(state.currentNodePresence?.items) ? state.currentNodePresence.items : [];
  const selectedRoomId = state.selectedRoomId || state.currentParticipantLocation?.room_id || '';
  const mergedItems = Array.isArray(items) ? [...items] : [];
  const existingParticipantIds = new Set(
    mergedItems.map((item) => String(item?.participant_id || '')).filter(Boolean),
  );
  for (const presenceItem of nodePresenceItems) {
    const participantId = String(presenceItem?.participant_id || '');
    if (!participantId || existingParticipantIds.has(participantId)) continue;
    const currentRoomId = String(presenceItem?.current_room_id || '');
    const isSelfPresence = String(presenceItem?.identity_id || '') === String(state.session?.identity_id || '');
    if (!isSelfPresence && currentRoomId && selectedRoomId && currentRoomId !== selectedRoomId) {
      continue;
    }
    mergedItems.push({
      participant_id: participantId,
      identity_id: String(presenceItem?.identity_id || ''),
      role_label: String(presenceItem?.display_name || presenceItem?.participant_id || ''),
      membership_state: 'connected',
      transport_kind: 'node_presence',
      visibility_policy: String(presenceItem?.visibility_policy || 'node_visible'),
      current_room_id: currentRoomId,
    });
    existingParticipantIds.add(participantId);
  }
  const grouped = new Map();
  for (const participant of mergedItems.filter(
    (item) => item.membership_state === 'connected' && item.transport_kind !== 'klaw_session'
  )) {
    const isSelf = participant.identity_id === state.session?.identity_id;
    const participantName = isSelf
      ? (identityDisplayName(state.session, state.displayName || participant.role_label || participant.participant_id))
      : (identityDisplayName(participant, participant.role_label || participant.participant_id));
    const groupKey = participant.identity_id || participantName;
    const existing = grouped.get(groupKey);
    if (!existing) {
      grouped.set(groupKey, { participant, count: 1 });
      continue;
    }
    const existingJoined = existing.participant.joined_at || '';
    const nextJoined = participant.joined_at || '';
    if (String(nextJoined).localeCompare(String(existingJoined)) >= 0) {
      existing.participant = participant;
    }
    existing.count += 1;
  }
  for (const { participant } of grouped.values()) {
    const isSelf = participant.identity_id === state.session?.identity_id;
    const isSelected = participant.participant_id === state.selectedDirectParticipantId;
    const participantName = isSelf
      ? (identityDisplayName(state.session, state.displayName || participant.role_label || participant.participant_id))
      : (identityDisplayName(participant, participant.role_label || participant.participant_id));
    const card = document.createElement('div');
    card.className = `participant-card${isSelf ? ' self' : ''}${isSelected ? ' selected' : ''}`;
    if (!isSelf) {
      card.title = isSelected ? 'Stop the private note' : 'Speak privately';
      const toggleDirect = () => {
        state.selectedDirectParticipantId = isSelected ? null : participant.participant_id;
        renderParticipants(mergedItems);
        renderMessages();
        renderModeration();
        renderComposer();
      };
      card.role = 'button';
      card.tabIndex = 0;
      card.addEventListener('click', toggleDirect);
      card.addEventListener('keydown', (event) => {
        if (event.key === 'Enter' || event.key === ' ') {
          event.preventDefault();
          toggleDirect();
        }
      });
    }

    appendTitleWithBadges(
      card,
      participantName,
      isSelf ? displayedBadges(state.session, state.session?.identity_id) : localBadgesForIdentity(participant.identity_id),
    );
    const title = card.lastElementChild;
    if (title) title.className = 'participant-title identity-title-row';

    const meta = document.createElement('div');
    meta.className = 'participant-meta';
    meta.textContent = isSelf
      ? 'You'
      : (isSelected ? 'A private note' : 'Here');

    card.append(meta);

    const presenceMatches = nodePresenceItems.filter((item) => {
      if (participant.participant_id && item.participant_id === participant.participant_id) return true;
      if (participant.identity_id && item.identity_id === participant.identity_id) return true;
      return false;
    });
    if (presenceMatches.length) {
      const presenceMeta = document.createElement('div');
      presenceMeta.className = 'participant-meta participant-presence-meta';
      const roomLabel = presenceMatches
        .map((item) => item.current_room_title || item.current_room_id || '')
        .filter(Boolean)
        .join(', ');
      const visibilityLabel = state.currentNodePresence?.viewer_visibility_mode === 'moderation' && roomLabel
        ? `node visible • ${roomLabel}`
        : 'node visible';
      presenceMeta.textContent = presenceMatches.length > 1
        ? `${visibilityLabel} • ${presenceMatches.length} node sessions`
        : visibilityLabel;
      card.append(presenceMeta);
    }

    if (!isSelf && moderationEnabled && participant.identity_id) {
      const speakMode = currentRoomPolicyMode('speak', 'identity', participant.identity_id);
      const actions = document.createElement('div');
      actions.className = 'object-action-row participant-actions';

      const muteButton = document.createElement('button');
      muteButton.type = 'button';
      muteButton.className = 'ghost-btn';
      muteButton.textContent = state.moderationActionBusy ? 'Working...' : 'Mute';
      muteButton.disabled = state.moderationActionBusy || speakMode === 'deny';
      muteButton.addEventListener('click', async (event) => {
        event.stopPropagation();
        await setRoomPolicyRule('speak', 'identity', participant.identity_id, 'deny', 'manual_mute');
        renderParticipants(mergedItems);
      });
      actions.appendChild(muteButton);

      const unmuteButton = document.createElement('button');
      unmuteButton.type = 'button';
      unmuteButton.className = 'ghost-btn';
      unmuteButton.textContent = state.moderationActionBusy ? 'Working...' : 'Unmute';
      unmuteButton.disabled = state.moderationActionBusy || speakMode === 'inherit';
      unmuteButton.addEventListener('click', async (event) => {
        event.stopPropagation();
        await setRoomPolicyRule('speak', 'identity', participant.identity_id, 'inherit', '');
        renderParticipants(mergedItems);
      });
      actions.appendChild(unmuteButton);

      const kickButton = document.createElement('button');
      kickButton.type = 'button';
      kickButton.className = 'ghost-btn';
      kickButton.textContent = state.moderationActionBusy ? 'Working...' : 'Kick';
      kickButton.disabled = state.moderationActionBusy;
      kickButton.addEventListener('click', async (event) => {
        event.stopPropagation();
        await kickRoomParticipant(participant.participant_id, 'manual_kick');
      });
      actions.appendChild(kickButton);

      const banButton = document.createElement('button');
      banButton.type = 'button';
      banButton.className = 'ghost-btn';
      banButton.textContent = state.moderationActionBusy ? 'Working...' : 'Ban';
      banButton.disabled = state.moderationActionBusy;
      banButton.addEventListener('click', async (event) => {
        event.stopPropagation();
        await banRoomIdentity(participant.identity_id, participant.participant_id, 'manual_ban');
      });
      actions.appendChild(banButton);

      card.appendChild(actions);
    }
    el.appendChild(card);
  }
}

function currentRoomPolicyMode(actionKey, targetKind, targetRef) {
  const items = state.currentRoomPolicies || [];
  const match = items.find((item) =>
    item.action_key === actionKey
    && item.target_kind === targetKind
    && item.target_ref === targetRef
  );
  return match?.access_mode || 'inherit';
}

function hasModerationControls() {
  return Boolean(selectedRoom() && state.nodeGovernance?.governing_group);
}

async function setRoomPolicyRule(actionKey, targetKind, targetRef, accessMode, reason = '') {
  if (!state.selectedRoomId || !actionKey || !targetKind || !targetRef || state.moderationActionBusy) {
    return;
  }
  state.moderationActionBusy = true;
  renderModeration();
  try {
    await runAgentCommand('set_room_policy_rule', {
      room_id: state.selectedRoomId,
      action_key: actionKey,
      target_kind: targetKind,
      target_ref: targetRef,
      access_mode: accessMode,
      reason,
    });
    await refreshRoomPolicies(state.selectedRoomId);
    renderModeration();
  } catch (err) {
    console.error('[room-policy]', err);
    window.alert(`Room moderation update failed: ${err.message}`);
  } finally {
    state.moderationActionBusy = false;
    renderModeration();
  }
}

async function kickRoomParticipant(targetParticipantId, reason = '') {
  if (!state.selectedRoomId || !targetParticipantId || state.moderationActionBusy) {
    return;
  }
  state.moderationActionBusy = true;
  renderModeration();
  renderParticipants(state.currentRoomParticipants || []);
  try {
    await runAgentCommand('kick_room_participant', {
      room_id: state.selectedRoomId,
      target_participant_id: targetParticipantId,
      reason,
    });
    if (state.selectedDirectParticipantId === targetParticipantId) {
      state.selectedDirectParticipantId = null;
    }
    await refreshSelectedRoom();
  } catch (err) {
    console.error('[room-kick]', err);
    window.alert(`Room kick failed: ${err.message}`);
  } finally {
    state.moderationActionBusy = false;
    renderModeration();
    renderParticipants(state.currentRoomParticipants || []);
  }
}

async function banRoomIdentity(targetIdentityId, targetParticipantId = null, reason = '') {
  if (!state.selectedRoomId || !targetIdentityId || state.moderationActionBusy) {
    return;
  }
  state.moderationActionBusy = true;
  renderModeration();
  renderParticipants(state.currentRoomParticipants || []);
  try {
    await runAgentCommand('ban_room_identity', {
      room_id: state.selectedRoomId,
      target_identity_id: targetIdentityId,
      target_participant_id: targetParticipantId,
      reason,
    });
    if (state.selectedDirectParticipantId === targetParticipantId) {
      state.selectedDirectParticipantId = null;
    }
    await refreshSelectedRoom();
  } catch (err) {
    console.error('[room-ban]', err);
    window.alert(`Room ban failed: ${err.message}`);
  } finally {
    state.moderationActionBusy = false;
    renderModeration();
    renderParticipants(state.currentRoomParticipants || []);
  }
}

function assignedPluginForSignal(signalName) {
  const items = state.currentRoomPluginAssignments || [];
  return items.find((item) => item.signal_name === signalName) || null;
}

function roomJoinRequestPlugins() {
  const items = state.pluginsList || [];
  return items.filter((item) => {
    if (item.status !== 'enabled') return false;
    const manifest = item.manifest || {};
    const metadata = manifest.metadata || {};
    const signals = Array.isArray(metadata.signal_subscriptions) ? metadata.signal_subscriptions : [];
    const runtime = item.plugin_runtime || {};
    return signals.includes('room.on_join_request') && runtime.execution_mode === 'subprocess_json_pipe';
  });
}

async function setRoomPluginAssignment(signalName, pluginId) {
  if (!state.selectedRoomId || !signalName || state.roomPluginAssignmentBusy) return;
  state.roomPluginAssignmentBusy = true;
  renderModeration();
  try {
    await runAgentCommand('set_room_plugin_assignment', {
      room_id: state.selectedRoomId,
      signal_name: signalName,
      plugin_id: pluginId || null,
    });
    await refreshRoomPluginAssignments(state.selectedRoomId);
    renderModeration();
  } catch (err) {
    console.error('[room-plugin-assignment]', err);
    window.alert(`Room plugin assignment failed: ${err.message}`);
  } finally {
    state.roomPluginAssignmentBusy = false;
    renderModeration();
  }
}

function renderModeration() {
  const el = document.getElementById('moderation-list');
  if (!el) return;
  el.innerHTML = '';

  const room = selectedRoom();
  if (!room) {
    el.innerHTML = '<div class="empty-note">Select a room to manage join and speak policy.</div>';
    return;
  }

  const governance = state.nodeGovernance || null;
  const governingGroup = governance?.governing_group || null;
  if (!governingGroup) {
    el.innerHTML = '<div class="empty-note">Set a governing group before sharing moderation controls.</div>';
    return;
  }

  const summary = document.createElement('div');
  summary.className = 'plugin-card';
  const title = document.createElement('div');
  title.className = 'plugin-title';
  title.textContent = 'Room policy';
  const meta = document.createElement('div');
  meta.className = 'plugin-meta';
  meta.textContent = `${room.title || room.room_id} • governed by ${governingGroup.display_name}`;
  summary.append(title, meta);
  el.appendChild(summary);

  const admissionCard = document.createElement('div');
  admissionCard.className = 'plugin-card';
  const admissionTitle = document.createElement('div');
  admissionTitle.className = 'plugin-title';
  admissionTitle.textContent = 'Room Admission Plugin';
  const admissionMeta = document.createElement('div');
  admissionMeta.className = 'plugin-meta';
  const assignedJoinPlugin = assignedPluginForSignal('room.on_join_request');
  admissionMeta.textContent = assignedJoinPlugin
    ? `${assignedJoinPlugin.plugin_display_name || assignedJoinPlugin.plugin_id} handles room admission`
    : 'No plugin assigned. Pending join requests will remain pending.';
  admissionCard.append(admissionTitle, admissionMeta);

  const assignmentRow = document.createElement('div');
  assignmentRow.className = 'object-action-row';
  const assignmentLabel = document.createElement('div');
  assignmentLabel.className = 'object-action-label';
  assignmentLabel.textContent = 'Admission';
  assignmentRow.appendChild(assignmentLabel);

  const assignmentSelect = document.createElement('select');
  assignmentSelect.className = 'object-action-select';
  assignmentSelect.disabled = state.roomPluginAssignmentBusy;
  const emptyOption = document.createElement('option');
  emptyOption.value = '';
  emptyOption.textContent = 'No assigned plugin';
  assignmentSelect.appendChild(emptyOption);
  for (const plugin of roomJoinRequestPlugins()) {
    const option = document.createElement('option');
    option.value = plugin.plugin_id;
    option.textContent = plugin.manifest?.display_name || plugin.plugin_id;
    assignmentSelect.appendChild(option);
  }
  assignmentSelect.value = assignedJoinPlugin?.plugin_id || '';
  assignmentSelect.addEventListener('change', async () => {
    await setRoomPluginAssignment('room.on_join_request', assignmentSelect.value || null);
  });
  assignmentRow.appendChild(assignmentSelect);

  const clearAssignment = document.createElement('button');
  clearAssignment.type = 'button';
  clearAssignment.className = 'ghost-btn';
  clearAssignment.textContent = state.roomPluginAssignmentBusy ? 'Working...' : 'Clear';
  clearAssignment.disabled = state.roomPluginAssignmentBusy || !assignedJoinPlugin;
  clearAssignment.addEventListener('click', async () => {
    await setRoomPluginAssignment('room.on_join_request', null);
  });
  assignmentRow.appendChild(clearAssignment);
  admissionCard.appendChild(assignmentRow);

  if (!roomJoinRequestPlugins().length) {
    const empty = document.createElement('div');
    empty.className = 'empty-note';
    empty.textContent = 'Enable an executable admission plugin that declares room.on_join_request to assign it here.';
    admissionCard.appendChild(empty);
  }
  el.appendChild(admissionCard);

  const selectedParticipant = selectedDirectParticipant();
  if (selectedParticipant && selectedParticipant.identity_id) {
    const participantCard = document.createElement('div');
    participantCard.className = 'plugin-card';
    const participantTitle = document.createElement('div');
    participantTitle.className = 'plugin-title';
    participantTitle.textContent = `Selected participant: ${selectedParticipant.role_label || selectedParticipant.identity_id}`;
    const participantMeta = document.createElement('div');
    participantMeta.className = 'plugin-meta';
    participantMeta.textContent = `${selectedParticipant.identity_id} • ${selectedParticipant.transport_kind || 'unknown'}`;
    participantCard.append(participantTitle, participantMeta);

    const muteMode = currentRoomPolicyMode('speak', 'identity', selectedParticipant.identity_id);
    const muteRow = document.createElement('div');
    muteRow.className = 'object-action-row';
    const muteLabel = document.createElement('div');
    muteLabel.className = 'object-action-label';
    muteLabel.textContent = `Speak policy • ${muteMode}`;
    muteRow.appendChild(muteLabel);
    for (const [label, mode] of [['Unmute', 'inherit'], ['Mute', 'deny']]) {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = mode === 'deny' ? 'primary-btn' : 'ghost-btn';
      button.textContent = state.moderationActionBusy ? 'Working...' : label;
      button.disabled = state.moderationActionBusy || muteMode === mode;
      button.addEventListener('click', async () => {
        await setRoomPolicyRule('speak', 'identity', selectedParticipant.identity_id, mode, label === 'Mute' ? 'manual_mute' : '');
      });
      muteRow.appendChild(button);
    }
    participantCard.appendChild(muteRow);

    const joinMode = currentRoomPolicyMode('join', 'identity', selectedParticipant.identity_id);
    const joinRow = document.createElement('div');
    joinRow.className = 'object-action-row';
    const joinLabel = document.createElement('div');
    joinLabel.className = 'object-action-label';
    joinLabel.textContent = `Join policy • ${joinMode}`;
    joinRow.appendChild(joinLabel);
    for (const [label, mode] of [['Allow', 'inherit'], ['Block rejoin', 'deny']]) {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = mode === 'deny' ? 'primary-btn' : 'ghost-btn';
      button.textContent = state.moderationActionBusy ? 'Working...' : label;
      button.disabled = state.moderationActionBusy || joinMode === mode;
      button.addEventListener('click', async () => {
        await setRoomPolicyRule('join', 'identity', selectedParticipant.identity_id, mode, mode === 'deny' ? 'manual_block_rejoin' : '');
      });
      joinRow.appendChild(button);
    }
    participantCard.appendChild(joinRow);

    const kickRow = document.createElement('div');
    kickRow.className = 'object-action-row';
    const kickLabel = document.createElement('div');
    kickLabel.className = 'object-action-label';
    kickLabel.textContent = 'Presence';
    kickRow.appendChild(kickLabel);
    const kickButton = document.createElement('button');
    kickButton.type = 'button';
    kickButton.className = 'ghost-btn';
    kickButton.textContent = state.moderationActionBusy ? 'Working...' : 'Kick now';
    kickButton.disabled = state.moderationActionBusy;
    kickButton.addEventListener('click', async () => {
      await kickRoomParticipant(selectedParticipant.participant_id, 'manual_kick');
    });
    kickRow.appendChild(kickButton);
    const banButton = document.createElement('button');
    banButton.type = 'button';
    banButton.className = 'ghost-btn';
    banButton.textContent = state.moderationActionBusy ? 'Working...' : 'Ban + kick';
    banButton.disabled = state.moderationActionBusy;
    banButton.addEventListener('click', async () => {
      await banRoomIdentity(selectedParticipant.identity_id, selectedParticipant.participant_id, 'manual_ban');
    });
    kickRow.appendChild(banButton);
    participantCard.appendChild(kickRow);
    el.appendChild(participantCard);
  }

  const roles = Array.isArray(governingGroup.roles) ? governingGroup.roles : [];
  const actionLabels = {
    join: 'Join access',
    speak: 'Speak access',
  };
  for (const actionKey of ['join', 'speak']) {
    const card = document.createElement('div');
    card.className = 'plugin-card';
    const cardTitle = document.createElement('div');
    cardTitle.className = 'plugin-title';
    cardTitle.textContent = actionLabels[actionKey];
    card.appendChild(cardTitle);

    if (!roles.length) {
      const empty = document.createElement('div');
      empty.className = 'empty-note';
      empty.textContent = 'No roles in governing group yet.';
      card.appendChild(empty);
      el.appendChild(card);
      continue;
    }

    const groupRow = document.createElement('div');
    groupRow.className = 'object-action-row';
    const groupLabel = document.createElement('div');
    groupLabel.className = 'object-action-label';
    const groupMode = currentRoomPolicyMode(actionKey, 'group', governingGroup.group_id);
    groupLabel.textContent = `${governingGroup.display_name} • ${groupMode}`;
    groupRow.appendChild(groupLabel);
    for (const [buttonLabel, mode] of [['Inherit', 'inherit'], ['Allow', 'allow'], ['Deny', 'deny']]) {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = mode === 'allow' ? 'primary-btn' : 'ghost-btn';
      button.textContent = state.moderationActionBusy ? 'Working...' : buttonLabel;
      button.disabled = state.moderationActionBusy || groupMode === mode;
      button.addEventListener('click', async () => {
        await setRoomPolicyRule(actionKey, 'group', governingGroup.group_id, mode, '');
      });
      groupRow.appendChild(button);
    }
    card.appendChild(groupRow);

    for (const role of roles) {
      const row = document.createElement('div');
      row.className = 'object-action-row';
      const label = document.createElement('div');
      label.className = 'object-action-label';
      const currentMode = currentRoomPolicyMode(actionKey, 'role', role.role_id);
      label.textContent = `${role.display_name}${role.title ? ` • ${role.title}` : ''} • ${currentMode}`;
      row.appendChild(label);
      for (const [buttonLabel, mode] of [['Inherit', 'inherit'], ['Allow', 'allow'], ['Deny', 'deny']]) {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = mode === 'allow' ? 'primary-btn' : 'ghost-btn';
        button.textContent = state.moderationActionBusy ? 'Working...' : buttonLabel;
        button.disabled = state.moderationActionBusy || currentMode === mode;
        button.addEventListener('click', async () => {
          await setRoomPolicyRule(actionKey, 'role', role.role_id, mode, '');
        });
        row.appendChild(button);
      }
      card.appendChild(row);
    }
    el.appendChild(card);
  }

  if (Array.isArray(state.currentRoomPolicies) && state.currentRoomPolicies.length) {
    const rulesCard = document.createElement('div');
    rulesCard.className = 'plugin-card';
    const rulesTitle = document.createElement('div');
    rulesTitle.className = 'plugin-title';
    rulesTitle.textContent = 'Active rules';
    rulesCard.appendChild(rulesTitle);
    for (const rule of state.currentRoomPolicies) {
      const row = document.createElement('div');
      row.className = 'object-action-row';
      const item = document.createElement('div');
      item.className = 'object-action-label';
      item.textContent = formatRoomPolicyRule(rule);
      row.appendChild(item);
      const clear = document.createElement('button');
      clear.type = 'button';
      clear.className = 'ghost-btn';
      clear.textContent = state.moderationActionBusy ? 'Working...' : 'Clear';
      clear.disabled = state.moderationActionBusy;
      clear.addEventListener('click', async () => {
        await setRoomPolicyRule(rule.action_key, rule.target_kind, rule.target_ref, 'inherit', '');
      });
      row.appendChild(clear);
      rulesCard.appendChild(row);
    }
    el.appendChild(rulesCard);
  }
}

function renderMessages() {
  const el = document.getElementById('message-list');
  if (!el) return;
  if (_livePointerDown || documentSelectionActive()) {
    markDeferredLiveRender();
    return;
  }
  const nearBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
  const prevTop = el.scrollTop;
  const roomMessages = state.currentRoomMessages || [];
  const directMessages = state.currentRoomDirectMessages || [];
  const mine = state.session?.participant_id;
  const directTarget = state.selectedDirectParticipantId;
  const items = roomMessages
    .filter((msg) => msg.message_kind === 'chat' || msg.message_kind === 'artifact')
    .map((msg) => ({ ...msg, _stream: 'room', _sort_key: msg.timestamp || '' }))
    .concat(
      directMessages
        .filter((msg) => {
          if (!mine || !directTarget) return false;
          return (
            (msg.sender_participant_id === mine && msg.recipient_participant_id === directTarget) ||
            (msg.sender_participant_id === directTarget && msg.recipient_participant_id === mine)
          );
        })
        .map((msg) => ({ ...msg, _stream: 'dm', _sort_key: msg.timestamp || '' }))
    )
    .sort((a, b) => String(a._sort_key).localeCompare(String(b._sort_key)));
  const scopeKey = `${state.selectedRoomId || ''}|${directTarget || ''}`;
  if (!state.selectedRoomId) {
    _renderedMessageScope = '';
    _renderedMessageNodes.clear();
    el.innerHTML = '';
    return;
  }
  if (!items.length) {
    if (_renderedMessageScope !== scopeKey || _renderedMessageNodes.size === 0) {
      _renderedMessageScope = scopeKey;
      _renderedMessageNodes.clear();
      el.innerHTML = '<div class="empty-note">The room is quiet.</div>';
    }
    return;
  }
  if (_renderedMessageScope !== scopeKey || _renderedMessageNodes.size === 0) {
    _renderedMessageScope = scopeKey;
    _renderedMessageNodes.clear();
    el.innerHTML = '';
  }
  let appended = 0;
  try {
    for (let idx = 0; idx < items.length; idx += 1) {
      const msg = items[idx];
      const msgKey = msg.message_id
        ? `${msg._stream}:id:${msg.message_id}`
        : `${msg._stream}:${msg.sender_participant_id || ''}:${msg.timestamp || ''}:${msg.body || msg.body_encrypted || ''}:${idx}`;
      if (_renderedMessageNodes.has(msgKey)) continue;
      const fromMe = !!(mine && msg.sender_participant_id === mine);
      const item = document.createElement('div');
      item.className = `message-item${msg.is_system_authored ? ' system' : ''}${msg._stream === 'dm' ? ' dm' : ''}${fromMe ? ' mine' : ''}`;

      const head = document.createElement('div');
      head.className = 'message-head';
      const sender = msg._stream === 'dm'
        ? (fromMe ? 'You' : 'Private')
        : (msg.is_system_authored ? '' : (fromMe ? 'You' : msg.sender_display_name));
      const when = formatTime(msg.timestamp);
      head.textContent = sender ? `${sender} · ${when}` : when;

      const body = document.createElement('div');
      body.className = 'message-body';
      body.textContent = msg._stream === 'dm' ? (msg.body_encrypted || '') : (msg.body || '');

      item.append(head, body);
      _renderedMessageNodes.set(msgKey, item);
      el.appendChild(item);
      appended += 1;
    }
  } catch (err) {
    console.error('[renderMessages]', err);
    const fallback = document.createElement('div');
    fallback.className = 'message-item system';
    const head = document.createElement('div');
    head.className = 'message-head';
    head.textContent = 'History fallback';
    const body = document.createElement('div');
    body.className = 'message-body';
    body.textContent = `Unable to render one or more cached messages, but ${items.length} item(s) are loaded for this channel.`;
    fallback.append(head, body);
    el.appendChild(fallback);
  }
  if (appended > 0) {
    if (nearBottom) {
      el.scrollTop = el.scrollHeight;
    } else {
      el.scrollTop = prevTop;
    }
  }
}

function sceneClassForObject(object, position) {
  const metadata = object.metadata || {};
  const kind = object.object_kind || '';
  const classes = ['scene-marker', kind];
  if (object.owner_identity_id === state.session?.identity_id) {
    classes.push('self');
  } else {
    classes.push('foreign');
  }
  if (kind === 'signal_lamp' || metadata.plugin_id === 'signal_lamp_starter') {
    const lamp = latestChannelForObject(object.object_id, 'lamp_state');
    const color = String(lamp?.latest_payload?.color || object.state?.color || 'amber').toLowerCase();
    classes.push('signal_lamp');
    classes.push(`signal-lamp-${color}`);
    if (lamp?.faulted) classes.push('faulted');
  }
  if (kind === 'door_console' || metadata.plugin_id === 'door_console_starter') {
    classes.push('door_console');
    const health = latestChannelForObject(object.object_id, 'health');
    if (health?.faulted || health?.latest_payload?.state === 'fault') classes.push('faulted');
  }
  if (kind === 'moving_beacon' || metadata.plugin_id === 'moving_beacon_starter') {
    classes.push('moving_beacon');
  }
  if (state.selectedObjectId && object.object_id === state.selectedObjectId) {
    classes.push('selected');
  }
  if (position && (Number(position.vx || 0) !== 0 || Number(position.vy || 0) !== 0 || Number(position.vz || 0) !== 0)) {
    classes.push('moving');
  }
  return classes.join(' ');
}

function renderRoomScene() {
  const el = document.getElementById('room-scene');
  const meta = document.getElementById('room-scene-meta');
  if (!el || !meta) return;
  el.innerHTML = '';
  meta.textContent = '';
  const room = selectedRoom();
  if (!room) {
    el.innerHTML = '<div class="room-scene-empty">Select a room to view shared object positions.</div>';
    return;
  }
  const sceneRoom = sceneReferenceRoom() || room;

  const objects = state.currentRoomObjects || [];
  const positioned = [];
  const unplaced = [];
  for (const object of objects) {
    const position = latestPositionForObject(object.object_id);
    if (position && Number.isFinite(Number(position.x)) && Number.isFinite(Number(position.y))) {
      positioned.push({ object, position });
    } else {
      unplaced.push(object);
    }
  }

  const currentLocation = state.currentParticipantLocation;
  const currentRoomId = currentLocation?.room_id || currentLocation?.room?.room_id || null;
  const currentRoom = currentLocation?.room || null;
  let selfPosition = null;
  if (currentRoomId && currentRoomId === room.room_id) {
    const explicitPosition = currentLocation?.position;
    if (explicitPosition && [Number(explicitPosition.x), Number(explicitPosition.y), Number(explicitPosition.z)].every(Number.isFinite)) {
      selfPosition = {
        x: Number(explicitPosition.x),
        y: Number(explicitPosition.y),
        z: Number(explicitPosition.z),
      };
    } else {
      selfPosition = roomCenter(currentRoom || room);
    }
  }

  if (!positioned.length && !selfPosition) {
    el.innerHTML = '<div class="room-scene-empty">No positioned objects yet. Enable positions and create a Moving Beacon.</div>';
  } else {
    if (selfPosition) {
      const selfMarker = document.createElement('div');
      selfMarker.className = 'scene-marker self participant-self';
      const placement = sceneWorldPointToPercent(sceneRoom, selfPosition.x, selfPosition.y);
      selfMarker.style.left = placement.left;
      selfMarker.style.top = placement.top;

      const selfVisual = document.createElement('div');
      selfVisual.className = 'scene-marker-visual';

      const selfLabel = document.createElement('div');
      selfLabel.className = 'scene-marker-label';
      selfLabel.textContent = 'You';

      const selfMeta = document.createElement('div');
      selfMeta.className = 'scene-marker-meta';
      selfMeta.textContent = `(${Number(selfPosition.x || 0).toFixed(1)}, ${Number(selfPosition.y || 0).toFixed(1)})`;

      selfMarker.append(selfVisual, selfLabel, selfMeta);
      el.appendChild(selfMarker);
    }

    for (const entry of positioned) {
      const marker = document.createElement('div');
      marker.className = sceneClassForObject(entry.object, entry.position);
      const placement = sceneWorldPointToPercent(sceneRoom, entry.position.x, entry.position.y);
      marker.style.left = placement.left;
      marker.style.top = placement.top;

      const visual = document.createElement('div');
      visual.className = 'scene-marker-visual';

      const label = document.createElement('div');
      label.className = 'scene-marker-label';
      label.textContent = entry.object.display_name || entry.object.object_id;

      const positionMeta = document.createElement('div');
      positionMeta.className = 'scene-marker-meta';
      positionMeta.textContent = `(${Number(entry.position.x || 0).toFixed(1)}, ${Number(entry.position.y || 0).toFixed(1)})`;

      if (canManageObjectInRoom(entry.object)) {
        const removeBtn = document.createElement('button');
        removeBtn.type = 'button';
        removeBtn.className = 'scene-object-remove';
        removeBtn.textContent = '×';
        removeBtn.title = entry.object.owner_identity_id === state.session?.identity_id
          ? 'Pick up object'
          : 'Return object to owner';
        removeBtn.addEventListener('pointerdown', (event) => {
          event.preventDefault();
          event.stopPropagation();
        });
        removeBtn.addEventListener('click', (event) => {
          event.preventDefault();
          event.stopPropagation();
          state.selectedObjectId = entry.object.object_id;
          deleteSelectedObject().catch((err) => console.error('[object-delete]', err));
        });
        marker.appendChild(removeBtn);
      }

      marker.append(visual, label, positionMeta);
      marker.role = 'button';
      marker.tabIndex = 0;
      marker.addEventListener('click', () => selectObject(entry.object.object_id));
      marker.addEventListener('pointerdown', (event) => beginSceneDrag(event, entry.object, entry.position, marker));
      marker.addEventListener('keydown', (event) => {
        if (event.key === 'Enter' || event.key === ' ') {
          event.preventDefault();
          selectObject(entry.object.object_id);
        }
      });
      el.appendChild(marker);
    }
  }

  if (unplaced.length) {
    const tray = document.createElement('div');
    tray.className = 'room-scene-unplaced';
    const trayLabel = document.createElement('span');
    trayLabel.textContent = 'Unplaced:';
    tray.appendChild(trayLabel);
    for (const object of unplaced) {
      const pill = document.createElement('div');
      pill.className = 'scene-unplaced-pill';
      const text = document.createElement('span');
      text.textContent = object.display_name || object.object_id;
      pill.appendChild(text);
      pill.role = 'button';
      pill.tabIndex = 0;
      pill.addEventListener('click', () => {
        const xRaw = window.prompt('Place X coordinate', '0');
        if (xRaw === null) return;
        const yRaw = window.prompt('Place Y coordinate', '0');
        if (yRaw === null) return;
        const x = Number(xRaw);
        const y = Number(yRaw);
        if (!Number.isFinite(x) || !Number.isFinite(y)) {
          window.alert('Placement requires numeric x and y coordinates.');
          return;
        }
        placeObjectAt(object.object_id, x, y).catch((err) => console.error('[object-place]', err));
      });
      if (canManageObjectInRoom(object)) {
        const removeBtn = document.createElement('button');
        removeBtn.type = 'button';
        removeBtn.className = 'scene-object-remove scene-object-remove--inline';
        removeBtn.textContent = '×';
        removeBtn.title = object.owner_identity_id === state.session?.identity_id
          ? 'Pick up object'
          : 'Return object to owner';
        removeBtn.addEventListener('pointerdown', (event) => {
          event.preventDefault();
          event.stopPropagation();
        });
        removeBtn.addEventListener('click', (event) => {
          event.preventDefault();
          event.stopPropagation();
          state.selectedObjectId = object.object_id;
          deleteSelectedObject().catch((err) => console.error('[object-delete]', err));
        });
        pill.appendChild(removeBtn);
      }
      tray.appendChild(pill);
    }
    el.appendChild(tray);
  }

  meta.textContent = [
    selfPosition ? 'you visible' : 'you hidden',
    `${positioned.length} positioned`,
    `${unplaced.length} unplaced`,
    `bounds x:${Number(sceneRoom.min_x).toFixed(1)}..${Number(sceneRoom.max_x).toFixed(1)} y:${Number(sceneRoom.min_y).toFixed(1)}..${Number(sceneRoom.max_y).toFixed(1)}`,
  ].join(' • ');
}

function renderMovementControls() {
  const el = document.getElementById('participant-movement-controls');
  if (!el) return;
  el.innerHTML = '';
  const room = selectedRoom();
  if (!state.session || !room) {
    el.innerHTML = '<div class="movement-controls-empty">Select a room to move around it.</div>';
    return;
  }

  const header = document.createElement('div');
  header.className = 'movement-controls-meta';
  header.textContent = state.movementActionBusy
    ? 'Moving...'
    : 'Movement controls';

  const cluster = document.createElement('div');
  cluster.className = 'movement-controls-grid';

  const makeButton = (label, title, onClick, extraClass = '') => {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = `ghost-btn movement-btn${extraClass ? ` ${extraClass}` : ''}`;
    btn.textContent = label;
    btn.title = title;
    btn.disabled = state.movementActionBusy;
    btn.addEventListener('click', onClick);
    return btn;
  };

  cluster.append(
    document.createElement('span'),
    makeButton('↑', 'Move north (+Y)', () => { moveParticipantDelta(0, 1, 0).catch((err) => console.error('[participant-move]', err)); }),
    makeButton('+Z', 'Move up', () => { moveParticipantDelta(0, 0, 1).catch((err) => console.error('[participant-move]', err)); }),
    makeButton('←', 'Move west (-X)', () => { moveParticipantDelta(-1, 0, 0).catch((err) => console.error('[participant-move]', err)); }),
    makeButton('Home', 'Go home now', () => { sendParticipantHome().catch((err) => console.error('[participant-home]', err)); }, 'movement-btn-home'),
    makeButton('→', 'Move east (+X)', () => { moveParticipantDelta(1, 0, 0).catch((err) => console.error('[participant-move]', err)); }),
    document.createElement('span'),
    makeButton('↓', 'Move south (-Y)', () => { moveParticipantDelta(0, -1, 0).catch((err) => console.error('[participant-move]', err)); }),
    makeButton('-Z', 'Move down', () => { moveParticipantDelta(0, 0, -1).catch((err) => console.error('[participant-move]', err)); }),
  );

  const note = document.createElement('div');
  note.className = 'movement-controls-meta';
  note.textContent = 'Moves 1 meter at a time.';

  const portalRow = document.createElement('div');
  portalRow.className = 'movement-controls-grid';
  for (const part of currentRoomPortalParts()) {
    const label = String(part.display_label || '').trim() || 'Traverse';
    portalRow.append(
      makeButton(label, 'Traverse this portal', () => {
        traversePortal(part.portal_id).catch((err) => console.error('[participant-traverse]', err));
      }),
    );
  }

  el.append(header, cluster, note);
  if (portalRow.childElementCount) el.append(portalRow);
}

function renderObjectChannels() {
  const el = document.getElementById('object-channel-list');
  const controls = document.getElementById('object-channel-controls');
  if (!el) return;
  el.innerHTML = '';
  if (controls) {
    controls.innerHTML = '';
  }
  const room = selectedRoom();
  if (!room) {
    el.innerHTML = '<div class="empty-note">Select a room to inspect object channels.</div>';
    return;
  }
  if (!state.subscriptions.has('objects')) {
    el.innerHTML = '<div class="empty-note">Enable the objects feature to view telemetry and fault state.</div>';
    return;
  }
  if (controls) {
    const actionRow = document.createElement('div');
    actionRow.className = 'object-control-row';

    const createLampBtn = document.createElement('button');
    createLampBtn.type = 'button';
    createLampBtn.className = 'ghost-btn';
    createLampBtn.textContent = state.objectActionBusy ? 'Working...' : 'Create Signal Lamp';
    createLampBtn.disabled = state.objectActionBusy || isReadOnly();
    createLampBtn.addEventListener('click', () => {
      createSignalLamp().catch((err) => console.error('[signal-lamp-create]', err));
    });

    const createDoorBtn = document.createElement('button');
    createDoorBtn.type = 'button';
    createDoorBtn.className = 'ghost-btn';
    createDoorBtn.textContent = state.objectActionBusy ? 'Working...' : 'Create Door Console';
    createDoorBtn.disabled = state.objectActionBusy || isReadOnly();
    createDoorBtn.addEventListener('click', () => {
      createDoorConsole().catch((err) => console.error('[door-console-create]', err));
    });

    const createBeaconBtn = document.createElement('button');
    createBeaconBtn.type = 'button';
    createBeaconBtn.className = 'ghost-btn';
    createBeaconBtn.textContent = state.objectActionBusy ? 'Working...' : 'Create Moving Beacon';
    createBeaconBtn.disabled = state.objectActionBusy || isReadOnly();
    createBeaconBtn.addEventListener('click', () => {
      createMovingBeacon().catch((err) => console.error('[moving-beacon-create]', err));
    });

    const meta = document.createElement('div');
    meta.className = 'object-control-meta';
    meta.textContent = [
      `${currentSignalLampObjects().length} signal lamps`,
      `${currentDoorConsoleObjects().length} door consoles`,
      `${currentMovingBeaconObjects().length} moving beacons`,
    ].join(' • ');

    actionRow.append(createLampBtn, createDoorBtn, createBeaconBtn, meta);
    controls.appendChild(actionRow);

    if (state.selectedObjectId) {
      const selected = (state.currentRoomObjects || []).find((item) => item.object_id === state.selectedObjectId);
      const selectedOwned = Boolean(selected && selected.owner_identity_id === state.session?.identity_id);
      const inspected = state.currentObjectInspect && state.currentObjectInspect.object_id === state.selectedObjectId
        ? state.currentObjectInspect
        : null;
      const selectedRow = document.createElement('div');
      selectedRow.className = 'object-control-row';
      const selectedManageable = Boolean(selected && (selectedOwned || hasCapability('room.edit')));

      const selectedMeta = document.createElement('div');
      selectedMeta.className = 'object-control-meta';
      if (selected) {
        const ownership = selectedOwned ? 'owned' : 'foreign';
        selectedMeta.textContent = `Selected: ${selected.display_name || selected.object_id} • ${selected.object_kind} • ${ownership}`;
      } else {
        selectedMeta.textContent = `Selected: ${state.selectedObjectId}`;
      }

      const deleteBtn = document.createElement('button');
      deleteBtn.type = 'button';
      deleteBtn.className = 'ghost-btn';
      deleteBtn.textContent = selectedOwned ? 'Pick Up Selected' : 'Return Selected';
      deleteBtn.disabled = state.objectActionBusy || !selected || !selectedManageable;
      deleteBtn.title = selected && !selectedManageable
        ? 'You need object ownership or room-edit authority to remove this object from the room.'
        : '';
      deleteBtn.addEventListener('click', () => {
        deleteSelectedObject().catch((err) => console.error('[object-delete]', err));
      });

      selectedRow.append(selectedMeta, deleteBtn);
      controls.appendChild(selectedRow);

      if (selected && !selectedOwned) {
        const ownershipNote = document.createElement('div');
        ownershipNote.className = 'object-control-meta';
        ownershipNote.textContent = selectedManageable
          ? 'Foreign object. Removing it will return it to the owner inventory.'
          : 'Foreign object. You need room-edit authority to remove it from this room.';
        controls.appendChild(ownershipNote);
      }

      if (inspected) {
        const schemaMeta = document.createElement('div');
        schemaMeta.className = 'object-control-meta';
        const actionCount = Array.isArray(inspected.control_surface?.actions) ? inspected.control_surface.actions.length : 0;
        const channels = Array.isArray(inspected.known_channels) && inspected.known_channels.length
          ? inspected.known_channels.join(', ')
          : 'none';
        schemaMeta.textContent = `Inspect schema: ${inspected.control_surface?.schema_id || 'unknown'} • ${actionCount} actions • channels: ${channels}`;
        controls.appendChild(schemaMeta);

        const fieldMeta = document.createElement('div');
        fieldMeta.className = 'object-control-meta';
        fieldMeta.textContent = [
          `${(inspected.state_fields || []).length} state fields`,
          `${(inspected.position_fields || []).length} position fields`,
          `${(inspected.channel_fields || []).length} channel payloads`,
          `${(inspected.metadata_fields || []).length} visible metadata fields`,
        ].join(' • ');
        controls.appendChild(fieldMeta);

        for (const field of [
          ...(inspected.state_fields || []),
          ...(inspected.position_fields || []),
          ...(inspected.channel_fields || []),
        ]) {
          const fieldMetaRow = document.createElement('div');
          fieldMetaRow.className = 'object-control-meta';
          fieldMetaRow.textContent = `${field.source}.${field.name} • ${field.type} • ${field.visibility} • ${formatValueSummary(field.value)}`;
          controls.appendChild(fieldMetaRow);
        }

        for (const action of (inspected.control_surface?.actions || [])) {
          const actionMeta = document.createElement('div');
          actionMeta.className = 'object-control-meta';
          const presetLabels = Array.isArray(action.ui_hints?.presets) && action.ui_hints.presets.length
            ? ` presets: ${action.ui_hints.presets.map((item) => item.label).join(', ')}`
            : '';
          const parameterLabels = Array.isArray(action.parameters) && action.parameters.length
            ? ` params: ${action.parameters.map((param) => param.name).join(', ')}`
            : '';
          const availabilityMode = action.availability?.mode || 'private';
          actionMeta.textContent = `${action.label || action.action_id} • ${action.action_id} • ${availabilityMode}${presetLabels || parameterLabels}`;
          controls.appendChild(actionMeta);

          const actionRow = document.createElement('div');
          actionRow.className = 'object-action-row';
          const actionLabel = document.createElement('div');
          actionLabel.className = 'object-action-label';
          actionLabel.textContent = selectedOwned
            ? 'act'
            : (availabilityMode === 'public' ? 'public' : 'owner');
          actionRow.appendChild(actionLabel);

          const presets = Array.isArray(action.ui_hints?.presets) ? action.ui_hints.presets : [];
          const canUse = canUseObjectAction(selected, action);
          if (presets.length) {
            for (const preset of presets) {
              const actionBtn = document.createElement('button');
              actionBtn.type = 'button';
              actionBtn.className = 'ghost-btn signal-btn';
              actionBtn.textContent = preset.label || action.label || action.action_id;
              actionBtn.disabled = state.objectActionBusy || !canUse;
              actionBtn.addEventListener('click', () => {
                executeObjectAction(selected.object_id, action, preset.parameters || {}).catch((err) => {
                  console.error('[object-action-execute]', err);
                });
              });
              actionRow.appendChild(actionBtn);
            }
          } else {
            const actionBtn = document.createElement('button');
            actionBtn.type = 'button';
            actionBtn.className = 'ghost-btn signal-btn';
            actionBtn.textContent = 'Run';
            actionBtn.disabled = state.objectActionBusy || !canUse;
            actionBtn.addEventListener('click', () => {
              executeObjectAction(selected.object_id, action, {}).catch((err) => {
                console.error('[object-action-execute]', err);
              });
            });
            actionRow.appendChild(actionBtn);
          }
          controls.appendChild(actionRow);

          if (selectedOwned) {
            const modeRow = document.createElement('div');
            modeRow.className = 'object-action-row';
            const modeLabel = document.createElement('div');
            modeLabel.className = 'object-action-label';
            modeLabel.textContent = 'mode';
            modeRow.appendChild(modeLabel);
            for (const mode of ['off', 'private', 'public']) {
              const modeBtn = document.createElement('button');
              modeBtn.type = 'button';
              modeBtn.className = 'ghost-btn signal-btn';
              modeBtn.textContent = mode;
              modeBtn.disabled = state.objectActionBusy || availabilityMode === mode;
              modeBtn.addEventListener('click', () => {
                setObjectActionAvailability(selected.object_id, action.action_id, mode).catch((err) => {
                  console.error('[object-action-availability]', err);
                });
              });
              modeRow.appendChild(modeBtn);
            }
            controls.appendChild(modeRow);
          }
        }
      } else if (selected) {
        const loadingMeta = document.createElement('div');
        loadingMeta.className = 'object-control-meta';
        loadingMeta.textContent = 'Inspecting control surface...';
        controls.appendChild(loadingMeta);
      }
    }
  }
  const items = state.currentRoomObjectChannels || [];
  const lamps = currentSignalLampObjects();
  const doorConsoles = currentDoorConsoleObjects();
  const movingBeacons = currentMovingBeaconObjects();
  if (!items.length && !lamps.length && !doorConsoles.length && !movingBeacons.length) {
    el.innerHTML = '<div class="empty-note">No cached object channels for this room yet.</div>';
    return;
  }
  const rendered = new Set();
  for (const lamp of lamps) {
    const item = latestChannelForObject(lamp.object_id, 'lamp_state');
    const card = document.createElement('div');
    card.className = `object-channel-card${item?.faulted ? ' faulted' : ''}${state.selectedObjectId === lamp.object_id ? ' selected' : ''}`;
    card.addEventListener('click', () => selectObject(lamp.object_id));

    const title = document.createElement('div');
    title.className = 'object-channel-title';
    title.textContent = `${lamp.display_name || lamp.object_id} • lamp_state`;

    const meta = document.createElement('div');
    meta.className = 'object-channel-meta';
    meta.textContent = item
      ? [
          `seq ${item.latest_sequence_id ?? 'n/a'}`,
          `authoritative ${item.latest_authoritative_sequence_id ?? 'n/a'}`,
          `confidence ${item.latest_confidence === null || item.latest_confidence === undefined ? 'n/a' : item.latest_confidence}`,
          item.latest_event_kind || 'unknown',
        ].join(' • ')
      : `${lamp.object_kind} • no channel events yet`;

    const summary = document.createElement('div');
    summary.className = 'object-channel-summary';
    summary.textContent = item
      ? formatValueSummary(item.latest_payload)
      : formatValueSummary(lamp.state || {});

    card.append(title, meta, summary);

    if (item) {
      const detail = document.createElement('div');
      detail.className = 'object-channel-detail';
      detail.textContent = item.faulted
        ? `FAULT • authoritative: ${formatValueSummary(item.latest_authoritative_payload)}`
        : `authoritative: ${formatValueSummary(item.latest_authoritative_payload)}`;
      card.append(detail);
    }

    appendDeclaredObjectActionRows(card, lamp);
    el.appendChild(card);
    if (item) {
      rendered.add(`${item.object_id}::${item.channel}`);
    }
  }

  for (const door of doorConsoles) {
    const channels = {
      power: latestChannelForObject(door.object_id, 'power'),
      lock: latestChannelForObject(door.object_id, 'lock'),
      alarm: latestChannelForObject(door.object_id, 'alarm'),
      health: latestChannelForObject(door.object_id, 'health'),
    };
    const anyFault = Object.values(channels).some((item) => item?.faulted);
    const card = document.createElement('div');
    card.className = `object-channel-card${anyFault ? ' faulted' : ''}${state.selectedObjectId === door.object_id ? ' selected' : ''}`;
    card.addEventListener('click', () => selectObject(door.object_id));

    const title = document.createElement('div');
    title.className = 'object-channel-title';
    title.textContent = `${door.display_name || door.object_id} • multi-channel`;

    const meta = document.createElement('div');
    meta.className = 'object-channel-meta';
    meta.textContent = `${door.object_kind} • ${door.object_id}`;

    const summary = document.createElement('div');
    summary.className = 'object-channel-summary';
    summary.textContent = [
      `power: ${channels.power?.latest_payload?.state || door.state?.power || 'unknown'}`,
      `lock: ${channels.lock?.latest_payload?.state || door.state?.lock || 'unknown'}`,
      `alarm: ${channels.alarm?.latest_payload?.state || door.state?.alarm || 'unknown'}`,
      `health: ${channels.health?.latest_payload?.state || door.state?.health || 'unknown'}`,
    ].join(' • ');

    card.append(title, meta, summary);

    for (const channel of ['power', 'lock', 'alarm', 'health']) {
      const item = channels[channel];
      const detail = document.createElement('div');
      detail.className = 'object-channel-detail';
      detail.textContent = item
        ? `${channel}: ${formatValueSummary(item.latest_payload)}`
        : `${channel}: no events yet`;
      card.append(detail);
      if (item) {
        rendered.add(`${item.object_id}::${item.channel}`);
      }
    }

    appendDeclaredObjectActionRows(card, door);
    el.appendChild(card);
  }

  for (const beacon of movingBeacons) {
    const pos = latestPositionForObject(beacon.object_id);
    const card = document.createElement('div');
    card.className = `object-channel-card${state.selectedObjectId === beacon.object_id ? ' selected' : ''}`;
    card.addEventListener('click', () => selectObject(beacon.object_id));

    const title = document.createElement('div');
    title.className = 'object-channel-title';
    title.textContent = `${beacon.display_name || beacon.object_id} • motion`;

    const meta = document.createElement('div');
    meta.className = 'object-channel-meta';
    meta.textContent = `${beacon.object_kind} • ${beacon.object_id}`;

    const summary = document.createElement('div');
    summary.className = 'object-channel-summary';
    if (pos) {
      summary.textContent = `position (${Number(pos.x).toFixed(2)}, ${Number(pos.y).toFixed(2)}, ${Number(pos.z).toFixed(2)}) • velocity (${Number(pos.vx || 0).toFixed(2)}, ${Number(pos.vy || 0).toFixed(2)}, ${Number(pos.vz || 0).toFixed(2)})`;
    } else {
      summary.textContent = 'No position state yet.';
    }
    card.append(title, meta, summary);

    appendDeclaredObjectActionRows(card, beacon);
    el.appendChild(card);
  }

  for (const item of items) {
    if (rendered.has(`${item.object_id}::${item.channel}`)) {
      continue;
    }
    const card = document.createElement('div');
    card.className = `object-channel-card${item.faulted ? ' faulted' : ''}${state.selectedObjectId === item.object_id ? ' selected' : ''}`;
    card.addEventListener('click', () => selectObject(item.object_id));

    const title = document.createElement('div');
    title.className = 'object-channel-title';
    title.textContent = `${item.object_id} • ${item.channel}`;

    const meta = document.createElement('div');
    meta.className = 'object-channel-meta';
    const confidence = item.latest_confidence === null || item.latest_confidence === undefined
      ? 'n/a'
      : String(item.latest_confidence);
    meta.textContent = [
      `seq ${item.latest_sequence_id ?? 'n/a'}`,
      `authoritative ${item.latest_authoritative_sequence_id ?? 'n/a'}`,
      `confidence ${confidence}`,
      item.latest_event_kind || 'unknown',
    ].join(' • ');

    const summary = document.createElement('div');
    summary.className = 'object-channel-summary';
    summary.textContent = formatValueSummary(item.latest_payload);

    const detail = document.createElement('div');
    detail.className = 'object-channel-detail';
    detail.textContent = item.faulted
      ? `FAULT • authoritative: ${formatValueSummary(item.latest_authoritative_payload)}`
      : `authoritative: ${formatValueSummary(item.latest_authoritative_payload)}`;

    const timing = document.createElement('div');
    timing.className = 'object-channel-detail';
    timing.textContent = [
      item.stale_after ? `stale ${formatTime(item.stale_after)}` : null,
      item.fault_after ? `fault ${formatTime(item.fault_after)}` : null,
      item.updated_at ? `updated ${formatTime(item.updated_at)}` : null,
    ].filter(Boolean).join(' • ');

    card.append(title, meta, summary, detail);
    if (timing.textContent) {
      card.append(timing);
    }
    el.appendChild(card);
  }
}

function renderFeatures() {
  const el = document.getElementById('feature-list');
  el.innerHTML = '';
  const features = state.manifest?.features || [];
  for (const feature of features) {
    const row = document.createElement('label');
    row.className = 'feature-row';

    const box = document.createElement('input');
    box.type = 'checkbox';
    const entry = state.featureSubscriptions.get(feature.feature_channel);
    const enabled = entry?.enabled ?? feature.default_subscribed ?? state.subscriptions.has(feature.feature_channel);
    box.checked = enabled;
    box.addEventListener('change', async () => {
      box.disabled = true;
      try {
        await toggleSubscription(feature.feature_channel, box.checked);
      } catch (err) {
        console.error('[feature-toggle]', err);
        box.checked = !box.checked;
      } finally {
        box.disabled = false;
      }
    });

    const text = document.createElement('div');
    text.className = 'feature-copy';
    const title = document.createElement('div');
    title.className = 'feature-title';
    title.textContent = String(feature.display_name || '');
    const meta = document.createElement('div');
    meta.className = 'feature-meta';
    meta.textContent = `${feature.feature_channel || ''} • ${feature.source || ''}`;
    text.append(title, meta);

    row.append(box, text);
    el.appendChild(row);
  }
}

function applySubscriptions(items) {
  state.featureSubscriptions.clear();
  state.subscriptions.clear();
  for (const feature of items) {
    state.featureSubscriptions.set(feature.feature_channel, feature);
    if (feature.enabled) {
      state.subscriptions.add(feature.feature_channel);
    }
  }
}

async function refreshSubscriptions() {
  const result = await runAgentCommand('subscriptions');
  applySubscriptions(result.items || []);
}

async function toggleSubscription(featureChannel, enabled) {
  const result = await runAgentCommand('set_subscription', { feature_channel: featureChannel, enabled });
  applySubscriptions(result.items || []);
  renderFeatures();
  renderComposer();
  if (state.selectedRoomId) {
    await refreshSelectedRoom();
  } else {
    renderObjectChannels();
  }
}

async function refreshPlugins() {
  try {
    const result = await runAgentCommand('plugins_overview');
    state.pluginsList = result.plugins || [];
    state.nodeGovernance = result.node_governance || null;
    state.nodeRegistryRecord = result.node_registry_record || null;
    if (state.nodeRegistryRecord?.display_name) {
      state.manifest = state.manifest || { node: {}, features: [], plugins: [] };
      state.manifest.node = state.manifest.node || {};
      state.manifest.node.display_name = state.nodeRegistryRecord.display_name;
    }
    if (state.session?.local_session_id) {
      await refreshGroups();
      await refreshFriends();
      await refreshRequests();
    } else {
      state.groupsList = [];
      state.registryGroupsList = [];
      state.registryGroupInvitations = [];
      state.groupMembersByGroupId = {};
      state.groupRolesByGroupId = {};
      state.registryGroupMembersByGroupId = {};
      state.registryGroupRolesByGroupId = {};
      state.friendsList = [];
      state.requestsList = [];
      state.requestsError = '';
      deferPanelRender('groups', renderGroups);
      deferPanelRender('friends', renderFriends);
      deferPanelRender('requests', renderRequests);
    }
    deferPanelRender('plugins', renderPlugins);
    deferPanelRender('moderation', renderModeration);
    deferPanelRender('profile', renderProfile);
    deferPanelRender('registry', renderRegistryDirectory);
    if (liveUiInteractionActive()) {
      markDeferredLiveRender();
    } else {
      renderHeader();
      renderParticipants(state.currentRoomParticipants || []);
    }
  } catch (err) {
    console.error('[plugins]', err);
  }
}

async function refreshNodeGovernance() {
  try {
    const result = await runAgentCommand('plugins_overview');
    state.nodeGovernance = result.node_governance || null;
    state.nodeRegistryRecord = result.node_registry_record || null;
    if (state.nodeRegistryRecord?.display_name) {
      state.manifest = state.manifest || { node: {}, features: [], plugins: [] };
      state.manifest.node = state.manifest.node || {};
      state.manifest.node.display_name = state.nodeRegistryRecord.display_name;
    }
    deferPanelRender('moderation', renderModeration);
    deferPanelRender('plugins', renderPlugins);
    deferPanelRender('profile', renderProfile);
    deferPanelRender('registry', renderRegistryDirectory);
    deferPanelRender('friends', renderFriends);
    if (liveUiInteractionActive()) {
      markDeferredLiveRender();
    } else {
      renderHeader();
      renderParticipants(state.currentRoomParticipants || []);
    }
  } catch (err) {
    console.error('[node-governance]', err);
    state.nodeRegistryRecord = null;
  }
}

async function refreshGroups() {
  try {
    const result = await runAgentCommand('groups_overview');
    const groups = result.groups || [];
    const registryGroups = result.registry_groups || [];
    state.groupsList = groups.map((group) => ({
      ...group,
      roles: result.group_roles_by_group_id?.[group.group_id] || [],
    }));
    state.registryGroupsList = registryGroups;
    state.registryGroupInvitations = result.registry_group_invitations || [];
    state.groupMembersByGroupId = result.group_members_by_group_id || {};
    state.groupRolesByGroupId = result.group_roles_by_group_id || {};
    state.registryGroupMembersByGroupId = result.registry_group_members_by_group_id || {};
    state.registryGroupRolesByGroupId = result.registry_group_roles_by_group_id || {};
    deferPanelRender('groups', renderGroups);
  } catch (err) {
    if (isDisconnectedClientError(err)) {
      state.groupsList = [];
      state.registryGroupsList = [];
      state.registryGroupInvitations = [];
      state.groupMembersByGroupId = {};
      state.groupRolesByGroupId = {};
      state.registryGroupMembersByGroupId = {};
      state.registryGroupRolesByGroupId = {};
      deferPanelRender('groups', renderGroups);
      return;
    }
    console.error('[groups]', err);
  }
}

async function refreshRequests() {
  try {
    const result = await runAgentCommand('list_requests', { request_state: 'pending' });
    state.requestsList = result.requests || [];
    state.requestsError = '';
    deferPanelRender('requests', renderRequests);
  } catch (err) {
    if (isDisconnectedClientError(err)) {
      state.requestsList = [];
      state.requestsError = '';
      deferPanelRender('requests', renderRequests);
      return;
    }
    console.error('[requests]', err);
    state.requestsList = [];
    state.requestsError = err.message;
    deferPanelRender('requests', renderRequests);
  }
}

async function refreshFriends() {
  try {
    const result = await runAgentCommand('friends');
    state.friendsList = result.items || [];
    deferPanelRender('friends', renderFriends);
  } catch (err) {
    if (isDisconnectedClientError(err)) {
      state.friendsList = [];
      deferPanelRender('friends', renderFriends);
      return;
    }
    console.error('[friends]', err);
    state.friendsList = [];
    deferPanelRender('friends', renderFriends);
  }
}

async function searchGovernanceIdentities(query) {
  state.groupMemberSearchQuery = String(query || '').trim();
  state.groupMemberSearchError = '';
  if (!state.groupMemberSearchQuery) {
    state.groupMemberSearchResults = [];
    renderGroups();
    return;
  }
  state.groupMemberSearchBusy = true;
  renderGroups();
  try {
    const encodedQuery = encodeURIComponent(state.groupMemberSearchQuery);
    const result = await runAgentCommand('search_registry_identities', {
      query: decodeURIComponent(encodedQuery),
      limit: 8,
      offset: 0,
    });
    state.groupMemberSearchResults = result.items || [];
  } catch (err) {
    console.error('[group-member-search]', err);
    state.groupMemberSearchError = err.message;
    state.groupMemberSearchResults = [];
  } finally {
    state.groupMemberSearchBusy = false;
    renderGroups();
  }
}

async function searchRegistryGroupIdentities(groupId, query) {
  const normalizedGroupId = String(groupId || '').trim();
  if (!normalizedGroupId) return;
  const normalizedQuery = String(query || '').trim();
  state.registryGroupSearchQueryByGroupId[normalizedGroupId] = normalizedQuery;
  state.registryGroupSearchErrorByGroupId[normalizedGroupId] = '';
  if (!normalizedQuery) {
    state.registryGroupSearchResultsByGroupId[normalizedGroupId] = [];
    renderGroups();
    return;
  }
  state.registryGroupSearchBusyGroupId = normalizedGroupId;
  renderGroups();
  try {
    const result = await runAgentCommand('search_registry_identities', {
      query: normalizedQuery,
      limit: 8,
      offset: 0,
    });
    state.registryGroupSearchResultsByGroupId[normalizedGroupId] = result.items || [];
  } catch (err) {
    console.error('[registry-group-member-search]', err);
    state.registryGroupSearchErrorByGroupId[normalizedGroupId] = err.message;
    state.registryGroupSearchResultsByGroupId[normalizedGroupId] = [];
  } finally {
    state.registryGroupSearchBusyGroupId = '';
    renderGroups();
  }
}

async function refreshRegistryDirectory(query = state.registryQuery, options = {}) {
  const forceRender = Boolean(options && options.forceRender);
  state.registryBusy = true;
  state.registryError = '';
  state.registryQuery = String(query || '').trim();
  if (forceRender) {
    renderRegistryDirectory();
  } else {
    deferPanelRender('registry', renderRegistryDirectory);
  }
  if (!state.registryQuery) {
    state.registryBusy = false;
    state.registryDirectory = { identities: [], nodes: [], relays: [], networkGroups: [], badges: [] };
    state.registryDirectorySummary = null;
    if (forceRender) {
      renderRegistryDirectory();
    } else {
      deferPanelRender('registry', renderRegistryDirectory);
    }
    return;
  }
  try {
    const result = await runAgentCommand('search_registry_directory', {
      query: state.registryQuery,
      limit: 6,
      offset: 0,
    });
    state.registryDirectory = {
      identities: result.identities || [],
      nodes: result.nodes || [],
      relays: result.relays || [],
      networkGroups: result.networkGroups || [],
      badges: result.badges || [],
    };
    state.registryDirectorySummary = result.node_directory_summary || null;
  } catch (err) {
    console.error('[registry-directory]', err);
    state.registryError = err.message;
    state.registryDirectory = { identities: [], nodes: [], relays: [], networkGroups: [], badges: [] };
    state.registryDirectorySummary = null;
  } finally {
    state.registryBusy = false;
    if (forceRender) {
      renderRegistryDirectory();
    } else {
      deferPanelRender('registry', renderRegistryDirectory);
    }
  }
}

function profileSummaryLines(item) {
  const profile = item?.profile || {};
  const lines = [];
  if (item?.public_display_name && item?.canonical_name_display && item.public_display_name !== item.canonical_name_display) {
    lines.push(`Public display: ${item.public_display_name}`);
  }
  if (item?.active_network_group?.display_name) {
    const overlay = String(item.active_network_group?.surname_overlay || '').trim();
    lines.push(
      overlay
        ? `Display group: ${item.active_network_group.display_name} • overlay ${overlay}`
        : `Display group: ${item.active_network_group.display_name}`,
    );
  }
  if (profile.title) lines.push(profile.title);
  if (profile.description) lines.push(profile.description);
  const image = profile.image || {};
  if (profile.image_url) {
    const dims = image.width && image.height ? `${image.width}x${image.height}` : '';
    const bytes = image.byte_size ? `${image.byte_size} bytes` : '';
    const bits = [dims, bytes, image.mime_type || ''].filter(Boolean).join(' • ');
    lines.push(bits ? `Image: ${bits}` : 'Image attached');
  }
  return lines;
}

function nodeDirectoryValidationSummary(item) {
  const validation = item?.directory_validation || {};
  const freshness = String(validation.freshness || item?.directory_validation_freshness || '').trim() || 'unvalidated';
  const eligible = Boolean(
    validation.eligible !== undefined ? validation.eligible : item?.directory_listing_eligible
  );
  const validationAge = validation.age_seconds ?? item?.directory_validation_age_seconds;
  const ageSeconds = Number.isFinite(Number(validationAge)) ? Number(validationAge) : null;
  const parts = [
    eligible ? 'directory eligible' : 'directory ineligible',
    freshness,
  ];
  if (ageSeconds !== null) {
    parts.push(ageSeconds >= 120 ? `${Math.round(ageSeconds / 60)}m old` : `${Math.round(ageSeconds)}s old`);
  }
  if (validation.refresh_inflight || item?.directory_validation_refresh_inflight) {
    parts.push('refresh running');
  }
  if (validation.failure_reason || item?.directory_validation_failure_reason) {
    parts.push(String(validation.failure_reason || item.directory_validation_failure_reason));
  }
  return parts.join(' • ');
}

function nodeDirectorySummaryText(summary) {
  if (!summary || typeof summary !== 'object') return '';
  const parts = [];
  if (Number.isFinite(Number(summary.eligible_count))) {
    parts.push(`${Number(summary.eligible_count)} eligible`);
  }
  if (Number.isFinite(Number(summary.refreshing_count)) && Number(summary.refreshing_count) > 0) {
    parts.push(`${Number(summary.refreshing_count)} refreshing`);
  }
  if (Number.isFinite(Number(summary.stale_count)) && Number(summary.stale_count) > 0) {
    parts.push(`${Number(summary.stale_count)} stale`);
  }
  if (Number.isFinite(Number(summary.unvalidated_count)) && Number(summary.unvalidated_count) > 0) {
    parts.push(`${Number(summary.unvalidated_count)} unvalidated`);
  }
  if (Number.isFinite(Number(summary.ineligible_count)) && Number(summary.ineligible_count) > 0) {
    parts.push(`${Number(summary.ineligible_count)} ineligible`);
  }
  return parts.join(' • ');
}

function sessionCanManageCanonicalBadges() {
  const flags = Array.isArray(state.session?.authority_flags) ? state.session.authority_flags : [];
  return flags.includes('bootstrap_authority');
}

function grantedBadgeIdSet(item) {
  const badges = Array.isArray(item?.badges) ? item.badges : [];
  return new Set(
    badges
      .map((badge) => String(badge.badge_id || badgeRecord(badge)?.badge_id || '').trim())
      .filter(Boolean),
  );
}

async function refreshRegistryBadges() {
  try {
    const result = await runAgentCommand('registry_badges', { limit: 100, offset: 0 });
    state.registryBadgeCatalog = result.items || [];
  } catch (err) {
    console.error('[registry-badges]', err);
    state.registryBadgeCatalog = [];
  }
}

function badgeRecord(badge) {
  if (!badge || typeof badge !== 'object') return null;
  if (badge.badge && typeof badge.badge === 'object') return badge.badge;
  return badge;
}

function badgeLabel(badge) {
  const record = badgeRecord(badge);
  if (!record) return '';
  const glyph = String(record.glyph || '').trim();
  const name = String(record.display_name || record.badge_key || '').trim();
  return [glyph, name].filter(Boolean).join(' ');
}

function badgeInventorySummary(item, limit = 4) {
  const badges = Array.isArray(item?.badges) ? item.badges : [];
  if (!badges.length) return '';
  const labels = badges
    .slice(0, limit)
    .map((badge) => {
      const record = badgeRecord(badge);
      return String(record?.display_name || record?.badge_key || badge.badge_id || '').trim();
    })
    .filter(Boolean);
  if (badges.length > limit) {
    labels.push(`+${badges.length - limit} more`);
  }
  return labels.join(' • ');
}

function localBadgesForIdentity(identityId) {
  const normalizedIdentityId = String(identityId || '').trim();
  if (!normalizedIdentityId) return [];
  const badges = [];
  if (String(state.nodeRegistryRecord?.owner_identity_id || '').trim() === normalizedIdentityId) {
    badges.push({ ...LOCAL_BADGE_DEFINITIONS.local_node_owner });
  }
  const governingGroup = state.nodeGovernance?.governing_group || null;
  if (governingGroup) {
    const scope = String(state.nodeGovernance?.governing_group_scope || governingGroup.group_scope || 'local').trim().toLowerCase();
    const members = scope === 'network'
      ? (state.registryGroupMembersByGroupId?.[governingGroup.group_id] || [])
      : (state.groupMembersByGroupId?.[governingGroup.group_id] || []);
    const isGroupOwner = String(governingGroup.owner_identity_id || '').trim() === normalizedIdentityId;
    const isActiveMember = Array.isArray(members) && members.some((member) => {
      return String(member.identity_id || '').trim() === normalizedIdentityId
        && String(member.membership_state || '').trim().toLowerCase() === 'active';
    });
    if (isGroupOwner || isActiveMember) {
      badges.push({ ...LOCAL_BADGE_DEFINITIONS.local_governing_group_member });
    }
  }
  return badges;
}

function displayedBadges(item, identityId) {
  const badges = [];
  const localOverrideKey = String(item?.local_display_badge_key || '').trim();
  if (localOverrideKey) {
    const localBadge = localBadgesForIdentity(identityId).find((badge) => badge.badge_key === localOverrideKey);
    if (localBadge) {
      badges.push(localBadge);
      return badges;
    }
  }
  return badges;
}

function displayedBadgeSummary(item, identityId) {
  return displayedBadges(item, identityId)
    .map((badge) => badgeLabel(badge))
    .filter(Boolean)
    .join(' • ');
}

function appendTitleWithBadges(parent, nameText, badges) {
  const title = document.createElement('div');
  title.className = 'plugin-title identity-title-row';

  for (const badge of Array.isArray(badges) ? badges : []) {
    const record = badgeRecord(badge);
    if (record?.glyph) {
      const badgeChip = document.createElement('span');
      badgeChip.className = 'identity-badge-chip';
      badgeChip.textContent = record.glyph;
      const label = badgeLabel(badge);
      if (label) badgeChip.title = label;
      title.appendChild(badgeChip);
    }
  }

  const text = document.createElement('span');
  text.className = 'identity-title-text';
  text.textContent = nameText;
  title.appendChild(text);

  parent.appendChild(title);
}

function appendTitleWithBadge(parent, nameText, badge) {
  appendTitleWithBadges(parent, nameText, badge ? [badge] : []);
}

function appendBadgeDetails(parent, item, identityId = '') {
  const localBadges = localBadgesForIdentity(identityId);
  const displayedLabel = displayedBadgeSummary(item, identityId);
  const activeLabel = badgeLabel(item?.active_badge);
  const localOverrideKey = String(item?.local_display_badge_key || '').trim();
  if (activeLabel) {
    const active = document.createElement('div');
    active.className = 'plugin-meta';
    active.textContent = `Displayed badge: ${displayedLabel || activeLabel}`;
    parent.appendChild(active);
  } else if (displayedLabel) {
    const active = document.createElement('div');
    active.className = 'plugin-meta';
    active.textContent = `Displayed badge: ${displayedLabel}`;
    parent.appendChild(active);
  } else if (Array.isArray(item?.badges) && item.badges.length) {
    const active = document.createElement('div');
    active.className = 'plugin-meta';
    active.textContent = 'Displayed badge: hidden';
    parent.appendChild(active);
  } else if (localOverrideKey || localBadges.length) {
    const active = document.createElement('div');
    active.className = 'plugin-meta';
    active.textContent = 'Displayed badge: hidden';
    parent.appendChild(active);
  }

  if (localBadges.length) {
    const detail = document.createElement('div');
    detail.className = 'plugin-meta';
    detail.textContent = `Local badges: ${localBadges.map((badge) => badgeLabel(badge)).filter(Boolean).join(' • ')}`;
    parent.appendChild(detail);
  }

  const inventory = badgeInventorySummary(item);
  if (inventory) {
    const detail = document.createElement('div');
    detail.className = 'plugin-meta';
    detail.textContent = `Owned badges: ${inventory}`;
    parent.appendChild(detail);
  }
}

function renderProfile() {
  const el = document.getElementById('profile-card');
  if (!el) return;
  el.innerHTML = '';

  if (!state.session) {
    const empty = document.createElement('div');
    empty.className = 'empty-note';
    empty.textContent = 'Connect to load the active identity profile.';
    el.appendChild(empty);
    return;
  }

  const card = document.createElement('div');
  card.className = 'plugin-card';

  appendTitleWithBadges(
    card,
    identityDisplayName(state.session, state.displayName || state.session.display_name || state.session.identity_id),
    displayedBadges(state.session, state.session.identity_id),
  );

  const meta = document.createElement('div');
  meta.className = 'plugin-meta';
  meta.textContent = `${state.session.identity_kind || 'identity'} • ${state.session.identity_id}`;
  card.appendChild(meta);

  const portraitUrl = resolveRegistryMediaUrl(state.session?.profile?.image?.url || state.session?.profile?.image_url || '');
  if (portraitUrl) {
    const portrait = document.createElement('img');
    portrait.className = 'profile-portrait';
    portrait.src = portraitUrl;
    portrait.alt = `${identityDisplayName(state.session, state.session.identity_id)} portrait`;
    portrait.loading = 'lazy';
    portrait.referrerPolicy = 'no-referrer';
    card.appendChild(portrait);
  }

  const authorityFlags = Array.isArray(state.session.authority_flags) ? state.session.authority_flags : [];
  if (authorityFlags.length) {
    const flags = document.createElement('div');
    flags.className = 'plugin-meta';
    flags.textContent = `Authority: ${authorityFlags.join(' • ')}`;
    card.appendChild(flags);
  }

  appendBadgeDetails(card, state.session, state.session.identity_id);

  for (const line of profileSummaryLines(state.session)) {
    const detail = document.createElement('div');
    detail.className = 'plugin-meta';
    detail.textContent = line;
    card.appendChild(detail);
  }

  const badges = Array.isArray(state.session.badges) ? state.session.badges : [];
  const localBadges = localBadgesForIdentity(state.session.identity_id);
  if (badges.length || localBadges.length) {
    const activeBadgeId = String(state.session.active_badge?.badge_id || state.session.active_badge?.badge?.badge_id || '');
    const localDisplayBadgeKey = String(state.session.local_display_badge_key || '').trim();
    const controls = document.createElement('div');
    controls.className = 'control-row';

    const select = document.createElement('select');
    select.id = 'profile-active-badge-select';
    const hiddenOption = document.createElement('option');
    hiddenOption.value = '';
    hiddenOption.textContent = 'Hide displayed badge';
    select.appendChild(hiddenOption);
    for (const grant of badges) {
      const record = badgeRecord(grant);
      if (!record) continue;
      const option = document.createElement('option');
      option.value = `canonical:${String(grant.badge_id || record.badge_id || '')}`;
      option.textContent = badgeLabel(grant) || option.value;
      if (!localDisplayBadgeKey && activeBadgeId && option.value === `canonical:${activeBadgeId}`) {
        option.selected = true;
      }
      select.appendChild(option);
    }
    for (const localBadge of localBadges) {
      const option = document.createElement('option');
      option.value = `local:${String(localBadge.badge_key || '')}`;
      option.textContent = `${badgeLabel(localBadge)} (local)`;
      if (localDisplayBadgeKey && option.value === `local:${localDisplayBadgeKey}`) {
        option.selected = true;
      }
      select.appendChild(option);
    }
    if (!activeBadgeId && !localDisplayBadgeKey) {
      hiddenOption.selected = true;
    }
    controls.appendChild(select);

    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'ghost-btn';
    button.textContent = state.profileActionBusy ? 'Saving...' : 'Set displayed badge';
    button.disabled = state.profileActionBusy;
    button.addEventListener('click', async () => {
      await setActiveProfileBadgeSelection(select.value || '');
    });
    controls.appendChild(button);

    card.appendChild(controls);
  }

  const portraitControls = document.createElement('div');
  portraitControls.className = 'control-row';

  const portraitInput = document.createElement('input');
  portraitInput.type = 'file';
  portraitInput.accept = 'image/png,image/jpeg,image/webp';
  portraitControls.appendChild(portraitInput);

  const portraitButton = document.createElement('button');
  portraitButton.type = 'button';
  portraitButton.className = 'ghost-btn';
  portraitButton.textContent = state.profilePortraitBusy ? 'Uploading...' : 'Upload portrait';
  portraitButton.disabled = state.profilePortraitBusy;
  portraitButton.addEventListener('click', async () => {
    await uploadProfilePortrait(portraitInput.files?.[0] || null);
  });
  portraitControls.appendChild(portraitButton);

  card.appendChild(portraitControls);

  const eligibleDisplayGroups = (state.registryGroupsList || []).filter((group) => {
    return String(group.membership_state || '').trim().toLowerCase() === 'active'
      && String(group.surname_overlay || '').trim();
  });
  if (eligibleDisplayGroups.length) {
    const currentGroupId = String(
      state.profileDisplayNetworkGroupDraft !== null
        ? state.profileDisplayNetworkGroupDraft
        : (state.session.active_network_group_id || state.session.active_network_group?.group_id || ''),
    ).trim();

    const groupControls = document.createElement('div');
    groupControls.className = 'control-row';

    const select = document.createElement('select');
    select.id = 'profile-display-group-select';
    const noneOption = document.createElement('option');
    noneOption.value = '';
    noneOption.textContent = 'No additive surname';
    select.appendChild(noneOption);
    for (const group of eligibleDisplayGroups) {
      const option = document.createElement('option');
      option.value = String(group.group_id || '');
      const overlay = String(group.surname_overlay || '').trim();
      option.textContent = overlay ? `${group.display_name} • ${overlay}` : group.display_name;
      if (option.value === currentGroupId) {
        option.selected = true;
      }
      select.appendChild(option);
    }
    select.addEventListener('change', () => {
      state.profileDisplayNetworkGroupDraft = select.value || '';
    });
    groupControls.appendChild(select);

    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'ghost-btn';
    button.textContent = state.profileDisplayGroupBusy ? 'Saving...' : 'Set display group';
    button.disabled = state.profileDisplayGroupBusy;
    button.addEventListener('click', async () => {
      await setActiveProfileDisplayGroup(select.value || '');
    });
    groupControls.appendChild(button);

    card.appendChild(groupControls);
  }

  if (state.nodeRegistryRecord) {
    const nodeTitle = document.createElement('div');
    nodeTitle.className = 'plugin-meta';
    nodeTitle.textContent = `Node: ${String(state.nodeRegistryRecord.display_name || state.nodeRegistryRecord.node_id || '').trim()}`;
    card.appendChild(nodeTitle);

    const nodeMeta = document.createElement('div');
    nodeMeta.className = 'plugin-meta';
    nodeMeta.textContent = `${state.nodeRegistryRecord.node_id} • ${state.nodeRegistryRecord.endpoint || state.nodeUrl || ''}`;
    card.appendChild(nodeMeta);

    const nodeDirectoryMeta = document.createElement('div');
    nodeDirectoryMeta.className = 'plugin-meta';
    nodeDirectoryMeta.textContent = nodeDirectoryValidationSummary(state.nodeRegistryRecord);
    card.appendChild(nodeDirectoryMeta);

    const nodePortraitUrl = resolveRegistryMediaUrl(
      state.nodeRegistryRecord?.profile?.image?.url || state.nodeRegistryRecord?.profile?.image_url || ''
    );
    if (nodePortraitUrl) {
      const nodePortrait = document.createElement('img');
      nodePortrait.className = 'profile-portrait node-portrait';
      nodePortrait.src = nodePortraitUrl;
      nodePortrait.alt = `${String(state.nodeRegistryRecord.display_name || state.nodeRegistryRecord.node_id || 'Node')} portrait`;
      nodePortrait.loading = 'lazy';
      nodePortrait.referrerPolicy = 'no-referrer';
      card.appendChild(nodePortrait);
    }

    const canEditNodeName = String(state.nodeRegistryRecord.owner_identity_id || '').trim() === String(state.session.identity_id || '').trim();
    if (canEditNodeName) {
      const nodeControls = document.createElement('div');
      nodeControls.className = 'control-row';

      const nodeNameInput = document.createElement('input');
      nodeNameInput.type = 'text';
      nodeNameInput.maxLength = 120;
      nodeNameInput.placeholder = 'Node display name';
      nodeNameInput.value = state.nodeDisplayNameDraft !== null
        ? String(state.nodeDisplayNameDraft || '')
        : String(state.nodeRegistryRecord.display_name || '');
      nodeNameInput.addEventListener('input', () => {
        state.nodeDisplayNameDraft = nodeNameInput.value;
      });
      nodeControls.appendChild(nodeNameInput);

      const nodeSaveButton = document.createElement('button');
      nodeSaveButton.type = 'button';
      nodeSaveButton.className = 'ghost-btn';
      nodeSaveButton.textContent = state.nodeProfileBusy ? 'Saving...' : 'Rename node';
      nodeSaveButton.disabled = state.nodeProfileBusy;
      nodeSaveButton.addEventListener('click', async () => {
        await updateNodeDisplayName(nodeNameInput.value);
      });
      nodeControls.appendChild(nodeSaveButton);

      card.appendChild(nodeControls);

      const nodePortraitControls = document.createElement('div');
      nodePortraitControls.className = 'control-row';

      const nodePortraitInput = document.createElement('input');
      nodePortraitInput.type = 'file';
      nodePortraitInput.accept = 'image/png,image/jpeg,image/webp';
      nodePortraitControls.appendChild(nodePortraitInput);

      const nodePortraitButton = document.createElement('button');
      nodePortraitButton.type = 'button';
      nodePortraitButton.className = 'ghost-btn';
      nodePortraitButton.textContent = state.nodePortraitBusy ? 'Uploading...' : 'Upload node portrait';
      nodePortraitButton.disabled = state.nodePortraitBusy;
      nodePortraitButton.addEventListener('click', async () => {
        await uploadNodePortrait(nodePortraitInput.files?.[0] || null);
      });
      nodePortraitControls.appendChild(nodePortraitButton);

      card.appendChild(nodePortraitControls);
    }
  }

  el.appendChild(card);
}

async function uploadProfilePortrait(file) {
  if (!state.session?.identity_id || state.profilePortraitBusy) return;
  if (!(file instanceof File)) {
    window.alert('Choose an image file first.');
    return;
  }
  state.profilePortraitBusy = true;
  renderProfile();
  try {
    const form = new FormData();
    form.append('file', file);
    const result = await api('POST', '/profile/portrait', form);
    applyUpdatedSessionIdentity(result.item || result);
    await refreshStatus({ deferRender: true });
    renderProfile();
    renderHeader();
  } catch (err) {
    window.alert(`Profile portrait upload failed: ${err.message}`);
  } finally {
    state.profilePortraitBusy = false;
    renderProfile();
  }
}

async function updateNodeDisplayName(nextDisplayName) {
  const nodeId = String(state.nodeRegistryRecord?.node_id || '').trim();
  if (!nodeId || state.nodeProfileBusy) return;
  const normalizedDisplayName = String(nextDisplayName || '').trim();
  if (!normalizedDisplayName) {
    window.alert('Node display name is required.');
    return;
  }
  state.nodeProfileBusy = true;
  state.nodeDisplayNameDraft = normalizedDisplayName;
  renderProfile();
  renderHeader();
  try {
    await runAgentCommand('update_node_display_name', {
      node_id: nodeId,
      display_name: normalizedDisplayName,
      profile: state.nodeRegistryRecord?.profile || {},
    });
    state.nodeDisplayNameDraft = null;
    await refreshNodeGovernance();
    await refreshTrustList();
    renderHeader();
  } catch (err) {
    window.alert(`Node rename failed: ${err.message}`);
  } finally {
    state.nodeProfileBusy = false;
    renderProfile();
    renderHeader();
  }
}

async function uploadNodePortrait(file) {
  const nodeId = String(state.nodeRegistryRecord?.node_id || '').trim();
  if (!nodeId || state.nodePortraitBusy) return;
  if (!(file instanceof File)) {
    window.alert('Choose a node portrait file first.');
    return;
  }
  state.nodePortraitBusy = true;
  renderProfile();
  renderHeader();
  try {
    const form = new FormData();
    form.append('file', file);
    const result = await api('POST', `/nodes/${encodeURIComponent(nodeId)}/profile/portrait`, form);
    state.nodeRegistryRecord = result.item || result;
    await refreshNodeGovernance();
    await refreshTrustList();
    renderHeader();
  } catch (err) {
    window.alert(`Node portrait upload failed: ${err.message}`);
  } finally {
    state.nodePortraitBusy = false;
    renderProfile();
    renderHeader();
  }
}

function applyUpdatedSessionIdentity(updated) {
  const next = { ...state.session };
  if (Object.prototype.hasOwnProperty.call(updated, 'active_badge')) {
    next.active_badge = updated.active_badge || null;
  }
  if (Array.isArray(updated.badges)) {
    next.badges = updated.badges;
  }
  if (Object.prototype.hasOwnProperty.call(updated, 'profile')) {
    next.profile = updated.profile || {};
  }
  if (Array.isArray(updated.authority_flags)) {
    next.authority_flags = updated.authority_flags;
  }
  if (Object.prototype.hasOwnProperty.call(updated, 'canonical_name_display')) {
    next.canonical_name_display = updated.canonical_name_display || '';
  }
  if (Object.prototype.hasOwnProperty.call(updated, 'public_display_name')) {
    next.public_display_name = updated.public_display_name || '';
  }
  if (Object.prototype.hasOwnProperty.call(updated, 'public_display_name_key')) {
    next.public_display_name_key = updated.public_display_name_key || '';
  }
  if (Object.prototype.hasOwnProperty.call(updated, 'authoritative_display_name')) {
    next.authoritative_display_name = updated.authoritative_display_name || '';
  }
  if (Object.prototype.hasOwnProperty.call(updated, 'display_badge_glyph')) {
    next.display_badge_glyph = updated.display_badge_glyph || '';
  }
  if (Object.prototype.hasOwnProperty.call(updated, 'surname_overlay')) {
    next.surname_overlay = updated.surname_overlay || '';
  }
  if (Object.prototype.hasOwnProperty.call(updated, 'active_network_group')) {
    next.active_network_group = updated.active_network_group || null;
  }
  if (Object.prototype.hasOwnProperty.call(updated, 'active_network_group_id')) {
    next.active_network_group_id = updated.active_network_group_id || '';
  }
  state.session = {
    ...next,
    local_display_badge_key: next.local_display_badge_key || '',
  };
}

async function persistCanonicalActiveBadge(badgeId) {
  await runAgentCommand('set_active_badge', { badge_id: badgeId });
  await refreshStatus();
}

async function setLocalProfileBadge(localBadgeKey) {
  const result = await runAgentCommand('set_local_badge', {
    local_badge_key: localBadgeKey || null,
  });
  state.session = result.session || result;
  await refreshStatus();
}

async function persistProfileDisplayNetworkGroup(activeNetworkGroupId) {
  await runAgentCommand('set_display_group', {
    active_network_group_id: activeNetworkGroupId || null,
  });
  await refreshStatus();
}

async function setActiveProfileBadgeSelection(selectionValue) {
  if (!state.session?.identity_id || state.profileActionBusy) return;
  state.profileActionBusy = true;
  renderProfile();
  try {
    const value = String(selectionValue || '').trim();
    if (!value) {
      await setLocalProfileBadge(null);
      await persistCanonicalActiveBadge(null);
      updateStatus();
      renderParticipants(state.currentRoomParticipants || []);
      renderRegistryDirectory();
      renderFriends();
      return;
    }
    if (value.startsWith('local:')) {
      await setLocalProfileBadge(value.slice('local:'.length));
      updateStatus();
      renderParticipants(state.currentRoomParticipants || []);
      renderRegistryDirectory();
      renderFriends();
      return;
    }
    if (value.startsWith('canonical:')) {
      await setLocalProfileBadge(null);
      await persistCanonicalActiveBadge(value.slice('canonical:'.length) || null);
      updateStatus();
      renderParticipants(state.currentRoomParticipants || []);
      renderRegistryDirectory();
      renderFriends();
      return;
    }
  } catch (err) {
    window.alert(`Badge update failed: ${err.message}`);
  } finally {
    state.profileActionBusy = false;
    renderProfile();
  }
}

async function setActiveProfileDisplayGroup(groupId) {
  if (!state.session?.identity_id || state.profileDisplayGroupBusy) return;
  state.profileDisplayGroupBusy = true;
  renderProfile();
  try {
    await persistProfileDisplayNetworkGroup(String(groupId || '').trim() || null);
    state.profileDisplayNetworkGroupDraft = null;
    updateStatus();
    renderHeader();
    renderParticipants(state.currentRoomParticipants || []);
    renderRegistryDirectory();
    renderFriends();
  } catch (err) {
    window.alert(`Display group update failed: ${err.message}`);
  } finally {
    state.profileDisplayGroupBusy = false;
    renderProfile();
  }
}

async function grantRegistryIdentityBadge(identityId, badgeId) {
  if (!identityId || !badgeId || !state.session?.identity_id || state.registryBadgeActionBusy) return;
  state.registryBadgeActionBusy = true;
  deferPanelRender('registry', renderRegistryDirectory);
  try {
    await runAgentCommand('grant_registry_badge', {
      identity_id: identityId,
      badge_id: badgeId,
      acting_identity_id: state.session.identity_id,
      metadata: {},
    });
    await refreshRegistryDirectory(state.registryQuery);
    if (identityId === state.session.identity_id) {
      await refreshStatus();
    }
  } catch (err) {
    window.alert(`Badge grant failed: ${err.message}`);
  } finally {
    state.registryBadgeActionBusy = false;
    deferPanelRender('registry', renderRegistryDirectory);
  }
}

async function revokeRegistryIdentityBadge(identityId, badgeId) {
  if (!identityId || !badgeId || !state.session?.identity_id || state.registryBadgeActionBusy) return;
  state.registryBadgeActionBusy = true;
  deferPanelRender('registry', renderRegistryDirectory);
  try {
    await runAgentCommand('revoke_registry_badge', {
      identity_id: identityId,
      badge_id: badgeId,
      acting_identity_id: state.session.identity_id,
    });
    await refreshRegistryDirectory(state.registryQuery);
    if (identityId === state.session.identity_id) {
      await refreshStatus();
    }
  } catch (err) {
    window.alert(`Badge revoke failed: ${err.message}`);
  } finally {
    state.registryBadgeActionBusy = false;
    deferPanelRender('registry', renderRegistryDirectory);
  }
}

function appendRegistrySection(parent, title, items, labelFn) {
  const section = document.createElement('div');
  section.className = 'plugin-card';

  const heading = document.createElement('div');
  heading.className = 'plugin-title';
  heading.textContent = `${title} • ${items.length}`;
  section.appendChild(heading);

  if (!items.length) {
    const empty = document.createElement('div');
    empty.className = 'empty-note';
    empty.textContent = 'No matches.';
    section.appendChild(empty);
    parent.appendChild(section);
    return;
  }

  for (const item of items) {
    const card = document.createElement('div');
    card.className = 'plugin-card';

    if (title === 'Badges') {
      appendTitleWithBadge(
        card,
        item.display_name || item.badge_key || item.badge_id,
        item,
      );
    } else {
      appendTitleWithBadges(
        card,
        identityDisplayName(item, item.group_key || item.node_id || item.identity_id),
        title === 'Identities' ? displayedBadges(item, item.identity_id) : [],
      );
    }

    const meta = document.createElement('div');
    meta.className = 'plugin-meta';
    meta.textContent = labelFn(item);
    card.appendChild(meta);

    if (title === 'Nodes') {
      const validation = document.createElement('div');
      validation.className = 'plugin-meta';
      validation.textContent = nodeDirectoryValidationSummary(item);
      card.appendChild(validation);
    }

    if (title === 'Identities') {
      appendBadgeDetails(card, item, item.identity_id);
    }
    if (title === 'Badges' && item.description) {
      const detail = document.createElement('div');
      detail.className = 'plugin-meta';
      detail.textContent = item.description;
      card.appendChild(detail);
    }

    for (const line of profileSummaryLines(item)) {
      const detail = document.createElement('div');
      detail.className = 'plugin-meta';
      detail.textContent = line;
      card.appendChild(detail);
    }

    if (title === 'Identities' && sessionCanManageCanonicalBadges() && state.registryBadgeCatalog.length) {
      const actions = document.createElement('div');
      actions.className = 'object-action-row';

      const select = document.createElement('select');
      for (const badge of state.registryBadgeCatalog) {
        const option = document.createElement('option');
        option.value = String(badge.badge_id || '');
        option.textContent = badgeLabel(badge) || badge.display_name || badge.badge_key || option.value;
        select.appendChild(option);
      }
      actions.appendChild(select);

      const grantedBadgeIds = grantedBadgeIdSet(item);
      const actionButton = document.createElement('button');
      actionButton.type = 'button';
      actionButton.className = 'ghost-btn';
      const syncButtonLabel = () => {
        const selectedBadgeId = select.value;
        const granted = grantedBadgeIds.has(selectedBadgeId);
        actionButton.textContent = state.registryBadgeActionBusy
          ? 'Working...'
          : (granted ? 'Revoke badge' : 'Grant badge');
        actionButton.disabled = state.registryBadgeActionBusy;
      };
      select.addEventListener('change', syncButtonLabel);
      actionButton.addEventListener('click', async () => {
        if (grantedBadgeIds.has(select.value)) {
          await revokeRegistryIdentityBadge(item.identity_id, select.value);
        } else {
          await grantRegistryIdentityBadge(item.identity_id, select.value);
        }
      });
      syncButtonLabel();
      actions.appendChild(actionButton);
      card.appendChild(actions);
    }

    if (title === 'Identities' && state.session?.identity_id && item.identity_id !== state.session.identity_id) {
      const actions = document.createElement('div');
      actions.className = 'object-action-row';
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'ghost-btn';
      button.textContent = state.friendActionBusy ? 'Working...' : 'Send friend request';
      button.disabled = state.friendActionBusy;
      button.addEventListener('click', async () => {
        await sendFriendRequest(item.identity_id);
      });
      actions.appendChild(button);
      card.appendChild(actions);
    }

    section.appendChild(card);
  }

  parent.appendChild(section);
}

function renderRegistryDirectory() {
  const input = document.getElementById('registry-search-input');
  const button = document.getElementById('registry-search-btn');
  const el = document.getElementById('registry-directory');
  if (!el || !input || !button) return;

  input.value = state.registryQuery;
  button.disabled = state.registryBusy;
  button.textContent = state.registryBusy ? 'Loading...' : 'Search';
  el.innerHTML = '';

  if (state.registryError) {
    const error = document.createElement('div');
    error.className = 'empty-note';
    error.textContent = `Registry search failed: ${state.registryError}`;
    el.appendChild(error);
    return;
  }

  if (!state.registryQuery) {
    const note = document.createElement('div');
    note.className = 'empty-note';
    note.textContent = 'Enter a search term to look up identities, nodes, or network groups.';
    el.appendChild(note);
    return;
  }

  if (
    state.registryBusy
    && !state.registryDirectory.identities.length
    && !state.registryDirectory.nodes.length
    && !state.registryDirectory.relays.length
    && !state.registryDirectory.networkGroups.length
    && !state.registryDirectory.badges.length
  ) {
    const loading = document.createElement('div');
    loading.className = 'empty-note';
    loading.textContent = 'Loading registry directory...';
    el.appendChild(loading);
    return;
  }

  appendRegistrySection(
    el,
    'Identities',
    state.registryDirectory.identities || [],
    (item) => `${item.identity_kind || 'identity'} • ${item.canonical_name_key || item.identity_id}`,
  );
  if ((state.registryDirectory.nodes || []).length) {
    const summaryText = nodeDirectorySummaryText(state.registryDirectorySummary);
    if (summaryText) {
      const summary = document.createElement('div');
      summary.className = 'plugin-meta';
      summary.textContent = `Node directory status: ${summaryText}`;
      el.appendChild(summary);
    }
  }
  appendRegistrySection(
    el,
    'Nodes',
    state.registryDirectory.nodes || [],
    (item) => `${item.public_access_mode || 'unknown'} • ${item.endpoint || item.node_id}`,
  );
  appendRegistrySection(
    el,
    'Relays',
    state.registryDirectory.relays || [],
    (item) => `${item.qualification_mode || 'community'} • ${item.endpoint || item.relay_id}`,
  );
  appendRegistrySection(
    el,
    'Network groups',
    state.registryDirectory.networkGroups || [],
    (item) => `${item.visibility || 'private'} • ${item.group_key || item.group_id}`,
  );
  appendRegistrySection(
    el,
    'Badges',
    state.registryDirectory.badges || [],
    (item) => `${item.status || 'active'} • ${item.badge_key || item.badge_id}`,
  );
}

async function createGroup() {
  const displayName = window.prompt('Group name');
  if (!displayName) return;
  try {
    await runAgentCommand('create_group', {
      display_name: displayName.trim(),
      description: '',
      image_url: '',
      group_scope: 'local',
      visibility: 'private',
      metadata: {},
    });
    await refreshGroups();
    await refreshPlugins();
  } catch (err) {
    console.error('[group-create]', err);
    window.alert(`Group creation failed: ${err.message}`);
  }
}

async function deleteGroup(groupId, displayName) {
  if (!groupId) return;
  if (!window.confirm(`Delete local group ${displayName || groupId}?`)) return;
  try {
    await runAgentCommand('delete_group', { group_id: groupId });
    await refreshGroups();
    await refreshPlugins();
    await refreshStatus();
  } catch (err) {
    console.error('[group-delete]', err);
    window.alert(`Group deletion failed: ${err.message}`);
  }
}

async function createRegistryNetworkGroup() {
  const displayName = window.prompt('Network group name');
  if (!displayName) return;
  try {
    await runAgentCommand('create_network_group', {
      display_name: displayName.trim(),
      description: '',
      image_url: '',
      visibility: 'private',
      profile: {},
      metadata: {},
    });
    await refreshGroups();
    await refreshRegistryDirectory(state.registryQuery);
  } catch (err) {
    console.error('[registry-group-create]', err);
    window.alert(`Network group creation failed: ${err.message}`);
  }
}

async function deleteRegistryNetworkGroup(groupId, displayName) {
  if (!groupId) return;
  if (!window.confirm(`Delete network group ${displayName || groupId}?`)) return;
  try {
    await runAgentCommand('delete_network_group', { group_id: groupId });
    await refreshGroups();
    await refreshRegistryDirectory(state.registryQuery);
    await refreshStatus();
  } catch (err) {
    console.error('[registry-group-delete]', err);
    window.alert(`Network group deletion failed: ${err.message}`);
  }
}

async function createGovernanceRole(groupId) {
  if (!groupId) return;
  const displayName = window.prompt('Role display name');
  if (!displayName) return;
  const title = window.prompt('Role title', '') || '';
  const permissions = Array.from(
    document.querySelectorAll(`input[data-governance-permission="${groupId}"]:checked`),
  )
    .map((item) => item.value.trim())
    .filter(Boolean);
  try {
    await runAgentCommand('create_group_role', {
      group_id: groupId,
      display_name: displayName.trim(),
      title,
      permissions,
    });
    await refreshGroups();
    await refreshPlugins();
  } catch (err) {
    console.error('[group-role-create]', err);
    window.alert(`Role creation failed: ${err.message}`);
  }
}

async function addGovernanceMember(groupId) {
  if (!groupId) return;
  const memberIdentityId = state.selectedGovernanceMemberIdentityId;
  if (!memberIdentityId) return;
  const existingMember = (state.groupMembersByGroupId[groupId] || []).find((item) => item.identity_id === memberIdentityId);
  if (existingMember?.membership_state === 'active') {
    window.alert('That identity is already an active member of this group.');
    return;
  }
  try {
    await runAgentCommand('invite_group_member', {
      group_id: groupId,
      member_identity_id: memberIdentityId.trim(),
      membership_state: 'invited',
    });
    window.alert('Invitation sent.');
    await refreshGroups();
    await refreshPlugins();
  } catch (err) {
    console.error('[group-member-add]', err);
    window.alert(`Sending invitation failed: ${err.message}`);
  }
}

async function assignGovernanceRole(groupId, roles) {
  if (!groupId || !Array.isArray(roles) || !roles.length) return;
  const memberIdentityId = state.selectedGovernanceMemberIdentityId;
  if (!memberIdentityId) return;
  const roleId = state.selectedGovernanceRoleId;
  if (!roleId) return;
  const existingMember = (state.groupMembersByGroupId[groupId] || []).find((item) => item.identity_id === memberIdentityId);
  if (!existingMember || existingMember.membership_state !== 'active') {
    window.alert('Role assignment requires an active member. The invitation must be accepted first.');
    return;
  }
  try {
    await runAgentCommand('assign_group_role', {
      group_id: groupId,
      member_identity_id: memberIdentityId.trim(),
      role_id: roleId.trim(),
    });
    await refreshGroups();
    await refreshPlugins();
  } catch (err) {
    console.error('[group-role-assign]', err);
    window.alert(`Role assignment failed: ${err.message}`);
  }
}

async function unassignGovernanceRole(groupId, memberIdentityId, roleId) {
  if (!groupId || !memberIdentityId || !roleId) return;
  try {
    await runAgentCommand('unassign_group_role', {
      group_id: groupId,
      member_identity_id: memberIdentityId.trim(),
      role_id: roleId.trim(),
    });
    await refreshGroups();
    await refreshPlugins();
  } catch (err) {
    console.error('[group-role-unassign]', err);
    window.alert(`Role removal failed: ${err.message}`);
  }
}

async function createRegistryGroupRole(groupId) {
  if (!groupId) return;
  const displayName = window.prompt('Role display name');
  if (!displayName) return;
  const title = window.prompt('Role title', '') || '';
  const permissions = Array.from(
    document.querySelectorAll(`input[data-governance-permission="registry:${groupId}"]:checked`),
  )
    .map((item) => item.value.trim())
    .filter(Boolean);
  try {
    await runAgentCommand('create_network_group_role', {
      group_id: groupId,
      display_name: displayName.trim(),
      title,
      permissions,
    });
    await refreshGroups();
  } catch (err) {
    console.error('[registry-group-role-create]', err);
    window.alert(`Network group role creation failed: ${err.message}`);
  }
}

async function updateRegistryGroupSurnameOverlay(groupId, surnameOverlay) {
  if (!groupId || state.registryGroupSurnameBusyGroupId) return;
  state.registryGroupSurnameBusyGroupId = groupId;
  renderGroups();
  try {
    await runAgentCommand('update_network_group_surname_overlay', {
      group_id: groupId,
      surname_overlay: String(surnameOverlay || '').trim(),
    });
    state.registryGroupSurnameOverlayDraftByGroupId[groupId] = String(surnameOverlay || '').trim();
    await refreshGroups();
    await refreshStatus();
    if (state.registryQuery) {
      await refreshRegistryDirectory(state.registryQuery);
    }
  } catch (err) {
    console.error('[registry-group-surname-overlay]', err);
    window.alert(`Network group surname update failed: ${err.message}`);
  } finally {
    state.registryGroupSurnameBusyGroupId = '';
    renderGroups();
  }
}

async function inviteRegistryGroupMember(groupId) {
  if (!groupId) return;
  const memberIdentityId = state.selectedRegistryGroupMemberIdentityIdByGroupId[groupId];
  if (!memberIdentityId) return;
  const members = state.registryGroupMembersByGroupId[groupId] || [];
  const existingMember = members.find((item) => item.identity_id === memberIdentityId) || null;
  if (existingMember?.membership_state === 'active') {
    window.alert('That identity is already an active member of this network group.');
    return;
  }
  try {
    await runAgentCommand('invite_network_group_member', {
      group_id: groupId,
      member_identity_id: memberIdentityId.trim(),
    });
    window.alert('Invitation sent.');
    await refreshGroups();
  } catch (err) {
    console.error('[registry-group-member-invite]', err);
    window.alert(`Network group invitation failed: ${err.message}`);
  }
}

async function assignRegistryGroupRole(groupId) {
  if (!groupId) return;
  const memberIdentityId = state.selectedRegistryGroupMemberIdentityIdByGroupId[groupId];
  const roleId = state.selectedRegistryGroupRoleIdByGroupId[groupId];
  if (!memberIdentityId || !roleId) return;
  const members = state.registryGroupMembersByGroupId[groupId] || [];
  const existingMember = members.find((item) => item.identity_id === memberIdentityId) || null;
  if (!existingMember || existingMember.membership_state !== 'active') {
    window.alert('Role assignment requires an active member. The invitation must be accepted first.');
    return;
  }
  try {
    await runAgentCommand('assign_network_group_role', {
      group_id: groupId,
      member_identity_id: memberIdentityId.trim(),
      role_id: roleId.trim(),
    });
    await refreshGroups();
  } catch (err) {
    console.error('[registry-group-role-assign]', err);
    window.alert(`Network group role assignment failed: ${err.message}`);
  }
}

async function unassignRegistryGroupRole(groupId, memberIdentityId, roleId) {
  if (!groupId || !memberIdentityId || !roleId) return;
  try {
    await runAgentCommand('unassign_network_group_role', {
      group_id: groupId,
      member_identity_id: memberIdentityId.trim(),
      role_id: roleId.trim(),
    });
    await refreshGroups();
  } catch (err) {
    console.error('[registry-group-role-unassign]', err);
    window.alert(`Network group role removal failed: ${err.message}`);
  }
}

async function acceptRegistryGroupInvitation(groupId) {
  if (!groupId) return;
  try {
    await runAgentCommand('accept_network_group_invite', { group_id: groupId });
    await refreshGroups();
    await refreshStatus();
  } catch (err) {
    console.error('[registry-group-invitation-accept]', err);
    window.alert(`Accepting network group invitation failed: ${err.message}`);
  }
}

async function declineRegistryGroupInvitation(groupId) {
  if (!groupId) return;
  try {
    await runAgentCommand('decline_network_group_invite', { group_id: groupId });
    await refreshGroups();
    await refreshStatus();
  } catch (err) {
    console.error('[registry-group-invitation-decline]', err);
    window.alert(`Declining network group invitation failed: ${err.message}`);
  }
}

async function acceptRequest(requestId) {
  if (!requestId || state.requestActionBusy) return;
  state.requestActionBusy = true;
  renderRequests();
  try {
    await runAgentCommand('accept_request', { request_id: requestId });
    await refreshRequests();
    await refreshGroups();
    await refreshFriends();
    await refreshStatus();
  } catch (err) {
    console.error('[request-accept]', err);
    window.alert(`Accepting request failed: ${err.message}`);
  } finally {
    state.requestActionBusy = false;
    renderRequests();
  }
}

async function declineRequest(requestId) {
  if (!requestId || state.requestActionBusy) return;
  state.requestActionBusy = true;
  renderRequests();
  try {
    await runAgentCommand('decline_request', { request_id: requestId });
    await refreshRequests();
    await refreshGroups();
    await refreshFriends();
    await refreshStatus();
  } catch (err) {
    console.error('[request-decline]', err);
    window.alert(`Declining request failed: ${err.message}`);
  } finally {
    state.requestActionBusy = false;
    renderRequests();
  }
}

function requestDisplayName(item) {
  if (item.request_kind === 'group.membership') {
    const group = (state.groupsList || []).find((entry) => entry.group_id === item.subject_ref);
    return group?.display_name || item.subject_ref || item.request_id;
  }
  if (item.request_kind === 'network_group.membership') {
    return item.group_display_name || item.subject_ref || item.request_id;
  }
  if (item.request_kind === 'friend.request') {
    return item.sender_display_name || item.sender_identity_id || item.request_id;
  }
  return item.subject_ref || item.request_id;
}

function requestSummaryLines(item) {
  const lines = [];
  if (item.sender_display_name) {
    lines.push(`From ${item.sender_display_name}`);
  }
  lines.push(item.request_kind || 'request');
  if (item.request_kind === 'friend.request') {
    lines.push('Friend request');
  }
  if (item.request_kind === 'network_group.membership') {
    lines.push('Network group invitation');
  }
  if (item.subject_kind) {
    lines.push(`Subject: ${item.subject_kind}`);
  }
  if (item.whitelist_expires_at) {
    lines.push(`Expires ${formatDateTime(item.whitelist_expires_at)}`);
  }
  const payload = item.payload || {};
  if (Array.isArray(payload.requested_streams) && payload.requested_streams.length) {
    lines.push(`Streams: ${payload.requested_streams.join(', ')}`);
  }
  return lines;
}

function renderRequests() {
  const el = document.getElementById('request-list');
  if (!el) return;
  el.innerHTML = '';

  if (state.requestsError) {
    const error = document.createElement('div');
    error.className = 'empty-note';
    error.textContent = `Request load failed: ${state.requestsError}`;
    el.appendChild(error);
    return;
  }

  if (!Array.isArray(state.requestsList) || !state.requestsList.length) {
    const empty = document.createElement('div');
    empty.className = 'empty-note';
    empty.textContent = 'No pending requests.';
    el.appendChild(empty);
    return;
  }

  for (const item of state.requestsList) {
    const card = document.createElement('div');
    card.className = 'plugin-card';

    const title = document.createElement('div');
    title.className = 'plugin-title';
    title.textContent = requestDisplayName(item);
    card.appendChild(title);

    const meta = document.createElement('div');
    meta.className = 'plugin-meta';
    meta.textContent = `${item.request_kind || 'request'} • ${item.request_state || 'pending'}`;
    card.appendChild(meta);

    for (const line of requestSummaryLines(item)) {
      const detail = document.createElement('div');
      detail.className = 'plugin-meta';
      detail.textContent = line;
      card.appendChild(detail);
    }

    const actions = document.createElement('div');
    actions.className = 'object-action-row';

    const acceptButton = document.createElement('button');
    acceptButton.type = 'button';
    acceptButton.className = 'primary-btn';
    acceptButton.textContent = state.requestActionBusy ? 'Working...' : 'Accept';
    acceptButton.disabled = state.requestActionBusy;
    acceptButton.addEventListener('click', async () => {
      await acceptRequest(item.request_id);
    });
    actions.appendChild(acceptButton);

    const declineButton = document.createElement('button');
    declineButton.type = 'button';
    declineButton.className = 'ghost-btn';
    declineButton.textContent = state.requestActionBusy ? 'Working...' : 'Decline';
    declineButton.disabled = state.requestActionBusy;
    declineButton.addEventListener('click', async () => {
      await declineRequest(item.request_id);
    });
    actions.appendChild(declineButton);

    card.appendChild(actions);
    el.appendChild(card);
  }
}

function renderFriends() {
  const el = document.getElementById('friend-list');
  if (!el) return;
  el.innerHTML = '';

  if (!Array.isArray(state.friendsList) || !state.friendsList.length) {
    const empty = document.createElement('div');
    empty.className = 'empty-note';
    empty.textContent = 'No friends yet.';
    el.appendChild(empty);
    return;
  }

  for (const friend of state.friendsList) {
    const card = document.createElement('div');
    card.className = 'plugin-card';

    appendTitleWithBadges(
      card,
      identityDisplayName(friend, friend.friend_identity_id),
      displayedBadges(friend, friend.friend_identity_id),
    );

    const meta = document.createElement('div');
    meta.className = 'plugin-meta';
    const status = friend.online ? 'online' : 'offline';
    const roomCount = Number(friend.active_room_count || 0);
    meta.textContent = `${status} • ${friend.identity_kind || 'identity'}${roomCount > 0 ? ` • ${roomCount} room${roomCount === 1 ? '' : 's'}` : ''}`;
    card.appendChild(meta);

    appendBadgeDetails(card, friend, friend.friend_identity_id);

    const detail = document.createElement('div');
    detail.className = 'plugin-meta';
    detail.textContent = friend.friend_identity_id;
    card.appendChild(detail);

    const actions = document.createElement('div');
    actions.className = 'object-action-row';
    const removeButton = document.createElement('button');
    removeButton.type = 'button';
    removeButton.className = 'ghost-btn';
    removeButton.textContent = state.friendActionBusy ? 'Working...' : 'Remove';
    removeButton.disabled = state.friendActionBusy;
    removeButton.addEventListener('click', async () => {
      await removeFriend(friend.friend_identity_id);
    });
    actions.appendChild(removeButton);
    card.appendChild(actions);

    el.appendChild(card);
  }
}

async function sendFriendRequest(targetIdentityId) {
  if (!targetIdentityId || state.friendActionBusy) return;
  state.friendActionBusy = true;
  renderFriends();
  renderRegistryDirectory();
  try {
    await runAgentCommand('send_friend_request', { target_identity_id: targetIdentityId });
    window.alert('Friend request sent.');
    await refreshRequests();
  } catch (err) {
    console.error('[friend-request]', err);
    window.alert(`Friend request failed: ${err.message}`);
  } finally {
    state.friendActionBusy = false;
    renderFriends();
    renderRegistryDirectory();
  }
}

async function removeFriend(friendIdentityId) {
  if (!friendIdentityId || state.friendActionBusy) return;
  state.friendActionBusy = true;
  renderFriends();
  renderRegistryDirectory();
  try {
    await runAgentCommand('remove_friend', { friend_identity_id: friendIdentityId });
    await refreshFriends();
  } catch (err) {
    console.error('[friend-remove]', err);
    window.alert(`Removing friend failed: ${err.message}`);
  } finally {
    state.friendActionBusy = false;
    renderFriends();
    renderRegistryDirectory();
  }
}

async function setNodeGoverningGroup(groupId, groupScope = 'local') {
  if (state.governanceActionBusy) return;
  state.governanceActionBusy = true;
  renderPlugins();
  try {
    await runAgentCommand('set_governing_group', {
      group_id: groupId || null,
      group_scope: groupScope || 'local',
    });
    await refreshPlugins();
  } catch (err) {
    console.error('[node-governance-group]', err);
    window.alert(`Node governance update failed: ${err.message}`);
  } finally {
    state.governanceActionBusy = false;
    renderPlugins();
  }
}

function formatScopedGroupLabel(group) {
  if (!group) return 'Unknown group';
  const displayName = String(group.display_name || group.group_key || group.group_id || 'Unknown').trim();
  const scope = String(group.group_scope || 'local').trim().toLowerCase() || 'local';
  const key = String(group.group_key || '').trim();
  return key ? `${displayName} [${scope}] • ${key}` : `${displayName} [${scope}]`;
}

async function setNodePluginRolePolicy(pluginId, roleId, accessMode) {
  if (!pluginId || !roleId || state.governanceActionBusy) return;
  state.governanceActionBusy = true;
  renderPlugins();
  try {
    await runAgentCommand('set_node_plugin_role_policy', {
      plugin_id: pluginId,
      role_id: roleId,
      access_mode: accessMode,
    });
    await refreshPlugins();
  } catch (err) {
    console.error('[node-plugin-role-policy]', err);
    window.alert(`Node plugin role policy update failed: ${err.message}`);
  } finally {
    state.governanceActionBusy = false;
    renderPlugins();
  }
}

async function setPluginStatus(pluginId, status) {
  if (!pluginId || state.pluginActionBusy) return;
  state.pluginActionBusy = true;
  renderPlugins();
  try {
    await runAgentCommand('set_plugin_status', { plugin_id: pluginId, status });
    await refreshPlugins();
  } catch (err) {
    console.error('[plugin-status]', err);
    window.alert(`Plugin update failed: ${err.message}`);
  } finally {
    state.pluginActionBusy = false;
    renderPlugins();
  }
}

async function startPluginResident(pluginId) {
  if (!pluginId || state.pluginActionBusy) return;
  state.pluginActionBusy = true;
  renderPlugins();
  try {
    await runAgentCommand('start_plugin_resident', {
      plugin_id: pluginId,
      lifetime_seconds: 3600,
      signals: ['resident.wake'],
    });
    await refreshPlugins();
  } catch (err) {
    console.error('[plugin-resident]', err);
    window.alert(`Plugin process start failed: ${err.message}`);
  } finally {
    state.pluginActionBusy = false;
    renderPlugins();
  }
}

async function stopPluginResident(pluginId) {
  if (!pluginId || state.pluginActionBusy) return;
  state.pluginActionBusy = true;
  renderPlugins();
  try {
    await runAgentCommand('stop_plugin_resident', { plugin_id: pluginId });
    await refreshPlugins();
  } catch (err) {
    console.error('[plugin-resident]', err);
    window.alert(`Plugin process stop failed: ${err.message}`);
  } finally {
    state.pluginActionBusy = false;
    renderPlugins();
  }
}

async function setPluginPermissionState(pluginId, permissionId, permissionState) {
  if (!pluginId || !permissionId || state.pluginActionBusy) return;
  state.pluginActionBusy = true;
  renderPlugins();
  try {
    await runAgentCommand('set_plugin_permission_state', {
      plugin_id: pluginId,
      permission_id: permissionId,
      state: permissionState,
    });
    await refreshPlugins();
  } catch (err) {
    console.error('[plugin-permission]', err);
    window.alert(`Plugin permission update failed: ${err.message}`);
  } finally {
    state.pluginActionBusy = false;
    renderPlugins();
  }
}

async function dispatchPluginCommand(pluginId, command, params = {}, activationScope = {}) {
  if (!pluginId || !command || state.pluginActionBusy) return null;
  state.pluginActionBusy = true;
  renderPlugins();
  try {
    const item = await runAgentCommand('dispatch_plugin_command', {
      plugin_id: pluginId,
      command,
      params,
      activation_scope: activationScope,
    });
    if (item) {
      state.pluginCommandResultsByPluginId[pluginId] = item.result || {};
    }
    return item;
  } catch (err) {
    console.error('[plugin-command]', err);
    window.alert(`Plugin command failed: ${err.message}`);
    return null;
  } finally {
    state.pluginActionBusy = false;
    renderPlugins();
  }
}


function pluginActionLabel(plugin) {
  switch (plugin.status) {
    case 'enabled':
      return 'Enabled';
    case 'installed':
      return 'Installed';
    case 'disabled':
      return 'Disabled';
    default:
      return 'Discovered';
  }
}

function renderPlugins() {
  const governanceEl = document.getElementById('plugin-governance');
  const el = document.getElementById('plugin-list');
  governanceEl.innerHTML = '';
  el.innerHTML = '';
  const governance = state.nodeGovernance || null;
  if (governance) {
    const governanceCard = document.createElement('div');
    governanceCard.className = 'plugin-card';

    const title = document.createElement('div');
    title.className = 'plugin-title';
    title.textContent = 'Node governance';
    governanceCard.appendChild(title);

    const meta = document.createElement('div');
    meta.className = 'plugin-meta';
    const activeGroup = governance.governing_group ? formatScopedGroupLabel(governance.governing_group) : 'owner only';
    const activeScope = governance.governing_group_scope || 'local';
    meta.textContent = `Governing group: ${activeGroup}${governance.governing_group ? ` • ${activeScope}` : ''}`;
    governanceCard.appendChild(meta);

    const groups = Array.isArray(governance.groups) ? governance.groups : [];
    if (groups.length) {
      const row = document.createElement('div');
      row.className = 'object-action-row';

      const select = document.createElement('select');
      select.id = 'node-governance-group-select';
      select.className = 'object-action-select';
      const empty = document.createElement('option');
      empty.value = '';
      empty.textContent = 'Owner only';
      select.appendChild(empty);
      for (const group of groups) {
        const option = document.createElement('option');
        option.value = JSON.stringify({ group_id: group.group_id, group_scope: group.group_scope || 'local' });
        option.textContent = formatScopedGroupLabel(group);
        if (
          group.group_id === governance.governing_group_id
          && (group.group_scope || 'local') === (governance.governing_group_scope || 'local')
        ) {
          option.selected = true;
        }
        select.appendChild(option);
      }
      row.appendChild(select);

      const assign = document.createElement('button');
      assign.type = 'button';
      assign.className = 'primary-btn';
      assign.textContent = state.governanceActionBusy ? 'Working...' : 'Set group';
      assign.disabled = state.governanceActionBusy;
      assign.addEventListener('click', async () => {
        const selected = select.value ? JSON.parse(select.value) : null;
        await setNodeGoverningGroup(selected?.group_id || null, selected?.group_scope || 'local');
      });
      row.appendChild(assign);

      const clear = document.createElement('button');
      clear.type = 'button';
      clear.className = 'ghost-btn';
      clear.textContent = 'Clear';
      clear.disabled = state.governanceActionBusy || !governance.governing_group_id;
      clear.addEventListener('click', async () => {
        await setNodeGoverningGroup(null, 'local');
      });
      row.appendChild(clear);

      governanceCard.appendChild(row);
    }

    governanceEl.appendChild(governanceCard);
  }

  const plugins = state.pluginsList || [];
  if (!plugins.length) {
    el.innerHTML = '<div class="empty-note">Nothing extra is installed.</div>';
    return;
  }
  for (const plugin of plugins) {
    const manifest = plugin.manifest || {};
    const metadata = manifest.metadata || {};
    const runtimeContract = manifest.runtime_contract || {};
    const card = document.createElement('div');
    card.className = `plugin-card${plugin.required ? ' required' : ''}`;
    const title = document.createElement('div');
    title.className = 'plugin-title';
    title.textContent = manifest.display_name || plugin.plugin_id;
    const meta = document.createElement('div');
    meta.className = 'plugin-meta';
    const statusText = `${pluginActionLabel(plugin)} • ${plugin.required ? 'required' : 'optional'}`;
    const creator = manifest.creator_display_name ? ` • ${manifest.creator_display_name}` : '';
    const version = manifest.version ? ` • v${manifest.version}` : '';
    meta.textContent = `${plugin.plugin_id} • ${statusText}${creator}${version}`;
    card.append(title, meta);

    if (metadata.description) {
      const description = document.createElement('div');
      description.className = 'plugin-meta';
      description.textContent = metadata.description;
      card.appendChild(description);
    }

    const capabilityMeta = document.createElement('div');
    capabilityMeta.className = 'plugin-meta';
    const permissions = Array.isArray(plugin.permissions) && plugin.permissions.length
      ? plugin.permissions.map((item) => `${item.permission_id}:${item.state}`).join(', ')
      : 'none';
    const features = Array.isArray(manifest.subscribable_features) && manifest.subscribable_features.length
      ? manifest.subscribable_features.join(', ')
      : 'none';
    capabilityMeta.textContent = `Permissions: ${permissions} • Event subscriptions: ${features}`;
    card.appendChild(capabilityMeta);

    const contractMeta = document.createElement('div');
    contractMeta.className = 'plugin-meta';
    const storageDb = plugin.plugin_storage?.state_db ? plugin.plugin_storage.state_db.split('/').slice(-2).join('/') : 'none';
    const executionMode = plugin.plugin_runtime?.execution_mode || 'manifest_only';
    const sandboxBackend = plugin.plugin_runtime?.sandbox_backend || 'none';
    contractMeta.textContent = `Sandbox: ${runtimeContract.sandbox_required === true ? 'required' : 'missing'} • Exec: ${executionMode} via ${sandboxBackend} • Host API: ${runtimeContract.host_api_access || 'unknown'} • Interop: ${runtimeContract.interop_mode || 'unknown'} • Storage: ${storageDb}`;
    card.appendChild(contractMeta);

    const governingRoles = Array.isArray(governance?.governing_group?.roles) ? governance.governing_group.roles : [];
    const activePolicies = new Map(
      Array.isArray(plugin.governance?.policies)
        ? plugin.governance.policies.map((item) => [item.role_id, item.access_mode])
        : [],
    );
    if (governingRoles.length) {
      const governanceMeta = document.createElement('div');
      governanceMeta.className = 'plugin-meta';
      governanceMeta.textContent = `Role policy source: ${formatScopedGroupLabel(governance.governing_group)}`;
      card.appendChild(governanceMeta);

      for (const role of governingRoles) {
        const policyRow = document.createElement('div');
        policyRow.className = 'object-action-row';

        const policyLabel = document.createElement('div');
        policyLabel.className = 'object-action-label';
        const currentMode = activePolicies.get(role.role_id) || 'inherit';
        const roleTitle = role.title ? ` • ${role.title}` : '';
        policyLabel.textContent = `${role.display_name}${roleTitle} • ${currentMode}`;
        policyRow.appendChild(policyLabel);

        for (const [label, mode] of [['Inherit', 'inherit'], ['Allow', 'allow'], ['Deny', 'deny']]) {
          const button = document.createElement('button');
          button.type = 'button';
          button.className = mode === 'allow' ? 'primary-btn' : 'ghost-btn';
          button.textContent = state.governanceActionBusy ? 'Working...' : label;
          button.disabled = state.governanceActionBusy || currentMode === mode;
          button.addEventListener('click', async () => {
            await setNodePluginRolePolicy(plugin.plugin_id, role.role_id, mode);
          });
          policyRow.appendChild(button);
        }
        card.appendChild(policyRow);
      }
    }

    if (!plugin.runtime_contract_ok) {
      const warning = document.createElement('div');
      warning.className = 'plugin-meta';
      warning.textContent = `Contract blocked: ${(plugin.runtime_contract_errors || []).join(', ')}`;
      card.appendChild(warning);
    }

    if (Array.isArray(plugin.missing_required_permissions) && plugin.missing_required_permissions.length) {
      const warning = document.createElement('div');
      warning.className = 'plugin-meta';
      warning.textContent = `Permission blocked: ${plugin.missing_required_permissions.join(', ')}`;
      card.appendChild(warning);
    }

    if (Array.isArray(plugin.permissions) && plugin.permissions.length) {
      for (const permission of plugin.permissions) {
        const permissionRow = document.createElement('div');
        permissionRow.className = 'object-action-row';

        const permissionLabel = document.createElement('div');
        permissionLabel.className = 'object-action-label';
        permissionLabel.textContent = `${permission.label || permission.permission_id} • ${permission.state}`;
        permissionRow.appendChild(permissionLabel);

        for (const [label, value] of [['Grant', 'granted'], ['Deny', 'denied'], ['Revoke', 'revoked']]) {
          const button = document.createElement('button');
          button.type = 'button';
          button.className = value === 'granted' ? 'primary-btn' : 'ghost-btn';
          button.textContent = state.pluginActionBusy ? 'Working...' : label;
          button.disabled = state.pluginActionBusy || permission.state === value;
          button.addEventListener('click', async () => {
            await setPluginPermissionState(plugin.plugin_id, permission.permission_id, value);
          });
          permissionRow.appendChild(button);
        }

        if (permission.description) {
          permissionRow.title = permission.description;
        }
        card.appendChild(permissionRow);
      }
    }

    const actionRow = document.createElement('div');
    actionRow.className = 'object-action-row';

    const statusPill = document.createElement('div');
    statusPill.className = 'object-action-label';
    statusPill.textContent = plugin.status || 'discovered';
    actionRow.appendChild(statusPill);

    const permissionBlocked = Array.isArray(plugin.missing_required_permissions) && plugin.missing_required_permissions.length > 0;
    const actions = [];
    if (plugin.status === 'discovered') {
      actions.push(['Install', 'installed', !plugin.runtime_contract_ok || permissionBlocked]);
    } else if (plugin.status === 'installed') {
      actions.push(['Enable', 'enabled', !plugin.runtime_contract_ok || permissionBlocked]);
      actions.push(['Uninstall', 'discovered', Boolean(plugin.required)]);
    } else if (plugin.status === 'enabled') {
      actions.push(['Disable', 'disabled', Boolean(plugin.required)]);
    } else if (plugin.status === 'disabled') {
      actions.push(['Enable', 'enabled', !plugin.runtime_contract_ok || permissionBlocked]);
      actions.push(['Uninstall', 'discovered', Boolean(plugin.required)]);
    }

    for (const [label, status, blocked] of actions) {
      const action = document.createElement('button');
      action.type = 'button';
      action.className = label === 'Enable' || label === 'Install' ? 'primary-btn' : 'ghost-btn';
      action.textContent = state.pluginActionBusy ? 'Working...' : label;
      action.disabled = state.pluginActionBusy || blocked;
      if (blocked && plugin.required) {
        action.title = 'Required plugins cannot be disabled or uninstalled from the default manager.';
      } else if (blocked && !plugin.runtime_contract_ok) {
        action.title = `Blocked by runtime contract: ${(plugin.runtime_contract_errors || []).join(', ')}`;
      } else if (blocked && Array.isArray(plugin.missing_required_permissions) && plugin.missing_required_permissions.length) {
        action.title = `Grant required permissions first: ${plugin.missing_required_permissions.join(', ')}`;
      }
      action.addEventListener('click', async () => {
        await setPluginStatus(plugin.plugin_id, status);
      });
      actionRow.appendChild(action);
    }

    if (plugin.status === 'enabled') {
      const keep = document.createElement('button');
      keep.type = 'button';
      keep.className = 'ghost-btn';
      keep.textContent = state.pluginActionBusy ? 'Working...' : 'Keep process';
      keep.disabled = state.pluginActionBusy;
      keep.title = 'Keep one sandboxed process for one hour. It wakes on resident.wake. It does not watch join requests.';
      keep.addEventListener('click', async () => {
        await startPluginResident(plugin.plugin_id);
      });
      actionRow.appendChild(keep);
      const stopProcess = document.createElement('button');
      stopProcess.type = 'button';
      stopProcess.className = 'ghost-btn';
      stopProcess.textContent = state.pluginActionBusy ? 'Working...' : 'Stop process';
      stopProcess.disabled = state.pluginActionBusy;
      stopProcess.title = 'Stop the sandboxed process this plugin is keeping.';
      stopProcess.addEventListener('click', async () => {
        await stopPluginResident(plugin.plugin_id);
      });
      actionRow.appendChild(stopProcess);
    }

    card.appendChild(actionRow);
    el.appendChild(card);
  }
}

function renderGroups() {
  const el = document.getElementById('group-list');
  if (!el) return;
  const activeElement = document.activeElement;
  const activeSearchInput = activeElement?.dataset?.groupSearchInput ? activeElement : null;
  const activeSearchId = activeSearchInput?.id || '';
  const selectionStart = activeSearchInput ? activeSearchInput.selectionStart : null;
  const selectionEnd = activeSearchInput ? activeSearchInput.selectionEnd : null;
  if (activeSearchInput) {
    const scope = activeSearchInput.dataset.groupScope;
    const groupId = activeSearchInput.dataset.groupId;
    if (activeSearchInput.dataset.groupSurnameOverlayInput === 'true' && groupId) {
      state.registryGroupSurnameOverlayDraftByGroupId[groupId] = activeSearchInput.value;
    } else if (scope === 'local') {
      state.groupMemberSearchQuery = activeSearchInput.value;
    } else if (scope === 'registry' && groupId) {
      state.registryGroupSearchQueryByGroupId[groupId] = activeSearchInput.value;
    }
  }
  el.innerHTML = '';
  const groups = state.groupsList || [];
  const registryGroups = state.registryGroupsList || [];
  const governance = state.nodeGovernance || null;

  const localHeading = document.createElement('div');
  localHeading.className = 'plugin-meta';
  localHeading.textContent = 'Local groups';
  el.appendChild(localHeading);

  const localCreateRow = document.createElement('div');
  localCreateRow.className = 'object-action-row';
  const createButton = document.createElement('button');
  createButton.type = 'button';
  createButton.className = 'primary-btn';
  createButton.textContent = 'Create local group';
  createButton.addEventListener('click', createGroup);
  localCreateRow.appendChild(createButton);
  el.appendChild(localCreateRow);

  if (!groups.length) {
    const empty = document.createElement('div');
    empty.className = 'empty-note';
    empty.textContent = 'No local groups yet.';
    el.appendChild(empty);
  }

  for (const group of groups) {
    const roles = state.groupRolesByGroupId[group.group_id] || group.roles || [];
    const selectedLocalRoleId = String(state.selectedGovernanceRoleId || '').trim();
    const draftPermissions = new Set(
      selectedLocalRoleId
        ? syncRolePermissionDraft(group.group_id, selectedLocalRoleId, roles)
        : normalizePermissionList(state.governanceRoleDraftPermissions[group.group_id] || []),
    );
    const isOwner = String(group.owner_identity_id || '') === String(state.session?.identity_id || '');
    const canManageLocalGroup = isOwner;
    const isGoverning =
      group.group_id === governance?.governing_group_id
      && (group.group_scope || 'local') === (governance?.governing_group_scope || 'local');
    const card = document.createElement('div');
    card.className = `plugin-card${isGoverning ? ' required' : ''}`;
    const members = state.groupMembersByGroupId[group.group_id] || [];
    const selectedMember = members.find((item) => item.identity_id === state.selectedGovernanceMemberIdentityId) || null;

    const title = document.createElement('div');
    title.className = 'plugin-title';
    title.textContent = formatScopedGroupLabel(group);
    card.appendChild(title);

    const meta = document.createElement('div');
    meta.className = 'plugin-meta';
    const parts = [
      'local',
      group.group_key || group.group_id,
      group.visibility || 'private',
      isGoverning ? 'governing' : '',
    ].filter(Boolean);
    meta.textContent = parts.join(' • ');
    card.appendChild(meta);

    if (group.description) {
      const descriptionMeta = document.createElement('div');
      descriptionMeta.className = 'plugin-meta';
      descriptionMeta.textContent = group.description;
      card.appendChild(descriptionMeta);
    }

    if (roles.length) {
      const roleMeta = document.createElement('div');
      roleMeta.className = 'plugin-meta';
      roleMeta.textContent = `Roles: ${roles.map((role) => role.display_name).join(', ') || 'none'}`;
      card.appendChild(roleMeta);
    }

    if (members.length) {
      const memberMeta = document.createElement('div');
      memberMeta.className = 'plugin-meta';
      memberMeta.textContent = `Members: ${members.length}`;
      card.appendChild(memberMeta);

      const memberList = document.createElement('div');
      memberList.className = 'feature-list';
      for (const member of members) {
        const row = document.createElement('div');
        row.className = 'feature-row';

        const text = document.createElement('div');
        text.className = 'feature-copy';

        const memberName = document.createElement('div');
        memberName.className = 'feature-title';
        memberName.textContent = groupMemberDisplayName(member);

        const memberDetail = document.createElement('div');
        memberDetail.className = 'feature-meta';
        const parts = [
          member.membership_state || 'unknown',
          Array.isArray(member.roles) && member.roles.length
            ? `Roles: ${member.roles.map((role) => role.display_name || role.role_key).join(', ')}`
            : '',
          member.invited_by_display_name ? `Invited by ${member.invited_by_display_name}` : '',
          member.invite_expires_at ? `Expires ${formatDateTime(member.invite_expires_at)}` : '',
        ].filter(Boolean);
        memberDetail.textContent = parts.join(' • ');

        text.append(memberName, memberDetail);
        row.appendChild(text);
        if (Array.isArray(member.roles) && member.roles.length) {
          const roleButtons = document.createElement('div');
          roleButtons.className = 'object-action-row';
          for (const role of member.roles) {
            if (role.protected) continue;
            const removeButton = document.createElement('button');
            removeButton.type = 'button';
            removeButton.className = 'ghost-btn';
            removeButton.textContent = `Remove ${role.display_name || role.role_key}`;
            removeButton.addEventListener('click', async () => {
              await unassignGovernanceRole(group.group_id, member.identity_id, role.role_id);
            });
            roleButtons.appendChild(removeButton);
          }
          if (roleButtons.childElementCount) {
            text.appendChild(roleButtons);
          }
        }
        memberList.appendChild(row);
      }
      card.appendChild(memberList);
    }

    const actions = document.createElement('div');
    actions.className = 'object-action-row';

    if (!isGoverning) {
      const setButton = document.createElement('button');
      setButton.type = 'button';
      setButton.className = 'ghost-btn';
      setButton.textContent = 'Make governing';
      setButton.disabled = state.governanceActionBusy;
      setButton.addEventListener('click', async () => {
        await setNodeGoverningGroup(group.group_id, group.group_scope || 'local');
      });
      actions.appendChild(setButton);
    }

    if (canManageLocalGroup) {
      const searchRow = document.createElement('div');
      searchRow.className = 'control-row';

      const searchInput = document.createElement('input');
      searchInput.id = `group-search-local-${group.group_id}`;
      searchInput.dataset.groupSearchInput = 'true';
      searchInput.dataset.groupScope = 'local';
      searchInput.dataset.groupId = group.group_id;
      searchInput.type = 'text';
      searchInput.placeholder = 'Search identities';
      searchInput.value = state.groupMemberSearchQuery;
      searchInput.addEventListener('input', () => {
        state.groupMemberSearchQuery = searchInput.value;
      });
      searchInput.addEventListener('keydown', async (event) => {
        if (event.key === 'Enter') {
          event.preventDefault();
          await searchGovernanceIdentities(searchInput.value);
        }
      });
      searchRow.appendChild(searchInput);

      const searchButton = document.createElement('button');
      searchButton.type = 'button';
      searchButton.className = 'ghost-btn';
      searchButton.textContent = state.groupMemberSearchBusy ? 'Searching...' : 'Search';
      searchButton.disabled = state.groupMemberSearchBusy;
      searchButton.addEventListener('click', async () => {
        await searchGovernanceIdentities(searchInput.value);
      });
      searchRow.appendChild(searchButton);
      card.appendChild(searchRow);

      if (state.groupMemberSearchError) {
        const error = document.createElement('div');
        error.className = 'plugin-meta';
        error.textContent = `Identity search failed: ${state.groupMemberSearchError}`;
        card.appendChild(error);
      }

      if (state.groupMemberSearchResults.length) {
        const selectedMeta = document.createElement('div');
        selectedMeta.className = 'plugin-meta';
        if (state.selectedGovernanceMemberIdentityId) {
          const selectedParts = [state.selectedGovernanceMemberIdentityId];
          if (selectedMember?.membership_state) {
            selectedParts.push(selectedMember.membership_state);
          }
          selectedMeta.textContent = `Selected member: ${selectedParts.join(' • ')}`;
        } else {
          selectedMeta.textContent = 'Select an identity below';
        }
        card.appendChild(selectedMeta);

        const resultList = document.createElement('div');
        resultList.className = 'feature-list';
        for (const identity of state.groupMemberSearchResults) {
          const membership = members.find((item) => item.identity_id === identity.identity_id) || null;
          const row = document.createElement('label');
          row.className = 'feature-row';

          const radio = document.createElement('input');
          radio.type = 'radio';
          radio.name = `governance-member-${group.group_id}`;
          radio.checked = state.selectedGovernanceMemberIdentityId === identity.identity_id;
          radio.addEventListener('change', () => {
            state.selectedGovernanceMemberIdentityId = identity.identity_id;
            renderGroups();
          });

          const text = document.createElement('div');
          text.className = 'feature-copy';
          const name = document.createElement('div');
          name.className = 'feature-title';
          name.textContent = identityDisplayName(identity, identity.identity_id || '');
          const detail = document.createElement('div');
          detail.className = 'feature-meta';
          const parts = [identity.identity_kind || 'identity', identity.identity_id];
          if (membership?.membership_state) {
            parts.push(`group ${membership.membership_state}`);
          }
          detail.textContent = parts.join(' • ');
          text.append(name, detail);

          row.append(radio, text);
          resultList.appendChild(row);
        }
        card.appendChild(resultList);
      }

      if (members.length) {
        const memberSelect = document.createElement('select');
        const placeholder = document.createElement('option');
        placeholder.value = '';
        placeholder.textContent = 'Select member for role actions';
        memberSelect.appendChild(placeholder);
        for (const member of members) {
          const option = document.createElement('option');
          option.value = member.identity_id;
          option.textContent = `${groupMemberDisplayName(member) || member.identity_id} (${member.membership_state || 'unknown'})`;
          if (state.selectedGovernanceMemberIdentityId === member.identity_id) {
            option.selected = true;
          }
          memberSelect.appendChild(option);
        }
        memberSelect.addEventListener('change', () => {
          state.selectedGovernanceMemberIdentityId = memberSelect.value;
          renderGroups();
        });
        card.appendChild(memberSelect);
      }

      const permissionLabel = document.createElement('div');
      permissionLabel.className = 'plugin-meta';
      permissionLabel.textContent = 'Role permissions';
      card.appendChild(permissionLabel);

      const permissionList = document.createElement('div');
      permissionList.className = 'feature-list';
      for (const permission of GOVERNANCE_PERMISSION_OPTIONS) {
        const row = document.createElement('label');
        row.className = 'feature-row';
        const box = document.createElement('input');
        box.type = 'checkbox';
        box.value = permission;
        box.dataset.governancePermission = group.group_id;
        box.checked = draftPermissions.has(permission);
        box.addEventListener('change', () => {
          const next = new Set(state.governanceRoleDraftPermissions[group.group_id] || []);
          if (box.checked) {
            next.add(permission);
          } else {
            next.delete(permission);
          }
          state.governanceRoleDraftPermissions[group.group_id] = Array.from(next);
        });

        const text = document.createElement('div');
        text.className = 'feature-copy';
        const titleText = document.createElement('div');
        titleText.className = 'feature-title';
        titleText.textContent = permission;
        text.appendChild(titleText);

        row.append(box, text);
        permissionList.appendChild(row);
      }
      card.appendChild(permissionList);

      if (roles.length) {
        const roleSelect = document.createElement('select');
        const placeholder = document.createElement('option');
        placeholder.value = '';
        placeholder.textContent = 'Select role to assign';
        roleSelect.appendChild(placeholder);
        for (const role of roles) {
          const option = document.createElement('option');
          option.value = role.role_id;
          option.textContent = role.display_name;
          if (selectedLocalRoleId === role.role_id) {
            option.selected = true;
          }
          roleSelect.appendChild(option);
        }
        roleSelect.addEventListener('change', () => {
          state.selectedGovernanceRoleId = roleSelect.value;
          syncRolePermissionDraft(group.group_id, roleSelect.value, roles);
          renderGroups();
        });
        card.appendChild(roleSelect);
      }

      const roleButton = document.createElement('button');
      roleButton.type = 'button';
      roleButton.className = 'ghost-btn';
      roleButton.textContent = 'Add role';
      roleButton.addEventListener('click', async () => {
        await createGovernanceRole(group.group_id);
      });
      actions.appendChild(roleButton);

      const memberButton = document.createElement('button');
      memberButton.type = 'button';
      memberButton.className = 'ghost-btn';
      memberButton.textContent = selectedMember?.membership_state === 'invited' ? 'Resend invite' : 'Invite member';
      memberButton.disabled = !state.selectedGovernanceMemberIdentityId;
      memberButton.addEventListener('click', async () => {
        await addGovernanceMember(group.group_id);
      });
      actions.appendChild(memberButton);

      const assignButton = document.createElement('button');
      assignButton.type = 'button';
      assignButton.className = 'ghost-btn';
      assignButton.textContent = 'Assign role';
      assignButton.disabled = !state.selectedGovernanceMemberIdentityId || !state.selectedGovernanceRoleId || selectedMember?.membership_state !== 'active';
      if (state.selectedGovernanceMemberIdentityId && selectedMember?.membership_state !== 'active') {
        assignButton.title = 'Role assignment requires an active member. Invitations must be accepted first.';
      }
      assignButton.addEventListener('click', async () => {
        await assignGovernanceRole(group.group_id, roles);
      });
      actions.appendChild(assignButton);
    }

    if (canManageLocalGroup) {
      const deleteButton = document.createElement('button');
      deleteButton.type = 'button';
      deleteButton.className = 'ghost-btn';
      deleteButton.textContent = 'Delete local group';
      deleteButton.addEventListener('click', async () => {
        await deleteGroup(group.group_id, group.display_name || group.group_key || group.group_id);
      });
      actions.appendChild(deleteButton);
    }

    card.appendChild(actions);
    el.appendChild(card);
  }

  const networkHeading = document.createElement('div');
  networkHeading.className = 'plugin-meta';
  networkHeading.textContent = 'Network groups';
  el.appendChild(networkHeading);

  const networkCreateRow = document.createElement('div');
  networkCreateRow.className = 'object-action-row';
  const createRegistryButton = document.createElement('button');
  createRegistryButton.type = 'button';
  createRegistryButton.className = 'ghost-btn';
  createRegistryButton.textContent = 'Create network group';
  createRegistryButton.addEventListener('click', createRegistryNetworkGroup);
  networkCreateRow.appendChild(createRegistryButton);
  el.appendChild(networkCreateRow);

  if (!registryGroups.length) {
    const empty = document.createElement('div');
    empty.className = 'empty-note';
    empty.textContent = 'No network groups yet.';
    el.appendChild(empty);
  }

  for (const group of registryGroups) {
    const groupId = group.group_id;
    const isGoverning =
      group.group_id === governance?.governing_group_id
      && 'network' === (governance?.governing_group_scope || 'local');
    const members = state.registryGroupMembersByGroupId[groupId] || [];
    const roles = state.registryGroupRolesByGroupId[groupId] || [];
    const selectedIdentityId = state.selectedRegistryGroupMemberIdentityIdByGroupId[groupId] || '';
    const selectedRoleId = state.selectedRegistryGroupRoleIdByGroupId[groupId] || '';
    const selectedMember = members.find((item) => item.identity_id === selectedIdentityId) || null;
    const searchQuery = state.registryGroupSearchQueryByGroupId[groupId] || '';
    const searchResults = state.registryGroupSearchResultsByGroupId[groupId] || [];
    const searchBusy = state.registryGroupSearchBusyGroupId === groupId;
    const searchError = state.registryGroupSearchErrorByGroupId[groupId] || '';
    const registryGroupKey = `registry:${groupId}`;
    const draftPermissions = new Set(
      selectedRoleId
        ? syncRolePermissionDraft(registryGroupKey, selectedRoleId, roles)
        : normalizePermissionList(state.governanceRoleDraftPermissions[registryGroupKey] || []),
    );

    const card = document.createElement('div');
    card.className = `plugin-card${isGoverning ? ' required' : ''}`;

    const title = document.createElement('div');
    title.className = 'plugin-title';
    title.textContent = formatScopedGroupLabel(group);
    card.appendChild(title);

    const meta = document.createElement('div');
    meta.className = 'plugin-meta';
    const parts = [
      'network',
      group.group_key || group.group_id,
      group.membership_state || 'unknown',
      group.visibility || 'private',
      isGoverning ? 'governing' : '',
    ].filter(Boolean);
    meta.textContent = parts.join(' • ');
    card.appendChild(meta);

    if (group.profile?.title) {
      const titleMeta = document.createElement('div');
      titleMeta.className = 'plugin-meta';
      titleMeta.textContent = group.profile.title;
      card.appendChild(titleMeta);
    }

    const overlayMeta = document.createElement('div');
    overlayMeta.className = 'plugin-meta';
    overlayMeta.textContent = `Surname overlay: ${String(group.surname_overlay || '').trim() || 'not set'} • catalog-issued only`;
    card.appendChild(overlayMeta);

    if (members.length) {
      const memberMeta = document.createElement('div');
      memberMeta.className = 'plugin-meta';
      memberMeta.textContent = `Members: ${members.length}`;
      card.appendChild(memberMeta);

      const memberList = document.createElement('div');
      memberList.className = 'feature-list';
      for (const member of members) {
        const row = document.createElement('div');
        row.className = 'feature-row';

        const text = document.createElement('div');
        text.className = 'feature-copy';

        const memberName = document.createElement('div');
        memberName.className = 'feature-title';
        memberName.textContent = groupMemberDisplayName(member);

        const memberDetail = document.createElement('div');
        memberDetail.className = 'feature-meta';
        const detailParts = [
          member.membership_state || 'unknown',
          Array.isArray(member.roles) && member.roles.length
            ? `Roles: ${member.roles.map((role) => role.display_name || role.role_key).join(', ')}`
            : '',
          member.invited_by_display_name ? `Invited by ${member.invited_by_display_name}` : '',
          member.invite_expires_at ? `Expires ${formatDateTime(member.invite_expires_at)}` : '',
        ].filter(Boolean);
        memberDetail.textContent = detailParts.join(' • ');

        text.append(memberName, memberDetail);
        row.appendChild(text);
        if (Array.isArray(member.roles) && member.roles.length) {
          const roleButtons = document.createElement('div');
          roleButtons.className = 'object-action-row';
          for (const role of member.roles) {
            if (role.protected) continue;
            const removeButton = document.createElement('button');
            removeButton.type = 'button';
            removeButton.className = 'ghost-btn';
            removeButton.textContent = `Remove ${role.display_name || role.role_key}`;
            removeButton.addEventListener('click', async () => {
              await unassignRegistryGroupRole(groupId, member.identity_id, role.role_id);
            });
            roleButtons.appendChild(removeButton);
          }
          if (roleButtons.childElementCount) {
            text.appendChild(roleButtons);
          }
        }
        memberList.appendChild(row);
      }
      card.appendChild(memberList);
    }

    if (roles.length) {
      const roleMeta = document.createElement('div');
      roleMeta.className = 'plugin-meta';
      roleMeta.textContent = `Roles: ${roles.map((role) => role.display_name).join(', ')}`;
      card.appendChild(roleMeta);
    }

    const actions = document.createElement('div');
    actions.className = 'object-action-row';

    if (!isGoverning && group.membership_state === 'active') {
      const setButton = document.createElement('button');
      setButton.type = 'button';
      setButton.className = 'ghost-btn';
      setButton.textContent = 'Make governing';
      setButton.disabled = state.governanceActionBusy;
      setButton.addEventListener('click', async () => {
        await setNodeGoverningGroup(groupId, 'network');
      });
      actions.appendChild(setButton);
    }

    if (String(group.owner_identity_id || '') === String(state.session?.identity_id || '')) {
      const deleteButton = document.createElement('button');
      deleteButton.type = 'button';
      deleteButton.className = 'ghost-btn';
      deleteButton.textContent = 'Delete network group';
      deleteButton.addEventListener('click', async () => {
        await deleteRegistryNetworkGroup(groupId, group.display_name || group.group_key || groupId);
      });
      actions.appendChild(deleteButton);
    }

    if (group.membership_state === 'invited') {
      const acceptButton = document.createElement('button');
      acceptButton.type = 'button';
      acceptButton.className = 'ghost-btn';
      acceptButton.textContent = 'Accept invite';
      acceptButton.addEventListener('click', async () => {
        await acceptRegistryGroupInvitation(groupId);
      });
      actions.appendChild(acceptButton);

      const declineButton = document.createElement('button');
      declineButton.type = 'button';
      declineButton.className = 'ghost-btn';
      declineButton.textContent = 'Decline invite';
      declineButton.addEventListener('click', async () => {
        await declineRegistryGroupInvitation(groupId);
      });
      actions.appendChild(declineButton);
      card.appendChild(actions);
      el.appendChild(card);
      continue;
    }

    const searchRow = document.createElement('div');
    searchRow.className = 'control-row';

    const searchInput = document.createElement('input');
    searchInput.id = `group-search-registry-${groupId}`;
    searchInput.dataset.groupSearchInput = 'true';
    searchInput.dataset.groupScope = 'registry';
    searchInput.dataset.groupId = groupId;
    searchInput.type = 'text';
    searchInput.placeholder = 'Search identities';
    searchInput.value = searchQuery;
    searchInput.addEventListener('input', () => {
      state.registryGroupSearchQueryByGroupId[groupId] = searchInput.value;
    });
    searchInput.addEventListener('keydown', async (event) => {
      if (event.key === 'Enter') {
        event.preventDefault();
        await searchRegistryGroupIdentities(groupId, searchInput.value);
      }
    });
    searchRow.appendChild(searchInput);

    const searchButton = document.createElement('button');
    searchButton.type = 'button';
    searchButton.className = 'ghost-btn';
    searchButton.textContent = searchBusy ? 'Searching...' : 'Search';
    searchButton.disabled = searchBusy;
    searchButton.addEventListener('click', async () => {
      await searchRegistryGroupIdentities(groupId, searchInput.value);
    });
    searchRow.appendChild(searchButton);
    card.appendChild(searchRow);

    if (searchError) {
      const error = document.createElement('div');
      error.className = 'plugin-meta';
      error.textContent = `Identity search failed: ${searchError}`;
      card.appendChild(error);
    }

    if (searchResults.length) {
      const selectedMeta = document.createElement('div');
      selectedMeta.className = 'plugin-meta';
      if (selectedIdentityId) {
        const selectedParts = [selectedIdentityId];
        if (selectedMember?.membership_state) {
          selectedParts.push(selectedMember.membership_state);
        }
        selectedMeta.textContent = `Selected member: ${selectedParts.join(' • ')}`;
      } else {
        selectedMeta.textContent = 'Select an identity below';
      }
      card.appendChild(selectedMeta);

      const resultList = document.createElement('div');
      resultList.className = 'feature-list';
      for (const identity of searchResults) {
        const membership = members.find((item) => item.identity_id === identity.identity_id) || null;
        const row = document.createElement('label');
        row.className = 'feature-row';

        const radio = document.createElement('input');
        radio.type = 'radio';
        radio.name = `registry-group-member-${groupId}`;
        radio.checked = selectedIdentityId === identity.identity_id;
        radio.addEventListener('change', () => {
          state.selectedRegistryGroupMemberIdentityIdByGroupId[groupId] = identity.identity_id;
          renderGroups();
        });

        const text = document.createElement('div');
        text.className = 'feature-copy';
        const name = document.createElement('div');
        name.className = 'feature-title';
        name.textContent = identityDisplayName(identity, identity.identity_id || '');
        const detail = document.createElement('div');
        detail.className = 'feature-meta';
        const detailParts = [identity.identity_kind || 'identity', identity.identity_id];
        if (membership?.membership_state) {
          detailParts.push(`group ${membership.membership_state}`);
        }
        detail.textContent = detailParts.join(' • ');
        text.append(name, detail);

        row.append(radio, text);
        resultList.appendChild(row);
      }
      card.appendChild(resultList);
    }

    if (members.length) {
      const memberSelect = document.createElement('select');
      const placeholder = document.createElement('option');
      placeholder.value = '';
      placeholder.textContent = 'Select member for role actions';
      memberSelect.appendChild(placeholder);
      for (const member of members) {
        const option = document.createElement('option');
        option.value = member.identity_id;
        option.textContent = `${groupMemberDisplayName(member) || member.identity_id} (${member.membership_state || 'unknown'})`;
        if (selectedIdentityId === member.identity_id) {
          option.selected = true;
        }
        memberSelect.appendChild(option);
      }
      memberSelect.addEventListener('change', () => {
        state.selectedRegistryGroupMemberIdentityIdByGroupId[groupId] = memberSelect.value;
        renderGroups();
      });
      card.appendChild(memberSelect);
    }

    const permissionLabel = document.createElement('div');
    permissionLabel.className = 'plugin-meta';
    permissionLabel.textContent = 'Role permissions';
    card.appendChild(permissionLabel);

    const permissionList = document.createElement('div');
    permissionList.className = 'feature-list';
    for (const permission of GOVERNANCE_PERMISSION_OPTIONS) {
      const row = document.createElement('label');
      row.className = 'feature-row';
      const box = document.createElement('input');
      box.type = 'checkbox';
      box.value = permission;
      box.dataset.governancePermission = `registry:${groupId}`;
      box.checked = draftPermissions.has(permission);
      box.addEventListener('change', () => {
        const next = new Set(state.governanceRoleDraftPermissions[`registry:${groupId}`] || []);
        if (box.checked) {
          next.add(permission);
        } else {
          next.delete(permission);
        }
        state.governanceRoleDraftPermissions[`registry:${groupId}`] = Array.from(next);
      });
      const text = document.createElement('div');
      text.className = 'feature-copy';
      const titleText = document.createElement('div');
      titleText.className = 'feature-title';
      titleText.textContent = permission;
      text.appendChild(titleText);
      row.append(box, text);
      permissionList.appendChild(row);
    }
    card.appendChild(permissionList);

    if (roles.length) {
      const roleSelect = document.createElement('select');
      const placeholder = document.createElement('option');
      placeholder.value = '';
      placeholder.textContent = 'Select role to assign';
      roleSelect.appendChild(placeholder);
      for (const role of roles) {
        const option = document.createElement('option');
        option.value = role.role_id;
        option.textContent = role.display_name;
        if (selectedRoleId === role.role_id) {
          option.selected = true;
        }
        roleSelect.appendChild(option);
      }
      roleSelect.addEventListener('change', () => {
        state.selectedRegistryGroupRoleIdByGroupId[groupId] = roleSelect.value;
        syncRolePermissionDraft(registryGroupKey, roleSelect.value, roles);
        renderGroups();
      });
      card.appendChild(roleSelect);
    }

    const roleButton = document.createElement('button');
    roleButton.type = 'button';
    roleButton.className = 'ghost-btn';
    roleButton.textContent = 'Add role';
    roleButton.addEventListener('click', async () => {
      await createRegistryGroupRole(groupId);
    });
    actions.appendChild(roleButton);

    const memberButton = document.createElement('button');
    memberButton.type = 'button';
    memberButton.className = 'ghost-btn';
    memberButton.textContent = selectedMember?.membership_state === 'invited' ? 'Resend invite' : 'Invite member';
    memberButton.disabled = !selectedIdentityId;
    memberButton.addEventListener('click', async () => {
      await inviteRegistryGroupMember(groupId);
    });
    actions.appendChild(memberButton);

    const assignButton = document.createElement('button');
    assignButton.type = 'button';
    assignButton.className = 'ghost-btn';
    assignButton.textContent = 'Assign role';
    assignButton.disabled = !selectedIdentityId || !selectedRoleId || selectedMember?.membership_state !== 'active';
    if (selectedIdentityId && selectedMember?.membership_state !== 'active') {
      assignButton.title = 'Role assignment requires an active member. Invitations must be accepted first.';
    }
    assignButton.addEventListener('click', async () => {
      await assignRegistryGroupRole(groupId);
    });
    actions.appendChild(assignButton);

    card.appendChild(actions);
    el.appendChild(card);
  }

  if (activeSearchId) {
    const nextInput = document.getElementById(activeSearchId);
    if (nextInput) {
      nextInput.focus();
      if (selectionStart !== null && selectionEnd !== null) {
        nextInput.setSelectionRange(selectionStart, selectionEnd);
      }
    }
  }
}

function renderPluginWarning() {
  const el = document.getElementById('plugin-warning');
  const failure = state.pluginFailure;
  if (failure && Array.isArray(failure.missing) && failure.missing.length > 0) {
    el.classList.remove('hidden');
    const missing = failure.missing.join(', ');
    el.textContent = `Missing required plugins: ${missing}. Policy: ${failure.policy}. Mode: ${failure.mode}.`;
    return;
  }
  const requiredPlugins = (state.manifest?.plugins || []).filter((plugin) => plugin.required);
  if (!requiredPlugins.length) {
    el.classList.add('hidden');
    el.textContent = '';
    return;
  }
  el.classList.remove('hidden');
  el.textContent = `Required node plugins are advertised. Current policy: ${state.requiredPluginMode}. Plugin-dependent event subscriptions may remain read-only until trusted plugins are installed.`;
}

function renderPresenceWarning() {
  const el = document.getElementById('presence-warning');
  if (!el) return;
  const presence = state.presenceValidation;
  if (!presence || !presence.status || presence.status === 'ok') {
    el.classList.add('hidden');
    el.textContent = '';
    return;
  }
  el.classList.remove('hidden');
  const confidence = presenceConfidenceLabel(presence);
  const witnessSummary = `${Number(presence.other_witness_count || 0)}/${Number(presence.other_visible_participant_count || 0)} witnesses`;
  if (presence.status === 'confirmed_mismatch') {
    el.textContent = `${presence.warning || 'Presence validation mismatch confirmed. Event delivery is blocked until the roster matches again.'} Current confidence: ${confidence}. ${witnessSummary}.`;
    return;
  }
  el.textContent = `${presence.warning || 'Presence validation mismatch detected. Waiting for the grace window before blocking event delivery.'} Current confidence: ${confidence}. ${witnessSummary}.`;
}

function renderComposer() {
  const input = document.getElementById('message-input');
  const button = document.getElementById('send-btn');
  const hint = document.getElementById('subscription-hint');
  const room = selectedRoom();
  const dmTarget = selectedDirectParticipant();
  const canWrite = !!(state.session && room && !isReadOnly());

  input.disabled = !canWrite;
  button.disabled = !canWrite;
  input.placeholder = dmTarget
    ? `A private note to ${dmTarget.role_label || 'them'}`
    : (room ? 'Say something' : 'Choose a room first');

  if (!room) {
    hint.textContent = '';
  } else if (dmTarget) {
    hint.textContent = 'Only the two of you.';
  } else if (!isRoomMessagesEnabled()) {
    hint.textContent = 'You can still speak. Hearing this room is paused.';
  } else if (isReadOnly()) {
    hint.textContent = 'A needed plugin is not running. You can read.';
  } else {
    hint.textContent = '';
  }
}

function updateStatus() {
  document.getElementById('inbox-count').textContent = String(state.inboxCount);
  document.getElementById('outbox-count').textContent = String(state.outboxCount);
  updatePendingStats();
  renderHeader();
  renderPluginWarning();
  renderPresenceWarning();
  deferPanelRender('profile', renderProfile);
  renderTrustPanel();
}

function updatePendingStats() {
  document.getElementById('pending-total').textContent = String(state.pendingTotal);
  document.getElementById('pending-room').textContent = String(state.pendingRoomCount);
}

function canReadRoomPendingCounts(roomId) {
  const roomKey = String(roomId || '').trim();
  if (!roomKey) return true;
  const currentRoomId = String(state.currentParticipantLocation?.room_id || '').trim();
  if (currentRoomId && currentRoomId === roomKey) return true;
  return hasCapability('group.admin')
    || hasCapability('room.kick')
    || hasCapability('room.ban')
    || hasCapability('room.join_requests')
    || hasCapability('room.allow_join')
    || hasCapability('room.deny_join');
}

async function refreshPendingCounts(roomId = null, { updateGeneral = true, suppressStats = false } = {}) {
  const params = [];
  if (roomId) {
    params.push(`room_id=${encodeURIComponent(roomId)}`);
  }
  const path = params.length ? `/inbox/pending?${params.join('&')}` : '/inbox/pending';
  let pending = {};
  if (roomId && !canReadRoomPendingCounts(roomId)) {
    pending = {
      pending_total: state.pendingTotal || 0,
      pending_matching: state.roomPendingCounts.get(roomId) || 0,
    };
  } else {
  try {
      const result = await runAgentCommand('pending_counts', { room_id: roomId || null });
      pending = result.pending || {};
    } catch (err) {
      if (!isPendingCountFallbackError(err)) {
        throw err;
      }
      console.warn('[pending-count-fallback]', err);
      pending = { pending_total: state.pendingTotal || 0, pending_matching: 0 };
    }
  }
  if (updateGeneral) {
    state.pendingTotal = pending.pending_total || 0;
    state.pendingRoomCount = pending.pending_matching || 0;
  }
  if (roomId) {
    state.roomPendingCounts.set(roomId, pending.pending_matching || 0);
  }
  if (updateGeneral && !suppressStats) {
    updatePendingStats();
  }
  return pending;
}

async function refreshAllRoomPendingCounts() {
  if (!state.rooms.length) return;
  await Promise.all(
    state.rooms.map((room) =>
      refreshPendingCounts(room.room_id, { updateGeneral: false, suppressStats: true }),
    ),
  );
}

// Boot ----------------------------------------------------------------------
document.addEventListener('DOMContentLoaded', () => {
  const loginBtn = document.getElementById('login-btn');
  const accountLoginBtn = document.getElementById('account-login-btn');
  const accountRegisterBtn = document.getElementById('account-register-btn');
  const accountLogoutBtn = document.getElementById('account-logout-btn');
  const loginError = document.getElementById('login-error');
  const trustBtn = document.getElementById('trust-btn');
  const logoutBtn = document.getElementById('logout-btn');
  const copyRecoveryBtn = document.getElementById('copy-recovery-btn');
  const continueAfterRecoveryBtn = document.getElementById('continue-after-recovery-btn');

  document.addEventListener('focusin', () => {
    setTimeout(flushDeferredLiveRender, 0);
    setTimeout(flushDeferredPanelRenders, 0);
  });
  document.addEventListener('focusout', () => {
    setTimeout(flushDeferredLiveRender, 0);
    setTimeout(flushDeferredPanelRenders, 0);
  });
  document.addEventListener('selectionchange', () => {
    setTimeout(flushDeferredLiveRender, 0);
    setTimeout(flushDeferredPanelRenders, 0);
  });

  loginBtn?.addEventListener('click', async () => {
    loginError.textContent = '';
    loginBtn.disabled = true;
    try {
      await openConfiguredNode();
    } catch (err) {
      showLoginScreen();
      loginError.textContent = err.message || String(err);
    } finally {
      loginBtn.disabled = false;
    }
  });

  document.getElementById('show-login-btn')?.addEventListener('click', () => {
    loginError.textContent = '';
    showAccountMode(false);
  });
  document.getElementById('show-register-btn')?.addEventListener('click', () => {
    loginError.textContent = '';
    showAccountMode(true);
  });

  accountLoginBtn?.addEventListener('click', async () => {
    loginError.textContent = '';
    const name = document.getElementById('account-name')?.value.trim() || '';
    const password = document.getElementById('account-password')?.value || '';
    const nameError = validateCanonicalDisplayName(name);
    if (nameError || !password) {
      loginError.textContent = nameError || 'Name and password are required.';
      return;
    }
    accountLoginBtn.disabled = true;
    try {
      const opened = await api('POST', '/account/login', { canonical_name: name, password });
      state.account = opened;
      const passwordInput = document.getElementById('account-password');
      if (passwordInput) passwordInput.value = '';
      showNodeGate(opened.canonical_name);
    } catch (err) {
      loginError.textContent = err.message;
    } finally {
      accountLoginBtn.disabled = false;
    }
  });

  accountRegisterBtn?.addEventListener('click', async () => {
    loginError.textContent = '';
    const { firstName, surname, password } = readRegistrationForm();
    const displayName = `${firstName} ${surname}`.trim();
    const nameError = validateCanonicalDisplayName(displayName);
    if (!firstName || !surname || nameError) {
      loginError.textContent = nameError || 'First name and surname are required.';
      return;
    }
    if (password.length < 8) {
      loginError.textContent = 'Use a password of at least 8 characters.';
      return;
    }
    accountRegisterBtn.disabled = true;
    try {
      const created = await api('POST', '/account/register', {
        first_name: firstName,
        surname,
        password,
      });
      state.account = created;
      const passwordInput = document.getElementById('account-register-password');
      if (passwordInput) passwordInput.value = '';
      showNodeGate(created.canonical_name);
      if (created.recovery_phrase) {
        showRegistrationRecoveryPanel(created.recovery_phrase, created.recovery_word_count);
      }
    } catch (err) {
      loginError.textContent = err.message;
    } finally {
      accountRegisterBtn.disabled = false;
    }
  });

  accountLogoutBtn?.addEventListener('click', async () => {
    loginError.textContent = '';
    accountLogoutBtn.disabled = true;
    try {
      await logout();
    } catch (err) {
      loginError.textContent = err.message;
    } finally {
      accountLogoutBtn.disabled = false;
    }
  });

  trustBtn?.addEventListener('click', () => {
    toggleNodeTrust().catch((err) => console.error('[trust-btn]', err));
  });

  logoutBtn?.addEventListener('click', async () => {
    loginError.textContent = '';
    logoutBtn.disabled = true;
    try {
      await logout();
    } catch (err) {
      loginError.textContent = err.message;
    } finally {
      logoutBtn.disabled = false;
    }
  });

  copyRecoveryBtn?.addEventListener('click', async () => {
    const status = document.getElementById('registration-recovery-status');
    try {
      await navigator.clipboard.writeText(state.pendingRecoveryPhrase || '');
      if (status) status.textContent = 'Recovery phrase copied.';
    } catch (_) {
      if (status) status.textContent = 'Copy failed. Select the text and copy it manually.';
    }
  });

  continueAfterRecoveryBtn?.addEventListener('click', () => {
    hideRegistrationRecoveryPanel();
    showNodeGate(state.account?.canonical_name || '');
  });

  document.getElementById('create-room-btn').addEventListener('click', async () => {
    const title = window.prompt('Room title');
    if (!title) return;
    await createRoom(title.trim(), 'chat');
  });

  document.getElementById('refresh-btn').addEventListener('click', async () => {
    await poll();
  });

  document.getElementById('room-scene-collapse-btn').addEventListener('click', () => {
    const panel = document.querySelector('.room-scene-panel');
    const btn = document.getElementById('room-scene-collapse-btn');
    const collapsed = panel.classList.toggle('collapsed');
    btn.textContent = collapsed ? '▼' : '▲';
  });

  document.getElementById('registry-search-btn').addEventListener('click', async () => {
    await refreshRegistryDirectory(
      document.getElementById('registry-search-input').value,
      { forceRender: true },
    );
  });

  document.getElementById('registry-search-input').addEventListener('keydown', async (event) => {
    if (event.key === 'Enter') {
      event.preventDefault();
      await refreshRegistryDirectory(
        document.getElementById('registry-search-input').value,
        { forceRender: true },
      );
    }
  });

  document.getElementById('registry-search-input').addEventListener('input', (event) => {
    state.registryQuery = event.target.value;
  });

  document.getElementById('join-btn').addEventListener('click', async () => {
    const room = selectedRoom();
    if (!room) return;
    await joinRoom(room.room_id);
    await refreshSelectedRoom();
  });

  const sceneButton = document.createElement('button');
  sceneButton.type = 'button';
  sceneButton.className = 'ghost-btn';
  sceneButton.textContent = 'Scene';
  sceneButton.addEventListener('click', () => {
    showScene('movement_state').catch((err) => console.error('[showScene]', err));
  });
  const extraTools = document.getElementById('room-extra-tools');
  if (extraTools) extraTools.appendChild(sceneButton);
  else document.getElementById('join-btn')?.insertAdjacentElement('afterend', sceneButton);

  const streamButton = document.createElement('button');
  streamButton.type = 'button';
  streamButton.className = 'ghost-btn';
  streamButton.textContent = 'Stream';
  streamButton.addEventListener('click', () => {
    pullResidentStream('room_messages').catch((err) => console.error('[pullResidentStream]', err));
  });
  sceneButton.insertAdjacentElement('afterend', streamButton);

  const positionsButton = document.createElement('button');
  positionsButton.type = 'button';
  positionsButton.className = 'ghost-btn';
  positionsButton.textContent = 'Positions';
  positionsButton.addEventListener('click', () => {
    pullResidentStream('positions').catch((err) => console.error('[pullResidentStream]', err));
  });
  streamButton.insertAdjacentElement('afterend', positionsButton);

  document.getElementById('send-btn').addEventListener('click', async () => {
    const input = document.getElementById('message-input');
    await sendSelectedRoomMessage(input.value);
    input.value = '';
  });

  document.getElementById('message-input').addEventListener('keydown', async (event) => {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      const input = document.getElementById('message-input');
      await sendSelectedRoomMessage(input.value);
      input.value = '';
    }
  });

  document.getElementById('register-first-name')?.addEventListener('keydown', (event) => {
    if (event.key === 'Enter') accountRegisterBtn?.click();
  });
  document.getElementById('account-password')?.addEventListener('keydown', (event) => {
    if (event.key === 'Enter') accountLoginBtn?.click();
  });
  document.getElementById('login-node-url')?.addEventListener('keydown', (event) => {
    if (event.key === 'Enter') loginBtn?.click();
  });

  document.addEventListener('pointermove', (event) => {
    updateSceneDrag(event);
  });

  document.addEventListener('pointerup', (event) => {
    endSceneDrag(event).catch((err) => console.error('[scene-drag-end]', err));
  });

  (async () => {
    hideRegistrationRecoveryPanel();
    try {
      await pingLightClient();
      let status = null;
      try {
        status = await refreshStatus({ deferRender: true });
      } catch (err) {
        if (!isDisconnectedClientError(err) && !isReconnectableSessionError(err)) {
          throw err;
        }
      }
      if (status?.connected) {
        try {
          await bootstrapConnectedSession();
        } catch (err) {
          if (!isReconnectableSessionError(err)) {
            throw err;
          }
          console.warn('[restore-session-reconnect]', err);
          await openConfiguredNode();
          return;
        }
        showConnectedApp();
        startPolling();
        return;
      }
      await openConfiguredNode();
    } catch (err) {
      console.warn('[restore-session]', err);
      showLoginScreen();
      if (loginError) loginError.textContent = err.message || String(err);
    }
  })();
});
