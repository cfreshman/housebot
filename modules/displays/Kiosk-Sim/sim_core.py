#!/usr/bin/env python3
"""Seeded D2Q9 cylinder/obstacle flow. Capture data is independent of display."""
import argparse,json,time,os,hashlib
from pathlib import Path
import numpy as np
from scipy.ndimage import map_coordinates
from scipy.signal import find_peaks
PALETTES=[
 ('Copper and glacier',[[.91,.18,.043],[.025,.5,.74]],[[1,.73,.35],[.55,.92,1.]]),
 ('Amber and indigo',[[.77,.36,.035],[.14,.16,.70]],[[1,.86,.36],[.62,.62,1.]]),
 ('Jade and rose',[[.025,.60,.31],[.72,.10,.32]],[[.65,1,.72],[1,.66,.76]]),
 ('Violet and gold',[[.31,.095,.66],[.83,.43,.055]],[[.83,.64,1.],[1,.86,.43]]),
 ('Pearl and garnet',[[.19,.46,.65],[.72,.035,.045]],[[.80,.95,1.],[1,.57,.32]]),
 ('Sea glass and apricot',[[.035,.58,.53],[.84,.28,.09]],[[.63,1,.94],[1,.78,.47]]),
]
FAMILIES=['single cylinder','staggered pair','elliptical gate','diamond and pearl','twin capsules','three islands']
DIRS=[('east',0),('south',1),('west',2),('north',3)]
def choose(seed,width=384,height=216):
 r=np.random.default_rng(seed)
 direction,turns=DIRS[int(r.integers(4))]
 if turns%2:width,height=height,width
 family=FAMILIES[int(r.integers(len(FAMILIES)))]
 palette=PALETTES[int(r.integers(len(PALETTES)))]
 D=float(round(min(width,height)*r.uniform(.145,.175)));R=D/2
 cx=width*.245;cy=(height-1)*.5
 def shape(kind,x,y,a,b=None,theta=0.):
  return {'kind':kind,'x':float(x),'y':float(y),'a':float(a),'b':float(a if b is None else b),'angle':float(theta)}
 if family=='single cylinder':
  shapes=[shape('circle',cx,cy,R)]
 elif family=='staggered pair':
  shapes=[shape('circle',cx,cy-.58*D,.82*R),shape('circle',cx+1.25*D,cy+.58*D,.70*R)]
 elif family=='elliptical gate':
  shapes=[shape('ellipse',cx,cy,R*1.14,R*.65,r.uniform(-.65,.65)),shape('circle',cx+2.0*D,cy+.6*D,.48*R)]
 elif family=='diamond and pearl':
  shapes=[shape('diamond',cx,cy,R*1.20,R*1.04,r.uniform(-.20,.20)),shape('circle',cx+1.35*D,cy-.65*D,.60*R)]
 elif family=='twin capsules':
  shapes=[shape('capsule',cx,cy-.65*D,.70*R,.51*R,r.uniform(-.25,.50)),shape('capsule',cx+.66*D,cy+.70*D,.60*R,.49*R,r.uniform(-.50,.25))]
 else:
  shapes=[shape('circle',cx,cy-.78*D,.52*R),shape('ellipse',cx+1.16*D,cy+.02*D,.74*R,.60*R,.33),shape('circle',cx+.16*D,cy+.88*D,.63*R)]
 U=float(r.uniform(.092,.108));Re=float(r.uniform(115,145));nu=U*D/Re
 # Constant physically directed inlet; vary small transverse component for slight angle.
 angle=float(r.uniform(-.055,.055));V=U*np.tan(angle)
 # Impose fixed ribbons at varied heights. No animated source terms.
 spans=(-.24,-.43,-.64,-.85) if family=='single cylinder' else (-.20,-.48,-.76,-1.08,-1.40)
 strips=[]
 for sign in [-1,1]:
  strips.append([{'y':float(cy+sign*abs(p)*D+r.uniform(-.025,.025)*D),'sigma':float(r.uniform(.70,1.18)),'amount':float(r.uniform(.52,.96))} for p in spans])
 title={'single cylinder':'Bifurcation','staggered pair':'Interference','elliptical gate':'Slipstream','diamond and pearl':'Facet','twin capsules':'Countercurrent','three islands':'Archipelago'}[family]
 return {'version':1,'seed':int(seed),'title':title,'family':family,'direction':direction,'turns':turns,'width':width,'height':height,'characteristic_diameter':D,'u':U,'v':float(V),'Re':Re,'nu':nu,'tau':.5+3*nu,'shapes':shapes,'palette':{'name':palette[0],'mid':palette[1],'high':palette[2]},'strips':strips}
