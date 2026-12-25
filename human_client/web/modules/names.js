export function roomTitle(room) {
  if (!room) return 'Untitled room';
  const title = String(room.title || '').trim();
  const kind = String(room.metadata && room.metadata.system_room_kind || '').trim().toLowerCase();
  if (kind === 'public' || title === 'Main' || title === 'Public') return 'Public';
  return title || 'Untitled room';
}

export function personName(item) {
  if (!item || typeof item !== 'object') return 'Someone';
  return String(
    item.sender_display_name
    || item.display_name
    || item.authoritative_display_name
    || item.role_label
    || 'Someone',
  ).trim() || 'Someone';
}

export function plainName(value) {
  const parts = String(value || '').trim().split(' ').filter(Boolean);
  if (parts.length > 1 && !/^[A-Za-z]/.test(parts[0])) parts.shift();
  return parts.join(' ');
}

export function showsRegisteredName(displayed, registered) {
  const worn = plainName(displayed);
  const permanent = plainName(registered);
  if (!worn || !permanent) return false;
  return worn.toLowerCase() !== permanent.toLowerCase();
}

function mediaUrl(endpoint, raw) {
  const value = String(raw || "").trim();
  if (!value) return '';
  if (/^https?:\/\//i.test(value)) return value;
  if (value.startsWith('/')) {
    const base = String(endpoint || "").trim().replace(/\/$/, '');
    return base ? `${base}${value}` : value;
  }
  return value;
}

export function portraitSrc(endpoint, raw) {
  return mediaUrl(endpoint, raw);
}

export function portraitUrl(endpoint, profile) {
  const image = profile && profile.image;
  const original = image?.url || profile?.image_url;
  const medium = image?.variants?.medium?.url;
  const owned = typeof original === "string" && /^\/media\/users\/profile\/portrait\/[\w.-]+\.webp$/.test(original);
  return mediaUrl(endpoint, owned && medium === original.slice(0, -5) + '~medium.webp' ? medium : original);
}

function originalPortrait(url) {
  return url.replace(/~(thumb|medium|large)(?=\.webp(?:$|[?#]))/, '');
}

export function portraitButton(image, name, loadFull = null) {
  const trigger = document.createElement('button');
  trigger.type = 'button';
  trigger.title = loadFull ? `View full-size image from ${name}` : `View full-size portrait of ${name}`;
  trigger.setAttribute('aria-label', trigger.title);
  trigger.setAttribute('aria-haspopup', 'dialog');
  Object.assign(trigger.style, {
    display: 'block', padding: '0', background: 'transparent', border: '0',
    width: 'fit-content', cursor: 'zoom-in',
  });
  trigger.append(image);
  image.onerror = () => trigger.remove();
  trigger.addEventListener('click', () => {
    const dialog = document.createElement('dialog');
    dialog.setAttribute('aria-label', loadFull ? `Image from ${name}` : `Portrait of ${name}`);
    Object.assign(dialog.style, {
      margin: 'auto', padding: '10px', background: '#101525', color: '#edf2ff',
      border: '1px solid #526185', borderRadius: '16px', boxShadow: '0 20px 80px #0009',
    });
    const close = document.createElement('button');
    close.type = 'button';
    close.textContent = 'Close';
    Object.assign(close.style, { display: 'block', margin: '0 0 8px auto', cursor: 'pointer' });
    close.onclick = () => dialog.close();
    const full = document.createElement('img');
    full.alt = loadFull ? image.alt : `${name} portrait`;
    full.referrerPolicy = 'no-referrer';
    Object.assign(full.style, {
      display: 'block', maxWidth: '85vw', maxHeight: '75dvh', borderRadius: '8px',
    });
    full.onerror = () => {
      full.onerror = null;
      full.src = image.src;
    };
    full.src = loadFull ? image.src : originalPortrait(image.src);
    if (loadFull) {
      const zoom = document.createElement('button');
      zoom.type = 'button';
      zoom.textContent = 'Actual size';
      zoom.disabled = true;
      zoom.style.marginBottom = '8px';
      const viewport = document.createElement('div');
      Object.assign(viewport.style, { maxWidth: '85vw', maxHeight: '75dvh', overflow: 'auto' });
      let actual = false;
      zoom.onclick = () => {
        actual = !actual;
        full.style.maxWidth = actual ? 'none' : '85vw';
        full.style.maxHeight = actual ? 'none' : '75dvh';
        zoom.textContent = actual ? 'Fit to window' : 'Actual size';
      };
      const unavailable = () => {
        full.onerror = null;
        full.src = image.src;
        zoom.replaceWith('Full image unavailable. Showing preview.');
      };
      full.onerror = unavailable;
      loadFull().then(src => {
        if (!dialog.open) return;
        full.onload = () => { zoom.disabled = false; };
        full.src = src;
      }).catch(unavailable);
      viewport.append(full);
      dialog.append(close, zoom, viewport);
    } else {
      dialog.append(close, full);
    }
    dialog.onclick = event => {
      if (event.target === dialog) dialog.close();
    };
    dialog.onclose = () => {
      dialog.remove();
      trigger.focus({ preventScroll: true });
    };
    document.body.append(dialog);
    dialog.showModal();
  });
  return trigger;
}

function portraitCandidates(url) {
  const value = String(url || '').trim();
  if (!value) return [];
  const found = [];
  const add = (item) => {
    if (item && !found.includes(item)) found.push(item);
  };
  // The people list is handed ~thumb. The profile picture that loads is ~medium, then the original.
  add(value.replace(/~thumb(?=\.webp(?:$|[?#]))/, '~medium'));
  add(originalPortrait(value));
  add(value);
  return found;
}

export function addPortrait(button, url) {
  const candidates = portraitCandidates(url);
  if (!candidates.length) return;
  const label = document.createElement('span');
  label.style.minWidth = '0';
  label.style.display = 'grid';
  label.append(...button.childNodes);
  const image = document.createElement('img');
  image.alt = '';
  image.width = image.height = 32;
  image.loading = 'eager';
  image.decoding = 'async';
  image.referrerPolicy = 'no-referrer';
  Object.assign(image.style, { borderRadius: '50%', objectFit: 'cover', flexShrink: '0' });
  let index = 0;
  image.addEventListener('error', () => {
    index += 1;
    if (index < candidates.length) {
      image.src = candidates[index];
      return;
    }
    image.remove();
  });
  image.src = candidates[0];
  Object.assign(button.style, { display: 'inline-flex', flexDirection: 'row', alignItems: 'center', gap: '8px' });
  button.append(image, label);
}
