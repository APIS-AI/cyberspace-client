import * as layout from '/desk/modules/layout.js';
import { infoMark } from '/desk/modules/info.js';
import { classesFrom, definedClass, definitionAdd, placeDeclared } from '/desk/modules/things.js';

// A plugin does not run its own page script. It can name controls this desk already knows.
// manifest.human_view.commands is a list of { command, label } sent with dispatch_plugin_command.
// manifest.human_view.panel is a desk module id, [a-z][a-z0-9_-]{0,40}, loaded from /desk/panels/<id>.js.

const PANEL_ID = /^[a-z][a-z0-9_-]{0,40}$/;
const COMMAND_ID = /^[A-Za-z0-9._-]{1,64}$/;
let selectedPluginId = '';

export const id = 'plugins';
export const title = 'Plugins';

export function declaredPanelId(plugin) {
  const view = plugin && plugin.manifest && plugin.manifest.human_view;
  const name = view && typeof view.panel === 'string' ? view.panel : '';
  return PANEL_ID.test(name) ? name : '';
}

function viewOf(plugin) {
  const view = plugin && plugin.manifest && plugin.manifest.human_view;
  return view && typeof view === 'object' ? view : {};
}

function viewCommands(plugin) {
  const raw = viewOf(plugin).commands;
  if (!Array.isArray(raw)) return [];
  const items = [];
  for (const entry of raw) {
    const command = typeof entry === 'string' ? entry : String(entry && entry.command || '');
    const label = typeof entry === 'string' ? entry : String(entry && (entry.label || entry.command) || '');
    if (!COMMAND_ID.test(command)) continue;
    items.push({ command, label: (label || command).slice(0, 80) });
  }
  return items;
}

function pluginTitle(plugin) {
  const manifest = plugin.manifest || {};
  return String(manifest.display_name || viewOf(plugin).title || plugin.plugin_id || 'Plugin');
}

function pluginSummary(plugin) {
  const manifest = plugin.manifest || {};
  const metadata = manifest.metadata || {};
  return String(viewOf(plugin).summary || metadata.description || '').trim();
}

function manifestMetadata(plugin) {
  const manifest = plugin.manifest || {};
  const metadata = manifest.metadata;
  return metadata && typeof metadata === 'object' && !Array.isArray(metadata) ? metadata : {};
}

function aboutLines(plugin) {
  const manifest = plugin.manifest || {};
  const metadata = manifestMetadata(plugin);
  const view = viewOf(plugin);
  const lines = [];
  const summary = pluginSummary(plugin);
  if (summary) lines.push(summary);
  const extra = String(view.about || metadata.about || manifest.about || '').trim();
  if (extra && extra !== summary) lines.push(extra);
  const version = String(manifest.version || metadata.version || '').trim();
  if (version) lines.push(`Version \u00b7 ${version}`);
  const creator = String(manifest.creator_display_name || metadata.author || '').trim();
  if (creator) lines.push(`By \u00b7 ${creator}`);
  const id = String(plugin.plugin_id || '').trim();
  if (id) lines.push(id);
  return lines;
}

function sectionHeading(label) {
  const heading = document.createElement('h4');
  heading.className = 'plugin-section';
  heading.textContent = label;
  return heading;
}

function additionWords(addition) {
  return [
    ...addition.affordances,
    ...addition.attachment_slots,
    ...Object.keys(addition.metadata),
  ].filter(Boolean);
}

function definitionLines(plugin, ctx) {
  const lines = [];
  const itemClass = definedClass(plugin);
  if (itemClass) {
    const kind = itemClass.is_fungible ? 'a stack' : 'one of a kind';
    lines.push(`Class \u00b7 ${itemClass.name} \u00b7 ${itemClass.definition_type} \u00b7 ${kind}`);
  }
  const addition = definitionAdd(plugin);
  if (!addition) return lines;
  const words = additionWords(addition).join(', ');
  if (addition.target === 'class') {
    const named = classesFrom(ctx).find((item) => item.definition_id === addition.definition_id);
    const label = named ? named.name : addition.definition_id;
    lines.push(`Adds ${words} to the class ${label}`);
  } else {
    lines.push(`Adds ${words} to one item`);
  }
  return lines;
}

