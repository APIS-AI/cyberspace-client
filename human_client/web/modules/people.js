import { infoMark } from '/desk/modules/info.js';
import { addPortrait, personName, portraitSrc } from '/desk/modules/names.js';

export const id = 'people';
export const title = 'People';

let draft = null;

function text(value) {
  return String(value || '').trim();
}

function teleportOffers(ctx) {
  return Array.isArray(ctx.state.teleportOffers) ? ctx.state.teleportOffers : [];
}

function offerWhere(item) {
  const payload = item && item.payload && typeof item.payload === 'object' ? item.payload : null;
  const landmark = payload && payload.landmark && typeof payload.landmark === 'object'
    ? payload.landmark
    : payload;
  if (!landmark) return '';
  const room = text(landmark.room_title || landmark.room_id);
  const node = text(landmark.node_name);
  return [node, room].filter(Boolean).join(' / ');
}

function act(ctx, draw, work) {
  if (ctx.state.peopleBusy) return;
  ctx.state.peopleBusy = true;
  ctx.state.peopleError = '';
  draw();
  Promise.resolve()
    .then(work)
    .catch((err) => {
      ctx.state.peopleError = err && err.message ? err.message : String(err);
    })
    .finally(() => {
      ctx.state.peopleBusy = false;
      draw();
    });
}

function drawOffers(host, ctx, draw) {
  const waiting = teleportOffers(ctx);
  if (!waiting.length) return;
  for (const item of waiting) {
    const name = personName(item);
    const where = offerWhere(item);
    const row = document.createElement('div');
    row.className = 'room-row';
    const who = document.createElement('span');
    who.textContent = where ? `${name} offers ${where}` : `${name} offers a teleport`;
    const actions = document.createElement('span');
    actions.className = 'plugin-actions';
    const accept = document.createElement('button');
    accept.type = 'button';
    accept.className = 'solid';
    accept.textContent = 'Accept';
    accept.setAttribute('aria-label', `Accept teleport from ${name}`);
    accept.disabled = Boolean(ctx.state.peopleBusy);
    accept.addEventListener('click', () => {
      const requestId = text(item.request_id);
      if (!requestId) return;
      act(ctx, draw, async () => {
        const result = await ctx.command('accept_request', {
          request_id: requestId,
          auto_expand_contextgate: false,
        });
        const place = result && result.place && typeof result.place === 'object' ? result.place : null;
        const landed = text(place && place.room_id);
        if (landed) {
          ctx.state.roomId = landed;
          if (typeof ctx.paintRoom === 'function') ctx.paintRoom();
        }
        if (typeof ctx.refreshPlace === 'function') await ctx.refreshPlace();
        if (typeof ctx.refreshSocial === 'function') await ctx.refreshSocial();
      });
    });
    const decline = document.createElement('button');
    decline.type = 'button';
    decline.className = 'quiet';
    decline.textContent = 'Decline';
    decline.setAttribute('aria-label', `Decline teleport from ${name}`);
    decline.disabled = Boolean(ctx.state.peopleBusy);
    decline.addEventListener('click', () => {
      const requestId = text(item.request_id);
      if (!requestId) return;
      act(ctx, draw, async () => {
        await ctx.command('decline_request', {
          request_id: requestId,
          auto_expand_contextgate: false,
        });
        if (typeof ctx.refreshSocial === 'function') await ctx.refreshSocial();
      });
    });
    actions.append(accept, decline, infoMark('A teleport offer can be accepted or declined.'));
    row.append(who, actions);
    host.append(row);
  }
}

const moderationActions = [
  ['mute', 'speak', 'Mute', 'Unmute'],
  ['freeze', 'move', 'Freeze', 'Unfreeze'],
  ['kick', null, 'Kick'],
  ['ban', 'join', 'Ban', 'Unban'],
];

