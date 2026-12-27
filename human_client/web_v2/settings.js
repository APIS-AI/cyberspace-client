// Settings → Language and Settings → Controls. Dispatch and hold-cancel stay in the input runtime.
import { snapshot, subscribe, setLanguage, saveAs, selectSet, renameSet, deleteSet, setOverrides, beginCapture } from '/v2/profile.js';
import { languages, t, locale } from '/v2/i18n.js';
import { isReservedBinding } from '/v2/controls.js';

const OVERLAP = {
  walking: ['walking', 'perspective', 'parcel', 'desk'],
  perspective: ['walking', 'perspective', 'parcel', 'desk'],
  parcel: ['walking', 'perspective', 'parcel', 'desk'],
  desk: ['walking', 'perspective', 'parcel', 'desk', 'driving'],
  driving: ['desk', 'driving'],
  builder_draft: ['builder_draft'],
};
const CODE_NAMES = {
  ArrowUp: '↑', ArrowDown: '↓', ArrowLeft: '←', ArrowRight: '→',
  Space: 'Space', Enter: 'Enter', Escape: 'Escape', Tab: 'Tab',
};

export const HOST_ACTIONS = [
  { action: 'walk.forward', context: 'walking', inputType: 'hold', primary: { code: 'KeyW', modifiers: [] }, alternate: { code: 'ArrowUp', modifiers: [] } },
  { action: 'walk.back', context: 'walking', inputType: 'hold', primary: { code: 'KeyS', modifiers: [] }, alternate: { code: 'ArrowDown', modifiers: [] } },
  { action: 'walk.strafe_left', context: 'walking', inputType: 'hold', primary: { code: 'KeyA', modifiers: [] }, alternate: { code: 'ArrowLeft', modifiers: [] } },
  { action: 'walk.strafe_right', context: 'walking', inputType: 'hold', primary: { code: 'KeyD', modifiers: [] }, alternate: { code: 'ArrowRight', modifiers: [] } },
  { action: 'camera.turn_left', context: 'perspective', inputType: 'press', primary: { code: 'KeyQ', modifiers: [] } },
  { action: 'camera.turn_right', context: 'perspective', inputType: 'press', primary: { code: 'KeyE', modifiers: [] } },
  { action: 'camera.cycle', context: 'parcel', inputType: 'press' },
  { action: 'minimap.toggle', context: 'parcel', inputType: 'press' },
  { action: 'desk.inventory', context: 'desk', inputType: 'press' },
  { action: 'desk.focus_chat', context: 'desk', inputType: 'press' },
  { action: 'desk.release_focus', context: 'desk', inputType: 'press' },
];

const hostByAction = new Map(HOST_ACTIONS.map(item => [item.action, item]));
const CONTEXTS = ['walking', 'perspective', 'parcel', 'desk'];

function cloneBinding(binding) {
  if (!binding) return null;
  return { code: binding.code, modifiers: [...(binding.modifiers || [])].sort() };
}

export function sameBinding(a, b) {
  if (!a && !b) return true;
  if (!a || !b) return false;
  return a.code === b.code && JSON.stringify([...(a.modifiers || [])].sort()) === JSON.stringify([...(b.modifiers || [])].sort());
}

export function contextsOverlap(a, b) {
  return Boolean(OVERLAP[a] && OVERLAP[a].includes(b));
}

export function validateName(name, sets) {
  const label = String(name ?? '').trim().normalize('NFC');
  if (!label) return 'blank';
  if (label.length > 64) return 'long';
  if ((sets || []).some(set => set.name.toLowerCase() === label.toLowerCase())) return 'taken';
  return '';
}

export function keyLabel(binding) {
  if (!binding) return t('settings.unbound');
  const key = CODE_NAMES[binding.code] || String(binding.code).replace(/^Key/, '').replace(/^Digit/, '');
  return [...(binding.modifiers || []), key].join('+');
}

function hostRow(overrides, action) {
  return (overrides || []).find(row => row && row.pluginId == null && row.action === action) || null;
}

