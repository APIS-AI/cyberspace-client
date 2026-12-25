import { joinRequests } from '/desk/modules/join-requests.js';
import { infoMark } from '/desk/modules/info.js';
import { personName } from '/desk/modules/names.js';

export const id = 'moderation';
export const title = 'Moderation';

const JOIN_SIGNAL = 'room.on_join_request';

function isSelf(person, session) {
  const identity = String((session && session.identity_id) || '');
  const participant = String((session && session.participant_id) || '');
  if (identity && person.identity_id === identity) return true;
  if (participant && person.participant_id === participant) return true;
  return false;
}

function governingGroup(ctx) {
  const governance = ctx.state.governance;
  const group = governance && governance.governing_group;
  return group && typeof group === 'object' ? group : null;
}

function governingRoles(ctx) {
  const group = governingGroup(ctx);
  return group && Array.isArray(group.roles) ? group.roles : [];
}

function policiesOf(ctx) {
  const snapshot = ctx.state.snapshot;
  return snapshot && Array.isArray(snapshot.policies) ? snapshot.policies : [];
}

function policyMode(policies, action, kind, ref) {
  const match = (policies || []).find((item) =>
    item
    && item.action_key === action
    && item.target_kind === kind
    && String(item.target_ref || '') === String(ref || '')
  );
  const mode = match ? String(match.access_mode || '').trim().toLowerCase() : '';
  return mode === 'allow' || mode === 'deny' ? mode : 'inherit';
}

function admissionPlugins(ctx) {
  const plugins = Array.isArray(ctx.state.plugins) ? ctx.state.plugins : [];
  return plugins.filter((plugin) => {
    if (!plugin || plugin.status !== 'enabled') return false;
    const manifest = plugin.manifest || {};
    const metadata = manifest.metadata || {};
    const signals = Array.isArray(metadata.signal_subscriptions) ? metadata.signal_subscriptions : [];
    const runtime = plugin.plugin_runtime || {};
    return signals.includes(JOIN_SIGNAL) && runtime.execution_mode === 'subprocess_json_pipe';
  });
}

function pluginLabel(plugin) {
  const manifest = plugin && plugin.manifest;
  return String((manifest && manifest.display_name) || (plugin && plugin.plugin_id) || 'Plugin');
}

function assignedAdmission(ctx) {
  const snapshot = ctx.state.snapshot;
  const items = snapshot && Array.isArray(snapshot.plugin_assignments) ? snapshot.plugin_assignments : [];
  return items.find((item) => item && item.signal_name === JOIN_SIGNAL) || null;
}

function run(ctx, draw, work) {
  if (ctx.state.moderationBusy) return;
  ctx.state.moderationBusy = true;
  ctx.state.moderationError = '';
  draw();
  work().then(() => ctx.refreshPlace()).catch((err) => {
    ctx.state.moderationError = err.message || String(err);
  }).finally(() => {
    ctx.state.moderationBusy = false;
    if (typeof ctx.repaintModeration === 'function') ctx.repaintModeration();
    else draw();
  });
}

