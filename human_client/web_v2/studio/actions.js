import { catalog } from './catalog.js';
import { title as labelFor, field, readFields } from './fields.js';
import { logoutAccount } from '../api.js';

export const id = 'actions';
export const description = 'Find resident actions across all apps.';
export const title = 'Resident actions';
const aliases = { list_rooms: 'rooms_overview', room_messages: 'room_messages_card', logout: 'disconnect' };
const notes = {
  move: 'Enter a change in meters (Dx, Dy, Dz) or a target point. Use one set only.',
  set_status: 'Leave blank to clear your status.',
  grant: 'For create permission, leave the artifact ID blank.',
  place: 'Placement moves this item out of your inventory.',
  take: 'This moves the artifact from the parcel into inventory.',
  delete: 'Permanently removes this artifact from the parcel.',
  send_direct_message:
    'Private messages require a messaging plugin. The core service may refuse this request.',
  direct_messages_card: 'Private messages require a messaging plugin.',
  register_local_identity: 'Sign out to open the wallet gate, then choose Create account.',
  resident_register:
    'Registers the configured profile. For a new human identity, use Create account at sign-in.',
  stream: 'Start at now for the first read. Continue with the returned cursor.',
  install_plugin_package: 'Use a path on the client host. Installation requires a local grant.',
  set_active_badge: 'Leave both fields blank to clear your badge.',
  set_display_group: 'Leave blank to clear your group.',
};
const risky =
  /^(delete|remove_|revoke|uninstall|emergency_|kick_|ban_|return_|take$|place$|clear_|withdraw_|disconnect|logout|register_|resident_register|install_|unassign_)/;

function element(tag, text) {
  const el = document.createElement(tag);
  if (text !== undefined) el.textContent = text;
  return el;
}

function resultView(value, depth = 0) {
  if (value == null || typeof value !== 'object') return element('span', value == null ? '—' : String(value));
  const entries = Object.entries(value);
  if (!entries.length) return element('span', Array.isArray(value) ? 'No entries' : 'Done');
  const box = element('div');
  box.className = 'record';
  for (const [name, item] of entries) {
    const label = Array.isArray(value) ? 'Item ' + (+name + 1) : labelFor(name);
    if (item && typeof item === 'object') {
      const details = element('details');
      details.append(element('summary', label + (Array.isArray(item) ? ' · ' + item.length : '')));
      details.ontoggle = () => {
        if (details.open && details.childElementCount === 1) details.append(resultView(item, depth + 1));
      };
      details.open = depth < 2 && entries.length <= 8;
      box.append(details);
    } else {
      const row = element('div');
      row.append(element('small', label), resultView(item));
      box.append(row);
    }
  }
  return box;
}

async function run(ctx, name, data) {
  if (name === 'teleport') return ctx.teleportToNode(data);
  const creating = name === 'register_local_identity';
  if (creating) name = 'logout';
  const result = await ctx.command(aliases[name] || name, data);
  if (name === 'logout') await logoutAccount();
  if (creating) history.replaceState(null, '', '#create-account');
  if (['connect', 'disconnect', 'logout'].includes(name)) location.reload();
  if (['join_room', 'go_home', 'traverse', 'follow_place', 'accept_request'].includes(name)) {
    const status = await ctx.command('status').catch(() => null);
    if (status?.current_room_id) {
      ctx.state.roomId = status.current_room_id;
      ctx.state.session = status.session || ctx.state.session;
      ctx.state.floor = null;
      ctx.paintWho();
      ctx.paintRoom();
      await Promise.allSettled([ctx.refreshParcels(), ctx.refreshPlace()]);
    }
  }
  if (/^(create_room|delete_room|edit_parcel)$/.test(name)) ctx.refreshParcels().catch(() => {});
  if (name.includes('plugin')) ctx.refreshPlugins().catch(() => {});
  return result;
}

export function registerWindows(register) {
  for (const group of Object.values(catalog)) {
    for (const [name, fields] of Object.entries(group)) {
      register({
        id: 'action-' + name,
        title: labelFor(name),
        category: 'action',
        mount(host, ctx) {
          const container = element('div');
          container.className = 'finder';
          const detail = element('section');
          container.append(detail);
          host.append(container);
          show(detail, ctx, name, fields);
        },
      });
    }
  }
}

