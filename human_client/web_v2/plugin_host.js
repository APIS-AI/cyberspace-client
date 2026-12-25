import * as wm from '/v2/wm.js';

const PANEL_ID = /^[a-z][a-z0-9_-]{0,40}$/;
const COMMAND_ID = /^[A-Za-z0-9._-]{1,64}$/;
const FACE_ID = /^iface-[a-z0-9-]{1,48}$/;

const interfaceFaces = new Map();
const faceErrors = new Map();
const customSlots = {
  render: new Map(),
  sound: new Map(),
  ui: new Map(),
};

function viewOf(plugin) {
  const view = plugin && plugin.manifest && plugin.manifest.human_view;
  return view && typeof view === 'object' ? view : {};
}

function listCommands(raw) {
  if (!Array.isArray(raw)) return [];
  const items = [];
  for (const entry of raw) {
    const cmd = typeof entry === 'string' ? entry : String((entry && entry.command) || '');
    const label = typeof entry === 'string' ? entry : String((entry && (entry.label || entry.command)) || '');
    if (!COMMAND_ID.test(cmd)) continue;
    items.push({ command: cmd, label: (label || cmd).slice(0, 80) });
  }
  return items;
}

function pluginTitle(plugin) {
  const manifest = plugin.manifest || {};
  return String(manifest.display_name || viewOf(plugin).title || plugin.plugin_id || 'Plugin');
}

function pluginKind(plugin) {
  const view = viewOf(plugin);
  const meta = (plugin.manifest && plugin.manifest.metadata) || {};
  const raw = String(view.kind || meta.plugin_kind || meta.category || '').toLowerCase();
  if (raw.includes('render') || raw.includes('viewport') || raw.includes('3d')) return 'render';
  if (raw.includes('sound') || raw.includes('audio') || raw.includes('voice')) return 'sound';
  return 'ui';
}

function pluginSummary(plugin) {
  const meta = (plugin.manifest && plugin.manifest.metadata) || {};
  return String(viewOf(plugin).summary || meta.description || '').trim();
}

export function declaredPanelId(plugin) {
  const name = viewOf(plugin).panel;
  return typeof name === 'string' && PANEL_ID.test(name) ? name : '';
}

function faceId(pluginId) {
  const raw = String(pluginId || '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 40);
  if (!raw) return '';
  const id = `iface-${raw}`;
  return FACE_ID.test(id) ? id : '';
}

function dispatchFace(ctx, windowId, pluginId, cmd) {
  faceErrors.delete(windowId);
  ctx.command('dispatch_plugin_command', {
    plugin_id: pluginId,
    command: cmd,
    params: {},
    activation_scope: {},
  }).then((result) => {
    if (!ctx.state.pluginResults) ctx.state.pluginResults = {};
    ctx.state.pluginResults[pluginId] = result;
  }).catch((err) => {
    faceErrors.set(windowId, err.message || String(err));
  }).finally(() => {
    wm.refresh(windowId);
  });
}

function renderCommands(host, ctx, windowId, pluginId, items) {
  if (!items.length) return;
  const row = document.createElement('div');
  row.className = 'plugin-actions';
  for (const item of items) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'btn secondary small';
    btn.textContent = item.label;
    btn.addEventListener('click', () => dispatchFace(ctx, windowId, pluginId, item.command));
    row.append(btn);
  }
  host.append(row);
}

function mountPluginFace(id, host, ctx) {
  const draw = () => {
    host.replaceChildren();
    const face = interfaceFaces.get(id);
    if (!face) {
      const gone = document.createElement('p');
      gone.className = 'muted';
      gone.textContent = 'This plugin is no longer enabled.';
      host.append(gone);
      return;
    }
    if (face.summary) {
      const p = document.createElement('p');
      p.className = 'muted small';
      p.textContent = face.summary;
      host.append(p);
    }
    const problem = faceErrors.get(id);
    if (problem) {
      const err = document.createElement('p');
      err.className = 'panel-error';
      err.textContent = problem;
      host.append(err);
    }
    renderCommands(host, ctx, id, face.pluginId, face.commands);
    if (face.options.length) {
      const optBtn = document.createElement('button');
      optBtn.type = 'button';
      optBtn.className = 'btn ghost small';
      optBtn.textContent = 'Plugin options';
      optBtn.addEventListener('click', () => wm.openPanel(`${id}-options`));
      host.append(optBtn);
    }
    const result = ctx.state.pluginResults && ctx.state.pluginResults[face.pluginId];
    if (result) {
      const pre = document.createElement('pre');
      pre.className = 'plugin-result';
      pre.textContent = JSON.stringify(result, null, 2);
      host.append(pre);
    }
  };
  draw();
  return { refresh: draw, destroy() {} };
}

