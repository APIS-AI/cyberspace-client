import { infoMark } from '/desk/modules/info.js';

export const id = 'artifacts';
export const title = 'Room artifacts';

let rezzed = null;
let onParcel = false;
let epoch = 0;
let ticket = 0;
let actionError = false;
const edits = new Map();
const readings = new Map();
const grantDrafts = new Map();
const shownGrants = new Map();
const createDraft = { kind: 'identity', subject: '' };

export function reset() {
  epoch += 1;
  ticket += 1;
  rezzed = null;
  onParcel = false;
  actionError = false;
  edits.clear();
  readings.clear();
  grantDrafts.clear();
  shownGrants.clear();
  createDraft.kind = 'identity';
  createDraft.subject = '';
}

function text(value) {
  return String(value == null ? '' : value).trim();
}

function dropAbsent(live) {
  for (const id of readings.keys()) {
    if (!live.has(id)) readings.delete(id);
  }
  for (const id of grantDrafts.keys()) {
    if (!live.has(id)) grantDrafts.delete(id);
  }
  for (const id of shownGrants.keys()) {
    if (id && !live.has(id)) shownGrants.delete(id);
  }
}

function parcelOf(ctx) {
  const parcel = ctx.state.chatPolicy && ctx.state.chatPolicy.parcel;
  return text(parcel && parcel.parcel_id);
}

function rezzedName(item) {
  return text(item && item.title) || text(item && item.artifact_kind) || 'An artifact';
}

function pointFrom(draft) {
  if (!draft || draft.x === '' || draft.y === '' || draft.z === '') return null;
  const x = Number(draft.x);
  const y = Number(draft.y);
  const z = Number(draft.z);
  if (![x, y, z].every((value) => Number.isFinite(value))) return null;
  return { x, y, z };
}

function finiteText(value) {
  const number = Number(value);
  return Number.isFinite(number) ? String(number) : '';
}

function storedPoint(item) {
  const location = item && item.location;
  if (!location) return null;
  const x = Number(location.x);
  const y = Number(location.y);
  const z = Number(location.z);
  if (![x, y, z].every((value) => Number.isFinite(value))) return null;
  return { x, y, z };
}

function poseOf(item) {
  const point = storedPoint(item);
  const rotation = item && item.rotation;
  return {
    x: point ? String(point.x) : '',
    y: point ? String(point.y) : '',
    z: point ? String(point.z) : '',
    turn: rotation ? finiteText(rotation.z) : '',
  };
}

function editDraft(artifactId, item) {
  if (!edits.has(artifactId)) edits.set(artifactId, poseOf(item));
  return edits.get(artifactId);
}

function readAxes(fields) {
  const typed = { x: '', y: '', z: '', turn: '' };
  for (const input of fields) typed[input.dataset.axis] = input.value;
  return typed;
}

function readingText(record) {
  const title = text(record && record.title);
  const kind = text(record && record.artifact_kind);
  const storedPath = text(record && record.path);
  const hash = text(record && record.content_hash);
  const maker = text(record && record.created_by_identity_id);
  if (!title && !kind && !storedPath && !hash && !maker) return 'The reading came back empty.';
  const name = title || 'This artifact';
  const what = kind || 'artifact';
  const article = /^[aeiou]/i.test(what) ? 'an' : 'a';
  const parts = [storedPath ? `${name} is ${article} ${what} at ${storedPath}.` : `${name} is ${article} ${what}.`];
  if (hash) parts.push(`The content hash is ${hash}.`);
  if (maker) parts.push(`Made by ${maker}.`);
  return parts.join(' ');
}

function button(label, aria, busy, onClick) {
  const control = document.createElement('button');
  control.type = 'button';
  control.className = 'quiet';
  control.textContent = label;
  control.setAttribute('aria-label', aria);
  control.disabled = busy;
  control.addEventListener('click', onClick);
  return control;
}

function grantDraft(artifactId) {
  if (!grantDrafts.has(artifactId)) {
    grantDrafts.set(artifactId, { action: 'read', kind: 'identity', subject: '' });
  }
  return grantDrafts.get(artifactId);
}

