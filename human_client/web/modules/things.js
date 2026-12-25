import { infoMark } from '/desk/modules/info.js';

export const id = 'things';
export const title = 'Things';

let picked = '';
let detail = null;
const drafts = new Map();

const RETURN_KEY = 'parcel.return_object_to_owner';

let returnFor = '';
let returnKey = null;
let returnLoading = false;
let returnTicket = 0;

export function reset() {
  picked = '';
  detail = null;
  drafts.clear();
  returnFor = '';
  returnKey = null;
  returnLoading = false;
  returnTicket += 1;
}

function text(value) {
  return String(value || '').trim();
}

function objectsOf(ctx) {
  const floor = ctx.state.floor;
  return floor && Array.isArray(floor.objects) ? floor.objects : [];
}

function thingName(object, item) {
  const same = item && text(item.object_id) === text(object && object.object_id);
  const named = same ? text(item.display_name) : '';
  return named || text(object && object.kind) || text(object && object.object_id) || 'Thing';
}

function paint(ctx) {
  if (typeof ctx.repaintThings === 'function') ctx.repaintThings();
}

function run(ctx, work) {
  if (ctx.state.thingsBusy) return;
  ctx.state.thingsBusy = true;
  ctx.state.thingsError = '';
  paint(ctx);
  work().catch((err) => {
    ctx.state.thingsError = err.message || String(err);
  }).finally(() => {
    ctx.state.thingsBusy = false;
    paint(ctx);
  });
}

function canUse(ctx, object, action) {
  const same = detail && text(detail.object_id) === text(object && object.object_id);
  if (same && detail.viewer_can_edit) return true;
  const mine = text(ctx.state.session && ctx.state.session.identity_id);
  const owner = text((same && detail.owner_identity_id) || (object && object.owner_ref));
  if (mine && owner && mine === owner) return true;
  const mode = text(action && action.availability && action.availability.mode) || 'private';
  return mode === 'public';
}

async function look(ctx, objectId) {
  const result = await ctx.command('inspect_object', {
    object_id: objectId,
    auto_expand_contextgate: false,
  });
  picked = objectId;
  detail = result && result.item && text(result.item.object_id) === objectId ? result.item : null;
}

function act(ctx, objectId, actionId, parameters) {
  run(ctx, async () => {
    await ctx.command('execute_object_action', {
      object_id: objectId,
      action_id: actionId,
      parameters: parameters || {},
    });
    if (typeof ctx.refreshPlace === 'function') await ctx.refreshPlace();
    await look(ctx, objectId);
  });
}

function pluginMeta(plugin) {
  const metadata = plugin && plugin.manifest && plugin.manifest.metadata;
  return metadata && typeof metadata === 'object' && !Array.isArray(metadata) ? metadata : {};
}

function plainObject(value) {
  return value && typeof value === 'object' && !Array.isArray(value) ? value : {};
}

function labelOf(value) {
  return String(value || '').split('_').filter(Boolean).map((part) => part.charAt(0).toUpperCase() + part.slice(1)).join(' ');
}

function coord(value) {
  const number = Number(value);
  return Number.isFinite(number) ? number : 0;
}

export function placeablePlugins(ctx) {
  const plugins = Array.isArray(ctx.state.plugins) ? ctx.state.plugins : [];
  return plugins.filter((plugin) => plugin && plugin.status === 'enabled' && text(plugin.plugin_id) && text(pluginMeta(plugin).object_kind));
}

function stringList(value) {
  if (!Array.isArray(value)) return [];
  const seen = new Set();
  const next = [];
  for (const item of value) {
    const word = text(item);
    if (!word || seen.has(word)) continue;
    seen.add(word);
    next.push(word);
  }
  return next;
}

function enabledPlugins(ctx) {
  const plugins = Array.isArray(ctx.state.plugins) ? ctx.state.plugins : [];
  return plugins.filter((plugin) => plugin && plugin.status === 'enabled' && text(plugin.plugin_id));
}

const KEPT_FIELDS = new Set([
  'definition_id',
  'definition_name',
  'definition_type',
  'is_fungible',
  'name',
  'creator_ref',
  'affordances',
  'attachment_slots',
]);

export function definedClass(plugin) {
  if (!plugin || plugin.status !== 'enabled') return null;
  const raw = plainObject(pluginMeta(plugin).item_definition);
  const definitionId = text(raw.definition_id);
  const name = text(raw.name);
  const definitionType = text(raw.definition_type);
  if (!definitionId || !name || !definitionType || typeof raw.is_fungible !== 'boolean') return null;
  return {
    plugin_id: text(plugin.plugin_id),
    definition_id: definitionId,
    name,
    definition_type: definitionType,
    is_fungible: raw.is_fungible,
    affordances: stringList(raw.affordances),
    attachment_slots: stringList(raw.attachment_slots),
    metadata: plainObject(raw.metadata),
  };
}

