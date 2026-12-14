import {setupGestureGuide} from './gesture-guide.js';
const $ = id => document.getElementById(id);
const scanArrow=document.createElementNS('http://www.w3.org/2000/svg','svg');
scanArrow.id='scan-direction';scanArrow.setAttribute('viewBox','0 0 100 100');
scanArrow.setAttribute('preserveAspectRatio','none');scanArrow.setAttribute('aria-hidden','true');scanArrow.style.display='none';
const scanArrowPath=document.createElementNS('http://www.w3.org/2000/svg','path');
scanArrow.append(scanArrowPath);$('frame-overlays').append(scanArrow);
let tab, current = {}, primaryAction = 'scan', secondaryAction = 'reveal';
let livePort, previewFrames = 0, previewSince = performance.now();
let refreshing = false, connectionGeneration = 0, retryAfter = 0;
const personButtons = new Map();
let pickerOpen = false, pickerEpoch, recommendedId;
let selecting=null, selectionError='';
const commandErrors={
  target_changed:'Người này vừa thay đổi hoặc ra khỏi hình. Chọn lại số đang hiển thị trên khung của bạn.',
  camera_changed:'Luồng camera vừa thay đổi. Chờ hình ổn định rồi chọn lại chính bạn.',
  hidden:'Bấm Hiện lại trước khi chọn người khác.',
  no_camera:'Camera đã ngắt. Bật lại camera trong Meet rồi chọn người.',
  not_ready:'AI chưa sẵn sàng. Chờ hình nhận diện xuất hiện rồi thử lại.',
  timeout:'AI chưa phản hồi lệnh chọn. Thử lại; nếu vẫn lỗi, tắt rồi bật camera trong Meet.',
  bridge_unavailable:'Chưa nối được phần điều khiển. Thử lại hoặc tải lại tab Meet.',
};
const version = chrome.runtime.getManifest().version;
function closePreview() {
  const previous = livePort; livePort = null;
  previous?.disconnect();
}
function acceptStatus(status) {
  if (!status || status.bridgeVersion !== version || status.pageVersion !== version) {
    closePreview(); render({connection:'needs_reload'}); return false;
  }
  render(status); return true;
}
function connectPreview() {
  if (livePort || !tab?.id) return;
  const port = chrome.tabs.connect(tab.id, {name:'vanishcam:live', frameId:0});
  livePort = port;
  port.onMessage.addListener(async message => {
    if (livePort !== port) return;
    if (message.type === 'status') acceptStatus(message.status);
    if (message.type === 'frame') {
      if (!current.connected) { port.postMessage({type:'frame-ack'}); return; }
      $('preview').src = message.preview;
      $('preview').hidden = false; $('empty').hidden = true; $('preview-label').hidden = false;
      try { await $('preview').decode(); previewFrames++; layoutOverlays(); }
      catch { /* A closed popup or changed frame needs no recovery. */ }
      finally { try { port.postMessage({type:'frame-ack'}); } catch { /* disconnected */ } }
    }
  });
  port.onDisconnect.addListener(() => {
    void chrome.runtime.lastError;
    // An old port can disconnect after a replacement is already healthy.
    // Keep the current state until the top-frame status request determines it.
    if (livePort !== port) return;
    livePort = null; void refresh();
  });
}
const copy = {
  select: ['Chọn người cần biến mất', 'Chỉ chọn chính bạn một lần bằng nút dưới video. Những người khác vẫn hiển thị bình thường.'],
  target_lost: ['Cần chọn lại người', 'Chọn lại chính bạn bằng nút dưới video. Nếu đang ẩn, bấm Hiện lại trước.'],
  overlap: ['Hai người đang che nhau', 'Chờ người kia đi qua để tiếp tục. Nếu đang biến mất, video tạm giữ hình đã xử lý; bạn vẫn có thể bấm Hiện lại.'],
  capacity: ['Khung hình quá đông người', 'AI chưa tách đủ mọi người nên tạm dừng xử lý. Chờ khung hình bớt đông hoặc bấm Hiện lại.'],
  missing: ['Đưa người trở lại khung hình', 'Giữ đầu và vai trong hình. Nếu đang biến mất, video tạm giữ hình đã xử lý để tránh nhấp nháy.'],
  moved: ['Cần quét lại nền phòng', 'Camera hoặc phần lớn nền đã thay đổi. Bấm Hiện lại, rồi quét lại nền ở góc mới.'],
  uncovered: ['Bạn đã ra ngoài vùng nền đã quét', 'Video đang giữ hình đã xử lý. Trở về vị trí đã quét hoặc bấm Hiện lại để quét thêm nền.'],
  resized: ['Camera đã đổi độ phân giải', 'Bấm Hiện lại, rồi quét nền lần nữa để tiếp tục.'],
};
function layoutOverlays() {
  const container=$('preview').parentElement, image=$('preview');
  const ratio=(image.naturalWidth || current.frameWidth || 16)/(image.naturalHeight || current.frameHeight || 9);
  const w=Math.min(container.clientWidth,container.clientHeight*ratio), h=w/ratio;
  Object.assign($('frame-overlays').style,{width:`${w}px`,height:`${h}px`,left:`${(container.clientWidth-w)/2}px`,top:`${(container.clientHeight-h)/2}px`});
}
function selectPerson(trackId, epoch) {
  // A displayed choice can outlive a detection or a camera restart. Never send
  // a click for a different person just because the list changed meanwhile.
  if (selecting) return;
  if (current.hidden || current.selectionEpoch!==epoch || !current.candidates?.some(p=>p.id===trackId)) {
    selectionError=commandErrors[current.hidden?'hidden':'target_changed'];render(current);return;
  }
  pickerOpen=false;
  selectionError='';selecting={trackId,epoch};render(current);
  void command('select',{trackId,epoch});
}
function renderPicker(s) {
  const candidates=s.candidates || [];
  if (pickerEpoch!==s.selectionEpoch) { pickerOpen=false;recommendedId=null;pickerEpoch=s.selectionEpoch; }
  const available=s.connected && !s.hidden && !s.loading && !s.error && candidates.length>0;
  const needsChoice=!!selecting || !!selectionError || s.selectedId==null || ['select','target_lost'].includes(s.reason);
  const shown=available && !s.scanning && (needsChoice || pickerOpen);
  $('person-picker').hidden=!shown;
  document.body.classList.toggle('choosing-person',!!shown);
  $('change-person').hidden=!available || needsChoice || s.scanning;
  $('change-person').textContent=pickerOpen ? 'Đóng chọn người' : 'Đổi người';
  $('change-person').setAttribute('aria-expanded',String(!!shown));
  if (!shown) return;
  const recommended=candidates.find(p=>p.id===recommendedId) || candidates.reduce((a,b)=>
    (a.box[2]-a.box[0])*(a.box[3]-a.box[1]) >= (b.box[2]-b.box[0])*(b.box[3]-b.box[1]) ? a : b);
  recommendedId=recommended.id;
  const key=`${s.selectionEpoch}:${recommendedId}`,container=$('pick-recommended');
  if (container.dataset.choice!==key) {
    const button=document.createElement('button'),id=recommendedId,epoch=s.selectionEpoch;
    button.type='button';button.textContent=`Chọn Người ${id}`;
    button.title=`Chọn người có số ${id} trên khung để áp dụng hiệu ứng biến mất`;
    button.addEventListener('click',()=>selectPerson(id,epoch));
    container.replaceChildren(button);container.dataset.choice=key;
  }
  container.firstElementChild.disabled=!!selecting;
  const select=$('pick-other');
  select.disabled=!!selecting;
  // Keep an open native menu steady while the detector publishes new frames.
  if (document.activeElement!==select) {
    select.dataset.epoch=s.selectionEpoch;
    const ids=new Set(candidates.map(p=>String(p.id)));
    for (const option of [...select.options]) if (option.value && !ids.has(option.value)) option.remove();
    for (const p of [...candidates].sort((a,b)=>a.id-b.id)) {
      if (![...select.options].some(option=>option.value===String(p.id))) select.add(new Option(`Người ${p.id}`,String(p.id)));
    }
  }
}
function renderPeople(s) {
  const candidates=s.connected && !s.hidden && (s.candidates?.length>1 || ['select','target_lost'].includes(s.reason)) ? s.candidates || [] : [];
  const active=new Set(candidates.map(p=>`${s.selectionEpoch}:${p.id}`));
  for (const [key,button] of personButtons) if (!active.has(key)) { button.remove();personButtons.delete(key); }
  for (const p of candidates) {
    const key=`${s.selectionEpoch}:${p.id}`;
    let button=personButtons.get(key);
    if (!button) {
      button=document.createElement('button');button.className='person-choice';button.type='button';
      const selection={trackId:p.id,epoch:s.selectionEpoch};
      button.addEventListener('click',()=>selectPerson(selection.trackId,selection.epoch));
      button.append(document.createElement('span'));$('people').append(button);personButtons.set(key,button);
    }
    const selected=p.id===s.selectedId && s.reason!=='target_lost';
    button.disabled=!!selecting;
    button.setAttribute('aria-label',`Chọn người ${p.id}`);button.setAttribute('aria-pressed',String(selected));
    const compact=(p.box[2]-p.box[0])*$('preview').parentElement.clientWidth<60;
    button.firstElementChild.textContent=`${selected ? '✓ ' : ''}${compact ? '#' : 'Người '}${p.id}`;
    const [x1,y1,x2,y2]=p.box;
    Object.assign(button.style,{left:`${(1-x2)*100}%`,top:`${y1*100}%`,width:`${(x2-x1)*100}%`,height:`${(y2-y1)*100}%`,zIndex:String(1+Math.round((1-(x2-x1)*(y2-y1))*100))});
  }
  $('selection-summary').textContent=s.selectedId && s.reason!=='target_lost' ? `Đã chọn Người ${s.selectedId}. Giữ camera cố định.` : 'Chọn một người để biến mất. Giữ camera cố định.';
  renderPicker(s);
  layoutOverlays();
}
function render(s) {
  current = s || {}; s = current;
  let title = 'Mở Google Meet để bắt đầu', hint = 'Mở một phòng họp hoặc màn hình xem trước, rồi bật camera. Bạn có thể quét nền trước khi tham gia.';
  let label = 'Quét nền phòng', disabled = true, secondary = false;
  primaryAction = 'scan'; secondaryAction = 'reveal';
  let emptyMessage='Bật camera trong Google Meet';
  if (s.connection === 'needs_reload') {
    title='Tab Meet cần tải lại'; hint='Tab này chưa kết nối với bản VanishCam hiện tại. Tải lại tab Meet để nối lại camera; có thể cần vào lại cuộc họp.';
    label='Tải lại tab Meet'; primaryAction='reload'; disabled=false;
    secondary=true; secondaryAction='retry'; emptyMessage='Chưa kết nối được với camera của tab';
  } else if (s.connection === 'reconnecting') {
    title='Đang nối lại với Meet'; hint='Chờ trang tải xong, rồi bật camera trong Meet.';
    emptyMessage='Đang kết nối lại…';
  } else if (s.bridgeVersion === version && !s.connected) {
    title='Bật camera trong Google Meet'; hint='VanishCam đã kết nối với tab. Nếu Meet đang có hình, hãy tắt rồi bật camera để tạo lại luồng.';
    secondary=true; secondaryAction='reload';
  }
  if (s.connected) {
    if (s.error) { title = 'AI đang gặp sự cố'; hint = 'Bạn có thể Hiện lại ngay. Tải lại trang Meet để khởi động lại AI.'; }
    else if (s.loading) { title = 'Đang khởi động AI'; hint = 'Video vẫn chạy bình thường. Lần đầu cần thêm vài giây để nạp mô hình trên máy.'; }
    else if (s.mode === 'paused') { [title, hint] = copy[s.reason] || copy.uncovered; }
    else if (s.hidden) { title = s.mode === 'hidden' ? 'Bạn đã biến mất' : 'Đang biến mất'; hint = 'Nền thật thay thế toàn bộ vùng người. Bạn có thể đóng bảng này; hiệu ứng vẫn chạy trong cuộc gọi.'; }
    else if (['select','target_lost','overlap','capacity'].includes(s.reason)) {
      [title,hint]=copy[s.reason]; secondary=!!s.scanning;secondaryAction='cancel';
      if (s.reason==='overlap' && s.ready) {label='Biến mất';primaryAction='hide';}
    }
    else if (s.scanning) {
      const guide=s.guide, left=guide?.targetX>.5;
      title=guide?.stage==='return' ? 'Trở về vị trí ban đầu' : guide?.stage==='hold' ? 'Giữ tư thế này một chút' : left ? 'Dịch sang trái trong ô xem trước' : 'Dịch sang phải trong ô xem trước';
      hint=guide?.stage==='return' ? 'Đưa người về vạch xanh, ngồi lại tư thế ban đầu để hoàn tất.' : guide?.stage==='hold' ? (s.backend==='WASM' ? 'Giữ khoảng 4 giây để CPU thu đủ nền vừa lộ. Theo vạch xanh khi hướng dẫn đổi bên.' : 'Camera đang thu nền vừa lộ. Theo vạch xanh khi hướng dẫn đổi bên.') : 'Dịch cả vai và thân về vạch xanh để lộ phần phòng trong viền vàng. Vẫn ở trong hình.';
      label=guide?.stage==='hold' ? 'Đang lấy nền…' : 'Đợi lộ thêm nền'; secondary=true; secondaryAction='cancel';
      if (guide?.waitingFor==='movement' || (guide?.stage==='move' && !guide.waitingFor)) {
        title=guide.stage==='hold' ? 'Dịch thêm để lộ nền' : left ? 'Dịch đầu và vai sang trái' : 'Dịch đầu và vai sang phải';
        hint=guide.stage==='hold' ? 'Bạn đã đến vạch nhưng vai vẫn che nền. Lùi ghế xa camera để có chỗ dịch cả người; giữ camera cố định.' : guide.stalled ? 'Dịch cả đầu, vai và ghế theo mũi tên. Hết chỗ thì lùi ghế xa camera; chờ thêm sẽ không đủ nền.' : 'Đưa cả đầu, vai và ghế theo mũi tên. Ngồi yên không thu được phần nền phía sau.';
        label='Chờ bạn dịch người';
      }
    } else if (s.reason && copy[s.reason]) { [title, hint] = copy[s.reason]; }
    else if (s.ready) { title = 'Nền đã sẵn sàng'; hint = 'Giữ camera cố định và ở trong vùng vừa quét. Bấm bên dưới để biến mất ngay trong cuộc gọi.'; label = 'Biến mất'; primaryAction = 'hide'; disabled = !s.canHide; secondary = true; secondaryAction = 'scan'; }
    else if (s.canScan) { title = 'Quét nền, rồi biến mất'; hint = 'Dịch cả đầu, vai và ghế sang hai bên khi quét. Ngồi yên sẽ không thu được nền phía sau.'; disabled = false; }
    else if (s.selectedId!=null && !s.reason) { title=`Đã chọn Người ${s.selectedId}`;hint='Giữ rõ đầu và vai một chút để bật Quét nền phòng.'; }
    else { title = 'Đang tìm người trong hình'; hint = 'Giữ rõ đầu và vai một chút. Khi có nhiều người, bấm vào khung của bạn để chọn.'; }
    if (selecting) {title=`Đang chọn Người ${selecting.trackId}…`;hint='Đang chờ AI xác nhận. Bạn không cần bấm thêm người khác.';disabled=true;}
    else if (selectionError) {title='Chưa chọn được người';hint=selectionError;disabled=true;}
    if (s.hidden) { label = 'Hiện lại ngay'; primaryAction = 'reveal'; disabled = false; secondary = false; }
  }
  $('title').textContent = title; $('hint').textContent = hint;
  $('primary').textContent = label; $('primary').disabled = disabled;
  $('secondary').hidden = !secondary;
  $('secondary').textContent = secondaryAction === 'cancel' ? 'Hủy quét' : secondaryAction === 'scan' ? 'Quét lại nền' : secondaryAction === 'reload' ? 'Tải lại tab Meet' : secondaryAction === 'retry' ? 'Thử kết nối lại' : 'Hiện lại ngay';
  $('progress-wrap').hidden = !s.scanning; $('progress').value = s.progress || 0; $('percent').textContent = `${s.progress || 0}%`;
  $('scan-progress-label').textContent=s.guide?.waitingFor==='movement' ? 'Nền đã thu · Cần dịch người' : 'Phần nền đã thu được';
  if (!s.connected) { $('preview').hidden = true; $('empty').hidden = false; $('preview-label').hidden = true; }
  $('empty-message').textContent=emptyMessage;
  $('preview-fps').hidden=!s.connected;
  const guide=s.scanning ? s.guide : null;
  const selected=s.candidates?.find(p=>p.id===s.selectedId);
  const start=selected ? (1-(selected.box[0]+selected.box[2])/2)*100 : null;
  const end=guide ? (1-guide.targetX)*100 : null;
  const showArrow=guide && selected && guide.stage!=='hold' && Math.abs(end-start)>4;
  scanArrow.style.display=showArrow?'block':'none';
  if(showArrow) {
    const direction=end<start?1:-1,tail=start-direction*2;
    scanArrowPath.setAttribute('d',`M${tail} 56 L${end} 56 M${end+direction*3} 51 L${end} 56 L${end+direction*3} 61`);
  }
  $('scan-target').hidden=!guide; $('scan-missing').hidden=!guide?.missing;
  if (guide) {
    // Guides mirror with the popup preview and never enter the outgoing canvas.
    $('scan-target').style.left=`${(1-guide.targetX)*100}%`;
    $('scan-target-label').textContent=guide.stage==='return' ? 'Về giữa' : guide.stage==='hold' && guide.waitingFor!=='movement' ? 'Giữ ở đây' : 'Đầu + vai ở đây';
    if (guide.missing) {
      const [x1,y1,x2,y2]=guide.missing, rect=$('scan-missing');
      rect.style.left=`${(1-x2)*100}%`;rect.style.top=`${y1*100}%`;
      rect.style.width=`${(x2-x1)*100}%`;rect.style.height=`${(y2-y1)*100}%`;
    }
  }
  ['step1','step2','step3'].forEach((id,i) => $(id).classList.toggle('active', i === (!s.connected ? 0 : s.ready || s.hidden ? 2 : 1)));
  $('runtime').textContent = s.backend ? `Trên máy · ${s.backend === 'WebGPU' ? 'GPU' : 'CPU'}${s.latency ? ` · ${s.latency} ms / hình` : ''}` : 'Xử lý trên máy';
  $('runtime').title=s.cameraFps!==undefined ? `Camera ${s.cameraFps} FPS · Video sau xử lý ${s.videoFps} FPS` : '';
  renderPeople(s);
}
async function refresh() {
  if (refreshing || performance.now() < retryAfter) return;
  refreshing = true;
  const generation = connectionGeneration;
  try {
    if (!tab) [tab] = await chrome.tabs.query({active: true, currentWindow: true});
    if (!tab?.id) return render({});
    // A missing receiver on an actual Meet tab is a stale/missing content
    // script, not evidence that the user has not opened Meet.
    if (!tab.url || !ALLOWED_ORIGINS.includes(new URL(tab.url).origin)) { closePreview(); render({}); return; }
    const status = await chrome.tabs.sendMessage(tab.id, {type: 'vanishcam:status'}, {frameId:0});
    if (generation !== connectionGeneration) return;
    if (acceptStatus(status)) connectPreview();
  } catch {
    if (generation !== connectionGeneration) return;
    closePreview(); render({connection:'needs_reload'});
  } finally { refreshing = false; }
}
async function command(action, selection) {
  if (!tab?.id) return;
  $('primary').disabled = true;
  if (action === 'reload') {
    connectionGeneration++; closePreview(); render({connection:'reconnecting'});
    retryAfter=performance.now()+800;
    try { await chrome.tabs.reload(tab.id); }
    catch { retryAfter=0; render({connection:'needs_reload'}); }
    return;
  }
  if (action === 'retry') { retryAfter=0; await refresh(); return; }
  try {
    const response=await chrome.tabs.sendMessage(tab.id, {type:'vanishcam:command',action,selection}, {frameId:0});
    if (action==='select') {
      selecting=null;
      if (!response?.ok) selectionError=commandErrors[response?.code] || 'Chưa chọn được người. Hãy thử lại.';
      else if (current.selectionEpoch!==selection.epoch) selectionError=commandErrors.camera_changed;
      else {selectionError='';if (response.status) current={...current,...response.status};}
      render(current);
    }
    await refresh();
  }
  catch { selecting=null;selectionError='';closePreview(); render({connection:'needs_reload'}); }
}
$('primary').addEventListener('click', () => command(primaryAction));
$('secondary').addEventListener('click', () => command(secondaryAction));
$('change-person').addEventListener('click',()=>{pickerOpen=!pickerOpen;render(current);});
$('pick-other').addEventListener('change',event=>{
  const select=event.target,id=Number(select.value),epoch=select.dataset.epoch;
  select.value='';select.blur();if (id>0) selectPerson(id,epoch);
});
$('pick-other').addEventListener('blur',()=>renderPicker(current));
setupGestureGuide();
refresh(); setInterval(refresh, 500);
setInterval(() => {
  const now = performance.now(), fps = Math.round(previewFrames * 1000 / (now - previewSince));
  $('preview-fps').textContent = `${fps} FPS`;
  $('preview-fps').hidden = !current.connected;
  previewFrames = 0; previewSince = now;
}, 1000);
