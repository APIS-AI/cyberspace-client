import { infoMark } from '/desk/modules/info.js';
import { personName } from '/desk/modules/names.js';
import { CHOICES as ROLE_CHOICES, holdsRole, roleMembers } from '/desk/modules/roles.js';

export const id = 'groups';
export const title = 'Groups';

const ROLE_WORDS = Object.fromEntries(ROLE_CHOICES);
const PAGE_SIZES = [5, 10, 25, 50];

let createDraft = '';
let networkDraft = false;
const inviteDrafts = new Map();
const addRoleNames = new Map();
const addRolePerms = new Map();
const editRoleNames = new Map();
const editRolePerms = new Map();
const editingRoles = new Set();
const selectedRoles = new Map();
let queryDraft = '';
let pageSize = 10;
let offset = 0;
let page = null;
let selectedKey = '';
let epoch = 0;
let ticket = 0;

export function reset() {
  epoch += 1;
  ticket += 1;
  createDraft = '';
  networkDraft = false;
  inviteDrafts.clear();
  addRoleNames.clear();
  addRolePerms.clear();
  editRoleNames.clear();
  editRolePerms.clear();
  editingRoles.clear();
  selectedRoles.clear();
  queryDraft = '';
  pageSize = 10;
  offset = 0;
  page = null;
  selectedKey = '';
}

function groupName(group) {
  return String(group.display_name || group.group_display_name || group.group_key || group.group_id || 'Group');
}

function selfId(ctx) {
  const session = ctx.state.session || {};
  return String(session.identity_id || '');
}

function governing(group, governance) {
  if (!governance || !group) return false;
  return group.group_id === governance.governing_group_id
    && (group.group_scope || 'local') === (governance.governing_group_scope || 'local');
}

function run(ctx, draw, work) {
  if (ctx.state.groupBusy) return;
  ctx.state.groupBusy = true;
  ctx.state.groupError = '';
  draw();
  work().then(async () => {
    if (typeof ctx.refreshSocial === 'function') await ctx.refreshSocial();
    await loadPage(ctx);
  }).catch((err) => {
    ctx.state.groupError = err.message || String(err);
  }).finally(() => {
    ctx.state.groupBusy = false;
    if (typeof ctx.repaintGroups === 'function') ctx.repaintGroups();
    else draw();
  });
}

function pair(labelText, acceptLabel, declineLabel, busy, onAccept, onDecline) {
  const row = document.createElement('div');
  row.className = 'room-row';
  const who = document.createElement('span');
  who.textContent = labelText;
  const actions = document.createElement('span');
  actions.className = 'plugin-actions';
  const accept = document.createElement('button');
  accept.type = 'button';
  accept.className = 'solid';
  accept.textContent = 'Accept';
  accept.setAttribute('aria-label', acceptLabel);
  accept.disabled = busy;
  accept.addEventListener('click', onAccept);
  const decline = document.createElement('button');
  decline.type = 'button';
  decline.className = 'quiet';
  decline.textContent = 'Decline';
  decline.setAttribute('aria-label', declineLabel);
  decline.disabled = busy;
  decline.addEventListener('click', onDecline);
  actions.append(accept, decline);
  row.append(who, actions);
  return row;
}

function paint(ctx, options) {
  if (typeof ctx.repaintGroups === 'function') ctx.repaintGroups(options);
}

let syncInFlight = false;

export async function sync(ctx) {
  if (syncInFlight || ctx.state.groupBusy) return;
  syncInFlight = true;
  const before = JSON.stringify(page);
  try {
    await loadPage(ctx);
    if (JSON.stringify(page) !== before) {
      paint(ctx, { background: true });
    }
  } catch {
    // ignore transient poll errors
  } finally {
    syncInFlight = false;
  }
}

async function loadPage(ctx) {
  const query = queryDraft.trim();
  const mine = ++ticket;
  const generation = epoch;
  const result = await ctx.command('search_groups', {
    query,
    catalog: 'all',
    limit: pageSize,
    offset,
  });
  if (mine !== ticket || generation !== epoch) return;
  page = {
    count: Number(result && result.count) || 0,
    groups: Array.isArray(result && result.groups) ? result.groups : [],
    members: (result && result.group_members_by_group_id) || {},
    roles: (result && result.group_roles_by_group_id) || {},
    network: Array.isArray(result && result.network_groups) ? result.network_groups : [],
    networkMembers: (result && result.network_members_by_group_id) || {},
    networkRoles: (result && result.network_roles_by_group_id) || {},
  };
}

