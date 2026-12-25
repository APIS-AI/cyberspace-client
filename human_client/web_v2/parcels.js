import { roomTitle } from '/desk/modules/names.js';

export const id = 'rooms';
export const title = 'Parcels';
export const category = 'core';
export const defaultOpen = true;
export const description = 'Browse, join, or create parcels on this node.';

function boundsText(room) {
  const data = (room && room.metadata && room.metadata.min_x !== undefined) ? room.metadata : (room || {});
  const nums = [data.min_x, data.min_y, data.max_x, data.max_y].map((v) => Number(v));
  if (nums.some((n) => !Number.isFinite(n))) return '';
  return `${nums[0]}, ${nums[1]} to ${nums[2]}, ${nums[3]}`;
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

  function draw() {
    host.replaceChildren();

    if (error) {
      const p = document.createElement('p');
      p.className = 'panel-error';
      p.textContent = error;
      host.append(p);
    }

    const session = (ctx.state && ctx.state.session) || {};
    const currentNode = String(session.node_display_name || session.seen_node_id || '').trim();
    if (currentNode) {
      const where = document.createElement('p');
      where.className = 'muted small';
      where.textContent = `Current node: ${currentNode}`;
      host.append(where);
    }

    const tpForm = document.createElement('form');
    tpForm.className = 'parcel-create-form';
    const tpInput = document.createElement('input');
    tpInput.type = 'text';
    tpInput.maxLength = 300;
    tpInput.value = nodeDraft;
    tpInput.placeholder = 'Teleport to node (name or http://host:port)…';
    tpInput.setAttribute('aria-label', 'Teleport to node');
    tpInput.disabled = busy || Boolean(ctx.state.roomBusy);
    tpInput.addEventListener('input', () => {
      nodeDraft = tpInput.value;
    });
    const tpBtn = document.createElement('button');
    tpBtn.type = 'submit';
    tpBtn.className = 'btn secondary small';
    tpBtn.textContent = busy ? 'Moving…' : 'Teleport';
    tpBtn.disabled = busy || Boolean(ctx.state.roomBusy);
    tpForm.append(tpInput, tpBtn);
    tpForm.addEventListener('submit', async (event) => {
      event.preventDefault();
      const targetPayload = parseTeleportTarget(tpInput.value);
      if (!targetPayload) {
        error = 'Enter a node name or address (e.g. http://127.0.0.1:9301).';
        draw();
        return;
      }
      busy = true;
      error = '';
      draw();
      try {
        if (typeof ctx.teleportToNode === 'function') {
          await ctx.teleportToNode(targetPayload);
        } else {
          await ctx.command('teleport', targetPayload);
          if (typeof ctx.refreshParcels === 'function') await ctx.refreshParcels();
        }
        nodeDraft = '';
      } catch (err) {
        error = (err && err.message) || 'Could not teleport to that node.';
      } finally {
        busy = false;
        draw();
      }
    });
    host.append(tpForm);

    const form = document.createElement('form');
    form.className = 'parcel-create-form';
    const input = document.createElement('input');
    input.type = 'text';
    input.maxLength = 80;
    input.placeholder = 'New parcel name…';
    input.setAttribute('aria-label', 'New parcel name');
    input.disabled = busy;
    const createBtn = document.createElement('button');
    createBtn.type = 'submit';
    createBtn.className = 'btn primary small';
    createBtn.textContent = busy ? 'Creating…' : 'Create';
    createBtn.disabled = busy;
    form.append(input, createBtn);
    form.addEventListener('submit', async (event) => {
      event.preventDefault();
      const name = input.value.trim();
      if (!name) {
        error = 'Enter a name for the new parcel.';
        draw();
        return;
      }
      if (name === 'Public' || name === 'Main') {
        error = 'Public already exists.';
        draw();
        return;
      }
      busy = true;
      error = '';
      draw();
      try {
        await ctx.command('create_room', { title: name, purpose: 'chat' });
        input.value = '';
        await ctx.refreshParcels();
      } catch (err) {
        error = (err && err.message) || 'Could not create parcel.';
      } finally {
        busy = false;
        draw();
      }
    });
    host.append(form);

    const rooms = Array.isArray(ctx.state.rooms) ? ctx.state.rooms : [];
    if (!rooms.length) {
      const empty = document.createElement('p');
      empty.className = 'muted';
      empty.textContent = 'No parcels on this node yet.';
      host.append(empty);
      return;
    }

    const list = document.createElement('div');
    list.className = 'parcel-list';
    for (const room of rooms) {
      const here = room.room_id === ctx.state.roomId;
      const card = document.createElement('div');
      card.className = here ? 'parcel-card here' : 'parcel-card';

      const info = document.createElement('div');
      info.className = 'parcel-info';
      const name = document.createElement('strong');
      name.textContent = roomTitle(room);
      info.append(name);
      const area = boundsText(room);
      if (area) {
        const sub = document.createElement('span');
        sub.className = 'muted small';
        sub.textContent = area;
        info.append(sub);
      }

      const actions = document.createElement('div');
      actions.className = 'parcel-actions';

      const settingsBtn = document.createElement('button');
      settingsBtn.type = 'button';
      settingsBtn.className = 'btn ghost small';
      settingsBtn.textContent = 'Settings';
      settingsBtn.addEventListener('click', () => {
        ctx.state.parcelId = room.room_id;
        ctx.openPanel('parcel');
        ctx.repaintParcel();
      });

      const joinBtn = document.createElement('button');
      joinBtn.type = 'button';
      joinBtn.className = here ? 'btn secondary small' : 'btn primary small';
      joinBtn.textContent = here ? 'Here' : 'Join';
      joinBtn.disabled = here || busy || Boolean(ctx.state.roomBusy);
      joinBtn.addEventListener('click', () => {
        ctx.enterRoom(room.room_id).catch((err) => {
          error = (err && err.message) || 'Could not join parcel.';
          draw();
        });
      });

      actions.append(settingsBtn, joinBtn);
      card.append(info, actions);
      list.append(card);
    }
    host.append(list);
  }

  draw();
  return { refresh: draw, destroy() {} };
}