function grantKey(record) {
  return [
    text(record && record.action),
    text(record && record.subject_kind),
    text(record && record.subject_id),
    text(record && record.artifact_id),
  ].join('\0');
}

function rememberGrant(record) {
  const id = text(record && record.artifact_id);
  const rows = (shownGrants.get(id) || []).filter((item) => grantKey(item) !== grantKey(record));
  rows.push(record);
  shownGrants.set(id, rows);
}

function forgetGrant(record) {
  const id = text(record && record.artifact_id);
  shownGrants.set(id, (shownGrants.get(id) || []).filter((item) => grantKey(item) !== grantKey(record)));
}

function replaceEveryGrant(grants) {
  shownGrants.clear();
  for (const record of grants) rememberGrant(record);
}

function grantRecord(result) {
  if (result && result.grant && typeof result.grant === 'object') return result.grant;
  return result;
}

function grantText(record) {
  const action = text(record && record.action);
  const who = text(record && record.subject_id);
  const kind = text(record && record.subject_kind) === 'group' ? 'group' : 'person';
  const artifactId = text(record && record.artifact_id);
  if (!action && !who) return 'The grant came back empty.';
  const named = `${action || 'A grant'} for ${kind} ${who || 'someone'}`;
  return artifactId ? `${named} on ${artifactId}.` : `${named}.`;
}

function choice(aria, value, options, busy, onChange) {
  const select = document.createElement('select');
  select.setAttribute('aria-label', aria);
  for (const [optionValue, label] of options) {
    const option = document.createElement('option');
    option.value = optionValue;
    option.textContent = label;
    select.append(option);
  }
  select.value = value;
  select.disabled = busy;
  select.addEventListener('change', onChange);
  return select;
}

const GRANT_ACTIONS = [
  ['read', 'Read'],
  ['edit', 'Edit'],
  ['take', 'Take'],
  ['copy', 'Copy'],
  ['delete', 'Delete'],
];
const GRANT_KINDS = [
  ['identity', 'Person'],
  ['group', 'Group'],
];

function grantRows(host, ctx, artifactId, name) {
  for (const record of shownGrants.get(artifactId) || []) {
    const shown = document.createElement('p');
    shown.className = 'card-note';
    shown.textContent = grantText(record);
    host.append(shown);
    const action = text(record && record.action);
    const who = text(record && record.subject_id);
    const label = artifactId
      ? `Revoke ${action} for ${who} on the ${name}`
      : `Revoke ${action} for ${who}`;
    host.append(button('Revoke', label, Boolean(ctx.state.artifactsBusy), () => {
      const body = {
        action: record.action,
        subject_kind: record.subject_kind,
        subject_id: record.subject_id,
      };
      if (artifactId) body.artifact_id = artifactId;
      run(ctx, () => ctx.command('revoke', body).then((result) => {
        forgetGrant(record);
        return result;
      }));
    }));
  }
}

function grantControl(host, ctx, item) {
  const artifactId = text(item && item.artifact_id);
  const name = rezzedName(item);
  if (!artifactId) return;
  const draft = grantDraft(artifactId);
  const form = document.createElement('form');
  form.className = 'ask grant';
  const busy = Boolean(ctx.state.artifactsBusy);
  const action = choice(`Action for the ${name}`, draft.action, GRANT_ACTIONS, busy, () => {
    draft.action = action.value;
  });
  const kind = choice(`Who for the ${name}`, draft.kind, GRANT_KINDS, busy, () => {
    draft.kind = kind.value;
  });
  const subject = document.createElement('input');
  subject.type = 'text';
  subject.value = draft.subject;
  subject.setAttribute('aria-label', `Person or group for the ${name}`);
  subject.disabled = busy;
  subject.addEventListener('input', () => {
    draft.subject = subject.value;
  });
  form.addEventListener('submit', (event) => event.preventDefault());
  form.append(
    action,
    kind,
    subject,
    button('Grant', `Grant on the ${name}`, busy, () => {
      const who = text(draft.subject);
      if (!who) {
        showError(ctx, 'Name the person or the group.');
        return;
      }
      run(ctx, () => ctx.command('grant', {
        artifact_id: artifactId,
        action: draft.action,
        subject_kind: draft.kind,
        subject_id: who,
      }).then((result) => {
        const record = grantRecord(result);
        if (record && (record.action || record.subject_id)) rememberGrant(record);
        return result;
      }));
    }),
    button('Grants', `Grants for the ${name}`, busy, () => {
      run(ctx, () => ctx.command('grants', { artifact_id: artifactId }).then((result) => {
        const grants = Array.isArray(result && result.grants) ? result.grants : [];
        shownGrants.set(artifactId, grants.filter((entry) => text(entry && entry.artifact_id) === artifactId));
        return result;
      }));
    }),
    infoMark('Grant gives one action to one person or one group. The node owner grants it. Read, edit, take, copy, and delete name one. Granting again keeps the same grant. Revoke removes it. A missing grant stays missing.'),
  );
  host.append(form);
  grantRows(host, ctx, artifactId, name);
}

