// Offline QA/export of the same procedural animation used by the popup.
import {chromium} from 'playwright';
import {gestureFrame,GESTURE_GUIDES} from '../src/gesture-motion.js';
import fs from 'node:fs/promises';
import path from 'node:path';
import {spawn} from 'node:child_process';
const version=JSON.parse(await fs.readFile(new URL('../manifest.json',import.meta.url),'utf8')).version;
const out=path.resolve(import.meta.dirname,`../artifacts/gesture-guide-${version}`);await fs.mkdir(out,{recursive:true});
const browser=await chromium.launch({channel:'chromium',headless:true});
const page=await browser.newPage({viewport:{width:660,height:480},deviceScaleFactor:2});
const modes=process.argv.includes('--spider')?['spider']:['naruto','teleport'];
const file=path.join(out,`${modes.join('-')}-guide.mp4`);
const ffmpeg=spawn('ffmpeg',['-hide_banner','-loglevel','error','-y','-f','image2pipe','-vcodec','mjpeg','-framerate','60','-i','pipe:0','-an','-vf','scale=660:480:flags=lanczos','-c:v','libx264','-preset','fast','-pix_fmt','yuv420p','-movflags','+faststart',file],{stdio:['pipe','ignore','pipe'],windowsHide:true});
let errorText='';ffmpeg.stderr.on('data',data=>errorText+=data);
const done=new Promise((resolve,reject)=>{ffmpeg.on('error',reject);ffmpeg.on('exit',code=>code===0?resolve():reject(new Error(errorText)));});
try {
  await page.setContent('<style>body{margin:0;background:#f3f2ee;color:#232b28;font:17px "Segoe UI",sans-serif}header{padding:12px 20px;font-weight:600}svg{display:block;width:100%;height:360px;background:oklch(0.985 0.004 120)}p{margin:12px 20px;font-size:15px}small{float:right;font-weight:400;color:#65716b}</style><header>VanishCam · <span id="mode"></span><small>Hướng dẫn cử chỉ</small></header><svg viewBox="0 0 360 240" xmlns="http://www.w3.org/2000/svg"></svg><p></p>');
  for(const mode of modes) {
    for(let n=0;n<Math.round(GESTURE_GUIDES[mode].duration*60);n++) {
      const frame=gestureFrame(mode,n/60);
      await page.evaluate(({frame,name})=>{
        document.querySelector('svg').innerHTML=frame.svg;document.querySelector('#mode').textContent=name;
        document.querySelector('p').textContent=`${frame.phase+1} · ${frame.step}`;
      },{frame,name:GESTURE_GUIDES[mode].name});
      const png=await page.screenshot({type:'jpeg',quality:94});
      if(!ffmpeg.stdin.write(png))await new Promise(resolve=>ffmpeg.stdin.once('drain',resolve));
    }
  }
  ffmpeg.stdin.end();await done;console.log(file);
}finally{await browser.close();if(ffmpeg.exitCode===null)ffmpeg.kill();}
