import {chromium} from 'playwright';
import fs from 'node:fs/promises';
import path from 'node:path';
import http from 'node:http';
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
const root=path.resolve(import.meta.dirname,'..'),out=path.join(root,'artifacts/preview-performance');
await fs.mkdir(out,{recursive:true});
execFileSync(process.execPath,[path.join(root,'scripts/build.mjs'),'--test'],{cwd:root,stdio:'inherit'});
const server=http.createServer(async(req,res)=>{try{const name=new URL(req.url,'http://localhost').pathname;if(!['/fixture.html','/fixture.js'].includes(name)){res.writeHead(404);return res.end();}res.setHeader('Content-Type',name.endsWith('.js')?'text/javascript':'text/html');res.end(await fs.readFile(path.join(root,'tests',name.slice(1))));}catch{res.writeHead(500);res.end();}}).listen(8765,'127.0.0.1');await new Promise(r=>server.once('listening',r));
const profile=await fs.mkdtemp(path.join(out,'profile-')),extension=path.join(root,'.test-build');
const context=await chromium.launchPersistentContext(profile,{channel:'chromium',headless:true,args:[`--disable-extensions-except=${extension}`,`--load-extension=${extension}`,'--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream',`--use-file-for-fake-video-capture=${path.join(root,'artifacts/browser/scene.y4m')}`]});
try{
 const page=await context.newPage();await page.goto('http://127.0.0.1:8765/fixture.html');await page.evaluate(()=>start());
 await page.waitForFunction(()=>vanishStatus.canScan);
 const engine=page.frames().find(f=>f.url().includes('/engine.html')),id=new URL(engine.url()).host;
 const popup=await context.newPage();await page.bringToFront();await popup.goto(`chrome-extension://${id}/popup.html`);
 await popup.waitForFunction(()=>!document.getElementById('preview').hidden);
 const measurement=await popup.evaluate(async()=>{
   const img=document.getElementById('preview');let changes=0,loads=0;
   const listener=()=>loads++;img.addEventListener('load',listener);
   const observer=new MutationObserver(records=>{changes+=records.filter(r=>r.attributeName==='src').length;});observer.observe(img,{attributes:true});
   const start=performance.now();await new Promise(r=>setTimeout(r,3000));const seconds=(performance.now()-start)/1000;
   observer.disconnect();img.removeEventListener('load',listener);return {changes,loads,seconds,fps:loads/seconds};
 });
 console.log('PREVIEW',measurement);await fs.writeFile(path.join(out,process.argv.includes('--baseline')?'before.json':'after.json'),JSON.stringify(measurement,null,2));
 assert.ok(measurement.fps>=12,`preview should display >=12 frames/s on 30 FPS camera, actual ${measurement.fps.toFixed(1)}`);
 await popup.locator('#gesture-guide summary').click();
 const withGuide=await popup.evaluate(async()=>{
   let frames=0;const img=document.getElementById('preview'),fn=()=>frames++;
   img.addEventListener('load',fn);const start=performance.now(),before=document.getElementById('gesture-stage').innerHTML;
   await new Promise(r=>setTimeout(r,3000));img.removeEventListener('load',fn);
   return {fps:frames*1000/(performance.now()-start),animationMoved:before!==document.getElementById('gesture-stage').innerHTML};
 });
 assert.ok(withGuide.animationMoved,'hand guide runs alongside camera');assert.ok(withGuide.fps>=12,'hand guide must not stall camera preview');
 console.log('PREVIEW WITH HAND GUIDE',withGuide);
 await fs.writeFile(path.join(out,'with-gesture-guide.json'),JSON.stringify(withGuide,null,2));
 await popup.close();
 const stopped=await page.evaluate(async()=>{let n=0;const fn=e=>{if(e.data?.mark==='vanishcam:v1'&&e.data.type==='preview-frame')n++;};addEventListener('message',fn);await new Promise(r=>setTimeout(r,500));removeEventListener('message',fn);return n;});
 assert.ok(stopped<=1,'closing popup must stop preview encoding');
}finally{await context.close();server.close();}
