import {mountNode,identityControls,walletControl} from './node.js';
import * as wm from '../web_v2/wm.js';
import {mountDirectory} from './directory.js';
import {returnToLogin, sessionRequest, available, nodeRequest} from './wallet.js';

const get = id => document.getElementById(id);
export async function openStudio(resident) {
  await import('../web_v2/studio/main.js');
  const {enterDesk} = await import('../web_v2/app.js');
  const session = {identity_id:resident.identity_id,display_name:resident.name,identity_kind:'human',authority_flags:[]};
  const account = get('resident');
  const offline = 'No node connected. Chat and travel will be available after joining a node.';
  const live=document.body.hasAttribute("data-node");
  const refreshIdentity=live?identityControls(get('wearing'),resident):()=>{};
  async function travel(node){
    if(!live) throw Error(offline);
    const result=await nodeRequest('teleport',{node_id:node.node_id});
    wm.openPanel('chat');
    get('topbar-place').textContent=result.name+' · Public';
    document.dispatchEvent(new Event('appearance-changed'));
  }
  await enterDesk({session,registryOnly:true},ctx=>{
    ctx.state.placeError=offline;
    get("desktop").addEventListener("submit",event=>{
      if (event.target.closest("[data-panel=search]") && event.target.contains(document.activeElement)) document.activeElement.blur();
    },true);
    ctx.supportsAction=name=>available.has(name);
    ctx.teleportToNode=travel;
    get('topbar-place').textContent='Testnet · Registry only';
    const logout=get('logout');
    get('btn-leave').onclick=()=>logout.click();
    const identity=document.createElement('button');
    identity.className='btn ghost small';
    identity.textContent='Account';
    identity.onclick=()=>{wm.openPanel('rooms');refreshIdentity();};
    get('btn-leave').before(walletControl(resident),identity);
    const search=document.createElement('button');
    search.className='btn secondary small';
    search.textContent='Search';
    search.onclick=()=>wm.openPanel('search');
    get('btn-launcher').before(search);
    wm.register({id:'place',title:'Registered nodes',category:'core',defaultOpen:true,
      description:'Public destinations listed on the testnet registry.',mount:host=>mountDirectory(host,travel)});
    wm.register({id:'rooms',title:'My identity',category:'core',defaultOpen:true,
      description:'Choose your displayed surname and logo, or view your wallet address.',
      mount(host){host.append(account);refreshIdentity();return {destroy(){get('gate').append(account)}}}});
    if(!live) for(const [id,title,category] of [
      ['people','People nearby','core'],['plugins','Plugins','core'],['parcel','Parcel settings','world'],
      ['inventory','Inventory','world'],['artifacts','Artifacts','world'],['things','Things','world'],
      ['hear','Hearing','world'],['friends','Friends','social'],['mail','Mail','social'],
      ['groups','Groups','social'],['moderation','Moderation','social'],
      ['trust','Trusted nodes','social']]) {
      wm.register({id,title,category,description:'Requires a node connection.',mount(host){
        const note=document.createElement('p');
        note.textContent=title+' requires a node connection. Browse the registered nodes or search the registry while you wait.';
        const button=document.createElement('button');
        button.textContent='View directory';
        button.onclick=()=>wm.openPanel('place');
        host.append(note,button);
      }});
    }
    wm.register({id:'you',title:'My profile',category:'social',description:'View your verified identity.',mount(host){
      const button=document.createElement('button');
      button.textContent='Open my identity';
      button.onclick=identity.onclick;
      host.append(button);
    }});
    if(live) mountNode(wm,resident,refreshIdentity);
  });
  const destination=new URLSearchParams(location.hash.slice(1)).get('teleport');
  if(destination){
    history.replaceState(null,'','/app');
    if(live && confirm('Travel to node ' + destination + '?')){
      try{await travel({node_id:destination});}
      catch(error){wm.openPanel('place');get('device-message').textContent=error.message;wm.openPanel('rooms');}
    }
  }
  let checking=false;
  async function checkSession(){
    if(document.hidden || checking) return;
    checking=true;
    try {
      const current=await sessionRequest('session');
      if(!current) returnToLogin();
      else if(current.identity_id!==resident.identity_id) location.replace('/app');
      else if(!live) get('topbar-place').textContent='Testnet · Registry only';
    } catch { get('topbar-place').textContent='Registry unavailable'; }
    finally {checking=false;}
  }
  document.addEventListener('visibilitychange',checkSession);
  setInterval(checkSession,60000);
}
