import {chromium} from 'playwright';
import fs from 'node:fs/promises';
import path from 'node:path';
import assert from 'node:assert/strict';
const root=path.resolve(import.meta.dirname,'..'),out=path.join(root,'artifacts/picker');
const uiRoot=path.join(root,process.argv.includes('--dist')?'dist':'src');
await fs.mkdir(out,{recursive:true});
const version=JSON.parse(await fs.readFile(path.join(root,'manifest.json'),'utf8')).version;
const browser=await chromium.launch({channel:'chromium',headless:true});
const page=await browser.newPage({viewport:{width:370,height:600}}),errors=[];
page.on('pageerror',e=>errors.push(String(e)));
await page.route('https://vanishcam.test/**',async route=>{
  const name=new URL(route.request().url()).pathname.slice(1)||'popup.html';
  if(!['popup.html','popup.js','popup.css','preview.css','gesture-guide.js','gesture-motion.js','gesture-guide.css'].includes(name))return route.fulfill({status:404,body:''});
  await route.fulfill({contentType:name.endsWith('.js')?'text/javascript':name.endsWith('.css')?'text/css':'text/html',body:await fs.readFile(path.join(uiRoot,name))});
});
await page.addInitScript(({version})=>{
  window.ALLOWED_ORIGINS=['https://meet.google.com'];window.commands=[];
  const candidates=[{id:8,box:[.27,.02,.94,.98]},{id:15,box:[.94,.51,1,.85]},
    {id:9,box:[.27,.56,.36,.79]},{id:2,box:[.08,.62,.32,.99]},
    {id:18,box:[.28,.67,.37,.89]},{id:6,box:[.15,.68,.24,.95]},
    {id:1,box:[0,.68,.16,.98]},{id:11,box:[.17,.65,.26,.93]}];
  window.testStatus={connected:true,bridgeVersion:version,pageVersion:version,selectionEpoch:'picker-session',
    candidates,selectedId:null,reason:'select',mode:'visible',hidden:false,canScan:false,canHide:false,scanning:false,
    frameWidth:640,frameHeight:360,backend:'WebGPU',latency:140};
  const listeners=new Set();
  window.setTestStatus=patch=>{Object.assign(testStatus,patch);for(const fn of listeners)fn({type:'status',status:{...testStatus}});};
  window.chrome={runtime:{getManifest:()=>({version})},tabs:{
    query:async()=>[{id:1,url:'https://meet.google.com/test'}],
    sendMessage:async(_id,message)=>{
      if(message.type==='vanishcam:status')return {...testStatus};
      commands.push(message);
      if (window.deferSelection && message.action==='select') return new Promise(resolve=>{window.finishSelection=resolve;});
      if(message.action==='select'&&message.selection.epoch===testStatus.selectionEpoch&&testStatus.candidates.some(p=>p.id===message.selection.trackId))
        setTestStatus({selectedId:message.selection.trackId,reason:'',canScan:true});
      if(message.action==='scan')setTestStatus({scanning:true,progress:12,guide:{stage:'move',targetX:.82,missing:[.2,.2,.8,1],stalled:false,waitingFor:'movement',blockedFraction:1}});
      return {ok:true};
    },
    connect:()=>({onMessage:{addListener(fn){listeners.add(fn);queueMicrotask(()=>{
      fn({type:'status',status:{...testStatus}});
      const canvas=document.createElement('canvas');canvas.width=640;canvas.height=360;const ctx=canvas.getContext('2d');
      ctx.fillStyle='#899e98';ctx.fillRect(0,0,640,360);
      for(const p of candidates){ctx.fillStyle=p.id===8?'#394b45':'#b9a792';ctx.fillRect(p.box[0]*640,p.box[1]*360,(p.box[2]-p.box[0])*640,(p.box[3]-p.box[1])*360);}
      fn({type:'frame',preview:canvas.toDataURL()});
    });}},onDisconnect:{addListener(){}},postMessage(){},disconnect(){listeners.clear();}})
  }};
},{version});
try{
  await page.goto('https://vanishcam.test/popup.html');
  assert.equal(await page.locator('#gesture-guide summary').innerText(),'Hướng dẫn cử chỉ','one clear guide entry without duplicated animation label');
  await page.waitForFunction(()=>document.querySelectorAll('.person-choice').length===8);
  if (process.argv.includes('--ack')) {
    await page.evaluate(()=>{window.deferSelection=true;});
    await page.getByRole('button',{name:'Chọn Người 8',exact:true}).click();
    assert.match(await page.locator('#title').innerText(),/Đang chọn Người 8/,'button must immediately acknowledge the click while AI responds');
    assert.equal(await page.locator('#pick-recommended button').isDisabled(),true);
    await page.evaluate(()=>finishSelection({ok:false,code:'target_changed'}));
    await page.waitForFunction(()=>document.getElementById('title').textContent==='Chưa chọn được người');
    assert.match(await page.locator('#hint').innerText(),/vừa thay đổi/);
    assert.equal(await page.locator('#primary').isDisabled(),true);
    assert.equal(await page.locator('#pick-recommended button').isEnabled(),true);
    assert.ok(await page.locator('body').evaluate(el=>el.scrollHeight)<=600);
    await page.locator('body').screenshot({path:path.join(out,'selection-rejected.png')});
    console.log('PASS: pending selection and actual AI rejection are visible');
    await page.evaluate(()=>{window.deferSelection=false;window.commands=[];});
  }
  const button=page.getByRole('button',{name:'Chọn Người 8',exact:true});
  // The reported failure: no visible, conventional selection button outside
  // the video. An aria label on a transparent bounding box is not sufficient.
  assert.equal(await button.count(),1,'a visible selection button must exist below the camera preview');
  const rect=await button.boundingBox(),preview=await page.locator('.preview').boundingBox();
  assert.ok(rect.y>=preview.y+preview.height,'selection action is outside moving image overlays');
  assert.ok(rect.height>=40&&rect.width>=140,'selection action has a normal button hit area');
  assert.match(await button.innerText(),/Chọn Người 8/);
  await page.locator('body').screenshot({path:path.join(out,'choose.png')});
  const height=await page.locator('body').evaluate(el=>el.scrollHeight);
  assert.ok(height<=600,`selection controls fit Chrome popup (actual ${height}px)`);
  // A detection-order update while the pointer is down must not retarget it.
  await button.hover();await page.mouse.down();
  await page.evaluate(()=>setTestStatus({candidates:[...testStatus.candidates].reverse()}));
  await page.mouse.up();
  await page.waitForFunction(()=>commands.some(c=>c.action==='select'));
  assert.equal(await page.evaluate(()=>commands.find(c=>c.action==='select').selection.trackId),8);
  assert.equal(await page.evaluate(()=>commands.filter(c=>c.action==='select').length),1,'one click selects the target; no bystander deselection needed');
  assert.equal(await page.getByRole('button',{name:'Quét nền phòng',exact:true}).isEnabled(),true);
  await page.getByRole('button',{name:'Đổi người',exact:true}).click();
  await page.getByRole('combobox',{name:'Chọn người khác',exact:true}).selectOption('2');
  assert.equal(await page.evaluate(()=>commands.at(-1).selection.trackId),2);
  await page.getByRole('button',{name:'Quét nền phòng',exact:true}).click();
  await page.waitForFunction(()=>commands.at(-1).action==='scan');
  assert.equal(await page.locator('#person-picker').isVisible(),false,'picker collapses during scanning');
  const scanHeight=await page.locator('body').evaluate(el=>el.scrollHeight);
  assert.ok(scanHeight<=600,`scan controls fit Chrome popup (actual ${scanHeight}px)`);
  await page.locator('body').screenshot({path:path.join(out,'scan.png')});
  assert.equal(await page.locator('#primary').innerText(),'Chờ bạn dịch người');
  assert.equal(await page.locator('#scan-direction').isVisible(),true,'scan shows a movement arrow on the preview');
  assert.match(await page.locator('#scan-progress-label').innerText(),/Cần dịch người/);
  const leftArrow=await page.locator('#scan-direction path').getAttribute('d');
  const leftNumbers=leftArrow.match(/[-\d.]+/g).map(Number);
  assert.ok(leftNumbers[0]>leftNumbers[2],'arrow points left in the mirrored preview');
  await page.evaluate(()=>setTestStatus({guide:{...testStatus.guide,targetX:.15}}));
  const rightNumbers=(await page.locator('#scan-direction path').getAttribute('d')).match(/[-\d.]+/g).map(Number);
  assert.ok(rightNumbers[0]<rightNumbers[2],'arrow flips when the requested movement changes');
  await page.evaluate(()=>setTestStatus({guide:{...testStatus.guide,stalled:true}}));
  assert.match(await page.locator('#hint').innerText(),/lùi ghế xa camera/,'stalled scan explains how to make room for a wider sweep');
  assert.ok(await page.locator('body').evaluate(el=>el.scrollHeight)<=600,'stalled-scan guidance fits popup');
  await page.locator('body').screenshot({path:path.join(out,'scan-stalled.png')});
  await page.evaluate(()=>setTestStatus({guide:{...testStatus.guide,stage:'hold',waitingFor:'movement',blockedFraction:1}}));
  assert.equal(await page.locator('#title').innerText(),'Dịch thêm để lộ nền');
  assert.match(await page.locator('#hint').innerText(),/Lùi ghế xa camera/,'an occluded arrival explains how to expose more room');
  assert.doesNotMatch(await page.locator('#hint').innerText(),/mũi tên/,'arrival must not refer to an arrow that is no longer visible');
  assert.ok(await page.locator('body').evaluate(el=>el.scrollHeight)<=600,'occluded-arrival guidance fits popup');
  await page.evaluate(()=>setTestStatus({guide:{...testStatus.guide,stage:'hold',waitingFor:'stability',blockedFraction:0,stalled:false}}));
  assert.equal(await page.locator('#primary').innerText(),'Đang lấy nền…');
  assert.equal(await page.locator('#scan-direction').isVisible(),false,'holding for real observation is different from waiting for movement');
  await page.evaluate(()=>setTestStatus({scanning:false,hidden:true,mode:'hidden',ready:true}));
  assert.equal(await page.locator('#person-picker').isVisible(),false);
  assert.equal(await page.getByRole('button',{name:'Đổi người',exact:true}).isVisible(),false);
  // A lost target may be replaced while the mouse is down. The new button
  // must not inherit a click intended for the previous visible candidate.
  await page.evaluate(()=>setTestStatus({hidden:false,ready:false,mode:'visible',reason:'target_lost',selectedId:2,canScan:false}));
  assert.ok(await page.locator('body').evaluate(el=>el.scrollHeight)<=600,'lost-target selection also fits popup');
  const stale=page.getByRole('button',{name:'Chọn Người 8',exact:true});
  await stale.hover();await page.mouse.down();
  const before=await page.evaluate(()=>commands.length);
  await page.evaluate(()=>setTestStatus({candidates:testStatus.candidates.filter(p=>p.id!==8)}));
  await page.mouse.up();
  assert.equal(await page.evaluate(()=>commands.length),before,'removed target cannot retarget a pending click');
  assert.deepEqual(errors,[]);
  const report={passed:true,checks:['visible button outside crowded preview','600px popup fit','stable target on detection reorder during click','selection enables scan','alternate native selector','picker collapses while scanning/hidden']};
  await fs.writeFile(path.join(out,'report.json'),JSON.stringify(report,null,2));console.log(report);
}finally{await browser.close();}
