import {ed25519} from '@noble/curves/ed25519.js';
import {scryptAsync} from '@noble/hashes/scrypt.js';
import {hkdf} from '@noble/hashes/hkdf.js';
import {sha256} from '@noble/hashes/sha2.js';
import {base58,base64} from '@scure/base';

// Browser counterpart of sprawl_recovery_phrase.py and sprawl_solana_wallet.py.
const prefixes = 'amber apricot azure bronze cedar coral ember fern frost gold hazel indigo ivory jade lunar maple'.split(' ');
const suffixes = 'acorn bloom comet dune fable grove harbor island juniper kettle lantern meadow nexus orbit prairie quartz'.split(' ');
const bytes = text => new TextEncoder().encode(text);
const random = n => crypto.getRandomValues(new Uint8Array(n));
const format = 'cyberspace-wallet-export-v1';
let backup;

const deviceKey = 'cyberspace.testnet.remembered.v1';
export function remembered() {
  try { return Boolean(localStorage.getItem(deviceKey)); } catch { return false; }
}
export function forget() {
  localStorage.removeItem(deviceKey);
}
async function remember(name,seed,password) {
  try {
    const encrypted = await seal({name, seed:base64.encode(seed)},password,deviceKey);
    localStorage.setItem(deviceKey,encrypted);
    return true;
  } catch {
    // A storage failure must never hide a successful registration or its backup.
    return false;
  }
}
async function seal(payload,password,format) {
  const salt = random(16), nonce = random(12);
  const keyBytes = await scryptAsync(bytes(password),salt,{N:16384,r:8,p:1,dkLen:32});
  const key = await crypto.subtle.importKey('raw',keyBytes,'AES-GCM',false,['encrypt']);
  keyBytes.fill(0);
  const plain = bytes(JSON.stringify(payload));
  const ciphertext = await crypto.subtle.encrypt({name:'AES-GCM',iv:nonce,additionalData:bytes(format)},key,plain);
  plain.fill(0);
  return JSON.stringify({format,kdf:'scrypt',n:16384,r:8,p:1,salt:base64.encode(salt),
    nonce:base64.encode(nonce),ciphertext:base64.encode(new Uint8Array(ciphertext))});
}

export async function getAvailableSurnames() {
  const result = await fetch('/app/surnames');
  if (!result.ok) throw Error('The registry is unavailable. Please reload in a moment.');
  return result.json();
}

export async function postWallet(path, fields) {
  if (path === '/account/wallet/export' && backup) return backup;
  if (path !== '/account/wallet/create') throw Error('Sign-in opens when the node is ready.');
  if (!crypto.subtle) throw Error('Open this page over HTTPS.');
  const {first_name,surname,key_password} = fields;
  if (bytes(key_password).length>1024) throw Error('Choose a shorter password.');
  const name = first_name+' '+surname;
  const entropy = random(16);
  const phrase = [...entropy,sha256(entropy)[0]].map(b=>prefixes[b>>4]+'-'+suffixes[b&15]).join(' ');
  const wallets = {};
  let signature;
  for (const role of ['identity','pay','public']) {
    const label = role==='identity' ? 'ed25519' : 'solana-'+role+'-v1';
    const seed = hkdf(sha256,entropy,bytes('sprawl_recovery_phrase_v1'),bytes(label),32);
    const pub = ed25519.getPublicKey(seed);
    wallets[role]={public_key:base64.encode(pub),address:base58.encode(pub),secret:base58.encode(Uint8Array.from([...seed,...pub]))};
    if (role==='identity') signature=base64.encode(ed25519.sign(bytes('cyberspace-testnet-register-v1\n'+name),seed));
    seed.fill(0);
  }
  entropy.fill(0);
  const save = document.getElementById('remember-create').checked;
  const encrypted = await seal({format,canonical_name:name,wallets},key_password,format);
  const result = await fetch('/app/register',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({name,public_key:wallets.identity.public_key,signature})});
  if (!result.ok) {
    const error = await result.json().catch(()=>({}));
    throw Error(error.detail || 'Registration unavailable.');
  }
  backup={document:encrypted,filename:name.replace(' ','-')+'-testnet.json'};
  if (save) {
    const seed = base58.decode(wallets.identity.secret).slice(0,32);
    document.getElementById('device-backup').textContent = await remember(name,seed,key_password)
      ? 'Device remembered. Use your key password next time.'
      : 'Your browser could not save this login. Keep your backup.';
    seed.fill(0);
  }
  document.getElementById('backup-wallets-list').dataset.identity=name;
  wallets.identity.recovery_phrase=phrase;
  return {canonical_name:name,...wallets};
}
export const available = new Set(['ping','status','logout','disconnect','register_local_identity',
  'search_registry_identities','identity_search_card','registry_badges','search_registry_directory']);