function addModeration(row, ctx, draw, identity, participant, name, denied) {
  const room = ctx.state.roomId;
  const powers = ctx.moderation?.() || {};
  if (!identity || identity === ctx.state.session?.identity_id) return;
  const controls = document.createElement('div');
  controls.className = 'resident-controls';
  for (const [power, key, apply, restore] of moderationActions) {
    const restricted = Boolean(key && denied.get(identity)?.has(key));
    if (powers[power] !== true || (!participant && !restricted)) continue;
    const label = restricted ? restore : apply;
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = label;
    button.setAttribute('aria-label', label + ' ' + name);
    button.disabled = Boolean(ctx.state.peopleBusy);
    button.className = restricted ? 'restore' : power;
    button.onclick = () => {
      if (ctx.state.roomId !== room || ctx.moderation?.()?.[power] !== true) return;
      if (!restricted && (power === 'kick' || power === 'ban') &&
          !confirm(label + ' ' + name + ' from this room?')) return;
      act(ctx, draw, async () => {
        const base = {room_id: room, reason: restricted ? '' : 'manual_' + power};
        if (power === 'kick') {
          await ctx.command('kick_room_participant', {...base, target_participant_id: participant});
        } else if (power === 'ban' && !restricted) {
          await ctx.command('ban_room_identity', {
            ...base, target_identity_id: identity, target_participant_id: participant,
          });
        } else {
          await ctx.command('set_room_policy_rule', {
            ...base, action_key: key, target_kind: 'identity', target_ref: identity,
            access_mode: restricted ? 'inherit' : 'deny',
          });
        }
        if (ctx.state.roomId === room) await ctx.refreshPlace();
      });
    };
    controls.append(button);
  }
  if (controls.childElementCount) {
    row.classList.add('moderated-person');
    row.append(controls);
  }
}

