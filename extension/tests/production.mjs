import {chromium} from 'playwright';
import fs from 'node:fs/promises';
import path from 'node:path';
import assert from 'node:assert/strict';
const root=path.resolve(import.meta.dirname,'..'),artifacts=path.join(root,'artifacts/production');await fs.mkdir(artifacts,{recursive:true});
const camera=process.env.VANISHCAM_TEST_CAMERA;
if(!camera)throw new Error('Set VANISHCAM_TEST_CAMERA to a local Y4M sample. Personal recordings are never included in the extension.');
const profile=await fs.mkdtemp(path.join(artifacts,'profile-')),extension=path.join(root,'dist');
const cpu=process.argv.includes('--cpu');
const multi=process.argv.includes('--multi');
const width=process.argv.includes('--640')?640:320;
const suffix=(multi?(cpu?'multi-cpu':'multi'):(cpu?'cpu':'ready'))+(width===640?'-640':'');
const context=await chromium.launchPersistentContext(profile,{channel:'chromium',headless:true,
  args:[`--disable-extensions-except=${extension}`,`--load-extension=${extension}`,'--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream',`--use-file-for-fake-video-capture=${camera}`,...(cpu?['--disable-features=WebGPUService']:[])]});
const page=await context.newPage(),errors=[];
page.on('pageerror',e=>{errors.push(String(e));console.log('PAGEERROR',String(e));});
page.on('console',m=>{if(m.type()==='error'||m.type()==='warning')console.log(m.type(),m.text().slice(0,500));});
// The real production manifest only matches Meet. Fulfill a dedicated, local
// test route there; no Google account, meeting or participant is contacted.
await context.route('https://meet.google.com/vanishcam-local-test*',async route=>{
  const script=route.request().url().endsWith('.js');
  await route.fulfill({status:200,contentType:script?'text/javascript':'text/html',headers:{'Content-Security-Policy':"default-src 'self'; script-src 'self'; object-src 'none'; frame-src 'self'; media-src 'self' blob:"},body:await fs.readFile(path.join(root,'tests',script?'fixture.js':'fixture.html'),'utf8').then(t=>script?t.replace('width:320,height:180',`width:${width},height:${width*9/16}`):t.replace('fixture.js','vanishcam-local-test.js'))});
});
try{
  await page.goto('https://meet.google.com/vanishcam-local-test');
  console.log('settings',await page.evaluate(()=>start()));
  await page.waitForFunction(multi=>(multi ? vanishStatus.people>=2 : vanishStatus.canScan)||vanishStatus.error,multi,{timeout:60000});
  const status=await page.evaluate(()=>vanishStatus);console.log('REAL MODEL',status);
  assert.equal(status.error,undefined);
  if(multi)assert.ok(status.people>=2);else { assert.equal(status.people,1);assert.equal(status.canScan,true); }
  if(cpu)assert.equal(status.backend,'WASM');
  const times=[];
  for(let i=0;i<5;i++){await page.waitForTimeout(400);times.push(await page.evaluate(()=>vanishStatus.latency));}
  const engine=page.frames().find(f=>f.url().includes('/engine.html'));assert.ok(engine);
  const popup=await context.newPage();await page.bringToFront();await popup.goto(`chrome-extension://${new URL(engine.url()).host}/popup.html`);
  if(multi) {
    await popup.waitForFunction(()=>document.querySelectorAll('.person-choice').length>=2);
    await popup.locator('body').screenshot({path:path.join(artifacts,'popup-multi-choose.png')});
    const selected=await page.evaluate(()=>vanishStatus.candidates.reduce((a,b)=>(a.box[2]-a.box[0])*(a.box[3]-a.box[1])>(b.box[2]-b.box[0])*(b.box[3]-b.box[1])?a:b));
    await popup.getByRole('button',{name:`Chọn Người ${selected.id}`,exact:true}).click();
    await page.waitForFunction(id=>vanishStatus.canScan&&vanishStatus.selectedId===id,selected.id,{timeout:10000});
    // Check a full loop of the real local recording, not just one still image.
    const observed=await page.evaluate(async()=>{
      const states=[];const handler=e=>{if(e.source===window&&e.data?.mark==='vanishcam:v1'&&e.data.type==='status')states.push(e.data.status);};
      addEventListener('message',handler);await new Promise(r=>setTimeout(r,7500));removeEventListener('message',handler);
      return states.map(s=>({selectedId:s.selectedId,reason:s.reason,canScan:s.canScan}));
    });
    assert.ok(observed.length>(cpu?5:15));
    assert.ok(observed.every(s=>s.selectedId===selected.id&&s.canScan),JSON.stringify(observed.filter(s=>!s.canScan)));
  }
  await popup.waitForFunction(()=>document.getElementById('title').textContent==='Quét nền, rồi biến mất');
  await popup.waitForFunction(()=>!document.getElementById('preview').hidden);
  await popup.waitForTimeout(200);
  await popup.locator('body').screenshot({path:path.join(artifacts,`popup-${suffix}.png`)});
  let previewFps;
  if(!cpu) {
    const measured=await popup.evaluate(async()=>{
      let frames=0;const img=document.getElementById('preview'),fn=()=>frames++;
      img.addEventListener('load',fn);const start=performance.now();await new Promise(r=>setTimeout(r,3000));
      img.removeEventListener('load',fn);return frames*1000/(performance.now()-start);
    });
    previewFps=measured;console.log('PRODUCTION PREVIEW FPS',measured);
    assert.ok(measured>=12,'real-model preview should be independent of AI rate');
    await popup.getByRole('button',{name:'Quét nền phòng',exact:true}).click();
    await page.waitForFunction(()=>vanishStatus.guide?.stalled);
    await popup.waitForFunction(()=>!document.getElementById('scan-target').hidden);
    await popup.locator('body').screenshot({path:path.join(artifacts,`popup-scan-${suffix}.png`)});
    console.log('POPUP HEIGHT',await popup.locator('body').evaluate(el=>el.scrollHeight));
  }
  await popup.close();await page.evaluate(()=>stream.getTracks().forEach(t=>t.stop()));
  assert.deepEqual(errors,[]);
  const result={passed:true,model:'RTMDet-Ins tiny, packaged ONNX',backend:status.backend,latencyMs:times,people:status.people,previewFps,checks:['production manifest','strict host CSP without frame-src exemption','extension-origin worker and packaged WASM','actual model detects real person','popup controls connect',...(!cpu?['preview independent of AI','stationary scan gives a visible guide']:[]),...(multi?['select foreground person among real bystanders','target stays locked through a full 7.5-second recording loop',cpu?'selection enables room-scan control':'scan button starts scan with multiple people']:[])],realMeetCallTested:false};
  console.log(result);await fs.writeFile(path.join(artifacts,`report-${suffix}.json`),JSON.stringify(result,null,2));
}catch(e){console.log('LAST STATE',await page.evaluate(()=>vanishStatus).catch(()=>null));throw e;}
finally{await context.close();}