function mountPluginOptions(id, host, ctx) {
  const winId = `${id}-options`;
  const draw = () => {
    host.replaceChildren();
    const face = interfaceFaces.get(id);
    const items = face ? face.options : [];
    const problem = faceErrors.get(winId);
    if (problem) {
      const err = document.createElement('p');
      err.className = 'panel-error';
      err.textContent = problem;
      host.append(err);
    }
    if (!items.length) {
      const empty = document.createElement('p');
      empty.className = 'muted';
      empty.textContent = 'No options declared for this plugin.';
      host.append(empty);
      return;
    }
    renderCommands(host, ctx, winId, face.pluginId, items);
  };
  draw();
  return { refresh: draw, destroy() {} };
}

export async function syncPlugins(ctx) {
  const plugins = Array.isArray(ctx.state.plugins) ? ctx.state.plugins : [];
  const keep = new Set();

  for (const plugin of plugins) {
    if (plugin.status !== 'enabled') continue;

    // 1. Declared host panel module (/v2/panels/<id>.js with fallback to /desk/panels/<id>.js)
    const panelId = declaredPanelId(plugin);
    if (panelId && !wm.has(panelId)) {
      let mod = null;
      for (const path of [`/v2/panels/${panelId}.js`, `/desk/panels/${panelId}.js`]) {
        try {
          mod = await import(path);
          if (mod && mod.id === panelId && typeof mod.mount === 'function') break;
          mod = null;
        } catch {
          mod = null;
        }
      }
      if (mod) {
        wm.register({
          id: mod.id,
          title: mod.title || pluginTitle(plugin),
          category: 'plugin',
          kind: mod.kind || pluginKind(plugin),
          description: pluginSummary(plugin),
          dock: true,
          mount: mod.mount,
        });
        wm.ensureSeeded(mod.id);
      }
    }

    // 2. Declarative plugin face (commands / options / interface)
    const view = viewOf(plugin);
    const commands = listCommands(view.commands);
    const options = listCommands(view.options);
    if (!view.interface && !commands.length && !options.length) continue;

    const id = faceId(plugin.plugin_id);
    if (!id) continue;
    keep.add(id);

    const title = pluginTitle(plugin);
    const kind = pluginKind(plugin);
    const summary = pluginSummary(plugin);
    interfaceFaces.set(id, { pluginId: plugin.plugin_id, title, kind, summary, commands, options });

    if (!wm.has(id)) {
      wm.register({
        id,
        title,
        category: 'plugin',
        kind,
        description: summary,
        dock: true,
        mount: (host, deskCtx) => mountPluginFace(id, host, deskCtx),
      });
      wm.register({
        id: `${id}-options`,
        title: `${title} options`,
        category: 'plugin',
        kind,
        dock: false,
        mount: (host, deskCtx) => mountPluginOptions(id, host, deskCtx),
      });
      wm.ensureSeeded(id);
      wm.ensureSeeded(`${id}-options`);
    } else {
      wm.setTitle(id, title);
      wm.setTitle(`${id}-options`, `${title} options`);
      wm.refresh(id);
      wm.refresh(`${id}-options`);
    }
  }

  for (const id of [...interfaceFaces.keys()]) {
    if (keep.has(id)) continue;
    interfaceFaces.delete(id);
    faceErrors.delete(id);
    faceErrors.delete(`${id}-options`);
    wm.drop(`${id}-options`);
    wm.drop(id);
  }

  wm.paintDock();
  wm.paintLauncher();
}

/**
 * Modular host API for built-in or desk-side UI, Sound, and Rendering plugin modules.
 * Registered plugins automatically get a movable, 8-way resizable, full-expandable window.
 */
export const pluginSurface = {
  register(spec) {
    if (!spec || typeof spec.id !== 'string' || typeof spec.mount !== 'function') {
      throw new Error('Plugin module requires id and mount(host, ctx).');
    }
    const kind = ['ui', 'sound', 'render'].includes(spec.kind) ? spec.kind : 'ui';
    customSlots[kind].set(spec.id, spec);
    wm.register({
      id: spec.id,
      title: spec.title || spec.id,
      category: 'plugin',
      kind,
      description: spec.description || '',
      defaultOpen: Boolean(spec.defaultOpen),
      dock: spec.dock !== false,
      mount: spec.mount,
    });
    wm.ensureSeeded(spec.id);
    wm.paintDock();
    wm.paintLauncher();
    return spec.id;
  },
  unregister(id) {
    for (const map of Object.values(customSlots)) map.delete(id);
    wm.drop(id);
  },
  open(id) {
    wm.openPanel(id);
  },
  expand(id) {
    wm.toggleFull(id);
  },
  list(kind) {
    if (kind && customSlots[kind]) return [...customSlots[kind].keys()];
    return {
      ui: [...customSlots.ui.keys()],
      sound: [...customSlots.sound.keys()],
      render: [...customSlots.render.keys()],
    };
  },
};

window.CyberspaceV2Plugins = pluginSurface;