function statusActions(plugin) {
  const blocked = !plugin.runtime_contract_ok
    || (Array.isArray(plugin.missing_required_permissions) && plugin.missing_required_permissions.length > 0);
  const required = Boolean(plugin.required);
  if (plugin.status === 'discovered') {
    return [['Install', 'installed', blocked]];
  }
  if (plugin.status === 'installed') {
    return [['Turn on', 'enabled', blocked], ['Remove', 'discovered', required]];
  }
  if (plugin.status === 'enabled') {
    return [['Turn off', 'disabled', required]];
  }
  if (plugin.status === 'disabled') {
    return [['Turn on', 'enabled', blocked], ['Remove', 'discovered', required]];
  }
  return [];
}

function blockReason(plugin) {
  if (!plugin.runtime_contract_ok) {
    return `This plugin's contract is not ready: ${(plugin.runtime_contract_errors || []).join(', ')}`;
  }
  if (Array.isArray(plugin.missing_required_permissions) && plugin.missing_required_permissions.length) {
    return `Grant the required permissions first: ${plugin.missing_required_permissions.join(', ')}`;
  }
  if (plugin.required) return 'A required plugin stays installed.';
  return '';
}

export function mount(host, ctx) {
  const draw = () => {
    host.replaceChildren();
    const plugins = (Array.isArray(ctx.state.plugins) ? ctx.state.plugins : []).filter((plugin) => {
      return String(plugin.plugin_id || '').trim() && plugin.status !== 'removed';
    });
    const error = document.createElement('p');
    error.className = 'panel-error';
    error.textContent = ctx.state.pluginError || '';
    if (!ctx.state.pluginError) error.hidden = true;
    host.append(error);
    if (!plugins.length) {
      const empty = document.createElement('p');
      empty.className = 'empty';
      empty.textContent = 'This node has no plugins to turn on.';
      host.append(empty);
      return;
    }
    const ids = plugins.map((plugin) => String(plugin.plugin_id));
    if (!ids.includes(selectedPluginId)) selectedPluginId = ids[0];
    const pickRow = document.createElement('div');
    pickRow.className = 'ask';
    const pick = document.createElement('select');
    pick.setAttribute('aria-label', 'Plugins');
    pick.disabled = Boolean(ctx.state.pluginBusy);
    for (const plugin of plugins) {
      const option = document.createElement('option');
      const status = String(plugin.status || 'discovered');
      option.value = String(plugin.plugin_id);
      option.textContent = `${pluginTitle(plugin)} \u00b7 ${status}`;
      pick.append(option);
    }
    pick.value = selectedPluginId;
    pick.addEventListener('change', () => {
      selectedPluginId = pick.value;
      draw();
    });
    pickRow.append(pick, infoMark('Choose a plugin from the list.'));
    host.append(pickRow);
    const chosen = plugins.find((plugin) => String(plugin.plugin_id) === selectedPluginId);
    if (chosen) host.append(cardFor(chosen, ctx, draw));
  };
  draw();
  return { refresh: draw, destroy() {} };
}

function governingGroup(ctx) {
  const governance = ctx.state.governance;
  const group = governance && governance.governing_group;
  return group && typeof group === 'object' ? group : null;
}

function governingRoles(ctx) {
  const group = governingGroup(ctx);
  return group && Array.isArray(group.roles) ? group.roles : [];
}

function policySource(group) {
  const name = String(group.display_name || group.group_key || group.group_id || 'this group');
  const scope = String(group.group_scope || 'local').trim().toLowerCase();
  return scope === 'network' ? `${name} \u00b7 network` : name;
}

function policyMode(ctx, pluginId, roleId) {
  const table = ctx.state.governance && ctx.state.governance.plugin_role_policies;
  const rows = table && Array.isArray(table[pluginId]) ? table[pluginId] : [];
  const row = rows.find((item) => String(item && item.role_id || '') === roleId);
  const mode = row ? String(row.access_mode || '').trim().toLowerCase() : '';
  return mode === 'allow' || mode === 'deny' ? mode : 'inherit';
}

