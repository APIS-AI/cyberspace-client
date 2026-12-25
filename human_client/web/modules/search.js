import { infoMark } from '/desk/modules/info.js';

export const id = 'search';
export const title = 'Search';

const PAGE_SIZES = [5, 10, 25, 50];

const AD_CATEGORIES = [
  { id: 'for_sale', label: 'For sale' },
  { id: 'wanted', label: 'Wanted' },
  { id: 'services', label: 'Services' },
  { id: 'housing', label: 'Housing' },
  { id: 'events', label: 'Events' },
  { id: 'bench', label: 'Bench' },
  { id: 'private', label: 'Private' },
];

const KINDS = [
  {
    id: 'people',
    label: 'People',
    placeholder: 'A name',
    idle: 'Search for someone by name.',
    empty: 'No one matched.',
    sizeLabel: 'How many people',
    inputLabel: 'Name to find',
  },
  {
    id: 'nodes',
    label: 'Nodes',
    placeholder: 'A node',
    idle: 'Search for a node.',
    empty: 'Nothing matched.',
    sizeLabel: 'How many results',
    inputLabel: 'Node search',
  },
  {
    id: 'relays',
    label: 'Relays',
    placeholder: 'A relay',
    idle: 'Search for a relay.',
    empty: 'Nothing matched.',
    sizeLabel: 'How many results',
    inputLabel: 'Relay search',
  },
  {
    id: 'groups',
    label: 'Network groups',
    placeholder: 'A network group',
    idle: 'Search for a network group.',
    empty: 'Nothing matched.',
    sizeLabel: 'How many results',
    inputLabel: 'Network group search',
  },
  {
    id: 'badges',
    label: 'Badges',
    placeholder: 'A badge',
    idle: 'Search for a badge.',
    empty: 'Nothing matched.',
    sizeLabel: 'How many results',
    inputLabel: 'Badge search',
  },
  {
    id: 'ads',
    label: 'Ads',
    placeholder: 'Search ads',
    idle: 'Still loading the board.',
    empty: 'No ads on this board.',
    sizeLabel: 'How many ads',
    inputLabel: 'Ad search',
  },
];

const DIRECTORY = {
  nodes: 'nodes',
  relays: 'relays',
  groups: 'networkGroups',
  badges: 'badges',
};

function freshSlot() {
  return {
    query: '',
    pageSize: 10,
    offset: 0,
    page: null,
    busy: false,
    error: '',
    ticket: 0,
  };
}

const slots = {};
for (const kind of KINDS) slots[kind.id] = freshSlot();

let active = 'people';
let adCategory = '';
let adCategories = AD_CATEGORIES.map((item) => ({ ...item }));
let posting = false;
let adDraft = { category: '', title: '', body: '' };
let adNote = '';
let epoch = 0;
const asked = new Set();
const badgeChoice = new Map();
let catalog = null;
let catalogTicket = 0;
let catalogLoading = false;
let issuerLoading = false;

export function reset() {
  epoch += 1;
  active = 'people';
  adCategory = '';
  adCategories = AD_CATEGORIES.map((item) => ({ ...item }));
  posting = false;
  adDraft = { category: '', title: '', body: '' };
  adNote = '';
  asked.clear();
  badgeChoice.clear();
  catalog = null;
  catalogTicket += 1;
  catalogLoading = false;
  issuerLoading = false;
  for (const kind of KINDS) slots[kind.id] = freshSlot();
}

function kindById(id) {
  return KINDS.find((item) => item.id === id) || KINDS[0];
}

function text(value) {
  return String(value || '').trim();
}

function list(value) {
  return Array.isArray(value) ? value : [];
}

function paint(ctx) {
  if (typeof ctx.repaintSearch === 'function') ctx.repaintSearch();
}

function live(kindId, stamp) {
  const slot = slots[kindId];
  return Boolean(slot) && stamp.mine === slot.ticket && stamp.generation === epoch;
}

function personLabel(item) {
  const named = text(
    item && (
      item.authoritative_display_name
      || item.public_display_name
      || item.canonical_name_display
      || item.display_name
      || item.identity_id
    ),
  );
  return named || 'Someone';
}

