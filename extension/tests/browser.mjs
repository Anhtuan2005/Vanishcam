import {chromium} from 'playwright';
import fs from 'node:fs/promises';
import path from 'node:path';
import http from 'node:http';
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
const root=path.resolve(import.meta.dirname,'..'),artifacts=path.join(root,'artifacts/browser');await fs.mkdir(artifacts,{recursive:true});
execFileSync(process.execPath,[path.join(root,'scripts/build.mjs'),'--test'],{cwd:root,stdio:'inherit'});
// A real browser camera source, with a repeatable moving red silhouette. The
// detector is replaced ONLY in this test build; production-model QA is separate.
const w=320,h=180, camera=path.join(artifacts,'scene.y4m');
const file=await fs.open(camera,'w');await file.write(`YUV4MPEG2 W${w} H${h} F30:1 Ip A1:1 C420jpeg\n`);
function yuv(r,g,b){return [Math.round(16+.257*r+.504*g+.098*b),Math.round(128-.148*r-.291*g+.439*b),Math.round(128+.439*r-.368*g-.071*b)];}
const room=yuv(40,100,140),body=yuv(220,30,30);
for(let frame=0;frame<600;frame++){
  const left=frame<180?120:frame<195?Math.round(120*(195-frame)/15):frame<255?0:frame<285?Math.round(240*(frame-255)/30):frame<345?240:frame<360?Math.round(120+120*(360-frame)/15):120;
  const buffer=Buffer.alloc(w*h*1.5);
  for(let y=0;y<h;y++)for(let x=0;x<w;x++){
    const color=x>=left&&x<left+80&&y>=30?body:room;buffer[y*w+x]=color[0];
    if(x%2===0&&y%2===0){const p=(y/2)*(w/2)+x/2;buffer[w*h+p]=color[1];buffer[w*h*1.25+p]=color[2];}
  }
  await file.write('FRAME\n');await file.write(buffer);
}await file.close();
const server=http.createServer(async(req,res)=>{try{
  const name=new URL(req.url,'http://localhost').pathname;
  if(!['/fixture.html','/fixture.js'].includes(name)){res.writeHead(404);return res.end();}
  res.setHeader('Content-Type',name.endsWith('.js')?'text/javascript':'text/html');
  // Deliberately strict host CSP: AI must live under its extension origin.
  res.setHeader('Content-Security-Policy',"default-src 'self'; script-src 'self'; object-src 'none'; frame-src 'self' chrome-extension:; media-src 'self' blob:");
  res.end(await fs.readFile(path.join(root,'tests',name.slice(1))));
}catch{res.writeHead(500);res.end();}}).listen(8765,'127.0.0.1');await new Promise(r=>server.once('listening',r));
const profile=await fs.mkdtemp(path.join(artifacts,'profile-'));
const extension=path.join(root,'.test-build');
const context=await chromium.launchPersistentContext(profile,{channel:'chromium',headless:true,
  args:[`--disable-extensions-except=${extension}`,`--load-extension=${extension}`,'--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream',`--use-file-for-fake-video-capture=${camera}`],viewport:{width:1100,height:760}});
