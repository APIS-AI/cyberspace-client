import { infoMark } from '/desk/modules/info.js';

export const id = 'inventory';
export const title = 'Inventory';

let folders = null;
let folderItems = null;
let openPath = 'object';
let folderDraft = '';
let draggingId = '';
let draggingCopyable = false;
let epoch = 0;
let ticket = 0;
let actionError = false;
const drafts = new Map();
const texts = new Map();

export function reset() {
  epoch += 1;
  ticket += 1;
  folders = null;
  folderItems = null;
  openPath = 'object';
  folderDraft = '';
  draggingId = '';
  draggingCopyable = false;
  actionError = false;
  drafts.clear();
  texts.clear();
}

function text(value) {
  return String(value == null ? '' : value).trim();
}


function parcelOf(ctx) {
  const parcel = ctx.state.chatPolicy && ctx.state.chatPolicy.parcel;
  return text(parcel && parcel.parcel_id);
}


function heldName(item) {
  return text(item && item.display_name) || text(item && item.object_kind) || 'Something held';
}

function declaredEditor(raw, template) {
  if (raw.editor == null) return [];
  const declared = raw.editor;
  if (!declared || typeof declared !== 'object' || Array.isArray(declared)) return null;
  const fields = declared.fields;
  if (!Array.isArray(fields) || !fields.length) return null;
  const parsed = [];
  const seen = new Set();
  for (const field of fields) {
    if (!field || typeof field !== 'object' || Array.isArray(field)) return null;
    const key = text(field.key);
    if (!key || key.includes('/') || text(field.kind) !== 'text' || seen.has(key)) return null;
    seen.add(key);
    parsed.push({ key, kind: 'text' });
  }
  const templateKeys = Object.keys(template);
  if (templateKeys.length !== seen.size || templateKeys.some((key) => !seen.has(key))) return null;
  for (const key of seen) {
    if (typeof template[key] !== 'string') return null;
  }
  return parsed;
}

function declaredType(plugin) {
  if (!plugin || plugin.status !== 'enabled') return null;
  const pluginId = text(plugin.plugin_id);
  if (!pluginId || pluginId.includes('/')) return null;
  const manifest = plugin.manifest;
  const metadata = manifest && typeof manifest === 'object' ? manifest.metadata : null;
  const raw = metadata && typeof metadata === 'object' && !Array.isArray(metadata) ? metadata.inventory_type : null;
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return null;
  const definitionId = text(raw.definition_id);
  const name = text(raw.name);
  const definitionType = text(raw.definition_type);
  const template = raw.template;
  if (!definitionId || !name || !definitionType || definitionId.includes('/') || definitionType.includes('/')) return null;
  if (!template || typeof template !== 'object' || Array.isArray(template)) return null;
  const editor = declaredEditor(raw, template);
  if (editor === null) return null;
  return {
    plugin_id: pluginId,
    definition_id: definitionId,
    name,
    definition_type: definitionType,
    editor,
  };
}

function inventoryTypes(ctx) {
  const plugins = Array.isArray(ctx.state.plugins) ? ctx.state.plugins : [];
  const types = [];
  const seen = new Set();
  for (const plugin of plugins) {
    const declared = declaredType(plugin);
    if (!declared || seen.has(declared.plugin_id)) continue;
    seen.add(declared.plugin_id);
    types.push({ plugin_id: declared.plugin_id, name: declared.name });
  }
  return types;
}

function editorFields(ctx, pluginId) {
  const id = text(pluginId);
  if (!id) return [];
  const plugins = Array.isArray(ctx.state.plugins) ? ctx.state.plugins : [];
  for (const plugin of plugins) {
    if (!plugin || text(plugin.plugin_id) !== id) continue;
    const declared = declaredType(plugin);
    return declared ? declared.editor : [];
  }
  return [];
}

function stringFields(body) {
  const fields = {};
  if (!body || typeof body !== 'object' || Array.isArray(body)) return fields;
  for (const key of Object.keys(body)) {
    if (typeof body[key] === 'string') fields[key] = body[key];
  }
  return fields;
}