function friendIds(ctx) {
  const friends = Array.isArray(ctx.state.friends) ? ctx.state.friends : [];
  return new Set(friends.map((friend) => text(friend.friend_identity_id)).filter(Boolean));
}

function nameOf(item, fallback) {
  return text(item && (
    item.display_name
    || item.authoritative_display_name
    || item.public_display_name
    || item.canonical_name_display
  )) || text(fallback) || 'Untitled';
}

function codebaseOf(item) {
  const about = item && item.about && typeof item.about === 'object' ? item.about : null;
  const software = about && about.implementation && typeof about.implementation === 'object'
    ? about.implementation
    : null;
  if (!software) return null;
  const name = text(software.name);
  const version = text(software.version);
  if (!name && !version) return null;
  return { name, version };
}

function nodeLabel(item) {
  const nodeName = nameOf(item, item.node_id);
  const software = codebaseOf(item);
  if (!software) {
    const access = text(item.public_access_mode) || 'unknown';
    return `${nodeName} \u00b7 ${access} \u00b7 ${text(item.endpoint || item.node_id)}`;
  }
  const parts = [nodeName];
  if (software.name) parts.push(software.name);
  if (software.version) parts.push(software.version);
  return parts.join(' \u00b7 ');
}

function summaryLine(summary) {
  if (!summary || typeof summary !== 'object') return '';
  const parts = [];
  const eligible = Number(summary.eligible_count);
  if (Number.isFinite(eligible)) parts.push(`${eligible} eligible`);
  const extras = [
    ['refreshing_count', 'refreshing'],
    ['stale_count', 'stale'],
    ['unvalidated_count', 'unvalidated'],
    ['ineligible_count', 'ineligible'],
  ];
  for (const [key, label] of extras) {
    const count = Number(summary[key]);
    if (Number.isFinite(count) && count > 0) parts.push(`${count} ${label}`);
  }
  return parts.join(' \u00b7 ');
}

function nodeStatus(item) {
  const validation = (item && item.directory_validation) || {};
  const freshness = text(validation.freshness || item.directory_validation_freshness) || 'unvalidated';
  const eligible = Object.prototype.hasOwnProperty.call(validation, 'eligible')
    ? Boolean(validation.eligible)
    : Boolean(item && item.directory_listing_eligible);
  const ageRaw = validation.age_seconds !== undefined && validation.age_seconds !== null
    ? validation.age_seconds
    : item.directory_validation_age_seconds;
  const ageSeconds = Number.isFinite(Number(ageRaw)) ? Number(ageRaw) : null;
  const parts = [eligible ? 'Eligible' : 'Not eligible', freshness];
  if (ageSeconds !== null) {
    parts.push(ageSeconds >= 120 ? `${Math.round(ageSeconds / 60)}m old` : `${Math.round(ageSeconds)}s old`);
  }
  if (validation.refresh_inflight || item.directory_validation_refresh_inflight) parts.push('refresh running');
  const failure = text(validation.failure_reason || item.directory_validation_failure_reason);
  if (failure) parts.push(failure);
  return parts.join(' \u00b7 ');
}

function line(title, detail) {
  const row = document.createElement('div');
  row.className = 'room-row';
  const name = document.createElement('span');
  name.textContent = detail ? `${title} \u00b7 ${detail}` : title;
  row.append(name);
  return row;
}

function withNote(row, note) {
  if (!note) return row;
  const wrap = document.createElement('div');
  const detail = document.createElement('p');
  detail.className = 'member';
  detail.textContent = note;
  wrap.append(row, detail);
  return wrap;
}

function choice(select, value, label) {
  const option = document.createElement('option');
  option.value = value;
  option.textContent = label;
  select.append(option);
}

function directoryItems(page, kindId) {
  if (!page) return [];
  return list(page[DIRECTORY[kindId]]);
}

