import {chromium} from 'playwright';
import fs from 'node:fs/promises';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import {spawn} from 'node:child_process';
import assert from 'node:assert/strict';
const root=path.resolve(import.meta.dirname,'..');
const out=path.join(root,'artifacts/gesture-minimal-2026-11-05');
await fs.mkdir(out,{recursive:true});
const browser=await chromium.launch({channel:'chromium',headless:true});
let ffmpeg;
try {
  const page=await browser.newPage({viewport:{width:1140,height:440},deviceScaleFactor:2}),errors=[];
  page.on('pageerror',error=>errors.push(String(error)));
  await page.goto(pathToFileURL(path.join(root,'design/gesture-minimal/index.html')).href);
  await page.waitForFunction(()=>window.GestureConcepts&&window.pauseDemo);
  const before=await page.locator('svg').first().innerHTML();
  await page.waitForTimeout(650);
  assert.notEqual(await page.locator('svg').first().innerHTML(),before,'Actual hand shapes change while playing');
  await page.evaluate(()=>{pauseDemo();document.body.classList.add('export','still');renderAt(4,'naruto');});
  await page.screenshot({path:path.join(out,'three-options.png')});
  for (const [mode,seconds] of [['naruto',.8],['naruto',2.25],['naruto',4],['naruto',5.8],['teleport',3.4]]) {
    await page.evaluate(({mode,seconds})=>renderAt(seconds,mode),{mode,seconds});
    await page.screenshot({path:path.join(out,`${mode}-${seconds}.png`)});
  }
  assert.deepEqual(errors,[]);
  if(!process.argv.includes('--stills')) {
    const file=path.join(out,'naruto-teleport-minimal.mp4');
    ffmpeg=spawn('ffmpeg',['-hide_banner','-loglevel','error','-y','-f','image2pipe','-vcodec','mjpeg','-framerate','60','-i','pipe:0','-an','-vf','scale=1140:440:flags=lanczos','-c:v','libx264','-preset','fast','-crf','18','-pix_fmt','yuv420p','-movflags','+faststart',file],{stdio:['pipe','ignore','pipe'],windowsHide:true});
    let stderr='';ffmpeg.stderr.on('data',data=>stderr+=data);
    const done=new Promise((resolve,reject)=>{ffmpeg.on('error',reject);ffmpeg.on('exit',code=>code===0?resolve():reject(new Error(stderr)));});
    await page.evaluate(()=>document.body.classList.remove('still'));
    for(const [mode,seconds] of [['naruto',6.4],['teleport',5.6]])for(let n=0;n<Math.round(seconds*60);n++) {
      await page.evaluate(({mode,seconds})=>renderAt(seconds,mode),{mode,seconds:n/60});
      const bytes=await page.screenshot({type:'jpeg',quality:94});
      if(!ffmpeg.stdin.write(bytes))await new Promise(resolve=>ffmpeg.stdin.once('drain',resolve));
    }
    ffmpeg.stdin.end();await done;console.log(file);
  }
  console.log(`Review images: ${out}`);
}finally{await browser.close();if(ffmpeg&&ffmpeg.exitCode===null)ffmpeg.kill();}