function personCards(host, ctx, draw, governed) {
  const snapshot = ctx.state.snapshot || {};
  const people = Array.isArray(snapshot.participants) ? snapshot.participants : [];
  const others = people.filter((person) => person && !isSelf(person, ctx.state.session));
  if (!others.length) {
    const empty = document.createElement('p');
    empty.className = 'empty';
    empty.textContent = 'No one else is in this room.';
    host.append(empty);
    return;
  }

  const policies = policiesOf(ctx);
  const busy = Boolean(ctx.state.moderationBusy);
  for (const person of others) {
    const name = personName(person);
    const card = document.createElement('section');
    card.className = 'group';
    const title = document.createElement('h3');
    title.textContent = name;
    card.append(title);
    const actions = document.createElement('div');
    actions.className = 'plugin-actions';
    const locked = busy || !governed;

    if (person.identity_id) {
      const muted = policyMode(policies, 'speak', 'identity', person.identity_id) === 'deny';
      const mute = document.createElement('button');
      mute.type = 'button';
      mute.className = muted ? 'quiet' : 'solid';
      mute.textContent = muted ? 'Unmute' : 'Mute';
      mute.setAttribute('aria-label', `${muted ? 'Unmute' : 'Mute'} ${name}`);
      mute.disabled = locked;
      mute.addEventListener('click', () => {
        run(ctx, draw, () => ctx.command('set_room_policy_rule', {
          room_id: ctx.state.roomId,
          action_key: 'speak',
          target_kind: 'identity',
          target_ref: person.identity_id,
          access_mode: muted ? 'inherit' : 'deny',
          reason: muted ? '' : 'manual_mute',
        }));
      });
      actions.append(mute);

      const blocked = policyMode(policies, 'join', 'identity', person.identity_id) === 'deny';
      const rejoin = document.createElement('button');
      rejoin.type = 'button';
      rejoin.className = 'quiet';
      rejoin.textContent = blocked ? 'Allow join' : 'Block rejoin';
      rejoin.setAttribute('aria-label', blocked ? `Allow ${name} to join` : `Block ${name} from rejoining`);
      rejoin.disabled = locked;
      rejoin.addEventListener('click', () => {
        run(ctx, draw, () => ctx.command('set_room_policy_rule', {
          room_id: ctx.state.roomId,
          action_key: 'join',
          target_kind: 'identity',
          target_ref: person.identity_id,
          access_mode: blocked ? 'inherit' : 'deny',
          reason: blocked ? '' : 'manual_block_rejoin',
        }));
      });
      actions.append(rejoin);
    }

    if (person.participant_id) {
      const kick = document.createElement('button');
      kick.type = 'button';
      kick.className = 'quiet';
      kick.textContent = 'Kick';
      kick.setAttribute('aria-label', `Kick ${name}`);
      kick.disabled = locked;
      kick.addEventListener('click', () => {
        const sure = window.confirm(`Remove ${name} from this room now?`);
        if (!sure) return;
        run(ctx, draw, () => ctx.command('kick_room_participant', {
          room_id: ctx.state.roomId,
          target_participant_id: person.participant_id,
          reason: 'manual_kick',
        }));
      });
      actions.append(kick);
    }

    if (person.identity_id) {
      const ban = document.createElement('button');
      ban.type = 'button';
      ban.className = 'danger';
      ban.textContent = 'Ban';
      ban.setAttribute('aria-label', `Ban ${name}`);
      ban.disabled = locked;
      ban.addEventListener('click', () => {
        const sure = window.confirm(`Ban ${name} and remove them from this room?`);
        if (!sure) return;
        run(ctx, draw, () => ctx.command('ban_room_identity', {
          room_id: ctx.state.roomId,
          target_identity_id: person.identity_id,
          target_participant_id: person.participant_id || null,
          reason: 'manual_ban',
        }));
      });
      actions.append(ban);
    }

    actions.append(infoMark('It mutes, blocks rejoin, kicks, and bans someone in the current room after a governing group is set.'));
    card.append(actions);
    host.append(card);
  }
}

function admission(host, ctx, draw) {
  const section = document.createElement('section');
  section.className = 'group';
  const heading = document.createElement('h3');
  heading.textContent = 'Admission';
  heading.append(infoMark('Without an admission plugin, review requests manually under Pending join requests. The menu names the plugin that admits people to this room.'));
  section.append(heading);
  const assigned = assignedAdmission(ctx);
  const plugins = admissionPlugins(ctx);
  const row = document.createElement('div');
  row.className = 'ask';
  const select = document.createElement('select');
  select.setAttribute('aria-label', 'Admission plugin');
  select.disabled = Boolean(ctx.state.moderationBusy);
  const empty = document.createElement('option');
  empty.value = '';
  empty.textContent = 'No assigned plugin';
  select.append(empty);
  for (const plugin of plugins) {
    const option = document.createElement('option');
    option.value = plugin.plugin_id;
    option.textContent = pluginLabel(plugin);
    select.append(option);
  }
  if (assigned && assigned.plugin_id && !plugins.some((item) => item.plugin_id === assigned.plugin_id)) {
    const option = document.createElement('option');
    option.value = assigned.plugin_id;
    option.textContent = String(assigned.plugin_display_name || assigned.plugin_id);
    select.append(option);
  }
  select.value = assigned && assigned.plugin_id ? assigned.plugin_id : '';
  select.addEventListener('change', () => {
    run(ctx, draw, () => ctx.command('set_room_plugin_assignment', {
      room_id: ctx.state.roomId,
      signal_name: JOIN_SIGNAL,
      plugin_id: select.value || null,
    }));
  });
  const clear = document.createElement('button');
  clear.type = 'button';
  clear.className = 'quiet';
  clear.textContent = 'Clear';
  clear.setAttribute('aria-label', 'Clear the admission plugin');
  clear.disabled = Boolean(ctx.state.moderationBusy) || !assigned;
  clear.addEventListener('click', () => {
    run(ctx, draw, () => ctx.command('set_room_plugin_assignment', {
      room_id: ctx.state.roomId,
      signal_name: JOIN_SIGNAL,
      plugin_id: null,
    }));
  });
  row.append(select, clear, infoMark('Turn on a plugin that listens for room.on_join_request.'));
  section.append(row);
  host.append(section);
}