function documentControl(line, host, ctx, item) {
  const objectId = text(item && item.object_id);
  const pluginId = text(item && item.plugin_id);
  if (!objectId || !pluginId) return;
  const name = heldName(item);
  const busy = Boolean(ctx.state.inventoryBusy);
  line.append(button('Read', `Read the ${name}`, busy, () => {
    run(ctx, () => ctx.command('inventory_read', { object_id: objectId }).then((result) => {
      texts.set(objectId, stringFields(result && result.body));
      return result;
    }));
  }), infoMark('Read shows that text. The Document package is plugins/packages/document. Its empty template is blank text. Save writes it only while the plugin is on.'));
  if (!texts.has(objectId)) return;
  const stored = texts.get(objectId) || {};
  const fields = editorFields(ctx, pluginId);
  if (!fields.length) {
    const values = Object.keys(stored).map((key) => stored[key]);
    if (!values.length) values.push('');
    for (const value of values) {
      const shown = document.createElement('p');
      shown.className = 'card-note';
      shown.textContent = value;
      host.append(shown);
    }
    return;
  }
  for (const field of fields) {
    const area = document.createElement('textarea');
    area.value = typeof stored[field.key] === 'string' ? stored[field.key] : '';
    area.setAttribute('aria-label', field.key === 'text' ? `Text of the ${name}` : `${field.key} of the ${name}`);
    area.disabled = busy;
    area.addEventListener('input', () => {
      const current = { ...(texts.get(objectId) || {}) };
      current[field.key] = area.value;
      texts.set(objectId, current);
    });
    host.append(area);
  }
  host.append(button('Save', `Save the ${name}`, busy, () => {
    const current = texts.get(objectId) || {};
    const body = {};
    for (const field of fields) {
      body[field.key] = typeof current[field.key] === 'string' ? current[field.key] : '';
    }
    run(ctx, () => ctx.command('inventory_edit', { object_id: objectId, body }));
  }));
}

function openTypeMenu(ctx, host, folderPath) {
  const folder = text(folderPath) || openPath || 'object';
  const previous = host.querySelector('.type-menu');
  if (previous) previous.remove();
  const menu = document.createElement('div');
  menu.className = 'type-menu';
  menu.setAttribute('role', 'menu');
  menu.setAttribute('aria-label', 'Create');
  const newer = document.createElement('p');
  newer.className = 'card-note';
  newer.textContent = 'New';
  newer.append(infoMark('Right-click a folder and choose Create, then New, then a type that is on. A broken editor hides the type. No editor still leaves create.'));
  menu.append(newer);
  const types = inventoryTypes(ctx);
  if (!types.length) {
    const none = document.createElement('p');
    none.className = 'empty';
    none.textContent = 'No inventory type is on.';
    menu.append(none);
  }
  for (const type of types) {
    const choice = document.createElement('button');
    choice.type = 'button';
    choice.textContent = type.name;
    choice.setAttribute('aria-label', `New ${type.name}`);
    choice.disabled = Boolean(ctx.state.inventoryBusy);
    choice.addEventListener('click', () => {
      menu.remove();
      openPath = folder;
      folderItems = null;
      run(ctx, () => ctx.command('inventory_create', {
        plugin_id: type.plugin_id,
        folder_path: folder,
      }));
    });
    menu.append(choice);
  }
  host.append(menu);
  const first = menu.querySelector('button');
  if (first) first.focus();
}

function feet(ctx) {
  const selfId = text(ctx.state.session && ctx.state.session.participant_id);
  const people = ctx.state.floor && Array.isArray(ctx.state.floor.participants)
    ? ctx.state.floor.participants
    : [];
  const self = people.find((person) => text(person && person.participant_id) === selfId);
  const position = self && self.position;
  if (!position) return null;
  const x = Number(position.x);
  const y = Number(position.y);
  const z = Number(position.z);
  if (![x, y, z].every((value) => Number.isFinite(value))) return null;
  return { x, y, z };
}

function draftOf(objectId) {
  return drafts.get(objectId) || { x: '', y: '', z: '' };
}

function pointFrom(draft) {
  if (!draft || draft.x === '' || draft.y === '' || draft.z === '') return null;
  const x = Number(draft.x);
  const y = Number(draft.y);
  const z = Number(draft.z);
  if (![x, y, z].every((value) => Number.isFinite(value))) return null;
  return { x, y, z };
}


function showError(ctx, message) {
  ctx.state.inventoryError = message;
  actionError = true;
  paint(ctx);
}


function paint(ctx) {
  if (typeof ctx.repaintInventory === 'function') ctx.repaintInventory();
}

