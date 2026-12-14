import {build} from 'esbuild';
import {chromium} from 'playwright';
import fs from 'node:fs/promises';
import http from 'node:http';
import path from 'node:path';
const root=path.resolve('artifacts/probe'); await fs.mkdir(root,{recursive:true});
await build({entryPoints:['src/ai.js'],bundle:true,format:'esm',outfile:path.join(root,'ai.js')});
await fs.cp('node_modules/onnxruntime-web/dist',path.join(root,'vendor'),{recursive:true});
await fs.mkdir(path.join(root,'models'),{recursive:true});
await fs.copyFile('../local_app/models/rtmdet-ins_tiny_640x640_top20.onnx',path.join(root,'models/person.onnx'));
await fs.writeFile(path.join(root,'index.html'),'<html><body>Local model probe</body></html>');
const server=http.createServer(async(req,res)=>{try{const file=path.join(root,new URL(req.url,'http://localhost').pathname);res.setHeader('Content-Type',file.endsWith('.wasm')?'application/wasm':file.endsWith('.js')||file.endsWith('.mjs')?'text/javascript':file.endsWith('.html')?'text/html':'application/octet-stream');res.end(await fs.readFile(file));}catch{res.writeHead(404);res.end();}}).listen(0,'127.0.0.1');await new Promise(r=>server.once('listening',r));
const browser=await chromium.launch({headless:true,channel:'chromium',args:['--enable-unsafe-webgpu']});const page=await browser.newPage();
page.on('console',msg=>console.log(msg.type(),msg.text())); page.on('pageerror',e=>console.log('PAGEERROR',String(e)));
try{
 await page.goto(`http://127.0.0.1:${server.address().port}/index.html`);
 console.log(await page.evaluate(async()=>{const {PersonDetector}=await import('./ai.js');const d=new PersonDetector();const start=performance.now();await d.load('./');const loaded=performance.now()-start;const c=new OffscreenCanvas(640,360);c.getContext('2d').fillRect(0,0,640,360);const times=[];for(let i=0;i<3;i++){const t=performance.now();var result=await d.detect(c,640,360);times.push(performance.now()-t);}await d.close();return {loaded,times,people:result.people.length};}));
}finally{await browser.close();server.close();}
