import {GESTURE_GUIDES,gestureFrame} from './gesture-motion.js';

export function setupGestureGuide() {
  const root=document.getElementById('gesture-guide');
  const select=document.getElementById('gesture-effect'),stage=document.getElementById('gesture-stage');
  const caption=document.getElementById('gesture-caption'),playback=document.getElementById('gesture-playback');
  const progress=document.getElementById('gesture-progress');
  const reduced=matchMedia('(prefers-reduced-motion: reduce)');
  let mode='naruto',playing=!reduced.matches,elapsed=0,previous=0,request=0,lastPhase=-1;
  for(const [id,guide] of Object.entries(GESTURE_GUIDES))select.add(new Option(guide.name,id));
  select.value=mode;
  function render() {
    const frame=gestureFrame(mode,elapsed);
    stage.innerHTML=frame.svg;
    stage.setAttribute('aria-label',`${GESTURE_GUIDES[mode].name}: ${frame.description}`);
    if(lastPhase!==frame.phase){caption.textContent=`${frame.phase+1} · ${frame.step}`;lastPhase=frame.phase;}
    progress.style.transform=`scaleX(${frame.progress})`;
  }
  function tick(now) {
    request=0;
    if(!playing||!root.open||document.hidden){previous=0;return;}
    if(previous)elapsed+=(now-previous)/1000;
    previous=now;
    render();
    request=requestAnimationFrame(tick);
  }
  function sync() {
    if(request)cancelAnimationFrame(request);
    request=0;previous=0;
    const label=playing?'Tạm dừng hướng dẫn':'Phát hướng dẫn';
    playback.setAttribute('aria-label',label);
    playback.title=label;
    playback.dataset.paused=String(!playing);
    if(root.open){render();if(playing&&!document.hidden)request=requestAnimationFrame(tick);}
  }
  root.addEventListener('toggle',sync);
  document.addEventListener('visibilitychange',sync);
  select.addEventListener('change',()=>{mode=select.value;elapsed=0;lastPhase=-1;playing=!reduced.matches;sync();});
  playback.addEventListener('click',()=>{playing=!playing;sync();});
  reduced.addEventListener('change',()=>{if(reduced.matches)playing=false;sync();});
  window.addEventListener('pagehide',()=>{if(request)cancelAnimationFrame(request);});
  render();
  sync();
}
