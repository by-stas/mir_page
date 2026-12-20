import {esc, api, fullName} from './br-common.js?v=20261108';
const localDate = value => {if(!value)return '';const d=new Date(value);return new Date(d.getTime()-d.getTimezoneOffset()*60000).toISOString().slice(0,16)};
const field=(title,name,value,type='text',attrs='')=>`<label>${title}<input name="${name}" type="${type}" value="${esc(value??'')}" ${attrs}></label>`;
const check=(title,name,value)=>`<label class="br-check"><input name="${name}" type="checkbox" ${value?'checked':''}>${title}</label>`;
const saveButton='<div class="br-form-actions"><button type="submit" class="br-button primary">Сохранить</button><span role="status"></span></div>';
function wire(form, payload, done=()=>location.reload()) {
 form.onsubmit=async e=>{e.preventDefault();const status=form.querySelector('[role=status]'),button=form.querySelector('[type=submit]');button.disabled=true;status.textContent='Сохранение…';try {await api('/api/state',payload(new FormData(form),form));status.textContent='Сохранено';done()} catch(e){status.textContent=e.message}finally{button.disabled=false}};
}
class DataElement extends HTMLElement {
 static observedAttributes=['data'];
 connectedCallback(){this.render()}
 attributeChangedCallback(){if(this.isConnected&&!this.contains(document.activeElement))this.render()}
 get value(){try{return JSON.parse(this.getAttribute('data')||'{}')}catch{return {}}}
}
class LessonTools extends DataElement {
 render(){const {lesson:l,admin,blocks=[],steps=[]}=this.value;if(!l)return;
 this.innerHTML=`${admin?`<details class="br-edit"><summary>Изменить занятие</summary><form class="br-edit-form">${field('Название','title',l.title,'text','required maxlength="180"')}${field('Дата и время · время устройства','startsAt',localDate(l.starts_at),'datetime-local','required')}${field('Длительность, мин','duration',l.duration,'number','required min="15" max="480"')}${field('Место','location',l.location,'text','required maxlength="180"')}<label>Тип<select name="type"><option value="regular" ${l.type==='regular'?'selected':''}>Обычное занятие</option><option value="olympiad" ${l.type==='olympiad'?'selected':''}>Олимпиада</option></select></label>${check('Контрольная работа','hasTest',l.has_test)}<label>Оценивание<select name="gradeMode">${[['points','Баллы от 0 до 100'],['school','Оценки от 5+ до 2-'],['percent','Процент решённых задач'],['none','Без оценок']].map(([k,v])=>`<option value="${k}" ${l.grade_mode===k?'selected':''}>${v}</option>`).join('')}</select></label>${check('Вести журнал посещений','attendanceEnabled',l.attendance_enabled)}${field('Штраф вне занятия, %','outsidePenalty',l.outside_penalty,'number','min="0" max="100" required')}${field('Штраф за повтор, %','attemptPenalty',l.attempt_penalty,'number','min="0" max="100" required')}${saveButton}</form></details>`:''}
 ${blocks.length?`<button class="br-button br-outline-return" type="button" aria-label="Открыть оглавление">☰ Оглавление</button><nav class="br-material-nav" aria-label="Навигация по наполнению"><label>Перейти к материалу<select aria-label="Выбрать блок или шаг"><option value="">Блоки и шаги</option>${blocks.map((b,i)=>`<optgroup label="${esc(b.title)}"><option value="block-${esc(b.id)}">${i+1}. ${esc(b.title)}</option>${steps.filter(s=>s.block_id===b.id).map((s,j)=>`<option value="step-${esc(s.id)}">${i+1}.${j+1} ${esc(s.title)}</option>`).join('')}</optgroup>`).join('')}</select></label><div class="br-block-links">${blocks.map((b,i)=>`<a href="#block-${esc(b.id)}">${i+1}. ${esc(b.title)}</a>`).join('')}</div></nav>`:''}`;
 if(admin)wire(this.querySelector('form'),(d,f)=>({action:'updateLesson',lessonId:l.id,title:d.get('title'),location:d.get('location'),startsAt:new Date(d.get('startsAt')).toISOString(),duration:Number(d.get('duration')),type:d.get('type'),hasTest:d.has('hasTest'),gradeMode:d.get('gradeMode'),attendanceEnabled:d.has('attendanceEnabled'),outsidePenalty:Number(d.get('outsidePenalty')),attemptPenalty:Number(d.get('attemptPenalty'))}));
 if(!blocks.length)return;
 const links=this.querySelector('.br-block-links');
 const select=this.querySelector('select[aria-label]');
 const items=[...select.options].filter(o=>o.value);
 const dialog=document.createElement('dialog');
 dialog.className='br-popup br-toc';
 dialog.setAttribute('aria-label','Оглавление занятия');
 dialog.innerHTML=`<button type="button" class="br-button close" aria-label="Закрыть">×</button>
 <h2>Оглавление</h2><input type="search" aria-label="Поиск по блокам и шагам" placeholder="Название или номер шага" autofocus>
 <nav>${items.map(o=>`<button type="button" data-id="${esc(o.value)}" class="${o.value.startsWith('block-')?'section':'sub'}">${esc(o.text)}</button>`).join('')}</nav>
 <p hidden>Ничего не найдено</p>`;
 this.append(dialog);
 const search=dialog.querySelector('input'),rows=[...dialog.querySelectorAll('[data-id]')];
 const filter=()=>{
   const q=search.value.trim().toLowerCase();
   let parent,whole;
   for(const row of rows){
     const hit=row.textContent.toLowerCase().includes(q);
     if(row.classList.contains('section')){parent=row;whole=hit}
     row.hidden=!(whole||hit);
     if(hit)parent.hidden=false;
   }
   dialog.querySelector('p').hidden=rows.some(r=>!r.hidden);
 };
 search.oninput=filter;
 search.onkeydown=e=>{if(e.key==='Enter')rows.find(r=>!r.hidden&&r.textContent.toLowerCase().includes(search.value.trim().toLowerCase()))?.click()};
 dialog.querySelector('.close').onclick=()=>dialog.close();
 this.querySelector('.br-outline-return').onclick=()=>{
   search.value='';filter();
   const visible=rows.filter(r=>document.getElementById(r.dataset.id)?.getBoundingClientRect().top<=170);
   const current=visible.at(-1)||rows[0];
   rows.forEach(r=>r.setAttribute('aria-current',String(r===current)));
   dialog.showModal();search.focus();current.scrollIntoView({block:'nearest'});
 };
 const jump=id=>{
   if(!items.some(o=>o.value===id))return;
   if(dialog.open)dialog.close();
   const tab=document.querySelector('.lesson-tabs [role=tab]');
   if(tab&&tab.getAttribute('aria-selected')!=='true')tab.focus({preventScroll:true});
   if(tab&&tab.getAttribute('aria-selected')!=='true')tab.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}));
   let remaining=60;
   const show=()=>{
     if(!this.isConnected||this.lastJump!==show)return;
     const target=document.getElementById(id);
     if(!target||!target.getClientRects().length){if(--remaining)requestAnimationFrame(show);return}
     target.tabIndex=-1;target.focus({preventScroll:true});
     target.scrollIntoView({block:'start',behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});
     target.classList.add('br-arrived');
     setTimeout(()=>target.classList.remove('br-arrived'),2000);
     history.replaceState(history.state,'','#'+id);
   };
   this.lastJump=show;requestAnimationFrame(show);
 };
 select.onchange=()=>{jump(select.value);select.value=''};
 links.querySelectorAll('a').forEach(a=>a.onclick=e=>{e.preventDefault();jump(a.hash.slice(1))});
 rows.forEach(r=>r.onclick=()=>jump(r.dataset.id));
 if(this.lessonId!==l.id){this.lessonId=l.id;jump(location.hash.slice(1))}
 }
}
class CourseTools extends DataElement {
 render(){const {course:c,user,finalGrades=[]}=this.value;if(!c)return;const admin=user.role==='admin';
 this.innerHTML=`${admin?`<details class="br-edit"><summary>Изменить курс</summary><form class="br-edit-form" data-course>${field('Название курса','title',c.title,'text','required maxlength="180"')}<label class="br-wide">Описание<textarea name="description" rows="4" maxlength="2000">${esc(c.description||'')}</textarea></label>${saveButton}</form></details>`:''}
 <details class="br-final-journal" id="final-grades" ${location.hash==='#final-grades'?'open':''}><summary>${admin?'Итоговые оценки за курс':'Моя итоговая оценка'}</summary><p class="br-hint">Отдельная оценка преподавателя · шкала 0–100</p><div class="br-final-list">${finalGrades.map(g=>`<${admin?'form':'section'} class="br-final-row" data-user="${esc(g.id)}"><strong>${admin?esc(fullName(g)):'Итог за курс'}</strong>${admin?`${field('Оценка / 100','value',g.value,'number','min="0" max="100" step="1"')}${field('Комментарий','comment',g.comment,'text','maxlength="1000"')}${saveButton}`:`<b>${g.value??'Ещё не выставлена'}</b><p>${esc(g.comment||'')}</p>`}</${admin?'form':'section'}>`).join('')||'<p>На курс пока никто не записан.</p>'}</div></details>`;
 if(admin){wire(this.querySelector('[data-course]'),d=>({action:'updateCourse',courseId:c.id,title:d.get('title'),description:d.get('description')}));this.querySelectorAll('form[data-user]').forEach(f=>wire(f,d=>({action:'finalGrade',courseId:c.id,userId:f.dataset.user,value:d.get('value')===''?null:Number(d.get('value')),comment:d.get('comment')}),()=>{}))}
 }
}
class Deadline extends DataElement {
 disconnectedCallback(){clearInterval(this.timer)}
 connectedCallback(){this.render();this.timer=setInterval(()=>this.status(),1000)}
 status(){const b=this.value.block;if(!b)return;const el=this.querySelector('[data-status]');if(el)el.textContent=b.closes_at?(Date.parse(b.closes_at)<=Date.now()?'Приём решений завершён · только просмотр':'Решения принимаются до '+new Date(b.closes_at).toLocaleString('ru-RU')):'Без срока закрытия'}
 render(){const {block:b,admin}=this.value;if(!b)return;this.innerHTML=`<div class="br-deadline-note" data-status role="status"></div>${admin?`<details class="br-edit br-deadline-edit"><summary>Срок приёма решений</summary><form class="br-edit-form">${field('Закрытие · время устройства','closesAt',localDate(b.closes_at),'datetime-local')}<p class="br-hint">После срока материалы остаются доступны. Пустое поле снимает ограничение.</p>${saveButton}</form></details>`:''}`;this.status();if(admin)wire(this.querySelector('form'),d=>({action:'updateBlock',blockId:b.id,closesAt:d.get('closesAt')?new Date(d.get('closesAt')).toISOString():null}))}
}
customElements.define('br-lesson-tools',LessonTools);customElements.define('br-course-tools',CourseTools);customElements.define('br-deadline',Deadline);
