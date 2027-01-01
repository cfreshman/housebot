#!/usr/bin/env python3
"""Render an immutable field atlas into continuously interpolated silent H.264."""
import argparse, json, subprocess, time
from pathlib import Path
import numpy as np
from scipy.ndimage import gaussian_filter,distance_transform_edt
from PIL import Image
from sim_core import mask_geometry
def resize(x,w,h):
 return np.asarray(Image.fromarray(x.astype(np.float32),mode='F').resize((w,h),Image.Resampling.BICUBIC),np.float32)
def srgb(x):return np.where(x<=.0031308,12.92*x,1.055*np.maximum(0,x)**(1/2.4)-.055)
class Renderer:
 def __init__(self,s,w=640,h=360):
  self.s=s;self.turns=s['turns'];self.w,self.h=(h,w) if self.turns%2 else (w,h)
  w,h=self.w,self.h;nx,ny=s['width'],s['height'];_,_,solid=mask_geometry(s)
  Y,X=np.indices((h,w),dtype=np.float32);X=(X+.5)/w*nx-.5;Y=(Y+.5)/h*ny-.5
  vign=np.clip(1-.55*((X/nx-.5)**2+(Y/ny-.5)**2),.4,1)
  glow=np.exp(-(((X/nx-.5)/.7)**2+((Y/ny-.5)/.46)**2))
  self.bg=(np.array([.0018,.0024,.0046],np.float32)+glow[...,None]*np.array([.001,.0015,.0027],np.float32))*vign[...,None]
  # Reconstruct the same analytic obstacle boundary at display resolution;
  # the physics mask is cell-discretized, not a jagged visual sculpture.
  rr=np.full_like(X,-1e8)
  for a in s['shapes']:
   dx=X-a['x'];dy=Y-a['y'];c=np.cos(a['angle']);q=np.sin(a['angle']);x=c*dx+q*dy;y=-q*dx+c*dy;A=a['a'];B=a['b']
   if a['kind']=='circle':d=A-np.hypot(x,y)
   elif a['kind']=='ellipse':d=(1-np.hypot(x/A,y/B))*min(A,B)
   elif a['kind']=='diamond':d=(1-np.abs(x)/A-np.abs(y)/B)*min(A,B)*.7071
   else:d=B-np.hypot(np.maximum(np.abs(x)-A,0),y)
   rr=np.maximum(rr,d)
  aa=max(.22,nx/w);self.cover=np.clip(rr/aa+.5,0,1)
  gy,gx=np.gradient(rr);norm=np.hypot(gx,gy)+.0001;nx0=-gx/norm;ny0=-gy/norm
  edge=np.clip(1.-rr/1.6,0,1)*self.cover
  top=np.maximum(0,-.65*nx0-.75*ny0)
  tint0=np.asarray(s['palette']['mid'][0],np.float32);tint1=np.asarray(s['palette']['mid'][1],np.float32)
  rim=(top[...,None]*np.array([.075,.075,.09],np.float32)+.13*np.maximum(0,-ny0)[...,None]*tint0+.13*np.maximum(0,ny0)[...,None]*tint1)*edge[...,None]**1.35
  self.disk=np.array([.003,.0036,.0064],np.float32)+np.clip(rr/10,0,1)[...,None]*.0025+rim
  xfade=np.clip((X-(min(a['x'] for a in s['shapes'])-s['characteristic_diameter']*.18))/(s['characteristic_diameter']*.9),0,1);self.fade=xfade*xfade*(3-2*xfade)
  c=np.linspace(0.,1.,4096,dtype=np.float32);self.contour=np.zeros_like(c)
  for lev in (.026,.048,.075,.114,.165,.237,.34,.48,.64,.82):
   self.contour=np.maximum(self.contour,np.exp(-.5*((c-lev)/max(.006,.055*lev))**2))
  self.lut=[]
  for i in range(2):
   mid=np.asarray(s['palette']['mid'][i],np.float32);hi=np.asarray(s['palette']['high'][i],np.float32);lo=mid*.10
   a=np.minimum(1.,c/.34)[...,None];b=np.clip((c-.34)/.66,0,1)[...,None]**1.6
   col=lo+(mid-lo)*a;col=col+(hi-col)*b
   self.lut.append(col*c[:,None]**.72*.76)
 def frame(self,dye):
  w,h=self.w,self.h;rgb=self.bg.copy()
  for i,d in enumerate(dye):
   d0=gaussian_filter(d.astype(np.float32)/255.,.48);c=np.clip(resize(d0,w,h),0,1)
   idx=np.minimum(4095,np.maximum(0,(c*4095+.5).astype(np.int32)))
   gy,gx=np.gradient(d0);grad=np.maximum(0,resize(np.hypot(gx,gy),w,h))
   ridge=self.contour[idx]*grad/(grad+.004)*self.fade
   halo=np.clip(resize(gaussian_filter(d0,2.5),w,h),0,1)
   mid=np.asarray(self.s['palette']['mid'][i],np.float32);hi=np.asarray(self.s['palette']['high'][i],np.float32)
   rgb+=self.lut[i][idx]+mid*(.13*halo**.65)[...,None]+hi*(ridge*(.028+.080*c**.44))[...,None]
  rgb=rgb*(1-self.cover[...,None])+self.disk*self.cover[...,None]
  rgb=np.uint8(np.clip(srgb(rgb/(1+.28*rgb)),0,1)*255+.5)
  return np.ascontiguousarray(np.rot90(rgb,-self.turns)) if self.turns else rgb