export function mount(host, ctx) {
  const draw = () => {
    host.replaceChildren();
    drawOffers(host, ctx, draw);
    if (!ctx.state.roomId) {
      const empty = document.createElement('p');
      empty.className = 'empty';
      empty.textContent = 'Choose a room.';
      empty.append(infoMark('Join a room to see who is in it. Joining a room is the step that puts you in it.'));
      host.append(empty);
      return;
    }
    const policy = ctx.state.statusPolicy;
    const off = Boolean(policy && policy.enabled === false);
    if (off) {
      const note = document.createElement('p');
      note.className = 'card-note';
      note.textContent = 'Status lines are off on this node.';
      note.append(infoMark('Status lines can be off on this node.'));
      host.append(note);
    }
    const form = document.createElement('form');
    form.className = 'ask';
    const input = document.createElement('input');
    input.type = 'text';
    input.maxLength = 32;
    input.autocomplete = 'off';
    input.placeholder = 'Status';
    input.setAttribute('aria-label', 'Status line');
    input.disabled = Boolean(ctx.state.peopleBusy) || off;
    const current = policy && typeof policy.text === 'string' ? policy.text : '';
    input.value = draft !== null ? draft : current;
    input.addEventListener('input', () => {
      draft = input.value;
    });
    const save = document.createElement('button');
    save.type = 'submit';
    save.className = 'quiet';
    save.textContent = 'Set status';
    save.disabled = input.disabled;
    form.addEventListener('submit', (event) => {
      event.preventDefault();
      if (off || ctx.state.peopleBusy) return;
      const statusText = input.value;
      ctx.state.peopleBusy = true;
      ctx.state.peopleError = '';
      draw();
      ctx.command('set_status', { text: statusText }).then((result) => {
        draft = null;
        if (result && typeof result.enabled === 'boolean') ctx.state.statusPolicy = result;
      }).catch((err) => {
        ctx.state.peopleError = err && err.message ? err.message : String(err);
      }).finally(() => {
        ctx.state.peopleBusy = false;
        if (typeof ctx.refreshPlace === 'function') ctx.refreshPlace().catch(() => draw());
        else draw();
      });
    });
    const roomLine = 'Shown in this room, under your name.';
    const parcelLine = 'Shown in this parcel, under your name.';
    const sameRoom = Boolean(policy && policy.visible === 'same_room');
    form.append(input, save, infoMark(sameRoom ? `${roomLine} Only in this room when the node says so.` : parcelLine));
    host.append(form);
    if (ctx.state.peopleError) {
      const problem = document.createElement('p');
      problem.className = 'panel-error';
      problem.textContent = ctx.state.peopleError;
      host.append(problem);
    }
    if (ctx.state.moderationErrorNote) {
      const note = document.createElement('p');
      note.className = 'card-note';
      note.textContent = ctx.state.moderationErrorNote;
      host.append(note);
    }
    const snapshot = ctx.state.snapshot || {};
    const people = Array.isArray(snapshot.participants) ? snapshot.participants : [];
    const floorPeople = ctx.state.floor && Array.isArray(ctx.state.floor.participants)
      ? ctx.state.floor.participants
      : [];
    const lines = new Map();
    for (const person of floorPeople) {
      const id = person && typeof person.participant_id === 'string' ? person.participant_id : '';
      const status = person && typeof person.status === 'string' ? person.status.trim() : '';
      if (id && status) lines.set(id, status);
    }
    const session = ctx.state.session || {};
    const isSelf = person => person && (
      (session.identity_id && person.identity_id === session.identity_id) ||
      (session.participant_id && person.participant_id === session.participant_id)
    );
    const residents = people.filter(person => person?.participant_id && !isSelf(person));
    const self = people.find(isSelf);
    if (self || session.identity_id) {
      residents.unshift({
        ...session, ...self,
        identity_id: session.identity_id || self?.identity_id,
        display_name: session.authoritative_display_name || session.public_display_name ||
          self?.display_name || session.authoritative_display_name_cached ||
          session.public_display_name_cached || session.display_name || session.canonical_name_display,
      });
    }
    const denied = new Map();
    for (const rule of snapshot.policies || []) {
      if (rule.target_kind !== 'identity' || rule.access_mode !== 'deny') continue;
      if (!denied.has(rule.target_ref)) denied.set(rule.target_ref, new Set());
      denied.get(rule.target_ref).add(rule.action_key);
    }
    if (!residents.length) {
      const empty = document.createElement('p');
      empty.className = 'empty';
      empty.textContent = 'No one else is listed in this room.';
      host.append(empty);
    } else {
      for (const person of residents) {
        const identityId = text(person.identity_id);
        const name = personName(person);
        const row = document.createElement('div');
        row.className = 'room-row';
        const who = document.createElement(identityId ? 'button' : 'span');
        who.className = 'person';
        if (identityId) {
          who.type = 'button';
          who.setAttribute('aria-label', `Open the profile for ${name}`);
          who.addEventListener('click', () => {
            if (typeof ctx.showProfile === 'function') ctx.showProfile(identityId, name);
          });
        }
        const status = lines.get(person.participant_id);
        const label = document.createElement('span');
        label.className = 'person-label';
        const fullName = document.createElement('span');
        fullName.className = 'person-name';
        fullName.textContent = name;
        label.append(fullName);
        who.append(label);
        if (status) {
          const line = document.createElement('span');
          line.className = 'person-status';
          line.textContent = status;
          label.append(line);
        }
        addPortrait(who, portraitSrc(ctx.state && ctx.state.registryEndpoint, person.portrait_url));
        row.append(who);
        addModeration(row, ctx, draw, identityId, person.participant_id, name, denied);
        host.append(row);
      }
    }
    const present = new Set(people.map(person => person?.identity_id));
    for (const identity of denied.keys()) {
      if (present.has(identity)) continue;
      const row = document.createElement('div');
      row.className = 'room-row';
      row.textContent = 'Away · ' + identity;
      addModeration(row, ctx, draw, identity, null, identity, denied);
      if (row.childElementCount) host.append(row);
    }
  };
  draw();
  return { refresh: draw, destroy() {} };
}
