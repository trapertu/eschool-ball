import {test} from 'node:test';
import assert from 'node:assert/strict';
import {average,fmt,parseWeight,keyFrom,unlock} from '../web/math.js';
import {demo} from '../web/demo.js';
import {execFileSync} from 'node:child_process';
const base=demo.periods[1].subjects[0].marks;
const withGrades=(...xs)=>fmt(average([...base,...xs.map(value=>({value,weight:1.75}))]));
test('weighted predictions',()=>{
  assert.equal(withGrades(),'1,78');assert.equal(withGrades(5),'2,36');
  assert.equal(withGrades(4,5),'2,61');assert.equal(withGrades(5,5),'2,76');
  assert.equal(average([]),null);assert.equal(fmt(average([{value:5,weight:1},{value:1,weight:3}])),'2,00');
});
test('custom weights',()=>{
  assert.equal(parseWeight('1,25'),1.25);
  for(const s of ['0','-1','','abc','Infinity'])assert.equal(parseWeight(s),null);
});
test('Python to Web Crypto and authentication',async()=>{
  const s=execFileSync('python',['-c','from build import seal;print(seal({"test":1},"ac"*32).decode())'],{encoding:'utf8'}).trim();
  assert.deepEqual(await unlock(s,await keyFrom('ac'.repeat(32))),{test:1});
  await assert.rejects(unlock(s,await keyFrom('ab'.repeat(32))));
});
