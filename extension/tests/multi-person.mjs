import {chromium} from 'playwright';
import fs from 'node:fs/promises';
import path from 'node:path';
import http from 'node:http';
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
const root=path.resolve(import.meta.dirname,'..'),artifacts=path.join(root,'artifacts/multi-person');
await fs.mkdir(artifacts,{recursive:true});
execFileSync(process.execPath,[path.join(root,'scripts/build.mjs'),'--test'],{cwd:root,stdio:'inherit'});
const w=320,h=180,camera=path.join(artifacts,'scene.y4m');
const file=await fs.open(camera,'w');await file.write(`YUV4MPEG2 W${w} H${h} F30:1 Ip A1:1 C420jpeg\n`);
function yuv(r,g,b){return [Math.round(16+.257*r+.504*g+.098*b),Math.round(128-.148*r-.291*g+.439*b),Math.round(128+.439*r-.368*g-.071*b)];}
const room=yuv(40,100,140),body=yuv(220,30,30),bystander=yuv(30,220,30);
for(let frame=0;frame<1080;frame++){
  const left=frame<240?120:frame<270?Math.round(120*(270-frame)/30):frame<330?0:frame<390?Math.round(240*(frame-330)/60):frame<450?240:frame<480?Math.round(120+120*(480-frame)/30):120;
  const present=frame<780||frame>=870,greenX=12+Math.round(16*Math.sin(frame/30));
  const buffer=Buffer.alloc(w*h*1.5);
  for(let y=0;y<h;y++)for(let x=0;x<w;x++){
    const color=y>=4&&y<22&&x>=greenX&&x<greenX+40?bystander:present&&x>=left&&x<left+80&&y>=40?body:room;
    buffer[y*w+x]=color[0];
    if(x%2===0&&y%2===0){const p=(y/2)*(w/2)+x/2;buffer[w*h+p]=color[1];buffer[w*h*1.25+p]=color[2];}
  }
  await file.write('FRAME\n');await file.write(buffer);
}await file.close();
const server=http.createServer(async(req,res)=>{try{
  const name=new URL(req.url,'http://localhost').pathname;
  if(!['/fixture.html','/fixture.js'].includes(name)){res.writeHead(404);return res.end();}
  res.setHeader('Content-Type',name.endsWith('.js')?'text/javascript':'text/html');
  res.setHeader('Content-Security-Policy',"default-src 'self'; script-src 'self'; object-src 'none'; frame-src 'self' chrome-extension:; media-src 'self' blob:");
  res.end(await fs.readFile(path.join(root,'tests',name.slice(1))));
}catch{res.writeHead(500);res.end();}}).listen(8765,'127.0.0.1');await new Promise(r=>server.once('listening',r));
const profile=await fs.mkdtemp(path.join(artifacts,'profile-')),extension=path.join(root,'.test-build');
const context=await chromium.launchPersistentContext(profile,{channel:'chromium',headless:true,args:[
  `--disable-extensions-except=${extension}`,`--load-extension=${extension}`,'--use-fake-device-for-media-stream',
  '--use-fake-ui-for-media-stream',`--use-file-for-fake-video-capture=${camera}`]});
