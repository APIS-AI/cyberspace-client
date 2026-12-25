import { chatAlerts, mentioned } from '/desk/modules/chat-alerts.js';
import { attachImage, showChatImage } from '/desk/modules/chat-images.js';
export const id = 'chat';
export const title = 'Chat';
export const category = 'core';
export const defaultOpen = true;
export const preservesFocus = true;
export const description = 'Talk with people nearby via Whisper, Say, or Shout.';

const MODES = [
  { id: 'whisper', label: 'Whisper', range: '10m' },
  { id: 'say', label: 'Say', range: '20m' },
  { id: 'shout', label: 'Shout', range: 'All' },
];

function isSaid(item) {
  const kind = item && typeof item.message_kind === 'string' ? item.message_kind : '';
  return kind === 'chat' || kind === 'artifact';
}

function formatTime(item) {
  const raw = item && (item.created_at || item.sent_at || item.timestamp);
  if (!raw) return '';
  const date = new Date(raw);
  if (Number.isNaN(date.getTime())) return '';
  const now = new Date();
  const time = date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  const sameDay = date.getFullYear() === now.getFullYear()
    && date.getMonth() === now.getMonth()
    && date.getDate() === now.getDate();
  if (sameDay) return time;
  const day = date.getFullYear() === now.getFullYear()
    ? date.toLocaleDateString([], { month: 'short', day: 'numeric' })
    : date.toLocaleDateString([], { year: 'numeric', month: 'short', day: 'numeric' });
  return `${day} ${time}`;
}

