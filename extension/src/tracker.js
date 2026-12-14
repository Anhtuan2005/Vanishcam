// Session-local instance tracking, not face identification. A selection never
// falls back to the only remaining person after its track is lost.
let epoch = 0;
const clamp = x => Math.max(0, Math.min(1, x));
function appearance(rgba, person, w, h) {
  const [x1,y1,x2,y2] = person.box, bins = 8, bands = 3;
  const histogram = new Float32Array(bins * 3 * bands);
  const counts = new Uint16Array(bands);
  for (let v=0;v<24;v++) for (let u=0;u<20;u++) {
    const x=Math.min(w-1,Math.max(0,Math.floor(x1+(u+.5)*(x2-x1)/20)));
    const y=Math.min(h-1,Math.max(0,Math.floor(y1+(v+.5)*(y2-y1)/24)));
    const i=y*w+x;
    if (!person.mask[i]) continue;
    const band=Math.floor(v/8); counts[band]++;
    for (let c=0;c<3;c++) {
      const value=rgba[i*4+c]/255*(bins-1), lo=Math.floor(value), f=value-lo;
      const offset=(band*3+c)*bins;
      histogram[offset+lo]+=1-f;
      histogram[offset+Math.min(bins-1,lo+1)]+=f;
    }
  }
  for (let b=0;b<bands;b++) for (let i=b*3*bins;i<(b+1)*3*bins;i++) histogram[i]/=Math.max(1,counts[b])*3*bands;
  return histogram;
}
function likeness(a,b) {
  let sum=0; for (let i=0;i<a.length;i++) sum+=Math.sqrt(a[i]*b[i]);
  return clamp(sum);
}
function geometry(a,b,w,h) {
  const aa=Math.max(1,(a[2]-a[0])*(a[3]-a[1])), ba=Math.max(1,(b[2]-b[0])*(b[3]-b[1]));
  const intersection=Math.max(0,Math.min(a[2],b[2])-Math.max(a[0],b[0]))*Math.max(0,Math.min(a[3],b[3])-Math.max(a[1],b[1]));
  return {iou:intersection/(aa+ba-intersection), size:Math.min(aa,ba)/Math.max(aa,ba),
    distance:Math.hypot(((a[0]+a[2])-(b[0]+b[2]))/(2*w),((a[1]+a[3])-(b[1]+b[3]))/(2*h))};
}

export class PersonTracker {
  constructor(w,h) {
    this.w=w;this.h=h;this.epoch=`${Date.now().toString(36)}-${++epoch}`;
    this.tracks=new Map();this.nextId=1;this.selectedId=null;this.lockLost=false;
    this.manualChoice=false;
    this.current=[];this.lastUpdate=-Infinity;this.maxGap=1200;
  }
  select(id,epoch,now) {
    if (epoch!==this.epoch || !Number.isSafeInteger(id) || now-this.lastUpdate>this.maxGap) return false;
    const person=this.current.find(p=>p.id===id);
    if (!person) return false;
    this.selectedId=id;this.lockLost=false;
    const visible=new Set(this.current.map(p=>p.id));
    for (const trackId of this.tracks.keys()) if (!visible.has(trackId)) this.tracks.delete(trackId);
    const track=this.tracks.get(id);track.anchor=person.appearance;track.seen=now;
    return true;
  }
  update(people,rgba,now,maxGap=1200) {
    this.maxGap=Math.min(4000,Math.max(1200,maxGap));
    this.lastUpdate=now;
    const detections=people.map(person=>({...person,appearance:appearance(rgba,person,this.w,this.h)}));
    const selected=this.tracks.get(this.selectedId);
    if (selected && now-selected.seen>this.maxGap) this.lockLost=true;
    const edges=[];
    for (const track of this.tracks.values()) {
      if (now-track.seen>this.maxGap || (track.id===this.selectedId && this.lockLost)) continue;
      for (let i=0;i<detections.length;i++) {
        const p=detections[i], g=geometry(track.box,p.box,this.w,this.h), similarity=likeness(track.anchor,p.appearance);
        if (g.distance>.48 || g.size<.3 || similarity<(track.id===this.selectedId ? .78 : .68)) continue;
        edges.push({id:track.id,index:i,similarity,cost:(1-similarity)*.5+g.distance*.7+(1-g.iou)*.2+(1-g.size)*.1});
      }
    }
    // Similar-looking people crossing cannot be reliably disambiguated by this
    // lightweight tracker. Keep the explicit lock unresolved until reselected.
    const choices=edges.filter(e=>e.id===this.selectedId).sort((a,b)=>a.cost-b.cost);
    if (choices.length>1 && choices[1].cost-choices[0].cost<.10 && choices[1].similarity>.88) this.lockLost=true;
    edges.sort((a,b)=>a.cost-b.cost);
    const assigned=new Set();
    for (const edge of edges) {
      if (assigned.has(edge.id) || detections[edge.index].id || (edge.id===this.selectedId && this.lockLost)) continue;
      detections[edge.index].id=edge.id;assigned.add(edge.id);
    }
    // Stable IDs are independent of the detector's confidence/order changes.
    for (const p of [...detections].sort((a,b)=>a.box[0]-b.box[0])) {
      if (!p.id) p.id=this.nextId++;
      const previous=this.tracks.get(p.id);
      this.tracks.set(p.id,{id:p.id,box:p.box,mask:p.mask,seen:now,anchor:previous?.anchor || p.appearance});
    }
    for (const [id,track] of this.tracks) if (id!==this.selectedId && now-track.seen>this.maxGap) this.tracks.delete(id);
    this.current=detections;
    if (this.selectedId===null && detections.length>1) this.manualChoice=true;
    if (this.selectedId===null && !this.manualChoice && detections.length===1) this.selectedId=detections[0].id;
    const person=this.lockLost ? null : detections.find(p=>p.id===this.selectedId) || null;
    return {person,reason:person ? '' : this.selectedId!==null ? 'target_lost' : detections.length && this.manualChoice ? 'select' : 'missing'};
  }
  status() {
    return {selectionEpoch:this.epoch,selectedId:this.selectedId,frameWidth:this.w,frameHeight:this.h,
      candidates:this.current.map(p=>({id:p.id,box:[clamp(p.box[0]/this.w),clamp(p.box[1]/this.h),clamp(p.box[2]/this.w),clamp(p.box[3]/this.h)]}))};
  }
}