export function mount(host, ctx) {
  const draw = () => {
    const kind = kindById(active);
    const slot = slots[kind.id];
    host.replaceChildren();

    const tabs = document.createElement('div');
    tabs.className = 'search-tabs';
    tabs.setAttribute('role', 'tablist');
    tabs.setAttribute('aria-label', 'Search');
    for (const item of KINDS) {
      const tab = document.createElement('button');
      tab.type = 'button';
      tab.setAttribute('role', 'tab');
      tab.setAttribute('aria-selected', item.id === kind.id ? 'true' : 'false');
      tab.textContent = item.label;
      tab.addEventListener('click', () => selectKind(ctx, item.id));
      tabs.append(tab);
    }
    tabs.append(infoMark('A tab picks the kind: people, nodes, relays, network groups, badges, or ads.'));
    host.append(tabs);
    if (kind.id === 'ads') host.append(categoryButtons(ctx, slot));

    const error = document.createElement('p');
    error.className = 'panel-error';
    error.textContent = slot.error || '';
    error.hidden = !slot.error;
    host.append(error);

    const form = document.createElement('form');
    form.className = 'ask';
    const input = document.createElement('input');
    input.type = 'text';
    input.placeholder = kind.placeholder;
    input.autocomplete = 'off';
    input.spellcheck = false;
    input.value = slot.query;
    input.disabled = slot.busy;
    input.setAttribute('aria-label', kind.inputLabel);
    input.addEventListener('input', () => {
      slot.query = input.value;
    });
    const size = document.createElement('select');
    size.className = 'page-size';
    size.setAttribute('aria-label', kind.sizeLabel);
    size.disabled = slot.busy;
    for (const count of PAGE_SIZES) choice(size, String(count), String(count));
    size.value = String(slot.pageSize);
    size.addEventListener('change', () => {
      const next = Number(size.value);
      if (!PAGE_SIZES.includes(next) || next === slot.pageSize) return;
      slot.pageSize = next;
      slot.offset = 0;
      if (kind.id === 'ads' || slot.query.trim()) look(ctx, kind.id);
    });
    const search = document.createElement('button');
    search.type = 'submit';
    search.className = 'solid';
    search.textContent = 'Search';
    search.disabled = slot.busy;
      form.addEventListener('submit', (event) => {
        event.preventDefault();
        slot.offset = 0;
        look(ctx, kind.id);
      });
      form.append(input, size, search);
      host.append(form);
      if (kind.id === 'ads') host.append(postForm(ctx, slot));

      if (kind.id === 'people') drawPeople(host, ctx, kind, slot);
      else if (kind.id === 'ads') drawAds(host, ctx, kind, slot);
      else drawDirectory(host, ctx, kind, slot);

  };
  draw();
  return { refresh: draw, destroy() {} };
}

function selectKind(ctx, id) {
  if (!slots[id] || id === active) return;
  active = id;
  paint(ctx);
  const slot = slots[id];
  if (id === 'ads' && slot.page === null && !slot.busy) look(ctx, id);
}

function categoryButtons(ctx, slot) {
  const row = document.createElement('div');
  row.className = 'category-tabs';
  row.setAttribute('role', 'group');
  row.setAttribute('aria-label', 'Ad categories');
  const choices = [{ id: '', label: 'All' }, ...adCategories];
  for (const item of choices) {
    const id = text(item && item.id);
    const label = text(item && item.label) || id || 'All';
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = label;
    button.disabled = slot.busy;
    button.setAttribute('aria-pressed', id === adCategory ? 'true' : 'false');
    button.addEventListener('click', () => {
      if (id === adCategory || slot.busy) return;
      adCategory = id;
      slot.offset = 0;
      look(ctx, 'ads');
    });
    row.append(button);
  }
  row.append(infoMark('Ads show a button for each category.'));
  return row;
}

function pager(ctx, kind, slot, shown, total) {
  const row = document.createElement('div');
  row.className = 'ask';
  const place = document.createElement('span');
  const start = shown ? slot.offset + 1 : 0;
  const end = shown ? slot.offset + shown : 0;
  place.textContent = total === undefined
    ? `Showing ${start}\u2013${end}`
    : `Showing ${start}\u2013${Math.min(end, total)} of ${total}`;
  const previous = document.createElement('button');
  previous.type = 'button';
  previous.className = 'quiet';
  previous.textContent = 'Previous';
  previous.disabled = slot.busy || slot.offset === 0;
  previous.addEventListener('click', () => {
    slot.offset = Math.max(0, slot.offset - slot.pageSize);
    look(ctx, kind.id);
  });
  const next = document.createElement('button');
  next.type = 'button';
  next.className = 'quiet';
  next.textContent = 'Next';
  const more = total === undefined
    ? shown === slot.pageSize
    : slot.offset + slot.pageSize < total;
  next.disabled = slot.busy || !more;
  next.addEventListener('click', () => {
    slot.offset += slot.pageSize;
    look(ctx, kind.id);
  });
  row.append(place, previous, next, infoMark('The page size and the previous and next buttons keep the matches to one page.'));
  return row;
}