function run(ctx, work) {
  if (ctx.state.inventoryBusy) return Promise.resolve();
  ctx.state.inventoryBusy = true;
  ctx.state.inventoryError = '';
  actionError = false;
  paint(ctx);
  return Promise.resolve()
    .then(work)
    .catch((err) => {
      ctx.state.inventoryError = err && err.message ? err.message : String(err);
      actionError = true;
    })
    .finally(() => {
      ctx.state.inventoryBusy = false;
      load(ctx, { keepError: Boolean(ctx.state.inventoryError) });
      if (typeof ctx.reloadArtifacts === 'function') ctx.reloadArtifacts();
    });
}

export async function load(ctx, options = {}) {
  if (!ctx) return;
  const mine = ++ticket;
  const generation = epoch;
  let failed = '';
  let nextFolders = null;
  let nextItems = null;
  try {
    const skeleton = await ctx.command('inventory_skeleton', {});
    if (mine !== ticket || generation !== epoch) return;
    nextFolders = Array.isArray(skeleton && skeleton.folders) ? skeleton.folders : [];
    const known = nextFolders.some((folder) => text(folder && folder.path) === openPath);
    if (!known) openPath = 'object';
    const opened = await ctx.command('inventory_folder', { path: openPath });
    if (mine !== ticket || generation !== epoch) return;
    nextItems = Array.isArray(opened && opened.items) ? opened.items : [];
  } catch (err) {
    failed = err && err.message ? err.message : String(err);
  }
  if (mine !== ticket || generation !== epoch) return;
  if (nextFolders) folders = nextFolders;
  if (nextItems) folderItems = nextItems;
  if (nextItems && text(ctx.state.landPlace)) {
    const live = nextItems.some((item) => text(item && item.object_id) === text(ctx.state.landPlace));
    if (!live) {
      ctx.state.landPlace = '';
      if (ctx.place && typeof ctx.place.refresh === 'function') ctx.place.refresh();
    }
  }
  if (failed) {
    if (!ctx.state.inventoryError) ctx.state.inventoryError = failed;
  } else if (!options.keepError && !actionError) {
    ctx.state.inventoryError = '';
  }
  paint(ctx);
}

function row(name) {
  const line = document.createElement('div');
  line.className = 'room-row';
  const who = document.createElement('span');
  who.textContent = name;
  line.append(who);
  return line;
}


function button(label, aria, busy, onClick) {
  const control = document.createElement('button');
  control.type = 'button';
  control.className = 'quiet';
  control.textContent = label;
  control.setAttribute('aria-label', aria);
  control.disabled = busy;
  control.addEventListener('click', onClick);
  return control;
}


function placeControl(line, host, ctx, item) {
  const objectId = text(item && item.object_id);
  const name = heldName(item);
  const parcelKey = parcelOf(ctx);
  if (!objectId) return;
  if (!parcelKey) {
    line.append(infoMark('Stand on a parcel to place this.'));
    return;
  }
  const standing = feet(ctx);
  if (standing) {
    line.append(button('Place', `Place ${name}`, Boolean(ctx.state.inventoryBusy), () => {
      const point = feet(ctx);
      if (!point) return;
      if (ctx.state.landPlace === objectId) {
        ctx.state.landPlace = '';
        if (ctx.place && typeof ctx.place.refresh === 'function') ctx.place.refresh();
      }
      run(ctx, () => ctx.command('place', {
        parcel_id: parcelOf(ctx),
        object_id: objectId,
        x: point.x,
        y: point.y,
        z: point.z,
      }));
    }), infoMark('Place puts one from your hands at your feet. It shows as a room artifact.'));
    const armed = text(ctx.state.landPlace) === objectId;
    line.append(button(
      armed ? 'Cancel' : 'On the land',
      armed ? `Cancel placing ${name}` : `Place ${name} on the land`,
      Boolean(ctx.state.inventoryBusy),
      () => {
        ctx.state.landPlace = armed ? '' : objectId;
        ctx.state.placeError = '';
        paint(ctx);
        if (ctx.place && typeof ctx.place.refresh === 'function') ctx.place.refresh();
      },
    ), infoMark('On the land waits for a click. That click places this there and keeps your height. It does not walk. It does not join a room.'));
    return;
  }
  const form = document.createElement('form');
  form.className = 'ask';
  const draft = draftOf(objectId);
  const fields = [
    ['x', 'x in meters'],
    ['y', 'y in meters'],
    ['z', 'z in meters'],
  ].map(([key, label]) => {
    const input = document.createElement('input');
    input.type = 'number';
    input.step = 'any';
    input.placeholder = label;
    input.dataset.axis = key;
    input.setAttribute('aria-label', `${label} for ${name}`);
    input.value = draft[key];
    input.disabled = Boolean(ctx.state.inventoryBusy);
    input.addEventListener('input', () => {
      const next = draftOf(objectId);
      next[key] = input.value;
      drafts.set(objectId, next);
    });
    return input;
  });
  const place = document.createElement('button');
  place.type = 'submit';
  place.className = 'quiet';
  place.textContent = 'Place';
  place.setAttribute('aria-label', `Place ${name}`);
  place.disabled = Boolean(ctx.state.inventoryBusy);
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const typed = { x: '', y: '', z: '' };
    for (const input of fields) typed[input.dataset.axis] = input.value;
    const point = pointFrom(typed);
    if (!point) {
      ctx.state.inventoryError = 'Name x, y, and z.';
      paint(ctx);
      return;
    }
    run(ctx, () => ctx.command('place', {
      parcel_id: parcelOf(ctx),
      object_id: objectId,
      x: point.x,
      y: point.y,
      z: point.z,
    }));
  });
  form.append(...fields, place, infoMark('Place puts one from your hands at a point you name. Name x, y, and z in meters. It shows as a room artifact.'));
  host.append(form);
}