function look(ctx, draw) {
  if (ctx.state.groupBusy) return;
  ctx.state.groupBusy = true;
  ctx.state.groupError = '';
  draw();
  loadPage(ctx).catch((err) => {
    ctx.state.groupError = err.message || String(err);
    page = { count: 0, groups: [], members: {}, roles: {}, network: [], networkMembers: {}, networkRoles: {} };
  }).finally(() => {
    ctx.state.groupBusy = false;
    paint(ctx);
  });
}

function sizeSelect(busy, ctx, draw) {
  const select = document.createElement('select');
  select.className = 'page-size';
  select.setAttribute('aria-label', 'How many groups');
  select.disabled = busy;
  for (const size of PAGE_SIZES) {
    const option = document.createElement('option');
    option.value = String(size);
    option.textContent = String(size);
    select.append(option);
  }
  select.value = String(pageSize);
  select.addEventListener('change', () => {
    const next = Number(select.value);
    if (!PAGE_SIZES.includes(next) || next === pageSize) return;
    pageSize = next;
    offset = 0;
    look(ctx, draw);
  });
  return select;
}

function pager(host, busy, ctx, draw) {
  if (!page) return;
  const row = document.createElement('div');
  row.className = 'ask';
  const note = document.createElement('span');
    const start = page.count ? offset + 1 : 0;
    const end = page.count ? Math.min(offset + page.groups.length, page.count) : 0;
    const networkCount = Array.isArray(page.network) ? page.network.length : 0;
    if (page.count) {
      note.textContent = `Showing ${start}\u2013${end} of ${page.count}`;
      if (networkCount) note.textContent += ` \u00b7 ${networkCount} network`;
    } else {
      note.textContent = networkCount ? `${networkCount} network` : `Showing ${start}\u2013${end} of ${page.count}`;
    }
    const previous = document.createElement('button');
    previous.type = 'button';
    previous.className = 'quiet';
    previous.textContent = 'Previous';
    previous.disabled = busy || offset === 0;
    previous.addEventListener('click', () => {
      offset = Math.max(0, offset - pageSize);
      look(ctx, draw);
    });
    const next = document.createElement('button');
    next.type = 'button';
    next.className = 'quiet';
    next.textContent = 'Next';
    const more = offset + pageSize < page.count || networkCount === pageSize;
    next.disabled = busy || !more;
    next.addEventListener('click', () => {
      offset += pageSize;
      look(ctx, draw);
    });
    row.append(note, previous, next, infoMark('The page size and the previous and next buttons keep the matches to one page.'));
    host.append(row);
  }

  function entryKey(kind, group) {
    return `${kind}:${String(group.group_id || '')}`;
  }

  function listedGroups() {
    const entries = [];
    const locals = Array.isArray(page && page.groups) ? page.groups : [];
    const network = Array.isArray(page && page.network) ? page.network : [];
    for (const group of locals) {
      entries.push({
        kind: 'local',
        group,
        members: page.members && page.members[group.group_id],
        roles: page.roles && page.roles[group.group_id],
      });
    }
    for (const group of network) {
      entries.push({
        kind: 'network',
        group,
        members: page.networkMembers && page.networkMembers[group.group_id],
        roles: page.networkRoles && page.networkRoles[group.group_id],
      });
    }
    return entries;
  }

function permissionKeys(role) {
  const raw = Array.isArray(role && role.permissions) ? role.permissions : [];
  return raw.map((item) => {
    return String(typeof item === 'string' ? item : (item.permission_key || item.key || '')).trim();
  }).filter(Boolean);
}

function roleLabel(role) {
  const name = String(role.display_name || role.role_key || role.role_id || 'Role').trim() || 'Role';
  const words = permissionKeys(role).map((key) => ROLE_WORDS[key] || key);
  const bits = [name];
  if (words.length) bits.push(words.join(', '));
  if (role.protected) bits.push('Stays');
  return bits.join(' \u00b7 ');
}

