// Short-lived child. No file access, audio, video or signaling credentials.
const {RTCPeerConnection}=require('@roamhq/wrtc')
const socket=new RTCPeerConnection({iceServers:[],iceCandidatePoolSize:0})
let channel=null,header=null,chunks=[],total=0,busy=false,closing=false
function done(){if(closing)return;closing=true;try{channel?.close();socket.close()}catch{}setTimeout(()=>process.exit(0),30)}
process.on('disconnect',done)
socket.onconnectionstatechange=()=>{if(['failed','closed'].includes(socket.connectionState))done()}
socket.ondatachannel=({channel:c})=>{
 if(channel||c.label!=='housebot.room.v1'||!c.ordered)return done()
 channel=c;c.binaryType='arraybuffer';c.onclose=done;c.onerror=done
 c.onmessage=e=>{
  try{
   if(busy)return done()
   if(typeof e.data==='string'){
     if(header||e.data.length>190)return done()
     const {seq,size,hash}=JSON.parse(e.data)
     if(!Number.isSafeInteger(seq)||seq<0||!Number.isSafeInteger(size)||size<=4||size>1048576||!/^[0-9a-f]{64}$/.test(hash))return done()
     header={seq,size,hash};total=0;chunks=[]
     return
   }
   if(!header)return done()
   const b=Buffer.from(e.data)
   if(!b.length||b.length>65536||(total+=b.length)>header.size)return done()
   chunks.push(b)
   if(total===header.size){busy=true;process.send({type:'packet',...header,bytes:Buffer.concat(chunks,total)});chunks=[];header=null}
  }catch{done()}
 }
}
let opened=false
process.on('message',async m=>{
 try{
   if(m.type==='open'&&!opened){
     opened=true
     await socket.setRemoteDescription({type:'offer',sdp:m.sdp})
     await socket.setLocalDescription(await socket.createAnswer())
     for(let j=0;j<36&&socket.iceGatheringState!=='complete';j++)await new Promise(r=>setTimeout(r,45))
     if(!socket.localDescription.sdp.includes('a=candidate:'))return done()
     process.send({type:'answer',sdp:socket.localDescription.sdp})
   }else if(m.type==='ack'&&busy&&channel?.readyState==='open'){busy=false;channel.send(JSON.stringify(m.result))}
   else done()
 }catch{done()}
})
