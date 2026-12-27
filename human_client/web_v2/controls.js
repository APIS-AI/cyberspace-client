// WS2A — Input & plugin controls runtime (host-owned).
// Enforces locked contract rules from CLIENT_CONTROLS_WORKSTREAM_OWNERSHIP.md:
// - Action registry & reserved host prefixes; strict <plugin_id>.* ownership.
// - Reserved/unbindable keys & browser/OS chords rejected BEFORE profile.setOverrides.
// - Context overlap matrix & deterministic priority chain; host beats plugin.
// - Strict IME & editable-target guards in both dispatch and capture.
// - Physical KeyboardEvent.code hold tracking, host-controlled walk.* repeat cadence
//   (400ms delay / 150ms interval, native e.repeat ignored), single logical activation
//   across primary+alternate bindings, and hold-cancel + suppressed-until-keyup on
//   keymap switch, blur, hide, focus/room change, rebind, disable, grant loss, disconnect.
// - Isolated builder_draft payload helper for the opaque-origin Builder iframe.

import {
  snapshot as defaultSnapshot,
  subscribe as defaultSubscribe,
  setOverrides as defaultSetOverrides,
} from '/v2/profile.js';
import {
  locale as defaultLocale,
  direction as defaultDirection,
  t as defaultCoreT,
  resolver as defaultResolver,
} from '/v2/i18n.js';

export const RESERVED_HOST_PREFIXES = Object.freeze([
  'walk.',
  'camera.',
  'minimap.',
  'desk.',
  'ui.',
  'chat.',
  'system.',
  'movement.',
  'builder.draft.',
]);

export const VALID_CONTEXTS = Object.freeze([
  'walking',
  'perspective',
  'parcel',
  'desk',
  'driving',
  'builder_draft',
]);

// Symmetric overlap matrix (§2.2).
// desk overlaps walking/perspective/parcel/driving.
// parcel overlaps walking+perspective.
// walking/perspective vs driving are mutually exclusive.
// builder_draft is 100% isolated (overlaps ONLY builder_draft).
export const CONTEXT_OVERLAP = Object.freeze({
  walking: Object.freeze(['walking', 'perspective', 'parcel', 'desk']),
  perspective: Object.freeze(['walking', 'perspective', 'parcel', 'desk']),
  parcel: Object.freeze(['walking', 'perspective', 'parcel', 'desk']),
  desk: Object.freeze(['walking', 'perspective', 'parcel', 'desk', 'driving']),
  driving: Object.freeze(['desk', 'driving']),
  builder_draft: Object.freeze(['builder_draft']),
});

// Higher wins when two overlapping contexts are active (§2.2):
// desk > parcel > walking > perspective (and host always beats plugin).
export const CONTEXT_PRIORITY = Object.freeze({
  desk: 40,
  parcel: 30,
  walking: 20,
  driving: 20,
  perspective: 10,
  builder_draft: 50,
});

export const DEFAULT_REPEAT_DELAY_MS = 400;
export const DEFAULT_REPEAT_INTERVAL_MS = 150;

const RESERVED_BARE_CODES = new Set([
  'Escape',
  'Tab',
  'MetaLeft',
  'MetaRight',
  'CapsLock',
  'ContextMenu',
  'F5',
  'F11',
  'F12',
]);

const RESERVED_CTRL_CODES = new Set([
  'KeyC', 'KeyV', 'KeyX', 'KeyA', 'KeyZ', 'KeyY', 'KeyR', 'KeyT', 'KeyW',
  'KeyN', 'KeyL', 'KeyP', 'KeyF', 'KeyK',
  'Equal', 'Minus', 'Digit0', 'NumpadAdd', 'NumpadSubtract',
]);

const RESERVED_CTRL_SHIFT_CODES = new Set(['KeyI', 'KeyJ', 'KeyC', 'KeyR']);
const VALID_MODIFIERS = new Set(['Alt', 'Control', 'Meta', 'Shift']);
const CODE_RE = /^[A-Za-z][A-Za-z0-9]+$/;

export const HOST_ACTIONS = Object.freeze([
  Object.freeze({
    action: 'walk.forward',
    context: 'walking',
    inputType: 'hold',
    repeatable: true,
    primary: Object.freeze({ code: 'KeyW', modifiers: Object.freeze([]) }),
    alternate: Object.freeze({ code: 'ArrowUp', modifiers: Object.freeze([]) }),
  }),
  Object.freeze({
    action: 'walk.back',
    context: 'walking',
    inputType: 'hold',
    repeatable: true,
    primary: Object.freeze({ code: 'KeyS', modifiers: Object.freeze([]) }),
    alternate: Object.freeze({ code: 'ArrowDown', modifiers: Object.freeze([]) }),
  }),
  Object.freeze({
    action: 'walk.strafe_left',
    context: 'walking',
    inputType: 'hold',
    repeatable: true,
    primary: Object.freeze({ code: 'KeyA', modifiers: Object.freeze([]) }),
    alternate: Object.freeze({ code: 'ArrowLeft', modifiers: Object.freeze([]) }),
  }),
  Object.freeze({
    action: 'walk.strafe_right',
    context: 'walking',
    inputType: 'hold',
    repeatable: true,
    primary: Object.freeze({ code: 'KeyD', modifiers: Object.freeze([]) }),
    alternate: Object.freeze({ code: 'ArrowRight', modifiers: Object.freeze([]) }),
  }),
  Object.freeze({
    action: 'camera.turn_left',
    context: 'perspective',
    inputType: 'press',
    repeatable: false,
    primary: Object.freeze({ code: 'KeyQ', modifiers: Object.freeze([]) }),
    alternate: null,
  }),
  Object.freeze({
    action: 'camera.turn_right',
    context: 'perspective',
    inputType: 'press',
    repeatable: false,
    primary: Object.freeze({ code: 'KeyE', modifiers: Object.freeze([]) }),
    alternate: null,
  }),
  Object.freeze({
    action: 'camera.cycle',
    context: 'parcel',
    inputType: 'press',
    repeatable: false,
    primary: null,
    alternate: null,
  }),
  Object.freeze({
    action: 'minimap.toggle',
    context: 'parcel',
    inputType: 'press',
    repeatable: false,
    primary: null,
    alternate: null,
  }),
  Object.freeze({
    action: 'desk.inventory',
    context: 'desk',
    inputType: 'press',
    repeatable: false,
    primary: null,
    alternate: null,
  }),
  Object.freeze({
    action: 'desk.focus_chat',
    context: 'desk',
    inputType: 'press',
    repeatable: false,
    primary: null,
    alternate: null,
  }),
  Object.freeze({
    action: 'desk.release_focus',
    context: 'desk',
    inputType: 'press',
    repeatable: false,
    primary: null,
    alternate: null,
  }),
]);

