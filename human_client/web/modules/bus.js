function readable(detail, response) {
  if (detail && typeof detail === 'object') {
    if (detail.code === 'cursor_expired') {
      return 'That mark in the room log is gone. Reading from the latest one.';
    }
    return detail.hint || detail.code || response.statusText || 'Request failed';
  }
  if (typeof detail === 'string') {
    const trimmed = detail.trim();
    if (trimmed.startsWith('{')) {
      try {
        const payload = JSON.parse(trimmed);
        const inner = payload && typeof payload.detail === 'object' ? payload.detail : payload;
        if (inner && inner.code === 'cursor_expired') {
          return 'That mark in the room log is gone. Reading from the latest one.';
        }
        if (inner && (inner.hint || inner.code)) return inner.hint || inner.code;
      } catch {
        return detail;
      }
    }
    return detail;
  }
  return response.statusText || 'Request failed';
}

export async function command(name, payload = {}) {
  const response = await fetch('/agent/command', {
    method: 'POST',
    credentials: 'same-origin',
    headers: { Accept: 'application/json', 'Content-Type': 'application/json' },
    body: JSON.stringify({ command: name, payload }),
  });
  let data = {};
  try {
    data = await response.json();
  } catch {
    data = {};
  }
  if (!response.ok) {
    const detail = data.detail;
    const message = readable(detail, response);
    const error = new Error(message || 'Request failed');
    if (detail && typeof detail === 'object') error.detail = detail;
    else if (message && message.startsWith('That mark in the room log')) {
      error.detail = { code: 'cursor_expired', resynchronize: 'start_at_now' };
    }
    error.status = response.status;
    throw error;
  }
  return data.result || {};
}
