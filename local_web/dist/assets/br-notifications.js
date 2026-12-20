import {api,esc} from './br-common.js?v=20261108';
export function setupNotifications(){
 const wrap=document.querySelector('#notifications');wrap.hidden=false;
 const header=document.querySelector('.br-nav');new ResizeObserver(()=>document.documentElement.style.setProperty('--br-header-height',header.getBoundingClientRect().height+'px')).observe(header);
 const bell=wrap.querySelector('button'),panel=wrap.querySelector('.br-notification-panel'),list=wrap.querySelector('.br-notification-list'),badge=wrap.querySelector('.br-badge'),all=wrap.querySelector('#read-notifications');
 let items=[],busy=false;
 function close(){panel.hidden=true;bell.setAttribute('aria-expanded','false')}
 async function refresh(){
  if(busy)return;busy=true;
  try{const d=await api('/api/notifications');items=d.items;badge.textContent=d.unread>99?'99+':d.unread;badge.hidden=!d.unread;bell.setAttribute('aria-label',d.unread?`Уведомления: ${d.unread} новых`:'Уведомления');
   all.hidden=!items.some(n=>!n.read_at);
   list.innerHTML=items.length?items.map(n=>`<a class="br-notification ${n.read_at?'':'unread'}" href="${esc(n.href)}" data-id="${esc(n.id)}"><span class="br-notification-dot" aria-hidden="true"></span><span><strong>${esc(n.title)}</strong><span>${esc(n.body)}</span><time datetime="${esc(n.created_at)}">${esc(new Date(n.created_at).toLocaleString('ru-RU',{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'}))}</time></span></a>`).join(''):'<p class="br-notification-empty">Новых уведомлений пока нет</p>';
   list.querySelectorAll('a').forEach(a=>a.onclick=async e=>{e.preventDefault();try{await api('/api/notifications/read',{ids:[a.dataset.id]});location.href=a.getAttribute('href')}catch(err){wrap.querySelector('.br-notification-status').textContent=err.message}});
   wrap.querySelector('.br-notification-status').textContent='';
  }catch(e){wrap.querySelector('.br-notification-status').textContent='Не удалось загрузить уведомления'}finally{busy=false}
 }
 bell.onclick=()=>{const opening=panel.hidden;panel.hidden=!opening;bell.setAttribute('aria-expanded',String(opening));if(opening)refresh()};
 all.onclick=async()=>{all.disabled=true;try{await api('/api/notifications/read',{ids:items.filter(n=>!n.read_at).map(n=>n.id)});await refresh()}catch(e){wrap.querySelector('.br-notification-status').textContent=e.message}finally{all.disabled=false}};
 document.addEventListener('click',e=>{if(!wrap.contains(e.target))close()});
 document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!panel.hidden){close();bell.focus()}});
 refresh();setInterval(()=>{if(!document.hidden)refresh()},15000);
}
