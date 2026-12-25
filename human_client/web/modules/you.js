import { infoMark } from '/desk/modules/info.js';

export const id = 'you';
export const title = 'You';

const LOCAL_BADGES = [
  {
    badge_key: 'local_node_owner',
    display_name: 'Node Owner',
    glyph: '\u{1F3E0}',
    owns: 'node',
  },
  {
    badge_key: 'local_governing_group_member',
    display_name: 'Governing Group Member',
    glyph: '\u{1F6E1}\uFE0F',
    owns: 'governing',
  },
];

let view = null;
let nodeDraft = null;
let badgeDraft = null;
let groupDraft = null;
let lastNameDraft = null;
let epoch = 0;
let ticket = 0;

export function reset() {
  epoch += 1;
  ticket += 1;
  view = null;
  nodeDraft = null;
  badgeDraft = null;
  groupDraft = null;
  lastNameDraft = null;
}

function text(value) {
  return String(value || '').trim();
}

function wholeNumber(value) {
  const raw = String(value ?? '').trim();
  if (!raw) return null;
  if (!/^\d+$/.test(raw)) return Number.NaN;
  const number = Number(raw);
  return number >= 1 ? number : Number.NaN;
}

function badgeRecord(grant) {
  if (!grant || typeof grant !== 'object') return null;
  if (grant.badge && typeof grant.badge === 'object') return grant.badge;
  return grant;
}

function badgeLabel(grant) {
  const record = badgeRecord(grant);
  if (!record) return '';
  return [text(record.glyph), text(record.display_name || record.badge_key)].filter(Boolean).join(' ');
}

function badgeId(grant) {
  const record = badgeRecord(grant);
  return text((grant && grant.badge_id) || (record && record.badge_id));
}

import { portraitButton, portraitUrl } from '/desk/modules/names.js';

function whoName(session, identity) {
  return text(
    (identity && (identity.authoritative_display_name || identity.public_display_name || identity.canonical_name_display))
    || (session && (session.authoritative_display_name || session.public_display_name || session.authoritative_display_name_cached || session.display_name)),
  ) || 'You';
}

function localBadges(ctx, identityId) {
  if (!identityId) return [];
  const next = [];
  const node = ctx.state.nodeRecord;
  if (node && text(node.owner_identity_id) === identityId) next.push(LOCAL_BADGES[0]);
  const governance = ctx.state.governance;
  const group = governance && governance.governing_group;
  if (group) {
    const scope = text(governance.governing_group_scope || group.group_scope || 'local').toLowerCase();
    const members = scope === 'network'
      ? (ctx.state.registryGroupMembers || {})[group.group_id]
      : (ctx.state.groupMembers || {})[group.group_id];
    const owner = text(group.owner_identity_id) === identityId;
    const active = Array.isArray(members) && members.some((member) => {
      return text(member.identity_id) === identityId
        && text(member.membership_state).toLowerCase() === 'active';
    });
    if (owner || active) next.push(LOCAL_BADGES[1]);
  }
  return next;
}

function surnameGroups(overview, identity) {
  const items = Array.isArray(overview && overview.registry_groups) ? overview.registry_groups : [];
  const next = [];
  const seen = new Set();
  for (const group of items) {
    const id = text(group.group_id);
    const overlay = text(group.surname_overlay);
    if (!id || !overlay || text(group.membership_state).toLowerCase() !== 'active' || seen.has(id)) continue;
    seen.add(id);
    next.push(group);
  }
  const current = identity && identity.active_network_group;
  const currentId = text((identity && identity.active_network_group_id) || (current && current.group_id));
  if (currentId && !seen.has(currentId)) {
    const overlay = text((current && current.surname_overlay) || (identity && identity.surname_overlay));
    if (overlay) {
      next.push({
        group_id: currentId,
        display_name: text(current && current.display_name) || overlay,
        surname_overlay: overlay,
      });
    }
  }
  return next;
}

function paint(ctx) {
  if (typeof ctx.repaintYou === 'function') ctx.repaintYou();
}

