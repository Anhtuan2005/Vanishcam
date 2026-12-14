// Review-only icon gestures. Independent from the installed extension and camera.
(() => {
  const styles = [
    {name:'Nét đen', ink:'oklch(0.28 0.012 160)', face:'oklch(0.52 0.012 160)', fill:'oklch(0.985 0.004 120)', back:'oklch(0.965 0.006 140)', width:1.55},
    {name:'Quét khuôn mặt', ink:'oklch(0.46 0.065 165)', face:'oklch(0.62 0.03 165)', fill:'oklch(0.985 0.004 120)', back:'oklch(0.95 0.012 155)', width:1.65},
    {name:'Mảng phẳng', ink:'oklch(0.46 0.05 165)', face:'oklch(0.61 0.025 165)', fill:'oklch(0.46 0.05 165)', back:'oklch(0.66 0.035 165)', width:1.5, solid:true}
  ];
  const paper='oklch(0.985 0.004 120)';
  const durations={naruto:6.4,teleport:5.6};
  const mix=(a,b,t)=>a+(b-a)*t;
  const ease=t=>{t=Math.max(0,Math.min(1,t));return t*t*t*(10+t*(-15+6*t));};
  const windowed=(t,a,b)=>ease((t-a)/(b-a));
  const amount=(t,a,b,c=.78,d=.99)=>windowed(t,a,b)*(1-windowed(t,c,d));
  const n=v=>Number(v.toFixed(3));
  const point=p=>p.map(n).join(',');
  const curve=p=>`M${point(p[0])} C${point(p[1])} ${point(p[2])} ${point(p[3])}`;
  const blend=(a,b,t)=>a.map((p,i)=>p.map((v,j)=>mix(v,b[i][j],t)));
  function face(style) {
    const s=styles[style];
    const oval='M138 67 C138 38 153 23 180 23 C207 23 222 38 222 67 C222 99 205 131 180 134 C155 131 138 99 138 67 Z';
    let shape=`<path d="${oval}" fill="${style===2?'oklch(0.95 0.012 155)':'none'}" stroke="${s.face}" stroke-width="1.7"/>`;
    shape+=`<path d="M161 68 v5 M199 68 v5 M180 73 v14 q0 3 4 3 M169 104 q11 7 22 0" fill="none" stroke="${s.face}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>`;
    if(style===1)shape+=`<path d="M126 37 v-12 q0-8 8-8 h12 M214 17 h12 q8 0 8 8 v12 M126 116 v12 q0 8 8 8 h12 M214 136 h12 q8 0 8-8 v-12" fill="none" stroke="${s.ink}" stroke-width="2.1" stroke-linecap="round" opacity=".55"/>`;
    return shape;
  }
  function hand({x,y,angle,mirror=1,shape=0,style,back=false,uid}) {
    const s=styles[style],fill=back?s.back:s.fill,ink=s.solid?paper:s.ink;
    const defs=`<filter id="${uid}" x="-40%" y="-35%" width="180%" height="170%" color-interpolation-filters="sRGB"><feMorphology in="SourceAlpha" operator="dilate" radius="${s.width}" result="edge"/><feFlood flood-color="${s.solid&&!back?paper:s.ink}" result="ink"/><feComposite in="ink" in2="edge" operator="in" result="outline"/><feMerge><feMergeNode in="outline"/><feMergeNode in="SourceGraphic"/></feMerge></filter>`;
    const fingers=[[-13,42],[-1,48],[11,44],[21,34]];
    let silhouette=`<path d="M-12 13 L-13 3 Q-24-7-23-23 L-19-40 Q0-47 23-38 Q30-20 19 0 L14 13 Z"/>`;
    let detail='';
    fingers.forEach(([x,length],i)=>{
      // Flexion travels from the base joint towards the fingertip, with slight
      // differences between digits; the hand is not a rigid translated icon.
      const relaxed=.23+i*.015;
      const bend=mix(relaxed,i<2?0:1,ease(Math.min(1,Math.max(0,shape*(i===3?1.12:1)))));
      const spread=mix(i<2?-2:3,0,shape);
      const extended=[[x,-38],[x,-54],[x+spread,-38-length*.78],[x+spread,-38-length]];
      const folded=[[x,-38],[x-3,-58],[x+10,-48],[x+6,-33]];
      silhouette+=`<path d="${curve(blend(extended,folded,bend))}" fill="none" stroke="${fill}" stroke-width="9.5" stroke-linecap="round"/>`;
      if(i>=2)detail+=`<path d="M${x-2},-39 q8,-5 10,3" opacity="${n(.7*bend)}"/>`;
    });
    const openThumb=[[-19,-12],[-28,-17],[-34,-29],[-38,-32]];
    const tuckedThumb=[[-19,-12],[-13,-23],[1,-30],[9,-28]];
    silhouette+=`<path d="${curve(blend(openThumb,tuckedThumb,shape))}" fill="none" stroke="${fill}" stroke-width="11" stroke-linecap="round"/>`;
    detail+=`<path d="M${point([mix(-23,-22,shape),mix(-12,-7,shape)])} Q${point([mix(-22,-11,shape),mix(-18,-18,shape)])} ${point([mix(-26,6,shape),mix(-22,-29,shape)])}" opacity=".8"/>`;
    const outline=s.solid&&back?'':` filter="url(#${uid})"`;
    return `${defs}<g transform="translate(${n(x)} ${n(y)}) rotate(${n(angle)}) scale(${mirror} 1)"><g fill="${fill}"${outline}>${silhouette}</g><g fill="none" stroke="${ink}" stroke-width="1.35" stroke-linecap="round">${detail}</g></g>`;
  }
  function frame(style,mode,seconds) {
    const duration=durations[mode],t=((seconds%duration)+duration)%duration/duration;
    let svg=face(style),step;
    if(mode==='naruto') {
      const leftMove=amount(t,.13,.53,.76,.99),rightMove=amount(t,.19,.56,.79,.99);
      const leftShape=amount(t,.025,.32,.79,.98),rightShape=amount(t,.06,.36,.81,.99);
      const right={x:mix(272,244,rightMove)+9*Math.sin(Math.PI*rightMove),y:mix(209,132,rightMove)-17*Math.sin(Math.PI*rightMove),angle:mix(11,-90,amount(t,.17,.52,.79,.99)),mirror:-1,shape:rightShape,style,back:true,uid:`h${style}r`};
      const left={x:mix(88,190,leftMove)-13*Math.sin(Math.PI*leftMove),y:mix(211,184,leftMove)-35*Math.sin(Math.PI*leftMove),angle:mix(-11,0,leftMove),shape:leftShape,style,uid:`h${style}l`};
      svg+=hand(right)+hand(left);
      step=t<.18?'Duỗi ngón trỏ và ngón giữa':t<.56?'Xoay một tay ngang, đưa hai tay lại gần':t<.76?'Giữ hai cặp ngón thành chữ thập':'Tách tay và thả lỏng';
    } else {
      const move=amount(t,.20,.54,.76,.99),shape=amount(t,.02,.24,.81,.99);
      // Index and middle tips arrive together at the upper forehead; wrist
      // follows a curved lift, then slows into the contact pose.
      svg+=hand({x:mix(272,231,move)+10*Math.sin(Math.PI*move),y:mix(210,109,move)-8*Math.sin(Math.PI*move),angle:mix(12,-25,amount(t,.21,.53,.77,.99)),shape,style,uid:`h${style}t`});
      step=t<.20?'Duỗi ngón trỏ và ngón giữa':t<.54?'Đưa hai đầu ngón lên trán':t<.76?'Chạm nhẹ và giữ một chút':'Hạ cổ tay và thả lỏng';
    }
    return {svg,step,progress:t,duration};
  }
  window.GestureConcepts={styles,durations,frame};
})();
