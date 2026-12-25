const STORAGE_KEY = 'cyberspace.desk.windows.v1';
const DEFAULT_OPEN = new Set(['place', 'rooms', 'people', 'chat']);

const registry = new Map();
const mounted = new Map();
const deferredRefresh = new Set();
let pointerDown = false;
let flushTimer = null;
let lastDockSig = '';
let dockDirty = false;
let selectionListenerBound = false;
let frames = {};
let topZ = 1;
let desktopEl = null;
let dockEl = null;
let ctx = null;

export function register(panel) {
  if (!panel || typeof panel.id !== 'string' || typeof panel.mount !== 'function') return;
  registry.set(panel.id, {
    id: panel.id,
    title: String(panel.title || panel.id),
    mount: panel.mount,
    dock: panel.dock !== false,
  });
}

export function has(id) {
  return registry.has(id);
}

export function setTitle(id, title) {
  const panel = registry.get(id);
  if (!panel) return;
  panel.title = String(title || id);
  const live = mounted.get(id);
  if (live) {
    const heading = live.el.querySelector('h2');
    if (heading) heading.textContent = panel.title;
    live.el.setAttribute('aria-label', panel.title);
  }
  paintDock();
}

export function noteDock() {
  if (dockEl) paintDock();
}

export function openPanel(id) {
  openWindow(id);
}

export function drop(id) {
  if (!registry.has(id)) return;
  close(id);
  registry.delete(id);
  delete frames[id];
  save();
  paintDock();
}

function gridSize() {
  const root = Number.parseFloat(getComputedStyle(document.documentElement).fontSize);
  return Number.isFinite(root) && root > 0 ? root * 1.5 : 24;
}

function snap(value) {
  const step = gridSize();
  return Math.round(value / step) * step;
}

function desktopBounds() {
  if (desktopEl) void desktopEl.offsetWidth;
  const rect = desktopEl ? desktopEl.getBoundingClientRect() : { width: 0, height: 0 };
  return {
    w: rect.width || window.innerWidth || 960,
    h: rect.height || Math.max(480, (window.innerHeight || 800) - 160),
  };
}

function clamp(frame, bounds) {
  const step = gridSize();
  const minW = step * 8;
  const minH = step * 6;
  const maxW = Math.max(minW, bounds.w);
  const maxH = Math.max(minH, bounds.h);
  frame.w = Math.min(Math.max(frame.w, minW), maxW);
  frame.h = Math.min(Math.max(frame.h, minH), maxH);
  frame.x = Math.min(Math.max(0, frame.x), Math.max(0, bounds.w - frame.w));
  frame.y = Math.min(Math.max(0, frame.y), Math.max(0, bounds.h - frame.h));
}

function initial(id, bounds, z, fresh) {
  const step = gridSize();
  const wide = bounds.w >= 720;
  const open = fresh && ((wide && DEFAULT_OPEN.has(id)) || (!wide && (id === 'place' || id === 'chat')));
  let x = step * 2;
  let y = step * 2;
  let w = Math.min(bounds.w - step * 2, step * 16);
  let h = Math.min(bounds.h - step * 2, step * 14);
  if (id === 'place') {
    x = wide ? snap(bounds.w * 0.2) : step;
    y = step;
    w = wide ? snap(bounds.w * 0.58) : snap(bounds.w - step * 2);
    h = wide ? snap(Math.max(step * 8, bounds.h * 0.56)) : snap(Math.max(step * 8, bounds.h * 0.52));
  } else if (id === 'chat') {
    x = wide ? snap(bounds.w * 0.2) : step;
    y = wide ? snap(bounds.h * 0.6) : snap(bounds.h * 0.56);
    w = wide ? snap(bounds.w * 0.58) : snap(bounds.w - step * 2);
    h = snap(Math.max(step * 8, bounds.h * 0.36));
  } else if (id === 'rooms') {
    x = step;
    y = step;
    w = snap(Math.max(step * 8, bounds.w * 0.18));
    h = snap(Math.max(step * 6, bounds.h * 0.62));
  } else if (id === 'people') {
    x = snap(bounds.w * 0.8);
    y = step;
    w = snap(Math.max(step * 8, bounds.w * 0.18));
    h = snap(Math.max(step * 6, bounds.h * 0.5));
  } else if (id === 'parcel') {
    x = snap(bounds.w * 0.28);
    y = snap(bounds.h * 0.16);
    w = snap(Math.max(step * 12, Math.min(bounds.w * 0.42, step * 18)));
    h = snap(Math.max(step * 10, Math.min(bounds.h * 0.7, step * 16)));
  }
  const frame = { x, y, w, h, z, open, full: false };
  clamp(frame, bounds);
  return frame;
}

