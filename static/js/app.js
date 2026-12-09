const $=id=>document.getElementById(id);
const ic=n=>'<svg class="ic"><use href="#i-'+n+'"/></svg>';
function storageGet(key){try{return localStorage.getItem(key)}catch(e){return null}}
function storageSet(key,value){try{localStorage.setItem(key,value);return true}catch(e){return false}}
function storageRemove(key){try{localStorage.removeItem(key);return true}catch(e){return false}}
function readStoredJSON(key,fallback,valid){try{const raw=storageGet(key);if(raw===null)return fallback;const value=JSON.parse(raw);if(valid(value))return value}catch(e){}storageRemove(key);return fallback}
let token=storageGet('nx_token')||'',me=readStoredJSON('nx_user',null,v=>v===null||(v!==null&&typeof v==='object'&&!Array.isArray(v))),myProf=null,selected=null,register=false,lastId=-1,timer=null,tick=0,users=[],usersSig='',busy=false,curProf=null,tt=null,tab='chats',chats=[],chatsSig='';
let messageLoadSeq=0,messageLoadBusy=false,messageLoadQueued=false,messageLoadQueuedSilent=true,usersLoadBusy=false,chatsLoadBusy=false,replyingTo=null;
let notificationCursor=0,notificationBusy=false;
const notificationsEnabled=()=>storageGet('zero_notifications')==='1';
async function initNotifications(){
  try{const d=await api('/api/notifications');notificationCursor=Number(d.cursor||0)}catch(e){}
}
async function pollNotifications(){
  if(notificationBusy||!notificationsEnabled()||!token)return;
  notificationBusy=true;
  try{
    const d=await api('/api/notifications?after='+notificationCursor);
    notificationCursor=Math.max(notificationCursor,Number(d.cursor||notificationCursor));
    for(const n of (d.notifications||[])){
      if(selected&&Number(selected.id)===Number(n.sender_id))continue;
      const title=n.display_name||n.username||'Новое сообщение';
      const body=n.body||((n.kind==='image')?'📷 Фото':(n.kind==='audio')?'🎙 Голосовое сообщение':(n.kind==='video')?'🎬 Видео':'📎 Файл');
      if('Notification'in window&&Notification.permission==='granted'){
        const note=new Notification(title,{body,tag:'zero-'+n.id,icon:'/favicon.ico'});
        note.onclick=()=>{window.focus();const u=users.find(x=>Number(x.id)===Number(n.sender_id));if(u)openUser(u);note.close()};
      }
      if(document.hidden)toast('Новое сообщение от '+title);
    }
  }catch(e){}finally{notificationBusy=false}
}
const contactPrefs=readStoredJSON('zero_contact_prefs',{},v=>v!==null&&typeof v==='object'&&!Array.isArray(v));
const hiddenMessages=readStoredJSON('zero_hidden_messages',[],Array.isArray);
const savePrefs=()=>{if(!storageSet('zero_contact_prefs',JSON.stringify(contactPrefs)))toast('Не удалось сохранить настройки на этом устройстве')};
const nm=u=>u.isSaved?'Сохранённое':(contactPrefs[u.id]?.name||u.display_name||u.username);
function onlineNow(u){if(u&&u.id===me?.id)return true;if(u.is_online!==undefined)return !!u.is_online;let raw=String(u.last_seen||'').trim();if(!raw)return false;if(!/[zZ]|[+-]\d{2}:?\d{2}$/.test(raw))raw=raw.replace(' ','T')+'Z';else raw=raw.replace(' ','T').replace(/([+-]\d{2})$/, '$1:00');const t=Date.parse(raw);return Number.isFinite(t)&&Date.now()-t<60000}
function ownPresenceText(){const online=onlineNow(myProf||{});const p=myProf||{};return online?(p.online_text||'В сети'):(p.offline_text||'Не в сети')}
function presenceInfo(u){const online=onlineNow(u),own=u.id===me?.id,viewerAllows=(myProf?.show_custom_statuses===true||myProf?.show_custom_statuses===1);let txt,color;if(own||viewerAllows){txt=online?(u.online_text||'В сети'):(u.offline_text||'Не в сети');color=online?(u.online_color||'#62dfa0'):(u.offline_color||'#a69bbd')}else{txt=ownPresenceText();color=onlineNow(myProf||{})?(myProf?.online_color||'#62dfa0'):(myProf?.offline_color||'#a69bbd')}return {online,text:txt,color};}
const savedUser=()=>({id:me.id,username:me.username,display_name:'Сохранённое',status:'Личное хранилище',isSaved:true,last_body:'Личные заметки и файлы'});
const cid=()=>(window.crypto&&crypto.randomUUID)?crypto.randomUUID():Date.now()+'-'+Math.random().toString(36).slice(2);
function h(t,c,x){const e=document.createElement(t);if(c)e.className=c;if(x!=null)e.textContent=x;return e}
function hue(s){let v=0;for(const c of s)v=(v*31+c.charCodeAt(0))%360;return v}
function paint(el,u){const pref=contactPrefs[u.id],a=hue(u.username),accountAvatar=u.avatar_data&&(/^data:image\/(png|jpeg|webp);base64,/.test(u.avatar_data));const chosen=(u.id===me?.id&&accountAvatar)?u.avatar_data:(pref?.avatar|| (accountAvatar?u.avatar_data:''));if(chosen){el.textContent='';el.style.backgroundImage='url('+chosen+')';el.style.backgroundSize='cover';el.style.backgroundPosition='center';return}el.style.backgroundImage='';el.textContent=nm(u)[0].toUpperCase();el.style.background='linear-gradient(135deg,hsl('+a+' 62% 48%),hsl('+((a+55)%360)+' 62% 36%))'}

let actionReturnFocus=null;
function closeActionSheet(){
  const ov=$('actionOverlay');
  if(!ov.classList.contains('hidden'))ov.classList.add('hidden');
  $('actionContent').innerHTML='';
  if(actionReturnFocus&&actionReturnFocus.isConnected){try{actionReturnFocus.focus()}catch(e){}}
  actionReturnFocus=null;
}
function openActionSheet(title,subtitle,items){
  const ov=$('actionOverlay'),content=$('actionContent');
  actionReturnFocus=document.activeElement;
  $('actionTitle').textContent=title;
  $('actionSubtitle').textContent=subtitle||'';
  content.innerHTML='';
  items.forEach(item=>{
    if(item.separator){const sep=h('div','action-separator');content.append(sep);return}
    const b=h('button','action-item'+(item.danger?' danger':''));
    b.type='button';
    if(item.icon)b.insertAdjacentHTML('afterbegin',ic(item.icon));
    const label=h('span','',item.label);
    b.append(label);
    b.onclick=()=>{closeActionSheet();try{item.run()}catch(e){toast('Не удалось выполнить действие')}};
    content.append(b);
  });
  ov.classList.remove('hidden');
  const first=content.querySelector('button');
  if(first)first.focus();
}
function showActionConfirm(title,description,confirmLabel,onConfirm,danger=true){
  const content=$('actionContent');
  openActionSheet(title,description,[]);
  content.innerHTML='';
  const msg=h('div','action-message',description||'');
  content.append(msg);
  const actions=h('div','action-buttons');
  const cancel=h('button','btn','Отмена');cancel.type='button';cancel.onclick=closeActionSheet;
  const yes=h('button','btn primary',confirmLabel||'Подтвердить');yes.type='button';
  if(danger)yes.style.background='linear-gradient(135deg,#d9485f,#a92e4b)';
  yes.onclick=()=>{closeActionSheet();onConfirm()};
  actions.append(cancel,yes);content.append(actions);
}
function contactMenu(u){
  if(!u||u.isSaved)return;
  openActionSheet('Настройки контакта',nm(u),[
    {icon:'edit',label:'Изменить личное имя',run:()=>editContactName(u)},
    {icon:'image',label:'Установить личную аватарку',run:()=>chooseContactAvatar(u)},
    {separator:true},
    {icon:'rotate-ccw',label:'Сбросить мои настройки',danger:true,run:()=>showActionConfirm('Сбросить настройки контакта?','Личное имя и аватарка этого контакта будут сброшены только на этом устройстве.','Сбросить',()=>{
      delete contactPrefs[u.id];savePrefs();renderUsers();if(selected?.id===u.id)headFill();
    })}
  ]);
}
function editContactName(u){
  openActionSheet('Личное имя', 'Это имя будет видно только тебе.', []);
  const content=$('actionContent');content.innerHTML='';
  const input=h('input');input.type='text';input.maxLength=32;input.placeholder='Имя контакта';input.value=contactPrefs[u.id]?.name||'';
  content.append(input);
  const actions=h('div','action-buttons');
  const cancel=h('button','btn','Отмена');cancel.type='button';cancel.onclick=closeActionSheet;
  const save=h('button','btn primary','Сохранить');save.type='button';
  save.onclick=()=>{contactPrefs[u.id]=contactPrefs[u.id]||{};contactPrefs[u.id].name=input.value.trim();if(!contactPrefs[u.id].name)delete contactPrefs[u.id].name;savePrefs();closeActionSheet();renderUsers();if(selected?.id===u.id)headFill()};
  actions.append(cancel,save);content.append(actions);input.focus();
}
function chooseContactAvatar(u){
  const inp=document.createElement('input');inp.type='file';inp.accept='image/*';
  inp.onchange=()=>{const f=inp.files?.[0];if(!f)return;if(f.size>1200*1024){toast('Фото до 1,2 МБ');return}
    const r=new FileReader();r.onload=()=>{contactPrefs[u.id]=contactPrefs[u.id]||{};contactPrefs[u.id].avatar=r.result;try{savePrefs()}catch(e){toast('Не хватило места для сохранения фото');return}renderUsers();if(selected?.id===u.id)headFill();toast('Аватарка сохранена только у тебя')};r.readAsDataURL(f)};
  inp.click();
}
function editMessage(m){
  openActionSheet('Изменить сообщение','Изменения увидит собеседник.',[]);
  const content=$('actionContent');content.innerHTML='';
  const area=h('textarea','action-textarea');area.maxLength=2000;area.value=m.body||'';area.placeholder='Текст сообщения';
  const actions=h('div','action-buttons');
  const cancel=h('button','btn','Отмена');cancel.type='button';cancel.onclick=closeActionSheet;
  const save=h('button','btn primary','Сохранить');save.type='button';
  save.onclick=async()=>{const body=area.value.trim();if(!body){toast('Сообщение не может быть пустым');return}
    save.disabled=true;save.textContent='Сохранение…';
    try{await api('/api/messages/'+m.id,{method:'PATCH',body:JSON.stringify({body})});closeActionSheet();await loadMessages(false);toast('Сообщение изменено')}
    catch(e){save.disabled=false;save.textContent='Сохранить';toast(e.message)}};
  actions.append(cancel,save);content.append(area,actions);area.focus();area.setSelectionRange(area.value.length,area.value.length);
}
const MAX_PARTICLE_GROUPS=4,PARTICLE_COUNT=80;
function deletionParticlesEnabled(){
  try{return localStorage.getItem('zero_delete_particles')!=='0'}catch(e){return true}
}
function removeParticleLayer(){document.querySelectorAll('.zero-particles').forEach(n=>n.remove())}
// Слой частиц лежит внутри прокручиваемого контейнера сообщений (position:absolute + overflow:hidden),
// поэтому не может выйти за его границы и перекрыть поле ввода. Высота слоя = высота содержимого чата.
function syncParticleLayer(){
  const box=$('messages'),layer=box&&box.querySelector(':scope>.zero-particles');
  if(!layer)return;
  const st=box.scrollTop;
  layer.style.height='0px';
  layer.style.height=box.scrollHeight+'px';
  box.scrollTop=st;
}
window.addEventListener('resize',syncParticleLayer);
if(typeof ResizeObserver!=='undefined')new ResizeObserver(syncParticleLayer).observe($('messages'));
function retireParticleGroup(g){
  if(g.classList.contains('leaving'))return;
  g.classList.add('leaving');
  // animationend всплывает от дочерних частиц — удаляем группу только по её собственной анимации ухода
  g.addEventListener('animationend',e=>{if(e.target===g&&e.animationName==='zeroGroupLeave')g.remove()});
  setTimeout(()=>g.remove(),1600);
}
function spawnParticleGroup(box,r){
  let layer=box.querySelector(':scope>.zero-particles');
  if(!layer){layer=h('div','zero-particles');layer.setAttribute('aria-hidden','true');box.append(layer)}
  syncParticleLayer();
  // Предыдущие группы плавно уходят вверх; новая остаётся
  layer.querySelectorAll(':scope>.zero-particle-group:not(.leaving)').forEach(retireParticleGroup);
  const bb=box.getBoundingClientRect();
  // координаты относительно содержимого контейнера (учитывают прокрутку)
  const cx=r.left-bb.left-box.clientLeft+box.scrollLeft+r.width/2;
  const cy=r.top-bb.top-box.clientTop+box.scrollTop+r.height/2;
  const group=h('div','zero-particle-group');
  const colors=['#c4a7ff','#9b7bff','#7c9cff','#ffffff','#e3d7ff'];
  for(let i=0;i<PARTICLE_COUNT;i++){
    const p=h('i','zero-particle');
    p.style.setProperty('--px',cx+'px');
    p.style.setProperty('--py',cy+'px');
    // цель — случайная точка по всей видимой области чата (но внутри #messages)
    const tx=12+Math.random()*Math.max(1,box.clientWidth-24);
    const ty=box.scrollTop+12+Math.random()*Math.max(1,box.clientHeight-24);
    p.style.setProperty('--dx',(tx-cx)+'px');
    p.style.setProperty('--dy',(ty-cy)+'px');
    p.style.setProperty('--sway',(-22+Math.random()*44)+'px');
    p.style.setProperty('--sz',(2.5+Math.random()*5)+'px');
    p.style.setProperty('--pc',colors[Math.floor(Math.random()*colors.length)]);
    p.style.setProperty('--round',Math.random()>.3?'50%':'2px');
    p.style.setProperty('--float',(2.8+Math.random()*3.2)+'s');
    group.append(p);
  }
  layer.append(group);
  // Ограничение числа групп: лишние (самые старые) убираем из DOM
  const groups=layer.querySelectorAll(':scope>.zero-particle-group');
  for(let i=0;i<groups.length-MAX_PARTICLE_GROUPS;i++)groups[i].remove();
}
// Сообщение: расширение -> быстрое сжатие -> плавное схлопывание места -> удаление из DOM.
function animateMessageRemoval(el,done){
  if(!el||!el.isConnected){if(done)done();return}
  const box=$('messages'),r=el.getBoundingClientRect();
  const deleteMotionOff=document.documentElement.classList.contains('zero-no-animations')||document.documentElement.classList.contains('zero-no-anim-message_delete');
  if(deletionParticlesEnabled()&&box.contains(el)&&!deleteMotionOff)spawnParticleGroup(box,r);
  let collapsing=false,finished=false;
  const finish=()=>{if(finished)return;finished=true;if(el.dataset.localPreviewUrl){URL.revokeObjectURL(el.dataset.localPreviewUrl);delete el.dataset.localPreviewUrl}el.remove();syncParticleLayer();if(done)done()};
  if(deleteMotionOff){finish();return}
  const collapse=()=>{
    if(collapsing)return;collapsing=true;
    if(!el.isConnected)return finish();
    const gap=parseFloat(getComputedStyle(box).rowGap)||0;
    el.style.height=el.offsetHeight+'px';el.style.overflow='hidden';
    void el.offsetHeight;
    el.style.transition='height .22s ease,padding .22s ease,margin-bottom .22s ease';
    el.style.height='0px';el.style.paddingTop='0px';el.style.paddingBottom='0px';el.style.marginBottom=(-gap)+'px';
    setTimeout(finish,280);
  };
  el.classList.add('deleting');
  // animationend всплывает от вложенных элементов (медиа, плеер) — реагируем только на анимацию самого сообщения
  el.addEventListener('animationend',e=>{if(e.target===el&&e.animationName==='zeroMessageDelete')collapse()});
  setTimeout(collapse,950);
}
function hideMessageForMe(m,el){
  hiddenMessages.push(String(m.id));
  try{storageSet('zero_hidden_messages',JSON.stringify([...new Set(hiddenMessages)]))}
  catch(e){toast('Не удалось сохранить скрытие на этом устройстве');return}
  animateMessageRemoval(el);toast('Сообщение удалено только у тебя');
}
async function deleteMessageForEveryone(m,el){
  try{
    await api('/api/messages/'+m.id,{method:'DELETE'});
    // перезагрузку списка делаем после анимации, иначе полный перерендер мгновенно удалит сообщение
    animateMessageRemoval(el,()=>{loadMessages(false).catch(()=>{})});loadChats().catch(()=>{});
    toast('Сообщение удалено у всех');
  }catch(e){toast(e.message)}
}
function setReplyTo(m,el){
  const sender=Number(m.sender_id)===Number(me.id)?'Вы':(selected?nm(selected):'Собеседник');
  const raw=String(m.body||'').trim();
  const quote=raw.slice(0,180)||(m.attachment?.kind==='image'?'Фотография':m.attachment?.kind==='audio'?'Голосовое сообщение':m.attachment?.kind==='video'?'Видео':'Вложение');
  replyingTo={sender,quote};
  $('replyBarName').textContent='Ответ: '+sender;
  $('replyBarText').textContent=quote;
  $('replyBar').classList.remove('hidden');
  $('message').focus();
  if(el){el.classList.remove('swipe-done');void el.offsetWidth;el.classList.add('swipe-done')}
}
function clearReply(){replyingTo=null;$('replyBar')?.classList.add('hidden')}
function renderMessageBody(m,el){
  const body=String(m.body||'');
  const match=body.match(/^↪ ([^:\n]{1,70}): ([^\n]*)\n\n([\s\S]*)$/);
  if(match){const q=h('div','msg-reply');q.append(h('b','',match[1]),h('span','',match[2]));el.append(q);if(match[3])el.append(h('div','t',match[3]));}
  else if(body)el.append(h('div','t',body));
}
function forwardMessage(m){
  const targets=(users||[]).filter(u=>Number(u.id)!==Number(me.id));
  if(!targets.length){toast('Нет доступных чатов для пересылки');return}
  openActionSheet('Переслать сообщение','Пока пересылается текст сообщения.',targets.map(u=>({icon:'send',label:nm(u),run:async()=>{
    try{await api('/api/messages',{method:'POST',body:JSON.stringify({receiver_id:u.id,body:m.body||''})});toast('Сообщение переслано');loadChats().catch(()=>{})}
    catch(e){toast('Не удалось переслать: '+e.message)}
  }})));
}
function messageMenu(m,el){
  const own=Number(m.sender_id)===Number(me.id);
  const items=[
    {icon:'reply',label:'Ответить',run:()=>setReplyTo(m,el)},
    {icon:'copy',label:'Копировать',run:()=>{const value=m.body||'';if(!value){toast('В сообщении нет текста');return}
      if(navigator.clipboard?.writeText)navigator.clipboard.writeText(value).then(()=>toast('Скопировано')).catch(()=>toast('Не удалось скопировать'));
      else{const tmp=h('textarea');tmp.value=value;document.body.append(tmp);tmp.select();try{document.execCommand('copy');toast('Скопировано')}catch(e){toast('Не удалось скопировать')}tmp.remove()}}},
    ...(m.body?[{icon:'send',label:'Переслать',run:()=>forwardMessage(m)}]:[]),
    ...(own?[{icon:'edit',label:'Изменить',run:()=>editMessage(m)}]:[]),
    ...(m.attachment?[{
      icon:m.attachment.kind==='image'?'image':'copy',
      label:m.attachment.kind==='image'?'Открыть фотографию':m.attachment.kind==='audio'?'Скачать голосовое':m.attachment.kind==='video'?'Скачать видео':'Скачать файл',
      run:async()=>{
        if(m.attachment.kind==='image'){
          const image=el.querySelector('.media-preview');if(image?.src)openImageViewer(image);else toast('Фотография ещё загружается');
          return;
        }
        try{const blob=await mediaFetch(m.attachment.id),url=URL.createObjectURL(blob),a=h('a');a.href=url;a.download=m.attachment.filename||'zero-file';a.click();setTimeout(()=>URL.revokeObjectURL(url),60000)}
        catch(e){toast(e.message)}
      }
    }]:[]),
    {separator:true},
    {icon:'trash-2',label:'Удалить у меня',danger:true,run:()=>showActionConfirm('Удалить у себя?','Сообщение исчезнет только из твоего чата на этом устройстве. У собеседника оно останется.','Удалить у меня',()=>hideMessageForMe(m,el))},
    ...(own?[{icon:'trash',label:'Удалить у всех',danger:true,run:()=>showActionConfirm('Удалить у всех?','Твоё сообщение будет удалено у тебя и у собеседника. Это действие нельзя отменить.','Удалить у всех',()=>deleteMessageForEveryone(m,el))}]:[])
  ];
  openActionSheet('Действия с сообщением',m.body||'Вложение',items);
}