export const getAccountSession = () => sessionRequest('session');
export const logoutAccount = () => sessionRequest('logout',{});
export async function command(name, data={}) {
  if (name==='disconnect') return logoutAccount();
  if (name==='status' || name==='ping') {
    const resident = await getAccountSession();
    if (!resident) returnToLogin();
    return {registry: Boolean(resident),connected:false,session:resident};
  }
  const kind = new Map([['search_registry_identities','people'],['identity_search_card','people'],
    ['registry_badges','badges'],['search_registry_directory','directory']]).get(name);
  if(!kind) throw Error('This action requires a node connection.');
  const params = new URLSearchParams({q:data.query||'',limit:data.limit||20,offset:data.offset||0});
  return sessionRequest('search/'+kind+'?'+params);
}

let leaving = false;
export async function returnToLogin(nodeUser) {
  if (leaving) return;
  leaving = true;
  lockWallet();
  if (nodeUser) {
    // An expired node login may still have a valid website cookie. Avoid
    // signing out a different identity that took over in another tab.
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 3500);
    try {
      const current = await sessionRequest('session', undefined, controller.signal);
      if (current?.identity_id === nodeUser.identity_id)
        await sessionRequest('logout', {}, controller.signal);
    } catch {
      // Always show the gate even if the server can't complete sign-out.
    } finally { clearTimeout(timer); }
  }
  location.replace('/app?disconnected');
}

export async function sessionRequest(path, data, signal) {
  const options = data ? {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)} : {};
  const response = await fetch('/app/'+path,{...options,signal});
  if (response.status===401 && (path.startsWith('search/') || path==='session')) returnToLogin();
  if (!response.ok) {
    const problem = await response.json().catch(()=>({}));
    const error = Error(typeof problem.detail==='string' ? problem.detail : 'Please retry in a moment.');
    error.status = response.status;
    throw error;
  }
  return response.json();
}

export const address = publicKey => base58.encode(base64.decode(publicKey));

async function verify(name,seed,savePassword) {
  try {
    if (!/^[a-z]{1,64} [a-z]{1,64}$/i.test(name)) throw Error('Check your registered first and last name.');
    const {nonce} = await sessionRequest('challenge',{});
    const message = bytes('cyberspace-testnet-login-v1\n'+name.toLowerCase()+'\n'+nonce);
    const signature = base64.encode(ed25519.sign(message,seed));
    const resident = await sessionRequest('login',{name,signature});
    if (document.body.hasAttribute("data-node")) {
      activeSeed?.fill(0);
      activeSeed = seed.slice();
      try { await connectNode(); } catch (e) { resident.nodeError=e.message; }
    }
    if (savePassword) resident.saved = await remember(resident.name,seed,savePassword);
    return resident;
  } finally {
    seed.fill(0);
  }
}

async function unseal(doc,password,format) {
  if (doc.format!==format || doc.kdf!=='scrypt' || doc.n!==16384 || doc.r!==8 || doc.p!==1) throw Error();
  const salt = base64.decode(doc.salt), iv = base64.decode(doc.nonce);
  if(salt.length!==16 || iv.length!==12) throw Error();
  const keyBytes = await scryptAsync(bytes(password),salt,{N:16384,r:8,p:1,dkLen:32});
  const key = await crypto.subtle.importKey('raw',keyBytes,'AES-GCM',false,['decrypt']);
  keyBytes.fill(0);
  const plain = await crypto.subtle.decrypt({name:'AES-GCM',iv,additionalData:bytes(format)},key,base64.decode(doc.ciphertext));
  const payload = JSON.parse(new TextDecoder().decode(plain));
  new Uint8Array(plain).fill(0);
  return payload;
}