function createGrantControl(host, ctx) {
  const form = document.createElement('form');
  form.className = 'ask grant';
  const busy = Boolean(ctx.state.artifactsBusy);
  const kind = choice('Who may create', createDraft.kind, GRANT_KINDS, busy, () => {
    createDraft.kind = kind.value;
  });
  const subject = document.createElement('input');
  subject.type = 'text';
  subject.value = createDraft.subject;
  subject.setAttribute('aria-label', 'Person or group who may create');
  subject.disabled = busy;
  subject.addEventListener('input', () => {
    createDraft.subject = subject.value;
  });
  form.addEventListener('submit', (event) => event.preventDefault());
  form.append(
    kind,
    subject,
    button('Grant create', 'Grant create', busy, () => {
      const who = text(createDraft.subject);
      if (!who) {
        showError(ctx, 'Name the person or the group.');
        return;
      }
      run(ctx, () => ctx.command('grant', {
        action: 'create',
        subject_kind: createDraft.kind,
        subject_id: who,
      }).then((result) => {
        const record = grantRecord(result);
        if (record && (record.action || record.subject_id)) rememberGrant(record);
        return result;
      }));
    }),
    button('All grants', 'All grants', busy, () => {
      run(ctx, () => ctx.command('grants', {}).then((result) => {
        replaceEveryGrant(Array.isArray(result && result.grants) ? result.grants : []);
        return result;
      }));
    }),
    infoMark('Create names no artifact. The node owner grants it. Revoke removes it. A missing grant stays missing.'),
  );
  host.append(form);
  grantRows(host, ctx, '', '');
}

