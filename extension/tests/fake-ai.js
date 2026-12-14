// Only resolved by build --test. Production builds import src/ai.js.
export class PersonDetector {
  async load() { this.backend='TEST'; this.c=new OffscreenCanvas(1,1);this.ctx=this.c.getContext('2d',{willReadFrequently:true}); }
  async detect(bitmap,w,h) {
    await new Promise(r=>setTimeout(r,35));this.c.width=w;this.c.height=h;this.ctx.drawImage(bitmap,0,0,w,h);
    const a=this.ctx.getImageData(0,0,w,h).data,people=[];
    // Different colours represent separate instances in deterministic tests.
    for(const channel of [0,1]) {
      const m=new Uint8Array(w*h);let area=0,x1=w,y1=h,x2=0,y2=0;
      for(let y=0;y<h;y++)for(let x=0;x<w;x++){const i=y*w+x,p=i*4;if(a[p+channel]>140&&a[p+channel]>a[p+1-channel]*1.5&&a[p+channel]>a[p+2]*1.5){m[i]=1;area++;x1=Math.min(x1,x);x2=Math.max(x2,x+1);y1=Math.min(y1,y);y2=Math.max(y2,y+1);}}
      if(area>100)people.push({mask:m,area,box:[x1,y1,x2,y2],score:1});
    }
    if ((this.frame=(this.frame||0)+1)%2) people.reverse();
    return {people,limited:false};
  }
}