export function definitionAdd(plugin) {
  if (!plugin || plugin.status !== 'enabled') return null;
  const raw = plainObject(pluginMeta(plugin).item_definition_add);
  const target = text(raw.target);
  if (target !== 'class' && target !== 'item') return null;
  const metadata = {};
  for (const [key, value] of Object.entries(plainObject(raw.metadata))) {
    if (!text(key) || KEPT_FIELDS.has(key)) continue;
    metadata[key] = value;
  }
  const affordances = stringList(raw.affordances);
  const attachmentSlots = stringList(raw.attachment_slots);
  if (!affordances.length && !attachmentSlots.length && !Object.keys(metadata).length) return null;
  const definitionId = text(raw.definition_id);
  const itemId = text(raw.item_id);
  if (target === 'class' && (!definitionId || itemId)) return null;
  if (target === 'item' && !itemId) return null;
  return {
    plugin_id: text(plugin.plugin_id),
    target,
    definition_id: definitionId,
    item_id: itemId,
    affordances,
    attachment_slots: attachmentSlots,
    metadata,
  };
}

export function classesFrom(ctx) {
  return enabledPlugins(ctx).map(definedClass).filter(Boolean);
}

function classAddsFor(ctx, definitionId) {
  return enabledPlugins(ctx)
    .map(definitionAdd)
    .filter((item) => item && item.target === 'class' && item.definition_id === definitionId);
}

function mergeWords(base, extra) {
  const seen = new Set(base);
  const next = base.slice();
  for (const word of extra) {
    if (seen.has(word)) continue;
    seen.add(word);
    next.push(word);
  }
  return next;
}

function stampedClass(ctx, plugin) {
  const declared = definedClass(plugin);
  if (!declared) return null;
  const adds = classAddsFor(ctx, declared.definition_id);
  const metadata = { ...declared.metadata };
  for (const addition of adds) Object.assign(metadata, addition.metadata);
  return {
    ...declared,
    affordances: mergeWords(declared.affordances, adds.flatMap((item) => item.affordances)),
    attachment_slots: mergeWords(declared.attachment_slots, adds.flatMap((item) => item.attachment_slots)),
    metadata,
  };
}

function classLine(item) {
  const kind = item.is_fungible ? 'a stack' : 'one of a kind';
  return `Class \u00b7 ${item.name} \u00b7 ${item.definition_type} \u00b7 ${kind}`;
}

function member(host, words) {
  const line = document.createElement('p');
  line.className = 'member';
  line.textContent = words;
  host.append(line);
}

function storedClass(object) {
  const same = detail && text(detail.object_id) === text(object && object.object_id);
  if (!same) return null;
  const meta = plainObject(detail.metadata);
  const definitionId = text(meta.definition_id);
  const name = text(meta.definition_name);
  const definitionType = text(meta.definition_type);
  if (!definitionId || !name || !definitionType || typeof meta.is_fungible !== 'boolean') return null;
  return {
    definition_id: definitionId,
    name,
    definition_type: definitionType,
    is_fungible: meta.is_fungible,
    affordances: stringList(meta.affordances),
    attachment_slots: stringList(meta.attachment_slots),
    metadata: plainObject(meta.definition_metadata),
  };
}

function matchingPlugin(ctx, object) {
  const plugins = Array.isArray(ctx.state.plugins) ? ctx.state.plugins : [];
  const same = detail && text(detail.object_id) === text(object && object.object_id);
  const pluginId = same ? text(plainObject(detail.metadata).plugin_id) : '';
  const kind = text(object && object.kind) || (same ? text(detail.object_kind) : '');
  const byId = pluginId ? plugins.find((plugin) => text(plugin.plugin_id) === pluginId) : null;
  const byKind = plugins.find((plugin) => text(pluginMeta(plugin).object_kind) === kind);
  return byId || byKind || null;
}

function freshClassWords(ctx, stored) {
  const have = new Set([
    ...stored.affordances,
    ...stored.attachment_slots,
    ...Object.keys(stored.metadata || {}),
  ]);
  const words = [];
  for (const addition of classAddsFor(ctx, stored.definition_id)) {
    const extra = [
      ...addition.affordances,
      ...addition.attachment_slots,
      ...Object.keys(addition.metadata),
    ];
    for (const word of extra) {
      if (!word || have.has(word) || words.includes(word)) continue;
      words.push(word);
    }
  }
  return words;
}

