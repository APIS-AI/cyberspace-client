import { infoMark } from '/desk/modules/info.js';

import { chatAlerts, mentioned, pollChat } from '/desk/modules/chat-alerts.js';
import { attachImage, showChatImage } from '/desk/modules/chat-images.js';
export const id = 'chat';
export const title = 'Chat';

export function mount(host, ctx) {
  host.replaceChildren();
  const list = document.createElement('div');
  list.className = 'messages';
  list.setAttribute('aria-live', 'polite');
  const note = document.createElement('p');
  note.className = 'place-status';
  const stream = document.createElement('pre');
  stream.className = 'stream-note';
  stream.hidden = true;
  const latest = document.createElement('button');
  latest.type = 'button';
  latest.className = 'quiet';
  latest.textContent = 'Latest';
  latest.setAttribute('aria-label', 'Read the room stream from the latest mark');
  const modes = document.createElement('div');
  modes.className = 'search-tabs';
  modes.setAttribute('role', 'tablist');
  modes.setAttribute('aria-label', 'How far this carries');
  const form = document.createElement('form');
  form.className = 'composer';
  const input = document.createElement('textarea');
  input.rows = 2;
  input.placeholder = 'Say something in this room';
  const send = document.createElement('button');
  send.type = 'submit';
  send.className = 'solid';
  send.textContent = 'Say';
  form.append(input, send, infoMark('The text box sends that line. The bottom window list opens and closes it. It does not join a room.'));
  const attachment = attachImage(form, input, (name, args) => ctx.command(name, args), () => {
    renderedNodes.clear();
    renderedState = null;
    list.replaceChildren();
    paint();
  });
  let attachmentRoom = ctx.state.roomId;
  host.append(list, note, stream, latest, chatAlerts(list), modes, form);

  let cursor = null;
  let chatMode = 'say';
  const chatModes = [
    { id: 'whisper', label: 'Whisper' },
    { id: 'say', label: 'Say' },
    { id: 'shout', label: 'Shout' },
  ];
  for (const mode of chatModes) {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = mode.label;
    button.setAttribute('role', 'tab');
    button.addEventListener('click', () => {
      chatMode = mode.id;
      paint();
    });
    modes.append(button);
  }
  modes.append(infoMark('It lists what was said, and Whisper, Say, and Shout choose how far the next line carries. Whisper carries 10 meters. Say carries 20. Shout reaches every parcel on this node that hears outside chat.'));
  latest.addEventListener('click', () => {
    pull().catch((err) => showError(err));
  });

  function expiredCursor(err) {
    if (err && err.detail && err.detail.code === 'cursor_expired') return true;
    const text = err && err.message ? String(err.message) : '';
    return text === 'cursor_expired' || text.includes('"cursor_expired"');
  }

  function showError(err) {
    if (expiredCursor(err)) {
      cursor = null;
      stream.hidden = true;
      stream.textContent = '';
      note.textContent = 'That mark in the room log is gone. Reading from the latest one.';
      ctx.state.chatError = '';
      return;
    }
    const message = err && err.message ? err.message : 'That did not go through.';
    ctx.state.chatError = message;
    note.textContent = message;
  }

  function said(item) {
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

  let holdingPointer = false;
  let deferredPaint = false;
  let releaseTimer = null;
  let forceBottom = false;
  let lastRoom = null;
  let renderedState = null;
  const renderedNodes = new Map();
  const sent = [];

  function myName() {
    const session = ctx.state.session || {};
    return String(
      session.authoritative_display_name
      || session.public_display_name
      || session.authoritative_display_name_cached
      || session.public_display_name_cached
      || session.display_name
      || ''
    ).trim();
  }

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

  function scheduleDeferred(delayMs = 300) {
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
      scheduleDeferred(320);
    }
  }

  document.addEventListener('mousedown', onPointerDown, true);
  document.addEventListener('pointerdown', onPointerDown, true);
  window.addEventListener('mouseup', releasePointer, true);
  window.addEventListener('pointerup', releasePointer, true);
  window.addEventListener('pointercancel', releasePointer, true);
  window.addEventListener('blur', releasePointer);
  document.addEventListener('selectionchange', () => {
    if (!deferredPaint || listHeld()) return;
    scheduleDeferred(180);
  });

  function messageKey(item, index) {
    const id = item && (item.message_id || item.id);
    if (id) return `id:${id}`;
    const sender = (item && item.sender_display_name) || '';
    const rawTime = (item && (item.created_at || item.sent_at || item.timestamp)) || '';
    const body = (item && item.body) || '';
    return `idx:${index}|${sender}|${rawTime}|${body}`;
  }

  function buildMessageRow(item) {
    const row = document.createElement('article');
    row.className = 'message';
    if (item.sender_identity_id !== ctx.state.session?.identity_id && mentioned(item.body, myName())) {
      row.style.boxShadow = 'inset 3px 0 #f4bf60';
    }
    const who = document.createElement('strong');
    who.textContent = item.sender_display_name || 'Someone';
    const stamp = formatTime(item);
    const when = document.createElement('time');
    if (stamp) {
      when.textContent = stamp;
      when.style.cssText = 'margin-left: 0.45rem; font-size: 0.72rem; opacity: 0.7;';
    }
    const body = document.createElement('p');
    body.textContent = item.body || '';
    if (attachment.visible) showChatImage(body, item, args => ctx.command('audible', args), attachment.report);
    row.append(who);
    if (stamp) row.append(when);
    row.append(body);
    return row;
  }

  function paint() {
    for (const button of modes.querySelectorAll('button')) {
      const selected = chatModes.some((mode) => mode.label === button.textContent && mode.id === chatMode);
      button.setAttribute('aria-selected', selected ? 'true' : 'false');
    }
    const chosen = chatModes.find((mode) => mode.id === chatMode) || chatModes[1];
    send.textContent = chosen.label;
    attachment.updatePolicy(ctx.state.chatPolicy);
    const joined = Boolean(ctx.state.roomId);
    if (attachmentRoom !== ctx.state.roomId) {
      attachment.clear();
      attachmentRoom = ctx.state.roomId;
      if (joined) attachment.sync();
    }
    input.disabled = !joined;
    send.disabled = !joined || Boolean(ctx.state.saying);
    latest.disabled = !joined;
    if (listHeld()) {
      deferredPaint = true;
      return;
    }
    deferredPaint = false;
    const wasAtBottom = forceBottom
      || list.scrollHeight - list.scrollTop - list.clientHeight < 48;
    forceBottom = false;
    const audible = Array.isArray(ctx.state.audible) ? ctx.state.audible : null;
    const items = audible
      ? audible.filter(said)
      : (ctx.state.snapshot && Array.isArray(ctx.state.snapshot.messages)
        ? ctx.state.snapshot.messages.filter(said)
        : []);
    if (audible) pollChat(items, ctx.state.roomId, ctx.state.session?.identity_id, myName());
    const echoesKnown = audible && ctx.state.snapshot && Array.isArray(ctx.state.snapshot.messages)
      ? items.concat(ctx.state.snapshot.messages.filter(said))
      : items;
    if (lastRoom !== ctx.state.roomId) {
      lastRoom = ctx.state.roomId;
      sent.length = 0;
      renderedState = null;
      renderedNodes.clear();
    }
    for (let index = sent.length - 1; index >= 0; index -= 1) {
      const pending = sent[index];
      const arrived = echoesKnown.some((item) => {
        if (pending.message_id && item.message_id) return item.message_id === pending.message_id;
        return item.body === pending.body;
      });
      if (arrived) sent.splice(index, 1);
    }
    const shown = sent.length ? items.concat(sent) : items;
    if (!ctx.state.roomId) {
      if (renderedState !== 'no-room') {
        renderedNodes.clear();
        list.replaceChildren();
        const empty = document.createElement('p');
        empty.className = 'empty';
        empty.textContent = 'Choose a room.';
        empty.append(infoMark('Joining is the step that puts you in a room.'));
        list.append(empty);
        renderedState = 'no-room';
      }
    } else if (!shown.length) {
      if (renderedNodes.size === 0 && renderedState !== 'empty') {
        list.replaceChildren();
        const empty = document.createElement('p');
        empty.className = 'empty';
        empty.textContent = 'Nothing has been said in this room yet.';
        list.append(empty);
        renderedState = 'empty';
      }
    } else {
      if (renderedState !== 'messages') {
        renderedNodes.clear();
        list.replaceChildren();
        renderedState = 'messages';
      }
      let appended = 0;
      for (let index = 0; index < shown.length; index += 1) {
        const item = shown[index];
        const key = messageKey(item, index);
        if (renderedNodes.has(key)) {
          const body = renderedNodes.get(key).querySelector('p');
          const slot = body?.querySelector('.chat-image');
          if (!attachment.visible || !item.has_image) slot?.remove();
          else if (body && !slot) showChatImage(body, item, args => ctx.command('audible', args), attachment.report);
          continue;
        }
        const row = buildMessageRow(item);
        row.dataset.msgKey = key;
        renderedNodes.set(key, row);
        list.append(row);
        appended += 1;
      }
      if (!listHeld() && renderedNodes.size > 400) {
        const excess = renderedNodes.size - 400;
        for (const oldKey of [...renderedNodes.keys()].slice(0, excess)) {
          const oldEl = renderedNodes.get(oldKey);
          if (oldEl && oldEl.parentNode === list) oldEl.remove();
          renderedNodes.delete(oldKey);
        }
      }
      if (appended > 0 && wasAtBottom) list.scrollTop = list.scrollHeight;
    }
    if (ctx.state.chatError) note.textContent = ctx.state.chatError;
  }

  async function pull(fromNow) {
    if (!ctx.state.roomId) return;
    const payload = !fromNow && cursor
      ? { name: 'room_messages', cursor }
      : { name: 'room_messages', start_at_now: true };
    let result;
    try {
      result = await ctx.command('stream', payload);
    } catch (err) {
      if (!fromNow && expiredCursor(err)) {
        cursor = null;
        note.textContent = 'That mark in the room log is gone. Reading from the latest one.';
        ctx.state.chatError = '';
        await pull(true);
        return;
      }
      showError(err);
      return;
    }
    cursor = result && result.next_cursor && typeof result.next_cursor === 'object'
      ? result.next_cursor
      : null;
    const count = result && Array.isArray(result.items) ? result.items.length : 0;
    stream.hidden = true;
    stream.textContent = '';
    ctx.state.chatError = '';
    note.textContent = count ? `${count} new in the room stream.` : 'You are at the latest mark.';
  }

  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const body = input.value.trim();
    const image_base64 = attachment.data;
    if (attachment.loading || (!body && !image_base64) || !ctx.state.roomId || ctx.state.saying) return;
    ctx.state.saying = true;
    paint();
    ctx.command('send_room_message', { room_id: ctx.state.roomId, body, chat_mode: chatMode, ...(image_base64 ? {image_base64} : {}) }).then((result) => {
      attachment.clear();
      input.value = '';
      ctx.state.chatError = '';
      note.textContent = '';
      const messageId = result && (result.message_id || (result.message && result.message.message_id));
      if (!image_base64) sent.push({ message_id: messageId || null, sender_display_name: myName() || 'You', body, message_kind: 'chat', timestamp: new Date().toISOString() });
      if (sent.length > 20) sent.splice(0, sent.length - 20);
      forceBottom = true;
      paint();
      return ctx.refreshPlace();
    }).catch((err) => {
      showError(err);
    }).finally(() => {
      ctx.state.saying = false;
      paint();
    });
  });

  paint();
  return {
    refresh: paint,
    destroy() {},
  };
}