export const BUILDER_DRAFT_DEFAULTS = Object.freeze([
  Object.freeze({ action: 'builder.draft.forward', context: 'builder_draft', inputType: 'hold', repeatable: false, primary: Object.freeze({ code: 'KeyW', modifiers: Object.freeze([]) }), alternate: Object.freeze({ code: 'ArrowUp', modifiers: Object.freeze([]) }) }),
  Object.freeze({ action: 'builder.draft.back', context: 'builder_draft', inputType: 'hold', repeatable: false, primary: Object.freeze({ code: 'KeyS', modifiers: Object.freeze([]) }), alternate: Object.freeze({ code: 'ArrowDown', modifiers: Object.freeze([]) }) }),
  Object.freeze({ action: 'builder.draft.left', context: 'builder_draft', inputType: 'hold', repeatable: false, primary: Object.freeze({ code: 'KeyA', modifiers: Object.freeze([]) }), alternate: Object.freeze({ code: 'ArrowLeft', modifiers: Object.freeze([]) }) }),
  Object.freeze({ action: 'builder.draft.right', context: 'builder_draft', inputType: 'hold', repeatable: false, primary: Object.freeze({ code: 'KeyD', modifiers: Object.freeze([]) }), alternate: Object.freeze({ code: 'ArrowRight', modifiers: Object.freeze([]) }) }),
  Object.freeze({ action: 'builder.draft.ascend', context: 'builder_draft', inputType: 'hold', repeatable: false, primary: Object.freeze({ code: 'KeyE', modifiers: Object.freeze([]) }), alternate: null }),
  Object.freeze({ action: 'builder.draft.descend', context: 'builder_draft', inputType: 'hold', repeatable: false, primary: Object.freeze({ code: 'KeyQ', modifiers: Object.freeze([]) }), alternate: null }),
  Object.freeze({ action: 'builder.draft.flight_toggle', context: 'builder_draft', inputType: 'press', repeatable: false, primary: Object.freeze({ code: 'KeyF', modifiers: Object.freeze([]) }), alternate: null }),
  Object.freeze({ action: 'builder.draft.reset_walk', context: 'builder_draft', inputType: 'press', repeatable: false, primary: Object.freeze({ code: 'KeyR', modifiers: Object.freeze([]) }), alternate: null }),
]);

const HOST_BY_ACTION = new Map(HOST_ACTIONS.map(a => [a.action, a]));
const BUILDER_DRAFT_BY_ACTION = new Map(BUILDER_DRAFT_DEFAULTS.map(a => [a.action, a]));

export function isReservedHostPrefix(actionId) {
  if (typeof actionId !== 'string' || !actionId) return false;
  return RESERVED_HOST_PREFIXES.some(prefix => actionId.startsWith(prefix));
}

export function isValidContext(context) {
  return typeof context === 'string' && VALID_CONTEXTS.includes(context);
}

export function contextsOverlap(a, b) {
  return Boolean(CONTEXT_OVERLAP[a] && CONTEXT_OVERLAP[a].includes(b));
}

export function normalizeBinding(binding) {
  if (binding == null) return null;
  if (typeof binding === 'string') {
    const code = binding.trim();
    if (!CODE_RE.test(code)) return null;
    return { code, modifiers: [] };
  }
  if (typeof binding !== 'object') return null;
  const code = typeof binding.code === 'string' ? binding.code.trim() : '';
  if (!CODE_RE.test(code)) return null;
  const rawMods = binding.modifiers === undefined ? [] : binding.modifiers;
  if (!Array.isArray(rawMods)) return null;
  const mods = [];
  for (const m of rawMods) {
    if (!VALID_MODIFIERS.has(m)) return null;
    if (!mods.includes(m)) mods.push(m);
  }
  mods.sort();
  return { code, modifiers: mods };
}

export function bindingSignature(binding) {
  const norm = normalizeBinding(binding);
  if (!norm) return '';
  return `${norm.modifiers.join('+')}${norm.modifiers.length ? '+' : ''}${norm.code}`;
}

export function sameBinding(a, b) {
  if (!a && !b) return true;
  if (!a || !b) return false;
  return bindingSignature(a) !== '' && bindingSignature(a) === bindingSignature(b);
}