function rolePolicy(card, plugin, ctx, draw) {
  const roles = governingRoles(ctx);
  if (!roles.length) return;
  const note = document.createElement('p');
  note.className = 'member';
  note.textContent = `Role policy from ${policySource(governingGroup(ctx))}`;
  note.append(infoMark("When a governing group is set, each plugin lists that group's roles. Inherit, allow, and deny say who in that role can use it. A role with no row stays inherited."));
  card.append(note);
  const list = document.createElement('div');
  list.className = 'permission-list';
  for (const role of roles) {
    const roleId = String(role.role_id || '').trim();
    if (!roleId) continue;
    const current = policyMode(ctx, plugin.plugin_id, roleId);
    const row = document.createElement('div');
    row.className = 'permission';
    const label = document.createElement('span');
    const title = String(role.title || '').trim();
    const name = String(role.display_name || role.role_key || roleId);
    label.textContent = title ? `${name} \u00b7 ${title} \u00b7 ${current}` : `${name} \u00b7 ${current}`;
    row.append(label);
    for (const [text, mode] of [['Inherit', 'inherit'], ['Allow', 'allow'], ['Deny', 'deny']]) {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'quiet';
      button.textContent = text;
      button.setAttribute('aria-label', `${text} ${name} for ${pluginTitle(plugin)}`);
      button.disabled = Boolean(ctx.state.pluginBusy) || current === mode;
      button.addEventListener('click', () => {
        run(ctx, draw, () => ctx.command('set_node_plugin_role_policy', {
          plugin_id: plugin.plugin_id,
          role_id: roleId,
          access_mode: mode,
        }));
      });
      row.append(button);
    }
    list.append(row);
  }
  if (list.childElementCount) card.append(list);
}

function cardFor(plugin, ctx, draw) {
  const card = document.createElement('section');
  card.className = 'plugin';
  const heading = document.createElement('div');
  heading.className = 'plugin-heading';
  const name = document.createElement('h3');
  name.textContent = pluginTitle(plugin);
  const status = document.createElement('span');
  status.className = `status status-${plugin.status || 'discovered'}`;
  status.textContent = plugin.status || 'discovered';
  heading.append(name, status);
  card.append(heading);

  const about = document.createElement('section');
  about.append(sectionHeading('About'));
  const notes = aboutLines(plugin);
  if (!notes.length) {
    const empty = document.createElement('p');
    empty.className = 'member';
    empty.textContent = 'This plugin has no about text.';
    about.append(empty);
  }
  for (const words of notes) {
    const line = document.createElement('p');
    line.className = words === pluginSummary(plugin) ? 'plugin-summary' : 'member';
    line.textContent = words;
    about.append(line);
  }
  for (const words of definitionLines(plugin, ctx)) {
    const line = document.createElement('p');
    line.className = 'member';
    line.textContent = words;
    about.append(line);
  }
  card.append(about);

  const settings = document.createElement('section');
  settings.append(sectionHeading('Settings'));
  const actions = document.createElement('div');
  actions.className = 'plugin-actions';
  for (const [label, next, blocked] of statusActions(plugin)) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = label === 'Turn on' || label === 'Install' ? 'solid' : 'quiet';
    button.textContent = label;
    button.disabled = Boolean(ctx.state.pluginBusy) || blocked;
    button.addEventListener('click', () => {
      run(ctx, draw, () => ctx.command('set_plugin_status', {
        plugin_id: plugin.plugin_id,
        status: next,
      }));
    });
    actions.append(button);
    if (blocked) {
      const reason = blockReason(plugin);
      if (reason) actions.append(infoMark(reason));
    }
  }
  actions.append(infoMark('Installs a plugin, turns it on or off, and grants or denies a permission. It does not join a room.'));
  settings.append(actions);

  const permissions = Array.isArray(plugin.permissions) ? plugin.permissions : [];
  if (permissions.length) {
    const list = document.createElement('div');
    list.className = 'permission-list';
    list.append(infoMark('It grants or denies a permission.'));
    for (const permission of permissions) {
      const row = document.createElement('div');
      row.className = 'permission';
      const label = document.createElement('span');
      label.textContent = `${permission.label || permission.permission_id} · ${permission.state || 'requested'}`;
      row.append(label);
      if (permission.description) row.append(infoMark(String(permission.description)));
      for (const [text, value] of [['Grant', 'granted'], ['Deny', 'denied'], ['Revoke', 'revoked']]) {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'quiet';
        button.textContent = text;
        button.disabled = Boolean(ctx.state.pluginBusy) || permission.state === value;
        button.addEventListener('click', () => {
          run(ctx, draw, () => ctx.command('set_plugin_permission_state', {
            plugin_id: plugin.plugin_id,
            permission_id: permission.permission_id,
            state: value,
          }));
        });
        row.append(button);
      }
      list.append(row);
    }
    settings.append(list);
  }

  rolePolicy(settings, plugin, ctx, draw);

  if (plugin.status === 'enabled') {
    const declared = plugin.manifest && plugin.manifest.metadata && plugin.manifest.metadata.object_kind;
    const kind = typeof declared === 'string' ? declared.trim() : '';
    if (kind) {
      const place = document.createElement('div');
      place.className = 'plugin-actions';
      const placeButton = document.createElement('button');
      placeButton.type = 'button';
      placeButton.className = 'solid';
      placeButton.textContent = 'Place here';
      placeButton.setAttribute('aria-label', `Place ${pluginTitle(plugin)} in this room`);
      placeButton.disabled = Boolean(ctx.state.pluginBusy);
      placeButton.addEventListener('click', () => {
        if (!String(ctx.state.roomId || '').trim()) {
          ctx.state.pluginError = 'Choose a room.';
          draw();
          return;
        }
        run(ctx, draw, () => placeDeclared(ctx, plugin));
      });
      place.append(placeButton, infoMark('Join a room before placing this.'));
      settings.append(place);
    }
    const process = document.createElement('div');
    process.className = 'plugin-actions';
    const keep = document.createElement('button');
    keep.type = 'button';
    keep.className = 'quiet';
    keep.textContent = 'Keep process';
    keep.disabled = Boolean(ctx.state.pluginBusy);
    keep.addEventListener('click', () => {
      run(ctx, draw, () => ctx.command('start_plugin_resident', {
        plugin_id: plugin.plugin_id,
        lifetime_seconds: 3600,
        signals: ['resident.wake'],
      }));
    });
    const stop = document.createElement('button');
    stop.type = 'button';
    stop.className = 'quiet';
    stop.textContent = 'Stop process';
    stop.disabled = Boolean(ctx.state.pluginBusy);
    stop.addEventListener('click', () => {
      run(ctx, draw, () => ctx.command('stop_plugin_resident', { plugin_id: plugin.plugin_id }));
    });
    const emergency = document.createElement('button');
    emergency.type = 'button';
    emergency.className = 'danger';
    emergency.textContent = 'Stop now';
    emergency.disabled = Boolean(ctx.state.pluginBusy);
    emergency.addEventListener('click', () => {
      const named = pluginTitle(plugin);
      const sure = window.confirm(`Stop ${named} now? Its grants stay off until you grant them again.`);
      if (!sure) return;
      run(ctx, draw, () => ctx.command('emergency_disable_plugin', {
        plugin_id: plugin.plugin_id,
        reason: 'human desk',
      }));
    });
    process.append(keep, infoMark('Keep one sandboxed process for one hour. It wakes on resident.wake.'), stop, emergency, infoMark('Keep or stop the sandboxed process, and stop one now.'));
    settings.append(process);

    const commands = viewCommands(plugin);
    if (commands.length) {
      const row = document.createElement('div');
      row.className = 'plugin-actions';
      for (const item of commands) {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'quiet';
        button.textContent = item.label;
        button.disabled = Boolean(ctx.state.pluginBusy);
        button.addEventListener('click', () => {
          run(ctx, draw, async () => {
            const result = await ctx.command('dispatch_plugin_command', {
              plugin_id: plugin.plugin_id,
              command: item.command,
              params: {},
              activation_scope: {},
            });
            ctx.state.pluginResults[plugin.plugin_id] = result;
          });
        });
        row.append(button);
      }
      settings.append(row);
    }
  }

  const result = ctx.state.pluginResults && ctx.state.pluginResults[plugin.plugin_id];
  if (result) {
    const pre = document.createElement('pre');
    pre.className = 'plugin-result';
    pre.textContent = JSON.stringify(result, null, 2);
    settings.append(pre);
  }
  card.append(settings);
  return card;
}