function number(value, fallback) {
  const next = Number(value);
  return Number.isFinite(next) ? next : fallback;
}

function load() {
  frames = {};
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || 'null');
    const windows = saved && saved.windows;
    if (!windows || typeof windows !== 'object') return;
    for (const [id, item] of Object.entries(windows)) {
      if (!item || typeof item !== 'object') continue;
      frames[id] = {
        x: number(item.x, 0),
        y: number(item.y, 0),
        w: number(item.w, 360),
        h: number(item.h, 280),
        z: number(item.z, 1),
        open: Boolean(item.open),
        full: Boolean(item.full),
      };
      if (frames[id].z > topZ) topZ = frames[id].z;
    }
  } catch {
    frames = {};
  }
}

function seed(fresh) {
  const bounds = desktopBounds();
  for (const id of registry.keys()) {
    if (!frames[id]) frames[id] = initial(id, bounds, ++topZ, fresh || id === 'chat');
  }
}

function save() {
  const windows = {};
  for (const [id, frame] of Object.entries(frames)) {
    windows[id] = {
      x: frame.x,
      y: frame.y,
      w: frame.w,
      h: frame.h,
      z: frame.z,
      open: Boolean(frame.open),
      full: Boolean(frame.full),
    };
  }
  localStorage.setItem(STORAGE_KEY, JSON.stringify({ windows }));
}

function publishPlace() {
  if (!ctx) return;
  ctx.place = {
    refresh() {
      refresh('place');
    },
    destroy() {},
  };
}

function apply(id) {
  const live = mounted.get(id);
  const frame = frames[id];
  if (!live || !frame) return;
  live.el.classList.toggle('full', Boolean(frame.full));
  live.el.style.zIndex = String(frame.z || 1);
  if (!frame.full) {
    live.el.style.left = `${frame.x}px`;
    live.el.style.top = `${frame.y}px`;
    live.el.style.width = `${frame.w}px`;
    live.el.style.height = `${frame.h}px`;
  }
  if (live.fill) live.fill.textContent = frame.full ? 'Restore' : 'Fill screen';
}

function raise(id) {
  const frame = frames[id];
  if (!frame) return;
  topZ += 1;
  frame.z = topZ;
  apply(id);
}

function bindDrag(head, id) {
  head.addEventListener('pointerdown', (event) => {
    if (event.button !== undefined && event.button !== 0) return;
    if (event.target.closest('button')) return;
    const frame = frames[id];
    if (!frame || frame.full) return;
    raise(id);
    const startX = event.clientX;
    const startY = event.clientY;
    const originX = frame.x;
    const originY = frame.y;
    head.setPointerCapture(event.pointerId);
    const move = (ev) => {
      frame.x = snap(originX + ev.clientX - startX);
      frame.y = snap(originY + ev.clientY - startY);
      clamp(frame, desktopBounds());
      apply(id);
    };
    const up = () => {
      head.removeEventListener('pointermove', move);
      head.removeEventListener('pointerup', up);
      save();
    };
    head.addEventListener('pointermove', move);
    head.addEventListener('pointerup', up);
  });
}

function bindResize(handle, id) {
  handle.addEventListener('pointerdown', (event) => {
    if (event.button !== undefined && event.button !== 0) return;
    const frame = frames[id];
    if (!frame || frame.full) return;
    event.stopPropagation();
    raise(id);
    const edge = handle.dataset.edge || 'se';
    const startX = event.clientX;
    const startY = event.clientY;
    const origin = { x: frame.x, y: frame.y, w: frame.w, h: frame.h };
    handle.setPointerCapture(event.pointerId);
    const move = (ev) => {
      const dx = ev.clientX - startX;
      const dy = ev.clientY - startY;
      if (edge.includes('e')) frame.w = snap(origin.w + dx);
      if (edge.includes('s')) frame.h = snap(origin.h + dy);
      clamp(frame, desktopBounds());
      apply(id);
    };
    const up = () => {
      handle.removeEventListener('pointermove', move);
      handle.removeEventListener('pointerup', up);
      save();
    };
    handle.addEventListener('pointermove', move);
    handle.addEventListener('pointerup', up);
  });
}