const page=await context.newPage(),errors=[];
page.on('pageerror',e=>{errors.push(String(e));console.log('PAGEERROR',String(e));});
page.on('console',m=>{if(m.type()==='error')console.log('CONSOLE',m.text());});
const waitState=async(predicate,timeout=20000)=>page.waitForFunction(predicate,null,{timeout});
try{
  await page.goto('http://127.0.0.1:8765/fixture.html');
  assert.equal(await page.evaluate(()=>globalThis.__vanishcamInstalled),true);
  console.log('Stream settings:',await page.evaluate(()=>start()));
  await waitState(()=>vanishStatus.canScan);
  console.log('Ready:',await page.evaluate(()=>vanishStatus));
  assert.equal(await page.evaluate(()=>stream.getAudioTracks().length),1);
  assert.equal(await page.evaluate(async()=>{const settings=stream.getVideoTracks()[0].getSettings();return (await navigator.mediaDevices.enumerateDevices()).some(d=>d.kind==='videoinput'&&d.deviceId===settings.deviceId);}),true,'settings preserve the real camera deviceId');
  let pixel=await page.evaluate(()=>pixel());assert.ok(pixel[0]>150&&pixel[0]>pixel[2]*1.5,'remote initially sees person');
  await page.evaluate(()=>action('scan'));
  await waitState(()=>vanishStatus.guide?.stage==='move');
  // Guidance is popup-only: the remote camera image still contains the original
  // room colors where the popup draws its target and missing-region outline.
  pixel=await page.evaluate(()=>pixel('remote',55,40));
  assert.ok(pixel[0]<80&&pixel[2]>100,'scan guides never enter the outgoing video');
  await waitState(()=>vanishStatus.ready,22000);
  await waitState(()=>{
    const centred=Math.abs(vanishStatus.candidates[0].box[0]-.375)<.008;
    if(!centred)window.centredSince=0;
    else window.centredSince ||= performance.now();
    return centred&&performance.now()-window.centredSince>650;
  });
  console.log('Scan completed:',await page.evaluate(()=>vanishStatus));
  await page.evaluate(()=>action('hide'));
  await waitState(()=>vanishStatus.mode==='hidden');
  await page.waitForTimeout(400);
  pixel=await page.evaluate(()=>pixel());assert.ok(pixel[0]<80&&pixel[2]>100,`remote sees clean room, got ${pixel}`);
  const stats=await page.evaluate(async()=>[...(await b.getStats()).values()].filter(x=>x.type==='inbound-rtp').map(x=>({kind:x.kind,bytesReceived:x.bytesReceived,framesDecoded:x.framesDecoded})));
  assert.ok(stats.some(s=>s.kind==='audio'&&s.bytesReceived>0),'microphone packets reach remote');
  assert.ok(stats.some(s=>s.kind==='video'&&s.framesDecoded>20),'remote decodes actual video');
  const engine=page.frames().find(f=>f.url().includes('/engine.html'));assert.ok(engine,'extension iframe exists');
  const id=new URL(engine.url()).host;
  const popup=await context.newPage();await page.bringToFront();await popup.goto(`chrome-extension://${id}/popup.html`);
  await popup.evaluate(async()=>{
    const tabs=await chrome.tabs.query({url:'http://127.0.0.1/*'});window.testTab=tabs[0];
    await chrome.tabs.sendMessage(testTab.id,{type:'vanishcam:status'});
  });
  await popup.waitForFunction(()=>document.getElementById('title').textContent==='Bạn đã biến mất');
  await popup.waitForFunction(()=>!document.getElementById('preview').hidden);
  await popup.waitForTimeout(200);
  await popup.locator('body').screenshot({path:path.join(artifacts,'popup-hidden.png')});
  await popup.getByRole('button',{name:'Hiện lại ngay'}).click();
  await waitState(()=>!vanishStatus.hidden);
  await page.waitForTimeout(250);
  pixel=await page.evaluate(()=>pixel());assert.ok(pixel[0]>150,'popup reveal command affects outgoing stream');
  await popup.getByRole('button',{name:'Biến mất',exact:true}).click();
  await waitState(()=>vanishStatus.mode==='hidden');
  await popup.close();await page.waitForTimeout(700);
  pixel=await page.evaluate(()=>pixel());assert.ok(pixel[0]<80,'closing popup does not stop effect');
  await page.screenshot({path:path.join(artifacts,'remote-hidden.png')});
  // The sender replaces its video with a clone, then stops the original track.
  await page.evaluate(async()=>{
    window.copy=stream.clone();const clone=copy.getVideoTracks()[0];
    await a.getSenders().find(s=>s.track?.kind==='video').replaceTrack(clone);
    stream.getVideoTracks()[0].stop();
  });
  await page.waitForTimeout(400);
  assert.equal(await page.evaluate(()=>copy.getVideoTracks()[0].readyState),'live');
  await page.evaluate(()=>action('reveal'));await page.waitForTimeout(300);
  pixel=await page.evaluate(()=>pixel());assert.ok(pixel[0]>150,'manual reveal reaches remote through clone');
  await page.evaluate(()=>{copy.getTracks().forEach(t=>t.stop());stream.getTracks().forEach(t=>t.stop());a.close();b.close();});
  await waitState(()=>!vanishStatus.connected,3000);
  assert.equal(page.frames().filter(f=>f.url().includes('/engine.html')).length,0,'last track stop unloads AI');
  // A new camera request reconnects an independent processing session.
  await page.evaluate(async()=>{window.next=await navigator.mediaDevices.getUserMedia({video:true});});
  await waitState(()=>vanishStatus.canScan);
  // Opening a second camera stream must not revoke the first one.
  await page.evaluate(async()=>{window.second=await navigator.mediaDevices.getUserMedia({video:true});});
  await waitState(()=>vanishStatus.canScan);
  assert.equal(await page.evaluate(()=>next.getVideoTracks()[0].readyState),'live');
  await page.evaluate(()=>second.getTracks().forEach(t=>t.stop()));
  await waitState(()=>vanishStatus.connected);
  await page.evaluate(()=>next.getTracks().forEach(t=>t.stop()));
  const audio=await page.evaluate(async()=>{const s=await navigator.mediaDevices.getUserMedia({audio:true});const r={video:s.getVideoTracks().length,audio:s.getAudioTracks().length};s.getTracks().forEach(t=>t.stop());return r;});
  assert.deepEqual(audio,{video:0,audio:1});
  const denied=await page.evaluate(async()=>{try{await navigator.mediaDevices.getUserMedia({video:{deviceId:{exact:'nonexistent-camera'}}});return 'unexpected';}catch(e){return e.name;}});
  assert.equal(denied,'OverconstrainedError');
  assert.deepEqual(errors,[]);
  const report={passed:true,checks:['strict CSP iframe + packaged worker','real getUserMedia video interception','real camera deviceId preserved','microphone preserved','measured in-frame scan','remote decoded WebRTC disappearance','popup reveal/hide controls','popup closure','MediaStream.clone + original stop','immediate reveal on cloned sender','last-track cleanup','camera restart','two live captures','microphone-only capture','native constraint error'],stats};
  await fs.writeFile(path.join(artifacts,'report.json'),JSON.stringify(report,null,2));console.log(JSON.stringify(report,null,2));
}catch(e){console.log('LAST STATE',await page.evaluate(()=>vanishStatus).catch(()=>null));await page.screenshot({path:path.join(artifacts,'failure.png')});throw e;}
finally{await context.close();server.close();}
