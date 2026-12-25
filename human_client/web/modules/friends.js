import { infoMark } from '/desk/modules/info.js';
import { personName } from '/desk/modules/names.js';

export const id = 'friends';
export const title = 'Friends';

let askDraft = '';

function label(item) {
  const named = personName(item);
  if (named !== 'Someone') return named;
  return String(
    item.canonical_name_display
    || item.friend_identity_id
    || item.sender_display_name
    || item.sender_identity_id
    || 'Someone',
  );
}

function run(ctx, draw, work) {
  if (ctx.state.friendBusy) return;
  ctx.state.friendBusy = true;
  ctx.state.friendError = '';
  draw();
  work().then(() => ctx.refreshSocial()).catch((err) => {
    ctx.state.friendError = err.message || String(err);
  }).finally(() => {
    ctx.state.friendBusy = false;
    if (typeof ctx.repaintFriends === 'function') ctx.repaintFriends();
    else draw();
  });
}

export function mount(host, ctx) {
  const draw = () => {
    host.replaceChildren();
    const error = document.createElement('p');
    error.className = 'panel-error';
    error.textContent = ctx.state.friendError || '';
    error.hidden = !ctx.state.friendError;
    host.append(error);

    const form = document.createElement('form');
    form.className = 'ask';
    const input = document.createElement('input');
    input.type = 'text';
    input.placeholder = 'Their identity';
    input.autocomplete = 'off';
    input.spellcheck = false;
    input.value = askDraft;
    input.disabled = Boolean(ctx.state.friendBusy);
    input.setAttribute('aria-label', 'Identity to ask');
    input.addEventListener('input', () => {
      askDraft = input.value;
    });
    const ask = document.createElement('button');
    ask.type = 'submit';
    ask.className = 'solid';
    ask.textContent = 'Ask';
    ask.disabled = Boolean(ctx.state.friendBusy);
    form.addEventListener('submit', (event) => {
      event.preventDefault();
      const target = askDraft.trim();
      if (!target || ctx.state.friendBusy) return;
      run(ctx, draw, async () => {
        await ctx.command('send_friend_request', { target_identity_id: target });
        askDraft = '';
      });
    });
    form.append(input, ask, infoMark('Asks by identity id. Accept or decline a friend request.'));
    host.append(form);

    const asks = Array.isArray(ctx.state.friendAsks) ? ctx.state.friendAsks : [];
    for (const item of asks) {
      const name = label(item);
      const row = document.createElement('div');
      row.className = 'room-row';
      const who = document.createElement('span');
      who.textContent = `${name} asked`;
      const actions = document.createElement('span');
      actions.className = 'plugin-actions';
      const accept = document.createElement('button');
      accept.type = 'button';
      accept.className = 'solid';
      accept.textContent = 'Accept';
      accept.setAttribute('aria-label', `Accept friend request from ${name}`);
      accept.disabled = Boolean(ctx.state.friendBusy);
      accept.addEventListener('click', () => {
        run(ctx, draw, () => ctx.command('accept_request', { request_id: item.request_id }));
      });
      const decline = document.createElement('button');
      decline.type = 'button';
      decline.className = 'quiet';
      decline.textContent = 'Decline';
      decline.setAttribute('aria-label', `Decline friend request from ${name}`);
      decline.disabled = Boolean(ctx.state.friendBusy);
      decline.addEventListener('click', () => {
        run(ctx, draw, () => ctx.command('decline_request', { request_id: item.request_id }));
      });
      actions.append(accept, decline);
      row.append(who, actions);
      host.append(row);
    }

    const friends = Array.isArray(ctx.state.friends) ? ctx.state.friends : null;
    if (!friends) {
      const waiting = document.createElement('p');
      waiting.className = 'empty';
      waiting.textContent = ctx.state.friendError ? 'Friends could not be loaded.' : 'Friends are still loading.';
      host.append(waiting);
      return;
    }
    if (!friends.length && !asks.length) {
      const empty = document.createElement('p');
      empty.className = 'empty';
      empty.textContent = 'No friends yet.';
      host.append(empty);
      return;
    }
    for (const friend of friends) {
      const name = label(friend);
      const row = document.createElement('div');
      row.className = 'room-row';
      const identityId = String(friend.friend_identity_id || '').trim();
      const who = document.createElement(identityId ? 'button' : 'span');
      if (identityId) {
        who.type = 'button';
        who.className = 'person';
        who.setAttribute('aria-label', `Open the profile for ${name}`);
        who.addEventListener('click', () => {
          if (typeof ctx.showProfile === 'function') ctx.showProfile(identityId, name);
        });
      }
      const rooms = Number(friend.active_room_count || 0);
      const where = friend.online ? 'online' : 'offline';
      who.textContent = rooms > 0 ? `${name} · ${where} · ${rooms} room${rooms === 1 ? '' : 's'}` : `${name} · ${where}`;
      const invite = document.createElement('button');
      invite.type = 'button';
      invite.className = 'quiet';
      invite.textContent = 'Invite here';
      invite.setAttribute('aria-label', `Invite ${name} here`);
      invite.disabled = Boolean(ctx.state.friendBusy) || !identityId;
      invite.addEventListener('click', () => {
        if (!identityId) return;
        run(ctx, draw, () => ctx.command('offer_teleport', { target_identity_id: identityId }));
      });
      const remove = document.createElement('button');
      remove.type = 'button';
      remove.className = 'quiet';
      remove.textContent = 'Remove';
      remove.setAttribute('aria-label', `Remove ${name}`);
      remove.disabled = Boolean(ctx.state.friendBusy) || !identityId;
      remove.addEventListener('click', () => {
        run(ctx, draw, () => ctx.command('remove_friend', {
          friend_identity_id: identityId,
        }));
      });
      row.append(who, invite, infoMark('Invite offers where you stand. You stay here. Accept arrives there.'), remove);
      host.append(row);
    }
  };
  draw();
  return { refresh: draw, destroy() {} };
}