function accessRows(host, ctx, draw, actionKey, title) {
  const group = governingGroup(ctx);
  const groupId = group && String(group.group_id || '').trim();
  if (!groupId) return;
  const policies = policiesOf(ctx);
  const busy = Boolean(ctx.state.moderationBusy);
  const section = document.createElement('section');
  section.className = 'group';
  const heading = document.createElement('h3');
  heading.textContent = title;
  heading.append(infoMark('A role or the group with no row stays inherited.'));
  section.append(heading);
  const targets = [{
    kind: 'group',
    ref: groupId,
    name: String(group.display_name || group.group_key || 'This group'),
  }];
  for (const role of governingRoles(ctx)) {
    const roleId = String(role.role_id || '').trim();
    if (!roleId) continue;
    const roleTitle = String(role.title || '').trim();
    const name = String(role.display_name || role.role_key || roleId);
    targets.push({ kind: 'role', ref: roleId, name: roleTitle ? `${name} \u00b7 ${roleTitle}` : name });
  }
  const list = document.createElement('div');
  list.className = 'permission-list';
  for (const target of targets) {
    const current = policyMode(policies, actionKey, target.kind, target.ref);
    const row = document.createElement('div');
    row.className = 'permission';
    const label = document.createElement('span');
    label.textContent = `${target.name} \u00b7 ${current}`;
    row.append(label);
    for (const [text, mode] of [['Inherit', 'inherit'], ['Allow', 'allow'], ['Deny', 'deny']]) {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'quiet';
      button.textContent = text;
      button.setAttribute('aria-label', `${text} ${actionKey} for ${target.name}`);
      button.disabled = busy || current === mode;
      button.addEventListener('click', () => {
        run(ctx, draw, () => ctx.command('set_room_policy_rule', {
          room_id: ctx.state.roomId,
          action_key: actionKey,
          target_kind: target.kind,
          target_ref: target.ref,
          access_mode: mode,
          reason: '',
        }));
      });
      row.append(button);
    }
    list.append(row);
  }
  section.append(list);
  host.append(section);
}

export function mount(host, ctx) {
  let queue, scope;
  const draw = () => {
    const { roomId, session } = ctx.state;
    const key = JSON.stringify([roomId, session?.identity_id, session?.participant_id, ctx.moderation?.().kick]);
    if (key !== scope) {
      queue?.destroy();
      queue = null;
      scope = key;
    }
    host.replaceChildren();
    const error = document.createElement('p');
    error.className = 'panel-error';
    error.textContent = ctx.state.moderationError || '';
    error.hidden = !ctx.state.moderationError;
    host.append(error);

    if (!ctx.state.roomId) {
      const empty = document.createElement('p');
      empty.className = 'empty';
      empty.textContent = 'Choose a room.';
      empty.append(infoMark('Join a room to mute, kick, or ban, and to set who may enter or speak. Joining a room is the step that puts you in it. It does not join a room.'));
      host.append(empty);
      return;
    }

    const governed = Boolean(governingGroup(ctx));
    if (!governed) {
      const wait = document.createElement('p');
      wait.className = 'card-note';
      wait.append(infoMark('Choose a governing group before mute, kick, ban, and who may enter or speak.'));
      host.append(wait);
    }

    if (!queue) {
      const path = '/rooms/' + encodeURIComponent(roomId) + '/join_requests';
      async function request(url, options) {
        const response = await fetch(url, { cache: 'no-store', ...options });
        const data = await response.json();
        if (!response.ok || !data.ok) throw Error(data.detail?.code || data.detail || response.statusText);
        return data;
      }
      queue = joinRequests({
        load: async () => (await request(path)).items.filter(item => item.room_id === roomId),
        decide: (id, action) => request(path + '/' + encodeURIComponent(id) + '/' + action, {
          method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}',
        }),
        canDeny: () => ctx.moderation?.().kick === true,
        showProfile: ctx.showProfile,
        changed: () => ctx.refreshPlace().catch(() => {}),
      });
    }
    host.append(queue.section);
    personCards(host, ctx, draw, governed);
    if (!governed) return;
    admission(host, ctx, draw);
    accessRows(host, ctx, draw, 'join', 'Who may enter');
    accessRows(host, ctx, draw, 'speak', 'Who may speak');
  };
  draw();
  return { refresh: draw, destroy() { queue?.destroy(); } };
}
