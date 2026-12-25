import * as wm from '../wm.js';
import * as actions from './actions.js';
import { layoutMenu } from './layouts.js';
import { landscape } from './sky.js';

document.title = 'Cyberspace · Studio';
if (!document.getElementById('desk').hasAttribute('data-hosted')) landscape();
wm.register(actions);
actions.registerWindows(wm.register);
const bar = document.querySelector('.topbar-right');
bar.querySelector('a').remove();
const launcher = document.querySelector('#btn-launcher');
launcher.textContent = 'Apps';
const reset = document.querySelector('#btn-reset-layout');
reset.hidden = true;
const open = document.createElement('button');
open.className = 'btn primary small';
open.textContent = 'Actions';
open.title = 'Find an action (Ctrl or ⌘ + K)';
function findAction() {
  if (document.querySelector('#desk').classList.contains('hidden')) return;
  document.querySelector('#launcher-close').click();
  wm.openPanel(actions.id);
  document.querySelector('#find-action').select();
}
open.onclick = findAction;
bar.prepend(open);
document.addEventListener('keydown', (event) => {
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
    event.preventDefault();
    findAction();
  }
});
wm.configureStorage((detail) => {
  const key =
    'cyberspace.studio.v1.' + encodeURIComponent(detail.identity_id || detail.display_name || 'local');
  layoutMenu(reset, key + '.layouts');
  return key;
});
await import('../app.js');
