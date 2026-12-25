import { infoMark } from '/desk/modules/info.js';
import { roomTitle } from '/desk/modules/names.js';

export const id = 'parcel';
export const title = 'Parcel';

const FIELDS = ['min_x', 'max_x', 'min_y', 'max_y'];

function record(room) {
  const data = room && room.metadata && typeof room.metadata === 'object' ? room.metadata : null;
  if (data && data.min_x !== undefined && data.min_x !== null) return data;
  return room || {};
}

function number(value) {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : 0;
}

function rented(data) {
  const status = String(data.rental_status || '').trim().toLowerCase();
  return status === 'active' || status === 'rented';
}

function wallsLocked(data) {
  const value = data.walls_locked;
  if (value === true || value === 1) return true;
  const text = String(value || '').trim().toLowerCase();
  return text === 'true' || text === '1';
}

function kept(room) {
  const title = String(room.title || '').trim();
  const kind = String(room.metadata && room.metadata.system_room_kind || '').trim().toLowerCase();
  return kind === 'public' || title === 'Main' || title === 'Public';
}

function edge(input) {
  const value = Number(input.value);
  if (!Number.isFinite(value)) throw new Error('Each edge needs a number.');
  return value;
}

function wholeNumber(value) {
  const text = String(value ?? '').trim();
  if (!text) return null;
  if (!/^\d+$/.test(text)) return Number.NaN;
  return Number(text);
}

function nodeLink(ctx) {
  const record = ctx.state && ctx.state.nodeRecord && typeof ctx.state.nodeRecord === 'object'
    ? ctx.state.nodeRecord
    : null;
  const seen = String(ctx.state && ctx.state.session && ctx.state.session.seen_node_id || '').trim();
  const same = record && (!seen || String(record.node_id || '').trim() === seen);
  const node = same ? record : (seen ? { node_id: seen } : record);
  if (!node || !String(node.node_id || seen || '').trim()) return null;
  const about = node.about && typeof node.about === 'object' ? node.about : null;
  const name = String(node.display_name || (about && about.display_name) || '').trim() || 'This node';
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'person';
  button.textContent = `On ${name}`;
  button.setAttribute('aria-label', `Open the profile for ${name}`);
  button.addEventListener('click', () => {
    if (typeof ctx.showNode === 'function') ctx.showNode(node);
  });
  return button;
}

