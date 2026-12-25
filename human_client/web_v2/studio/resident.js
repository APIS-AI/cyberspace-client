// Standalone Studio uses the local account cookie and resident command API.
import * as wm from '../wm.js';
import { getAccountSession, logoutAccount } from '../api.js';
import { showsRegisteredName } from '/desk/modules/names.js';

function el(tag, text = '', className = '') {
  const node = document.createElement(tag);
  node.textContent = text;
  node.className = className;
  return node;
}

function button(label, action) {
  const node = el('button', label, 'btn ghost small');
  node.type = 'button';
  node.onclick = action;
  return node;
}

function panel(id, title, description, build) {
  wm.register({ id, title, description, dock: false, mount(host, ctx) {
    const notice = el('p');
    notice.setAttribute('role', 'status');
    const body = el('div', '', 'resident-list');
    host.replaceChildren(notice, body);
    let busy = false;
    async function run(action) {
      if (busy) return;
      busy = true;
      body.inert = true;
      notice.textContent = 'Working…';
      try {
        await action();
        notice.textContent = '';
      } catch (error) {
        notice.textContent = error.message || String(error);
      } finally {
        busy = false;
        body.inert = false;
      }
    }
    return build(body, ctx, run);
  }});
}

function directory(body, ctx, run) {
  body.classList.add('resident-directory');
  const summary = el('span', 'Checking registry…', 'resident-directory-summary');
  summary.setAttribute('role', 'status');
  const header = el('header');
  header.append(el('strong', 'Node directory'), summary);
  const query = el('input');
  query.type = 'search';
  query.placeholder = 'Find a node';
  query.setAttribute('aria-label', query.placeholder);
  const form = el('form');
  const results = el('div', '', 'resident-list');
  const size = 10;
  let nodes = [];
  let generation = 0;
  let refreshing = false;
  function availability(node) {
    return node.presence ? Boolean(node.presence.online && node.presence.presence_status === 'online') : node.online;
  }
  let term = '';
  const online = button('Online only', () => {
    online.setAttribute('aria-pressed', String(online.getAttribute('aria-pressed') !== 'true'));
    paint();
  });
  online.setAttribute('aria-pressed', 'false');
  let page = 0;
  async function load(offset) {
    const request = ++generation;
    try {
      const result = await ctx.command('search_registry_directory', {
        query: term, limit: size, offset,
      });
      if (request !== generation) return;
      nodes = result.nodes || [];
      page = offset;
      summary.textContent = nodes.length + ' listed · ' + nodes.filter(availability).length + ' online on this page';
      paint();
    } catch {
      if (request !== generation) return;
      nodes = [];
      summary.textContent = 'Registry unavailable. Try refreshing.';
      results.replaceChildren();
    }
  }
  function paint() {
    results.replaceChildren();
    // Preview edits on this page. Submitted queries use the registry's matching rules.
    const preview = query.value.trim() === term ? '' : query.value.trim().toLowerCase();
    for (const node of nodes) {
      const name = node.display_name || node.name || node.node_id;
      const description = node.profile?.description || node.description || '';
      if (preview && ![name, description, node.node_id].join(' ').toLowerCase().includes(preview)) continue;
      const live = availability(node);
      if (online.getAttribute('aria-pressed') === 'true' && live !== true) continue;
      const mode = (node.public_access_mode || 'unknown').toLowerCase();
      const here = node.node_id === ctx.state.session?.seen_node_id;
      const row = el('section');
      const travel = button(here ? 'Here' : 'Travel', () => run(async () => {
        ++generation;
        if (await ctx.teleportToNode({ node_id: node.node_id })) {
          ctx.openPanel('chat');
          nodes = [];
          summary.textContent = 'Arrived. Search again to refresh destinations.';
          results.replaceChildren();
        }
      }));
      travel.disabled = live === false || node.can_teleport === false || here || !node.node_id || node.directory_validation?.eligible === false ||
        ['private', 'invite_only', 'closed', 'disabled', 'none'].includes(mode);
      row.classList.toggle('is-online', live === true);
      travel.title = here ? 'Current node' : travel.disabled ? 'Travel unavailable' : 'Travel to ' + (node.display_name || node.node_id);
      const build = node.presence?.metadata?.implementation || node.implementation;
      const valid = ['official', 'custom'].includes(build?.kind) &&
        typeof build.name === 'string' && build.name.trim() && [...build.name].length <= 64 &&
        typeof build.version === 'string' && /^[A-Za-z0-9][A-Za-z0-9.+_-]{0,31}$/.test(build.version) &&
        !/[\p{Cc}\p{Cf}\p{Zl}\p{Zp}]/u.test(build.name);
      const software = valid
        ? 'Self-reported · ' + (build.kind === 'official' ? 'Official' : 'Custom') + ' · ' + build.name + ' ' + build.version
        : 'Software not reported';
      row.append(el('strong', name), el('p', description), el('small', software),
        el('small', [live == null ? 'Status unknown' : live ? 'Online' : 'Offline', mode, node.directory_validation?.freshness, node.node_id].filter(Boolean).join(' · ')), travel);
      results.append(row);
    }
    if (!results.childElementCount) results.append(el('p', 'No matching nodes on this page.'));
    if (page) results.append(button('Previous', () => run(() => load(page - size))));
    if (nodes.length === size) results.append(button('Next', () => run(() => load(page + size))));
  }
  query.addEventListener('input', paint);
  query.title = 'Filter this page as you type. Submit to search the registry.';
  const submit = button('Find nodes');
  submit.type = 'submit';
  form.append(query, submit, online, button('Refresh', () => run(() => load(page))));
  form.onsubmit = event => {
    event.preventDefault();
    term = query.value.trim();
    run(() => load(0));
  };
  body.append(header, form, results);
  run(() => load(0));
  async function refresh() {
    if (document.hidden || !body.getClientRects().length || body.inert || refreshing ||
        results.contains(document.activeElement)) return;
    refreshing = true;
    try {
      await load(page);
    } finally {
      refreshing = false;
    }
  }
  const timer = setInterval(refresh, 60000);
  return { destroy() {
    ++generation;
    clearInterval(timer);
  }};
}

