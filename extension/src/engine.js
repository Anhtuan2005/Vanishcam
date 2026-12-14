// Extension-origin iframe: the packaged worker can use WASM under extension
// CSP without asking Meet to allow scripts, eval or workers from a remote host.
import {validCommand} from './commands.js';
let worker, port, ready = false;
const live = new Set();
window.addEventListener('message', event => {
  if (event.source !== parent || !ALLOWED_ORIGINS.includes(event.origin) || event.data?.type !== 'vanishcam:engine' || !event.ports[0] || port) return;
  port = event.ports[0];
  worker = new Worker(new URL('./worker.js', import.meta.url), {type: 'module'});
  worker.onmessage = ({data}) => {
    if (data.type === 'ready') ready = true;
    if (data.id && !live.has(data.id)) { data.bitmap?.close(); return; }
    port.postMessage(data, data.bitmap ? [data.bitmap] : []);
  };
  worker.onerror = () => port.postMessage({type: 'error', message: 'Không khởi động được AI. Tải lại trang Meet để thử lại.'});
  port.onmessage = ({data}) => {
    if (!data || typeof data.id !== 'string' || data.id.length > 64) { data?.bitmap?.close(); return; }
    if (data.type === 'start') {
      if (live.size < 4) { live.add(data.id); if (ready) port.postMessage({type: 'ready'}); }
    } else if (data.type === 'stop') { live.delete(data.id); worker.postMessage(data); }
    else if (live.has(data.id) && data.type === 'command' && validCommand(data)) worker.postMessage(data);
    else if (live.has(data.id) && data.type === 'frame' && data.bitmap instanceof ImageBitmap && data.w >= 16 && data.h >= 16 && data.w <= 640 && data.h <= 640) worker.postMessage(data, [data.bitmap]);
    else data.bitmap?.close();
  };
  worker.postMessage({type: 'init', base: new URL('.', location.href).href});
});
window.addEventListener('pagehide', () => { worker?.terminate(); port?.close(); });
