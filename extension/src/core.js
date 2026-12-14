// Camera-independent state machine. Background pixels are measured, never filled
// from the person's clothing, a blurred frame, or generated imagery.
import {PersonTracker} from './tracker.js';
export function dilate(mask, w, h, radius = 4) {
  const horizontal = new Uint8Array(mask.length), out = new Uint8Array(mask.length);
  for (let y = 0; y < h; y++) {
    let sum = 0;
    for (let x = -radius; x < w; x++) {
      if (x + radius < w) sum += mask[y * w + x + radius];
      if (x - radius - 1 >= 0) sum -= mask[y * w + x - radius - 1];
      if (x >= 0) horizontal[y * w + x] = sum > 0 ? 1 : 0;
    }
  }
  for (let x = 0; x < w; x++) {
    let sum = 0;
    for (let y = -radius; y < h; y++) {
      if (y + radius < h) sum += horizontal[(y + radius) * w + x];
      if (y - radius - 1 >= 0) sum -= horizontal[(y - radius - 1) * w + x];
      if (y >= 0) out[y * w + x] = sum > 0 ? 1 : 0;
    }
  }
  return out;
}

export function covers(known, mask) {
  for (let i = 0; i < mask.length; i++) if (mask[i] && !known[i]) return false;
  return true;
}

export class RoomScan {
  constructor(w, h, required, center) {
    this.w = w; this.h = h; this.required = required; this.center = center;
    this.pixels = new Uint8ClampedArray(w * h * 4);
    this.known = new Uint8Array(w * h);
    this.count = new Uint8Array(w * h);
    this.sample = new Uint8ClampedArray(w * h * 4);
    this.since = new Float64Array(w * h);
    this.previousTime = -Infinity;
    this.coverage = 0;
  }
  observe(rgba, excluded, now, maxGap = 600) {
    if (now - this.previousTime < 85) return;
    if (now - this.previousTime > maxGap) this.count.fill(0);
    this.previousTime = now;
    let total = 0, acquired = 0;
    for (let i = 0; i < excluded.length; i++) {
      const p = i * 4;
      if (!this.known[i]) {
        if (excluded[i]) this.count[i] = 0;
        else {
          const delta = Math.max(Math.abs(rgba[p] - this.sample[p]),
            Math.abs(rgba[p + 1] - this.sample[p + 1]), Math.abs(rgba[p + 2] - this.sample[p + 2]));
          if (!this.count[i] || delta > 14) { this.count[i] = 1; this.since[i] = now; }
          else this.count[i] = Math.min(255, this.count[i] + 1);
          this.sample.set(rgba.subarray(p, p + 4), p);
          if (this.count[i] >= 4 && now - this.since[i] >= 400) {
            this.pixels.set(rgba.subarray(p, p + 4), p); this.known[i] = 1;
          }
        }
      }
      if (this.required[i]) { total++; acquired += this.known[i]; }
    }
    this.coverage = total ? acquired / total : 0;
  }
  sceneChanged(rgba, excluded) {
    let checked = 0, different = 0;
    for (let i = 0; i < excluded.length; i += 23) {
      if (excluded[i] || !this.known[i]) continue;
      const p = i * 4;
      checked++;
      if (Math.max(Math.abs(rgba[p] - this.pixels[p]), Math.abs(rgba[p + 1] - this.pixels[p + 1]),
        Math.abs(rgba[p + 2] - this.pixels[p + 2])) > 38) different++;
    }
    return checked >= 100 && different / checked > .4;
  }
  missingRegion(required = this.required, excluded) {
    let x1=this.w,y1=this.h,x2=0,y2=0,total=0,missing=0,sumX=0,blocked=0;
    for (let y=0;y<this.h;y++) for (let x=0;x<this.w;x++) {
      const i=y*this.w+x;
      if (!required[i]) continue;
      total++;
      if (this.known[i]) continue;
      missing++; sumX+=x;
      if(excluded?.[i])blocked++;
      x1=Math.min(x1,x); y1=Math.min(y1,y); x2=Math.max(x2,x+1); y2=Math.max(y2,y+1);
    }
    return {coverage:total ? 1-missing/total : 0, center:missing ? sumX/missing/this.w : .5,
      blockedFraction:missing ? blocked/missing : 0,
      bounds:missing ? [x1/this.w,y1/this.h,x2/this.w,y2/this.h] : null};
  }
}

