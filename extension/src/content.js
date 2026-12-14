import {validCommand} from './commands.js';
const MARK = 'vanishcam:v1';
let latest = {connected: false}, frame, attached = false;
const engineURL = chrome.runtime.getURL('engine.html');
const viewers = new Map();
let control, controlReady=false;
const pendingCommands=new Map();
function connectControl() {
  control?.close();controlReady=false;
  const channel=new MessageChannel();control=channel.port1;
  control.onmessage=({data})=>{
    if (data.type==='control-ready') {controlReady=data.version===EXTENSION_VERSION;return;}
    if (data.type!=='command-result') return;
    const pending=pendingCommands.get(data.requestId);
    if (!pending) return;
    clearTimeout(pending.timeout);pendingCommands.delete(data.requestId);
    pending.respond({ok:!!data.ok,code:data.code,status:data.status});
  };
  window.postMessage({mark:MARK,type:'control-connect'},location.origin,[channel.port2]);
}
const snapshot = () => ({...latest, bridgeVersion:EXTENSION_VERSION});
function post(type, extra = {}) { window.postMessage({mark:MARK, type, ...extra}, location.origin); }
function releasePreview() {
  if (![...viewers.values()].some(pending => pending)) post('preview-ack');
}
function sendToViewer(port, message) {
  try { port.postMessage(message); }
  catch {
    viewers.delete(port); releasePreview();
    if (!viewers.size) post('preview-subscribe', {active:false});
  }
}
chrome.runtime.onConnect.addListener(port => {
  if (port.name !== 'vanishcam:live') return;
  const first = viewers.size === 0;
  viewers.set(port, false);
  sendToViewer(port, {type:'status', status:snapshot()});
  if (first) post('preview-subscribe', {active:true});
  port.onMessage.addListener(message => {
    if (message?.type === 'frame-ack') { viewers.set(port, false); releasePreview(); }
  });
  port.onDisconnect.addListener(() => {
    viewers.delete(port); releasePreview();
    if (!viewers.size) post('preview-subscribe', {active:false});
  });
});
function attach() {
  if (attached || !document.documentElement) return;
  attached = true;
  frame = document.createElement('iframe');
  frame.src = engineURL;
  frame.setAttribute('aria-hidden', 'true');
  frame.style.cssText = 'position:fixed;width:1px;height:1px;border:0;opacity:0;pointer-events:none;left:-10px;top:-10px;';
  frame.onload = () => window.postMessage({mark: MARK, type: 'engine-url', url: engineURL}, location.origin);
  document.documentElement.append(frame);
}
window.addEventListener('message', event => {
  if (event.source !== window || event.origin !== location.origin || event.data?.mark !== MARK) return;
  const {type} = event.data;
  if (type === 'need-engine') attach();
  if (type === 'release-engine') { frame?.remove(); frame = null; attached = false; }
  if (type === 'connect' && event.ports[0] && frame?.contentWindow) {
    frame.contentWindow.postMessage({type: 'vanishcam:engine'}, new URL(engineURL).origin, [event.ports[0]]);
  }
  if (type === 'status' && event.data.status && typeof event.data.status === 'object') {
    latest = event.data.status;
    for (const port of viewers.keys()) sendToViewer(port, {type:'status', status:snapshot()});
  }
  if (type === 'preview-frame' && typeof event.data.preview === 'string') {
    for (const port of viewers.keys()) {
      viewers.set(port, true);
      sendToViewer(port, {type:'frame', preview:event.data.preview, sequence:event.data.sequence});
    }
    if (!viewers.size) { releasePreview(); post('preview-subscribe', {active:false}); }
  }
});
chrome.runtime.onMessage.addListener((message, _sender, respond) => {
  if (message?.type === 'vanishcam:status') {
    post('status-request'); respond(snapshot()); return;
  }
  if (message?.type === 'vanishcam:command' && validCommand(message)) {
    if (!controlReady) {connectControl();respond({ok:false,code:'bridge_unavailable'});return;}
    const requestId=crypto.randomUUID();
    const timeout=setTimeout(()=>{
      if (!pendingCommands.delete(requestId)) return;
      respond({ok:false,code:'timeout'});
    },5000);
    pendingCommands.set(requestId,{respond,timeout});
    try {control.postMessage({type:'command',requestId,action:message.action,selection:message.selection});}
    catch {clearTimeout(timeout);pendingCommands.delete(requestId);controlReady=false;respond({ok:false,code:'bridge_unavailable'});}
    return true;
  }
});
document.addEventListener('DOMContentLoaded', () => {
  // A camera request can arrive before documentElement exists.
  window.postMessage({mark: MARK, type: 'content-ready'}, location.origin);
  if (!controlReady) connectControl();
});
connectControl();
post('status-request');
