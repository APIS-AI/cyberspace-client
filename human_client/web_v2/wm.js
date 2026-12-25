let storageKey = 'cyberspace.v2.windows.v1';

const registry = new Map();
const mounted = new Map();
const deferredRefreshes = new Map();
const dirtyPanels = new Set();
let pointerDown = false;
let dockDirty = false;
let lastDockSig = '';
let flushTimer = null;
let selectionWatchInstalled = false;
let frames = {};
let topZ = 10;
let activeId = null;
let desktopEl = null;
let dockEl = null;
let launcherBodyEl = null;
let ctx = null;

const CATEGORY_ORDER = [
  { id: 'core', label: 'Core' },
  { id: 'world', label: 'World & Space' },
  { id: 'social', label: 'Social & Governance' },
  { id: 'plugin', label: 'Plugins (UI, Sound & Rendering)' },
];

export function register(panel) {
  if (!panel || typeof panel.id !== 'string' || typeof panel.mount !== 'function') return;
  registry.set(panel.id, {
    id: panel.id,
    title: String(panel.title || panel.id),
    category: panel.category || 'core',
    kind: panel.kind || 'ui',
    description: String(panel.description || ''),
    defaultOpen: Boolean(panel.defaultOpen),
    dock: panel.dock !== false,
    preservesFocus: Boolean(panel.preservesFocus),
    badge: typeof panel.badge === 'function' ? panel.badge : null,
    mount: panel.mount,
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
    const h2 = live.el.querySelector('.win-title');
    if (h2) h2.textContent = panel.title;
    live.el.setAttribute('aria-label', panel.title);
  }
  paintDock();
  paintLauncher();
}

export function drop(id) {
  if (!registry.has(id)) return;
  close(id);
  registry.delete(id);
  delete frames[id];
  save();
  paintDock();
  paintLauncher();
}

function bounds() {
  if (desktopEl) void desktopEl.offsetWidth;
  const rect = desktopEl ? desktopEl.getBoundingClientRect() : { width: 0, height: 0 };
  return {
    w: Math.max(320, rect.width || window.innerWidth || 1024),
    h: Math.max(320, rect.height || Math.max(480, (window.innerHeight || 800) - 120)),
  };
}

function clamp(frame, b) {
  const minW = 240;
  const minH = 180;
  frame.w = Math.min(Math.max(frame.w, minW), b.w);
  frame.h = Math.min(Math.max(frame.h, minH), b.h);
  frame.x = Math.min(Math.max(0, frame.x), Math.max(0, b.w - frame.w));
  frame.y = Math.min(Math.max(0, frame.y), Math.max(0, b.h - frame.h));
}

const coreWindows = ['place', 'rooms', 'chat', 'people'];

function peopleLayout(id, b, pad) {
  if (b.w >= 860 && b.h >= 396) {
    const left = id === 'place' || id === 'rooms';
    const top = id === 'place' || id === 'chat';
    const width = Math.floor((b.w - 3 * pad) * 0.56);
    const height = Math.min(b.h - 3 * pad - 180, Math.floor((b.h - 3 * pad) * 0.60));
    return {
      x: left ? pad : width + 2 * pad, y: top ? pad : height + 2 * pad,
      w: left ? width : b.w - width - 3 * pad, h: top ? height : b.h - height - 3 * pad,
    };
  }
  // Keep chat and the roster together. Leave the directory in the dock on short screens.
  const gap = b.h >= 396 ? pad : 4;
  const directory = b.h >= 600;
  const offset = directory ? Math.floor((b.h - 4 * gap) * 0.33) + gap : 0;
  const available = b.h - offset - 3 * gap;
  const peopleHeight = Math.max(180, Math.floor(available * 0.42));
  if (id === 'rooms' || (id === 'place' && !directory)) return null;
  const h = id === 'place' ? offset - gap : id === 'people' ? peopleHeight : available - peopleHeight;
  const y = id === 'place' ? gap : id === 'people' ? gap + offset : 2 * gap + offset + peopleHeight;
  return { x: pad, y, w: b.w - 2 * pad, h };
}

function initialFrame(id, b, z, fresh, legacy = false) {
  const panel = registry.get(id);
  const wide = b.w >= 860;
  const pad = 12;
  const withPeople = !legacy && registry.get('people')?.defaultOpen && coreWindows.includes(id);
  const slot = withPeople && peopleLayout(id, b, pad);
  const open = fresh && panel.defaultOpen && (withPeople ? Boolean(slot) : id !== 'people' && (wide || id === 'place' || id === 'chat'));
  if (slot) {
    const frame = { ...slot, z, open, minimized: false, full: false };
    clamp(frame, b);
    return frame;
  }

  let x = pad + 32;
  let y = pad + 28;
  let w = Math.min(b.w - pad * 2, 460);
  let h = Math.min(b.h - pad * 2, 420);

  if (panel?.category === 'action') {
    x = Math.max(pad, b.w - w - 40);
    y = Math.max(pad, (b.h - h) / 2);
  } else if (id === 'place') {
    x = pad;
    y = pad;
    w = wide ? Math.floor((b.w - pad * 3) * 0.62) : b.w - pad * 2;
    h = wide ? b.h - pad * 2 : Math.floor((b.h - pad * 3) * 0.54);
  } else if (id === 'chat') {
    const leftW = Math.floor((b.w - pad * 3) * 0.62);
    x = wide ? pad * 2 + leftW : pad;
    y = wide ? pad : pad * 2 + Math.floor((b.h - pad * 3) * 0.54);
    w = wide ? b.w - x - pad : b.w - pad * 2;
    h = wide ? Math.floor((b.h - pad * 3) * 0.64) : b.h - y - pad;
  } else if (id === 'rooms' || id === 'people') {
    const leftW = Math.floor((b.w - pad * 3) * 0.62);
    const chatH = Math.floor((b.h - pad * 3) * 0.64);
    x = wide ? pad * 2 + leftW : pad;
    y = wide ? pad * 2 + chatH : pad + 24;
    w = wide ? b.w - x - pad : b.w - pad * 2;
    h = wide ? b.h - y - pad : Math.floor(b.h * 0.45);
  } else if (panel && panel.category === 'plugin') {
    x = Math.min(b.w - 480 - pad, Math.max(pad, Math.floor(b.w * 0.14)));
    y = Math.max(pad, Math.floor(b.h * 0.1));
    w = Math.min(b.w - pad * 2, panel.kind === 'render' ? 680 : 480);
    h = Math.min(b.h - pad * 2, panel.kind === 'render' ? 480 : 380);
  }

  const frame = { x, y, w, h, z, open, minimized: false, full: false };
  clamp(frame, b);
  return frame;
}

let sessionStorageKey;
export function reloadOnLeave() {
  return Boolean(sessionStorageKey);
}

export function configureStorage(keyForSession) {
  if (desktopEl) throw new Error('Workspace already mounted');
  sessionStorageKey = keyForSession;
}

export function snapshot() {
  return { windows: structuredClone(frames), bounds: bounds() };
}

function load(savedLayout) {
  frames = {};
  try {
    const saved = savedLayout ?? JSON.parse(localStorage.getItem(storageKey) || 'null');
    if (!saved || !saved.windows || typeof saved.windows !== 'object') return;
    for (const [id, item] of Object.entries(saved.windows)) {
      if (!item || typeof item !== 'object') continue;
      frames[id] = {
        x: Number.isFinite(Number(item.x)) ? Number(item.x) : 16,
        y: Number.isFinite(Number(item.y)) ? Number(item.y) : 16,
        w: Number.isFinite(Number(item.w)) ? Number(item.w) : 420,
        h: Number.isFinite(Number(item.h)) ? Number(item.h) : 340,
        z: Number.isFinite(Number(item.z)) ? Number(item.z) : 10,
        open: Boolean(item.open),
        minimized: Boolean(item.minimized),
        full: Boolean(item.full),
      };
      if (frames[id].z > topZ) topZ = frames[id].z;
    }
    // Upgrade only the untouched, auto-saved starter desktop. Named layouts are explicit.
    if (!savedLayout && !saved.peopleLayout && registry.get('people')?.defaultOpen) {
      const b = bounds();
      const untouched = coreWindows.every(id => {
        const prior = initialFrame(id, b, 0, true, true);
        return frames[id] && ['x','y','w','h','open','minimized','full'].every(k => frames[id][k] === prior[k]);
      });
      if (untouched && !Object.entries(frames).some(([id, f]) => !coreWindows.includes(id) && f.open)) {
        for (const id of coreWindows) frames[id] = initialFrame(id, b, frames[id].z, true);
      }
    }
  } catch {
    frames = {};
  }
}

function save() {
  try {
    localStorage.setItem(storageKey, JSON.stringify({ windows: frames, peopleLayout: true }));
  } catch {
    // ignore storage quota errors
  }
}

function applyFrame(id) {
  const live = mounted.get(id);
  const frame = frames[id];
  if (!live || !frame) return;
  live.el.classList.toggle('maximized', Boolean(frame.full));
  live.el.classList.toggle('minimized', Boolean(frame.minimized));
  const visible = !frame.minimized;
  if (live.visible !== visible) {
    live.visible = visible;
    live.onVisibility?.(visible);
  }
  live.el.classList.toggle('active', activeId === id);
  live.el.style.zIndex = String(frame.z || 10);
  if (!frame.full) {
    live.el.style.left = `${Math.round(frame.x)}px`;
    live.el.style.top = `${Math.round(frame.y)}px`;
    live.el.style.width = `${Math.round(frame.w)}px`;
    live.el.style.height = `${Math.round(frame.h)}px`;
  }
  if (live.expandBtn) {
    live.expandBtn.textContent = frame.full ? 'Restore' : 'Expand';
    live.expandBtn.setAttribute('aria-pressed', String(Boolean(frame.full)));
  }
}

function selectionInNode(node) {
  if (!node || !window.getSelection) return false;
  const selection = window.getSelection();
  if (!selection || selection.isCollapsed || !selection.rangeCount) return false;
  const anchor = selection.anchorNode;
  const focus = selection.focusNode;
  if ((anchor && node.contains(anchor)) || (focus && node.contains(focus))) return true;
  if (typeof selection.containsNode === 'function' && selection.containsNode(node, true)) return true;
  try {
    const range = selection.getRangeAt(0);
    if (range && typeof range.intersectsNode === 'function' && range.intersectsNode(node)) return true;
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

function isRefreshBlocked(id, live, background) {
  if (!live || !live.el) return false;
  const panel = registry.get(id);
  const preservesFocus = Boolean(panel && panel.preservesFocus);
  if (pointerDown || selectionInNode(live.el) || (background && hasActiveSelection())) {
    return true;
  }
  if (!preservesFocus) {
    if (panelHasFocusedEditable(live.el)) return true;
    if (background && dirtyPanels.has(id)) return true;
  }
  return false;
}

function flushDeferredRefreshes() {
  if (pointerDown) return;
  if (dockDirty && !hasActiveSelection()) {
    dockDirty = false;
    paintDock();
  }
  if (!deferredRefreshes.size) return;
  for (const [id, meta] of [...deferredRefreshes.entries()]) {
    const live = mounted.get(id);
    if (!live) {
      deferredRefreshes.delete(id);
      continue;
    }
    const background = Boolean(meta && meta.background);
    if (isRefreshBlocked(id, live, background)) continue;
    deferredRefreshes.delete(id);
    if (!background) dirtyPanels.delete(id);
    if (typeof live.refresh === 'function') live.refresh();
  }
}

function scheduleFlush(delayMs = 280) {
  if (flushTimer !== null) window.clearTimeout(flushTimer);
  flushTimer = window.setTimeout(() => {
    flushTimer = null;
    flushDeferredRefreshes();
  }, delayMs);
}

function installSelectionWatch() {
  if (selectionWatchInstalled) return;
  selectionWatchInstalled = true;
  const onPointerDown = (event) => {
    if (event.button === undefined || event.button === 0) {
      pointerDown = true;
      if (flushTimer !== null) {
        window.clearTimeout(flushTimer);
        flushTimer = null;
      }
    }
  };
  const onPointerUp = () => {
    if (!pointerDown) return;
    pointerDown = false;
    scheduleFlush(320);
  };
  document.addEventListener('pointerdown', onPointerDown, true);
  document.addEventListener('mousedown', onPointerDown, true);
  window.addEventListener('mouseup', onPointerUp, true);
  window.addEventListener('pointerup', onPointerUp, true);
  window.addEventListener('pointercancel', onPointerUp, true);
  window.addEventListener('blur', onPointerUp);
  document.addEventListener('selectionchange', () => {
    if (!pointerDown && !hasActiveSelection()) scheduleFlush(180);
  });
}

function focusWindow(id) {
  const frame = frames[id];
  if (!frame || activeId === id) return;
  activeId = id;
  topZ += 1;
  frame.z = topZ;
  for (const key of mounted.keys()) applyFrame(key);
  paintDock();
}

function bindDrag(head, id) {
  head.addEventListener('pointerdown', (event) => {
    if (event.button !== undefined && event.button !== 0) return;
    if (event.target.closest('button')) return;
    const frame = frames[id];
    if (!frame || frame.full) return;
    focusWindow(id);
    const startX = event.clientX;
    const startY = event.clientY;
    const originX = frame.x;
    const originY = frame.y;
    head.setPointerCapture(event.pointerId);
    const onMove = (ev) => {
      frame.x = originX + (ev.clientX - startX);
      frame.y = originY + (ev.clientY - startY);
      clamp(frame, bounds());
      applyFrame(id);
    };
    const onUp = () => {
      head.removeEventListener('pointermove', onMove);
      head.removeEventListener('pointerup', onUp);
      head.removeEventListener('pointercancel', onUp);
      save();
    };
    head.addEventListener('pointermove', onMove);
    head.addEventListener('pointerup', onUp);
    head.addEventListener('pointercancel', onUp);
  });

  head.addEventListener('dblclick', (event) => {
    if (event.target.closest('button')) return;
    toggleFull(id);
  });
}

function bindResize(handle, id) {
  handle.addEventListener('pointerdown', (event) => {
    if (event.button !== undefined && event.button !== 0) return;
    const frame = frames[id];
    if (!frame || frame.full) return;
    event.stopPropagation();
    focusWindow(id);
    const edge = handle.dataset.edge || 'se';
    const startX = event.clientX;
    const startY = event.clientY;
    const origin = { x: frame.x, y: frame.y, w: frame.w, h: frame.h };
    const b = bounds();
    const minW = 240;
    const minH = 180;
    handle.setPointerCapture(event.pointerId);

    const onMove = (ev) => {
      const dx = ev.clientX - startX;
      const dy = ev.clientY - startY;
      if (edge.includes('e')) frame.w = origin.w + dx;
      if (edge.includes('s')) frame.h = origin.h + dy;
      if (edge.includes('w')) {
        const nextW = Math.max(minW, origin.w - dx);
        frame.x = origin.x + (origin.w - nextW);
        frame.w = nextW;
      }
      if (edge.includes('n')) {
        const nextH = Math.max(minH, origin.h - dy);
        frame.y = origin.y + (origin.h - nextH);
        frame.h = nextH;
      }
      clamp(frame, b);
      applyFrame(id);
    };
    const onUp = () => {
      handle.removeEventListener('pointermove', onMove);
      handle.removeEventListener('pointerup', onUp);
      handle.removeEventListener('pointercancel', onUp);
      save();
    };
    handle.addEventListener('pointermove', onMove);
    handle.addEventListener('pointerup', onUp);
    handle.addEventListener('pointercancel', onUp);
  });
}

function ensureMounted(id) {
  const panel = registry.get(id);
  const frame = frames[id];
  if (!panel || !frame || !frame.open || !desktopEl) return;
  if (mounted.has(id)) {
    applyFrame(id);
    return;
  }

  const win = document.createElement('section');
  win.className = 'win';
  win.dataset.panel = id;
  win.dataset.category = panel.category;
  win.dataset.kind = panel.kind;
  win.setAttribute('role', 'region');
  win.setAttribute('aria-label', panel.title);

  const head = document.createElement('div');
  head.className = 'win-head';

  const titleWrap = document.createElement('div');
  titleWrap.className = 'win-title-wrap';
  const title = document.createElement('h2');
  title.className = 'win-title';
  title.textContent = panel.title;
  titleWrap.append(title);
  if (panel.category === 'plugin') {
    const tag = document.createElement('span');
    tag.className = `kind-tag kind-${panel.kind}`;
    tag.textContent = panel.kind;
    titleWrap.append(tag);
  }

  const actions = document.createElement('div');
  actions.className = 'win-actions';

  const minBtn = document.createElement('button');
  minBtn.type = 'button';
  minBtn.className = 'win-btn';
  minBtn.textContent = '–';
  minBtn.title = 'Minimize';
  minBtn.setAttribute('aria-label', `Minimize ${panel.title}`);
  minBtn.addEventListener('click', () => minimize(id));

  const expandBtn = document.createElement('button');
  expandBtn.type = 'button';
  expandBtn.className = 'win-btn';
  expandBtn.textContent = 'Expand';
  expandBtn.title = 'Expand to fill workspace';
  expandBtn.setAttribute('aria-label', `Expand ${panel.title}`);
  expandBtn.addEventListener('click', () => toggleFull(id));

  const closeBtn = document.createElement('button');
  closeBtn.type = 'button';
  closeBtn.className = 'win-btn win-close';
  closeBtn.textContent = '\u00d7';
  closeBtn.title = 'Close';
  closeBtn.setAttribute('aria-label', `Close ${panel.title}`);
  closeBtn.addEventListener('click', () => close(id));

  actions.append(minBtn, expandBtn, closeBtn);
  head.append(titleWrap, actions);

  const body = document.createElement('div');
  body.className = id === 'place' ? 'win-body place' : id === 'chat' ? 'win-body chat' : 'win-body';

  const edges = ['n', 's', 'e', 'w', 'ne', 'nw', 'se', 'sw'].map((edge) => {
    const grip = document.createElement('div');
    grip.className = `win-resize ${edge}`;
    grip.dataset.edge = edge;
    return grip;
  });

  win.append(head, body, ...edges);
  desktopEl.append(win);

  installSelectionWatch();
  bindDrag(head, id);
  for (const grip of edges) bindResize(grip, id);
  body.addEventListener('input', (event) => {
    if (isEditableControl(event.target)) dirtyPanels.add(id);
  });
  body.addEventListener('change', (event) => {
    if (isEditableControl(event.target)) dirtyPanels.add(id);
  });
  body.addEventListener('submit', () => {
    dirtyPanels.delete(id);
  });
  win.addEventListener('focusout', (event) => {
    const next = event.relatedTarget;
    if (next && win.contains(next)) return;
    scheduleFlush(220);
  });
  win.addEventListener('pointerdown', () => focusWindow(id));

  const handle = panel.mount(body, ctx) || {};
  mounted.set(id, {
    el: win,
    body,
    expandBtn,
    onVisibility: typeof handle.onVisibility === 'function' ? handle.onVisibility : null,
    refresh: typeof handle.refresh === 'function' ? handle.refresh : () => {},
    destroy: typeof handle.destroy === 'function' ? handle.destroy : () => {},
  });
  applyFrame(id);
}

export function openPanel(id) {
  if (!registry.has(id)) return;
  if (!frames[id]) frames[id] = initialFrame(id, bounds(), ++topZ, false);
  frames[id].open = true;
  frames[id].minimized = false;
  ensureMounted(id);
  focusWindow(id);
  save();
  paintDock();
  paintLauncher();
}

export function minimize(id) {
  const frame = frames[id];
  if (!frame) return;
  frame.minimized = true;
  applyFrame(id);
  save();
  paintDock();
}

export function toggleFull(id) {
  const frame = frames[id];
  if (!frame) return;
  frame.open = true;
  frame.minimized = false;
  frame.full = !frame.full;
  ensureMounted(id);
  focusWindow(id);
  save();
  paintDock();
}

export function close(id) {
  const live = mounted.get(id);
  if (live) {
    live.destroy();
    live.el.remove();
    mounted.delete(id);
  }
  dirtyPanels.delete(id);
  deferredRefreshes.delete(id);
  if (frames[id]) {
    frames[id].open = false;
    frames[id].minimized = false;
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
  paintLauncher();
}

export function refresh(id, options = {}) {
  const background = Boolean(options && options.background);
  const live = mounted.get(id);
  if (live && typeof live.refresh === 'function') {
    if (isRefreshBlocked(id, live, background)) {
      const existing = deferredRefreshes.get(id);
      // If any explicit (non-background) refresh was requested, keep background=false
      deferredRefreshes.set(id, { background: existing ? (existing.background && background) : background });
    } else {
      deferredRefreshes.delete(id);
      if (!background) dirtyPanels.delete(id);
      live.refresh();
    }
  }
  paintDock();
}

export function paintDock() {
  if (!dockEl) return;
  if (pointerDown || hasActiveSelection()) {
    dockDirty = true;
    return;
  }
  const pinnedOrder = ['place', 'chat', 'rooms', 'people', 'plugins'];
  const shown = [];
  for (const id of pinnedOrder) {
    if (registry.has(id)) shown.push(registry.get(id));
  }
  for (const [id, panel] of registry) {
    if (pinnedOrder.includes(id) || panel.dock === false) continue;
    const f = frames[id];
    if (panel.category === 'plugin' || (f && f.open)) {
      shown.push(panel);
    }
  }

  const sig = shown.map((panel) => {
    const f = frames[panel.id];
    const isOpen = Boolean(f && f.open && !f.minimized);
    const isMin = Boolean(f && f.open && f.minimized);
    const isAct = activeId === panel.id && isOpen;
    const badgeCount = panel.badge ? Number(panel.badge(ctx)) : 0;
    return `${panel.id}:${panel.title}:${isOpen ? 1 : 0}:${isMin ? 1 : 0}:${isAct ? 1 : 0}:${badgeCount}`;
  }).join('|');
  if (sig === lastDockSig && dockEl.childElementCount === shown.length) return;
  lastDockSig = sig;
  dockDirty = false;

  dockEl.replaceChildren();

  for (const panel of shown) {
    const f = frames[panel.id];
    const isOpen = Boolean(f && f.open && !f.minimized);
    const isMin = Boolean(f && f.open && f.minimized);
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'dock-item';
    if (isOpen) btn.classList.add('open');
    if (isMin) btn.classList.add('minimized');
    if (activeId === panel.id && isOpen) btn.classList.add('active');
    btn.setAttribute('aria-pressed', String(isOpen));

    const label = document.createElement('span');
    label.textContent = panel.title;
    btn.append(label);

    const badgeCount = panel.badge ? Number(panel.badge(ctx)) : 0;
    if (badgeCount > 0) {
      const badge = document.createElement('span');
      badge.className = 'dock-badge';
      badge.textContent = badgeCount > 99 ? '99+' : String(badgeCount);
      btn.append(badge);
    }

    btn.addEventListener('click', () => {
      if (isOpen && activeId === panel.id) minimize(panel.id);
      else openPanel(panel.id);
    });
    dockEl.append(btn);
  }
}

export function paintLauncher() {
  if (!launcherBodyEl) return;
  launcherBodyEl.replaceChildren();
  for (const cat of CATEGORY_ORDER) {
    const items = [...registry.values()].filter((p) => p.category === cat.id && p.dock !== false);
    if (!items.length && cat.id !== 'plugin') continue;

    const section = document.createElement('section');
    section.className = 'launcher-section';
    const heading = document.createElement('h3');
    heading.textContent = cat.label;
    section.append(heading);

    if (!items.length) {
      const note = document.createElement('p');
      note.className = 'muted small';
      note.textContent = 'No active UI, sound, or rendering plugins yet. Open Plugins to install or enable one.';
      section.append(note);
    } else {
      const grid = document.createElement('div');
      grid.className = 'launcher-grid';
      for (const panel of items) {
        const f = frames[panel.id];
        const isOpen = Boolean(f && f.open && !f.minimized);
        const card = document.createElement('button');
        card.type = 'button';
        card.className = isOpen ? 'launcher-card open' : 'launcher-card';
        const top = document.createElement('div');
        top.className = 'launcher-card-top';
        const strong = document.createElement('strong');
        strong.textContent = panel.title;
        top.append(strong);
        if (panel.category === 'plugin') {
          const tag = document.createElement('span');
          tag.className = `kind-tag kind-${panel.kind}`;
          tag.textContent = panel.kind;
          top.append(tag);
        }
        card.append(top);
        if (panel.description) {
          const desc = document.createElement('span');
          desc.className = 'launcher-desc';
          desc.textContent = panel.description;
          card.append(desc);
        }
        card.addEventListener('click', () => {
          openPanel(panel.id);
          const menu = document.getElementById('launcher-menu');
          const btn = document.getElementById('btn-launcher');
          if (menu) menu.classList.add('hidden');
          if (btn) btn.setAttribute('aria-expanded', 'false');
        });
        grid.append(card);
      }
      section.append(grid);
    }
    launcherBodyEl.append(section);
  }
}

export function mount(desktop, dock, launcherBody, deskCtx) {
  if (desktopEl) return;
  desktopEl = desktop;
  dockEl = dock;
  launcherBodyEl = launcherBody;
  ctx = deskCtx;
  if (sessionStorageKey) storageKey = sessionStorageKey(ctx.state.session || {});

  load();
  const fresh = !Object.keys(frames).length;
  const b = bounds();
  for (const id of registry.keys()) {
    if (!frames[id] && registry.get(id).category === 'action') continue;
    if (!frames[id]) frames[id] = initialFrame(id, b, ++topZ, fresh);
    clamp(frames[id], b);
  }
  for (const id of registry.keys()) ensureMounted(id);
  paintDock();
  paintLauncher();
  save();

  window.addEventListener('resize', () => {
    const nextB = bounds();
    for (const [id, frame] of Object.entries(frames)) {
      clamp(frame, nextB);
      applyFrame(id);
    }
  });
}

export function reset() {
  restore(null);
}

export function restore(layout) {
  topZ = 10;
  activeId = null;
  frames = {};
  if (layout) load(layout);
  const b = bounds();
  for (const frame of Object.values(frames)) {
    if (layout?.bounds?.w > 0 && layout.bounds.h > 0) {
      frame.x *= b.w / layout.bounds.w;
      frame.w *= b.w / layout.bounds.w;
      frame.y *= b.h / layout.bounds.h;
      frame.h *= b.h / layout.bounds.h;
    }
    clamp(frame, b);
  }
  for (const id of registry.keys()) {
    if (!frames[id] && !mounted.has(id) && registry.get(id).category === 'action') continue;
    if (!frames[id]) frames[id] = initialFrame(id, b, ++topZ, !layout);
    if (!frames[id].open && mounted.has(id)) {
      const live = mounted.get(id);
      live.destroy();
      live.el.remove();
      mounted.delete(id);
      dirtyPanels.delete(id);
      deferredRefreshes.delete(id);
    }
    ensureMounted(id);
  }
  paintDock();
  paintLauncher();
  save();
}

export function ensureSeeded(id) {
  if (!frames[id] && desktopEl) {
    frames[id] = initialFrame(id, bounds(), ++topZ, false);
    save();
  }
}