const page=await context.newPage(),errors=[];page.on('pageerror',e=>errors.push(String(e)));
try{
  await page.goto('http://127.0.0.1:8765/fixture.html');await page.evaluate(()=>start());
  await page.waitForFunction(()=>vanishStatus.reason==='select');
  const initial=await page.evaluate(()=>vanishStatus);assert.equal(initial.canScan,false);
  const target=initial.candidates.reduce((a,b)=>(a.box[2]-a.box[0])*(a.box[3]-a.box[1])>(b.box[2]-b.box[0])*(b.box[3]-b.box[1])?a:b);
  const engine=page.frames().find(f=>f.url().includes('/engine.html'));assert.ok(engine);
  const popup=await context.newPage();await page.bringToFront();await popup.goto(`chrome-extension://${new URL(engine.url()).host}/popup.html`);
  popup.on('pageerror',e=>errors.push(String(e)));
  await popup.waitForFunction(()=>document.querySelectorAll('.person-choice').length===2);
  assert.equal(await popup.getByRole('button',{name:'Quét nền phòng',exact:true}).isEnabled(),false);
  await popup.locator('body').screenshot({path:path.join(artifacts,'choose.png')});
  // Select using the real popup button and all four message boundaries.
  const choose=popup.getByRole('button',{name:`Chọn Người ${target.id}`,exact:true});
  assert.equal(await choose.isVisible(),true,'conventional button is visible below preview');
  await choose.click();
  await page.waitForFunction(id=>vanishStatus.canScan&&vanishStatus.selectedId===id,target.id);
  await popup.getByRole('button',{name:'Quét nền phòng',exact:true}).click();
  await page.waitForFunction(()=>vanishStatus.scanning);
  await popup.locator('body').screenshot({path:path.join(artifacts,'scan.png')});
  await page.waitForFunction(()=>vanishStatus.ready,null,{timeout:22000});
  await page.waitForFunction(()=>{
    const target=vanishStatus.candidates.find(p=>p.id===vanishStatus.selectedId);
    const centred=target&&Math.abs(target.box[0]-.375)<.008;
    if(!centred)window.centredSince=0;
    else window.centredSince ||= performance.now();
    return centred&&performance.now()-window.centredSince>650;
  });
  assert.equal(await page.evaluate(()=>vanishStatus.selectedId),target.id,'motion and order changes keep the lock');
  await popup.getByRole('button',{name:'Biến mất',exact:true}).click();
  await page.waitForFunction(()=>vanishStatus.mode==='hidden');await page.waitForTimeout(300);
  assert.equal(await popup.locator('.person-choice').count(),0,'retargeting requires explicit reveal');
  const bodyPixel=await page.evaluate(()=>pixel('remote',160,90));
  assert.ok(bodyPixel[0]<80&&bodyPixel[2]>100,`only selected person replaced by measured room: ${bodyPixel}`);
  // Sample at the bystander's detected centre in the actual received stream.
  const green=await page.evaluate(()=>{
    const p=vanishStatus.candidates.find(p=>p.id!==vanishStatus.selectedId),b=p.box;
    return pixel('remote',Math.round((b[0]+b[2])*160),Math.round((b[1]+b[3])*90));
  });
  assert.ok(green[1]>150&&green[0]<80,`bystander stays live: ${green}`);
  const roomPixel=await page.evaluate(()=>pixel('remote',270,10));assert.ok(roomPixel[2]>100&&roomPixel[0]<80,'UI labels never enter RTC video');
  await popup.locator('body').screenshot({path:path.join(artifacts,'hidden.png')});
  await page.waitForFunction(()=>vanishStatus.reason==='target_lost',null,{timeout:15000});
  assert.equal(await page.evaluate(()=>vanishStatus.selectedId),target.id);
  await page.waitForFunction(()=>vanishStatus.people===2&&vanishStatus.reason==='target_lost',null,{timeout:7000});
  assert.equal(await page.evaluate(()=>vanishStatus.hidden),true,'return after long loss does not release the output latch');
  await popup.getByRole('button',{name:'Hiện lại ngay',exact:true}).click();
  await page.waitForFunction(()=>!vanishStatus.hidden);
  await popup.waitForFunction(()=>document.querySelectorAll('.person-choice').length===2);
  const next=await page.evaluate(()=>vanishStatus.candidates.reduce((a,b)=>(a.box[2]-a.box[0])>(b.box[2]-b.box[0])?a:b));
  const choice=popup.getByRole('button',{name:`Chọn Người ${next.id}`,exact:true});
  await choice.focus();await popup.keyboard.press('Enter');
  await page.waitForFunction(()=>vanishStatus.canScan);
  assert.equal(await page.evaluate(()=>vanishStatus.ready),false,'explicit reselection clears previous scan');
  assert.deepEqual(errors,[]);
  const report={passed:true,checks:['explicit popup selection reaches worker','detector reordering and lateral movement preserve target','crowded room scan completes','received RTC erases only selected body','moving bystander stays visible','controls stay out of outgoing video','long target loss holds output without switching','keyboard reselection clears old background'],realMeetCallTested:false};
  await fs.writeFile(path.join(artifacts,'report.json'),JSON.stringify(report,null,2));console.log(report);
}catch(error){console.log('LAST STATE',await page.evaluate(()=>vanishStatus).catch(()=>null));throw error;}
finally{await context.close();server.close();}
