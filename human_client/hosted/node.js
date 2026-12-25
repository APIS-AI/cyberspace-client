import { roleMembers } from '/desk/modules/roles.js';
import { joinRequests } from '/desk/modules/join-requests.js';
import { chatAlerts, mentioned, pollChat, unreadCount } from '/desk/modules/chat-alerts.js';
import { attachImage, showChatImage } from '/desk/modules/chat-images.js';
import { addPortrait, portraitButton } from '/desk/modules/names.js';
import {returnToLogin,approve,nodeRequest,unlocked,remembered,unlockSession,lockWallet} from './wallet.js';

// Display name of the node this hosted desk talks to. Set data-node-name on
// <body> (or window.CYBERSPACE_NODE_NAME) to match the node; defaults to "Node".
const NODE_NAME=((typeof document!=='undefined'&&document.body?.dataset?.nodeName)||globalThis.CYBERSPACE_NODE_NAME||'Node').trim()||'Node';

function el(tag,text,cls){
  const item=document.createElement(tag);
  if(text) item.textContent=text;
  if(cls) item.className=cls;
  return item;
}
function button(label,fn,cls='btn secondary small'){
  const b=el('button',label,cls);
  b.type='button';
  b.onclick=fn;
  return b;
}
function residentName(name,id){
  if(!id)return el('strong',name);
  const link=button(name,async()=>{
    const dialog=el('dialog',null,'resident-profile');
    const close=button('×',()=>dialog.close(),'profile-close');
    close.setAttribute('aria-label','Close profile');
    const heading=el('h2',name);
    const details=el('div','Loading profile…');
    details.setAttribute('aria-live','polite');
    dialog.setAttribute('aria-label','Resident profile');
    dialog.append(close,el('small','Resident profile'),heading,details);
    dialog.onclose=()=>dialog.remove();
    dialog.onclick=e=>{
      const r=dialog.getBoundingClientRect();
      if(e.target===dialog && (e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom))dialog.close();
    };
    document.body.append(dialog);
    dialog.showModal();
    try{
      const profile=await nodeRequest('profile',{identity_id:id});
      heading.textContent=profile.name;
      details.replaceChildren(el('strong',profile.kind==='agent'?'AI agent':'Human'));
      if(profile.portrait_url){
        const portrait=el('img');
        portrait.width=portrait.height=128;
        portrait.alt='';
        portrait.src=profile.portrait_url;
        details.prepend(portraitButton(portrait,profile.name));
      }
      if(profile.title)details.append(el('h3',profile.title));
      details.append(el('p',profile.description||'No bio yet.'));
      const info=el('dl');
      for(const [label,value] of [['Registered as',profile.registered],['Member since',profile.since],['Resident ID',id]]){
        if(value)info.append(el('dt',label),el('dd',value));
      }
      details.append(info);
    }catch(err){details.textContent=err.message;}
  },'resident-link');
  link.title='View profile for '+name;
  link.setAttribute('aria-haspopup','dialog');
  return link;
}
function field(label,type='text'){
  const input=el('input');
  input.type=type;
  input.placeholder=label;
  input.setAttribute('aria-label',label);
  return input;
}
function unlockButton(user,done){
  return button('Unlock wallet',()=>{
    const dialog=el('dialog',null,'wallet-unlock');
    dialog.setAttribute('aria-label','Unlock wallet');
    const form=el('form');
    form.method='dialog';
    const mode=el('select');
    mode.setAttribute('aria-label','Unlock method');
    if(remembered())mode.add(new Option('Saved device','device'));
    mode.add(new Option('Encrypted backup','backup'));
    mode.add(new Option('Recovery phrase','phrase'));
    const file=field('Encrypted backup','file');
    const secret=field('Password','password');
    secret.required=true;
    const error=el('small');
    error.setAttribute('role','alert');
    const submit=el('button','Unlock','btn primary');
    submit.type='submit';
    const cancel=button('Cancel',()=>dialog.close());
    const controller=new AbortController();
    mode.onchange=()=>{
      file.hidden=mode.value!=='backup';
      file.required=!file.hidden;
      file.value=secret.value=error.textContent='';
      secret.placeholder=mode.value==='phrase'?'17 recovery words':'Key password';
      secret.setAttribute('aria-label',secret.placeholder);
      secret.autocomplete=mode.value==='phrase'?'off':'current-password';
    };
    mode.onchange();
    form.append(el('h2','Unlock wallet'),el('p','Unlock '+user.name+' to sign changes in this tab. Your key stays in this browser.'),
      mode,file,secret,error,submit,cancel);
    dialog.append(form);
    document.body.append(dialog);
    const dismiss=()=>dialog.close();
    window.addEventListener('pagehide',dismiss);
    dialog.onclose=()=>{
      controller.abort();
      form.reset();
      window.removeEventListener('pagehide',dismiss);
      dialog.remove();
    };
    form.onsubmit=async event=>{
      event.preventDefault();
      if(submit.disabled)return;
      submit.disabled=mode.disabled=true;
      try{
        await unlockSession(user,mode.value,secret.value,file.files[0],controller.signal);
        if(!dialog.open)return;
        dialog.close();
        done();
      }catch(e){error.textContent=e.message;}
      finally{secret.value='';submit.disabled=mode.disabled=false;}
    };
    dialog.showModal();
    secret.focus();
  });
}
export function walletControl(user){
  const changed=()=>document.dispatchEvent(new Event('wallet-unlocked'));
  const unlock=unlockButton(user,changed);
  const control=button('',()=>{
    if(!unlocked())return unlock.click();
    lockWallet();
    changed();
  },'btn wallet-toggle');
  function sync(){
    const open=unlocked();
    control.dataset.open=String(open);
    control.title=open?'Wallet unlocked · Lock wallet':'Wallet locked · Unlock wallet';
    control.setAttribute('aria-label',open?'Lock wallet':'Unlock wallet');
    control.innerHTML='<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><rect x="5" y="10" width="14" height="11" rx="2"/><path d="'+(open?'M8 10V7a5 5 0 0 1 10 0':'M7 10V7a5 5 0 0 1 10 0v3')+'M12 15v2"/></svg>';
  }
  document.addEventListener('wallet-unlocked',sync);
  window.addEventListener('pageshow',sync);
  sync();
  return control;
}
export function identityControls(host,user){
  document.addEventListener("wallet-unlocked",()=>update());
  const choices=el('div',null,'appearance-options');
  const status=el('small');
  status.setAttribute('role','status');
  const refresh=button('Refresh',()=>update(),'btn ghost small');
  const header=el('div',null,'appearance-header');
  const unlock=unlockButton(user,()=>{
    document.dispatchEvent(new Event('wallet-unlocked'));
  });
  unlock.hidden=unlocked();
  header.append(el('strong','Public appearance'),unlock,refresh);
  host.replaceChildren(header,choices,status,el('small','Sign in as '+user.name+' even after switching surnames.'));
  let busy=false;
  function option(label,op,payload,title){
    const b=button(label,()=>update(op,payload));
    b.disabled=!unlocked();
    if(title)b.title=title;
    return b;
  }
  async function update(op,payload){
    if(busy)return;
    busy=true;
    choices.inert=true;
    refresh.disabled=true;
    status.textContent=op?'Saving…':'Checking your options…';
    try{
      if(op)await approve(op,payload,user.identity_id);
      const {names}=await nodeRequest('status');
      const logos=unlocked()?(await approve('badge.controlled',{},user.identity_id)).held:[];
      const surname=el('div',null,'appearance-row');
      surname.append(el('span','Surname'));
      for(const n of names){
        const name=user.name.split(' ')[0]+' '+n.last_name;
        surname.append(n.is_displayed?el('strong','✓ '+name):
          option('Display '+name,'custom_last_name.switch',{name:n.last_name}));
      }
      if(names.length>1)surname.append(el('small','You can switch once every 24 hours.'));
      const logo=el('div',null,'appearance-row');
      logo.append(el('span','Logo'));
      for(const item of logos){
        logo.append(option((item.wearing?'Remove ':'Wear ')+item.glyph,'badge.set_active',
          {badge_id:item.wearing?'':item.badge_id},item.display_name));
      }
      if(!logos.length)logo.append(el('small',unlocked()?'No logos granted yet.':'Unlock to view logos.'));
      unlock.hidden=unlocked();
      choices.replaceChildren(surname,logo);
      status.textContent=!unlocked()?'Unlock your wallet to change your appearance.':op?'Saved.':'';
      if(op)document.dispatchEvent(new Event('appearance-changed'));
    }catch(error){
      status.textContent=error.message.startsWith('last_name_switch_cooldown:')
        ? 'You can switch again on '+new Date(error.message.slice(26)).toLocaleString()
        : error.message;
    }finally{busy=false;choices.inert=false;refresh.disabled=false;}
  }
  return ()=>update();
}