export function isReservedBinding(binding) {
  const norm = normalizeBinding(binding);
  if (!norm) return 'invalid_binding';
  const { code, modifiers } = norm;
  if (code === 'Escape' || code === 'Tab') return 'reserved';
  if (modifiers.length === 0 && RESERVED_BARE_CODES.has(code)) return 'reserved';
  const hasCtrlOrMeta = modifiers.includes('Control') || modifiers.includes('Meta');
  if (hasCtrlOrMeta && RESERVED_CTRL_CODES.has(code)) return 'reserved';
  if (hasCtrlOrMeta && modifiers.includes('Shift') && RESERVED_CTRL_SHIFT_CODES.has(code)) {
    return 'reserved';
  }
  if (modifiers.includes('Alt') && code === 'F4') return 'reserved';
  return '';
}

export function isImeEvent(event) {
  if (!event) return false;
  return Boolean(event.isComposing || event.keyCode === 229 || event.key === 'Process');
}

export function isEditableTarget(target) {
  if (!target || typeof target !== 'object') return false;
  const tag = String(target.tagName || '').toUpperCase();
  if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return true;
  if (target.isContentEditable) return true;
  if (typeof target.getAttribute === 'function') {
    const role = String(target.getAttribute('role') || '').toLowerCase();
    if (role === 'textbox' || role === 'searchbox' || role === 'combobox') return true;
    const ce = target.getAttribute('contenteditable');
    if (ce === '' || ce === 'true') return true;
  }
  if (typeof target.closest === 'function') {
    if (target.closest('[contenteditable=""], [contenteditable="true"], [role="textbox"], [role="searchbox"], [role="combobox"], dialog[open], [role="dialog"][aria-modal="true"]')) {
      return true;
    }
  }
  return false;
}

export function bindingFromKeyboardEvent(event) {
  if (!event || typeof event.code !== 'string') return null;
  const modifiers = [];
  if (event.altKey) modifiers.push('Alt');
  if (event.ctrlKey) modifiers.push('Control');
  if (event.metaKey) modifiers.push('Meta');
  if (event.shiftKey) modifiers.push('Shift');
  return normalizeBinding({ code: event.code, modifiers });
}

function readCadenceMs(explicitValue, globalNames, fallback) {
  if (typeof explicitValue === 'number' && Number.isFinite(explicitValue) && explicitValue >= 0) {
    return explicitValue;
  }
  if (typeof globalThis !== 'undefined') {
    for (const name of globalNames) {
      if (typeof globalThis[name] === 'number' && Number.isFinite(globalThis[name]) && globalThis[name] >= 0) {
        return globalThis[name];
      }
    }
  }
  return fallback;
}

function activeSetOf(profile) {
  if (!profile || !Array.isArray(profile.sets) || !profile.sets.length) {
    return { id: 'default', name: 'Default', overrides: [] };
  }
  return profile.sets.find(s => s.id === profile.activeId) || profile.sets[0];
}

function overrideKey(pluginId, action) {
  return JSON.stringify([pluginId == null ? null : String(pluginId), String(action)]);
}