export function mount(host, ctx) {
  host.replaceChildren();

  const wrap = document.createElement('div');
  wrap.className = 'chat-v2';

  const listWrap = document.createElement('div');
  listWrap.className = 'chat-list-wrap';

  const list = document.createElement('div');
  list.className = 'chat-messages';
  list.setAttribute('aria-live', 'polite');

  const jumpBtn = document.createElement('button');
  jumpBtn.type = 'button';
  jumpBtn.className = 'chat-jump hidden';
  jumpBtn.textContent = 'New messages \u2193';
  jumpBtn.addEventListener('click', () => {
    list.scrollTop = list.scrollHeight;
    jumpBtn.classList.add('hidden');
  });

  listWrap.append(list, jumpBtn);

  const errorNote = document.createElement('p');
  errorNote.className = 'panel-error hidden';

  const modeBar = document.createElement('div');
  modeBar.className = 'chat-modes';
  modeBar.setAttribute('role', 'tablist');
  modeBar.setAttribute('aria-label', 'Voice range');

  let chatMode = 'say';
  let lastCount = 0;
  let lastRoom = null;
  let renderedState = null; // 'empty' | 'no-room:...' | 'messages'
  const renderedNodes = new Map(); // messageKey -> HTMLElement
  let holdingPointer = false;
  let deferredPaint = false;
  let releaseTimer = null;

  function selectionInList() {
    const selection = window.getSelection ? window.getSelection() : null;
    if (!selection || selection.isCollapsed || !selection.rangeCount) return false;
    const anchor = selection.anchorNode;
    const focus = selection.focusNode;
    if ((anchor && list.contains(anchor)) || (focus && list.contains(focus))) return true;
    if (typeof selection.containsNode === 'function' && selection.containsNode(list, true)) return true;
    try {
      const range = selection.getRangeAt(0);
      if (range && typeof range.intersectsNode === 'function' && range.intersectsNode(list)) return true;
    } catch {
      // ignore range errors
    }
    return false;
  }

  function listHeld() {
    return holdingPointer || selectionInList();
  }

  function scheduleDeferredPaint(delayMs = 300) {
    if (releaseTimer !== null) window.clearTimeout(releaseTimer);
    releaseTimer = window.setTimeout(() => {
      releaseTimer = null;
      if (deferredPaint && !listHeld()) {
        deferredPaint = false;
        paint();
      }
    }, delayMs);
  }

  function onPointerDown(event) {
    if (event.button === undefined || event.button === 0) {
      holdingPointer = true;
      if (releaseTimer !== null) {
        window.clearTimeout(releaseTimer);
        releaseTimer = null;
      }
    }
  }

  function releasePointer() {
    if (!holdingPointer) return;
    holdingPointer = false;
    if (deferredPaint && !selectionInList()) {
      scheduleDeferredPaint(320);
    }
  }

  function onSelectionChange() {
    if (!deferredPaint || listHeld()) return;
    scheduleDeferredPaint(180);
  }

  document.addEventListener('mousedown', onPointerDown, true);
  document.addEventListener('pointerdown', onPointerDown, true);
  window.addEventListener('mouseup', releasePointer, true);
  window.addEventListener('pointerup', releasePointer, true);
  window.addEventListener('pointercancel', releasePointer, true);
  window.addEventListener('blur', releasePointer);
  document.addEventListener('selectionchange', onSelectionChange);

  function messageKey(item, index) {
    const msgId = item && (item.message_id || item.id);
    if (msgId) return `id:${msgId}`;
    const sender = (item && item.sender_display_name) || '';
    const rawTime = (item && (item.created_at || item.sent_at || item.timestamp)) || '';
    const body = (item && item.body) || '';
    return `msg:${sender}|${rawTime}|${body}|${index}`;
  }

  const deleted = new Set();

  function syncDelete(row, room, allowed) {
    const id = row.dataset.chatId;
    if (!id) return;
    const existing = row.querySelector('.delete-message');
    if (!allowed) {
      existing?.remove();
      return;
    }
    if (existing) return;
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'delete-message';
    button.textContent = '×';
    button.title = 'Delete message from ' + row.querySelector('strong').textContent;
    button.setAttribute('aria-label', button.title);
    button.onclick = async () => {
      if (ctx.state.roomId !== room || ctx.moderation?.()?.mute !== true ||
          !confirm(button.title + ' for everyone?')) return;
      button.disabled = true;
      ctx.state.chatError = '';
      try {
        await ctx.deleteRoomMessage(room, id);
        if (ctx.state.roomId === room) deleted.add(id);
      } catch (err) {
        if (ctx.state.roomId === room) ctx.state.chatError = err.message || String(err);
      } finally {
        button.disabled = false;
        paint();
      }
    };
    row.querySelector('.chat-msg-meta').prepend(button);
  }

  function buildMessageRow(item, myId) {
    const mine = Boolean(myId && String(item.sender_identity_id || '') === myId);
    const row = document.createElement('article');
    row.className = mine ? 'chat-msg mine' : 'chat-msg';
    const me = ctx.state.session || {};
    if (!mine && mentioned(item.body, me.authoritative_display_name, me.public_display_name, me.display_name)) {
      row.style.boxShadow = 'inset 3px 0 #f4bf60';
    }

    const meta = document.createElement('div');
    meta.className = 'chat-msg-meta';
    const who = document.createElement('strong');
    const name = item.sender_display_name || 'Someone';
    const identityId = String(item.sender_identity_id || '').trim();
    if (identityId && !item.is_system_authored && typeof ctx.showProfile === 'function') {
      const link = document.createElement('button');
      link.type = 'button';
      link.className = 'person';
      link.textContent = name;
      link.setAttribute('aria-label', 'Open the profile for ' + name);
      link.onclick = () => ctx.showProfile(identityId, name);
      who.append(link);
    } else {
      who.textContent = name;
    }
    meta.append(who);

    if (item.chat_mode && item.chat_mode !== 'say') {
      const modeTag = document.createElement('span');
      modeTag.className = 'chat-mode-tag';
      modeTag.textContent = item.chat_mode;
      meta.append(modeTag);
    }

    const time = formatTime(item);
    if (time) {
      const ts = document.createElement('time');
      ts.textContent = time;
      meta.append(ts);
    }

    const body = document.createElement('p');
    body.textContent = item.body || '';
    if (attachment.visible) showChatImage(body, item, args => ctx.command('audible', args), attachment.report);
    if (item.message_kind === 'chat' && item.message_id && !item.is_system_authored &&
        (!item.room_id || item.room_id === ctx.state.roomId)) row.dataset.chatId = item.message_id;
    row.append(meta, body);
    return row;
  }

  for (const mode of MODES) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'chat-mode-btn';
    btn.setAttribute('role', 'tab');
    btn.dataset.mode = mode.id;
    btn.innerHTML = `<span>${mode.label}</span><small>${mode.range}</small>`;
    btn.addEventListener('click', () => {
      chatMode = mode.id;
      paint();
    });
    modeBar.append(btn);
  }

  const form = document.createElement('form');
  form.className = 'chat-composer';

  const input = document.createElement('textarea');
  input.rows = 2;
  input.placeholder = 'Message this parcel… (Enter to send, Shift+Enter for newline)';

  const sendBtn = document.createElement('button');
  sendBtn.type = 'submit';
  sendBtn.className = 'btn primary';
  sendBtn.textContent = 'Say';

  form.append(input, sendBtn);
  const attachment = attachImage(form, input, (name, args) => ctx.command(name, args), () => {
    renderedNodes.clear();
    renderedState = null;
    list.replaceChildren();
    paint();
  });
  let attachmentRoom = ctx.state.roomId;
  wrap.append(listWrap, errorNote, chatAlerts(list), modeBar, form);
  host.append(wrap);

  list.addEventListener('scroll', () => {
    const nearBottom = list.scrollHeight - list.scrollTop - list.clientHeight < 36;
    if (nearBottom) jumpBtn.classList.add('hidden');
  });

  async function send() {
    const body = input.value.trim();
    const image_base64 = attachment.data;
    if (attachment.loading || (!body && !image_base64) || !ctx.state.roomId || ctx.state.saying) return;
    ctx.state.saying = true;
    ctx.state.chatError = '';
    paint();
    try {
      await ctx.command('send_room_message', {
        room_id: ctx.state.roomId,
        body,
        chat_mode: chatMode,
        ...(image_base64 ? {image_base64} : {}),
      });
      attachment.clear();
      input.value = '';
      await ctx.refreshPlace();
      list.scrollTop = list.scrollHeight;
      jumpBtn.classList.add('hidden');
    } catch (err) {
      ctx.state.chatError = (err && err.message) || 'Message could not be sent.';
    } finally {
      ctx.state.saying = false;
      paint();
    }
  }

  input.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      send();
    }
  });

  form.addEventListener('submit', (event) => {
    event.preventDefault();
    send();
  });

  function paint() {
    for (const btn of modeBar.querySelectorAll('.chat-mode-btn')) {
      const selected = btn.dataset.mode === chatMode;
      btn.classList.toggle('active', selected);
      btn.setAttribute('aria-selected', String(selected));
    }
    const active = MODES.find((m) => m.id === chatMode) || MODES[1];
    sendBtn.textContent = ctx.state.saying ? 'Sending…' : active.label;

    attachment.updatePolicy(ctx.state.chatPolicy);
    const joined = Boolean(ctx.state.roomId);
    if (attachmentRoom !== ctx.state.roomId) {
      attachment.clear();
      attachmentRoom = ctx.state.roomId;
      if (joined) attachment.sync();
    }
    input.disabled = !joined;
    sendBtn.disabled = !joined || Boolean(ctx.state.saying);

    if (ctx.state.chatError) {
      errorNote.textContent = ctx.state.chatError;
      errorNote.classList.remove('hidden');
    } else {
      errorNote.classList.add('hidden');
    }

    if (listHeld()) {
      deferredPaint = true;
      return;
    }
    deferredPaint = false;

    const nearBottom = list.scrollHeight - list.scrollTop - list.clientHeight < 40;
    const prevTop = list.scrollTop;

    const audible = Array.isArray(ctx.state.audible) ? ctx.state.audible : null;
    const spoken = audible
      ? audible.filter(isSaid)
      : (ctx.state.snapshot && Array.isArray(ctx.state.snapshot.messages)
        ? ctx.state.snapshot.messages.filter(isSaid)
        : []);

    if (lastRoom !== ctx.state.roomId) {
      lastRoom = ctx.state.roomId;
      deleted.clear();
      renderedState = null;
      renderedNodes.clear();
      lastCount = 0;
    }

    const myId = String((ctx.state.session && ctx.state.session.identity_id) || '').trim();
    for (const source of [audible, ctx.state.snapshot?.messages]) {
      for (const item of source || []) {
        if (item.message_kind === 'deleted' && item.message_id &&
            (!item.room_id || item.room_id === lastRoom)) deleted.add(item.message_id);
      }
    }
    const canDelete = ctx.moderation?.()?.mute === true;
    for (const [key, row] of renderedNodes) {
      if (deleted.has(row.dataset.chatId)) {
        row.remove();
        renderedNodes.delete(key);
      } else {
        syncDelete(row, lastRoom, canDelete);
      }
    }
    const items = spoken.filter(item => !deleted.has(item.message_id));
    let changed = false;

    if (!ctx.state.roomId) {
      const emptyKey = ctx.state.openingRoom ? 'opening' : `no-room:${ctx.state.placeError || ''}`;
      if (renderedState !== emptyKey) {
        renderedNodes.clear();
        list.replaceChildren();
        const empty = document.createElement('p');
        empty.className = 'muted';
        empty.textContent = ctx.state.openingRoom ? 'Joining a parcel…' : (ctx.state.placeError || 'Pick a parcel.');
        list.append(empty);
        renderedState = emptyKey;
        changed = true;
      }
    } else if (!items.length) {
      // Never wipe already-rendered messages on a transient empty poll for the same room
      if (renderedNodes.size === 0 && renderedState !== 'empty') {
        list.replaceChildren();
        const empty = document.createElement('p');
        empty.className = 'muted';
        empty.textContent = 'Quiet here so far. Say hello!';
        list.append(empty);
        renderedState = 'empty';
        changed = true;
      }
    } else {
      if (renderedState !== 'messages') {
        renderedNodes.clear();
        list.replaceChildren();
        renderedState = 'messages';
      }
      // Keyed append-only reconciliation: existing message DOM nodes are NEVER
      // removed or replaced when a 50-message sliding window advances, so active
      // text selections across chat messages can never be collapsed by polling.
      let appended = 0;
      for (let index = 0; index < items.length; index += 1) {
        const item = items[index];
        const key = messageKey(item, index);
        if (renderedNodes.has(key)) {
          const body = renderedNodes.get(key).querySelector('p');
          const slot = body?.querySelector('.chat-image');
          if (!attachment.visible || !item.has_image) slot?.remove();
          else if (body && !slot) showChatImage(body, item, args => ctx.command('audible', args), attachment.report);
          continue;
        }
        const row = buildMessageRow(item, myId);
        syncDelete(row, lastRoom, canDelete);
        row.dataset.msgKey = key;
        renderedNodes.set(key, row);
        list.append(row);
        appended += 1;
      }
      // Bound DOM size gently only when idle (no selection/pointer) and > 400 rows
      const MAX_ROWS = 400;
      if (!listHeld() && renderedNodes.size > MAX_ROWS) {
        const excess = renderedNodes.size - MAX_ROWS;
        const keysToDrop = [...renderedNodes.keys()].slice(0, excess);
        for (const oldKey of keysToDrop) {
          const oldEl = renderedNodes.get(oldKey);
          if (oldEl && oldEl.parentNode === list) oldEl.remove();
          renderedNodes.delete(oldKey);
        }
      }
      if (appended > 0) changed = true;
    }

    if (changed) {
      if (nearBottom || lastCount === 0) {
        list.scrollTop = list.scrollHeight;
        jumpBtn.classList.add('hidden');
      } else {
        list.scrollTop = prevTop;
        if (renderedNodes.size > lastCount) jumpBtn.classList.remove('hidden');
      }
      lastCount = renderedNodes.size;
    }
  }

  paint();
  return {
    refresh: paint,
    destroy() {
      if (releaseTimer !== null) {
        window.clearTimeout(releaseTimer);
        releaseTimer = null;
      }
      document.removeEventListener('mousedown', onPointerDown, true);
      document.removeEventListener('pointerdown', onPointerDown, true);
      window.removeEventListener('mouseup', releasePointer, true);
      window.removeEventListener('pointerup', releasePointer, true);
      window.removeEventListener('pointercancel', releasePointer, true);
      window.removeEventListener('blur', releasePointer);
      document.removeEventListener('selectionchange', onSelectionChange);
    },
  };
}