function account(body, ctx, run) {
  const identity = el('div');
  const wallets = el('section');
  body.append(identity, wallets,
    button('Refresh account', load),
    button('My profile', () => ctx.openPanel('you')),
    button('Logos & surnames', () => ctx.openPanel('names')),
    button('Sign out', () => run(async () => {
      await ctx.command('disconnect');
      await logoutAccount();
      location.reload();
    })));
  let visible = false;
  let generation = 0;
  async function load() {
    const request = ++generation;
    wallets.replaceChildren();
    identity.replaceChildren();
    const session = ctx.state.session;
    if (!visible || !session || document.hidden) return;
    const registered = session.canonical_name_display || session.canonical_name_display_cached || session.display_name;
    const displayed = session.authoritative_display_name || session.public_display_name ||
      session.authoritative_display_name_cached || session.public_display_name_cached || registered;
    identity.replaceChildren(el('strong', displayed), el('small', 'Resident ID'), el('code', session.identity_id));
    if (showsRegisteredName(displayed, registered)) identity.append(el('p', 'Sign in as ' + registered));
    let account;
    try {
      account = await getAccountSession({ strict: true });
    } catch (error) {
      if (request === generation) wallets.textContent = error.message;
      return;
    }
    if (request !== generation || ctx.state.session !== session) return;
    if (!account?.logged_in) {
      wallets.textContent = 'No active browser login.';
      return;
    }
    if (!registered || account.canonical_name !== registered) {
      wallets.textContent = 'The local login differs from the connected identity.';
      return;
    }
    for (const role of ['identity', 'pay', 'public']) {
      const address = account?.wallets?.[role];
      if (address) wallets.append(el('small', role + ' wallet address'), el('code', address));
    }
    if (!wallets.childElementCount) wallets.textContent = 'No wallet addresses available for this local login.';
  }
  document.addEventListener('visibilitychange', load);
  return {
    onVisibility(shown) {
      visible = shown;
      load();
    },
    refresh: load,
    destroy() {
      ++generation;
      document.removeEventListener('visibilitychange', load);
    },
  };
}

