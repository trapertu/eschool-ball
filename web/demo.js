// Fictional examples only. Never copy a journal export into this module.
const names=['История','Алгебра','Геометрия','Русский язык','Литература','Физика','Информатика','Химия','Биология','География','Английский язык','Физкультура'];
const examples=['21222','4543554','343445','454435','54545','34453','55545','44353','4544','5455','43435','5555'];
function subject(name,i,q){
  const values=q===2?examples[i]:['44354','3545','54434','4534'][(i+q)%4];
  return {name,marks:[...values].map((v,j)=>{
    const special=i===0&&q===2;
    const weight=special?(j?1.75:1):[1,1.35,1.75,1,1.5][j%5];
    const day=special?[8,12,16,19,24][j]:3+j*3;
    return {value:+v,weight,date:String(day).padStart(2,'0')+'.'+['09','11','02','04'][q-1],kind:({1:'Опрос',1.35:'Домашнее задание',1.75:'Проверочная работа',1.5:'Самостоятельная работа'})[weight]};
  })};
}
export const demo={demo:true,periods:[1,2,3,4].map(q=>({label:q+' четверть',subjects:names.map((n,i)=>subject(n,i,q))}))};