function groups(host,user,refreshIdentity){
  const panel=el('section',null,'apis-panel');
  const content=el('div');
  const status=el('p','Checking registry…');
  status.setAttribute('role','status');
  panel.append(el('small','Network group'),el('h2',NODE_NAME),status,content);
  host.replaceChildren(panel);
  let busy=false;
  let inviteName='';
  let selectedRole='';
  const unlock=unlockButton(user,()=>document.dispatchEvent(new Event("wallet-unlocked")));
  async function update(op,args={}){
    if(busy)return;
    busy=true;
    content.inert=true;
    try {
      if(op){
        status.textContent='Applying change…';
        if(op==='govern') await nodeRequest(op);
        else await approve(op,args,user.identity_id);
      }
      if(op==='network_group.member.invite')inviteName='';
      const data=await nodeRequest('status',{include_roles:true});
      const portfolio=unlocked()?await approve('custom_last_name.controlled',{},user.identity_id):null;
      const logos=unlocked()?await approve('badge.controlled',{},user.identity_id):null;
      render(data,portfolio,logos);
      if(op) {
        panel.scrollTop=0;
        if(['custom_last_name.assign','custom_last_name.revoke','badge.grant','badge.revoke'].includes(op))refreshIdentity();
      }
      status.textContent=(op?'Saved. ':'')+(data.governing?'Governs '+NODE_NAME:data.group?'Network group registered':'Awaiting group registration');
    } catch(error){
      panel.scrollTop=0;
      status.textContent=error.message.startsWith('last_name_switch_cooldown:')
        ? 'You can switch again on '+new Date(error.message.slice(26)).toLocaleString()
        : error.message;
    }
    finally {busy=false;content.inert=false;}
  }
  function render(s,portfolio,logos){
    content.replaceChildren();
    const section=t=>content.append(el('h3',t));
    const note=t=>content.append(el('p',t));
    function action(label,op,data=()=>({})){
      const control=button(label,()=>update(op,data()));
      control.disabled=!unlocked() && op!=='govern';
      content.append(control);
      return control;
    }
    if(!unlocked() && !(s.owner && s.group)){
      note('Your wallet is locked. Unlock it to sign group changes.');
      content.append(unlock);
    }
    function assignment(card,n,title,choices,op,ids){
      if(!n.group_id && n.status==='active'){
        if(!choices.length) card.append(el('p','You need an active group you own before assigning this name.'));
        else {
          const picker=el('select');
          picker.setAttribute('aria-label','Group for '+title);
          picker.add(new Option('Choose a group you own',''));
          for(const group of choices) picker.add(new Option(group.display_name,group.group_id));
          const assign=button('Assign '+title+' to group',()=>{
            if(!picker.value || !confirm('Assign '+title+' to '+picker.selectedOptions[0].text+'? You cannot move it to another group here.')) return;
            update(op,{...ids,group_id:picker.value});
          });
          assign.disabled=true;
          picker.onchange=()=>{assign.disabled=!picker.value;};
          card.append(picker,assign);
        }
      }
    }
    if(logos){
      section('Logos you control');
      if(!logos.items.length) note('No logos issued to this account.');
      for(const logo of logos.items){
        const card=el('article',null,'surname-card logo-card');
        const used=logo.members.filter(m=>m.granted).length;
        card.append(el('strong',logo.glyph+'  '+logo.display_name),
          el('p',logo.group_id?'Assigned to '+(logo.group_name||logo.group_id):'Unassigned'),
          el('small',used+'/'+logo.max_bearers+' slots · No expiration · '+logo.status));
        assignment(card,logo,logo.glyph,logos.groups,'badge.attach',{badge_id:logo.badge_id});
        for(const member of logo.members){
          const row=el('div',null,'apis-member');
          const b=button((member.granted?'Revoke ':'Grant ')+logo.glyph,()=>{
            if(member.granted&&!confirm('Revoke '+logo.glyph+' from '+member.name+'?'))return;
            update(member.granted?'badge.revoke':'badge.grant',{badge_id:logo.badge_id,member:member.identity_id});
          });
          b.disabled=!member.granted && (logo.status!=='active'||used>=logo.max_bearers);
          row.append(el('span',member.name+(member.identity_id===user.identity_id?' · You':'')),b);
          card.append(row);
        }
        content.append(card);
      }
    }
    section('Names you control');
    if(!portfolio) note('Unlock your wallet by signing in again to see your names.');
    else if(!portfolio.items.length) note('No surnames issued to this account.');
    else for(const n of portfolio.items){
      const card=el('article',null,'surname-card');
      card.append(el('strong',n.last_name),el('p',n.group_id?'Assigned to '+(n.group_name||n.group_id):'Unassigned'));
      card.append(el('small',n.usage+' slots · '+(n.term_ends_at?'Expires '+n.term_ends_at.slice(0,10):'No expiration')+' · '+n.status));
      if(!n.group_id && n.status==='active'){
        if(!portfolio.groups.length) card.append(el('p','You need an active group you own before assigning this name.'));
        else {
          const picker=el('select');
          picker.setAttribute('aria-label','Group for '+n.last_name);
          picker.add(new Option('Choose a group you own',''));
          for(const group of portfolio.groups) picker.add(new Option(group.display_name,group.group_id));
          const assign=button('Assign '+n.last_name+' to group',()=>{
            if(!picker.value || !confirm('Assign '+n.last_name+' to '+picker.selectedOptions[0].text+'? You cannot move it to another group here.')) return;
            update('custom_last_name.attach',{name_id:n.name_id,group_id:picker.value});
          });
          assign.disabled=true;
          picker.onchange=()=>{assign.disabled=!picker.value;};
          card.append(picker,assign);
        }
      }
      content.append(card);
    }
    if(s.group){
      section('Roles');
      const roles=s.roles||[];
      if(!roles.length)note('No APIS roles found.');
      else {
        const pick=el('select'), details=el('div');
        pick.setAttribute('aria-label','Roles');
        for(const role of roles)pick.add(new Option(role.display_name,role.role_id));
        if(roles.some(r=>r.role_id===selectedRole))pick.value=selectedRole;
        function showRole(){
          selectedRole=pick.value;
          const role=roles.find(r=>r.role_id===selectedRole);
          details.replaceChildren(el('p',(role.permissions||[]).join(' · ')||'No assigned permissions'));
          if(s.owner)roleMembers(details,role,s.members,{
            busy:!unlocked(),
            change:(action,member_identity_id)=>update('network_group.role.'+action,{
              member_identity_id,role_id:role.role_id
            })
          });
        }
        pick.onchange=showRole;
        content.append(pick,details);
        showRole();
      }
    }
    if(s.owner){
      section('Node owner');
      if(s.registered) note('✓ '+NODE_NAME+' registered');
      else action('Register '+NODE_NAME,'node.register');
      if(!s.group) action('Create public APIS group','network_group.register');
      else if(!s.governing) action('Make APIS the governing group','govern');
      if(s.group){
        section('APIS surname');
        if(!s.surname) note('APIS has no surname attached. Assign a name from the list above before granting slots.');
        else {
          note(s.surname.usage+' slots used · '+(s.surname.term_ends_at?.slice(0,10)||'No expiration'));
          note('Grant a slot to yourself or another member. Each person chooses whether to display APIS.');
          const members=new Map(s.members.filter(m=>m.membership_state==='active').map(m=>[m.identity_id,m.display_name]));
          for(const id of s.bearers) if(!members.has(id)) members.set(id,id);
          for(const [id,name] of members){
            const granted=s.bearers.includes(id);
            const row=el('div',null,'apis-member');
            row.append(el('span',name+(id===user.identity_id?' · You':'')));
            const b=button(granted?'Revoke APIS':'Grant APIS',()=>{
              if(granted && !confirm('Revoke the APIS surname from '+name+'?'))return;
              update(granted?'custom_last_name.revoke':'custom_last_name.assign',{member:id});
            });
            b.disabled=!unlocked() || (!granted && (s.surname.status!=='active'||s.surname.active_slots>=s.surname.max_bearers));
            row.append(b);
            content.append(row);
          }
        }
        section('Members');
        for(const m of s.members) note(m.display_name+' · '+m.membership_state);
        const name=field('Full registered name');
        name.value=inviteName;
        name.oninput=()=>{inviteName=name.value;};
        content.append(name);
        if(!unlocked()){
          note('Unlock your wallet to invite a member.');
          content.append(unlock);
        }
        action('Invite','network_group.member.invite',()=>({name:name.value}));
      }
    } else if(s.membership==='invited') action('Accept APIS invitation','network_group.invitation.accept');
    else note(s.membership==='active'?'You are a member.':'Membership is by invitation.');
  }
  panel.append(button('Refresh',()=>update(),'btn ghost small'));
  const onUnlock=()=>update();
  document.addEventListener('wallet-unlocked',onUnlock);
  update();
  return {destroy(){document.removeEventListener('wallet-unlocked',onUnlock);}};
}

