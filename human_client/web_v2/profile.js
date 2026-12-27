// Host only. The dispatcher validates candidate bindings before committing them.
const defaults = () => ({ id: 'default', name: 'Default', overrides: [] });
const fresh = () => ({ version: 1, language: 'system', activeId: 'default', sets: [defaults()] });
const uuid = /^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/i;
const events = new EventTarget();
let storageKey = null;
let current = fresh();
let capture = null;

function check(condition) {
  if (!condition) throw new Error('invalid_profile');
}

function cleanOverrides(rows) {
  const seen = new Set();
  return rows.map(({ pluginId, action, primary, alternate }) => {
    check(pluginId === null || (typeof pluginId === 'string' && pluginId && action.startsWith(pluginId + '.')));
    check(typeof action === 'string' && action.trim() && (primary !== undefined || alternate !== undefined));
    const id = JSON.stringify([pluginId, action]);
    check(!seen.has(id));
    seen.add(id);
    const row = { pluginId, action };
    for (const [slot, binding] of Object.entries({ primary, alternate })) {
      if (binding === undefined) continue;
      if (binding === null) {
        row[slot] = null;
        continue;
      }
      const { code, modifiers = [] } = binding;
      check(typeof code === 'string' && /^[A-Za-z][A-Za-z0-9]+$/.test(code));
      check(Array.isArray(modifiers) && modifiers.every(m => ['Alt','Control','Meta','Shift'].includes(m)));
      row[slot] = { code, modifiers: [...new Set(modifiers)].sort() };
    }
    return row;
  });
}

function validate(profile) {
  check(profile.version === 1 && Array.isArray(profile.sets));
  const result = fresh();
  if (profile.language !== 'system') {
    check(typeof profile.language === 'string');
    result.language = new Intl.Locale(profile.language).baseName;
  }
  for (const { id, name, overrides } of profile.sets) {
    if (id === 'default') continue;
    check(typeof id === 'string' && uuid.test(id) && typeof name === 'string' && name.trim());
    const label = name.trim().normalize('NFC');
    check(!result.sets.some(s => s.id === id || s.name.toLowerCase() === label.toLowerCase()));
    result.sets.push({ id, name: label, overrides: cleanOverrides(overrides) });
  }
  if (result.sets.some(s => s.id === profile.activeId)) result.activeId = profile.activeId;
  return result;
}

export const snapshot = () => structuredClone(current);
export function subscribe(callback) {
  const listener = e => callback(snapshot(), e.detail);
  events.addEventListener('change', listener);
  return () => events.removeEventListener('change', listener);
}

function publish(next, reason) {
  current = next;
  events.dispatchEvent(new CustomEvent('change', { detail: reason }));
}

export function useResident(identity) {
  const key = identity ? 'cyberspace.settings.v1.' + encodeURIComponent(identity) : null;
  if (storageKey === key) return;
  storageKey = key;
  capture = null;
  let next = fresh();
  try {
    const saved = key && localStorage.getItem(key);
    if (saved) next = validate(JSON.parse(saved));
  } catch { /* Unavailable or malformed storage must not carry over another resident. */ }
  publish(next, 'resident');
}

function update(reason, edit) {
  if (!storageKey) throw new Error('resident_required');
  const draft = snapshot();
  edit(draft);
  if (capture && draft.activeId !== current.activeId) throw new Error('capture_active');
  const next = validate(draft);
  localStorage.setItem(storageKey, JSON.stringify(next));
  publish(next, reason);
}

function custom(p, id) {
  const set = p.sets.find(s => s.id === id && id !== 'default');
  if (!set) throw new Error('custom_set_required');
  return set;
}

export function beginCapture(id) {
  custom(current, id);
  if (capture || current.activeId !== id) throw new Error('capture_unavailable');
  const token = capture = Symbol();
  return () => { if (capture === token) capture = null; };
}

export function setLanguage(language) {
  update('language', p => { p.language = language; });
}

export function saveAs(name, sourceId = current.activeId) {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 15) | 64;
  bytes[8] = (bytes[8] & 63) | 128;
  const id = Array.from(bytes, (b, i) =>
    ([4, 6, 8, 10].includes(i) ? '-' : '') + b.toString(16).padStart(2, '0')).join('');
  update('switch', p => {
    const source = p.sets.find(s => s.id === sourceId);
    check(source);
    p.sets.push({ id, name, overrides: source.overrides });
    p.activeId = id;
  });
  return id;
}

export function selectSet(id) {
  update('switch', p => {
    check(p.sets.some(s => s.id === id));
    p.activeId = id;
  });
}

export function renameSet(id, name) {
  update('rename', p => { custom(p, id).name = name; });
}

export function deleteSet(id) {
  update(id === current.activeId ? 'switch' : 'delete', p => {
    custom(p, id);
    p.sets = p.sets.filter(s => s.id !== id);
    if (p.activeId === id) p.activeId = 'default';
  });
}

export function setOverrides(id, rows) {
  update('bindings', p => {
    check(id === p.activeId);
    custom(p, id).overrides = rows;
  });
}