function slotValue(row, slot, fallback) {
  if (row && Object.hasOwn(row, slot)) return row[slot];
  return fallback === undefined ? null : fallback;
}

export function effectiveEntries(profile) {
  const overrides = profile && Array.isArray(profile.sets)
    ? (profile.sets.find(set => set.id === profile.activeId) || profile.sets[0]).overrides
    : [];
  const entries = [];
  for (const host of HOST_ACTIONS) {
    const row = hostRow(overrides, host.action);
    for (const slot of ['primary', 'alternate']) {
      entries.push({
        action: host.action,
        context: host.context,
        source: 'client',
        pluginId: null,
        slot,
        binding: cloneBinding(slotValue(row, slot, host[slot])),
      });
    }
  }
  for (const row of overrides || []) {
    if (!row || row.pluginId == null || hostByAction.has(row.action)) continue;
    for (const slot of ['primary', 'alternate']) {
      if (!Object.hasOwn(row, slot)) continue;
      entries.push({
        action: row.action,
        context: 'plugin',
        source: row.pluginId,
        pluginId: row.pluginId,
        slot,
        binding: cloneBinding(row[slot]),
      });
    }
  }
  return entries;
}

export function findConflicts(entries, candidate) {
  return (entries || []).filter(entry =>
    entry.action !== candidate.action &&
    entry.binding &&
    sameBinding(entry.binding, candidate.binding) &&
    (entry.context === 'plugin' || candidate.context === 'plugin' || contextsOverlap(entry.context, candidate.context)));
}

function explicitRow(action, primary, alternate) {
  const host = hostByAction.get(action);
  const row = { pluginId: null, action };
  const slots = { primary, alternate };
  let custom = false;
  for (const slot of ['primary', 'alternate']) {
    const fallback = host ? host[slot] : undefined;
    const value = slots[slot];
    if (value === undefined) continue;
    if (sameBinding(value, fallback ?? null)) continue;
    row[slot] = value;
    custom = true;
  }
  return custom ? row : null;
}

export function replaceHostRow(overrides, action, primary, alternate) {
  const next = [];
  let seen = false;
  for (const row of overrides || []) {
    if (row && row.pluginId == null && row.action === action) {
      seen = true;
      const built = explicitRow(action, primary, alternate);
      if (built) next.push(built);
    } else if (row) next.push(row);
  }
  if (!seen) {
    const built = explicitRow(action, primary, alternate);
    if (built) next.push(built);
  }
  return next;
}

function activeSet(profile) {
  return profile.sets.find(set => set.id === profile.activeId) || profile.sets[0];
}

