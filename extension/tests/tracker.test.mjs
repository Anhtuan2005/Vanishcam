import test from 'node:test';
import assert from 'node:assert/strict';
import {VanishSession} from '../src/core.js';
import {validCommand} from '../src/commands.js';
const W=160,H=100;
function person(x=65,y=30,w=30,h=70,color=[220,30,30]) {
  const mask=new Uint8Array(W*H);
  for(let v=y;v<y+h;v++)for(let u=x;u<x+w;u++)mask[v*W+u]=1;
  return {box:[x,y,x+w,y+h],mask,area:w*h,score:.99,color};
}
const target=x=>person(x), other=x=>person(x,0,24,14,[30,220,30]);
function frame(s,people,now,detected=people) {
  const rgba=new Uint8ClampedArray(W*H*4);
  for(let i=0;i<W*H;i++)rgba.set([40,100,140,255],i*4);
  for(const p of people)for(let i=0;i<p.mask.length;i++)if(p.mask[i])rgba.set([...p.color,255],i*4);
  return s.process(rgba,{people:detected,limited:false},now);
}
function select(s,boxX,now) {
  const candidate=s.status().candidates.find(p=>Math.abs(p.box[0]*W-boxX)<.01);
  assert.ok(candidate);s.command('select',now,{trackId:candidate.id,epoch:s.status().selectionEpoch});return candidate.id;
}
function prepared() {
  const s=new VanishSession(W,H);
  frame(s,[other(0),target(65)],0);const id=select(s,65,0);
  for(let t=100;t<=300;t+=100)frame(s,[target(65),other(0)],t);
  assert.equal(s.status().canScan,true);s.command('scan',300);
  for(let t=400;t<=1000;t+=100)frame(s,[other(0),target(0)],t);
  frame(s,[target(65),other(0)],1100);
  for(let t=1200;t<=1800;t+=100)frame(s,[target(130),other(0)],t);
  frame(s,[other(0),target(65)],1900);assert.equal(s.ready,true);
  return {s,id};
}
test('crowds need an explicit choice; detection ordering does not change the lock',()=>{
  const s=new VanishSession(W,H);frame(s,[target(65),other(0)],0);
  assert.equal(s.status().canScan,false);assert.equal(s.reason,'select');
  const id=select(s,65,0);
  for(let t=100;t<=600;t+=100){frame(s,t%200?[other(0),target(65)]:[target(65),other(0)],t);assert.equal(s.person.id,id);}
  assert.equal(s.status().canScan,true);
});
test('a brief bystander detection dropout does not silently choose a target for the user',()=>{
  const s=new VanishSession(W,H);frame(s,[target(65),other(0)],0);
  for(let t=100;t<=400;t+=100)frame(s,[target(65)],t);
  assert.equal(s.status().selectedId,null);assert.equal(s.status().canScan,false);
  assert.equal(s.reason,'select');
});
test('background scan excludes every person, including a stationary bystander',()=>{
  const {s}=prepared();
  assert.equal(s.scan.known[5*W+10],0,'green clothing must never become room pixels');
  assert.deepEqual([...s.scan.pixels.slice((50*W+70)*4,(50*W+70)*4+4)],[40,100,140,255]);
});
test('a briefly missed bystander cannot be learned into the room',()=>{
  const s=new VanishSession(W,H);frame(s,[target(65),other(0)],0);select(s,65,0);
  for(let t=100;t<=300;t+=100)frame(s,[target(65),other(0)],t);
  s.command('scan',300);
  for(let t=400;t<=1100;t+=100)frame(s,[target(65),other(0)],t,[target(65)]);
  assert.equal(s.scan.known[5*W+10],0,'last bystander mask stays excluded during a brief dropout');
});
test('bystander movement does not invalidate the room; selected body is opaque',()=>{
  const {s,id}=prepared();s.command('hide',2000);
  let result;
  for(let t=2100;t<=2900;t+=100)result=frame(s,[other(Math.floor((t-2100)/100)*4),target(65)],t);
  assert.equal(s.status().selectedId,id);
  assert.equal(s.ready,true);assert.equal(result.status.mode,'hidden');assert.equal(result.hold,false);
  assert.deepEqual([...result.rgba.slice((50*W+70)*4,(50*W+70)*4+4)],[40,100,140,255]);
  assert.deepEqual([...result.rgba.slice((5*W+40)*4,(5*W+40)*4+4)],[30,220,30,255]);
});
test('a lost target never switches to the remaining person, even in its old position',()=>{
  const {s,id}=prepared();s.command('hide',2000);
  const intruder=person(65,30,30,70,[30,220,30]);
  for(const t of [2100,2200,3500,3600]){
    const result=frame(s,[intruder],t);assert.equal(result.hold,true);assert.equal(result.status.selectedId,id);assert.equal(s.person,null);
  }
  assert.equal(s.scan,null);assert.equal(s.reason,'target_lost');
  frame(s,[target(65),intruder],3700);assert.equal(s.person,null,'expired lock needs explicit reselection');
});
test('brief detector loss can recover the same target without selecting a bystander',()=>{
  const {s,id}=prepared();s.command('hide',2000);
  assert.equal(frame(s,[other(0)],2100).hold,true);
  const recovered=frame(s,[target(65),other(0)],2300);
  assert.equal(s.person.id,id);assert.equal(recovered.hold,false);assert.equal(s.ready,true);
});
test('ambiguous lookalikes require selection again rather than swapping identity',()=>{
  const s=new VanishSession(W,H);frame(s,[target(65)],0);
  const id=s.status().selectedId;
  frame(s,[target(50),target(80)],100);
  assert.equal(s.person,null);assert.equal(s.reason,'target_lost');assert.equal(s.status().selectedId,id);
  frame(s,[target(65)],200);assert.equal(s.person,null);
  select(s,65,200);frame(s,[target(65)],300);assert.ok(s.person);
});
test('selecting another person clears its predecessor background',()=>{
  const {s}=prepared();select(s,0,1950);
  assert.equal(s.ready,false);assert.equal(s.scan,null);assert.equal(s.status().canScan,false);
});
test('selection is rejected while hidden, on stale frames, and across camera sessions',()=>{
  const {s,id}=prepared(),payload={trackId:s.status().candidates.find(p=>p.id!==id).id,epoch:s.status().selectionEpoch};
  s.command('hide',2000);s.command('select',2000,payload);assert.equal(s.status().selectedId,id);assert.equal(s.ready,true);
  s.command('reveal',2100);s.command('select',5000,payload);assert.equal(s.status().selectedId,id);
  const next=new VanishSession(W,H);frame(next,[target(65),other(0)],0);next.command('select',0,payload);
  assert.equal(next.status().selectedId,null);
  next.command('select',0,{...payload,epoch:next.status().selectionEpoch,trackId:999});assert.equal(next.status().selectedId,null);
});
test('overlapping masks pause hiding and protect a bystander',()=>{
  const {s}=prepared();s.command('hide',2000);
  const crossing=person(86,30,30,70,[30,220,30]);
  const result=frame(s,[target(65),crossing],2100);
  assert.equal(result.hold,true);assert.equal(result.status.mode,'paused');
  assert.ok(['overlap','target_lost'].includes(result.status.reason));
});
test('adjacent but separate masks do not leave an unhidden strip of the target',()=>{
  const {s}=prepared();s.command('hide',2000);
  const touching=person(95,30,30,70,[30,220,30]);
  const result=frame(s,[target(65),touching],2800);
  assert.equal(result.hold,false);assert.equal(result.status.mode,'hidden');
  assert.deepEqual([...result.rgba.slice((50*W+94)*4,(50*W+94)*4+4)],[40,100,140,255]);
  assert.deepEqual([...result.rgba.slice((50*W+95)*4,(50*W+95)*4+4)],[30,220,30,255]);
});
test('overlap does not prevent starting a measured room scan',()=>{
  const s=new VanishSession(W,H),crossing=person(94,30,30,70,[30,220,30]);
  frame(s,[target(65),crossing],0);select(s,65,0);
  for(let t=100;t<=300;t+=100)frame(s,[target(65),crossing],t);
  assert.equal(s.status().canScan,true);s.command('scan',300);assert.equal(s.scanning,true);
  frame(s,[target(65),crossing],400);assert.equal(s.scanning,true);assert.equal(s.scan.known[50*W+94],0);
});
test('command bridges accept only well-formed bounded target selections',()=>{
  assert.equal(validCommand({action:'select',selection:{trackId:1,epoch:'session-1'}}),true);
  for(const selection of [null,{}, {trackId:0,epoch:'x'},{trackId:1.1,epoch:'x'},{trackId:1,epoch:''},{trackId:1,epoch:'x'.repeat(65)}])assert.equal(validCommand({action:'select',selection}),false);
  assert.equal(validCommand({action:'unknown'}),false);assert.equal(validCommand({action:'reveal'}),true);
});
test('selection acknowledgements distinguish success, stale camera, missing target, and hidden mode',()=>{
  const s=new VanishSession(W,H);frame(s,[target(65),other(0)],100);
  const selection={trackId:s.status().candidates[0].id,epoch:s.status().selectionEpoch};
  assert.deepEqual(s.command('select',150,selection),{ok:true});
  assert.deepEqual(s.command('select',150,{...selection,epoch:'previous-camera'}),{ok:false,code:'camera_changed'});
  assert.deepEqual(s.command('select',150,{...selection,trackId:999}),{ok:false,code:'target_changed'});
  assert.deepEqual(s.command('select',5000,selection),{ok:false,code:'target_changed'});
  s.wantsHidden=true;
  assert.deepEqual(s.command('select',150,selection),{ok:false,code:'hidden'});
});
