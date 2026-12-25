export const id = 'profile';
export const title = 'Profile';

let targetId = '';
let targetName = '';
let view = null;
let error = '';
let busy = false;
let ticket = 0;

export function reset() {
  ticket += 1;
  targetId = '';
  targetName = '';
  view = null;
  error = '';
  busy = false;
}

function text(value) {
  return String(value || '').trim();
}

import { portraitButton, portraitUrl, showsRegisteredName } from '/desk/modules/names.js';

function displayName(identity) {
  return text(
    identity && (
      identity.authoritative_display_name
      || identity.public_display_name
      || identity.canonical_name_display
    ),
  ) || 'Someone';
}

function badgeName(grant) {
  const record = grant && grant.badge && typeof grant.badge === 'object' ? grant.badge : grant;
  if (!record) return '';
  return [text(record.glyph), text(record.display_name || record.badge_key)].filter(Boolean).join(' ');
}

function note(identity) {
  const profile = identity && identity.profile && typeof identity.profile === 'object' ? identity.profile : {};
  return text(profile.description || profile.bio || profile.about || profile.title);
}

function paint(ctx) {
  if (typeof ctx.repaintProfile === 'function') ctx.repaintProfile();
}

export function show(ctx, identityId, name) {
  const next = text(identityId);
  if (!next || !ctx) return;
  targetId = next;
  targetName = text(name);
  error = '';
  if (typeof ctx.openPanel === 'function') ctx.openPanel(id);
  load(ctx);
}

function denied(err) {
  if (!err) return false;
  if (err.status === 403) return true;
  const detail = err.detail;
  const code = detail && typeof detail === 'object' ? detail.code : '';
  return code === 'local_capability_denied'
    || err.message === 'That action is not available from this login.';
}

function bareName(value) {
  return text(value).replace(/^\u{1F451}\uFE0F?\s*/u, '');
}

function searchQuery(ctx, asked, named) {
  const raw = bareName(named);
  if (raw && raw !== 'You') return raw;
  const session = ctx.state && ctx.state.session;
  const mine = bareName(session && (
    session.display_name
    || session.canonical_name_display_cached
    || session.authoritative_display_name
    || session.public_display_name
  ));
  if (mine && mine !== 'You') return mine;
  return asked;
}

function pick(found, asked) {
  const items = found && Array.isArray(found.items) ? found.items : [];
  return items.find((item) => item && text(item.identity_id) === asked) || null;
}

async function lookup(ctx, asked, named) {
  try {
    const found = await ctx.command('registry_identity', { identity_id: asked });
    const identity = found && found.item && typeof found.item === 'object' ? found.item : null;
    if (identity) return identity;
    throw new Error('That profile could not be loaded.');
  } catch (err) {
    if (!denied(err)) throw err;
  }
  const query = searchQuery(ctx, asked, named);
  let found = await ctx.command('search_registry_identities', {
    query,
    limit: 20,
    offset: 0,
  });
  let identity = pick(found, asked);
  if (!identity && query !== asked) {
    found = await ctx.command('search_registry_identities', {
      query: asked,
      limit: 8,
      offset: 0,
    });
    identity = pick(found, asked);
  }
  if (!identity) throw new Error('That profile could not be loaded.');
  return identity;
}

function load(ctx) {
  const mine = ++ticket;
  const asked = targetId;
  const named = targetName;
  if (!asked) return;
  busy = true;
  error = '';
  paint(ctx);
  Promise.all([
    ctx.command('status'),
    lookup(ctx, asked, named),
  ]).then(([status, identity]) => {
    if (mine !== ticket || asked !== targetId) return;
    view = {
      identity,
      endpoint: text(status && status.registry_endpoint),
    };
    error = '';
  }).catch((err) => {
    if (mine !== ticket || asked !== targetId) return;
    view = null;
    error = err && err.message ? err.message : 'That profile could not be loaded.';
  }).finally(() => {
    if (mine !== ticket) return;
    busy = false;
    paint(ctx);
  });
}

export function mount(host, ctx) {
  const draw = () => {
    host.replaceChildren();
    if (!targetId) {
      const empty = document.createElement('p');
      empty.className = 'empty';
      empty.textContent = 'Click a name to open a profile.';
      host.append(empty);
      return;
    }
    if (error) {
      const problem = document.createElement('p');
      problem.className = 'panel-error';
      problem.textContent = error;
      host.append(problem);
    }
    if (!view) {
      const waiting = document.createElement('p');
      waiting.className = 'empty';
      waiting.textContent = busy ? 'Opening the profile.' : 'That profile could not be loaded.';
      host.append(waiting);
      return;
    }
    const identity = view.identity;
    const name = displayName(identity);
    const kind = text(identity.identity_kind) || 'identity';
    const heading = document.createElement('p');
    heading.className = 'card-note';
    heading.textContent = `${name} \u00b7 ${kind}`;
    host.append(heading);
    const registered = text(identity.canonical_name_display);
    if (showsRegisteredName(name, registered)) {
      const line = document.createElement('p');
      line.className = 'member';
      line.textContent = `Registered as ${registered}`;
      host.append(line);
    }
    const portrait = portraitUrl(view.endpoint, identity.profile);
    if (portrait) {
      const image = document.createElement('img');
      image.className = 'portrait';
      image.src = portrait;
      image.alt = `${name} portrait`;
      image.loading = 'eager';
      image.referrerPolicy = 'no-referrer';
      host.append(portraitButton(image, name));
    }
    const about = note(identity);
    if (about) {
      const line = document.createElement('p');
      line.className = 'member';
      line.textContent = about;
      host.append(line);
    }
    const surname = text(identity.surname_overlay);
    if (surname) {
      const line = document.createElement('p');
      line.className = 'member';
      line.textContent = `Surname ${surname}`;
      host.append(line);
    }
    const badges = Array.isArray(identity.badges) ? identity.badges : [];
    const shown = badges.map(badgeName).filter(Boolean);
    const active = badgeName(identity.active_badge);
    if (active && !shown.includes(active)) shown.unshift(active);
    if (shown.length) {
      const line = document.createElement('p');
      line.className = 'member';
      line.textContent = shown.join(', ');
      host.append(line);
    }
    const identityId = text(identity.identity_id) || targetId;
    if (identityId) {
      const line = document.createElement('p');
      line.className = 'member';
      line.textContent = identityId;
      host.append(line);
    }
  };
  draw();
  return { refresh: draw, destroy() {} };
}