export async function fromDevice(password) {
  const {name,seed}=await deviceKeyPair(password);
  return verify(name,seed);
}
async function deviceKeyPair(password) {
  let name,seed;
  try {
    const record = JSON.parse(localStorage.getItem(deviceKey));
    const payload = await unseal(record,password,deviceKey);
    name = payload.name;
    seed = base64.decode(payload.seed);
    if (seed.length!==32) throw Error();
  } catch {
    throw Error('Could not unlock this device. Check your password or use your backup.');
  }
  return {name,seed};
}

export async function fromBackup(file,password,save) {
  const {name,seed}=await backupKeyPair(file,password);
  return verify(name,seed,save ? password : null);
}
async function backupKeyPair(file,password) {
  if (!file || file.size>20000) throw Error('Choose your encrypted Cyberspace backup file.');
  let name, seed;
  try {
    const payload = await unseal(JSON.parse(await file.text()),password,format);
    name = payload.canonical_name;
    const wallet = payload.wallets.identity;
    const raw = base58.decode(wallet.secret);
    if (raw.length!==64 || payload.format!==format) throw Error();
    seed = raw.slice(0,32);
    raw.fill(0);
    if (base64.encode(ed25519.getPublicKey(seed))!==wallet.public_key) throw Error();
  } catch {
    throw Error('Could not open this backup. Check the file and password.');
  }
  return {name,seed};
}

export function fromPhrase(name,phrase,savePassword) {
  return verify(name,phraseSeed(phrase),savePassword);
}
function phraseSeed(phrase) {
  const words = phrase.trim().toLowerCase().split(/\s+/);
  const indexes = words.map(word=>{
    const [prefix,suffix] = word.split('-');
    const a = prefixes.indexOf(prefix), b = suffixes.indexOf(suffix);
    return a<0 || b<0 || word!==prefix+'-'+suffix ? -1 : a*16+b;
  });
  const entropy = Uint8Array.from(indexes.slice(0,16));
  if (indexes.length!==17 || indexes.includes(-1) || sha256(entropy)[0]!==indexes[16]) {
    throw Error('Check the spelling and order of all 17 recovery words.');
  }
  const seed = hkdf(sha256,entropy,bytes('sprawl_recovery_phrase_v1'),bytes('ed25519'),32);
  entropy.fill(0);
  return seed;
}

export async function unlockSession(user,method,password,file,signal) {
  const seed = method==='device' ? (await deviceKeyPair(password)).seed :
    method==='backup' ? (await backupKeyPair(file,password)).seed : phraseSeed(password);
  try {
    if(signal.aborted)return;
    if(base64.encode(ed25519.getPublicKey(seed))!==user.public_key)
      throw Error('This key belongs to a different identity. Use the key for '+user.name+'.');
    lockWallet();
    activeSeed=seed.slice();
  } finally {seed.fill(0);}

}

// Keep the unlocked key only in the current tab until logout or navigation.
let activeSeed;
export function lockWallet() {activeSeed?.fill(0); activeSeed=null;}
window.addEventListener('pagehide',lockWallet);
export const unlocked=()=>Boolean(activeSeed);
export const nodeRequest=(op,data={})=>sessionRequest('node/'+op,data);
async function connectNode(){
  const {challenge}=await nodeRequest('challenge');
  if(!/^[A-Za-z0-9_-]{32}$/.test(challenge)) throw Error('Invalid node challenge.');
  await nodeRequest('join',{signature:base64.encode(ed25519.sign(bytes(challenge),activeSeed))});
}
// A session has one pending registry challenge. Serialize requests across windows.
let approvalQueue=Promise.resolve();
export function approve(op,data,uid){
  const next=approvalQueue.then(()=>signAction(op,data,uid));
  approvalQueue=next.catch(()=>{});
  return next;
}
async function signAction(op,data,uid){
  if(!activeSeed) throw Error('Sign out and sign back in to unlock your wallet.');
  const {message}=await nodeRequest(op,data);
  const {action,claims}=JSON.parse(message);
  if(action!==op || claims.identity_id!==uid) throw Error('Approval mismatch.');
  return nodeRequest('sign',{signature:base64.encode(ed25519.sign(bytes(message),activeSeed))});
}
