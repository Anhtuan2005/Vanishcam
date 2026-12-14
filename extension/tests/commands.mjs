import {chromium} from 'playwright';
import fs from 'node:fs/promises';
import path from 'node:path';
import http from 'node:http';
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
const root=path.resolve(import.meta.dirname,'..'),out=path.join(root,'artifacts/commands');
await fs.mkdir(out,{recursive:true});
if(!process.argv.includes('--baseline'))execFileSync(process.execPath,[path.join(root,'scripts/build.mjs'),'--test'],{cwd:root,stdio:'inherit'});
const server=http.createServer(async(req,res)=>{try{
  const name=new URL(req.url,'http://localhost').pathname;
  if(!['/fixture.html','/fixture.js'].includes(name)){res.writeHead(404);return res.end();}
  res.setHeader('Content-Type',name.endsWith('.js')?'text/javascript':'text/html');
  res.end(await fs.readFile(path.join(root,'tests',name.slice(1))));
}catch{res.writeHead(500);res.end();}}).listen(8765,'127.0.0.1');await new Promise(r=>server.once('listening',r));
const profile=await fs.mkdtemp(path.join(out,'profile-')),extension=path.join(root,'.test-build');
const context=await chromium.launchPersistentContext(profile,{channel:'chromium',headless:true,args:[
  `--disable-extensions-except=${extension}`,`--load-extension=${extension}`,'--enable-unsafe-extension-debugging',
  '--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream',
  `--use-file-for-fake-video-capture=${path.join(root,'artifacts/multi-person/scene.y4m')}`]});
const page=await context.newPage(),errors=[];page.on('pageerror',e=>errors.push(String(e)));
try{
  await page.goto('http://127.0.0.1:8765/fixture.html');await page.evaluate(()=>start());
  await page.waitForFunction(()=>vanishStatus.reason==='select');
  const engine=page.frames().find(f=>f.url().includes('/engine.html')),id=new URL(engine.url()).host;
  const popup=await context.newPage();await page.bringToFront();await popup.goto(`chrome-extension://${id}/popup.html`);
  await popup.waitForFunction(()=>document.querySelector('#pick-recommended button'));
  const tab=await popup.evaluate(async()=> (await chrome.tabs.query({url:'http://127.0.0.1/*'}))[0].id);
  const send=(selection)=>popup.evaluate(({tab,selection})=>chrome.tabs.sendMessage(tab,{type:'vanishcam:command',action:'select',selection},{frameId:0}),{tab,selection});
  const initial=await page.evaluate(()=>vanishStatus);
  const invalid=await send({trackId:99999,epoch:initial.selectionEpoch});
  assert.equal(invalid.ok,false,'content bridge must report the AI rejection, not an early success');
  assert.equal(invalid.code,'target_changed');
  console.log('PASS: invalid target returns actual worker rejection');
  // Host-page message listeners cannot swallow commands on the dedicated port.
  await page.evaluate(()=>addEventListener('message',e=>{
    if(e.data?.mark==='vanishcam:v1'&&e.data.type==='command')e.stopImmediatePropagation();
  },true));
  await page.bringToFront();
  const cdp=await context.browser().newBrowserCDPSession();
  const before=(await cdp.send('Target.getTargets')).targetInfos.map(t=>t.targetId);
  await popup.evaluate(()=>chrome.action.openPopup());
  let target;
  for(let i=0;i<30&&!target;i++){
    target=(await cdp.send('Target.getTargets')).targetInfos.find(t=>!before.includes(t.targetId)&&t.url===`chrome-extension://${id}/popup.html`);
    if(!target)await page.waitForTimeout(100);
  }
  assert.ok(target,'actual Chrome toolbar popup exists');
  const {sessionId}=await cdp.send('Target.attachToTarget',{targetId:target.targetId,flatten:false});let serial=0;
  async function call(method,params){
    const req=++serial;
    const response=new Promise((resolve,reject)=>{
      const handler=event=>{if(event.sessionId!==sessionId)return;const message=JSON.parse(event.message);if(message.id!==req)return;
        cdp.off('Target.receivedMessageFromTarget',handler);message.error?reject(new Error(JSON.stringify(message.error))):resolve(message.result);};
      cdp.on('Target.receivedMessageFromTarget',handler);
    });
    await cdp.send('Target.sendMessageToTarget',{sessionId,message:JSON.stringify({id:req,method,params})});return response;
  }
  let button;
  for(let i=0;i<30&&!button;i++){
    const result=await call('Runtime.evaluate',{expression:"JSON.stringify((()=>{const b=document.querySelector('#pick-recommended button');if(!b)return null;const r=b.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2,text:b.textContent};})())",returnByValue:true});
    button=JSON.parse(result.result.value);if(!button)await page.waitForTimeout(100);
  }
  assert.ok(button);console.log('ACTUAL TOOLBAR BUTTON',button.text);
  await call('Input.dispatchMouseEvent',{type:'mousePressed',x:button.x,y:button.y,button:'left',clickCount:1});
  await call('Input.dispatchMouseEvent',{type:'mouseReleased',x:button.x,y:button.y,button:'left',clickCount:1});
  await page.waitForFunction(()=>vanishStatus.selectedId!=null&&vanishStatus.canScan,null,{timeout:6000});
  await cdp.send('Target.closeTarget',{targetId:target.targetId});await cdp.detach();
  console.log('PASS: real toolbar click selects person through private control port');
  // A delayed click from a prior camera must not affect a new camera session.
  await page.evaluate(async()=>{
    stream.getTracks().forEach(t=>t.stop());a.close();b.close();await start();
  });
  await page.waitForFunction(epoch=>vanishStatus.selectionEpoch&&vanishStatus.selectionEpoch!==epoch,initial.selectionEpoch);
  assert.equal((await send({trackId:1,epoch:initial.selectionEpoch})).code,'camera_changed');
  const currentEngine=page.frames().find(f=>f.url().includes('/engine.html'));
  await currentEngine.evaluate(()=>{
    window.originalWorkerPost=Worker.prototype.postMessage;
    Worker.prototype.postMessage=function(data,...rest){if(data.type!=='command')return originalWorkerPost.call(this,data,...rest);};
  });
  const state=await page.evaluate(()=>vanishStatus),selection={trackId:state.candidates[0].id,epoch:state.selectionEpoch};
  const dropped=await send(selection);assert.equal(dropped.ok,false);assert.equal(dropped.code,'timeout');
  await currentEngine.evaluate(()=>{Worker.prototype.postMessage=originalWorkerPost;});
  const latest=await page.evaluate(()=>vanishStatus);
  const recovered=await send({trackId:latest.candidates[0].id,epoch:latest.selectionEpoch});
  assert.equal(recovered.ok,true);assert.equal(recovered.status.selectedId,latest.candidates[0].id);
  assert.deepEqual(errors,[]);
  const report={passed:true,checks:['worker rejection reaches popup','actual toolbar mouse click selects target','commands survive host message interception','stale camera selection is rejected','dropped worker command times out','subsequent command recovers']};
  await fs.writeFile(path.join(out,'report.json'),JSON.stringify(report,null,2));console.log(report);
}finally{await context.close();server.close();}