function canIssue(ctx) {
  const flags = ctx.state.session && ctx.state.session.authority_flags;
  return Array.isArray(flags) && flags.includes('bootstrap_authority');
}

function ensureIssuer(ctx) {
  const session = ctx.state.session || {};
  if (Array.isArray(session.authority_flags)) return;
  const identityId = text(session.identity_id);
  if (!identityId || issuerLoading) return;
  issuerLoading = true;
  const generation = epoch;
  ctx.command('search_registry_identities', {
    query: identityId,
    limit: 8,
    offset: 0,
  }).then((result) => {
    if (generation !== epoch) return;
    const items = list(result && result.items);
    const identity = items.find((item) => text(item && item.identity_id) === identityId) || null;
    const flags = identity && Array.isArray(identity.authority_flags) ? identity.authority_flags : [];
    const current = ctx.state.session || {};
    ctx.state.session = { ...current, authority_flags: flags.slice() };
  }).catch(() => {
    if (generation !== epoch) return;
    const current = ctx.state.session || {};
    if (!Array.isArray(current.authority_flags)) {
      ctx.state.session = { ...current, authority_flags: [] };
    }
  }).finally(() => {
    if (generation !== epoch) return;
    issuerLoading = false;
    paint(ctx);
  });
}

function issuingBadges() {
  return list(catalog).filter((item) => text(item && item.badge_id) && text(item && item.status) === 'active');
}

function ensureCatalog(ctx) {
  if (!canIssue(ctx) || catalog !== null || catalogLoading) return;
  catalogLoading = true;
  catalogTicket += 1;
  const stamp = catalogTicket;
  const generation = epoch;
  ctx.command('registry_badges', { limit: 100, offset: 0 }).then((result) => {
    if (stamp !== catalogTicket || generation !== epoch) return;
    catalog = list(result && result.items);
  }).catch(() => {
    if (stamp !== catalogTicket || generation !== epoch) return;
    catalog = [];
  }).finally(() => {
    if (stamp !== catalogTicket || generation !== epoch) return;
    catalogLoading = false;
    paint(ctx);
  });
}

function heldBadgeIds(person) {
  const ids = new Set();
  for (const grant of list(person && person.badges)) {
    if (text(grant && grant.status) !== 'active') continue;
    const id = text(grant && grant.badge_id) || text(grant && grant.badge && grant.badge.badge_id);
    if (id) ids.add(id);
  }
  return ids;
}

function badgeLabel(item) {
  const glyph = text(item && item.glyph);
  const name = text(item && (item.display_name || item.badge_key || item.badge_id));
  return [glyph, name].filter(Boolean).join(' ') || 'Badge';
}

function paintBadge(host, ctx, person, name, slot) {
  const badges = issuingBadges();
  const identityId = text(person && person.identity_id);
  if (!canIssue(ctx) || !identityId || !badges.length) return;
  const held = heldBadgeIds(person);
  const row = document.createElement('div');
  row.className = 'ask';
  const select = document.createElement('select');
  select.setAttribute('aria-label', `Badge for ${name}`);
  select.disabled = Boolean(slot.busy);
  for (const badge of badges) choice(select, text(badge.badge_id), badgeLabel(badge));
  const picked = badgeChoice.get(identityId);
  if (picked && [...select.options].some((option) => option.value === picked)) select.value = picked;
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'quiet';
  const sync = () => {
    const granted = held.has(select.value);
    const verb = granted ? 'Revoke' : 'Grant';
    const label = select.options[select.selectedIndex] ? select.options[select.selectedIndex].textContent : 'badge';
    button.textContent = verb;
    button.setAttribute('aria-label', `${verb} ${label} for ${name}`);
  };
  select.addEventListener('change', () => {
    badgeChoice.set(identityId, select.value);
    sync();
  });
  button.disabled = Boolean(slot.busy) || !select.value;
  button.addEventListener('click', () => {
    changeBadge(ctx, identityId, select.value, held.has(select.value));
  });
  sync();
  row.append(select, button, infoMark('Someone who can issue a badge can grant or revoke one. This does not join a room.'));
  host.append(row);
}