function editControl(host, ctx, item) {
  const artifactId = text(item && item.artifact_id);
  const name = rezzedName(item);
  if (!artifactId) return;
  const form = document.createElement('form');
  form.className = 'ask pose';
  const draft = editDraft(artifactId, item);
  const fields = [
    ['x', 'x in meters'],
    ['y', 'y in meters'],
    ['z', 'z in meters'],
    ['turn', 'turn in degrees'],
  ].map(([key, label]) => {
    const input = document.createElement('input');
    input.type = 'number';
    input.step = 'any';
    input.placeholder = label;
    input.dataset.axis = key;
    input.setAttribute('aria-label', `${label} for the ${name}`);
    input.value = draft[key];
    input.disabled = Boolean(ctx.state.artifactsBusy);
    input.addEventListener('input', () => {
      const next = editDraft(artifactId, item);
      next[key] = input.value;
      edits.set(artifactId, next);
    });
    return input;
  });
  const remember = () => {
    const typed = readAxes(fields);
    edits.set(artifactId, typed);
    return typed;
  };
  const move = button('Move', `Move the ${name}`, Boolean(ctx.state.artifactsBusy), () => {
    const typed = remember();
    const point = pointFrom(typed);
    if (!point) {
      showError(ctx, 'Name x, y, and z.');
      return;
    }
    run(ctx, () => ctx.command('edit', {
      artifact_id: artifactId,
      x: point.x,
      y: point.y,
      z: point.z,
    }).then((result) => {
      edits.delete(artifactId);
      return result;
    }));
  });
  const turn = button('Turn', `Turn the ${name}`, Boolean(ctx.state.artifactsBusy), () => {
    const typed = remember();
    const raw = String(typed.turn == null ? '' : typed.turn).trim();
    const degrees = Number(raw);
    if (raw === '' || !Number.isFinite(degrees)) {
      showError(ctx, 'Name the turn in degrees.');
      return;
    }
    const body = { artifact_id: artifactId, rotation_z: degrees };
    if (!storedPoint(item)) {
      const point = pointFrom(typed);
      if (!point) {
        showError(ctx, 'Name a location.');
        return;
      }
      body.x = point.x;
      body.y = point.y;
      body.z = point.z;
    }
    run(ctx, () => ctx.command('edit', body).then((result) => {
      edits.delete(artifactId);
      return result;
    }));
  });
  form.addEventListener('submit', (event) => event.preventDefault());
  form.append(
    ...fields,
    move,
    infoMark('Move sends x, y, and z in meters together. A location is x, y, and z together.'),
    turn,
    infoMark('Turn is degrees around z and keeps the stored point. Name a location before a turn. Name a location before a turn when there is none. x, y, and z are meters.'),
  );
  host.append(form);
}

function roomOf(ctx) {
  return text(ctx.state.roomId);
}

function showError(ctx, message) {
  ctx.state.artifactsError = message;
  actionError = true;
  paint(ctx);
}

function paint(ctx) {
  if (typeof ctx.repaintArtifacts === 'function') ctx.repaintArtifacts();
}

function run(ctx, work) {
  if (ctx.state.artifactsBusy) return;
  ctx.state.artifactsBusy = true;
  ctx.state.artifactsError = '';
  actionError = false;
  paint(ctx);
  Promise.resolve()
    .then(work)
    .catch((err) => {
      ctx.state.artifactsError = err && err.message ? err.message : String(err);
      actionError = true;
    })
    .finally(() => {
      ctx.state.artifactsBusy = false;
      load(ctx, { keepError: Boolean(ctx.state.artifactsError) });
      if (typeof ctx.reloadInventory === 'function') ctx.reloadInventory();
    });
}

export async function load(ctx, options = {}) {
  if (!ctx) return;
  const mine = ++ticket;
  const generation = epoch;
  const parcelKey = parcelOf(ctx) || roomOf(ctx);
  let failed = '';
  let nextRezzed = null;
  let landed = false;
  if (!parcelKey) {
    nextRezzed = [];
  } else {
    try {
      const listed = await ctx.command('rezzed', { parcel_id: parcelKey });
      if (mine !== ticket || generation !== epoch) return;
      nextRezzed = Array.isArray(listed && listed.items) ? listed.items : [];
      landed = true;
    } catch (err) {
      const code = err && err.detail && err.detail.code;
      if (code === 'parcel_not_found' || code === 'invalid_parcel_id') {
        nextRezzed = [];
      } else {
        failed = err && err.message ? err.message : String(err);
      }
    }
  }
  if (mine !== ticket || generation !== epoch) return;
  onParcel = landed;
  if (nextRezzed) {
    rezzed = nextRezzed;
    ctx.state.rezzed = rezzed;
    const live = new Set(rezzed.map((item) => text(item && item.artifact_id)));
    dropAbsent(live);
  }
  if (failed) {
    if (!ctx.state.artifactsError) ctx.state.artifactsError = failed;
  } else if (!options.keepError && !actionError) {
    ctx.state.artifactsError = '';
  }
  paint(ctx);
  if (ctx.place && typeof ctx.place.refresh === 'function') ctx.place.refresh();
}

function row(name) {
  const line = document.createElement('div');
  line.className = 'room-row';
  const who = document.createElement('span');
  who.textContent = name;
  line.append(who);
  return line;
}