function rememberSession(ctx, status) {
  const prior = ctx.state.session || {};
  const incoming = status && status.session ? status.session : null;
  if (!incoming) return prior;
  ctx.state.session = {
    ...prior,
    ...incoming,
    authoritative_display_name: prior.authoritative_display_name || '',
    public_display_name: prior.public_display_name || '',
    badges: prior.badges,
    active_badge: prior.active_badge,
    active_network_group_id: prior.active_network_group_id,
    active_network_group: prior.active_network_group,
    surname_overlay: prior.surname_overlay,
    profile: prior.profile,
  };
  return ctx.state.session;
}

function rememberIdentity(ctx, identity) {
  if (!identity || !identity.identity_id) return;
  const session = ctx.state.session || {};
  const hadFlags = Array.isArray(session.authority_flags);
  ctx.state.session = {
    ...session,
    canonical_name_display: text(identity.canonical_name_display)
      || text(session.canonical_name_display)
      || text(session.canonical_name_display_cached),
    authoritative_display_name: text(identity.authoritative_display_name),
    public_display_name: text(identity.public_display_name),
    badges: Array.isArray(identity.badges) ? identity.badges : [],
    active_badge: identity.active_badge || null,
    active_network_group_id: text(identity.active_network_group_id),
    active_network_group: identity.active_network_group || null,
    surname_overlay: text(identity.surname_overlay),
    default_last_name: text(identity.default_last_name),
    available_last_names: Array.isArray(identity.available_last_names) ? identity.available_last_names : [],
    profile: identity.profile || {},
    authority_flags: Array.isArray(identity.authority_flags) ? identity.authority_flags.slice() : [],
  };
  if (view) view.identity = { ...(view.identity || {}), ...identity };
  if (typeof ctx.paintWho === 'function') ctx.paintWho();
  if (!hadFlags && typeof ctx.repaintSearch === 'function') ctx.repaintSearch();
}

export async function registryNode(plugins, command) {
  const record = plugins && plugins.node_registry_record && typeof plugins.node_registry_record === 'object'
    ? plugins.node_registry_record
    : null;
  if (record && text(record.node_id) && text(record.owner_identity_id)) return record;
  const nodeId = text(
    (plugins && plugins.node_governance && plugins.node_governance.node_id)
    || (record && record.node_id),
  );
  if (!nodeId || typeof command !== 'function') return record;
  try {
    const found = await command('search_registry_directory', {
      query: nodeId,
      limit: 5,
      offset: 0,
    });
    const nodes = Array.isArray(found && found.nodes) ? found.nodes : [];
    const match = nodes.find((item) => text(item && item.node_id) === nodeId);
    if (match) return match;
  } catch {
    /* the overview record stays */
  }
  return record;
}