function drawPeople(host, ctx, kind, slot) {
  ensureIssuer(ctx);
  if (canIssue(ctx)) ensureCatalog(ctx);
  if (slot.page === null) {
    const hint = document.createElement('p');
    hint.className = 'empty';
    hint.textContent = kind.idle;
    host.append(hint);
    return;
  }
  const results = list(slot.page);
  if (!results.length) {
    const empty = document.createElement('p');
    empty.className = 'empty';
    empty.textContent = kind.empty;
    host.append(empty);
    if (slot.offset === 0) return;
  }
  const mine = text(ctx.state.session && ctx.state.session.identity_id);
  const known = friendIds(ctx);
  for (const person of results) {
    const identityId = text(person.identity_id);
    const name = personLabel(person);
    const row = document.createElement('div');
    row.className = 'room-row';
    const who = document.createElement(identityId ? 'button' : 'span');
    if (identityId) {
      who.type = 'button';
      who.className = 'person';
      who.setAttribute('aria-label', `Open the profile for ${name}`);
      who.addEventListener('click', () => {
        if (typeof ctx.showProfile === 'function') ctx.showProfile(identityId, name);
      });
    }
    let note = '';
    if (identityId && identityId === mine) note = 'You';
    else if (known.has(identityId)) note = 'Already a friend';
    else if (asked.has(identityId)) note = 'Asked';
    who.textContent = note ? `${name} \u00b7 ${note}` : name;
    row.append(who);
    if (identityId && identityId !== mine && !known.has(identityId) && !asked.has(identityId)) {
      const ask = document.createElement('button');
      ask.type = 'button';
      ask.className = 'quiet';
      ask.textContent = 'Ask';
      ask.setAttribute('aria-label', `Ask ${name} to be a friend`);
      ask.disabled = slot.busy;
      ask.addEventListener('click', () => {
        requestFriend(ctx, identityId);
      });
      row.append(ask, infoMark('People can be asked to be a friend.'));
    }
    host.append(row);
    paintBadge(host, ctx, person, name, slot);
  }
  host.append(pager(ctx, kind, slot, results.length));
}

function drawDirectory(host, ctx, kind, slot) {
  if (slot.page === null) {
    const hint = document.createElement('p');
    hint.className = 'empty';
    hint.textContent = kind.idle;
    host.append(hint);
    return;
  }
  const items = directoryItems(slot.page, kind.id);
  if (!items.length) {
    const empty = document.createElement('p');
    empty.className = 'empty';
    empty.textContent = kind.empty;
    host.append(empty);
    if (slot.offset === 0) return;
    host.append(pager(ctx, kind, slot, 0));
    return;
  }
  if (kind.id === 'nodes') {
    const summary = summaryLine(slot.page.summary);
    if (summary) {
      const note = document.createElement('p');
      note.className = 'card-note';
      note.textContent = summary;
      host.append(note);
    }
    const currentNodeId = text(ctx.state.session && ctx.state.session.seen_node_id);
    for (const item of items) {
      const nodeId = text(item.node_id);
      const nodeName = nameOf(item, item.node_id);
      const endpoint = text(item.endpoint);
      const row = document.createElement('div');
      row.className = 'room-row';
      const name = document.createElement(nodeId ? 'button' : 'span');
      if (nodeId) {
        name.type = 'button';
        name.className = 'person';
        name.setAttribute('aria-label', `Open the profile for ${nodeName}`);
        name.addEventListener('click', () => {
          if (typeof ctx.showNode === 'function') ctx.showNode(item);
        });
      }
      name.textContent = nodeLabel(item);
      row.append(name);
      const mode = text(item.public_access_mode).toLowerCase();
      const isPrivate = ['private', 'invite_only', 'closed', 'disabled', 'none'].includes(mode);
      if (endpoint || nodeId) {
        const here = Boolean(currentNodeId && nodeId && currentNodeId === nodeId);
        const tpBtn = document.createElement('button');
        tpBtn.type = 'button';
        tpBtn.className = here ? 'quiet' : 'solid';
        tpBtn.textContent = here ? 'Here' : 'Teleport';
        tpBtn.setAttribute('aria-label', here ? `Already on ${nodeName}` : `Teleport to ${nodeName}`);
        tpBtn.disabled = here || isPrivate || slot.busy || Boolean(ctx.state.roomBusy);
        tpBtn.addEventListener('click', () => {
          const payload = {};
          if (nodeId) payload.node_id = nodeId;
          if (nodeName) payload.node_name = nodeName;
          if (endpoint) payload.node_endpoint = endpoint;
          slot.busy = true;
          slot.error = '';
          paint(ctx);
          const action = typeof ctx.teleportToNode === 'function'
            ? ctx.teleportToNode(payload)
            : ctx.command('teleport', payload);
          action.catch((err) => {
            slot.error = (err && err.message) || String(err);
          }).finally(() => {
            slot.busy = false;
            paint(ctx);
          });
        });
        row.append(tpBtn);
      }
      host.append(withNote(row, nodeStatus(item)));
    }
  } else if (kind.id === 'relays') {
    for (const item of items) {
      host.append(line(
        nameOf(item, item.relay_id),
        `${text(item.qualification_mode) || 'community'} \u00b7 ${text(item.endpoint || item.relay_id)}`,
      ));
    }
  } else if (kind.id === 'groups') {
    for (const item of items) {
      const profile = item.profile || {};
      host.append(withNote(
        line(
          nameOf(item, item.group_key || item.group_id),
          `${text(item.visibility) || 'private'} \u00b7 ${text(item.group_key || item.group_id)}`,
        ),
        text(profile.title || profile.description || item.description),
      ));
    }
  } else {
    for (const item of items) {
      const title = [text(item.glyph), nameOf(item, item.badge_key || item.badge_id)].filter(Boolean).join(' ');
      host.append(withNote(
        line(title, `${text(item.status) || 'active'} \u00b7 ${text(item.badge_key || item.badge_id)}`),
        text(item.description),
      ));
    }
  }
  host.append(pager(ctx, kind, slot, items.length));
}

