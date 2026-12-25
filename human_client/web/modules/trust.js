import { infoMark } from '/desk/modules/info.js';

export const id = 'trust';
export const title = 'Trust';

let items = null;
let epoch = 0;
let ticket = 0;

export function reset() {
  epoch += 1;
  ticket += 1;
  items = null;
}

function placeName(entry) {
  const node = entry && entry.manifest && entry.manifest.node;
  const named = String(
    (entry && entry.display_name)
    || (node && node.display_name)
    || (entry && entry.node_url)
    || '',
  ).trim();
  return named || 'A place';
}

function isTrusted(entry) {
  return Boolean(entry && entry.trusted);
}

function isLocal(entry) {
  return String(entry && entry.trust_reason || '').trim() === 'local_node';
}

function note(entry) {
  const parts = [];
  if (entry.current) parts.push('This place');
  if (entry.local) parts.push('On this machine');
  parts.push(entry.trusted ? 'Trusted' : 'Not trusted');
  return parts.join(' \u00b7 ');
}

function rows(status, listed) {
  const endpoint = String(status && status.node_endpoint || '').trim();
  const seen = new Set();
  const next = [];
  for (const item of Array.isArray(listed) ? listed : []) {
    const url = String(item && item.node_url || '').trim();
    if (!url || seen.has(url)) continue;
    seen.add(url);
    const trusted = isTrusted(item);
    const local = isLocal(item);
    next.push({
      node_url: url,
      name: placeName(item),
      trusted,
      local,
      current: url === endpoint,
    });
  }
  if (endpoint && !seen.has(endpoint)) {
    const trust = (status && status.node_trust) || {};
    const trusted = isTrusted(trust);
    const local = isLocal(trust);
    next.push({
      node_url: endpoint,
      name: placeName({ node_url: endpoint, display_name: '' }),
      trusted,
      local,
      current: true,
    });
  }
  next.sort((a, b) => {
    if (a.current !== b.current) return a.current ? -1 : 1;
    return a.name.localeCompare(b.name);
  });
  return next;
}

function paint(ctx) {
  if (typeof ctx.repaintTrust === 'function') ctx.repaintTrust();
}

export async function load(ctx) {
  if (!ctx || ctx.state.trustBusy) return;
  const mine = ++ticket;
  const generation = epoch;
  let failed = '';
  let next = null;
  try {
    const [statusResult, trustResult] = await Promise.all([
      ctx.command('status').then((item) => ({ item })).catch((err) => ({ error: err })),
      ctx.command('trust_state').then((item) => ({ item })).catch((err) => ({ error: err })),
    ]);
    if (trustResult.error) throw trustResult.error;
    const status = statusResult.item || {};
    next = rows(status, trustResult.item && trustResult.item.trust_list);
  } catch (err) {
    failed = err && err.message ? err.message : String(err);
  }
  if (mine !== ticket || generation !== epoch || ctx.state.trustBusy) return;
  if (failed) {
    if (!ctx.state.trustError) ctx.state.trustError = failed;
  } else {
    items = next;
    ctx.state.trustError = '';
  }
  paint(ctx);
}

function change(ctx, draw, item, trusted) {
  if (ctx.state.trustBusy || !item.current) return;
  if (item.local && item.trusted && !trusted) return;
  const mine = ++ticket;
  const generation = epoch;
  ctx.state.trustBusy = true;
  ctx.state.trustError = '';
  draw();
  ctx.command('set_node_trust', {
    trusted,
    reason: trusted ? 'manual_trust' : 'manual_untrust',
  }).then(async (result) => {
    if (mine !== ticket || generation !== epoch) return;
    let status = {};
    try {
      status = await ctx.command('status');
    } catch {
      status = { node_endpoint: item.node_url };
    }
    if (mine !== ticket || generation !== epoch) return;
    items = rows(status, result && result.trust_list);
  }).catch((err) => {
    if (mine !== ticket || generation !== epoch) return;
    ctx.state.trustError = err && err.message ? err.message : String(err);
  }).finally(() => {
    if (mine !== ticket || generation !== epoch) return;
    ctx.state.trustBusy = false;
    paint(ctx);
  });
}

export function mount(host, ctx) {
  const draw = () => {
    host.replaceChildren();
    const error = document.createElement('p');
    error.className = 'panel-error';
    error.textContent = ctx.state.trustError || '';
    error.hidden = !ctx.state.trustError;
    host.append(error);
    const about = document.createElement('p');
    about.className = 'card-note';
    about.append(infoMark('Places this client remembers. It does not join a room.'));
    host.append(about);

    if (!items) {
      const waiting = document.createElement('p');
      waiting.className = 'empty';
      waiting.textContent = ctx.state.trustError ? 'Places could not be loaded.' : 'Still asking which places you trust.';
      host.append(waiting);
      return;
    }
    if (!items.length) {
      const empty = document.createElement('p');
      empty.className = 'empty';
      empty.textContent = 'No places recorded yet.';
      host.append(empty);
      return;
    }
    for (const item of items) {
      const row = document.createElement('div');
      row.className = 'room-row';
      const who = document.createElement('span');
      who.textContent = `${item.name} \u00b7 ${note(item)}`;
      row.append(who);
      if (item.local) row.append(infoMark('A place on this machine stays trusted.'));
      if (item.current) {
        const locked = item.local && item.trusted;
        const on = item.trusted;
        const button = document.createElement('button');
        button.type = 'button';
        button.className = on ? 'quiet' : 'solid';
        button.textContent = on ? 'Stop trusting' : 'Trust';
        button.setAttribute('aria-pressed', on ? 'true' : 'false');
        button.setAttribute('aria-label', `${on ? 'Stop trusting' : 'Trust'} ${item.name}`);
        button.disabled = Boolean(ctx.state.trustBusy) || locked;
        button.addEventListener('click', () => {
          change(ctx, draw, item, !on);
        });
        row.append(button, infoMark('The place you are in can be trusted or stopped.'));
      }
      host.append(row);
    }
  };
  draw();
  load(ctx);
  return { refresh: draw, destroy() {} };
}