function paintClass(host, ctx, object) {
  const stored = storedClass(object);
  if (stored) {
    member(host, classLine(stored));
    const extra = freshClassWords(ctx, stored);
    if (extra.length) {
      const line = document.createElement('p');
      line.className = 'member';
      line.textContent = `The class now also has ${extra.join(', ')}.`;
      line.append(infoMark('This item stays as it was.'));
      host.append(line);
    }
    return;
  }
  const plugin = matchingPlugin(ctx, object);
  const live = plugin ? stampedClass(ctx, plugin) : null;
  if (live) member(host, classLine(live));
}

function appliedItemAdds(object) {
  const same = detail && text(detail.object_id) === text(object && object.object_id);
  if (!same) return [];
  const listed = plainObject(detail.metadata).item_definition_adds;
  if (!Array.isArray(listed)) return [];
  const lines = [];
  for (const item of listed) {
    const words = [
      ...stringList(item && item.affordances),
      ...stringList(item && item.attachment_slots),
      ...stringList(item && item.metadata_keys),
    ];
    if (words.length) lines.push(words.join(', '));
  }
  return lines;
}

function itemAddsFor(ctx, object) {
  const objectId = text(object && object.object_id);
  const same = detail && text(detail.object_id) === objectId;
  if (!same || !objectId) return [];
  const meta = plainObject(detail.metadata);
  const definitionId = text(meta.definition_id);
  const applied = new Set(
    (Array.isArray(meta.item_definition_adds) ? meta.item_definition_adds : [])
      .map((item) => text(item && item.plugin_id))
      .filter(Boolean),
  );
  return enabledPlugins(ctx).map(definitionAdd).filter((item) => {
    if (!item || item.target !== 'item' || applied.has(item.plugin_id)) return false;
    if (item.item_id !== objectId) return false;
    if (item.definition_id && definitionId && item.definition_id !== definitionId) return false;
    return true;
  });
}

function canEdit(ctx, object) {
  const same = detail && text(detail.object_id) === text(object && object.object_id);
  if (same && detail.viewer_can_edit) return true;
  const mine = text(ctx.state.session && ctx.state.session.identity_id);
  const owner = text((same && detail.owner_identity_id) || (object && object.owner_ref));
  return Boolean(mine && owner && mine === owner);
}

function mineId(ctx) {
  return text(ctx.state.session && ctx.state.session.identity_id);
}

function ownerOf(object) {
  const same = detail && text(detail.object_id) === text(object && object.object_id);
  return text((same && detail.owner_identity_id) || (object && object.owner_ref));
}

function kindOf(object) {
  const same = detail && text(detail.object_id) === text(object && object.object_id);
  return (text(object && object.kind) || (same ? text(detail.object_kind) : '')).toLowerCase();
}

function flagOn(value) {
  if (value === true || value === 1) return true;
  const word = String(value == null ? '' : value).trim().toLowerCase();
  return word === 'true' || word === '1';
}

function wallsLocked(ctx) {
  const roomId = text(ctx.state.roomId);
  const rooms = Array.isArray(ctx.state.rooms) ? ctx.state.rooms : [];
  const room = rooms.find((item) => text(item && item.room_id) === roomId);
  if (!room) return false;
  const nested = room.metadata && typeof room.metadata === 'object' ? room.metadata : null;
  if (nested && flagOn(nested.walls_locked)) return true;
  const inner = nested && nested.metadata && typeof nested.metadata === 'object' ? nested.metadata : null;
  if (inner && flagOn(inner.walls_locked)) return true;
  return flagOn(room.walls_locked);
}

function lockedWall(ctx, object) {
  return kindOf(object) === 'wall' && wallsLocked(ctx);
}

function roleKeys(role) {
  const raw = Array.isArray(role && role.permissions) ? role.permissions : [];
  return raw.map((item) => text(typeof item === 'string' ? item : (item && (item.permission_key || item.key)))).filter(Boolean);
}

function holdsReturn(ctx, members, roles) {
  const mine = mineId(ctx);
  if (!mine) return false;
  const member = (Array.isArray(members) ? members : []).find((item) => text(item && item.identity_id) === mine);
  if (!member || text(member.membership_state).toLowerCase() !== 'active') return false;
  const held = new Set();
  for (const role of (Array.isArray(member.roles) ? member.roles : [])) {
    const id = text(role && (role.role_id || role));
    if (id) held.add(id);
  }
  for (const id of (Array.isArray(member.role_ids) ? member.role_ids : [])) {
    const roleId = text(id);
    if (roleId) held.add(roleId);
  }
  for (const role of (Array.isArray(roles) ? roles : [])) {
    if (!held.has(text(role && role.role_id))) continue;
    if (roleKeys(role).includes(RETURN_KEY)) return true;
  }
  return false;
}