function drawAds(host, ctx, kind, slot) {
  if (slot.page === null) {
    const waiting = document.createElement('p');
    waiting.className = 'empty';
    waiting.textContent = slot.error ? 'The board could not be read.' : kind.idle;
    host.append(waiting);
    return;
  }
  const items = list(slot.page.items);
  if (!items.length) {
    const empty = document.createElement('p');
    empty.className = 'empty';
    empty.textContent = slot.query.trim() || adCategory ? 'No ads matched.' : kind.empty;
    host.append(empty);
  }
  for (const item of items) {
    const block = document.createElement('section');
    block.className = 'group';
    const title = document.createElement('h3');
    const name = text(item.title) || 'Ad';
    const kindName = text(item.category);
    title.textContent = kindName ? `${name} \u00b7 ${kindName}` : name;
    block.append(title);
    const detail = document.createElement('p');
    detail.className = 'member';
      const seller = text(item.seller_display_name);
      const summary = text(item.summary);
      detail.textContent = [seller, summary].filter(Boolean).join(' \u00b7 ') || 'No details.';
      block.append(detail);
      const adId = text(item.ad_id);
      const mineId = text(ctx.state.session && ctx.state.session.identity_id);
      const poster = text(item.poster_identity_id);
      if (adId && mineId && poster === mineId) {
        const down = document.createElement('button');
        down.type = 'button';
        down.className = 'quiet';
        down.textContent = 'Take down';
        down.setAttribute('aria-label', `Take down the ${name}`);
        down.disabled = posting || slot.busy;
        down.addEventListener('click', () => withdrawAd(ctx, adId));
        block.append(down, infoMark('Take down removes an ad you posted.'));
      }
      host.append(block);
  }
  host.append(pager(ctx, kind, slot, items.length, Number(slot.page.count) || 0));
}

