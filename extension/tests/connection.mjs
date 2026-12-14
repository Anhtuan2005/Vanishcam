import {chromium} from 'playwright';
import fs from 'node:fs/promises';
import path from 'node:path';
import http from 'node:http';
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
const root=path.resolve(import.meta.dirname,'..'),out=path.join(root,'artifacts/connection');
await fs.mkdir(out,{recursive:true});
execFileSync(process.execPath,[path.join(root,'scripts/build.mjs'),'--test'],{cwd:root,stdio:'inherit'});
const server=http.createServer(async(req,res)=>{try{
 const name=new URL(req.url,'http://localhost').pathname;
 if(!['/fixture.html','/fixture.js'].includes(name)){res.writeHead(404);return res.end();}
 res.setHeader('Content-Type',name.endsWith('.js')?'text/javascript':'text/html');
 res.end(await fs.readFile(path.join(root,'tests',name.slice(1))));
}catch{res.writeHead(500);res.end();}}).listen(8765,'127.0.0.1');await new Promise(r=>server.once('listening',r));
const profile=await fs.mkdtemp(path.join(out,'profile-')),extension=path.join(root,'.test-build');
const context=await chromium.launchPersistentContext(profile,{channel:'chromium',headless:true,
 args:[`--disable-extensions-except=${extension}`,`--load-extension=${extension}`,'--enable-unsafe-extension-debugging','--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream',`--use-file-for-fake-video-capture=${path.join(root,'artifacts/browser/scene.y4m')}`]});
try {
 const page=await context.newPage();await page.goto('http://127.0.0.1:8765/fixture.html');await page.evaluate(()=>start());
 await page.waitForFunction(()=>vanishStatus.canScan);
 const id=new URL(page.frames().find(f=>f.url().includes('/engine.html')).url()).host;
 async function openPopup(){const p=await context.newPage();await page.bringToFront();await p.goto(`chrome-extension://${id}/popup.html`);return p;}
 // Reopening the popup must continue the same camera and preview subscription.
 for(let i=0;i<3;i++) {
   const popup=await openPopup();await popup.waitForFunction(()=>!document.getElementById('preview').hidden);
   await popup.close();
 }
 const loader=await openPopup();
 await loader.evaluate(()=>chrome.runtime.reload()).catch(()=>{});
 await page.waitForTimeout(800);
 const cdp=await context.browser().newBrowserCDPSession();
 console.log('Reloading unpacked test extension',await cdp.send('Extensions.loadUnpacked',{path:extension}));
 await cdp.detach();
 const popup=await openPopup();await popup.waitForTimeout(1000);
 const before=await popup.evaluate(()=>({title:document.getElementById('title').textContent,previewHidden:document.getElementById('preview').hidden}));
 const cameraLive=await page.evaluate(()=>stream.getVideoTracks()[0].readyState==='live'&&local.videoWidth>0);
 console.log('RELOAD REPRO',{...before,cameraLive});
 await fs.writeFile(path.join(out,process.argv.includes('--baseline')?'before.json':'after.json'),JSON.stringify({...before,cameraLive},null,2));
 assert.equal(cameraLive,true,'Meet camera remains live after extension reload');
 assert.equal(before.title,'Tab Meet cần tải lại','must identify stale extension bridge, not say to open Meet');
 await popup.locator('body').screenshot({path:path.join(out,'reload-guidance.png')});
 assert.equal(await popup.getByRole('button',{name:'Tải lại tab Meet',exact:true}).isEnabled(),true);
 const navigation=page.waitForEvent('domcontentloaded');
 await popup.getByRole('button',{name:'Tải lại tab Meet',exact:true}).click();await navigation;
 await page.evaluate(()=>start());await page.waitForFunction(()=>vanishStatus.canScan);
 await popup.waitForFunction(()=>!document.getElementById('preview').hidden);
 console.log('PASS: camera survives extension reload; explicit reload reconnects preview');
 if(process.argv.includes('--action')) {
   await page.bringToFront();
   const browserCdp=await context.browser().newBrowserCDPSession();
   const beforeTargets=(await browserCdp.send('Target.getTargets')).targetInfos.map(t=>t.targetId);
   await popup.evaluate(()=>chrome.action.openPopup());
   await page.waitForTimeout(1000);
   const actionTarget=(await browserCdp.send('Target.getTargets')).targetInfos.find(t=>!beforeTargets.includes(t.targetId)&&t.url===`chrome-extension://${id}/popup.html`);
   console.log('ACTION TARGET',actionTarget);
   assert.ok(actionTarget,'actual toolbar popup target exists');
   const {sessionId}=await browserCdp.send('Target.attachToTarget',{targetId:actionTarget.targetId,flatten:false});
   const response=new Promise(resolve=>{browserCdp.on('Target.receivedMessageFromTarget',event=>{if(event.sessionId===sessionId){const message=JSON.parse(event.message);if(message.id===1)resolve(message);}});});
   await browserCdp.send('Target.sendMessageToTarget',{sessionId,message:JSON.stringify({id:1,method:'Runtime.evaluate',params:{expression:"JSON.stringify({title:document.getElementById('title').textContent,hasPreview:!document.getElementById('preview').hidden})",returnByValue:true}})});
   const state=JSON.parse((await response).result.result.value);console.log('ACTUAL ACTION POPUP',state);
   assert.equal(state.hasPreview,true,'the real toolbar popup receives camera frames');
   await fs.writeFile(path.join(out,'action-popup.json'),JSON.stringify(state,null,2));
   await browserCdp.send('Target.closeTarget',{targetId:actionTarget.targetId});await browserCdp.detach();
 }
 await popup.close();
 // A site outside the host allowlist must never get a misleading Meet reload
 // action merely because Chrome omits its URL from the tabs response.
 await context.route('https://example.com/vanishcam-test',route=>route.fulfill({contentType:'text/html',body:'<title>Unrelated tab</title>'}));
 const unrelated=await context.newPage();await unrelated.goto('https://example.com/vanishcam-test');
 const unrelatedPopup=await context.newPage();await unrelated.bringToFront();await unrelatedPopup.goto(`chrome-extension://${id}/popup.html`);
 await unrelatedPopup.waitForTimeout(600);
 assert.equal(await unrelatedPopup.getByRole('button',{name:'Tải lại tab Meet',exact:true}).count(),0,'no reload action on unrelated tabs');
 await unrelatedPopup.close();
 await fs.writeFile(path.join(out,'report.json'),JSON.stringify({passed:true,checks:['three popup reopens keep preview','live camera survives extension reload','stale tab receives correct recovery message','explicit reload button reconnects preview','no reload control on unrelated tabs',...(process.argv.includes('--action')?['real toolbar action popup receives preview']:[])]},null,2));
} finally {await context.close();server.close();}
