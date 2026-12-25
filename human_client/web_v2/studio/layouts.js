import { snapshot, restore, reset } from '../wm.js';

export function layoutMenu(anchor, key) {
  const button = document.createElement('button');
  button.id = 'studio-layouts';
  button.className = 'btn secondary small';
  button.textContent = 'Layouts';
  anchor.before(button);
  const dialog = document.createElement('dialog');
  dialog.innerHTML = `
    <header><h2>Workspace layouts</h2><button aria-label="Close layouts">×</button></header>
    <p class="muted">Window sizes, positions and open apps are saved in this browser.</p>
    <form><input required maxlength="48" placeholder="Layout name" aria-label="Layout name">
      <button class="btn primary">Save</button></form>
    <div class="presets"></div><p role="alert"></p>
    <button class="btn secondary">Restore default layout</button>`;
  document.body.append(dialog);
  const input = dialog.querySelector('input');
  const list = dialog.querySelector('.presets');
  const error = dialog.querySelector('[role=alert]');
  dialog.querySelector('header button').onclick = () => dialog.close();
  dialog.lastElementChild.onclick = () => {
    reset();
    dialog.close();
  };
  function update(change) {
    error.textContent = '';
    try {
      const layouts = new Map(JSON.parse(localStorage.getItem(key) || '[]'));
      if (change) {
        change(layouts);
        localStorage.setItem(key, JSON.stringify([...layouts]));
      }
      list.replaceChildren();
      for (const [name, layout] of layouts) {
        const row = document.createElement('div');
        const load = document.createElement('button');
        load.textContent = name;
        load.title = 'Load ' + name;
        load.onclick = () => {
          restore(layout);
          dialog.close();
        };
        const remove = document.createElement('button');
        remove.textContent = 'Delete';
        remove.className = 'danger';
        remove.onclick = () => {
          if (confirm('Delete layout “' + name + '”?')) update((items) => items.delete(name));
        };
        row.append(load, remove);
        list.append(row);
      }
    } catch {
      error.textContent = 'Could not access layouts. Check browser storage.';
    }
  }
  dialog.querySelector('form').onsubmit = (event) => {
    event.preventDefault();
    const name = input.value.trim();
    if (!name) return;
    update((items) => {
      if (!items.has(name) || confirm('Replace “' + name + '”?')) {
        items.set(name, snapshot());
        input.value = '';
      }
    });
  };
  button.onclick = () => {
    update();
    dialog.showModal();
  };
}