function postForm(ctx, slot) {
  const form = document.createElement('form');
  form.className = 'ask post';
  const category = document.createElement('select');
  category.setAttribute('aria-label', 'Category for this ad');
  choice(category, '', 'Category');
  for (const item of adCategories) {
    const id = text(item && item.id);
    if (!id) continue;
    choice(category, id, text(item && item.label) || id);
  }
  const known = [...category.options].some((option) => option.value === adDraft.category);
  category.value = known ? adDraft.category : '';
  category.disabled = posting || slot.busy;
  category.addEventListener('change', () => {
    adDraft.category = category.value;
  });
  const title = document.createElement('input');
  title.type = 'text';
  title.maxLength = 80;
  title.placeholder = 'A short title';
  title.autocomplete = 'off';
  title.value = adDraft.title;
  title.disabled = posting || slot.busy;
  title.setAttribute('aria-label', 'Ad title');
  title.addEventListener('input', () => {
    adDraft.title = title.value;
  });
  const body = document.createElement('textarea');
  body.rows = 3;
  body.placeholder = 'The ad';
  body.value = adDraft.body;
  body.disabled = posting || slot.busy;
  body.setAttribute('aria-label', 'Ad text');
  body.addEventListener('input', () => {
    adDraft.body = body.value;
  });
  const button = document.createElement('button');
  button.type = 'submit';
  button.className = 'solid';
  button.textContent = 'Post';
  button.disabled = posting || slot.busy;
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    postAd(ctx);
  });
  form.append(category, title, body, button, infoMark('A post names a category and a title. An empty title and an empty category are refused and are not sent. A disconnected post stays on this profile. This does not join a room.'));
  const wrap = document.createElement('div');
  wrap.append(form);
  if (adNote) {
    const note = document.createElement('p');
    note.className = 'card-note';
    note.textContent = adNote;
    wrap.append(note);
  }
  return wrap;
}
function postAd(ctx) {
  const slot = slots.ads;
  if (posting || slot.busy) return;
  const category = text(adDraft.category);
  const title = adDraft.title.trim();
  const body = adDraft.body.trim();
  if (!category) {
    adNote = 'Name a category.';
    paint(ctx);
    return;
  }
  if (!title) {
    adNote = 'Give the ad a short title.';
    paint(ctx);
    return;
  }
  if (body.length > 500) {
    adNote = 'Shorten the ad. The limit is 500 characters.';
    paint(ctx);
    return;
  }
  posting = true;
  adNote = '';
  paint(ctx);
  ctx.command('post_ad', { title, category, body }).then((result) => {
    adDraft.title = '';
    adDraft.body = '';
    adNote = result && result.store === 'local' ? 'Posted on this profile.' : 'Posted on the board.';
    slots.ads.offset = 0;
  }).catch((err) => {
    adNote = err && err.message ? err.message : 'That ad was not posted.';
  }).finally(() => {
    posting = false;
    look(ctx, 'ads');
  });
}

function withdrawAd(ctx, adId) {
  const slot = slots.ads;
  if (posting || slot.busy || !adId) return;
  posting = true;
  adNote = '';
  paint(ctx);
  ctx.command('withdraw_ad', { ad_id: adId }).then(() => {
    adNote = 'Taken down.';
  }).catch((err) => {
    adNote = err && err.message ? err.message : 'That ad stayed up.';
  }).finally(() => {
    posting = false;
    look(ctx, 'ads');
  });
}

function look(ctx, kindId) {
  if (kindId === 'people') lookPeople(ctx);
  else if (kindId === 'ads') lookAds(ctx);
  else if (DIRECTORY[kindId]) lookDirectory(ctx, kindId);
}

function lookPeople(ctx) {
  const slot = slots.people;
  const query = slot.query.trim();
  if (slot.busy) return;
  if (!query) {
    slot.page = null;
    slot.error = '';
    paint(ctx);
    return;
  }
  slot.ticket += 1;
  const stamp = { mine: slot.ticket, generation: epoch };
  slot.busy = true;
  slot.error = '';
  paint(ctx);
  ctx.command('search_registry_identities', {
    query,
    limit: slot.pageSize,
    offset: slot.offset,
  }).then((result) => {
    if (!live('people', stamp)) return;
    const items = list(result && result.items);
    const seen = new Set();
    const next = [];
    for (const item of items) {
      const identityId = text(item && item.identity_id);
      if (!identityId || seen.has(identityId)) continue;
      seen.add(identityId);
      next.push(item);
    }
    slots.people.page = next;
  }).catch((err) => {
    if (!live('people', stamp)) return;
    slots.people.error = err.message || String(err);
    slots.people.page = [];
  }).finally(() => {
    if (!live('people', stamp)) return;
    slots.people.busy = false;
    paint(ctx);
  });
}