function fmt(s){const d=new Date(String(s).replace(' ','T')+'Z');if(isNaN(d))return s;const t=d.toLocaleTimeString('ru-RU',{hour:'2-digit',minute:'2-digit'});return d.toDateString()===new Date().toDateString()?t:d.toLocaleDateString('ru-RU',{day:'numeric',month:'short'})+', '+t}
function toast(s){const t=$('toast');t.textContent=s;t.classList.add('show');clearTimeout(tt);tt=setTimeout(()=>t.classList.remove('show'),2400)}
const ANIMATION_GROUPS=['chat_selection','screen_transitions','tab_transitions','message_appearance','message_delete','windows','button_effects','branding','unread','loading','recording','media_playback'];
function animationConfig(){try{const v=myProf?.animations_config;if(typeof v==='string')return JSON.parse(v||'{}');return v&&typeof v==='object'?v:{}}catch(e){return {}}}
function animationBoxes(){return [...document.querySelectorAll('[data-animation]')];}
function readAnimationEditor(){return Object.fromEntries(animationBoxes().map(x=>[x.dataset.animation,!!x.checked]));}
function applyAnimationPreference(enabled,config){const root=document.documentElement,reduced=!!(window.matchMedia&&window.matchMedia('(prefers-reduced-motion: reduce)').matches),cfg=config||animationConfig(),all=enabled===false||enabled===0||enabled==='false'||ANIMATION_GROUPS.every(k=>!!cfg[k]);root.classList.toggle('zero-no-animations',all||reduced);for(const key of ANIMATION_GROUPS)root.classList.toggle('zero-no-anim-'+key,!all&&!reduced&&!!cfg[key]);}
function animationCount(){const boxes=animationBoxes(),n=boxes.filter(x=>x.checked).length,out=$('pfAnimationsCount'),master=$('pfAnimations');if(out)out.textContent=`(${n}/${boxes.length})`;if(master)master.checked=boxes.length>0&&n===boxes.length;}
function syncAnimationEditor(){const cfg=animationConfig(),boxes=animationBoxes(),disableAll=myProf?.animations_enabled===false||myProf?.animations_enabled===0||myProf?.animations_enabled==='false';boxes.forEach(x=>{x.checked=disableAll||!!cfg[x.dataset.animation]});animationCount();}
$('pfAnimationsExpand')?.addEventListener('click',()=>{const b=$('pfAnimationsExpand'),box=$('pfAnimationOptions'),open=b.getAttribute('aria-expanded')!=='true';b.setAttribute('aria-expanded',String(open));box.classList.toggle('hidden',!open)});
$('pfAnimations')?.addEventListener('change',()=>{const checked=$('pfAnimations').checked;animationBoxes().forEach(x=>x.checked=checked);const cfg=readAnimationEditor();animationCount();applyAnimationPreference(!checked,cfg)});
animationBoxes().forEach(x=>x.addEventListener('change',()=>{const cfg=readAnimationEditor();animationCount();applyAnimationPreference(!$('pfAnimations').checked,cfg)}));
function applyReceiptReadColor(value){const color=/^#[0-9a-fA-F]{6}$/.test(String(value||''))?String(value):'#c6a8ff';document.documentElement.style.setProperty('--receipt-read-color',color);const picker=$('pfReceiptColor');if(picker&&picker.value!==color)picker.value=color;}
$('pfReceiptColor')?.addEventListener('input',e=>applyReceiptReadColor(e.target.value));
if(window.matchMedia){const motion=window.matchMedia('(prefers-reduced-motion: reduce)');motion.addEventListener?.('change',()=>applyAnimationPreference(myProf?.animations_enabled,myProf?.animations_config))}

async function api(url,opt={}){const hd={'Content-Type':'application/json'};if(token)hd.Authorization='Bearer '+token;let r;try{r=await fetch(url,{...opt,headers:hd})}catch(e){throw Error('Нет соединения с сервером')}
let d=await r.json().catch(()=>({error:'Ошибка сервера'}));if(!r.ok){if(r.status===401&&token&&!url.startsWith('/api/log'))logoutLocal();throw Error(d.error||'Ошибка')}return d}
const skUsers=n=>'<div class="person sk"><div class="av"></div><div class="lines"><i></i><i></i></div></div>'.repeat(n);
function animateAuthTabShards(fromTab,toTab){
 const tabs=$('tabs');
 tabs.querySelectorAll('.tab-shard-layer').forEach(n=>n.remove());
 if(document.documentElement.classList.contains('zero-no-animations')||(window.matchMedia&&window.matchMedia('(prefers-reduced-motion: reduce)').matches))return;
 tabs.classList.add('shard-transition');
 const layer=document.createElement('div');
 layer.className='tab-shard-layer';
 layer.setAttribute('aria-hidden','true');
 tabs.appendChild(layer);

 const base=tabs.getBoundingClientRect(),a=fromTab.getBoundingClientRect(),b=toTab.getBoundingClientRect();
 // A compact 4x2 layout: fewer, similarly sized glass pieces.
 const cols=4,rows=2,points=[];
 const label=fromTab.textContent.trim();
 const labelStyle=getComputedStyle(fromTab);
 for(let r=0;r<=rows;r++){
  points[r]=[];
  for(let c=0;c<=cols;c++){
   const edge=c===0||c===cols||r===0||r===rows;
   const jx=edge?0:(Math.random()-.5)*a.width*.045;
   const jy=edge?0:(Math.random()-.5)*a.height*.10;
   points[r][c]={x:c*a.width/cols+jx,y:r*a.height/rows+jy};
  }
 }
 const fragments=[];
 const scatterDistance=112;
 let index=0;
 for(let r=0;r<rows;r++){
  for(let c=0;c<cols;c++){
   const poly=[points[r][c],points[r][c+1],points[r+1][c+1],points[r+1][c]];
   const minX=Math.min(...poly.map(p=>p.x)),maxX=Math.max(...poly.map(p=>p.x));
   const minY=Math.min(...poly.map(p=>p.y)),maxY=Math.max(...poly.map(p=>p.y));
   const w=Math.max(2,maxX-minX),h=Math.max(2,maxY-minY);
   const el=document.createElement('i');
   el.className='tab-shard fly';
   el.style.left=(a.left-base.left+minX)+'px';
   el.style.top=(a.top-base.top+minY)+'px';
   el.style.width=w+'px';el.style.height=h+'px';
   const shape=poly.map(p=>`${((p.x-minX)/w*100).toFixed(2)}% ${((p.y-minY)/h*100).toFixed(2)}%`).join(',');
   el.style.setProperty('--shape',shape);

   // The same label is clipped by each fragment, so its letters break with the glass.
   const text=document.createElement('span');
   text.textContent=label;
   text.style.cssText=`position:absolute;left:${-minX}px;top:${-minY}px;width:${a.width}px;height:${a.height}px;display:flex;align-items:center;justify-content:center;white-space:nowrap;font-family:${labelStyle.fontFamily};font-size:${labelStyle.fontSize};font-weight:${labelStyle.fontWeight};letter-spacing:${labelStyle.letterSpacing};line-height:${labelStyle.lineHeight};color:#fff;text-shadow:0 1px 2px rgba(20,8,50,.42);`;
   el.appendChild(text);

   // Every shard travels the same radial distance away from the button centre.
   const cx=(minX+maxX)/2-a.width/2;
   const cy=(minY+maxY)/2-a.height/2;
   const angle=Math.atan2(cy,cx);
   const outwardX=Math.cos(angle)*scatterDistance;
   const outwardY=Math.sin(angle)*scatterDistance;
   const rotation=(index%2===0?1:-1)*(8+(index%3)*3);
   const tx=b.left-a.left,ty=b.top-a.top;
   el.style.setProperty('--dx',tx+'px');
   el.style.setProperty('--dy',ty+'px');
   el.style.setProperty('--liftx',outwardX.toFixed(2)+'px');
   el.style.setProperty('--lifty',outwardY.toFixed(2)+'px');
   el.style.setProperty('--liftz','54px');
   el.style.setProperty('--tilt',rotation+'deg');
   el.style.setProperty('--rx',(rotation*.7)+'deg');
   el.style.setProperty('--ry',(-rotation*.8)+'deg');
   layer.appendChild(el);
   fragments.push(el);
   index++;
  }
 }
 let ended=0,cleaned=false;
 const cleanup=()=>{if(cleaned)return;cleaned=true;layer.remove();tabs.classList.remove('shard-transition')};
 layer.addEventListener('animationend',e=>{
  if(e.target.classList.contains('tab-shard')){
   ended++;
   if(ended>=fragments.length)cleanup();
  }
 });
 window.setTimeout(cleanup,2250);
}
function mode(v){if(register===v)return;const fromTab=register?$('regTab'):$('loginTab'),toTab=v?$('regTab'):$('loginTab');animateAuthTabShards(fromTab,toTab);register=v;$('tabs').dataset.mode=v?'register':'login';$('loginTab').classList.toggle('active',!v);$('regTab').classList.toggle('active',v);$('authBtn').firstElementChild.textContent=v?'Создать аккаунт':'Войти';$('authTitle').textContent=v?'Создай аккаунт':'С возвращением';$('authSub').textContent=v?'Это займёт меньше минуты':'Войди, чтобы продолжить общение';$('password').autocomplete=v?'new-password':'current-password';$('error').textContent='';const f=$('authHead');f.classList.remove('swap');void f.offsetWidth;f.classList.add('swap');$('forgotLink').classList.toggle('hidden',v);$('regEmailBox').classList.toggle('hidden',!v);$('regEmail').required=v;$('username').maxLength=v?20:254;$('username').placeholder=v?'Придумай имя пользователя':'Имя пользователя или почта';$('usernameLabel').textContent=v?'Имя пользователя':'Имя или почта'}
$('loginTab').onclick=()=>mode(false);$('regTab').onclick=()=>mode(true);
$('actionClose').onclick=closeActionSheet;
$('actionOverlay').addEventListener('click',e=>{if(e.target===$('actionOverlay'))closeActionSheet()});
addEventListener('keydown',e=>{if(e.key==='Escape')closeActionSheet()});

$('authForm').onsubmit=async e=>{e.preventDefault();if(busy)return;busy=true;const b=$('authBtn');b.classList.add('loading');$('error').textContent='';
try{if(register){await startSignup();return}let d=await api('/api/login',{method:'POST',body:JSON.stringify({username:$('username').value.trim(),password:$('password').value})});token=d.token;me=d.user;storageSet('nx_token',token);storageSet('nx_user',JSON.stringify(me));$('password').value='';await enter()}catch(x){$('error').textContent=x.message}finally{busy=false;b.classList.remove('loading')}};
async function enter(){$('auth').classList.add('hidden');const sh=$('shell');sh.classList.remove('hidden');sh.classList.remove('view-in');void sh.offsetWidth;sh.classList.add('view-in');$('users').innerHTML=skUsers(5);paintMe();
try{await Promise.all([loadUsers(),loadChats(),loadMe()]);await heartbeat();await initNotifications();setTab(chats.length?'chats':'users')}catch(e){toast(e.message);logoutLocal();return}
initChatDateNavigator();if(timer)clearInterval(timer);timer=setInterval(()=>{if(document.hidden)return;tick++;if(tick%5===0)heartbeat().catch(()=>{});pollNotifications();if(selected){loadMessages(true).catch(()=>{});if(!selected.isSaved)pollTyping().catch(()=>{})}if(tick%5===0)loadUsers().catch(()=>{});if(tick%3===0)loadChats().catch(()=>{})},3000)}
async function loadMe(){myProf=(await api('/api/profile/'+me.id)).profile;applyAnimationPreference(myProf.animations_enabled,myProf.animations_config);applyReceiptReadColor(myProf.receipt_read_color);paintMe()}
async function heartbeat(){const d=await api('/api/presence',{method:'POST'});if(myProf){myProf.last_seen=d.last_seen;myProf.is_online=true}if(curProf&&curProf.id===me?.id){curProf.last_seen=d.last_seen;curProf.is_online=true;const chip=$('profBody').querySelector('.presence-chip');if(chip){const dot=chip.querySelector('.presence-dot'),label=chip.querySelector('span:last-child');if(dot){dot.classList.remove('offline');dot.classList.add('online');dot.style.background=myProf.online_color||'#62dfa0';dot.style.color=myProf.online_color||'#62dfa0'}if(label)label.textContent=myProf.online_text||'В сети'}}}
function paintMe(){const u=myProf||me;paint($('meAv'),u);$('meName').textContent=nm(u);$('meSub').textContent='@'+me.username}
async function loadUsers(){if(usersLoadBusy)return;usersLoadBusy=true;try{const d=await api('/api/users'),sig=JSON.stringify(d.users);users=d.users;if(selected){const f=users.find(x=>x.id===selected.id);if(f){selected=f;headFill()}}if(sig!==usersSig){usersSig=sig;renderUsers()}}finally{usersLoadBusy=false}}
async function loadChats(){if(chatsLoadBusy)return;chatsLoadBusy=true;try{const d=await api('/api/chats'),sig=JSON.stringify(d.chats);chats=[...d.chats,savedUser()];if(sig!==chatsSig){chatsSig=sig;if(tab==='chats')renderUsers()}}finally{chatsLoadBusy=false}}
function setTab(t){tab=t;$('tabChats').classList.toggle('active',t==='chats');$('tabUsers').classList.toggle('active',t==='users');renderUsers()}
$('tabChats').onclick=()=>setTab('chats');$('tabUsers').onclick=()=>setTab('users');
function renderUsers(){const box=$('users'),q=$('q').value.trim().toLowerCase(),src=tab==='chats'?chats:users;box.innerHTML='';
if(tab==='chats'&&!src.length)src.push(savedUser());if(!src.length){box.innerHTML='<div class="note">'+ic('chat')+'<b>Пока здесь пусто</b><span>Другие пользователи появятся после регистрации</span></div>';return}
const list=src.filter(u=>(u.username+' '+(u.display_name||'')+' '+(contactPrefs[u.id]?.name||'')).toLowerCase().includes(q));
if(!list.length){box.innerHTML='<div class="note"><b>Никого не найдено</b><span>Попробуй другое имя</span></div>';return}
list.forEach(u=>{const unread=Number(u.unread_count||0),el=h('button','person'+(selected&&selected.id===u.id?' active':'')+(unread?' unread':''));if(unread)el.style.setProperty('--unread-speed',Math.max(.28,.78-Math.min(unread,12)*.045)+'s');const av=h('div','av');if(u.isSaved){av.classList.add('saved-avatar');av.innerHTML='<span class="saved-shape" aria-hidden="true"></span>'}else paint(av,u);const t=h('div','pt');const sub=u.isSaved?'Личные заметки и файлы':tab==='chats'?(u.last_sender===me.id?'Вы: ':'')+u.last_body:(u.isSaved?'':presenceInfo(u).text||'@'+u.username);t.append(h('b','',nm(u)),h('span','',sub));el.append(av,t);if(unread)el.append(h('span','unread-badge',unread>99?'99+':String(unread)));el.onclick=()=>openUser(u);box.append(el)})}
$('q').oninput=renderUsers;
let typingSentAt=0,typingPollBusy=false;
async function sendTyping(){if(!selected||selected.isSaved||Date.now()-typingSentAt<1800)return;typingSentAt=Date.now();try{await api('/api/typing/'+selected.id,{method:'POST'})}catch(e){}}
async function pollTyping(){if(!selected||selected.isSaved||typingPollBusy)return;typingPollBusy=true;const id=selected.id;try{const d=await api('/api/typing/'+id);if(selected&&selected.id===id){$('chatSt').textContent=d.typing?'печатает…':(presenceInfo(selected).text||'@'+selected.username);$('chatSt').classList.toggle('chat-typing',!!d.typing)}}catch(e){}finally{typingPollBusy=false}}
$('message').addEventListener('input',()=>{if($('message').value.trim())sendTyping()});
function headFill(){$('chatName').textContent=nm(selected);if(selected.isSaved){$('chatSt').textContent='Только вы'}else{const ps=presenceInfo(selected);$('chatSt').textContent=ps.text||'@'+selected.username;$('chatSt').style.color='var(--tx)';$('chatSt').style.opacity='0.9'}if(selected.isSaved){$('peerAv').classList.add('saved-avatar');$('peerAv').innerHTML='<span class="saved-shape" aria-hidden="true"></span>'}else{$('peerAv').classList.remove('saved-avatar');paint($('peerAv'),selected)}}
function openUser(u){removeParticleLayer();messageLoadSeq++;selected=u;lastId=-1;$('empty').classList.add('hidden');const dl=$('dialog');dl.classList.remove('hidden','in');void dl.offsetWidth;dl.classList.add('in');$('shell').classList.add('chat-open');headFill();
$('messages').innerHTML='<div class="sk-msg"></div><div class="sk-msg b"></div><div class="sk-msg"></div>';renderUsers();
if(!(history.state&&history.state.chat))history.pushState({chat:1},'');
loadMessages().catch(x=>toast(x.message));if(matchMedia('(hover:hover)').matches)$('message').focus()}
function closeChat(){messageLoadSeq++;selected=null;$('dialog').classList.add('hidden');$('empty').classList.remove('hidden');$('shell').classList.remove('chat-open');renderUsers()}
addEventListener('popstate',()=>{if(selected)closeChat()});
$('back').onclick=()=>{if(history.state&&history.state.chat)history.back();else closeChat()};$('peerBtn').oncontextmenu=e=>{e.preventDefault();if(selected)contactMenu(selected)};$('peerBtn').ondblclick=()=>{if(selected)contactMenu(selected)};
function fileSize(n){if(n<1024)return n+' Б';if(n<1048576)return (n/1024).toFixed(1)+' КБ';return (n/1048576).toFixed(1)+' МБ'}
function mediaFetch(id){return fetch('/api/media/'+id,{headers:token?{Authorization:'Bearer '+token}:{}}).then(r=>{if(!r.ok)throw Error('Файл недоступен');return r.blob()})}
function openImageViewer(img){
  const images=[...$('messages').querySelectorAll('.media-preview:not(.local-preview)')].filter(x=>x.src);
  let index=Math.max(0,images.indexOf(img));
  const wrap=h('div','image-viewer'),photo=h('img');photo.alt=img.alt||'Изображение';
  const tools=h('div','image-viewer-tools'),left=h('div'),right=h('div');
  const close=h('button','','✕'),zoom=h('button','','＋'),download=h('button','','↓');
  close.type=zoom.type=download.type='button';
  left.append(close);right.append(zoom,download);tools.append(left,right);
  const caption=h('div','image-viewer-caption','Нажми на фото, чтобы увеличить');
  function show(){photo.src=images[index]?.src||img.src;photo.alt=images[index]?.alt||'Изображение';caption.textContent=(index+1)+' / '+images.length}
  close.onclick=()=>wrap.remove();
  zoom.onclick=()=>{wrap.classList.toggle('zoomed');zoom.textContent=wrap.classList.contains('zoomed')?'−':'＋'};
  photo.onclick=()=>zoom.click();
  download.onclick=()=>{const a=h('a');a.href=photo.src;a.download='zero-image';a.click()};
  wrap.addEventListener('click',e=>{if(e.target===wrap)wrap.remove()});
  wrap.addEventListener('keydown',e=>{if(e.key==='Escape')wrap.remove();if(e.key==='ArrowRight'&&index<images.length-1){index++;show()}if(e.key==='ArrowLeft'&&index>0){index--;show()}});
  show();wrap.append(tools,photo,caption);document.body.append(wrap);close.focus();
}
const VOICE_ICONS={
  play:'<svg viewBox="0 0 24 24" class="vi" aria-hidden="true"><path fill="currentColor" d="M7 5.2v13.6a1 1 0 0 0 1.5.86l10.6-6.8a1 1 0 0 0 0-1.72L8.5 4.34A1 1 0 0 0 7 5.2z"/></svg>',
  pause:'<svg viewBox="0 0 24 24" class="vi" aria-hidden="true"><rect x="6.5" y="5" width="4" height="14" rx="1.4" fill="currentColor"/><rect x="13.5" y="5" width="4" height="14" rx="1.4" fill="currentColor"/></svg>',
  down:'<svg viewBox="0 0 24 24" class="vi" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 4v11"/><path d="M7 11l5 5 5-5"/><path d="M5 20h14"/></svg>'
};
function renderVoicePlayer(attachment,el){
  const player=h('div','voice-player'),audio=h('audio');audio.preload='metadata';audio.hidden=true;
  const play=h('button','voice-play');play.innerHTML=VOICE_ICONS.play;play.type='button';play.setAttribute('aria-label','Воспроизвести голосовое');
  const main=h('div','voice-player-main'),wave=h('div','voice-player-wave'),meta=h('div','voice-player-meta');
  const current=h('span','','0:00'),duration=h('span','','—:—');meta.append(current,duration);
  const dl=h('button','voice-download');dl.innerHTML=VOICE_ICONS.down;dl.type='button';dl.title='Скачать голосовое';
  main.append(wave,meta);player.append(play,main,dl,audio);el.append(player);
  let objectUrl='';
  const bars=Array.from({length:42},()=>{const b=h('i');wave.append(b);return b});
  function stamp(v){if(!Number.isFinite(v))return '0:00';return Math.floor(v/60)+':'+String(Math.floor(v%60)).padStart(2,'0')}
  mediaFetch(attachment.id).then(async blob=>{
    objectUrl=URL.createObjectURL(blob);audio.src=objectUrl;audio.load();
    try{
      const AC=window.AudioContext||window.webkitAudioContext;
      if(AC){const ctx=new AC(),buf=await ctx.decodeAudioData(await blob.arrayBuffer()),data=buf.getChannelData(0),step=Math.max(1,Math.floor(data.length/bars.length));
        // средняя громкость каждого отрезка, нормализованная по самому громкому: ровная и читаемая волна
        const lv=bars.map((b,i)=>{let sum=0,n=0;for(let j=i*step;j<Math.min(data.length,(i+1)*step);j+=Math.max(1,Math.floor(step/20))){sum+=Math.abs(data[j]);n++}return n?sum/n:0});
        const top=Math.max(...lv,.0001);
        bars.forEach((b,i)=>{b.style.height=Math.round(5+Math.pow(lv[i]/top,.7)*21)+'px'});ctx.close()}
    }catch(e){bars.forEach((b,i)=>b.style.height=Math.round(6+(Math.abs(Math.sin(i*.55))*.6+Math.abs(Math.sin(i*1.3))*.4)*18)+'px')}
  }).catch(()=>{play.disabled=true;play.textContent='!';play.title='Файл недоступен';wave.innerHTML='';wave.style.height='30px';wave.textContent='Голосовое сообщение недоступно';wave.style.fontSize='12px';wave.style.color='rgba(255,255,255,.78)';duration.textContent='—:—';player.classList.add('voice-unavailable')});
  audio.onloadedmetadata=()=>{duration.textContent=stamp(audio.duration)};
  audio.ontimeupdate=()=>{current.textContent=stamp(audio.currentTime);const pct=audio.duration?audio.currentTime/audio.duration:0;bars.forEach((b,i)=>b.classList.toggle('played',i/bars.length<=pct))};
  const setPlay=on=>{play.innerHTML=on?VOICE_ICONS.pause:VOICE_ICONS.play;player.classList.toggle('playing',on)};
  audio.onplay=()=>setPlay(true);audio.onpause=()=>setPlay(false);
  audio.onended=()=>{setPlay(false);audio.currentTime=0};
  play.onclick=async()=>{if(audio.paused){try{await audio.play()}catch(e){toast('Не удалось воспроизвести аудио')}}else{audio.pause()}};
  wave.onclick=e=>{if(!audio.duration)return;const r=wave.getBoundingClientRect();audio.currentTime=Math.max(0,Math.min(1,(e.clientX-r.left)/r.width))*audio.duration};
  dl.onclick=()=>{if(!objectUrl)return;const a=h('a');a.href=objectUrl;a.download=attachment.filename||'voice-message';a.click()};
}
function renderAttachment(msg,el){
  const a=msg.attachment;if(!a)return;
  el.dataset.attachmentId=String(a.id); // чтобы фоновое обновление не рисовало вложение второй раз
  if(a.kind==='image'){
    const wrap=h('div','media-wrap'),img=h('img','media-preview');img.alt=a.filename||'Изображение';img.loading='lazy';img.classList.add('uploading');
    const showError=()=>{img.remove();const err=h('div','media-error');err.append(h('span','media-error-icon','▧'),h('span','','Фото не удалось загрузить'));const retry=h('button','','Повторить');retry.type='button';retry.onclick=()=>{err.remove();wrap.append(img);img.classList.add('uploading');loadImage()};err.append(retry);wrap.append(err)};
    const loadImage=()=>mediaFetch(a.id).then(b=>{const u=URL.createObjectURL(b);img.onload=()=>{img.classList.remove('uploading');img.onclick=()=>openImageViewer(img)};img.onerror=()=>{URL.revokeObjectURL(u);showError()};img.src=u}).catch(showError);
    wrap.append(img);el.append(wrap);loadImage();
  }else if(a.kind==='video'){
    const isCircle=/^circle-/.test(a.filename||'');
    if(isCircle){const wrap=h('div','circle-message'),v=h('video'),play=h('button','circle-play','▶');v.preload='metadata';v.playsInline=true;play.type='button';play.setAttribute('aria-label','Воспроизвести видеосообщение');play.onclick=async()=>{if(v.paused){try{await v.play()}catch(e){toast('Не удалось воспроизвести видео')}}else v.pause()};v.onplay=()=>play.textContent='Ⅱ';v.onpause=()=>play.textContent='▶';v.onended=()=>play.textContent='▶';mediaFetch(a.id).then(b=>{v.src=URL.createObjectURL(b)}).catch(()=>{play.textContent='!'});wrap.append(v,play);wrap.addEventListener("click",e=>{if(e.target!==play&&v.src)openCircleViewer(v)});el.append(wrap)}
    else{const v=h('video','media-video');v.controls=true;v.preload='metadata';v.playsInline=true;v.classList.add('uploading');mediaFetch(a.id).then(b=>{v.src=URL.createObjectURL(b);v.classList.remove('uploading')}).catch(()=>{});el.append(v)}
  }else if(a.kind==='audio'){renderVoicePlayer(a,el)}
  else{
    const card=h('div','file-card');card.append(h('div','av','▤'));const info=h('div');
    const link=h('a','',a.filename||'Файл');link.href='#';
    link.onclick=async ev=>{ev.preventDefault();try{const blob=await mediaFetch(a.id),u=URL.createObjectURL(blob),dl=h('a');dl.href=u;dl.download=a.filename||'file';dl.click();setTimeout(()=>URL.revokeObjectURL(u),60000)}catch(e){toast(e.message)}};
    info.append(link,h('div','file-meta',fileSize(a.size||0)));card.append(info);el.append(card);
  }
}

function bindMessageActions(el,m){
  if(el._actionsBound)return;el._actionsBound=true;
  el.oncontextmenu=ev=>{ev.preventDefault();messageMenu(m,el)};
  el.ondblclick=ev=>{ev.preventDefault();messageMenu(m,el)};
  let hold=null,startX=0,startY=0,lastX=0,lastY=0,gesture=false,longPressed=false;
  el.addEventListener('touchstart',ev=>{
    const t=ev.touches[0];if(!t)return;
    startX=lastX=t.clientX;startY=lastY=t.clientY;gesture=true;longPressed=false;
    hold=setTimeout(()=>{hold=null;longPressed=true;gesture=false;messageMenu(m,el)},520);
  },{passive:true});
  el.addEventListener('touchmove',ev=>{
    if(!gesture)return;const t=ev.touches[0];if(!t)return;lastX=t.clientX;lastY=t.clientY;
    const dx=lastX-startX,dy=lastY-startY;
    if(Math.abs(dx)>12||Math.abs(dy)>12){if(hold){clearTimeout(hold);hold=null}}
    if(dx>8&&Math.abs(dx)>Math.abs(dy)*1.25){el.style.transform='translateX('+Math.min(48,dx*.32)+'px)';el.classList.add('swipe-hint')}
    else{el.style.transform='';el.classList.remove('swipe-hint')}
  },{passive:true});
  const finish=()=>{
    if(hold){clearTimeout(hold);hold=null}
    if(gesture&&!longPressed){const dx=lastX-startX,dy=lastY-startY;if(dx>68&&Math.abs(dy)<48){setReplyTo(m,el)}}
    gesture=false;el.style.transform='';el.classList.remove('swipe-hint');
  };
  ['touchend','touchcancel'].forEach(name=>el.addEventListener(name,finish,{passive:true}));
}


function parseMessageDate(value){
 const raw=String(value||'').trim();if(!raw)return null;
 const normalized=/[zZ]|[+-]\d{2}:?\d{2}$/.test(raw)?raw.replace(' ','T').replace(/([+-]\d{2})$/,'$1:00'):raw.replace(' ','T')+'Z';
 const d=new Date(normalized);return Number.isNaN(d.getTime())?null:d;
}
function dateKey(d){return d?d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0'):''}
function dateLabel(d){
 if(!d)return 'Без даты';
 const today=new Date(),yesterday=new Date();yesterday.setDate(today.getDate()-1);
 if(dateKey(d)===dateKey(today))return 'Сегодня';
 if(dateKey(d)===dateKey(yesterday))return 'Вчера';
 return d.toLocaleDateString('ru-RU',{day:'numeric',month:'long',year:'numeric'});
}
function monthKey(d){return d?d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0'):''}
function monthLabel(d){return d?d.toLocaleDateString('ru-RU',{month:'long',year:'numeric'}):'История'}
function syncMessageDateSeparators(box){
 const old=box.querySelectorAll('.chat-day-divider');old.forEach(x=>x.remove());
 const msgs=[...box.querySelectorAll('.msg')];
 let previous='';
 msgs.forEach(el=>{
   const d=parseMessageDate(el.dataset.createdAt||'');
   const key=dateKey(d);
   if(key&&key!==previous){
     const divider=h('div','chat-day-divider',dateLabel(d));
     divider.dataset.dateKey=key;
     el.before(divider);
   }
   if(key)previous=key;
 });
 updateChatDateNavigator(box);
}
function updateChatDateNavigator(box){
 const wrap=$('chatDateFloat'),label=$('chatDateLabel'),menu=$('chatDateMenu');
 if(!wrap||!label||!menu)return;
 const msgs=[...box.querySelectorAll('.msg[data-created-at]')];
 if(!msgs.length){wrap.classList.add('hidden');menu.classList.add('hidden');wrap.classList.remove('open');return}
 wrap.classList.remove('hidden');
 const boxRect=box.getBoundingClientRect();
 let active=msgs.find(el=>el.getBoundingClientRect().bottom>=boxRect.top+54)||msgs[msgs.length-1];
 const activeDate=parseMessageDate(active.dataset.createdAt);
 label.textContent=monthLabel(activeDate);
 const groups=new Map();
 msgs.forEach(el=>{
   const d=parseMessageDate(el.dataset.createdAt);if(!d)return;
   const k=monthKey(d);if(!groups.has(k))groups.set(k,{date:d,el,count:0});
   groups.get(k).count++;
 });
 const ordered=[...groups.entries()].reverse();
 const activeMonth=monthKey(activeDate);
 menu.innerHTML='';
 ordered.forEach(([key,item])=>{
   const b=h('button',key===activeMonth?'active':'');
   const name=h('span','',monthLabel(item.date));
   const count=h('small','',item.count+' сообщ.');
   b.append(name,count);
   b.onclick=()=>{
     item.el.scrollIntoView({behavior:'smooth',block:'start'});
     menu.classList.add('hidden');wrap.classList.remove('open');
     label.textContent=monthLabel(item.date);
   };
   menu.append(b);
 });
}
function initChatDateNavigator(){
 const box=$('messages'),wrap=$('chatDateFloat'),trigger=$('chatDateTrigger'),menu=$('chatDateMenu');
 if(!box||!wrap||!trigger||!menu||wrap.dataset.ready)return;
 wrap.dataset.ready='1';
 trigger.onclick=()=>{const open=menu.classList.contains('hidden');menu.classList.toggle('hidden',!open);wrap.classList.toggle('open',open)};
 box.addEventListener('scroll',()=>{if(!menu.classList.contains('hidden'))return;updateChatDateNavigator(box)},{passive:true});
 document.addEventListener('click',e=>{if(!wrap.contains(e.target)){menu.classList.add('hidden');wrap.classList.remove('open')}});
}

async function loadMessages(silent=false){if(messageLoadBusy){messageLoadQueued=true;if(!silent)messageLoadQueuedSilent=false;return}const sel=selected;if(!sel)return;messageLoadBusy=true;
 try{
 const seq=++messageLoadSeq;
 const d=await api('/api/messages/'+sel.id);if(!selected||selected.id!==sel.id||seq!==messageLoadSeq)return;
 const box=$('messages'),ms=d.messages.filter(m=>!hiddenMessages.includes(String(m.id))),newest=ms.length?ms[ms.length-1].id:0,prev=lastId,bottom=box.scrollHeight-box.scrollTop-box.clientHeight<120;
 // Initial load renders the history. Refreshes append only unseen IDs and update receipts.
 if(prev<0||!silent){
   // Слой частиц остаётся в DOM (при пересоздании анимации перезапускались бы) — убираем всё остальное
   [...box.children].forEach(c=>{if(!c.classList.contains('zero-particles')&&c.id!=='chatDateFloat'){if(c.dataset?.localPreviewUrl){URL.revokeObjectURL(c.dataset.localPreviewUrl);delete c.dataset.localPreviewUrl}c.remove()}});
   if(!ms.length)box.insertAdjacentHTML('afterbegin','<div class="note" style="margin:auto">'+ic('chat')+'<b>Здесь пока тихо</b><span>Напиши первое сообщение</span></div>');
   ms.forEach(m=>{const own=m.sender_id===me.id,el=h('div','msg'+(own?' mine':''));el.dataset.messageId=String(m.id);el.dataset.createdAt=m.created_at||'';if(m.client_id)el.dataset.clientId=m.client_id;renderMessageBody(m,el);renderAttachment(m,el);const tm=h('div','tm',fmt(m.created_at));if(own){const rc=h('span','receipt'+(m.read_at?' read':''),m.read_at?'✓✓':m.delivered_at?'✓✓':'✓');rc.title=m.read_at?'Прочитано':m.delivered_at?'Доставлено':'Отправлено';tm.append(rc)}el.append(tm);bindMessageActions(el,m);box.append(el)});
 }else{
   const note=box.querySelector('.note');if(note&&ms.length)note.remove();
   ms.forEach(m=>{const own=m.sender_id===me.id,key=String(m.id);let el=box.querySelector('.msg[data-message-id="'+key+'"]');
     if(!el&&m.client_id)el=box.querySelector('.msg[data-client-id="'+m.client_id+'"]');
     if(!el){el=h('div','msg'+(own?' mine':'')+' new');el.dataset.messageId=key;el.dataset.createdAt=m.created_at||'';renderMessageBody(m,el);renderAttachment(m,el);const tm=h('div','tm',fmt(m.created_at));if(own){const rc=h('span','receipt'+(m.read_at?' read':''),m.read_at?'✓✓':m.delivered_at?'✓✓':'✓');rc.title=m.read_at?'Прочитано':m.delivered_at?'Доставлено':'Отправлено';tm.append(rc)}el.append(tm);bindMessageActions(el,m);box.append(el)}
     else {el.dataset.messageId=key;el.dataset.createdAt=m.created_at||el.dataset.createdAt||'';el.dataset.clientId=m.client_id||el.dataset.clientId;el.classList.remove('pending','failed');bindMessageActions(el,m);if(m.attachment&&!el.dataset.attachmentId){el.querySelector('.local-preview')?.remove();el.querySelector('.file-card')?.remove();renderAttachment(m,el);el.dataset.attachmentId=String(m.attachment.id)}const retry=el.querySelector('.retry');if(retry)retry.remove();const tm=el.querySelector('.tm');if(tm)tm.textContent=fmt(m.created_at);if(own){let rc=el.querySelector('.receipt');if(!rc){rc=h('span','receipt');tm.append(rc)}rc.classList.toggle('read',!!m.read_at);rc.textContent=m.read_at||m.delivered_at?'✓✓':'✓';rc.title=m.read_at?'Прочитано':m.delivered_at?'Доставлено':'Отправлено'}}
   });
 }
 syncMessageDateSeparators(box);
 if(prev<0||!silent)syncParticleLayer();
 lastId=Math.max(lastId,newest);
 // Mark read only when the loaded window contains unread incoming messages.
 if(ms.some(m=>m.sender_id!==me.id&&!m.read_at)){try{await api('/api/messages/'+sel.id+'/read',{method:'POST'});if(!selected||selected.id!==sel.id||seq!==messageLoadSeq)return}catch(e){}}
 if(prev<0||bottom)box.scrollTop=box.scrollHeight;
 }finally{messageLoadBusy=false;if(messageLoadQueued){const nextSilent=messageLoadQueuedSilent;messageLoadQueued=false;messageLoadQueuedSilent=true;loadMessages(nextSilent).catch(()=>{})}else if(selected&&selected.id!==sel.id)loadMessages(false).catch(()=>{})}
}
$('sendBtn').onmousedown=e=>e.preventDefault();$('replyCancel').onclick=clearReply;
async function sendPending(receiver,body,clientId,el){
  el.classList.remove('failed');el.classList.add('pending');
  const retry=el.querySelector('.retry');if(retry)retry.remove();
  const tm=el.querySelector('.tm');if(tm)tm.textContent='Отправляется…';
  try{
    const result=await api('/api/messages',{method:'POST',body:JSON.stringify({receiver_id:Number(receiver),body,client_id:clientId})});
    if(!result.message||!result.message.id)throw Error('Сервер не подтвердил сохранение сообщения');
    el.dataset.messageId=String(result.message.id);
    el.classList.remove('pending','failed');
    if(tm)tm.textContent=fmt(result.message.created_at)+' ✓';
    if(selected&&Number(selected.id)===Number(receiver))await loadMessages(true);
    loadChats().catch(()=>{});
  }catch(err){
    el.classList.remove('pending');el.classList.add('failed');
    if(tm)tm.textContent='Не отправлено';
    let rb=el.querySelector('.retry');
    if(!rb){rb=h('button','retry','Повторить');rb.type='button';rb.onclick=()=>sendPending(receiver,body,clientId,el);el.append(rb)}
    toast(err.message)
  }
}
$('sendForm').onsubmit=e=>{e.preventDefault();if(!selected)return;if(selected.blocked_by_me||selected.blocked_me){toast('Переписка заблокирована');return}const input=$('message'),textBody=input.value.trim(),receiver=selected.id;if(!textBody)return;const body=replyingTo?'↪ '+replyingTo.sender+': '+replyingTo.quote.replace(/[\r\n]+/g,' ')+'\n\n'+textBody:textBody;input.value='';clearReply();const b=$('sendBtn');b.classList.remove('pop');void b.offsetWidth;b.classList.add('pop');const clientId=cid(),box=$('messages'),el=h('div','msg mine pending');el.dataset.clientId=clientId;el.dataset.createdAt=new Date().toISOString();renderMessageBody({body},el);el.append(h('div','tm','Отправляется…'));box.querySelector('.note')?.remove();box.append(el);box.scrollTop=box.scrollHeight;sendPending(receiver,body,clientId,el)};
$('fileBtn').onclick=()=>selected&&$('fileInput').click();

// Emoji picker — viewport-safe popover, preserving the input selection/caret.
(()=>{
 const btn=$('emojiBtn'),picker=$('emojiPicker'),input=$('message');let savedStart=0,savedEnd=0;
 const emojis='😀 😃 😄 😁 😆 😅 😂 🙂 🙃 😉 😊 😍 🥰 😎 🤔 🥳 😭 😡 🤯 🫡 👍 👎 👏 🙌 🤝 ❤️ 🧡 💛 💚 💙 💜 🖤 🤍 💔 🔥 ✨ ⭐ 🎉 🎂 🥺 😴 🤗 🤩 😇 😈 💀 🤣 😋 😘 🫶 💯 🚀'.split(' ');
 const place=()=>{const r=btn.getBoundingClientRect(),pad=10,w=Math.min(340,innerWidth-pad*2),hh=Math.min(440,innerHeight*.52,innerHeight-24);picker.style.width=w+'px';picker.style.maxHeight=hh+'px';const below=innerHeight-r.bottom,top0=below>=Math.min(hh,220)?r.bottom+8:r.top-hh-8;picker.style.top=Math.max(8,Math.min(top0,innerHeight-hh-8))+'px';picker.style.left=Math.max(8,Math.min(r.right-w,innerWidth-w-8))+'px';picker.style.right='auto';picker.style.bottom='auto'};
 emojis.forEach(e=>{const b=h('button','',e);b.type='button';b.onclick=()=>{const a=Math.min(savedStart,input.value.length),z=Math.min(savedEnd,input.value.length);input.value=input.value.slice(0,a)+e+input.value.slice(z);input.focus();const p=a+e.length;input.setSelectionRange(p,p);savedStart=savedEnd=p;picker.classList.add('hidden');input.dispatchEvent(new Event('input',{bubbles:true}))};picker.append(b)});
 btn.onclick=e=>{e.preventDefault();savedStart=input.selectionStart??input.value.length;savedEnd=input.selectionEnd??savedStart;const open=picker.classList.contains('hidden');picker.classList.toggle('hidden',!open);if(open)place()};
 ['keyup','click','select'].forEach(ev=>input.addEventListener(ev,()=>{savedStart=input.selectionStart??input.value.length;savedEnd=input.selectionEnd??savedStart}));
 addEventListener('resize',()=>{if(!picker.classList.contains('hidden'))place()});
 if(window.visualViewport){visualViewport.addEventListener('resize',()=>{if(!picker.classList.contains('hidden'))place()});visualViewport.addEventListener('scroll',()=>{if(!picker.classList.contains('hidden'))place()})}
 document.addEventListener('click',e=>{if(!picker.contains(e.target)&&e.target!==btn)picker.classList.add('hidden')});
})();

// ZERO circular video notes: one camera stream, stable recorder stream and explicit preview-before-send.
(()=>{
 let stream=null,rec=null,chunks=[],blob=null,recordStarted=0,tick=null,objectUrl='',facing='environment',starting=false;
 let audioTrack=null,canvas=null,canvasStream=null,recorderStream=null,drawFrame=0;
 const btn=$('circleBtn'),overlay=$('circlePreview'),video=$('circlePreviewVideo'),timer=$('circleTimer');
 const stopClock=()=>{if(tick){clearInterval(tick);tick=null}};
 const stopCamera=()=>{if(stream){stream.getVideoTracks().forEach(t=>{t.onended=null;t.stop()});stream=null}};
 const stopCapture=()=>{
  stopCamera();
  if(audioTrack){audioTrack.stop();audioTrack=null}
  if(canvasStream){canvasStream.getTracks().forEach(t=>t.stop());canvasStream=null}
  if(drawFrame){cancelAnimationFrame(drawFrame);drawFrame=0}
  recorderStream=null;canvas=null;
 };
 const releasePreview=()=>{video.pause();video.srcObject=null;video.removeAttribute('src');video.load();if(objectUrl){URL.revokeObjectURL(objectUrl);objectUrl=''}};
 const resetButton=()=>{btn.classList.remove('recording');btn.textContent='●';btn.title='Записать видеосообщение';btn.setAttribute('aria-label','Записать видеосообщение')};
 const resetUI=()=>{$('circleStop').classList.add('hidden');$('circleSwitch').classList.add('hidden');$('circleRetake').classList.add('hidden');$('circleSend').classList.add('hidden');$('circleRecDot').classList.add('hidden');$('circleCameraWrap').classList.remove('is-recording')};
 const clearTake=()=>{blob=null;chunks=[];releasePreview()};
 const hide=()=>overlay.classList.add('hidden');
 const clock=()=>{const n=Math.min(30,Math.floor((Date.now()-recordStarted)/1000));return '00:'+String(n).padStart(2,'0')};
 const drawCamera=()=>{
  if(!canvas||!video||!video.videoWidth||!video.videoHeight){drawFrame=requestAnimationFrame(drawCamera);return}
  const ctx=canvas.getContext('2d');const w=canvas.width,h=canvas.height,scale=Math.max(w/video.videoWidth,h/video.videoHeight),sw=w/scale,sh=h/scale,sx=(video.videoWidth-sw)/2,sy=(video.videoHeight-sh)/2;
  try{ctx.drawImage(video,sx,sy,sw,sh,0,0,w,h)}catch(e){}
  drawFrame=requestAnimationFrame(drawCamera);
 };
 const finish=()=>{
  stopClock();stopCapture();resetButton();
  const type=rec?.mimeType||'video/webm';blob=new Blob(chunks,{type});chunks=[];rec=null;
  if(blob.size<3000){toast('Запись слишком короткая');clearTake();hide();resetUI();return}
  if(blob.size>20*1024*1024){toast('Кружочек больше 20 МБ');clearTake();hide();resetUI();return}
  if(objectUrl)URL.revokeObjectURL(objectUrl);objectUrl=URL.createObjectURL(blob);
  video.srcObject=null;video.src=objectUrl;video.muted=false;video.controls=true;video.loop=false;video.currentTime=0;
  $('circleTitle').textContent='Предпросмотр';timer.textContent=clock();$('circleCameraWrap').classList.remove('is-recording');$('circleRecDot').classList.add('hidden');$('circleStop').classList.add('hidden');$('circleSwitch').classList.add('hidden');$('circleRetake').classList.remove('hidden');$('circleSend').classList.remove('hidden');$('circleCancel').textContent='Удалить';video.play().catch(()=>{});overlay.classList.remove('hidden');
 };
 const stopRecording=()=>{if(rec&&rec.state==='recording'){try{rec.stop()}catch(e){finish()}}};
 const start=async()=>{if(starting)return;starting=true;try{
  stopCapture();releasePreview();
  stream=await navigator.mediaDevices.getUserMedia({video:{facingMode:{ideal:facing},width:{ideal:480},height:{ideal:480}},audio:{echoCancellation:true,noiseSuppression:true}});
  audioTrack=stream.getAudioTracks()[0]||null;
  video.srcObject=stream;video.muted=true;video.controls=false;video.playsInline=true;await video.play().catch(()=>{});
  canvas=document.createElement('canvas');canvas.width=480;canvas.height=480;drawCamera();
  if(!canvas.captureStream)throw Error('Запись видео не поддерживается этим браузером');
  canvasStream=canvas.captureStream(24);recorderStream=new MediaStream([...canvasStream.getVideoTracks(),...(audioTrack?[audioTrack]:[])]);
  $('circleTitle').textContent='Камера готова';timer.textContent='00:00';$('circleCameraWrap').classList.add('is-recording');$('circleSwitch').classList.remove('hidden');$('circleStop').classList.remove('hidden');$('circleRecDot').classList.remove('hidden');$('circleRetake').classList.add('hidden');$('circleSend').classList.add('hidden');$('circleCancel').textContent='Отмена';overlay.classList.remove('hidden');
  chunks=[];const types=['video/webm;codecs=vp8,opus','video/webm;codecs=vp9,opus','video/webm','video/mp4'],mime=types.find(t=>MediaRecorder.isTypeSupported?.(t))||'';
  rec=new MediaRecorder(recorderStream,mime?{mimeType:mime}:undefined);rec.ondataavailable=e=>{if(e.data&&e.data.size)chunks.push(e.data)};
  rec.onerror=()=>{toast('Ошибка записи видеосообщения');stopClock();stopCapture();rec=null;clearTake();hide();resetUI();resetButton()};rec.onstop=finish;rec.start(250);recordStarted=Date.now();$('circleTitle').textContent='Идёт запись';btn.classList.add('recording');btn.textContent='■';btn.title='Остановить запись';
  tick=setInterval(()=>{timer.textContent=clock();if(Date.now()-recordStarted>=30000)stopRecording()},100);
  stream.getVideoTracks().forEach(t=>t.onended=()=>{if(rec?.state==='recording'){toast('Камера отключена');stopRecording()}});
  if(audioTrack)audioTrack.onended=()=>{if(rec?.state==='recording'){toast('Микрофон отключён');stopRecording()}};
 }catch(e){stopClock();stopCapture();resetButton();hide();resetUI();if(e.name==='NotAllowedError'||e.name==='PermissionDeniedError')toast('Разреши ZERO доступ к камере и микрофону');else if(e.name==='NotFoundError')toast('Камера или микрофон не найдены');else toast('Не удалось начать запись: '+(e.message||'ошибка'))}finally{starting=false}};
 const switchCamera=async()=>{
  if(!stream||starting)return;const nextFacing=facing==='environment'?'user':'environment';
  // Stop the previous camera before requesting the next one; the recorder keeps
  // its single canvas video track and audio track, so the recording is not lost.
  const old=stream;stream=null;video.pause();video.srcObject=null;old.getVideoTracks().forEach(t=>{t.onended=null;t.stop()});
  facing=nextFacing;$('circleSwitch').disabled=true;
  try{stream=await navigator.mediaDevices.getUserMedia({video:{facingMode:{ideal:facing},width:{ideal:480},height:{ideal:480}},audio:false});video.srcObject=stream;video.muted=true;await video.play().catch(()=>{});stream.getVideoTracks().forEach(t=>t.onended=()=>{if(rec?.state==='recording'){toast('Камера отключена');stopRecording()}})}
  catch(e){toast('Не удалось переключить камеру');stopRecording()}
  finally{$('circleSwitch').disabled=false}
 };
 const discard=()=>{stopClock();if(rec?.state==='recording'){rec.onstop=null;try{rec.stop()}catch(e){}}rec=null;stopCapture();clearTake();resetUI();hide();resetButton()};
 const retake=()=>{discard();start()};
 btn.onclick=()=>{if(rec?.state==='recording'){stopRecording();return}if(!selected){toast('Сначала открой чат');return}if(!window.isSecureContext||!navigator.mediaDevices?.getUserMedia||!window.MediaRecorder){toast('Запись кружочков доступна в поддерживаемом браузере по HTTPS');return}facing='environment';start()};
 $('circleStop').onclick=stopRecording;$('circleSwitch').onclick=switchCamera;
 $('circleCancel').onclick=discard;$('circleRetake').onclick=retake;
 $('circleSend').onclick=()=>{if(!blob||!selected)return;const receiver=selected.id,file=new File([blob],'circle-'+Date.now()+(blob.type.includes('mp4')?'.mp4':'.webm'),{type:blob.type||'video/webm'}),box=$('messages'),el=h('div','msg mine pending uploading'),wrap=h('div','circle-message'),v=h('video'),play=h('button','circle-play','▶'),localUrl=URL.createObjectURL(blob);
  v.src=localUrl;v.playsInline=true;v.preload='metadata';v.muted=false;play.type='button';play.setAttribute('aria-label','Воспроизвести видеосообщение');play.onclick=async()=>{if(v.paused){try{await v.play()}catch(e){toast('Не удалось воспроизвести видео')}}else v.pause()};v.onplay=()=>play.textContent='Ⅱ';v.onpause=()=>play.textContent='▶';v.onended=()=>play.textContent='▶';
  wrap.append(v,play);wrap.addEventListener("click",e=>{if(e.target!==play&&v.src)openCircleViewer(v)});el.dataset.localPreviewUrl=localUrl;el.append(wrap,h('div','tm','Подготовка к отправке'));box.querySelector('.note')?.remove();box.append(el);box.scrollTop=box.scrollHeight;discard();uploadMedia(file,receiver,cid(),el).then(ok=>{if(ok&&el.dataset.localPreviewUrl){URL.revokeObjectURL(el.dataset.localPreviewUrl);delete el.dataset.localPreviewUrl}});
 };
 overlay.addEventListener('click',e=>{if(e.target===overlay)discard()});addEventListener('pagehide',()=>{stopClock();stopCapture();if(objectUrl)URL.revokeObjectURL(objectUrl)});
})();

async function uploadMedia(file,receiver,clientId,el){
  el.classList.remove('failed');el.classList.add('pending','uploading');
  const retry=el.querySelector('.retry');if(retry)retry.remove();
  const tm=el.querySelector('.tm');if(tm)tm.textContent='Загрузка '+fileSize(file.size)+'…';
  try{
    const fd=new FormData();fd.append('file',file);fd.append('receiver_id',String(receiver));fd.append('client_id',clientId);
    const d=await new Promise((resolve,reject)=>{
      const xhr=new XMLHttpRequest();xhr.open('POST','/api/media/send');xhr.timeout=300000;
      if(token)xhr.setRequestHeader('Authorization','Bearer '+token);
      xhr.upload.onprogress=ev=>{if(ev.lengthComputable&&tm)tm.textContent='Загрузка '+Math.round(ev.loaded/ev.total*100)+'%'};
      xhr.onload=()=>{
        let data={};try{data=JSON.parse(xhr.responseText)}catch{}
        if(xhr.status>=200&&xhr.status<300&&data.message?.id)resolve(data);
        else reject(Error(data.error||(xhr.status===413?'Файл превышает допустимый размер':'Не удалось загрузить файл')));
      };
      xhr.onerror=()=>reject(Error('Соединение прервано во время загрузки'));
      xhr.ontimeout=()=>reject(Error('Загрузка заняла слишком много времени. Попробуй ещё раз'));
      xhr.onabort=()=>reject(Error('Загрузка отменена'));xhr.send(fd);
    });
    el.classList.remove('pending','uploading','failed');el.dataset.messageId=String(d.message.id);
    if(tm)tm.textContent=fmt(d.message.created_at)+' ✓';
    if(selected&&Number(selected.id)===Number(receiver))await loadMessages(true);
    loadChats().catch(()=>{});
    return true;
  }catch(err){
    el.classList.remove('pending','uploading');el.classList.add('failed');
    if(tm)tm.textContent='Ошибка загрузки';
    let rb=el.querySelector('.retry');
    if(!rb){rb=h('button','retry','Повторить');rb.type='button';rb.onclick=()=>uploadMedia(file,receiver,clientId,el).then(ok=>{if(ok&&el.dataset.localPreviewUrl){URL.revokeObjectURL(el.dataset.localPreviewUrl);delete el.dataset.localPreviewUrl}});el.append(rb)}
    toast(err.message);return false;
  }
}
let voiceRecorder=null,voiceStream=null,voiceChunks=[],voiceTicker=null,voiceStartedAt=0,voiceReceiverId=null,voiceAnalyser=null,voiceAudioContext=null,voiceSource=null,voiceFrame=0;
function voiceClock(){const sec=Math.max(0,Math.floor((Date.now()-voiceStartedAt)/1000));return String(Math.floor(sec/60)).padStart(2,'0')+':'+String(sec%60).padStart(2,'0')}
function buildVoiceWave(){const wave=$('voiceWave');wave.innerHTML='';for(let i=0;i<48;i++){const b=h('i');b.style.height='4px';wave.append(b)}return [...wave.children]}
let voiceBars=[];
let voiceLastWaveAt=0;
function animateVoiceWave(){
  if(!voiceAnalyser||!voiceBars.length)return;
  const now=performance.now();
  if(now-voiceLastWaveAt>55){
    voiceLastWaveAt=now;
    const data=new Uint8Array(voiceAnalyser.fftSize);voiceAnalyser.getByteTimeDomainData(data);
    let sum=0;for(let i=0;i<data.length;i++){const v=(data[i]-128)/128;sum+=v*v}
    const rms=Math.sqrt(sum/data.length),height=Math.max(4,Math.min(32,4+rms*115));
    for(let i=0;i<voiceBars.length-1;i++)voiceBars[i].style.height=voiceBars[i+1].style.height;
    voiceBars[voiceBars.length-1].style.height=height+'px';
  }
  voiceFrame=requestAnimationFrame(animateVoiceWave);
}
function stopVoiceMeter(){
  if(voiceFrame)cancelAnimationFrame(voiceFrame);voiceFrame=0;voiceBars=[];voiceLastWaveAt=0;
  if(voiceAudioContext){try{voiceAudioContext.close()}catch(e){}}
  voiceAudioContext=null;voiceAnalyser=null;voiceSource=null;
  $('voiceMeter')?.classList.remove('active');
  if($('voiceTime'))$('voiceTime').textContent='00:00';
}
function resetVoiceUI(){const b=$('voiceBtn');b.classList.remove('recording');b.title='Записать голосовое сообщение';b.setAttribute('aria-label','Записать голосовое сообщение');b.innerHTML='<svg class="ic"><use href="#i-mic"/></svg>';if(voiceTicker){clearInterval(voiceTicker);voiceTicker=null}stopVoiceMeter()}
async function startVoiceRecording(){
  if(!selected)return;
  voiceReceiverId=selected.id;
  if(!window.isSecureContext||!navigator.mediaDevices?.getUserMedia){toast('Для микрофона открой ZERO по защищённому HTTPS-адресу');return}
  if(!window.MediaRecorder){toast('Запись голоса не поддерживается этим браузером');return}
  try{
    // getUserMedia после нажатия кнопки вызывает системный запрос Android/Chrome.
    voiceStream=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:true}});
    voiceChunks=[];
    const types=['audio/webm;codecs=opus','audio/ogg;codecs=opus','audio/mp4'];
    const mime=types.find(t=>MediaRecorder.isTypeSupported?.(t))||'';
    voiceRecorder=new MediaRecorder(voiceStream,mime?{mimeType:mime}:undefined);
    try{
      const AC=window.AudioContext||window.webkitAudioContext;
      if(AC){voiceAudioContext=new AC();voiceAnalyser=voiceAudioContext.createAnalyser();voiceAnalyser.fftSize=128;voiceAnalyser.smoothingTimeConstant=.72;voiceSource=voiceAudioContext.createMediaStreamSource(voiceStream);voiceSource.connect(voiceAnalyser);voiceBars=buildVoiceWave();if(voiceAudioContext.state==='suspended')await voiceAudioContext.resume();animateVoiceWave()}
    }catch(e){voiceAnalyser=null;voiceBars=[];buildVoiceWave()}
    voiceRecorder.ondataavailable=e=>{if(e.data&&e.data.size)voiceChunks.push(e.data)};
    voiceRecorder.onerror=()=>{toast('Не удалось записать голосовое сообщение');voiceStream?.getTracks().forEach(t=>t.stop());voiceStream=null;voiceRecorder=null;voiceReceiverId=null;resetVoiceUI()};
    voiceRecorder.onstop=()=>{
      const actualType=voiceRecorder?.mimeType||mime||'audio/webm';const blob=new Blob(voiceChunks,{type:actualType});
      voiceStream?.getTracks().forEach(t=>t.stop());voiceStream=null;voiceRecorder=null;voiceChunks=[];resetVoiceUI();
      if(blob.size<1200){toast('Запись слишком короткая');return}if(blob.size>MAX_VOICE_BYTES){toast('Голосовое сообщение слишком большое');return}
      const ext=actualType.includes('ogg')?'ogg':actualType.includes('mp4')?'m4a':'webm';const file=new File([blob],'voice-'+Date.now()+'.'+ext,{type:actualType.split(';')[0]});const receiver=voiceReceiverId;voiceReceiverId=null;if(!receiver)return;
      const el=h('div','msg mine pending uploading');const player=h('div','file-card','🎙 Голосовое сообщение · '+voiceClock());el.append(player,h('div','tm','Отправка голосового…'));
      if(selected&&Number(selected.id)===Number(receiver)){const box=$('messages');box.querySelector('.note')?.remove();box.append(el);box.scrollTop=box.scrollHeight}else{toast('Отправляю голосовое в чат, где началась запись');}
      uploadMedia(file,receiver,cid(),el)
    };
    voiceStream.getAudioTracks().forEach(t=>{t.onended=()=>{if(voiceRecorder?.state==='recording'){toast('Запись прервана');voiceRecorder.stop()}}});
    voiceStartedAt=Date.now();voiceRecorder.start(250);
    $('voiceMeter').classList.add('active');$('voiceTime').textContent='00:00';
    const b=$('voiceBtn');b.classList.add('recording');b.title='Остановить запись · '+voiceClock();b.setAttribute('aria-label','Остановить запись и отправить');b.innerHTML='<span style="font-size:11px;font-weight:700">●</span>';
    voiceTicker=setInterval(()=>{if(voiceRecorder?.state==='recording'){const time=voiceClock();b.title='Остановить запись · '+time;$('voiceTime').textContent=time}},250)
  }catch(err){
    voiceStream?.getTracks().forEach(t=>t.stop());voiceStream=null;voiceRecorder=null;voiceReceiverId=null;resetVoiceUI();
    if(err.name==='NotAllowedError'||err.name==='PermissionDeniedError')toast('Браузер заблокировал микрофон для ZERO. Сбрось запрет в разрешениях сайта и нажми микрофон снова.');
    else if(err.name==='NotFoundError')toast('Микрофон не найден на устройстве');
    else if(err.name==='NotReadableError')toast('Микрофон занят другим приложением');
    else toast('Не удалось включить микрофон: '+(err.message||'проверь разрешения'));
  }
}
const MAX_VOICE_BYTES=25*1024*1024;
let voiceStarting=false;
$('voiceBtn').onclick=()=>{
  if(voiceRecorder?.state==='recording'){voiceRecorder.stop();return}
  if(!selected){toast('Сначала открой чат');return}
  if(!window.isSecureContext||!navigator.mediaDevices?.getUserMedia){toast('Для микрофона нужен защищённый HTTPS-адрес');return}
  if(voiceStarting)return;voiceStarting=true;
  // getUserMedia вызывается непосредственно после нажатия кнопки.
  startVoiceRecording().finally(()=>{voiceStarting=false});
};
$('fileInput').onchange=e=>{const file=e.target.files&&e.target.files[0];e.target.value='';if(!file||!selected)return;const receiver=selected.id,box=$('messages'),el=h('div','msg mine pending uploading'),clientId=cid();el.dataset.clientId=clientId;if(file.type.startsWith('image/')){const im=h('img','media-preview local-preview');im.src=URL.createObjectURL(file);el.append(im)}else if(file.type.startsWith('video/')){const vv=h('video','media-video local-preview');vv.src=URL.createObjectURL(file);vv.controls=true;el.append(vv)}else if(file.type.startsWith('audio/')){el.append(h('div','file-card','🎙 '+file.name))}else{const card=h('div','file-card');card.append(h('div','av','▤'),h('div','',file.name));el.append(card)}el.append(h('div','tm','Загрузка '+fileSize(file.size)+'…'));box.querySelector('.note')?.remove();box.append(el);box.scrollTop=box.scrollHeight;uploadMedia(file,receiver,clientId,el)};

