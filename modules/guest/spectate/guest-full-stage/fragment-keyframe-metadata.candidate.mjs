// Container metadata only. No video payload decode. Unknown/malformed => non-independent.
function boxes(b,start=0,end=b.length){const out=[];for(let p=start;p+8<=end;){let n=b.readUInt32BE(p),head=8;const type=b.toString('ascii',p+4,p+8);if(n===1){if(p+16>end)return [];const big=b.readBigUInt64BE(p+8);if(big>BigInt(end-p))return [];n=Number(big);head=16}else if(n===0)n=end-p;if(n<head||p+n>end)return [];out.push({type,payload:p+head,end:p+n});p+=n}return out}
function flags(b,p,end){if(p+4>end)throw Error();return b.readUInt32BE(p)&0xffffff}
function sampleIndependent(f){return !(f&0x10000)&&((f>>>24)&3)!==1}
export function mp4IndependentStart(b){
 try{const moof=boxes(b).find(x=>x.type==='moof');if(!moof)return false;const traf=boxes(b,moof.payload,moof.end).filter(x=>x.type==='traf');if(traf.length!==1)return false;const tr=boxes(b,traf[0].payload,traf[0].end),tfhd=tr.find(x=>x.type==='tfhd'),run=tr.find(x=>x.type==='trun');if(!tfhd||!run)return false;
  const rf=flags(b,run.payload,run.end),tf=flags(b,tfhd.payload,tfhd.end);if(run.payload+8>run.end||b.readUInt32BE(run.payload+4)===0)return false;
  let p=run.payload+8;if(rf&1)p+=4;if(rf&4){if(p+4>run.end)return false;return sampleIndependent(b.readUInt32BE(p))}
  if(rf&0x100)p+=4;if(rf&0x200)p+=4;if(rf&0x400){if(p+4>run.end)return false;return sampleIndependent(b.readUInt32BE(p))}
  p=tfhd.payload+8;if(tf&1)p+=8;if(tf&2)p+=4;if(tf&8)p+=4;if(tf&16)p+=4;if(tf&32){if(p+4>tfhd.end)return false;return sampleIndependent(b.readUInt32BE(p))}
  return false
 }catch{return false}
}
function vint(b,p,identifier=false){if(p>=b.length)return null;let w=1,mask=128;while(w<=8&&!(b[p]&mask)){mask>>=1;w++}if(w>8||(identifier&&w>4)||p+w>b.length)return null;let v=BigInt(identifier?b[p]:b[p]&(mask-1));for(let j=1;j<w;j++)v=(v<<8n)|BigInt(b[p+j]);if(!identifier&&v===(1n<<BigInt(w*7))-1n)return {w,value:null};if(v>BigInt(Number.MAX_SAFE_INTEGER))return null;return {w,value:Number(v)}}
function ebml(b,p){const i=vint(b,p,true);if(!i)return null;const s=vint(b,p+i.w);if(!s)return null;return {id:i.value,size:s.value,start:p+i.w+s.w}}
export function webmIndependentStart(b){
 try{const cluster=ebml(b,0);if(cluster?.id!==0x1f43b675)return false;const end=cluster.size===null?b.length:cluster.start+cluster.size;if(end>b.length)return false;for(let p=cluster.start;p<end;){const x=ebml(b,p);if(!x||x.size===null||x.start+x.size>end)return false;if(x.id===0xa3){const track=vint(b,x.start);return !!track&&x.start+track.w+3<=x.start+x.size&&!!(b[x.start+track.w+2]&0x80)}if(x.id===0xa0||x.id===0xa1)return false;p=x.start+x.size}return false}catch{return false}
}