function ensureReturn(ctx) {
  const governance = ctx.state.governance;
  const groupId = text(governance && governance.governing_group_id);
  const network = text(governance && (governance.governing_group_scope || 'local')).toLowerCase() === 'network';
  const token = `${network ? 'network' : 'local'}:${groupId}`;
  if (returnFor === token || returnLoading) return;
  returnFor = token;
  if (!groupId) {
    returnKey = false;
    return;
  }
  returnKey = null;
  returnLoading = true;
  const stamp = ++returnTicket;
  ctx.command('search_groups', {
    group_id: groupId,
    catalog: network ? 'network' : 'local',
    limit: 1,
    offset: 0,
  }).then((result) => {
    if (stamp !== returnTicket) return;
    const members = network
      ? result && result.network_members_by_group_id && result.network_members_by_group_id[groupId]
      : result && result.group_members_by_group_id && result.group_members_by_group_id[groupId];
    const roles = network
      ? result && result.network_roles_by_group_id && result.network_roles_by_group_id[groupId]
      : result && result.group_roles_by_group_id && result.group_roles_by_group_id[groupId];
    returnKey = holdsReturn(ctx, members, roles);
  }).catch(() => {
    if (stamp !== returnTicket) return;
    returnKey = false;
  }).finally(() => {
    if (stamp !== returnTicket) return;
    returnLoading = false;
    paint(ctx);
  });
}

function take(ctx, objectId, commandName) {
  run(ctx, async () => {
    await ctx.command(commandName, { object_id: objectId });
    if (picked === objectId) {
      picked = '';
      detail = null;
    }
    if (typeof ctx.refreshPlace === 'function') await ctx.refreshPlace();
  });
}

function channelRows(item) {
  const fields = Array.isArray(item && item.channel_fields) ? item.channel_fields : [];
  const byName = new Map();
  for (const field of fields) {
    const name = text(field && field.name);
    if (name) byName.set(name, field);
  }
  const names = Array.isArray(item && item.known_channels) ? item.known_channels : [];
  for (const entry of names) {
    const name = text(entry);
    if (name && !byName.has(name)) byName.set(name, { name });
  }
  return [...byName.values()];
}

function channelWord(field) {
  const kind = text(field && field.event_kind);
  if (kind === 'fault') return 'Fault';
  if (kind === 'reconciliation' || (field && field.authoritative === true)) return 'Repaired';
  if (!kind) return 'No reading';
  return 'Open';
}

function needsRepair(field) {
  if (channelWord(field) === 'Repaired') return false;
  const raw = field && field.sequence_id;
  if (raw !== undefined && raw !== null && Number.isFinite(Number(raw))) return true;
  return !text(field && field.event_kind) && (field ? field.authoritative : undefined) === undefined;
}

async function repair(ctx, object, channel, field) {
  const objectId = text(object && object.object_id);
  const raw = field && field.sequence_id;
  const last = raw === undefined || raw === null || !Number.isFinite(Number(raw)) ? null : Number(raw);
  const next = last === null ? 1 : last + 1;
  const pluginId = text(detail && detail.metadata && detail.metadata.plugin_id);
  const metadata = { source: 'web_shell' };
  if (pluginId) metadata.plugin_id = pluginId;
  const value = field && field.value && typeof field.value === 'object' && !Array.isArray(field.value) ? field.value : {};
  await ctx.command('reconcile_object_channel', {
    object_id: objectId,
    channel,
    sequence_id: next,
    prior_sequence_id: last,
    divergence_kind: 'confirmed',
    predicted_sequence_id: last,
    authoritative_sequence_id: next,
    summary: 'repaired',
    payload: { ...value },
    metadata,
    sync_after: true,
  });
  if (typeof ctx.refreshPlace === 'function') await ctx.refreshPlace();
  await look(ctx, objectId);
}

function paintChannels(host, ctx, object) {
  const rows = channelRows(detail);
  if (!rows.length) return;
  const owned = canEdit(ctx, object);
  for (const field of rows) {
    const name = text(field.name);
    const row = document.createElement('div');
    row.className = 'room-row';
    const title = document.createElement('span');
    title.textContent = `${name} \u00b7 ${channelWord(field)}`;
    row.append(title);
    if (owned && needsRepair(field)) {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'quiet';
      button.textContent = 'Repair';
      button.setAttribute('aria-label', `Repair ${name}`);
      button.disabled = Boolean(ctx.state.thingsBusy);
      button.addEventListener('click', () => {
        run(ctx, () => repair(ctx, object, name, field));
      });
      row.append(button, infoMark('Repair writes the reading you are looking at. The owner can repair a channel. That writes the reading on the card, and a fault clears when the reading holds.'));
    }
    host.append(row);
  }
}