function run(ctx, draw, work) {
  if (ctx.state.pluginBusy) return;
  ctx.state.pluginBusy = true;
  ctx.state.pluginError = '';
  draw();
  work().then(() => ctx.refreshPlugins()).catch((err) => {
    ctx.state.pluginError = err.message || String(err);
  }).finally(() => {
    ctx.state.pluginBusy = false;
    if (typeof ctx.repaintPlugins === 'function') ctx.repaintPlugins();
    else draw();
  });
}

const FACE_ID = /^iface-[a-z0-9-]{1,48}$/;
const interfaceFaces = new Map();
const faceErrors = new Map();

function faceId(pluginId) {
  const raw = String(pluginId || '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 40);
  if (!raw) return '';
  const id = `iface-${raw}`;
  return FACE_ID.test(id) ? id : '';
}

function viewOptions(plugin) {
  const raw = viewOf(plugin).options;
  if (!Array.isArray(raw)) return [];
  const items = [];
  for (const entry of raw) {
    const command = typeof entry === 'string' ? entry : String(entry && entry.command || '');
    const label = typeof entry === 'string' ? entry : String(entry && (entry.label || entry.command) || '');
    if (!COMMAND_ID.test(command)) continue;
    items.push({ command, label: (label || command).slice(0, 80) });
  }
  return items;
}

function faceExposed(plugin) {
  const view = viewOf(plugin);
  return Boolean(view.interface) || viewCommands(plugin).length > 0 || viewOptions(plugin).length > 0;
}

function dispatchFace(ctx, windowId, pluginId, command) {
  faceErrors.delete(windowId);
  ctx.command('dispatch_plugin_command', {
    plugin_id: pluginId,
    command,
    params: {},
    activation_scope: {},
  }).then((result) => {
    if (!ctx.state.pluginResults) ctx.state.pluginResults = {};
    ctx.state.pluginResults[pluginId] = result;
  }).catch((err) => {
    faceErrors.set(windowId, err.message || String(err));
  }).finally(() => {
    layout.refresh(windowId);
  });
}

function commandRow(host, ctx, windowId, pluginId, items) {
  if (!items.length) return;
  const row = document.createElement('div');
  row.className = 'plugin-actions';
  for (const item of items) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'quiet';
    button.textContent = item.label;
    button.addEventListener('click', () => dispatchFace(ctx, windowId, pluginId, item.command));
    row.append(button);
  }
  row.append(infoMark('manifest.human_view.commands adds buttons that call dispatch_plugin_command.'));
  host.append(row);
}

