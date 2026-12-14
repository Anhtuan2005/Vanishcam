import {build} from 'esbuild';
import fs from 'node:fs/promises';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {execFileSync} from 'node:child_process';
import {deflateSync} from 'node:zlib';
const root = path.resolve(import.meta.dirname, '..');
const testing = process.argv.includes('--test');
const out = path.join(root, testing ? '.test-build' : 'dist');
const manifest = JSON.parse(await fs.readFile(path.join(root, 'manifest.json'), 'utf8'));
if (path.dirname(out) !== root) throw new Error('Unsafe output path');
await fs.rm(out, {recursive: true, force: true}); await fs.mkdir(out, {recursive: true});
for (const entry of ['main', 'content', 'engine', 'worker', 'popup']) {
  await build({entryPoints: [path.join(root, `src/${entry}.js`)], bundle: true, format: ['main','content'].includes(entry) ? 'iife' : 'esm',
    outfile: path.join(out, `${entry}.js`), target: 'chrome120', minify: !testing, legalComments: 'linked',
    define: {EXTENSION_VERSION:JSON.stringify(manifest.version), ALLOWED_ORIGINS: JSON.stringify(testing ? ['https://meet.google.com', 'http://127.0.0.1:8765'] : ['https://meet.google.com'])},
    plugins: testing ? [{name:'test-detector', setup(b) { b.onResolve({filter: /^\.\/ai\.js$/}, () => ({path: path.join(root, 'tests/fake-ai.js')})); }}] : []});
}
for (const file of ['popup.html', 'popup.css', 'preview.css', 'gesture-guide.css', 'engine.html']) await fs.copyFile(path.join(root, 'src', file), path.join(out, file));
if (testing) {
  manifest.name += ' TEST ONLY';
  manifest.host_permissions.push('http://127.0.0.1/*');
  for (const script of manifest.content_scripts) script.matches.push('http://127.0.0.1/*');
  manifest.web_accessible_resources[0].matches.push('http://127.0.0.1/*');
}
await fs.writeFile(path.join(out, 'manifest.json'), JSON.stringify(manifest, null, 2));
await fs.mkdir(path.join(out, 'vendor'), {recursive: true});
for (const file of ['ort-wasm-simd-threaded.asyncify.mjs', 'ort-wasm-simd-threaded.asyncify.wasm'])
  await fs.copyFile(path.join(root, 'node_modules/onnxruntime-web/dist', file), path.join(out, 'vendor', file));
await fs.mkdir(path.join(out, 'models'), {recursive: true});
const model = await fs.readFile(path.join(root, '../local_app/models/rtmdet-ins_tiny_640x640_top20.onnx'));
if (createHash('sha256').update(model).digest('hex') !== 'f89c40402f182268861b354425a3321b9e2cdcf377b7e400c9d1774724885e33') throw new Error('Unexpected model checksum');
await fs.writeFile(path.join(out, 'models/person.onnx'), model);
await fs.mkdir(path.join(out, 'licenses'), {recursive: true});
for (const file of ['RTMDet-LICENSE.txt', 'RTMDet-NOTICE.md']) await fs.copyFile(path.join(root, '../local_app/models', file), path.join(out, 'licenses', file));
await fs.cp(path.join(root, 'licenses'), path.join(out, 'licenses'), {recursive:true});
// Small code-drawn PNG icons, with no image assets or network dependencies.
function crc32(buffer) { let n = 0xffffffff; for (const b of buffer) { n ^= b; for (let i=0;i<8;i++) n = (n>>>1) ^ (0xedb88320 & -(n&1)); } return (n^0xffffffff)>>>0; }
function chunk(name, data) { const type=Buffer.from(name), len=Buffer.alloc(4), crc=Buffer.alloc(4); len.writeUInt32BE(data.length); crc.writeUInt32BE(crc32(Buffer.concat([type,data]))); return Buffer.concat([len,type,data,crc]); }
await fs.mkdir(path.join(out, 'icons'), {recursive: true});
for (const size of [16,32,48,128]) {
  const raw=Buffer.alloc((size*4+1)*size), header=Buffer.alloc(13); header.writeUInt32BE(size,0); header.writeUInt32BE(size,4); header[8]=8;header[9]=6;
  for(let y=0;y<size;y++) for(let x=0;x<size;x++) {
    const u=x/size,v=y/size,p=y*(size*4+1)+1+x*4;
    const stroke=v>.23&&v<.78&&(Math.abs(u-(.26+(v-.23)*.44))<.045||Math.abs(u-(.74-(v-.23)*.44))<.045);
    raw.set(stroke?[243,242,238,255]:[39,104,90,255],p);
  }
  await fs.writeFile(path.join(out,`icons/${size}.png`),Buffer.concat([Buffer.from([137,80,78,71,13,10,26,10]),chunk('IHDR',header),chunk('IDAT',deflateSync(raw)),chunk('IEND',Buffer.alloc(0))]));
}
for (const file of ['README.md', 'PRIVACY.md', 'VALIDATION.md']) {
  try { await fs.copyFile(path.join(root, file), path.join(out, file)); } catch (error) { if (error.code !== 'ENOENT') throw error; }
}
if (process.argv.includes('--zip')) {
  if (testing) throw new Error('Test build must never be packaged');
  const zip=path.join(root,`artifacts/VanishCam-Meet-${manifest.version}.zip`); await fs.mkdir(path.dirname(zip),{recursive:true});
  execFileSync('powershell.exe',['-NoProfile','-NonInteractive','-Command', `Compress-Archive -Path '${out.replaceAll("'","''")}\\*' -DestinationPath '${zip.replaceAll("'","''")}' -Force`]);
  console.log(`Packaged ${zip}`);
}
console.log(`Built ${out}`);
