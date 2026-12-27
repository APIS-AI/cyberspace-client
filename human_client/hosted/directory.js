export function mountDirectory(host,teleport) {
  const panel = document.createElement('section');
  panel.className = 'node-directory';
  panel.innerHTML = `<div class="network-art"><div>CYBERSPACE &nbsp; / &nbsp; EARLY RELEASE</div>
    <strong>Node directory</strong><span role="status">Checking registry…</span></div>
    <div class="node-tools"><input type="search" placeholder="Search nodes" aria-label="Search nodes">
    <button aria-pressed="false">Online only</button><button>Refresh</button></div>
    <div class="node-results" aria-live="polite"></div>`;
  host.replaceChildren(panel);
  const input = panel.querySelector('input');
  const [filter,refresh] = panel.querySelectorAll('button');
  const list = panel.querySelector('.node-results');
  const status = panel.querySelector('[role=status]');
  let items = null;
  function paint() {
    if (!items) return;
    const q = input.value.trim().toLowerCase();
    const visible = items.filter(node => (filter.getAttribute('aria-pressed')==='false'||node.online)
      && (node.display_name+' '+node.description).toLowerCase().includes(q));
    list.replaceChildren();
    if (!items.length) {
      list.innerHTML = '<strong>The first public node is coming.</strong><p>As operators register more nodes, you’ll see their names, access modes and online status here.</p>';
    } else if (!visible.length) list.textContent='No matches. Try another name or clear the filter.';
    for(const node of visible) {
      const row = document.createElement('article');
      const name = document.createElement('strong');
      name.textContent = node.display_name;
      const info = document.createElement('span');
      info.textContent = (node.online?'Online':'Offline')+' · '+(node.public_access_mode==='direct'?'Direct':'Relay only');
      if(node.online) info.className='online';
      const desc=document.createElement('p');
      const build=node.implementation;
      const software=build
        ? 'Self-reported · '+(build.kind==='official'?'Official':'Custom')+' · '+build.name+' '+build.version
        : 'Software not reported';
      desc.append(document.createTextNode(node.description || ''), document.createElement('br'), document.createTextNode(software));
      const jump=document.createElement('button');
      jump.className='node-jump';
      jump.type='button';
      jump.disabled=!node.can_teleport;
      jump.title=!node.online?'Node offline':!node.can_teleport?'Unavailable in this client':'Teleport to '+node.display_name;
      jump.setAttribute('aria-label','Teleport to '+node.display_name);
      jump.innerHTML='<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><ellipse cx="15" cy="12" rx="6" ry="10"/><path d="M3 12h13m-4-4 4 4-4 4M3 8h3M3 16h3"/></svg>';
      jump.onclick=async()=>{
        if(!teleport){
          location.assign('/app#teleport='+encodeURIComponent(node.node_id));
          return;
        }
        jump.disabled=true;
        status.textContent='Traveling to '+node.display_name+'…';
        try{
          await teleport(node);
          status.textContent='Arrived at '+node.display_name+' · Public';
        }catch(error){status.textContent=error.message;}
        finally{jump.disabled=false;}
      };
      row.append(name,info,jump,desc);
      list.append(row);
    }
  }
  async function load() {
    if(refresh.disabled) return;
    refresh.disabled=true;
    try {
      const result=await fetch('/api/nodes',{cache:'no-store'});
      if(!result.ok) throw Error();
      items=(await result.json()).items;
      status.textContent=items.length+' listed · '+items.filter(n=>n.online).length+' online';
      paint();
    } catch {
      status.textContent='Registry unavailable';
      items=null;
      list.textContent='Could not load nodes. Try refreshing in a moment.';
    } finally { refresh.disabled=false; }
  }
  filter.onclick=()=>{filter.setAttribute('aria-pressed',filter.getAttribute('aria-pressed')!=='true');paint()};
  input.oninput=paint;
  refresh.onclick=load;
  load();
  const timer=setInterval(()=>{if(!document.hidden) load()},60000);
  return {destroy:()=>clearInterval(timer)};
}
const target=document.getElementById('node-directory');
if(target) mountDirectory(target);
