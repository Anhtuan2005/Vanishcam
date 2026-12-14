import test from 'node:test';
import assert from 'node:assert/strict';
import {dilate, covers, RoomScan, VanishSession} from '../src/core.js';
const W=120,H=80;
function person(x=45) {
  const mask=new Uint8Array(W*H); let area=0;
  for(let y=20;y<H;y++)for(let u=x;u<x+30;u++){mask[y*W+u]=1;area++;}
  return {mask,area,box:[x,20,x+30,H],score:.99};
}
function scene(p=person(), base=40) {
  const rgba=new Uint8ClampedArray(W*H*4);
  for(let i=0;i<W*H;i++) rgba.set(p?.mask[i]?[220,30,30,255]:[base,100,140,255],i*4);
  return rgba;
}
const step=(s,p,t,base)=>s.process(scene(p,base),{people:p?[p]:[],limited:false},t);
function prepared() {
  const s=new VanishSession(W,H);
  [0,100,200].forEach(t=>step(s,person(),t)); s.command('scan',200);
  for(let t=300;t<=800;t+=100) step(s,person(),t);
  for(let t=900;t<=1500;t+=100) step(s,person(0),t);
  // A tracked person crosses the centre on the way to the other side.
  step(s,person(),1600);
  for(let t=1700;t<=2200;t+=100) step(s,person(90),t);
  step(s,person(),2300);
  assert.equal(s.ready,true);return s;
}
test('dilation expands all sides without wrapping rows',()=>{
  const m=new Uint8Array(25);m[10]=1;const d=dilate(m,5,5,1);
  assert.deepEqual([...d],[0,0,0,0,0,1,1,0,0,0,1,1,0,0,0,1,1,0,0,0,0,0,0,0,0]);
});
test('scan never learns pixels excluded by the body',()=>{
  const p=person(),scan=new RoomScan(W,H,p.mask,60);
  for(let t=0;t<2000;t+=100)scan.observe(scene(p),p.mask,t);
  assert.equal(scan.coverage,0);assert.equal(scan.known[40*W+50],0);
});
test('long observation gaps restart confidence',()=>{
  const scan=new RoomScan(W,H,person().mask,60),exclude=new Uint8Array(W*H),rgba=scene(null);
  [0,100,200,1000].forEach(t=>scan.observe(rgba,exclude,t));assert.equal(scan.coverage,0);
  [1100,1200,1300,1400].forEach(t=>scan.observe(rgba,exclude,t));assert.equal(scan.coverage,1);
});
test('changing pixels are not silently accepted as clean room',()=>{
  const scan=new RoomScan(W,H,person().mask,60),exclude=new Uint8Array(W*H);
  for(let t=0;t<1000;t+=100)scan.observe(scene(null,t%200?220:20),exclude,t);
  assert.equal(scan.coverage,0);
});
test('CPU cadence still requires four observations without resetting itself',()=>{
  const scan=new RoomScan(W,H,person().mask,60),exclude=new Uint8Array(W*H),rgba=scene(null);
  [0,900,1800].forEach(t=>scan.observe(rgba,exclude,t,2250));assert.equal(scan.coverage,0);
  scan.observe(rgba,exclude,2700,2250);assert.equal(scan.coverage,1);
});
test('cannot hide before measured background is ready',()=>{
  const s=new VanishSession(W,H);step(s,person(),100);s.command('hide',100);assert.equal(s.wantsHidden,false);
});
test('in-frame movement completes scan and fully replaces the body',()=>{
  const s=prepared();s.command('hide',2400);const result=step(s,person(),3200);
  assert.equal(s.mode,'hidden');assert.equal(result.hold,false);
  const p=person();for(let i=0;i<p.mask.length;i++)if(p.mask[i])assert.deepEqual([...result.rgba.slice(i*4,i*4+4)],[40,100,140,255]);
});
test('new unmeasured body position holds the last clean output',()=>{
  const s=prepared();s.command('hide',2400);s.scan.known[40*W+50]=0;
  const result=step(s,person(),3200);assert.equal(result.hold,true);assert.equal(s.mode,'paused');
});
test('only the selected person disappears; a separated bystander stays live',()=>{
  const s=prepared();s.command('hide',2400);
  const other=person(0),rgba=scene();
  for(let i=0;i<other.mask.length;i++)if(other.mask[i])rgba.set([30,220,30,255],i*4);
  const result=s.process(rgba,{people:[other,person()],limited:false},3200);
  assert.equal(result.hold,false);assert.equal(result.status.mode,'hidden');
  for(let i=0;i<other.mask.length;i++)if(other.mask[i])assert.deepEqual([...result.rgba.slice(i*4,i*4+4)],[30,220,30,255]);
  for(let i=0;i<other.mask.length;i++)if(person().mask[i])assert.deepEqual([...result.rgba.slice(i*4,i*4+4)],[40,100,140,255]);
});
test('missing detections do not reveal raw video and long loss invalidates plate',()=>{
  const s=prepared();s.command('hide',2400);
  assert.equal(step(s,null,2500).hold,true);assert.equal(s.ready,true);
  assert.equal(step(s,null,4000).hold,true);assert.equal(s.ready,false);assert.equal(s.scan,null);
});
test('manual reveal is immediate even during tracking failure',()=>{
  const s=prepared();s.command('hide',2400);step(s,null,4000);s.command('reveal',4100);
  assert.equal(s.wantsHidden,false);assert.equal(step(s,null,4200).hold,false);
});
test('camera/room changes invalidate a measured background',()=>{
  const s=prepared();s.command('hide',2400);
  for(let t=2500;t<2800;t+=100)step(s,person(),t,220);
  assert.equal(s.ready,false);assert.equal(s.reason,'moved');assert.equal(s.mode,'paused');
});
test('capacity saturation cannot authorize disappearance',()=>{
  const s=prepared();s.command('hide',2400);
  assert.equal(s.process(scene(),{people:[person()],limited:true},2500).hold,true);
});
test('coverage checks every required pixel',()=>{
  assert.equal(covers(new Uint8Array([1,0]),new Uint8Array([1,1])),false);
});
test('a stationary scan gives an actionable movement target instead of endless loading',()=>{
  const s=new VanishSession(W,H);[0,100,200].forEach(t=>step(s,person(),t));s.command('scan',200);
  for(let t=300;t<=4000;t+=100)step(s,person(),t);
  const status=s.status();assert.equal(status.scanning,true);assert.equal(status.ready,false);
  assert.equal(status.guide.stage,'move');assert.equal(status.guide.stalled,true);
  assert.ok(status.guide.targetX<.3||status.guide.targetX>.7);
  assert.ok(status.guide.missing[2]>status.guide.missing[0]);
  assert.equal(status.guide.waitingFor,'movement','a still covered room must not be described as AI processing');
  assert.equal(status.guide.blockedFraction,1);
});

test('scan diagnostics distinguish hidden room from exposed but unstable pixels',()=>{
  const p=person(),scan=new RoomScan(W,H,p.mask,60),empty=new Uint8Array(W*H);
  const covered=scan.missingRegion(p.mask,p.mask);
  assert.equal(covered.blockedFraction,1);
  const exposed=scan.missingRegion(p.mask,empty);
  assert.equal(exposed.blockedFraction,0);
  assert.equal(exposed.coverage,0,'visibility alone cannot authorize background use');
});
test('completion waits for every rendered pixel, not unused original scan padding',()=>{
  const s=prepared();s.scanning=true;s.ready=false;
  // This corner was part of the original scan footprint, but isn't under the
  // current person. It must not keep the user waiting after all used pixels exist.
  s.scan.required[0]=1;s.scan.known[0]=0;s.scan.count[0]=0;
  const result=step(s,person(),2400);assert.equal(result.status.ready,true);
});
test('an unseen pixel inside the current person still prevents scan completion',()=>{
  const s=prepared();s.scanning=true;s.ready=false;s.scan.known[40*W+50]=0;
  assert.equal(step(s,person(),2400).status.ready,false);
});
