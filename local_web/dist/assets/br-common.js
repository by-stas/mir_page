export const esc = s => String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
export const fullName = u => [u.last_name,u.first_name,u.middle_name].filter(Boolean).join(' ');
export async function api(url, body, method='POST') {
 const r=await fetch(url,body===undefined?{cache:'no-store'}:{method,headers:body instanceof FormData?{}:{'Content-Type':'application/json'},body:body instanceof FormData?body:JSON.stringify(body)});
 const d=await r.json(); if(!r.ok) throw Error(d.error||'Не удалось выполнить запрос'); return d;
}
export function applyTheme(){document.documentElement.dataset.brTheme=localStorage.getItem('br-theme')||'light';document.documentElement.classList.toggle('dark',document.documentElement.dataset.brTheme==='dark')}
if(location.pathname==='/login')document.title='Вход · BrMiroslav';else if(location.pathname!=='/'&&location.pathname!=='/chat')document.title='СкиллХаб · BrMiroslav';
applyTheme();window.addEventListener('storage',applyTheme);
export function toggleTheme(){localStorage.setItem('br-theme',document.documentElement.dataset.brTheme==='dark'?'light':'dark');applyTheme()}
class ServicesNav extends HTMLElement {
 connectedCallback(){
  const icon=path=>`<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${path}</svg>`;
  this.innerHTML=`<nav class="br-inline-nav" aria-label="Сервисы и оформление"><a class="br-nav-control br-hub-control" href="/">${icon('<rect x="3" y="3" width="7" height="7" rx="2"/><rect x="14" y="3" width="7" height="7" rx="2"/><rect x="3" y="14" width="7" height="7" rx="2"/><rect x="14" y="14" width="7" height="7" rx="2"/>')}<span>BrMiroslav</span></a><a class="br-nav-control" href="/chat">${icon('<path d="M21 11.5a8.5 8.5 0 0 1-8.5 8.5H4l-2 2V11.5A8.5 8.5 0 0 1 10.5 3h2a8.5 8.5 0 0 1 8.5 8.5Z"/>')}<span>Чат</span></a><span class="br-nav-divider" aria-hidden="true"></span><button class="br-nav-control" type="button" aria-label="Сменить тему">${icon('<circle cx="12" cy="12" r="8"/><path d="M12 4v16a8 8 0 0 0 0-16Z" fill="currentColor" stroke="none"/>')}<span>Тема</span></button></nav>`;
  this.querySelector('button').onclick=toggleTheme;
  this.resizeObserver=new ResizeObserver(()=>this.parentElement?.style.setProperty('--skillhub-nav-height',this.getBoundingClientRect().height+'px'));
  this.resizeObserver.observe(this);
 }
 disconnectedCallback(){this.resizeObserver?.disconnect()}
}

class Catalog extends HTMLElement {
 connectedCallback(){this.load()}
 async load(){
  this.innerHTML='<section class="br-panel"><h2>Выбрать курс</h2><p class="br-status" role="status">Загрузка…</p><div class="br-catalog"></div></section>';
  try {const d=await api('/api/courses/catalog');this.querySelector('.br-status').textContent=d.courses.length?'':'Курсы скоро появятся.';
   this.querySelector('.br-catalog').innerHTML=d.courses.map(c=>`<article class="br-course"><h3>${esc(c.title)}</h3><p class="br-muted">${esc(c.description)}</p><small class="br-muted">${c.lesson_count} занятий</small>${c.enrolled?`<a class="br-button" href="/course/${encodeURIComponent(c.id)}">Открыть курс →</a>`:`<button class="br-button primary" data-join="${esc(c.id)}">Записаться</button>`}</article>`).join('');
   this.querySelectorAll('[data-join]').forEach(b=>b.onclick=async()=>{b.disabled=true;try{await api(`/api/courses/${encodeURIComponent(b.dataset.join)}/join`,{});location.href='/course/'+encodeURIComponent(b.dataset.join)}catch(e){this.error(e);b.disabled=false}})
  }catch(e){this.error(e)}
 }
 error(e){this.querySelector('.br-status').textContent=e.message}
}
class CourseMembers extends HTMLElement {
 connectedCallback(){this.load()}
 async load(){const cid=this.getAttribute('course-id');if(!cid)return;
  try {const me=await api('/api/account/me');if(me.user?.role!=='admin')return;const d=await api(`/api/courses/${encodeURIComponent(cid)}/members`);
   this.innerHTML=`<section class="br-panel"><h2>Ученики курса</h2><input class="br-input" type="search" aria-label="Поиск ученика" placeholder="Найти ученика по имени"><div class="br-roster">${d.students.map(u=>`<label data-name="${esc(fullName(u).toLowerCase())}"><input type="checkbox" value="${esc(u.id)}" ${u.enrolled?'checked disabled':''}> ${esc(fullName(u))} ${u.enrolled?'<small>· уже в курсе</small>':''}</label>`).join('')||'<p>Ученики появятся после регистрации.</p>'}</div><button class="br-button primary">Добавить выбранных</button><p class="br-status" role="status"></p></section>`;
   this.querySelector('[type=search]').oninput=e=>this.querySelectorAll('[data-name]').forEach(l=>l.hidden=!l.dataset.name.includes(e.target.value.toLowerCase()));
   this.querySelector('button').onclick=async e=>{e.target.disabled=true;try{await api(`/api/courses/${encodeURIComponent(cid)}/members`,{userIds:[...this.querySelectorAll('[type=checkbox]:checked:not(:disabled)')].map(x=>x.value)});location.reload()}catch(err){this.querySelector('.br-status').textContent=err.message;e.target.disabled=false}}
  }catch(e){this.textContent=e.message}
 }
}
customElements.define('br-services-nav',ServicesNav);customElements.define('br-catalog',Catalog);customElements.define('br-course-members',CourseMembers);