async function addItemDefinition(ctx, object, addition) {
  const objectId = text(object && object.object_id);
  if (!detail || text(detail.object_id) !== objectId || !addition) return;
  const metadata = { ...plainObject(detail.metadata) };
  const adds = Array.isArray(metadata.item_definition_adds) ? metadata.item_definition_adds.slice() : [];
  if (adds.some((item) => text(item && item.plugin_id) === addition.plugin_id)) return;
  adds.push({
    plugin_id: addition.plugin_id,
    affordances: addition.affordances,
    attachment_slots: addition.attachment_slots,
    metadata_keys: Object.keys(addition.metadata),
  });
  metadata.item_definition_adds = adds;
  await ctx.command('update_object_state', {
    object_id: objectId,
    state: plainObject(detail.state),
    metadata,
  });
  if (typeof ctx.refreshPlace === 'function') await ctx.refreshPlace();
  await look(ctx, objectId);
}

function paintItemAdds(host, ctx, object) {
  for (const words of appliedItemAdds(object)) {
    member(host, `Added to this item \u00b7 ${words}`);
  }
  if (!canEdit(ctx, object)) return;
  const pending = itemAddsFor(ctx, object);
  if (!pending.length) return;
  const row = document.createElement('div');
  row.className = 'ask';
  for (const addition of pending) {
    const words = [
      ...addition.affordances,
      ...addition.attachment_slots,
      ...Object.keys(addition.metadata),
    ];
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'quiet';
    button.textContent = 'Add definition';
    button.setAttribute('aria-label', `Add ${words.join(', ')} to this item`);
    button.disabled = Boolean(ctx.state.thingsBusy);
    button.addEventListener('click', () => {
      run(ctx, () => addItemDefinition(ctx, object, addition));
    });
    row.append(button);
  }
  host.append(row);
}

function paintClasses(host, ctx) {
  const items = classesFrom(ctx);
  for (const item of items) {
    member(host, classLine(item));
    const extra = freshClassWords(ctx, item);
    if (extra.length) member(host, `Adds ${extra.join(', ')} to the class ${item.name}`);
  }
  if (!items.length) return;
  const note = document.createElement('p');
  note.className = 'member';
  note.append(infoMark('A plugin that is on can define a class of items, or add definition to a class or one item. An addition does not replace the class. The addition does not replace the class.'));
  host.append(note);
}

function pluginLabel(ctx, object) {
  const plugins = Array.isArray(ctx.state.plugins) ? ctx.state.plugins : [];
  const same = detail && text(detail.object_id) === text(object && object.object_id);
  const pluginId = same ? text(detail.metadata && detail.metadata.plugin_id) : '';
  const kind = text(object && object.kind) || (same ? text(detail.object_kind) : '');
  const byId = pluginId ? plugins.find((plugin) => text(plugin.plugin_id) === pluginId) : null;
  const byKind = plugins.find((plugin) => text(pluginMeta(plugin).object_kind) === kind);
  const plugin = byId || byKind;
  if (plugin) return text(plugin.manifest && plugin.manifest.display_name) || text(plugin.plugin_id);
  return pluginId;
}

function channelEvent(objectId, channel, payload, pluginId, starter) {
  const metadata = {
    plugin_id: pluginId,
    source: 'web_shell',
  };
  if (starter) metadata.starter = true;
  return {
    object_id: objectId,
    channel,
    event_kind: 'prediction',
    sequence_id: 1,
    authoritative: false,
    confidence: 0.9,
    payload,
    metadata,
    sync_after: true,
  };
}