def frames(root):
 for path in sorted((root/'fields').glob('part-*.npz')):
  with np.load(path,allow_pickle=False) as z:
   for d,t in zip(z['dye'],z['timestamps']):yield d,int(t)
def render(root,poster=True,width=640,height=360,export_width=1280,export_height=720,threads=3):
 root=Path(root);s=json.loads((root/'spec.json').read_text());r=Renderer(s,width,height);out=root/'art.mp4'
 t0=time.perf_counter()
 cmd=['ffmpeg','-hide_banner','-loglevel','warning','-y','-f','rawvideo','-pix_fmt','rgb24','-s',f'{width}x{height}','-r',str(s['capture_fps']),'-i','-','-an','-filter_threads',str(max(1,min(threads,2))),'-vf',f'tpad=stop_mode=clone:stop_duration={1/s["capture_fps"]},framerate=fps=24:interp_start=0:interp_end=255:scene=100,scale={export_width}:{export_height}:flags=bicubic,trim=duration={s["duration_seconds"]}','-c:v','libx264','-preset','veryfast','-threads',str(threads),'-crf','19','-pix_fmt','yuv420p','-movflags','+faststart',str(out)]
 p=subprocess.Popen(cmd,stdin=subprocess.PIPE)
 count=0
 try:
  for d,t in frames(root):
   image=r.frame(d);p.stdin.write(image.tobytes());count+=1
   if poster and count==max(1,s['frames']//2):
    Image.fromarray(Renderer(s,1920,1080).frame(d)).save(root/'poster.png')
   if count%240==0:print(json.dumps({'rendered':count,'total':s['frames'],'elapsed':round(time.perf_counter()-t0,2)}),flush=True)
 finally:p.stdin.close()
 if p.wait()!=0 or count!=s['frames']:raise RuntimeError('incomplete field replay')
 info=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration,size:stream=codec_type,codec_name,width,height,nb_frames,r_frame_rate','-of','json',str(out)]))
 v=[x for x in info['streams'] if x['codec_type']=='video']
 if len(v)!=1 or len(info['streams'])!=1 or v[0]['codec_name']!='h264' or abs(float(info['format']['duration'])-s['duration_seconds'])>.06:raise ValueError('invalid export')
 result={'renderer':'actual numerical dye; temporal linear interpolation 4fps→24fps; no loop','elapsed_seconds':time.perf_counter()-t0,'video':info}
 (root/'render.json').write_text(json.dumps(result,indent=2));print(json.dumps(result),flush=True)
 return result
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--root',required=True);p.add_argument('--threads',type=int,default=3);p.add_argument('--width',type=int,default=640);p.add_argument('--height',type=int,default=360)
 render(**vars(p.parse_args()))
