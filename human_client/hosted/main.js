import {lockWallet} from './wallet.js';
import {openStudio} from './desk.js';
import {landscape} from '../web_v2/studio/sky.js';
import {createGate} from '../web_v2/gate.js';
landscape();
const get = id => document.getElementById(id);
const gate = createGate({onEnterDesk:()=>location.replace('/explore')});
import {fromBackup,fromPhrase,sessionRequest,address,fromDevice,remembered,forget} from './wallet.js';
const subtitle = get('gate-subtitle');
const signIn = get('tab-signin');
const create = get('tab-create');
const method = document.querySelector('[data-signin-method="import"]');
const forms = [get('signin-import-form'),get('signin-secret-form'),get('device-login')];
function setupPassword() {
  const save = get('remember-secret').checked;
  get('device-setup').classList.toggle('hidden',!save);
  for (const input of get('device-setup').querySelectorAll('input')) {
    input.disabled = !save;
    input.required = save;
    if (!save) input.value='';
  }
}
get('remember-secret').onchange=setupPassword;
function deviceMode(saved) {
  clearSignIn();
  get('gate-error').classList.add('hidden');
  get('panel-signin').classList.toggle('saved',saved);
  get('device-login').classList.toggle('hidden',!saved);
  get('use-device').classList.toggle('hidden',!remembered());
  for (const el of document.querySelectorAll('.forget-device')) el.classList.toggle('hidden',!remembered());
  subtitle.textContent = saved ? 'Unlock the identity saved in this browser.' : 'Unlock your wallet in this browser. Only your name and a one-time signature are sent.';
}
get('use-backup').onclick=()=>deviceMode(false);
get('use-device').onclick=()=>deviceMode(true);
for (const button of document.querySelectorAll('.forget-device')) button.onclick=()=>{
  if (!confirm('Remove the saved sign-in key from this browser? You’ll need your backup or recovery phrase next time.')) return;
  try {
    forget();
    if (get('resident').classList.contains('hidden')) deviceMode(false);
    else {
      button.classList.add('hidden');
      get('device-message').textContent='Saved key removed. You’re still signed in until you sign out.';
    }
  } catch { gate.showError('This browser could not remove the saved key.'); }
};
for (const id of ['create','import','secret']) {
  get('remember-'+id).addEventListener('change',event=>{
    if (event.target.checked && remembered() && !confirm('Replace the sign-in key saved in this browser?')) event.target.checked=false;
    setupPassword();
  });
}

function clearSignIn() {
  forms.forEach(form=>form.reset());
  setupPassword();
}
async function welcome(resident) {
  clearSignIn();
  get('view-auth').classList.add('hidden');
  get('gate-error').classList.add('hidden');
  get('gate-title').textContent = 'Welcome back';
  subtitle.textContent = 'Signed in to Cyberspace testnet';
  get('initial').textContent = resident.name[0].toUpperCase();
  get('resident-name').textContent = resident.name;
  get('resident-id').textContent = resident.identity_id;
  get('resident-address').textContent = address(resident.public_key);
  get('resident').classList.remove('hidden');
  get('resident').querySelector('.forget-device').classList.toggle('hidden',!remembered());
  if (resident.saved !== undefined) get('device-message').textContent = resident.saved
    ? 'Device remembered. Use your password next time.'
    : 'Signed in, but this browser could not remember the device.';
  gate.hide();
  await openStudio(resident);
}
signIn.addEventListener('click',()=>{
  method.click();
  deviceMode(remembered());
});
create.addEventListener('click',()=>{
  clearSignIn();
  subtitle.textContent = 'Team registration is open. Choose a standard surname. This is an early testnet release.';
});
for (const tab of document.querySelectorAll('[data-signin-method]')) tab.addEventListener('click',clearSignIn);
for (const form of forms) form.addEventListener('submit',async event=>{
  event.preventDefault();
  event.stopImmediatePropagation();
  const button = form.querySelector('button[type=submit]');
  const controls = document.querySelectorAll('#view-auth button');
  controls.forEach(el=>el.disabled=true);
  button.textContent='Signing in…';
  get('gate-error').classList.add('hidden');
  try {
    let resident;
    if (form===get('device-login')) {
      resident = await fromDevice(get('device-password').value);
    } else if (form===get('signin-import-form')) {
      resident = await fromBackup(get('import-file').files[0],get('import-password').value,get('remember-import').checked);
    } else {
      const password = get('remember-secret').checked ? get('save-password').value : null;
      if (password !== null && (password.trim().length<8 || password!==get('save-confirm').value))
        throw Error('Enter matching device passwords of at least 8 characters.');
      resident = await fromPhrase(get('secret-first').value.trim()+' '+get('secret-surname').value.trim(),get('secret-input').value,password);
    }
    await welcome(resident);
  } catch(error) {
    gate.showError(error.message);
  } finally {
    get('device-password').value='';
    get('import-password').value='';
    get('secret-input').value='';
    controls.forEach(el=>el.disabled=false);
    button.textContent='Sign in';
  }
},true);
get('logout').onclick=async()=>{
  try {
    await sessionRequest('logout',{});
    lockWallet();
    location.replace('/app');
  } catch { get('topbar-place').textContent='Sign out failed. Please try again.'; }
};
try {
  const disconnected = new URLSearchParams(location.search).has('disconnected');
  if (disconnected) history.replaceState(null,'','/app');
  const resident = disconnected ? null : await sessionRequest('session');
  if (resident) await welcome(resident);
  else {
    const wantsSignup = location.hash==='#create-account';
    gate.show(null);
    if (!disconnected && (wantsSignup || !remembered())) create.click();
    else signIn.click();
    if (disconnected) gate.showError('Your connection ended. Sign in again to reconnect.');
  }
} catch {
  gate.show(null);
  signIn.click();
  gate.showError('Could not restore your session. Try signing in again.');
}
const backup = get('view-backup');
new MutationObserver(() => {
  if (backup.classList.contains('hidden')) return;
  get('panel-create').reset();
  get('gate-subtitle').textContent = 'Registered on testnet. Names and tokens have no monetary value. Save your backup now.';
  get('backup-enter-btn').textContent = 'Enter Cyberspace';
  get('gate').scrollTo(0,0);
}).observe(backup,{attributes:true,attributeFilter:['class']});
get('backup-enter-btn').addEventListener('click', async e => {
  e.stopImmediatePropagation();
  const button = get('backup-enter-btn');
  button.disabled=true;
  try {
    const name = get('backup-wallets-list').dataset.identity;
    await fromPhrase(name,get('backup-phrase').textContent);
    // Leave the page that held the one-time secrets before opening the desk.
    location.replace('/app'+location.hash);
  } catch(error) {
    gate.showError(error.message);
    button.disabled=false;
  }
},true);
window.addEventListener('pagehide',()=>{document.body.replaceChildren()});
window.addEventListener('pageshow',e=>{if(e.persisted) location.reload()});
