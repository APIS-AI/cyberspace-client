import { catalogs } from './catalogs.js';
import { snapshot, subscribe } from './profile.js';

export const languages = Object.keys(catalogs);
const token = /\{([A-Za-z_][A-Za-z_0-9]*)\}/g;
const slots = text => [...new Set(text.match(token) || [])].sort().join(',');
const readable = value => typeof value === 'string' && Boolean(value.trim());

export function localeChain(tag) {
  const { baseName, language, script } = new Intl.Locale(tag);
  return [...new Set([baseName, ...(script ? [language + '-' + script] : []), language, 'en'])];
}

export function direction(tag) {
  const loc = new Intl.Locale(tag);
  return loc.getTextInfo?.().direction || loc.textInfo?.direction ||
    (/^(Arab|Hebr|Thaa|Nkoo|Adlm|Syrc|Rohg)$/.test(loc.maximize().script) ? 'rtl' : 'ltr');
}

export function locale() {
  const { language } = snapshot();
  if (language !== 'system') return language;
  return navigator.languages.find(tag => localeChain(tag).slice(0, -1).some(t => languages.includes(t))
    || new Intl.Locale(tag).language === 'en') || 'en';
}

// One resolver per registered source. No cross-catalog fallback to another owner.
export function resolver(data, pluginId = null) {
  const english = new Map(Object.entries(data.en || {}).filter(([key, value]) =>
    readable(value) && (pluginId === null || key.startsWith(pluginId + '.'))));
  const tables = new Map([['en', english]]);
  for (const [tag, values] of Object.entries(data)) {
    if (tag === 'en') continue;
    const entries = Object.entries(values || {}).filter(([key, value]) =>
      english.has(key) && readable(value) && slots(value) === slots(english.get(key)));
    tables.set(tag, new Map(entries));
  }
  function t(key, args = {}, tag = locale()) {
    for (const lang of localeChain(tag)) {
      const value = tables.get(lang)?.get(key);
      if (value) return value.replace(token, (raw, name) =>
        Object.hasOwn(args, name) ? String(args[name]) : raw);
    }
    return key;
  }
  function requireControl({ label, description }) {
    for (const [field, key] of Object.entries({ label, description })) {
      if (!english.has(key)) throw new Error('missing_english_' + field);
    }
  }
  return { t, requireControl };
}

export const { t, requireControl } = resolver(catalogs);
export const number = (n, options) => new Intl.NumberFormat(locale(), options).format(n);
export const date = (d, options) => new Intl.DateTimeFormat(locale(), options).format(d);
export const plural = n => new Intl.PluralRules(locale()).select(n);

function applyLanguage() {
  const tag = locale();
  document.documentElement.lang = tag;
  document.documentElement.dir = direction(tag);
}
subscribe((_, reason) => {
  if (reason === 'language' || reason === 'resident') applyLanguage();
});
applyLanguage();