function permSet(store, key) {
  if (!store.has(key)) store.set(key, new Set());
  return store.get(key);
}

function permissionChecks(host, key, store, busy, groupLabel) {
  const permits = document.createElement('div');
  permits.className = 'permits';
  const chosen = permSet(store, key);
  for (const [permission, permissionLabel] of ROLE_CHOICES) {
    const choice = document.createElement('label');
    const box = document.createElement('input');
    box.type = 'checkbox';
    box.disabled = busy;
    box.checked = chosen.has(permission);
    box.setAttribute('aria-label', `${permissionLabel} for ${groupLabel}`);
    box.addEventListener('change', () => {
      const set = permSet(store, key);
      if (box.checked) set.add(permission);
      else set.delete(permission);
    });
    choice.append(box, document.createTextNode(` ${permissionLabel}`));
    permits.append(choice);
  }
  host.append(permits);
}

function paintRoles(card, ctx, draw, group, members, roles, kind, busy, owner, groupLabel) {
  const listed = (Array.isArray(roles) ? roles : []).filter((role) => String(role.role_id || '').trim());
  if (!listed.length && !owner) return;
  const heading = document.createElement('p');
  heading.className = 'card-note';
  heading.textContent = 'Roles';
  heading.append(infoMark('The owner can add a role, change its name and permissions, and remove it. A protected role stays.'));
  card.append(heading);
  const pickKey = `${kind}:${String(group.group_id || '')}`;
  const ids = listed.map((role) => String(role.role_id).trim());
  let chosenId = selectedRoles.get(pickKey) || '';
  if (chosenId === 'new') {
    if (!owner) chosenId = ids[0] || '';
  } else if (!ids.includes(chosenId)) {
    chosenId = ids[0] || (owner ? 'new' : '');
  }
  if (chosenId) selectedRoles.set(pickKey, chosenId);
  const row = document.createElement('div');
  row.className = 'ask';
  const pick = document.createElement('select');
  pick.setAttribute('aria-label', 'Roles');
  pick.disabled = busy;
  for (const role of listed) {
    const option = document.createElement('option');
    option.value = String(role.role_id).trim();
    option.textContent = roleLabel(role);
    pick.append(option);
  }
  if (owner) {
    const option = document.createElement('option');
    option.value = 'new';
    option.textContent = 'New role';
    pick.append(option);
  }
  if (chosenId) pick.value = chosenId;
  pick.addEventListener('change', () => {
    selectedRoles.set(pickKey, pick.value);
    draw();
  });
  row.append(pick, infoMark('Choose a role from the list. New role adds one.'));
  const role = listed.find((item) => String(item.role_id).trim() === chosenId);
  const roleId = role ? String(role.role_id).trim() : '';
  const key = roleId ? `${pickKey}:${roleId}` : '';
  if (role && owner && !role.protected) {
    const edit = document.createElement('button');
    edit.type = 'button';
    edit.className = 'quiet';
    edit.textContent = editingRoles.has(key) ? 'Close' : 'Edit';
    edit.setAttribute('aria-label', `Edit role ${roleLabel(role)}`);
    edit.disabled = busy;
    edit.addEventListener('click', () => {
      if (editingRoles.has(key)) editingRoles.delete(key);
      else {
        editRoleNames.set(key, String(role.display_name || role.role_key || '').trim());
        editRolePerms.set(key, new Set(permissionKeys(role)));
        editingRoles.add(key);
      }
      draw();
    });
    const remove = document.createElement('button');
    remove.type = 'button';
    remove.className = 'danger';
    remove.textContent = 'Delete role';
    remove.setAttribute('aria-label', `Delete role ${roleLabel(role)}`);
    remove.disabled = busy;
    remove.addEventListener('click', () => {
      const sure = window.confirm(`Delete ${String(role.display_name || 'this role')} from the group?`);
      if (!sure) return;
      const command = kind === 'network' ? 'delete_network_group_role' : 'delete_group_role';
      run(ctx, draw, async () => {
        await ctx.command(command, { group_id: group.group_id, role_id: roleId });
        editingRoles.delete(key);
        editRoleNames.delete(key);
        editRolePerms.delete(key);
        if (selectedRoles.get(pickKey) === roleId) selectedRoles.delete(pickKey);
      });
    });
    row.append(edit, remove);
  }
  card.append(row);
  if (role) {
    const network = kind === 'network';
    const me = members.find(m => m.identity_id === selfId(ctx) && m.membership_state === 'active');
    const canAssign = owner || (me && listed.some(r => holdsRole(me, r) &&
      permissionKeys(r).some(p => p === 'group.role.assign' || (network && p === 'group.admin'))));
    function change(action, memberId) {
      const command = action === 'assign'
        ? (network ? 'assign_network_group_role' : 'assign_group_role')
        : (network ? 'unassign_network_group_role' : 'unassign_group_role');
      run(ctx, draw, () => ctx.command(command, {
        group_id: group.group_id, member_identity_id: memberId, role_id: roleId,
      }));
    }
    roleMembers(card, role, members, {
      busy, change: canAssign ? change : null, protectedOwner: network ? null : group.owner_identity_id,
    });
  }
  if (chosenId === 'new' && owner) {
    const addKey = pickKey;
    const create = document.createElement('form');
    create.className = 'ask';
    const input = document.createElement('input');
    input.type = 'text';
    input.placeholder = 'New role';
    input.autocomplete = 'off';
    input.disabled = busy;
    input.value = addRoleNames.get(addKey) || '';
    input.setAttribute('aria-label', `New role in ${groupLabel}`);
    input.addEventListener('input', () => {
      addRoleNames.set(addKey, input.value);
    });
    create.append(input);
    permissionChecks(create, addKey, addRolePerms, busy, groupLabel);
    const add = document.createElement('button');
    add.type = 'submit';
    add.className = 'solid';
    add.textContent = 'Add role';
    add.setAttribute('aria-label', `Add role in ${groupLabel}`);
    add.disabled = busy;
    create.addEventListener('submit', (event) => {
      event.preventDefault();
      const displayName = String(addRoleNames.get(addKey) || '').trim();
      if (!displayName) {
        ctx.state.groupError = 'A role needs a name.';
        paint(ctx);
        return;
      }
      const command = kind === 'network' ? 'create_network_group_role' : 'create_group_role';
      run(ctx, draw, async () => {
        await ctx.command(command, {
          group_id: group.group_id,
          display_name: displayName,
          title: '',
          permissions: [...permSet(addRolePerms, addKey)],
        });
        addRoleNames.set(addKey, '');
        permSet(addRolePerms, addKey).clear();
        selectedRoles.delete(pickKey);
      });
    });
    create.append(add);
    card.append(create);
    return;
  }
  if (!(role && owner && roleId && !role.protected && editingRoles.has(key))) return;
  const editor = document.createElement('form');
  editor.className = 'ask';
  const input = document.createElement('input');
  input.type = 'text';
  input.autocomplete = 'off';
  input.disabled = busy;
  input.value = editRoleNames.get(key) || '';
  input.setAttribute('aria-label', `Role name for ${roleLabel(role)}`);
  input.addEventListener('input', () => {
    editRoleNames.set(key, input.value);
  });
  editor.append(input);
  permissionChecks(editor, key, editRolePerms, busy, groupLabel);
  const save = document.createElement('button');
  save.type = 'submit';
  save.className = 'solid';
  save.textContent = 'Save';
  save.setAttribute('aria-label', `Save role ${roleLabel(role)}`);
  save.disabled = busy;
  editor.addEventListener('submit', (event) => {
    event.preventDefault();
    const displayName = String(editRoleNames.get(key) || '').trim();
    if (!displayName) {
      ctx.state.groupError = 'A role needs a name.';
      paint(ctx);
      return;
    }
    const command = kind === 'network' ? 'update_network_group_role' : 'update_group_role';
    run(ctx, draw, async () => {
      await ctx.command(command, {
        group_id: group.group_id,
        role_id: roleId,
        display_name: displayName,
        title: '',
        permissions: [...permSet(editRolePerms, key)],
      });
      editingRoles.delete(key);
    });
  });
  editor.append(save);
  card.append(editor);
}

  function groupCard(ctx, draw, group, members, roles, kind, busy) {
    const network = kind === 'network';
    const scoped = network ? { ...group, group_scope: group.group_scope || 'network' } : group;
    const name = groupName(scoped);
    const card = document.createElement('section');
    card.className = 'group';
    const heading = document.createElement('div');
    heading.className = 'plugin-heading';
    const title = document.createElement('h3');
    title.textContent = name;
    const isGoverning = governing(scoped, ctx.state.governance);
    const mark = document.createElement('span');
    mark.className = isGoverning ? 'status status-enabled' : 'status';
    mark.textContent = isGoverning
      ? (network ? 'governing \u00b7 network' : 'governing')
      : (network ? 'network' : (group.visibility || 'local'));
    heading.append(title, mark);
    card.append(heading);

    const surname = network ? String(group.surname_overlay || '').trim() : '';
    if (surname) {
      const line = document.createElement('p');
      line.className = 'member';
      line.textContent = `Surname \u00b7 ${surname}`;
      card.append(line);
    }

    const listed = Array.isArray(members) ? members : [];
    if (listed.length) {
      const list = document.createElement('p');
      list.className = 'member';
      list.textContent = listed.map((member) => {
        const who = personName(member);
        const state = String(member.membership_state || '');
        return state && state !== 'active' ? `${who} (${state})` : who;
      }).join(', ');
      card.append(list);
    }

    const actions = document.createElement('div');
    actions.className = 'plugin-actions';
    const membership = String(group.membership_state || '').trim().toLowerCase();
    const governable = !network || !membership || membership === 'active';
    if (!isGoverning && governable) {
      const set = document.createElement('button');
      set.type = 'button';
      set.className = 'quiet';
      set.textContent = 'Make governing';
      set.setAttribute('aria-label', `Make ${name} the governing group`);
      set.disabled = busy;
      set.addEventListener('click', () => {
        run(ctx, draw, async () => {
          await ctx.command('set_governing_group', {
            group_id: group.group_id,
            group_scope: scoped.group_scope || 'local',
          });
          if (typeof ctx.refreshPlugins === 'function') await ctx.refreshPlugins();
        });
      });
      actions.append(set, infoMark('Make one group the governing group.'));
    }
    const mine = selfId(ctx);
    const owner = mine && String(group.owner_identity_id || '') === mine;
    if (owner) {
      const remove = document.createElement('button');
      remove.type = 'button';
      remove.className = 'danger';
      remove.textContent = network ? 'Remove network group' : 'Remove group';
      remove.setAttribute('aria-label', network ? `Remove network group ${name}` : `Remove group ${name}`);
      remove.disabled = busy;
      remove.addEventListener('click', () => {
        const sure = window.confirm(network ? `Remove network group ${name}?` : `Remove ${name}?`);
        if (!sure) return;
        run(ctx, draw, () => ctx.command(network ? 'delete_network_group' : 'delete_group', {
          group_id: group.group_id,
        }));
      });
      actions.append(remove, infoMark('The owner can remove a group.'));
    }
    if (actions.childElementCount) card.append(actions);

    if (owner) {
      const invite = document.createElement('form');
      invite.className = 'ask';
      const field = document.createElement('input');
      field.type = 'text';
      field.placeholder = 'Name or identity ID to invite';
      field.autocomplete = 'off';
      field.spellcheck = false;
      field.value = inviteDrafts.get(group.group_id) || '';
      field.disabled = busy;
      field.setAttribute('aria-label', `Invite to ${name}`);
      field.addEventListener('input', () => {
        inviteDrafts.set(group.group_id, field.value);
      });
      const send = document.createElement('button');
      send.type = 'submit';
      send.className = 'quiet';
      send.textContent = 'Invite';
      send.setAttribute('aria-label', `Invite to ${name}`);
      send.disabled = busy;
      invite.addEventListener('submit', (event) => {
        event.preventDefault();
        const member = String(inviteDrafts.get(group.group_id) || '').trim();
        if (!member || ctx.state.groupBusy) return;
        const command = network ? 'invite_network_group_member' : 'invite_group_member';
        run(ctx, draw, async () => {
          await ctx.command(command, {
            group_id: group.group_id,
            member_identity_id: member,
          });
          inviteDrafts.set(group.group_id, '');
        });
      });
      invite.append(field, send, infoMark('Invite by identity id.'));
      card.append(invite);
    }
    paintRoles(card, ctx, draw, group, listed, roles, kind, busy, owner, name);
    return card;
  }

  function paintCreate(host, ctx, draw) {
    const busy = Boolean(ctx.state.groupBusy);
    const form = document.createElement('form');
    form.className = 'ask';
    const input = document.createElement('input');
    input.type = 'text';
    input.placeholder = 'New group';
    input.autocomplete = 'off';
    input.value = createDraft;
    input.disabled = busy;
    input.setAttribute('aria-label', 'New group name');
    input.addEventListener('input', () => {
      createDraft = input.value;
    });
    const create = document.createElement('button');
    create.type = 'submit';
    create.className = 'solid';
    create.textContent = 'Create';
    create.setAttribute('aria-label', 'Create group');
    create.disabled = busy;
    form.addEventListener('submit', (event) => {
      event.preventDefault();
      const name = createDraft.trim();
      if (!name || ctx.state.groupBusy) return;
      const command = networkDraft ? 'create_network_group' : 'create_group';
      const payload = networkDraft
        ? { display_name: name, visibility: 'private' }
        : { display_name: name, group_scope: 'local' };
      run(ctx, draw, async () => {
        await ctx.command(command, payload);
        createDraft = '';
        networkDraft = false;
        queryDraft = name;
        offset = 0;
        selectedKey = '';
      });
    });
    const localGroupsPolicy = ctx.state.localGroupsPolicy;
    const localRestricted = Boolean(localGroupsPolicy && localGroupsPolicy.can_create === false);
    if (localRestricted && !createDraft) networkDraft = true;
    const choice = document.createElement('label');
    const box = document.createElement('input');
    box.type = 'checkbox';
    box.checked = networkDraft;
    box.disabled = busy;
    box.setAttribute('aria-label', 'Create a network group');
    box.addEventListener('change', () => {
      networkDraft = box.checked;
    });
    choice.append(box, document.createTextNode(' Network'));
    form.append(input, choice, create, infoMark('It creates either one. Check Network to create a network group. A network group uses the network commands. A surname comes from the catalog.'));
    host.append(form);
  }

