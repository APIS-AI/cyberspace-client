const choices = {
  chat_mode: 'say whisper shout',
  'publish_sound.mode': 'say whisper shout',
  source: 'voice stream user_sound plugin',
  'stream.name': 'room_messages positions',
  card: 'current_room world participants portals scene_objects movement_state',
  'resident_menu.action': 'get save use clear delete',
  'contextgate_focus.action':
    'get get_ttl set_ttl clear expand_participant collapse_participant expand_object collapse_object expand_inventory_path collapse_inventory_path expand_request collapse_request',
  scope: 'participants room_objects inventory_paths requests all',
  action: 'read edit take copy delete create',
  subject_kind: 'identity group',
  type: 'users nodes ads',
  category: 'for_sale wanted services housing events bench private',
  catalog: 'local registry',
  privacy_mode: 'mixed private',
  format: 'json render',
  status: 'installed enabled disabled discovered',
  'set_plugin_permission_state.state': 'granted denied revoked',
  access_mode: 'inherit allow deny',
  action_key: 'speak join',
  'follow_place.kind': 'node_name message teleport',
};
const flags = new Set(
  'enabled trusted refresh sync keep_place emit_public receive_outside start_at_now since_last_own auto_collapse compact include_unchanged auto_expand_contextgate authoritative sync_after owner_override retain_data'.split(
    ' ',
  ),
);
const lists = new Set(['permissions', 'tools', 'signals', 'backoff_seconds']);
const structured = new Set(
  'attachment attachments activation_scope landmark metadata params parameters payload state cursor after_cursor'.split(
    ' ',
  ),
);
const numeric =
  /^(?:[vd]?[xyz]|(?:target|min|max|rotation)_[xyz]|offset|confidence|max_chars|max_per_minute|(?:\w+_)?(?:limit|seconds|sequence_id))$/;
export function title(value) {
  return value
    .replaceAll('_', ' ')
    .replace(/\bid\b/g, 'ID')
    .replace(/^./, (ch) => ch.toUpperCase());
}

export function field(command, key, state) {
  const label = document.createElement('label');
  label.textContent = key === 'room_id' && command === 'join_room' ? 'Room name or ID' : title(key);
  const options = choices[command + '.' + key] || choices[key];
  const json = structured.has(key) || (command === 'inventory_edit' && key === 'body');
  const multiline = json || ['body', 'description', 'summary'].includes(key);
  const input = document.createElement(
    options || flags.has(key) ? 'select' : multiline ? 'textarea' : 'input',
  );
  input.name = key;
  if (options || flags.has(key)) {
    input.add(new Option('Choose…', ''));
    for (const item of (options || 'true false').split(' ')) {
      input.add(new Option(flags.has(key) ? (item === 'true' ? 'Yes' : 'No') : title(item), item));
    }
    if (flags.has(key)) input.dataset.as = 'boolean';
  } else if (numeric.test(key)) {
    input.type = 'number';
    input.step = 'any';
    input.dataset.as = 'number';
  } else if (lists.has(key)) {
    input.dataset.as = 'list';
    input.placeholder = 'Separate with commas';
  } else if (json) {
    input.placeholder = key === 'attachments' ? 'JSON array  [ … ]' : 'JSON object  { … }';
    input.dataset.as = 'json';
  } else if (key === 'passphrase') {
    input.type = 'password';
    input.autocomplete = 'current-password';
  }
  if (command === 'update_object_state' && key === 'metadata') input.value = '{}';
  if (multiline) label.className = 'wide';
  if (command === 'set_status') input.maxLength = 32;
  if (command === 'join_room') input.placeholder = 'Public';
  if (command === 'start_plugin_resident') {
    if (key === 'signals') input.value = 'resident.wake';
    if (key === 'lifetime_seconds') input.value = '3600';
  }
  if (command === 'stream' && key === 'start_at_now') input.value = 'true';
  label.append(input);
  const here = key === 'room_id' ? state.roomId : key === 'parcel_id' ? state.parcelId : null;
  if (here && !['join_room', 'teleport', 'delete_room', 'scene', 'start_plugin_resident'].includes(command))
    input.value = here;
  return label;
}

export function readFields(form) {
  const data = {};
  for (const input of form.querySelectorAll('[name]')) {
    const { name, value } = input;
    if (value === '') continue;
    switch (input.dataset.as) {
      case 'boolean':
        data[name] = value === 'true';
        break;
      case 'number':
        data[name] = input.valueAsNumber;
        break;
      case 'list': {
        const parts = value
          .split(',')
          .map((s) => s.trim())
          .filter(Boolean);
        data[name] = name === 'backoff_seconds' ? parts.map(Number) : parts;
        break;
      }
      case 'json':
        try {
          data[name] = JSON.parse(value);
        } catch {
          throw new Error('Check the JSON in ' + title(name) + '.');
        }
        break;
      default:
        data[name] = value;
    }
  }
  return data;
}