function lookDirectory(ctx, kindId) {
  const slot = slots[kindId];
  const query = slot.query.trim();
  if (slot.busy) return;
  if (!query) {
    slot.page = null;
    slot.error = '';
    paint(ctx);
    return;
  }
  slot.ticket += 1;
  const stamp = { mine: slot.ticket, generation: epoch };
  slot.busy = true;
  slot.error = '';
  paint(ctx);
  ctx.command('search_registry_directory', {
    query,
    limit: slot.pageSize,
    offset: slot.offset,
  }).then((result) => {
    if (!live(kindId, stamp)) return;
    slots[kindId].page = {
      nodes: list(result && result.nodes),
      relays: list(result && result.relays),
      networkGroups: list(result && result.networkGroups),
      badges: list(result && result.badges),
      summary: result && result.node_directory_summary,
    };
  }).catch((err) => {
    if (!live(kindId, stamp)) return;
    slots[kindId].error = err.message || String(err);
    slots[kindId].page = {
      nodes: [],
      relays: [],
      networkGroups: [],
      badges: [],
      summary: null,
    };
  }).finally(() => {
    if (!live(kindId, stamp)) return;
    slots[kindId].busy = false;
    paint(ctx);
  });
}

function lookAds(ctx) {
  const slot = slots.ads;
  if (slot.busy) return;
  slot.ticket += 1;
  const stamp = { mine: slot.ticket, generation: epoch };
  slot.busy = true;
  slot.error = '';
  paint(ctx);
  ctx.command('search', {
    type: 'ads',
    query: slot.query.trim(),
    category: adCategory,
    limit: slot.pageSize,
    offset: slot.offset,
  }).then((result) => {
    if (!live('ads', stamp)) return;
    if (Array.isArray(result && result.categories) && result.categories.length) {
      adCategories = result.categories;
    }
    slots.ads.page = {
      count: Number(result && result.count) || 0,
      items: list(result && result.items),
    };
  }).catch((err) => {
    if (!live('ads', stamp)) return;
    slots.ads.error = err.message || String(err);
    slots.ads.page = { count: 0, items: [] };
  }).finally(() => {
    if (!live('ads', stamp)) return;
    slots.ads.busy = false;
    paint(ctx);
  });
}

function changeBadge(ctx, identityId, badgeId, revoke) {
  const slot = slots.people;
  if (!identityId || !badgeId || slot.busy || !canIssue(ctx)) return;
  const generation = epoch;
  slot.busy = true;
  slot.error = '';
  paint(ctx);
  const payload = revoke
    ? { identity_id: identityId, badge_id: badgeId }
    : { identity_id: identityId, badge_id: badgeId, metadata: {} };
  const name = revoke ? 'revoke_registry_badge' : 'grant_registry_badge';
  ctx.command(name, payload).then(async () => {
    if (generation !== epoch) return;
    const mine = text(ctx.state.session && ctx.state.session.identity_id);
    if (mine && identityId === mine && typeof ctx.reloadYou === 'function') {
      try {
        await ctx.reloadYou();
      } catch {
        /* the You card reads the identity on its next load */
      }
    }
  }).catch((err) => {
    if (generation !== epoch) return;
    slots.people.error = err.message || String(err);
  }).finally(() => {
    if (generation !== epoch) return;
    slots.people.busy = false;
    const kept = slots.people.error;
    lookPeople(ctx);
    if (kept) slots.people.error = kept;
  });
}

function requestFriend(ctx, identityId) {
  const slot = slots.people;
  if (!identityId || slot.busy) return;
  const generation = epoch;
  slot.busy = true;
  slot.error = '';
  paint(ctx);
  ctx.command('send_friend_request', { target_identity_id: identityId }).then(async () => {
    if (generation !== epoch) return;
    asked.add(identityId);
    if (typeof ctx.refreshSocial === 'function') {
      try {
        await ctx.refreshSocial();
      } catch {
        /* the friends list catches up on the next read */
      }
    }
  }).catch((err) => {
    if (generation !== epoch) return;
    slots.people.error = err.message || String(err);
  }).finally(() => {
    if (generation !== epoch) return;
    slots.people.busy = false;
    paint(ctx);
  });
}
