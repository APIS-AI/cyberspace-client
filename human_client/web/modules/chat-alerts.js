// One chat feed per Studio document. Keep message IDs only, never chat bodies.
let scope, feed, badge, sound, audio, title;
let unread = 0, mentions = 0, dockCount = 0;
export const unreadCount = () => unread;
const seen = new Set();
const key = 'studio.chat.mentionSound';

function reading() {
  return feed?.isConnected && feed.getClientRects().length && !document.hidden &&
    document.hasFocus() && feed.scrollHeight - feed.scrollTop - feed.clientHeight < 48;
}

function paint() {
  const label = unread + ' unread' + (mentions ? ' · ' + mentions + ' @' : '');
  if (badge) {
    badge.hidden = !unread;
    badge.textContent = label + ' ↓';
  }
  if (dockCount !== unread) {
    dockCount = unread;
    window.dispatchEvent(new Event('chat-unread'));
  }
  if (title === undefined) title = document.title;
  document.title = unread ? '(' + label + ') ' + title : title;
}

function checkRead() {
  if (unread && reading()) {
    unread = mentions = 0;
    paint();
  }
}
window.addEventListener('focus', checkRead);
document.addEventListener('visibilitychange', checkRead);

function unlock() {
  if (!sound?.checked || !window.AudioContext) return;
  try {
    audio ||= new AudioContext();
    if (audio.state === 'suspended') audio.resume().catch(() => {});
  } catch { /* Audio may be blocked by the browser. */ }
}
document.addEventListener('pointerdown', unlock);
document.addEventListener('keydown', unlock);

function chime() {
  if (!sound?.checked || audio?.state !== 'running') return;
  const tone = audio.createOscillator(), gain = audio.createGain(), t = audio.currentTime;
  tone.frequency.value = 740;
  gain.gain.setValueAtTime(0.05, t);
  gain.gain.exponentialRampToValueAtTime(0.0001, t + 0.18);
  tone.connect(gain).connect(audio.destination);
  tone.start(t);
  tone.stop(t + 0.19);
}

const resize = new ResizeObserver(checkRead);

export function chatAlerts(list) {
  resize.disconnect();
  resize.observe(list);
  feed?.removeEventListener('scroll', checkRead);
  feed = list;
  feed.addEventListener('scroll', checkRead);
  const bar = document.createElement('div');
  bar.style.cssText = 'display:flex;align-items:center;gap:8px;flex-wrap:wrap;font-size:0.85rem';
  const label = document.createElement('label');
  sound = document.createElement('input');
  sound.type = 'checkbox';
  try { sound.checked = localStorage.getItem(key) === 'on'; } catch {}
  sound.onchange = () => {
    try { localStorage.setItem(key, sound.checked ? 'on' : 'off'); } catch {}
    unlock();
  };
  label.append(sound, ' Mention sound');
  badge = document.createElement('button');
  badge.type = 'button';
  badge.setAttribute('aria-live', 'polite');
  badge.onclick = () => { feed.scrollTop = feed.scrollHeight; checkRead(); };
  bar.append(label, badge);
  paint();
  requestAnimationFrame(checkRead);
  return bar;
}

function namesOf(name) {
  const full = String(name || '').normalize('NFKC').toLowerCase().replace(/^[^\p{L}\p{N}_]+/u, '').trim();
  return [full, full.split(/\s/)[0]].filter(Boolean);
}

export function mentioned(body, ...names) {
  const line = String(body || '').normalize('NFKC').toLowerCase();
  return names.flatMap(namesOf).some(name => {
    const literal = name.replace(/[.*+?^$()|[\]\\]/g, '\\$&');
    return new RegExp('(?:^|[^\\p{L}\\p{N}_@])@' + literal + '(?![\\p{L}\\p{N}_])', 'u').test(line);
  });
}

export function pollChat(items, room, self, ...names) {
  const next = JSON.stringify([room, self]);
  const initial = next !== scope;
  if (initial) {
    seen.clear();
    scope = next;
    unread = mentions = 0;
  }
  let ring = false;
  const visible = reading();
  for (const item of items) {
    const id = item.message_id;
    if (!id || seen.has(id)) continue;
    seen.add(id);
    const sender = item.sender_identity_id || item.profile_id;
    if (initial || !sender || sender === self || item.is_system_authored ||
        (item.message_kind && !['chat', 'chat_image'].includes(item.message_kind))) continue;
    const ping = mentioned(item.body, ...names);
    ring ||= ping;
    if (!visible) {
      unread++;
      if (ping) mentions++;
    }
  }
  while (seen.size > 1000) seen.delete(seen.values().next().value);
  paint();
  if (ring) chime();
}