function bindingFromEvent(event) {
  const modifiers = [];
  if (event.altKey) modifiers.push('Alt');
  if (event.ctrlKey) modifiers.push('Control');
  if (event.metaKey) modifiers.push('Meta');
  if (event.shiftKey) modifiers.push('Shift');
  return { code: event.code, modifiers };
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

function field(labelText, control) {
  const wrap = el('label', 'field');
  wrap.append(el('span', '', labelText), control);
  return wrap;
}

let controlsHost = null;
let controlsUnsub = null;
let capture = null;
let controlsMessage = '';
let controlsQuery = '';
let pendingConfirm = null;

function endCapture() {
  if (!capture) return;
  capture.release();
  window.removeEventListener('keydown', capture.onKey, true);
  capture = null;
}

function paintControls() {
  if (!controlsHost) return;
  const profile = snapshot();
  const current = activeSet(profile);
  const custom = current.id !== 'default';
  const entries = effectiveEntries(profile);
  controlsHost.replaceChildren();
  const root = el('div', 'stack settings-list');
  root.append(el('p', 'field-hint', t('settings.pending_dispatch')));
  root.append(el('p', 'field-hint', t('settings.onscreen')));
  if (controlsMessage) {
    const note = el('p', 'field-hint invalid', controlsMessage);
    note.setAttribute('role', 'status');
    root.append(note);
  }

  const picker = document.createElement('select');
  picker.setAttribute('aria-label', t('settings.active_set'));
  for (const set of profile.sets) {
    const option = document.createElement('option');
    option.value = set.id;
    option.textContent = set.id === 'default' ? t('settings.default') : set.name;
    picker.append(option);
  }
  picker.value = current.id;
  picker.disabled = Boolean(capture) || Boolean(pendingConfirm);
  picker.addEventListener('change', () => {
    if (pendingConfirm || capture) return;
    controlsMessage = '';
    try { selectSet(picker.value); } catch (error) { controlsMessage = error.message; paintControls(); }
  });
  root.append(field(t('settings.active_set'), picker));
  if (!custom) root.append(el('p', 'field-hint', t('settings.read_only')));

  const nameInput = document.createElement('input');
  nameInput.type = 'text';
  nameInput.maxLength = 64;
  nameInput.autocomplete = 'off';
  nameInput.setAttribute('aria-label', t('settings.save_as'));
  const saveButton = el('button', 'btn secondary', t('settings.save_as'));
  saveButton.type = 'button';
  saveButton.addEventListener('click', () => {
    const reason = validateName(nameInput.value, profile.sets);
    controlsMessage = reason === 'blank' ? t('settings.blank_name')
      : reason === 'long' ? t('settings.blank_name')
      : reason === 'taken' ? t('settings.name_taken') : '';
    if (reason) { paintControls(); return; }
    try { saveAs(nameInput.value); controlsMessage = ''; } catch { controlsMessage = t('settings.name_taken'); }
    paintControls();
  });
  const saveRow = el('div', 'settings-binds');
  saveRow.append(nameInput, saveButton);
  root.append(field(t('settings.save_as'), saveRow));

  if (custom) {
    const renameInput = document.createElement('input');
    renameInput.type = 'text';
    renameInput.maxLength = 64;
    renameInput.value = current.name;
    renameInput.autocomplete = 'off';
    const renameButton = el('button', 'btn secondary', t('settings.rename'));
    renameButton.type = 'button';
    renameButton.addEventListener('click', () => {
      const reason = validateName(renameInput.value, profile.sets.filter(set => set.id !== current.id));
      controlsMessage = reason === 'blank' || reason === 'long' ? t('settings.blank_name')
        : reason === 'taken' ? t('settings.name_taken') : '';
      if (reason) { paintControls(); return; }
      pendingConfirm = { kind: 'rename', setId: current.id, name: renameInput.value.trim().normalize('NFC') };
      paintControls();
    });
    const editRow = el('div', 'settings-binds');
    editRow.append(renameInput, renameButton);
    const deleteButton = el('button', 'btn ghost', t('settings.delete'));
    deleteButton.type = 'button';
    deleteButton.addEventListener('click', () => { pendingConfirm = { kind: 'delete', setId: current.id }; paintControls(); });
    const resetButton = el('button', 'btn ghost', t('settings.reset_all'));
    resetButton.type = 'button';
    resetButton.addEventListener('click', () => { pendingConfirm = { kind: 'reset', setId: current.id }; paintControls(); });
    editRow.append(deleteButton, resetButton);
    root.append(editRow);
  }

  if (pendingConfirm) {
    const pending = pendingConfirm;
    const ask = el('p', 'field-hint', pending.kind === 'delete' ? t('settings.confirm_delete') : pending.kind === 'reset' ? t('settings.confirm_reset') : t('settings.confirm_rename'));
    ask.setAttribute('role', 'alert');
    const yes = el('button', 'btn primary', t('settings.confirm'));
    yes.type = 'button';
    const no = el('button', 'btn ghost', t('settings.cancel'));
    no.type = 'button';
    no.addEventListener('click', () => { pendingConfirm = null; paintControls(); });
    yes.addEventListener('click', () => {
      try {
        if (pending.kind === 'delete') deleteSet(pending.setId);
        else if (pending.kind === 'reset') setOverrides(pending.setId, []);
        else renameSet(pending.setId, pending.name);
        controlsMessage = '';
      } catch { controlsMessage = t('settings.name_taken'); }
      pendingConfirm = null;
      paintControls();
    });
    const row = el('div', 'settings-binds');
    row.append(yes, no);
    root.append(ask, row);
  }

  const search = document.createElement('input');
  search.type = 'search';
  search.value = controlsQuery;
  search.setAttribute('aria-label', t('settings.search'));
  search.addEventListener('input', () => {
    controlsQuery = search.value;
    paintControls();
    const next = controlsHost.querySelector('input[type="search"]');
    if (next) { next.focus(); const end = next.value.length; next.setSelectionRange(end, end); }
  });
  root.append(field(t('settings.search'), search));

  const query = controlsQuery.trim().toLowerCase();
  for (const context of [...CONTEXTS, 'plugin']) {
    const rows = HOST_ACTIONS.filter(item => item.context === context);
    const plugins = context === 'plugin'
      ? [...new Set(entries.filter(entry => entry.context === 'plugin').map(entry => entry.action))]
      : [];
    const actions = context === 'plugin' ? plugins : rows.map(item => item.action);
    const visible = actions.filter(action => {
      if (!query) return true;
      const label = t(action + '.label');
      const description = t(action + '.description');
      const bound = entries.filter(entry => entry.action === action).map(entry => keyLabel(entry.binding)).join(' ');
      return (label + ' ' + description + ' ' + bound + ' ' + action).toLowerCase().includes(query);
    });
    if (!visible.length) continue;
    root.append(el('h3', '', t('settings.context_' + context)));
    for (const action of visible) {
      const host = hostByAction.get(action);
      const card = el('section', 'settings-row');
      card.append(el('strong', '', host ? t(action + '.label') : action));
      card.append(el('p', 'field-hint', host ? t(action + '.description') : action));
      const meta = host
        ? t('settings.source_client') + ' · ' + t('settings.' + host.inputType)
        : entries.find(entry => entry.action === action)?.source || '';
      card.append(el('p', 'field-hint', meta));
      const binds = el('div', 'settings-binds');
      for (const slot of ['primary', 'alternate']) {
        const entry = entries.find(item => item.action === action && item.slot === slot);
        const button = el('button', 'btn secondary', t('settings.' + slot) + ': ' + keyLabel(entry && entry.binding));
        button.type = 'button';
        button.disabled = !custom || Boolean(capture);
        button.addEventListener('click', () => startCapture(current.id, action, slot, host ? host.context : 'plugin'));
        binds.append(button);
        if (custom && entry && entry.binding) {
          const clear = el('button', 'btn ghost', t('settings.clear'));
          clear.type = 'button';
          clear.disabled = Boolean(capture);
          clear.addEventListener('click', () => writeSlot(action, slot, null));
          binds.append(clear);
        }
      }
      if (custom && host) {
        const reset = el('button', 'btn ghost', t('settings.reset_one'));
        reset.type = 'button';
        reset.disabled = Boolean(capture);
        reset.addEventListener('click', () => writeSlot(action, 'reset', undefined));
        binds.append(reset);
      }
      card.append(binds);
      const shown = ['primary', 'alternate'].map(slot => entries.find(entry => entry.action === action && entry.slot === slot && entry.binding)).filter(Boolean);
      if (shown.length) {
        card.append(el('p', 'field-hint', t('settings.binding', {
          action: host ? t(action + '.label') : action,
          key: shown.map(entry => keyLabel(entry.binding)).join(', '),
        })));
      }
      root.append(card);
    }
  }

  if (capture) root.append(captureDialog());
  controlsHost.append(root);
}

function writeSlot(action, slot, binding) {
  const profile = snapshot();
  const current = activeSet(profile);
  const row = hostRow(current.overrides, action);
  const host = hostByAction.get(action);
  if (slot === 'reset') {
    setOverrides(current.id, (current.overrides || []).filter(item => !(item.pluginId == null && item.action === action)));
    return;
  }
  const primary = slot === 'primary' ? binding : slotValue(row, 'primary', host && host.primary);
  const alternate = slot === 'alternate' ? binding : slotValue(row, 'alternate', host && host.alternate);
  setOverrides(current.id, replaceHostRow(current.overrides, action, primary, alternate));
}

function applyBinding(action, slot, context, binding, replace) {
  const profile = snapshot();
  const current = activeSet(profile);
  let overrides = current.overrides || [];
  const conflicts = findConflicts(effectiveEntries(profile), { action, context, binding });
  if (conflicts.length && !replace) return conflicts;
  if (replace) {
    for (const conflict of conflicts) {
      const row = hostRow(overrides, conflict.action) || (conflict.pluginId ? overrides.find(item => item.pluginId === conflict.pluginId && item.action === conflict.action) : null);
      const host = hostByAction.get(conflict.action);
      if (conflict.pluginId) {
        overrides = overrides.map(item => {
          if (!item || item.pluginId !== conflict.pluginId || item.action !== conflict.action) return item;
          return { ...item, [conflict.slot]: null };
        });
      } else {
        const primary = conflict.slot === 'primary' ? null : slotValue(row, 'primary', host && host.primary);
        const alternate = conflict.slot === 'alternate' ? null : slotValue(row, 'alternate', host && host.alternate);
        overrides = replaceHostRow(overrides, conflict.action, primary, alternate);
      }
    }
  }
  const row = hostRow(overrides, action);
  const host = hostByAction.get(action);
  const primary = slot === 'primary' ? binding : slotValue(row, 'primary', host && host.primary);
  const alternate = slot === 'alternate' ? binding : slotValue(row, 'alternate', host && host.alternate);
  setOverrides(current.id, replaceHostRow(overrides, action, primary, alternate));
  return [];
}

function captureDialog() {
  const dialog = el('div', 'stack settings-capture');
  dialog.setAttribute('role', 'dialog');
  dialog.setAttribute('aria-modal', 'true');
  dialog.setAttribute('aria-label', t('settings.capture'));
  dialog.append(el('strong', '', t('settings.capture')));
  dialog.append(el('p', 'field-hint', t('settings.capture_hint')));
  if (capture.note) {
    const note = el('p', 'field-hint invalid', capture.note);
    note.setAttribute('role', 'alert');
    dialog.append(note);
  }
  if (capture.conflicts) {
    for (const conflict of capture.conflicts) {
      const label = hostByAction.has(conflict.action) ? t(conflict.action + '.label') : conflict.action;
      const source = conflict.source === 'client' ? t('settings.source_client') : conflict.source;
      dialog.append(el('p', '', t('settings.conflict', { action: label, source, key: keyLabel(conflict.binding) })));
    }
    const replace = el('button', 'btn primary', t('settings.replace'));
    replace.type = 'button';
    replace.addEventListener('click', () => {
      applyBinding(capture.action, capture.slot, capture.context, capture.pending, true);
      endCapture();
      paintControls();
    });
    const another = el('button', 'btn secondary', t('settings.choose_another'));
    another.type = 'button';
    another.addEventListener('click', () => { capture.conflicts = null; capture.pending = null; capture.note = ''; paintControls(); });
    dialog.append(replace, another);
  }
  const cancel = el('button', 'btn ghost', t('settings.cancel'));
  cancel.type = 'button';
  cancel.addEventListener('click', () => { endCapture(); paintControls(); });
  dialog.append(cancel);
  return dialog;
}

function startCapture(setId, action, slot, context) {
  pendingConfirm = null;
  endCapture();
  const release = beginCapture(setId);
  const onKey = (event) => {
    if (!capture || event.isComposing || event.keyCode === 229 || event.key === 'Process' || event.repeat) return;
    const binding = bindingFromEvent(event);
    if (event.code === 'Escape' && !binding.modifiers.length) {
      event.preventDefault();
      event.stopPropagation();
      endCapture();
      paintControls();
      return;
    }
    if (isReservedBinding(binding)) {
      capture.note = t('settings.reserved');
      capture.conflicts = null;
      paintControls();
      return;
    }
    event.preventDefault();
    event.stopPropagation();
    const conflicts = applyBinding(action, slot, context, binding, false);
    if (conflicts.length) {
      capture.pending = binding;
      capture.conflicts = conflicts;
      capture.note = '';
      paintControls();
      return;
    }
    endCapture();
    paintControls();
  };
  capture = { release, onKey, action, slot, context, note: '', conflicts: null, pending: null };
  window.addEventListener('keydown', onKey, true);
  paintControls();
}

export function mountControls(host) {
  controlsHost = host;
  controlsUnsub = subscribe(() => { if (!capture) paintControls(); });
  paintControls();
  if (location.hash !== '#settings/controls') location.hash = '#settings/controls';
  return { refresh: paintControls, destroy() {
    endCapture();
    pendingConfirm = null;
    controlsMessage = '';
    controlsQuery = '';
    controlsUnsub?.();
    controlsUnsub = null;
    controlsHost = null;
  } };
}

let languageHost = null;
let languageUnsub = null;

function paintLanguage() {
  if (!languageHost) return;
  const profile = snapshot();
  languageHost.replaceChildren();
  const root = el('div', 'stack');
  root.append(el('p', 'field-hint', t('settings.language_hint')));
  const select = document.createElement('select');
  select.setAttribute('aria-label', t('settings.language'));
  const tags = ['system', ...languages];
  if (profile.language !== 'system' && !tags.includes(profile.language)) tags.push(profile.language);
  let display;
  try { display = new Intl.DisplayNames([locale()], { type: 'language' }); } catch { display = null; }
  for (const tag of tags) {
    const option = document.createElement('option');
    option.value = tag;
    option.textContent = tag === 'system' ? t('settings.system') : (display ? display.of(tag) : tag);
    select.append(option);
  }
  select.value = profile.language;
  select.addEventListener('change', () => { try { setLanguage(select.value); } catch { /* Wait until a resident is adopted. */ } });
  root.append(field(t('settings.language'), select));
  const back = el('button', 'btn secondary', t('settings.system'));
  back.type = 'button';
  back.addEventListener('click', () => { try { setLanguage('system'); } catch { /* Wait until a resident is adopted. */ } });
  root.append(back);
  languageHost.append(root);
}

export function mountLanguage(host) {
  languageHost = host;
  languageUnsub = subscribe(() => paintLanguage());
  paintLanguage();
  if (location.hash !== '#settings/language') location.hash = '#settings/language';
  return { refresh: paintLanguage, destroy() { languageUnsub?.(); languageUnsub = null; languageHost = null; } };
}

export const languagePanel = {
  id: 'settings-language',
  title: 'Language',
  category: 'core',
  description: 'Choose the desk language. Key bindings stay as they are.',
  mount: mountLanguage,
};

export const controlsPanel = {
  id: 'settings-controls',
  title: 'Controls',
  category: 'core',
  description: 'Named key sets, capture, conflicts, and reset. On-screen buttons need no key.',
  mount: mountControls,
};

let windowManager = null;

export function openSettingsRoute() {
  if (!windowManager) return;
  if (location.hash === '#settings/language') windowManager.openPanel(languagePanel.id);
  if (location.hash === '#settings/controls') windowManager.openPanel(controlsPanel.id);
}

export function registerSettings(wm) {
  windowManager = wm;
  wm.register(languagePanel);
  wm.register(controlsPanel);
  const retitle = () => {
    wm.setTitle(languagePanel.id, t('settings.language'));
    wm.setTitle(controlsPanel.id, t('settings.controls'));
  };
  subscribe(retitle);
  retitle();
  window.addEventListener('hashchange', openSettingsRoute);
}