export function placeOnLand(ctx, point) {
  const objectId = text(ctx.state.landPlace);
  const x = Number(point && point.x);
  const y = Number(point && point.y);
  const parcelId = parcelOf(ctx);
  const standing = feet(ctx);
  if (!objectId || !parcelId || !standing || !Number.isFinite(x) || !Number.isFinite(y)) {
    ctx.state.inventoryError = 'Stand on a parcel to place this.';
    paint(ctx);
    return Promise.resolve();
  }
  return run(ctx, () => ctx.command('place', {
    parcel_id: parcelId,
    object_id: objectId,
    x: Number(x.toFixed(2)),
    y: Number(y.toFixed(2)),
    z: standing.z,
  }).then((result) => {
    ctx.state.landPlace = '';
    ctx.state.placeError = '';
    if (ctx.place && typeof ctx.place.refresh === 'function') ctx.place.refresh();
    return result;
  })).then(() => {
    if (ctx.state.landPlace && ctx.state.inventoryError) {
      ctx.state.placeError = ctx.state.inventoryError;
      if (ctx.place && typeof ctx.place.refresh === 'function') ctx.place.refresh();
    }
  });
}

export function mount(host, ctx) {
  const draw = () => {
    host.replaceChildren();
    const error = document.createElement('p');
    error.className = 'panel-error';
    error.textContent = ctx.state.inventoryError || '';
    error.hidden = !ctx.state.inventoryError;
    host.append(error);

    const about = document.createElement('p');
    about.className = 'card-note';
    about.textContent = 'In your hands';
    about.append(infoMark('What you carry stays here. Placing one shows it as a room artifact.'));
    host.append(about);

    const carried = document.createElement('p');
    carried.className = 'card-note';
    carried.textContent = 'Folders';
    carried.append(infoMark('object is the folder everyone starts with, and the skeleton has no items. Opening a folder asks for that folder. Drag moves an item. Ctrl-drag copies it into that folder, and only when it can be copied. It does not join a room.'));
    host.append(carried);
    const tree = document.createElement('div');
    tree.className = 'folder-tree';
    tree.setAttribute('role', 'list');
    const listed = Array.isArray(folders) && folders.length
      ? folders
      : [{ path: 'object', name: 'object' }];
    for (const folder of listed) {
      const path = text(folder && folder.path);
      if (!path) continue;
      const opener = document.createElement('button');
      opener.type = 'button';
      opener.textContent = text(folder.name) || path;
      opener.setAttribute('aria-label', `Open ${path}`);
      opener.setAttribute('data-folder', path);
      opener.setAttribute('aria-current', path === openPath ? 'true' : 'false');
      opener.disabled = Boolean(ctx.state.inventoryBusy);
      opener.addEventListener('dragover', (event) => {
        event.preventDefault();
      });
      opener.addEventListener('drop', (event) => {
        event.preventDefault();
        const objectId = text(event.dataTransfer && event.dataTransfer.getData('text/plain')) || draggingId;
        const copy = Boolean(event.ctrlKey || event.metaKey);
        const canCopy = draggingCopyable;
        draggingId = '';
        draggingCopyable = false;
        if (!objectId) return;
        if (copy && !canCopy) {
          ctx.state.inventoryError = 'That cannot be copied.';
          paint(ctx);
          return;
        }
        const command = copy ? 'inventory_copy_into' : 'inventory_move';
        run(ctx, () => ctx.command(command, { object_id: objectId, folder_path: path }));
      });
      opener.addEventListener('click', () => {
        if (path === openPath || ctx.state.inventoryBusy) return;
        openPath = path;
        folderItems = null;
        load(ctx);
      });
      tree.append(opener);
    }
    host.append(tree);
    const form = document.createElement('form');
    form.className = 'ask';
    const nameInput = document.createElement('input');
    nameInput.type = 'text';
    nameInput.placeholder = 'Folder name';
    nameInput.setAttribute('aria-label', 'Folder name');
    nameInput.value = folderDraft;
    nameInput.disabled = Boolean(ctx.state.inventoryBusy);
    nameInput.addEventListener('input', () => {
      folderDraft = nameInput.value;
    });
    const create = document.createElement('button');
    create.type = 'submit';
    create.className = 'solid';
    create.textContent = 'Create folder';
    create.disabled = Boolean(ctx.state.inventoryBusy);
    form.addEventListener('submit', (event) => {
      event.preventDefault();
      const name = text(folderDraft);
      if (!name) {
        ctx.state.inventoryError = 'Name the folder.';
        paint(ctx);
        return;
      }
      run(ctx, () => ctx.command('inventory_folder_create', {
        parent_path: openPath || 'object',
        name,
      }).then((result) => {
        folderDraft = '';
        const created = result && result.folder && text(result.folder.path);
        if (created) openPath = created;
        return result;
      }));
    });
    form.append(nameInput, create, infoMark('A new folder needs a name.'));
    host.append(form);
    const types = inventoryTypes(ctx);
    if (types.length) {
      const createItem = document.createElement('form');
      createItem.className = 'ask';
      const menu = document.createElement('select');
      menu.setAttribute('aria-label', 'New item');
      for (const type of types) {
        const option = document.createElement('option');
        option.value = type.plugin_id;
        option.textContent = `New ${type.name}`;
        menu.append(option);
      }
      const make = document.createElement('button');
      make.type = 'submit';
      make.className = 'solid';
      make.textContent = 'Create';
      make.setAttribute('aria-label', 'Create a new item');
      make.disabled = Boolean(ctx.state.inventoryBusy);
      menu.disabled = Boolean(ctx.state.inventoryBusy);
      createItem.addEventListener('submit', (event) => {
        event.preventDefault();
        const pluginId = text(menu.value);
        if (!pluginId) return;
        run(ctx, () => ctx.command('inventory_create', {
          plugin_id: pluginId,
          folder_path: openPath || 'object',
        }));
      });
      createItem.append(menu, make, infoMark('Create stamps an empty item from an inventory plugin that is on. The template stays in that plugin. A broken editor hides the type. No editor still leaves create.'));
      host.append(createItem);
    }
    tree.addEventListener('contextmenu', (event) => {
      event.preventDefault();
      const hit = event.target && event.target.closest && event.target.closest('button');
      const folder = text(hit && hit.getAttribute('data-folder')) || openPath || 'object';
      openTypeMenu(ctx, host, folder);
    });
    const heldHeading = document.createElement('p');
    heldHeading.className = 'card-note';
    heldHeading.textContent = openPath || 'object';
    host.append(heldHeading);
    if (!folderItems || !folderItems.length) {
      const empty = document.createElement('p');
      empty.className = 'empty';
      empty.textContent = folderItems === null ? 'Still reading.' : 'Nothing is in this folder.';
      host.append(empty);
    } else {
      for (const item of folderItems) {
        const name = heldName(item);
        const objectId = text(item && item.object_id);
        const line = row(name);
        if (objectId) {
          line.draggable = true;
          line.addEventListener('dragstart', (event) => {
            draggingId = objectId;
            draggingCopyable = Boolean(item && item.copyable === true);
            if (event.dataTransfer) {
              event.dataTransfer.setData('text/plain', objectId);
              event.dataTransfer.effectAllowed = draggingCopyable ? 'copyMove' : 'move';
            }
          });
          if (item && item.copyable === true) {
            line.append(button('Copy', `Copy the ${name} into this folder`, Boolean(ctx.state.inventoryBusy), () => {
              run(ctx, () => ctx.command('inventory_copy_into', {
                object_id: objectId,
                folder_path: openPath || 'object',
              }));
            }));
          }
        }
        host.append(line);
        placeControl(line, host, ctx, item);
        documentControl(line, host, ctx, item);
      }
    }

  };
  draw();
  load(ctx);
  return { refresh: draw, destroy() {} };
}