export function createControlsRuntime(options = {}) {
  const profileApi = {
    snapshot: options.snapshot || defaultSnapshot,
    subscribe: options.subscribe || defaultSubscribe,
    setOverrides: options.setOverrides || defaultSetOverrides,
  };
  const i18nApi = {
    locale: options.locale || defaultLocale,
    direction: options.direction || defaultDirection,
    t: options.t || defaultCoreT,
    resolver: options.resolver || defaultResolver,
  };
  const repeatDelayMs = () => readCadenceMs(
    options.repeatDelayMs,
    ['KLAW_CONTROLS_REPEAT_DELAY_MS', '__KLAW_CONTROLS_REPEAT_DELAY_MS'],
    DEFAULT_REPEAT_DELAY_MS,
  );
  const repeatIntervalMs = () => readCadenceMs(
    options.repeatIntervalMs,
    ['KLAW_CONTROLS_REPEAT_INTERVAL_MS', '__KLAW_CONTROLS_REPEAT_INTERVAL_MS'],
    DEFAULT_REPEAT_INTERVAL_MS,
  );
  const setTimer = options.setTimeout || ((fn, ms) => globalThis.setTimeout(fn, ms));
  const clearTimer = options.clearTimeout || (id => globalThis.clearTimeout(id));
  const setIntervalFn = options.setInterval || ((fn, ms) => globalThis.setInterval(fn, ms));
  const clearIntervalFn = options.clearInterval || (id => globalThis.clearInterval(id));

  let enableSeq = 0;
  // pluginId -> { pluginId, source, enabled, enabledOrder, resolver, controls: Map<action, def>, rejected: [] }
  const plugins = new Map();
  // action -> { action, pluginId, surfaceId, handler }
  const consumers = new Map();
  // Physical codes currently held down in the browser
  const pressedCodes = new Set();
  // Physical codes suppressed until keyup (e.g. held across keymap switch / rebind)
  const suppressedCodes = new Set();
  // code -> { action, pluginId, handler }
  const activeHoldsByCode = new Map();
  // action -> { codes: Set<code>, pluginId, handler, delayTimer, intervalTimer }
  const activeHoldsByAction = new Map();

  let captureActive = false;
  let focusedSurface = {
    surfaceId: null,
    contexts: [],
    liveArmed: false,
    ownerPluginId: null,
  };
  let escapeHandlers = {
    cancelCapture: null,
    disarmWalking: null,
    releaseFocus: null,
  };

  function registerPluginControls({
    pluginId,
    source,
    controls = [],
    catalogs = {},
    executable = false,
    enabled = true,
  }) {
    const rejected = [];
    const warnings = [];
    const accepted = [];

    if (typeof pluginId !== 'string' || !pluginId.trim() || !/^[\w-]+(?:\.[\w-]+)*$/.test(pluginId)) {
      rejected.push({ pluginId: String(pluginId || ''), action: '', field: 'pluginId', reason: 'invalid_plugin_id' });
      return { ok: false, accepted, rejected, warnings };
    }
    // v1 controls are strictly client/profile-manifest scoped (no node-declared controls).
    if (source !== 'bundled' && source !== 'installed') {
      rejected.push({ pluginId, action: '', field: 'source', reason: 'unsupported_control_source' });
      return { ok: false, accepted, rejected, warnings };
    }
    // Executable plugins receive no action capability until sandbox delivery & revocation exist.
    if (executable) {
      rejected.push({ pluginId, action: '', field: 'executable', reason: 'executable_plugin_actions_disabled' });
      return { ok: false, accepted, rejected, warnings };
    }
    if (isReservedHostPrefix(pluginId + '.')) {
      rejected.push({ pluginId, action: '', field: 'pluginId', reason: 'reserved_host_namespace' });
      return { ok: false, accepted, rejected, warnings };
    }
    if (!Array.isArray(controls)) {
      rejected.push({ pluginId, action: '', field: 'controls', reason: 'invalid_controls_list' });
      return { ok: false, accepted, rejected, warnings };
    }

    const pluginResolver = i18nApi.resolver(catalogs || {}, pluginId);
    const seenActions = new Set();
    const existingOtherActions = new Set();
    for (const [otherId, entry] of plugins.entries()) {
      if (otherId === pluginId) continue;
      for (const act of entry.controls.keys()) existingOtherActions.add(act);
    }

    const validMap = new Map();
    for (const raw of controls) {
      if (!raw || typeof raw !== 'object') {
        rejected.push({ pluginId, action: '', field: 'control', reason: 'invalid_control_entry' });
        continue;
      }
      const action = typeof raw.action === 'string' ? raw.action.trim() : '';
      if (!action) {
        rejected.push({ pluginId, action: '', field: 'action', reason: 'missing_action' });
        continue;
      }
      if (isReservedHostPrefix(action)) {
        rejected.push({ pluginId, action, field: 'action', reason: 'reserved_host_namespace' });
        continue;
      }
      if (!action.startsWith(pluginId + '.')) {
        rejected.push({ pluginId, action, field: 'action', reason: 'foreign_namespace' });
        continue;
      }
      if (seenActions.has(action) || existingOtherActions.has(action) || HOST_BY_ACTION.has(action)) {
        rejected.push({ pluginId, action, field: 'action', reason: 'duplicate_action' });
        continue;
      }
      const context = raw.context;
      if (!isValidContext(context) || context === 'builder_draft' || context === 'desk') {
        rejected.push({ pluginId, action, field: 'context', reason: 'invalid_or_disallowed_context' });
        continue;
      }
      const inputType = raw.inputType || raw.input_type;
      if (inputType !== 'press' && inputType !== 'hold') {
        rejected.push({ pluginId, action, field: 'input_type', reason: 'invalid_input_type' });
        continue;
      }
      const labelKey = typeof raw.label === 'string' ? raw.label.trim() : '';
      const descKey = typeof raw.description === 'string' ? raw.description.trim() : '';
      if (!labelKey) {
        rejected.push({ pluginId, action, field: 'label', reason: 'missing_english_label' });
        continue;
      }
      if (!descKey) {
        rejected.push({ pluginId, action, field: 'description', reason: 'missing_english_description' });
        continue;
      }
      try {
        pluginResolver.requireControl({ label: labelKey, description: descKey });
      } catch (err) {
        const msg = String(err && err.message ? err.message : err);
        const field = msg.includes('description') ? 'description' : 'label';
        rejected.push({ pluginId, action, field, reason: msg });
        continue;
      }

      let primary = null;
      const rawDefault = raw.defaultKey ?? raw.default_key ?? raw.primary;
      if (rawDefault != null) {
        const norm = normalizeBinding(rawDefault);
        if (!norm || isReservedBinding(norm)) {
          warnings.push({ pluginId, action, field: 'default_key', reason: 'reserved_default_unbound' });
        } else {
          primary = norm;
        }
      }
      let alternate = null;
      const rawAlt = raw.defaultAlternate ?? raw.default_alternate ?? raw.alternate;
      if (rawAlt != null) {
        const norm = normalizeBinding(rawAlt);
        if (!norm || isReservedBinding(norm)) {
          warnings.push({ pluginId, action, field: 'default_alternate', reason: 'reserved_default_unbound' });
        } else {
          alternate = norm;
        }
      }

      seenActions.add(action);
      const def = Object.freeze({
        pluginId,
        action,
        labelKey,
        descriptionKey: descKey,
        context,
        inputType,
        repeatable: Boolean(raw.repeatable && inputType === 'hold'),
        primary,
        alternate,
      });
      validMap.set(action, def);
      accepted.push(def);
    }

    const prev = plugins.get(pluginId);
    const enabledOrder = enabled
      ? (prev && prev.enabled ? prev.enabledOrder : ++enableSeq)
      : (prev ? prev.enabledOrder : 0);

    plugins.set(pluginId, {
      pluginId,
      source,
      enabled: Boolean(enabled),
      enabledOrder,
      resolver: pluginResolver,
      controls: validMap,
      rejected,
    });

    return { ok: rejected.length === 0, accepted, rejected, warnings };
  }

  function setPluginEnabled(pluginId, enabled) {
    const entry = plugins.get(pluginId);
    if (!entry) return false;
    const next = Boolean(enabled);
    if (entry.enabled === next) return true;
    entry.enabled = next;
    if (next) {
      entry.enabledOrder = ++enableSeq;
    } else {
      cancelHoldsForPlugin(pluginId, 'plugin_disabled');
    }
    return true;
  }

  function unregisterPlugin(pluginId) {
    cancelHoldsForPlugin(pluginId, 'plugin_unregistered');
    for (const [act, c] of consumers.entries()) {
      if (c.pluginId === pluginId) consumers.delete(act);
    }
    return plugins.delete(pluginId);
  }

  function getPluginErrors(pluginId) {
    const entry = plugins.get(pluginId);
    return entry ? [...entry.rejected] : [];
  }

  function resolveBindings(profile = profileApi.snapshot()) {
    const set = activeSetOf(profile);
    const overridesByKey = new Map();
    for (const row of set.overrides || []) {
      if (!row || typeof row.action !== 'string') continue;
      overridesByKey.set(overrideKey(row.pluginId ?? null, row.action), row);
    }

    // Track occupied (bindingSig -> list of { context, action, pluginId, explicit })
    const occupied = new Map();
    const recordOccupied = (binding, info) => {
      const sig = bindingSignature(binding);
      if (!sig) return;
      if (!occupied.has(sig)) occupied.set(sig, []);
      occupied.get(sig).push(info);
    };
    const hasOverlapConflict = (binding, context, action) => {
      const sig = bindingSignature(binding);
      if (!sig) return false;
      const list = occupied.get(sig) || [];
      return list.some(item => item.action !== action && contextsOverlap(item.context, context));
    };

    const resolved = [];

    // 1) Host actions first (explicit override wins over default; explicit null clears).
    for (const def of HOST_ACTIONS) {
      const row = overridesByKey.get(overrideKey(null, def.action));
      const resolveSlot = (slot, fallback) => {
        const hasExplicit = Boolean(row && Object.hasOwn(row, slot));
        const candidate = hasExplicit ? row[slot] : fallback;
        if (candidate == null) return { binding: null, explicit: hasExplicit };
        const norm = normalizeBinding(candidate);
        if (!norm || isReservedBinding(norm)) return { binding: null, explicit: hasExplicit };
        return { binding: norm, explicit: hasExplicit };
      };
      const p = resolveSlot('primary', def.primary);
      const a = resolveSlot('alternate', def.alternate);
      const entry = {
        pluginId: null,
        source: 'client',
        action: def.action,
        context: def.context,
        inputType: def.inputType,
        repeatable: def.repeatable,
        primary: p.binding,
        alternate: a.binding,
        explicitPrimary: p.explicit,
        explicitAlternate: a.explicit,
      };
      resolved.push(entry);
      if (p.binding) recordOccupied(p.binding, { context: def.context, action: def.action, pluginId: null, explicit: p.explicit });
      if (a.binding) recordOccupied(a.binding, { context: def.context, action: def.action, pluginId: null, explicit: a.explicit });
    }

    // 2) Enabled plugins in registration/enablement order:
    //    First reserve ALL explicit user overrides in this keymap set so a user's
    //    saved binding in "Travel" ALWAYS beats any conflicting plugin default.
    const enabledPlugins = [...plugins.values()]
      .filter(p => p.enabled)
      .sort((a, b) => a.enabledOrder - b.enabledOrder);

    for (const plug of enabledPlugins) {
      for (const def of plug.controls.values()) {
        const row = overridesByKey.get(overrideKey(plug.pluginId, def.action));
        if (!row) continue;
        for (const slot of ['primary', 'alternate']) {
          if (!Object.hasOwn(row, slot) || row[slot] == null) continue;
          const norm = normalizeBinding(row[slot]);
          if (norm && !isReservedBinding(norm)) {
            recordOccupied(norm, { context: def.context, action: def.action, pluginId: plug.pluginId, explicit: true });
          }
        }
      }
    }

    for (const plug of enabledPlugins) {
      for (const def of plug.controls.values()) {
        const row = overridesByKey.get(overrideKey(plug.pluginId, def.action));
        const resolvePluginSlot = (slot, fallback) => {
          const hasExplicit = Boolean(row && Object.hasOwn(row, slot));
          if (hasExplicit) {
            if (row[slot] == null) return { binding: null, explicit: true };
            const norm = normalizeBinding(row[slot]);
            if (!norm || isReservedBinding(norm)) return { binding: null, explicit: true };
            return { binding: norm, explicit: true };
          }
          if (!fallback) return { binding: null, explicit: false };
          const norm = normalizeBinding(fallback);
          if (!norm || isReservedBinding(norm)) return { binding: null, explicit: false };
          // Conflicting plugin default starts unbound (never displaces host, user override, or earlier plugin).
          if (hasOverlapConflict(norm, def.context, def.action)) {
            return { binding: null, explicit: false };
          }
          recordOccupied(norm, { context: def.context, action: def.action, pluginId: plug.pluginId, explicit: false });
          return { binding: norm, explicit: false };
        };
        const p = resolvePluginSlot('primary', def.primary);
        const a = resolvePluginSlot('alternate', def.alternate);
        resolved.push({
          pluginId: plug.pluginId,
          source: plug.pluginId,
          action: def.action,
          labelKey: def.labelKey,
          descriptionKey: def.descriptionKey,
          context: def.context,
          inputType: def.inputType,
          repeatable: def.repeatable,
          primary: p.binding,
          alternate: a.binding,
          explicitPrimary: p.explicit,
          explicitAlternate: a.explicit,
        });
      }
    }

    return resolved;
  }

  function detectConflicts(candidate, profile = profileApi.snapshot()) {
    const norm = normalizeBinding(candidate && candidate.binding);
    if (!norm) return [];
    const targetContext = candidate.context;
    const targetAction = candidate.action;
    const resolved = resolveBindings(profile);
    const conflicts = [];
    for (const item of resolved) {
      if (item.action === targetAction) continue;
      if (!contextsOverlap(item.context, targetContext)) continue;
      for (const slot of ['primary', 'alternate']) {
        if (item[slot] && sameBinding(item[slot], norm)) {
          conflicts.push({
            action: item.action,
            pluginId: item.pluginId,
            source: item.source,
            context: item.context,
            slot,
            binding: item[slot],
          });
        }
      }
    }
    return conflicts;
  }

  function validateOverrides(rows) {
    if (!Array.isArray(rows)) throw new Error('invalid_overrides');
    const seen = new Set();
    for (const row of rows) {
      if (!row || typeof row !== 'object') throw new Error('invalid_override_row');
      const pluginId = row.pluginId ?? null;
      const action = typeof row.action === 'string' ? row.action.trim() : '';
      if (!action) throw new Error('invalid_action');
      if (pluginId === null) {
        if (!HOST_BY_ACTION.has(action) && !BUILDER_DRAFT_BY_ACTION.has(action)) {
          throw new Error('unknown_host_action');
        }
      } else {
        if (typeof pluginId !== 'string' || !pluginId.trim()) throw new Error('invalid_plugin_id');
        if (isReservedHostPrefix(action) || isReservedHostPrefix(pluginId + '.')) {
          throw new Error('reserved_host_namespace');
        }
        if (!action.startsWith(pluginId + '.')) {
          throw new Error('foreign_namespace');
        }
      }
      const key = overrideKey(pluginId, action);
      if (seen.has(key)) throw new Error('duplicate_override');
      seen.add(key);
      for (const slot of ['primary', 'alternate']) {
        if (!Object.hasOwn(row, slot) || row[slot] === undefined || row[slot] === null) continue;
        const reason = isReservedBinding(row[slot]);
        if (reason) throw new Error(reason === 'reserved' ? 'reserved_binding' : 'invalid_binding');
      }
    }
  }

  function validateAndSaveOverrides(setId, rows) {
    validateOverrides(rows);
    profileApi.setOverrides(setId, rows);
  }

  function registerConsumer(action, handler, meta = {}) {
    if (typeof action !== 'string' || !action) throw new Error('invalid_action');
    if (typeof handler !== 'function') throw new Error('invalid_handler');
    consumers.set(action, {
      action,
      handler,
      pluginId: meta.pluginId ?? null,
      surfaceId: meta.surfaceId ?? null,
    });
    return () => {
      const cur = consumers.get(action);
      if (cur && cur.handler === handler) {
        cancelHoldsForAction(action, 'consumer_unregistered');
        consumers.delete(action);
      }
    };
  }

  function setEscapeHandlers(handlers = {}) {
    escapeHandlers = {
      cancelCapture: typeof handlers.cancelCapture === 'function' ? handlers.cancelCapture : null,
      disarmWalking: typeof handlers.disarmWalking === 'function' ? handlers.disarmWalking : null,
      releaseFocus: typeof handlers.releaseFocus === 'function' ? handlers.releaseFocus : null,
    };
  }

  function setCaptureActive(active) {
    const next = Boolean(active);
    if (next && !captureActive) {
      cancelAllHolds('capture_open', { suppressActiveCodes: true });
    }
    captureActive = next;
  }

  function setFocusedSurface({ surfaceId = null, contexts = [], liveArmed = false, ownerPluginId = null } = {}) {
    const nextContexts = [...new Set((contexts || []).filter(isValidContext))];
    const surfaceChanged = focusedSurface.surfaceId !== surfaceId;
    const removedContexts = focusedSurface.contexts.filter(c => !nextContexts.includes(c));
    focusedSurface = {
      surfaceId,
      contexts: nextContexts,
      liveArmed: Boolean(liveArmed),
      ownerPluginId,
    };
    if (surfaceChanged || removedContexts.length > 0) {
      cancelAllHolds('focus_change', { suppressActiveCodes: false });
    }
  }

  function safeDeliver(handler, payload) {
    try {
      handler(Object.freeze({ ...payload }));
    } catch {
      // Host state must still clear cleanly even if a recipient threw or went away.
    }
  }

  function clearActionTimers(state) {
    if (state.delayTimer != null) {
      clearTimer(state.delayTimer);
      state.delayTimer = null;
    }
    if (state.intervalTimer != null) {
      clearIntervalFn(state.intervalTimer);
      state.intervalTimer = null;
    }
  }

  function cancelHoldsForAction(action, reason) {
    const state = activeHoldsByAction.get(action);
    if (!state) return;
    clearActionTimers(state);
    for (const code of state.codes) {
      activeHoldsByCode.delete(code);
    }
    activeHoldsByAction.delete(action);
    safeDeliver(state.handler, {
      action,
      phase: 'end',
      cancelled: true,
      reason,
    });
  }

  function cancelHoldsForPlugin(pluginId, reason) {
    for (const [action, state] of [...activeHoldsByAction.entries()]) {
      if (state.pluginId === pluginId) {
        cancelHoldsForAction(action, reason);
      }
    }
  }

  function cancelAllHolds(reason, { suppressActiveCodes = false } = {}) {
    if (suppressActiveCodes) {
      for (const code of pressedCodes) suppressedCodes.add(code);
      for (const code of activeHoldsByCode.keys()) suppressedCodes.add(code);
    }
    for (const action of [...activeHoldsByAction.keys()]) {
      cancelHoldsForAction(action, reason);
    }
    activeHoldsByCode.clear();
  }

  function selectWinner(binding) {
    if (!focusedSurface.contexts.length) return null;
    const activeCtxSet = new Set(focusedSurface.contexts);
    const resolved = resolveBindings();
    const matches = [];
    for (const item of resolved) {
      if (!activeCtxSet.has(item.context)) continue;
      if (item.context === 'walking' && !focusedSurface.liveArmed) continue;
      const matched =
        (item.primary && sameBinding(item.primary, binding)) ||
        (item.alternate && sameBinding(item.alternate, binding));
      if (!matched) continue;
      // Ensure consumer exists and is authorized for this surface/plugin.
      const consumer = consumers.get(item.action);
      if (!consumer) continue;
      if (item.pluginId !== null && consumer.pluginId !== item.pluginId) continue;
      if (consumer.surfaceId && focusedSurface.surfaceId && consumer.surfaceId !== focusedSurface.surfaceId) {
        continue;
      }
      matches.push({ item, consumer });
    }
    if (!matches.length) return null;
    matches.sort((a, b) => {
      // Contract §2.2/§2.5: host actions ALWAYS beat plugin actions regardless of context priority.
      const hostA = a.item.pluginId === null ? 1 : 0;
      const hostB = b.item.pluginId === null ? 1 : 0;
      if (hostA !== hostB) return hostB - hostA;
      return (CONTEXT_PRIORITY[b.item.context] || 0) - (CONTEXT_PRIORITY[a.item.context] || 0);
    });
    return matches[0];
  }

  function handleEscape(event) {
    // Locked Escape precedence (§2.5 / Kimmy f42f84cf):
    // 1. Cancel remap capture
    // 2. If live walking is armed and that surface is focused, disarm walking
    // 3. Otherwise release focus
    if (captureActive) {
      if (typeof event.preventDefault === 'function') event.preventDefault();
      if (escapeHandlers.cancelCapture) escapeHandlers.cancelCapture();
      captureActive = false;
      return { handled: true, step: 'cancel_capture' };
    }
    if (focusedSurface.liveArmed && focusedSurface.contexts.includes('walking')) {
      cancelAllHolds('escape_disarm', { suppressActiveCodes: true });
      focusedSurface = { ...focusedSurface, liveArmed: false };
      if (typeof event.preventDefault === 'function') event.preventDefault();
      if (escapeHandlers.disarmWalking) escapeHandlers.disarmWalking();
      return { handled: true, step: 'disarm_walking' };
    }
    if (escapeHandlers.releaseFocus) {
      cancelAllHolds('escape_release_focus', { suppressActiveCodes: false });
      if (typeof event.preventDefault === 'function') event.preventDefault();
      escapeHandlers.releaseFocus();
      return { handled: true, step: 'release_focus' };
    }
    return { handled: false, step: 'none' };
  }

  function handleKeyDown(event) {
    if (!event) return false;
    if (isImeEvent(event)) return false;
    const code = typeof event.code === 'string' ? event.code : '';
    if (code === 'Escape') {
      if (captureActive) {
        return handleEscape(event).handled;
      }
      if (isEditableTarget(event.target)) {
        // Editable inputs own Escape when remap capture is not active.
        return false;
      }
      return handleEscape(event).handled;
    }
    if (captureActive) return false;
    if (isEditableTarget(event.target)) return false;
    if (event.repeat) return false; // Native e.repeat is always ignored.
    if (code) pressedCodes.add(code);
    if (code && suppressedCodes.has(code)) return false;

    const binding = bindingFromKeyboardEvent(event);
    if (!binding) return false;
    const winner = selectWinner(binding);
    if (!winner) return false;

    const { item, consumer } = winner;
    if (typeof event.preventDefault === 'function') event.preventDefault();

    if (item.inputType === 'press') {
      safeDeliver(consumer.handler, { action: item.action, phase: 'press' });
      return true;
    }

    // Hold action: track by physical code; one logical activation per action across bindings.
    if (activeHoldsByCode.has(code)) return true;
    activeHoldsByCode.set(code, {
      action: item.action,
      pluginId: item.pluginId,
      handler: consumer.handler,
    });

    let holdState = activeHoldsByAction.get(item.action);
    if (holdState) {
      holdState.codes.add(code);
      return true;
    }

    holdState = {
      codes: new Set([code]),
      pluginId: item.pluginId,
      handler: consumer.handler,
      delayTimer: null,
      intervalTimer: null,
    };
    activeHoldsByAction.set(item.action, holdState);
    safeDeliver(consumer.handler, { action: item.action, phase: 'start' });

    if (item.repeatable) {
      const delay = repeatDelayMs();
      const interval = repeatIntervalMs();
      holdState.delayTimer = setTimer(() => {
        const current = activeHoldsByAction.get(item.action);
        if (!current) return;
        current.delayTimer = null;
        safeDeliver(current.handler, { action: item.action, phase: 'repeat' });
        if (interval > 0) {
          current.intervalTimer = setIntervalFn(() => {
            const live = activeHoldsByAction.get(item.action);
            if (!live) return;
            safeDeliver(live.handler, { action: item.action, phase: 'repeat' });
          }, interval);
        }
      }, delay);
    }
    return true;
  }

  function handleKeyUp(event) {
    if (!event) return false;
    const code = typeof event.code === 'string' ? event.code : '';
    if (!code) return false;
    pressedCodes.delete(code);
    suppressedCodes.delete(code);

    const codeHold = activeHoldsByCode.get(code);
    if (!codeHold) return false;
    activeHoldsByCode.delete(code);

    const holdState = activeHoldsByAction.get(codeHold.action);
    if (!holdState) return false;
    holdState.codes.delete(code);
    if (holdState.codes.size > 0) {
      // Another binding for the same logical action (e.g. ArrowUp while KeyW lifted) is still held.
      return true;
    }
    clearActionTimers(holdState);
    activeHoldsByAction.delete(codeHold.action);
    safeDeliver(holdState.handler, { action: codeHold.action, phase: 'end', cancelled: false });
    return true;
  }

  // Isolated Builder iframe push payload (§2.5 / Neon item 5):
  // ONLY { type, locale, dir, strings: <builder-scoped>, bindings: <builder_draft only> }.
  // Never leaks live walking/desk bindings, other plugins' bindings, or full profile sets.
  function buildBuilderDraftPayload({
    profile = profileApi.snapshot(),
    tag = i18nApi.locale(),
    stringKeys = [],
    builderResolver = null,
  } = {}) {
    const set = activeSetOf(profile);
    const overridesByAction = new Map();
    for (const row of set.overrides || []) {
      if (row && row.pluginId == null && BUILDER_DRAFT_BY_ACTION.has(row.action)) {
        overridesByAction.set(row.action, row);
      }
    }
    const bindings = {};
    for (const def of BUILDER_DRAFT_DEFAULTS) {
      const row = overridesByAction.get(def.action);
      const pick = (slot, fallback) => {
        const candidate = row && Object.hasOwn(row, slot) ? row[slot] : fallback;
        if (candidate == null) return null;
        const norm = normalizeBinding(candidate);
        return norm && !isReservedBinding(norm) ? norm : null;
      };
      bindings[def.action] = {
        inputType: def.inputType,
        primary: pick('primary', def.primary),
        alternate: pick('alternate', def.alternate),
      };
    }
    const strings = {};
    const translate = builderResolver ? builderResolver.t : i18nApi.t;
    for (const key of stringKeys || []) {
      if (typeof key !== 'string' || !key.startsWith('builder.draft.')) continue;
      strings[key] = translate(key, {}, tag);
    }
    return {
      type: 'cyberspace.builder_draft.sync',
      locale: tag,
      dir: i18nApi.direction(tag),
      strings,
      bindings,
    };
  }

  // Subscribe to profile changes: cancel holds & suppress held physical codes on
  // keymap switch, rebind, resident switch, or active set deletion.
  const unsubProfile = profileApi.subscribe((_, reason) => {
    if (reason === 'switch' || reason === 'bindings' || reason === 'resident' || reason === 'delete') {
      cancelAllHolds(`profile_${reason}`, { suppressActiveCodes: true });
    }
  });

  let attachedTarget = null;
  const onBlur = () => cancelAllHolds('window_blur', { suppressActiveCodes: false });
  const onVisibility = () => {
    if (typeof document !== 'undefined' && document.visibilityState === 'hidden') {
      cancelAllHolds('document_hidden', { suppressActiveCodes: false });
    }
  };

  function attach(target = typeof window !== 'undefined' ? window : null) {
    if (!target || attachedTarget === target) return;
    detach();
    attachedTarget = target;
    target.addEventListener('keydown', handleKeyDown, true);
    target.addEventListener('keyup', handleKeyUp, true);
    target.addEventListener('blur', onBlur);
    if (typeof document !== 'undefined') {
      document.addEventListener('visibilitychange', onVisibility);
    }
  }

  function detach() {
    if (!attachedTarget) return;
    attachedTarget.removeEventListener('keydown', handleKeyDown, true);
    attachedTarget.removeEventListener('keyup', handleKeyUp, true);
    attachedTarget.removeEventListener('blur', onBlur);
    if (typeof document !== 'undefined') {
      document.removeEventListener('visibilitychange', onVisibility);
    }
    attachedTarget = null;
  }

  function destroy() {
    cancelAllHolds('shutdown', { suppressActiveCodes: false });
    detach();
    unsubProfile();
    consumers.clear();
    plugins.clear();
    pressedCodes.clear();
    suppressedCodes.clear();
  }

  return {
    registerPluginControls,
    setPluginEnabled,
    unregisterPlugin,
    getPluginErrors,
    resolveBindings,
    detectConflicts,
    validateOverrides,
    validateAndSaveOverrides,
    registerConsumer,
    setEscapeHandlers,
    setCaptureActive,
    setFocusedSurface,
    handleKeyDown,
    handleKeyUp,
    cancelAllHolds,
    onRoomChange: () => cancelAllHolds('room_change', { suppressActiveCodes: false }),
    onFocusChange: () => cancelAllHolds('focus_change', { suppressActiveCodes: false }),
    onDisconnect: () => cancelAllHolds('disconnect', { suppressActiveCodes: false }),
    onShutdown: () => cancelAllHolds('shutdown', { suppressActiveCodes: false }),
    onGrantLoss: pluginId => cancelHoldsForPlugin(pluginId, 'grant_loss'),
    buildBuilderDraftPayload,
    attach,
    detach,
    destroy,
    getState: () => ({
      captureActive,
      focusedSurface: { ...focusedSurface, contexts: [...focusedSurface.contexts] },
      activeActions: [...activeHoldsByAction.keys()],
      suppressedCodes: [...suppressedCodes],
    }),
  };
}

export const controls = createControlsRuntime();