function mountInterface(id, host, ctx) {
  const draw = () => {
    host.replaceChildren();
    const face = interfaceFaces.get(id);
    if (!face) {
      const gone = document.createElement('p');
      gone.className = 'empty';
      gone.textContent = 'This plugin interface is gone.';
      host.append(gone);
      return;
    }
    const problem = faceErrors.get(id);
    if (problem) {
      const error = document.createElement('p');
      error.className = 'panel-error';
      error.textContent = problem;
      host.append(error);
    }
    commandRow(host, ctx, id, face.pluginId, face.commands);
    const options = document.createElement('button');
    options.type = 'button';
    options.className = 'quiet';
    options.textContent = 'Options';
    options.addEventListener('click', () => {
      if (typeof ctx.openPanel === 'function') ctx.openPanel(`${id}-options`);
    });
    host.append(options, infoMark('Options opens a window inside that face and stays off the list. An enabled plugin with human_view.commands, human_view.options, or human_view.interface also gets a button on the bottom window list. A plugin does not load its own script into this page. manifest.human_view.panel names a module in web/panels/<id>.js with the same id. That file is part of this desk, not part of the plugin package.'));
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

function mountOptions(id, host, ctx) {
  const windowId = `${id}-options`;
  const draw = () => {
    host.replaceChildren();
    const face = interfaceFaces.get(id);
    const items = face ? face.options : [];
    const problem = faceErrors.get(windowId);
    if (problem) {
      const error = document.createElement('p');
      error.className = 'panel-error';
      error.textContent = problem;
      host.append(error);
    }
    if (!items.length) {
      const empty = document.createElement('p');
      empty.className = 'empty';
      empty.textContent = 'This plugin has no options.';
      host.append(empty);
      return;
    }
    commandRow(host, ctx, windowId, face.pluginId, items);
  };
  draw();
  return { refresh: draw, destroy() {} };
}

export function syncPluginFaces(ctx) {
  const plugins = Array.isArray(ctx.state.plugins) ? ctx.state.plugins : [];
  const keep = new Set();
  for (const plugin of plugins) {
    if (plugin.status !== 'enabled' || !faceExposed(plugin)) continue;
    const id = faceId(plugin.plugin_id);
    if (!id) continue;
    keep.add(id);
    const title = pluginTitle(plugin);
    interfaceFaces.set(id, {
      pluginId: plugin.plugin_id,
      title,
      commands: viewCommands(plugin),
      options: viewOptions(plugin),
    });
    if (!layout.has(id)) {
      layout.register({
        id,
        title,
        dock: true,
        mount: (host, deskCtx) => mountInterface(id, host, deskCtx),
      });
      layout.register({
        id: `${id}-options`,
        title: `${title} options`,
        dock: false,
        mount: (host, deskCtx) => mountOptions(id, host, deskCtx),
      });
    } else {
      layout.setTitle(id, title);
      layout.setTitle(`${id}-options`, `${title} options`);
      layout.refresh(id);
      layout.refresh(`${id}-options`);
    }
  }
  for (const id of [...interfaceFaces.keys()]) {
    if (keep.has(id)) continue;
    interfaceFaces.delete(id);
    faceErrors.delete(id);
    faceErrors.delete(`${id}-options`);
    layout.drop(`${id}-options`);
    layout.drop(id);
  }
  layout.noteDock();
}