function ensure(id) {
  const panel = registry.get(id);
  const frame = frames[id];
  if (!panel || !frame || !frame.open || !desktopEl) return;
  if (mounted.has(id)) {
    apply(id);
    return;
  }
  const win = document.createElement('section');
  win.className = 'window';
  win.dataset.panel = id;
  win.setAttribute('role', 'region');
  win.setAttribute('aria-label', panel.title);
  const head = document.createElement('div');
  head.className = 'window-head';
  const title = document.createElement('h2');
  title.textContent = panel.title;
  const actions = document.createElement('div');
  actions.className = 'window-actions';
  const fill = document.createElement('button');
  fill.type = 'button';
  fill.className = 'quiet';
  fill.textContent = 'Fill screen';
  fill.setAttribute('aria-label', `Fill the screen with ${panel.title}`);
  fill.addEventListener('click', () => toggleFull(id));
  const closeButton = document.createElement('button');
  closeButton.type = 'button';
  closeButton.className = 'window-close';
  closeButton.textContent = '\u00d7';
  closeButton.title = 'Close';
  closeButton.setAttribute('aria-label', `Close ${panel.title}`);
  closeButton.addEventListener('click', () => close(id));
  actions.append(fill, closeButton);
  head.append(title, actions);
  const body = document.createElement('div');
  body.className = id === 'place' ? 'window-body place' : id === 'chat' ? 'window-body chat' : 'window-body';
  const edges = ['e', 's', 'se'].map((edge) => {
    const grip = document.createElement('div');
    grip.className = `resize ${edge}`;
    grip.dataset.edge = edge;
    grip.title = edge === 'se' ? 'Drag this corner to resize' : 'Drag this edge to resize';
    return grip;
  });
  win.append(head, body, ...edges);
  desktopEl.append(win);
  bindSelectionResume();
  bindDrag(head, id);
  for (const grip of edges) bindResize(grip, id);
  win.addEventListener('focusout', (event) => {
    const next = event.relatedTarget;
    if (next && win.contains(next)) return;
    scheduleDeferredFlush(220);
  });
  win.addEventListener('pointerdown', () => raise(id));
  const handle = panel.mount(body, ctx) || {};
  mounted.set(id, {
    el: win,
    fill,
    refresh: typeof handle.refresh === 'function' ? handle.refresh : () => {},
    destroy: typeof handle.destroy === 'function' ? handle.destroy : () => {},
  });
  apply(id);
}

function close(id) {
  const live = mounted.get(id);
  if (live) {
    live.destroy();
    live.el.remove();
    mounted.delete(id);
  }
  if (frames[id]) {
    frames[id].open = false;
    frames[id].full = false;
  }
  if (String(id).startsWith('iface-')) {
    const prefix = `${id}-`;
    for (const key of [...registry.keys()]) {
      if (key.startsWith(prefix)) close(key);
    }
  }
  save();
  paintDock();
}

function toggleFull(id) {
  const frame = frames[id];
  if (!frame) return;
  frame.open = true;
  frame.full = !frame.full;
  ensure(id);
  raise(id);
  save();
  paintDock();
}

function openWindow(id) {
  if (!registry.has(id)) return;
  if (!frames[id]) frames[id] = initial(id, desktopBounds(), ++topZ, false);
  frames[id].open = true;
  ensure(id);
  raise(id);
  save();
  paintDock();
}

