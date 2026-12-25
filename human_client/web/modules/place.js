import { infoMark } from '/desk/modules/info.js';
import { personName } from '/desk/modules/names.js';

const EDIT_KEY = 'room.edit';

let editFor = '';
let editKey = null;
let editLoading = false;
let editTicket = 0;

function text(value) {
  return String(value == null ? '' : value).trim();
}

function mineId(ctx) {
  return text(ctx.state.session && ctx.state.session.identity_id);
}

function flagOn(value) {
  if (value === true || value === 1) return true;
  const word = String(value == null ? '' : value).trim().toLowerCase();
  return word === 'true' || word === '1';
}

function wallsLocked(ctx) {
  const roomId = text(ctx.state.roomId);
  const rooms = Array.isArray(ctx.state.rooms) ? ctx.state.rooms : [];
  const room = rooms.find((item) => text(item && item.room_id) === roomId);
  if (!room) return false;
  const nested = room.metadata && typeof room.metadata === 'object' ? room.metadata : null;
  if (nested && flagOn(nested.walls_locked)) return true;
  const inner = nested && nested.metadata && typeof nested.metadata === 'object' ? nested.metadata : null;
  if (inner && flagOn(inner.walls_locked)) return true;
  return flagOn(room.walls_locked);
}

function lockedWall(ctx, object) {
  return text(object && object.kind).toLowerCase() === 'wall' && wallsLocked(ctx);
}

function owned(ctx, object) {
  const mine = mineId(ctx);
  const owner = text(object && object.owner_ref);
  return Boolean(mine && owner && mine === owner);
}

function roleKeys(role) {
  const raw = Array.isArray(role && role.permissions) ? role.permissions : [];
  return raw.map((item) => text(typeof item === 'string' ? item : (item && (item.permission_key || item.key)))).filter(Boolean);
}

function holdsEdit(ctx, members, roles) {
  const mine = mineId(ctx);
  if (!mine) return false;
  const member = (Array.isArray(members) ? members : []).find((item) => text(item && item.identity_id) === mine);
  if (!member || text(member.membership_state).toLowerCase() !== 'active') return false;
  const held = new Set();
  for (const role of (Array.isArray(member.roles) ? member.roles : [])) {
    const id = text(role && (role.role_id || role));
    if (id) held.add(id);
  }
  for (const id of (Array.isArray(member.role_ids) ? member.role_ids : [])) {
    const roleId = text(id);
    if (roleId) held.add(roleId);
  }
  for (const role of (Array.isArray(roles) ? roles : [])) {
    if (!held.has(text(role && role.role_id))) continue;
    if (roleKeys(role).includes(EDIT_KEY)) return true;
  }
  return false;
}

function canShift(ctx, object) {
  if (!object || lockedWall(ctx, object)) return false;
  if (owned(ctx, object)) return true;
  return editKey === true;
}

