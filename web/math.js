export function average(marks) {
  let total=0, sum=0;
  for (const {value,weight} of marks) {
    if (!Number.isInteger(value)||value<1||value>5||!Number.isFinite(weight)||weight<=0) throw Error("Некорректная оценка");
    sum+=value*weight; total+=weight;
  }
  return total ? sum/total : null;
}
export function parseWeight(s){
  const n=Number(String(s).trim().replace(',','.'));
  return Number.isFinite(n)&&n>0&&n<=1000 ? n : null;
}
export const fmt=n=>n==null?'—':(Math.round((n+Number.EPSILON)*100)/100).toFixed(2).replace('.',',');
export async function unlock(blob,key){
  const raw=Uint8Array.from(atob(blob),x=>x.charCodeAt(0));
  const data=await crypto.subtle.decrypt({name:'AES-GCM',iv:raw.slice(0,12),additionalData:new TextEncoder().encode('ball-v1')},key,raw.slice(12));
  return JSON.parse(new TextDecoder().decode(data));
}
export async function keyFrom(s){
  if(!/^[a-f0-9]{64}$/i.test(s)) throw Error('Ключ должен состоять из 64 символов');
  return crypto.subtle.importKey('raw',Uint8Array.from(s.match(/../g),v=>parseInt(v,16)),{name:'AES-GCM'},false,['decrypt']);
}
