'use strict';
const DEFINITIONS=[
  {id:'new-year',title:'С Новым годом!',date:'31 декабря',sendDate:'2026-12-31',file:'Caviar_New_Year_2027'},
  {id:'holiday-hours',title:'Работаем в праздники',date:'4 января',sendDate:'2027-01-04',file:'Caviar_Holiday_Hours_2027'},
  {id:'christmas',title:'С Рождеством!',date:'7 января',sendDate:'2027-01-07',file:'Caviar_Christmas_2027'}
];
const isEditor=new URLSearchParams(location.search).get('edit')==='1';
const STORE='caviar-holiday-mailings-2027-draft-v1';
const $=id=>document.getElementById(id);
const empty=()=>Object.fromEntries(DEFINITIONS.map(x=>[x.id,{text:'',link:'',image:'',filename:''}]));
let state=empty(), published=empty(), views=new Map(), toastTimer;
let publishedSha=null,draftBaseSha=null,publishing=false;
const icons={image:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="8.5" cy="8.5" r="1.4"/><path d="m21 15-5-5-9 11M3 15l3-3 3 3"/></svg>',copy:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/></svg>',download:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3v13m-5-5 5 5 5-5M4 17v3h16v-3"/></svg>'};
function notify(message,error=false){const el=$('toast');el.textContent=message;el.classList.toggle('error',error);el.hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>el.hidden=true,4200)}
function webUrl(value){try{const url=new URL(value.trim());return ['http:','https:'].includes(url.protocol)?url.href:''}catch{return ''}}
function imageUrl(value){if(typeof value!=='string'||!value.trim())return '';value=value.trim();if(/^data:image\/(jpeg|png|webp|gif);base64,[a-zA-Z0-9+/=]+$/.test(value))return value;try{const u=new URL(value,location.href);if(['https:','http:'].includes(u.protocol))return value}catch{}return ''}
function normalize(data){if(!data||typeof data.campaigns!=='object'||data.campaigns===null)throw Error('Некорректный формат content.json');const result=empty();for(const d of DEFINITIONS){const item=data.campaigns[d.id];if(item&&typeof item==='object')for(const key of ['text','link','image','filename'])result[d.id][key]=typeof item[key]==='string'?item[key]:'';}return result}
function dataString(){return JSON.stringify({version:1,campaigns:state},null,2)+'\n'}
function clone(obj){return structuredClone(obj)}
function ready(item){return !!(item.text.trim()&&webUrl(item.link)&&imageUrl(item.image))}
function updateCount(){let count=DEFINITIONS.filter(x=>ready(state[x.id])&&!views.get(x.id)?.imageFailed).length;$('ready-count').textContent=count+' / '+DEFINITIONS.length}
// Keep original image bytes in IndexedDB: localStorage is too small for photographs.
const DRAFT_DB='caviar-holiday-mailings-2027';
let draftQueue=Promise.resolve(),draftRevision=0;
function draftTransaction(mode,action){
  return new Promise((resolve,reject)=>{
    const request=indexedDB.open(DRAFT_DB,1);
    request.onupgradeneeded=()=>request.result.createObjectStore('drafts');
    request.onerror=()=>reject(request.error);
    request.onsuccess=()=>{
      const db=request.result;
      try{
        const tx=db.transaction('drafts',mode),result=action(tx.objectStore('drafts'));
        tx.oncomplete=()=>{db.close();resolve(result.result)};
        tx.onabort=tx.onerror=()=>{db.close();reject(tx.error||Error('Не удалось сохранить черновик'))};
      }catch(err){db.close();reject(err)}
    };
  });
}
function writeDraft(value){
  const next=draftQueue.then(()=>draftTransaction('readwrite',store=>value===null?store.delete(STORE):store.put(value,STORE)));
  draftQueue=next.catch(()=>{});
  return next;
}
async function readDraft(){
  try{const value=await draftTransaction('readonly',store=>store.get(STORE));if(value)return value}catch{}
  const legacy=localStorage.getItem(STORE);
  return legacy?JSON.parse(legacy):null;
}
async function clearDraft(){
  ++draftRevision;
  try{localStorage.removeItem(STORE)}catch{}
  await writeDraft(null);
}
function saveDraft(){
  const revision=++draftRevision;
  const snapshot={version:1,campaigns:clone(state),baseSha:draftBaseSha};
  $('draft-status').textContent='Сохраняем черновик…';
  writeDraft(snapshot).then(()=>{
    try{localStorage.removeItem(STORE)}catch{}
    if(revision===draftRevision)$('draft-status').textContent='Черновик сохранён';
  }).catch(()=>{
    if(revision!==draftRevision)return;
    $('draft-status').textContent='Не удалось сохранить черновик';
    notify('Не удалось сохранить черновик в браузере. Опубликуйте материалы или скачайте content.json перед закрытием страницы.',true);
  });
}
function combined(item){const text=item.text.trim();const link=webUrl(item.link);return [text,link].filter(Boolean).join('\n\n')}
async function copyText(text){if(!text)return;try{await navigator.clipboard.writeText(text)}catch{const el=document.createElement('textarea');el.value=text;el.style.position='fixed';el.style.opacity='0';document.body.append(el);el.select();const success=document.execCommand('copy');el.remove();if(!success)throw Error('Копирование недоступно')}}
function fileDownload(url,name){const a=document.createElement('a');a.href=url;a.download=name;a.rel='noopener';document.body.append(a);a.click();a.remove()}
function saveBlob(blob,name){const url=URL.createObjectURL(blob);fileDownload(url,name);setTimeout(()=>URL.revokeObjectURL(url),2000)}
function extension(mime){return ({'image/jpeg':'jpg','image/png':'png','image/webp':'webp','image/gif':'gif'})[mime]||'jpg'}
function filename(item,d,mime){if(mime)return d.file+'.'+extension(mime);if(item.filename&&/\.(jpe?g|png|webp|gif)$/i.test(item.filename))return d.file+'.'+item.filename.split('.').pop().toLowerCase();const m=item.image.match(/^data:image\/([^;]+);/);if(m)return d.file+'.'+extension('image/'+m[1]);const path=item.image.split(/[?#]/)[0];return d.file+'.'+(path.match(/\.(jpe?g|png|webp|gif)$/i)?.[1]||'jpg')}
async function downloadImage(d,button){const item=state[d.id];const src=imageUrl(item.image);if(!src)return;button.disabled=true;try{const response=await fetch(src);if(!response.ok)throw Error('Не удалось скачать');const blob=await response.blob();if(!blob.type.startsWith('image/'))throw Error('Ссылка не ведёт на изображение');saveBlob(blob,filename(item,d,blob.type));notify('Изображение скачивается')}catch{const a=document.createElement('a');a.href=src;a.target='_blank';a.rel='noopener';a.click();notify('Изображение открыто отдельно. Сохраните его через меню браузера.')}finally{button.disabled=false}}
function setStatus(d,view){const item=state[d.id];const hasSome=!!(item.text.trim()||item.link.trim()||item.image.trim());const complete=ready(item)&&!view.imageFailed;const badge=view.status;badge.className='status'+(complete?' ready':hasSome?' partial':'');badge.textContent=complete?'Готово к отправке':hasSome?'Заполнено не полностью':'Ожидает материалы';updateCount()}
function setImage(d,view){const item=state[d.id],src=imageUrl(item.image);view.imageFailed=false;view.visual.classList.toggle('filled',!!src);view.visual.replaceChildren();if(src){const img=document.createElement('img');img.alt='Изображение для рассылки «'+d.title+'»';img.onload=()=>{view.imageFailed=false;setStatus(d,view)};img.onerror=()=>{view.imageFailed=true;view.visual.classList.remove('filled');view.visual.innerHTML='<div class="empty-art">'+icons.image+'<span>Не удалось загрузить изображение</span></div>';if(view.download)view.download.disabled=true;setStatus(d,view)};img.src=src;view.visual.append(img)}else{view.visual.innerHTML='<div class="empty-art">'+icons.image+'<span>Изображение не добавлено</span></div>'}if(view.download)view.download.disabled=!src;if(view.imageNote){view.imageNote.textContent=item.image.startsWith('data:')?'Файл добавлен: '+(item.filename||'изображение'):item.image?'Изображение по ссылке':'JPG, PNG, WebP или GIF · до 25 МБ, без сжатия';view.imageNote.classList.remove('error')}setStatus(d,view)}
function buildCard(d){const card=document.createElement('article');card.className='card';card.dataset.id=d.id;card.innerHTML='<div class="send-date"><span>Дата отправки</span><time></time></div><div class="card-head"><h2></h2><span class="status"></span></div><div class="visual"></div><div class="content"></div>';card.querySelector('h2').textContent=d.title;const date=card.querySelector('time');date.textContent=d.date;date.dateTime=d.sendDate;const view={card,status:card.querySelector('.status'),visual:card.querySelector('.visual'),content:card.querySelector('.content')};views.set(d.id,view);if(isEditor)buildEditor(d,view);else buildManager(d,view);setImage(d,view);return card}
function buildManager(d,view){const item=state[d.id];view.content.innerHTML='<div><div class="field-label">Текст сообщения</div><p class="message"></p></div><div><div class="field-label">Ссылка для клиента</div><span class="link-slot"></span></div><div class="actions"><button class="button primary copy">'+icons.copy+' Скопировать текст со ссылкой</button><button class="button secondary download">'+icons.download+' Скачать изображение</button></div>';const message=view.content.querySelector('.message');message.textContent=item.text.trim()||'Текст появится после публикации.';message.classList.toggle('empty',!item.text.trim());const slot=view.content.querySelector('.link-slot');const url=webUrl(item.link);if(url){const a=document.createElement('a');a.href=url;a.target='_blank';a.rel='noopener';a.className='url';a.textContent=item.link.trim();slot.append(a)}else{slot.innerHTML='<span class="url empty">Ссылка пока не добавлена</span>'}const copy=view.content.querySelector('.copy');copy.disabled=!item.text.trim();copy.addEventListener('click',async()=>{try{await copyText(combined(item));notify('Сообщение скопировано')}catch{notify('Не удалось скопировать. Выделите текст вручную.',true)}});view.download=view.content.querySelector('.download');view.download.addEventListener('click',()=>downloadImage(d,view.download))}
async function prepareImage(file){
  if(!['image/jpeg','image/png','image/webp','image/gif'].includes(file.type))throw Error('Выберите JPG, PNG, WebP или GIF');
  if(file.size>25*1024*1024)throw Error('Файл должен быть меньше 25 МБ');
  // No canvas, scaling or re-encoding. FileReader preserves the original bytes.
  const url=await new Promise((resolve,reject)=>{
    const reader=new FileReader();
    reader.onload=()=>resolve(reader.result);
    reader.onerror=()=>reject(Error('Не удалось прочитать файл'));
    reader.readAsDataURL(file);
  });
  const image=new Image(),preview=URL.createObjectURL(file);
  try{
    await new Promise((resolve,reject)=>{image.onload=resolve;image.onerror=()=>reject(Error('Некорректный файл изображения'));image.src=preview});
  }finally{URL.revokeObjectURL(preview)}
  return {url,filename:file.name};
}
function buildEditor(d,view){const item=state[d.id];view.content.innerHTML='<div class="editor-fields"><label><span class="field-label">Текст сообщения</span><textarea placeholder="Введите текст для клиента"></textarea></label><label><span class="field-label">Ссылка для клиента</span><input class="client-link" type="url" placeholder="https://caviar-phones.ru/…"></label><label><span class="field-label">Изображение по ссылке</span><input class="image-link" type="text" placeholder="https://… или путь к файлу"></label><div class="image-tools"><label class="button secondary">'+icons.image+' Выбрать файл<input type="file" accept="image/jpeg,image/png,image/webp,image/gif"></label><button class="remove" type="button">Удалить</button></div><p class="image-note"></p></div><div class="actions"><button class="button primary preview-copy">'+icons.copy+' Скопировать текст со ссылкой</button></div>';const textarea=view.content.querySelector('textarea'),link=view.content.querySelector('.client-link'),imageLink=view.content.querySelector('.image-link'),input=view.content.querySelector('input[type=file]'),remove=view.content.querySelector('.remove'),preview=view.content.querySelector('.preview-copy');view.imageNote=view.content.querySelector('.image-note');textarea.value=item.text;link.value=item.link;imageLink.value=item.image.startsWith('data:')?'':item.image;preview.disabled=!item.text.trim();textarea.addEventListener('input',()=>{item.text=textarea.value;preview.disabled=!item.text.trim();saveDraft();setStatus(d,view)});link.addEventListener('input',()=>{item.link=link.value;saveDraft();setStatus(d,view)});imageLink.addEventListener('change',()=>{item.image=imageLink.value.trim();item.filename='';saveDraft();setImage(d,view)});input.addEventListener('change',async()=>{if(!input.files[0])return;input.disabled=true;try{const prepared=await prepareImage(input.files[0]);item.image=prepared.url;item.filename=prepared.filename;imageLink.value='';saveDraft();setImage(d,view);notify('Изображение добавлено в черновик')}catch(err){view.imageNote.textContent=err.message;view.imageNote.classList.add('error');notify(err.message,true)}finally{input.disabled=false;input.value=''}});remove.addEventListener('click',()=>{item.image='';item.filename='';imageLink.value='';saveDraft();setImage(d,view)});preview.addEventListener('click',async()=>{try{await copyText(combined(item));notify('Сообщение скопировано')}catch{notify('Не удалось скопировать',true)}})}
function render(){views.clear();$('cards').replaceChildren();for(const d of DEFINITIONS)$('cards').append(buildCard(d));updateCount()}

const GITHUB_API='https://api.github.com/repos/stoliarovd-mitrey/black_edition';
const MATERIALS_PATH='holiday-mailings-2027/';
const GITHUB_COMMIT='https://github.com/stoliarovd-mitrey/black_edition/commit/';
async function blobSha(raw){
  const bytes=new TextEncoder().encode(raw), header=new TextEncoder().encode('blob '+bytes.length+'\0');
  const input=new Uint8Array(header.length+bytes.length);input.set(header);input.set(bytes,header.length);
  try{return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-1',input)),b=>b.toString(16).padStart(2,'0')).join('')}catch{return null}
}
function utf8Base64(raw){const bytes=new TextEncoder().encode(raw);let out='';for(let i=0;i<bytes.length;i+=0x8000)out+=String.fromCharCode(...bytes.subarray(i,i+0x8000));return btoa(out)}
function publishStatus(message,type='pending',sha=''){const el=$('publish-status');el.hidden=false;el.className='publish-status '+type;el.textContent=message;if(/^[a-f0-9]{40}$/i.test(sha)){const a=document.createElement('a');a.href=GITHUB_COMMIT+sha;a.target='_blank';a.rel='noopener noreferrer';a.textContent='Открыть коммит ↗';el.append(' ',a)}}
function githubError(status){return ({401:'Токен не принят. Проверьте срок действия и введите новый токен.',403:'GitHub отказал в доступе. Проверьте разрешение Contents: Read and write для black_edition.',404:'Файл или репозиторий недоступен для токена. Проверьте доступ к black_edition.',409:'Файл изменился одновременно с публикацией. Обновите редактор и повторите после сверки.',422:'GitHub не принял изменение. Проверьте разрешения и правила ветки main.',429:'Превышен лимит запросов GitHub. Попробуйте позже.'})[status]||'GitHub вернул ошибку ('+status+'). Проверьте состояние репозитория перед повтором.'}
async function githubRequest(token,method,path,body){
  const headers={'Accept':'application/vnd.github+json','Authorization':'Bearer '+token,'X-GitHub-Api-Version':'2022-11-28'};
  if(body)headers['Content-Type']='application/json';
  const response=await fetch(GITHUB_API+path,{method,headers,body:body?JSON.stringify(body):undefined,credentials:'omit',cache:'no-store',redirect:'error',referrerPolicy:'no-referrer'});
  if(!response.ok)throw new Error(githubError(response.status));
  return response.json();
}
function checkSha(sha){if(!/^[a-f0-9]{40}$/i.test(sha))throw Error('GitHub не вернул версию файла. Изменения не внесены.');return sha}
function treeEntry(path,sha){return {path,mode:'100644',type:'blob',sha:checkSha(sha)}}
async function originalAssets(snapshot,token){
  const next=clone(snapshot),entries=new Map();
  for(const d of DEFINITIONS){
    const item=next[d.id];
    const match=item.image.match(/^data:(image\/(?:jpeg|png|webp|gif));base64,([a-zA-Z0-9+/=]+)$/);
    if(!match)continue;
    publishStatus('Загружаем оригинал: '+d.title+'…');
    const blob=await githubRequest(token,'POST','/git/blobs',{content:match[2],encoding:'base64'});
    const sha=checkSha(blob.sha),path='images/'+sha+'.'+extension(match[1]);
    entries.set(path,treeEntry(MATERIALS_PATH+path,sha));
    item.image=path;
  }
  return {next,entries:[...entries.values()]};
}
async function publishChanges(){
  if(publishing)return;
  const tokenField=$('github-token');
  let token=tokenField.value.trim();
  if(!token){publishStatus('Введите токен GitHub.','error');tokenField.focus();return}
  if(/\s/.test(token)){publishStatus('Токен не должен содержать пробелов.','error');return}
  tokenField.value='';
  const snapshot=clone(state);
  const invalid=DEFINITIONS.find(d=>{const item=snapshot[d.id];return (item.link.trim()&&!webUrl(item.link))||(item.image.trim()&&!imageUrl(item.image))});
  if(invalid){token='';publishStatus('Проверьте ссылку или изображение в карточке «'+invalid.title+'».','error');return}
  publishing=true;
  const controls=Array.from(document.querySelectorAll('#editor-tools button, #editor-tools input, #cards input, #cards textarea, #cards button')).map(el=>[el,el.disabled]);
  controls.forEach(([el])=>el.disabled=true);
  const button=$('publish');button.textContent='Публикуем…';
  let stage='get';
  try{
    publishStatus('Проверяем текущую версию в GitHub…');
    const head=checkSha((await githubRequest(token,'GET','/git/ref/heads/main')).object?.sha);
    const remote=await githubRequest(token,'GET','/contents/'+MATERIALS_PATH+'content.json?ref='+head);
    checkSha(remote.sha);
    if(remote.sha!==draftBaseSha&&!confirm('В GitHub находится версия, отличающаяся от исходного черновика. Публикация заменит файл целиком. Продолжить?')){
      publishStatus('Публикация отменена. Черновик сохранён; сверьте его с текущим файлом в GitHub.','error');return;
    }
    const {next,entries}=await originalAssets(snapshot,token);
    const raw=JSON.stringify({version:1,campaigns:next},null,2)+'\n';
    const nextSha=await blobSha(raw);
    if(nextSha===remote.sha){
      published=clone(snapshot);publishedSha=remote.sha;draftBaseSha=remote.sha;
      try{await clearDraft()}catch{notify('Не удалось удалить локальный черновик.',true)}
      $('draft-status').textContent='Опубликованная версия';
      publishStatus('Изменения уже опубликованы.','success');return;
    }
    // One atomic, non-forced Git commit for the original images and content.json.
    publishStatus('Сохраняем материалы в репозиторий…');
    const base=await githubRequest(token,'GET','/git/commits/'+head);
    const contentBlob=await githubRequest(token,'POST','/git/blobs',{content:utf8Base64(raw),encoding:'base64'});
    const contentSha=checkSha(contentBlob.sha);
    entries.push(treeEntry(MATERIALS_PATH+'content.json',contentSha));
    const tree=await githubRequest(token,'POST','/git/trees',{base_tree:checkSha(base.tree?.sha),tree:entries});
    const commit=await githubRequest(token,'POST','/git/commits',{message:'Update Caviar holiday mailing materials (original images)',tree:checkSha(tree.sha),parents:[head]});
    const commitSha=checkSha(commit.sha);
    stage='put';
    const result=await githubRequest(token,'PATCH','/git/refs/heads/main',{sha:commitSha,force:false});
    if(result.object?.sha!==commitSha)throw new Error('GitHub не подтвердил публикацию. Проверьте репозиторий.');
    // Keep originals in the open editor for preview while GitHub Pages deploys.
    published=clone(snapshot);publishedSha=contentSha;draftBaseSha=contentSha;
    try{await clearDraft()}catch{notify('Не удалось удалить локальный черновик.',true)}
    $('draft-status').textContent='Опубликовано в GitHub';
    publishStatus('Изменения опубликованы. GitHub Pages обновит страницу для менеджеров после сборки.', 'success',commitSha);
    notify('Материалы сохранены в GitHub без сжатия');
  }catch(err){const network=err instanceof TypeError;publishStatus(network&&stage==='put'?'Не удалось подтвердить публикацию. Проверьте последний коммит в GitHub перед повтором.':network?'Не удалось подключиться к GitHub. Проверьте соединение.':err.message,'error')}
  finally{token='';publishing=false;controls.forEach(([el,disabled])=>el.disabled=disabled);button.textContent='Опубликовать изменения'}
}

async function initialize(){if(isEditor){$('eyebrow').textContent='РЕДАКТОР МАТЕРИАЛОВ';$('page-title').textContent='Редактор рассылок';$('page-description').textContent='Добавьте текст, ссылку и изображение для каждого повода.';$('manager-link').hidden=false;$('editor-tools').hidden=false;$('publish').addEventListener('click',publishChanges);document.title='Редактор праздничных рассылок Caviar';$('footer-status').textContent='Изменения черновика видны только в этом браузере';$('export').addEventListener('click',()=>{saveBlob(new Blob([dataString()],{type:'application/json;charset=utf-8'}),'content.json');notify('Скачан content.json. Загрузите его в GitHub и подтвердите commit.')});$('copy-json').addEventListener('click',async()=>{try{await copyText(dataString());notify('JSON скопирован. Вставьте его в content.json на GitHub.')}catch{notify('Не удалось скопировать. Скачайте content.json.',true)}});$('import').addEventListener('change',async e=>{const file=e.target.files[0];if(!file)return;try{state=normalize(JSON.parse(await file.text()));saveDraft();render();notify('Данные импортированы в редактор')}catch(err){notify('Не удалось импортировать: '+err.message,true)}finally{e.target.value=''}});$('reset').addEventListener('click',async()=>{if(!confirm('Удалить локальный черновик и вернуться к опубликованным материалам?'))return;state=clone(published);draftBaseSha=publishedSha;try{await clearDraft()}catch{notify('Не удалось удалить локальный черновик.',true);return}$('draft-status').textContent='Опубликованная версия';render();notify('Опубликованные данные восстановлены')})}
  try{const response=await fetch('content.json',{cache:'no-store'});if(!response.ok)throw Error('HTTP '+response.status);const raw=await response.text();published=normalize(JSON.parse(raw));publishedSha=await blobSha(raw);draftBaseSha=publishedSha;state=clone(published);$('loading').hidden=true;if(isEditor){try{const parsed=await readDraft();if(parsed){state=normalize(parsed);draftBaseSha=typeof parsed.baseSha==='string'?parsed.baseSha:publishedSha;$('draft-status').textContent='Локальный черновик'}else $('draft-status').textContent='Опубликованная версия'}catch{notify('Не удалось загрузить локальный черновик',true)}}render()}catch(err){$('loading').classList.add('error');$('loading').textContent='Не удалось загрузить опубликованные материалы. Обновите страницу.';if(isEditor){try{const parsed=await readDraft();if(parsed){state=normalize(parsed);draftBaseSha=typeof parsed.baseSha==='string'?parsed.baseSha:null}}catch{}$('reset').disabled=true;render()}}
  if(isEditor)$('publish').disabled=false;
}
initialize();