function names(body, ctx, run) {
  const list = el('div', '', 'resident-list');
  body.append(button('Refresh', () => run(load)), button('Change appearance', () => ctx.openPanel('you')), list);
  async function load() {
    const { logos = [], last_names = [], groups = [] } = await ctx.command('name_control', { operation: 'list' });
    list.replaceChildren();
    if (!logos.length && !last_names.length) list.append(el('p', 'You control no logos or surnames.'));
    for (const asset of [...logos, ...last_names]) {
      const key = asset.badge_id ? { badge_id: asset.badge_id } : { name_id: asset.name_id };
      const label = asset.last_name || [asset.glyph, asset.display_name].filter(Boolean).join(' ');
      const card = el('section');
      card.append(el('strong', label), el('small', [asset.group_name, asset.status].filter(Boolean).join(' · ')));
      const used = asset.active_slots ?? asset.members?.filter(member => Number(member.granted)).length;
      if (asset.max_bearers != null && used != null) {
        card.append(el('small', used + ' of ' + asset.max_bearers + ' slots used'));
      }
      list.append(card);
      function change(operation, target, detail) {
        if (!confirm(operation + ' ' + label + ' · ' + detail + '?')) return;
        run(async () => {
          await ctx.command('name_control', { operation, ...key, ...target });
          list.replaceChildren();
          await load();
        });
      }
      if (!asset.group_id) {
        const select = el('select');
        select.setAttribute('aria-label', 'Group for ' + label);
        for (const group of groups) select.add(new Option(group.display_name || group.group_id, group.group_id));
        if (groups.length) card.append(select, button('Attach', () =>
          change('attach', { group_id: select.value }, select.selectedOptions[0].text)));
        else card.append(el('small', 'No eligible groups.'));
        continue;
      }
      const members = el('div');
      card.append(button('Manage members', () => run(async () => {
        let rows = asset.members;
        if (!Array.isArray(rows)) {
          const overview = await ctx.command('groups_overview');
          rows = (overview.registry_group_members_by_group_id?.[asset.group_id] || [])
            .filter(member => member.membership_state === 'active');
        }
        members.replaceChildren();
        if (!rows.length) members.append(el('p', 'No eligible members.'));
        for (const member of rows) {
          const target = { member_id: member.identity_id };
          const name = member.name || member.display_name || member.identity_id;
          const row = el('div', name);
          const detail = name + ' (' + member.identity_id + ')';
          if (!Number(member.granted)) {
            const grant = button('Grant', () => change('grant', target, detail));
            grant.disabled = Boolean(asset.status && asset.status !== 'active') ||
              (asset.max_bearers != null && used >= asset.max_bearers);
            row.append(grant);
          }
          if (member.granted == null || Number(member.granted)) {
            row.append(button('Revoke', () => change('revoke', target, detail)));
          }
          members.append(row);
        }
      })), members);
    }
  }
  run(load);
}

export function registerResidentPanels() {
  document.getElementById('desk').setAttribute('data-local-studio', '');
  panel('directory', 'Registered nodes', 'Search the registry and travel to a node.', directory);
  panel('account', 'My identity', 'View wallet addresses and sign out.', account);
  panel('names', 'Logos & surnames', 'Manage group assignments and grants.', names);
  const launcher = document.getElementById('btn-launcher');
  for (const [id, label] of [['directory', 'Nodes'], ['search', 'Search'], ['people', 'People'],
    ['moderation', 'Moderation'], ['account', 'Account']]) {
    launcher.before(button(label, () => wm.openPanel(id)));
  }
}