function bindDockSlide(strip) {
  let originX = 0;
  let originScroll = 0;
  let tracking = false;
  let sliding = false;

  const finish = () => {
    if (!tracking) return;
    tracking = false;
    window.removeEventListener('pointerup', finish);
    window.removeEventListener('pointercancel', finish);
    strip.classList.remove('sliding');
    if (!sliding) return;
    const swallow = (click) => {
      click.preventDefault();
      click.stopPropagation();
      strip.removeEventListener('click', swallow, true);
    };
    strip.addEventListener('click', swallow, true);
  };
  strip.addEventListener('pointerdown', (event) => {
    if (event.pointerType && event.pointerType !== 'mouse') return;
    if (event.button !== undefined && event.button !== 0) return;
    if (strip.scrollWidth <= strip.clientWidth + 1) return;
    tracking = true;
    sliding = false;
    originX = event.clientX;
    originScroll = strip.scrollLeft;
    window.addEventListener('pointerup', finish);
    window.addEventListener('pointercancel', finish);
  });
  strip.addEventListener('pointermove', (event) => {
    if (!tracking) return;
    const dx = event.clientX - originX;
    if (!sliding && Math.abs(dx) < 6) return;
    sliding = true;
    strip.classList.add('sliding');
    if (!strip.hasPointerCapture(event.pointerId)) strip.setPointerCapture(event.pointerId);
    strip.scrollLeft = originScroll - dx;
  });
  strip.addEventListener('pointerup', finish);
  strip.addEventListener('pointercancel', finish);
  strip.addEventListener('wheel', (event) => {
    if (strip.scrollWidth <= strip.clientWidth + 1) return;
    const delta = Math.abs(event.deltaX) > Math.abs(event.deltaY) ? event.deltaX : event.deltaY;
    if (!delta) return;
    strip.scrollLeft += delta;
    event.preventDefault();
  }, { passive: false });
}
function paintDock() {
  if (!dockEl) return;
  if (pointerDown || hasActiveSelection()) {
    dockDirty = true;
    return;
  }
  const items = [];
  for (const [id, panel] of registry) {
    if (panel.dock === false) continue;
    const open = Boolean(frames[id] && frames[id].open);
    items.push({ id, panel, open });
  }
  const sig = items.map((item) => `${item.id}:${item.panel.title}:${item.open ? 1 : 0}`).join('|');
  if (sig === lastDockSig && dockEl.querySelector('.dock-strip')) return;
  lastDockSig = sig;
  dockDirty = false;
  const previous = dockEl.querySelector('.dock-strip');
  const scroll = previous ? previous.scrollLeft : 0;
  dockEl.replaceChildren();
  const label = document.createElement('span');
  label.className = 'dock-label';
  label.textContent = 'Windows';
  const strip = document.createElement('div');
  strip.className = 'dock-strip';
  for (const { id, panel, open } of items) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = open ? 'quiet on' : 'quiet';
    button.textContent = panel.title;
    button.setAttribute('aria-pressed', open ? 'true' : 'false');
    button.setAttribute('aria-label', open ? `Close ${panel.title}` : `Open ${panel.title}`);
    button.addEventListener('click', () => {
      if (frames[id] && frames[id].open) close(id);
      else openWindow(id);
    });
    strip.append(button);
  }
  dockEl.append(label, strip);
  bindDockSlide(strip);
  strip.scrollLeft = scroll;
}
export function mount(desktop, dock, deskCtx) {
  if (desktopEl) return;
  desktopEl = desktop;
  dockEl = dock;
  ctx = deskCtx;
  const fresh = !localStorage.getItem(STORAGE_KEY);
  load();
  seed(fresh);
  publishPlace();
  for (const id of registry.keys()) ensure(id);
  paintDock();
  save();
  window.addEventListener('resize', () => {
    const bounds = desktopBounds();
    for (const [id, frame] of Object.entries(frames)) {
      if (!frame.full) clamp(frame, bounds);
      apply(id);
    }
  });
}

export function reset() {
  for (const live of mounted.values()) {
    live.destroy();
    live.el.remove();
  }
  mounted.clear();
  frames = {};
  topZ = 1;
  localStorage.removeItem(STORAGE_KEY);
  seed(true);
  for (const id of registry.keys()) ensure(id);
  publishPlace();
  paintDock();
  save();
}

