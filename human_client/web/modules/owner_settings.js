function ownerPanel(kind, title) {
  let epochCounter = 0;
  const selector = `[data-owner-settings="${kind}"]`;
  function clear() {
    epochCounter++;
    document.querySelectorAll(`#desk ${selector}`).forEach(el => el.remove());
  }

  async function refresh(action) {
    const epoch = ++epochCounter;
    const bar = document.querySelector('#desk:not([data-hosted]):not(.hidden) :is(.topbar-right, .top-actions)');
    if (!bar) return;
    const previous = bar.querySelector(selector);
    if (!action) bar.querySelectorAll(selector).forEach(el => el.remove());
    try {
      const response = await fetch(`/${kind}/owner/settings`, {
        cache: 'no-store', redirect: 'error',
        ...(action ? {method: 'POST', headers: {'Content-Type': 'application/json'},
                      body: JSON.stringify({action})} : {}),
      });
      if (!response.ok) throw Error();
      const policy = await response.json();
      if (epoch !== epochCounter) return;
      if (typeof policy.pending !== 'boolean' || !['manual', 'automatic'].includes(policy.mode)) throw Error();
      previous?.remove();
      const button = document.createElement('button');
      button.dataset.ownerSettings = kind;
      button.className = bar.matches('.top-actions') ? 'quiet' : 'btn secondary small';
      button.textContent = `${title} owner settings`;
      button.onclick = () => {
        const dialog = document.createElement('dialog');
        dialog.dataset.ownerSettings = kind;
        dialog.setAttribute('aria-label', `${title} updates`);
        dialog.innerHTML = `<h2>${title} updates</h2>
          <p>${kind === 'client' ? 'Updates both agent and human clients in this installation. ' : ''}Applies to host-approved releases during scheduled maintenance.</p>
          <label>Update mode <select><option value="manual">Manual</option>
          <option value="automatic">Automatic</option></select></label>
          <button type="button">Update</button> <button type="button">Close</button>
          <p role="status"></p>`;
        const mode = dialog.querySelector('select');
        const [update, close] = dialog.querySelectorAll('button');
        mode.value = policy.mode;
        update.disabled = policy.mode !== 'manual' || policy.pending;
        dialog.querySelector('p[role]').textContent = policy.pending ? 'Update queued for maintenance.' :
          policy.mode === 'manual' ? 'Press Update to queue one release.' : 'Approved updates run automatically.';
        close.onclick = () => dialog.close();
        dialog.onclose = () => dialog.remove();
        const save = value => {
          dialog.remove();
          button.disabled = true;
          refresh(value);
        };
        mode.onchange = () => save(mode.value);
        update.onclick = () => save('update');
        bar.append(dialog);
        dialog.showModal();
      };
      bar.prepend(button);
      if (action) button.click();
    } catch {
      if (epoch !== epochCounter) return;
      previous?.remove();
      if (action) window.alert('Update preference unverified. Reconnect to check the current setting.');
    }
  }
  return { clear, refresh };
}

const node = ownerPanel('node', 'Node');
const client = ownerPanel('client', 'Client');

export function clearOwnerSettings() {
  node.clear();
  client.clear();
}

export function refreshOwnerSettings() {
  return Promise.all([node.refresh(), client.refresh()]);
}
