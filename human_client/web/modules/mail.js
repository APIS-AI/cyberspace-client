import { infoMark } from '/desk/modules/info.js';

export const id = 'mail';
export const title = 'Mail';

let counts = null;
let epoch = 0;
let ticket = 0;

export function reset() {
  epoch += 1;
  ticket += 1;
  counts = null;
}

function countOf(value) {
  const number = Number(value);
  return Number.isFinite(number) ? number : 0;
}

function pendingOf(result) {
  return result && result.pending ? result.pending : {};
}

async function readPending(ctx, roomId) {
  try {
    const result = await ctx.command('pending_counts', roomId ? { room_id: roomId } : {});
    const pending = pendingOf(result);
    return {
      waiting: countOf(pending.pending_total),
      room: roomId ? countOf(pending.pending_matching) : null,
      unconfirmed: false,
    };
  } catch (err) {
    const message = err && err.message ? err.message : String(err);
    if (!roomId || !message.includes('room_visibility_not_confirmed')) throw err;
    const result = await ctx.command('pending_counts', {});
    const pending = pendingOf(result);
    return {
      waiting: countOf(pending.pending_total),
      room: null,
      unconfirmed: true,
    };
  }
}

function roomLine(item) {
  if (item.unconfirmed) return 'This room \u00b7 Not confirmed';
  if (item.room === null) return 'This room \u00b7 Not in a room';
  return `This room \u00b7 ${item.room}`;
}

function paint(ctx) {
  if (typeof ctx.repaintMail === 'function') ctx.repaintMail();
}

export async function load(ctx) {
  if (!ctx) return;
  const mine = ++ticket;
  const generation = epoch;
  const roomId = String(ctx.state.roomId || '').trim();
  let failed = '';
  let next = null;
  try {
    const status = await ctx.command('status');
    const pending = await readPending(ctx, roomId);
    next = {
      inbox: countOf(status && status.inbox_count),
      outbox: countOf(status && status.outbox_count),
      waiting: pending.waiting,
      room: pending.room,
      unconfirmed: pending.unconfirmed,
    };
  } catch (err) {
    failed = err && err.message ? err.message : String(err);
  }
  if (mine !== ticket || generation !== epoch) return;
  if (failed) {
    if (!ctx.state.mailError) ctx.state.mailError = failed;
  } else {
    counts = next;
    ctx.state.mailError = '';
  }
  paint(ctx);
}

export function mount(host, ctx) {
  const draw = () => {
    host.replaceChildren();
    const error = document.createElement('p');
    error.className = 'panel-error';
    error.textContent = ctx.state.mailError || '';
    error.hidden = !ctx.state.mailError;
    host.append(error);
    const about = document.createElement('p');
    about.className = 'card-note';
    about.append(infoMark('The count for this room is included when the room is confirmed. It does not take the mail, and it does not join a room.'));
    host.append(about);

    if (!counts) {
      const waiting = document.createElement('p');
      waiting.className = 'empty';
      waiting.textContent = ctx.state.mailError ? 'The mail could not be counted.' : 'Still counting the mail.';
      host.append(waiting);
      return;
    }

    const lines = [
      `Inbox \u00b7 ${counts.inbox}`,
      `Outbox \u00b7 ${counts.outbox}`,
      `Waiting \u00b7 ${counts.waiting}`,
      roomLine(counts),
    ];
    for (const line of lines) {
      const row = document.createElement('p');
      row.className = 'card-note';
      row.textContent = line;
      host.append(row);
    }
  };
  draw();
  load(ctx);
  return { refresh: draw, destroy() {} };
}
