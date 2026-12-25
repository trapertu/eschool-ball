import {average,fmt,parseWeight,keyFrom,unlock} from './math.js';
import {demo} from './demo.js';
const $=id=>document.getElementById(id);
const make=(tag,txt,cls='')=>{const el=document.createElement(tag);el.className=cls;el.textContent=txt;return el};
const action=(txt,fn,cls='')=>{const el=make('button',txt,cls);el.onclick=fn;return el};
const tg=window.Telegram?.WebApp;
tg?.ready();tg?.expand();
let data,period,sub,key,encrypted,drafts=new Map(),added=[];
const manual=location.pathname+'theme';
try{document.documentElement.classList.toggle('dark',(localStorage.getItem(manual)||tg?.colorScheme)==='dark')}catch{}
$('theme').onclick=()=>{const dark=document.documentElement.classList.toggle('dark');try{localStorage.setItem(manual,dark?'dark':'light')}catch{}};
const dlg=$('dialog');
$('dismiss').onclick=()=>dlg.close();
const modal=(title,...nodes)=>{
  $('heading').textContent=title;
  $('message').replaceChildren(...nodes.map(n=>typeof n==='string'?make('p',n):n));
  if(!dlg.open)dlg.showModal();
};
const num=n=>String(n).replace('.',',');
const grade=v=>make('span',v,'mark g'+v);
function closeList(){$('board').classList.remove('open');window.scrollTo(0,0)}
$('subject').onclick=closeList;
document.addEventListener('keydown',e=>{if(e.key==='Escape')closeList()});
$('query').oninput=list;
const tone=v=>v==null?'':'g'+(v>=4.5?5:v>=3.5?4:v>=2.5?3:2);
const isoDay=()=>new Intl.DateTimeFormat('en-CA',{timeZone:'Europe/Moscow'}).format(new Date());
function schedule(){
  const box=$('today'),all=data.schedule,now=isoDay();
  box.replaceChildren();$('dayTitle').textContent='Сегодня';
  if(!all){box.append(make('p','Расписание появится после следующей синхронизации.'));return}
  let lessons=all.filter(l=>l.date===now);
  if(!lessons.length){
    box.append(make('p','Сегодня уроков нет.'));
    const next=all.find(l=>l.date>now);
    if(!next)return;
    lessons=all.filter(l=>l.date===next.date);
    box.append(make('p','Ближайшие: '+new Date(next.date+'T12:00:00+03:00').toLocaleDateString('ru-RU',{weekday:'long',day:'numeric',month:'long'})));
  }
  for(const l of lessons){
    const row=make('div','','lesson');
    row.append(make('b',l.n),make('span',l.name),make('small',[l.time,l.room&&'каб. '+l.room].filter(Boolean).join(', ')));
    const found=period.subjects.find(x=>x.name===l.name);
    if(found)row.onclick=()=>{select(found);$('board').classList.add('open');window.scrollTo(0,0)};
    box.append(row);
  }
}
function list(){
  const q=$('query').value.toLowerCase().trim();
  $('count').textContent=period.subjects.length;
  $('list').replaceChildren();
  period.subjects.forEach((s,i)=>{
    if(!s.name.toLowerCase().includes(q))return;
    const value=s.reported??average(s.marks);
    const b=action('',()=>{$('query').value='';select(s);$('board').classList.add('open');window.scrollTo(0,0)});
    const info=make('span',s.name);info.append(make('small','Оценок: '+s.marks.length));
    b.append(info,make('b',fmt(value)+(s.mismatch?' *':''),tone(value)));
    $('list').append(b);
  });
  if(!$('list').childElementCount)$('list').append(make('p','Предмет не найден'));
}
function select(s){
  sub=s;
  if(!drafts.has(s))drafts.set(s,[]);
  added=drafts.get(s);
  $('title').textContent=s.name;
  $('qty').textContent=s.marks.length;
  $('history').replaceChildren();
  for(const m of [...s.marks].reverse()){
    const row=make('div','','record');
    row.append(grade(m.value),make('time',m.date),make('span',m.kind),make('span','× '+num(m.weight),'factor'));
    $('history').append(row);
  }
  if(!s.marks.length)$('history').append(make('p','Пока нет оценок. Можно рассчитать первую.'));
  $('weight').value=num(s.marks.at(-1)?.weight||1);
  list();weights();render();
}
function render(){
  const a=average(sub.marks),b=average(sub.marks.concat(added));
  $('now').textContent=fmt(sub.reported??a);
  $('next').textContent=fmt(added.length?b:(sub.reported??a));
  $('next').className=tone(added.length?b:(sub.reported??a));
  $('next').previousElementSibling.textContent=sub.mismatch?'Прогноз ≈':'Прогноз';
  let note=$('diffNote');
  if(!note){note=make('p','');note.id='diffNote';$('tip').after(note)}
  note.hidden=!sub.mismatch;
  note.textContent=sub.mismatch?'* В eSchool '+fmt(sub.reported)+', по доступным оценкам '+fmt(a)+'. Прогноз приблизительный.':'';
  $('delta').hidden=!added.length||a==null||!!sub.mismatch;
  $('delta').textContent=(b>a?'+':'')+fmt(b-a);
  $('delta').classList.toggle('minus',b<a);
  $('tip').textContent=added.length?'Добавлено в прогноз · '+added.length+'   /   В журнале без изменений':'Нажми на оценку, чтобы увидеть прогноз';
  $('reset').disabled=!added.length;
  $('added').replaceChildren();
  added.forEach(({value,weight},i)=>{
    const chip=action('',()=>{added.splice(i,1);render()});
    chip.setAttribute('aria-label','Убрать '+value+' с весом '+num(weight));
    chip.append(grade(value),' × '+num(weight)+'  ✕');
    $('added').append(chip);
  });
}
function weights(){
  const w=parseWeight($('weight').value);
  $('warning').textContent=w?'':'Введи коэффициент больше 0 и до 1000.';
  $('presets').replaceChildren();
  for(const v of [1,1.35,1.5,1.75,2]){
    const b=action(num(v),()=>{$('weight').value=num(v);weights()},w===v?'active':'');
    b.setAttribute('aria-pressed',String(w===v));$('presets').append(b);
  }
}
$('weight').oninput=weights;
$('weight').onfocus=()=>$('weight').select();
for(let v=1;v<=5;v++){
  const b=action(v,()=>{
    const w=parseWeight($('weight').value);
    if(!w){$('weight').focus();return}
    added.push({value:v,weight:w});render();
    if(tg?.isVersionAtLeast?.('6.1'))tg.HapticFeedback?.selectionChanged();
  },'g'+v);
  b.setAttribute('aria-label','Добавить '+v);$('grades').append(b);
}
$('reset').onclick=()=>{added.length=0;render()};
$('info').onclick=()=>{
  const sum=arr=>[arr.reduce((s,x)=>s+x.value*x.weight,0),arr.reduce((s,x)=>s+x.weight,0)];
  const line=arr=>{const [p,q]=sum(arr);return q?num(+p.toFixed(5))+' ÷ '+num(+q.toFixed(5))+' = '+fmt(average(arr)):'Пока нет оценок'};
  modal('Средневзвешенный балл','Умножаем каждую оценку на её коэффициент. Сумму делим на сумму коэффициентов. Округляем только результат.',
    'По доступным оценкам · '+line(sub.marks),'Прогноз · '+line(sub.marks.concat(added)),
    'Пропуски не учитываются. Итоговую оценку выставляет учитель.');
};
function change(){
  period=data.periods[Number($('period').value)];
  $('query').value='';
  select(period.subjects.find(x=>x.name===(sub?.name||'История'))||period.subjects[0]);
}
$('period').onchange=()=>{change();closeList();schedule()};
function load(d){
  const was=period?.label;
  data=d;drafts.clear();
  $('period').replaceChildren(...d.periods.map((p,i)=>new Option(p.label,i)));
  const idx=d.periods.findIndex(p=>p.label===was);
  $('period').value=String(idx>=0?idx:d.demo?1:d.periods.length-1);
  $('stamp').textContent=d.demo?'Пример · вымышленные оценки':'eSchool · '+stamp(d);
  $('status').textContent=d.demo?'Демо':'eSchool';
  $('reload').hidden=!!d.demo;
  $('loading').hidden=true;$('board').hidden=false;
  change();schedule();
}
const vaultName='ball-key:'+new URL('.',location.href).pathname;
let remembered=false;
// Store the non-exportable Web Crypto key, never the entered text.
function vault(op,k){
  return new Promise((resolve,reject)=>{
    const req=indexedDB.open(vaultName,1);
    req.onupgradeneeded=()=>req.result.createObjectStore('keys');
    req.onerror=req.onblocked=()=>reject(Error('Storage unavailable'));
    req.onsuccess=()=>{
      const db=req.result;
      try{
        const tx=db.transaction('keys',op==='read'?'readonly':'readwrite');
        const keys=tx.objectStore('keys');
        const r=op==='read'?keys.get('journal'):op==='save'?keys.put(k,'journal'):keys.delete('journal');
        tx.oncomplete=()=>resolve(r.result);
        tx.onabort=tx.onerror=()=>reject(Error('Storage error'));
      }catch(err){reject(err)}
      finally{db.close()}
    };
  });
}
function lock(){
  key=null;data=null;period=null;sub=null;drafts.clear();added=[];
  $('board').hidden=true;$('board').classList.remove('open');$('query').value='';$('weight').value='';
  for(const id of ['period','today','list','title','history','added','stamp','now','next','delta','qty','tip','diffNote'])$(id)?.replaceChildren();
  promptKey();
}
function promptKey(note=''){
  const input=make('input','');input.type='password';input.autocomplete='off';input.placeholder='Ключ из GRADES_KEY';input.setAttribute('aria-label','Ключ оценок');
  const box=make('input','');box.type='checkbox';
  const label=make('label','','remember');
  label.append(box,'Запомнить на этом устройстве');
  const err=make('p',note);err.setAttribute('role','alert');
  const enter=action('Открыть оценки',async()=>{
    enter.disabled=true;
    let k,d;
    try{
      k=await keyFrom(input.value.trim());
      d=await unlock(encrypted,k);
    }catch{err.textContent='Не удалось открыть оценки. Проверь ключ и обнови страницу.';enter.disabled=false;return}
    const save=box.checked;
    input.value='';input.disabled=box.disabled=true;
    let warning='';
    if(save){
      try{
        await vault('save',k);
        const stored=await vault('read');
        await unlock(encrypted,stored);
        remembered=true;
      }catch{
        await vault('delete').catch(()=>{});
        warning='Хранилище недоступно. Оценки открыты на этот раз. При следующем входе снова понадобится ключ.';
      }
    }
    key=k;load(d);dlg.close();
    if(warning)modal('Ключ не сохранился',warning);
  },'primary');
  input.onkeydown=e=>{if(e.key==='Enter')enter.click()};
  $('loading').hidden=false;$('loading').replaceChildren(action('Ввести ключ',()=>promptKey()));
  modal('Мои оценки','Введи ключ из 64 символов. Пароль eSchool сюда вводить не нужно.',input,label,
    make('p','На личном устройстве можно включить автовход. Тогда любой, кто откроет здесь приложение, увидит оценки.','privacy'),
    err,enter,action('Посмотреть демо',()=>{dlg.close();load(demo)},'primary'));
}
const stamp=d=>new Date(d.updated).toLocaleString('ru-RU',{timeZone:'Europe/Moscow',day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'})+' МСК';
function showSync(title){
  const button=make('a','Открыть GitHub Actions','primary');
  button.href='https://github.com/trapertu/eschool-ball/actions/workflows/pages.yml';
  button.target='_blank';button.rel='noopener noreferrer';
  const forget=action(remembered?'Забыть ключ и выйти':'Закрыть доступ на устройстве',async()=>{
    if(remembered){
      try{await vault('delete');remembered=false}
      catch{modal('Не удалось забыть ключ','Очисти данные сайта на этом устройстве, чтобы отключить автовход.');return}
    }
    dlg.close();lock();
  },'primary');
  modal(title,'Последняя синхронизация с eSchool — '+stamp(data)+'.',
    'Проверяем журнал примерно каждые 30 минут с 8 до 20 по Москве, пн–сб. Если данные устарели, выбери Run workflow в GitHub и подтверди запуск на main. После завершения нажми «Обновить».',
    button,forget);
}
$('status').onclick=()=>{
  if(encrypted&&data?.demo)return promptKey();
  if(!data||data.demo)modal('Деморежим','Все оценки здесь вымышленные. Выбери предмет и четверть, задай вес и нажми на одну или несколько оценок. Удалять их можно по отдельности.','Свой дневник подключают при настройке бота через GitHub Actions.');
  else showSync('Данные eSchool');
};
async function readFile(){
  const r=await fetch('./journal.enc?t='+Date.now(),{cache:'no-store',credentials:'omit'});
  if(!r.ok)throw Error('no data');
  return (await r.text()).trim();
}
let busy=false,lastCheck=0;
async function refresh(manual=false){
  if(!key||!data||data.demo||busy||(!manual&&(document.hidden||dlg.open||Date.now()-lastCheck<30000)))return;
  const activeKey=key;
  busy=true;lastCheck=Date.now();$('reload').disabled=true;
  try{
    const next=await readFile(),d=await unlock(next,activeKey);
    if(activeKey!==key||!data||data.demo)return;
    if(next===encrypted||Date.parse(d.updated)<=Date.parse(data.updated)){
      if(manual)showSync('Свежей выгрузки пока нет');
      return;
    }
    if([...drafts.values()].some(a=>a.length)&&(!manual||!confirm('Загрузить новые данные и сбросить прогнозы?')))return;
    if(!manual&&dlg.open)return;
    encrypted=next;load(d);
  }catch{if(manual&&key===activeKey)modal('Не получилось обновить','Проверь подключение. Если менялся ключ, открой приложение заново.')}
  finally{busy=false;$('reload').disabled=false}
}
$('reload').onclick=()=>refresh(true);
if(document.documentElement.dataset.journal==='live'){
  readFile().then(async s=>{
    encrypted=s;lastCheck=Date.now();
    const saved=await vault('read').catch(()=>null);
    if(!saved)return promptKey();
    try{
      const d=await unlock(encrypted,saved);
      key=saved;remembered=true;load(d);
    }catch{
      await vault('delete').catch(()=>{});
      promptKey('Сохранённый ключ не подошёл. Введи актуальный ключ.');
    }
  }).catch(()=>{$('loading').replaceChildren(action('Повторить загрузку',()=>location.reload()));modal('Нет данных','Проверь интернет и последнюю сборку Actions.')});
  document.addEventListener('visibilitychange',()=>refresh());
  window.addEventListener('pageshow',()=>refresh());
  setInterval(()=>refresh(),120000);
}else load(demo);
