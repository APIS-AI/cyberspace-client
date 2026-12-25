import { infoMark } from '/desk/modules/info.js';

export const id = 'hear';
export const title = 'Hear';

const RESIDENT = {
  room_messages: 'Room messages',
  positions: 'Where people stand',
};

let items = null;
let epoch = 0;
let ticket = 0;

export function reset() {
  epoch += 1;
  ticket += 1;
  items = null;
}

function titleOf(item) {
  const channel = String(item && item.feature_channel || '').trim();
  if (RESIDENT[channel]) return RESIDENT[channel];
  const named = String(item && item.display_name || '').trim();
  return named || channel || 'A channel';
}

function ordered(list) {
  const rank = { room_messages: 0, positions: 1 };
  return list.slice().sort((a, b) => {
    const left = rank[String(a.feature_channel || '').trim()];
    const right = rank[String(b.feature_channel || '').trim()];
    const ar = left === undefined ? 2 : left;
    const br = right === undefined ? 2 : right;
    if (ar !== br) return ar - br;
    return titleOf(a).localeCompare(titleOf(b));
  });
}

function channels(list) {
  const seen = new Set();
  const next = [];
  for (const item of Array.isArray(list) ? list : []) {
    const channel = String(item && item.feature_channel || '').trim();
    if (!channel || seen.has(channel)) continue;
    seen.add(channel);
    next.push(item);
  }
  return ordered(next);
}

function paint(ctx) {
  if (typeof ctx.repaintHear === 'function') ctx.repaintHear();
}

export async function load(ctx) {
  if (!ctx || ctx.state.hearBusy) return;
  const mine = ++ticket;
  const generation = epoch;
  let failed = '';
  let next = null;
  try {
    const result = await ctx.command('subscriptions');
    next = channels(result && result.items);
  } catch (err) {
    failed = err && err.message ? err.message : String(err);
  }
  if (mine !== ticket || generation !== epoch || ctx.state.hearBusy) return;
  if (failed) {
    if (!ctx.state.hearError) ctx.state.hearError = failed;
  } else {
    items = next;
    ctx.state.hearError = '';
  }
  paint(ctx);
}

function toggle(ctx, draw, item) {
  if (ctx.state.hearBusy) return;
  const channel = String(item.feature_channel || '').trim();
  if (!channel) return;
  const enabled = !item.enabled;
  const mode = String(item.mode || 'default').trim().toLowerCase() || 'default';
  const mine = ++ticket;
  const generation = epoch;
  ctx.state.hearBusy = true;
  ctx.state.hearError = '';
  draw();
  ctx.command('set_subscription', {
    feature_channel: channel,
    enabled,
    mode,
  }).then((result) => {
    if (mine !== ticket || generation !== epoch) return;
    if (result && Array.isArray(result.items)) items = channels(result.items);
  }).catch((err) => {
    if (mine !== ticket || generation !== epoch) return;
    ctx.state.hearError = err && err.message ? err.message : String(err);
  }).finally(() => {
    if (mine !== ticket || generation !== epoch) return;
    ctx.state.hearBusy = false;
    paint(ctx);
  });
}

export function mount(host, ctx) {
  const draw = () => {
    host.replaceChildren();
    const error = document.createElement('p');
    error.className = 'panel-error';
    error.textContent = ctx.state.hearError || '';
    error.hidden = !ctx.state.hearError;
    host.append(error);
    const about = document.createElement('p');
    about.className = 'card-note';
    about.append(infoMark('Room messages and where people stand are the room streams. It does not join a room and it does not pull a stream.'));
    host.append(about);

    if (!items) {
      const waiting = document.createElement('p');
      waiting.className = 'empty';
      waiting.textContent = ctx.state.hearError ? 'What you hear could not be loaded.' : 'Still asking what you can hear.';
      host.append(waiting);
      return;
    }
    if (!items.length) {
      const empty = document.createElement('p');
      empty.className = 'empty';
      empty.textContent = 'Nothing to hear on this node.';
      host.append(empty);
      return;
    }
    for (const item of items) {
      const name = titleOf(item);
      const on = Boolean(item.enabled);
      const row = document.createElement('div');
      row.className = 'room-row';
      const who = document.createElement('span');
      who.textContent = `${name} \u00b7 ${on ? 'On' : 'Off'}`;
      const button = document.createElement('button');
      button.type = 'button';
      button.className = on ? 'quiet' : 'solid';
      button.textContent = on ? 'Turn off' : 'Turn on';
      button.setAttribute('aria-pressed', on ? 'true' : 'false');
      button.setAttribute('aria-label', `${on ? 'Turn off' : 'Turn on'} ${name}`);
      button.disabled = Boolean(ctx.state.hearBusy);
      button.addEventListener('click', () => {
        toggle(ctx, draw, item);
      });
      row.append(who, button);
      host.append(row);
    }
  };
  draw();
  load(ctx);
  return { refresh: draw, destroy() {} };
}