def mask_geometry(spec):
 Y,X=np.indices((spec['height'],spec['width']),dtype=np.float32)
 mask=np.zeros_like(X,dtype=bool)
 for s in spec['shapes']:
  dx=X-s['x'];dy=Y-s['y'];a,b=s['a'],s['b'];c=np.cos(s['angle']);q=np.sin(s['angle'])
  x=c*dx+q*dy;y=-q*dx+c*dy
  if s['kind'] in ('circle','ellipse'):m=(x/a)**2+(y/b)**2<=1
  elif s['kind']=='diamond':m=(np.abs(x)/a+np.abs(y)/b)<=1
  elif s['kind']=='capsule':m=(np.maximum(np.abs(x)-a,0)**2+y*y)<=b*b
  else:raise ValueError('unknown physical shape')
  mask|=m
 return X,Y,mask
def simulate(out,seed,duration=900,width=384,height=216,burn=6000,capture_fps=4,stride=6):
 start_time=time.perf_counter();out=Path(out);out.mkdir(parents=True,exist_ok=True)
 spec=choose(seed,width,height);nx,ny=spec['width'],spec['height']
 spec.update({'engine':'NumPy CPU D2Q9/BGK + passive scalar','duration_seconds':duration,'burn_steps':burn,'capture_fps':capture_fps,'frame_stride':stride,'velocity_frame_stride':24,'frames':duration*capture_fps})
 cfg=out/'spec.json';frozen=json.dumps(spec,indent=2,sort_keys=True)
 if cfg.exists() and cfg.read_text()!=frozen:raise ValueError('checkpoint parameters differ')
 cfg.write_text(frozen)
 X,Y,solid=mask_geometry(spec);fluid=~solid
 dirs=np.array([[0,0],[1,0],[0,1],[-1,0],[0,-1],[1,1],[-1,1],[-1,-1],[1,-1]],np.int8)
 weights=np.array([4/9,1/9,1/9,1/9,1/9,1/36,1/36,1/36,1/36],np.float32);opp=[0,3,4,1,2,7,8,5,6]
 U=np.float32(spec['u']);V=np.float32(spec['v']);omega=np.float32(1/spec['tau']);D=spec['characteristic_diameter']
 ux=np.full((ny,nx),U,np.float32);uy=np.full((ny,nx),V,np.float32)
 center=spec['shapes'][0];uy+=.01*np.exp(-((X-center['x']-1.1*D)**2+(Y-center['y']+.3*D)**2)/(D*D*.65))
 uy+=np.random.default_rng(seed^107).normal(0,1e-4,uy.shape).astype(np.float32)*np.exp(-((X-center['x'])**2+(Y-center['y'])**2)/(2*D*D))
 ux[solid]=uy[solid]=0
 us=ux*ux+uy*uy;F=np.empty((9,ny,nx),np.float32)
 for i,(dx,dy) in enumerate(dirs):
  cu=dx*ux+dy*uy;F[i]=weights[i]*(1+3*cu+4.5*cu*cu-1.5*us)
 Q=np.empty_like(F);G=np.empty_like(F)
 bounced=[fluid & np.roll(solid,(int(dy),int(dx)),axis=(0,1)) for dx,dy in dirs]
 dye=np.zeros((2,ny,nx),np.float32);inlet=[]
 for group in spec['strips']:
  inlet.append(sum(s['amount']*np.exp(-.5*((Y[:,0]-s['y'])/s['sigma'])**2) for s in group))
 inlet=np.clip(np.asarray(inlet,np.float32),0,1)
 chunks=out/'fields';chunks.mkdir(exist_ok=True)
 total=burn+duration*capture_fps*stride;checkpoint=out/'checkpoint.npz'
 first=1;prior=0.;hist=[];tr=[];vel=[];ts=[];vt=[];frame=0;part=0
 if checkpoint.exists():
  with np.load(checkpoint,allow_pickle=False) as ck:
   F[:]=ck['F'];dye[:]=ck['dye'];first=int(ck['step'])+1;prior=float(ck['elapsed']);hist=ck['hist'].tolist()
   tr=list(ck['tr']);vel=list(ck['vel']);ts=ck['ts'].tolist();vt=ck['vt'].tolist();frame=int(ck['frame']);part=int(ck['part'])
  print('resume at',first,flush=True)
 def save_part():
  nonlocal tr,vel,ts,vt,part
  if not tr:return
  temp=chunks/f'.part-{part:04d}.tmp.npz';target=chunks/f'part-{part:04d}.npz'
  np.savez_compressed(temp,dye=np.asarray(tr,np.uint8),velocity=np.asarray(vel,np.float16),timestamps=np.asarray(ts,np.int32),velocity_timestamps=np.asarray(vt,np.int32));os.replace(temp,target)
  part+=1;tr=[];vel=[];ts=[];vt=[]
 def save_checkpoint(step):
  tmp=out/'.checkpoint.tmp.npz'
  np.savez(tmp,F=F,dye=dye,step=step,elapsed=prior+time.perf_counter()-start_time,hist=np.array(hist),tr=np.asarray(tr),vel=np.asarray(vel),ts=np.asarray(ts),vt=np.asarray(vt),frame=frame,part=part)
  os.replace(tmp,checkpoint)
 for step in range(first,total+1):
  rho=F.sum(axis=0);ux=(F[1]+F[5]+F[8]-F[3]-F[6]-F[7])/rho;uy=(F[2]+F[5]+F[6]-F[4]-F[7]-F[8])/rho
  ux[solid]=uy[solid]=0;us=ux*ux+uy*uy;base=1-1.5*us
  for i,(dx,dy) in enumerate(dirs):
   cu=dx*ux+dy*uy;Q[i]=F[i]+omega*(weights[i]*rho*(base+3*cu+4.5*cu*cu)-F[i])
  for i,(dx,dy) in enumerate(dirs):
   G[i]=np.roll(Q[i],(int(dy),int(dx)),axis=(0,1));G[i,bounced[i]]=Q[opp[i],bounced[i]]
  G[:,:,-1]=G[:,:,-2];q=G[:,:,0];r=(q[0]+q[2]+q[4]+2*(q[3]+q[6]+q[7]))/(1-U)
  q[1]=q[3]+2/3*r*U;q[5]=q[7]+.5*(q[4]-q[2])+r*U/6+.5*r*V;q[8]=q[6]+.5*(q[2]-q[4])+r*U/6-.5*r*V
  F,G=G,F
  if step%4==0:
   pos=np.array([np.clip(Y-2*uy,0,ny-1),np.clip(X-2*ux,0,nx-1)])
   u2=map_coordinates(ux,pos,order=1,mode='nearest',prefilter=False);v2=map_coordinates(uy,pos,order=1,mode='nearest',prefilter=False)
   pos=np.array([np.clip(Y-4*v2,0,ny-1),np.clip(X-4*u2,0,nx-1)])
   for i in range(2):
    d=map_coordinates(dye[i],pos,order=1,mode='nearest',prefilter=False)
    d=.996*d+.001*(np.roll(d,1,0)+np.roll(d,-1,0)+np.roll(d,1,1)+np.roll(d,-1,1));d[:,:3]=inlet[i,:,None];d[solid]=0;dye[i]=d
  if step%24==0:
   fx=fy=0.
   for i,(dx,dy) in enumerate(dirs):
    val=2*float(Q[opp[i],bounced[i]].sum());fx-=float(dx)*val;fy-=float(dy)*val
   coeff=2/(float(U)*float(U)*D);curl=(np.roll(uy,-1,1)-np.roll(uy,1,1)-np.roll(ux,-1,0)+np.roll(ux,1,0))*.5
   wave=curl[:,min(nx-2,round(center['x']+D)):nx-2]
   hist.append([step,fx*coeff,fy*coeff,float(wave.min()),float(wave.max()),float(rho[fluid].min()),float(rho[fluid].max()),float(np.max(np.hypot(ux,uy)))])
  if step>burn and (step-burn)%stride==0:
   tr.append(np.uint8(np.clip(dye,0,1)*255+.5));ts.append(step)
   if frame%24==0:vel.append(np.stack([ux,uy],-1).astype(np.float16));vt.append(step)
   frame+=1
   if len(tr)>=120:save_part();save_checkpoint(step)
  if step%120==0 and (not np.isfinite(F).all() or not np.isfinite(dye).all()):raise RuntimeError('nonfinite simulation')
  if step%1200==0:
   save_checkpoint(step);print(json.dumps({'step':step,'total':total,'elapsed':round(prior+time.perf_counter()-start_time,2),'frames':frame,'lift':hist[-1][2]}),flush=True)
 save_part();save_checkpoint(total)
 h=np.asarray(hist,np.float64);np.savez_compressed(out/'history.npz',history=h,solid=solid)
 recorded=h[h[:,0]>=burn] if burn else h
 result={'frames':frame,'parts':part,'elapsed_seconds':prior+time.perf_counter()-start_time,'finite':bool(np.isfinite(h).all()),'curl_range':[float(recorded[:,3].min()),float(recorded[:,4].max())],'lift_range':[float(recorded[:,2].min()),float(recorded[:,2].max())],'density_range':[float(h[:,5].min()),float(h[:,6].max())],'maximum_velocity':float(h[:,7].max())}
 (out/'simulation.json').write_text(json.dumps(result,indent=2));print(json.dumps(result),flush=True)
 return result
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--out',required=True);p.add_argument('--seed',type=int,required=True);p.add_argument('--duration',type=int,default=900);p.add_argument('--width',type=int,default=384);p.add_argument('--height',type=int,default=216);p.add_argument('--burn',type=int,default=6000);p.add_argument('--capture-fps',type=int,default=4);p.add_argument('--stride',type=int,default=6)
 simulate(**vars(p.parse_args()))
