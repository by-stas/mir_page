import {api,esc,fullName} from './br-common.js?v=20261108';

export async function recovery(admin=false){
 const dialog=document.createElement('dialog');
 dialog.className='br-popup';
 dialog.setAttribute('aria-labelledby','recovery-title');
 dialog.innerHTML=`<button type="button" class="br-button close" aria-label="Закрыть">×</button>
 <h2 id="recovery-title">${admin?'Код для ученика':'Восстановление пароля'}</h2>
 <form>
 ${admin?`<p>Проверьте личность ученика. При совпадении ФИО сверьте дату регистрации и ID.</p>
 <label>Ученик<select name="userId" required><option value="">Загрузка…</option></select></label>
 <label>Ваш пароль администратора<input name="password" type="password" autocomplete="current-password" required minlength="12" maxlength="128"></label>`:
 `<p>Получите одноразовый код у администратора. Он действует 15 минут. Для восстановления доступа администратора обратитесь к владельцу сервера.</p>
 <label>Код восстановления<input required name="code" autocomplete="one-time-code" maxlength="50" spellcheck="false"></label>
 <label>Новый пароль · 12–128 символов<input name="password" type="password" autocomplete="new-password" required minlength="12" maxlength="128"></label>
 <label>Повторите пароль<input name="repeat" type="password" autocomplete="new-password" required maxlength="128"></label>`}
 <button class="br-button primary" type="submit">${admin?'Выдать новый код':'Сохранить пароль'}</button></form>
 <div role="status"></div>`;
 document.body.append(dialog);
 dialog.onclose=()=>dialog.remove();
 dialog.querySelector('.close').onclick=()=>dialog.close();
 dialog.showModal();
 const form=dialog.querySelector('form'),status=dialog.querySelector('[role=status]'),button=form.querySelector('button');
 form.onsubmit=async e=>{
   e.preventDefault();
   const {userId,password,repeat,code}=Object.fromEntries(new FormData(form));
   if(!admin&&repeat!==password){status.textContent='Пароли не совпадают';return}
   button.disabled=true;
   try{
     const result=await api('/api/account',admin?{action:'issueCode',userId,password}:{action:'resetPassword',code,password});
     const student=admin?form.elements.userId.selectedOptions[0].textContent:'';
     form.remove();
     status.innerHTML=admin?`<strong>${esc(student)}</strong><p>Передайте код лично ученику. Он действует 15 минут и заменяет предыдущий.</p><code>${esc(result.code)}</code>`:
       'Пароль изменён. Войдите с новым паролем. Все прежние сеансы завершены.';
     const done=document.createElement('button');
     done.className='br-button primary';done.textContent=admin?'Готово':'Ко входу';
     done.onclick=()=>admin?dialog.close():location.assign('/login');
     status.append(done);done.focus();
   }catch(error){status.textContent=error.message;button.disabled=false}
 };
 if(admin){
   try{
    const {students}=await api('/api/account',{action:'recoveryStudents'});
    form.elements.userId.replaceChildren(new Option(students.length?'Выберите ученика':'Нет учеников',''),
      ...students.map(u=>new Option(fullName(u)+' · '+new Date(u.created_at).toLocaleString('ru-RU')+' · '+u.id,u.id)));
   }catch(error){status.textContent=error.message;button.disabled=true}
 }
}
document.addEventListener('click',event=>{if(event.target.closest('[data-recover]'))recovery()});