export function mount(host, ctx) {
  const draw = () => {
    host.replaceChildren();
    const error = document.createElement('p');
    error.className = 'panel-error';
    error.textContent = ctx.state.artifactsError || '';
    error.hidden = !ctx.state.artifactsError;
    host.append(error);

    const here = document.createElement('p');
    here.className = 'card-note';
    here.textContent = 'In this room';
    here.append(infoMark('What is rezzed shows here, as a room artifact. It is not in inventory. It does not join a room.'));
    host.append(here);
    const room = roomOf(ctx);
    if (rezzed === null && !ctx.state.artifactsError) {
      const waiting = document.createElement('p');
      waiting.className = 'empty';
      waiting.textContent = 'Still reading.';
      host.append(waiting);
    } else if (!room && !onParcel) {
      const waiting = document.createElement('p');
      waiting.className = 'empty';
      waiting.textContent = 'Choose a room.';
      waiting.append(infoMark('Stand on a parcel to see what is rezzed.'));
      host.append(waiting);
    } else if (!onParcel) {
      const waiting = document.createElement('p');
      waiting.className = 'empty';
      waiting.textContent = 'This room has no land.';
      waiting.append(infoMark('Stand on a parcel to see what is rezzed.'));
      host.append(waiting);
    } else if (!Array.isArray(rezzed)) {
      const waiting = document.createElement('p');
      waiting.className = 'empty';
      waiting.textContent = 'The room artifacts could not be read.';
      host.append(waiting);
    } else if (!rezzed.length) {
      const empty = document.createElement('p');
      empty.className = 'empty';
      empty.textContent = 'Nothing is rezzed in this room.';
      host.append(empty);
    } else {
      for (const item of rezzed) {
        const name = rezzedName(item);
        const line = row(name);
        const artifactId = text(item && item.artifact_id);
        if (artifactId) {
          line.append(button('Take', `Take the ${name}`, Boolean(ctx.state.artifactsBusy), () => {
            run(ctx, () => ctx.command('take', { artifact_id: artifactId }));
          }));
          if (item && item.copyable === true) {
            line.append(button('Copy', `Copy the ${name}`, Boolean(ctx.state.artifactsBusy), () => {
              run(ctx, () => ctx.command('copy', { artifact_id: artifactId }));
            }));
          }
          line.append(button('Read', `Read the ${name}`, Boolean(ctx.state.artifactsBusy), () => {
            run(ctx, () => ctx.command('read', { artifact_id: artifactId }).then((result) => {
              const record = result && result.artifact && typeof result.artifact === 'object'
                ? result.artifact
                : result;
              readings.set(artifactId, readingText(record));
              return result;
            }));
          }));
          line.append(button('Lock', `Lock the ${name}`, Boolean(ctx.state.artifactsBusy), () => {
            run(ctx, () => ctx.command('lock', { artifact_id: artifactId }));
          }));
          line.append(button('Unlock', `Unlock the ${name}`, Boolean(ctx.state.artifactsBusy), () => {
            run(ctx, () => ctx.command('unlock', { artifact_id: artifactId }));
          }));
          line.append(button('Delete', `Delete the ${name}`, Boolean(ctx.state.artifactsBusy), () => {
            run(ctx, () => ctx.command('delete', { artifact_id: artifactId }));
          }));
          line.append(infoMark("Take removes one. A room document stays in the room. A copy leaves it, and only when it is copyable. Read shows the record, including the path. It does not take the artifact. A lock does not block a read. Lock holds it for five minutes, and locking again renews it. Unlock releases yours. Someone else's lock stays. Delete removes it. It does not put it in your hands. Deleting needs the delete permission."));
        }
        host.append(line);
        if (artifactId && readings.has(artifactId)) {
          const shown = document.createElement('p');
          shown.className = 'card-note';
          shown.textContent = readings.get(artifactId);
          host.append(shown);
        }
        if (artifactId) {
          editControl(host, ctx, item);
          grantControl(host, ctx, item);
        }
      }
    }

    createGrantControl(host, ctx);
  };
  draw();
  load(ctx);
  return { refresh: draw, destroy() {} };
}
