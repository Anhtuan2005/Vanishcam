// Local diagnostic replay of a cropped popup-camera recording. No Meet account.
import {build} from 'esbuild';
import {chromium} from 'playwright';
import fs from 'node:fs/promises';
import http from 'node:http';
import path from 'node:path';
const root=path.resolve(import.meta.dirname,'..');
const framesDir=process.env.VANISHCAM_SCAN_FRAMES;
if(!framesDir)throw new Error('Set VANISHCAM_SCAN_FRAMES to JPEG frames extracted from a cropped camera video at 4 FPS.');
const out=path.resolve(root,'../.diagnostics/scan-15-percent');await fs.mkdir(out,{recursive:true});
const frames=(await fs.readdir(framesDir)).filter(name=>/^\d{4}\.jpg$/.test(name)).sort();
if(!frames.length)throw new Error('Extract the cropped video at 4 FPS into the diagnostic frames directory first.');
await build({entryPoints:[path.join(root,'src/ai.js')],bundle:true,format:'esm',outfile:path.join(out,'ai.mjs'),target:'chrome120'});
const routes=new Map([
 ['/ai.mjs',[path.join(out,'ai.mjs'),'text/javascript']],
 ['/core.js',[path.join(root,'src/core.js'),'text/javascript']],
 ['/tracker.js',[path.join(root,'src/tracker.js'),'text/javascript']],
 ['/models/person.onnx',[path.join(root,'dist/models/person.onnx'),'application/octet-stream']],
 ...['ort-wasm-simd-threaded.asyncify.mjs','ort-wasm-simd-threaded.asyncify.wasm'].map(name=>['/vendor/'+name,[path.join(root,'dist/vendor',name),name.endsWith('.mjs')?'text/javascript':'application/wasm']]),
 ...frames.map(name=>['/frames/'+name,[path.join(framesDir,name),'image/jpeg']])
]);
const server=http.createServer(async(req,res)=>{
 try {const name=new URL(req.url,'http://localhost').pathname;
  if(name==='/'){res.setHeader('Content-Type','text/html');res.end('<title>Local frame replay</title>');return;}
  const entry=routes.get(name);if(!entry){res.writeHead(404);res.end();return;}
  res.setHeader('Content-Type',entry[1]);res.end(await fs.readFile(entry[0]));
 }catch(error){res.writeHead(500);res.end(String(error));}
}).listen(0,'127.0.0.1');await new Promise(resolve=>server.once('listening',resolve));
const browser=await chromium.launch({channel:'chromium',headless:true});
try {
 const page=await browser.newPage();await page.goto(`http://127.0.0.1:${server.address().port}`);
 await page.exposeFunction('reportSample',row=>console.log(JSON.stringify(row)));
 const result=await page.evaluate(async(frames)=>{
  const {PersonDetector}=await import('/ai.mjs'),{VanishSession,dilate}=await import('/core.js');
  const w=410,h=230,canvas=new OffscreenCanvas(w,h),ctx=canvas.getContext('2d',{willReadFrequently:true});
  const detector=new PersonDetector();await detector.load(location.origin+'/');
  const core=new VanishSession(w,h),rows=[];let scanAt=null;
  for(let index=0;index<frames.length;index++) {
    const seconds=index/4;
    const bitmap=await createImageBitmap(await (await fetch('/frames/'+frames[index])).blob());
    ctx.drawImage(bitmap,0,0);const raw=ctx.getImageData(0,0,w,h).data;
    const start=performance.now(),detections=await detector.detect(bitmap,w,h);bitmap.close();
    const status=core.process(raw,{...detections,maxObservationGap:650},seconds*1000).status;
    if(scanAt===null&&status.canScan){core.command('scan',seconds*1000);scanAt=seconds;}
    if(scanAt===null&&status.reason==='select') {
      const p=core.tracker.current.reduce((a,b)=>a.area>b.area?a:b);
      core.command('select',seconds*1000,{trackId:p.id,epoch:core.tracker.epoch});
    }
    let missing=0,blocked=0;
    if(core.scan){const all=new Uint8Array(w*h);for(const p of detections.people)for(let i=0;i<all.length;i++)if(p.mask[i])all[i]=1;
      const exclusion=dilate(all,w,h,8);for(let i=0;i<all.length;i++)if(core.scan.required[i]&&!core.scan.known[i]){missing++;if(exclusion[i])blocked++;}}
    let fingerprint=0;for(let i=0;i<raw.length;i+=31)fingerprint=(Math.imul(fingerprint,31)+raw[i])|0;
    const row={seconds,fingerprint,progress:status.progress,reason:status.reason,stage:status.guide?.stage,waitingFor:status.guide?.waitingFor,people:detections.people.length,box:core.person?.box.map((v,i)=>v/(i%2?h:w)),missing,blocked,blockedFraction:missing?blocked/missing:0,latency:Math.round(performance.now()-start)};
    rows.push(row);if(seconds%5===0)await reportSample(row);
  }
  await detector.close();return {backend:detector.backend,scanAt,width:w,height:h,rows,recordingHasPopupOverlays:true};
 },frames);
 await fs.writeFile(path.join(out,'model-replay.json'),JSON.stringify(result,null,2));
 console.log(JSON.stringify({backend:result.backend,samples:result.rows.length,scanAt:result.scanAt,last:result.rows.at(-1)}));
}finally{await browser.close();server.close();}
