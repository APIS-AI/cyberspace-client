// Run with Node 24 and jsdom installed. No live account or server is used.
import { createRequire } from 'node:module';
const { JSDOM } = createRequire(import.meta.url)('jsdom');
import { readFileSync } from 'node:fs';
import assert from 'node:assert/strict';
import { pathToFileURL } from 'node:url';
import { registerHooks } from 'node:module';
const root = import.meta.dirname + '/';
registerHooks({
  resolve(s, c, next) {
    return next(
      s.startsWith('/v2/')
        ? pathToFileURL(root + 'web_v2/' + s.slice(4)).href
        : s.startsWith('/desk/')
          ? pathToFileURL(root + 'web/' + s.slice(6)).href
          : s,
      c,
    );
  },
});
const dom = new JSDOM(readFileSync(root + 'web_v2/studio/index.html', 'utf8'), {
  url: 'http://localhost/v3',
  pretendToBeVisual: true,
});
const w = dom.window;
for (const n of [
  'DOMParser',
  'window',
  'document',
  'localStorage',
  'CustomEvent',
  'Option',
  'location',
  'HTMLElement',
  'Node',
  'Event',
  'FormData',
  'HTMLInputElement',
  'HTMLTextAreaElement',
  'HTMLSelectElement',
])
  globalThis[n] = w[n];
globalThis.confirm = () => true;
globalThis.ResizeObserver = class {
  observe() {}
  disconnect() {}
};
w.HTMLCanvasElement.prototype.getContext = () => null;
w.HTMLDialogElement.prototype.showModal = function () {
  this.open = true;
};
w.HTMLDialogElement.prototype.close = function () {
  this.open = false;
};
w.matchMedia = () => ({ matches: false });
const calls = [];
globalThis.fetch = async (url, opts = {}) => {
  if (url === '/v2/') return { ok: true, text: async () => readFileSync(root + 'web_v2/index.html', 'utf8') };
  const { command, payload } = JSON.parse(opts.body || '{}');
  calls.push({ command, payload });
  const result =
    command === 'status'
      ? { connected: true, session: { identity_id: 'abc', display_name: 'Alex' }, current_room_id: 'room' }
      : command === 'rooms_overview'
        ? { items: [{ room_id: 'room', title: 'Public' }] }
        : command === 'stream'
          ? { next_cursor: { seq: 1 } }
          : { items: [] };
  return { ok: true, json: async () => ({ result }) };
};
await import('/v2/studio/boot.js');
await new Promise((resolve) => setImmediate(resolve));
const q = (s) => document.querySelector(s);
console.log(
  'mounted',
  Array.from(document.querySelectorAll('.win'), (e) => e.dataset.panel),
);
assert(q('.win[data-panel=place]'));
q('.topbar-right button').click();
const count = document.querySelectorAll('.matches button').length;
console.log('actions', count);
assert(count >= 153);
for (const item of document.querySelectorAll('.matches button')) {
  item.click();
  assert(q('.finder form'));
  q('.finder section button').click();
}
const search = q('#find-action');
function find(n) {
  search.value = n;
  search.dispatchEvent(new Event('input'));
  q('.matches button').click();
}
find('move');
q('[name=dx]').value = '-1.25';
q('.finder form button').click();
assert.deepEqual(calls.at(-1), { command: 'move', payload: { room_id: 'room', dx: -1.25 } });
find('stream');
q('[name=name]').value = 'positions';
q('.finder form button').click();
await new Promise((resolve) => setImmediate(resolve));
assert.equal(q('[name=cursor]').value, '{"seq":1}');
q('.finder form button').click();
assert.equal(calls.at(-1).payload.cursor.seq, 1);
q('.finder section > button:nth-child(2)').click();
assert(q('.win[data-panel=action-stream]'));
const panel = '.win[data-panel=actions]';
const pointer = (el, type, x, y) =>
  el.dispatchEvent(new w.MouseEvent(type, { clientX: x, clientY: y, bubbles: true }));
w.HTMLElement.prototype.setPointerCapture = () => {};
const drag = (el, x, y) => {
  pointer(el, 'pointerdown', 10, 10);
  pointer(el, 'pointermove', 10 + x, 10 + y);
  pointer(el, 'pointerup', 10 + x, 10 + y);
};
const win = q(panel);
drag(q(panel + ' .win-head'), 50, 60);
assert.equal(win.style.left, '94px');
assert.equal(win.style.top, '100px');
drag(q(panel + ' .win-resize.se'), 30, 15);
assert.equal(win.style.width, '490px');
assert.equal(win.style.height, '435px');
q(panel + ' .win-actions button').click();
assert(win.classList.contains('minimized'));
q('.topbar-right button').click();
assert(!win.classList.contains('minimized'));
q(panel + ' .win-actions button:nth-child(2)').click();
assert(q(panel + '.maximized'));
q('#studio-layouts').click();
q('dialog input').value = 'Work';
q('dialog form button').click();
q(panel + ' .win-close').click();
assert(!q(panel));
q('.win[data-panel=action-stream] .win-close').click();
q('.presets button').click();
assert(q(panel + '.maximized'));
assert(q('.win[data-panel=action-stream]'));
q(panel + ' .win-actions button:nth-child(2)').click();
assert.equal(q(panel).style.width, '490px');
assert.equal(q(panel).style.left, '94px');
assert(!localStorage.getItem('cyberspace.v2.windows.v1'));
assert(!localStorage.getItem('cyberspace.studio.v1.abc.layouts').includes('positions'));
q('dialog > button:last-child').click();
assert(!q(panel));
w.close();
console.log('Studio interaction checks passed');
