window.vanishStatus={};
addEventListener('message',e=>{if(e.source===window&&e.data?.mark==='vanishcam:v1'&&e.data.type==='status')window.vanishStatus=e.data.status;});
window.action=action=>postMessage({mark:'vanishcam:v1',type:'command',action},location.origin);
window.start=async()=>{
  window.stream=await navigator.mediaDevices.getUserMedia({video:{width:320,height:180,frameRate:30},audio:true});
  local.srcObject=stream;await local.play();
  window.a=new RTCPeerConnection();window.b=new RTCPeerConnection();
  a.onicecandidate=e=>e.candidate&&b.addIceCandidate(e.candidate);b.onicecandidate=e=>e.candidate&&a.addIceCandidate(e.candidate);
  b.ontrack=e=>{remote.srcObject=e.streams[0];};
  for(const t of stream.getTracks())a.addTrack(t,stream);
  await a.setLocalDescription(await a.createOffer());await b.setRemoteDescription(a.localDescription);
  await b.setLocalDescription(await b.createAnswer());await a.setRemoteDescription(b.localDescription);
  await remote.play();return stream.getVideoTracks()[0].getSettings();
};
window.pixel=(name='remote',x=160,y=90)=>{const v=document.getElementById(name),c=document.createElement('canvas');c.width=320;c.height=180;c.getContext('2d').drawImage(v,0,0,320,180);return [...c.getContext('2d').getImageData(x,y,1,1).data];};