function registerNodeViews(wm){
  const panels=[
    ['plugins','Plugins','core','Plugins advertised by '+NODE_NAME,'No plugins are available to this account.'],
    ['parcel','Parcel settings','world','Public parcel boundaries and privacy','No parcel information available.'],
    ['inventory','Inventory','world','Objects in your inventory','Your inventory is empty.'],
    ['artifacts','Artifacts','world','Artifacts visible to you in Public','No visible artifacts in Public.'],
    ['things','Things','world','Objects placed in Public','No objects in Public.'],
    ['hear','Hearing','world','Speech ranges and node limits',''],
    ['friends','Friends','social','Friends and online status','Your friends list is empty.'],
    ['mail','Mail','social','Pending requests on this node','No pending node requests.'],
    ['trust','Trusted nodes','social','Destination configured for this hosted client','No destination configured.']
  ];
  for(const [id,title,category,description,empty] of panels){
    wm.register({id,title,category,description,mount(host){
      const root=el('section',null,'apis-panel node-view');
      const results=el('div');
      results.setAttribute('aria-live','polite');
      const refresh=button('Refresh',load);
      root.append(el('small',NODE_NAME+' · Read only'),el('h3',description),refresh);
      if(id==='trust')root.append(button('Open directory',()=>wm.openPanel('place')));
      if(id==='mail')root.append(button('APIS membership',()=>wm.openPanel('groups')));
      if(id==='friends')root.append(button('Search residents',()=>wm.openPanel('search')));
      root.append(results);
      host.replaceChildren(root);
      function row(name,text){
        const box=el('div',null,'node-record');
        box.append(el('strong',name));
        if(text)box.append(el('p',text));
        results.append(box);
      }
      async function load(){
        refresh.disabled=true;
        results.textContent='Loading…';
        try{
          const data=await nodeRequest('panel',{view:id});
          results.replaceChildren();
          if(id==='hear'){
            row('Whisper',data.ranges.whisper_meters+' m');
            row('Say',data.ranges.say_meters+' m');
            row('Shout','Parcels accepting outside chat');
            row('Node limits',data.max_chars+' characters per message · '+data.max_per_minute+' messages per minute');
            return;
          }
          if(!data.items.length)results.textContent=empty;
          for(const item of data.items){
            const name=item.authoritative_display_name||item.display_name||item.title||item.sender_display_name||title;
            let detail=item.object_kind||item.artifact_kind||item.plugin_type||'';
            if(id==='friends')detail=item.online?'Online':'Offline';
            if(id==='mail')detail=item.request_kind+' · '+item.request_state;
            if(id==='trust')detail=item.status+' · '+(item.listed?'Listed':'Unlisted')+' · '+item.node_id;
            if(id==='parcel'){
              detail=item.privacy_mode;
              if([item.min_x,item.min_y,item.max_x,item.max_y].every(Number.isFinite))
                detail+=' · '+(item.max_x-item.min_x)+' × '+(item.max_y-item.min_y)+' m';
            }
            row(name,detail);
          }
        }catch(err){results.textContent=err.message;}
        finally{refresh.disabled=false;}
      }
      load();
    }});
  }
}

