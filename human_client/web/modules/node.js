export const id = 'node';
export const title = 'Node';

let target = null;
let view = null;
let error = '';
let busy = false;
let ticket = 0;

export function reset() {
  ticket += 1;
  target = null;
  view = null;
  error = '';
  busy = false;
}

function text(value) {
  return String(value || '').trim();
}

function aboutOf(node) {
  return node && node.about && typeof node.about === 'object' ? node.about : null;
}

export function codebaseOf(node) {
  const about = aboutOf(node);
  const software = about && about.implementation && typeof about.implementation === 'object'
    ? about.implementation
    : null;
  if (!software) return null;
  const name = text(software.name);
  const version = text(software.version);
  if (!name && !version) return null;
  return { name, version, kind: text(software.kind) };
}

function nodeName(node) {
  const about = aboutOf(node);
  return text(node && (node.display_name || (about && about.display_name) || node.node_id)) || 'This node';
}

function paint(ctx) {
  if (typeof ctx.repaintNode === 'function') ctx.repaintNode();
}

export function show(ctx, node) {
  const next = node && typeof node === 'object' ? node : null;
  const nodeId = text(next && next.node_id);
  if (!nodeId || !ctx) return;
  target = next;
  error = '';
  if (codebaseOf(next) || text(next.display_name)) view = next;
  if (typeof ctx.openPanel === 'function') ctx.openPanel(id);
  load(ctx);
}

async function lookup(ctx, nodeId) {
  let searchError = null;
  try {
    const found = await ctx.command('search_registry_directory', {
      query: nodeId,
      limit: 5,
      offset: 0,
    });
    const nodes = Array.isArray(found && found.nodes) ? found.nodes : [];
    const match = nodes.find((item) => text(item && item.node_id) === nodeId);
    if (match) return match;
  } catch (err) {
    searchError = err;
  }
  try {
    const overview = await ctx.command('plugins_overview');
    const record = overview && overview.node_registry_record;
    if (record && text(record.node_id) === nodeId) return record;
  } catch (err) {
    if (searchError) throw searchError;
    throw err;
  }
  if (searchError) throw searchError;
  return null;
}

function load(ctx) {
  const mine = ++ticket;
  const asked = text(target && target.node_id);
  const seeded = target;
  if (!asked) return;
  busy = true;
  error = '';
  paint(ctx);
  lookup(ctx, asked).then((node) => {
    if (mine !== ticket || asked !== text(target && target.node_id)) return;
    const next = node || (seeded && (codebaseOf(seeded) || text(seeded.display_name)) ? seeded : null);
    if (!next) throw new Error('That node could not be loaded.');
    view = next;
    const seen = text(ctx.state && ctx.state.session && ctx.state.session.seen_node_id);
    if (seen && text(next.node_id) === seen) {
      ctx.state.nodeRecord = next;
      if (typeof ctx.repaintParcel === 'function') ctx.repaintParcel();
    }
    error = '';
  }).catch((err) => {
    if (mine !== ticket || asked !== text(target && target.node_id)) return;
    if (view && text(view.node_id) === asked) return;
    view = null;
    error = err && err.message ? err.message : 'That node could not be loaded.';
  }).finally(() => {
    if (mine !== ticket) return;
    busy = false;
    paint(ctx);
  });
}

function line(textValue) {
  const row = document.createElement('p');
  row.className = 'member';
  row.textContent = textValue;
  return row;
}

export function mount(host, ctx) {
  const draw = () => {
    host.replaceChildren();
    const nodeId = text(target && target.node_id);
    if (!nodeId) {
      const empty = document.createElement('p');
      empty.className = 'empty';
      empty.textContent = 'Open a node to see its profile.';
      host.append(empty);
      return;
    }
    if (error) {
      const problem = document.createElement('p');
      problem.className = 'panel-error';
      problem.textContent = error;
      host.append(problem);
    }
    if (!view) {
      const waiting = document.createElement('p');
      waiting.className = 'empty';
      waiting.textContent = busy ? 'Opening the node.' : 'That node could not be loaded.';
      host.append(waiting);
      return;
    }
    const name = nodeName(view);
    const heading = document.createElement('p');
    heading.className = 'card-note';
    heading.textContent = name;
    host.append(heading);
    const software = codebaseOf(view);
    if (software && software.name) host.append(line(`Codebase \u00b7 ${software.name}`));
    if (software && software.version) host.append(line(`Version \u00b7 ${software.version}`));
    if (!software) host.append(line('This node has not reported a codebase.'));
    const description = text(aboutOf(view) && aboutOf(view).description);
    if (description) host.append(line(description));
  };
  draw();
  return { refresh: draw, destroy() {} };
}
