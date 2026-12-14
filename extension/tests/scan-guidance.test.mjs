import test from 'node:test';
import assert from 'node:assert/strict';
import {VanishSession} from '../src/core.js';
import {followScan} from './scan-fixture.mjs';

for(const width of [80,120,140])test(`following the scan guide completes for a ${width}-pixel person`,()=>{
  const result=followScan(VanishSession,{width});
  assert.equal(result.status.ready,true,`stuck after ${result.elapsed} ms at ${result.status.progress}%: ${JSON.stringify(result.status.guide)}`);
  assert.ok(result.elapsed<9000,'normal in-frame guided sweep should not loop indefinitely');
  // Completing sooner must not turn the subject's red clothing into room.
  for(let i=0;i<result.session.scan.known.length;i++)if(result.session.scan.known[i])
    assert.equal(result.session.scan.pixels[i*4],40);
});
