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
function closeList(){$('side').classList.remove('open');document.body.style.overflow=''}
$('hide').onclick=closeList;
$('subject').onclick=()=>{if(matchMedia('(max-width:760px)').matches){$('side').classList.add('open');document.body.style.overflow='hidden'}else $('query').focus()};
document.addEventListener('keydown',e=>{if(e.key==='Escape')closeList()});
$('query').oninput=list;
function list(){
  const q=$('query').value.toLowerCase().trim();
  const colors=['#9678f8','#fc9958','#50b1dc','#6ac399','#f27d9e','#608cff'];
  $('count').textContent=period.subjects.length;
  $('list').replaceChildren();
  period.subjects.forEach((s,i)=>{
    if(!s.name.toLowerCase().includes(q))return;
    const b=action(s.name,()=>{closeList();$('query').value='';select(s);window.scrollTo(0,0)},sub===s?'selected':'');
    b.style.setProperty('--dot',colors[i%colors.length]);
    b.setAttribute('aria-pressed',String(s===sub));
    b.append(make('b',fmt(s.reported??average(s.marks))+(s.mismatch?' *':'')));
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
$('period').onchange=change;
function load(d){
  const was=period?.label;
  data=d;drafts.clear();
  $('period').replaceChildren(...d.periods.map((p,i)=>new Option(p.label,i)));
  const idx=d.periods.findIndex(p=>p.label===was);
  $('period').value=String(idx>=0?idx:d.demo?1:d.periods.length-1);
  $('stamp').textContent=d.demo?'Пример · вымышленные оценки':'eSchool · '+new Date(d.updated).toLocaleString('ru-RU',{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'});
  $('status').textContent=d.demo?'Демо':'eSchool';
  $('reload').hidden=!!d.demo;
  $('loading').hidden=true;$('board').hidden=false;
  change();
}
function lock(){
  key=null;data=null;period=null;sub=null;drafts.clear();added=[];
  $('board').hidden=true;
  for(const id of ['period','list','title','history','added','stamp','now','next','delta','qty','tip','diffNote'])$(id)?.replaceChildren();
  promptKey();
}
function promptKey(){
  const input=make('input','');input.type='password';input.autocomplete='off';input.placeholder='Ключ из GRADES_KEY';input.setAttribute('aria-label','Ключ оценок');
  const err=make('p','');err.setAttribute('role','alert');
  const enter=action('Открыть оценки',async()=>{
    try{
      const k=await keyFrom(input.value.trim());
      const d=await unlock(encrypted,k);
      input.value='';key=k;load(d);dlg.close();
    }catch{err.textContent='Не удалось открыть оценки. Проверь ключ и обнови страницу.'}
  },'primary');
  input.onkeydown=e=>{if(e.key==='Enter')enter.click()};
  $('loading').hidden=false;$('loading').replaceChildren(action('Ввести ключ',promptKey));
  modal('Мои оценки','Введи ключ из 64 символов. Он остаётся в памяти этой вкладки. Это не пароль eSchool.',input,err,enter,action('Посмотреть демо',()=>{dlg.close();load(demo)},'primary'));
}
$('status').onclick=()=>{
  if(encrypted&&data?.demo)return promptKey();
  if(!data||data.demo)modal('Деморежим','Все оценки здесь вымышленные. Выбери предмет и четверть, задай вес и нажми на одну или несколько оценок. Удалять их можно по отдельности.','Свой дневник подключают при настройке бота через GitHub Actions.');
  else modal('Данные eSchool','Обновлено '+new Date(data.updated).toLocaleString('ru-RU')+'. Кнопка обновления проверяет последний опубликованный снимок. Новый снимок создаётся в GitHub Actions.',action('Закрыть доступ на устройстве',()=>{dlg.close();lock()},'primary'));
};
async function readFile(){
  const r=await fetch('./journal.enc?t='+Date.now(),{cache:'no-store',credentials:'omit'});
  if(!r.ok)throw Error('no data');
  return (await r.text()).trim();
}
$('reload').onclick=async()=>{
  $('reload').disabled=true;
  try{
    const next=await readFile(),d=await unlock(next,key);
    if(next===encrypted){modal('Оценки актуальны','Более свежей выгрузки пока нет.');return}
    if([...drafts.values()].some(a=>a.length)&&!confirm('Загрузить новые данные и сбросить прогнозы?'))return;
    encrypted=next;load(d);
  }catch{modal('Не получилось обновить','Проверь подключение. Если менялся ключ, открой приложение заново.')}
  finally{$('reload').disabled=false}
};
if(document.documentElement.dataset.journal==='live'){
  readFile().then(s=>{encrypted=s;promptKey()}).catch(()=>{$('loading').replaceChildren(action('Повторить загрузку',()=>location.reload()));modal('Нет данных','Проверь интернет и последнюю сборку Actions.')});
}else load(demo);