export async function placeDeclared(ctx, plugin) {
  const roomId = text(ctx.state.roomId);
  const meta = pluginMeta(plugin);
  const kind = text(meta.object_kind);
  const pluginId = text(plugin && plugin.plugin_id);
  if (!roomId || !kind || !pluginId || plugin.status !== 'enabled') return;
  const display = text(plugin.manifest && plugin.manifest.display_name) || kind;
  const state = plainObject(meta.default_state);
  const metadata = { plugin_id: pluginId };
  if (meta.starter) metadata.starter = true;
  const defaultChannel = text(meta.default_channel);
  if (defaultChannel) metadata.channel = defaultChannel;
  const channels = Array.isArray(meta.channels) ? meta.channels.map((item) => text(item)).filter(Boolean) : [];
  if (channels.length) metadata.channels = channels;
  const declared = stampedClass(ctx, plugin);
  if (declared) {
    metadata.definition_id = declared.definition_id;
    metadata.definition_name = declared.name;
    metadata.definition_type = declared.definition_type;
    metadata.is_fungible = declared.is_fungible;
    metadata.affordances = declared.affordances;
    metadata.attachment_slots = declared.attachment_slots;
    metadata.definition_metadata = declared.metadata;
  }
  const created = await ctx.command('create_object', {
    object_kind: kind,
    display_name: display,
    room_id: roomId,
    state,
    metadata,
  });
  const objectId = text(created && created.object_id);
  if (!objectId) throw new Error('The thing was not placed.');
  const published = new Set();
  const publish = async (channel, payload) => {
    if (!channel || published.has(channel)) return;
    published.add(channel);
    await ctx.command('publish_object_channel', channelEvent(objectId, channel, payload, pluginId, Boolean(meta.starter)));
  };
  if (defaultChannel) await publish(defaultChannel, { ...state });
  for (const channel of channels) {
    if (!Object.prototype.hasOwnProperty.call(state, channel)) continue;
    const value = state[channel];
    const payload = typeof value === 'string' ? { state: value, label: labelOf(value) } : { state: value };
    await publish(channel, payload);
  }
  const position = plainObject(meta.default_position);
  if (['x', 'y', 'z', 'vx', 'vy', 'vz'].some((key) => Object.prototype.hasOwnProperty.call(position, key))) {
    await ctx.command('set_object_position', {
      object_id: objectId,
      x: coord(position.x),
      y: coord(position.y),
      z: coord(position.z),
      vx: coord(position.vx),
      vy: coord(position.vy),
      vz: coord(position.vz),
      metadata: {
        plugin_id: pluginId,
        ...(meta.starter ? { starter: true } : {}),
        source: 'web_shell',
      },
    });
  }
  if (typeof ctx.refreshPlace === 'function') await ctx.refreshPlace();
  await look(ctx, objectId);
  if (typeof ctx.repaintThings === 'function') ctx.repaintThings();
}

function paintCreate(host, ctx) {
  const plugins = placeablePlugins(ctx);
  if (!plugins.length) {
    const waiting = document.createElement('p');
    waiting.className = 'card-note';
    waiting.append(infoMark('Turn on a plugin that places a thing.'));
    host.append(waiting);
    return;
  }
  const row = document.createElement('div');
  row.className = 'ask';
  for (const plugin of plugins) {
    const label = text(plugin.manifest && plugin.manifest.display_name) || text(pluginMeta(plugin).object_kind);
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'quiet';
    button.textContent = label;
    button.setAttribute('aria-label', `Place ${label}`);
    button.disabled = Boolean(ctx.state.thingsBusy);
    button.addEventListener('click', () => {
      run(ctx, () => placeDeclared(ctx, plugin));
    });
    row.append(button);
  }
  row.append(infoMark('A thing comes from a plugin that is on. Placing uses a plugin that is on and declares metadata.object_kind. The thing names that plugin. This does not join a room.'));
  host.append(row);
}

function draftKey(objectId, actionId, name) {
  return `${objectId}::${actionId}::${name}`;
}

function remember(form) {
  for (const control of form.querySelectorAll('[data-key]')) {
    const key = control.getAttribute('data-key');
    if (!key) continue;
    drafts.set(key, control.type === 'checkbox' ? (control.checked ? 'yes' : 'no') : control.value);
  }
}

function allowedValues(param) {
  return (Array.isArray(param && param.allowed_values) ? param.allowed_values : [])
    .map((item) => text(item))
    .filter(Boolean);
}

function gather(parameters, objectId, actionId) {
  const out = {};
  for (const param of parameters) {
    const name = text(param && param.name);
    if (!name) continue;
    const type = text(param.type).toLowerCase() || 'string';
    const required = Boolean(param.required);
    const key = draftKey(objectId, actionId, name);
    const raw = drafts.has(key) ? String(drafts.get(key)) : '';
    if (type === 'boolean') {
      out[name] = raw === 'yes';
      continue;
    }
    if (type === 'number') {
      const trimmed = raw.trim();
      if (!trimmed) {
        if (required) return { error: `${name} needs a number.` };
        continue;
      }
      const value = Number(trimmed);
      if (!Number.isFinite(value)) return { error: `${name} needs a number.` };
      out[name] = value;
      continue;
    }
    const choices = type === 'enum' ? allowedValues(param) : [];
    if (choices.length) {
      const choice = raw.trim();
      if (!choice || !choices.includes(choice)) {
        if (required || choice) return { error: `${name} needs a choice.` };
        continue;
      }
      out[name] = choice;
      continue;
    }
    const trimmed = raw.trim();
    if (!trimmed) {
      if (required) return { error: `${name} needs a detail.` };
      continue;
    }
    out[name] = trimmed;
  }
  return { parameters: out };
}

