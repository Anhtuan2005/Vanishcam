// Isolated reproducible probe. Rewrites are in-memory only; source is untouched.
import fs from 'node:fs/promises';
import {followScan} from '../tests/scan-fixture.mjs';
const coreUrl=new URL('../src/core.js',import.meta.url);
const source=(await fs.readFile(coreUrl,'utf8')).replace("'./tracker.js'",JSON.stringify(new URL('../src/tracker.js',import.meta.url).href)).replace('targetX) < .025','targetX) < .14');
const probes=[
  ['baseline',source],
  ['narrow hold tolerance',source.replace('targetX) < .14','targetX) < .025')],
  ['extra observation dwell',source.replace('>= 2500','>= 5000')],
  ['longer gap tolerance',source.replace('Math.max(600, maxObservationGap)','Math.max(2500, maxObservationGap)')]
];
const report=[];
for(const [name,code] of probes) {
  const {VanishSession}=await import('data:text/javascript;base64,'+Buffer.from(code).toString('base64'));
  const result=followScan(VanishSession,{width:120,maxTime:30000});
  const row={probe:name,ready:result.status.ready,elapsed:result.elapsed,progress:result.status.progress,events:result.events};
  report.push(row);console.log(JSON.stringify({...row,events:undefined}));
}
const out=new URL('../artifacts/scan-diagnosis/',import.meta.url);await fs.mkdir(out,{recursive:true});
await fs.writeFile(new URL('baseline-probes.json',out),JSON.stringify(report,null,2));
