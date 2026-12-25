function extractMessage(detail, fallback) {
  if (detail && typeof detail === 'object') {
    if (detail.code === 'cursor_expired') {
      return 'That mark in the room log expired. Syncing from the latest message.';
    }
    return detail.hint || detail.code || fallback;
  }
  if (typeof detail === 'string') {
    const trimmed = detail.trim();
    if (trimmed.startsWith('{')) {
      try {
        const parsed = JSON.parse(trimmed);
        const inner = parsed && typeof parsed.detail === 'object' ? parsed.detail : parsed;
        if (inner && (inner.hint || inner.code)) return inner.hint || inner.code;
      } catch {
        return trimmed;
      }
    }
    return trimmed || fallback;
  }
  return fallback;
}

async function requestJson(url, options = {}) {
  const response = await fetch(url, {
    credentials: 'same-origin',
    ...options,
    headers: {
      Accept: 'application/json',
      ...(options.body ? { 'Content-Type': 'application/json' } : {}),
      ...(options.headers || {}),
    },
  });
  let data = {};
  try {
    data = await response.json();
  } catch {
    data = {};
  }
  if (!response.ok) {
    const message = extractMessage(data.detail, response.statusText || 'Request failed');
    const err = new Error(message);
    err.status = response.status;
    if (data.detail && typeof data.detail === 'object') err.detail = data.detail;
    throw err;
  }
  return data;
}

export async function selectedWalletName() {
  const { items } = await requestJson('/account/wallet/saved');
  return items?.find(item => item.selected === true)?.canonical_name || '';
}

export async function roomModeration() {
  const result = await requestJson('/room-moderation');
  return result.item;
}

export async function deleteRoomMessage(room, message) {
  const path = '/rooms/' + encodeURIComponent(room) + '/messages/' + encodeURIComponent(message) + '/delete';
  const result = await requestJson(path, { method: 'POST' });
  if (result.ok !== true) throw Error('Could not delete message.');
}

export async function getAccountSession({ strict = false } = {}) {
  try {
    return await requestJson('/account/session');
  } catch (error) {
    if (strict) throw error;
    return { logged_in: false };
  }
}

export function postWallet(path, body = {}) {
  return requestJson(path, {
    method: 'POST',
    body: JSON.stringify(body),
  });
}

export function logoutAccount() {
  return requestJson('/account/logout', { method: 'POST' });
}

export function getAvailableSurnames() {
  return requestJson('/registry/surnames/available');
}

export async function command(name, payload = {}) {
  const data = await requestJson('/agent/command', {
    method: 'POST',
    body: JSON.stringify({ command: name, payload }),
  });
  return data.result || {};
}