function appendDetails(host, ctx, object, action, parameters) {
  const objectId = text(object.object_id);
  const actionId = text(action.action_id);
  const name = thingName(object, detail);
  const label = text(action.label) || actionId || 'Action';
  const form = document.createElement('form');
  form.className = 'ask';
  for (const param of parameters) {
    const paramName = text(param && param.name);
    if (!paramName) continue;
    const type = text(param.type).toLowerCase() || 'string';
    const key = draftKey(objectId, actionId, paramName);
    const wrap = document.createElement('label');
    wrap.append(document.createTextNode(paramName));
    const choices = type === 'enum' ? allowedValues(param) : [];
    const control = choices.length ? document.createElement('select') : document.createElement('input');
    if (choices.length) {
      const blank = document.createElement('option');
      blank.value = '';
      blank.textContent = 'Choose';
      control.append(blank);
      for (const item of choices) {
        const option = document.createElement('option');
        option.value = item;
        option.textContent = item;
        control.append(option);
      }
      const current = drafts.has(key) ? String(drafts.get(key)) : '';
      control.value = choices.includes(current) ? current : '';
    } else if (type === 'boolean') {
      control.type = 'checkbox';
      control.checked = drafts.get(key) === 'yes';
    } else {
      control.type = type === 'number' ? 'number' : 'text';
      if (type === 'number') control.step = 'any';
      control.value = drafts.has(key) ? String(drafts.get(key)) : '';
    }
    control.dataset.key = key;
    control.dataset.detail = paramName;
    control.setAttribute('aria-label', paramName);
    control.disabled = Boolean(ctx.state.thingsBusy);
    control.addEventListener('input', () => remember(form));
    control.addEventListener('change', () => remember(form));
    wrap.append(control);
    form.append(wrap);
  }
  const button = document.createElement('button');
  button.type = 'submit';
  button.className = 'solid';
  button.textContent = 'Run';
  button.setAttribute('aria-label', `Run ${label} on the ${name}`);
  button.disabled = Boolean(ctx.state.thingsBusy);
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    remember(form);
    const gathered = gather(parameters, objectId, actionId);
    if (gathered.error) {
      ctx.state.thingsError = gathered.error;
      paint(ctx);
      return;
    }
    act(ctx, objectId, actionId, gathered.parameters);
  });
  form.append(button, infoMark('An action that needs details takes them here.'));
  host.append(form);
}

function actionMode(action) {
  const mode = text(action && action.availability && action.availability.mode).toLowerCase();
  if (mode === 'off' || mode === 'public') return mode;
  return 'private';
}

async function setAvailability(ctx, object, actionId, mode) {
  const objectId = text(object && object.object_id);
  await ctx.command('set_object_action_availability', {
    object_id: objectId,
    action_id: actionId,
    mode,
    owner_override: true,
  });
  if (typeof ctx.refreshPlace === 'function') await ctx.refreshPlace();
  await look(ctx, objectId);
}

function paintModes(host, ctx, object, action) {
  if (!canEdit(ctx, object)) return;
  const actionId = text(action && action.action_id);
  if (!actionId) return;
  const current = actionMode(action);
  const label = text(action.label) || actionId;
  const row = document.createElement('div');
  row.className = 'permission';
  const name = document.createElement('span');
  const captions = { off: 'Off', private: 'Private', public: 'Public' };
  name.textContent = `${label} \u00b7 ${captions[current]}`;
  row.append(name);
  for (const [caption, mode] of [['Off', 'off'], ['Private', 'private'], ['Public', 'public']]) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'quiet';
    button.textContent = caption;
    button.setAttribute('aria-label', `Set ${label} ${mode}`);
    button.disabled = Boolean(ctx.state.thingsBusy) || current === mode;
    button.addEventListener('click', () => {
      run(ctx, () => setAvailability(ctx, object, actionId, mode));
    });
    row.append(button);
  }
  row.append(infoMark('The owner can set an action off, private, or public. Off and private stay with the owner.'));
  host.append(row);
}

function paintActions(host, ctx, object) {
  const surface = detail && detail.control_surface;
  const actions = surface && Array.isArray(surface.actions) ? surface.actions : [];
  const name = thingName(object, detail);
  if (!actions.length) {
    const empty = document.createElement('p');
    empty.className = 'member';
    empty.textContent = 'No actions.';
    host.append(empty);
    return;
  }
  for (const action of actions) {
    const actionId = text(action.action_id);
    const label = text(action.label) || actionId || 'Action';
    const row = document.createElement('div');
    row.className = 'room-row';
    const title = document.createElement('span');
    const allowed = canUse(ctx, object, action);
    const presets = action.ui_hints && Array.isArray(action.ui_hints.presets) ? action.ui_hints.presets : [];
    const parameters = Array.isArray(action.parameters) ? action.parameters : [];
    const modeWord = actionMode(action) === 'off' ? 'Off' : 'Private';
    title.textContent = allowed ? label : `${label} \u00b7 ${modeWord}`;

    row.append(title);
    if (allowed && actionId && presets.length) {
      for (const preset of presets) {
        const presetLabel = text(preset.label) || label;
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'quiet';
        button.textContent = presetLabel;
        button.setAttribute('aria-label', `${presetLabel} for the ${name}`);
        button.disabled = Boolean(ctx.state.thingsBusy);
        button.addEventListener('click', () => {
          act(ctx, text(object.object_id), actionId, preset.parameters || {});
        });
        row.append(button);
      }
    } else if (allowed && actionId && !parameters.length) {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'quiet';
      button.textContent = 'Run';
      button.setAttribute('aria-label', `Run ${label} on the ${name}`);
      button.disabled = Boolean(ctx.state.thingsBusy);
      button.addEventListener('click', () => {
        act(ctx, text(object.object_id), actionId, {});
      });
      row.append(button);
    }
    host.append(row);
    if (allowed && actionId && !presets.length && parameters.length) {
      appendDetails(host, ctx, object, action, parameters);
    }
    paintModes(host, ctx, object, action);
  }
}

