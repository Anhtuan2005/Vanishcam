// Local face/hand pictograms, chosen from concept 02 without face corner guides.
// This renderer never reads camera pixels or sends gesture/effect commands.
export const GESTURE_GUIDES = {
  naruto: {name:'Naruto',duration:6.4,description:'Duỗi ngón trỏ và ngón giữa của hai tay, xoay một tay ngang để hai cặp ngón tạo chữ thập.',steps:['Duỗi ngón trỏ và ngón giữa','Xoay một tay ngang, đưa hai tay lại gần','Giữ hai cặp ngón thành chữ thập','Tách tay và thả lỏng']},
  teleport: {name:'Teleport',duration:5.6,description:'Duỗi ngón trỏ và ngón giữa, đưa hai đầu ngón lên trán, giữ rồi hạ tay.',steps:['Duỗi ngón trỏ và ngón giữa','Đưa hai đầu ngón lên trán','Chạm nhẹ và giữ một chút','Hạ cổ tay và thả lỏng']},
  normal: {name:'Normal Vanish',duration:5.2,description:'Mở đủ năm ngón, đưa lòng bàn tay lên cạnh mặt rồi hạ xuống.',steps:['Mở lòng bàn tay','Đưa tay lên cạnh mặt','Giữ lòng bàn tay hướng ra','Hạ tay và thả lỏng']},
  spider: {name:'Spider Web',duration:6,description:'Mở ngón cái, trỏ và út; gập ngón giữa và áp út vào lòng bàn tay, đưa lòng bàn tay ra phía trước như bắn tơ.',steps:['Mở ngón cái, trỏ và út','Gập ngón giữa và ngón áp út','Đưa lòng bàn tay ra phía trước','Thu tay và thả lỏng']},
};
const C={ink:'oklch(0.46 0.065 165)',face:'oklch(0.62 0.03 165)',fill:'oklch(0.985 0.004 120)',back:'oklch(0.95 0.012 155)'};
const mix=(a,b,t)=>a+(b-a)*t;
const ease=t=>{t=Math.max(0,Math.min(1,t));return t*t*t*(10+t*(-15+6*t));};
const windowed=(t,a,b)=>ease((t-a)/(b-a));
const amount=(t,a,b,c=.78,d=.99)=>windowed(t,a,b)*(1-windowed(t,c,d));
const n=v=>Number(v.toFixed(3));
const point=p=>p.map(n).join(',');
const curve=p=>`M${point(p[0])} C${point(p[1])} ${point(p[2])} ${point(p[3])}`;
const blend=(a,b,t)=>a.map((p,i)=>p.map((v,j)=>mix(v,b[i][j],t)));
function face() {
  return `<g data-part="face" fill="none" stroke="${C.face}" stroke-linecap="round" stroke-linejoin="round"><path d="M138 67 C138 38 153 23 180 23 C207 23 222 38 222 67 C222 99 205 131 180 134 C155 131 138 99 138 67 Z" stroke-width="1.7"/><path d="M161 68 v5 M199 68 v5 M180 73 v14 q0 3 4 3 M169 104 q11 7 22 0" stroke-width="2.2"/></g>`;
}
function hand({x,y,angle,mirror=1,scale=1,shape=0,pose='two',back=false,uid}) {
  const fill=back?C.back:C.fill;
  // Unify the palm and fingers before outlining, so joins stay continuous.
  const defs=`<filter id="${uid}" x="-40%" y="-35%" width="180%" height="170%" color-interpolation-filters="sRGB"><feMorphology in="SourceAlpha" operator="dilate" radius="1.65" result="edge"/><feFlood flood-color="${C.ink}" result="ink"/><feComposite in="ink" in2="edge" operator="in" result="outline"/><feMerge><feMergeNode in="outline"/><feMergeNode in="SourceGraphic"/></feMerge></filter>`;
  const fingers=[[-13,42],[-1,48],[11,44],[21,34]];
  let silhouette='<path d="M-12 13 L-13 3 Q-24-7-23-23 L-19-40 Q0-47 23-38 Q30-20 19 0 L14 13 Z"/>',detail='';
  fingers.forEach(([x,length],i)=>{
    const extended=pose==='open'||(pose==='two'&&i<2)||(pose==='web'&&(i===0||i===3));
    const bend=mix(.23+i*.015,extended?0:1,ease(shape*(i===3?1.12:1)));
    const spread=mix(i<2?-2:3,pose==='open'?[-7,-2,4,10][i]:pose==='web'?[-8,0,0,10][i]:0,shape);
    const straight=[[x,-38],[x,-54],[x+spread,-38-length*.78],[x+spread,-38-length]];
    const folded=[[x,-38],[x-3,-58],[x+10,-48],[x+6,-33]];
    silhouette+=`<path d="${curve(blend(straight,folded,bend))}" fill="none" stroke="${fill}" stroke-width="9.5" stroke-linecap="round"/>`;
    if(!extended)detail+=`<path d="M${x-2},-39 q8,-5 10,3" opacity="${n(.7*bend)}"/>`;
  });
  const thumb=pose==='open'?0:pose==='web'?.2*(1-shape):shape;
  silhouette+=`<path d="${curve(blend([[-19,-12],[-28,-17],[-34,-29],[-38,-32]],[[-19,-12],[-13,-23],[1,-30],[9,-28]],thumb))}" fill="none" stroke="${fill}" stroke-width="11" stroke-linecap="round"/>`;
  detail+=`<path d="M${point([mix(-23,-22,thumb),mix(-12,-7,thumb)])} Q${point([mix(-22,-11,thumb),mix(-18,-18,thumb)])} ${point([mix(-26,6,thumb),mix(-22,-29,thumb)])}" opacity=".8"/>`;
  return `${defs}<g data-part="hand" transform="translate(${n(x)} ${n(y)}) rotate(${n(angle)}) scale(${n(mirror*scale)} ${n(scale)})"><g fill="${fill}" filter="url(#${uid})">${silhouette}</g><g fill="none" stroke="${C.ink}" stroke-width="1.35" stroke-linecap="round">${detail}</g></g>`;
}
export function gestureFrame(mode,seconds) {
  if(!Object.hasOwn(GESTURE_GUIDES,mode))mode='naruto';
  const guide=GESTURE_GUIDES[mode],t=((seconds%guide.duration)+guide.duration)%guide.duration/guide.duration;
  let svg=face(),phase;
  if(mode==='naruto') {
    const leftMove=amount(t,.13,.53,.76,.99),rightMove=amount(t,.19,.56,.79,.99);
    svg+=hand({x:mix(272,244,rightMove)+9*Math.sin(Math.PI*rightMove),y:mix(209,132,rightMove)-17*Math.sin(Math.PI*rightMove),angle:mix(11,-90,amount(t,.17,.52,.79,.99)),mirror:-1,shape:amount(t,.06,.36,.81,.99),back:true,uid:'guide-right'});
    svg+=hand({x:mix(88,190,leftMove)-13*Math.sin(Math.PI*leftMove),y:mix(211,184,leftMove)-35*Math.sin(Math.PI*leftMove),angle:mix(-11,0,leftMove),shape:amount(t,.025,.32,.79,.98),uid:'guide-left'});
    phase=t<.18?0:t<.56?1:t<.76?2:3;
  } else if(mode==='teleport') {
    const move=amount(t,.20,.54,.76,.99);
    svg+=hand({x:mix(272,231,move)+10*Math.sin(Math.PI*move),y:mix(210,109,move)-8*Math.sin(Math.PI*move),angle:mix(12,-25,amount(t,.21,.53,.77,.99)),shape:amount(t,.02,.24,.81,.99),uid:'guide-hand'});
    phase=t<.20?0:t<.54?1:t<.76?2:3;
  } else if(mode==='spider') {
    // The opposite hand, palm towards the viewer. The wrist turns out and the
    // hand approaches the camera, with the thumb open instead of tucked away.
    const turn=amount(t,.16,.49,.80,.99),reach=amount(t,.37,.64,.80,.99);
    svg+=hand({x:mix(98,151,turn)-4*Math.sin(Math.PI*reach),y:mix(201,151,turn)+5*reach,angle:mix(-8,-110,turn),mirror:-1,scale:mix(.9,1.24,reach),pose:'web',shape:amount(t,.025,.37,.83,.99),uid:'guide-hand'});
    phase=t<.18?0:t<.45?1:t<.80?2:3;
  } else {
    const move=amount(t,.06,.44,.77,.99);
    svg+=hand({x:mix(279,266,move)+8*Math.sin(Math.PI*move),y:mix(212,145,move)-10*Math.sin(Math.PI*move),angle:mix(12,0,move),pose:'open',shape:amount(t,.02,.28,.81,.99),uid:'guide-hand'});
    phase=t<.18?0:t<.45?1:t<.76?2:3;
  }
  return {svg,phase,progress:t,description:guide.description,step:guide.steps[phase]};
}