/* profile */
function closeProf(){$('prof').classList.add('hidden')}
$('profBg').onclick=closeProf;$('profX').onclick=closeProf;addEventListener('keydown',e=>{if(e.key==='Escape')closeProf()});
$('peerBtn').onclick=()=>selected&&!selected.isSaved&&openProfile(selected.id);
$('savedOpen').onclick=()=>openUser(savedUser());$('meBtn').onclick=()=>openProfile(me.id);
async function openProfile(id){const sh=$('prof');sh.classList.remove('hidden');$('profForm').classList.add('hidden');$('profBody').innerHTML='<div class="pbody"><div class="av xl sk"></div><h2 class="sk">&nbsp;</h2></div>';
try{if(Number(id)===Number(me.id))await heartbeat();const profile=(await api('/api/profile/'+id)).profile;if(Number(id)===Number(me.id))profile.is_online=true;showProf(profile)}catch(x){closeProf();toast(x.message)}}
// Manage the users blocked by the current account.
$('blockedBtn').onclick=async()=>{
 try{
  const data=await api('/api/blocks');
  const overlay=h('div','sheet'),bg=h('div','sheet-bg'),panel=h('div','panel');overlay.style.zIndex=55;overlay.append(bg,panel);bg.onclick=()=>overlay.remove();
  const head=h('div','th-top');head.append(h('b','','Заблокированные'));const close=h('button','icon-btn','✕');close.type='button';close.onclick=()=>overlay.remove();head.append(close);panel.append(head);
  const list=h('div','th-list');panel.append(list);
  const rows=data.users||[];
  if(!rows.length)list.append(h('div','muted','Ты пока никого не заблокировал.'));
  rows.forEach(u=>{const line=h('div','it');const label=h('span','',u.display_name||u.username);const un=h('button','btn','Разблокировать');un.type='button';un.onclick=async()=>{if(!confirm('Разблокировать '+(u.display_name||u.username)+'?'))return;try{await api('/api/block/'+u.id,{method:'DELETE'});line.remove();toast('Пользователь разблокирован');if(!list.querySelector('.it'))list.append(h('div','muted','Список пуст.'));await Promise.all([loadUsers(),loadChats()])}catch(e){toast(e.message)}};line.append(label,un);list.append(line)});
  document.body.append(overlay);
 }catch(e){toast('Не удалось загрузить список: '+e.message)}
};
function row(l,v){const r=h('div','row');r.append(h('small','',l),h('div','',v));return r}
function showProf(u){curProf=u;const own=u.id===me.id,b=$('profBody');document.documentElement.style.setProperty('--avatar-ring-color',u.avatar_ring_color||'#8064bd');document.documentElement.style.setProperty('--avatar-ring-opacity',String((u.avatar_ring_opacity??1)*100)+'%');document.documentElement.style.setProperty('--avatar-ring-width',(u.avatar_ring_width??5)+'px');b.innerHTML='';$('profForm').classList.add('hidden');
const w=h('div','profile-hero'),cover=h('div','profile-cover');if(u.cover_data&&/^data:image\/(png|jpeg|webp);base64,/.test(u.cover_data)){const ci=h('img');ci.alt='Обложка профиля';ci.src=u.cover_data;cover.append(ci);}w.append(cover);const aw=h('div','profile-avatar-wrap'),av=h('div','av xl');paint(av,u);aw.append(av);w.append(aw,h('h2','',nm(u)),h('div','muted','@'+u.username));
const ps=presenceInfo(u),chip=h('div','presence-chip'),dot=h('span','presence-dot '+(ps.online?'online':'offline'));dot.style.color=ps.color;dot.style.background=ps.color;const label=h('span','',ps.text);label.style.color='var(--tx)';chip.append(dot,label);w.append(chip);
const c=h('div','pcard'),d=new Date(String(u.created_at).replace(' ','T')+'Z');
c.append(row('О себе',u.bio||'Пока ничего не написано'),row('Подпись',u.status||'Не указана'),row('В ZERO с',isNaN(d)?'—':d.toLocaleDateString('ru-RU',{day:'numeric',month:'long',year:'numeric'})));w.append(c);
if(own){const previews=h('div','pcard');previews.append(row('Когда ты в сети',u.online_text||'В сети'),row('Когда тебя нет',u.offline_text||'Не в сети'));const colorRows=previews.querySelectorAll('.row');if(colorRows[0]){colorRows[0].style.borderLeft='3px solid '+(u.online_color||'#62dfa0');colorRows[0].style.paddingLeft='10px'}if(colorRows[1]){colorRows[1].style.borderLeft='3px solid '+(u.offline_color||'#a69bbd');colorRows[1].style.paddingLeft='10px'}w.append(previews);const info=h('div','hint','Каждый человек выбирает сам, видеть ли пользовательские статусы. Если отключит их, вместо чужих будет видеть свой настроенный вариант.');w.append(info)}
const bt=h('button','btn primary');if(own){bt.innerHTML=ic('edit')+' ';bt.append('Настроить профиль и статусы');bt.onclick=editProf}else{
bt.append(u.blocked_by_me?'Разблокировать':'Заблокировать');bt.classList.toggle('danger',!u.blocked_by_me);
bt.onclick=async()=>{try{if(u.blocked_by_me){await api('/api/block/'+u.id,{method:'DELETE'});u.blocked_by_me=false;toast('Пользователь разблокирован')}else{if(!confirm('Заблокировать '+nm(u)+'?'))return;await api('/api/block/'+u.id,{method:'POST'});u.blocked_by_me=true;toast('Пользователь заблокирован')}await Promise.all([loadUsers(),loadChats()]);showProf(u)}catch(e){toast(e.message)}};
const msgBtn=h('button','btn','Написать сообщение');msgBtn.disabled=!!(u.blocked_by_me||u.blocked_me);msgBtn.style.opacity=msgBtn.disabled?'.45':'1';msgBtn.onclick=()=>{closeProf();if(!selected||selected.id!==u.id)openUser(users.find(x=>x.id===u.id)||u)};w.append(msgBtn)
}if(own)mountEmailCard(w);w.append(bt);b.append(w)}
function editProf(){$('pfName').value=curProf.display_name||'';$('pfStatus').value=curProf.status||'';$('pfBio').value=curProf.bio||'';$('pfOnlineText').value=curProf.online_text||'';$('pfOfflineText').value=curProf.offline_text||'';$('pfOnlineColor').value=curProf.online_color||'#62dfa0';$('pfOfflineColor').value=curProf.offline_color||'#a69bbd';$('pfShareStatus').checked=!!curProf.show_custom_statuses;myProf=curProf;syncAnimationEditor();$('pfReceiptColor').value=curProf.receipt_read_color||'#c6a8ff';applyReceiptReadColor(curProf.receipt_read_color||'#c6a8ff');$('pfAnimationOptions').classList.add('hidden');$('pfAnimationsExpand').setAttribute('aria-expanded','false');$('pfRingColor').value=curProf.avatar_ring_color||'#8064bd';$('pfRingOpacity').value=curProf.avatar_ring_opacity??1;$('pfRingWidth').value=curProf.avatar_ring_width??5;$('pfAvatarFile').value='';$('pfCoverFile').value='';$('profBody').innerHTML='';$('profForm').classList.remove('hidden')}

