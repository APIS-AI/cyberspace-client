import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {createHash} from 'node:crypto';
import {mkdirSync} from 'node:fs';
import {readFileSync, writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
const root = fileURLToPath(new URL('.', import.meta.url));
const source = resolve(root, '../web_v2') + '/';
const output = resolve(process.argv[2] || resolve(root, 'dist'));
const deps = resolve(process.argv[3] || root);
const {build} = createRequire(resolve(deps, 'package.json'))('esbuild');
mkdirSync(resolve(output, 'assets'), {recursive:true});
const write = (name, data) => writeFileSync(resolve(output, name), data);
write('assets/directory.css', readFileSync(resolve(root, 'directory.css')));

const read = name => readFileSync(source + name, 'utf8');
const html = read('index.html');
const gate = html.slice(html.indexOf('<div id="gate"'),html.indexOf('</main>'));
if (!gate.includes('backup-enter-btn')) throw Error('Studio markup changed');
const desk = html.slice(html.indexOf('<div id="desk"'),html.lastIndexOf('<script'))
  .replace('<div id="desk"', '<div id="desk" data-hosted')
  .replace('>Leave</button>', '>Sign out</button>');
if (!desk.includes('id="desktop"')) throw Error('Missing V3 desktop');
const optIn = id => `<label class="checkbox-row"><input id="remember-${id}" type="checkbox" autocomplete="off"><span>Remember this device<small class="field-hint">Save an encrypted sign-in key in this browser. Use only on a private device.</small></span></label>`;
const forget = '<button class="btn link-btn forget-device hidden" type="button">Forget this device</button>';
write('studio.html', `<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Cyberspace · Testnet human client</title><link rel="icon" href="/assets/mark.svg">
{% include "share.html" %}
<link rel="stylesheet" href="/assets/directory.css?v=2"><link rel="stylesheet" href="/assets/studio.css?v=19"><script type="module" src="/assets/studio.js?v=21"></script></head><body{% if node_enabled %} data-node{% endif %}>
${gate.replace('<p class="eyebrow">Cyberspace</p>', '<p class="eyebrow">Early release · Testnet</p>')
 .replace('Phrase or Solana secret key','Your 17 recovery words')
.replace('Recovery phrase or wallet secret','Recovery phrase')
.replace('Paste your recovery phrase or Solana private key','Enter your 17 recovery words')
.replace('Import &amp; Enter Cyberspace','Sign in')
.replace('Restore &amp; Enter Cyberspace','Sign in')
.replace('<button id="create-submit-btn"',optIn('create')+'<button id="create-submit-btn"')
.replace('<button id="import-submit-btn"',optIn('import')+'<button id="import-submit-btn"')
.replace('<button id="secret-submit-btn"',optIn('secret')+`<div id="device-setup" class="stack hidden">
  <label class="field">Device password<input type="password" autocomplete="new-password" minlength="8" id="save-password" placeholder="At least 8 characters"></label>
  <label class="field">Confirm device password<input type="password" autocomplete="new-password" id="save-confirm"></label>
</div><button id="secret-submit-btn"`)
.replace('<div class="method-grid"',`<form id="device-login" class="stack hidden" method="dialog">
  <label class="field">Password<input id="device-password" type="password" autocomplete="current-password" required placeholder="Unlock your saved identity"></label>
  <button class="btn primary full-width" type="submit">Sign in</button>
  <button type="button" id="use-backup" class="btn ghost">Use a backup or recovery phrase</button>
  ${forget}
</form><button id="use-device" type="button" class="btn ghost hidden">Use saved identity</button><div class="method-grid"`)
.replace('<button id="backup-download-btn"', '<p class="muted" id="device-backup" role="status"></p><button id="backup-download-btn"')
.replace('<div id="view-auth"', `<section class="stack hidden" id="resident" aria-live="polite">
  <div class="identity-pill"><span class="identity-avatar" id="initial"></span><div class="identity-meta">
  <strong id="resident-name"></strong><span class="muted">Verified human resident</span></div></div>
  {% if node_enabled %}<section id="wearing" aria-label="Public appearance"></section>{% endif %}
  <label class="field">Resident ID<code id="resident-id"></code></label>
  <label class="field">Identity wallet address<code id="resident-address"></code></label>
  {% if not node_enabled %}<p class="muted">You can explore the sample world while signed in.</p>{% endif %}
  <a class="btn primary" href="/explore">Explore the demo</a><button type="button" class="btn ghost" id="logout">Sign out</button><p id="device-message" class="muted" role="status"></p>${forget}
</section><div id="view-auth"`)
.replace('aria-labelledby="tab-create">','aria-labelledby="tab-create" method="dialog">')
.replace('Protects your private keys on this device (min. 8 characters).','Encrypts your download. Use at least 8 characters.')
.replace('It stays on this device — save it somewhere safe before entering.', 'Keep it private. Save it before closing this tab. There is no server copy.')
.replace(/<footer class="gate-footer">[\s\S]*?<\/footer>/, '<footer class="gate-footer"><a href="/">Home</a><a href="https://github.com/APIS-AI">GitHub</a>{% if invite %}<a href="{{ invite }}">Discord</a>{% endif %}</footer>')}
</main></div>
${desk}</body></html>`);
write('assets/studio.css',read('v2.css')+read('studio/studio.css')+readFileSync(resolve(root,'desk.css'),'utf8')+`
#view-returning,[data-signin-method=browser],#signin-browser-form,#signin-secret-form label:has(#secret-password){display:none!important}
#panel-signin .method-grid {grid-template-columns:repeat(2,minmax(0,1fr))}
#panel-signin.saved > :not(#device-login) {display:none!important}
.checkbox-row .field-hint {display:block; margin-top:3px}
#device-message:empty,#device-backup:empty {display:none}
#resident code {overflow-wrap:anywhere;font-size:.93rem;color:var(--muted);user-select:all}
#resident a{text-decoration:none;text-align:center}
#tab-signin {order:-1}
#panel-signin input[type=file]{font-size:.9rem;max-width:100%}
#panel-signin .method-card[aria-pressed=true]{border-color:var(--accent);background:#32284a}
.gate {align-items:safe center;overflow-y:auto}
.gate-shell {margin-block:auto}
.gate-sky {position:fixed}
.gate-footer {display:flex;gap:20px;justify-content:center}
#backup-phrase {overflow-wrap:anywhere}
#backup-download-btn{white-space:nowrap}
@media(max-width:760px){.gate-shell{width:100%}.gate-card{background:#101422f7}.gate-sky{right:0}}
`);
await build({absWorkingDir:root,nodePaths:[resolve(deps,'node_modules')],entryPoints:['main.js'],bundle:true,minify:true,format:'esm',target:'es2022',outfile:resolve(output,'assets/studio.js'),
 plugins:[{name:'website-api',setup(b){b.onResolve({filter:/^(?:\/v2|\.\.)\/api\.js$/},()=>({path:resolve(root,'wallet.js')}));
   b.onResolve({filter:/^\/v2\//},args=>({path:resolve(source,args.path.slice(4))}));
   b.onResolve({filter:/^\/desk\//},args=>({path:resolve(source,'../web',args.path.slice(6))}));}}]});
const libs=['@scure/base','@noble/curves','@noble/hashes'];
write('assets/studio-licenses.txt',libs.map(lib=>lib+'\n'+readFileSync(resolve(deps,'node_modules',lib,'LICENSE'),'utf8')).join('\n'));

const digest = name => createHash('sha256').update(readFileSync(resolve(output, name))).digest('hex');
const assets = ['assets/studio.js','assets/studio.css','assets/directory.css'];
const template = readFileSync(resolve(output,'studio.html'), 'utf8');
write('studio.html', template.replace(/(assets\/(?:studio\.js|studio\.css|directory\.css))\?v=\d+/g,
  (_, name) => name + '?v=' + digest(name).slice(0,16)));
write('studio-manifest.json', JSON.stringify(Object.fromEntries(
  [...assets,'studio.html','assets/studio-licenses.txt'].map(name => [name,digest(name)])), null, 2)+'\n');