export function mount(host, ctx) {
  host.replaceChildren();
  const stage = document.createElement('div');
  stage.className = 'stage';
  const caption = document.createElement('p');
  caption.className = 'floor-caption';
  caption.hidden = true;
  const floor = document.createElement('div');
  floor.className = 'floor';
  floor.hidden = true;
  const problem = document.createElement('p');
  problem.className = 'floor-caption floor-problem';
  problem.hidden = true;
  const ways = document.createElement('div');
  ways.className = 'ways';
  ways.hidden = true;
  stage.append(caption, floor, problem, ways);
  const note = document.createElement('p');
  note.className = 'place-status';
  const walk = document.createElement('div');
  walk.className = 'walk';
  walk.append(
    step('North', 'Walk north', () => move(0, 1, 0)),
    step('West', 'Walk west', () => move(-1, 0, 0)),
    step('East', 'Walk east', () => move(1, 0, 0)),
    step('South', 'Walk south', () => move(0, -1, 0)),
    step('Up', 'Walk up', () => move(0, 0, 1)),
    step('Down', 'Walk down', () => move(0, 0, -1)),
    step('Home', 'Go home', () => home()),
  );
  host.append(stage, note, walk);

  let walking = false;
  let shifting = false;

  function step(text, label, action) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'quiet';
    button.textContent = text;
    button.setAttribute('aria-label', label);
    button.addEventListener('click', () => {
      action().catch((err) => showError(err));
    });
    return button;
  }

  function showError(err) {
    note.textContent = err && err.message ? err.message : 'That did not go through.';
  }

  function finite(value) {
    const number = Number(value);
    return Number.isFinite(number) ? number : null;
  }

  function point(bounds, x, y) {
    const minX = finite(bounds && bounds.min_x);
    const maxX = finite(bounds && bounds.max_x);
    const minY = finite(bounds && bounds.min_y);
    const maxY = finite(bounds && bounds.max_y);
    const px = finite(x);
    const py = finite(y);
    if (minX === null || maxX === null || minY === null || maxY === null || px === null || py === null) {
      return null;
    }
    const spanX = maxX - minX;
    const spanY = maxY - minY;
    if (!(spanX > 0) || !(spanY > 0)) return null;
    const left = Math.min(96, Math.max(4, ((px - minX) / spanX) * 100));
    const top = Math.min(96, Math.max(4, ((maxY - py) / spanY) * 100));
    return { left: `${left}%`, top: `${top}%` };
  }

  function names() {
    const map = new Map();
    const people = ctx.state.snapshot && Array.isArray(ctx.state.snapshot.participants)
      ? ctx.state.snapshot.participants
      : [];
    for (const person of people) {
      const id = person && typeof person.participant_id === 'string' ? person.participant_id : '';
      if (id) map.set(id, { name: personName(person), identityId: text(person.identity_id) });
    }
    return map;
  }

  function marker(className, label, spot, status, identityId) {
    const el = document.createElement('div');
    el.className = `floor-marker ${className}`;
    el.style.left = spot.left;
    el.style.top = spot.top;
    const mark = document.createElement('span');
    mark.className = 'floor-mark';
    const named = text(identityId);
    const labelNode = document.createElement(named ? 'button' : 'span');
    labelNode.className = named ? 'floor-label name-link' : 'floor-label';
    labelNode.textContent = label;
    if (named) {
      labelNode.type = 'button';
      labelNode.setAttribute('aria-label', `Open the profile for ${label}`);
      const openProfile = (event) => {
        event.preventDefault();
        event.stopPropagation();
        if (typeof ctx.showProfile === 'function') ctx.showProfile(named, label);
      };
      labelNode.addEventListener('pointerdown', openProfile);
      labelNode.addEventListener('click', openProfile);
    }
    el.append(labelNode);
    const line = typeof status === 'string' ? status.trim() : '';
    if (line) {
      const note = document.createElement('span');
      note.className = 'floor-status';
      note.textContent = line;
      note.title = line;
      el.append(note);
    }
    el.append(mark);
    return el;
  }

    function ratios(clientX, clientY) {
      const rect = floor.getBoundingClientRect();
      if (!(rect.width > 0) || !(rect.height > 0)) return null;
      const rx = Math.min(1, Math.max(0, (clientX - rect.left) / rect.width));
      const ry = Math.min(1, Math.max(0, (clientY - rect.top) / rect.height));
      return { rx, ry };
    }

    function anchorAt(clientX, clientY) {
      const ratio = ratios(clientX, clientY);
      if (!ratio) return null;
      return { left: `${ratio.rx * 100}%`, top: `${ratio.ry * 100}%` };
    }

    function worldAt(bounds, clientX, clientY) {
      const ratio = ratios(clientX, clientY);
      if (!ratio || !bounds) return null;
      const minX = finite(bounds.min_x);
      const maxX = finite(bounds.max_x);
      const minY = finite(bounds.min_y);
      const maxY = finite(bounds.max_y);
      if (minX === null || maxX === null || minY === null || maxY === null) return null;
      if (!(maxX > minX) || !(maxY > minY)) return null;
      return {
        x: minX + ratio.rx * (maxX - minX),
        y: maxY - ratio.ry * (maxY - minY),
      };
    }

    function ensureEdit() {
      const governance = ctx.state.governance;
      const groupId = text(governance && governance.governing_group_id);
      const network = text(governance && (governance.governing_group_scope || 'local')).toLowerCase() === 'network';
      const token = `${network ? 'network' : 'local'}:${groupId}`;
      if (editFor === token || editLoading) return;
      editFor = token;
      if (!groupId) {
        editKey = false;
        return;
      }
      editKey = null;
      editLoading = true;
      const stamp = ++editTicket;
      ctx.command('search_groups', {
        group_id: groupId,
        catalog: network ? 'network' : 'local',
        limit: 1,
        offset: 0,
      }).then((result) => {
        if (stamp !== editTicket) return;
        const members = network
          ? result && result.network_members_by_group_id && result.network_members_by_group_id[groupId]
          : result && result.group_members_by_group_id && result.group_members_by_group_id[groupId];
        const roles = network
          ? result && result.network_roles_by_group_id && result.network_roles_by_group_id[groupId]
          : result && result.group_roles_by_group_id && result.group_roles_by_group_id[groupId];
        editKey = holdsEdit(ctx, members, roles);
      }).catch(() => {
        if (stamp !== editTicket) return;
        editKey = false;
      }).finally(() => {
        if (stamp !== editTicket) return;
        editLoading = false;
        if (!shifting) paint();
      });
    }

    function bindShift(el, object, bounds) {
      el.classList.add('floor-movable');
      const kind = text(object.kind).slice(0, 40);
      el.setAttribute('aria-label', `Move the ${kind}`);
      el.addEventListener('pointerdown', (event) => {
        if (shifting || walking) return;
        if (event.button !== undefined && event.button !== 0) return;
        const objectId = text(object.object_id);
        if (!objectId) return;
        event.preventDefault();
        event.stopPropagation();
        shifting = true;
        el.setPointerCapture(event.pointerId);
        const originX = event.clientX;
        const originY = event.clientY;
        let moved = false;
        const follow = (ev) => {
          const spot = anchorAt(ev.clientX, ev.clientY);
          if (!spot) return;
          el.style.left = spot.left;
          el.style.top = spot.top;
          if (Math.hypot(ev.clientX - originX, ev.clientY - originY) > 3) moved = true;
        };
        const finish = (ev) => {
          el.removeEventListener('pointermove', follow);
          el.removeEventListener('pointerup', finish);
          el.removeEventListener('pointercancel', finish);
          if (!moved) {
            shifting = false;
            paint();
            return;
          }
          const landed = worldAt(bounds, ev.clientX, ev.clientY);
          if (!landed) {
            shifting = false;
            paint();
            return;
          }
          const z = finite(object.position && object.position.z);
          walking = true;
          paint();
          ctx.command('set_object_position', {
            object_id: objectId,
            x: Number(landed.x.toFixed(2)),
            y: Number(landed.y.toFixed(2)),
            z: z === null ? 0 : z,
          }).then(() => {
            ctx.state.placeError = '';
            shifting = false;
            if (typeof ctx.refreshPlace === 'function') return ctx.refreshPlace();
            return null;
          }).catch((err) => {
            shifting = false;
            showError(err);
          }).finally(() => {
            walking = false;
            shifting = false;
            paint();
          });
        };
        el.addEventListener('pointermove', follow);
        el.addEventListener('pointerup', finish);
        el.addEventListener('pointercancel', finish);
      });
    }

    function nextTurn(item) {
      const rotation = item && item.rotation;
      const current = finite(rotation && rotation.z);
      const base = current === null ? 0 : current;
      const next = (base + 45) % 360;
      return next < 0 ? next + 360 : next;
    }

    function face(el, rotation) {
      const mark = el.querySelector('.floor-mark');
      if (!mark) return;
      const tick = document.createElement('span');
      tick.className = 'floor-facing';
      const degrees = finite(rotation && rotation.z);
      tick.style.transform = `rotate(${-(degrees === null ? 0 : degrees)}deg)`;
      mark.append(tick);
    }

    async function turnArtifact(item) {
      const artifactId = text(item && item.artifact_id);
      const z = finite(item && item.location && item.location.z);
      if (!artifactId || z === null || walking || shifting) return;
      const degrees = Number(nextTurn(item).toFixed(2));
      walking = true;
      paint();
      try {
        const turned = await ctx.command('edit', {
          artifact_id: artifactId,
          rotation_z: degrees,
        });
        const rotation = turned && turned.rotation;
        const landed = finite(rotation && rotation.z);
        const shown = landed === null ? degrees : landed;
        const placed = Array.isArray(ctx.state.rezzed) ? ctx.state.rezzed : [];
        ctx.state.rezzed = placed.map((row) => {
          if (text(row && row.artifact_id) !== artifactId) return row;
          const prior = row.rotation && typeof row.rotation === 'object' ? row.rotation : {};
          return { ...row, rotation: { ...prior, z: shown } };
        });
        ctx.state.placeError = '';
        if (typeof ctx.reloadArtifacts === 'function') await ctx.reloadArtifacts();
      } finally {
        walking = false;
        paint();
      }
    }

    function hang(el, bounds, z) {
      const ground = finite(bounds && bounds.min_z);
      const height = finite(z);
      if (ground === null || height === null) return;
      const meters = height - ground;
      if (!(meters > 0)) return;
      const rise = Math.min(72, Math.round(meters * 14));
      if (!(rise > 0)) return;
      el.style.zIndex = String(rise);
      const mark = el.querySelector('.floor-mark');
      if (!mark) return;
      mark.classList.add('floor-aloft');
      mark.dataset.rise = String(rise);
      const stem = document.createElement('span');
      stem.className = 'floor-stem';
      stem.style.height = `${rise}px`;
      const book = document.createElement('span');
      book.className = 'floor-book';
      book.style.bottom = `calc(50% + ${rise}px)`;
      const named = el.classList.contains('floor-you') || el.classList.contains('floor-person');
      const tick = mark.querySelector('.floor-facing');
      if (tick) book.append(tick);
      const label = el.querySelector('.floor-label');
      const status = el.querySelector('.floor-status');
      const pose = el.querySelector('.floor-pose');
      const rider = document.createElement('span');
      rider.className = 'floor-rider';
      if (label) rider.append(label);
      if (status) rider.append(status);
      if (label || status || pose) {
        const measure = document.createElement('span');
        measure.className = 'floor-height';
        measure.textContent = `${meters.toFixed(2)} m`;
        rider.append(measure);
      }
      if (rider.childElementCount) book.append(rider);
      if (pose) book.append(pose);
      else if (!named) book.setAttribute('aria-hidden', 'true');
      const hold = (event) => {
        event.preventDefault();
        event.stopPropagation();
      };
      book.addEventListener('pointerdown', hold);
      book.addEventListener('click', hold);
      mark.append(stem, book);
    }

    async function liftArtifact(item, step) {
      const artifactId = text(item && item.artifact_id);
      const location = item && item.location;
      const x = finite(location && location.x);
      const y = finite(location && location.y);
      const z = finite(location && location.z);
      if (!artifactId || x === null || y === null || z === null || walking || shifting) return;
      const nextZ = Number((z + step).toFixed(2));
      walking = true;
      paint();
      try {
        const moved = await ctx.command('edit', {
          artifact_id: artifactId,
          x,
          y,
          z: nextZ,
        });
        const landed = moved && moved.location;
        const landedX = finite(landed && landed.x);
        const landedY = finite(landed && landed.y);
        const landedZ = finite(landed && landed.z);
        const point = {
          x: landedX === null ? x : landedX,
          y: landedY === null ? y : landedY,
          z: landedZ === null ? nextZ : landedZ,
        };
        const placed = Array.isArray(ctx.state.rezzed) ? ctx.state.rezzed : [];
        ctx.state.rezzed = placed.map((row) => {
          if (text(row && row.artifact_id) !== artifactId) return row;
          const prior = row.location && typeof row.location === 'object' ? row.location : {};
          return { ...row, location: { ...prior, x: point.x, y: point.y, z: point.z } };
        });
        ctx.state.placeError = '';
        if (typeof ctx.reloadArtifacts === 'function') await ctx.reloadArtifacts();
      } finally {
        walking = false;
        paint();
      }
    }

    function bindArtifact(el, item, bounds) {
      const artifactId = text(item && item.artifact_id);
      const z = finite(item && item.location && item.location.z);
      if (!artifactId || z === null) return;
      el.classList.add('floor-movable');
      const name = text(item && item.title) || text(item && item.artifact_kind) || 'artifact';
      el.setAttribute('aria-label', `Move the ${name.slice(0, 40)}`);
      el.addEventListener('pointerdown', (event) => {
        if (shifting || walking) return;
        if (event.button !== undefined && event.button !== 0) return;
        event.preventDefault();
        event.stopPropagation();
        shifting = true;
        el.setPointerCapture(event.pointerId);
        const originX = event.clientX;
        const originY = event.clientY;
        let moved = false;
        const follow = (ev) => {
          const spot = anchorAt(ev.clientX, ev.clientY);
          if (!spot) return;
          el.style.left = spot.left;
          el.style.top = spot.top;
          if (Math.hypot(ev.clientX - originX, ev.clientY - originY) > 3) moved = true;
        };
        const finish = (ev) => {
          el.removeEventListener('pointermove', follow);
          el.removeEventListener('pointerup', finish);
          el.removeEventListener('pointercancel', finish);
          if (!moved) {
            shifting = false;
            paint();
            return;
          }
          const landed = worldAt(bounds, ev.clientX, ev.clientY);
          if (!landed) {
            shifting = false;
            paint();
            return;
          }
          const x = Number(landed.x.toFixed(2));
          const y = Number(landed.y.toFixed(2));
          walking = true;
          paint();
          ctx.command('edit', {
            artifact_id: artifactId,
            x,
            y,
            z,
          }).then((result) => {
            ctx.state.placeError = '';
            const location = result && result.location;
            const nextX = finite(location && location.x);
            const nextY = finite(location && location.y);
            const nextZ = finite(location && location.z);
            const point = {
              x: nextX === null ? x : nextX,
              y: nextY === null ? y : nextY,
              z: nextZ === null ? z : nextZ,
            };
            const placed = Array.isArray(ctx.state.rezzed) ? ctx.state.rezzed : [];
            ctx.state.rezzed = placed.map((row) => {
              if (text(row && row.artifact_id) !== artifactId) return row;
              const prior = row.location && typeof row.location === 'object' ? row.location : {};
              return { ...row, location: { ...prior, x: point.x, y: point.y, z: point.z } };
            });
            shifting = false;
            if (typeof ctx.reloadArtifacts === 'function') return ctx.reloadArtifacts();
            return null;
          }).catch((err) => {
            shifting = false;
            showError(err);
          }).finally(() => {
            walking = false;
            shifting = false;
            paint();
          });
        };
        el.addEventListener('pointermove', follow);
        el.addEventListener('pointerup', finish);
        el.addEventListener('pointercancel', finish);
      });
    }

    function paintFloor() {
      if (shifting) return;
      floor.replaceChildren();
      ways.replaceChildren();
      const joined = Boolean(ctx.state.roomId);
    caption.hidden = !joined;
    floor.hidden = !joined;
    problem.hidden = true;
    ways.hidden = true;
    if (!joined) return;
    const view = ctx.state.floor;
    const card = view && view.room && view.room.room_id === ctx.state.roomId ? view.room : null;
    const bounds = card && card.bounds;
    if (!card) {
      caption.textContent = view && view.error ? view.error : 'Reading the floor.';
      return;
    }
    caption.textContent = typeof card.summary === 'string' && card.summary
      ? card.summary
      : (card.title || 'This room');
    caption.append(infoMark("The floor reads the scene cards current_room, participants, portals, and scene_objects. Click the land to walk there. Up and down move one meter. On the land places what you carry at the click and keeps your height. It does not walk. A rezzed artifact sits on this land. Drag moves one. Take stays on Room artifacts. Moving needs the edit permission. Someone else's lock stays. Turn steps forty-five degrees around z and keeps the stored point. Turning needs the edit permission. Raise and lower move one meter and keep the point on the land. The turn stays. Raise and lower need the edit permission. The picture rises fourteen pixels a meter above the room floor, to the nearest pixel, and stops at seventy-two. The shadow stays on the stored point. Drag still moves that point. The picture is not a new location. You rise fourteen pixels a meter above the room floor, to the nearest pixel, and stop at seventy-two. Someone else rises the same way. Your name rides on the picture. Someone else's name rides the same way. The shadow stays on the stored point. Clicking the name does not walk. Your height rides on the picture. Someone else's height rides the same way. The number is meters above the room floor, to two places. On the floor, the number stays off. The shadow stays on the stored point. Clicking the height does not walk. The artifact's name rides on the picture. Its height rides the same way. Turn, raise, and lower ride with them. On the floor, they stay with the mark. Clicking them still turns, raises, and lowers. Clicking the picture does not walk. A higher picture paints in front. It does not join a room. Chat is a separate window."));
    if (view && view.error) {
      problem.textContent = view.error;
      problem.hidden = false;
    }
    const selfId = ctx.state.session && ctx.state.session.participant_id;
    const known = names();
    const people = Array.isArray(view.participants) ? view.participants : [];
    const others = [];
    let self = null;
    for (const person of people) {
      const id = person && typeof person.participant_id === 'string' ? person.participant_id : '';
      const spot = point(bounds, person && person.position && person.position.x, person && person.position && person.position.y);
      if (!id || !spot) continue;
      const height = person && person.position && person.position.z;
      if (selfId && id === selfId) {
        self = marker('floor-you', 'You', spot, person.status, ctx.state.session && ctx.state.session.identity_id);
        hang(self, bounds, height);
      } else {
        const knownPerson = known.get(id);
        const other = marker('floor-person', (knownPerson && knownPerson.name) || 'Someone', spot, person.status, knownPerson && knownPerson.identityId);
        hang(other, bounds, height);
        others.push(other);
      }
    }
      const objects = Array.isArray(view.objects) ? view.objects : [];
      let foreign = false;
      for (const object of objects) {
        const kind = object && typeof object.kind === 'string' ? object.kind.trim() : '';
        const spot = point(bounds, object && object.position && object.position.x, object && object.position && object.position.y);
        if (!kind || !spot) continue;
        const el = marker('floor-object', kind.slice(0, 40), spot);
        if (lockedWall(ctx, object)) {
          el.classList.add('floor-locked');
          el.append(infoMark('A locked wall stays.'));
        } else if (canShift(ctx, object)) {
          bindShift(el, object, bounds);
          if (owned(ctx, object)) el.append(infoMark('The owner can drag a thing across the floor.'));
        } else if (!owned(ctx, object)) {
          foreign = true;
          if (editKey === false) {
            el.append(infoMark("Dragging someone else's thing needs room edit on an active role. Owning the node does not grant that."));
          }
        }
        floor.append(el);
        }
        if (foreign) ensureEdit();
        const placed = Array.isArray(ctx.state.rezzed) ? ctx.state.rezzed : [];
        for (const item of placed) {
          const name = text(item && item.title) || text(item && item.artifact_kind) || 'An artifact';
          const location = item && item.location;
          const spot = point(bounds, location && location.x, location && location.y);
          if (!spot) continue;
          const el = marker('floor-artifact', name.slice(0, 40), spot);
          if (finite(location && location.z) === null) {
            el.append(infoMark('Name a location before a move. Name a location before a turn when there is none. Name a location before a raise when there is none. x, y, and z are meters.'));
          } else {
            face(el, item && item.rotation);
            bindArtifact(el, item, bounds);
            const turn = document.createElement('button');
            turn.type = 'button';
            turn.className = 'quiet floor-turn';
            turn.textContent = 'Turn';
            turn.setAttribute('aria-label', `Turn the ${name.slice(0, 40)}`);
            turn.addEventListener('pointerdown', (event) => {
              event.stopPropagation();
            });
            turn.addEventListener('click', (event) => {
              event.preventDefault();
              event.stopPropagation();
              turnArtifact(item).catch((err) => showError(err));
            });
            const raise = document.createElement('button');
            raise.type = 'button';
            raise.className = 'quiet floor-lift';
            raise.textContent = 'Raise';
            raise.setAttribute('aria-label', `Raise the ${name.slice(0, 40)}`);
            raise.addEventListener('pointerdown', (event) => {
              event.stopPropagation();
            });
            raise.addEventListener('click', (event) => {
              event.preventDefault();
              event.stopPropagation();
              liftArtifact(item, 1).catch((err) => showError(err));
            });
            const lower = document.createElement('button');
            lower.type = 'button';
            lower.className = 'quiet floor-lift';
            lower.textContent = 'Lower';
            lower.setAttribute('aria-label', `Lower the ${name.slice(0, 40)}`);
            lower.addEventListener('pointerdown', (event) => {
              event.stopPropagation();
            });
            lower.addEventListener('click', (event) => {
              event.preventDefault();
              event.stopPropagation();
              liftArtifact(item, -1).catch((err) => showError(err));
            });
            const pose = document.createElement('span');
            pose.className = 'floor-pose';
            pose.append(raise, lower, turn);
            el.append(
              pose,
              infoMark("Turn steps forty-five degrees around z and keeps the stored point. Turning needs the edit permission. Raise and lower move one meter and keep the point on the land. The turn stays. Raise and lower need the edit permission. The picture rises fourteen pixels a meter above the room floor, to the nearest pixel, and stops at seventy-two. The shadow stays on the stored point. Drag still moves that point. The picture is not a new location. The artifact's name rides on the picture. Its height rides the same way. Turn, raise, and lower ride with them. On the floor, they stay with the mark. Clicking them still turns, raises, and lowers. Someone else's lock stays."),
            );
            hang(el, bounds, location && location.z);
          }
          floor.append(el);
        }
        for (const el of others) floor.append(el);
        if (self) floor.append(self);

    const portals = Array.isArray(view.portals) ? view.portals : [];
    for (const portal of portals) {
      if (!portal || portal.open !== true) continue;
      const ends = Array.isArray(portal.ends) ? portal.ends : [];
      for (const end of ends) {
        if (!end || end.placed !== true || end.room_id !== ctx.state.roomId) continue;
        const portalId = typeof end.portal_id === 'string' ? end.portal_id : '';
        if (!portalId) continue;
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'quiet';
        button.textContent = 'Way out';
        button.setAttribute('aria-label', `Leave through ${portalId}`);
        button.disabled = walking;
        button.addEventListener('click', () => {
          traverse(portalId).catch((err) => showError(err));
        });
        ways.append(button, infoMark('A way out calls traverse with the portal part id on the end in this room. It does not join the destination.'));
      }
    }
    ways.hidden = ways.childElementCount === 0;
  }

  function paint() {
    floor.classList.toggle('placing', Boolean(text(ctx.state.landPlace)));
    paintFloor();
    const joined = Boolean(ctx.state.roomId);
    for (const button of walk.querySelectorAll('button')) {
      button.disabled = walking || (!joined && button.textContent !== 'Home');
    }
    if (ctx.state.placeError) note.textContent = ctx.state.placeError;
    else if (text(ctx.state.landPlace)) note.textContent = 'Click the land to place this.';
    else if (note.textContent === 'Click the land to place this.') note.textContent = '';
  }

  function noteRoom(roomId) {
    if (!roomId) return;
    ctx.state.roomId = roomId;
    ctx.paintRoom();
  }

  function ownPlace() {
    const selfId = ctx.state.session && ctx.state.session.participant_id;
    const people = ctx.state.floor && Array.isArray(ctx.state.floor.participants)
      ? ctx.state.floor.participants
      : [];
    for (const person of people) {
      if (!person || person.participant_id !== selfId || !person.position) continue;
      const x = finite(person.position.x);
      const y = finite(person.position.y);
      const z = finite(person.position.z);
      if (x !== null && y !== null) return { x, y, z: z === null ? 0 : z };
    }
    return null;
  }

  function inside(value, min, max) {
    if (!(max > min)) return min;
    const pad = Math.min(0.05, (max - min) / 4);
    return Math.min(max - pad, Math.max(min + pad, value));
  }

  function floorBounds() {
    const card = ctx.state.floor && ctx.state.floor.room;
    if (!card || card.room_id !== ctx.state.roomId) return null;
    return card.bounds || null;
  }

  function firstStep(dx, dy, dz) {
    const bounds = floorBounds();
    if (!bounds) return null;
    const minX = finite(bounds.min_x);
    const maxX = finite(bounds.max_x);
    const minY = finite(bounds.min_y);
    const maxY = finite(bounds.max_y);
    const minZ = finite(bounds.min_z);
    const maxZ = finite(bounds.max_z);
    if (minX === null || maxX === null || minY === null || maxY === null) return null;
    const z0 = minZ === null || maxZ === null ? 0 : (minZ + maxZ) / 2;
    return {
      room_id: ctx.state.roomId,
      form: 'absolute',
      target_x: inside((minX + maxX) / 2 + dx, minX, maxX),
      target_y: inside((minY + maxY) / 2 + dy, minY, maxY),
      target_z: minZ === null || maxZ === null ? z0 + dz : inside(z0 + dz, minZ, maxZ),
      movement_mode: 'walk',
    };
  }

    async function stand(dx, dy, dz) {
      let payload = firstStep(dx, dy, dz);
      if (payload) return payload;
      const card = await ctx.command('scene', { card: 'current_room', room_id: ctx.state.roomId });
      if (card && card.room_id === ctx.state.roomId && card.bounds) {
        const floor = ctx.state.floor && typeof ctx.state.floor === 'object' ? ctx.state.floor : {};
        ctx.state.floor = {
          room: card,
          participants: Array.isArray(floor.participants) ? floor.participants : [],
          portals: Array.isArray(floor.portals) ? floor.portals : [],
          objects: Array.isArray(floor.objects) ? floor.objects : [],
          error: floor.error || '',
        };
        payload = firstStep(dx, dy, dz);
      }
      return payload;
    }

    function landPoint(spot) {
      const bounds = floorBounds();
      const minX = finite(bounds && bounds.min_x);
      const maxX = finite(bounds && bounds.max_x);
      const minY = finite(bounds && bounds.min_y);
      const maxY = finite(bounds && bounds.max_y);
      if (!spot || minX === null || maxX === null || minY === null || maxY === null) return null;
      return {
        x: Number(inside(spot.x, minX, maxX).toFixed(2)),
        y: Number(inside(spot.y, minY, maxY).toFixed(2)),
      };
    }

    async function walkTo(landed) {
      if (!ctx.state.roomId || walking || !landed) return;
      const bounds = floorBounds();
      const minX = finite(bounds && bounds.min_x);
      const maxX = finite(bounds && bounds.max_x);
      const minY = finite(bounds && bounds.min_y);
      const maxY = finite(bounds && bounds.max_y);
      const minZ = finite(bounds && bounds.min_z);
      const maxZ = finite(bounds && bounds.max_z);
      if (minX === null || maxX === null || minY === null || maxY === null) return;
      const standing = ownPlace();
      const z0 = standing ? standing.z : (minZ === null || maxZ === null ? 0 : (minZ + maxZ) / 2);
      const z = minZ === null || maxZ === null ? z0 : inside(z0, minZ, maxZ);
      walking = true;
      paint();
      try {
        const moved = await ctx.command('move', {
          room_id: ctx.state.roomId,
          form: 'absolute',
          target_x: Number(inside(landed.x, minX, maxX).toFixed(2)),
          target_y: Number(inside(landed.y, minY, maxY).toFixed(2)),
          target_z: Number(z.toFixed(2)),
          movement_mode: 'walk',
        });
        const transition = moved && moved.transition;
        if (transition && transition.changed && transition.current_room_id) {
          noteRoom(transition.current_room_id);
        }
        ctx.state.placeError = '';
        await ctx.refreshPlace();
      } finally {
        walking = false;
        paint();
      }
    }

    async function move(dx, dy, dz) {
      if (!ctx.state.roomId || walking) return;
      walking = true;
      paint();
      try {
        const standing = ownPlace();
        const payload = standing ? {
          room_id: ctx.state.roomId,
          form: 'delta',
          dx,
          dy,
          dz,
          movement_mode: 'walk',
        } : await stand(dx, dy, dz);
        if (!payload) {
          note.textContent = 'This room has no floor to stand on yet.';
          return;
        }
        const moved = await ctx.command('move', payload);
        const transition = moved && moved.transition;
        if (transition && transition.changed && transition.current_room_id) {
          noteRoom(transition.current_room_id);
        }
        ctx.state.placeError = '';
        await ctx.refreshPlace();
      } finally {
        walking = false;
        paint();
      }
    }
  async function home() {
    if (walking) return;
    walking = true;
    paint();
    try {
      const landed = await ctx.command('go_home', { reason: 'manual' });
      const transition = landed && landed.transition;
      const location = landed && landed.location;
      const nextRoom = transition && transition.changed
        ? transition.current_room_id
        : location && location.room_id;
      noteRoom(nextRoom);
      ctx.state.placeError = '';
      await ctx.refreshPlace();
    } finally {
      walking = false;
      paint();
    }
  }

  async function traverse(portalId) {
    if (walking || !portalId) return;
    walking = true;
    paint();
    try {
      const landed = await ctx.command('traverse', { portal_id: portalId });
      const transition = landed && landed.transition && typeof landed.transition === 'object'
        ? landed.transition
        : null;
      if (transition) {
        if (transition.changed && transition.current_room_id) noteRoom(transition.current_room_id);
      } else if (landed && landed.destination_room_id) {
        noteRoom(landed.destination_room_id);
      }
      ctx.state.placeError = '';
      await ctx.refreshPlace();
    } finally {
      walking = false;
      paint();
    }
  }


  floor.addEventListener('pointerdown', (event) => {
    if (event.target !== floor) return;
    if (walking || shifting) return;
    if (event.button !== undefined && event.button !== 0) return;
    if (!ctx.state.roomId) return;
    const originX = event.clientX;
    const originY = event.clientY;
    let done = false;
    const finish = (ev) => {
      if (done) return;
      done = true;
      floor.removeEventListener('pointerup', finish);
      floor.removeEventListener('pointercancel', finish);
      if (ev.type === 'pointercancel') return;
      if (Math.hypot(ev.clientX - originX, ev.clientY - originY) > 4) return;
      const spot = worldAt(floorBounds(), originX, originY);
      if (!spot) return;
      if (text(ctx.state.landPlace)) {
        const landed = landPoint(spot);
        if (!landed || typeof ctx.placeOnLand !== 'function') return;
        const work = ctx.placeOnLand(landed);
        if (work && typeof work.catch === 'function') work.catch((err) => showError(err));
        return;
      }
      walkTo(spot).catch((err) => showError(err));
    };
    floor.addEventListener('pointerup', finish);
    floor.addEventListener('pointercancel', finish);
    try {
      floor.setPointerCapture(event.pointerId);
    } catch {
      /* The press already ended. */
    }
  });

  paint();
  return {
    refresh: paint,
    destroy() {},
  };
}