export async function load(ctx) {
  if (!ctx) return;
  const mine = ++ticket;
  const generation = epoch;
  let failed = '';
  let next = null;
  try {
    const status = await ctx.command('status');
    const session = rememberSession(ctx, status);
    const identityId = text(session.identity_id);
    const name = text(session.display_name || session.canonical_name_display_cached);
    const [groups, plugins, direct, loginHome] = await Promise.all([
      ctx.command('groups_overview', { catalog: 'surnames' }),
      ctx.command('plugins_overview'),
      identityId
        ? ctx.command('registry_identity', { identity_id: identityId }).catch(() => null)
        : Promise.resolve(null),
      ctx.command('get_login_home').catch(() => null),
    ]);
    if (mine !== ticket || generation !== epoch) return;
    let identity = direct && direct.item && text(direct.item.identity_id) === identityId ? direct.item : null;
    if (!identity && identityId) {
      const queries = [name, text(session.canonical_name_display_cached), identityId].filter(Boolean);
      const seen = new Set();
      for (const query of queries) {
        if (seen.has(query)) continue;
        seen.add(query);
        try {
          const searched = await ctx.command('search_registry_identities', {
            query,
            limit: 8,
            offset: 0,
          });
          const items = Array.isArray(searched && searched.items) ? searched.items : [];
          identity = items.find((item) => text(item && item.identity_id) === identityId) || null;
          if (identity) break;
        } catch {
          /* the next query still runs */
        }
      }
    }
    const node = await registryNode(plugins, ctx.command);
    if (mine !== ticket || generation !== epoch) return;
    ctx.state.nodeRecord = node;
    if (plugins && plugins.node_governance) ctx.state.governance = plugins.node_governance;
    const governing = plugins && plugins.node_governance && plugins.node_governance.governing_group;
    if (governing && text(governing.group_id)) {
      const network = text(
        plugins.node_governance.governing_group_scope || governing.group_scope || 'local',
      ).toLowerCase() === 'network';
      try {
        const detail = await ctx.command('search_groups', {
          group_id: text(governing.group_id),
          catalog: network ? 'network' : 'local',
          limit: 1,
          offset: 0,
        });
        if (detail) {
          ctx.state.groupMembers = {
            ...(ctx.state.groupMembers || {}),
            ...(detail.group_members_by_group_id || {}),
          };
          ctx.state.registryGroupMembers = {
            ...(ctx.state.registryGroupMembers || {}),
            ...(detail.network_members_by_group_id || {}),
          };
        }
      } catch {
        /* the badge still shows for the owner */
      }
    }
    let holdings = null;
    try {
      holdings = await ctx.command('name_holdings');
    } catch {
      holdings = null;
    }
    if (mine !== ticket || generation !== epoch) return;
    if (identity) rememberIdentity(ctx, identity);
    const permanentLast = text(holdings && holdings.default_last_name);
    if (permanentLast || (status && status.registry_endpoint)) {
      const session = ctx.state.session || {};
      ctx.state.session = {
        ...session,
        default_last_name: permanentLast || text(session.default_last_name),
        available_last_names: Array.isArray(holdings && holdings.available_last_names)
          && holdings.available_last_names.length
          ? holdings.available_last_names
          : (session.available_last_names || []),
      };
      if (status && status.registry_endpoint) ctx.state.registryEndpoint = text(status.registry_endpoint);
    }
    next = {
      identity,
      endpoint: text(status && status.registry_endpoint),
      node,
      groups: surnameGroups(groups, identity),
      loginHome: loginHome && loginHome.login_home ? loginHome.login_home : null,
      holdings,
    };
  } catch (err) {
    failed = err && err.message ? err.message : String(err);
  }
  if (mine !== ticket || generation !== epoch) return;
  if (failed) {
    if (!ctx.state.youError) ctx.state.youError = failed;
  } else {
    view = next;
    ctx.state.youError = '';
  }
  try {
    const policy = await ctx.command('chat_policy', {});
    if (mine === ticket && generation === epoch && policy && policy.node) {
      ctx.state.chatPolicy = policy;
    }
  } catch {
    /* an older node has no chat policy route */
  }
  if (mine !== ticket || generation !== epoch) return;
  if (typeof ctx.paintWho === 'function') ctx.paintWho();
  paint(ctx);
}

function run(ctx, draw, work) {
  if (ctx.state.youBusy) return;
  ctx.state.youBusy = true;
  ctx.state.youError = '';
  draw();
  work().catch((err) => {
    ctx.state.youError = err.message || String(err);
  }).finally(() => {
    ctx.state.youBusy = false;
    paint(ctx);
  });
}

async function upload(path, file) {
  const body = new FormData();
  body.append('file', file);
  const response = await fetch(path, {
    method: 'POST',
    credentials: 'same-origin',
    headers: { Accept: 'application/json' },
    body,
  });
  let data = {};
  try {
    data = await response.json();
  } catch {
    data = {};
  }
  if (!response.ok) {
    const detail = data.detail;
    const message = detail && typeof detail === 'object' ? detail.hint || detail.code : detail;
    throw new Error(message || response.statusText || 'Upload failed');
  }
  return data;
}

