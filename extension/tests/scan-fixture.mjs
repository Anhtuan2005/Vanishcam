// Follow the actual session's instructions: move toward its target, stop when
// told to hold, and keep the full person inside the camera image.
export function followScan(Session,{width=120,cadence=100,maxTime=15000}={}) {
  const w=320,h=180,s=new Session(w,h),events=[];
  let x=Math.round((w-width)/2),now=0,last='',scanStarted=0;
  function frame() {
    const mask=new Uint8Array(w*h),rgba=new Uint8ClampedArray(w*h*4);
    for(let y=0;y<h;y++)for(let u=0;u<w;u++) {
      const i=y*w+u;mask[i]=y>=35&&u>=x&&u<x+width?1:0;
      rgba.set(mask[i]?[220,30,30,255]:[40,100,140,255],i*4);
    }
    return s.process(rgba,{people:[{mask,box:[x,35,x+width,h],area:width*(h-35),score:.99}],limited:false,maxObservationGap:Math.max(600,cadence*2.5)},now).status;
  }
  for(let i=0;i<4;i++){frame();now+=cadence;}
  scanStarted=now-cadence;s.command('scan',scanStarted);
  for(;now-scanStarted<=maxTime;now+=cadence) {
    const guide=s.status().guide;
    if(guide&&guide.stage!=='hold'&&guide.stage!=='blocked') {
      const target=Math.max(0,Math.min(w-width,Math.round(guide.targetX*w-width/2)));
      x+=Math.sign(target-x)*Math.min(8,Math.abs(target-x));
    }
    const status=frame();
    const key=`${status.guide?.stage}:${Math.round((status.guide?.targetX||0)*100)}:${Math.floor(status.progress/10)}:${status.guide?.stalled}`;
    if(key!==last){events.push({ms:now-scanStarted,x,progress:status.progress,...status.guide});last=key;}
    if(status.ready)break;
  }
  return {session:s,elapsed:now-scanStarted,events,status:s.status()};
}
