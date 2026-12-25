// One queue per room and signed-in viewer. Only the node decides access.
export function joinRequests({ load, decide, canDeny, showProfile, changed }) {
  const section = document.createElement('section');
  section.className = 'group';
  const title = document.createElement('h3');
  title.textContent = 'Pending join requests';
  const status = document.createElement('p');
  status.setAttribute('role', 'status');
  const list = document.createElement('div');
  const refresh = button('Refresh requests', () => update());
  section.append(title, refresh, status, list);
  let busy = false;
  let active = true;

  function button(label, click) {
    const control = document.createElement('button');
    control.type = 'button';
    control.className = 'btn secondary small';
    control.textContent = label;
    control.onclick = click;
    return control;
  }

  async function update(request, action) {
    if (!active || busy) return;
    busy = refresh.disabled = true;
    list.replaceChildren();
    status.textContent = request ? 'Saving decision…' : 'Checking requests…';
    let notice = '';
    try {
      if (request) {
        try {
          await decide(request.join_request_id, action);
          notice = action === 'allow' ? 'Approved. ' : 'Denied. ';
          if (active) changed?.();
        } catch (err) {
          notice = 'Could not confirm decision. ' + err.message + ' ';
        }
        if (!active) return;
      }
      const items = await load();
      if (!active) return;
      const pending = items.filter(item => item.request_state === 'pending' && item.join_request_id && item.identity_id);
      status.textContent = notice + (pending.length ? '' : 'No pending requests.');
      for (const item of pending) {
        const row = document.createElement('div');
        row.className = 'ask';
        const id = String(item.identity_id);
        const label = showProfile ? button(id, () => showProfile(id, id)) : document.createElement('span');
        label.textContent = showProfile ? 'View profile · ' + id : id;
        label.style.overflowWrap = 'anywhere';
        row.append(label);
        if (item.created_at) {
          const time = document.createElement('small');
          time.textContent = item.created_at;
          row.append(time);
        }
        row.append(button('Approve', () => update(item, 'allow')));
        if (canDeny()) row.append(button('Deny', () => update(item, 'deny')));
        list.append(row);
      }
    } catch (err) {
      status.textContent = notice + 'Cannot load join requests. ' +
        (/group_permission_required|node_action_not_supported|local_capability_denied/.test(err.message)
          ? 'Check your role and node support.' : err.message);
    } finally {
      busy = refresh.disabled = false;
    }
  }

  update();
  return { section, destroy() { active = false; } };
}