export function mount(host, ctx) {
  const draw = () => {
    host.replaceChildren();
    const error = document.createElement('p');
    error.className = 'panel-error';
    error.textContent = ctx.state.youError || '';
    error.hidden = !ctx.state.youError;
    host.append(error);

    const session = ctx.state.session || {};
    const identityId = text(session.identity_id);
    if (!view) {
      const waiting = document.createElement('p');
      waiting.className = 'empty';
      waiting.textContent = ctx.state.youError ? 'You could not be loaded.' : 'You are still loading.';
      host.append(waiting);
      return;
    }

    const identity = view.identity;
    const busy = Boolean(ctx.state.youBusy);
    const name = whoName(session, identity);
    const kind = text((identity && identity.identity_kind) || session.identity_kind) || 'identity';
    const heading = document.createElement('p');
    heading.className = 'card-note';
    heading.textContent = identityId ? `${name} \u00b7 ${kind}` : name;
    heading.append(infoMark('Shows the signed-in person, the displayed badge, an additive surname, and a portrait.'));
    host.append(heading);
    if (identityId) {
      const idLine = document.createElement('p');
      idLine.className = 'member';
      idLine.textContent = identityId;
      host.append(idLine);
    }

    const portrait = portraitUrl(view.endpoint, (identity && identity.profile) || session.profile);
    if (portrait) {
      const image = document.createElement('img');
      image.className = 'portrait';
      image.src = portrait;
      image.alt = `${name} portrait`;
      image.loading = 'lazy';
      image.referrerPolicy = 'no-referrer';
      host.append(portraitButton(image, name));
    }

    const canonical = [];
    const seenBadges = new Set();
    for (const grant of Array.isArray(identity && identity.badges) ? identity.badges : []) {
      const id = badgeId(grant);
      if (!id || seenBadges.has(id)) continue;
      seenBadges.add(id);
      canonical.push(grant);
    }
    const local = localBadges(ctx, identityId);
    const localKey = text(session.local_display_badge_key);
    const activeId = text(
      (identity && identity.active_badge_id)
      || badgeId(identity && identity.active_badge),
    );
    if (canonical.length || local.length) {
      const form = document.createElement('form');
      form.className = 'ask';
      const select = document.createElement('select');
      select.setAttribute('aria-label', 'Displayed badge');
      select.disabled = busy;
      const hide = document.createElement('option');
      hide.value = '';
      hide.textContent = 'Hide badge';
      select.append(hide);
      for (const grant of canonical) {
        const option = document.createElement('option');
        option.value = `canonical:${badgeId(grant)}`;
        option.textContent = badgeLabel(grant) || option.value;
        select.append(option);
      }
      for (const grant of local) {
        const option = document.createElement('option');
        option.value = `local:${grant.badge_key}`;
        option.textContent = `${badgeLabel(grant)} (local)`;
        select.append(option);
      }
      const selected = badgeDraft !== null
        ? badgeDraft
        : (localKey ? `local:${localKey}` : (activeId && !localKey ? `canonical:${activeId}` : ''));
      select.value = [...select.options].some((option) => option.value === selected) ? selected : '';
      select.addEventListener('change', () => {
        badgeDraft = select.value;
      });
      const button = document.createElement('button');
      button.type = 'submit';
      button.className = 'solid';
      button.textContent = 'Set badge';
      button.disabled = busy;
      form.addEventListener('submit', (event) => {
        event.preventDefault();
        const value = text(select.value);
        run(ctx, draw, async () => {
          if (!value) {
            const cleared = await ctx.command('set_local_badge', { local_badge_key: null });
            rememberSession(ctx, cleared);
            rememberIdentity(ctx, await ctx.command('set_active_badge', { badge_id: null }));
          } else if (value.startsWith('local:')) {
            const saved = await ctx.command('set_local_badge', { local_badge_key: value.slice('local:'.length) });
            rememberSession(ctx, saved);
          } else if (value.startsWith('canonical:')) {
            const cleared = await ctx.command('set_local_badge', { local_badge_key: null });
            rememberSession(ctx, cleared);
            rememberIdentity(ctx, await ctx.command('set_active_badge', { badge_id: value.slice('canonical:'.length) }));
          }
          badgeDraft = null;
          await load(ctx);
        });
      });
      form.append(select, button, infoMark('Shows the signed-in person, the displayed badge, an additive surname, and a portrait.'));
      host.append(form);
    } else {
      const none = document.createElement('p');
      none.className = 'empty';
      none.textContent = 'No badge to display.';
      host.append(none);
    }

    const groups = Array.isArray(view.groups) ? view.groups : [];
    if (groups.length) {
      const current = groupDraft !== null
        ? groupDraft
        : text(identity && identity.active_network_group_id);
      const form = document.createElement('form');
      form.className = 'ask';
      const select = document.createElement('select');
      select.setAttribute('aria-label', 'Additive surname');
      select.disabled = busy;
      const none = document.createElement('option');
      none.value = '';
      none.textContent = 'No additive surname';
      select.append(none);
      for (const group of groups) {
        const option = document.createElement('option');
        option.value = text(group.group_id);
        option.textContent = `${text(group.display_name) || 'Group'} \u00b7 ${text(group.surname_overlay)}`;
        select.append(option);
      }
      select.value = [...select.options].some((option) => option.value === current) ? current : '';
      select.addEventListener('change', () => {
        groupDraft = select.value;
      });
      const button = document.createElement('button');
      button.type = 'submit';
      button.className = 'solid';
      button.textContent = 'Set surname';
      button.disabled = busy;
      form.addEventListener('submit', (event) => {
        event.preventDefault();
        const groupId = text(select.value);
        run(ctx, draw, async () => {
          rememberIdentity(ctx, await ctx.command('set_display_group', {
            active_network_group_id: groupId || null,
          }));
          groupDraft = null;
          await load(ctx);
        });
      });
      form.append(select, button, infoMark('Shows the signed-in person, the displayed badge, an additive surname, and a portrait.'));
      host.append(form);
    }

    const names = Array.isArray(identity && identity.available_last_names)
      ? identity.available_last_names
      : (Array.isArray(session.available_last_names) ? session.available_last_names : []);
    if (names.length) {
      const shown = names.find((item) => item && item.is_displayed);
      const currentName = lastNameDraft !== null
        ? lastNameDraft
        : text(shown && shown.last_name);
      const nameForm = document.createElement('form');
      nameForm.className = 'ask';
      const nameSelect = document.createElement('select');
      nameSelect.setAttribute('aria-label', 'Last name');
      nameSelect.disabled = busy;
      for (const item of names) {
        const option = document.createElement('option');
        const name = text(item && item.last_name);
        const label = text(item && item.label) || 'owned';
        const mark = item && item.is_displayed ? ' \u00b7 displayed' : '';
        option.value = name;
        option.textContent = `${name} \u00b7 ${label}${mark}`;
        nameSelect.append(option);
      }
      nameSelect.value = [...nameSelect.options].some((option) => option.value === currentName) ? currentName : '';
      nameSelect.addEventListener('change', () => {
        lastNameDraft = nameSelect.value;
      });
      const nameButton = document.createElement('button');
      nameButton.type = 'submit';
      nameButton.className = 'solid';
      nameButton.textContent = 'Set last name';
      nameButton.disabled = busy;
      nameForm.addEventListener('submit', (event) => {
        event.preventDefault();
        const chosen = text(nameSelect.value);
        const wearing = text(shown && shown.last_name);
        run(ctx, draw, async () => {
          if (chosen && chosen !== wearing) {
            rememberIdentity(ctx, await ctx.command('switch_last_name', { last_name: chosen }));
          }
          lastNameDraft = null;
          await load(ctx);
        });
      });
      nameForm.append(nameSelect, nameButton, infoMark('Shows the signed-in person, the displayed badge, an additive surname, and a portrait.'));
      host.append(nameForm);
    }

    const holdings = view && view.holdings;
    if (holdings && holdings.configured && holdings.reachable && !holdings.wallet_missing && !holdings.account_missing) {
      const logos = Array.isArray(holdings.logo_icons) ? holdings.logo_icons : [];
      const marks = logos.map((item) => {
        if (typeof item === 'string') return text(item);
        return text(item && item.key);
      }).filter(Boolean);
      if (marks.length) {
        const line = document.createElement('p');
        line.className = 'member';
        line.textContent = `Logo icon \u00b7 ${marks.join(' ')}`;
        host.append(line);
      }
      const drawnName = text(holdings.last_name);
      const worn = text((names.find((item) => item && item.is_displayed) || {}).last_name);
      if (drawnName && drawnName !== worn) {
        const note = document.createElement('p');
        note.className = 'member';
        note.textContent = `Drawn last name \u00b7 ${drawnName}`;
        host.append(note);
      }
    }

    const portraitForm = document.createElement('form');
    portraitForm.className = 'ask';
    const file = document.createElement('input');
    file.type = 'file';
    file.accept = 'image/png,image/jpeg,image/webp';
    file.disabled = busy;
    file.setAttribute('aria-label', 'Portrait');
    const uploadButton = document.createElement('button');
    uploadButton.type = 'submit';
    uploadButton.className = 'quiet';
    uploadButton.textContent = busy ? 'Uploading...' : 'Upload portrait';
    uploadButton.disabled = busy;
    portraitForm.addEventListener('submit', (event) => {
      event.preventDefault();
      const chosen = file.files && file.files[0];
      if (!chosen) {
        ctx.state.youError = 'Choose a portrait first.';
        draw();
        return;
      }
      run(ctx, draw, async () => {
        const result = await upload('/profile/portrait', chosen);
        rememberIdentity(ctx, result.item || result);
        await load(ctx);
      });
    });
    portraitForm.append(file, uploadButton, infoMark('JPEG, PNG or WebP up to 5 MiB. Animated WebP up to 60 frames and 10 seconds. Portraits are cropped to a square from the center.'));
    host.append(portraitForm);

    const node = view.node || ctx.state.nodeRecord;
    if (node && text(node.owner_identity_id) === identityId) {
      const nodeName = text(node.display_name || node.node_id) || 'This node';
      const title = document.createElement('p');
      title.className = 'card-note';
      title.textContent = `This node \u00b7 ${nodeName}`;
      title.append(infoMark('The node owner can rename this node, give it a portrait, and set the longest chat message and how often someone may speak.'));
      host.append(title);
      const nodePortrait = portraitUrl(view.endpoint, node.profile);
      if (nodePortrait) {
        const image = document.createElement('img');
        image.className = 'portrait';
        image.src = nodePortrait;
        image.alt = `${nodeName} portrait`;
        image.loading = 'lazy';
        image.referrerPolicy = 'no-referrer';
        host.append(image);
      }
      const rename = document.createElement('form');
      rename.className = 'ask';
      const input = document.createElement('input');
      input.type = 'text';
      input.maxLength = 120;
      input.autocomplete = 'off';
      input.placeholder = 'Node display name';
      input.setAttribute('aria-label', 'Node display name');
      input.disabled = busy;
      input.value = nodeDraft !== null ? nodeDraft : text(node.display_name);
      input.addEventListener('input', () => {
        nodeDraft = input.value;
      });
      const save = document.createElement('button');
      save.type = 'submit';
      save.className = 'quiet';
      save.textContent = 'Rename node';
      save.disabled = busy;
      rename.addEventListener('submit', (event) => {
        event.preventDefault();
        const displayName = text(nodeDraft !== null ? nodeDraft : input.value);
        if (!displayName) {
          ctx.state.youError = 'A node needs a name.';
          draw();
          return;
        }
        run(ctx, draw, async () => {
          const result = await ctx.command('update_node_display_name', {
            node_id: text(node.node_id),
            display_name: displayName,
            profile: node.profile || {},
          });
          const item = result && result.item && result.item.node_id ? result.item : null;
          if (item) {
            ctx.state.nodeRecord = item;
            if (view) view.node = item;
          }
          nodeDraft = null;
          await load(ctx);
        });
      });
      rename.append(input, save);
      host.append(rename);

      const policyNode = ctx.state.chatPolicy && ctx.state.chatPolicy.node;
      if (!policyNode || policyNode.can_set !== false) {
        const cap = document.createElement('form');
        cap.className = 'ask';
        const chars = document.createElement('input');
        chars.type = 'number';
        chars.min = '1';
        chars.placeholder = 'Longest message';
        chars.setAttribute('aria-label', 'Longest message');
        chars.disabled = busy;
        chars.value = policyNode && policyNode.max_chars != null ? String(policyNode.max_chars) : '';
        const rate = document.createElement('input');
        rate.type = 'number';
        rate.min = '1';
        rate.placeholder = 'Messages a minute';
        rate.setAttribute('aria-label', 'Messages a minute');
        rate.disabled = busy;
        rate.value = policyNode && policyNode.max_per_minute != null ? String(policyNode.max_per_minute) : '';
        const saveCap = document.createElement('button');
        saveCap.type = 'submit';
        saveCap.className = 'quiet';
        saveCap.textContent = 'Node chat cap';
        saveCap.disabled = busy;
        cap.addEventListener('submit', (event) => {
          event.preventDefault();
          const maxChars = wholeNumber(chars.value);
          const maxRate = wholeNumber(rate.value);
          if (maxChars == null || Number.isNaN(maxChars) || maxRate == null || Number.isNaN(maxRate)) {
            ctx.state.youError = 'A chat limit is a whole number.';
            draw();
            return;
          }
          run(ctx, draw, async () => {
            const result = await ctx.command('set_node_chat_limits', {
              max_chars: maxChars,
              max_per_minute: maxRate,
            });
            if (result && result.node) ctx.state.chatPolicy = result;
          });
        });
        cap.append(chars, rate, saveCap, infoMark('The node owner can set the longest chat message and how often someone may speak.'));
        host.append(cap);
      }

      const statusPolicy = ctx.state.statusPolicy;
      if (statusPolicy && statusPolicy.can_disable === true) {
        const toggle = document.createElement('button');
        toggle.type = 'button';
        toggle.className = 'quiet';
        toggle.textContent = statusPolicy.enabled === false ? 'Allow status lines' : 'Turn status lines off';
        toggle.disabled = busy;
        toggle.addEventListener('click', () => {
          run(ctx, draw, async () => {
            const result = await ctx.command('set_status_enabled', {
              enabled: statusPolicy.enabled === false,
            });
            if (result && typeof result.enabled === 'boolean') ctx.state.statusPolicy = result;
            if (typeof ctx.refreshPlace === 'function') await ctx.refreshPlace();
          });
        });
        const statusRow = document.createElement('div');
        statusRow.className = 'ask';
        statusRow.append(toggle, infoMark('Status lines can be off on this node.'));
        host.append(statusRow);
      }

      const localGroupsPolicy = ctx.state.localGroupsPolicy;
      if (localGroupsPolicy && localGroupsPolicy.can_edit === true) {
        const lgToggle = document.createElement('button');
        lgToggle.type = 'button';
        lgToggle.className = 'quiet';
        lgToggle.textContent = localGroupsPolicy.allow_resident_local_groups
          ? 'Restrict local groups to node owner'
          : 'Allow visitors to create local groups';
        lgToggle.disabled = busy;
        lgToggle.addEventListener('click', () => {
          run(ctx, draw, async () => {
            const result = await ctx.command('set_local_groups_allowed', {
              enabled: !localGroupsPolicy.allow_resident_local_groups,
            });
            if (result && typeof result.allow_resident_local_groups === 'boolean') {
              ctx.state.localGroupsPolicy = result;
            }
            if (typeof ctx.repaintGroups === 'function') ctx.repaintGroups();
          });
        });
        const lgRow = document.createElement('div');
        lgRow.className = 'ask';
        lgRow.append(
          lgToggle,
          infoMark('Choose whether visitors may create node-local groups or only the node owner can. Anyone can always create network groups on the identity server.'),
        );
        host.append(lgRow);
      }

      const nodeFileForm = document.createElement('form');
      nodeFileForm.className = 'ask';
      const nodeFile = document.createElement('input');
      nodeFile.type = 'file';
      nodeFile.accept = 'image/png,image/jpeg,image/webp';
      nodeFile.disabled = busy;
      nodeFile.setAttribute('aria-label', 'Node portrait');
      const nodeUpload = document.createElement('button');
      nodeUpload.type = 'submit';
      nodeUpload.className = 'quiet';
      nodeUpload.textContent = 'Upload node portrait';
      nodeUpload.disabled = busy;
      nodeFileForm.addEventListener('submit', (event) => {
        event.preventDefault();
        const chosen = nodeFile.files && nodeFile.files[0];
        if (!chosen) {
          ctx.state.youError = 'Choose a portrait first.';
          draw();
          return;
        }
        const nodeId = text(node.node_id);
        run(ctx, draw, async () => {
          const result = await upload(`/nodes/${encodeURIComponent(nodeId)}/profile/portrait`, chosen);
          const item = result.item || result;
          if (item && item.node_id) {
            ctx.state.nodeRecord = item;
            if (view) view.node = item;
          }
          await load(ctx);
        });
      });
      nodeFileForm.append(nodeFile, nodeUpload);
      host.append(nodeFileForm);

      const arrivalTarget = node.default_entry_target;
      const arrivalPosition = arrivalTarget && arrivalTarget.position;
      const arrivalLine = document.createElement('p');
      arrivalLine.className = 'member';
      arrivalLine.textContent = arrivalPosition
        ? `${text(arrivalTarget.room_id) || 'room'} \u00b7 ${arrivalPosition.x}, ${arrivalPosition.y}, ${arrivalPosition.z}`
        : 'No arrival place yet.';
      host.append(arrivalLine);
      const arrive = document.createElement('button');
      arrive.type = 'button';
      arrive.className = 'quiet';
      arrive.textContent = 'Arrivals land here';
      arrive.disabled = busy;
      arrive.addEventListener('click', () => {
        run(ctx, draw, async () => {
          await ctx.command('set_arrival_here');
          await load(ctx);
        });
      });
      host.append(arrive);
    }

    const home = view.loginHome || {};
    const homeTitle = document.createElement('p');
    homeTitle.className = 'card-note';
    homeTitle.textContent = 'Home node';
    host.append(homeTitle);
    const homeNode = document.createElement('p');
    homeNode.className = 'member';
    homeNode.textContent = text(home.node_endpoint) || 'No home node yet.';
    host.append(homeNode);
    const homePlace = document.createElement('p');
    homePlace.className = 'member';
    homePlace.textContent = text(home.room_id) && home.x !== null && home.x !== undefined
      ? `${text(home.room_id)} \u00b7 ${home.x}, ${home.y}, ${home.z}`
      : 'No login place yet.';
    host.append(homePlace);
    const homeActions = document.createElement('div');
    homeActions.className = 'ask';
    const useNode = document.createElement('button');
    useNode.type = 'button';
    useNode.className = 'quiet';
    useNode.textContent = 'Use this node';
    useNode.disabled = busy;
    useNode.addEventListener('click', () => {
      run(ctx, draw, async () => {
        const result = await ctx.command('set_login_node');
        if (view && result) view.loginHome = result.login_home || view.loginHome;
        await load(ctx);
      });
    });
    const usePlace = document.createElement('button');
    usePlace.type = 'button';
    usePlace.className = 'quiet';
    usePlace.textContent = 'Set home location';
    usePlace.disabled = busy;
    usePlace.addEventListener('click', () => {
      run(ctx, draw, async () => {
        const result = await ctx.command('set_login_place');
        if (view && result) view.loginHome = result.login_home || view.loginHome;
        await load(ctx);
      });
    });
    const clearHome = document.createElement('button');
    clearHome.type = 'button';
    clearHome.className = 'quiet';
    clearHome.textContent = 'Clear home';
    clearHome.disabled = busy;
    clearHome.addEventListener('click', () => {
      run(ctx, draw, async () => {
        const result = await ctx.command('clear_login_home');
        if (view && result) view.loginHome = result.login_home || null;
        await load(ctx);
      });
    });
    homeActions.append(useNode, usePlace, clearHome, infoMark('The next time you open the room you appear at the home location. This does not join a room.'));
    host.append(homeActions);
  };
  draw();
  return { refresh: draw, destroy() {} };
}