function selectionTouches(el) {
  if (!el) return false;
  const selection = window.getSelection ? window.getSelection() : null;
  if (!selection || selection.isCollapsed || !selection.rangeCount) return false;
  const anchor = selection.anchorNode;
  const focus = selection.focusNode;
  if ((anchor && el.contains(anchor)) || (focus && el.contains(focus))) return true;
  if (typeof selection.containsNode === 'function' && selection.containsNode(el, true)) return true;
  try {
    const range = selection.getRangeAt(0);
    if (range && typeof range.intersectsNode === 'function' && range.intersectsNode(el)) return true;
  } catch {
    // ignore range errors
  }
  return false;
}

function hasActiveSelection() {
  const selection = window.getSelection ? window.getSelection() : null;
  return Boolean(selection && !selection.isCollapsed && selection.rangeCount > 0);
}

function isEditableControl(el) {
  if (!el || el.nodeType !== 1) return false;
  const tag = String(el.tagName || '').toUpperCase();
  if (tag === 'INPUT') {
    const type = String(el.type || 'text').toLowerCase();
    return !['button', 'submit', 'reset', 'checkbox', 'radio', 'file', 'image'].includes(type);
  }
  return tag === 'TEXTAREA' || tag === 'SELECT' || Boolean(el.isContentEditable);
}

function panelHasFocusedEditable(el) {
  const active = document.activeElement;
  return Boolean(el && active && el.contains(active) && isEditableControl(active));
}

function refreshBlocked(id, live) {
  if (!live || !live.el) return false;
  if (pointerDown || selectionTouches(live.el) || hasActiveSelection()) return true;
  if (id !== 'chat' && panelHasFocusedEditable(live.el)) return true;
  return false;
}

function flushDeferred() {
  if (pointerDown) return;
  if (dockDirty && !hasActiveSelection()) {
    dockDirty = false;
    paintDock();
  }
  if (!deferredRefresh.size) return;
  for (const id of Array.from(deferredRefresh)) {
    const live = mounted.get(id);
    if (!live) {
      deferredRefresh.delete(id);
      continue;
    }
    if (refreshBlocked(id, live)) continue;
    deferredRefresh.delete(id);
    if (typeof live.refresh === 'function') live.refresh();
  }
}

function scheduleDeferredFlush(delayMs = 280) {
  if (flushTimer !== null) window.clearTimeout(flushTimer);
  flushTimer = window.setTimeout(() => {
    flushTimer = null;
    flushDeferred();
  }, delayMs);
}

function bindSelectionResume() {
  if (selectionListenerBound) return;
  selectionListenerBound = true;
  const onDown = (event) => {
    if (event.button === undefined || event.button === 0) {
      pointerDown = true;
      if (flushTimer !== null) {
        window.clearTimeout(flushTimer);
        flushTimer = null;
      }
    }
  };
  const onUp = () => {
    if (!pointerDown) return;
    pointerDown = false;
    scheduleDeferredFlush(320);
  };
  document.addEventListener('pointerdown', onDown, true);
  document.addEventListener('mousedown', onDown, true);
  window.addEventListener('mouseup', onUp, true);
  window.addEventListener('pointerup', onUp, true);
  window.addEventListener('pointercancel', onUp, true);
  window.addEventListener('blur', onUp);
  document.addEventListener('selectionchange', () => {
    if (!pointerDown && !hasActiveSelection()) scheduleDeferredFlush(180);
  });
}

export function refresh(id) {
  const live = mounted.get(id);
  if (!live || typeof live.refresh !== 'function') return;
  if (refreshBlocked(id, live)) {
    deferredRefresh.add(id);
    bindSelectionResume();
    return;
  }
  deferredRefresh.delete(id);
  live.refresh();
}

export async function attachDeclared(plugins, panelId) {
  let added = false;
  for (const plugin of plugins || []) {
    const id = panelId(plugin);
    if (!id || registry.has(id)) continue;
    let mod;
    try {
      mod = await import(`/desk/panels/${id}.js`);
    } catch {
      continue;
    }
    if (!mod || mod.id !== id || typeof mod.mount !== 'function') continue;
    register(mod);
    if (!frames[id]) {
      frames[id] = initial(id, desktopBounds(), ++topZ, false);
      added = true;
    }
  }
  if (added) {
    save();
    paintDock();
  }
  return added;
}
