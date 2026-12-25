import { portraitButton } from '/desk/modules/names.js';

export function attachImage(form, input, command, refresh, hostedId = null) {
  const controls = document.createElement('div');
  Object.assign(controls.style, {gridColumn: '1 / -1', display: 'flex', flexWrap: 'wrap',
    flexBasis: '100%', gap: '12px', fontSize: '12px'});
  function toggle(text) {
    const label = document.createElement('label');
    const box = document.createElement('input');
    box.type = 'checkbox';
    box.style.width = 'auto';
    label.append(box, ' ' + text);
    controls.append(label);
    return box;
  }
  const show = toggle('Show chat images');
  const manage = toggle('Allow images on this node');
  manage.parentElement.hidden = true;
  const storage = document.createElement('span');
  controls.append(storage);
  const key = 'chat_images:' + hostedId;
  let allowed = true;
  let ready = false;
  let lastPolicy;
  let revision = 0;
  function policy(result) {
    allowed = result.node?.images_enabled !== false;
    const usage = result.node?.can_set_images && result.node.image_storage;
    storage.textContent = usage
      ? `${usage.count} images · ${(usage.used_bytes / 1048576).toFixed(2)} / ${usage.quota_bytes / 1048576} MiB · ${usage.retention_days} days · ${usage.reported_images} flagged`
      : '';
    manage.checked = allowed;
    manage.parentElement.hidden = result.node?.can_set_images !== true;
    button.disabled = !allowed;
    if (!allowed) clear();
    show.disabled = !allowed || !ready;
    show.parentElement.title = allowed ? 'Personal subscription' : 'Images disabled on this node';
  }
  async function sync() {
    const current = ++revision;
    try {
      const [prefs, rules] = await Promise.all([
        hostedId ? null : command('list_subscriptions', {}),
        command('chat_policy', {}),
      ]);
      if (current !== revision) return;
      show.checked = hostedId ? localStorage.getItem(key) !== 'off'
        : prefs.items?.find(item => item.feature_channel === 'chat_images')?.enabled !== false;
      ready = true;
      policy(rules);
      refresh();
    } catch {
      note.textContent = 'Could not load chat image settings.';
      note.hidden = false;
    }
  }
  show.disabled = true;
  for (const box of [show, manage]) {
    box.onchange = async () => {
      revision++;
      box.disabled = true;
      try {
        if (box === manage) policy(await command('set_chat_images', {enabled: box.checked}));
        else if (hostedId) localStorage.setItem(key, box.checked ? 'on' : 'off');
        else await command('set_subscription', {feature_channel: 'chat_images', enabled: box.checked});
        refresh();
      } catch {
        box.checked = !box.checked;
        note.textContent = 'Could not change chat image settings.';
        note.hidden = false;
      } finally { box.disabled = false; }
    };
  }
  const picker = document.createElement('input');
  picker.type = 'file';
  picker.hidden = true;
  picker.accept = 'image/jpeg,image/png,image/webp';
  picker.setAttribute('aria-label', 'Choose chat image');
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'btn secondary small';
  button.title = 'Attach a JPEG, PNG or WebP up to 1 MiB. You can also paste or drop one.';
  const note = document.createElement('small');
  note.setAttribute('role', 'status');
  note.style.gridColumn = '1 / -1';
  const preview = document.createElement('img');
  preview.alt = 'Selected image';
  preview.width = preview.height = 36;
  preview.style.objectFit = 'contain';
  let pending = null;
  function clear() {
    pending = null;
    button.textContent = '+ Image';
    button.setAttribute('aria-label', 'Attach image');
    note.hidden = true;
    picker.value = '';
  }
  clear();
  function choose(files) {
    if (!allowed || input.disabled || !files.length) return;
    const file = files[0];
    clear();
    if (files.length !== 1 || !picker.accept.split(',').includes(file.type) ||
        !file.size || file.size > 1048576) {
      note.textContent = 'Choose one JPEG, PNG or WebP up to 1 MiB.';
      note.hidden = false;
      return;
    }
    const reader = new FileReader();
    pending = reader;
    button.textContent = 'Loading… ×';
    button.setAttribute('aria-label', 'Remove image');
    reader.onload = () => {
      if (pending !== reader) return;
      preview.src = reader.result;
      button.replaceChildren(preview, ' ×');
    };
    reader.onerror = () => {
      if (pending !== reader) return;
      clear();
      note.textContent = 'Could not read this image.';
      note.hidden = false;
    };
    reader.readAsDataURL(file);
  }
  button.onclick = () => pending ? clear() : picker.click();
  picker.onchange = () => choose(Array.from(picker.files));
  form.addEventListener('paste', event => {
    if (!event.clipboardData?.files.length) return;
    event.preventDefault();
    choose(event.clipboardData.files);
  });
  form.addEventListener('dragover', event => event.preventDefault());
  form.addEventListener('drop', event => {
    event.preventDefault();
    choose(event.dataTransfer.files);
  });
  form.style.gridTemplateColumns = 'minmax(0, 1fr) auto auto';
  input.after(button);
  if (hostedId) form.style.flexWrap = 'wrap';
  form.append(picker, note, controls);
  sync();
  return {
    sync,
    report: id => command('report_chat_image', {image_message_id: id}),
    updatePolicy(result) {
      if (!result?.node || result === lastPolicy || manage.disabled) return;
      lastPolicy = result;
      policy(result);
    },
    get visible() { return ready && allowed && show.checked; },
    get loading() { return pending?.readyState === FileReader.LOADING; },
    get data() { return pending?.result?.split(',')[1]; },
    clear,
  };
}

export function showChatImage(row, item, request, report) {
  const id = item.image_id || (item.has_image && item.message_id);
  if (!id) return;
  const slot = document.createElement('span');
  slot.className = 'chat-image';
  slot.textContent = 'Loading image…';
  row.append(slot);
  let reports;
  async function load(size) {
    const page = await request({ image_message_id: id, image_size: size });
    const entry = page.items?.find(entry => entry.message_id === id);
    if (size === 'thumb') reports = entry?.report_count;
    const data = entry?.image_base64;
    if (typeof data !== 'string' || !data || data.length > 1398104) throw Error('Unavailable');
    return 'data:image/webp;base64,' + data;
  }
  const observer = new IntersectionObserver(entries => {
    if (!slot.isConnected) return observer.disconnect();
    if (!entries.some(entry => entry.isIntersecting)) return;
    observer.disconnect();
    load('thumb').then(src => {
      const image = document.createElement('img');
      image.alt = item.body || 'Chat image';
      Object.assign(image.style, { display: 'block', maxWidth: '100%', maxHeight: '180px',
        borderRadius: '8px', marginTop: '4px' });
      const trigger = portraitButton(image, item.sender_display_name, () => load('full'));
      trigger.style.maxWidth = '100%';
      slot.replaceChildren(trigger);
      if (reports > 0) slot.append(' Flagged by ' + reports + (reports === 1 ? ' resident ' : ' residents '));
      const flag = document.createElement('button');
      flag.type = 'button';
      flag.textContent = 'Report image';
      flag.onclick = async () => {
        if (!confirm('Report this image to the node moderators?')) return;
        flag.disabled = true;
        try {
          if (!(await report(id))?.reported) throw Error();
          flag.textContent = 'Image reported';
        } catch {
          flag.textContent = 'Report failed · Retry';
          flag.disabled = false;
        }
      };
      slot.append(flag);
      image.src = src;
    }).catch(() => { slot.textContent = 'Image unavailable'; });
  });
  observer.observe(slot);
}
