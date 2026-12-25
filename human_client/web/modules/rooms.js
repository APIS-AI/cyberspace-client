import { infoMark } from '/desk/modules/info.js';
import { roomTitle } from '/desk/modules/names.js';

export const id = 'rooms';
export const title = 'Parcels';

function record(room) {
  const data = room && room.metadata && typeof room.metadata === 'object' ? room.metadata : null;
  if (data && data.min_x !== undefined && data.min_x !== null) return data;
  return room || {};
}

function number(value) {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : 0;
}

export function mount(host, ctx) {
  let busy = false;
  let error = '';
  let nodeDraft = '';

  function parseTeleportTarget(raw) {
    const target = String(raw || '').trim();
    if (!target) return null;
    if (/^(https?|wss?):\/\//i.test(target)) {
      return { node_endpoint: target };
    }
    if (/^[a-z0-9.-]+:\d{2,5}(\/.*)?$/i.test(target)) {
      return { node_endpoint: `http://${target}` };
    }
    return { node_name: target };
  }

  function teleportForm() {
    const form = document.createElement('form');
    form.className = 'ask';
    const input = document.createElement('input');
    input.type = 'text';
    input.maxLength = 300;
    input.value = nodeDraft;
    input.placeholder = 'Teleport to node (name or URL)';
    input.setAttribute('aria-label', 'Teleport to node');
    input.disabled = busy || Boolean(ctx.state.roomBusy);
    input.addEventListener('input', () => {
      nodeDraft = input.value;
    });
    const button = document.createElement('button');
    button.type = 'submit';
    button.className = 'quiet';
    button.textContent = busy ? 'Moving…' : 'Teleport';
    button.disabled = busy || Boolean(ctx.state.roomBusy);
    form.append(input, button, infoMark('Teleport to another public node by its registered name or URL.'));
    form.addEventListener('submit', (event) => {
      event.preventDefault();
      if (busy) return;
      const targetPayload = parseTeleportTarget(input.value);
      if (!targetPayload) {
        error = 'Enter a node name or address.';
        draw();
        return;
      }
      busy = true;
      error = '';
      draw();
      const action = typeof ctx.teleportToNode === 'function'
        ? ctx.teleportToNode(targetPayload)
        : ctx.command('teleport', targetPayload);
      action.then(() => {
        nodeDraft = '';
      }).catch((err) => {
        error = (err && err.message) || String(err);
      }).finally(() => {
        busy = false;
        draw();
      });
    });
    return form;
  }

  const draw = () => {
    host.replaceChildren();
    if (error) {
      const problem = document.createElement('p');
      problem.className = 'panel-error';
      problem.textContent = error;
      host.append(problem);
    }
    host.append(teleportForm());
    host.append(createForm());
    const rooms = Array.isArray(ctx.state.rooms) ? ctx.state.rooms : [];
    if (!rooms.length) {
      const empty = document.createElement('p');
      empty.className = 'empty';
      empty.textContent = 'No parcels on this node yet.';
      host.append(empty);
      return;
    }
    for (const room of rooms) host.append(card(room));
  };

  function card(room) {
    const data = record(room);
    const block = document.createElement('section');
    block.className = 'group';
    const here = room.room_id === ctx.state.roomId;
    const row = document.createElement('div');
    row.className = here ? 'room-row here' : 'room-row';
    const name = document.createElement('span');
    const named = roomTitle(room);
    name.textContent = named;
    const actions = document.createElement('span');
    actions.className = 'room-actions';
    const dialog = document.createElement('button');
    dialog.type = 'button';
    dialog.className = 'quiet';
    dialog.textContent = 'Dialog';
    dialog.setAttribute('aria-label', `Open the parcel dialog for ${named}`);
    dialog.addEventListener('click', () => {
      ctx.state.parcelId = room.room_id;
      if (typeof ctx.openPanel === 'function') ctx.openPanel('parcel');
      if (typeof ctx.repaintParcel === 'function') ctx.repaintParcel();
    });
    const join = document.createElement('button');
    join.type = 'button';
    join.textContent = here ? 'Here' : 'Join';
    join.disabled = here || busy || Boolean(ctx.state.roomBusy);
    join.addEventListener('click', () => {
      ctx.enterRoom(room.room_id).catch((err) => {
        ctx.state.placeError = err.message || String(err);
        if (ctx.place && typeof ctx.place.refresh === 'function') ctx.place.refresh();
      });
    });
    actions.append(dialog, join);
    row.append(name, actions);
    block.append(row);

    const place = document.createElement('p');
    place.className = 'member';
    place.textContent = `Footprint \u00b7 ${number(data.min_x)}, ${number(data.min_y)} to ${number(data.max_x)}, ${number(data.max_y)}`;
    block.append(place);
    return block;
  }

  function createForm() {
    const form = document.createElement('form');
    form.className = 'ask';
    const input = document.createElement('input');
    input.type = 'text';
    input.maxLength = 80;
    input.placeholder = 'Parcel name';
    input.setAttribute('aria-label', 'Parcel name');
    input.disabled = busy;
    const button = document.createElement('button');
    button.type = 'submit';
    button.className = 'solid';
    button.textContent = 'Create';
    button.disabled = busy;
    form.append(input, button, infoMark('A parcel is a column of land. Its edge does not stop you unless the parcel is private. Creating one does not join it. Public stays. Dialog opens that parcel in its own window.'));
    form.addEventListener('submit', (event) => {
      event.preventDefault();
      if (busy) return;
      const title = input.value.trim();
      if (!title) {
        error = 'A parcel needs a name.';
        draw();
        return;
      }
      if (title === 'Public' || title === 'Main') {
        error = 'Public already stands.';
        draw();
        return;
      }
      busy = true;
      error = '';
      draw();
      ctx.command('create_room', { title, purpose: 'chat' }).then(async () => {
        if (typeof ctx.refreshParcels === 'function') await ctx.refreshParcels();
      }).catch((err) => {
        error = err.message || String(err);
      }).finally(() => {
        busy = false;
        draw();
      });
    });
    return form;
  }

  draw();
  return { refresh: draw, destroy() {} };
}
