// Runs in Meet's MAIN world before page scripts. Only video tracks returned by
// getUserMedia are replaced; microphone tracks keep their original identity.
import {validCommand} from './commands.js';
(() => {
  const media = navigator.mediaDevices;
  if (!media?.getUserMedia || globalThis.__vanishcamInstalled) return;
  Object.defineProperty(globalThis, '__vanishcamInstalled', {value: true});
  const MARK = 'vanishcam:v1', nativeGet = media.getUserMedia.bind(media);
  const trackProto = MediaStreamTrack.prototype, streamProto = MediaStream.prototype;
  const nativeStop = trackProto.stop, nativeClone = trackProto.clone;
  const nativeSettings = trackProto.getSettings, nativeConstraints = trackProto.getConstraints;
  const nativeCapabilities = trackProto.getCapabilities;
  const nativeApply = trackProto.applyConstraints, nativeStreamClone = streamProto.clone;
  const owned = new WeakMap(), sessions = new Map();
  let port, control, ready = false, selected, serial = 0;
  const pendingCommands = new Map();
  let previewActive = false, previewBusy = false;
  const previewCanvas = document.createElement('canvas');
  const previewCtx = previewCanvas.getContext('2d');

  function post(type, extra = {}) { window.postMessage({mark: MARK, type, ...extra}, location.origin); }
  function reply(data, result, destination=control) {
    if (!data.requestId || !destination) return;
    try { destination.postMessage({type:'command-result',requestId:data.requestId,...result}); } catch { /* popup bridge closed */ }
  }
  function handleCommand(data, destination) {
    if (!validCommand(data)) return reply(data,{ok:false,code:'invalid_command'},destination);
    const s=selected;
    if (!s) return reply(data,{ok:false,code:'no_camera'},destination);
    if (data.action==='select') {
      if (s.hold) return reply(data,{ok:false,code:'hidden'},destination);
      if (data.selection.epoch!==s.status.selectionEpoch) return reply(data,{ok:false,code:'camera_changed'},destination);
    }
    if (data.action==='reveal') {
      s.hold=false;s.failed=false;
      publish(s,{hidden:false,mode:'visible',reason:'',error:''});
    }
    if (!port || !ready) return reply(data,{ok:data.action==='reveal',code:'not_ready'},destination);
    if (data.action==='hide') {
      if (!s.status.canHide) return reply(data,{ok:false,code:'not_ready'},destination);
      s.hold=true;publish(s,{hidden:true,mode:'hiding',canHide:false,canScan:false});
    }
    if (data.requestId && destination) {
      const timeout=setTimeout(()=>{
        const pending=pendingCommands.get(data.requestId);
        if (!pending) return;
        pendingCommands.delete(data.requestId);
        reply(data,{ok:false,code:'timeout'},pending.destination);
      },4500);
      pendingCommands.set(data.requestId,{destination,timeout});
    }
    port.postMessage({type:'command',id:s.id,action:data.action,selection:data.selection,requestId:data.requestId});
  }
  function publish(s, extra = {}) {
    if (!s || s.closed) return;
    s.status = {...s.status, ...extra, connected: true, pageVersion: EXTENSION_VERSION};
    if (s === selected) post('status', {status: s.status});
  }
  function sendPreview(s, force = false) {
    if (!previewActive || previewBusy || !s || s.closed || s !== selected) return;
    const now = performance.now();
    if (!force && now - (s.previewAt || 0) < 31) return;
    s.previewAt = now;
    const h = Math.round(320 * s.canvas.height / s.canvas.width);
    if (previewCanvas.width !== 320 || previewCanvas.height !== h) { previewCanvas.width = 320; previewCanvas.height = h; }
    previewCtx.drawImage(s.canvas, 0, 0, 320, h);
    previewBusy = true;
    // One image in flight; the popup acknowledges only after decoding it.
    // Status updates never carry/re-encode video frames.
    post('preview-frame', {preview: previewCanvas.toDataURL('image/jpeg', .7), sequence: s.frameSequence});
  }
  function rendered(s) { s.frameSequence++; s.videoFrames++; sendPreview(s); }
  function cleanup(s) {
    if (s.closed) return;
    s.closed = true; clearInterval(s.monitor);
    s.reader?.cancel().catch(() => {}); s.video?.pause();
    if (s.video) s.video.srcObject = null;
    nativeStop.call(s.source); port?.postMessage({type: 'stop', id: s.id});
    sessions.delete(s.id);
    if (selected === s) {
      selected = [...sessions.values()].at(-1);
      if (selected) publish(selected);
      else {
        post('status', {status: {connected: false, pageVersion: EXTENSION_VERSION}});
        port?.close(); port = null; ready = false;
        post('release-engine');
      }
    }
  }
  function own(track, s) {
    owned.set(track, s); s.tracks.add(track);
    track.addEventListener('ended', () => { s.tracks.delete(track); if (!s.tracks.size) cleanup(s); }, {once: true});
    return track;
  }
  trackProto.stop = function () {
    const s = owned.get(this); const result = nativeStop.call(this);
    if (s) { s.tracks.delete(this); if (!s.tracks.size) cleanup(s); }
    return result;
  };
  trackProto.clone = function () { const track = nativeClone.call(this), s = owned.get(this); return s ? own(track, s) : track; };
  streamProto.clone = function () {
    const cloned = nativeStreamClone.call(this);
    const originals = this.getTracks(), copies = cloned.getTracks();
    originals.forEach((track, i) => { const s = owned.get(track); if (s) own(copies[i], s); });
    return cloned;
  };
  trackProto.getSettings = function () {
    const s = owned.get(this), actual = nativeSettings.call(this);
    return s ? {...actual, ...nativeSettings.call(s.source), width: s.canvas.width, height: s.canvas.height,
      frameRate: actual.frameRate, aspectRatio: s.canvas.width / s.canvas.height} : actual;
  };
  if (nativeCapabilities) trackProto.getCapabilities = function () { const s = owned.get(this); return nativeCapabilities.call(s ? s.source : this); };
  trackProto.getConstraints = function () { const s = owned.get(this); return nativeConstraints.call(s ? s.source : this); };
  trackProto.applyConstraints = function (constraints) { const s = owned.get(this); return nativeApply.call(s ? s.source : this, constraints); };

  window.addEventListener('message', event => {
    if (event.source !== window || event.origin !== location.origin || event.data?.mark !== MARK) return;
    const data = event.data;
    if (data.type==='control-connect' && event.ports[0]) {
      // Commands use their own MessagePort. Page-level message listeners and
      // unrelated camera streams cannot consume their acknowledgements.
      control?.close();control=event.ports[0];const connected=control;
      connected.onmessage=({data:command})=>{
        if (command?.type==='command' && typeof command.requestId==='string' && command.requestId.length<=80)
          handleCommand(command,connected);
      };
      connected.postMessage({type:'control-ready',version:EXTENSION_VERSION});
    }
    if (data.type === 'status-request') {
      if (selected) publish(selected);
      else post('status', {status:{connected:false, pageVersion:EXTENSION_VERSION}});
    }
    if (data.type === 'content-ready' && sessions.size && !port) post('need-engine');
    if (data.type === 'engine-url' && !port && sessions.size) {
      const channel = new MessageChannel(); port = channel.port1;
      port.onmessage = ({data: response}) => {
        if (response.type === 'ready') {
          ready = true;
          for (const s of sessions.values()) publish(s, {loading: false, backend: response.backend});
          return;
        }
        const s = sessions.get(response.id);
        if (response.type==='command-result') {
          const pending=pendingCommands.get(response.requestId);
          if (pending) {
            clearTimeout(pending.timeout);pendingCommands.delete(response.requestId);
            reply(response,{ok:!!response.ok,code:response.code,status:response.status},pending.destination);
          }
        }
        if (!s) {
          response.bitmap?.close();
          if (response.type === 'error') for (const current of sessions.values()) publish(current, {error: response.message, loading: false});
          return;
        }
        if (['result', 'error', 'skip'].includes(response.type)) s.busy = false;
        if (response.type === 'error') { s.failed = true; publish(s, {error: response.message, loading: false}); }
        if (response.status) {
          // Only an explicit Reveal command releases the raw video latch.
          publish(s, {...response.status, hidden: s.hold || response.status.hidden, loading: false});
        }
        if (response.bitmap) {
          if (s.hold && !response.hold) {
            s.canvas.width = response.bitmap.width; s.canvas.height = response.bitmap.height;
            s.ctx.drawImage(response.bitmap, 0, 0); s.track.requestFrame?.();
            rendered(s);
          }
          response.bitmap.close();
        }
      };
      window.postMessage({mark: MARK, type: 'connect'}, location.origin, [channel.port2]);
      for (const s of sessions.values()) port.postMessage({type: 'start', id: s.id});
    }
    if (data.type === 'preview-subscribe') {
      previewActive = data.active === true; previewBusy = false;
      if (previewActive) sendPreview(selected, true);
    }
    if (data.type === 'preview-ack') previewBusy = false;
    if (data.type==='command') handleCommand(data);
  });

  async function frame(s, input) {
    if (s.closed || !s.source.enabled) return;
    const iw = input.displayWidth || input.videoWidth || input.width;
    const ih = input.displayHeight || input.videoHeight || input.height;
    if (!iw || !ih) return;
    s.cameraFrames++;
    const scale = Math.min(1, 640 / iw, 640 / ih);
    const w = Math.max(16, Math.round(iw * scale)), h = Math.max(16, Math.round(ih * scale));
    if (!s.hold) {
      if (s.canvas.width !== w || s.canvas.height !== h) { s.canvas.width = w; s.canvas.height = h; }
      s.ctx.drawImage(input, 0, 0, w, h); s.track.requestFrame?.();
      rendered(s);
    }
    if (ready && port && !s.busy && !s.failed && (s.hold || performance.now() - s.lastSent > 95)) {
      s.busy = true; s.lastSent = performance.now();
      try {
        const bitmap = await createImageBitmap(input, {resizeWidth: w, resizeHeight: h});
        if (s.closed || !port) { bitmap.close(); s.busy = false; return; }
        port.postMessage({type: 'frame', id: s.id, w, h, bitmap}, [bitmap]);
      } catch { s.busy = false; publish(s, {error: 'Không đọc được khung hình camera.'}); }
    }
  }
  async function pump(s) {
    if (globalThis.MediaStreamTrackProcessor) {
      s.reader = new MediaStreamTrackProcessor({track: s.source}).readable.getReader();
      try {
        while (!s.closed) {
          const {done, value} = await s.reader.read(); if (done) break;
          try { await frame(s, value); } finally { value.close(); }
        }
      } catch { if (!s.closed) publish(s, {error: 'Camera đã ngắt. Tắt rồi bật lại camera trong Meet.'}); }
    } else {
      s.video = document.createElement('video'); s.video.muted = true; s.video.playsInline = true;
      s.video.srcObject = new MediaStream([s.source]); await s.video.play();
      const tick = async () => { if (s.closed) return; await frame(s, s.video); s.video.requestVideoFrameCallback(tick); };
      s.video.requestVideoFrameCallback(tick);
    }
  }
  media.getUserMedia = async function (constraints) {
    const original = await nativeGet(constraints);
    const source = original.getVideoTracks()[0];
    if (!source) return original;
    const canvas = document.createElement('canvas'), settings = source.getSettings();
    const scale = Math.min(1, 640 / (settings.width || 640), 640 / (settings.height || 360));
    canvas.width = Math.round((settings.width || 640) * scale); canvas.height = Math.round((settings.height || 360) * scale);
    const track = canvas.captureStream(30).getVideoTracks()[0];
    const s = {id: String(++serial), source, canvas, track, ctx: canvas.getContext('2d'), tracks: new Set(),
      closed: false, busy: false, hold: false, lastSent: -Infinity, frameSequence: 0,
      cameraFrames: 0, videoFrames: 0, rateAt: performance.now(), status: {loading: !ready, mode: 'visible', hidden: false}};
    own(track, s); sessions.set(s.id, s); selected = s;
    source.addEventListener('ended', () => {
      for (const output of s.tracks) {
        nativeStop.call(output); output.dispatchEvent(new Event('ended'));
      }
      cleanup(s);
    }, {once: true});
    s.monitor = setInterval(() => {
      for (const output of s.tracks) if (output.readyState === 'ended') s.tracks.delete(output);
      if (!s.tracks.size) cleanup(s);
      else s.source.enabled = [...s.tracks].some(t => t.enabled);
      const elapsed = performance.now() - s.rateAt;
      if (elapsed >= 1000) {
        publish(s, {cameraFps: Math.round(s.cameraFrames * 1000 / elapsed), videoFps: Math.round(s.videoFrames * 1000 / elapsed)});
        s.cameraFrames = 0; s.videoFrames = 0; s.rateAt = performance.now();
      }
    }, 200);
    publish(s); if (port) port.postMessage({type: 'start', id: s.id}); else post('need-engine');
    pump(s).catch(() => publish(s, {error: 'Không khởi động được luồng xử lý video.'}));
    return new MediaStream([track, ...original.getAudioTracks()]);
  };
  window.addEventListener('pagehide', () => { for (const s of sessions.values()) cleanup(s); });
})();