function readProfileImage(input,key){
 input.onchange=()=>{
  const f=input.files&&input.files[0];if(!f)return;
  if(!['image/png','image/jpeg','image/webp'].includes(f.type)){toast('Выбери PNG, JPG или WebP');input.value='';return}
  if(f.size>8*1024*1024){toast('Изображение должно быть не больше 8 МБ');input.value='';return}
  const r=new FileReader();
  r.onload=()=>{
   const im=new Image();
   im.onload=()=>{
    const avatar=key==='avatar_data',maxW=avatar?256:1600,maxH=avatar?256:1000;
    let scale=Math.min(1,maxW/im.width,maxH/im.height);
    let w=Math.max(1,Math.round(im.width*scale)),hh=Math.max(1,Math.round(im.height*scale));
    const c=document.createElement('canvas'),x=c.getContext('2d',{alpha:false});
    x.imageSmoothingEnabled=true;x.imageSmoothingQuality='high';
    if(avatar){
      c.width=256;c.height=256;
      const coverScale=Math.max(256/im.width,256/im.height),dw=im.width*coverScale,dh=im.height*coverScale;
      x.drawImage(im,(256-dw)/2,(256-dh)/2,dw,dh);
    }else{
      c.width=w;c.height=hh;x.drawImage(im,0,0,w,hh);
    }
    const limit=avatar?190000:780000;
    let quality=avatar?0.78:0.84,data=c.toDataURL('image/jpeg',quality);
    while(data.length>limit&&quality>0.5){quality-=0.06;data=c.toDataURL('image/jpeg',quality)}
    while(data.length>limit&&!avatar&&w>700){
      w=Math.round(w*.82);hh=Math.round(hh*.82);c.width=w;c.height=hh;
      x.drawImage(im,0,0,w,hh);data=c.toDataURL('image/jpeg',0.66);
    }
    if(data.length>limit){toast('Не удалось достаточно сжать изображение. Выбери фото поменьше.');return}
    curProf[key]=data;
    toast(avatar?'Фото выбрано — нажми «Сохранить»':'Обложка обработана без искажения пропорций — нажми «Сохранить»');
   };
   im.onerror=()=>toast('Не удалось открыть изображение');
   im.src=String(r.result||'');
  };
  r.onerror=()=>toast('Не удалось прочитать изображение');
  r.readAsDataURL(f);
 };
}
readProfileImage($('pfAvatarFile'),'avatar_data');readProfileImage($('pfCoverFile'),'cover_data');
$('pfReset').onclick=()=>{$('pfOnlineText').value='';$('pfOfflineText').value='';$('pfOnlineColor').value='#62dfa0';$('pfOfflineColor').value='#a69bbd';$('pfShareStatus').checked=true;toast('Статусы возвращены к стандартным')};
$('pfCancel').onclick=()=>showProf(curProf);
$('profForm').onsubmit=async e=>{e.preventDefault();const b=$('pfSave');b.classList.add('loading');
try{const d=await api('/api/me',{method:'PUT',body:JSON.stringify({display_name:$('pfName').value,status:$('pfStatus').value,bio:$('pfBio').value,online_text:$('pfOnlineText').value,offline_text:$('pfOfflineText').value,online_color:$('pfOnlineColor').value,offline_color:$('pfOfflineColor').value,show_custom_statuses:$('pfShareStatus').checked,animations_enabled:!$('pfAnimations').checked,animations_config:Object.fromEntries([...document.querySelectorAll('[data-animation]')].map(x=>[x.dataset.animation,x.checked])),avatar_data:curProf.avatar_data||'',cover_data:curProf.cover_data||'',avatar_ring_color:$('pfRingColor').value,avatar_ring_opacity:Number($('pfRingOpacity').value),avatar_ring_width:Number($('pfRingWidth').value),receipt_read_color:$('pfReceiptColor').value})});myProf=d.profile;applyAnimationPreference(d.profile.animations_enabled,d.profile.animations_config);applyReceiptReadColor(d.profile.receipt_read_color);paintMe();showProf(d.profile);toast('Профиль сохранён')}catch(x){toast(x.message)}finally{b.classList.remove('loading')}};
function logoutLocal(){removeParticleLayer();token='';me=null;myProf=null;selected=null;users=[];usersSig='';chats=[];chatsSig='';storageRemove('nx_token');storageRemove('nx_user');if(timer)clearInterval(timer);closeProf();$('q').value='';$('dialog').classList.add('hidden');$('empty').classList.remove('hidden');$('shell').classList.remove('chat-open');$('shell').classList.add('hidden');const a=$('auth');a.classList.remove('hidden','view-in');void a.offsetWidth;a.classList.add('view-in')}