export function mount(host, ctx) {
  host.innerHTML = `<div class="finder">
    <input id="find-action" type="search" aria-label="Find an action" placeholder="Find an action…">
    <select aria-label="Action category"></select>
    <div class="matches"></div><section></section></div>`;
  const search = host.querySelector('input');
  const category = host.querySelector('select');
  const matches = host.querySelector('.matches');
  const detail = host.querySelector('section');
  category.add(new Option('All categories', ''));
  for (const group of Object.keys(catalog)) category.add(new Option(group, group));
  function list() {
    detail.replaceChildren();
    matches.hidden = false;
    matches.replaceChildren();
    const query = search.value.trim().toLowerCase().replaceAll('_', ' ');
    for (const [group, actions] of Object.entries(catalog)) {
      if (category.value && group !== category.value) continue;
      const names = Object.keys(actions).filter((n) => labelFor(n).toLowerCase().includes(query));
      if (!names.length) continue;
      matches.append(element('h3', group));
      for (const name of names) {
        const button = element('button', labelFor(name));
        button.onclick = () => {
          matches.hidden = true;
          show(detail, ctx, name, actions[name], list);
        };
        matches.append(button);
      }
    }
    if (!matches.childElementCount)
      matches.append(element('p', 'No matches. Try another action or category.'));
  }
  search.oninput = category.onchange = list;
  search.onkeydown = (event) => {
    if (event.key === 'Enter' && !matches.hidden) matches.querySelector('button')?.click();
  };
  list();
}

function show(detail, ctx, name, fields, list) {
  detail.replaceChildren();
  if (list) {
    const back = element('button', '‹  Results');
    back.onclick = list;
    const pin = element('button', 'Open in window ↗');
    pin.onclick = () => ctx.openPanel('action-' + name);
    detail.append(back, pin, element('h2', labelFor(name)));
  }
  if (ctx.supportsAction && !ctx.supportsAction(name)) {
    detail.append(element('p', 'This action needs a connected node or a standalone client. You are signed in to the testnet registry only.'));
    return;
  }
  const form = element('form');
  const status = element('p');
  status.setAttribute('role', 'status');
  const output = element('div');
  for (const key of fields.split(' ').filter(Boolean)) form.append(field(name, key, ctx.state));
  const submit = element(
    'button',
    name === 'register_local_identity' ? 'Sign out to create account' : labelFor(name),
  );
  submit.className = 'btn primary wide';
  form.append(submit);
  if (notes[name]) detail.append(element('p', notes[name]));
  if (
    [
      'start_plugin_resident',
      'stop_plugin_resident',
      'plugin_resident_status',
      'recover_plugin',
      'uninstall_plugin',
    ].includes(name)
  ) {
    detail.append(element('p', 'This operation requires an explicit local grant.'));
  }
  detail.append(form, status, output);
  form.onsubmit = async (event) => {
    event.preventDefault();
    try {
      const data = readFields(form);
      if (
        (risky.test(name) || data.action === 'delete') &&
        !confirm(
          submit.textContent +
            ' ' +
            (data.artifact_id ||
              data.object_id ||
              data.group_id ||
              data.plugin_id ||
              data.target_identity_id ||
              data.room_id ||
              '') +
            '?',
        )
      )
        return;
      submit.disabled = true;
      status.textContent = 'Working…';
      status.className = '';
      output.replaceChildren();
      const result = await run(ctx, name, data);
      status.textContent = 'Complete';
      output.append(resultView(result));
      if (name === 'stream' && result.next_cursor) {
        form.elements.cursor.value = JSON.stringify(result.next_cursor);
        form.elements.start_at_now.value = 'false';
        submit.textContent = 'Read next updates';
      }
    } catch (err) {
      status.className = 'panel-error';
      status.textContent = [err.detail?.code, err.message].filter(Boolean).join(' · ');
    } finally {
      submit.disabled = false;
      if (form.elements.passphrase) form.elements.passphrase.value = '';
    }
  };
}
