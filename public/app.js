'use strict';
const $ = id => document.getElementById(id);
const examples = {
  public: ['Что входит в программу курса?', 'GPT ответит по открытому источнику. Личный договор не открывается.'],
  agree: ['Сколько индивидуальных консультаций предусмотрено моим договором?', 'Проверка согласия: отправьте вопрос о консультациях и нажмите «Разрешить». Счётчик увеличится на один.'],
  decline: ['Какая персональная стоимость обучения указана в моём договоре?', 'Проверка отказа: отправьте вопрос о стоимости и нажмите «Отказать». Счётчик останется прежним.'],
  mixed: ['Что входит в программу курса и есть ли в моём договоре индивидуальные консультации?', 'Вопрос содержит личную часть: весь запрос пойдёт в закрытую ветку.'],
};
let working = false, pendingCard = null, lastCount = 0;
function setBusy(value) {
  working = value; $('busy').hidden = !value; $('send').disabled = value; $('reset').disabled = value;
  document.querySelectorAll('.consent-actions button').forEach(b => b.disabled = value);
}
async function api(body) {
  const response = await fetch('/api', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)});
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || 'Не удалось обработать запрос.');
  return data;
}
function scrollLog() { $('chat-log').scrollTop = $('chat-log').scrollHeight; }
function userMessage(text) {
  $('welcome')?.remove();
  const article = document.createElement('article'); article.className = 'message user';
  const p = document.createElement('p'); p.textContent = text; article.append(p); $('chat-log').append(article); scrollLog();
}
function count(value) {
  $('counter').textContent = String(value);
  if (value !== lastCount) { const el = document.querySelector('.counter'); el.classList.remove('bump'); void el.offsetWidth; el.classList.add('bump'); }
  lastCount = value;
}
function telemetry(data) {
  count(data.stub_calls ?? lastCount);
  const local = data.route === 'local', pub = data.route === 'public';
  $('route-status').textContent = local ? 'Локальный маршрут' : pub ? 'Публичный маршрут' : 'Нужно уточнение';
  $('route-status').className = 'route-status' + (local ? ' local' : '');
  $('source-label').textContent = local ? 'Личный договор' : pub ? 'Программа курса' : 'Источник не выбран';
  $('source-detail').textContent = data.source || '—';
  $('model-label').textContent = data.model || 'Без вызова модели';
  $('model-detail').textContent = data.status === 'consent_required' ? 'Ждём вашего согласия' : data.status === 'declined' ? 'Вызов отменён' : local ? 'Программная заглушка' : pub ? 'Реальный внешний API' : 'Без передачи данных';
  $('route-reason').textContent = data.reason || '';
  $('role').textContent = data.role || '—'; $('external').textContent = data.external_called ? 'Да · OpenAI Responses API' : 'Нет';
  $('private-read').textContent = data.private_document_read ? 'Да · после согласия' : 'Нет';
  $('actual-model').textContent = data.actual_model || '—';
  $('node-router').className = 'pipeline-node active';
  $('node-source').className = 'pipeline-node' + (pub || local ? ' active' : '') + (local ? ' local' : '');
  $('node-model').className = 'pipeline-node' + (data.status === 'answered' ? ' active' : '') + (local ? ' local' : '');
}
function resolvePending(text) {
  if (pendingCard) { pendingCard.replaceChildren(); const p = document.createElement('p'); p.className='consent-resolved'; p.textContent=text; pendingCard.append(p); pendingCard=null; }
}
function assistantMessage(data) {
  const article = document.createElement('article'); article.className = 'message assistant ' + (data.route || '') + (data.status === 'error' ? ' error' : '');
  const badge = document.createElement('div'); badge.className = 'message-badge';
  const tag = document.createElement('span'); tag.textContent = data.route === 'local' ? 'Заглушка Qwen' : data.route === 'public' ? (data.external_called ? 'Ответ GPT' : 'GPT недоступен') : 'Маршрутизатор';
  badge.append(tag, document.createTextNode(data.role || 'Помощник')); const p = document.createElement('p'); p.textContent = data.answer;
  article.append(badge,p);
  if (data.status === 'consent_required') {
    const card = document.createElement('div'); card.className='consent-card';
    const h = document.createElement('h4'); h.textContent='Разрешить обработку личного документа?';
    const detail=document.createElement('p'); detail.textContent='Источник: вымышленный личный договор. Исполнитель: Заглушка Qwen внутри приложения. Внешняя модель не вызывается. Согласие относится только к этому запросу.';
    const path=document.createElement('code'); path.textContent=data.source;
    const actions=document.createElement('div'); actions.className='consent-actions';
    for (const [label,allow] of [['Разрешить',true],['Отказать',false]]) { const b=document.createElement('button'); b.type='button'; b.textContent=label; if(allow)b.className='agree'; b.addEventListener('click',()=>consent(allow)); actions.append(b); }
    card.append(h,detail,path,actions); article.append(card); pendingCard=card;
  }
  if (data.external_called) {const receipt=document.createElement('div'); receipt.className='receipt'; receipt.textContent='OpenAI · '+data.actual_model+' · передана только открытая программа';article.append(receipt);}
  if (data.private_document_read) {const receipt=document.createElement('div');receipt.className='receipt';receipt.textContent='Согласие получено · вызовов заглушки: '+data.stub_calls+' · внешний API не вызывался';article.append(receipt);}
  $('chat-log').append(article); telemetry(data); scrollLog();
}
function showError(error) { assistantMessage({status:'error', answer:error.message || 'Ошибка соединения. Повторите запрос.', role:'Помощник',stub_calls:lastCount}); }
async function submit(text) {
  if(working || !text.trim())return;
  setBusy(true); resolvePending('Согласие отменено новым вопросом.'); userMessage(text); $('question').value=''; $('question').style.height='auto';
  try {assistantMessage(await api({action:'message',message:text}));} catch(error){showError(error);} finally{setBusy(false);$('question').focus();}
}
async function consent(allow) {
  if(working)return;
  setBusy(true);
  try {const data=await api({action:'consent',consent:allow});resolvePending(allow?'Вы разрешили обработку этого документа.':'Вы отказали в обработке документа.');assistantMessage(data);}catch(error){showError(error);}finally{setBusy(false);}
}
$('composer').addEventListener('submit',e=>{e.preventDefault();submit($('question').value.trim());});
$('question').addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();submit($('question').value.trim());}});
$('question').addEventListener('input',()=>{ $('question').style.height='auto'; $('question').style.height=Math.min($('question').scrollHeight,140)+'px'; });
document.querySelectorAll('[data-prompt]').forEach(b=>b.addEventListener('click',()=>submit(b.dataset.prompt)));
document.querySelectorAll('[data-scenario]').forEach(b=>b.addEventListener('click',()=>{if(working)return;document.querySelectorAll('[data-scenario]').forEach(x=>x.setAttribute('aria-pressed',String(x===b)));const [text,note]=examples[b.dataset.scenario];$('question').value=text;$('scenario-note').textContent=note;$('question').focus();}));
$('reset').addEventListener('click',async()=>{if(working)return;setBusy(true);try{await api({action:'reset'});location.reload();}catch(error){showError(error);setBusy(false);}});
function dialog(title,text){$('dialog-title').textContent=title;$('dialog-body').className='';$('dialog-body').textContent=text;$('info-dialog').showModal();}
$('show-contract').addEventListener('click',()=>{
  if(working)return;
  dialog('Личный договор · учебный макет','Источник: documents/private_contract.md\n\nДля просмотра приложение прочитает вымышленный договор и покажет его здесь. Данные не отправляются в OpenAI. Просмотр не вызывает Заглушку Qwen и не меняет её счётчик.\n\nРазрешить открытие документа?');
  const actions=document.createElement('div');actions.className='consent-actions';
  const open=document.createElement('button');open.className='agree';open.textContent='Разрешить просмотр';
  const cancel=document.createElement('button');cancel.textContent='Не открывать';cancel.addEventListener('click',()=>$('info-dialog').close());
  open.addEventListener('click',async()=>{
    open.disabled=true;cancel.disabled=true;setBusy(true);
    try{
      const data=await api({action:'preview_contract',consent:true});
      const body=$('dialog-body');body.replaceChildren();body.className='contract-preview';
      const label=document.createElement('div');label.className='contract-kicker';label.textContent='УЧЕБНЫЙ МАКЕТ · ВСЕ ДАННЫЕ ВЫМЫШЛЕНЫ';
      const paper=document.createElement('div');paper.className='contract-paper';
      const title=document.createElement('h3');title.textContent='Договор об обучении';paper.append(title);
      for(const block of data.document.split(/\n\s*\n/).filter(x=>x.trim()&&!x.startsWith('#'))){const p=document.createElement('p');p.textContent=block.replace(/\n/g,' ');paper.append(p);}
      const note=document.createElement('p');note.className='contract-footnote';note.textContent='Показан файл '+data.source+'. Вызовы Qwen: '+data.stub_calls+'. Согласие на просмотр не разрешает обработку новых вопросов.';
      body.append(label,paper,note);
    }catch(error){$('dialog-body').textContent=error.message;}finally{setBusy(false);}
  });
  actions.append(open,cancel);$('dialog-body').append(actions);
});
$('show-sources').addEventListener('click',()=>dialog('Открытая программа курса','Учебный центр «Практика» · все сведения вымышлены.\n\nКурс «AI-помощники с нуля»: 6 недель онлайн, 12 групповых занятий по 90 минут, записи, 6 домашних заданий и общий чат с куратором.\n\nТемы: промптинг, документы, инструменты агента, маршрутизация, защита данных и итоговый проект. Записи доступны 3 месяца. Стоимость стандартной программы — 24 000 ₽, возможны две равные части. После итогового проекта выдаётся сертификат.\n\nИндивидуальные консультации не входят в стандартную программу. Индивидуальные условия определяются личным договором.\n\nИсточник: documents/public_program.md'));
$('show-how').addEventListener('click',()=>dialog('Сначала маршрут. Потом данные.','1. Маршрутизатор проверяет вопрос до открытия документов.\n\n2. Распознанный общий вопрос вызывает GPT через OpenAI Responses API. Модель получает только открытый документ и стандартную формулировку вопроса. Исходный запрос и история чата в API не передаются.\n\n3. Личный или смешанный вопрос остаётся в закрытой ветке. Перед чтением личного документа приложение показывает источник и запрашивает согласие.\n\n4. После согласия запускается Заглушка Qwen, и счётчик увеличивается. При отказе документ не открывается и счётчик не меняется.\n\nЭто версия Lite: Qwen не подключён, ответ по содержимому личного договора не формируется. Счётчик хранится в подписанной сессии браузера. Все данные вымышлены.'));
$('close-dialog').addEventListener('click',()=>$('info-dialog').close());
$('info-dialog').addEventListener('click',e=>{if(e.target===$('info-dialog')){const r=e.target.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)e.target.close();}});
async function init(){try{const r=await fetch('/api');if(!r.ok)throw new Error();const d=await r.json();count(d.stub_calls);$('api-status').textContent=d.gpt_configured?'GPT подключён':'GPT требует настройки';$('api-status').className='api-status '+(d.gpt_configured?'online':'offline');if(d.pending){$('welcome')?.remove();assistantMessage({route:'local',role:'Помощник по личным условиям',source:'documents/private_contract.md',model:'Заглушка Qwen',status:'consent_required',stub_calls:d.stub_calls,answer:'В этой сессии остался личный запрос. Разрешить обработку или отказаться?',reason:'Согласие ещё не получено.'});}}catch{$('api-status').textContent='Нет связи с сервером';$('api-status').className='api-status offline';}}
init();
