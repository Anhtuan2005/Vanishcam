import {PersonDetector} from './ai.js';
import {VanishSession} from './core.js';

const detector = new PersonDetector(), sessions = new Map();
let loaded, processing = false;
self.onmessage = async ({data}) => {
  const {type, id} = data;
  if (type === 'init') {
    loaded = detector.load(data.base);
    try { await loaded; self.postMessage({type: 'ready', backend: detector.backend}); }
    catch (error) { self.postMessage({type: 'error', message: String(error)}); }
  } else if (type === 'stop') {
    sessions.delete(id);
  } else if (type === 'command') {
    const s = sessions.get(id);
    const result = s ? s.core.command(data.action, performance.now(), data.selection) : {ok:false,code:'not_ready'};
    self.postMessage({type:'command-result',id,requestId:data.requestId,...result,status:s?.core.status()});
  } else if (type === 'frame') {
    if (processing) { data.bitmap.close(); self.postMessage({type: 'skip', id}); return; }
    processing = true;
    const started = performance.now();
    try {
      await loaded;
      const {bitmap, w, h} = data;
      let s = sessions.get(id);
      if (!s || s.w !== w || s.h !== h) {
        const wasHidden = s?.core.wantsHidden;
        const canvas = new OffscreenCanvas(w, h);
        s = {w, h, core: new VanishSession(w, h), canvas, ctx: canvas.getContext('2d', {willReadFrequently: true})};
        sessions.set(id, s);
        if (wasHidden) { s.core.wantsHidden = true; s.core.mode = 'paused'; s.core.reason = 'resized'; }
      }
      s.ctx.drawImage(bitmap, 0, 0, w, h);
      const raw = s.ctx.getImageData(0, 0, w, h);
      const detections = await detector.detect(bitmap, w, h);
      // Slow CPU fallback still requires four separate clean observations;
      // its own inference time must not reset the scan on every frame.
      detections.maxObservationGap = (performance.now() - started) * 2.5;
      const result = s.core.process(raw.data, detections, performance.now());
      const status = {...result.status, people: detections.people.length, backend: detector.backend,
        latency: Math.round(performance.now() - started)};
      if (result.hold) self.postMessage({type: 'result', id, status, hold: true});
      else {
        s.ctx.putImageData(new ImageData(result.rgba, w, h), 0, 0);
        const output = s.canvas.transferToImageBitmap();
        self.postMessage({type: 'result', id, status, bitmap: output}, [output]);
      }
    } catch (error) { self.postMessage({type: 'error', id, message: String(error)}); }
    finally { data.bitmap.close(); processing = false; }
  }
};