export class VanishSession {
  constructor(w, h) {
    this.w = w; this.h = h; this.mode = 'visible'; this.scan = null;
    this.scanning = false; this.ready = false; this.stable = 0;
    this.person = null; this.lastSeen = -Infinity; this.sceneFailures = 0;
    this.alpha = 0; this.wantsHidden = false; this.reason = '';
    this.guide = null;
    this.tracker = new PersonTracker(w, h);
    this.protected = new Uint8Array(w * h);
    this.overlapping = false;
  }
  command(action, now, selection) {
    if (action === 'select') {
      if (this.wantsHidden) return {ok:false,code:'hidden'};
      if (selection?.epoch !== this.tracker.epoch) return {ok:false,code:'camera_changed'};
      if (!this.tracker.select(selection?.trackId, selection?.epoch, now)) return {ok:false,code:'target_changed'};
      this.scanning = false; this.scan = null; this.ready = false; this.stable = 0;
      this.person = null; this.guide = null; this.reason = ''; this.sceneFailures = 0;
    } else if (action === 'reveal') {
      this.wantsHidden = false; this.alpha = 0; this.mode = 'visible'; this.reason = '';
    } else if (action === 'scan' && !this.wantsHidden && this.stable >= 3 && this.person) {
      const [x1, , x2] = this.person.box;
      this.scan = new RoomScan(this.w, this.h, dilate(this.person.mask, this.w, this.h, 6), (x1 + x2) / 2);
      this.scanning = true; this.ready = false; this.reason = '';
      this.lastProgressAt = now; this.lastProgress = 0; this.scanSide = 1; this.guide = null;
    } else if (action === 'cancel') {
      this.scanning = false; this.scan = null; this.ready = false;
    } else if (action === 'hide' && this.ready && this.stable >= 3 && !this.overlapping) {
      this.wantsHidden = true; this.transitionStart = now; this.mode = 'hiding'; this.reason = '';
    } else return {ok:false,code:'not_ready'};
    return {ok:true};
  }
  process(rgba, {people, limited, maxObservationGap = 600}, now) {
    const tracked = this.tracker.update(people, rgba, now, maxObservationGap);
    const person = !limited ? tracked.person : null;
    if (!person) {
      this.stable = 0; this.person = null;
      this.reason = limited ? 'capacity' : tracked.reason;
      if (now - this.lastSeen > this.tracker.maxGap) { this.ready = false; this.scanning = false; this.scan = null; }
      if (this.wantsHidden) this.mode = 'paused';
      return {rgba, hold: this.wantsHidden, status: this.status()};
    }
    this.lastSeen = now; this.person = person; this.stable++;
    this.reason = '';
    const mask = dilate(person.mask, this.w, this.h, 4);
    const others = new Uint8Array(mask.length), everyone = new Uint8Array(person.mask);
    for (const p of this.tracker.current) if (p.id !== person.id) {
      for (let i=0;i<mask.length;i++) if (p.mask[i]) others[i]=everyone[i]=1;
    }
    // A brief missed bystander detection must not turn their clothing into
    // measured room. Retain their last exclusion until the track expires.
    for (const track of this.tracker.tracks.values()) if (track.id !== person.id) {
      for (let i=0;i<mask.length;i++) if (track.mask[i]) everyone[i]=1;
    }
    const exclusion = dilate(everyone, this.w, this.h, 8);
    // Preserve bystanders' actual masks. Padding their masks into the selected
    // person's mask would leave a visible strip of the selected body behind.
    this.protected = others;
    // Never punch a raw strip of the selected body through the replacement in
    // order to protect a neighbour. Wait until both masks can be separated.
    let overlap=false;
    for (let i=0;i<mask.length;i++) if (person.mask[i] && this.protected[i]) { overlap=true; break; }
    this.overlapping = overlap;
    if (overlap && this.wantsHidden) {
      this.reason = 'overlap'; this.mode = 'paused';
      return {rgba, hold:this.wantsHidden, status:this.status()};
    }
    if (this.scanning && this.scan) {
      this.scan.observe(rgba, exclusion, now, Math.min(4000, Math.max(600, maxObservationGap)));
      const center = (person.box[0] + person.box[2]) / 2;
      const nearOrigin = Math.abs(center - this.scan.center) < this.w * .1;
      const footprint = dilate(mask, this.w, this.h, 2);
      // Require every pixel the compositor actually uses. Unused corners of
      // the original pose must not keep a complete background waiting.
      this.ready = nearOrigin && covers(this.scan.known, footprint);
      if (this.ready) { this.scanning = false; this.guide = null; }
      else {
        const missing = this.scan.missingRegion(nearOrigin ? footprint : this.scan.required,exclusion);
        if (this.scan.coverage > this.lastProgress + .005) {
          this.lastProgressAt = now; this.lastProgress = this.scan.coverage;
        }
        const stalled = now - this.lastProgressAt >= 2500;
        const origin = this.scan.center / this.w;
        if (missing.center > origin + .08) this.scanSide = -1;
        else if (missing.center < origin - .08) this.scanSide = 1;
        else if (stalled && Math.abs(center / this.w - origin) > .18) this.scanSide = center / this.w > origin ? -1 : 1;
        const targetX = missing.bounds ? Math.min(.85, Math.max(.15, origin + this.scanSide * .32)) : origin;
        // A broad arrival zone stops the user while their shoulders still
        // cover the same strip from both sides, creating an endless sweep.
        const stage=!missing.bounds ? 'return' : Math.abs(center / this.w - targetX) < .025 ? 'hold' : 'move';
        this.guide = {stage,targetX, missing:missing.bounds, stalled,blockedFraction:missing.blockedFraction,
          waitingFor:stage==='return' ? 'return' : missing.blockedFraction>=.9 ? 'movement' : stage==='hold' ? 'stability' : 'movement'};
      }
    }
    if ((this.ready || this.scanning) && this.scan) {
      this.sceneFailures = this.scan.sceneChanged(rgba, exclusion) ? this.sceneFailures + 1 : 0;
      if (this.sceneFailures >= 3) {
        this.ready = false; this.scanning = false; this.scan = null; this.reason = 'moved';
      }
    }
    if (this.ready && overlap) this.reason = 'overlap';
    if (this.wantsHidden) {
      if (!this.ready || !this.scan || !covers(this.scan.known, mask)) {
        this.mode = 'paused'; this.reason ||= 'uncovered';
        return {rgba, hold: true, status: this.status()};
      }
      this.alpha = Math.min(1, Math.max(this.alpha, (now - this.transitionStart) / 650));
      this.mode = this.alpha === 1 ? 'hidden' : 'hiding';
      // Full opacity in the mask, with feathering OUTSIDE it only. Interior
      // pixels never retain a semi-transparent body when the transition ends.
      const edge = dilate(mask, this.w, this.h, 2);
      const out = new Uint8ClampedArray(rgba);
      for (let i = 0; i < mask.length; i++) {
        if (!edge[i] || !this.scan.known[i] || this.protected[i]) continue;
        const a = this.alpha * (mask[i] ? 1 : .45), p = i * 4;
        for (let c = 0; c < 3; c++) out[p + c] = Math.round(rgba[p + c] * (1 - a) + this.scan.pixels[p + c] * a);
      }
      return {rgba: out, hold: false, status: this.status()};
    }
    this.mode = 'visible';
    return {rgba, hold: false, status: this.status()};
  }
  status() {
    return {...this.tracker.status(), mode: this.mode, reason: this.reason, scanning: this.scanning, ready: this.ready,
      canScan: this.stable >= 3 && !this.wantsHidden, canHide: this.ready && this.stable >= 3 && !this.wantsHidden && !this.overlapping,
      hidden: this.wantsHidden, progress: this.ready ? 100 : this.scan ? Math.floor(this.scan.coverage * 100) : 0,
      guide: this.scanning && this.person ? this.guide : null};
  }
}