export function mount(host, ctx) {
  const draw = () => {
    host.replaceChildren();
    const error = document.createElement('p');
    error.className = 'panel-error';
    error.textContent = ctx.state.groupError || '';
    error.hidden = !ctx.state.groupError;
    host.append(error);

    const localGroupsPolicy = ctx.state.localGroupsPolicy;
    const localRestricted = Boolean(localGroupsPolicy && localGroupsPolicy.can_create === false);

    if (localRestricted) {
        const policyNote = document.createElement('p');
        policyNote.className = 'card-note';
        policyNote.textContent = 'Only the node owner can create local groups here. Leave Network checked to create a group on the identity server.';
        host.append(policyNote);
      } else if (localGroupsPolicy && localGroupsPolicy.can_edit === true) {
        const lgRow = document.createElement('div');
        lgRow.className = 'ask';
        const lgToggle = document.createElement('button');
        lgToggle.type = 'button';
        lgToggle.className = 'quiet';
        lgToggle.disabled = Boolean(ctx.state.groupBusy);
        lgToggle.textContent = localGroupsPolicy.allow_resident_local_groups
          ? 'Local groups: anyone (click to restrict to owner)'
          : 'Local groups: owner only (click to allow anyone)';
        lgToggle.addEventListener('click', () => {
          run(ctx, draw, async () => {
            const result = await ctx.command('set_local_groups_allowed', {
              enabled: !localGroupsPolicy.allow_resident_local_groups,
            });
            if (result && typeof result.allow_resident_local_groups === 'boolean') {
              ctx.state.localGroupsPolicy = result;
            }
            if (typeof ctx.repaintYou === 'function') ctx.repaintYou();
          });
        });
        lgRow.append(lgToggle, infoMark('Node owner toggle: allow or disallow visitors creating local groups on this node.'));
        host.append(lgRow);
      }

    const busy = Boolean(ctx.state.groupBusy);
    const localInvites = Array.isArray(ctx.state.groupInvites) ? ctx.state.groupInvites : [];
    const networkInvites = Array.isArray(ctx.state.networkInvites) ? ctx.state.networkInvites : [];
    if (localInvites.length || networkInvites.length) {
      const heading = document.createElement('p');
      heading.className = 'card-note';
      heading.textContent = 'Invitations';
      heading.append(infoMark('Accept or decline an invitation.'));
      host.append(heading);
    }
    for (const invite of localInvites) {
      const name = groupName(invite);
      const from = String(invite.invited_by_display_name || '').trim();
      host.append(pair(
        from ? `${name} \u00b7 from ${from}` : name,
        `Accept invitation to ${name}`,
        `Decline invitation to ${name}`,
        busy,
        () => run(ctx, draw, () => ctx.command('accept_group_invite', { group_id: invite.group_id })),
        () => run(ctx, draw, () => ctx.command('decline_group_invite', { group_id: invite.group_id })),
      ));
    }
    for (const invite of networkInvites) {
      const name = groupName(invite);
      const groupId = String(invite.group_id || '').trim();
      if (!groupId) continue;
      host.append(pair(
        `${name} \u00b7 network`,
        `Accept network invitation to ${name}`,
        `Decline network invitation to ${name}`,
        busy,
        () => run(ctx, draw, () => ctx.command('accept_network_group_invite', { group_id: groupId })),
        () => run(ctx, draw, () => ctx.command('decline_network_group_invite', { group_id: groupId })),
      ));
    }

    const search = document.createElement('form');
    search.className = 'ask';
    const query = document.createElement('input');
    query.type = 'text';
    query.placeholder = 'Search groups';
    query.autocomplete = 'off';
    query.spellcheck = false;
    query.value = queryDraft;
    query.disabled = busy;
    query.setAttribute('aria-label', 'Group search');
    query.addEventListener('input', () => {
      queryDraft = query.value;
    });
    const submit = document.createElement('button');
    submit.type = 'submit';
    submit.className = 'solid';
    submit.textContent = 'Search';
    submit.disabled = busy;
    search.addEventListener('submit', (event) => {
      event.preventDefault();
      offset = 0;
      look(ctx, draw);
    });
    search.append(query, sizeSelect(busy, ctx, draw), submit);
    host.append(search);

      const entries = listedGroups();
      const known = entries.some((entry) => entryKey(entry.kind, entry.group) === selectedKey);
      let showing = selectedKey;
      if (selectedKey !== 'new' && !known) {
        showing = entries.length && !createDraft ? entryKey(entries[0].kind, entries[0].group) : 'new';
        if (page) selectedKey = showing;
      }
      const pick = document.createElement('select');
      pick.setAttribute('aria-label', 'Groups');
      pick.disabled = busy;
      for (const entry of entries) {
        const option = document.createElement('option');
        const name = groupName(entry.group);
        option.value = entryKey(entry.kind, entry.group);
        option.textContent = entry.kind === 'network' ? `${name} \u00b7 network` : name;
        pick.append(option);
      }
      const fresh = document.createElement('option');
      fresh.value = 'new';
      fresh.textContent = 'New group';
      pick.append(fresh);
      pick.value = showing;
      pick.addEventListener('change', () => {
        selectedKey = pick.value;
        draw();
      });
      const row = document.createElement('div');
      row.className = 'ask';
      row.append(pick, infoMark('Choose a group from the list. New group adds one.'));
      host.append(row);
      if (showing === 'new') {
        paintCreate(host, ctx, draw);
      } else {
        const chosen = entries.find((entry) => entryKey(entry.kind, entry.group) === showing);
        if (chosen) {
          host.append(groupCard(ctx, draw, chosen.group, chosen.members, chosen.roles, chosen.kind, busy));
        }
      }
      if (!page) {
        const hint = document.createElement('p');
        hint.className = 'empty';
        hint.textContent = 'Search for a group.';
        host.append(hint);
      } else if (!entries.length) {
        const empty = document.createElement('p');
        empty.className = 'empty';
        empty.textContent = 'No groups matched.';
        host.append(empty);
      }
      if (page) pager(host, busy, ctx, draw);
  };
  draw();
  if (!page && ctx && ctx.state && ctx.state.session) {
    sync(ctx).catch(() => {});
  }
  return { refresh: draw, destroy() {} };
}