// Уведомления можно включать и выключать в любой момент.
(()=>{
  const top=document.querySelector('.side-top');if(!top)return;
  const b=h('button','icon-btn');
  b.type='button';b.id='notificationsToggle';
  const draw=()=>{
    const on=notificationsEnabled();
    b.innerHTML=ic(on?'bell':'bell-off');
    b.title=on?'Отключить уведомления':'Включить уведомления';
    b.setAttribute('aria-label',b.title);
    b.setAttribute('aria-pressed',String(on));
    b.classList.toggle('is-on',on);
  };
  b.onclick=async()=>{
    if(notificationsEnabled()){
      storageSet('zero_notifications','0');
      draw();toast('Уведомления отключены');return;
    }
    if(!('Notification'in window)){toast('Уведомления не поддерживаются браузером');return}
    if(Notification.permission==='denied'){toast('Разреши уведомления ZERO в настройках сайта браузера');return}
    let permission=Notification.permission;
    if(permission!=='granted')permission=await Notification.requestPermission();
    if(permission==='granted'){
      storageSet('zero_notifications','1');draw();
      toast('Уведомления включены');pollNotifications();
    }else toast('Разрешение на уведомления не выдано');
  };
  draw();top.append(b);
})();

async function performLogout(){
  try{await api('/api/logout',{method:'POST'})}catch(e){}
  logoutLocal();
}
$('logout').onclick=()=>{
  showActionConfirm(
    'Выйти из аккаунта?',
    'Ты действительно хочешь выйти из своего аккаунта ZERO? Для продолжения потребуется снова войти',
    'Выйти',
    performLogout,
    true
  );
};
/* ===== почта и восстановление пароля ===== */
function resetTokenFromHash(){const m=/^#reset=([A-Za-z0-9_-]{20,100})$/.exec(location.hash);return m?m[1]:''}
let resetToken='';
function authView(v){
  $('tabs').classList.toggle('hidden',v!=='main');
  $('authForm').classList.toggle('hidden',v!=='main');
  $('forgotForm').classList.toggle('hidden',v!=='forgot');
  $('regCodeForm').classList.toggle('hidden',v!=='regcode');
  $('resetForm').classList.toggle('hidden',v!=='reset');
  if(v==='main'){mode(false);return}
  const T={forgot:['Восстановление доступа','Укажи почту, привязанную к аккаунту'],reset:['Новый пароль','Придумай новый пароль для входа'],regcode:['Подтверди почту','Введи код из письма']}[v];
  $('authTitle').textContent=T[0];$('authSub').textContent=T[1];
  const f=$('authHead');f.classList.remove('swap');void f.offsetWidth;f.classList.add('swap');
}
let signupEmail='',rcTimer=null;
function rcCooldown(sec){clearInterval(rcTimer);const b=$('rcAgain');b.disabled=true;const t=()=>{if(sec<=0){clearInterval(rcTimer);b.disabled=false;b.textContent='Отправить код ещё раз';return}b.textContent='Отправить ещё раз через '+sec+' с';sec--};t();rcTimer=setInterval(t,1000)}
async function startSignup(){
  const d=await api('/api/register/start',{method:'POST',body:JSON.stringify({username:$('username').value.trim(),password:$('password').value,email:$('regEmail').value.trim()})});
  signupEmail=d.email;$('rcHint').textContent='Код отправлен на '+d.email+'. Он действует 10 минут. Загляни и в «Спам».';$('rcCode').value='';$('rcMsg').textContent='';authView('regcode');rcCooldown(d.resend_in||60);$('rcCode').focus();
}
$('rcBack').onclick=()=>{clearInterval(rcTimer);authView('main');mode(true)};
$('rcAgain').onclick=async()=>{if(busy)return;busy=true;const m=$('rcMsg');m.className='err';m.textContent='';
  try{const d=await api('/api/register/start',{method:'POST',body:JSON.stringify({username:$('username').value.trim(),password:$('password').value,email:signupEmail})});rcCooldown(d.resend_in||60)}catch(x){m.textContent=x.message}finally{busy=false}};
$('regCodeForm').onsubmit=async e=>{e.preventDefault();if(busy)return;busy=true;const b=$('rcBtn'),m=$('rcMsg');b.classList.add('loading');m.className='err';m.textContent='';
  try{const d=await api('/api/register/confirm',{method:'POST',body:JSON.stringify({email:signupEmail,code:$('rcCode').value.trim()})});clearInterval(rcTimer);token=d.token;me=d.user;storageSet('nx_token',token);storageSet('nx_user',JSON.stringify(me));$('password').value='';await enter()}
  catch(x){m.textContent=x.message}finally{busy=false;b.classList.remove('loading')}};
function leaveReset(){resetToken='';if(location.hash)history.replaceState(null,'',location.pathname+location.search);authView('main')}
$('forgotLink').onclick=()=>{$('fpMsg').textContent='';$('fpMsg').className='err';authView('forgot')};
$('fpBack').onclick=leaveReset;$('rpBack').onclick=leaveReset;
$('forgotForm').onsubmit=async e=>{e.preventDefault();if(busy)return;busy=true;const b=$('fpBtn'),m=$('fpMsg');b.classList.add('loading');m.className='err';m.textContent='';
  try{const d=await api('/api/password/forgot',{method:'POST',body:JSON.stringify({email:$('fpEmail').value.trim()})});m.className='err ok';m.textContent=d.message}
  catch(x){m.textContent=x.message}finally{busy=false;b.classList.remove('loading')}};
async function initReset(){
  resetToken=resetTokenFromHash();if(!resetToken)return;
  if(me||token)logoutLocal();
  $('rpMsg').textContent='';$('rpMsg').className='err';$('rpPass').value='';$('rpPass2').value='';
  try{await api('/api/password/reset/check',{method:'POST',body:JSON.stringify({token:resetToken})});authView('reset')}
  catch(x){history.replaceState(null,'',location.pathname+location.search);resetToken='';authView('forgot');const m=$('fpMsg');m.className='err';m.textContent=x.message+'. Запроси новую ссылку'}
}
$('resetForm').onsubmit=async e=>{e.preventDefault();if(busy)return;const m=$('rpMsg');m.className='err';m.textContent='';
  const p1=$('rpPass').value,p2=$('rpPass2').value;
  if(p1.length<6){m.textContent='Пароль должен быть не короче 6 символов';return}
  if(p1!==p2){m.textContent='Пароли не совпадают';return}
  busy=true;const b=$('rpBtn');b.classList.add('loading');
  try{await api('/api/password/reset',{method:'POST',body:JSON.stringify({token:resetToken,password:p1})});$('rpPass').value='';$('rpPass2').value='';leaveReset();$('authSub').textContent='Пароль изменён — войди с новым паролем';toast('Пароль изменён. Войди с новым паролем')}
  catch(x){m.textContent=x.message}finally{busy=false;b.classList.remove('loading')}};
addEventListener('hashchange',()=>{if(resetTokenFromHash())initReset()});

function mountEmailCard(w){
  const c=h('div','pcard'),r=row('Электронная почта','Загрузка…'),val=r.lastChild;c.append(r);
  const act=h('button','link-btn','');act.type='button';act.style.paddingBottom='14px';act.classList.add('hidden');c.append(act);w.append(c);
  api('/api/email').then(st=>{
    val.textContent=st.email?st.email+' · Подтверждена':'Не привязана';
    if(st.pending_email)val.append(h('div','hint','Ожидает подтверждения: '+st.pending_email));
    act.textContent=st.email?'Изменить почту':'Привязать почту';act.classList.remove('hidden');act.onclick=()=>openEmailPanel(st);
  }).catch(()=>{val.textContent='Не удалось загрузить'});
}
function openEmailPanel(st){
  const b=$('profBody');b.innerHTML='';$('profForm').classList.add('hidden');
  const w=h('div','pbody mail-panel'),msg=h('div','err','');
  w.append(h('h2','','Электронная почта'));
  w.append(h('p','muted',st.email?('Сейчас привязана: '+st.email+'. Новый адрес заменит её только после подтверждения кодом.'):'Почта нужна, чтобы восстановить доступ к аккаунту, если забудешь пароль.'));
  if(st.configured===false)w.append(h('div','hint','Отправка писем на сервере пока не настроена — код отправить не получится.'));
  const f1=h('form',''),l1=h('label','','Адрес почты'),i1=h('input','');i1.id='mailInput';l1.htmlFor='mailInput';i1.type='email';i1.maxLength=254;i1.placeholder='name@example.com';i1.autocomplete='email';i1.autocapitalize='none';i1.required=true;
  const s1=h('button','btn primary');s1.style.marginTop='18px';s1.append(h('span','','Отправить код'));f1.append(l1,i1,s1);
  const f2=h('form','hidden'),l2=h('label','','Код из письма'),i2=h('input','');i2.id='mailCode';l2.htmlFor='mailCode';i2.inputMode='numeric';i2.maxLength=6;i2.autocomplete='one-time-code';i2.placeholder='123456';i2.required=true;
  const hint2=h('div','hint',''),s2=h('button','btn primary');s2.style.marginTop='18px';s2.append(h('span','','Подтвердить'));
  const again=h('button','link-btn','Отправить код ещё раз'),other=h('button','link-btn','Указать другой адрес');again.type='button';other.type='button';
  f2.append(l2,i2,hint2,s2,again,other);
  const back=h('button','link-btn','← Назад к профилю');back.type='button';back.onclick=()=>{clearInterval(cd);showProf(curProf)};
  w.append(f1,f2,msg,back);b.append(w);
  let sentTo='',cd=null,sending=false;
  const startCooldown=sec=>{clearInterval(cd);again.disabled=true;const tickCd=()=>{if(sec<=0){clearInterval(cd);again.disabled=false;again.textContent='Отправить код ещё раз';return}again.textContent='Отправить ещё раз через '+sec+' с';sec--};tickCd();cd=setInterval(tickCd,1000)};
  const send=async(email,btn)=>{if(sending)return;sending=true;msg.className='err';msg.textContent='';btn.classList.add('loading');
    try{const d=await api('/api/email/request',{method:'POST',body:JSON.stringify({email})});sentTo=d.email;hint2.textContent='Код отправлен на '+d.email+'. Он действует 10 минут. Загляни и в «Спам».';f1.classList.add('hidden');f2.classList.remove('hidden');i2.value='';i2.focus();startCooldown(d.resend_in||60)}
    catch(x){msg.textContent=x.message}finally{sending=false;btn.classList.remove('loading')}};
  f1.onsubmit=e=>{e.preventDefault();send(i1.value.trim(),s1)};
  again.onclick=()=>send(sentTo,again);
  other.onclick=()=>{clearInterval(cd);f2.classList.add('hidden');f1.classList.remove('hidden');msg.textContent='';i1.focus()};
  f2.onsubmit=async e=>{e.preventDefault();if(sending)return;sending=true;msg.className='err';msg.textContent='';s2.classList.add('loading');
    try{await api('/api/email/confirm',{method:'POST',body:JSON.stringify({code:i2.value.trim()})});clearInterval(cd);toast('Почта подтверждена');showProf(curProf)}
    catch(x){msg.textContent=x.message}finally{sending=false;s2.classList.remove('loading')}};
  if(st.pending_email){sentTo=st.pending_email;hint2.textContent='Код отправлен на '+sentTo+'. Введи его ниже.';f1.classList.add('hidden');f2.classList.remove('hidden');again.disabled=false}
}
if(resetTokenFromHash())initReset();else if(token&&me)enter();

/* ZERO Theme Studio v0.8 — темы хранятся в браузере, сервер и БД не затрагиваются */
(()=>{
const DEF={a1:'#8064bd',a2:'#625a91',tx:'#eeedf4',mtx:'#f0eef6',other:'#282733',bubOp:1,bgMode:'default',bg1:'#101016',bg2:'#1a1922',angle:135,img:'',dim:.35,barOn:false,bar:'#171620',sideMode:'default',side1:'#171620',side2:'#201e2b',voiceIn:'#302e3a',voiceOut:'#554875',surface:'#171620',panel:'#201e2a',input:'#111017',menu:'#211f2b',line:'#34313f',icon:'#aaa5b7',statusOn:'#69c99c',statusOff:'#9691a3',reply:'#a996d8',radius:19,msgWidth:82,fontScale:1,surfaceOpacity:1,sideImg:'',sideAttach:true,bgBlur:0};
const COL=/^#[0-9a-f]{6}$/i,IMG=/^data:image\/(png|jpeg|webp);base64,[A-Za-z0-9+\/=]+$/;
const num=(v,a,b,d)=>{const n=Number(v);return isFinite(n)?Math.min(b,Math.max(a,n)):d};
// Проверка и очистка темы: только известные поля и безопасные значения
function clean(raw){
  if(!raw||typeof raw!=='object'||Array.isArray(raw))return null;
  const t={...DEF};
  ['a1','a2','tx','mtx','other','bg1','bg2','bar','side1','side2','voiceIn','voiceOut','surface','panel','input','menu','line','icon','statusOn','statusOff','reply'].forEach(k=>{if(typeof raw[k]==='string'&&COL.test(raw[k]))t[k]=raw[k].toLowerCase()});
  t.bubOp=num(raw.bubOp,.3,1,1);t.angle=Math.round(num(raw.angle,0,360,135));t.dim=num(raw.dim,0,.8,.35);t.radius=num(raw.radius,10,30,19);t.msgWidth=num(raw.msgWidth,65,96,82);t.fontScale=num(raw.fontScale,.85,1.2,1);t.surfaceOpacity=num(raw.surfaceOpacity,.65,1,1);t.bgBlur=num(raw.bgBlur,0,24,0);
  if(['default','solid','gradient','image'].includes(raw.bgMode))t.bgMode=raw.bgMode;
  t.barOn=raw.barOn===true;if(['default','solid','gradient'].includes(raw.sideMode))t.sideMode=raw.sideMode;
  if(typeof raw.img==='string'&&raw.img.length<=700000&&IMG.test(raw.img))t.img=raw.img;
  if(t.bgMode==='image'&&!t.img)t.bgMode='default';
  t.sideImg=typeof raw.sideImg==='string'&&raw.sideImg.length<=700000&&IMG.test(raw.sideImg)?raw.sideImg:'';
  t.sideAttach=raw.sideAttach!==false;
  return t;
}
const KEY=()=>'zero_themes_v1_'+((me&&me.id)||'guest');
function load(){
  try{
    const s=JSON.parse(storageGet(KEY())||'{}'),o={g:clean(s.g),c:{},s:[]};
    if(s.c&&typeof s.c==='object')for(const k in s.c){const t=clean(s.c[k]);if(t)o.c[k]=t}
    if(Array.isArray(s.s))s.s.slice(0,30).forEach(x=>{const t=clean(x&&x.t);if(t)o.s.push({id:String(x.id||Date.now()).slice(0,40),n:String(x.n||'Тема').slice(0,40),t})});
    return o;
  }catch(e){return{g:null,c:{},s:[]}}
}
function save(o){try{if(!storageSet(KEY(),JSON.stringify(o)))return false;pushAccountThemes(o);return true}catch(e){toast('Не хватило места для темы (слишком большая картинка?)');return false}}
const rgba=(hx,a)=>{const n=parseInt(hx.slice(1),16);return 'rgba('+(n>>16&255)+','+(n>>8&255)+','+(n&255)+','+a+')'};
const mixHex=(a,b,t)=>{
  const A=[1,3,5].map(i=>parseInt(a.slice(i,i+2),16));
  const B=[1,3,5].map(i=>parseInt(b.slice(i,i+2),16));
  return '#'+A.map((v,i)=>Math.round(v*(1-t)+B[i]*t).toString(16).padStart(2,'0')).join('');
};
const luminance=hx=>{
  const c=[1,3,5].map(i=>parseInt(hx.slice(i,i+2),16)/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4);
  return .2126*c[0]+.7152*c[1]+.0722*c[2];
};
const accessibleIcon=(accent,surface)=>{
  const light=luminance(surface)>.42;
  return mixHex(accent,light?'#17151f':'#ffffff',light?.58:.48);
};
const VARS=['--v','--grad','--tx','--th-mine','--th-other','--th-mtx','--th-chatbg','--th-bar','--th-side','--z-surface','--z-panel','--z-input','--z-menu','--z-line','--z-icon','--z-voice-in','--z-voice-out','--z-status-on','--z-status-off','--z-reply','--z-radius','--z-msg-width','--z-font-scale','--z-surface-opacity','--z-app-bg','--z-icon-active'];
function paint(el,t){
  VARS.forEach(v=>el.style.removeProperty(v));
  if(!t)return;
  const S=(k,v)=>el.style.setProperty(k,v);
  S('--v',t.a1);S('--grad','linear-gradient(135deg,'+t.a1+','+t.a2+')');S('--tx',t.tx);
  S('--th-mine','linear-gradient(135deg,'+rgba(t.a1,t.bubOp)+','+rgba(t.a2,t.bubOp)+')');
  S('--th-other',rgba(t.other,t.bubOp));S('--th-mtx',t.mtx);
  S('--th-bar',t.barOn?t.bar:t.surface);
  S('--th-side',t.sideMode==='solid'?t.side1:t.sideMode==='gradient'?'linear-gradient(180deg,'+t.side1+','+t.side2+')':t.surface);
  S('--z-surface',rgba(t.surface,t.surfaceOpacity));S('--z-panel',rgba(t.panel,t.surfaceOpacity));
  S('--z-input',t.input);S('--z-menu',t.menu);S('--z-line',t.line);
  /* Цвет пиктограмм автоматически адаптируется к акценту и яркости панели. */
  S('--z-icon',accessibleIcon(t.a1,t.surface));S('--z-icon-active',accessibleIcon(t.a1,t.menu));
  S('--z-voice-in',t.voiceIn);S('--z-voice-out',t.voiceOut);S('--z-status-on',t.statusOn);
  S('--z-status-off',t.statusOff);S('--z-reply',t.reply);S('--z-radius',t.radius+'px');
  S('--z-msg-width',t.msgWidth+'%');S('--z-font-scale',t.fontScale);S('--z-surface-opacity',t.surfaceOpacity);
  let bg='transparent';
  if(t.bgMode==='solid')bg=t.bg1;
  else if(t.bgMode==='gradient')bg='linear-gradient('+t.angle+'deg,'+t.bg1+','+t.bg2+')';
  else if(t.bgMode==='image'&&t.img)bg='linear-gradient(rgba(0,0,0,'+t.dim+'),rgba(0,0,0,'+t.dim+')),url("'+t.img+'") center/cover';
  S('--th-chatbg',bg);S('--z-chat-blur',t.bgBlur+'px');S('--z-app-bg',t.bgMode==='default'?'linear-gradient(145deg,#101016,#171520)':bg);
  ['leftRail','rightRail'].forEach(id=>{const rail=$(id);if(!rail)return;rail.classList.toggle('detached',!t.sideAttach);rail.querySelector('.rail-art').style.backgroundImage=t.sideImg?'url("'+t.sideImg+'")':'none';rail.querySelector('.rail-art').style.backgroundColor=t.sideAttach?'transparent':'var(--z-panel)'});

}
function setLayout(m,t){if(!m)return;if(t)m.dataset.th='1';else delete m.dataset.th}
function applyAll(){
  const st=load(),ct=(selected&&st.c[selected.id])||null;
  paint(document.documentElement,st.g||DEF);paint($('dialog'),ct);
  setLayout($('messages'),ct||st.g);
}
let themeCloudTimer=null,themeCloudBusy=false;
async function pullAccountThemes(){
  if(!token||!me)return;
  try{
    const remote=await api('/api/theme');
    if(remote&&remote.theme){
      storageSet(KEY(),JSON.stringify(remote.theme));
      applyAll();
    }else{
      const local=load();
      if(local.g||Object.keys(local.c).length||local.s.length)
        await api('/api/theme',{method:'PUT',body:JSON.stringify(local)});
    }
  }catch(e){/* local storage remains the offline fallback */}
}
function pushAccountThemes(snapshot){
  if(!token||!me)return;
  if(themeCloudTimer)clearTimeout(themeCloudTimer);
  themeCloudTimer=setTimeout(async()=>{
    if(themeCloudBusy){themeCloudTimer=setTimeout(()=>pushAccountThemes(snapshot),500);return;}
    if(!token||!me)return;
    themeCloudBusy=true;
    try{await api('/api/theme',{method:'PUT',body:JSON.stringify(snapshot)})}
    catch(e){/* Keep local copy; retry on the next save or next login. */}
    finally{themeCloudBusy=false}
  },450);
}
const _ou=openUser,_cc=closeChat,_en=enter;
openUser=function(){const r=_ou.apply(this,arguments);applyAll();return r};
closeChat=function(){const r=_cc.apply(this,arguments);applyAll();return r};
enter=async function(){applyAll();const r=await _en.apply(this,arguments);await pullAccountThemes();checkHash();return r};


/* ---------- импорт / экспорт ---------- */
function parseImport(text){
  text=String(text||'').trim();
  if(!text||text.length>1000000)throw Error('bad');
  let raw;
  if(text[0]==='{'){const o=JSON.parse(text);raw=o&&o.zero_theme===1?o.theme:null}
  else{
    const i=text.indexOf('#theme=');let b=i>=0?text.slice(i+7):text;
    if(b.length>20000)throw Error('bad');
    b=b.replace(/-/g,'+').replace(/_/g,'/');while(b.length%4)b+='=';
    raw=JSON.parse(decodeURIComponent(escape(atob(b))));
  }
  const t=clean(raw);if(!t)throw Error('bad');return t;
}
function linkFor(t){
  const c={...t},hadImg=c.bgMode==='image';c.img='';if(hadImg)c.bgMode='default';
  const b=btoa(unescape(encodeURIComponent(JSON.stringify(c)))).replace(/\+/g,'-').replace(/\//g,'_').replace(/=+$/,'');
  return{url:location.origin+location.pathname+'#theme='+b,hadImg};
}
function exportFile(n,t){
  const blob=new Blob([JSON.stringify({zero_theme:1,name:n,theme:t})],{type:'application/json'}),a=h('a');
  a.href=URL.createObjectURL(blob);a.download=(n.replace(/[^\w\-а-яё ]+/gi,'').trim()||'theme')+'.zerotheme';
  document.body.append(a);a.click();setTimeout(()=>{URL.revokeObjectURL(a.href);a.remove()},500);
}
function checkHash(){
  if(token&&location.hash.indexOf('#theme=')===0){
    try{const t=parseImport(location.hash);history.replaceState(history.state,'',location.pathname+location.search);setTimeout(()=>openStudio('g',t),600);toast('Получена тема — посмотри предпросмотр')}catch(e){}
  }
}
async function shrink(file){
  const url=URL.createObjectURL(file);
  try{
    const im=await new Promise((ok,no)=>{const i=new Image();i.onload=()=>ok(i);i.onerror=no;i.src=url});
    let side=1280,q=.78;
    for(let n=0;n<8;n++){
      const k=Math.min(1,side/Math.max(im.width,im.height)),c=document.createElement('canvas');
      c.width=Math.max(1,Math.round(im.width*k));c.height=Math.max(1,Math.round(im.height*k));
      c.getContext('2d').drawImage(im,0,0,c.width,c.height);
      const d=c.toDataURL('image/jpeg',q);if(d.length<=450000)return d;
      side*=.8;q=Math.max(.5,q-.06);
    }
    throw Error('big');
  }finally{URL.revokeObjectURL(url)}
}

/* ---------- интерфейс студии ---------- */
let ov=null,draft=null,scope='g';
const B=(t,c,f)=>{const b=h('button','btn '+(c||''),t);b.type='button';b.onclick=f;return b};
const SPEC=[
 {k:'a1',l:'Акцент 1 (кнопки, мои сообщения)',t:'color'},{k:'a2',l:'Акцент 2',t:'color'},
 {k:'tx',l:'Цвет текста интерфейса',t:'color'},{k:'mtx',l:'Цвет текста сообщений',t:'color'},{k:'other',l:'Чужие сообщения',t:'color'},
 {k:'bubOp',l:'Прозрачность сообщений',t:'range',min:.3,max:1,st:.05},
 {k:'bgMode',l:'Фон чата',t:'select',o:[['default','По умолчанию'],['solid','Однотонный'],['gradient','Градиент'],['image','Картинка']]},
 {k:'bg1',l:'Цвет фона',t:'color',s:d=>['solid','gradient'].includes(d.bgMode)},
 {k:'bg2',l:'Второй цвет',t:'color',s:d=>d.bgMode==='gradient'},
 {k:'angle',l:'Угол градиента',t:'range',min:0,max:360,st:5,s:d=>d.bgMode==='gradient'},
 {k:'img',l:'Картинка',t:'file',s:d=>d.bgMode==='image'},
 {k:'dim',l:'Затемнение картинки',t:'range',min:0,max:.8,st:.05,s:d=>d.bgMode==='image'},
 {k:'bgBlur',l:'Размытие фона чата',t:'range',min:0,max:24,st:1,s:d=>d.bgMode==='image'},
 {k:'barOn',l:'Красить шапку и поле ввода',t:'check'},
 {k:'bar',l:'Цвет шапки и поля ввода',t:'color',s:d=>d.barOn},
 {k:'sideMode',l:'Главное меню (все чаты)',t:'select',g:1,o:[['default','По умолчанию'],['solid','Однотонное'],['gradient','Градиент']]},
 {k:'side1',l:'Цвет меню',t:'color',g:1,s:d=>d.sideMode!=='default'},
 {k:'side2',l:'Второй цвет меню',t:'color',g:1,s:d=>d.sideMode==='gradient'},
 {k:'sideImg',l:'Картинка боковых областей',t:'file',g:1},
 {k:'sideAttach',l:'Слить боковые области с фоном',t:'check',g:1},
  {k:'voiceIn',l:'Входящие голосовые',t:'color'},{k:'voiceOut',l:'Исходящие голосовые',t:'color'},
  {k:'surface',l:'Поверхность панелей',t:'color'},{k:'panel',l:'Карточки и окна',t:'color'},
  {k:'input',l:'Поля ввода',t:'color'},{k:'menu',l:'Контекстные меню',t:'color'},
  {k:'line',l:'Разделители',t:'color'},
  {k:'statusOn',l:'Статус онлайн',t:'color'},{k:'statusOff',l:'Статус офлайн',t:'color'},
  {k:'reply',l:'Ответы на сообщения',t:'color'},
  {k:'surfaceOpacity',l:'Прозрачность панелей',t:'range',min:.65,max:1,st:.05},
  {k:'radius',l:'Скругление элементов',t:'range',min:10,max:30,st:1},
  {k:'msgWidth',l:'Ширина сообщений (%)',t:'range',min:65,max:96,st:1},
  {k:'fontScale',l:'Размер текста',t:'range',min:.85,max:1.2,st:.05},
];
function closeStudio(){if(ov){ov.remove();ov=null}}
addEventListener('keydown',e=>{if(e.key==='Escape')closeStudio()});
function openStudio(sc,start){
  closeStudio();scope=(sc==='c'&&selected)?'c':'g';
  const st=load();
  draft=clean(start)||clean(scope==='g'?st.g:st.c[selected.id])||{...DEF};
  ov=h('div','sheet');ov.id='thStudio';ov.style.zIndex=25;
  const bgd=h('div','sheet-bg');bgd.onclick=closeStudio;
  const p=h('div','panel th-panel');ov.append(bgd,p);
  const top=h('div','th-top');top.append(h('b','','Тема ZERO'));
  const x=h('button','icon-btn','✕');x.type='button';x.onclick=closeStudio;top.append(x);p.append(top);
  const tabs=h('div','th-tabs'),t1=h('button','th-tab','Для всех чатов'),t2=h('button','th-tab','Только этот чат');
  t1.type=t2.type='button';t1.onclick=()=>openStudio('g',draft);t2.onclick=()=>openStudio('c',draft);
  tabs.append(t1);if(selected)tabs.append(t2);p.append(tabs);
  const pw=h('div','th-pw'),fs=h('div','th-fs'),pc=h('div','th-pc'),prev=h('div','messages th-prev');
  pc.append(h('div','th-fh','Профиль'),prev,h('div','th-fi','Написать сообщение…'));pw.append(fs,pc);
  prev.append(h('div','msg','Привет! Так выглядят чужие сообщения'),h('div','msg mine','Привет!'),h('div','msg','Фон, цвета и ширина видны сразу'));
  const demoVoice=(mine)=>{
    const bubble=h('div','msg'+(mine?' mine':''));
    const player=h('div','voice-player'),play=h('button','voice-play','▶');
    play.type='button';play.setAttribute('aria-label','Предпросмотр голосового сообщения');
    const main=h('div','voice-player-main'),wave=h('div','voice-player-wave'),meta=h('div','voice-player-meta');
    for(let i=0;i<30;i++){const bar=h('i');bar.style.height=(5+Math.round((Math.abs(Math.sin(i*.72))*.65+Math.abs(Math.cos(i*.29))*.35)*21))+'px';if(i<9)bar.classList.add('played');wave.append(bar)}
    meta.append(h('span','',mine?'0:08':'0:04'),h('span','','0:12'));
    main.append(wave,meta);player.append(play,main);bubble.append(player);return bubble;
  };
  prev.append(demoVoice(false),demoVoice(true));
  [...prev.children].forEach((e,i)=>e.dataset.cls=['m','s','l','voice-in','voice-out'][i]);
  p.append(pw);
  const rows=[];
  function sync(){
    paint(pw,draft);setLayout(prev,draft);fs.style.display=scope==='g'?'':'none';
    rows.forEach(({r,inp,f})=>{if(f.t==='check')inp.checked=!!draft[f.k];else if(f.t==='color'){inp._picker.value=draft[f.k];inp._hex.value=draft[f.k]}else if(f.t!=='file')inp.value=draft[f.k];r.style.display=((f.g&&scope!=='g')||(f.s&&!f.s(draft)))?'none':''});
    t1.classList.toggle('on',scope==='g');t2.classList.toggle('on',scope==='c');
  }
  SPEC.forEach(f=>{
    const r=h('div','th-row'),lb=h('label','',f.l);let inp;
    if(f.t==='color'){
      inp=h('div','th-color-pair');const picker=h('input'),hex=h('input');
      picker.type='color';hex.type='text';hex.maxLength=7;hex.placeholder='#RRGGBB';hex.autocomplete='off';
      picker.oninput=()=>{draft[f.k]=picker.value;hex.value=picker.value;sync()};
      hex.onchange=()=>{const v=hex.value.trim();if(/^#[0-9a-f]{6}$/i.test(v)){draft[f.k]=v.toLowerCase();picker.value=v;sync()}else{hex.value=draft[f.k];toast('Введи цвет в формате #RRGGBB')}};
      inp.append(picker,hex);inp._picker=picker;inp._hex=hex;
    }
    else if(f.t==='range'){inp=h('input');inp.type='range';inp.min=f.min;inp.max=f.max;inp.step=f.st;inp.oninput=()=>{draft[f.k]=Number(inp.value);sync()}}
    else if(f.t==='select'){inp=h('select');f.o.forEach(o=>{const op=h('option','',o[1]);op.value=o[0];inp.append(op)});inp.onchange=()=>{draft[f.k]=inp.value;sync()}}
    else if(f.t==='check'){inp=h('input');inp.type='checkbox';inp.onchange=()=>{draft[f.k]=inp.checked;sync()}}
    else{
      inp=h('div','th-file');const fi=h('input');fi.type='file';fi.accept='image/png,image/jpeg,image/webp';fi.hidden=true;
      fi.onchange=async()=>{
        const file=fi.files&&fi.files[0];fi.value='';if(!file)return;
        if(!/^image\/(png|jpeg|webp)$/.test(file.type)){toast('Нужен PNG, JPEG или WebP');return}
        try{draft[f.k]=await shrink(file);if(f.k==='img')draft.bgMode='image';sync()}catch(e){toast('Не удалось обработать картинку')}
      };
      inp.append(B(f.k==='sideImg'?'Добавить изображение':'Выбрать картинку','',()=>fi.click()),fi);
    }
    const rs=h('button','icon-btn th-reset','↺');rs.type='button';rs.title='Сбросить';
    rs.onclick=()=>{draft[f.k]=DEF[f.k];sync()};
    r.append(lb,inp,rs);p.append(r);rows.push({r,inp,f});
  });
  const act=h('div','th-acts');
  act.append(
    B('Применить','primary',()=>applyDraft()),
    B('Сохранить как…','',()=>{
      const n=(prompt('Название темы','Моя тема')||'').trim().slice(0,40);if(!n)return;
      const s=load();if(s.s.length>=30){toast('Максимум 30 тем');return}
      s.s.push({id:String(Date.now()),n,t:clean(draft)});if(save(s))renderList();
    }),
    B('Сбросить все настройки','',()=>{draft={...DEF};sync()}),
    B('Убрать тему','',()=>{
      const s=load();if(scope==='g')s.g=null;else if(selected)delete s.c[selected.id];
      if(save(s)){applyAll();closeStudio();toast('Тема убрана')}
    })
  );
  p.append(act);
  p.append(h('div','th-sub','Эффекты'));
  const fx=h('div','toggle-row');
  const fxText=h('div');fxText.append(h('b','','Частицы при удалении'),h('div','hint','Отключи, если хочешь удалять сообщения без разлетающихся частиц.'));
  const fxToggle=h('input');fxToggle.type='checkbox';fxToggle.checked=deletionParticlesEnabled();
  fxToggle.onchange=()=>{let saved=true;try{storageSet('zero_delete_particles',fxToggle.checked?'1':'0')}catch(e){saved=false}
    if(!fxToggle.checked)removeParticleLayer();
    toast(saved?(fxToggle.checked?'Частицы включены':'Частицы отключены'):'Не удалось сохранить настройку')};
  fx.append(fxText,fxToggle);p.append(fx);
  p.append(h('div','th-sub','Мои темы'));
  const lst=h('div','th-list');p.append(lst);
  function renderList(){
    lst.innerHTML='';const s=load();
    if(!s.s.length){lst.append(h('div','muted','Пока нет сохранённых тем'))}
    s.s.forEach(it=>{
      const row=h('div','it');row.append(h('span','',it.n));
      row.append(
        B('Открыть','',()=>{draft={...it.t};sync()}),
        B('Файл','',()=>exportFile(it.n,it.t)),
        B('Ссылка','',()=>{
          const L=linkFor(it.t);
          const done=()=>toast(L.hadImg?'Ссылка скопирована (без фоновой картинки — отправь файлом)':'Ссылка скопирована');
          if(navigator.clipboard&&navigator.clipboard.writeText)navigator.clipboard.writeText(L.url).then(done,()=>prompt('Скопируй ссылку',L.url));else prompt('Скопируй ссылку',L.url);
        }),
        B('✕','',()=>{if(!confirm('Удалить тему «'+it.n+'»?'))return;const s2=load();s2.s=s2.s.filter(z=>z.id!==it.id);if(save(s2))renderList()})
      );
      lst.append(row);
    });
  }
  renderList();
  p.append(h('div','th-sub','Обмен темами'));
  const imp=h('div','th-acts'),ifile=h('input');ifile.type='file';ifile.accept='.zerotheme,.json,application/json';ifile.hidden=true;
  ifile.onchange=async()=>{
    const f=ifile.files&&ifile.files[0];ifile.value='';if(!f)return;
    if(f.size>1000000){toast('Файл слишком большой');return}
    try{const t=parseImport(await f.text());draft=t;sync();toast('Тема загружена в предпросмотр. Нажми «Применить», если нравится')}catch(e){toast('Файл темы повреждён или небезопасен')}
  };
  imp.append(
    B('Импорт из файла','',()=>ifile.click()),
    B('Вставить ссылку','',()=>{
      const v=prompt('Вставь ссылку или код темы');if(!v)return;
      try{draft=parseImport(v);sync();toast('Тема загружена в предпросмотр. Нажми «Применить», если нравится')}catch(e){toast('Ссылка не похожа на тему ZERO')}
    }),
    B('Отправить текущую файлом','',()=>exportFile('ZERO тема',clean(draft))),ifile
  );
  p.append(imp);
  p.append(h('div','muted','Темы личные: другой человек применит присланную тему только сам.'));
  document.body.append(ov);sync();
}
function chatName(id){
  if(me&&Number(id)===Number(me.id))return 'Сохранённое';
  const u=users.find(x=>String(x.id)===String(id))||chats.find(x=>String(x.id)===String(id));
  return u?nm(u):'Чат '+id;
}
// Если у чатов есть свои темы, глобальная их не перезаписывает без подтверждения
function applyDraft(){
  const st=load(),t=clean(draft);
  if(scope==='c'){if(!selected)return;st.c[selected.id]=t;if(save(st)){applyAll();closeStudio();toast('Тема чата применена')}return}
  const pers=Object.keys(st.c);
  const done=(mode,ids)=>{
    st.g=t;if(mode==='replace')st.c={};else if(mode==='pick')(ids||[]).forEach(i=>delete st.c[i]);
    if(save(st)){applyAll();closeStudio();toast('Тема применена ко всем чатам')}
  };
  if(!pers.length)return done('keep');
  const o=h('div','sheet');o.style.zIndex=30;const bg=h('div','sheet-bg'),p=h('div','panel th-panel');o.append(bg,p);
  const kill=()=>o.remove();bg.onclick=kill;
  p.append(h('b','','У некоторых чатов своя тема'),h('p','muted','Что сделать с персональными темами?'));
  const acts=h('div','th-acts');
  acts.append(
    B('Оставить персональные','primary',()=>{kill();done('keep')}),
    B('Заменить глобальной','',()=>{kill();done('replace')}),
    B('Выбрать чаты вручную','',()=>{
      p.innerHTML='';p.append(h('b','','Заменить тему у выбранных чатов'));
      const list=h('div','th-list'),checks=[];
      pers.forEach(id=>{const lb=h('label'),cb=h('input');cb.type='checkbox';lb.append(cb,h('span','',chatName(id)));list.append(lb);checks.push([id,cb])});
      p.append(list,B('Готово','primary',()=>{kill();done('pick',checks.filter(c=>c[1].checked).map(c=>c[0]))}));
    })
  );
  p.append(acts);document.body.append(o);
}
/* кнопки входа */
const pal='<svg class="ic" viewBox="0 0 24 24"><path d="M12 3a9 9 0 1 0 0 18c1.1 0 1.8-.8 1.8-1.7 0-.5-.2-.9-.5-1.2-.3-.3-.5-.7-.5-1.2 0-.9.8-1.7 1.7-1.7H17a4 4 0 0 0 4-4c0-4.4-4-8.2-9-8.2z"/><circle cx="7.5" cy="11" r="1"/><circle cx="10.5" cy="7" r="1"/><circle cx="15" cy="7.5" r="1"/></svg>';
const mk=(id,fn)=>{const b=h('button','icon-btn');b.id=id;b.type='button';b.title='Тема ZERO';b.setAttribute('aria-label','Тема ZERO');b.innerHTML=pal;b.onclick=fn;return b};
const sideTop=document.querySelector('.side-top');if(sideTop)sideTop.append(mk('themeBtn',()=>openStudio('g')));
const dh=document.querySelector('.dhead');if(dh){const b=mk('themeChatBtn',()=>openStudio(selected?'c':'g'));b.style.marginLeft='auto';dh.append(b)}
applyAll();
})();


// Unified recorder control: tap records the selected mode; press and hold opens mode choice.
(()=>{
 const button=$('recordBtn'),menu=$('recordModeMenu');if(!button||!menu)return;
 let mode='voice',holdTimer=0,openedByHold=false,pointerDown=false;
 const setMode=value=>{mode=value;button.classList.toggle('is-circle',mode==='circle');button.innerHTML=mode==='voice'?'<svg class="ic"><use href="#i-mic"/></svg>':'<span aria-hidden="true">●</span>';button.setAttribute('aria-label',mode==='voice'?'Записать голосовое сообщение':'Записать видеокружок');button.title=(mode==='voice'?'Голосовое':'Видеокружок')+' · удерживай для выбора режима';menu.classList.add('hidden')};
 const showMenu=()=>{menu.classList.remove('hidden');openedByHold=true};
 button.addEventListener('pointerdown',e=>{if(e.pointerType==='mouse'&&e.button!==0)return;pointerDown=true;openedByHold=false;holdTimer=setTimeout(()=>{if(pointerDown)showMenu()},480)});
 const cancelHold=()=>{pointerDown=false;clearTimeout(holdTimer)};
 button.addEventListener('pointerup',cancelHold);button.addEventListener('pointercancel',cancelHold);button.addEventListener('contextmenu',e=>{e.preventDefault();showMenu()});
 button.addEventListener('click',e=>{if(openedByHold){e.preventDefault();openedByHold=false;return}if(!menu.classList.contains('hidden')){menu.classList.add('hidden');return}$(mode==='voice'?'voiceBtn':'circleBtn').click()});
 menu.querySelectorAll('[data-record-mode]').forEach(item=>item.addEventListener('click',()=>setMode(item.dataset.recordMode)));
 document.addEventListener('pointerdown',e=>{if(!menu.contains(e.target)&&e.target!==button)menu.classList.add('hidden')});
 setMode('voice');
})();

// Tap a circular video note to open a larger, truly circular playback view.
function openCircleViewer(source){
 const overlay=h('div','circle-viewer'),video=h('video'),close=h('button','circle-viewer-close','×');
 video.src=source.currentSrc||source.src;video.controls=true;video.playsInline=true;video.autoplay=true;video.loop=false;
 close.type='button';close.setAttribute('aria-label','Закрыть просмотр');
 const done=()=>{video.pause();video.removeAttribute('src');video.load();overlay.remove()};
 close.onclick=done;overlay.onclick=e=>{if(e.target===overlay)done()};
 overlay.append(video,close);document.body.append(overlay);video.play().catch(()=>{});
 const key=e=>{if(e.key==='Escape'){done();removeEventListener('keydown',key)}};
 addEventListener('keydown',key);close.addEventListener('click',()=>removeEventListener('keydown',key),{once:true});
}
