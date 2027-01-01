const finite=v=>typeof v==='number'&&Number.isFinite(v)
const vec=(v,n=3)=>Array.isArray(v)&&v.length===n&&v.every(finite)?v:null
// Same B transpose times camera-R transpose convention as floor_tracking.py.
export function independentCameraOrientation(reg,basis){
 const R=reg?.R_world_to_camera,mat=x=>Array.isArray(x)&&x.length===3&&x.every(r=>vec(r));
 if(!mat(R)||!mat(basis))return null;
 const M=Array.from({length:3},(_,i)=>Array.from({length:3},(_,j)=>[0,1,2].reduce((n,k)=>n+basis[k][i]*R[j][k],0)));
 const [[a,b,c],[d,e,f],[g,h,i]]=M;
 const det=a*(e*i-f*h)-b*(d*i-f*g)+c*(d*h-e*g);if(Math.abs(det-1)>.01)return null;
 // Reject malformed camera rotation rather than normalizing an arbitrary matrix.
 for(let j=0;j<3;j++)for(let k=0;k<3;k++)if(Math.abs(M[j].reduce((n,v,l)=>n+v*M[k][l],0)-(j===k?1:0))>.01)return null;
 let x,y,z,w,s;
 if(a+e+i>0){s=Math.sqrt(a+e+i+1)*2;w=.25*s;x=(h-f)/s;y=(c-g)/s;z=(d-b)/s}
 else if(a>e&&a>i){s=Math.sqrt(1+a-e-i)*2;w=(h-f)/s;x=.25*s;y=(b+d)/s;z=(c+g)/s}
 else if(e>i){s=Math.sqrt(1+e-a-i)*2;w=(c-g)/s;x=(b+d)/s;y=.25*s;z=(f+h)/s}
 else{s=Math.sqrt(1+i-a-e)*2;w=(d-b)/s;x=(c+g)/s;y=(f+h)/s;z=.25*s}
 const n=Math.hypot(x,y,z,w);return n>0&&[x,y,z,w].every(Number.isFinite)?[x/n,y/n,z/n,w/n]:null
}


// Unit optical-depth perimeter rays; exact pinhole-radial inversion, no guessed FOV.
export function calibratedPinholeGeometry(reg,transform){
 const o=reg?.opticalModel,R=reg?.R_world_to_camera,B=transform?.basis,center=transform?.center
 const orientation=independentCameraOrientation(reg,B),position=vec(reg?.position_display)
 if(!orientation||!position||!vec(center)||!vec(reg?.t_world_to_camera)||o?.kind!=='pinhole-radial-v1'||o.validated!==true||![o.focalPx,o.width,o.height,o.cx,o.cy,o.radialK1].every(finite)||Math.min(o.focalPx,o.width,o.height)<=0)return null
 const mul=(v,M)=>[0,1,2].map(j=>v.reduce((n,x,i)=>n+x*M[i][j],0))
 // Do not expose position if the persisted display position disagrees with the actual COLMAP transform.
 const reconstructed=mul(mul(reg.t_world_to_camera.map(x=>-x),R).map((x,i)=>x-center[i]),B)
 if(Math.hypot(...reconstructed.map((x,i)=>x-position[i]))>1e-5)return null
 const ray=(u,v)=>{
  const x=(u*o.width-o.cx)/o.focalPx,y=(v*o.height-o.cy)/o.focalPx,k=o.radialK1,r=Math.hypot(x,y)
  let rho=r
  for(let i=0;i<20;i++){const d=1+3*k*rho*rho;if(Math.abs(d)<1e-8)return null;rho-=(rho+k*rho**3-r)/d}
  if(rho<0||1+3*k*rho*rho<=0||Math.abs(rho+k*rho**3-r)>1e-6)return null
  const factor=r>1e-10?rho/r:1
  return mul(mul([x*factor,y*factor,1],R),B)
 }
 const n=10,uv=[]
 for(let i=0;i<n;i++)uv.push([i/n,0])
 for(let i=0;i<n;i++)uv.push([1,i/n])
 for(let i=0;i<n;i++)uv.push([1-i/n,1])
 for(let i=0;i<n;i++)uv.push([0,1-i/n])
 const rays=uv.map(([u,v])=>ray(u,v));if(rays.some(x=>!vec(x)))return null
 return {position,orientation,registeredPoints:Number.isSafeInteger(reg.registered_points)?reg.registered_points:null,
  cameraPositionAuthority:'independent-camera-registration',
  frustum:{origin:position,rays,corners:[0,n,2*n,3*n],method:'calibrated pinhole-radial native perimeter bearing; finite display depth',registrationGeneration:reg.registeredAt}}
}
// Camera map registration must not promote person/occupancy geometry or overwrite actual feed metadata.
export function mergeRegisteredExternalCameras(cameras,external){
 const byId=new Map(external.map(c=>[c.id,c])),out=[]
 for(const c of cameras)if(!byId.has(c.id))out.push(c)
 for(const c of external){
  if(c.independentCalibration?.validCameraGeometry!==true||!vec(c.position)||!vec(c.orientation,4)||!c.frustum)continue
  const old=cameras.find(x=>x.id===c.id)
  out.push({...old,...c,geometryStatus:{...c.geometryStatus,validForWorldGeometry:false,validForPoseGeometry:false}})
 }
 return out
}

