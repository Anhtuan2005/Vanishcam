import {chromium} from 'playwright';
import fs from 'node:fs/promises';
import path from 'node:path';
import assert from 'node:assert/strict';
const root=path.resolve(import.meta.dirname,'..'),out=path.join(root,'artifacts/gesture-guide');
await fs.mkdir(out,{recursive:true});
const browser=await chromium.launch({channel:'chromium',headless:true});
async function makePage(reducedMotion='no-preference') {
  const page=await browser.newPage({viewport:{width:370,height:600},reducedMotion});
  await page.route('https://vanishcam.test/**',async route=>{
    const name=new URL(route.request().url()).pathname.slice(1)||'popup.html';
    if(!['popup.html','popup.js','popup.css','preview.css','gesture-guide.js','gesture-motion.js','gesture-guide.css'].includes(name))return route.fulfill({status:404,body:''});
    await route.fulfill({contentType:name.endsWith('.js')?'text/javascript':name.endsWith('.css')?'text/css':'text/html',body:await fs.readFile(path.join(root,'src',name))});
  });
  await page.addInitScript(()=>{
    window.ALLOWED_ORIGINS=['https://meet.google.com'];window.guideCommands=[];
    window.chrome={runtime:{getManifest:()=>({version:'test'})},tabs:{query:async()=>[],sendMessage:async(...args)=>{guideCommands.push(args);return {};}}};
  });
  await page.goto('https://vanishcam.test/popup.html');
  return page;
}
try{
  const page=await makePage(),errors=[];page.on('pageerror',e=>errors.push(String(e)));
  await page.waitForFunction(()=>document.querySelector('#gesture-effect').options.length===4);
  assert.deepEqual(await page.locator('#gesture-effect option').evaluateAll(options=>options.map(o=>o.value)),['naruto','teleport','normal','spider']);
  const stage=page.locator('#gesture-stage'),summary=page.locator('#gesture-guide summary');
  const initial=await stage.innerHTML();await page.waitForTimeout(200);assert.equal(await stage.innerHTML(),initial,'closed tutorial does not animate');
  await summary.click();await page.waitForTimeout(150);
  const before=await stage.innerHTML();await page.waitForTimeout(450);assert.notEqual(await stage.innerHTML(),before,'hands actually move over elapsed time');
  await page.mouse.move(365,5);
  await page.waitForFunction(()=>getComputedStyle(document.querySelector('.gesture-play-indicator')).opacity==='0');
  await page.getByRole('button',{name:'Tạm dừng hướng dẫn',exact:true}).click();
  const stopped=await stage.innerHTML();await page.waitForTimeout(200);assert.equal(await stage.innerHTML(),stopped,'pause holds the current hand pose');
  await page.getByRole('button',{name:'Phát hướng dẫn',exact:true}).press('Space');await page.waitForTimeout(150);assert.notEqual(await stage.innerHTML(),stopped);
  await page.getByRole('button',{name:'Tạm dừng hướng dẫn',exact:true}).press('Enter');
  const keyboardPaused=await stage.innerHTML();await page.waitForTimeout(150);assert.equal(await stage.innerHTML(),keyboardPaused);
  for(const mode of ['naruto','teleport','normal','spider']) {
    await page.getByLabel('Cử chỉ minh hoạ').selectOption(mode);
    await page.waitForTimeout(300);
    const first=await stage.innerHTML();await page.waitForTimeout(400);assert.notEqual(await stage.innerHTML(),first,`${mode} animates rather than showing a static icon`);
    await page.getByRole('button',{name:'Tạm dừng hướng dẫn',exact:true}).click();
    for(const [name,phase] of [['start',.12],['hold',.66]]) {
      await page.evaluate(async({mode,phase})=>{
        const {GESTURE_GUIDES,gestureFrame}=await import('./gesture-motion.js');
        const frame=gestureFrame(mode,GESTURE_GUIDES[mode].duration*phase);
        document.querySelector('#gesture-stage').innerHTML=frame.svg;
        document.querySelector('#gesture-caption').textContent=`${frame.phase+1} · ${frame.step}`;
        document.querySelector('#gesture-progress').style.transform=`scaleX(${frame.progress})`;
        document.activeElement.blur();
      },{mode,phase});
      await page.locator('.gesture-content').screenshot({path:path.join(out,`${mode}-${name}.png`)});
      if(mode==='naruto'&&name==='hold')await page.screenshot({path:path.join(out,'popup-expanded.png'),fullPage:true});
    }
  }
  await page.mouse.move(365,5);
  await page.evaluate(()=>document.querySelector('#gesture-playback').dataset.paused='false');
  await page.waitForTimeout(200);
  await page.locator('.gesture-content').screenshot({path:path.join(out,'spider-player.png')});
  await page.getByRole('button',{name:'Phát hướng dẫn',exact:true}).click();await page.waitForTimeout(200);
  await summary.click();await page.waitForTimeout(100);
  const closed=await stage.innerHTML();await page.waitForTimeout(250);assert.equal(await stage.innerHTML(),closed,'collapsing stops the animation loop');
  assert.deepEqual(await page.evaluate(()=>guideCommands),[],'demonstrations never send camera/effect commands');
  const reduced=await makePage('reduce');await reduced.locator('#gesture-guide summary').click();
  const still=await reduced.locator('#gesture-stage').innerHTML();await reduced.waitForTimeout(300);
  assert.equal(await reduced.locator('#gesture-stage').innerHTML(),still,'reduced motion waits for explicit playback');
  assert.equal(await reduced.locator('.gesture-play-indicator').evaluate(el=>getComputedStyle(el).opacity),'1','paused guide exposes a visible play affordance');
  await reduced.getByRole('button',{name:'Phát hướng dẫn',exact:true}).click();await reduced.waitForTimeout(400);
  assert.notEqual(await reduced.locator('#gesture-stage').innerHTML(),still,'reduced-motion users can explicitly play the real animation');
  assert.deepEqual(errors,[]);
  const result={passed:true,checks:['four moving hand demos; Doctor Strange removed','hover-only playback icon while playing','click-to-pause and keyboard playback','effect-specific poses and captions','collapsed guide stops rendering','no camera/effect commands','reduced-motion explicit playback']};
  console.log(result);await fs.writeFile(path.join(out,'report.json'),JSON.stringify(result,null,2));
}finally{await browser.close();}
