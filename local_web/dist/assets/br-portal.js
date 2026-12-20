import {api,esc,fullName,toggleTheme} from './br-common.js?v=20261108';
import {setupNotifications} from './br-notifications.js?v=20261108';
const $=s=>document.querySelector(s), app=$('#app');
let me, rooms=[], current=null, newest=0, oldest=0, files=[], pollBusy=false, sending=false, uploading=false, requestVersion=0;
function status(message,error=false){const e=$('#chat-status');if(e){e.textContent=message;e.classList.toggle('br-error',error)}}
function roomTitle(r){return r.kind==='group'?r.title:r.members.filter(u=>u.id!==me.id).map(fullName).join(', ')}
async function start(){
 try{me=(await api('/api/account/me')).user;if(!me){location.replace('/login');return}
 $('#account').textContent=fullName(me);$('#theme').onclick=toggleTheme;
 $('#logout').onclick=async()=>{try{await api('/api/account',{action:'logout'});location.href='/login'}catch(e){alert(e.message)}};
 if(location.pathname!=='/chat'){
  document.body.classList.add('br-home');setupNotifications();
  app.className='br-main';app.innerHTML=`<p class="br-eyebrow">ВАШЕ ПРОСТРАНСТВО</p><h1>Учиться. Общаться. Создавать.</h1><p class="br-muted">Привет, ${esc(me.first_name)}.</p><div class="br-services"><a class="br-service" href="/klass"><span class="br-eyebrow" style="color:#d9ad70">01 / ОБРАЗОВАНИЕ</span><h2>СкиллХаб<span style="color:#d9ad70">.</span></h2><p>Курсы, занятия и задачи.</p><strong>Перейти к занятиям →</strong></a><a class="br-service" href="/chat"><span class="br-eyebrow">02 / ОБЩЕНИЕ</span><h2>Чат</h2><p>Личные сообщения и группы.</p><strong>Открыть переписки →</strong></a></div>`;
  if(me.role==='admin'){
   const control=document.createElement('button');
   control.className='br-button br-issue';
   control.textContent='Восстановить доступ ученику';
   control.onclick=async()=>{const {recovery}=await import('./recover.js');recovery(true)};
   app.append(control);
  }
  return;
 }
 buildChat();await refreshRooms();
 const target=new URLSearchParams(location.search).get("room");if(target){const room=rooms.find(r=>r.id===target);if(room)await openRoom(room);else $("#chat-empty").textContent="Переписка недоступна";}
 setInterval(()=>{if(!document.hidden&&!pollBusy){pollBusy=true;Promise.all([refreshRooms(),current?loadMessages(false):Promise.resolve()]).catch(e=>status(e.message,true)).finally(()=>pollBusy=false)}},3000);
 }catch(e){app.textContent=e.message}
}
function buildChat(){
 app.innerHTML=`<div class="br-chat"><aside class="br-chat-sidebar"><h2>Переписки</h2><button class="br-button primary" id="new-chat">+ Новая переписка</button><div id="rooms"></div></aside><section class="br-conversation" hidden><header class="br-chat-head"><button class="br-button br-back" id="back">← Переписки</button><h2 id="room-title"></h2><p id="room-members"></p></header><div class="br-messages" id="messages" role="log" aria-label="Сообщения"><button class="br-button" id="older">Загрузить предыдущие</button></div><form class="br-composer" id="compose"><div class="br-tools" role="toolbar" aria-label="Форматирование"><button type="button" class="br-tool" data-command="bold" title="Жирный"><b>Ж</b></button><button type="button" class="br-tool" data-command="italic" title="Курсив"><i>К</i></button><button type="button" class="br-tool" data-command="underline" title="Подчёркнутый"><u>Ч</u></button><button type="button" class="br-tool" data-command="insertUnorderedList">• Список</button><button type="button" class="br-tool" data-command="insertOrderedList">1. Список</button><button type="button" class="br-tool" data-block="blockquote">Цитата</button><button type="button" class="br-tool" data-block="pre">Код</button><button type="button" class="br-tool" id="link">Ссылка</button><button type="button" class="br-tool" data-command="removeFormat">Сброс</button></div><div class="br-editor" id="editor" contenteditable="true" role="textbox" aria-multiline="true" aria-label="Текст сообщения" data-placeholder="Напишите сообщение…"></div><div class="br-files" id="files"></div><div class="br-send-row"><label class="br-button">+ Фото / видео<input id="upload" type="file" hidden multiple accept="image/png,image/jpeg,image/gif,image/webp,video/mp4,video/webm"></label><small class="br-muted">Ctrl + Enter</small><button class="br-button primary" id="send">Отправить →</button></div><p id="chat-status" class="br-status" role="status"></p></form></section><div class="br-empty" id="chat-empty">Выберите переписку</div></div><dialog class="br-dialog" id="new-dialog"><form id="new-form"><h2>Новая переписка</h2><label>Тип<select id="kind" class="br-input"><option value="direct">Личное сообщение</option><option value="group">Группа — от 3 участников</option></select></label><label id="group-title-label" hidden>Название группы<input id="group-title" class="br-input" maxlength="100"></label><label>Поиск по имени<input id="people-query" class="br-input" type="search" placeholder="Минимум 3 символа" autocomplete="off" maxlength="100"></label><p id="search-status" class="br-status" role="status"></p><div class="br-search-results" id="people"></div><div id="chosen" class="br-files"></div><div class="br-dialog-actions"><button type="button" class="br-button" id="cancel-new">Отмена</button><button class="br-button primary" id="create">Создать</button></div></form></dialog>`;
 $('#new-chat').onclick=newDialog;
 $('#back').onclick=()=>{$('.br-conversation').hidden=true;$('#chat-empty').hidden=true;current=null;requestVersion++};
 $('#older').onclick=()=>loadMessages(true).catch(e=>status(e.message,true));
 $('#compose').onsubmit=send;
 $('#editor').onkeydown=e=>{if((e.ctrlKey||e.metaKey)&&e.key==='Enter'){e.preventDefault();$('#compose').requestSubmit()}};
 // Pasted HTML is converted to plain text; formatting is intentionally added through the toolbar.
 $('#editor').onpaste=e=>{e.preventDefault();document.execCommand('insertText',false,e.clipboardData.getData('text/plain'))};
 $('#editor').ondrop=e=>e.preventDefault();
 document.querySelectorAll('[data-command],[data-block],#link').forEach(b=>{
  b.onmousedown=e=>e.preventDefault();b.onclick=()=>{const editor=$('#editor');editor.focus();
   if(b.id==='link'){const url=prompt('Адрес ссылки (https://…)');if(!url)return;try{const parsed=new URL(url);if(!['http:','https:'].includes(parsed.protocol))throw Error();document.execCommand('createLink',false,parsed.href)}catch{status('Введите ссылку http:// или https://',true)}}
   else document.execCommand(b.dataset.command||'formatBlock',false,b.dataset.block||null);
  }
 });
 $('#upload').onchange=uploadFiles;
}
async function refreshRooms(){rooms=(await api('/api/chat/rooms')).rooms;$('#rooms').innerHTML=rooms.map(r=>`<button class="br-room ${current?.id===r.id?'active':''}" data-room="${esc(r.id)}"><strong>${esc(roomTitle(r))}</strong><small>${r.kind==='group'?r.members.length+' участников':'Личная переписка'}</small></button>`).join('')||'<p class="br-muted">Пока нет переписок.</p>';
 $('#rooms').querySelectorAll('[data-room]').forEach(b=>b.onclick=()=>openRoom(rooms.find(r=>r.id===b.dataset.room)).catch(e=>status(e.message,true)));
}
async function discardPending(){const pending=files;files=[];await Promise.all(pending.map(f=>api('/api/chat/files/'+f.id,{},'DELETE').catch(()=>{})))}
async function openRoom(r){
 if(sending||uploading){status('Дождитесь завершения отправки или загрузки.');return}
 if(current?.id===r.id)return;
 if($('#editor').innerText.trim()||files.length){if(!confirm('Перейти в другую переписку? Неотправленный черновик будет удалён.'))return}
 await discardPending();current=r;history.replaceState(null,"","/chat?room="+encodeURIComponent(r.id));requestVersion++;newest=0;oldest=0;$('#editor').innerHTML='';renderFiles();
 $('.br-conversation').hidden=false;$('#chat-empty').hidden=true;
 $('#room-title').textContent=roomTitle(r);$('#room-members').textContent=r.kind==='group'?r.members.map(fullName).join(' · '):'Личная переписка';
 $('#messages').querySelectorAll('.br-message').forEach(m=>m.remove());$('#older').hidden=false;status('');
 await loadMessages(false);await refreshRooms();
}
function messageElement(m){const el=document.createElement('article');el.className='br-message'+(m.sender_id===me.id?' mine':'');el.dataset.seq=m.seq;
 const h=document.createElement('header');h.textContent=fullName(m);el.append(h);
 // Body is an allowlisted HTML fragment sanitized on the server, never arbitrary user HTML.
 const body=document.createElement('div');body.innerHTML=m.body;el.append(body);
 for(const f of m.files){const media=document.createElement(f.mime.startsWith('video/')?'video':'img');media.className='br-media';media.src='/api/chat/files/'+encodeURIComponent(f.id);if(media.tagName==='VIDEO'){media.controls=true;media.preload='metadata'}else{media.alt=f.name;media.loading='lazy'}el.append(media);const link=document.createElement('a');link.href=media.src;link.target='_blank';link.rel='noopener';link.textContent=f.name;link.style.fontSize='12px';el.append(link)}
 const time=document.createElement('time');time.dateTime=m.created_at;time.textContent=new Date(m.created_at).toLocaleString('ru-RU',{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'});el.append(time);return el;
}
let loading=false;
async function loadMessages(older=false){
 if(!current||loading)return;loading=true;const rid=current.id,version=requestVersion;
 const initial=!newest,params=older&&oldest?'?before='+oldest:newest?'?after='+newest:'';
 try{const d=await api(`/api/chat/rooms/${encodeURIComponent(rid)}/messages${params}`);if(version!==requestVersion)return;
 const log=$('#messages'),height=log.scrollHeight,atBottom=height-log.scrollTop-log.clientHeight<120;
 const fragment=document.createDocumentFragment();for(const m of d.messages){if(log.querySelector(`[data-seq="${m.seq}"]`))continue;fragment.append(messageElement(m));newest=Math.max(newest,m.seq);oldest=oldest?Math.min(oldest,m.seq):m.seq}
 if(older){$('#older').after(fragment);log.scrollTop+=log.scrollHeight-height}else{log.append(fragment);if(initial||atBottom)log.scrollTop=log.scrollHeight}
 if(initial||older)$('#older').hidden=d.messages.length<50;
 }finally{loading=false}
}
function renderFiles(){$('#files').innerHTML=files.map(f=>`<span class="br-chip">${esc(f.name)}<button type="button" data-remove="${esc(f.id)}" aria-label="Убрать вложение">×</button></span>`).join('');$('#files').querySelectorAll('button').forEach(b=>b.onclick=async()=>{if(sending||uploading)return;try{await api('/api/chat/files/'+b.dataset.remove,{},'DELETE');files=files.filter(f=>f.id!==b.dataset.remove);renderFiles()}catch(e){status(e.message,true)}})}
async function uploadFiles(e){if(!current||sending||uploading)return;uploading=true;$('#send').disabled=true;status('Загрузка вложений…');try{
 const selected=[...e.target.files];if(files.length+selected.length>6)throw Error('Не более 6 вложений в сообщении');
 for(const file of selected){if(file.size>50*1024*1024)throw Error('Каждый файл должен быть не больше 50 МБ');const form=new FormData();form.append('file',file);files.push(await api(`/api/chat/rooms/${current.id}/files`,form));renderFiles()}
 status('Вложения готовы');
 }catch(err){status(err.message,true)}finally{uploading=false;$('#send').disabled=false;e.target.value=''}
}
let retry=null;
async function send(e){e.preventDefault();if(!current||sending||uploading)return;const body=$('#editor').innerHTML;if(!$('#editor').innerText.trim()&&!files.length){status('Введите сообщение или прикрепите файл');return}
 const payload={body,fileIds:files.map(f=>f.id)};const signature=JSON.stringify([current.id,payload]);if(!retry||retry.signature!==signature)retry={signature,id:crypto.randomUUID?.()||Date.now()+'-'+Math.random().toString(36).slice(2)};
 sending=true;$('#send').disabled=true;$('#editor').contentEditable='false';
 try{await api(`/api/chat/rooms/${current.id}/messages`,{...payload,clientId:retry.id});$('#editor').innerHTML='';files=[];retry=null;renderFiles();status('');await loadMessages(false);$('#messages').scrollTop=$('#messages').scrollHeight;await refreshRooms()}
 catch(err){status(err.message,true)}finally{sending=false;$('#send').disabled=false;$('#editor').contentEditable='true';$('#editor').focus()}
}
function newDialog(){
 const dialog=$('#new-dialog');let chosen=new Map(), searchToken=0, timer;
 $('#people-query').value='';$('#people').innerHTML='';$('#chosen').innerHTML='';$('#group-title').value='';$('#search-status').textContent='';
 $('#cancel-new').onclick=()=>dialog.close();dialog.onclose=()=>{clearTimeout(timer);searchToken++};
 const renderChosen=()=>{$('#chosen').innerHTML=[...chosen.values()].map(u=>`<span class="br-chip">${esc(fullName(u))}<button type="button" data-unselect="${esc(u.id)}">×</button></span>`).join('');$('#chosen').querySelectorAll('button').forEach(b=>b.onclick=()=>{chosen.delete(b.dataset.unselect);renderChosen()})};
 $('#kind').onchange=()=>{$('#group-title-label').hidden=$('#kind').value!=='group';$('#group-title').required=$('#kind').value==='group';chosen.clear();renderChosen()};$('#kind').onchange();
 $('#people-query').oninput=()=>{clearTimeout(timer);const token=++searchToken,q=$('#people-query').value.trim();$('#people').innerHTML='';if(q.length<3){$('#search-status').textContent='Введите минимум 3 символа';return}
 timer=setTimeout(async()=>{try{const d=await api('/api/chat/search?q='+encodeURIComponent(q));if(token!==searchToken||!dialog.open)return;$('#search-status').textContent=d.users.length?'Выберите участников':'Никого не найдено';$('#people').innerHTML=d.users.map(u=>`<div class="br-person"><span>${esc(fullName(u))}</span><button type="button" class="br-button" data-person="${esc(u.id)}">+</button></div>`).join('');$('#people').querySelectorAll('button').forEach(b=>b.onclick=()=>{if($('#kind').value==='direct')chosen.clear();chosen.set(b.dataset.person,d.users.find(u=>u.id===b.dataset.person));renderChosen()})}catch(err){if(token===searchToken)$('#search-status').textContent=err.message}},400)
 };
 $('#new-form').onsubmit=async e=>{e.preventDefault();$('#create').disabled=true;try{const r=await api('/api/chat/rooms',{kind:$('#kind').value,title:$('#group-title').value,userIds:[...chosen.keys()]});dialog.close();await refreshRooms();await openRoom(rooms.find(x=>x.id===r.id))}catch(err){$('#search-status').textContent=err.message}finally{$('#create').disabled=false}};
 dialog.showModal();$('#people-query').focus();
}
window.addEventListener('beforeunload',e=>{if(files.length||$('#editor')?.innerText.trim()){e.preventDefault();e.returnValue=''}});
start();