export function mount(host, ctx) {
  let busy = false;
  let error = '';

  const draw = () => {
    host.replaceChildren();
    const about = document.createElement('p');
    about.className = 'card-note';
    about.append(infoMark('This dialog is the parcel you pick. The window list below opens and closes it. The bottom window list toggles it. It does not join a room. A rent lock or locked walls hold the boundary and keep the parcel. Public stays. Removing one sends anyone standing in it out. It does not change the height.'));
    host.append(about);
    if (error) {
      const problem = document.createElement('p');
      problem.className = 'panel-error';
      problem.textContent = error;
      host.append(problem);
    }
    const choice = chosen();
    if (choice.missing) {
      const gone = document.createElement('p');
      gone.className = 'empty';
      gone.textContent = 'That parcel is gone.';
      host.append(gone);
    } else if (!choice.room) {
      const empty = document.createElement('p');
      empty.className = 'empty';
      empty.textContent = 'Choose a parcel.';
      empty.append(infoMark('Pick a parcel from Parcels, or stand in one and open this window.'));
      host.append(empty);
    } else {
      host.append(sheet(choice.room));
    }
    if (showChat(choice.room)) host.append(chatControls());
  };

  function chosen() {
    const rooms = Array.isArray(ctx.state.rooms) ? ctx.state.rooms : [];
    const picked = String(ctx.state.parcelId || '').trim();
    const current = String(ctx.state.roomId || '').trim();
    const id = picked || current;
    const room = id ? rooms.find((item) => item && item.room_id === id) || null : null;
    return { picked, room, missing: Boolean(picked && !room) };
  }

  function showChat(room) {
    const parcel = ctx.state.chatPolicy && ctx.state.chatPolicy.parcel;
    if (!parcel) return false;
    if (!room) return true;
    return room.room_id === ctx.state.roomId;
  }

  function sheet(room) {
    const data = record(room);
    const held = rented(data);
    const walls = wallsLocked(data);
    const boundsHeld = held || walls;
    const block = document.createElement('section');
    block.className = 'group';
    const name = document.createElement('p');
    name.className = 'member';
    name.textContent = roomTitle(room);
    block.append(name);
    const nodeButton = nodeLink(ctx);
    if (nodeButton) block.append(nodeButton);
    const place = document.createElement('p');
    place.className = 'member';
    place.textContent = `Footprint \u00b7 ${number(data.min_x)}, ${number(data.min_y)} to ${number(data.max_x)}, ${number(data.max_y)}`;
    block.append(place);
    if (held) {
      const lock = document.createElement('p');
      lock.className = 'card-note';
      lock.textContent = 'The rent lock holds this boundary.';
      lock.append(infoMark('A rent lock or locked walls hold the boundary and keep the parcel.'));
      block.append(lock);
    } else if (walls) {
      const lock = document.createElement('p');
      lock.className = 'card-note';
      lock.textContent = 'The walls are locked.';
      lock.append(infoMark('Privacy can still change. A rent lock or locked walls hold the boundary and keep the parcel.'));
      block.append(lock);
    }
    if (!kept(room) && !held && !walls) {
      const remove = document.createElement('button');
      remove.type = 'button';
      remove.className = 'danger';
      remove.textContent = 'Remove';
      const named = roomTitle(room);
      remove.setAttribute('aria-label', `Remove ${named}`);
      remove.disabled = busy;
      remove.addEventListener('click', () => {
        if (busy) return;
        if (!window.confirm(`Remove ${named}?`)) return;
        const roomId = room.room_id;
        busy = true;
        error = '';
        draw();
        ctx.command('delete_room', { room_id: roomId }).then(async () => {
          if (ctx.state.parcelId === roomId) ctx.state.parcelId = null;
          if (ctx.state.roomId === roomId) {
            ctx.state.roomId = null;
            ctx.state.floor = null;
            if (typeof ctx.refreshPlace === 'function') await ctx.refreshPlace();
          }
          if (typeof ctx.refreshParcels === 'function') await ctx.refreshParcels();
        }).catch((err) => {
          error = err.message || String(err);
        }).finally(() => {
          busy = false;
          draw();
        });
      });
      block.append(remove, infoMark('Anyone standing in it leaves. It edits the footprint and privacy, and it can remove a parcel.'));
    }
    const form = document.createElement('form');
    form.className = 'ask';
    const inputs = {};
    for (const field of FIELDS) {
      const input = document.createElement('input');
      input.type = 'number';
      input.step = 'any';
      input.value = String(number(data[field]));
      input.disabled = busy || boundsHeld;
      input.setAttribute('aria-label', `${field} for ${roomTitle(room)}`);
      inputs[field] = input;
      form.append(input);
    }
    const privacy = document.createElement('select');
    privacy.setAttribute('aria-label', `Privacy for ${roomTitle(room)}`);
    privacy.disabled = busy || held;
    for (const [value, label] of [['mixed', 'Public'], ['private', 'Private']]) {
      const option = document.createElement('option');
      option.value = value;
      option.textContent = label;
      privacy.append(option);
    }
    privacy.value = String(data.privacy_mode || '').trim().toLowerCase() === 'private' ? 'private' : 'mixed';
    const save = document.createElement('button');
    save.type = 'submit';
    save.className = 'solid';
    save.textContent = 'Save boundary';
    save.disabled = busy || held;
    form.append(privacy, save, infoMark('It edits the footprint and privacy, and it can remove a parcel.'));
    form.addEventListener('submit', (event) => {
      event.preventDefault();
      if (busy || held) return;
      let payload;
      try {
        payload = { room_id: room.room_id, privacy_mode: privacy.value };
        if (!boundsHeld) {
          for (const field of FIELDS) payload[field] = edge(inputs[field]);
        }
      } catch (err) {
        error = err.message || String(err);
        draw();
        return;
      }
      busy = true;
      error = '';
      draw();
      ctx.command('edit_parcel', payload).then(async () => {
        if (typeof ctx.refreshParcels === 'function') await ctx.refreshParcels();
      }).catch((err) => {
        error = err.message || String(err);
      }).finally(() => {
        busy = false;
        draw();
      });
    });
    block.append(form);
    return block;
  }

  function chatControls() {
    const parcel = ctx.state.chatPolicy && ctx.state.chatPolicy.parcel;
    const block = document.createElement('section');
    block.className = 'group';
    if (parcel.can_set_privacy) {
      const row = document.createElement('div');
      row.className = 'search-tabs';
      for (const item of [
        { key: 'emit_public', label: 'Chat leaves this parcel' },
        { key: 'receive_outside', label: 'Hear other parcels' },
      ]) {
        const button = document.createElement('button');
        button.type = 'button';
        button.textContent = item.label;
        button.setAttribute('aria-pressed', parcel[item.key] ? 'true' : 'false');
        button.addEventListener('click', () => {
          const next = {
            parcel_id: parcel.parcel_id,
            emit_public: item.key === 'emit_public' ? !parcel.emit_public : Boolean(parcel.emit_public),
            receive_outside: item.key === 'receive_outside' ? !parcel.receive_outside : Boolean(parcel.receive_outside),
          };
          ctx.command('set_parcel_chat_privacy', next).then((result) => {
            if (result && result.node) ctx.state.chatPolicy = result;
            error = '';
            draw();
          }).catch((err) => {
            error = err.message || String(err);
            draw();
          });
        });
        row.append(button);
      }
      row.append(infoMark('The owner can set whether chat leaves and whether other parcels are heard.'));
      block.append(row);
    }
    if (parcel.can_set_limits) {
      const limits = document.createElement('form');
      limits.className = 'ask';
      const chars = document.createElement('input');
      chars.type = 'number';
      chars.min = '1';
      chars.placeholder = 'Longest message';
      chars.setAttribute('aria-label', 'Longest message');
      chars.value = parcel.max_chars == null ? '' : String(parcel.max_chars);
      const rate = document.createElement('input');
      rate.type = 'number';
      rate.min = '1';
      rate.placeholder = 'Messages a minute';
      rate.setAttribute('aria-label', 'Messages a minute');
      rate.value = parcel.max_per_minute == null ? '' : String(parcel.max_per_minute);
      const save = document.createElement('button');
      save.type = 'submit';
      save.className = 'quiet';
      save.textContent = 'Parcel chat cap';
      limits.addEventListener('submit', (event) => {
        event.preventDefault();
        const maxChars = wholeNumber(chars.value);
        const maxRate = wholeNumber(rate.value);
        if (Number.isNaN(maxChars) || Number.isNaN(maxRate)) {
          error = 'A chat limit is a whole number.';
          draw();
          return;
        }
        ctx.command('set_parcel_chat_limits', {
          parcel_id: parcel.parcel_id,
          max_chars: maxChars,
          max_per_minute: maxRate,
        }).then((result) => {
          if (result && result.node) ctx.state.chatPolicy = result;
          error = '';
          draw();
        }).catch((err) => {
          error = err.message || String(err);
          draw();
        });
      });
      limits.append(chars, rate, save, infoMark('A renter can set a shorter message and a slower rate.'));
      block.append(limits);
    }
    return block;
  }

  draw();
  return { refresh: draw, destroy() {} };
}