export function mount(host, ctx) {
  const draw = () => {
    host.replaceChildren();
    const error = document.createElement('p');
    error.className = 'panel-error';
    error.textContent = ctx.state.thingsError || '';
    error.hidden = !ctx.state.thingsError;
    host.append(error);

    const roomId = text(ctx.state.roomId);
    if (!roomId) {
      const waiting = document.createElement('p');
      waiting.className = 'empty';
      waiting.textContent = 'Choose a room.';
      waiting.append(infoMark('Join a room to see what is here.'));
      host.append(waiting);
    } else if (!ctx.state.floor) {
      const waiting = document.createElement('p');
      waiting.className = 'empty';
      waiting.textContent = 'Things are still loading.';
      host.append(waiting);
    } else {
      const objects = objectsOf(ctx);
      const live = objects.find((object) => text(object && object.object_id) === picked);
      if (!live) {
        picked = '';
        detail = null;
      }
      if (!objects.length) {
        const empty = document.createElement('p');
        empty.className = 'empty';
        empty.textContent = 'Nothing is placed here.';
        host.append(empty);
      }
      for (const object of objects) {
        const name = thingName(object, detail);
        const row = document.createElement('div');
        row.className = 'room-row';
        const who = document.createElement('span');
        who.textContent = name;
        row.append(who);
        const lookButton = document.createElement('button');
        lookButton.type = 'button';
        lookButton.className = 'quiet';
        lookButton.textContent = 'Look';
        lookButton.setAttribute('aria-label', `Look at the ${name}`);
        lookButton.disabled = Boolean(ctx.state.thingsBusy);
        lookButton.addEventListener('click', () => {
          const objectId = text(object.object_id);
          if (!objectId) return;
          run(ctx, () => look(ctx, objectId));
        });
        row.append(lookButton, infoMark('Looking at one reads it, and a public action or a preset can run.'));
        const objectId = text(object.object_id);
        const owner = ownerOf(object);
        const mine = mineId(ctx);
        if (lockedWall(ctx, object)) {
          row.append(infoMark('A locked wall stays.'));
          host.append(row);
        } else if (objectId && mine && owner === mine) {
          const pickup = document.createElement('button');
          pickup.type = 'button';
          pickup.className = 'quiet';
          pickup.textContent = 'Pick up';
          pickup.setAttribute('aria-label', `Pick up the ${name}`);
          pickup.disabled = Boolean(ctx.state.thingsBusy);
          pickup.addEventListener('click', () => {
            take(ctx, objectId, 'delete_object');
          });
          row.append(pickup, infoMark('The owner can pick one up.'));
          host.append(row);
        } else if (objectId && owner && owner !== mine) {
          ensureReturn(ctx);
          if (returnKey === true) {
            const give = document.createElement('button');
            give.type = 'button';
            give.className = 'quiet';
            give.textContent = 'Return';
            give.setAttribute('aria-label', `Return the ${name}`);
            give.disabled = Boolean(ctx.state.thingsBusy);
            give.addEventListener('click', () => {
              take(ctx, objectId, 'return_object_to_owner');
            });
            row.append(give);
          }
          row.append(infoMark("Returning someone else's thing needs the return key on an active role. The group owner, room edit, and the node owner do not carry that key. Returning someone else's thing needs that key on a role."));
          host.append(row);
        } else {
          host.append(row);
        }
        const from = pluginLabel(ctx, object);
        if (from) {
          member(host, `From \u00b7 ${from}`);
        }
        paintClass(host, ctx, object);
        if (live && text(object.object_id) === text(live.object_id)) {
          paintChannels(host, ctx, object);
          paintItemAdds(host, ctx, object);
          paintActions(host, ctx, object);
        }
      }
      paintClasses(host, ctx);
      paintCreate(host, ctx);
    }

  };
  draw();
  return { refresh: draw, destroy() {} };
}
