# Studio and V2 localization and profile API

The desk selects the profile in app.js when adopting a session and clears it on leave. The browser origin and resident identity scope storage under cyberspace.settings.v1.<encoded identity_id>. No node protocol changes are required. These are trusted desk modules. Keep profile data out of plugin payloads.

## Settings and dispatch

Import /v2/profile.js. snapshot() returns a detached {version:1, language, activeId, sets} object. Each set has {id, name, overrides}. The built-in id "default" is read-only. Display its name using t('settings.default'). Render all names and translations with textContent or equivalent plain-text APIs.

- setLanguage('system' | locale) leaves bindings intact. Offer system and the languages exported by /v2/i18n.js.
- saveAs(name, sourceId = activeId) returns the new active UUID. selectSet(id), renameSet(id, name) and deleteSet(id) operate by ID. Settings confirms rename, deletion and bulk reset. Deleting the active set switches to default.
- beginCapture(activeCustomId) returns a release function. Call it in finally on completion or cancellation. Switching is blocked during capture.
- setOverrides(activeCustomId, rows) replaces all overrides for that set in one write. Preserve dormant rows. Reset the entire custom set with []. Remove a row to reset one action. Reset a single slot by omitting it, removing the row if empty. Explicit null clears a binding.
- subscribe((profile, reason) => ...) returns an unsubscribe function. Read snapshot() for initial state. Reasons are resident, language, switch, bindings, rename and delete. WS2A validates conflicts and reserved keys before saving, cancels holds and suppresses held codes on resident, switch and bindings changes. WS2B refreshes open hints on the same event. Writes throw on validation or storage failure and do not publish failed changes.

Sample override rows

```json
[
  {"pluginId":null,"action":"walk.forward","primary":{"code":"KeyT","modifiers":[]},"alternate":null},
  {"pluginId":"vehicle","action":"vehicle.accelerate","primary":{"code":"KeyG","modifiers":["Shift"]}}
]
```

Host actions use null. Plugin actions use the registry ID. Modifiers are Alt, Control, Meta and Shift. WS2A resolves explicit overrides before plugin defaults.

## Catalogs

/v2/i18n.js exports locale(), direction(tag), localeChain(tag), t(key, namedArgs = {}, tag = locale()), number(value, options), date(value, options) and plural(count) returning an Intl plural category. The desk applies lang and dir to the document. Core English and Spanish fixtures live in catalogs.js. Core action keys append .label and .description to each action ID.

For WS2A registration, call sprawl_plugin_locales.load_plugin_locales(plugin_id, locales, source=source, installed_dir=self.paths.plugins_installed_dir) with local registry provenance and the declared list of canonical locale tags. Use bundled for human_client/plugins/locales/<plugin_id>/ and installed for <client_home>/plugins/installed/<plugin_id>/locales/. Each file is <tag>.json. Never derive source from a plugin field or use node declarations. No source fallback. WS2A owns connecting this helper to the local manifest pipeline.

Pass the returned catalog dictionary to resolver(data, pluginId) once per registered source. Its requireControl({label, description}) throws for missing English strings. Reject that action before binding. Its t() only resolves plugin-prefixed keys. Missing or mismatched optional strings fall back per key. Pass only approved localized subsets to isolated panels. There is no keyboard or executable-plugin grant in this API.