export function mountNode(wm,user,refreshIdentity){
  registerNodeViews(wm);
  const place=document.getElementById('topbar-place');
  const leave=document.getElementById('btn-leave');
  leave.before(button('Groups',()=>wm.openPanel('groups')));
  wm.register({id:'groups',title:'Groups',category:'social',
    description:'APIS membership, roles, logos and surnames.',mount:host=>groups(host,user,refreshIdentity)});
  const roster=el('div',null,'apis-panel people-panel');
  const notice=el('div',null,'mod-notice'), list=el('div');
  notice.setAttribute('role','status');
  roster.append(notice,list);
  const moderation=el('div',null,'apis-panel people-panel moderation-panel');
  const summary=el('p','Checking Public permissions…');
  const modList=el('div'),modNotice=el('div',null,'mod-notice');
  modNotice.setAttribute('role','status');
  const openChat=button('Open Public chat',()=>wm.openPanel('chat'));
  const recent=el('section',null,'mod-recent');
  recent.hidden=true;
  moderation.append(el('h3','Public · '+NODE_NAME),summary,openChat,modNotice,recent,modList);
  wm.register({id:'moderation',title:'Moderation',category:'social',
    description:'Manage Public chat, residents and active restrictions.',
    mount(host){
      const queue=joinRequests({
        load:async()=> (await nodeRequest('join_requests')).items,
        decide:(join_request_id,action)=>nodeRequest('join_requests',{join_request_id,action}),
        canDeny:()=>canDeny,
        showProfile:id=>residentName(id,id).click(),
        changed:()=>read(),
      });
      summary.before(queue.section);
      host.replaceChildren(moderation);
      return {destroy(){queue.destroy();queue.section.remove();}};
    }});
  let canDeny=false;
  let modBusy=false,previous='';
  const verbs={mute:'Mute',unmute:'Unmute',freeze:'Freeze',unfreeze:'Unfreeze',kick:'Kick',ban:'Ban',unban:'Unban'};
  const tips={mute:'Stop public chat',unmute:'Restore public chat',freeze:'Stop movement in Public',unfreeze:'Restore movement',kick:'Remove from Public once',ban:'Remove and block reentry',unban:'Allow reentry'};
  async function moderate(person,action){
    if(modBusy)return;
    const name=person.name;
    if((action==='kick'||action==='ban')&&!confirm(verbs[action]+' '+name+' from Public?\n\n'+
      (action==='ban'?'They cannot rejoin until unbanned.':'They can rejoin immediately.')+'\nID '+person.identity_id))return;
    modBusy=true;list.inert=modList.inert=true;
    modNotice.textContent=notice.textContent='Updating '+name+'…';
    try{
      await nodeRequest('moderate',{action,identity_id:person.identity_id,participant_id:person.participant_id});
      modNotice.textContent=notice.textContent=verbs[action]+' applied to '+name+'.';
    }catch(err){modNotice.textContent=notice.textContent=err.message;}
    finally{modBusy=false;list.inert=modList.inert=false;await read();}
  }
  function renderPeople(rows,powers){
    canDeny=powers.includes('kick');
    const key=JSON.stringify([rows,powers]);
    if(key===previous)return;
    previous=key;
    const targets=rows.filter(person=>person.identity_id);
    const restricted=targets.filter(person=>person.restrictions.length);
    summary.textContent=powers.length
      ? (restricted.length+' residents with active restrictions.'+(powers.includes('mute')?' Use × to the left of a message in Public chat to delete it.':''))
      : 'You do not have resident moderation controls in Public.';
    renderRows(list,rows,powers);
    renderRows(modList,targets,powers);
    if(powers.length && !targets.length)modList.append(el('p','No other residents to moderate.'));
  }
  function renderRows(container,rows,powers){
    container.replaceChildren();
    let absent=false;
    for(const person of rows){
      if(person.absent&&!absent){container.append(el('h3','Restricted · Away'));absent=true;}
      const row=el('div',null,'person-line');
      const name=residentName(person.name,person.profile_id||person.identity_id);
      if(container===list)addPortrait(name,person.portrait_url);
      row.append(name);
      if(person.identity_id){
        const actions=el('div',null,'mod-actions');
        for(const key of powers){
          const restricted=person.restrictions.includes(key);
          if(person.absent&&!restricted)continue;
          const action=restricted?'un'+key:key;
          const b=button(verbs[action],()=>moderate(person,action),'mod-action '+(restricted?'restore':key));
          b.setAttribute('aria-label',verbs[action]+' '+person.name);
          b.title=tips[action]+' · '+person.name;
          actions.append(b);
        }
        row.append(actions);
      }
      container.append(row);
    }
  }
  wm.register({id:'people',title:'People on '+NODE_NAME,category:'core',defaultOpen:true,mount(host){host.replaceChildren(roster)}});
  const panel=el('section',null,'public-chat');
  const feed=el('div',null,'public-feed');
  feed.setAttribute('role','log');
  const compose=el('form'), input=field('Say something in Public');
  input.maxLength=512;
  input.required=false;
  const send=el('button','Send','btn secondary small');
  const status=el('small','Connecting…');
  const error=el('span');
  const rejoin=button('Rejoin Public',async()=>{
    rejoin.disabled=true;
    try{await nodeRequest('rejoin');error.textContent='';await read();}
    catch(e){error.textContent=e.message==='room_policy_denied:join'?'You are banned from Public.':e.message;}
    finally{rejoin.disabled=false;}
  });
  rejoin.hidden=true;
  compose.append(input,send);
  const attachment=attachImage(compose,input,nodeRequest,()=>{
    last='';
    feed.replaceChildren();
    recent.replaceChildren();
    read();
  },user.identity_id);
  panel.append(status,feed,error,rejoin,chatAlerts(feed),compose);
  let chatName=user.name;
  if(wm.paintDock)window.addEventListener('chat-unread',wm.paintDock);
  wm.register({id:'chat',title:'Public · '+NODE_NAME,category:'core',defaultOpen:true,badge:unreadCount,
    mount(host){host.replaceChildren(panel);requestAnimationFrame(()=>feed.scrollTop=feed.scrollHeight)}});
  const pendingDeletes=new Set();
  function messageRow(m,inModeration,canDelete){
    const row=el('p');
    if(m.profile_id!==user.identity_id && mentioned(m.body,chatName,user.name)){
      row.style.boxShadow='inset 3px 0 #f4bf60';
    }
    if(canDelete && m.message_id){
      row.dataset.messageId=m.message_id;
      const label='Delete message from '+m.sender_display_name;
      const remove=button(inModeration?'Delete':'×',async()=>{
        if(pendingDeletes.has(m.message_id)||!confirm(label+' from Public?\n\n'+m.body+'\n\nThis cannot be undone.'))return;
        pendingDeletes.add(m.message_id);
        remove.disabled=true;
        try{
          await nodeRequest('moderate',{action:'delete_message',message_id:m.message_id});
          for(const container of [feed,recent]){
            for(const item of container.querySelectorAll('[data-message-id]')){
              if(item.dataset.messageId===m.message_id)item.remove();
            }
          }
          modNotice.textContent='Message deleted.';
          error.textContent='';
          await read();
        }catch(err){error.textContent=modNotice.textContent=err.message;}
        finally{pendingDeletes.delete(m.message_id);remove.disabled=false;}
      },'delete-message');
      remove.setAttribute('aria-label',label);
      remove.title=label;
      row.append(remove);
    }
    row.append(residentName(m.sender_display_name,m.profile_id),el('span',m.body));
    if(attachment.visible)showChatImage(row,m,args=>nodeRequest('image',args),attachment.report);
    return row;
  }
  const ended = new Set(['login_expired','login_not_usable','unknown_login_id',
    'authentication_required','stale_connection_generation','disconnected',
    'Sign in again.','Sign in to join Public.']);
  let reading=false,last='',online,missingPresence=0,leaving=false;
  let policyDue = Date.now() + 15000;
  window.addEventListener('pagehide',()=>{online?.close();online=null;});
  window.addEventListener('pageshow',()=>read());
  async function read(){
    if(leaving||reading||document.hidden)return;
    reading=true;
    try{
      if(Date.now() >= policyDue){
        policyDue = Date.now() + 15000;
        try{attachment.updatePolicy(await nodeRequest('chat_policy',{}));}catch{}
      }
      const {messages,people,display,rows,powers,removed}=await nodeRequest('read',{chat_images:attachment.visible});
      missingPresence=0;
      rejoin.hidden=!removed;
      compose.style.display=removed?'none':'';
      if(removed){
        status.textContent='You were removed from Public.';
        place.textContent='Testnet · '+NODE_NAME;
        renderPeople([],[]);recent.hidden=true;recent.replaceChildren();feed.replaceChildren();last='';
        return;
      }
      if(!online || online.readyState===EventSource.CLOSED)
        online=new EventSource('/app/node/online');
      if(display){
        document.getElementById('resident-name').textContent=display;
        const who=document.getElementById('topbar-who');
        if(who)who.textContent='Signed in as '+display+(display===user.name?'':' · Registered as '+user.name);
      }
      place.textContent='Testnet · '+NODE_NAME+' · Public';
      status.textContent='●  LIVE   /   '+people.length+' on node   /   Public chat is logged';
      const isMe=person=>(person.profile_id||person.identity_id)===user.identity_id;
      const me=rows.find(isMe);
      const first={...me,name:display||me?.name||user.name,profile_id:user.identity_id,identity_id:null};
      renderPeople([first,...rows.filter(person=>!isMe(person))],powers);
      const canDelete=powers.includes('mute');
      chatName=display||user.name;
      pollChat(messages,'Public',user.identity_id,chatName,user.name);
      const next=JSON.stringify([canDelete,messages]);
      if(next!==last){
        const scroll=!last || feed.scrollHeight-feed.scrollTop-feed.clientHeight<60;
        feed.replaceChildren(...messages.map(m=>messageRow(m,false,canDelete)));
        recent.hidden=!canDelete;
        recent.replaceChildren();
        if(canDelete){
          const history=el('div',null,'mod-history');
          history.append(...messages.filter(m=>m.message_id).reverse().map(m=>messageRow(m,true,canDelete)));
          if(!history.childElementCount)history.append(el('p','No recent messages.'));
          recent.append(el('h3','Recent messages'),history,el('h3','Residents'));
        }
        if(!messages.length) feed.append(el('p','Welcome to Public. Start the conversation.'));
        if(scroll)feed.scrollTop=feed.scrollHeight;
        last=next;
      }
    } catch(e){
      // The bridge already retries a lost presence lease. Allow one more
      // poll after wake-up before treating a repeated failure as terminal.
      missingPresence = e.message==='node_presence_not_confirmed' ? missingPresence+1 : 0;
      if(e.status===401 || ended.has(e.message) || missingPresence>=2){
        leaving=true;
        online?.close();
        place.textContent='Returning to sign in…';
        compose.style.display='none';
        await returnToLogin(user);
        return;
      }
      place.textContent=NODE_NAME+' · Reconnecting…';
      status.textContent='Connection interrupted. Retrying…';
    } finally{reading=false;}
  }
  compose.onsubmit=async e=>{
    e.preventDefault();
    const image_base64=attachment.data;
    if(send.disabled||attachment.loading||(!input.value.trim()&&!image_base64))return;
    send.disabled=true;
    try{
      await nodeRequest('say',{body:input.value.trim(),image_base64});
      attachment.clear();
      input.value='';error.textContent='';
      await read();
      feed.scrollTop=feed.scrollHeight;
    }catch(e){error.textContent=e.message==='room_policy_denied:speak'?'You are muted in Public.':e.message;}
    finally{send.disabled=false;input.focus();}
  };
  read();
  document.addEventListener('appearance-changed',read);
  setInterval(read,4000);
  document.addEventListener('visibilitychange',read);
}
